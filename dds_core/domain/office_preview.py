"""Ports for Office-to-PDF preview conversion."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class IOfficePdfConverter(Protocol):
    """External Office converter used by the preview application service."""

    async def convert(self, source: Path, workdir: Path, *, timeout: float | None = None) -> Path: ...

    async def version(self) -> str: ...
