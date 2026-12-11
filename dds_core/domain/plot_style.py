"""Plot-style loader port."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IPlotStyleLoader(Protocol):
    def __call__(self, filename: str) -> Any: ...
