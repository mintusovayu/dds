"""In-process progress tracker for long database operations."""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class DatabaseOperation:
    kind: str
    label: str
    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    status: str = "queued"
    stage: str = ""
    message: str = "в очереди"
    progress: float | None = None
    bytes_done: int = 0
    bytes_total: int = 0
    started_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    result: dict[str, Any] | None = None
    error: str = ""
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def update(
        self,
        stage: str,
        done: int = 0,
        total: int = 0,
        message: str = "",
    ) -> None:
        with self._lock:
            self.status = "running"
            self.stage = stage
            self.bytes_done = max(0, int(done))
            self.bytes_total = max(0, int(total))
            self.progress = (
                min(100.0, 100.0 * self.bytes_done / self.bytes_total) if self.bytes_total else None
            )
            self.message = message or stage

    def run(self, func: Callable[[DatabaseOperation], dict[str, Any]]) -> dict[str, Any]:
        try:
            result = func(self)
            with self._lock:
                self.status = "done"
                self.stage = "done"
                self.message = "готово"
                self.progress = 100.0
                self.result = result
                self.finished_at = time.time()
            return result
        except Exception as exc:
            with self._lock:
                self.status = "failed"
                self.stage = "failed"
                self.message = str(exc)
                self.error = str(exc)
                self.finished_at = time.time()
            raise

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "operation_id": self.id,
                "kind": self.kind,
                "label": self.label,
                "status": self.status,
                "stage": self.stage,
                "message": self.message,
                "progress": self.progress,
                "bytes_done": self.bytes_done,
                "bytes_total": self.bytes_total,
                "started_at": self.started_at,
                "finished_at": self.finished_at,
                "elapsed_seconds": round((self.finished_at or time.time()) - self.started_at, 1),
                "result": self.result,
                "error": self.error,
            }


class DatabaseOperationRegistry:
    """Per-process, bounded operation history."""

    def __init__(self, limit: int = 32) -> None:
        self._limit = max(1, int(limit))
        self._lock = threading.Lock()
        self._operations: OrderedDict[str, DatabaseOperation] = OrderedDict()
        self._active: dict[str, str] = {}

    def start(self, kind: str, label: str) -> DatabaseOperation | None:
        with self._lock:
            if self._active:
                return None
            operation = DatabaseOperation(kind=kind, label=label)
            self._operations[operation.id] = operation
            self._active[kind] = operation.id
            while len(self._operations) > self._limit:
                old_id, old = next(iter(self._operations.items()))
                if old.status in {"queued", "running"}:
                    break
                del self._operations[old_id]
            return operation

    def finish(self, operation: DatabaseOperation) -> None:
        with self._lock:
            if self._active.get(operation.kind) == operation.id:
                self._active.pop(operation.kind, None)

    def get(self, operation_id: str) -> DatabaseOperation | None:
        with self._lock:
            return self._operations.get(operation_id)

    def active(self) -> list[dict[str, Any]]:
        with self._lock:
            operations = [
                self._operations[op_id].snapshot()
                for op_id in self._active.values()
                if op_id in self._operations
            ]
        return operations
