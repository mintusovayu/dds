"""
Оркестратор сканирования DDS.

Этот модуль координирует процесс сканирования каталога рабочей
документации (РД) и управляет поэтапным сканированием.

Фазы сканирования:

Фаза 1 (primary): индексирование текстового слоя.
- Сканирование каталога РД.
- Ленивое хеширование файлов для контроля дубликатов.
- Формирование доменных планов индексации (``DocumentIndexPlan``)
  через ``ITextExtractor`` в subprocess.
- Запись планов в таблицы documents и text_index_fts через
  ``IIndexWriter``.
После завершения Фазы 1 поиск становится доступен.

Фаза 2 (secondary): запуск модулей и обновление метаданных.
- Сначала выполняется обновление метаданных документов на основе
  парсинга имён файлов (если сервис обновления метаданных доступен).
- Затем передача списка проиндексированных документов модулям.
- Модули извлекают дополнительные данные (штампы, таблицы).
Фаза 2 не блокирует поиск.

Параллельная обработка (Фаза 3 оптимизации):
Первичное сканирование выполняется через параллельный конвейер
``ScanPipeline``, который обеспечивает:
- Параллельное ленивое хеширование файлов.
- Параллельное формирование планов индексации.
- Потокобезопасную запись в БД.
- Корректное обновление прогресса в реальном времени.
- Корректную отмену сканирования.

Асинхронная модель (Фаза 4):
Конвейер ``ScanPipeline`` является асинхронной корутиной и
запускается в основном event loop через ``asyncio.create_task()``.
Метод ``run_primary_scan`` является асинхронным (``async def``).
Блокирующие операции (создание и завершение записи в
``scan_state``) выполняются через выделенный пул потоков
``scan_executor`` для предотвращения блокировки event loop.

Выделенный пул потоков (скорректированный план):
Все блокирующие операции оркестратора и конвейера выполняются
через выделенный пул потоков ``scan_executor``, переданный через
конструктор. Это предотвращает конкуренцию с веб-запросами за
потоки дефолтного пула.

Формирование планов индексации через subprocess (Фаза 4/5):
Оркестратор передаёт в ``ScanPipeline`` исполнитель
subprocess-задач (``process_runner``, реализация
``IProcessTaskRunner``) и picklable worker-функцию
(``index_plan_worker`` — ``build_index_plan_in_subprocess`` из
composition root). Формирование плана индексации одного PDF
выполняется в изолированном процессе (``forkserver`` на Linux),
что даёт устойчивость к сегфолтам PyMuPDF и изоляцию состояния
между задачами. Конкретные реализации передаются из composition
root (``dds_web/lifespan.py``); сам оркестратор не импортирует
``infrastructure.process_task_runner`` (сохраняет контракт
``application-isolation``) и не импортирует ``subprocess_tasks``
(сохраняет контракт ``subprocess-tasks-isolation``). Worker-функция
передаётся как ``Callable`` — без знания о её модуле.

``process_runner`` и ``index_plan_worker`` — обязательные
параметры конструктора. Потоковый fallback (через
``indexer.prepare_document_queries``) удалён в Фазе 5: в production
оба всегда передаются из composition root.

Ленивое хеширование (Фаза 2 оптимизации):
При повторном сканировании каталога РД метаданные файла
(размер и дата последнего изменения) сравниваются с сохранёнными
в таблице ``documents`` значениями полей ``cached_size`` и
``cached_mtime``. Если метаданные не изменились, хеширование
файла пропускается, что значительно ускоряет повторное
сканирование.

Кэширование состояния индексации (скорректированный план):
Тяжёлый метод определения состояния индексации
(``_calculate_index_status``) кэшируется. Публичные методы
``get_cached_index_status`` и ``refresh_index_status``
обеспечивают доступ к кэшу без выполнения тяжёлых операций
при каждом запросе.

Точный учёт файлов и дубликатов (Исправление UI-бага):
Метод ``_calculate_index_status`` теперь явно вычисляет
количество дубликатов на диске (``duplicate_files_on_disk``).
Если файл отсутствует в БД по пути, но его хеш совпадает с
хешем уже проиндексированного файла, он учитывается как
дубликат, а не как новый файл. Это обеспечивает математический
баланс: ``Total = Indexed + Duplicates + New + Modified``.

Событийная модель (Фаза 5):
Оркестратор публикует события в шину событий:
- ``ScanStarted`` — при запуске первичного сканирования.
- ``ScanCancelRequested`` — при запросе отмены сканирования.
- ``ScanCancelled`` — при фактическом завершении сканирования с
  статусом ``INTERRUPTED`` (как через ``CancelledError``, так и
  через кооперативный флаг).
- ``ScanCompleted`` — при завершении (успех, ошибка, отмена).
- ``ScanSecondaryStarted`` — при начале вторичного сканирования.
- ``ScanSecondaryProgressUpdated`` — при прогрессе вторичного сканирования.
- ``ScanSecondaryCompleted`` — при завершении вторичного сканирования.

События ``ScanCompleted`` и ``ScanProgressUpdated`` теперь
передают детальную разбивку прогресса (indexed, duplicate,
skipped, error). События вторичного сканирования обеспечивают
индикацию его этапов для веб-интерфейса.

Принципы:
- Модуль находится в application layer и не содержит бизнес-логики.
- Модуль зависит от domain/interfaces через dependency injection.
- Модуль не выполняет логирование, но публикует события.
- Состояние индексации определяется по фактическим данным в БД
  и файловой системе, а не по таблице scan_state.
- Прогресс сканирования обновляется в памяти конвейера.
  Запись в БД выполняется только при создании и завершении
  записи в ``scan_state``.
- Параллельная обработка выполняется через ``ScanPipeline``,
  который инкапсулирует логику конвейера.

Классы:
ScanOrchestrator — оркестратор сканирования.
"""

from __future__ import annotations

import asyncio
import logging
import os
import socket
import threading
import time
import uuid
from collections.abc import Callable
from concurrent.futures import Executor
from datetime import UTC, datetime
from typing import Any

from ...domain import config
from ...domain.database import IDatabase
from ...domain.documents import ITextExtractor, ITextIndexer
from ...domain.event_bus import IEventBus
from ...domain.events import (
    ScanCancelled,
    ScanCancelRequested,
    ScanCompleted,
    ScanProgressUpdated,
    ScanStarted,
)
from ...domain.maintenance import IEditableFileService
from ...domain.models import (
    IndexStatus,
    ScanPhase,
    ScanProgress,
    ScanStatus,
)
from ...domain.modules import IModuleLifecycle
from ...domain.relations import IDocumentRelationService
from ...domain.repositories import (
    IIdentifierIndexer,
    IScanErrorRepository,
    IScanMetricsRepository,
    IScanStateRepository,
)
from ...domain.scan_event_store import IScanEventStore
from ...domain.scanning import (
    IDocumentCache,
    IHasher,
    IProcessTaskRunner,
    IScanner,
)
from ..async_utils import run_blocking_in_executor
from ..document_metadata_service import DocumentMetadataService
from ..index_status_service import IndexStatusService
from ..secondary_scan_service import SecondaryScanService
from .scan_pipeline import ScanPipeline
from .scan_records import ScanRecordService
from .scan_status_service import ScanStatusService

# ----------------------------------------------------------------------
# Оркестратор сканирования
# ----------------------------------------------------------------------


_logger = logging.getLogger("dds.scan_orchestrator")


class ScanOrchestrator:
    """
    Оркестратор сканирования каталога РД.

    Координирует процесс сканирования, управляет поэтапным
    сканированием и предоставляет информацию о состоянии индексации.

    Первичное сканирование выполняется через параллельный конвейер
    ``ScanPipeline`` (Фаза 3 оптимизации). Конвейер обеспечивает
    параллельное хеширование и формирование планов индексации,
    что значительно ускоряет обработку больших каталогов РД.

    Асинхронная модель (Фаза 4):
    Метод ``run_primary_scan`` является асинхронной корутиной.
    Конвейер ``ScanPipeline`` запускается в основном event loop
    через ``await pipeline.run_async()``. Блокирующие операции
    (создание и завершение записи в ``scan_state``) выполняются
    через выделенный пул потоков ``scan_executor``.

    Формирование планов индексации через subprocess (Фаза 4/5):
    Оркестратор принимает ``process_runner`` (реализация
    ``IProcessTaskRunner``) и ``index_plan_worker`` (picklable
    функция формирования плана индексации одного PDF, реализуемая
    ``build_index_plan_in_subprocess``). Оба передаются в
    ``ScanPipeline`` при создании конвейера. Оба — обязательные
    параметры: потоковый fallback удалён в Фазе 5. Конкретные
    реализации передаются через DI из composition root
    (``dds_web/lifespan.py``); сам оркестратор не импортирует
    infrastructure и subprocess_tasks.

    Кэширование состояния индексации (скорректированный план):
    Тяжёлый метод ``_calculate_index_status`` кэшируется.
    Публичный метод ``get_cached_index_status`` возвращает кэш
    без выполнения тяжёлых операций. Метод ``refresh_index_status``
    выполняет принудительный пересчёт с ограничением частоты.

    Живой прогресс сканирования (скорректированный план):
    Метод ``get_scan_status`` возвращает живой прогресс из
    ``_current_pipeline``, если сканирование активно. Иначе
    читает последнюю запись из ``scan_state``.

    Сохранение детальной статистики в памяти:
    Поскольку схема БД не расширяется для хранения детальной
    разбивки (indexed, duplicate, skipped, error), оркестратор
    сохраняет итоговый ``ScanProgress`` в поле ``_last_scan_progress``.
    Это позволяет UI получать полную статистику последнего сканирования
    даже после его завершения, когда конвейер уже уничтожен.

    Событийная модель (Фаза 5):
    Оркестратор использует шину событий для публикации событий
    начала, отмены и завершения сканирования, а также вторичного
    сканирования. Correlation ID, переданный из presentation layer,
    связывает все события одного сканирования.

    Обновление метаданных:
    Оркестратор может принимать сервис обновления метаданных
    документов (``DocumentMetadataService``). При наличии этого
    сервиса вторичное сканирование начинается с вызова
    ``update_all_documents()``, который заполняет поля фильтрации
    на основе парсинга имён файлов. Также доступен метод
    ``refresh_document_metadata()`` для повторного запуска
    обновления по требованию (например, после изменения справочников).

    Восстановление ``rd_directory`` в событии вторичного
    сканирования (скорректированный план, шаг 4.3 рефакторинга v5.0):

    Ранее в ``run_secondary_scans`` при публикации события
    ``ScanSecondaryStarted`` передавалось ``rd_directory=""``
    (пустая строка). Это не соответствовало контракту события —
    подписчики (в частности, веб-интерфейс и SSE) получали пустой
    путь к каталогу РД, что затрудняло диагностику и индикацию.
    Теперь передаётся актуальное значение ``self._rd_directory``,
    сохранённое в ``run_primary_scan``. Поле ``_rd_directory``
    инициализируется пустой строкой в ``__init__`` и перезаписывается
    при старте первичного сканирования; вторичное сканирование
    всегда следует за первичным (см. ``dds_web/api.py::_scan_coroutine``),
    поэтому к моменту публикации события значение актуально.

    Пример использования::

        orchestrator = ScanOrchestrator(
            db=db_adapter,
            scanner=directory_scanner,
            hasher=file_hasher,
            text_extractor=pymupdf_extractor,
            indexer=text_indexer,
            module_lifecycle=module_lifecycle,
            event_bus=event_bus,
            process_runner=process_runner,
            index_plan_worker=build_index_plan_in_subprocess,
            scan_executor=scan_executor,
            document_cache=document_cache,
            document_metadata_service=document_metadata_service,
        )

        # Первичное сканирование (асинхронное, в основном event loop):
        task = asyncio.create_task(
            orchestrator.run_primary_scan(
                "/path/to/rd",
                correlation_id="scan-123",
            )
        )

        # Вторичное сканирование (синхронное), включает обновление метаданных:
        results = orchestrator.run_secondary_scans()

        # Повторное обновление метаданных вручную:
        orchestrator.refresh_document_metadata()

        # Кэшированное состояние индексации:
        index_status = orchestrator.get_cached_index_status("/path/to/rd")

        # Принудительный пересчёт:
        index_status = orchestrator.refresh_index_status("/path/to/rd")

        # Диагностика пула соединений:
        pool_stats = orchestrator.get_pool_stats()

        # Удаление документа:
        orchestrator.remove_document("doc_001")

    Attributes:

    +-----------------------------+-------------------------------------------+
    | Атрибут                     | Описание                                  |
    +=============================+===========================================+
    | ``_db``                     | Абстракция базы данных.                   |
    +-----------------------------+-------------------------------------------+
    | ``_scanner``                | Абстракция сканера каталога.              |
    +-----------------------------+-------------------------------------------+
    | ``_hasher``                 | Абстракция хешера файлов.                 |
    +-----------------------------+-------------------------------------------+
    | ``_text_extractor``         | Абстракция извлекателя текста.            |
    +-----------------------------+-------------------------------------------+
    | ``_indexer``                | Абстракция индексатора текстового слоя.   |
    +-----------------------------+-------------------------------------------+
    | ``_module_lifecycle``       | Абстракция менеджера жизненного цикла     |
    |                             | модулей.                                  |
    +-----------------------------+-------------------------------------------+
    | ``_event_bus``              | Шина событий для публикации.              |
    +-----------------------------+-------------------------------------------+
    | ``_scan_executor``          | Выделенный пул потоков для блокирующих    |
    |                             | операций сканирования.                    |
    +-----------------------------+-------------------------------------------+
    | ``_document_cache``         | Кэш метаданных документов или ``None``.   |
    +-----------------------------+-------------------------------------------+
    | ``_process_runner``         | Исполнитель subprocess-задач              |
    |                             | (``IProcessTaskRunner``). Обязателен.     |
    +-----------------------------+-------------------------------------------+
    | ``_index_plan_worker``      | Picklable-функция формирования плана      |
    |                             | индексации одного PDF. Обязательна.       |
    +-----------------------------+-------------------------------------------+
    | ``_document_metadata_service`` | Сервис обновления метаданных           |
    |                             | документов (может быть ``None``).         |
    +-----------------------------+-------------------------------------------+
    | ``_cancel_requested``       | Флаг запроса отмены сканирования.         |
    +-----------------------------+-------------------------------------------+
    | ``_current_pipeline``       | Текущий конвейер сканирования.            |
    |                             | Используется для отмены сканирования      |
    |                             | и получения живого прогресса.              |
    |                             | ``None``, если сканирование не            |
    |                             | выполняется.                              |
    +-----------------------------+-------------------------------------------+
    | ``_current_scan_id``        | Идентификатор текущего сканирования.      |
    |                             | Используется для публикации событий       |
    |                             | отмены.                                   |
    +-----------------------------+-------------------------------------------+
    | ``_current_correlation_id`` | Correlation ID текущего сканирования.     |
    |                             | Используется для публикации событий       |
    |                             | отмены.                                   |
    +-----------------------------+-------------------------------------------+
    | ``_last_scan_progress``     | Кэш итогового прогресса последнего        |
    |                             | сканирования. Сохраняет детальную         |
    |                             | разбивку (indexed, duplicate, etc.),      |
    |                             | которая не хранится в БД.                 |
    +-----------------------------+-------------------------------------------+
    | ``_index_status_cache``     | Кэшированный результат состояния          |
    |                             | индексации. ``None``, если кэш пуст.      |
    +-----------------------------+-------------------------------------------+
    | ``_index_status_at``        | Время последнего расчёта состояния        |
    |                             | индексации (``time.monotonic()``).        |
    +-----------------------------+-------------------------------------------+
    | ``_index_status_lock``      | Блокировка для потокобезопасного доступа  |
    |                             | к кэшу состояния индексации.              |
    +-----------------------------+-------------------------------------------+
    """

    def __init__(
        self,
        db: IDatabase,
        scan_state_repository: IScanStateRepository,
        scanner: IScanner,
        hasher: IHasher,
        text_extractor: ITextExtractor,
        indexer: ITextIndexer,
        module_lifecycle: IModuleLifecycle,
        event_bus: IEventBus,
        process_runner: IProcessTaskRunner,
        index_plan_worker: Callable[..., Any],
        scan_executor: Executor | None = None,
        document_cache: IDocumentCache | None = None,
        document_metadata_service: DocumentMetadataService | None = None,
        document_relation_service: IDocumentRelationService | None = None,
        native_file_service: IEditableFileService | None = None,
        scan_error_repository: IScanErrorRepository | None = None,
        scan_metrics_repository: IScanMetricsRepository | None = None,
        identifier_indexer: IIdentifierIndexer | None = None,
        suggestion_terms_rebuild: Callable[[], int] | None = None,
        suggestion_context_rebuild: Callable[[], int] | None = None,
        tag_index_rebuild: Callable[[], int] | None = None,
    ) -> None:
        """
        Инициализирует оркестратор сканирования.

        Параметры:

        +----------------------+--------------------------------------+
        | Параметр             | Описание                             |
        +======================+======================================+
        | ``db``               | Реализация ``IDatabase`` для доступа |
        |                      | к БД.                                |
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
        | ``module_lifecycle`` | Реализация ``IModuleLifecycle`` для  |
        |                      | управления модулями.                 |
        +----------------------+--------------------------------------+
        | ``event_bus``        | Шина событий для публикации событий. |
        +----------------------+--------------------------------------+
        | ``process_runner``   | Исполнитель subprocess-задач         |
        |                      | (``IProcessTaskRunner``).            |
        |                      | Обязателен; передаётся в             |
        |                      | ``ScanPipeline``.                    |
        +----------------------+--------------------------------------+
        | ``index_plan_worker``| Picklable-функция формирования плана |
        |                      | индексации одного PDF. Передаётся    |
        |                      | как ``Callable`` без импорта         |
        |                      | ``subprocess_tasks`` в application.  |
        |                      | Обязательна.                         |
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
        | ``document_metadata_service`` | Сервис обновления метаданных. |
        |                      | Если ``None``, обновление метаданных |
        |                      | не выполняется.                      |
        +----------------------+--------------------------------------+
        | ``scan_error_repository`` | Репозиторий отчёта об ошибках   |
        |                      | сканирования (ADR-009). Передаётся   |
        |                      | в ``ScanPipeline``. Если ``None``,   |
        |                      | ошибки не сохраняются.               |
        +----------------------+--------------------------------------+
        """
        self._db = db
        self._scan_state_repository = scan_state_repository
        self._scan_status_service = ScanStatusService(scan_state_repository)
        self._scan_owner_id = f"{socket.gethostname()}:{os.getpid()}"
        self._scan_records = ScanRecordService(scan_state_repository, owner_id=self._scan_owner_id)
        self._scanner = scanner
        self._hasher = hasher
        self._text_extractor = text_extractor
        self._indexer = indexer
        self._module_lifecycle = module_lifecycle
        self._event_bus = event_bus
        self._scan_executor = scan_executor
        self._document_cache = document_cache
        self._document_metadata_service = document_metadata_service
        self._document_relation_service = document_relation_service
        self._native_file_service = native_file_service
        self._secondary_scan_service = SecondaryScanService(
            records=self._scan_records,
            state_repository=scan_state_repository,
            metadata_service=document_metadata_service,
            relation_service=document_relation_service,
            native_service=native_file_service,
            module_lifecycle=module_lifecycle,
            event_bus=event_bus,
        )
        self._scan_error_repository = scan_error_repository
        self._scan_metrics_repository = scan_metrics_repository
        self._identifier_indexer = identifier_indexer
        self._suggestion_terms_rebuild = suggestion_terms_rebuild
        self._suggestion_context_rebuild = suggestion_context_rebuild
        self._tag_index_rebuild = tag_index_rebuild
        self._process_runner = process_runner
        self._index_plan_worker = index_plan_worker

        self._cancel_requested = False
        self._cancel_pending = False
        self._secondary_active = False
        self._terminal_published: set[tuple[int, str]] = set()
        self._secondary_lock = threading.Lock()
        self._secondary_lease: Any | None = None
        self._secondary_required_lock = threading.Lock()
        self._secondary_required_at: float = 0.0
        self._secondary_required_value: bool = False
        self._rd_directory: str = ""
        self._current_pipeline: ScanPipeline | None = None
        self._drain_pipeline: ScanPipeline | None = None
        self._current_scan_id: int = 0
        self._current_correlation_id: str = ""

        # Кэш детальной статистики последнего сканирования
        self._last_scan_progress: ScanProgress | None = None

        # Кэш состояния индексации
        self._index_status_service = IndexStatusService(
            scanner=scanner,
            hasher=hasher,
            indexer=indexer,
            scan_state_repository=scan_state_repository,
            scan_error_repository=scan_error_repository,
        )

    # ------------------------------------------------------------------
    # Первичное сканирование
    # ------------------------------------------------------------------

    async def run_primary_scan(
        self,
        rd_directory: str,
        correlation_id: str | None = None,
    ) -> ScanProgress:
        """
        Выполняет первичное сканирование каталога РД.

        Асинхронная корутина. Запускается в основном event loop
        через ``asyncio.create_task()``. Конвейер ``ScanPipeline``
        выполняется через ``await pipeline.run_async()`` в том же
        event loop, что и веб-обработчики.

        Публикует события:
        - ``ScanStarted`` после создания записи в ``scan_state``.
        - ``ScanCompleted`` после завершения записи в ``scan_state``.
        - ``ScanCancelled`` при завершении со статусом ``INTERRUPTED``.

        Сохранение детальной статистики:
        По завершении конвейера (успех, ошибка или отмена), итоговый
        ``ScanProgress`` (содержащий разбивку indexed/duplicate/
        skipped/error) сохраняется в ``_last_scan_progress``. Это
        позволяет API возвращать полную статистику даже после
        завершения сканирования, когда конвейер уже не существует.

        Correlation ID:
        Если ``correlation_id`` не передан, генерируется новый UUID.
        Он связывает все события данного сканирования (включая
        события, публикуемые конвейером).

        Обработка отмены (скорректированный план):
        При получении ``CancelledError`` или кооперативном завершении
        со статусом ``INTERRUPTED`` оркестратор:
        1. Формирует прогресс со статусом ``INTERRUPTED``.
        2. Завершает запись в ``scan_state``.
        3. Публикует ``ScanCompleted``.
        4. Публикует ``ScanCancelled``.
        5. Пробрасывает ``CancelledError`` дальше (если это был
           ``CancelledError``).

        Проброс ``CancelledError`` предотвращает продолжение
        вторичного сканирования после отмены. Вызывающий код
        (``_scan_coroutine`` в ``api.py``) получает отмену и
        не запускает ``run_secondary_scans``.

        Операции:

        +----+----------------------------------------------------+
        | №  | Описание                                           |
        +====+====================================================+
        | 1  | Сброс ``_cancel_requested = False``.               |
        +----+----------------------------------------------------+
        | 2  | Генерация ``correlation_id``, если не передан.     |
        |    | Сохранение в ``_current_correlation_id``.          |
        +----+----------------------------------------------------+
        | 3  | ``await run_blocking_in_executor(                  |
        |    | self._scan_executor, _create_scan_record)``        |
        |    | → создание записи в ``scan_state``. Блокирующая    |
        |    | операция записи в БД выполняется в выделенном      |
        |    | пуле потоков.                                      |
        +----+----------------------------------------------------+
        | 4  | Сохранение ``scan_id`` в ``_current_scan_id``.     |
        +----+----------------------------------------------------+
        | 5  | Публикация ``ScanStarted`` через шину событий.     |
        +----+----------------------------------------------------+
        | 6  | Создание ``ScanPipeline`` с параметрами из         |
        |    | ``config`` и передачей ``event_bus``,              |
        |    | ``scan_executor``, ``document_cache``,             |
        |    | ``process_runner``, ``index_plan_worker``.         |
        +----+----------------------------------------------------+
        | 7  | Сохранение ссылки на конвейер в                    |
        |    | ``_current_pipeline`` для возможности отмены       |
        |    | и получения живого прогресса.                       |
        +----+----------------------------------------------------+
        | 8  | ``await pipeline.run_async(rd_directory, scan_id,  |
        |    | correlation_id=correlation_id)``                   |
        |    | → запуск конвейера в основном event loop.          |
        +----+----------------------------------------------------+
        | 9  | При ``asyncio.CancelledError`` → прогресс со       |
        |    | статусом ``INTERRUPTED``, завершение записи,       |
        |    | публикация ``ScanCompleted`` и ``ScanCancelled``,  |
        |    | проброс ``CancelledError``.                        |
        +----+----------------------------------------------------+
        | 10 | При ``Exception`` → прогресс со статусом           |
        |    | ``ERROR``, завершение записи, публикация события.  |
        +----+----------------------------------------------------+
        | 11 | При нормальном завершении: если статус             |
        |    | ``INTERRUPTED``, публикация ``ScanCancelled``.     |
        +----+----------------------------------------------------+
        | 12 | Сохранение ``progress`` в ``_last_scan_progress``. |
        +----+----------------------------------------------------+
        | 13 | ``finally``: очистка ``_current_pipeline = None``. |
        +----+----------------------------------------------------+
        | 14 | Возврат ``ScanProgress``.                          |
        +----+----------------------------------------------------+

        Args:
            rd_directory: Путь к каталогу рабочей документации.
            correlation_id: Идентификатор корреляции. Если ``None``,
                генерируется новый UUID. Должен передаваться из
                presentation layer для связывания всех событий
                одного HTTP-запроса или задачи.

        Returns:
            ``ScanProgress`` с результатом сканирования.

        Raises:
            asyncio.CancelledError: Если сканирование было отменено.
                Пробрасывается после завершения записи в ``scan_state``
                и публикации событий ``ScanCompleted`` и ``ScanCancelled``.
        """
        pending_cancel = self._cancel_pending
        self._cancel_pending = False
        self._cancel_requested = False
        self._rd_directory = rd_directory
        scan_started_at = datetime.now(UTC).isoformat()

        # Correlation ID для связывания событий
        if correlation_id is None:
            correlation_id = str(uuid.uuid4())
        self._current_correlation_id = correlation_id

        # Создать запись о сканировании.
        scan_id = await run_blocking_in_executor(
            self._scan_executor,
            self._create_scan_record,
            ScanPhase.PRIMARY,
        )
        self._current_scan_id = scan_id
        heartbeat_task = asyncio.create_task(self._heartbeat_loop(scan_id))

        # Публикация события начала сканирования
        self._event_bus.publish(
            ScanStarted(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="primary_scan",
                scan_id=scan_id,
                phase=ScanPhase.PRIMARY.value,
                rd_directory=rd_directory,
            )
        )

        if pending_cancel:
            progress = ScanProgress(phase=ScanPhase.PRIMARY, status=ScanStatus.INTERRUPTED)
            await run_blocking_in_executor(
                self._scan_executor,
                self._complete_scan_record,
                scan_id,
                progress,
            )
            self._publish_scan_completed(correlation_id, scan_id, progress)
            self._publish_scan_cancelled(correlation_id, scan_id)
            self._last_scan_progress = progress
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
            return progress

        # Создать параллельный конвейер сканирования.
        # process_runner и index_plan_worker обязательны: потоковый
        # fallback удалён в Фазе 5 (ADR-005).
        pipeline = ScanPipeline(
            scanner=self._scanner,
            hasher=self._hasher,
            text_extractor=self._text_extractor,
            indexer=self._indexer,
            event_bus=self._event_bus,
            process_runner=self._process_runner,
            index_plan_worker=self._index_plan_worker,
            max_hash_workers=config.SCAN_HASH_WORKERS,
            max_extract_workers=config.SCAN_EXTRACT_WORKERS,
            scan_executor=self._scan_executor,
            document_cache=self._document_cache,
            scan_error_repository=self._scan_error_repository,
            scan_metrics_repository=self._scan_metrics_repository,
            scan_state_repository=self._scan_state_repository,
        )
        self._current_pipeline = pipeline
        self._drain_pipeline = pipeline

        try:
            progress = await pipeline.run_async(
                rd_directory=rd_directory,
                scan_id=scan_id,
                correlation_id=correlation_id,
            )
        except asyncio.CancelledError:
            progress = ScanProgress(
                phase=ScanPhase.PRIMARY,
                status=ScanStatus.INTERRUPTED,
            )
            # Завершить запись о сканировании.
            await run_blocking_in_executor(
                self._scan_executor,
                self._complete_scan_record,
                scan_id,
                progress,
            )
            # Публикация события завершения сканирования
            self._publish_scan_completed(correlation_id, scan_id, progress)
            # Публикация события отмены сканирования
            self._publish_scan_cancelled(correlation_id, scan_id)
            # Сохранить прогресс в памяти перед пробросом
            self._last_scan_progress = progress
            # Пробросить CancelledError для предотвращения
            # продолжения вторичного сканирования.
            raise
        except Exception:
            progress = ScanProgress(
                phase=ScanPhase.PRIMARY,
                status=ScanStatus.ERROR,
            )
            # Завершить запись о сканировании.
            await run_blocking_in_executor(
                self._scan_executor,
                self._complete_scan_record,
                scan_id,
                progress,
            )
            # Публикация события завершения сканирования
            self._publish_scan_completed(correlation_id, scan_id, progress)
            # Сохранить прогресс в памяти
            self._last_scan_progress = progress
            return progress
        finally:
            heartbeat_task.cancel()
            try:
                await heartbeat_task
            except asyncio.CancelledError:
                pass
            self._current_pipeline = None

        await self._remove_missing_documents(pipeline, progress)
        finalizing_heartbeat = asyncio.create_task(self._heartbeat_loop(scan_id))
        try:
            await self._rebuild_identifier_index(
                progress,
                scan_started_at=scan_started_at,
                correlation_id=correlation_id,
                scan_id=scan_id,
            )
        finally:
            finalizing_heartbeat.cancel()
            try:
                await finalizing_heartbeat
            except asyncio.CancelledError:
                pass

        # Успешное завершение (или завершение с внутренними ошибками конвейера)
        # Завершить запись о сканировании.
        await run_blocking_in_executor(
            self._scan_executor,
            self._complete_scan_record,
            scan_id,
            progress,
        )
        # Публикация события завершения сканирования
        self._publish_scan_completed(correlation_id, scan_id, progress)

        # Публикация события отмены, если сканирование прервано
        # кооперативно (через флаг _cancel_requested)
        if progress.status == ScanStatus.INTERRUPTED:
            self._publish_scan_cancelled(correlation_id, scan_id)

        # Сохранение детальной статистики в памяти
        self._last_scan_progress = progress
        return progress

    async def _heartbeat_loop(self, scan_id: int) -> None:
        """Keeps scan_state.heartbeat_at fresh while the scan is alive."""
        interval = max(5, int(config.SCAN_HEARTBEAT_INTERVAL_SECONDS))
        while True:
            await asyncio.sleep(interval)
            await run_blocking_in_executor(
                self._scan_executor,
                self._scan_state_repository.touch_scan,
                scan_id,
                datetime.now(UTC).isoformat(),
            )

    async def _remove_missing_documents(
        self,
        pipeline: ScanPipeline,
        progress: ScanProgress,
    ) -> None:
        """Удаляет из индекса документы, чьих файлов больше нет в каталоге."""
        if not (
            config.SCAN_REMOVE_MISSING_DOCUMENTS
            and progress.status == ScanStatus.COMPLETED
            and progress.total_files > 0
        ):
            return
        try:
            removed, skipped = await run_blocking_in_executor(
                self._scan_executor,
                self._indexer.remove_missing_documents,
                pipeline.scanned_paths,
            )
            if removed:
                _logger.info(
                    "Удалено документов, чьих файлов нет в каталоге: %d",
                    removed,
                )
            if skipped:
                _logger.warning(
                    "Автоматическая очистка пропущена: исчезло %d "
                    "документов (слишком большая доля); требуется "
                    "ручная диагностика.",
                    skipped,
                )
        except Exception as e:
            _logger.warning(
                "Не удалось удалить документы, отсутствующие в каталоге: %s",
                e,
            )

    async def _rebuild_identifier_index(
        self,
        progress: ScanProgress,
        *,
        scan_started_at: str,
        correlation_id: str,
        scan_id: int,
    ) -> None:
        """Перестраивает identifier-индекс как этап finalizing."""
        identifier_indexer = self._identifier_indexer
        final_status = progress.status
        if identifier_indexer is None or final_status not in (
            ScanStatus.COMPLETED,
            ScanStatus.COMPLETED_WITH_ERRORS,
        ):
            return
        if getattr(self, "_cancel_requested", False):
            progress.status = ScanStatus.INTERRUPTED
            progress.stage = "cancelled"
            return
        progress.status = ScanStatus.RUNNING
        progress.stage = "finalizing"
        self._last_scan_progress = progress
        self._event_bus.publish(
            ScanProgressUpdated(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="finalizing",
                scan_id=scan_id,
                phase=progress.phase.value,
                processed_files=progress.processed_files,
                total_files=progress.total_files,
                current_file="",
                status=ScanStatus.RUNNING.value,
                indexed_files=progress.indexed_files,
                duplicate_files=progress.duplicate_files,
                skipped_files=progress.skipped_files,
                error_files=progress.error_files,
                elapsed_seconds=progress.elapsed_seconds,
                rate_files_per_second=progress.rate_files_per_second,
                eta_seconds=progress.eta_seconds,
            )
        )
        try:
            await run_blocking_in_executor(
                self._scan_executor,
                identifier_indexer.rebuild_changed_since,
                scan_started_at,
            )
        except Exception as e:
            _logger.warning("Не удалось перестроить identifier-индекс: %s", e)
        if getattr(self, "_cancel_requested", False):
            progress.status = ScanStatus.INTERRUPTED
            progress.stage = "cancelled"
            return
        progress.status = final_status
        progress.stage = "done"

    def _publish_scan_completed(
        self, correlation_id: str, scan_id: int, progress: ScanProgress
    ) -> None:
        """Публикует событие ScanCompleted с детальной разбивкой.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Формирование и публикация события ``ScanCompleted`` |
        |   | с передачей всех новых счётчиков из ``progress``.   |
        +---+-----------------------------------------------------+

        Args:
            correlation_id: Идентификатор корреляции.
            scan_id: Идентификатор записи сканирования.
            progress: Итоговый прогресс сканирования.
        """
        key = (scan_id, "completed")
        if key in self._terminal_published:
            return
        self._terminal_published.add(key)
        self._event_bus.publish(
            ScanCompleted(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="primary_scan",
                scan_id=scan_id,
                phase=ScanPhase.PRIMARY.value,
                status=progress.status.value,
                processed_files=progress.processed_files,
                total_files=progress.total_files,
                indexed_files=progress.indexed_files,
                duplicate_files=progress.duplicate_files,
                skipped_files=progress.skipped_files,
                error_files=progress.error_files,
                elapsed_seconds=progress.elapsed_seconds,
            )
        )

        if self._suggestion_terms_rebuild and progress.indexed_files > 0:
            try:
                loop = asyncio.get_running_loop()
                loop.run_in_executor(None, self._rebuild_suggestion_terms)
            except RuntimeError:
                self._rebuild_suggestion_terms()
        if self._tag_index_rebuild and progress.indexed_files > 0:
            try:
                loop = asyncio.get_running_loop()
                loop.run_in_executor(None, self._rebuild_tag_index)
            except RuntimeError:
                self._rebuild_tag_index()

    def _publish_scan_cancelled(self, correlation_id: str, scan_id: int) -> None:
        key = (scan_id, "cancelled")
        if key in self._terminal_published:
            return
        self._terminal_published.add(key)
        self._event_bus.publish(
            ScanCancelled(
                correlation_id=correlation_id,
                source="ScanOrchestrator",
                stage="primary_scan",
                scan_id=scan_id,
            )
        )

    def _rebuild_tag_index(self) -> None:
        """Rebuilds tag entities/evidence after a successful scan."""
        callback = self._tag_index_rebuild
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:  # pragma: no cover - defensive
            _logger.warning("Не удалось перестроить индекс тегов: %s", exc)

    def _rebuild_suggestion_terms(self) -> None:
        """Rebuilds the term dictionary in a background executor."""
        callback = self._suggestion_terms_rebuild
        if callback is None:
            return
        try:
            callback()
        except Exception as exc:  # pragma: no cover - defensive
            _logger.warning("Не удалось перестроить словарь подсказок: %s", exc)

    # ------------------------------------------------------------------
    # Вторичное сканирование
    # ------------------------------------------------------------------

    def _ensure_secondary_service(self) -> SecondaryScanService:
        service = getattr(self, "_secondary_scan_service", None)
        if service is None:
            service = SecondaryScanService(
                records=self._scan_records,
                state_repository=self._scan_state_repository,
                metadata_service=self._document_metadata_service,
                relation_service=self._document_relation_service,
                native_service=self._native_file_service,
                module_lifecycle=self._module_lifecycle,
                event_bus=self._event_bus,
                cancel_check=self.is_cancel_requested,
            )
            self._secondary_scan_service = service
        return service

    def secondary_recovery_required(self) -> bool:
        """Проверяет необходимость вторичной фазы с коротким кэшем.

        Проверка ``has_pending_documents`` читает ``documents`` и может
        занимать сотни миллисекунд на большой БД. Раньше она вызывалась
        из ``/api/scan/status`` в event loop на каждый polling и
        сериализовала запросы. Кэш + single-flight lock убирают
        повторные тяжёлые чтения при всплеске клиентов.
        """
        lock = getattr(self, "_secondary_required_lock", None)
        if lock is None:
            return self._ensure_secondary_service().required()
        now = time.monotonic()
        with lock:
            if now - self._secondary_required_at < 5.0:
                return self._secondary_required_value
            value = self._ensure_secondary_service().required()
            self._secondary_required_value = value
            self._secondary_required_at = time.monotonic()
            return value

    def _invalidate_secondary_required_cache(self) -> None:
        lock = getattr(self, "_secondary_required_lock", None)
        if lock is None:
            return
        with lock:
            self._secondary_required_at = 0.0

    def set_secondary_lease(self, lease: Any | None) -> None:
        """Injects a cross-process lease for secondary ownership."""
        self._secondary_lease = lease

    def run_secondary_scans(self) -> dict[str, int]:
        """Делегирует вторичную фазу SecondaryScanService."""
        with self._secondary_lock:
            lease = getattr(self, "_secondary_lease", None)
            if lease is not None and not lease.acquire():
                print("WARNING:  secondary уже выполняется другим процессом; пропуск")
                return {}
            try:
                return self._run_secondary_locked()
            finally:
                if lease is not None:
                    lease.release()

    def _run_secondary_locked(self) -> dict[str, int]:
        self._secondary_active = True
        try:
            return self._run_secondary_body()
        finally:
            self._secondary_active = False

    def _run_secondary_body(self) -> dict[str, int]:
        self._invalidate_secondary_required_cache()
        result = self._ensure_secondary_service().run(
            self._current_correlation_id,
            self._rd_directory,
        )
        self._current_scan_id = result.scan_id
        self._current_correlation_id = result.correlation_id
        self._invalidate_secondary_required_cache()
        relation_service = getattr(self, "_document_relation_service", None)
        if relation_service is not None and hasattr(relation_service, "invalidate_card_cache"):
            relation_service.invalidate_card_cache()
        return result.module_results

    def refresh_document_metadata(self) -> int | None:
        """Обновляет метаданные документов на основе парсинга имён.

        Вызывает ``update_all_documents()`` сервиса
        ``DocumentMetadataService``, если он был передан в
        конструктор. Если сервис не задан, метод ничего не делает
        и возвращает ``None``.

        Метод синхронный и выполняет блокирующие операции (чтение
        всех документов и обновление записей). При вызове из
        асинхронного контекста должен выполняться через
        ``run_in_executor`` с ``scan_executor``.

        Returns:
            Количество обновлённых документов или ``None``,
            если сервис недоступен.
        """
        if self._document_metadata_service is None:
            return None
        return self._document_metadata_service.update_all_documents()

    # ------------------------------------------------------------------
    # Управление сканированием
    # ------------------------------------------------------------------

    def is_cancel_requested(self) -> bool:
        """Returns the cooperative cancel flag for secondary/finalizing."""
        return bool(getattr(self, "_cancel_requested", False))

    def cancel_scan(self) -> None:
        """
        Запрашивает отмену текущего сканирования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``_cancel_requested = True``.                       |
        +---+-----------------------------------------------------+
        | 2 | Если ``_current_pipeline is not None``:             |
        |   | a. Публикация ``ScanCancelRequested`` с текущим     |
        |   |    ``scan_id`` и ``correlation_id``.                |
        |   | b. ``_current_pipeline.cancel()``.                  |
        |   | Конвейер устанавливает флаг ``_cancel_requested``,  |
        |   | который проверяется каждым воркером перед           |
        |   | обработкой следующего файла.                        |
        +---+-----------------------------------------------------+
        | 3 | Сканирование завершится после текущего              |
        |   | обрабатываемого файла в каждом воркере конвейера.   |
        +---+-----------------------------------------------------+

        Если сканирование не выполняется (конвейер не запущен),
        метод устанавливает флаг отмены, который будет проверен
        при следующем запуске сканирования.

        Примечание (Фаза 4):
        Отмена выполняется через флаг ``_cancel_requested``
        конвейера. Воркеры проверяют флаг перед обработкой
        каждого файла. Это обеспечивает корректное завершение
        текущей операции перед остановкой. Метод является
        синхронным и не блокирует event loop.
        """
        if self._current_pipeline is not None or getattr(self, "_secondary_active", False):
            self._cancel_requested = True
            self._cancel_pending = False
            self._event_bus.publish(
                ScanCancelRequested(
                    correlation_id=self._current_correlation_id,
                    source="ScanOrchestrator",
                    stage="cancel",
                    scan_id=self._current_scan_id,
                )
            )
            if self._current_pipeline is not None:
                self._current_pipeline.cancel()
        else:
            # No active pipeline: remember the request for the next
            # queue start. It must not be silently reset at run start.
            self._cancel_pending = True

    def set_scan_event_store(self, store: IScanEventStore | None) -> None:
        """Подключает общий журнал scan-событий для queue-статуса."""
        self._scan_status_service.set_event_store(store)

    def get_scan_status(self) -> ScanProgress:
        """Делегирует разрешение статуса в ScanStatusService."""
        return self._scan_status_service.get_status(
            self._current_pipeline, self._last_scan_progress
        )

    def reset_stale_running_scans(self) -> None:
        """Делегирует сброс зависших записей в ScanStatusService."""
        self._scan_status_service.reset_stale()

    async def drain_writers(self, timeout: float = 30.0) -> None:
        """Waits for in-flight index writes before DB close/new scan."""
        pipeline = getattr(self, "_drain_pipeline", None)
        if pipeline is None:
            pipeline = self._current_pipeline
        if pipeline is None:
            return
        await pipeline.drain_writers(timeout=timeout)
        self._drain_pipeline = None

    def get_document_count(self) -> int:
        """Возвращает число документов в БД для статус-бара."""
        return self._scan_state_repository.document_count()

    def is_index_refreshing(self) -> bool:
        """Идёт ли пересчёт состояния индекса."""
        return self._index_status_service.is_refreshing()

    # ------------------------------------------------------------------
    # Кэшированное состояние индексации
    # ------------------------------------------------------------------

    def get_cached_index_status(self, rd_directory: str) -> IndexStatus:
        """Делегирует кэшированное состояние в IndexStatusService."""
        return self._index_status_service.get_cached_index_status(rd_directory)

    def refresh_index_status(
        self,
        rd_directory: str,
        force: bool = False,
    ) -> IndexStatus:
        """Делегирует пересчёт состояния в IndexStatusService."""
        return self._index_status_service.refresh_index_status(rd_directory, force=force)

    def _create_scan_record(self, phase: ScanPhase) -> int:
        """Делегирует создание записи в ScanRecordService."""
        return self._scan_records.create(phase)

    def _complete_scan_record(
        self,
        scan_id: int,
        progress: ScanProgress,
    ) -> None:
        """Делегирует завершение записи в ScanRecordService."""
        self._scan_records.complete(scan_id, progress)

    # ------------------------------------------------------------------
    # Методы-делегаты для диагностического API
    # ------------------------------------------------------------------

    def get_pool_stats(self) -> dict:
        """
        Возвращает статистику пула соединений БД для диагностики.

        Делегирует вызов методу ``get_pool_stats`` объекта ``_db``.

        Returns:
            Словарь со статистикой пула соединений.
        """
        return self._db.get_pool_stats()

    def remove_document(self, doc_id: str) -> None:
        """
        Удаляет документ из индекса.

        Делегирует вызов методу ``remove_document`` объекта ``_indexer``.

        Args:
            doc_id: Идентификатор документа для удаления.
        """
        self._indexer.remove_document(doc_id)
