"""Database maintenance contracts; editable protocols are re-exported."""

from __future__ import annotations

from collections.abc import Callable
from enum import StrEnum
from typing import Any, Protocol, runtime_checkable

from .editable_files import (
    IDwgPdfLinkRepository,
    IEditableFileRepository,
    IEditableFileService,
    INativeFileRepository,
)

__all__ = [
    "IDatabaseMaintenance",
    "IDatabaseMaintenanceService",
    "IDwgPdfLinkRepository",
    "IEditableFileRepository",
    "IEditableFileService",
    "INativeFileRepository",
]


@runtime_checkable
class IDatabaseMaintenanceService(Protocol):
    """Application-service безопасного обслуживания БД."""

    def health(
        self, active_path: str, original_path: str, deep: bool = False
    ) -> dict[str, Any]: ...
    def candidates(self, original_path: str) -> list[dict[str, Any]]: ...
    def backup(
        self,
        active_path: str,
        original_path: str,
        keep: int = 0,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict[str, Any]: ...
    def restore(
        self,
        original_path: str,
        backup_path: str,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict[str, Any]: ...


@runtime_checkable
class IDatabaseMaintenance(Protocol):
    """Безопасное обслуживание SQLite за пределами web-слоя."""

    def inspect_database(self, path: str, deep: bool = False) -> dict[str, Any]: ...
    def recommendations(self, active: dict[str, Any], original: dict[str, Any]) -> list[str]: ...
    def list_backup_candidates(self, original_path: str) -> list[dict[str, Any]]: ...
    def create_compressed_backup(
        self,
        db_path: str,
        backup_dir: str,
        keep: int = 0,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict[str, Any]: ...
    def configure_recovery(self, original_path: str, reason: str) -> str: ...
    def restore_from_backup(
        self,
        original_path: str,
        backup_path: str,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict[str, Any]: ...


class MaintenanceState(StrEnum):
    """State of DB maintenance commands."""

    IDLE = "idle"
    BACKUP = "backup"
    RESTORE = "restore"


class MaintenanceCommand(StrEnum):
    """Commands that take the DB maintenance lock."""

    BACKUP = "backup"
    RESTORE = "restore"


_ALLOWED_TRANSITIONS: dict[MaintenanceState, set[MaintenanceCommand]] = {
    MaintenanceState.IDLE: {MaintenanceCommand.BACKUP, MaintenanceCommand.RESTORE},
    MaintenanceState.BACKUP: set(),
    MaintenanceState.RESTORE: set(),
}


def transition(
    current: MaintenanceState,
    command: MaintenanceCommand,
) -> MaintenanceState:
    """Return the next state or reject a forbidden transition."""
    if command not in _ALLOWED_TRANSITIONS[current]:
        raise MaintenanceBusyError(current.value, f"requested={command.value}")
    return MaintenanceState(command.value)


class MaintenanceBusyError(RuntimeError):
    """Another maintenance command currently owns the database directory."""

    def __init__(self, command: str, state: str = "") -> None:
        self.command = command
        self.state = state
        detail = f"maintenance command already running: {command}"
        if state:
            detail += f" ({state})"
        super().__init__(detail)
