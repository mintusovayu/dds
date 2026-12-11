"""Тест устойчивости сканирования к аварийному завершению.

Сценарий:

1. Во временном каталоге создаются PDF-файлы.
2. Дочерний процесс запускает ``ScanPipeline`` на временной БД.
3. После появления первых документов процесс убивается ``SIGKILL``
   вместе с группой (включая forkserver-потомков).
4. Проверяется: БД открывается, ``PRAGMA integrity_check == ok``,
   незавершённое сканирование осталось в ``scan_state``.
5. Повторный запуск сканирования (новый ``scan_id``) доводит набор
   до конца: все документы проиндексированы, дубликатов нет,
   ``text_index_fts`` заполнен, статус завершённого скана —
   ``completed``.

Тест использует только временные каталоги/БД; боевая БД и
``config.json`` не затрагиваются.
"""

from __future__ import annotations

import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pymupdf as fitz

_FILES = 60
"""Количество PDF в датасете (достаточно для «долгого» скана)."""

_CHILD_SCRIPT = '''
from __future__ import annotations

import asyncio
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from dds_core.application.indexer import TextIndexer
from dds_core.domain import config as core_config
from dds_core.application.scan.scan_pipeline import ScanPipeline
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.file_scanner import DirectoryScanner
from dds_core.infrastructure.process_task_runner import ProcessTaskRunner
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_repository import (
    SqliteDocumentRepository,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter
from dds_core.subprocess_tasks.pdf_workers import build_index_plan_in_subprocess


class _SlowHasher(FileHasher):
    """Замедленное хеширование: гарантирует окно для SIGKILL."""

    def compute_hash(self, file_path: str) -> str:
        time.sleep(0.05)
        return super().compute_hash(file_path)


async def main(db_path: str, rd_directory: str, scan_id: int) -> None:
    # Небольшой батч: документы появляются в БД по ходу скана,
    # что даёт окно для SIGKILL в середине работы.
    core_config.SCAN_COMMIT_INTERVAL = 5
    core_config.SCAN_BATCH_SIZE = 5
    db = SQLiteAdapter(db_path)
    DatabaseManager(db).ensure_all()
    db.execute_write(
        "INSERT OR IGNORE INTO scan_state "
        "(scan_id, phase, status, started_at) "
        "VALUES (?, 'primary', 'running', datetime('now'))",
        (scan_id,),
    )
    executor = ThreadPoolExecutor(max_workers=4)
    runner = ProcessTaskRunner(max_concurrent=2)
    extractor = PyMuPDFTextExtractor()
    indexer = TextIndexer(
        extractor,
        SqliteIndexWriter(db),
        SqliteDocumentRepository(db),
    )
    pipeline = ScanPipeline(
        db=db,
        scanner=DirectoryScanner(),
        hasher=_SlowHasher(),
        text_extractor=extractor,
        indexer=indexer,
        event_bus=AsyncEventBus(),
        process_runner=runner,
        index_plan_worker=build_index_plan_in_subprocess,
        max_hash_workers=2,
        max_extract_workers=2,
        scan_executor=executor,
        document_cache=None,
    )
    try:
        progress = await pipeline.run_async(
            rd_directory,
            scan_id,
            f"crash-{scan_id}",
        )
        db.execute_write(
            "UPDATE scan_state SET status=?, processed_files=?, "
            "errors=? WHERE scan_id=?",
            (
                progress.status.value,
                progress.processed_files,
                progress.error_files,
                scan_id,
            ),
        )
        print("STATUS", progress.status.value, progress.processed_files)
    finally:
        await runner.close()
        executor.shutdown(wait=True, cancel_futures=True)
        db.close()


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1], sys.argv[2], int(sys.argv[3])))
'''


def _make_pdfs(root: Path, count: int) -> None:
    """Создаёт ``count`` небольших PDF с текстом."""
    root.mkdir(parents=True, exist_ok=True)
    for index in range(count):
        doc = fitz.open()
        page = doc.new_page()
        page.insert_text((72, 72), f"hydraulic pump crash test {index}")
        doc.save(str(root / f"1800-7350-265-DTL-{index:04d}-1.pdf"))
        doc.close()


def _count_documents(db_path: Path) -> int:
    """Количество документов в БД (чтение во время работы child)."""
    try:
        with sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=2) as conn:
            row = conn.execute("SELECT count(*) FROM documents").fetchone()
            return int(row[0]) if row else 0
    except sqlite3.Error:
        return 0


def _wait_for_documents(db_path: Path, minimum: int, timeout: float = 30.0) -> bool:
    """Ждёт появления ``minimum`` документов или таймаута."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if _count_documents(db_path) >= minimum:
            return True
        time.sleep(0.1)
    return False


def test_crash_then_resume_converges(tmp_path: Path) -> None:
    """SIGKILL в середине скана не ломает БД; повторный скан сходится."""
    repo_root = Path.cwd()
    db_path = tmp_path / "crash.db"
    rd_directory = tmp_path / "rd"
    _make_pdfs(rd_directory, _FILES)

    script = tmp_path / "scan_child.py"
    script.write_text(_CHILD_SCRIPT, encoding="utf-8")
    env = os.environ.copy()
    env["PYTHONPATH"] = str(repo_root)

    child = subprocess.Popen(
        [sys.executable, str(script), str(db_path), str(rd_directory), "1"],
        cwd=str(repo_root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        start_new_session=True,
    )
    try:
        assert _wait_for_documents(db_path, minimum=3), "скан не начал индексировать"
        os.killpg(os.getpgid(child.pid), signal.SIGKILL)
    finally:
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(os.getpgid(child.pid), signal.SIGKILL)
            child.wait(timeout=10)

    # БД должна восстановиться после аварийного завершения.
    with sqlite3.connect(str(db_path), timeout=5) as conn:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        assert integrity is not None and integrity[0] == "ok"
        interrupted_status = conn.execute(
            "SELECT status FROM scan_state WHERE scan_id = 1"
        ).fetchone()
        assert interrupted_status is not None
        assert interrupted_status[0] == "running"

    # Повторный скан с новым scan_id доводит индексацию до конца.
    resumed = subprocess.run(
        [sys.executable, str(script), str(db_path), str(rd_directory), "2"],
        cwd=str(repo_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=150,
    )
    assert resumed.returncode == 0, resumed.stdout + resumed.stderr
    assert "STATUS completed" in resumed.stdout

    with sqlite3.connect(str(db_path), timeout=5) as conn:
        documents = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
        fts_rows = conn.execute("SELECT count(*) FROM text_index_fts").fetchone()[0]
        duplicates = conn.execute(
            "SELECT count(*) FROM ("
            "SELECT file_hash FROM documents "
            "GROUP BY file_hash HAVING count(*) > 1)"
        ).fetchone()[0]
        status = conn.execute("SELECT status FROM scan_state WHERE scan_id = 2").fetchone()[0]

    assert documents == _FILES
    assert fts_rows >= _FILES
    assert duplicates == 0
    assert status == "completed"
