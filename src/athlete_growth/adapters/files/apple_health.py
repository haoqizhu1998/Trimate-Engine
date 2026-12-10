"""Read a user's Apple Health export without retaining the export in the product tree."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.data_source import RawSourceRecord, SyncBatch

SOURCE = "apple-health"
MAX_XML_BYTES = 2_000_000_000
MAX_RECORDS = 10_000_000
SLEEP_TYPES = {
    "HKCategoryValueSleepAnalysisAsleep",
    "HKCategoryValueSleepAnalysisAsleepUnspecified",
    "HKCategoryValueSleepAnalysisAsleepCore",
    "HKCategoryValueSleepAnalysisAsleepDeep",
    "HKCategoryValueSleepAnalysisAsleepREM",
}
SPORTS = {
    "Running": "running",
    "Walking": "walking",
    "Cycling": "cycling",
    "Swimming": "swimming",
    "Triathlon": "triathlon",
    "Hiking": "hiking",
}


def _date(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Apple Health date lacks a timezone")
    return parsed


def _meters(value: str, unit: str) -> float:
    factor = {"m": 1, "km": 1000, "mi": 1609.344}.get(unit)
    if factor is None:
        raise ValueError(f"unsupported Apple Health distance unit: {unit}")
    return float(value) * factor


def _minutes(value: str, unit: str) -> float:
    factor = {"min": 1, "s": 1 / 60, "hr": 60}.get(unit)
    if factor is None:
        raise ValueError(f"unsupported Apple Health duration unit: {unit}")
    return float(value) * factor


def _workout(element: ElementTree.Element) -> RawSourceRecord:
    attrs = element.attrib
    start = _date(attrs["startDate"])
    end = _date(attrs["endDate"])
    if end < start:
        raise ValueError("Apple Health workout ends before it starts")
    activity_type = attrs.get("workoutActivityType", "").removeprefix("HKWorkoutActivityType")
    payload: dict[str, JsonValue] = {
        "sport": SPORTS.get(activity_type, activity_type.lower() or "other"),
        "duration_min": _minutes(attrs["duration"], attrs.get("durationUnit", "min"))
        if attrs.get("duration") else (end - start).total_seconds() / 60,
        "apple_activity_type": activity_type,
        "device_source": attrs.get("sourceName", ""),
    }
    distance_type = {
        "Running": "DistanceWalkingRunning", "Walking": "DistanceWalkingRunning",
        "Hiking": "DistanceWalkingRunning", "Cycling": "DistanceCycling",
        "Swimming": "DistanceSwimming",
    }.get(activity_type)
    statistic = next((item for item in element.findall("WorkoutStatistics")
                      if distance_type and item.get("type", "").endswith(distance_type)
                      and item.get("sum") and item.get("unit")), None)
    if statistic is not None:
        payload["distance_m"] = _meters(statistic.attrib["sum"], statistic.attrib["unit"])
    elif attrs.get("totalDistance"):
        payload["distance_m"] = _meters(
            attrs["totalDistance"], attrs.get("totalDistanceUnit", "m")
        )
    fallback_id = f"workout:{start.isoformat()}:{end.isoformat()}:{activity_type}"
    return RawSourceRecord(
        source=SOURCE, kind="activity",
        source_id=attrs.get("uuid") or fallback_id,
        occurred_at=start, payload=payload,
    )


def _weight(attrs: dict[str, str]) -> RawSourceRecord | None:
    if attrs.get("type") != "HKQuantityTypeIdentifierBodyMass":
        return None
    unit = attrs.get("unit", "")
    factor = {"kg": 1, "lb": 0.45359237}.get(unit)
    if factor is None:
        return None
    start = _date(attrs["startDate"])
    return RawSourceRecord(
        source=SOURCE, kind="body-weight",
        source_id=attrs.get("uuid") or f"weight:{start.isoformat()}:{attrs['value']}",
        occurred_at=start,
        payload={"weight_kg": round(float(attrs["value"]) * factor, 4),
                "calendar_date": start.date().isoformat(),
                "device_source": attrs.get("sourceName", "")},
    )


def _physiology(attrs: dict[str, str]) -> RawSourceRecord | None:
    metric = attrs.get("type")
    if metric == "HKQuantityTypeIdentifierRestingHeartRate" and attrs.get("unit") == "count/min":
        kind, key = "heart-rate", "resting_hr"
    elif (metric == "HKQuantityTypeIdentifierHeartRateVariabilitySDNN"
          and attrs.get("unit") == "ms"):
        # Apple Health SDNN samples are not necessarily overnight averages.
        kind, key = "hrv-sample", "sdnn_ms"
    else:
        return None
    start = _date(attrs["startDate"])
    value = float(attrs["value"])
    if value <= 0:
        return None
    return RawSourceRecord(
        source=SOURCE, kind=kind,
        source_id=attrs.get("uuid") or f"{kind}:{start.isoformat()}:{value}",
        occurred_at=start,
        payload={key: value, "calendar_date": start.date().isoformat(),
                 "device_source": attrs.get("sourceName", "")},
    )


def _merge_seconds(intervals: list[tuple[datetime, datetime]]) -> float:
    seconds = 0.0
    previous_end: datetime | None = None
    for start, end in sorted(intervals):
        if previous_end is None or start > previous_end:
            seconds += (end - start).total_seconds()
            previous_end = end
        elif end > previous_end:
            seconds += (end - previous_end).total_seconds()
            previous_end = end
    return seconds


def read_apple_health(path: Path) -> SyncBatch:
    """Import workouts, body mass and merged asleep intervals from an official export."""
    if path.suffix.lower() == ".zip":
        with ZipFile(path) as archive:
            candidates = [item for item in archive.infolist()
                          if Path(item.filename).name == "export.xml"]
            if len(candidates) != 1:
                raise ValueError("ZIP must contain one Apple Health export.xml")
            if candidates[0].file_size > MAX_XML_BYTES:
                raise ValueError("Apple Health export exceeds supported size")
            with archive.open(candidates[0]) as stream:
                return _parse(stream)
    if path.stat().st_size > MAX_XML_BYTES:
        raise ValueError("Apple Health export exceeds supported size")
    with path.open("rb") as stream:
        return _parse(stream)


def _parse(stream: object) -> SyncBatch:
    # Export XML is streamed so a multi-year health history does not load at once.
    context = ElementTree.iterparse(stream, events=("start", "end"))  # type: ignore[arg-type]
    first_event, root = next(context)
    if first_event != "start" or root.tag != "HealthData":
        raise ValueError("not an Apple Health export")
    depth = 1
    records: list[RawSourceRecord] = []
    sleeps: dict[str, list[tuple[datetime, datetime]]] = defaultdict(list)
    sleep_end: dict[str, datetime] = {}
    count = 0
    for event, element in context:
        if event == "start":
            depth += 1
            continue
        if depth == 2:
            count += 1
            if count > MAX_RECORDS:
                raise ValueError("Apple Health export exceeds supported record count")
            attrs = element.attrib
            if element.tag == "Workout":
                records.append(_workout(element))
            elif element.tag == "Record":
                weight = _weight(attrs)
                if weight is not None:
                    records.append(weight)
                elif physiology := _physiology(attrs):
                    records.append(physiology)
                elif (attrs.get("type") == "HKCategoryTypeIdentifierSleepAnalysis"
                      and attrs.get("value") in SLEEP_TYPES):
                    start, end = _date(attrs["startDate"]), _date(attrs["endDate"])
                    if end > start:
                        day = end.date().isoformat()
                        sleeps[day].append((start, end))
                        sleep_end[day] = max(end, sleep_end.get(day, end))
            element.clear()
            root.clear()
        depth -= 1
    for day, intervals in sleeps.items():
        seconds = _merge_seconds(intervals)
        if seconds > 0:
            records.append(RawSourceRecord(
                source=SOURCE, kind="sleep", source_id=day,
                occurred_at=sleep_end[day],
                payload={"calendar_date": day, "sleep_seconds": seconds,
                         "sleep_source": "apple-health-export"},
            ))
    return SyncBatch(tuple(records), next_cursor=None)
