"""Контракт журнала событий сканирования для multi-worker."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IScanEventStore(Protocol):
    """Append-only журнал событий scan между worker-процессами."""

    def append(self, event_type: str, payload: dict[str, Any]) -> int: ...

    def fetch_after(
        self,
        cursor: int,
        limit: int = 100,
    ) -> list[tuple[int, str, dict[str, Any]]]: ...

    def delete_before(self, event_id: int) -> int: ...

    def max_id(self) -> int: ...

    def delete_older_than(self, seconds: float) -> int: ...
