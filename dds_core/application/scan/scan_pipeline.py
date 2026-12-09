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
|                               | логируются через ``BufferLossHandler.log_loss``.   |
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
import logging
import time
from collections.abc import Callable
from concurrent.futures import Executor
from typing import Any, TypeVar

from ...domain import config
from ...domain.database import IDatabase
from ...domain.documents import ITextExtractor, ITextIndexer
from ...domain.event_bus import IEventBus
from ...domain.models import (
    ScanErrorCode,
    ScanProgress,
    ScanStatus,
)
from ...domain.repositories import (
    IScanErrorRepository,
    IScanMetricsRepository,
)
from ...domain.scanning import (
    IDocumentCache,
    IHasher,
    IProcessTaskRunner,
    IScanner,
)
from ..async_utils import run_blocking_in_executor
from ..progress_tracker import ScanProgressTracker
from ..timeout_guard import run_with_timeout
from .scan_accounting import ScanAccounting
from .scan_batch_writer import ScanBatchWriter
from .scan_buffer_loss import BufferLossHandler
from .scan_directory import DirectoryScanProducer
from .scan_error_recorder import ScanErrorRecorder
from .scan_extract import ExtractPlanProcessor
from .scan_finalizer import ScanFinalizer
from .scan_hash import FileHashService
from .scan_metrics_recorder import ScanMetricsRecorder, ScanMetricsSnapshot
from .scan_pipeline_phases import (
    extract_worker,
    extract_worker_pool,
    hash_worker,
    hash_worker_pool,
)
from .scan_queue import (
    QueueSentinel as _QueueSentinel,
)
from .scan_tasks import FileTask as _FileTask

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


# ----------------------------------------------------------------------
# Сигнальный объект для завершения очереди
# ----------------------------------------------------------------------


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
    сбросе потери логируются через ``BufferLossHandler.log_loss``.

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
        self._accounting = ScanAccounting()
        self._finalizer = ScanFinalizer(self._tracker)
        self._buffer_loss = BufferLossHandler(
            self._tracker,
            self._accounting,
            lambda: self._cancel_event,
        )
        self._hash_snapshot: ScanProgress | None = None
        self._extract_snapshot: ScanProgress | None = None
        self._metrics_recorder = ScanMetricsRecorder(scan_metrics_repository, scan_executor)
        self._error_recorder = ScanErrorRecorder(scan_error_repository, scan_executor)
        self._batch_writer = ScanBatchWriter(indexer, scan_executor)
        self._plan_processor = ExtractPlanProcessor(
            process_runner=process_runner,
            index_plan_worker=index_plan_worker,
            event_bus=event_bus,
        )
        self._hash_service = FileHashService(
            scanner=scanner,
            hasher=hasher,
            document_cache=document_cache,
            indexer=indexer,
        )
        self._directory_producer = DirectoryScanProducer(
            scanner=scanner,
            executor=scan_executor,
            event_bus=event_bus,
            tracker=self._tracker,
            db=db,
            max_hash_workers=self._max_hash_workers,
        )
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
        self._scanned_paths: set[str] = set()
        self._scan_executor = scan_executor
        self._document_cache = document_cache
        self._scan_error_repository = scan_error_repository
        self._scan_metrics_repository = scan_metrics_repository
        self._process_runner = process_runner
        self._index_plan_worker = index_plan_worker

    # ------------------------------------------------------------------
    # Вспомогательные методы
    # ------------------------------------------------------------------

    @property
    def scanned_paths(self) -> set[str]:
        """Относительные пути файлов, найденных текущим сканом.

        Снимок используется после успешного первичного сканирования
        для удаления документов, чьи файлы исчезли из каталога.
        """
        return set(self._scanned_paths)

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
        """Делегирует запись одной ошибки ScanErrorRecorder."""
        await self._error_recorder.record_one(
            self._scan_id,
            file_path,
            stage,
            error_code,
            message,
            doc_id,
            page_number=page_number,
            error_type=error_type,
            attempt=attempt,
            duration_ms=duration_ms,
            file_size=file_size,
        )

    async def _record_scan_metrics(
        self,
        scan_id: int,
        total_elapsed_ms: float,
    ) -> None:
        """Передаёт снимок метрик отдельному рекордеру."""
        snapshot = ScanMetricsSnapshot(
            stage_durations_ms=dict(self._accounting.stage_durations_ms),
            file_durations_ms=list(self._accounting.file_durations_ms),
            write_durations_ms=list(self._accounting.write_durations_ms),
            total_bytes=self._accounting.total_bytes,
            hash_to_index=self._accounting.hash_to_index,
            hash_duplicates=self._accounting.hash_duplicates,
            hash_skipped=self._accounting.hash_skipped,
            hash_errors=self._accounting.hash_errors,
            hash_bytes_read=self._accounting.hash_bytes_read,
            extract_attempted=self._accounting.extract_attempted,
            extract_indexed=self._accounting.extract_indexed,
            extract_errors=self._accounting.extract_errors,
            textless_with_annotations=self._accounting.textless_with_annotations,
            textless_without_annotations=self._accounting.textless_without_annotations,
            write_success=self._accounting.write_success,
            write_failed=self._accounting.write_failed,
            write_bytes=self._accounting.write_bytes,
            queue_wait_ms=list(self._accounting.queue_wait_ms),
            process_overhead_ms=list(self._accounting.process_overhead_ms),
        )
        await self._metrics_recorder.record(
            scan_id,
            total_elapsed_ms,
            self.get_progress(),
            snapshot,
        )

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
        self._scanned_paths = set()
        self._accounting.reset()
        scan_started_at = time.monotonic()
        _logger.info(
            "Сканирование #%d начато: каталог=%s, correlation_id=%s",
            scan_id,
            rd_directory,
            correlation_id,
        )

        self._tracker.configure(correlation_id)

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
            # External task.cancel() does not set the cooperative flag.
            # Setting it lets queue producers/consumers leave their
            # wait loops instead of keeping TaskGroup cleanup blocked.
            if self._cancel_event is not None:
                self._cancel_event.set()
            raise  # Обязательно пробрасываем для корректной
            # обработки в ScanOrchestrator.run_primary_scan
        except ExceptionGroup:
            self._tracker.set_status(ScanStatus.ERROR)
        except Exception:
            self._tracker.set_status(ScanStatus.ERROR)

        self._finalizer.finish(scan_id, self._cancel_event)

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

    async def drain_writers(self, timeout: float = 30.0) -> None:
        """Waits for batch-writer futures that survived a timeout/cancel."""
        await self._batch_writer.drain(timeout=timeout)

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
        """Этап 1: делегирует обход DirectoryScanProducer."""
        result = await self._directory_producer.produce(
            rd_directory,
            scan_id,
            self._file_queue,
            self._cancel_event,
        )
        if result is None:
            return
        self._scanned_paths = result.scanned_paths
        self._accounting.stage_durations_ms["directory_scan"] = result.duration_ms

    # ------------------------------------------------------------------
    # Этап 2: Ленивое хеширование
    # ------------------------------------------------------------------

    # ------------------------------------------------------------------
    # Этап 3: Формирование планов индексации и батчевая запись
    # ------------------------------------------------------------------

    async def _hash_worker_pool(self, scan_id: int) -> None:
        await hash_worker_pool(self, scan_id)

    async def _hash_worker(self, scan_id: int) -> None:
        await hash_worker(self, scan_id)

    async def _extract_worker_pool(self, scan_id: int) -> None:
        await extract_worker_pool(self, scan_id)

    async def _extract_worker(self, scan_id: int) -> None:
        await extract_worker(self, scan_id)
