"""
Конвейер параллельного сканирования.

Класс ``ScanPipeline`` реализует параллельный конвейер сканирования
каталога рабочей документации из четырёх этапов, связанных через
``asyncio.Queue``:

Этап 1: Сканирование каталога (через пул потоков)
    ``IScanner.scan_directory()`` → ``_file_queue``

Этап 2: Ленивое хеширование (через пул потоков)
    ``_file_queue`` → проверка метаданных и хеша → ``_extract_queue``
    Обновление счётчиков ``skipped_files``, ``duplicate_files``, ``error_files``.

Этап 3: Формирование планов индексации (через ``IProcessTaskRunner``)
    ``_extract_queue`` → ``process_runner.run(index_plan_worker, ...)`` →
    буфер → ``TextIndexer.write_index_plans`` → БД
    Обновление счётчиков ``indexed_files``, ``error_files``.

Этап 4: Запись в БД (внутри этапа 3, батчевая)
    ``IIndexWriter`` → ``SQLiteAdapter.execute_write_batched_documents``
    (``threading.Lock``)

Архитектурные решения:

+-------------------------------+------------------------------------------+
| Решение                       | Обоснование                              |
+===============================+==========================================+
| Точный трекинг прогресса      | Счётчик ``processed_files`` инкременти-  |
| (исправление UI-бага)         | руется только когда файл достигает       |
|                               | терминального состояния (пропущен,       |
|                               | дубликат, ошибка или успешно записан).   |
|                               | Это предотвращает ситуацию, когда        |
|                               | прогресс показывает 100% на этапе        |
|                               | хеширования, хотя извлечение текста      |
|                               | ещё продолжается.                        |
+-------------------------------+------------------------------------------+
| Выделенный пул потоков        | Все блокирующие операции выносятся в     |
| (``scan_executor``)           | выделенный пул потоков. Это предотвра-   |
|                               | щает конкуренцию с веб-запросами.        |
+-------------------------------+------------------------------------------+
| ``asyncio.Queue``             | Неблокирующая координация. ``maxsize``   |
| между этапами                 | предотвращает переполнение памяти        |
|                               | (backpressure).                          |
+-------------------------------+------------------------------------------+
| Использование ``HashResult``  | Явное разделение исходов хеширования     |
|                               | (``HashOutcome``) позволяет точно        |
|                               | классифицировать файлы и обновлять       |
|                               | соответствующие счётчики прогресса.      |
+-------------------------------+------------------------------------------+
| Кэширование таблицы           | Перед фазой хеширования таблица          |
| ``documents`` в памяти        | ``documents`` загружается в память       |
|                               | одним SELECT-запросом. Три запроса       |
|                               | к БД на каждый файл заменены поиском     |
|                               | в словаре за O(1).                       |
+-------------------------------+------------------------------------------+
| Публикация только важных      | Публикуются только ошибки и прогресс     |
| событий                       | (не чаще одного раза в секунду на        |
|                               | конвейер).                               |
+-------------------------------+------------------------------------------+
| Батчевая запись планов        | Запись группы планов через               |
| (Фаза 3/5)                    | ``SAVEPOINT`` и батчевые ``COMMIT``      |
|                               | снижает количество коммитов и            |
|                               | ускоряет массовое индексирование.        |
+-------------------------------+------------------------------------------+
| Таймауты блокирующих          | Все критичные блокирующие операции       |
| операций                      | обёрнуты в ``run_with_timeout``          |
|                               | из ``timeout_guard``. При срабатывании   |
|                               | таймаута публикуется событие             |
|                               | ``OperationTimedOut`` на уровне WARNING. |
+-------------------------------+------------------------------------------+
| Проброс ``CancelledError``    | При отмене задачи извне                  |
|                               | (``task.cancel()``) конвейер             |
|                               | пробрасывает ``CancelledError`` для      |
|                               | корректной обработки в                   |
|                               | ``ScanOrchestrator.run_primary_scan``.   |
+-------------------------------+------------------------------------------+
| Отслеживание зависших         | При таймауте формирования плана          |
| процессов                     | трекер фиксирует зависший процесс        |
|                               | (``record_stuck_process``). Метрика      |
|                               | используется для диагностики:            |
|                               | ``ProcessTaskRunner`` сам убивает        |
|                               | зависший процесс при срабатывании        |
|                               | таймаута, следующий вызов стартует       |
|                               | штатно.                                  |
+-------------------------------+------------------------------------------+
| Безопасное завершение при     | При отмене сканирования остаток буфера   |
| отмене                        | не записывается в БД. При вынужденном    |
|                               | сбросе (RuntimeError, timeout) потери    |
|                               | логируются через ``_log_buffer_loss``.   |
+-------------------------------+------------------------------------------+
| Отмена через ``asyncio.Event``| Механика отмены построена на             |
|                               | ``_cancel_event`` (не на булевом флаге). |
|                               | Воркеры ожидают задачу через             |
|                               | ``_wait_task_or_cancel``, а отправляют   |
|                               | результаты через ``_put_or_cancel``.     |
|                               | Оба используют ``asyncio.wait`` с        |
|                               | приоритетом отмены: при одновременной    |
|                               | готовности — побеждает отмена.           |
+-------------------------------+------------------------------------------+
| Уникальный тип ``_QueueSentinel``| Маркер завершения очереди — не         |
|                               | ``None``, а экземпляр класса             |
|                               | ``_QueueSentinel``. Это позволяет        |
|                               | различить сентинел и сигнал отмены       |
|                               | (``None``), которые иначе совпали бы.    |
+-------------------------------+------------------------------------------+
| ``_put_or_cancel``            | Симметричен ``_wait_task_or_cancel``:    |
|                               | защищает ``queue.put`` от блокировки при |
|                               | заполненной очереди и установленном      |
|                               | ``_cancel_event``. Обязателен для        |
|                               | предотвращения deadlock: без него        |
|                               | продюсеры (hash-воркеры) блокируются на  |
|                               | ``put`` в заполненную ``_extract_queue``,|
|                               | не проверяя отмену.                      |
+-------------------------------+------------------------------------------+
| Очереди создаются в          | Поля ``_file_queue`` и ``_extract_queue``|
| ``__init__``                  | инициализируются сразу, чтобы их тип был |
|                               | non-Optional. В ``run_async`` поля       |
|                               | **пересоздаются** свежими экземплярами — |
|                               | это очищает очереди между запусками без  |
|                               | введения ``| None`` в тип поля.          |
+-------------------------------+------------------------------------------+
| Generic-типизация             | ``_wait_task_or_cancel`` и               |
| вспомогательных методов       | ``_put_or_cancel`` параметризованы       |
|                               | ``TypeVar`` по типу элементов очереди.   |
|                               | Это позволяет mypy корректно сузить тип  |
|                               | элемента после ``isinstance``-проверок   |
|                               | (``str | _QueueSentinel`` → ``str``).    |
+-------------------------------+------------------------------------------+
| Формирование плана через      | Приоритетный путь: ``build_index_plan``  |
| ``IProcessTaskRunner``        | выполняется в subprocess через           |
| (Фаза 5, ADR-005)             | ``process_runner.run(index_plan_worker,  |
|                               | ...)``. Это обеспечивает изоляцию        |
|                               | состояния (forkserver) и устойчивость    |
|                               | к сегфолтам PyMuPDF. Worker-функция      |
|                               | передаётся как ``Callable`` без импорта  |
|                               | ``subprocess_tasks`` в application       |
|                               | (сохраняет контракт                       |
|                               | ``subprocess-tasks-isolation``).         |
+-------------------------------+------------------------------------------+
| Отсутствие потокового         | Ранее существовал fallback:              |
| fallback                      | ``indexer.prepare_document_queries`` в   |
|                               | ``scan_executor``. Удалён в Фазе 5:      |
|                               | production всегда передаёт               |
|                               | ``process_runner`` и ``index_plan_worker``|
|                               | через DI из composition root.            |
+-------------------------------+------------------------------------------+
| Учёт flush (шаг 1)            | Финальный сброс буфера планов больше не  |
|                               | теряет счётчики молча: при таймауте —    |
|                               | одна повторная попытка (запись           |
|                               | идемпотентна по ``doc_id``), затем потери |
|                               | учитываются как ошибки, воркер           |
|                               | останавливается, а сканирование          |
|                               | помечается ``COMPLETED_WITH_ERRORS``.    |
|                               | В конце проверяется инвариант            |
|                               | ``processed_files == total_files``;      |
|                               | его нарушение — ``ERROR``.               |
+-------------------------------+------------------------------------------+

Принципы:
- Application layer: оркестрирует, не содержит бизнес-логики.
- DIP: зависит от абстракций, реализации через DI.
- Публикует важные события через шину; дополнительно пишет в
  ``dds.scan_pipeline`` собственный журнал жизненного цикла
  (старт, стадии, итоговая сводка) и per-file DEBUG.
- Конвейер является асинхронной корутиной.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass
from typing import Any, Final, TypeVar

from ..domain import config
from ..domain.events import FileProcessingFailed
from ..domain.index_plan import DocumentIndexPlan, IndexPlanResult
from ..domain.interfaces import (
    IDatabase,
    IDocumentCache,
    IEventBus,
    IHasher,
    IProcessTaskRunner,
    IScanErrorRepository,
    IScanMetricsRepository,
    IScanner,
    ITextExtractor,
    ITextIndexer,
)
from ..domain.models import (
    HashOutcome,
    HashResult,
    ScanError,
    ScanErrorCode,
    ScanMetrics,
    ScanProgress,
    ScanStatus,
)
from .async_utils import run_blocking_in_executor
from .progress_tracker import ScanProgressTracker
from .timeout_guard import run_with_timeout

# ----------------------------------------------------------------------
# Логгер конвейера
# ----------------------------------------------------------------------

_logger = logging.getLogger("dds.scan_pipeline")
"""Логгер конвейера.

INFO — старт/завершение сканирования, длительности стадий,
итоговая сводка счётчиков. DEBUG — per-file исходы (полезно при
разборе проблемных каталогов). WARNING/ERROR — потеря буфера,
сбои записи отчёта и прочие аномалии. Остальные события
публикуются через шину событий."""


# ----------------------------------------------------------------------
# Обобщённый тип для элементов очередей
# ----------------------------------------------------------------------

_T = TypeVar("_T")
"""Параметр типа для ``_wait_task_or_cancel`` и ``_put_or_cancel``.

Позволяет mypy корректно связать тип элемента, отправляемого в
очередь, с типом возвращаемого значения. После ``isinstance``-
проверок в вызывающем коде mypy сужает union-тип (например,
``str | _QueueSentinel`` → ``str``), устраняя необходимость
в ``cast`` или ``# type: ignore``.
"""


# ----------------------------------------------------------------------
# Модель данных для передачи между этапами конвейера
# ----------------------------------------------------------------------


@dataclass
class _FileTask:
    """Задача обработки одного файла в конвейере.

    Передаётся между этапами через ``asyncio.Queue``.

    Заполнение полей по этапам:

    +--------------------+-----------+------------------------------------+
    | Поле               | Этап      | Описание                           |
    +====================+===========+====================================+
    | ``abs_file_path``  | 1         | Абсолютный путь к файлу.           |
    +--------------------+-----------+------------------------------------+
    | ``relative_path``  | 1         | Относительный путь от каталога РД. |
    +--------------------+-----------+------------------------------------+
    | ``file_hash``      | 2         | Хеш файла (SHA-256).               |
    +--------------------+-----------+------------------------------------+
    | ``file_size``      | 2         | Размер файла в байтах.             |
    +--------------------+-----------+------------------------------------+
    | ``last_modified``  | 2         | Дата изменения (ISO 8601).         |
    +--------------------+-----------+------------------------------------+
    | ``doc_id``         | 2         | UUID (новый) или существующий      |
    |                    |           | ``doc_id`` (переиндексация).       |
    +--------------------+-----------+------------------------------------+
    """

    abs_file_path: str
    relative_path: str
    file_hash: str = ""
    file_size: int = 0
    last_modified: str = ""
    doc_id: str = ""
    enqueued_at: float = 0.0


# ----------------------------------------------------------------------
# Сигнальный объект для завершения очереди
# ----------------------------------------------------------------------


class _QueueSentinel:
    """Уникальный маркер завершения очереди.

    Экземпляр класса создаётся один раз на уровне модуля
    (константа ``_QUEUE_SENTINEL``). Воркеры распознают его через
    проверку ``is _QUEUE_SENTINEL``. Отдельный класс нужен, чтобы
    отличать маркер от ``None`` (сигнал кооперативной отмены):
    при использовании ``None`` в качестве сентинела оба сигнала
    совпали бы, и воркер не смог бы отличить нормальное завершение
    от отмены.

    Атрибутов нет: класс используется как уникальный тип-маркер.
    """

    __slots__ = ()


_QUEUE_SENTINEL: Final = _QueueSentinel()
"""Единственный экземпляр маркера завершения очереди.

Передаётся через очереди ``_file_queue`` и ``_extract_queue``,
чтобы воркеры корректно завершили цикл обработки после того,
как продюсер закончил отправку задач.
"""


# ----------------------------------------------------------------------
# Конвейер параллельного сканирования
# ----------------------------------------------------------------------


class ScanPipeline:
    """
    Конвейер параллельного сканирования.

    Оркестрирует параллельное сканирование каталога РД через
    этапы, связанные ``asyncio.Queue``.

    Точный трекинг прогресса (исправление UI-бага):
    Счётчик ``processed_files`` представляет собой сумму
    терминальных состояний файла:

    ``processed_files = indexed_files + duplicate_files +
    skipped_files + error_files``.

    Файл считается «обработанным» только когда он полностью
    прошёл конвейер (записан в БД, отклонён как дубликат,
    пропущен без изменений или завершился с ошибкой).
    Это гарантирует, что прогресс-бар в UI отражает реальную
    нагрузку на систему, включая тяжёлую фазу формирования
    планов индексации.

    Отмена (скорректированный план):
    Механика отмены построена на ``asyncio.Event`` — ``_cancel_event``.
    Воркеры ожидают задачу через ``_wait_task_or_cancel`` и
    отправляют результаты через ``_put_or_cancel``. Оба метода
    используют ``asyncio.wait`` с двумя задачами: операцией с
    очередью и ``cancel_event.wait()``. При одновременной
    готовности обеих задач приоритет отдаётся отмене.

    Отмена ``cancel()`` не прерывает задачу asyncio — она лишь
    устанавливает флаг. Это кооперативная отмена: воркеры
    завершаются сами, после текущей операции.

    Внешняя отмена через ``task.cancel()`` приводит к тому, что
    ``run_async`` перехватывает ``CancelledError``, устанавливает
    статус ``INTERRUPTED`` и пробрасывает исключение дальше.

    Таймауты блокирующих операций:
    Все критичные блокирующие операции обёрнуты в
    ``run_with_timeout`` из ``timeout_guard``.

    Отслеживание зависших процессов:
    При таймауте формирования плана трекер фиксирует зависший
    процесс через ``record_stuck_process()``. Метрика используется
    для диагностики; ``ProcessTaskRunner`` сам убивает зависший
    процесс при срабатывании таймаута, поэтому автоматическое
    переключение на потоковый fallback не требуется.

    Безопасное завершение при отмене:
    При отмене сканирования (``_cancel_event.is_set()``) остаток
    буфера планов **не записывается** в БД. При вынужденном
    сбросе потери логируются через ``_log_buffer_loss``.

    Атрибуты очередей:
    Поля ``_file_queue`` и ``_extract_queue`` создаются в
    :meth:`__init__` (тип non-Optional) и **пересоздаются** в
    :meth:`run_async` для каждого нового запуска. Это даёт две
    гарантии:

    - mypy не выводит ``| None`` из-за отложенной инициализации;
    - очереди гарантированно пусты перед каждым запуском (важно
      при повторных вызовах ``run_async`` в рамках одного процесса).

    Формирование планов индексации (Фаза 5, ADR-005):
    Извлечение текста и формирование ``DocumentIndexPlan``
    выполняется в subprocess через ``IProcessTaskRunner``. Это даёт
    изоляцию состояния и устойчивость к сегфолтам PyMuPDF.
    Worker-функция (``index_plan_worker``) передаётся как
    ``Callable`` из composition root (``lifespan.py``). Потоковый
    fallback удалён в Фазе 5: в production ``process_runner`` и
    ``index_plan_worker`` всегда передаются.

    Attributes:

    +-------------------------+-------------------------------------------+
    | Атрибут                 | Описание                                  |
    +=========================+===========================================+
    | ``_db``                 | Абстракция базы данных (read-операции).   |
    +-------------------------+-------------------------------------------+
    | ``_scanner``            | Абстракция сканера каталога.              |
    +-------------------------+-------------------------------------------+
    | ``_hasher``             | Абстракция хешера файлов.                 |
    +-------------------------+-------------------------------------------+
    | ``_text_extractor``     | Абстракция извлекателя текста.            |
    +-------------------------+-------------------------------------------+
    | ``_indexer``            | Абстракция индексатора текстового слоя.   |
    +-------------------------+-------------------------------------------+
    | ``_event_bus``          | Шина событий для публикации.              |
    +-------------------------+-------------------------------------------+
    | ``_tracker``            | Трекер прогресса и троттлинга.            |
    +-------------------------+-------------------------------------------+
    | ``_document_cache``     | Кэш метаданных документов или ``None``.   |
    +-------------------------+-------------------------------------------+
    | ``_process_runner``     | Исполнитель subprocess-задач              |
    |                         | (``IProcessTaskRunner``). Обязателен.     |
    +-------------------------+-------------------------------------------+
    | ``_index_plan_worker``  | Picklable-функция формирования плана      |
    |                         | индексации одного PDF в subprocess.       |
    |                         | Обязательна.                              |
    +-------------------------+-------------------------------------------+
    | ``_cancel_event``       | ``asyncio.Event`` для кооперативной       |
    |                         | отмены. Создаётся в ``run_async``,        |
    |                         | устанавливается в ``cancel()``.           |
    +-------------------------+-------------------------------------------+
    | ``_file_queue``         | Очередь между этапами 1 и 2 (тип          |
    |                         | ``Queue[str | _QueueSentinel]``).         |
    +-------------------------+-------------------------------------------+
    | ``_extract_queue``      | Очередь между этапами 2 и 3 (тип          |
    |                         | ``Queue[_FileTask | _QueueSentinel]``).   |
    +-------------------------+-------------------------------------------+
    """

    def __init__(
        self,
        db: IDatabase,
        scanner: IScanner,
        hasher: IHasher,
        text_extractor: ITextExtractor,
        indexer: ITextIndexer,
        event_bus: IEventBus,
        process_runner: IProcessTaskRunner,
        index_plan_worker: Callable[..., Any],
        max_hash_workers: int | None = None,
        max_extract_workers: int | None = None,
        scan_executor: Executor | None = None,
        document_cache: IDocumentCache | None = None,
        scan_error_repository: IScanErrorRepository | None = None,
        scan_metrics_repository: IScanMetricsRepository | None = None,
    ) -> None:
        """
        Инициализирует конвейер параллельного сканирования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Сохранение ссылок на зависимости.                   |
        +---+-----------------------------------------------------+
        | 2 | Инициализация ``_tracker`` через                     |
        |   | ``ScanProgressTracker(event_bus)``.                  |
        +---+-----------------------------------------------------+
        | 3 | Сохранение ``_document_cache``.                      |
        +---+-----------------------------------------------------+
        | 4 | Сохранение ``_process_runner`` и                     |
        |   | ``_index_plan_worker`` (формирование планов в       |
        |   | subprocess).                                         |
        +---+-----------------------------------------------------+
        | 5 | Инициализация ``_cancel_event = None``. Событие      |
        |   | создаётся в ``run_async``.                          |
        +---+-----------------------------------------------------+
        | 6 | Создание очередей ``_file_queue`` и                  |
        |   | ``_extract_queue`` с ``maxsize`` (backpressure).     |
        |   | Очереди создаются здесь, а не в ``run_async``,       |
        |   | чтобы тип поля был non-Optional. В ``run_async``     |
        |   | они пересоздаются — очищаются между запусками.      |
        +---+-----------------------------------------------------+

        Параметры:

        +----------------------+--------------------------------------+
        | Параметр             | Описание                             |
        +======================+======================================+
        | ``db``               | Реализация ``IDatabase`` для доступа |
        |                      | к БД (read-операции).                |
        +----------------------+--------------------------------------+
        | ``scanner``          | Реализация ``IScanner`` для          |
        |                      | сканирования каталога.               |
        +----------------------+--------------------------------------+
        | ``hasher``           | Реализация ``IHasher`` для           |
        |                      | хеширования файлов.                  |
        +----------------------+--------------------------------------+
        | ``text_extractor``   | Реализация ``ITextExtractor`` для    |
        |                      | извлечения текста.                   |
        +----------------------+--------------------------------------+
        | ``indexer``          | Реализация ``ITextIndexer`` для      |
        |                      | подготовки и записи индекса.         |
        +----------------------+--------------------------------------+
        | ``event_bus``        | Шина событий для публикации событий. |
        +----------------------+--------------------------------------+
        | ``process_runner``   | Приоритетный исполнитель             |
        |                      | subprocess-задач (``IProcessTaskRunner``).|
        |                      | Обязателен; формирование планов      |
        |                      | индексации выполняется через         |
        |                      | ``process_runner.run(index_plan_worker, ...)``.|
        +----------------------+--------------------------------------+
        | ``index_plan_worker``| Picklable-функция формирования плана |
        |                      | индексации одного PDF. Передаётся    |
        |                      | как ``Callable`` без импорта         |
        |                      | ``subprocess_tasks`` в application.  |
        |                      | Обязателен.                          |
        +----------------------+--------------------------------------+
        | ``scan_executor``    | Выделенный пул потоков для           |
        |                      | блокирующих операций сканирования.   |
        |                      | Если ``None``, используется          |
        |                      | дефолтный пул потоков.               |
        +----------------------+--------------------------------------+
        | ``document_cache``   | Кэш метаданных документов. Если      |
        |                      | ``None``, используется прямое        |
        |                      | обращение к БД через ``ITextIndexer``.|
        +----------------------+--------------------------------------+
        | ``scan_error_repository`` | Репозиторий отчёта об ошибках  |
        |                      | (``IScanErrorRepository``). Если     |
        |                      | ``None``, ошибки не сохраняются      |
        |                      | (тесты, сценарии без БД).            |
        +----------------------+--------------------------------------+
        """
        self._db = db
        self._scanner = scanner
        self._hasher = hasher
        self._text_extractor = text_extractor
        self._indexer = indexer
        self._event_bus = event_bus
        self._max_hash_workers = (
            max_hash_workers if max_hash_workers is not None else config.SCAN_HASH_WORKERS
        )
        self._max_extract_workers = (
            max_extract_workers if max_extract_workers is not None else config.SCAN_EXTRACT_WORKERS
        )
        self._cancel_event: asyncio.Event | None = None
        self._tracker = ScanProgressTracker(event_bus)
        self._rd_directory: str = ""
        self._correlation_id: str = ""
        self._scan_id: int = 0
        self._stage_durations_ms: dict[str, float] = {}
        self._file_durations_ms: list[float] = []
        self._write_durations_ms: list[float] = []
        self._total_bytes: int = 0
        self._hash_snapshot: ScanProgress | None = None
        self._extract_snapshot: ScanProgress | None = None
        self._hash_skipped: int = 0
        self._hash_duplicates: int = 0
        self._hash_errors: int = 0
        self._hash_to_index: int = 0
        self._hash_bytes_read: int = 0
        self._extract_attempted: int = 0
        self._extract_indexed: int = 0
        self._extract_errors: int = 0
        self._write_success: int = 0
        self._write_failed: int = 0
        self._write_bytes: int = 0
        self._queue_wait_ms: list[float] = []
        self._process_overhead_ms: list[float] = []
        self._hash_registry_lock = threading.Lock()
        # Очереди создаются сразу с non-Optional типами. В run_async
        # они пересоздаются свежими экземплярами для изоляции
        # между запусками. Создание asyncio.Queue вне event loop
        # безопасно: примитив не привязывается к loop'у до первой
        # блокирующей операции.
        self._file_queue: asyncio.Queue[str | _QueueSentinel] = asyncio.Queue(
            maxsize=config.SCAN_QUEUE_MAX_SIZE
        )
        self._extract_queue: asyncio.Queue[_FileTask | _QueueSentinel] = asyncio.Queue(
            maxsize=config.SCAN_QUEUE_MAX_SIZE
        )
        self._scan_executor = scan_executor
        self._document_cache = document_cache
        self._scan_error_repository = scan_error_repository
        self._scan_metrics_repository = scan_metrics_repository
        self._process_runner = process_runner
        self._index_plan_worker = index_plan_worker

    # ------------------------------------------------------------------
    # Вспомогательные методы
    # ------------------------------------------------------------------

    def _log_buffer_loss(self, count: int, reason: str) -> None:
        """Логирует потерю несохранённых планов.

        Вызывается при вынужденном сбросе буфера в финальном
        ``flush_buffer`` при отмене сканирования (``CancelledError``
        или установленный ``_cancel_event``). Непреднамеренные
        потери (таймаут записи, ошибки БД) обрабатываются в
        :meth:`_handle_buffer_loss`.

        Логирование выполняется через стандартный ``logging``, а не
        через шину событий: это не ошибка обработки конкретного файла,
        а отмена на уровне конвейера.

        Args:
            count: Количество потерянных планов в буфере.
            reason: Краткое описание причины (например,
                ``"timeout"``, ``"RuntimeError: ..."``).
        """
        _logger.warning(
            "Потеряно %d планов при финальном flush (причина: %s)",
            count,
            reason,
        )

    async def _handle_buffer_loss(
        self,
        plans: list[DocumentIndexPlan],
        reason: str,
        duration_ms: float = 0.0,
    ) -> None:
        """Учитывает потерю планов при неудачном flush.

        Вызывается из ``flush_buffer`` после исчерпания ретрая
        (таймаут, ``RuntimeError`` закрытого executor'а,
        ``sqlite3.Error``). В отличие от ``_log_buffer_loss``
        (сознательная потеря при отмене), здесь потеря
        **непреднамеренная**: результат записи неизвестен.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``_logger.error``: количество и причина потери.     |
        +---+-----------------------------------------------------+
        | 2 | ``record_extract_result(0, count)``: планы          |
        |   | учитываются как ошибочные — инвариант               |
        |   | ``processed == total`` сохраняется.                 |
        +---+-----------------------------------------------------+
        | 3 | ``set_status(COMPLETED_WITH_ERRORS)``: инвариант    |
        |   | ``processed == total`` сохранён (потери учтены как  |
        |   | ошибки), но сканирование нельзя назвать полностью   |
        |   | успешным.                                           |
        +---+-----------------------------------------------------+
        | 4 | Запись ошибок ``FLUSH_LOSS`` в отчёт                |
        |   | (``IScanErrorRepository``), если он передан.        |
        +---+-----------------------------------------------------+

        Примечание:
            Фоновый поток записи мог завершиться успешно
            (``asyncio.wait_for`` отменяет ожидание, но не поток).
            Поэтому документы могут фактически присутствовать в БД;
            повторный скан распознает их по хешу. Консервативный
            учёт как ошибок гарантирует достоверность индикации.

        Args:
            plans: Потерянные планы (могут быть записаны в БД
                фоновым потоком).
            reason: Причина (например, ``"TimeoutError: ..."``).
        """
        count = len(plans)
        _logger.error(
            "Потеряно %d планов при flush (причина: %s, duration_ms=%.1f); "
            "планы учтены как ошибочные, сканирование остановлено (ERROR).",
            count,
            reason,
            duration_ms,
        )
        self._write_failed += count
        self._tracker.record_extract_result(0, count)
        # Потеря буфера после ретрая означает, что запись в БД
        # не работает. Продолжать скан нельзя: extract-воркеры
        # выйдут, hash-воркеры должны остановиться, иначе очередь
        # переполнится и TaskGroup зависнет. Отчёт в сломанную БД
        # не пишем — только лог.
        self._tracker.set_status(ScanStatus.ERROR)
        if self._cancel_event is not None:
            self._cancel_event.set()

    async def _record_scan_errors(self, errors: list[ScanError]) -> None:
        """Записывает ошибки в отчёт (best-effort).

        Ошибка записи отчёта не должна прерывать сканирование:
        исключение логируется на уровне WARNING, скан продолжается.

        Args:
            errors: Записи об ошибках.
        """
        repository = self._scan_error_repository
        if repository is None or not errors:
            return
        try:
            await run_blocking_in_executor(
                self._scan_executor,
                repository.record_many,
                errors,
            )
        except Exception as e:
            _logger.warning(
                "Не удалось записать %d ошибок сканирования: %s",
                len(errors),
                e,
            )

    async def _record_scan_error(
        self,
        file_path: str,
        stage: str,
        error_code: ScanErrorCode,
        message: str = "",
        doc_id: str | None = None,
        *,
        page_number: int | None = None,
        error_type: str = "",
        attempt: int = 1,
        duration_ms: float = 0.0,
        file_size: int = 0,
    ) -> None:
        """Записывает одну ошибку в отчёт (best-effort).

        Args:
            file_path: Относительный путь файла.
            stage: Этап обработки (``hashing``/``indexing``/``writing``).
            error_code: Классифицированная причина.
            message: Описание ошибки.
            doc_id: Идентификатор документа, если известен.
            page_number: Номер страницы для постраничной ошибки.
            error_type: Класс исключения/причины.
            attempt: Номер попытки.
            duration_ms: Длительность операции к моменту ошибки.
            file_size: Размер файла.
        """
        await self._record_scan_errors(
            [
                ScanError(
                    scan_id=self._scan_id,
                    file_path=file_path,
                    stage=stage,
                    error_code=error_code,
                    message=message,
                    doc_id=doc_id,
                    page_number=page_number,
                    error_type=error_type,
                    attempt=attempt,
                    duration_ms=duration_ms,
                    file_size=file_size,
                )
            ]
        )

    async def _record_scan_metrics(
        self,
        scan_id: int,
        total_elapsed_ms: float,
    ) -> None:
        """Записывает метрики этапов сканирования (best-effort).

        Использует stage-счётчики пайплайна (ADR-012): ошибки
        хеширования/извлечения/записи не смешиваются, p99/max
        считаются по всем попыткам, сохраняется снимок конфигурации.

        Args:
            scan_id: Идентификатор сканирования.
            total_elapsed_ms: Общая длительность сканирования.
        """
        repository = self._scan_metrics_repository
        if repository is None:
            return

        progress = self.get_progress()
        durations = self._file_durations_ms
        avg_ms = sum(durations) / len(durations) if durations else None
        p50_ms = self._percentile(durations, 50)
        p95_ms = self._percentile(durations, 95)
        p99_ms = self._percentile(durations, 99)
        max_ms = max(durations) if durations else None
        hash_processed = (
            self._hash_to_index
            + self._hash_duplicates
            + self._hash_skipped
            + self._hash_errors
        )
        write_processed = self._write_success + self._write_failed
        queue_waits = self._queue_wait_ms
        process_overheads = self._process_overhead_ms
        stage_details = json.dumps(
            {
                "queue_wait_avg_ms": (
                    sum(queue_waits) / len(queue_waits) if queue_waits else None
                ),
                "queue_wait_p95_ms": self._percentile(queue_waits, 95),
                "queue_wait_max_ms": max(queue_waits) if queue_waits else None,
                "process_overhead_avg_ms": (
                    sum(process_overheads) / len(process_overheads)
                    if process_overheads
                    else None
                ),
                "process_overhead_p95_ms": self._percentile(
                    process_overheads, 95
                ),
                "process_overhead_max_ms": (
                    max(process_overheads) if process_overheads else None
                ),
            },
            ensure_ascii=False,
        )
        config_snapshot = json.dumps(
            {
                "hash_workers": config.SCAN_HASH_WORKERS,
                "extract_workers": config.SCAN_EXTRACT_WORKERS,
                "scan_executor_workers": config.SCAN_EXECUTOR_MAX_WORKERS,
                "commit_interval": config.SCAN_COMMIT_INTERVAL,
                "hash_chunk_size": config.HASH_CHUNK_SIZE,
                "sort_files": config.SCAN_SORT_FILES,
                "prefetch": config.HASH_PREFETCH,
                "max_document_pages": config.MAX_DOCUMENT_PAGES,
                "max_document_size_mb": config.MAX_DOCUMENT_SIZE_MB,
            },
            sort_keys=True,
            ensure_ascii=False,
        )

        metrics = [
            ScanMetrics(
                scan_id=scan_id,
                stage="directory_scan",
                duration_ms=self._stage_durations_ms.get("directory_scan", 0.0),
                files=progress.total_files,
                processed_files=progress.total_files,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="hashing",
                duration_ms=self._stage_durations_ms.get("hashing", 0.0),
                files=progress.total_files,
                processed_files=hash_processed,
                indexed_files=self._hash_to_index,
                skipped_files=self._hash_skipped,
                duplicate_files=self._hash_duplicates,
                errors=self._hash_errors,
                bytes_read=self._hash_bytes_read,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="extracting",
                duration_ms=self._stage_durations_ms.get("extracting", 0.0),
                files=self._extract_attempted,
                processed_files=self._extract_attempted,
                indexed_files=self._extract_indexed,
                errors=self._extract_errors,
                avg_file_ms=avg_ms,
                p50_file_ms=p50_ms,
                p95_file_ms=p95_ms,
                p99_file_ms=p99_ms,
                max_file_ms=max_ms,
                config=config_snapshot,
                details=stage_details,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="writing",
                duration_ms=sum(self._write_durations_ms),
                files=write_processed,
                processed_files=write_processed,
                indexed_files=self._write_success,
                errors=self._write_failed,
                bytes_written=self._write_bytes,
                config=config_snapshot,
            ),
            ScanMetrics(
                scan_id=scan_id,
                stage="total",
                duration_ms=total_elapsed_ms,
                files=progress.total_files,
                processed_files=progress.processed_files,
                indexed_files=progress.indexed_files,
                skipped_files=progress.skipped_files,
                duplicate_files=progress.duplicate_files,
                errors=progress.error_files,
                bytes=self._total_bytes,
                bytes_read=self._hash_bytes_read,
                bytes_written=self._write_bytes,
                avg_file_ms=avg_ms,
                p50_file_ms=p50_ms,
                p95_file_ms=p95_ms,
                p99_file_ms=p99_ms,
                max_file_ms=max_ms,
                config=config_snapshot,
                details=stage_details,
            ),
        ]
        try:
            await run_blocking_in_executor(
                self._scan_executor,
                repository.record_many,
                metrics,
            )
        except Exception as e:
            _logger.warning("Не удалось записать метрики сканирования: %s", e)

    @staticmethod
    def _percentile(values: list[float], percent: float) -> float | None:
        """Возвращает перцентиль без внешних зависимостей.

        Args:
            values: Значения.
            percent: Перцентиль (0..100).

        Returns:
            Значение перцентиля или ``None`` для пустого списка.
        """
        if not values:
            return None
        ordered = sorted(values)
        index = round((percent / 100.0) * (len(ordered) - 1))
        index = max(0, min(len(ordered) - 1, index))
        return ordered[index]

    @staticmethod
    def _classify_hash_error(message: str) -> ScanErrorCode:
        """Классифицирует ошибку хеширования по тексту.

        ``FileHasher`` бросает ``ValueError`` с сообщением о пустом
        файле; остальные ошибки (``OSError``, ``FileNotFoundError``)
        относятся к I/O. Более точная классификация появится при
        расширении контракта ``HashResult``.

        Args:
            message: Текст ошибки.

        Returns:
            ``EMPTY_FILE`` или ``IO_ERROR``.
        """
        lowered = message.lower()
        if "пуст" in lowered or "0 байт" in lowered:
            return ScanErrorCode.EMPTY_FILE
        return ScanErrorCode.IO_ERROR

    async def _wait_task_or_cancel(
        self,
        queue: asyncio.Queue[_T],
    ) -> _T | None:
        """Ожидает задачу из очереди или кооперативную отмену.

        Создаёт две задачи: получение элемента из очереди и ожидание
        события отмены. Ждёт первую завершившуюся через
        ``asyncio.wait``.

        Приоритет отмене: если сработала отмена (даже если
        одновременно готова задача из очереди), метод возвращает
        ``None``. Задача ``get_task`` отменяется; если элемент уже
        был получен из очереди, он **не теряется** — остаётся в
        локальной переменной до уничтожения конвейера.

        Если сработала задача — отменяет ``cancel_task`` и
        возвращает результат ``get_task``.

        Args:
            queue: Очередь для получения задачи. Тип элемента —
                ``_T`` (обобщённый). Возвращаемое значение имеет
                тип ``_T | None``, что позволяет вызывающему коду
                сузить тип через ``isinstance``-проверки.

        Returns:
            Задача из очереди (тип ``_T``) или ``None`` при отмене.

        Raises:
            RuntimeError: Если ``_cancel_event`` не инициализирован
                (вызов до ``run_async``).
        """
        if self._cancel_event is None:
            raise RuntimeError("_cancel_event не инициализирован")

        get_task: asyncio.Task[_T] = asyncio.create_task(queue.get())
        cancel_task: asyncio.Task[bool] = asyncio.create_task(self._cancel_event.wait())

        done, _ = await asyncio.wait(
            {get_task, cancel_task},
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Приоритет отмене: если сработала — игнорируем полученную
        # задачу. Она не потеряется: останется в очереди до
        # уничтожения конвейера.
        if cancel_task in done:
            get_task.cancel()
            try:
                await get_task
            except asyncio.CancelledError:
                pass
            return None

        # Задача получена, отмена не сработала.
        cancel_task.cancel()
        try:
            await cancel_task
        except asyncio.CancelledError:
            pass
        return get_task.result()

    async def _put_or_cancel(
        self,
        queue: asyncio.Queue[_T],
        item: _T,
    ) -> bool:
        """Кладёт элемент в очередь с возможностью кооперативной отмены.

        Симметричен ``_wait_task_or_cancel``: гоняет ``queue.put(item)``
        против ``cancel_event.wait()`` через ``asyncio.wait``.
        Приоритет отмене: при одновременной готовности обеих задач
        элемент **не кладётся** в очередь (или, если put уже успел
        завершиться, элемент остаётся в очереди, но потребители его
        проигнорируют после отмены).

        Без этого метода hash-воркеры могут блокироваться на
        ``await extract_queue.put(task)`` при заполненной очереди и
        не проверять ``_cancel_event`` — это приводит к deadlock
        всего конвейера.

        Args:
            queue: Очередь для отправки.
            item: Элемент для отправки. Тип элемента — ``_T``
                (обобщённый, должен совпадать с типом элемента
                очереди).

        Returns:
            ``True``, если элемент положен в очередь.
            ``False``, если сработала отмена (элемент не положен).
        """
        if self._cancel_event is None:
            # Конвейер не запущен через run_async — put без отмены.
            await queue.put(item)
            return True

        if self._cancel_event.is_set():
            return False

        put_task: asyncio.Task[None] = asyncio.create_task(queue.put(item))
        cancel_task: asyncio.Task[bool] = asyncio.create_task(self._cancel_event.wait())

        done, _ = await asyncio.wait(
            {put_task, cancel_task},
            return_when=asyncio.FIRST_COMPLETED,
        )

        # Приоритет отмене: если сработала — отменяем put (если ещё
        # не завершился). Если put уже завершился, элемент остаётся
        # в очереди — это допустимо: после отмены потребители его
        # проигнорируют.
        if cancel_task in done:
            put_task.cancel()
            try:
                await put_task
            except asyncio.CancelledError:
                pass
            return False

        # Put завершился, отмена не сработала.
        cancel_task.cancel()
        try:
            await cancel_task
        except asyncio.CancelledError:
            pass
        return True

    # ------------------------------------------------------------------
    # Публичные методы
    # ------------------------------------------------------------------

    async def run_async(
        self,
        rd_directory: str,
        scan_id: int,
        correlation_id: str,
    ) -> ScanProgress:
        """
        Запускает конвейер асинхронно в текущем event loop.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Создание ``_cancel_event`` (свежий для запуска).    |
        +---+-----------------------------------------------------+
        | 2 | Сохранение параметров и настройка трекера.          |
        +---+-----------------------------------------------------+
        | 3 | Загрузка кэша документов с таймаутом                |
        |   | ``scan.cache_load``. При таймауте кэш               |
        |   | отключается (``_document_cache = None``).           |
        +---+-----------------------------------------------------+
        | 4 | **Пересоздание очередей** с ``maxsize``             |
        |   | (backpressure). Старые экземпляры заменяются —      |
        |   | это очищает очереди между запусками.                |
        +---+-----------------------------------------------------+
        | 5 | Запуск этапов в ``asyncio.TaskGroup``.              |
        +---+-----------------------------------------------------+
        | 6 | Обработка отмены и ошибок → установка статуса.      |
        |   | При ``CancelledError`` — установка статуса          |
        |   | ``INTERRUPTED`` и **проброс** исключения.           |
        +---+-----------------------------------------------------+
        | 7 | Возврат итогового ``ScanProgress``.                 |
        +---+-----------------------------------------------------+

        Примечание:
            При получении ``CancelledError`` извне
            (``task.cancel()``) конвейер устанавливает статус
            ``INTERRUPTED`` и пробрасывает исключение. Это
            позволяет ``ScanOrchestrator.run_primary_scan``
            корректно обработать отмену и опубликовать событие
            ``ScanCancelled``.

        Args:
            rd_directory: Путь к каталогу рабочей документации.
            scan_id: Идентификатор записи в таблице ``scan_state``.
            correlation_id: Идентификатор корреляции для событий.

        Returns:
            Итоговый ``ScanProgress``.
        """
        self._cancel_event = asyncio.Event()
        self._rd_directory = rd_directory
        self._correlation_id = correlation_id
        self._scan_id = scan_id
        self._stage_durations_ms = {}
        self._file_durations_ms = []
        self._write_durations_ms = []
        self._total_bytes = 0
        self._hash_snapshot = None
        self._extract_snapshot = None
        self._hash_skipped = 0
        self._hash_duplicates = 0
        self._hash_errors = 0
        self._hash_to_index = 0
        self._hash_bytes_read = 0
        self._extract_attempted = 0
        self._extract_indexed = 0
        self._extract_errors = 0
        self._write_success = 0
        self._write_failed = 0
        self._write_bytes = 0
        self._queue_wait_ms = []
        self._process_overhead_ms = []
        scan_started_at = time.monotonic()
        _logger.info(
            "Сканирование #%d начато: каталог=%s, correlation_id=%s",
            scan_id,
            rd_directory,
            correlation_id,
        )

        # Настройка трекера для текущего запуска
        self._tracker.configure(correlation_id)

        # Загрузка кэша документов (если доступен)
        # с таймаутом
        if self._document_cache is not None:
            try:
                await run_with_timeout(
                    run_blocking_in_executor(
                        self._scan_executor,
                        self._document_cache.load,
                    ),
                    operation="scan.cache_load",
                    event_bus=self._event_bus,
                    recovery_action=("Кэш не загружен, используется прямое обращение к БД."),
                )
            except TimeoutError:
                self._document_cache = None

        # Пересоздание очередей для нового запуска. Поля объявлены
        # в __init__ с non-Optional типом; здесь мы присваиваем
        # свежие экземпляры, очищая очереди от возможных остатков
        # предыдущих запусков.
        self._file_queue = asyncio.Queue[str | _QueueSentinel](maxsize=config.SCAN_QUEUE_MAX_SIZE)
        self._extract_queue = asyncio.Queue[_FileTask | _QueueSentinel](
            maxsize=config.SCAN_QUEUE_MAX_SIZE
        )

        try:
            async with asyncio.TaskGroup() as tg:
                tg.create_task(self._scan_directory_task(rd_directory, scan_id))
                tg.create_task(self._hash_worker_pool(scan_id))
                tg.create_task(self._extract_worker_pool(scan_id))
        except asyncio.CancelledError:
            self._tracker.set_status(ScanStatus.INTERRUPTED)
            raise  # Обязательно пробрасываем для корректной
            # обработки в ScanOrchestrator.run_primary_scan
        except ExceptionGroup:
            self._tracker.set_status(ScanStatus.ERROR)
        except Exception:
            self._tracker.set_status(ScanStatus.ERROR)

        if self._tracker.get_status() == ScanStatus.RUNNING:
            if self._cancel_event is not None and self._cancel_event.is_set():
                self._tracker.set_status(ScanStatus.INTERRUPTED)
            else:
                # Финальный инвариант: каждый файл обязан достичь
                # терминального состояния. Расхождение означает
                # потерю учёта (например, сбой flush) — сканирование
                # не может считаться успешным.
                progress = self._tracker.get_progress()
                if progress.processed_files != progress.total_files:
                    _logger.error(
                        "Инвариант прогресса нарушен: processed=%d, total=%d; "
                        "сканирование помечено как ERROR.",
                        progress.processed_files,
                        progress.total_files,
                    )
                    self._tracker.set_status(ScanStatus.ERROR)
                elif progress.error_files > 0:
                    # Инвариант соблюдён, но часть файлов завершилась
                    # ошибкой: результат достоверен, однако скан
                    # нельзя назвать полностью успешным.
                    self._tracker.set_status(ScanStatus.COMPLETED_WITH_ERRORS)
                else:
                    self._tracker.set_status(ScanStatus.COMPLETED)

        self._tracker.set_stage("done")
        self._tracker.publish_throttled(scan_id, "done", force=True)
        progress = self.get_progress()
        _logger.info(
            "Сканирование #%d завершено: статус=%s, processed=%d/%d, "
            "indexed=%d, duplicate=%d, skipped=%d, errors=%d, "
            "elapsed=%.2f с",
            scan_id,
            progress.status.value,
            progress.processed_files,
            progress.total_files,
            progress.indexed_files,
            progress.duplicate_files,
            progress.skipped_files,
            progress.error_files,
            time.monotonic() - scan_started_at,
        )
        await self._record_scan_metrics(
            scan_id,
            (time.monotonic() - scan_started_at) * 1000,
        )
        return progress

    def cancel(self) -> None:
        """Запрашивает кооперативную отмену сканирования.

        Устанавливает ``_cancel_event``. Воркеры, заблокированные
        на ``_wait_task_or_cancel`` или ``_put_or_cancel``,
        разблокируются и завершатся. Воркеры, обрабатывающие файл
        в данный момент, завершат текущую операцию и затем увидят
        флаг отмены.

        Если сканирование не запущено (``_cancel_event is None``),
        метод не выполняет никаких действий.

        Примечание:
            ``asyncio.Event.set()`` безопасен только из event loop,
            в котором создан Event. Метод вызывается из
            ``ScanOrchestrator.cancel_scan`` в том же event loop.
        """
        if self._cancel_event is not None:
            self._cancel_event.set()

    def get_progress(self) -> ScanProgress:
        """Возвращает текущий прогресс сканирования (копию).

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Делегирование в ``_tracker.get_progress()``.        |
        +---+-----------------------------------------------------+
        """
        return self._tracker.get_progress()

    # ------------------------------------------------------------------
    # Этап 1: Сканирование каталога
    # ------------------------------------------------------------------

    async def _scan_directory_task(
        self,
        rd_directory: str,
        scan_id: int,
    ) -> None:
        """Этап 1: сканирование каталога и заполнение очереди файлов.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``scan_directory`` в пуле потоков с таймаутом       |
        |   | ``scan.directory_scan``. При таймауте:              |
        |   | a. Установка статуса ``ERROR``.                     |
        |   | b. Установка ``_cancel_event``.                     |
        |   | c. Выход (hash-воркеры завершатся по флагу).        |
        +---+-----------------------------------------------------+
        | 2 | Установка ``total_files`` через трекер.             |
        +---+-----------------------------------------------------+
        | 3 | Отправка путей в ``_file_queue`` через              |
        |   | ``_put_or_cancel``. При отмене — выход.             |
        +---+-----------------------------------------------------+
        | 4 | Отправка ``_QUEUE_SENTINEL`` через ``_put_or_cancel``|
        |   | — по одному на hash-воркера. При отмене — выход.    |
        +---+-----------------------------------------------------+

        Примечание:
            Отправка через ``_put_or_cancel`` защищает от
            блокировки при заполненной очереди и установленном
            ``_cancel_event``.
        """
        dir_scan_started = time.monotonic()
        try:
            files = await run_with_timeout(
                run_blocking_in_executor(
                    self._scan_executor,
                    self._scanner.scan_directory,
                    rd_directory,
                ),
                operation="scan.directory_scan",
                event_bus=self._event_bus,
                context=rd_directory,
                recovery_action="Сканирование каталога прервано.",
            )
        except TimeoutError:
            self._tracker.set_status(ScanStatus.ERROR)
            if self._cancel_event is not None:
                self._cancel_event.set()
            return

        if config.SCAN_SORT_FILES:
            files.sort()
        _logger.info(
            "Обход каталога завершён: %d файлов за %.2f с",
            len(files),
            time.monotonic() - dir_scan_started,
        )
        self._stage_durations_ms["directory_scan"] = (
            time.monotonic() - dir_scan_started
        ) * 1000
        self._tracker.set_total_files(len(files))
        self._tracker.set_stage("hashing")
        self._tracker.publish_throttled(scan_id, "hashing", force=True)

        await run_blocking_in_executor(
            self._scan_executor,
            self._db.execute_write,
            "UPDATE scan_state SET total_files = ? WHERE scan_id = ?",
            (len(files), scan_id),
        )

        for file_path in files:
            if not await self._put_or_cancel(self._file_queue, file_path):
                return  # Отмена

        for _ in range(self._max_hash_workers):
            if not await self._put_or_cancel(self._file_queue, _QUEUE_SENTINEL):
                return  # Отмена

    # ------------------------------------------------------------------
    # Этап 2: Ленивое хеширование
    # ------------------------------------------------------------------

    async def _hash_worker_pool(self, scan_id: int) -> None:
        """Этап 2: пул асинхронных воркеров для ленивого хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Запуск воркеров в ``TaskGroup``.                    |
        +---+-----------------------------------------------------+
        | 2 | Отправка ``_QUEUE_SENTINEL`` в ``_extract_queue``    |
        |   | через ``_put_or_cancel`` (по одному на              |
        |   | extract-воркера). При отмене — выход.               |
        +---+-----------------------------------------------------+

        Примечание:
            Отправка сентинелов вынесена за пределы TaskGroup
            hash-воркеров. К моменту выхода из TaskGroup все
            hash-воркеры завершены, новые задачи в ``_extract_queue``
            не поступают. ``_put_or_cancel`` разблокируется, так как
            extract-воркеры продолжают читать очередь (или
            завершаются по отмене).
        """
        hash_started = time.monotonic()
        async with asyncio.TaskGroup() as tg:
            for _ in range(self._max_hash_workers):
                tg.create_task(self._hash_worker(scan_id))

        hash_progress = self._tracker.get_progress()
        self._stage_durations_ms["hashing"] = (time.monotonic() - hash_started) * 1000
        self._hash_snapshot = hash_progress
        _logger.info(
            "Хеширование завершено: пропущено=%d, дубликатов=%d, ошибок=%d, за %.2f с",
            hash_progress.skipped_files,
            hash_progress.duplicate_files,
            hash_progress.error_files,
            time.monotonic() - hash_started,
        )

        # Все hash-воркеры завершены. Отправляем сентинелы в extract.
        # При отмене _put_or_cancel вернёт False, и мы выйдем.
        for _ in range(self._max_extract_workers):
            if not await self._put_or_cancel(self._extract_queue, _QUEUE_SENTINEL):
                return

        self._tracker.set_stage("extracting")
        self._tracker.publish_throttled(scan_id, "extracting", force=True)

    async def _hash_worker(self, scan_id: int) -> None:
        """Один воркер ленивого хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Ожидание задачи через ``_wait_task_or_cancel``.     |
        +---+-----------------------------------------------------+
        | 2 | Если ``None`` — отмена, выход из цикла.             |
        +---+-----------------------------------------------------+
        | 3 | Если ``_QueueSentinel`` — завершение очереди,       |
        |   | ``task_done()`` и выход.                            |
        +---+-----------------------------------------------------+
        | 4 | Вызов ``_hash_single_file`` в пуле потоков.         |
        +---+-----------------------------------------------------+
        | 5 | Обновление счётчиков через трекер.                  |
        +---+-----------------------------------------------------+
        | 6 | Отправка задачи в ``_extract_queue`` через          |
        |   | ``_put_or_cancel`` при исходе ``TO_INDEX``.         |
        +---+-----------------------------------------------------+
        | 7 | Публикация ``FileProcessingFailed`` и запись ошибки |
        |   | в отчёт (ADR-009).                                   |
        +---+-----------------------------------------------------+
        | 8 | Троттлинг публикации прогресса через трекер.        |
        +---+-----------------------------------------------------+
        | 9 | ``task_done()`` для ``_file_queue``.                |
        +---+-----------------------------------------------------+

        Примечание:
            Отправка в ``_extract_queue`` через ``_put_or_cancel``
            предотвращает deadlock: без этого при заполненной
            очереди и установленном ``_cancel_event`` воркер
            заблокировался бы на ``put`` и не увидел бы отмену.
        """
        while True:
            item = await self._wait_task_or_cancel(self._file_queue)
            if item is None:
                # Кооперативная отмена.
                break
            if isinstance(item, _QueueSentinel):
                self._file_queue.task_done()
                break

            # mypy: после исключения None и _QueueSentinel item: str.
            file_path: str = item
            self._tracker.set_current_file(file_path)

            # Блокирующая операция хеширования
            result: HashResult = await run_blocking_in_executor(
                self._scan_executor,
                self._hash_single_file,
                file_path,
            )

            # Обновление счётчиков через трекер
            self._tracker.record_hash_outcome(result.outcome, file_path)
            self._total_bytes += result.file_size
            if result.outcome == HashOutcome.SKIPPED_UNCHANGED:
                self._hash_skipped += 1
            elif result.outcome == HashOutcome.DUPLICATE:
                self._hash_duplicates += 1
                self._hash_bytes_read += result.file_size
            elif result.outcome == HashOutcome.TO_INDEX:
                self._hash_to_index += 1
                self._hash_bytes_read += result.file_size
            elif result.outcome == HashOutcome.ERROR:
                self._hash_errors += 1
                self._hash_bytes_read += result.file_size
            _logger.debug(
                "Файл %s: исход хеширования %s",
                result.relative_path or file_path,
                result.outcome.value,
            )

            # Отправка в следующий этап
            put_ok = True
            if result.outcome == HashOutcome.TO_INDEX:
                task = _FileTask(
                    abs_file_path=result.abs_file_path,
                    relative_path=result.relative_path,
                    file_hash=result.file_hash,
                    file_size=result.file_size,
                    last_modified=result.last_modified,
                    doc_id=result.doc_id,
                    enqueued_at=time.monotonic(),
                )
                put_ok = await self._put_or_cancel(self._extract_queue, task)
            elif result.outcome == HashOutcome.ERROR:
                # Публикация события об ошибке хеширования
                self._event_bus.publish(
                    FileProcessingFailed(
                        correlation_id=self._correlation_id,
                        source="ScanPipeline",
                        stage="hashing",
                        scan_id=scan_id,
                        file_path=result.relative_path or result.abs_file_path,
                        error_type="HashError",
                        error_message=result.error_message,
                        traceback="",
                    )
                )
                await self._record_scan_error(
                    file_path=result.relative_path or result.abs_file_path,
                    stage="hashing",
                    error_code=self._classify_hash_error(result.error_message),
                    message=result.error_message,
                    error_type="HashError",
                    file_size=result.file_size,
                )

            # Троттлинг публикации прогресса
            self._tracker.publish_throttled(scan_id, "hashing")

            self._file_queue.task_done()

            if not put_ok:
                # Отмена во время отправки в extract_queue.
                break

    def _resolve_doc_for_hash(
        self,
        file_hash: str,
        cached_doc_id: str,
    ) -> tuple[str | None, bool]:
        """Атомарно проверяет дубликат и регистрирует хеш.

        Проверка и регистрация выполняются под ``_hash_registry_lock``:
        иначе два параллельных hash-воркера с одинаковым содержимым
        оба увидят «хеша нет» и создадут два документа.

        Args:
            file_hash: Хеш содержимого файла.
            cached_doc_id: Существующий doc_id для переиндексации.

        Returns:
            ``(doc_id, is_duplicate)``. Для дубликата ``doc_id=None``.
        """
        with self._hash_registry_lock:
            if self._document_cache is not None:
                existing_by_hash = self._document_cache.get_doc_id_by_hash(file_hash)
            else:
                existing_by_hash = self._indexer.get_document_by_hash(file_hash)
            if existing_by_hash is not None:
                return None, True
            if cached_doc_id:
                if self._document_cache is not None:
                    self._document_cache.register_hash(file_hash, cached_doc_id)
                return cached_doc_id, False
            new_doc_id = str(uuid.uuid4())
            if self._document_cache is not None:
                self._document_cache.register_hash(file_hash, new_doc_id)
            return new_doc_id, False

    def _hash_single_file(
        self,
        file_path: str,
    ) -> HashResult:
        """Ленивое хеширование одного файла (выполняется в пуле потоков).

        Операции:

        +----+----------------------------------------------------+
        | №  | Описание                                           |
        +====+====================================================+
        | 1  | Получение метаданных файла.                        |
        +----+----------------------------------------------------+
        | 2  | Поиск в ``_document_cache`` (если задан) или через |
        |    | ``_indexer.get_document_metadata``.                |
        |    | Возвращает 4-элементный кортеж                     |
        |    | ``(doc_id, file_hash, cached_size, cached_mtime)``.|
        |    | Если метаданные совпадают → ``SKIPPED_UNCHANGED``. |
        +----+----------------------------------------------------+
        | 3  | Вычисление хеша.                                   |
        +----+----------------------------------------------------+
        | 4  | Проверка дубликата по хешу через кэш/индексатор.   |
        |    | Если найден → ``DUPLICATE``.                       |
        +----+----------------------------------------------------+
        | 5  | Если есть ``doc_id`` по пути (переиндексация),     |
        |    | регистрируется хеш и возвращается ``TO_INDEX``     |
        |    | с существующим ``doc_id``.                         |
        +----+----------------------------------------------------+
        | 6  | Иначе создаётся новый ``doc_id`` и регистрируется  |
        |    | хеш, возвращается ``TO_INDEX``.                    |
        +----+----------------------------------------------------+
        | 7  | При ``Exception`` → ``ERROR``.                     |
        +----+----------------------------------------------------+
        """
        try:
            file_info = self._scanner.get_file_info(file_path)
            relative_path = self._scanner.get_relative_path(
                file_path,
                self._rd_directory,
            )

            # 1. Ленивое хеширование: поиск метаданных в кэше или БД.
            cached: tuple[str, str, int, str] | None
            if self._document_cache is not None:
                cached = self._document_cache.get_by_path(relative_path)
            else:
                cached = self._indexer.get_document_metadata(relative_path)

            cached_doc_id: str = ""
            cached_size: int = 0
            cached_mtime: str = ""
            if cached is not None:
                # file_hash из кэша не используется: он нужен только
                # для сравнения метаданных, а оно идёт по size и mtime.
                cached_doc_id, _cached_hash, cached_size, cached_mtime = cached

            current_size = file_info.get("file_size", 0)
            current_mtime = file_info.get("last_modified", "")

            if cached is not None and cached_size == current_size and cached_mtime == current_mtime:
                return HashResult(
                    outcome=HashOutcome.SKIPPED_UNCHANGED,
                    abs_file_path=file_path,
                    relative_path=relative_path,
                    file_size=current_size,
                    last_modified=current_mtime,
                )

            # 2. Вычисление хеша
            file_hash = self._hasher.compute_hash(file_path)

            # 3–5. Атомарная проверка дубликата и регистрация хеша.
            resolved_doc_id, is_duplicate = self._resolve_doc_for_hash(
                file_hash,
                cached_doc_id,
            )
            if is_duplicate:
                return HashResult(
                    outcome=HashOutcome.DUPLICATE,
                    abs_file_path=file_path,
                    relative_path=relative_path,
                    file_hash=file_hash,
                    file_size=current_size,
                    last_modified=current_mtime,
                )
            if resolved_doc_id is None:
                raise RuntimeError("Не удалось назначить doc_id для файла.")
            return HashResult(
                outcome=HashOutcome.TO_INDEX,
                abs_file_path=file_path,
                relative_path=relative_path,
                file_hash=file_hash,
                file_size=current_size,
                last_modified=current_mtime,
                doc_id=resolved_doc_id,
            )
        except Exception as e:
            # Относительный путь нужен для отчёта об ошибках
            # (ADR-009); вычисление не должно маскировать исходную
            # ошибку.
            try:
                failed_relative_path = self._scanner.get_relative_path(
                    file_path,
                    self._rd_directory,
                )
            except Exception:
                failed_relative_path = file_path
            return HashResult(
                outcome=HashOutcome.ERROR,
                abs_file_path=file_path,
                relative_path=failed_relative_path,
                error_message=str(e),
            )

    # ------------------------------------------------------------------
    # Этап 3: Формирование планов индексации и батчевая запись
    # ------------------------------------------------------------------

    async def _extract_worker_pool(self, scan_id: int) -> None:
        """Этап 3: пул асинхронных воркеров для формирования планов
        индексации и батчевой записи.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Запуск воркеров в ``TaskGroup``.                    |
        +---+-----------------------------------------------------+
        """
        extract_started = time.monotonic()
        async with asyncio.TaskGroup() as tg:
            for _ in range(self._max_extract_workers):
                tg.create_task(self._extract_worker(scan_id))

        extract_progress = self._tracker.get_progress()
        self._stage_durations_ms["extracting"] = (
            time.monotonic() - extract_started
        ) * 1000
        self._extract_snapshot = extract_progress
        _logger.info(
            "Извлечение и запись завершены: indexed=%d, errors=%d, processed=%d/%d, за %.2f с",
            extract_progress.indexed_files,
            extract_progress.error_files,
            extract_progress.processed_files,
            extract_progress.total_files,
            time.monotonic() - extract_started,
        )
        self._tracker.set_stage("finalizing")
        self._tracker.publish_throttled(scan_id, "finalizing", force=True)

    async def _extract_worker(self, scan_id: int) -> None:
        """Один воркер формирования планов индексации и записи.

        Операции:

        +----+----------------------------------------------------+
        | №  | Описание                                           |
        +====+====================================================+
        | 1  | Ожидание задачи через ``_wait_task_or_cancel``.    |
        +----+----------------------------------------------------+
        | 2  | Если ``None`` — отмена, выход из цикла.             |
        +----+----------------------------------------------------+
        | 3  | Если ``_QueueSentinel`` — завершение очереди.       |
        +----+----------------------------------------------------+
        | 4  | Формирование плана через ``process_runner.run(     |
        |    | index_plan_worker, ...)`` с таймаутом              |
        |    | ``scan.extract``.                                   |
        +----+----------------------------------------------------+
        | 5  | При ``TimeoutError``:                              |
        |    | a. ``_tracker.record_stuck_process()``.            |
        |    | b. ``_tracker.record_extract_result(0, 1, ...)``.  |
        |    | c. ``task_done()`` и ``continue``.                 |
        +----+----------------------------------------------------+
        | 6  | При успехе — добавление плана в буфер.             |
        +----+----------------------------------------------------+
        | 7  | При ошибке — счётчик, публикация, запись в отчёт.  |
        +----+----------------------------------------------------+
        | 8  | При заполнении буфера до ``SCAN_COMMIT_INTERVAL``  |
        |    | — ``flush_buffer()`` (ретрай; при потере учёта —   |
        |    | остановка воркера).                                |
        +----+----------------------------------------------------+
        | 9  | Троттлинг публикации прогресса.                    |
        +----+----------------------------------------------------+
        | 10 | При завершении (сентинел/отмена) — запись          |
        |    | остатка буфера только если ``_cancel_event``       |
        |    | не установлен; таймаут/ошибка БД → явный учёт     |
        |    | потерь и статус ``COMPLETED_WITH_ERRORS``.         |
        +----+----------------------------------------------------+
        """
        plan_buffer: list[DocumentIndexPlan] = []

        async def flush_buffer() -> bool:
            """Записывает накопленный буфер планов с ретраем.

            Операции:

            +---+-----------------------------------------------------+
            | № | Описание                                            |
            +===+=====================================================+
            | 1 | Если буфер пуст — возврат ``True`` (нечего писать). |
            +---+-----------------------------------------------------+
            | 2 | Копия буфера передаётся в                           |
            |   | ``indexer.write_index_plans`` в ``scan_executor``.  |
            |   | Таймаут — ``scan.db_write_batch``.                  |
            +---+-----------------------------------------------------+
            | 3 | При ``TimeoutError`` — одна повторная попытка тем   |
            |   | же списком (запись идемпотентна: ``DELETE`` +       |
            |   | ``INSERT`` по ``doc_id``).                          |
            +---+-----------------------------------------------------+
            | 4 | При повторной неудаче (timeout / ``RuntimeError`` / |
            |   | ``sqlite3.Error``) — учёт потерь через              |
            |   | ``_handle_buffer_loss``: планы считаются            |
            |   | ошибочными, статус — ``ERROR``.                     |
            +---+-----------------------------------------------------+
            | 5 | При успехе — очистка буфера и                       |
            |   | ``record_extract_result(success, failed)``.         |
            +---+-----------------------------------------------------+

            Примечание:
                Буфер очищается только после подтверждённого
                результата записи. Это гарантирует, что при
                таймауте планы не исчезают из учёта: они либо
                перезаписываются повторно, либо явно
                учитываются как ошибочные.

            Returns:
                ``True``, если учёт обновлён (успех или явная
                фиксация потерь); ``False``, если буфер потерян
                и воркер должен остановиться.
            """
            if not plan_buffer:
                return True

            write_started = time.monotonic()

            async def _write_once() -> tuple[int, int]:
                return await asyncio.wait_for(
                    run_blocking_in_executor(
                        self._scan_executor,
                        self._indexer.write_index_plans,
                        list(plan_buffer),
                    ),
                    timeout=config.OPERATION_TIMEOUTS["scan.db_write_batch"],
                )

            try:
                success, failed = await _write_once()
            except TimeoutError:
                # Первая попытка не уложилась в таймаут. Фоновый
                # поток записи мог завершиться успешно (asyncio
                # отменяет ожидание, но не поток). Повторная
                # запись идемпотентна по doc_id.
                try:
                    success, failed = await _write_once()
                except (TimeoutError, RuntimeError, sqlite3.Error) as e:
                    await self._handle_buffer_loss(
                        list(plan_buffer),
                        f"{type(e).__name__}: {e}",
                        (time.monotonic() - write_started) * 1000,
                    )
                    plan_buffer.clear()
                    self._write_durations_ms.append(
                        (time.monotonic() - write_started) * 1000
                    )
                    return False
            except (RuntimeError, sqlite3.Error) as e:
                await self._handle_buffer_loss(
                    list(plan_buffer),
                    f"{type(e).__name__}: {e}",
                    (time.monotonic() - write_started) * 1000,
                )
                plan_buffer.clear()
                self._write_durations_ms.append(
                    (time.monotonic() - write_started) * 1000
                )
                return False

            self._write_success += success
            self._write_failed += failed
            if success:
                self._write_bytes += sum(plan.file_size for plan in plan_buffer)
            plan_buffer.clear()
            self._write_durations_ms.append(
                (time.monotonic() - write_started) * 1000
            )
            self._tracker.record_extract_result(success, failed)
            if failed:
                await self._record_scan_error(
                    file_path="",
                    stage="writing",
                    error_code=ScanErrorCode.WRITE_ERROR,
                    message=f"{failed} планов не записано",
                )
            return True

        while True:
            item = await self._wait_task_or_cancel(self._extract_queue)
            if item is None:
                # Кооперативная отмена.
                break
            if isinstance(item, _QueueSentinel):
                self._extract_queue.task_done()
                break

            # mypy: после исключения None и _QueueSentinel item: _FileTask.
            task: _FileTask = item
            file_started = time.monotonic()
            self._extract_attempted += 1
            if task.enqueued_at:
                self._queue_wait_ms.append(
                    max(0.0, (time.monotonic() - task.enqueued_at) * 1000)
                )

            # Формирование плана индексации
            # с таймаутом
            plan: DocumentIndexPlan | None = None
            plan_error_code: ScanErrorCode | None = None
            plan_error_message: str = ""
            plan_error_type: str = ""
            plan_page_errors: tuple = ()
            try:
                # Формирование плана в subprocess через
                # IProcessTaskRunner (Фаза 5, ADR-005). Worker —
                # picklable-функция уровня модуля (передаётся как
                # index_plan_worker из composition root). Аргументы
                # соответствуют сигнатуре build_index_plan_in_subprocess
                # в subprocess_tasks.
                process_started = time.monotonic()
                raw_result = await run_with_timeout(
                    self._process_runner.run(
                        self._index_plan_worker,
                        task.doc_id,
                        task.relative_path,
                        task.file_hash,
                        task.file_size,
                        task.last_modified,
                        task.abs_file_path,
                        timeout=config.OPERATION_TIMEOUTS["scan.extract"],
                    ),
                    operation="scan.extract",
                    event_bus=self._event_bus,
                    context=task.relative_path,
                    recovery_action="Файл помечен как ошибочный.",
                )
                process_wall_ms = (time.monotonic() - process_started) * 1000
                if isinstance(raw_result, IndexPlanResult):
                    plan = raw_result.plan
                    plan_error_code = raw_result.error_code
                    plan_error_message = raw_result.message
                    plan_page_errors = raw_result.page_errors
                    if raw_result.worker_ms > 0:
                        self._process_overhead_ms.append(
                            max(0.0, process_wall_ms - raw_result.worker_ms)
                        )
                else:
                    # Обратная совместимость: заглушки/старые worker'ы
                    # возвращают план напрямую.
                    plan = raw_result
            except TimeoutError:
                self._tracker.record_stuck_process()
                self._tracker.record_extract_result(0, 1, task.relative_path)
                await self._record_scan_error(
                    file_path=task.relative_path,
                    stage="indexing",
                    error_code=ScanErrorCode.TIMEOUT,
                    message="Превышен таймаут извлечения",
                    doc_id=task.doc_id or None,
                    error_type="TimeoutError",
                    duration_ms=(time.monotonic() - file_started) * 1000,
                    file_size=task.file_size,
                )
                self._extract_errors += 1
                self._file_durations_ms.append(
                    (time.monotonic() - file_started) * 1000
                )
                self._extract_queue.task_done()
                continue
            except Exception as e:
                plan = None
                plan_error_message = str(e)
                plan_error_type = type(e).__name__

            file_duration_ms = (time.monotonic() - file_started) * 1000
            if plan is not None:
                self._extract_indexed += 1
                plan_buffer.append(plan)
                if plan_page_errors:
                    await self._record_scan_errors(
                        [
                            ScanError(
                                scan_id=self._scan_id,
                                file_path=task.relative_path,
                                stage="indexing",
                                error_code=page_error.error_code,
                                message=page_error.message,
                                doc_id=task.doc_id or None,
                                page_number=page_error.page_number,
                                error_type=page_error.error_type,
                                duration_ms=file_duration_ms,
                                file_size=task.file_size,
                            )
                            for page_error in plan_page_errors
                        ]
                    )
                _logger.debug(
                    "Файл %s: план готов (%d стр., %d страниц в индексе)",
                    task.relative_path,
                    plan.page_count,
                    len(plan.pages),
                )
            else:
                # Ошибка формирования плана
                self._extract_errors += 1
                self._tracker.record_extract_result(0, 1, task.relative_path)
                self._event_bus.publish(
                    FileProcessingFailed(
                        correlation_id=self._correlation_id,
                        source="ScanPipeline",
                        stage="indexing",
                        scan_id=scan_id,
                        file_path=task.relative_path,
                        error_type="IndexPlanBuildError",
                        error_message="Не удалось построить план индексации документа",
                        traceback="",
                    )
                )
                await self._record_scan_error(
                    file_path=task.relative_path,
                    stage="indexing",
                    error_code=plan_error_code or ScanErrorCode.INDEX_PLAN_ERROR,
                    message=(
                        plan_error_message or "Не удалось построить план индексации документа"
                    ),
                    doc_id=task.doc_id or None,
                    error_type=plan_error_type,
                    duration_ms=file_duration_ms,
                    file_size=task.file_size,
                )

            self._file_durations_ms.append(file_duration_ms)

            # Батчевая запись при достижении порога. При потере
            # буфера (учёт уже зафиксирован как ошибки) воркер
            # останавливается: продолжать обработку при
            # неработающей записи бессмысленно.
            if len(plan_buffer) >= config.SCAN_COMMIT_INTERVAL and not await flush_buffer():
                self._extract_queue.task_done()
                break

            # Троттлинг публикации прогресса
            self._tracker.publish_throttled(scan_id, "extracting")

            self._extract_queue.task_done()

        # Записать остаток буфера при завершении воркера,
        # только если отмена не запрошена. Таймауты и ошибки БД
        # обрабатываются внутри ``flush_buffer`` (ретрай + явный
        # учёт потерь). Здесь остаётся только отмена извне:
        # остаток сознательно не пишется, потери логируются,
        # статус будет INTERRUPTED в ``run_async``.
        if plan_buffer and not (self._cancel_event is not None and self._cancel_event.is_set()):
            try:
                await flush_buffer()
            except asyncio.CancelledError:
                self._log_buffer_loss(len(plan_buffer), "cancelled")
                plan_buffer.clear()
                raise
