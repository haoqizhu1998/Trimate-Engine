"""Resolve explicit activity links across corrections and new overlapping recordings."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime

from athlete_growth.application.analyze.load import declared_rpe, recorded_rpe
from athlete_growth.domain.activity_matching import project_activities, recordings
from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.ports.repositories import CanonicalRecordRepository, CurrentRecordLookup


def resolve_activity_ids(
    store: CanonicalRecordRepository, owner: str, ids: Iterable[str],
    activities: list[CanonicalRecord],
) -> dict[str, str]:
    """Map an old primary to exactly one current session, never by proximity."""
    current = {
        row.record_id: row for row in activities
        if row.athlete_id == owner and row.kind == "activity"
    }
    requested = set(ids)
    resolved = {rid: rid for rid in requested.intersection(current)}
    missing = requested - resolved.keys()
    if not missing or not current:
        return resolved
    by_source: dict[tuple[str, str], set[str]] = defaultdict(set)
    for row in current.values():
        for ref in row.evidence:
            by_source[ref.source, ref.source_id].add(row.record_id)
    for group in store.list_by_ids(owner, tuple(sorted(missing))):
        for old in recordings(group):
            if old.athlete_id != owner or old.kind != "activity" or not old.evidence:
                continue
            ref = old.evidence[0]
            matches = by_source[ref.source, ref.source_id]
            if len(matches) == 1:
                resolved[old.record_id] = next(iter(matches))
    return resolved


def current_activities(
    store: CanonicalRecordRepository, owner: str, *, start: datetime, end: datetime,
) -> list[CanonicalRecord]:
    """Inclusive, athlete-scoped observed sessions in UTC order, using current versions."""
    if start.utcoffset() is None or end.utcoffset() is None:
        raise ValueError("activity window must be timezone-aware")
    start, end = start.astimezone(UTC), end.astimezone(UTC)
    if start > end:
        raise ValueError("activity window is reversed")
    if isinstance(store, CurrentRecordLookup):
        rows = store.list_current(owner, kind="activity", start=start, end=end)
    else:
        rows = store.list_current(owner, kind="activity")
    owned = [
        row for row in rows
        if row.athlete_id == owner and row.kind == "activity"
        and row.occurred_at.astimezone(UTC) <= end
    ]
    return [
        row for row in project_activities(owned)
        if row.occurred_at.astimezone(UTC) >= start
    ]


def efforts(
    store: CanonicalRecordRepository, owner: str, activities: list[CanonicalRecord], end: datetime,
) -> dict[str, float]:
    """Only a unique, confirmed execution can supersede imported, explicit RPE."""
    if not activities:
        return {}
    result = {
        row.record_id: rating for row in activities
        if (rating := recorded_rpe(row)) is not None
    }
    first = min(row.occurred_at.astimezone(UTC) for row in activities)
    if isinstance(store, CurrentRecordLookup):
        records = store.list_current(owner, start=first, end=end)
    else:
        records = store.list_current(owner)
    entries = [
        row for row in records
        if row.kind.startswith("plan-execution:") and row.athlete_id == owner
        and first <= row.occurred_at.astimezone(UTC) <= end
        and row.data.get("status") in ("completed", "partial", "substituted")
        and isinstance(row.data.get("activity_id"), str)
    ]
    ids = resolve_activity_ids(
        store, owner, (str(row.data["activity_id"]) for row in entries), activities,
    )
    linked: dict[str, list[CanonicalRecord]] = defaultdict(list)
    for entry in entries:
        if rid := ids.get(str(entry.data["activity_id"])):
            linked[rid].append(entry)
    for row in activities:
        rid = row.record_id
        matches = linked[rid]
        if len(matches) > 1:
            result.pop(rid, None)
        elif (matches and not row.quality_flags and matches[0].occurred_at >= row.occurred_at
              and (value := declared_rpe(matches[0])) is not None):
            result[rid] = value
    return result
