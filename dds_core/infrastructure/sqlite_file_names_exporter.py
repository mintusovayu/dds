"""Выгрузка списка имён и SHA-256 в отдельную SQLite-базу."""

from __future__ import annotations

import os
import sqlite3
import threading
import uuid
from pathlib import Path

from ..domain.interfaces import IDatabase


class SqliteFileNamesExporter:
    """Экспортирует ``documents.file_path`` и ``file_hash`` в файл.

    Формат результата — SQLite-база с одной таблицей::

        CREATE TABLE file_names (
            file_name TEXT NOT NULL,
            file_hash TEXT NOT NULL
        )

    По умолчанию файл сохраняется в родительский каталог программы.
    """

    def __init__(
        self,
        db: IDatabase,
        output_directory: str | Path | None = None,
    ) -> None:
        self._db = db
        self._program_root = Path(__file__).resolve().parents[2]
        self._directory = (
            Path(output_directory) if output_directory is not None else self._default_directory()
        )
        self._lock = threading.Lock()

    def _default_directory(self) -> Path:
        # Все файлы БД хранятся в рабочем каталоге ``database/``.
        database_dir = self._program_root / "dds_base"
        if database_dir.is_dir():
            return database_dir
        # .../dds_core/infrastructure/<this>.py -> .../dds -> parent.
        parent = self._program_root.parent
        if os.access(parent, os.W_OK):
            return parent
        # На целевой Windows родительский каталог может быть защищён
        # (например, корень диска C:). Тогда сохраняем рядом с программой.
        return self._program_root

    @property
    def default_path(self) -> str:
        return str(self._directory / "dds_file_names.db")

    def count(self) -> int:
        rows = self._db.execute("SELECT count(*) FROM documents")
        return int(rows[0][0]) if rows else 0

    def export(self) -> tuple[str, int]:
        """Создаёт файл атомарно; возвращает (путь, число строк)."""
        if not self._lock.acquire(blocking=False):
            raise RuntimeError("Выгрузка уже выполняется.")
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            target = Path(self.default_path)
            temp = target.with_name(f".{target.name}.{uuid.uuid4().hex}.tmp")
            rows = self._db.execute("SELECT file_path, file_hash FROM documents ORDER BY file_path")
            try:
                conn = sqlite3.connect(str(temp))
                try:
                    conn.execute("PRAGMA journal_mode=OFF")
                    conn.execute("PRAGMA synchronous=OFF")
                    conn.execute(
                        "CREATE TABLE file_names (file_name TEXT NOT NULL, file_hash TEXT NOT NULL)"
                    )
                    conn.executemany(
                        "INSERT INTO file_names (file_name, file_hash) VALUES (?, ?)",
                        [(str(row[0]), str(row[1])) for row in rows],
                    )
                    conn.commit()
                finally:
                    conn.close()
                os.replace(temp, target)
            finally:
                if temp.exists():
                    temp.unlink()
            return str(target), len(rows)
        finally:
            self._lock.release()
