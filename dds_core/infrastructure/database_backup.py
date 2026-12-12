"""Создание и материализация сжатых backup SQLite."""

from __future__ import annotations

import gzip
import hashlib
import json
import lzma
import os
import shutil
import sqlite3
import subprocess
import time
from collections.abc import Callable
from pathlib import Path

from .database_diagnostics import inspect_sqlite
from .maintenance_lock import acquire, release

_ZSTD = shutil.which("zstd")


def _fsync_file(path: Path) -> None:
    """Best-effort durable fsync of a file."""
    try:
        with path.open("rb") as stream:
            os.fsync(stream.fileno())
    except OSError:
        pass


def _fsync_dir(path: Path) -> None:
    """Best-effort fsync of a directory entry (POSIX)."""
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_json_atomic(path: Path, payload: dict) -> None:
    """Writes metadata via fsync + replace, never exposing partial JSON."""
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("w", encoding="utf-8") as stream:
            json.dump(payload, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
        _fsync_dir(path.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _gzip_compress(source: Path, target: Path) -> None:
    with source.open("rb") as src, gzip.open(target, "wb", compresslevel=9) as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
        dst.flush()
        os.fsync(dst.fileno())


def compress_database(
    source: str,
    target: str,
    *,
    progress: Callable[[str, int, int], None] | None = None,
    timeout_seconds: float | None = None,
) -> str:
    """Сжимает SQLite-файл в .xz потоково, без буферизации в RAM."""
    source_path = Path(source)
    target_path = Path(target)
    if target_path.suffix.lower() == ".xz":
        total = source_path.stat().st_size
        done = 0
        started = time.monotonic()
        compressor = lzma.LZMACompressor(format=lzma.FORMAT_XZ, preset=6)
        with source_path.open("rb") as src, target_path.open("wb") as dst:
            while True:
                chunk = src.read(1024 * 1024 * 8)
                if not chunk:
                    break
                out = compressor.compress(chunk)
                if out:
                    dst.write(out)
                    dst.flush()
                done += len(chunk)
                if timeout_seconds is not None and time.monotonic() - started > timeout_seconds:
                    raise TimeoutError("backup compression timed out")
                if progress is not None:
                    progress("compression", done, total)
            out = compressor.flush()
            if out:
                dst.write(out)
                dst.flush()
                os.fsync(dst.fileno())
            if timeout_seconds is not None and time.monotonic() - started > timeout_seconds:
                raise TimeoutError("backup compression timed out")
        if progress is not None:
            progress("compression", total, total)
        return str(target_path)
    # Fallback для старых вызовов: gzip.
    gzip_target = target_path.with_suffix(".gz")
    _gzip_compress(source_path, gzip_target)
    return str(gzip_target)


def decompress_database(source: str, target: str) -> None:
    """Восстанавливает SQLite-файл из .xz/.zst/.gz."""
    source_path = Path(source)
    target_path = Path(target)
    suffix = source_path.suffix.lower()
    if suffix == ".xz":
        with lzma.open(source_path, "rb") as src, target_path.open("wb") as dst:
            shutil.copyfileobj(src, dst, length=1024 * 1024)
            dst.flush()
            os.fsync(dst.fileno())
        return
    if suffix in {".zst", ".zstd"}:
        if not _ZSTD:
            raise RuntimeError("zstd не установлен")
        subprocess.run(
            [str(_ZSTD), "-q", "-f", "-d", "-o", str(target_path), str(source_path)],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        return
    with gzip.open(source_path, "rb") as src, target_path.open("wb") as dst:
        shutil.copyfileobj(src, dst, length=1024 * 1024)
        dst.flush()
        os.fsync(dst.fileno())


def is_compressed(path: str) -> bool:
    return Path(path).suffix.lower() in {".zst", ".zstd", ".gz", ".xz"}


def copy_database(
    source_path: str,
    target_path: str,
    *,
    progress: Callable[[str, int, int], None] | None = None,
    timeout_seconds: float | None = None,
) -> None:
    """Делает консистентную копию SQLite через backup API с progress."""
    target = Path(target_path)
    if target.exists():
        target.unlink()
    source = sqlite3.connect(f"file:{Path(source_path)}?mode=ro", uri=True, timeout=30)
    destination = sqlite3.connect(str(target))
    started = time.monotonic()
    try:
        total_pages = int(source.execute("PRAGMA page_count").fetchone()[0] or 0)

        def _progress(_status: int, remaining: int, _total: int) -> None:
            if timeout_seconds is not None and time.monotonic() - started > timeout_seconds:
                raise TimeoutError("backup snapshot timed out")
            done = max(0, total_pages - int(remaining))
            if progress is not None:
                progress("snapshot", done, max(1, total_pages))

        source.backup(destination, pages=1024, progress=_progress)
    finally:
        destination.close()
        source.close()
        _fsync_file(target)


def materialize_source(source: str, target: str) -> None:
    """Готовит обычный SQLite-файл из plain или сжатого backup."""
    if is_compressed(source):
        decompress_database(source, target)
    else:
        # Копирование через SQLite backup API делает снимок консистентным.
        # copy_database is defined below

        copy_database(source, target)


def sha256_file(path: str | Path) -> str:
    """Возвращает SHA-256 файла потоково."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _metadata_path(backup_path: str | Path) -> Path:
    return Path(str(backup_path) + ".json")


def verify_backup_file(path: str | Path) -> dict:
    """Проверяет целостность backup и его метаданные.

    Проверка не распаковывает backup, если metadata отсутствует;
    для backup DDS metadata обязательна.
    """
    backup = Path(path)
    if not backup.is_file():
        raise ValueError(f"Backup не найден: {backup}")
    meta_path = _metadata_path(backup)
    if not meta_path.is_file():
        raise ValueError(f"Нет metadata backup: {meta_path}")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"Metadata backup повреждена: {meta_path}") from exc
    expected = str(meta.get("sha256") or "")
    # Старые backup DDS были созданы без sha256. Они остаются
    # совместимыми; для новых backup checksum обязателен и проверяется.
    if expected:
        actual = sha256_file(backup)
        if actual != expected:
            raise ValueError(
                f"SHA-256 backup не совпадает: ожидалось {expected}, получено {actual}"
            )
    return meta


def prune_backups(backup_dir: str | Path, keep: int) -> list[str]:
    """Удаляет старые backup, оставляя ``keep`` последних.

    Удаляются только ``dds_backup_*`` и их ``.json``; текущий/чужие
    файлы не трогаются. ``keep <= 0`` отключает очистку.
    """
    if keep <= 0:
        return []
    directory = Path(backup_dir)
    if not directory.is_dir():
        return []
    files = sorted(
        (
            path
            for path in directory.glob("dds_backup_*")
            if path.is_file() and not path.name.endswith(".json")
        ),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    removed: list[str] = []
    for path in files[keep:]:
        path.unlink(missing_ok=True)
        _metadata_path(path).unlink(missing_ok=True)
        removed.append(str(path))
    return removed


def create_compressed_backup(
    db_path: str,
    backup_dir: str,
    *,
    keep: int = 0,
    progress: Callable[[str, int, int], None] | None = None,
    snapshot_timeout_seconds: float | None = 1800.0,
    compress_timeout_seconds: float | None = 7200.0,
    verify_timeout_seconds: float | None = 900.0,
    verify_compressed: bool = True,
) -> dict:
    """Создаёт сжатый backup работающей БД и проверяет его."""
    source_path = Path(db_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"База данных не найдена: {db_path}")
    directory = Path(backup_dir)
    directory.mkdir(parents=True, exist_ok=True)
    # The lock belongs to the database, not to the backup directory:
    # restore and backup must share one state even for an external backup dir.
    lock_path = acquire(source_path.parent, "backup")
    try:
        return _create_compressed_backup_locked(
            source_path,
            directory,
            keep=keep,
            progress=progress,
            snapshot_timeout_seconds=snapshot_timeout_seconds,
            compress_timeout_seconds=compress_timeout_seconds,
            verify_timeout_seconds=verify_timeout_seconds,
            verify_compressed=verify_compressed,
        )
    finally:
        release(lock_path)


def _create_compressed_backup_locked(
    source_path: Path,
    directory: Path,
    *,
    keep: int,
    progress: Callable[[str, int, int], None] | None,
    snapshot_timeout_seconds: float | None,
    compress_timeout_seconds: float | None,
    verify_timeout_seconds: float | None,
    verify_compressed: bool,
) -> dict:
    source_size = source_path.stat().st_size
    free = shutil.disk_usage(directory).free
    # plain snapshot + сжатый файл + (при проверке) распакованная копия
    copies = 3 if verify_compressed else 2
    required = source_size * copies + 128 * 1024 * 1024
    if free < required:
        raise OSError(
            f"Недостаточно места для backup: нужно ~{required // (1024 * 1024)} МБ, "
            f"свободно {free // (1024 * 1024)} МБ"
        )
    stamp = time.strftime("%Y%m%d_%H%M%S")
    # Уникальный suffix при двух запусках в одну секунду.
    suffix = 0
    while (directory / f"dds_backup_{stamp}.db.xz").exists():
        suffix += 1
        stamp = f"{stamp}_{suffix}"
    plain = directory / f".dds_backup_{stamp}.db"
    compressed = directory / f"dds_backup_{stamp}.db.xz"
    part = compressed.with_name(f"{compressed.stem}.part.xz")
    if progress is not None:
        progress("snapshot", 0, max(1, source_size))
    copy_database(
        str(source_path),
        str(plain),
        progress=progress,
        timeout_seconds=snapshot_timeout_seconds,
    )
    try:
        if progress is not None:
            progress("verify", 0, 1)
        verify_started = time.monotonic()
        if (
            verify_timeout_seconds is not None
            and time.monotonic() - verify_started > verify_timeout_seconds
        ):
            raise TimeoutError("backup verification timed out")
        raw_checked = inspect_sqlite(str(plain))
        if (
            verify_timeout_seconds is not None
            and time.monotonic() - verify_started > verify_timeout_seconds
        ):
            raise TimeoutError("backup verification timed out")
        if raw_checked.get("quick_check") != "ok":
            raise RuntimeError("Проверка SQLite-снимка не прошла quick_check")
        result_path = compress_database(
            str(plain),
            str(part),
            progress=progress,
            timeout_seconds=compress_timeout_seconds,
        )
        checked = raw_checked
        if verify_compressed:
            if progress is not None:
                progress("verify", 0, 1)
            check_path = directory / f".dds_backup_{stamp}.check.db"
            try:
                materialize_source(result_path, str(check_path))
                checked = inspect_sqlite(str(check_path))
                if checked.get("quick_check") != "ok":
                    Path(result_path).unlink(missing_ok=True)
                    raise RuntimeError("Проверка сжатого backup не прошла quick_check")
            finally:
                check_path.unlink(missing_ok=True)
        os.replace(part, compressed)
        compressed_path = compressed
        compressed_size = compressed_path.stat().st_size
        meta = {
            "source": str(source_path),
            "backup": str(compressed),
            "created_at": stamp,
            "schema_version": checked.get("schema_version"),
            "documents": checked.get("documents"),
            "source_size_bytes": source_size,
            "size_bytes": compressed_size,
            "compression_ratio": (
                round(source_size / compressed_size, 4) if compressed_size else None
            ),
            "sha256": sha256_file(compressed_path),
            "quick_check": checked.get("quick_check"),
            "compression": (
                "xz"
                if compressed_path.suffix == ".xz"
                else ("zstd" if compressed_path.suffix == ".zst" else "gzip")
            ),
        }
        _write_json_atomic(_metadata_path(compressed), meta)
        removed = prune_backups(directory, keep)
        if removed:
            meta["pruned_backups"] = removed
            _write_json_atomic(_metadata_path(compressed), meta)
        return meta
    except BaseException:
        part.unlink(missing_ok=True)
        compressed.unlink(missing_ok=True)
        raise
    finally:
        plain.unlink(missing_ok=True)
