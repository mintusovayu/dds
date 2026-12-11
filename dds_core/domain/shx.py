"""SHX font reader port."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IShxFontReader(Protocol):
    def text_path(self, name: str, text: str, height: float = 1.0) -> dict[str, Any]: ...
