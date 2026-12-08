"""Database maintenance contracts; editable protocols are re-exported."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from .editable_files import (
    IDwgPdfLinkRepository,
    IEditableFileRepository,
    INativeFileRepository,
    INativeFileService,
)

__all__ = [
    "IDatabaseMaintenance",
    "IDatabaseMaintenanceService",
    "IDwgPdfLinkRepository",
    "IEditableFileRepository",
    "INativeFileRepository",
    "INativeFileService",
]


@runtime_checkable
class IDatabaseMaintenanceService(Protocol):
    """Application-service безопасного обслуживания БД."""

    def health(self, active_path: str, original_path: str, deep: bool = False) -> dict[str, Any]: ...
    def candidates(self, original_path: str) -> list[dict[str, Any]]: ...
    def backup(self, active_path: str, original_path: str) -> dict[str, Any]: ...
    def restore(self, original_path: str, backup_path: str) -> dict[str, Any]: ...


@runtime_checkable
class IDatabaseMaintenance(Protocol):
    """Безопасное обслуживание SQLite за пределами web-слоя."""

    def inspect_database(self, path: str, deep: bool = False) -> dict[str, Any]: ...
    def recommendations(self, active: dict[str, Any], original: dict[str, Any]) -> list[str]: ...
    def list_backup_candidates(self, original_path: str) -> list[dict[str, Any]]: ...
    def create_compressed_backup(self, db_path: str, backup_dir: str) -> dict[str, Any]: ...
    def configure_recovery(self, original_path: str, reason: str) -> str: ...
    def restore_from_backup(self, original_path: str, backup_path: str) -> dict[str, Any]: ...
