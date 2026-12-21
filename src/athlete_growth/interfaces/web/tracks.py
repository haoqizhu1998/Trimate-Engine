"""Read-only projection for the two Web maps. Coordinate caches stay in memory."""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import stat
import struct
import threading
import zipfile
import zlib
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import fitdecode

from athlete_growth.adapters.garmin_fit_context import MAX_FIT_BYTES, MAX_TRACE_POINTS
from athlete_growth.adapters.storage import ProfileRegistry
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.interfaces.web.records import _display_sport, _number, _snapshot

type _Point = tuple[float, float, float | None]  # longitude, latitude, seconds
type _Segments = list[list[list[float]]]
type _File = tuple[Path, int, int, int]  # path, inode, size, mtime_ns

_NON_GEOGRAPHIC_RUNS = {"indoor_running", "virtual_run", "treadmill_running"}


def _point(lon: object, lat: object, when: float | None) -> _Point | None:
    if (isinstance(lon, bool) or isinstance(lat, bool)
            or not isinstance(lon, (float, int)) or not isinstance(lat, (float, int))
            or not -180 <= lon <= 180 or not -90 <= lat <= 90 or (lon == lat == 0)):
        return None
    return lon, lat, when


def _details(payload: bytes) -> Iterator[_Point | None]:
    # The China connector stores the entire activity response by raw evidence hash.
    document = json.loads(payload)
    sections = document.get("_activity_sections") if isinstance(document, dict) else None
    details = sections.get("details") if isinstance(sections, dict) else None
    if not isinstance(details, dict):
        return
    fields, rows = details.get("metricDescriptors"), details.get("activityDetailMetrics")
    if not isinstance(fields, list) or not isinstance(rows, list):
        return
    indices: dict[str, int] = {}
    for i, field in enumerate(fields):
        if isinstance(field, dict) and isinstance(field.get("key"), str):
            position = field.get("metricsIndex", i)
            if type(position) is int and position >= 0:
                indices[field["key"]] = position
    if "directLongitude" not in indices or "directLatitude" not in indices:
        return
    x, y, t = indices["directLongitude"], indices["directLatitude"], indices.get("directTimestamp")
    needed = max(x, y)
    for row in rows[:MAX_TRACE_POINTS]:
        values = row.get("metrics") if isinstance(row, dict) else None
        if not isinstance(values, list) or len(values) <= needed:
            yield None
            continue
        stamp = _number(values[t]) if t is not None and t < len(values) else None
        yield _point(values[x], values[y], stamp / 1000 if stamp is not None else None)


def _fit(payload: bytes) -> Iterator[_Point | None]:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        files = [f for f in archive.infolist() if f.filename.lower().endswith(".fit")]
        if len(files) != 1 or files[0].file_size > MAX_FIT_BYTES:
            return
        with archive.open(files[0]) as stream:
            content = stream.read(MAX_FIT_BYTES + 1)
    if len(content) > MAX_FIT_BYTES:
        return
    active = True
    count = 0
    with fitdecode.FitReader(io.BytesIO(content)) as reader:
        for frame in reader:
            if not isinstance(frame, fitdecode.FitDataMessage):
                continue
            if frame.name not in ("record", "event"):
                continue
            fields = {field.name: field.value for field in frame.fields}
            if frame.name == "event":
                if fields.get("event") in ("timer", 0):
                    mode = fields.get("event_type")
                    if mode in ("start", 0):
                        active = True
                    elif mode in (
                        "stop", "stop_all", "stop_disable", "stop_disable_all", 1, 4, 8, 9,
                    ):
                        active = False
                        yield None
                continue
            if not active:
                continue
            count += 1
            if count > MAX_TRACE_POINTS:
                break
            lon, lat = fields.get("position_long"), fields.get("position_lat")
            if type(lon) is not int or type(lat) is not int or 0x7FFFFFFF in (lon, lat):
                yield None
                continue
            stamp = fields.get("timestamp")
            yield _point(lon * 180 / 2**31, lat * 180 / 2**31,
                         stamp.timestamp() if isinstance(stamp, datetime) else None)


def _metres(a: _Point, b: _Point) -> float:
    # Local approximation only for short, consecutive observations on a run.
    return 111_195 * math.hypot((a[0] - b[0]) * math.cos(math.radians(a[1])), a[1] - b[1])


def _segments(samples: Iterable[_Point | None]) -> _Segments:
    """Never draw through pauses, dropouts, clock reversals or GPS jumps."""
    result: _Segments = []
    part: list[_Point] = []
    last: _Point | None = None

    def finish() -> None:
        if part and last is not None and _metres(part[-1], last) >= 1:
            part.append(last)
        if len(part) >= 2:
            result.append([[round(x, 6), round(y, 6)] for x, y, _ in part])
        part.clear()

    for point in samples:
        if last is not None and point is not None:
            if point == last:
                continue
            elapsed = point[2] - last[2] if point[2] is not None and last[2] is not None else None
            delta = _metres(last, point)
            if delta > 150 or (elapsed is not None and
                               (not 0 < elapsed <= 30 or delta > max(20, elapsed * 12))):
                finish()
        if point is None:
            finish()
        elif not part or _metres(part[-1], point) >= 7:
            part.append(point)
        last = point
    finish()
    return result


def _decode(path: Path) -> _Segments:
    try:
        size = path.stat().st_size
        if not 0 < size <= MAX_FIT_BYTES or path.resolve() != path:
            return []
        with path.open("rb") as file:
            payload = file.read(size + 1)
        if len(payload) != size or hashlib.sha256(payload).hexdigest() != path.stem:
            return []
        return _segments(_details(payload) if path.suffix == ".json" else _fit(payload))
    except (OSError, ValueError, TypeError, OverflowError, RuntimeError, EOFError, LookupError,
            struct.error, zlib.error, zipfile.BadZipFile, fitdecode.FitError):
        return []


def _paths(raw: Path, record: CanonicalRecord) -> Iterator[Path]:
    digest = record.data.get("original_fit_zip_sha256")
    for ref in record.evidence:
        if ref.source not in ("garmin-cn", "garmin-global"):
            continue
        base = raw / ref.source
        if ref.raw_hash and ref.source == "garmin-cn":
            yield base / ref.raw_hash[:2] / f"{ref.raw_hash}.json"
        if isinstance(digest, str) and re.fullmatch("[0-9a-f]{64}", digest):
            yield base / "assets" / digest[:2] / f"{digest}.zip"


def _files(paths: tuple[Path, ...]) -> Iterator[_File]:
    for path in paths:
        try:
            info = path.stat(follow_symlinks=False)
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode) and 0 < info.st_size <= MAX_FIT_BYTES:
            yield path, info.st_ino, info.st_size, info.st_mtime_ns


@dataclass(frozen=True)
class _Run:
    id: str
    when: datetime
    distance_m: float | None
    paths: tuple[Path, ...]


class TrackIndex:
    """Watch immutable current records, including evidence published after a sync commit."""

    def __init__(self, home: Path):
        self.home = home.expanduser().resolve()
        self.owner = ProfileRegistry(self.home / "config.toml").default_profile_id()
        self._index_lock = threading.Lock()
        self._decode_lock = threading.Lock()
        self._records: dict[str, _Run | None] = {}
        self._cache: dict[_File, _Segments] = {}
        self._response: dict[str, Any] = {}

    def _scan(self) -> tuple[str, str, list[tuple[_Run, str, tuple[_File, ...]]]]:
        # Do not hold SQLite open while reading originals or decoding FIT files.
        current: dict[str, _Run | None] = {}
        with self._index_lock, _snapshot(self.home) as store:
            if store.owner != self.owner:
                raise RuntimeError("default profile changed")
            zone = store.zone
            today = store.now.astimezone(zone).date().isoformat()
            if "canonical_records" in store.tables:
                rows = store.db.execute(
                    "SELECT record_id, occurred_at FROM canonical_records "
                    "WHERE athlete_id=? AND kind='activity' AND is_current=1", (store.owner,),
                )
                for rid, stamp in rows:
                    if rid in self._records:
                        current[rid] = self._records[rid]
                        continue
                    if datetime.fromisoformat(stamp) > store.now:
                        continue
                    row = store.get_current(store.owner, rid, kind="activity")
                    current[rid] = None
                    if row is None:
                        continue
                    sport, key = _display_sport(row.data.get("sport"))
                    if sport != "running":
                        continue
                    # Indoor and virtual distances count, but their coordinates
                    # cannot establish real-world visits, including in FIT files.
                    current[rid] = _Run(
                        rid, row.occurred_at, _number(row.data.get("distance_m")),
                        () if key in _NON_GEOGRAPHIC_RUNS else tuple(_paths(store.layout.raw, row)),
                    )
            self._records = current
        runs = sorted((r for r in current.values() if r), key=lambda r: (r.when, r.id))
        items = [(r, r.when.astimezone(zone).date().isoformat(), tuple(_files(r.paths)))
                 for r in runs]
        version = hashlib.sha256(f"{today}/{zone}".encode())
        for run, _, files in items:
            version.update(run.id.encode())
            for path, inode, size, changed in files:
                version.update(f"/{path.stem}:{inode}:{size}:{changed}".encode())
        return version.hexdigest(), today, items

    def version(self) -> str:
        """Cheap polling without opening GPS files or waiting for a first decode."""
        return self._scan()[0]

    def snapshot(self) -> dict[str, Any]:
        with self._decode_lock:
            version, today, items = self._scan()
            if self._response.get("version") == version:
                return self._response
            runs = []
            active: dict[_File, _Segments] = {}
            counts = Counter(day for _, day, _ in items)
            distances: dict[str, float | None] = dict.fromkeys(counts)
            for run, day, files in items:
                if run.distance_m is not None:
                    distances[day] = (distances[day] or 0) + run.distance_m
                for entry in files:
                    if entry not in self._cache:
                        self._cache[entry] = _decode(entry[0])
                    segments = active[entry] = self._cache[entry]
                    if segments:
                        runs.append({"id": run.id, "date": day, "distance_m": run.distance_m,
                                     "segments": segments})
                        break
            self._cache = active
            self._response = {
                "version": version, "start": min(counts, default=today), "end": today,
                "total": len(items), "daily_counts": dict(counts), "daily_distance_m": distances,
                "runs": runs,
            }
            return self._response
