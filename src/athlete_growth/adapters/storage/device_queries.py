"""Atomic record ingestion and a bounded per-source private query status."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

from athlete_growth.adapters.storage.sqlite_records import SQLiteRecordStore
from athlete_growth.application.ingest import IngestionService
from athlete_growth.ports.data_source import SyncBatch, SyncWindow


class SQLiteDeviceQueryWriter:
    def __init__(self, *, athlete_id: str, store: SQLiteRecordStore, raw_dir: Path,
                 timezone_name: str) -> None:
        self.athlete_id = athlete_id
        self.store = store
        self.raw_dir = raw_dir
        self.ingestion = IngestionService(
            athlete_id=athlete_id, store=store, raw_dir=raw_dir,
            timezone_name=timezone_name,
        )
        with closing(sqlite3.connect(store.database_file)) as connection, connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS device_query_status (
                    athlete_id TEXT NOT NULL, source TEXT NOT NULL,
                    summary_json TEXT NOT NULL, last_success_at TEXT,
                    PRIMARY KEY (athlete_id, source)
                )
            """)

    def _save(self, connection: sqlite3.Connection, summary: dict[str, object]) -> None:
        connection.execute("""
            INSERT INTO device_query_status VALUES (?, ?, ?, ?)
            ON CONFLICT(athlete_id, source) DO UPDATE SET
                summary_json=excluded.summary_json,
                last_success_at=COALESCE(excluded.last_success_at,
                    device_query_status.last_success_at)
        """, (self.athlete_id, summary["source"], json.dumps(summary),
              summary["queried_at"] if summary["status"] == "completed" else None))

    def persist(self, batch: SyncBatch, *, source: str, window: SyncWindow,
                at: datetime) -> dict[str, object]:
        self.raw_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            with (
                TemporaryDirectory(prefix=".query-staging-", dir=self.raw_dir) as staging,
                closing(sqlite3.connect(self.store.database_file)) as connection,
                connection,
            ):
                connection.row_factory = sqlite3.Row
                connection.execute("BEGIN IMMEDIATE")
                result = self.ingestion.ingest(
                    # Explicit query must not move the background sync cursor.
                    SyncBatch(batch.records), connection=connection,
                    raw_staging_dir=Path(staging),
                )
                summary: dict[str, object] = {
                    "source": source, "status": "completed", "persisted": True,
                    "start_date": window.start.isoformat(), "end_date": window.end.isoformat(),
                    "queried_at": at.isoformat(), "queried_records": len(batch.records),
                    "inserted": result.inserted, "updated": result.updated,
                    "duplicates": result.duplicates,
                    "affected_dates": [day.isoformat() for day in result.affected_dates],
                    "analysis_status": "available_on_request",
                    "notifications_generated": False,
                }
                self._save(connection, summary)
                self.ingestion.promote_raw_files(result)
            return summary
        except sqlite3.Error as exc:
            raise RuntimeError("private device query transaction failed") from exc

    def record_failure(self, *, source: str, window: SyncWindow, at: datetime) -> None:
        with closing(sqlite3.connect(self.store.database_file)) as connection, connection:
            self._save(connection, {
                "source": source, "status": "unavailable_or_invalid", "persisted": False,
                "start_date": window.start.isoformat(), "end_date": window.end.isoformat(),
                "queried_at": at.isoformat(),
            })

    def statuses(self) -> dict[str, dict[str, object]]:
        with closing(sqlite3.connect(self.store.database_file)) as connection:
            rows = connection.execute(
                "SELECT source, summary_json, last_success_at FROM device_query_status "
                "WHERE athlete_id = ?", (self.athlete_id,),
            ).fetchall()
        return {source: {**json.loads(summary), "last_success_at": success}
                for source, summary, success in rows}
