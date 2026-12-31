"""Read-only grouping of independent activity recordings. Never rewrite a source row."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, timedelta

from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.domain.sports import normalize_sport

# Product tolerances. All four constraints must agree, including the sport.
START_TOLERANCE = timedelta(seconds=15)


@dataclass(frozen=True, slots=True)
class _ActivityView(CanonicalRecord):
    """The primary row remains directly addressable, as do its immutable source rows."""

    recordings: tuple[CanonicalRecord, ...] = ()


def recordings(row: CanonicalRecord) -> tuple[CanonicalRecord, ...]:
    return row.recordings if isinstance(row, _ActivityView) else (row,)


def _positive(row: CanonicalRecord, key: str) -> float | None:
    value = row.data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if 0 < value < math.inf else None


def _compatible(a: CanonicalRecord, b: CanonicalRecord) -> bool:
    if a.athlete_id != b.athlete_id or a.quality_flags or b.quality_flags:
        return False
    if len(a.evidence) != 1 or len(b.evidence) != 1:
        return False
    if a.evidence[0].source == b.evidence[0].source:
        return False
    sport = normalize_sport(a.data.get("sport"))
    if sport == "other" or sport != normalize_sport(b.data.get("sport")):
        return False
    # Distinct discipline subtypes can share a normalized planning sport.
    subtypes = (
        ("treadmill_running", "indoor_running", "indoor_cycling", "virtual_ride"),
        ("road_running", "road_cycling", "road_biking", "trail_running", "mountain_biking"),
        ("open_water_swimming",),
        ("lap_swimming", "pool_swimming"),
        ("brick", "brick_workout", "bike_run_brick"),
        ("triathlon", "multisport"),
    )
    venues = {
        i for i, group in enumerate(subtypes) for row in (a, b)
        if row.data.get("sport") in group
    }
    if len(venues) > 1:
        return False
    for key in ("leg", "leg_index", "leg_sport", "segment_sport", "discipline", "sub_sport"):
        if a.data.get(key) != b.data.get(key):
            return False
    for key in ("route_id", "indoor", "pool_length_m", "open_water", "session_type"):
        left, right = a.data.get(key), b.data.get(key)
        if left is not None and right is not None and left != right:
            return False
    gap = (b.occurred_at.astimezone(UTC) - a.occurred_at.astimezone(UTC)).total_seconds()
    for field, cap in (("duration_min", 1), ("distance_m", 200)):
        x, y = _positive(a, field), _positive(b, field)
        if not x or not y or abs(x - y) > min(cap, max(x, y) * 0.02):
            return False
        if field == "duration_min" and gap > min(x, y) * 60 * 0.2:
            return False
    return True


def _priority(row: CanonicalRecord) -> tuple:
    # Earliest start anchors the entire session to one local day across midnight.
    return (
        row.occurred_at.astimezone(UTC),
        row.data.get("detail_status") != "complete",
        not row.data.get("laps"),
        row.data.get("training_load") is None,
        row.evidence[0].source,
        row.record_id,
    )


def _view(group: list[CanonicalRecord]) -> CanonicalRecord:
    members = tuple(sorted(group, key=_priority))
    first = members[0]
    return _ActivityView(
        record_id=first.record_id, athlete_id=first.athlete_id, kind=first.kind,
        occurred_at=first.occurred_at, data=first.data,
        evidence=tuple(item.evidence[0] for item in members),
        quality_flags=first.quality_flags, schema_version=first.schema_version,
        supersedes_id=first.supersedes_id, created_at=first.created_at, recordings=members,
    )


def project_activities(records: list[CanonicalRecord]) -> list[CanonicalRecord]:
    """Collapse only fully agreeing, unambiguous groups. Preserve all other record kinds."""
    ordered = sorted(records, key=lambda r: (r.occurred_at.astimezone(UTC), r.record_id))
    activities = [r for r in ordered if r.kind == "activity" and len(r.evidence) == 1]
    neighbors: dict[str, set[str]] = {}
    start = 0
    for index, right in enumerate(activities):
        at = right.occurred_at.astimezone(UTC)
        while (start < index
               and at - activities[start].occurred_at.astimezone(UTC) > START_TOLERANCE):
            start += 1
        for i in range(start, index):
            left = activities[i]
            if _compatible(left, right):
                x, y = left.record_id, right.record_id
                neighbors.setdefault(x, {x}).add(y)
                neighbors.setdefault(y, {y}).add(x)
    if not neighbors:
        return ordered

    # A~B and B~C is insufficient to join even two if A and C disagree.
    indexed = {r.record_id: r for r in activities}
    consumed: set[str] = set()
    result = []
    for row in ordered:
        key = row.record_id
        if key in consumed:
            continue
        members = neighbors.get(key)
        if members and all(neighbors[k] == members for k in members):
            result.append(_view([indexed[k] for k in members]))
            consumed.update(members)
        else:
            result.append(row)
    return sorted(result, key=lambda r: (r.occurred_at.astimezone(UTC), r.record_id))
