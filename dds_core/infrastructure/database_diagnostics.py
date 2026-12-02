"""Безопасная read-only диагностика SQLite-БД."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def read_sqlite_header(path: str | Path) -> bytes:
    """Reads only the 16-byte SQLite signature from a database file.

    Never use ``Path.read_bytes()`` here: production DBs are tens of
    gigabytes, and reading the whole file just to inspect the magic
    header can exhaust memory during startup.
    """
    with Path(path).open("rb") as stream:
        return stream.read(16)


_ESSENTIAL_TABLES = {
    "documents",
    "page_text",
    "text_index_fts",
    "document_search_fts",
    "document_family_members",
    "document_relations",
    "document_native_files",
    "schema_version",
}


def _problem(info: dict, code: str, message: str, solution: str) -> None:
    info.setdefault("problems", []).append({"code": code, "message": message, "solution": solution})


def inspect_database(path: str, deep: bool = False) -> dict:
    """Возвращает подробное состояние БД, не изменяя её.

    ``deep=True`` дополнительно выполняет integrity_check, foreign_key_check,
    проверку дубликатов и паритета page_text/FTS.
    """
    if not path:
        return {"path": "", "exists": False, "error": "путь не задан"}
    p = Path(path)
    wal = p.with_name(p.name + "-wal")
    shm = p.with_name(p.name + "-shm")
    info: dict = {
        "path": str(p),
        "exists": p.is_file(),
        "size_bytes": p.stat().st_size if p.is_file() else 0,
        "wal_bytes": wal.stat().st_size if wal.is_file() else 0,
        "shm_bytes": shm.stat().st_size if shm.is_file() else 0,
        "error": "",
        "problems": [],
        "schema_version": 0,
    }
    if not p.is_file():
        info["error"] = "файл не найден"
        _problem(
            info,
            "missing",
            "Файл базы данных отсутствует.",
            "Проверьте db_path в config.json или восстановите backup.",
        )
        return info
    try:
        info["mode"] = oct(p.stat().st_mode & 0o777)
        info["readable"] = os.access(p, os.R_OK)
        info["writable"] = os.access(p, os.W_OK)
        # Читаем только сигнатуру: на большой БД read_bytes() загружал
        # весь 28-гигабайтный файл в память.
        info["header"] = read_sqlite_header(p).decode("latin-1", "replace")
    except OSError as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        return info
    if not info["header"].startswith("SQLite format 3"):
        info["error"] = "не SQLite-файл (неверная сигнатура)"
        _problem(
            info,
            "not_sqlite",
            "Файл не является базой SQLite.",
            "Не запускайте VACUUM. Проверьте, что путь указывает на БД, и восстановите backup.",
        )
        return info
    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            if deep:
                info["quick_check"] = str(conn.execute("PRAGMA quick_check").fetchone()[0])
                if info["quick_check"] != "ok":
                    _problem(
                        info,
                        "quick_check",
                        f"quick_check: {info['quick_check']}",
                        "Сделайте копию файла и восстановите из backup; "
                        "не выполняйте разрушительные операции.",
                    )
            info["schema_version"] = int(
                conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] or 0
            )
            tables = {
                str(row[0])
                for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','view')"
                )
            }
            info["tables"] = sorted(tables)
            missing = sorted(_ESSENTIAL_TABLES - tables)
            if missing:
                _problem(
                    info,
                    "missing_tables",
                    "Отсутствуют таблицы: " + ", ".join(missing),
                    "Выполните миграцию в совместимой версии DDS или восстановите backup.",
                )
            if "documents" in tables:
                # Быстрый health не должен сканировать многомиллионные
                # page_text/FTS: на больших БД это блокирует API.
                info["documents"] = int(
                    conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
                )
            if deep:
                if "page_text" in tables:
                    info["page_text"] = int(
                        conn.execute("SELECT COUNT(*) FROM page_text").fetchone()[0]
                    )
                if "text_index_fts" in tables:
                    info["fts_rows"] = int(
                        conn.execute("SELECT COUNT(*) FROM text_index_fts").fetchone()[0]
                    )
                if "document_search_fts" in tables:
                    info["doc_fts_rows"] = int(
                        conn.execute("SELECT COUNT(*) FROM document_search_fts").fetchone()[0]
                    )
                if "page_text" in tables and "text_index_fts" in tables:
                    info["fts_parity"] = (
                        info.get("page_text") == info.get("fts_rows")
                        and (
                            "documents" not in info
                            or info.get("documents") == info.get("doc_fts_rows")
                        )
                    )
                if "document_native_files" in tables:
                    info["native_files"] = int(
                        conn.execute("SELECT COUNT(*) FROM document_native_files").fetchone()[0]
                    )
            page_size = int(conn.execute("PRAGMA page_size").fetchone()[0])
            page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
            freelist = int(conn.execute("PRAGMA freelist_count").fetchone()[0])
            info["page_size"] = page_size
            info["page_count"] = page_count
            info["freelist_count"] = freelist
            info["free_ratio"] = round(freelist / page_count, 4) if page_count else 0.0
            if deep:
                info["integrity_check"] = str(conn.execute("PRAGMA integrity_check").fetchone()[0])
                info["foreign_key_violations"] = len(
                    conn.execute("PRAGMA foreign_key_check").fetchall()
                )
                if info["integrity_check"] != "ok":
                    _problem(
                        info,
                        "integrity_check",
                        "integrity_check не ok.",
                        "Файл повреждён; нужен backup или SQLite .recover.",
                    )
                if info.get("foreign_key_violations"):
                    _problem(
                        info,
                        "foreign_keys",
                        "Есть нарушения foreign_key_check.",
                        "Требуется восстановление связей/БД из backup.",
                    )
                if "documents" in tables:
                    dup_paths = int(
                        conn.execute(
                            "SELECT COUNT(*) FROM (SELECT file_path "
                            "FROM documents GROUP BY file_path HAVING COUNT(*) > 1)"
                        ).fetchone()[0]
                    )
                    info["duplicate_paths"] = dup_paths
                    if dup_paths:
                        _problem(
                            info,
                            "duplicate_paths",
                            f"Дубликатов file_path: {dup_paths}",
                            "Требуется очистка дублей после backup.",
                        )
                if (
                    "page_text" in tables
                    and "text_index_fts" in tables
                    and info.get("page_text") != info.get("fts_rows")
                ):
                    _problem(
                        info,
                        "fts_parity",
                        "Количество page_text и FTS не совпадает.",
                        "Требуется перестройка FTS из page_text.",
                    )
        finally:
            conn.close()
    except Exception as exc:
        info["error"] = f"{type(exc).__name__}: {exc}"
        _problem(
            info,
            "open_error",
            f"Не удалось прочитать БД: {exc}",
            "Сделайте копию файла и используйте backup/.recover.",
        )
    return info


def recommendations(active: dict, original: dict) -> list[str]:
    """Формирует только рекомендации, без лечащих операций."""
    result: list[str] = []
    for info in (active, original):
        for issue in info.get("problems", []):
            text = issue.get("solution")
            if text and text not in result:
                result.append(text)
    if active.get("quick_check") not in (None, "ok"):
        result.append("quick_check не ok — восстановите БД из backup.")
    if active.get("free_ratio", 0) > 0.15:
        result.append(
            "Много свободных страниц; возможен VACUUM INTO на отдельный диск после backup."
        )
    return result


def inspect_sqlite(path: str) -> dict:
    """Быстрая проверка SQLite для backup/recovery."""
    p = Path(path)
    result: dict = {"path": str(p), "exists": p.is_file()}
    if not p.is_file():
        result["error"] = "файл не найден"
        return result
    try:
        conn = sqlite3.connect(f"file:{p}?mode=ro", uri=True, timeout=5)
        try:
            result["quick_check"] = str(conn.execute("PRAGMA quick_check").fetchone()[0])
            result["schema_version"] = int(
                conn.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] or 0
            )
            result["documents"] = int(conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0])
        finally:
            conn.close()
    except Exception as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    return result
