"""Безопасный recovery и восстановление SQLite-БД."""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import tempfile
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from .database import (
    CURRENT_SCHEMA_VERSION,
    MIN_SUPPORTED_SCHEMA_VERSION,
)
from .database_diagnostics import inspect_sqlite
from .maintenance_lock import acquire, release

_BACKUP_DIR_NAME = "backups"
_LOGGER = logging.getLogger(__name__)


def make_recovery_db_path(original_path: str) -> str:
    """Возвращает отдельный путь для recovery-БД, не трогая original."""
    original = Path(original_path)
    try:
        parent = original.resolve().parent
    except OSError:
        parent = Path.cwd()
    candidate = parent / (f"{original.stem}.recovery.{int(time.time())}.{uuid.uuid4().hex[:8]}.db")
    try:
        candidate.parent.mkdir(parents=True, exist_ok=True)
        if os.access(candidate.parent, os.W_OK):
            return str(candidate)
    except OSError:
        pass
    fd, path = tempfile.mkstemp(prefix="dds_recovery_", suffix=".db")
    os.close(fd)
    return path


def _valid_backup(path: Path) -> dict | None:
    info = inspect_sqlite(str(path))
    if info.get("error") or info.get("quick_check") != "ok":
        return None
    version = int(info.get("schema_version", 0))
    if version < MIN_SUPPORTED_SCHEMA_VERSION or version > CURRENT_SCHEMA_VERSION:
        return None
    return info


def list_backup_candidates(original_path: str) -> list[dict]:
    """Возвращает валидные backup рядом с исходной БД."""
    original = Path(original_path)
    try:
        root = original.resolve().parent
    except OSError:
        root = original.parent
    directories = [root / _BACKUP_DIR_NAME, root]
    seen: set[Path] = set()
    result: list[dict] = []
    for directory in directories:
        if not directory.is_dir():
            continue
        # В каталоге backups допускаем любые backup-файлы (в т.ч.
        # legacy good.db). В корне БД — только dds_backup_*, иначе
        # candidates сканирует активную/тестовую/старую 16-GB БД
        # и выполняет для неё quick_check; /api/system/metrics
        # уходит в 502.
        if directory == root / _BACKUP_DIR_NAME:
            patterns = ("*.db", "*.db.xz", "*.db.zst", "*.db.zstd", "*.db.gz")
        else:
            patterns = (
                "dds_backup_*.db",
                "dds_backup_*.db.xz",
                "dds_backup_*.db.zst",
                "dds_backup_*.db.zstd",
                "dds_backup_*.db.gz",
            )
        paths = [path for pattern in patterns for path in directory.glob(pattern)]
        for path in paths:
            resolved = path.resolve()
            if resolved in seen or resolved == original.resolve():
                continue
            if ".recovery." in path.name or ".corrupt." in path.name:
                continue
            if path.name.startswith("."):
                continue
            seen.add(resolved)
            candidate_info: dict[str, object] | None
            if path.suffix.lower() in {".xz", ".zst", ".zstd", ".gz"}:
                candidate_info = {"path": str(path), "compressed": True}
                meta_path = Path(str(path) + ".json")
                if meta_path.is_file():
                    try:
                        import json

                        meta = json.loads(meta_path.read_text(encoding="utf-8"))
                        candidate_info["schema_version"] = meta.get("schema_version", 0)
                        candidate_info["documents"] = meta.get("documents", 0)
                    except Exception:
                        _LOGGER.warning(
                            "Не удалось прочитать метаданные backup: %s",
                            meta_path,
                            exc_info=True,
                        )
            else:
                candidate_info = _valid_backup(path)
                if candidate_info is None:
                    continue
                candidate_info["compressed"] = False
            info = candidate_info
            info["size_bytes"] = path.stat().st_size
            info["mtime"] = path.stat().st_mtime
            result.append(info)
    result.sort(key=lambda item: item["mtime"], reverse=True)
    return result


def configure_recovery(original_path: str, reason: str) -> str:
    """Включает recovery-режим и копирует последний валидный backup."""
    recovery_path = make_recovery_db_path(original_path)
    source = None
    candidates = list_backup_candidates(original_path)
    for candidate in candidates:
        try:
            from .database_backup import materialize_source

            materialize_source(str(candidate["path"]), recovery_path)
            check = inspect_sqlite(recovery_path)
            if check.get("quick_check") != "ok":
                raise ValueError("recovery copy quick_check failed")
            source = str(candidate["path"])
            break
        except Exception:
            Path(recovery_path).unlink(missing_ok=True)
            continue
    os.environ["DDS_DB_PATH_OVERRIDE"] = recovery_path
    os.environ["DDS_ORIGINAL_DB_PATH"] = str(original_path)
    os.environ["DDS_DB_DEGRADED_REASON"] = reason
    if source:
        os.environ["DDS_RECOVERY_SOURCE"] = source
        os.environ["DDS_RECOVERY_EMPTY"] = "0"
    else:
        os.environ.pop("DDS_RECOVERY_SOURCE", None)
        # No valid backup is not a startup blocker. The worker creates a
        # fresh schema in this recovery DB and starts in degraded mode.
        os.environ["DDS_RECOVERY_EMPTY"] = "1"
    return recovery_path


def _restore_sidecars(original: Path) -> list[str]:
    """Удаляет state sidecars, привязанные к старой БД.

    Auth store намеренно сохраняется: пользователи/сессии не входят
    в DB backup, и удаление auth сделало бы restore опасным.
    """
    candidates = [
        original.with_name(original.name + "-wal"),
        original.with_name(original.name + "-shm"),
        Path(f"{original}.scan_events.sqlite"),
        Path(f"{original}.scan_events.sqlite-wal"),
        Path(f"{original}.scan_events.sqlite-shm"),
        Path(f"{original}.scan_commands.sqlite"),
        Path(f"{original}.scan_commands.sqlite-wal"),
        Path(f"{original}.scan_commands.sqlite-shm"),
    ]
    removed: list[str] = []
    for path in candidates:
        try:
            if path.exists():
                path.unlink()
                removed.append(str(path))
        except OSError:
            _LOGGER.warning("Не удалось удалить sidecar %s", path, exc_info=True)
    return removed


def _restore_basic_checks(path: Path) -> dict:
    from .database_diagnostics import inspect_sqlite

    checked = inspect_sqlite(str(path))
    if checked.get("quick_check") != "ok":
        raise ValueError("Скопированная БД не прошла quick_check.")
    version = int(checked.get("schema_version", 0))
    if version < MIN_SUPPORTED_SCHEMA_VERSION or version > CURRENT_SCHEMA_VERSION:
        raise ValueError("Схема backup несовместима с текущей версией DDS.")
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
        try:
            checked["foreign_key_violations"] = len(
                conn.execute("PRAGMA foreign_key_check").fetchall()
            )
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ValueError(f"Не удалось проверить foreign keys: {exc}") from exc
    return checked


def restore_from_backup(
    original_path: str,
    backup_path: str,
    progress: Callable[[str, int, int], None] | None = None,
) -> dict:
    """Атомарно восстанавливает original из выбранного backup.

    Повреждённый original сохраняется рядом как ``*.corrupt.*``.
    """
    original = Path(original_path)
    parent = original.resolve().parent
    lock = acquire(parent, "restore")
    try:
        return _restore_from_backup_locked(original_path, backup_path, progress)
    finally:
        release(lock)


def _restore_from_backup_locked(
    original_path: str,
    backup_path: str,
    progress: Callable[[str, int, int], None] | None = None,
) -> dict:
    original = Path(original_path)
    backup = Path(backup_path)
    parent = original.resolve().parent
    parent.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    unique = uuid.uuid4().hex[:8]
    stage = parent / f".restore.{stamp}.{unique}.db"
    preserved = parent / f"{original.name}.corrupt.{stamp}.{unique}.db"
    from .database_backup import materialize_source, verify_backup_file

    # Для новых backup проверяем SHA-256. Старые backup без sha256
    # остаются совместимыми, но metadata с неверным checksum отклоняется.
    meta_path = Path(str(backup) + ".json")
    if meta_path.is_file():
        verify_backup_file(backup)
    try:
        if progress is not None:
            progress("materialize", 0, 1)
        materialize_source(str(backup), str(stage))
        if progress is not None:
            progress("verify", 0, 1)
        check = _restore_basic_checks(stage)
        # Never move the live/corrupt file out of the way first: a crash
        # between two renames would leave no original DB. Copy it aside,
        # fsync the copy, then atomically replace the original.
        preserved_sidecars: list[str] = []
        if original.exists():
            shutil.copy2(original, preserved)
            try:
                with preserved.open("rb") as stream:
                    os.fsync(stream.fileno())
            except OSError:
                pass
            # WAL frames are often the only intact data in a damaged
            # main file.  Preserve them next to the corrupt copy, with
            # sidecar names that match the preserved database, so a
            # manual `sqlite3 .recover` can use the full artifact set.
            for suffix in ("-wal", "-shm"):
                source_sidecar = Path(str(original) + suffix)
                if not source_sidecar.exists():
                    continue
                target_sidecar = Path(str(preserved) + suffix)
                shutil.copy2(source_sidecar, target_sidecar)
                try:
                    with target_sidecar.open("rb") as stream:
                        os.fsync(stream.fileno())
                except OSError:
                    pass
                preserved_sidecars.append(str(target_sidecar))
        if progress is not None:
            progress("replace", 0, 1)
        # Sidecars belong to the old database. Remove them before the
        # atomic replace so a crash cannot pair the new main file with
        # old WAL/SHM frames. The copies above are the recovery artifact.
        removed = _restore_sidecars(original)
        os.replace(stage, original)
        try:
            with original.open("rb") as stream:
                os.fsync(stream.fileno())
        except OSError:
            pass
        return {
            "restored": True,
            "original": str(original),
            "backup": str(backup),
            "preserved_original": str(preserved) if preserved.exists() else "",
            "preserved_sidecars": preserved_sidecars,
            "schema_version": int(check.get("schema_version", 0)),
            "documents": int(check.get("documents", 0)),
            "foreign_key_violations": int(check.get("foreign_key_violations", 0)),
            "removed_sidecars": removed,
        }
    except Exception:
        # Original is untouched until the atomic replace; remove only the
        # staged file and leave any preserved copy for manual inspection.
        stage.unlink(missing_ok=True)
        raise
