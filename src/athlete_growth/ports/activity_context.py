"""Read verified environmental evidence without exposing storage to analysis."""

from typing import Protocol

from athlete_growth.domain.records import CanonicalRecord


class ActivityContextReader(Protocol):
    def read(self, record: CanonicalRecord) -> dict[str, object]: ...
