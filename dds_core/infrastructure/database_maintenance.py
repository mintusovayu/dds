"""Concrete SQLite-реализация обслуживания БД."""

from __future__ import annotations

from collections.abc import Callable

from .database_backup import create_compressed_backup
from .database_diagnostics import inspect_database, recommendations
from .database_recovery import (
    configure_recovery,
    list_backup_candidates,
    restore_from_backup,
)


class SqliteDatabaseMaintenance:
    """Адаптер инфраструктуры для application-сервиса обслуживания."""

    def inspect_database(self, path: str, deep: bool = False) -> dict:
        return inspect_database(path, deep=deep)

    def recommendations(self, active: dict, original: dict) -> list[str]:
        return recommendations(active, original)

    def list_backup_candidates(self, original_path: str) -> list[dict]:
        return list_backup_candidates(original_path)

    def create_compressed_backup(
        self,
        db_path: str,
        backup_dir: str,
        keep: int = 0,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict:
        return create_compressed_backup(
            db_path,
            backup_dir,
            keep=keep,
            progress=progress,
        )

    def configure_recovery(self, original_path: str, reason: str) -> str:
        return configure_recovery(original_path, reason)

    def restore_from_backup(
        self,
        original_path: str,
        backup_path: str,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict:
        return restore_from_backup(original_path, backup_path, progress=progress)
