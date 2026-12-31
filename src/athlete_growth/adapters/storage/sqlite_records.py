"""SQLite persistence for canonical records."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from athlete_growth.domain.activity_matching import START_TOLERANCE, project_activities
from athlete_growth.domain.records import CanonicalRecord, EvidenceRef


def _utc_bound(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.utcoffset() is None:
        raise ValueError("record time bounds must be timezone-aware")
    return value.astimezone(UTC)


class SQLiteRecordStore:
    """Profile-local store for versioned canonical records."""

    def __init__(self, database_file: Path) -> None:
        self.database_file = database_file
        database_file.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(database_file.parent, 0o700)
        self._migrate()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_file)
        connection.row_factory = sqlite3.Row
        return connection

    @contextmanager
    def _connection(self):
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @contextmanager
    def _borrow_connection(
        self,
        connection: sqlite3.Connection | None,
    ) -> Iterator[sqlite3.Connection]:
        """Use a caller-owned transaction or open and commit a local one."""

        if connection is not None:
            yield connection
            return
        with self._connection() as owned:
            yield owned

    def _migrate(self) -> None:
        with self._connection() as connection:
            connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS canonical_records (
                    record_id TEXT PRIMARY KEY,
                    athlete_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    occurred_at TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    evidence_json TEXT NOT NULL,
                    quality_flags_json TEXT NOT NULL,
                    schema_version INTEGER NOT NULL,
                    supersedes_id TEXT,
                    created_at TEXT NOT NULL,
                    is_current INTEGER NOT NULL DEFAULT 1
                        CHECK (is_current IN (0, 1))
                );
                CREATE INDEX IF NOT EXISTS idx_canonical_current
                    ON canonical_records(athlete_id, kind, occurred_at, is_current);

                CREATE TABLE IF NOT EXISTS sync_cursors (
                    athlete_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    cursor TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (athlete_id, source)
                );
                """
            )
        os.chmod(self.database_file, 0o600)

    def save(
        self,
        record: CanonicalRecord,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> bool:
        with self._borrow_connection(connection) as active_connection:
            cursor = active_connection.execute(
                """
                INSERT OR IGNORE INTO canonical_records (
                    record_id, athlete_id, kind, occurred_at, data_json,
                    evidence_json, quality_flags_json, schema_version,
                    supersedes_id, created_at, is_current
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                self._serialize(record),
            )
            return cursor.rowcount == 1

    def replace_singleton(
        self,
        athlete_id: str,
        kind: str,
        expected_record_id: str | None,
        replacement: CanonicalRecord,
        *,
        expected_projection: tuple[str, ...] | None = None,
    ) -> CanonicalRecord:
        """Compare and replace one profile-local projection without losing history."""
        if replacement.athlete_id != athlete_id or replacement.kind != kind:
            raise ValueError("replacement does not match profile and kind")
        if replacement.supersedes_id != expected_record_id:
            raise ValueError("replacement does not identify the prior record")
        connection = self._connect()
        try:
            connection.execute("BEGIN IMMEDIATE")
            if expected_projection is not None and expected_projection != self.list_current_ids(
                athlete_id, connection=connection,
            ):
                raise ValueError("season evidence changed")
            rows = connection.execute(
                "SELECT record_id FROM canonical_records WHERE athlete_id = ? "
                "AND kind = ? AND is_current = 1",
                (athlete_id, kind),
            ).fetchall()
            current_ids = [str(row["record_id"]) for row in rows]
            if current_ids != ([expected_record_id] if expected_record_id else []):
                raise ValueError("training preferences changed; preview them again")
            if expected_record_id is not None:
                self.retire(expected_record_id, connection=connection)
            if not self.save(replacement, connection=connection):
                raise ValueError("training preference version already exists")
            connection.commit()
            return replacement
        except Exception:
            connection.rollback()
            raise
        finally:
            connection.close()

    def correct(
        self,
        original_id: str,
        replacement: CanonicalRecord,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        if replacement.supersedes_id != original_id:
            raise ValueError("replacement must identify the record it supersedes")
        with self._borrow_connection(connection) as active_connection:
            updated = active_connection.execute(
                "UPDATE canonical_records SET is_current = 0 WHERE record_id = ?",
                (original_id,),
            )
            if updated.rowcount != 1:
                raise KeyError(original_id)
            active_connection.execute(
                """
                INSERT INTO canonical_records (
                    record_id, athlete_id, kind, occurred_at, data_json,
                    evidence_json, quality_flags_json, schema_version,
                    supersedes_id, created_at, is_current
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)
                """,
                self._serialize(replacement),
            )

    def retire(
        self,
        record_id: str,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        """Keep a record as history while removing it from current projections."""
        with self._borrow_connection(connection) as active_connection:
            updated = active_connection.execute(
                "UPDATE canonical_records SET is_current = 0 "
                "WHERE record_id = ? AND is_current = 1",
                (record_id,),
            )
            if updated.rowcount != 1:
                raise KeyError(record_id)

    def get(
        self,
        record_id: str,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> CanonicalRecord | None:
        with self._borrow_connection(connection) as active_connection:
            row = active_connection.execute(
                "SELECT * FROM canonical_records WHERE record_id = ?", (record_id,)
            ).fetchone()
        return self._deserialize(row) if row is not None else None

    def get_current(
        self, athlete_id: str, record_id: str, *, kind: str
    ) -> CanonicalRecord | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM canonical_records "
                "WHERE record_id = ? AND athlete_id = ? AND kind = ? AND is_current = 1",
                (record_id, athlete_id, kind),
            ).fetchone()
            if row is None:
                return None
            target = self._deserialize(row)
            if kind != "activity" or len(target.evidence) != 1 or target.quality_flags:
                return target
            # Fetch only owned neighbors that could affect this one source's
            # membership. Two tolerances include any conflicting third watch.
            at = target.occurred_at.astimezone(UTC)
            group = self._list_records(
                athlete_id, kind=kind, selected=None, start=at,
                end=at + 2 * START_TOLERANCE, connection=connection,
            )
            return next((item for item in group if item.record_id == record_id), None)

    def list_current(
        self,
        athlete_id: str,
        *,
        kind: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[CanonicalRecord]:
        return self._list_records(
            athlete_id, kind=kind, selected=None, start=start, end=end, connection=connection,
        )

    def list_current_ids(
        self,
        athlete_id: str,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> tuple[str, ...]:
        """Watermark all source versions, including secondary recordings for replay."""

        with self._borrow_connection(connection) as active_connection:
            rows = active_connection.execute(
                """
                SELECT record_id FROM canonical_records
                WHERE athlete_id = ? AND is_current = 1
                ORDER BY record_id
                """,
                (athlete_id,),
            ).fetchall()
        return tuple(row["record_id"] for row in rows)

    def list_by_ids(
        self,
        athlete_id: str,
        record_ids: tuple[str, ...],
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        connection: sqlite3.Connection | None = None,
    ) -> list[CanonicalRecord]:
        """Read exact historical versions from a durable projection watermark."""

        if not record_ids:
            return []
        return self._list_records(
            athlete_id, kind=None, selected=set(record_ids), start=start, end=end,
            connection=connection,
        )

    def _list_records(
        self,
        athlete_id: str,
        *,
        kind: str | None,
        selected: set[str] | None,
        start: datetime | None,
        end: datetime | None,
        connection: sqlite3.Connection | None,
    ) -> list[CanonicalRecord]:
        """Read an inclusive instant range, retaining each record's original offset."""
        clauses = ["athlete_id = ?"]
        parameters: list[object] = [athlete_id]
        if selected is None:
            clauses.append("is_current = 1")
        if kind is not None:
            clauses.append("kind = ?")
            parameters.append(kind)

        # Offsets can put an instant on either adjacent calendar date. Keep the
        # indexed text range coarse and compare precisely before parsing JSON.
        lower, upper = _utc_bound(start), _utc_bound(end)
        # A second recording can start just past midnight. Group before the lower
        # cutoff, never using later evidence than the requested upper instant.
        cutoff = lower
        if lower and lower.date() > date.min and kind in (None, "activity"):
            lower -= 2 * START_TOLERANCE
        if lower is not None and lower.date() > date.min:
            clauses.append("occurred_at >= ?")
            parameters.append((lower.date() - timedelta(days=1)).isoformat())
        if upper is not None and upper.date() < date.max - timedelta(days=1):
            clauses.append("occurred_at < ?")
            parameters.append((upper.date() + timedelta(days=2)).isoformat())
        query = "SELECT * FROM canonical_records WHERE " + " AND ".join(clauses)
        records: list[CanonicalRecord] = []
        with self._borrow_connection(connection) as active_connection:
            for row in active_connection.execute(query, parameters):
                if selected is not None and row["record_id"] not in selected:
                    continue
                stamp = datetime.fromisoformat(row["occurred_at"])
                if (lower is not None and stamp < lower) or (upper is not None and stamp > upper):
                    continue
                records.append(self._deserialize(row, occurred_at=stamp))
        if kind in (None, "activity"):
            return [
                item for item in project_activities(records)
                if cutoff is None or item.occurred_at.astimezone(UTC) >= cutoff
            ]
        records.sort(key=lambda record: (record.occurred_at.astimezone(UTC), record.record_id))
        return records

    def get_cursor(
        self,
        athlete_id: str,
        source: str,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> str | None:
        with self._borrow_connection(connection) as active_connection:
            row = active_connection.execute(
                "SELECT cursor FROM sync_cursors WHERE athlete_id = ? AND source = ?",
                (athlete_id, source),
            ).fetchone()
        return row["cursor"] if row else None

    def set_cursor(
        self,
        athlete_id: str,
        source: str,
        cursor: str,
        updated_at: datetime,
        *,
        connection: sqlite3.Connection | None = None,
    ) -> None:
        with self._borrow_connection(connection) as active_connection:
            active_connection.execute(
                """
                INSERT INTO sync_cursors(athlete_id, source, cursor, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(athlete_id, source) DO UPDATE SET
                    cursor = excluded.cursor,
                    updated_at = excluded.updated_at
                """,
                (athlete_id, source, cursor, updated_at.isoformat()),
            )

    @staticmethod
    def _serialize(record: CanonicalRecord) -> tuple[object, ...]:
        evidence = [
            {
                "source": item.source,
                "source_id": item.source_id,
                "captured_at": item.captured_at.isoformat(),
                "raw_hash": item.raw_hash,
            }
            for item in record.evidence
        ]
        return (
            record.record_id,
            record.athlete_id,
            record.kind,
            record.occurred_at.isoformat(),
            json.dumps(record.data, ensure_ascii=False, sort_keys=True),
            json.dumps(evidence, ensure_ascii=False, sort_keys=True),
            json.dumps(record.quality_flags, ensure_ascii=False),
            record.schema_version,
            record.supersedes_id,
            record.created_at.isoformat(),
        )

    @staticmethod
    def _deserialize(row: sqlite3.Row, *, occurred_at: datetime | None = None) -> CanonicalRecord:
        evidence = tuple(
            EvidenceRef(
                source=item["source"],
                source_id=item["source_id"],
                captured_at=datetime.fromisoformat(item["captured_at"]),
                raw_hash=item.get("raw_hash"),
            )
            for item in json.loads(row["evidence_json"])
        )
        return CanonicalRecord(
            record_id=row["record_id"],
            athlete_id=row["athlete_id"],
            kind=row["kind"],
            occurred_at=occurred_at or datetime.fromisoformat(row["occurred_at"]),
            data=json.loads(row["data_json"]),
            evidence=evidence,
            quality_flags=tuple(json.loads(row["quality_flags_json"])),
            schema_version=row["schema_version"],
            supersedes_id=row["supersedes_id"],
            created_at=datetime.fromisoformat(row["created_at"]),
        )
