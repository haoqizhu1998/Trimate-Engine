"""Record operations used by ingestion. The adapter owns the transaction handle."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Protocol

from athlete_growth.domain.records import CanonicalRecord
from athlete_growth.ports.repositories import CanonicalRecordRepository


@dataclass(frozen=True, slots=True)
class IngestionResult:
    inserted: int
    updated: int
    retired: int
    duplicates: int
    raw_files: int
    changed_record_ids: tuple[str, ...] = ()
    affected_dates: tuple[date, ...] = ()
    staged_raw_files: tuple[tuple[Path, Path], ...] = field(
        default=(),
        repr=False,
        compare=False,
    )

    @property
    def has_changes(self) -> bool:
        # A newly received duplicate may add a previously unseen device score.
        return (self.inserted > 0 or self.updated > 0 or self.retired > 0
                or bool(self.changed_record_ids))


class IngestionStore[Tx](Protocol):
    """Apply corrections, retirements and cursor updates in an optional borrowed transaction."""

    def save(self, record: CanonicalRecord, *, connection: Tx | None = ...) -> bool: ...
    def correct(
        self, original_id: str, replacement: CanonicalRecord, *, connection: Tx | None = ...
    ) -> None: ...
    def retire(self, record_id: str, *, connection: Tx | None = ...) -> None: ...
    def list_current(
        self,
        athlete_id: str,
        *,
        kind: str | None = ...,
        start: datetime | None = ...,
        end: datetime | None = ...,
        connection: Tx | None = ...,
    ) -> list[CanonicalRecord]: ...
    def get_cursor(
        self, athlete_id: str, source: str, *, connection: Tx | None = ...
    ) -> str | None: ...
    def set_cursor(
        self,
        athlete_id: str,
        source: str,
        cursor: str,
        updated_at: datetime,
        *,
        connection: Tx | None = ...,
    ) -> None: ...


class SyncRecordStore[Tx](IngestionStore[Tx], CanonicalRecordRepository, Protocol):
    """The automatic loop must read its projection in the same local database transaction."""

    @property
    def database_file(self) -> Path: ...

    def list_current_ids(
        self, athlete_id: str, *, connection: Tx | None = ...
    ) -> tuple[str, ...]: ...
