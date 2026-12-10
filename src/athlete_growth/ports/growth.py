"""Persistence contract for decisions, feedback and approved adaptations."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class GrowthRepository(Protocol):
    def current_decision(self, athlete_id: str, day: str) -> dict[str, object] | None: ...

    def get_decision(self, athlete_id: str, decision_id: str) -> dict[str, object] | None: ...

    def list_decisions(self, athlete_id: str, limit: int = 20) -> list[dict[str, object]]: ...

    def confirm_decision(
        self,
        *,
        athlete_id: str,
        decision_id: str,
        day: str,
        preview_hash: str,
        selected_option: str,
        recommended_option: str,
        context: dict[str, object],
        expected_current_id: str | None,
        expected_adaptation_id: str | None,
        expected_record_ids: tuple[str, ...],
        now: datetime,
    ) -> dict[str, object]: ...

    def feedback(self, athlete_id: str, decision_id: str) -> dict[str, object] | None: ...

    def save_feedback(
        self,
        *,
        athlete_id: str,
        decision_id: str,
        expected_revision: int,
        completed: bool,
        effect: str,
        pain_after: int | None,
        note: str,
        now: datetime,
    ) -> dict[str, object]: ...

    def recent_outcomes(self, athlete_id: str, since: datetime) -> list[dict[str, object]]: ...

    def source_signature(self, athlete_id: str, now: datetime) -> str: ...

    def active_adaptation(self, athlete_id: str) -> dict[str, object] | None: ...

    def accept_adaptation(
        self,
        *,
        athlete_id: str,
        adaptation_id: str,
        source_signature: str,
        evidence_decision_ids: list[str],
        now: datetime,
    ) -> dict[str, object]: ...

    def revoke_adaptation(self, athlete_id: str, now: datetime) -> bool: ...
