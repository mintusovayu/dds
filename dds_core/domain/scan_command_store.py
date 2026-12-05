"""Контракт очереди scan-команд для отдельного scan-процесса."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IScanCommandStore(Protocol):
    """Очередь start/cancel между web и scan-процессом."""

    def enqueue(self, action: str, idempotency_key: str = "") -> int: ...

    def cancel_pending_start(self) -> bool: ...

    def has_pending_start(self) -> bool: ...

    def claim_next(
        self, worker_id: str = "", lease_seconds: float = 60.0
    ) -> dict[str, Any] | None: ...

    def extend_lease(
        self, command_id: int, worker_id: str, lease_seconds: float = 60.0
    ) -> bool: ...

    def complete(
        self,
        command_id: int,
        *,
        status: str,
        error: str = "",
    ) -> None: ...
