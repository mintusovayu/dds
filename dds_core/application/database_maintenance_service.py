"""Application-service безопасного обслуживания БД."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from ..domain.maintenance import IDatabaseMaintenance


class DatabaseMaintenanceService:
    """Делегирует диагностику/backup/recovery в инфраструктуру."""

    def __init__(self, backend: IDatabaseMaintenance) -> None:
        self._backend = backend

    def health(self, active_path: str, original_path: str, deep: bool = False) -> dict:
        active = self._backend.inspect_database(active_path, deep=deep)
        # В normal-режиме active и original — один и тот же файл.
        # Не открываем/не считаем его дважды: на больших БД это
        # удваивает время ответа /api/database/health.
        same_path = False
        if active_path and original_path:
            try:
                same_path = Path(active_path).resolve() == Path(original_path).resolve()
            except OSError:
                same_path = active_path == original_path
        original = (
            dict(active) if same_path else self._backend.inspect_database(original_path, deep=deep)
        )
        return {
            "active": active,
            "original": original,
            "recommendations": self._backend.recommendations(active, original),
        }

    def candidates(self, original_path: str) -> list[dict]:
        return self._backend.list_backup_candidates(original_path)

    def backup(
        self,
        active_path: str,
        original_path: str,
        keep: int = 0,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict:
        backup_dir = Path(original_path).resolve().parent / "backups"
        return self._backend.create_compressed_backup(
            active_path,
            str(backup_dir),
            keep=keep,
            progress=progress,
        )

    def restore(
        self,
        original_path: str,
        backup_path: str,
        progress: Callable[[str, int, int], None] | None = None,
    ) -> dict:
        return self._backend.restore_from_backup(original_path, backup_path, progress=progress)
