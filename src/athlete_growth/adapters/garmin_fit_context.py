"""Bounded, time-aligned environmental context from a cached Garmin FIT file."""

from __future__ import annotations

import io
import math
import zipfile
from datetime import datetime
from statistics import median

import fitdecode

MAX_FIT_BYTES = 128 * 1024 * 1024
MAX_WINDOWS = 1440


def _valid(value: object, lower: float, upper: float) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        return None
    number = float(value)
    return number if math.isfinite(number) and lower <= number <= upper else None


def extract_fit_context(content: bytes) -> dict[str, object]:
    """Summarize record messages into one-minute windows, never GPS coordinates."""
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            fit_files = [
                item for item in archive.infolist()
                if item.filename.lower().endswith(".fit")
            ]
            if not fit_files or fit_files[0].file_size > MAX_FIT_BYTES:
                return {"status": "unavailable", "windows": []}
            with archive.open(fit_files[0]) as stream:
                fit_bytes = stream.read(MAX_FIT_BYTES + 1)
        if len(fit_bytes) > MAX_FIT_BYTES:
            return {"status": "unavailable", "windows": []}

        windows: list[dict[str, object]] = []
        first_time: datetime | None = None
        bucket_index: int | None = None
        bucket: list[dict[str, float]] = []
        sample_count = 0
        truncated = False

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
                if not isinstance(frame, fitdecode.FitDataMessage) or frame.name != "record":
                    continue
                sample_count += 1
                fields = {field.name: field.value for field in frame.fields}
                when = fields.get("timestamp")
                if not isinstance(when, datetime):
                    continue
                if first_time is None:
                    first_time = when
                offset = int((when - first_time).total_seconds() // 60)
                if offset < 0:
                    continue
                if bucket_index is not None and offset != bucket_index:
                    flush()
                bucket_index = offset
                if len(windows) >= MAX_WINDOWS:
                    truncated = True
                    continue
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
                bucket.append(point)
        if bucket:
            flush()
        return {
            "status": "available" if windows else "unavailable",
            "source": "cached_original_fit",
            "window_minutes": 1,
            "recorded_sample_count": sample_count,
            "windows_truncated": truncated,
            "windows": windows,
        }
    except (OSError, ValueError, TypeError, OverflowError, zipfile.BadZipFile, fitdecode.FitError):
        return {"status": "unavailable", "windows": []}
