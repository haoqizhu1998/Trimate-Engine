"""Operations consumed by the automatic training loop, independent of database driver."""

from __future__ import annotations

from collections.abc import Callable, Collection
from contextlib import AbstractContextManager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from athlete_growth.domain.automation import (
    AnalysisSnapshot,
    DataChangeSet,
    SyncRun,
    SyncSubscription,
    UserNotification,
)
from athlete_growth.domain.records import JsonValue
from athlete_growth.ports.ingestion import IngestionResult


class AutomationRepository[Tx](Protocol):
    """The lease fence, projection and change set must share one transaction."""

    @property
    def database_file(self) -> Path: ...

    def get_subscription(self, athlete_id: str, source: str) -> SyncSubscription | None: ...
    def claim_due(
        self,
        now: datetime,
        *,
        reason: str = ...,
        limit: int = ...,
        owner: str | None = ...,
        lease_duration: timedelta = ...,
        exclude: Collection[tuple[str, str]] = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> list[tuple[SyncSubscription, SyncRun]]: ...
    def claim_force(
        self,
        now: datetime,
        *,
        limit: int = ...,
        owner: str | None = ...,
        lease_duration: timedelta = ...,
        exclude: Collection[tuple[str, str]] = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> list[tuple[SyncSubscription, SyncRun]]: ...
    def complete_sync_run(
        self,
        run_id: str,
        *,
        completed_at: datetime,
        lease_token: str | None = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> SyncRun: ...
    def fail_sync_run(
        self,
        run_id: str,
        *,
        error: str,
        completed_at: datetime,
        lease_token: str | None = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> SyncRun: ...
    def validate_lease(
        self,
        run_id: str,
        *,
        lease_token: str,
        owner: str,
        now: datetime,
        connection: Tx | None = ...,
    ) -> SyncRun: ...
    def lease_fenced_transaction(
        self,
        run_id: str,
        *,
        lease_token: str,
        owner: str,
        now: datetime,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> AbstractContextManager[Tx]: ...
    def list_recoverable_runs(self, now: datetime) -> list[SyncRun]: ...
    def reclaim_sync_run(
        self,
        run_id: str,
        *,
        now: datetime,
        owner: str | None = ...,
        lease_duration: timedelta = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> SyncRun: ...
    def renew_lease(
        self,
        run_id: str,
        lease_token: str,
        *,
        owner: str,
        now: datetime,
        lease_duration: timedelta = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> SyncRun: ...
    def save_change_set(
        self,
        run_id: str,
        result: IngestionResult,
        *,
        created_at: datetime,
        lease_token: str | None = ...,
        connection: Tx | None = ...,
        lease_clock: Callable[[], datetime] | None = ...,
        projection_record_ids: tuple[str, ...] | None = ...,
    ) -> DataChangeSet: ...
    def save_snapshot(
        self,
        change_set: DataChangeSet,
        report_payload: dict[str, JsonValue],
        risk_level: str,
        *,
        created_at: datetime,
        analysis_kind: str = ...,
        algorithm_version: str = ...,
        run_id: str | None = ...,
        lease_token: str | None = ...,
        lease_owner: str | None = ...,
        lease_checked_at: datetime | None = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> AnalysisSnapshot: ...
    def get_change_set_for_run(self, run_id: str) -> DataChangeSet | None: ...
    def list_snapshots_for_change_set(self, change_set_id: str) -> list[AnalysisSnapshot]: ...
    def enqueue_notification(
        self,
        snapshot: AnalysisSnapshot,
        *,
        priority: str,
        deliver_after: datetime | None,
        title: str | None = ...,
        body: str | None = ...,
        created_at: datetime | None = ...,
        policy_version: str = ...,
        channel: str = ...,
        run_id: str | None = ...,
        lease_token: str | None = ...,
        lease_owner: str | None = ...,
        lease_checked_at: datetime | None = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> UserNotification | None: ...
    def list_notifications_for_change_set(self, change_set_id: str) -> list[UserNotification]: ...
    def claim_pending(
        self,
        now: datetime,
        *,
        owner: str,
        lease_duration: timedelta = ...,
        limit: int = ...,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> list[UserNotification]: ...
    def deliver_claimed(
        self,
        notification_id: str,
        deliver: Callable[[UserNotification], None],
        *,
        lease_token: str,
        owner: str,
        now: datetime,
        lease_clock: Callable[[], datetime] | None = ...,
    ) -> UserNotification | None: ...
