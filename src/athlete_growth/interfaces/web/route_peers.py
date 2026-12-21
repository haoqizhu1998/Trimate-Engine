"""Conservative running route comparisons over one immutable private map snapshot."""

from __future__ import annotations

import math
from datetime import date
from statistics import median
from typing import Any, TypeGuard

from athlete_growth.interfaces.web.tracks import TrackIndex

type _Point = tuple[float, float]
type _Row = dict[str, Any]

# These are local display heuristics, not an estimate of road overlap or confidence.
_MIN_DISTANCE = 800
_METRES_PER_DEGREE = 111_195
_MAX_ENDPOINT_GAP = 100


def _positive(value: object) -> TypeGuard[float | int]:
    return (isinstance(value, (float, int)) and not isinstance(value, bool)
            and 0 < value < 50_000_000)


def _coord(raw: object) -> _Point | None:
    if not isinstance(raw, (list, tuple)) or len(raw) != 2:
        return None
    x, y = raw
    if (type(x) not in (int, float) or type(y) not in (int, float)
            or not -180 <= x <= 180 or not -84 <= y <= 84 or x == y == 0):
        return None
    return x, y


def _ends(run: _Row) -> tuple[_Point, _Point] | None:
    segments = run.get("segments")
    if not (isinstance(segments, list) and segments
            and isinstance(segments[0], list) and segments[0]
            and isinstance(segments[-1], list) and segments[-1]):
        return None
    a, b = _coord(segments[0][0]), _coord(segments[-1][-1])
    return (a, b) if a and b else None


def _project(p: _Point, origin: _Point, sx: float) -> _Point:
    # Use a common local tangent plane for both routes. No spatial translation,
    # rotation or global best-fit transform that could mask different streets.
    return ((p[0] - origin[0]) * sx, (p[1] - origin[1]) * _METRES_PER_DEGREE)


def _resample(run: _Row, origin: _Point, sx: float, count: int) -> list[_Point]:
    """Interpolate at equal fractions of *observed* length, never across a gap."""
    length = run.get("distance_m")
    if not _positive(length) or length < _MIN_DISTANCE:
        return []
    edges: list[tuple[float, float, _Point, _Point]] = []
    travelled = gaps = 0.0
    last = None
    for line in run["segments"]:
        if not isinstance(line, list) or len(line) < 2:
            return []
        for index, raw in enumerate(line):
            coord = _coord(raw)
            if coord is None:
                return []
            point = _project(coord, origin, sx)
            if last is not None:
                delta = math.dist(point, last)
                if not index:
                    if delta > 45:
                        return []
                    gaps += delta
                elif delta > 160:
                    return []
                elif delta > 0:
                    edges.append((travelled, travelled + delta, last, point))
                    travelled += delta
            last = point
    if (gaps > .03 * length or not .9 <= travelled / length <= 1.1
            or len(edges) < 18 or travelled / len(edges) > 60):
        return []
    result = []
    j = 0
    for i in range(count + 1):
        target = travelled * (i / count)
        while j + 1 < len(edges) and edges[j][1] < target:
            j += 1
        start, end, (x, y), (u, v) = edges[j]
        frac = (target - start) / (end - start)
        result.append((x + frac * (u - x), y + frac * (v - y)))
    return result


def _heading_agreement(a: list[_Point], b: list[_Point], span: int) -> float:
    same = measured = 0
    for i in range(span, len(a) - span):
        ax, ay = a[i - span]
        bx, by = b[i - span]
        ax, ay = a[i + span][0] - ax, a[i + span][1] - ay
        bx, by = b[i + span][0] - bx, b[i + span][1] - by
        da, db = math.hypot(ax, ay), math.hypot(bx, by)
        # Skip turns with a very short chord, and reject ambiguous traces.
        if min(da, db) < 25:
            continue
        measured += 1
        if ax * bx + ay * by >= .5 * da * db:
            same += 1
    return same / measured if measured >= .6 * (len(a) - 2 * span) else 0


def _day(row: _Row) -> date | None:
    try:
        return date.fromisoformat(row["date"])
    except (KeyError, TypeError, ValueError):
        return None


def compare(tracks: TrackIndex, record_id: str) -> dict[str, Any]:
    """Return only earlier record references and descriptive alignment figures."""
    runs = tracks.snapshot()["runs"]
    current = next((r for r in runs if r.get("id") == record_id), None)
    if current is None:
        return {"status": "no_gps", "matches": [], "prior_count": 0}
    endpoints, day = _ends(current), _day(current)
    length = current.get("distance_m")
    insufficient = {"status": "insufficient_gps", "matches": [], "prior_count": 0}
    if not endpoints or not day or not _positive(length) or length < _MIN_DISTANCE:
        return insufficient
    first, last = endpoints
    sx = _METRES_PER_DEGREE * math.cos(math.radians(first[1]))
    count = min(1000, max(100, math.ceil(length / 40)))
    reference = _resample(current, first, sx, count)
    if not reference:
        return insufficient
    span = max(1, round(35 * count / length))
    matches: list[_Row] = []
    prior = 0
    seen = {record_id}
    # TrackIndex orders by activity start. Walk newest first to break ties.
    for run in reversed(runs):
        key = run.get("id")
        if not isinstance(key, str) or not key or key in seen:
            continue
        when = _day(run)
        if not when or when >= day:
            continue
        seen.add(key)
        prior += 1
        distance = run.get("distance_m")
        if not _positive(distance) or abs(distance - length) > .06 * length:
            continue
        ends = _ends(run)
        if not ends or any(
            math.hypot(*_project(p, q, sx)) > _MAX_ENDPOINT_GAP
            for p, q in zip(ends, (first, last), strict=True)
        ):
            continue
        other = _resample(run, first, sx, count)
        if not other:
            continue
        errors = [math.dist(a, b) for a, b in zip(reference, other, strict=True)]
        near = sum(x <= 60 for x in errors) / len(errors)
        offset = median(errors)
        if near < .9 or offset > 35 or max(errors) > 200:
            continue
        direction = _heading_agreement(reference, other, span)
        if direction < .9:
            continue
        matches.append({
            "id": key,
            "near_percent": round(100 * near, 1),
            "median_offset_m": round(offset, 1),
            "direction_percent": round(100 * direction, 1),
        })
    matches.sort(key=lambda m: (-m["near_percent"], m["median_offset_m"], -m["direction_percent"]))
    return {
        "status": "matched" if matches else "no_matches",
        "prior_count": prior, "matches": matches,
    }
