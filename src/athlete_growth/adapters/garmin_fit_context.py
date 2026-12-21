"""Bounded, time-aligned environmental context from a cached Garmin FIT file."""

from __future__ import annotations

import io
import math
import zipfile
from bisect import bisect_right
from datetime import datetime
from statistics import median

import fitdecode

MAX_FIT_BYTES = 128 * 1024 * 1024
MAX_WINDOWS = 1440
MAX_TRACE_POINTS = 100_000


def _unavailable() -> dict[str, object]:
    return {"status": "unavailable", "windows": [], "analysis_intervals": [],
            "lap_intervals": [], "intervals_truncated": False, "trace_quality_flags": [],
            "analysis_time_origin": "first_record_timestamp"}


def _valid(value: object, lower: float, upper: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    number = float(value)
    return number if math.isfinite(number) and lower <= number <= upper else None


def _record_intervals(
    trace: list[tuple[dict[str, float], list[str]]],
    timer_events: list[tuple[float, bool]],
    unknown_timer_spans: list[tuple[float, float]],
) -> list[dict[str, object]]:
    """Keep adjacent sample evidence; never interpolate across timer boundaries."""
    # FIT event.timestamp is the instant event_type takes effect. For equal
    # timestamps the last event wins, so a zero-duration pause adds no lost time.
    events = sorted(dict(timer_events).items())
    transitions: list[tuple[float, bool]] = []
    active = True  # No timer messages means there is no observed pause evidence.
    for offset, state in events:
        if state != active:
            transitions.append((offset, state))
            active = state
    times = [event[0] for event in transitions]
    unknown_spans: list[tuple[float, float]] = []
    for begin, end in sorted(unknown_timer_spans):
        if unknown_spans and begin <= unknown_spans[-1][1]:
            unknown_spans[-1] = (unknown_spans[-1][0], max(end, unknown_spans[-1][1]))
        else:
            unknown_spans.append((begin, end))
    unknown_ends = [end for _, end in unknown_spans]
    intervals: list[dict[str, object]] = []
    latest_offset = trace[0][0]["elapsed_sec"] if trace else 0.0
    for (left, left_flags), (right, right_flags) in zip(trace, trace[1:], strict=False):
        start, end = left["elapsed_sec"], right["elapsed_sec"]
        elapsed = end - start
        flags = list(dict.fromkeys([*left_flags, *right_flags]))
        if elapsed > 30:
            flags.append("record_gap")
        elif elapsed == 0:
            flags.append("duplicate_timestamp")
        if elapsed < 0 or start < latest_offset:
            flags.append("backward_timestamp")
        latest_offset = max(latest_offset, end)
        position = bisect_right(times, start)
        active = transitions[position - 1][1] if position else True
        inside_end = bisect_right(times, end - 1e-9)
        interior = transitions[position:inside_end]
        timer_active = active and all(state for _, state in interior)
        if interior:
            flags.append("timer_transition")
        if not timer_active:
            flags.append("timer_paused")
        unknown_position = bisect_right(unknown_ends, start)
        if unknown_position < len(unknown_spans) and unknown_spans[unknown_position][0] < end:
            flags.append("timer_state_uncertain")
            timer_active = False
        row: dict[str, object] = {
            "start_sec": start, "end_sec": end, "timer_active": timer_active,
        }
        distance: float | None = None
        if "distance_m" in left and "distance_m" in right:
            distance = right["distance_m"] - left["distance_m"]
            if distance < 0:
                flags.append("negative_distance_delta")
            else:
                row["distance_m"] = round(distance, 4)
        for key, target in (
            ("heart_rate_bpm", "avg_hr"),
            ("temperature_c", "device_temperature_c"),
            ("grade_percent", "recorded_grade_percent"),
        ):
            if key in left and key in right:
                row[target] = round((left[key] + right[key]) / 2, 4)
                if key == "heart_rate_bpm":
                    row["min_hr"] = min(left[key], right[key])
                    row["max_hr"] = max(left[key], right[key])
            elif key == "heart_rate_bpm":
                flags.append("missing_heart_rate")
        if "altitude_m" in left and "altitude_m" in right:
            elevation = right["altitude_m"] - left["altitude_m"]
            row["elevation_gain_m"] = round(max(elevation, 0), 4)
            row["elevation_loss_m"] = round(max(-elevation, 0), 4)
            if "recorded_grade_percent" not in row and distance is not None and distance > 0:
                grade = elevation / distance * 100
                if abs(grade) <= 30:
                    row["net_grade_percent_estimate"] = round(grade, 4)
        row["quality_flags"] = flags
        intervals.append(row)
    return intervals


def extract_fit_context(content: bytes) -> dict[str, object]:
    """Return minute summaries and private bounded intervals, never GPS coordinates."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            fit_files = [
                item for item in archive.infolist()
                if item.filename.lower().endswith(".fit")
            ]
            if not fit_files or fit_files[0].file_size > MAX_FIT_BYTES:
                return _unavailable()
            with archive.open(fit_files[0]) as stream:
                fit_bytes = stream.read(MAX_FIT_BYTES + 1)
        if len(fit_bytes) > MAX_FIT_BYTES:
            return _unavailable()

        windows: list[dict[str, object]] = []
        first_time: datetime | None = None
        bucket_index: int | None = None
        bucket: list[dict[str, float]] = []
        sample_count = 0
        truncated = False
        intervals_truncated = False
        trace: list[tuple[dict[str, float], list[str]]] = []
        raw_events: list[tuple[datetime, bool]] = []
        raw_laps: list[tuple[int, datetime, datetime]] = []
        lap_count = 0
        missing_timestamp = False
        trace_flags: list[str] = []
        last_record_time: datetime | None = None
        unknown_timer_pending = False
        unknown_timer_start: datetime | None = None
        raw_unknown_timer_spans: list[tuple[datetime | None, datetime | None]] = []

        def flush() -> None:
            nonlocal bucket
            if len(bucket) < 2:
                bucket = []
                return
            row: dict[str, object] = {
                "offset_min": bucket_index,
                "sample_count": len(bucket),
            }
            distances = [point["distance_m"] for point in bucket if "distance_m" in point]
            if len(distances) >= 2 and distances[-1] >= distances[0]:
                row["distance_start_m"] = round(distances[0], 1)
                row["distance_end_m"] = round(distances[-1], 1)
                row["distance_delta_m"] = round(distances[-1] - distances[0], 1)
            elapsed = bucket[-1]["elapsed_sec"] - bucket[0]["elapsed_sec"]
            distance_delta = row.get("distance_delta_m")
            if (
                elapsed >= 20 and isinstance(distance_delta, float)
                and distance_delta > 0
            ):
                row["elapsed_seconds"] = round(elapsed, 1)
                row["speed_mps_from_elapsed"] = round(distance_delta / elapsed, 3)
            altitude = [point["altitude_m"] for point in bucket if "altitude_m" in point]
            if len(altitude) >= 2:
                row["altitude_start_m"] = round(altitude[0], 1)
                row["altitude_end_m"] = round(altitude[-1], 1)
                row["net_elevation_change_m"] = round(altitude[-1] - altitude[0], 1)
                aligned = [point for point in bucket if {
                    "altitude_m", "distance_m"
                }.issubset(point)]
                if len(aligned) >= 2:
                    distance_delta = aligned[-1]["distance_m"] - aligned[0]["distance_m"]
                else:
                    distance_delta = None
                if distance_delta is not None and distance_delta >= 50:
                    grade = (
                        aligned[-1]["altitude_m"] - aligned[0]["altitude_m"]
                    ) / distance_delta * 100
                    if abs(grade) <= 30:
                        row["net_grade_percent_estimate"] = round(grade, 2)
            for source, target in (
                ("temperature_c", "device_temperature_c_median"),
                ("grade_percent", "recorded_grade_percent_median"),
                ("heart_rate_bpm", "heart_rate_bpm_median"),
                ("power_w", "power_w_median"),
            ):
                values = [point[source] for point in bucket if source in point]
                if values:
                    row[target] = round(median(values), 2)
            if len(windows) < MAX_WINDOWS:
                windows.append(row)
            bucket = []

        with fitdecode.FitReader(io.BytesIO(fit_bytes)) as reader:
            for frame in reader:
                if not isinstance(frame, fitdecode.FitDataMessage):
                    continue
                fields = {field.name: field.value for field in frame.fields}
                when = fields.get("timestamp")
                if frame.name == "event":
                    if fields.get("event") in {"timer", 0}:
                        event_type = fields.get("event_type")
                        if event_type in {"start", 0}:
                            state = True
                        elif event_type in {
                            "stop", "stop_all", "stop_disable", "stop_disable_all", 1, 4, 8, 9
                        }:
                            state = False
                        else:
                            continue
                        if not isinstance(when, datetime):
                            trace_flags.append("untimestamped_timer_event")
                            if not unknown_timer_pending:
                                unknown_timer_pending = True
                                unknown_timer_start = last_record_time
                            continue
                        if unknown_timer_pending:
                            if len(raw_unknown_timer_spans) < MAX_TRACE_POINTS:
                                raw_unknown_timer_spans.append((unknown_timer_start, when))
                            else:
                                intervals_truncated = True
                            unknown_timer_pending = False
                        if len(raw_events) < MAX_TRACE_POINTS:
                            raw_events.append((when, state))
                        else:
                            intervals_truncated = True
                    continue
                if frame.name == "lap":
                    lap_count += 1
                    lap_start = fields.get("start_time")
                    if isinstance(lap_start, datetime) and isinstance(when, datetime):
                        if len(raw_laps) < MAX_TRACE_POINTS:
                            raw_laps.append((lap_count, lap_start, when))
                        else:
                            intervals_truncated = True
                    else:
                        trace_flags.append("missing_lap_timestamp")
                    continue
                if frame.name != "record":
                    continue
                sample_count += 1
                if not isinstance(when, datetime):
                    missing_timestamp = True
                    trace_flags.append("missing_record_timestamp")
                    continue
                if last_record_time is not None:
                    if when == last_record_time:
                        trace_flags.append("duplicate_timestamp")
                    elif when < last_record_time:
                        trace_flags.append("backward_timestamp")
                last_record_time = when
                if first_time is None:
                    first_time = when
                offset = int((when - first_time).total_seconds() // 60)
                point: dict[str, float] = {
                    "elapsed_sec": (when - first_time).total_seconds()
                }
                for key, names, bounds in (
                    ("distance_m", ("distance",), (0, 1000000)),
                    ("altitude_m", ("enhanced_altitude", "altitude"), (-500, 9000)),
                    ("temperature_c", ("temperature",), (-40, 70)),
                    ("grade_percent", ("grade",), (-50, 50)),
                    ("heart_rate_bpm", ("heart_rate",), (20, 250)),
                    ("power_w", ("power",), (0, 3000)),
                ):
                    for name in names:
                        value = _valid(fields.get(name), *bounds)
                        if value is not None:
                            point[key] = value
                            break
                flags: list[str] = []
                if "distance_m" not in point:
                    flags.append("missing_distance" if fields.get("distance") is None
                                 else "invalid_distance")
                if missing_timestamp:
                    flags.append("missing_timestamp")
                    missing_timestamp = False
                if len(trace) < MAX_TRACE_POINTS:
                    trace.append((point, flags))
                else:
                    intervals_truncated = True
                if offset < 0:
                    continue
                if bucket_index is not None and offset != bucket_index:
                    flush()
                bucket_index = offset
                if len(windows) >= MAX_WINDOWS:
                    truncated = True
                    continue
                bucket.append(point)
        if bucket:
            flush()
        timer_events = [((when - first_time).total_seconds(), state)
                        for when, state in raw_events] if first_time is not None else []
        if unknown_timer_pending:
            raw_unknown_timer_spans.append((unknown_timer_start, None))
        unknown_timer_spans: list[tuple[float, float]] = []
        if first_time is not None:
            for begin, end in raw_unknown_timer_spans:
                begin_sec = (begin - first_time).total_seconds() if begin else -math.inf
                end_sec = (end - first_time).total_seconds() if end else math.inf
                unknown_timer_spans.append((begin_sec, end_sec) if begin_sec <= end_sec
                                           else (-math.inf, math.inf))
        intervals = _record_intervals(trace, timer_events, unknown_timer_spans)
        laps: list[dict[str, object]] = []
        if first_time is not None and trace:
            first_offset = min(point["elapsed_sec"] for point, _ in trace)
            last_offset = max(point["elapsed_sec"] for point, _ in trace)
            previous_end = -math.inf
            for index, start, end in raw_laps:
                start_sec = (start - first_time).total_seconds()
                end_sec = (end - first_time).total_seconds()
                if previous_end <= start_sec < end_sec:
                    laps.append({"index": index, "start_sec": start_sec, "end_sec": end_sec})
                    previous_end = end_sec
                    if start_sec < first_offset or end_sec > last_offset:
                        trace_flags.append("lap_bounds_outside_record_coverage")
                else:
                    trace_flags.append("invalid_lap_bounds")
        elif raw_laps:
            trace_flags.append("lap_origin_unavailable")
        return {
            "status": "available" if windows or intervals else "unavailable",
            "source": "cached_original_fit",
            "window_minutes": 1,
            "recorded_sample_count": sample_count,
            "windows_truncated": truncated,
            "windows": windows,
            "analysis_intervals": intervals,
            "lap_intervals": laps,
            "intervals_truncated": intervals_truncated,
            "trace_quality_flags": list(dict.fromkeys(trace_flags)),
            "analysis_time_origin": "first_record_timestamp",
        }
    except (OSError, ValueError, TypeError, OverflowError, zipfile.BadZipFile, fitdecode.FitError):
        return _unavailable()
