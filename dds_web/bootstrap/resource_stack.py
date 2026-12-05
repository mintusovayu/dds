"""LIFO stack for startup resources.

Every resource is registered before it is used. If startup fails at any
later point, the wrapper closes all registered resources in reverse
order, so no child process, executor, event bus or DB handle leaks.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any


@dataclass
class _Resource:
    name: str
    close: Callable[[], Any]


class ResourceStack:
    def __init__(self) -> None:
        self._resources: list[_Resource] = []
        self._closed = False

    def add(self, name: str, close: Callable[[], Any]) -> None:
        if self._closed:
            raise RuntimeError("resource stack already closed")
        self._resources.append(_Resource(name, close))

    async def aclose(self, timeout: float = 30.0) -> None:
        if self._closed:
            return
        self._closed = True
        errors: list[str] = []
        for resource in reversed(self._resources):
            try:
                result = resource.close()
                if inspect.isawaitable(result):
                    import asyncio

                    await asyncio.wait_for(result, timeout=timeout)
            except Exception as exc:  # pragma: no cover - defensive
                errors.append(f"{resource.name}: {type(exc).__name__}: {exc}")
        self._resources.clear()
        if errors:
            print("  ! Startup rollback errors: " + "; ".join(errors))
