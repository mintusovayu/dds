"""Composition root for archive infrastructure."""

from __future__ import annotations

from dds_core.infrastructure.archive_service import (
    ArchiveError,
    ArchiveService,
    is_archive,
)

__all__ = ["ArchiveError", "ArchiveService", "is_archive"]
