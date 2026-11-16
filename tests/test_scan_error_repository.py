"""Тесты ``SqliteScanErrorRepository`` (ADR-009).

Назначение
----------
Проверяют контракт отчёта об ошибках сканирования поверх реальной
схемы БД (``DatabaseManager.ensure_all``, миграция v7):

1. запись и чтение записей с сохранением полей;
2. постраничная выборка;
3. удаление ошибок одного сканирования без затрагивания остальных;
4. агрегация по сканированиям и статистика хранения;
5. соблюдение внешнего ключа ``scan_id → scan_state``;
6. устойчивость чтения к неизвестному ``error_code``.

Все тесты используют временную БД через ``tmp_path``; боевая БД и
``config.json`` не затрагиваются.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from dds_core.domain.models import ScanError, ScanErrorCode
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_scan_error_repository import (
    SqliteScanErrorRepository,
)


@pytest.fixture
def db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    """Временная БД с production-схемой."""
    adapter = SQLiteAdapter(str(tmp_path / "scan_errors.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


def _new_scan(db: SQLiteAdapter) -> int:
    """Создаёт запись ``scan_state`` и возвращает ``scan_id``."""
    return db.execute_write_returning_id(
        "INSERT INTO scan_state (phase, status, started_at) "
        "VALUES ('primary', 'running', '2026-01-01T00:00:00+00:00')"
    )


def _error(
    scan_id: int,
    file_path: str = "doc.pdf",
    stage: str = "indexing",
    code: ScanErrorCode = ScanErrorCode.CORRUPT,
    message: str = "",
    doc_id: str | None = None,
    occurred_at: str = "",
) -> ScanError:
    """Создаёт доменную запись ошибки."""
    return ScanError(
        scan_id=scan_id,
        file_path=file_path,
        stage=stage,
        error_code=code,
        message=message,
        doc_id=doc_id,
        occurred_at=occurred_at,
    )


def test_record_and_list_roundtrip(db: SQLiteAdapter) -> None:
    """Записанные поля читаются без потерь; время подставляется."""
    repo = SqliteScanErrorRepository(db)
    scan_id = _new_scan(db)

    inserted = repo.record_many(
        [
            _error(
                scan_id,
                file_path="a.pdf",
                stage="indexing",
                code=ScanErrorCode.CORRUPT,
                message="bad xref",
                doc_id="doc-1",
            ),
            _error(
                scan_id,
                file_path="b.pdf",
                stage="hashing",
                code=ScanErrorCode.EMPTY_FILE,
                message="0 bytes",
            ),
        ]
    )

    assert inserted == 2
    assert repo.count_by_scan(scan_id) == 2

    errors = repo.list_by_scan(scan_id)
    assert [e.file_path for e in errors] == ["a.pdf", "b.pdf"]
    assert errors[0].error_code == ScanErrorCode.CORRUPT
    assert errors[0].doc_id == "doc-1"
    assert errors[0].stage == "indexing"
    assert errors[0].message == "bad xref"
    assert errors[0].occurred_at  # datetime('now') подставлен
    assert errors[1].error_code == ScanErrorCode.EMPTY_FILE


def test_pagination(db: SQLiteAdapter) -> None:
    """``limit``/``offset`` работают и нормализуются."""
    repo = SqliteScanErrorRepository(db)
    scan_id = _new_scan(db)
    repo.record_many([_error(scan_id, file_path=f"d{i}.pdf") for i in range(5)])

    page = repo.list_by_scan(scan_id, limit=2, offset=2)
    assert [e.file_path for e in page] == ["d2.pdf", "d3.pdf"]

    # Некорректные limit/offset не приводят к исключению.
    assert len(repo.list_by_scan(scan_id, limit=0, offset=-10)) == 1
    assert len(repo.list_by_scan(scan_id, limit=10_000)) == 5


def test_delete_by_scan_is_scoped(db: SQLiteAdapter) -> None:
    """Удаляются только ошибки указанного сканирования."""
    repo = SqliteScanErrorRepository(db)
    scan_a = _new_scan(db)
    scan_b = _new_scan(db)
    repo.record_many([_error(scan_a), _error(scan_a), _error(scan_b)])

    deleted = repo.delete_by_scan(scan_a)

    assert deleted == 2
    assert repo.count_by_scan(scan_a) == 0
    assert repo.count_by_scan(scan_b) == 1
    assert repo.delete_by_scan(scan_a) == 0


def test_scan_counts_and_stats(db: SQLiteAdapter) -> None:
    """Агрегация по сканированиям и статистика объёма."""
    repo = SqliteScanErrorRepository(db)
    scan_a = _new_scan(db)
    scan_b = _new_scan(db)
    repo.record_many(
        [
            _error(scan_a),
            _error(scan_a),
            _error(scan_b),
        ]
    )

    counts = repo.get_scan_counts()
    assert counts == {scan_a: 2, scan_b: 1}

    stats = repo.get_stats()
    assert stats["rows_total"] == 3
    assert stats["scans_total"] == 2
    assert stats["size_bytes"] >= 0


def test_foreign_key_requires_scan_state(db: SQLiteAdapter) -> None:
    """Запись с несуществующим ``scan_id`` отклоняется."""
    repo = SqliteScanErrorRepository(db)

    with pytest.raises(sqlite3.IntegrityError):
        repo.record_many([_error(999_999)])


def test_unknown_error_code_falls_back(db: SQLiteAdapter) -> None:
    """Неизвестный код не ломает чтение отчёта."""
    scan_id = _new_scan(db)
    db.execute_write(
        "INSERT INTO scan_errors "
        "(scan_id, file_path, stage, error_code, message, occurred_at) "
        "VALUES (?, 'x.pdf', 'indexing', 'future_code', 'msg', datetime('now'))",
        (scan_id,),
    )

    repo = SqliteScanErrorRepository(db)
    errors = repo.list_by_scan(scan_id)

    assert len(errors) == 1
    assert errors[0].error_code == ScanErrorCode.INDEX_PLAN_ERROR
    assert errors[0].message == "msg"
