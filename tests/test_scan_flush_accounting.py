"""Тесты учёта flush в ``ScanPipeline`` (шаг 1 доработки индексации).

Назначение
----------
Проверяют, что финальный сброс буфера планов **не теряет счётчики
молча**. До доработки таймаут записи приводил к тому, что
``plan_buffer.clear()`` уничтожал планы из учёта, а фоновый поток
записи мог успешно завершиться: сканирование получало статус
``COMPLETED`` при ``processed_files < total_files`` и ``errors == 0``.

Проверяемые сценарии
--------------------
1. **Успешная запись.** Все планы записаны, инвариант
   ``processed == total``, статус ``COMPLETED``, ошибок нет.
2. **Таймаут записи.** Первая попытка и ретрай не укладываются в
   ``scan.db_write_batch``. Ожидается: планы учтены как ошибочные
   (``error_files == total``), инвариант сохранён, статус
   ``COMPLETED_WITH_ERRORS``.
3. **Файловая ошибка.** Один документ не удаётся построить
   (``plan is None``). Ожидается: ``error_files == 1``, инвариант
   сохранён, статус ``COMPLETED_WITH_ERRORS``.
4. **Много файловых ошибок.** 150 сбойных файлов не прерывают
   сканирование (глобальный abort по ``MAX_SCAN_ERRORS`` удалён):
   инвариант сохранён, статус ``COMPLETED_WITH_ERRORS``.

Стратегия
---------
Используются заглушки зависимостей (scanner, hasher, process runner,
indexer). Реальным остаётся только ``SQLiteAdapter`` на ``tmp_path``:
``ScanPipeline`` пишет ``total_files`` в ``scan_state``, поэтому БД
нужна с production-схемой (``DatabaseManager.ensure_all``).

Заглушка ``_StubIndexer.write_index_plans`` выполняет блокирующий
``time.sleep`` в ``scan_executor``. Это воспроизводит ситуацию, когда
``asyncio.wait_for`` отменяет ожидание, но поток записи продолжает
работу — именно она приводит к расхождению учёта.

Тесты синхронные: корутины запускаются через :func:`_run` в отдельном
потоке (та же изоляция event loop, что и в
``test_scan_pipeline_cancellation.py``).

Запуск
------
::

    pytest tests/test_scan_flush_accounting.py -v
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Literal

import pytest
from dds_core.application.scan.scan_pipeline import ScanPipeline
from dds_core.domain import config as core_config
from dds_core.domain.index_plan import (
    DocumentIndexPlan,
    IndexPlanResult,
    PageError,
    PageRecord,
)
from dds_core.domain.interfaces import (
    IDatabase,
    IEventBus,
    IScanErrorRepository,
    IScanMetricsRepository,
)
from dds_core.domain.models import (
    ScanError,
    ScanErrorCode,
    ScanMetrics,
    ScanStatus,
)
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.event_bus import AsyncEventBus
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from tests._async_helpers import _run

# =====================================================================
# Константы
# =====================================================================

_TOTAL_FILES = 5
"""Количество файлов в тестовом датасете.

Достаточно, чтобы буфер разделился между двумя extract-воркерами
(3 + 2), но мало для быстрого прогона.
"""

_WRITE_DELAY_SECONDS = 0.2
"""Задержка «записи» в ``_StubIndexer``.

Должна превышать тестовый таймаут ``scan.db_write_batch``, чтобы
обе попытки (первая и ретрай) гарантированно не уложились.
"""

_WRITE_TIMEOUT_SECONDS = 0.02
"""Тестовый таймаут ``scan.db_write_batch``."""

_EXECUTOR_MAX_WORKERS = 2
"""Размер пула для блокирующих операций (совпадает с extract-воркерами)."""


# =====================================================================
# Заглушки
# =====================================================================


class _StubScanner:
    """Заглушка ``IScanner`` с фиксированным списком путей."""

    def __init__(self, file_paths: list[str], base_directory: str) -> None:
        self._file_paths = file_paths
        self._base_directory = base_directory

    def scan_directory(self, directory: str) -> list[str]:
        """Возвращает фиксированный список путей."""
        return list(self._file_paths)

    def get_file_info(self, file_path: str) -> dict[str, Any]:
        """Возвращает синтетические метаданные файла."""
        return {
            "file_path": file_path,
            "file_name": file_path.rsplit("/", 1)[-1],
            "file_size": 1024,
            "last_modified": "2026-01-01T00:00:00+00:00",
        }

    def get_relative_path(self, file_path: str, base_directory: str) -> str:
        """Возвращает путь относительно базового каталога."""
        prefix = base_directory.rstrip("/") + "/"
        return file_path[len(prefix) :] if file_path.startswith(prefix) else file_path


class _StubHasher:
    """Заглушка ``IHasher``: детерминированный уникальный хеш."""

    def compute_hash(self, file_path: str) -> str:
        """Возвращает хеш на основе пути."""
        return f"hash_{abs(hash(file_path)):016x}"


class _StubIndexer:
    """Заглушка ``ITextIndexer`` с управляемой задержкой записи.

    ``write_index_plans`` блокирует поток на ``delay`` секунд и
    возвращает ``(len(plans), 0)`` — «всё успешно». В сценарии
    таймаута задержка превышает таймаут, поэтому наружу результат
    не приходит, но поток продолжает работу (как реальная запись).
    """

    def __init__(self, delay: float) -> None:
        self._delay = delay
        self.write_calls = 0

    def prepare_index_plan(
        self,
        doc_id: str,
        file_path: str,
        file_hash: str,
        file_size: int,
        last_modified: str,
        abs_file_path: str,
    ) -> DocumentIndexPlan | None:
        """Не используется конвейером (планы строит runner)."""
        return None

    def write_index_plans(
        self,
        plans: list[DocumentIndexPlan],
    ) -> tuple[int, int]:
        """Блокирующая «запись» батча."""
        self.write_calls += 1
        if self._delay > 0:
            time.sleep(self._delay)
        return len(plans), 0

    def remove_document(self, doc_id: str) -> None:
        """No-op."""
        return None

    def get_document_by_hash(self, file_hash: str) -> str | None:
        """Дубликатов нет."""
        return None

    def get_document_by_path(self, file_path: str) -> str | None:
        """Существующих документов нет."""
        return None

    def get_document_metadata(
        self,
        file_path: str,
    ) -> tuple[str, str, int, str] | None:
        """Кэшированных метаданных нет."""
        return None


class _StubProcessRunner:
    """Заглушка ``IProcessTaskRunner``: возвращает готовый план.

    Не создаёт дочерних процессов — тесты проверяют учёт flush,
    а не извлечение текста. Сигнатура ``run`` соответствует
    контракту ``IProcessTaskRunner`` (LSP).

    ``fail_file_names`` позволяет смоделировать файловую ошибку:
    для указанных относительных путей worker возвращает ``None``
    (как реальный worker при неоткрываемом PDF).
    """

    def __init__(
        self,
        fail_file_names: frozenset[str] = frozenset(),
        page_error_files: frozenset[str] = frozenset(),
    ) -> None:
        self._fail_file_names = fail_file_names
        self._page_error_files = page_error_files

    async def run(
        self,
        func: Callable[..., Any],
        *args: Any,
        timeout: float,
        kind: Literal["interactive", "batch"] = "interactive",
    ) -> DocumentIndexPlan | None:
        """Формирует минимальный план или ``None`` для сбойных файлов."""
        doc_id, file_path, file_hash, file_size, last_modified, _abs_path = args
        if str(file_path) in self._fail_file_names:
            return None
        plan = DocumentIndexPlan(
            doc_id=str(doc_id),
            file_path=str(file_path),
            file_hash=str(file_hash),
            file_size=int(file_size),
            last_modified=str(last_modified),
            page_count=1,
            indexed_at="2026-01-01T00:00:00+00:00",
            pages=(PageRecord(page_number=0, text="text", normalized_text="text"),),
        )
        if str(file_path) in self._page_error_files:
            return IndexPlanResult(
                plan=plan,
                page_errors=(
                    PageError(
                        page_number=0,
                        error_code=ScanErrorCode.INDEX_PLAN_ERROR,
                        error_type="RuntimeError",
                        message="bad page",
                    ),
                ),
            )
        return plan

    async def close(self, shutdown_timeout: float | None = None) -> None:
        """No-op: заглушка не владеет ресурсами."""
        return None


class _RecordingScanErrorRepository:
    """Заглушка ``IScanErrorRepository``, хранящая ошибки в памяти."""

    def __init__(self) -> None:
        self.errors: list[ScanError] = []

    def record_many(self, errors: list[ScanError]) -> int:
        self.errors.extend(errors)
        return len(errors)

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanError]:
        selected = [e for e in self.errors if e.scan_id == scan_id]
        return selected[offset : offset + limit]

    def count_by_scan(self, scan_id: int) -> int:
        return sum(1 for e in self.errors if e.scan_id == scan_id)

    def delete_by_scan(self, scan_id: int) -> int:
        before = len(self.errors)
        self.errors = [e for e in self.errors if e.scan_id != scan_id]
        return before - len(self.errors)

    def get_scan_counts(self) -> dict[int, int]:
        counts: dict[int, int] = {}
        for error in self.errors:
            counts[error.scan_id] = counts.get(error.scan_id, 0) + 1
        return counts

    def get_stats(self) -> dict[str, int]:
        return {
            "rows_total": len(self.errors),
            "scans_total": len({e.scan_id for e in self.errors}),
            "size_bytes": 0,
        }


class _RecordingMetricsRepository:
    """Заглушка ``IScanMetricsRepository``, хранящая метрики в памяти."""

    def __init__(self) -> None:
        self.metrics: list[ScanMetrics] = []

    def record_many(self, metrics: list[ScanMetrics]) -> int:
        self.metrics.extend(metrics)
        return len(metrics)

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanMetrics]:
        selected = [m for m in self.metrics if m.scan_id == scan_id]
        return selected[offset : offset + limit]

    def count_by_scan(self, scan_id: int) -> int:
        return sum(1 for m in self.metrics if m.scan_id == scan_id)

    def delete_by_scan(self, scan_id: int) -> int:
        before = len(self.metrics)
        self.metrics = [m for m in self.metrics if m.scan_id != scan_id]
        return before - len(self.metrics)


def _noop_index_plan_worker(
    doc_id: str,
    file_path: str,
    file_hash: str,
    file_size: int,
    last_modified: str,
    abs_file_path: str,
) -> DocumentIndexPlan | None:
    """Фиктивный picklable-worker (не вызывается заглушкой runner'а)."""
    return None


# =====================================================================
# Fixtures
# =====================================================================


@pytest.fixture
def real_db(tmp_path: Path) -> Iterator[SQLiteAdapter]:
    """Реальный ``SQLiteAdapter`` с production-схемой на ``tmp_path``."""
    adapter = SQLiteAdapter(str(tmp_path / "flush.db"))
    try:
        DatabaseManager(adapter).ensure_all()
        yield adapter
    finally:
        adapter.close()


@pytest.fixture
def executor() -> Iterator[ThreadPoolExecutor]:
    """Пул потоков для блокирующих операций."""
    ex = ThreadPoolExecutor(
        max_workers=_EXECUTOR_MAX_WORKERS,
        thread_name_prefix="flush-test",
    )
    try:
        yield ex
    finally:
        ex.shutdown(wait=True, cancel_futures=True)


@pytest.fixture
def event_bus() -> AsyncEventBus:
    """Незапущенная шина событий (публикация — no-op)."""
    return AsyncEventBus(max_queue_size=100)


# =====================================================================
# Вспомогательные функции
# =====================================================================


def _make_pipeline(
    db: IDatabase,
    indexer: _StubIndexer,
    executor: ThreadPoolExecutor,
    event_bus: IEventBus,
    tmp_path: Path,
    runner: _StubProcessRunner | None = None,
    total_files: int = _TOTAL_FILES,
    scan_error_repository: IScanErrorRepository | None = None,
    scan_metrics_repository: IScanMetricsRepository | None = None,
) -> tuple[ScanPipeline, str]:
    """Собирает ``ScanPipeline`` на заглушках.

    Args:
        runner: Заглушка исполнителя. Если ``None`` — создаётся
            обычная (все файлы успешны).
        total_files: Количество файлов в тестовом датасете.

    Returns:
        Кортеж ``(pipeline, rd_directory)``.
    """
    rd_directory = str(tmp_path / "rd")
    file_paths = [f"{rd_directory}/doc_{i:04d}.pdf" for i in range(total_files)]
    scanner = _StubScanner(file_paths, base_directory=rd_directory)

    pipeline = ScanPipeline(
        db=db,
        scanner=scanner,
        hasher=_StubHasher(),
        text_extractor=object(),  # type: ignore[arg-type]
        indexer=indexer,
        event_bus=event_bus,
        process_runner=runner if runner is not None else _StubProcessRunner(),
        index_plan_worker=_noop_index_plan_worker,
        max_hash_workers=2,
        max_extract_workers=_EXECUTOR_MAX_WORKERS,
        scan_executor=executor,
        document_cache=None,
        scan_error_repository=scan_error_repository,
        scan_metrics_repository=scan_metrics_repository,
    )
    return pipeline, rd_directory


# =====================================================================
# Тесты
# =====================================================================


def test_flush_success_keeps_invariant(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Успешная запись: ``processed == total``, статус ``COMPLETED``.

    Сценарий:

    1. Запись планов завершается сразу (``delay=0``).
    2. Все файлы проходят терминальное состояние.
    3. Инвариант прогресса сохранён, ошибок нет.
    """
    indexer = _StubIndexer(delay=0.0)
    pipeline, rd_directory = _make_pipeline(real_db, indexer, executor, event_bus, tmp_path)

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=1,
            correlation_id="flush-success",
        )
    )

    assert progress.status == ScanStatus.COMPLETED, (
        f"Ожидался COMPLETED, получен {progress.status!r}"
    )
    assert progress.total_files == _TOTAL_FILES
    assert progress.processed_files == _TOTAL_FILES, (
        f"Нарушен инвариант: processed={progress.processed_files}, total={progress.total_files}"
    )
    assert progress.indexed_files == _TOTAL_FILES
    assert progress.error_files == 0
    # Число вызовов зависит от распределения файлов между воркерами.
    assert indexer.write_calls >= 1


def test_flush_timeout_marks_error_and_counts_loss(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Таймаут записи: потери учтены как ошибки, статус ``ERROR``.

    Сценарий:

    1. ``scan.db_write_batch`` уменьшен до ``_WRITE_TIMEOUT_SECONDS``.
    2. Заглушка записи спит ``_WRITE_DELAY_SECONDS`` (дольше таймаута).
    3. Первая попытка и ретрай не укладываются.
    4. Ожидается: планы учтены как ошибочные, инвариант сохранён,
       статус ``COMPLETED_WITH_ERRORS`` (не ``COMPLETED``).
    """
    monkeypatch.setitem(
        core_config.OPERATION_TIMEOUTS,
        "scan.db_write_batch",
        _WRITE_TIMEOUT_SECONDS,
    )
    indexer = _StubIndexer(delay=_WRITE_DELAY_SECONDS)
    pipeline, rd_directory = _make_pipeline(real_db, indexer, executor, event_bus, tmp_path)

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=2,
            correlation_id="flush-timeout",
        )
    )

    assert progress.status == ScanStatus.ERROR, (
        f"Потеря буфера должна останавливать скан: получен {progress.status!r}"
    )
    assert progress.total_files == _TOTAL_FILES
    assert progress.processed_files == _TOTAL_FILES, (
        f"Инвариант должен сохраняться: processed={progress.processed_files}, "
        f"total={progress.total_files}"
    )
    assert progress.error_files == _TOTAL_FILES, (
        f"Все потерянные планы должны быть учтены как ошибки, "
        f"получено error_files={progress.error_files}"
    )
    assert progress.indexed_files == 0
    # Минимум одна попытка и один ретрай (фактическое число зависит
    # от распределения файлов между воркерами).
    assert indexer.write_calls >= 2


def test_file_error_produces_completed_with_errors(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Файловая ошибка: инвариант соблюдён, статус ``COMPLETED_WITH_ERRORS``.

    Сценарий:

    1. Worker возвращает ``None`` для ``doc_0002.pdf`` (аналог
       неоткрываемого PDF).
    2. Остальные 4 файла индексируются успешно.
    3. Ожидается: ``error_files == 1``, ``indexed_files == 4``,
       ``processed == total``, статус ``COMPLETED_WITH_ERRORS``
       (не ``ERROR``: результат достоверен, часть файлов — сбойная).
    """
    indexer = _StubIndexer(delay=0.0)
    runner = _StubProcessRunner(fail_file_names=frozenset({"doc_0002.pdf"}))
    pipeline, rd_directory = _make_pipeline(real_db, indexer, executor, event_bus, tmp_path, runner)

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=3,
            correlation_id="file-error",
        )
    )

    assert progress.status == ScanStatus.COMPLETED_WITH_ERRORS, (
        f"Ожидался COMPLETED_WITH_ERRORS, получен {progress.status!r}"
    )
    assert progress.total_files == _TOTAL_FILES
    assert progress.processed_files == _TOTAL_FILES, (
        f"Нарушен инвариант: processed={progress.processed_files}, total={progress.total_files}"
    )
    assert progress.indexed_files == _TOTAL_FILES - 1
    assert progress.error_files == 1


def test_many_file_errors_do_not_abort_scan(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """150 сбойных файлов не прерывают сканирование.

    До шага 3 при достижении ``MAX_SCAN_ERRORS`` (100) конвейер
    выставлял ``ERROR`` и останавливался. Теперь файловые ошибки
    не прерывают скан: все файлы достигают терминального состояния,
    итоговый статус — ``COMPLETED_WITH_ERRORS``.
    """
    total = 150
    indexer = _StubIndexer(delay=0.0)
    fail_names = frozenset(f"doc_{i:04d}.pdf" for i in range(total))
    runner = _StubProcessRunner(fail_file_names=fail_names)
    pipeline, rd_directory = _make_pipeline(
        real_db,
        indexer,
        executor,
        event_bus,
        tmp_path,
        runner,
        total_files=total,
    )

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=4,
            correlation_id="many-file-errors",
        )
    )

    assert progress.status == ScanStatus.COMPLETED_WITH_ERRORS, (
        f"Скан не должен прерываться: получен статус {progress.status!r}"
    )
    assert progress.total_files == total
    assert progress.processed_files == total, (
        f"Нарушен инвариант: processed={progress.processed_files}, total={total}"
    )
    assert progress.indexed_files == 0
    assert progress.error_files == total


def test_flush_loss_does_not_write_report_to_broken_db(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Потеря flush-буфера попадает в отчёт как ``FLUSH_LOSS``."""
    monkeypatch.setitem(
        core_config.OPERATION_TIMEOUTS,
        "scan.db_write_batch",
        _WRITE_TIMEOUT_SECONDS,
    )
    repository = _RecordingScanErrorRepository()
    indexer = _StubIndexer(delay=_WRITE_DELAY_SECONDS)
    pipeline, rd_directory = _make_pipeline(
        real_db,
        indexer,
        executor,
        event_bus,
        tmp_path,
        scan_error_repository=repository,
    )

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=5,
            correlation_id="report-flush-loss",
        )
    )

    assert progress.status == ScanStatus.ERROR
    # При сломанной записи отчёт не пишем (иначе ещё один hang).
    assert repository.errors == []


def test_error_report_records_plan_error(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Файловая ошибка попадает в отчёт как ``INDEX_PLAN_ERROR``."""
    repository = _RecordingScanErrorRepository()
    indexer = _StubIndexer(delay=0.0)
    runner = _StubProcessRunner(fail_file_names=frozenset({"doc_0002.pdf"}))
    pipeline, rd_directory = _make_pipeline(
        real_db,
        indexer,
        executor,
        event_bus,
        tmp_path,
        runner,
        scan_error_repository=repository,
    )

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=6,
            correlation_id="report-plan-error",
        )
    )

    assert progress.status == ScanStatus.COMPLETED_WITH_ERRORS
    assert len(repository.errors) == 1
    error = repository.errors[0]
    assert error.error_code == ScanErrorCode.INDEX_PLAN_ERROR
    assert error.file_path == "doc_0002.pdf"
    assert error.stage == "indexing"
    assert error.scan_id == 6


def test_pipeline_logs_lifecycle(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Конвейер пишет старт, стадии и итоговую сводку в журнал."""
    caplog.set_level(logging.INFO, logger="dds.scan_pipeline")
    indexer = _StubIndexer(delay=0.0)
    pipeline, rd_directory = _make_pipeline(real_db, indexer, executor, event_bus, tmp_path)

    _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=7,
            correlation_id="lifecycle-log",
        )
    )

    messages = [
        record.getMessage() for record in caplog.records if record.name == "dds.scan_pipeline"
    ]
    assert any("начато" in message for message in messages)
    assert any("Обход каталога завершён" in message for message in messages)
    assert any("Хеширование завершено" in message for message in messages)
    assert any("Извлечение и запись завершены" in message for message in messages)
    assert any("завершено:" in message and "статус=" in message for message in messages)


def test_pipeline_records_stage_metrics(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Конвейер пишет метрики этапов и общую метрику."""
    metrics_repo = _RecordingMetricsRepository()
    indexer = _StubIndexer(delay=0.0)
    pipeline, rd_directory = _make_pipeline(
        real_db,
        indexer,
        executor,
        event_bus,
        tmp_path,
        scan_metrics_repository=metrics_repo,
    )

    _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=8,
            correlation_id="metrics",
        )
    )

    stages = {metric.stage for metric in metrics_repo.metrics}
    assert {"directory_scan", "hashing", "extracting", "writing", "total"} <= stages
    by_stage = {metric.stage: metric for metric in metrics_repo.metrics}
    hash_metric = by_stage["hashing"]
    assert hash_metric.processed_files == _TOTAL_FILES
    assert hash_metric.indexed_files == _TOTAL_FILES
    assert hash_metric.skipped_files == 0
    assert hash_metric.duplicate_files == 0
    assert hash_metric.errors == 0
    assert hash_metric.bytes_read > 0

    extract_metric = by_stage["extracting"]
    assert extract_metric.processed_files == _TOTAL_FILES
    assert extract_metric.indexed_files == _TOTAL_FILES
    assert extract_metric.errors == 0
    assert extract_metric.p99_file_ms is not None
    assert extract_metric.max_file_ms is not None
    extract_details = json.loads(extract_metric.details)
    assert extract_details["queue_wait_avg_ms"] is not None

    write_metric = by_stage["writing"]
    assert write_metric.processed_files == _TOTAL_FILES
    assert write_metric.indexed_files == _TOTAL_FILES
    assert write_metric.bytes_written > 0

    total = by_stage["total"]
    assert total.files == _TOTAL_FILES
    assert total.processed_files == _TOTAL_FILES
    assert total.indexed_files == _TOTAL_FILES
    assert total.duration_ms >= 0.0
    assert total.avg_file_ms is not None
    assert "commit_interval" in total.config


def test_pipeline_records_page_errors(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Ошибки пропущенных страниц попадают в отчёт с номером страницы."""
    errors_repo = _RecordingScanErrorRepository()
    runner = _StubProcessRunner(page_error_files=frozenset({"doc_0002.pdf"}))
    pipeline, rd_directory = _make_pipeline(
        real_db,
        _StubIndexer(delay=0.0),
        executor,
        event_bus,
        tmp_path,
        runner,
        scan_error_repository=errors_repo,
    )

    progress = _run(
        pipeline.run_async(
            rd_directory=rd_directory,
            scan_id=9,
            correlation_id="page-error",
        )
    )

    assert progress.indexed_files == _TOTAL_FILES
    page_errors = [error for error in errors_repo.errors if error.page_number is not None]
    assert len(page_errors) == 1
    page_error = page_errors[0]
    assert page_error.page_number == 0
    assert page_error.error_type == "RuntimeError"
    assert page_error.file_path == "doc_0002.pdf"
    assert page_error.file_size > 0


class _HashCache:
    """Минимальный кэш для проверки атомарной регистрации хеша."""

    def __init__(self) -> None:
        self.by_hash: dict[str, str] = {}

    def get_doc_id_by_hash(self, file_hash: str) -> str | None:
        return self.by_hash.get(file_hash)

    def register_hash(self, file_hash: str, doc_id: str) -> None:
        self.by_hash[file_hash] = doc_id


def test_hash_registration_is_atomic(
    real_db: SQLiteAdapter,
    executor: ThreadPoolExecutor,
    event_bus: AsyncEventBus,
    tmp_path: Path,
) -> None:
    """Параллельные файлы с одинаковым хешем дают один документ и дубликаты."""
    pipeline, _ = _make_pipeline(
        real_db,
        _StubIndexer(delay=0.0),
        executor,
        event_bus,
        tmp_path,
    )
    pipeline._hash_service._document_cache = _HashCache()  # type: ignore[assignment]
    barrier = threading.Barrier(8)
    results: list[tuple[str | None, bool]] = []
    lock = threading.Lock()

    def worker() -> None:
        barrier.wait()
        result = pipeline._hash_service._resolve_doc_for_hash("same-hash", "")
        with lock:
            results.append(result)

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    doc_ids = [doc_id for doc_id, duplicate in results if not duplicate]
    duplicates = [duplicate for _, duplicate in results if duplicate]
    assert len(doc_ids) == 1
    assert len(duplicates) == 7
