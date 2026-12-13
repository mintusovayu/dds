"""Сборка application/infrastructure-компонентов DDS."""

from __future__ import annotations

import os
from collections.abc import Callable
from concurrent.futures import Executor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dds_core.application.database_maintenance_service import (
    DatabaseMaintenanceService,
)
from dds_core.application.dependency_checker import DependencyChecker
from dds_core.application.document_cache import DocumentCache
from dds_core.application.document_metadata_service import DocumentMetadataService
from dds_core.application.document_relation_service import DocumentRelationService
from dds_core.application.documents.editable_file_service import EditableFileService
from dds_core.application.indexer import TextIndexer
from dds_core.application.module_lifecycle import ModuleLifecycle
from dds_core.application.module_loader import ModuleLoader
from dds_core.application.reference_data_initializer import ReferenceDataInitializer
from dds_core.application.reference_data_service import ReferenceDataService
from dds_core.application.scan.scan_orchestrator import ScanOrchestrator
from dds_core.application.search.engine import SearchEngine
from dds_core.application.search.query_analyzer import QueryAnalyzer
from dds_core.application.search.query_planner import QueryPlanner
from dds_core.application.search.suggestion_service import SearchSuggestionService
from dds_core.application.tag_lookup_service import TagLookupService
from dds_core.domain import config as core_config
from dds_core.domain.event_bus import IEventBus
from dds_core.infrastructure.database import DatabaseManager
from dds_core.infrastructure.database_maintenance import SqliteDatabaseMaintenance
from dds_core.infrastructure.document_set_export_service import (
    DocumentSetExportService,
)
from dds_core.infrastructure.file_hasher import FileHasher
from dds_core.infrastructure.file_scanner import DirectoryScanner
from dds_core.infrastructure.fts5_search_backend import FTS5SearchBackend
from dds_core.infrastructure.process_task_runner import ProcessTaskRunner
from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
from dds_core.infrastructure.query.dictionary import StaticSynonymProvider
from dds_core.infrastructure.query.lemmatizer import PymorphyLemmatizer
from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
from dds_core.infrastructure.sqlite_document_card_repository import (
    SqliteDocumentCardRepository,
)
from dds_core.infrastructure.sqlite_document_metadata_repository import (
    SqliteDocumentMetadataRepository,
)
from dds_core.infrastructure.sqlite_document_relation_repository import (
    SqliteDocumentRelationRepository,
)
from dds_core.infrastructure.sqlite_document_repository import (
    SqliteDocumentRepository,
)
from dds_core.infrastructure.sqlite_dwg_pdf_link_repository import (
    SqliteDwgPdfLinkRepository,
)
from dds_core.infrastructure.sqlite_editable_file_repository import (
    SqliteEditableFileRepository,
)
from dds_core.infrastructure.sqlite_identifier_indexer import (
    SqliteIdentifierIndexer,
)
from dds_core.infrastructure.sqlite_identifier_repository import (
    SqliteIdentifierRepository,
)
from dds_core.infrastructure.sqlite_index_writer import SqliteIndexWriter
from dds_core.infrastructure.sqlite_native_file_repository import (
    SqliteNativeFileRepository,
)
from dds_core.infrastructure.sqlite_query_popularity_repository import (
    SqliteQueryPopularityRepository,
)
from dds_core.infrastructure.sqlite_reference_repository import (
    SqliteReferenceRepository,
)
from dds_core.infrastructure.sqlite_scan_error_repository import (
    SqliteScanErrorRepository,
)
from dds_core.infrastructure.sqlite_scan_metrics_repository import (
    SqliteScanMetricsRepository,
)
from dds_core.infrastructure.sqlite_scan_state_repository import (
    SqliteScanStateRepository,
)
from dds_core.infrastructure.sqlite_search_suggestion_repository import (
    SqliteSearchSuggestionRepository,
)
from dds_core.infrastructure.sqlite_suggestion_term_repository import (
    SqliteSuggestionTermRepository,
)
from dds_core.infrastructure.sqlite_tag_repository import SqliteTagRepository
from dds_core.infrastructure.sqlite_tag_suggestion_repository import (
    SqliteTagSuggestionRepository,
)
from dds_core.infrastructure.sqlite_tqr_resolution_repository import (
    SqliteTqrResolutionRepository,
)
from dds_core.infrastructure.tqr_registry_importer import (
    TqrRegistryImporter,
    find_tqr_registry,
)
from dds_web.bootstrap.dwg import create_dwg_components


@dataclass(frozen=True)
class ApplicationComponents:
    """Typed composition-root contract."""

    db: SQLiteAdapter
    database_manager: DatabaseManager
    scanner: DirectoryScanner
    hasher: FileHasher
    text_extractor: PyMuPDFTextExtractor
    document_repository: SqliteDocumentRepository
    indexer: TextIndexer
    search_engine: SearchEngine
    search_suggestion_service: SearchSuggestionService
    module_lifecycle: ModuleLifecycle
    scan_orchestrator: ScanOrchestrator
    rd_directory: str
    document_metadata_service: DocumentMetadataService
    document_relation_service: DocumentRelationService
    document_set_export_service: DocumentSetExportService
    native_file_service: EditableFileService
    native_file_repository: SqliteNativeFileRepository
    editable_file_repository: SqliteEditableFileRepository
    dwg_pdf_link_repository: SqliteDwgPdfLinkRepository
    database_maintenance_service: DatabaseMaintenanceService
    tqr_registry_path: str
    reference_data_service: ReferenceDataService
    scan_error_repository: SqliteScanErrorRepository
    scan_metrics_repository: SqliteScanMetricsRepository
    identifier_repository: SqliteIdentifierRepository
    identifier_indexer: SqliteIdentifierIndexer
    tag_lookup_service: TagLookupService
    dwg_components: Any | None = None


def open_database(db_path: str, event_bus: IEventBus) -> tuple[SQLiteAdapter, DatabaseManager]:
    """Open the SQLite adapter and apply schema preflight/migrations."""
    db = SQLiteAdapter(db_path, event_bus=event_bus)
    database_manager = DatabaseManager(db)
    schema_status = database_manager.schema_status()
    if schema_status.state in {"future", "too_old"}:
        raise RuntimeError(f"{schema_status.message} Требуется повторная индексация.")
    if schema_status.state == "migratable":
        print(f"WARNING:  {schema_status.message}")
    database_manager.ensure_all()
    print(
        f"INFO:     Схема БД: v{database_manager.get_schema_version()} "
        f"(целевая v{database_manager.schema_status().target_version})"
    )
    index_status = database_manager.index_status()
    print(f"INFO:     {index_status.message}")
    if index_status.requires_reindex:
        print("WARNING:  Требуется повторная индексация документов.")
    return db, database_manager


def bootstrap_data(db: SQLiteAdapter, dds_config: dict[str, Any]) -> tuple[bool, Path | None]:
    """Seed reference data and the TQR registry into an opened database."""
    reference_data_path = dds_config.get(
        "reference_data_path",
        core_config.DEFAULT_REFERENCES_JSON_PATH,
    )
    ref_initializer = ReferenceDataInitializer(db, reference_data_path)
    stats = ref_initializer.initialize()
    if stats["codes_inserted"] or stats["aliases_inserted"]:
        print(
            f"INFO:     Справочники загружены из JSON: "
            f"кодов={stats['codes_inserted']}, "
            f"псевдонимов={stats['aliases_inserted']}"
        )
    else:
        print("INFO:     Инициализация справочников не выполнена (см. логи).")

    registry_path = find_tqr_registry(
        dds_config.get("tqr_registry_path"),
        [Path.cwd(), Path(__file__).resolve().parents[2]],
    )
    if registry_path is None:
        return False, None
    registry_imported = False
    try:
        importer = TqrRegistryImporter(db)
        if importer.is_current(registry_path):
            print(f"INFO:     Реестр TQR не изменился: {registry_path}")
        else:
            imported = importer.import_file(registry_path)
            registry_imported = True
            print(f"INFO:     Реестр TQR импортирован: {registry_path} ({imported} строк)")
    except Exception as exc:
        print(f"  ! Не удалось импортировать реестр TQR: {exc}")
    return registry_imported, registry_path


def create_components(
    config: dict,
    event_bus: IEventBus,
    process_runner: ProcessTaskRunner,
    index_plan_worker: Callable[..., Any],
    scan_executor: Executor | None = None,
) -> ApplicationComponents:
    """Создаёт все компоненты DDS через dependency injection.

    Включая компоненты фильтрации по метаданным, инициализацию
    справочников из JSON, ``SqliteIndexWriter`` для записи планов
    индексации, ``SqliteDocumentRepository`` для read-side доступа
    к документам (Фаза 8, ADR-008) и передачу исполнителя
    subprocess-задач (``process_runner``) вместе с worker'ом
    (``index_plan_worker``) в ``ScanOrchestrator``.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Извлечение путей из ``config["dds"]``.              |
    +---+-----------------------------------------------------+
    | 2 | Создание ``SQLiteAdapter`` +                        |
    |   | ``DatabaseManager.ensure_all()``.                   |
    +---+-----------------------------------------------------+
    | 3 | Инициализация справочников из JSON, если таблицы    |
    |   | пусты.                                             |
    +---+-----------------------------------------------------+
    | 4 | Создание инфраструктурных компонентов:              |
    |   | ``DirectoryScanner``, ``FileHasher``,               |
    |   | ``PyMuPDFTextExtractor``, ``FTS5SearchBackend``,    |
    |   | ``SqliteIndexWriter``, ``SqliteDocumentRepository``.|
    +---+-----------------------------------------------------+
    | 5 | Создание application-компонентов:                   |
    |   | ``TextIndexer`` (с ``SqliteIndexWriter`` и          |
    |   | ``IDocumentRepository``), ``SearchEngine`` (с       |
    |   | ``IDocumentRepository``), ``ModuleLifecycle``,      |
    |   | ``ScanOrchestrator``.                               |
    +---+-----------------------------------------------------+
    | 6 | Создание ``DocumentCache`` (с                       |
    |   | ``IDocumentRepository``) и передача его в           |
    |   | ``ScanOrchestrator``.                               |
    +---+-----------------------------------------------------+
    | 7 | Создание репозиториев справочников и сервисов       |
    |   | фильтрации.                                         |
    +---+-----------------------------------------------------+
    | 8 | Передача ``event_bus`` во все компоненты, которые   |
    |   | публикуют события.                                 |
    +---+-----------------------------------------------------+
    | 9 | Передача ``process_runner`` и ``index_plan_worker`` |
    |   | в ``ScanOrchestrator``.                             |
    +---+-----------------------------------------------------+
    | 10| Возврат словаря компонентов.                        |
    +---+-----------------------------------------------------+

    Args:
        config: Словарь конфигурации из ``config.json``.
        event_bus: Шина событий для публикации.
        process_runner: Исполнитель subprocess-задач
            (``ProcessTaskRunner``). Передаётся в
            ``ScanOrchestrator``. Обязателен.
        index_plan_worker: Picklable-функция формирования плана
            индексации одного PDF (``build_index_plan_in_subprocess``).
            Передаётся как ``Callable`` без импорта
            ``subprocess_tasks`` в application. Обязательна.
        scan_executor: Пул потоков для операций сканирования.
            Если ``None``, используется дефолтный пул.

    Returns:
        Словарь созданных компонентов.
    """
    # Пути из конфигурации
    dds_config = config.get("dds", {})
    db_path = dds_config.get("db_path", core_config.DEFAULT_DB_PATH)
    rd_directory = dds_config.get(
        "rd_directory",
        core_config.DEFAULT_RD_DIRECTORY,
    )
    modules_directory = dds_config.get(
        "modules_directory",
        core_config.DEFAULT_MODULES_DIRECTORY,
    )

    # База данных и данные-справочники.
    db, database_manager = open_database(db_path, event_bus)
    registry_imported, registry_path = bootstrap_data(db, dds_config)

    # Инфраструктурные компоненты
    scanner = DirectoryScanner()
    hasher = FileHasher()
    text_extractor = PyMuPDFTextExtractor()
    search_backend = FTS5SearchBackend(db)
    index_writer = SqliteIndexWriter(db)

    # Отчёт об ошибках сканирования (ADR-009).
    scan_error_repository = SqliteScanErrorRepository(db)
    scan_metrics_repository = SqliteScanMetricsRepository(db)

    # Application-компоненты
    #
    # Read-side доступ к документам делегируется
    # SqliteDocumentRepository (Фаза 8, ADR-008). SQL-строки
    # для чтения метаданных и текста страниц выведены из
    # application-слоя.
    document_repository = SqliteDocumentRepository(db)
    native_file_repository = SqliteNativeFileRepository(db)
    editable_file_repository = SqliteEditableFileRepository(db)
    dwg_pdf_link_repository = SqliteDwgPdfLinkRepository(db)
    dwg_pdf_policy = (
        os.environ.get(
            core_config.DWG_PDF_MATCH_POLICY_ENV,
            core_config.DWG_PDF_MATCH_POLICY_DEFAULT,
        )
        .strip()
        .lower()
    )
    if dwg_pdf_policy not in {"legacy", "shadow", "v1"}:
        print(f"WARNING:  Неизвестная политика DWG→PDF {dwg_pdf_policy!r}; используется legacy.")
        dwg_pdf_policy = "legacy"
    database_maintenance_service = DatabaseMaintenanceService(SqliteDatabaseMaintenance())
    native_file_service = EditableFileService(
        scanner=scanner,
        document_repository=document_repository,
        native_repository=native_file_repository,
        editable_repository=editable_file_repository,
        rd_directory=rd_directory,
        dwg_pdf_link_repository=dwg_pdf_link_repository,
        dwg_pdf_policy=dwg_pdf_policy,
    )
    identifier_repository = SqliteIdentifierRepository(db)
    identifier_indexer = SqliteIdentifierIndexer(db)
    indexer = TextIndexer(text_extractor, index_writer, document_repository)
    search_engine = SearchEngine(
        search_backend,
        document_repository,
        identifier_repository=identifier_repository,
        query_analyzer=QueryAnalyzer(
            synonyms=StaticSynonymProvider(),
            lemmatizer=PymorphyLemmatizer(),
        ),
        query_planner=QueryPlanner(),
    )
    search_suggestion_service = SearchSuggestionService(
        SqliteSearchSuggestionRepository(db),
        term_repository=SqliteSuggestionTermRepository(db),
        popularity_repository=SqliteQueryPopularityRepository(db),
        tag_repository=SqliteTagSuggestionRepository(db),
        cache_size=core_config.SEARCH_SUGGESTION_CACHE_SIZE,
        cache_ttl_seconds=core_config.SEARCH_SUGGESTION_CACHE_TTL_SECONDS,
    )
    tag_lookup_service = TagLookupService(SqliteTagRepository(db))

    def _refresh_tag_index() -> int:
        count = tag_lookup_service.refresh_incremental()
        search_suggestion_service.invalidate()
        return count

    # Модульный загрузчик и проверка зависимостей
    module_loader = ModuleLoader(db, modules_directory)
    dependency_checker = DependencyChecker(db, core_config.APP_VERSION)
    module_lifecycle = ModuleLifecycle(
        db=db,
        modules_directory=modules_directory,
        dds_version=core_config.APP_VERSION,
        event_bus=event_bus,
        loader=module_loader,
        checker=dependency_checker,
    )

    document_cache = DocumentCache(document_repository)

    # Репозитории справочников (основная таблица + таблица псевдонимов)
    object_repo = SqliteReferenceRepository(
        db,
        main_table_name="object_reference",
        alias_table_name="object_reference_alias",
    )
    discipline_repo = SqliteReferenceRepository(
        db,
        main_table_name="discipline_reference",
        alias_table_name="discipline_reference_alias",
    )
    document_type_repo = SqliteReferenceRepository(
        db,
        main_table_name="document_type_reference",
        alias_table_name="document_type_reference_alias",
    )

    document_metadata_service = DocumentMetadataService(
        repository=SqliteDocumentMetadataRepository(db),
        object_repo=object_repo,
        discipline_repo=discipline_repo,
        document_type_repo=document_type_repo,
    )
    document_relation_service = DocumentRelationService(
        text_extractor=text_extractor,
        rd_directory=rd_directory,
        tqr_repository=SqliteTqrResolutionRepository(db),
        card_repository=SqliteDocumentCardRepository(db),
        relation_repository=SqliteDocumentRelationRepository(db),
        editable_repository=editable_file_repository,
    )
    document_set_export_service = DocumentSetExportService(
        SqliteDocumentCardRepository(db),
        rd_directory,
    )

    # Startup relation reconciliation: после миграции старой БД
    # member-записи могут отсутствовать.
    try:
        if document_relation_service.has_pending_documents():
            stats = document_relation_service.refresh_incremental()
            print(
                "INFO:     Связи обновлены при старте: "
                f"docs={stats['new_documents']}, tqr={stats['tqr']}"
            )
    except Exception as exc:
        print(f"  ! Не удалось обновить связи при старте: {exc}")

    if registry_imported:
        try:
            stats = document_relation_service.refresh_registry_links()
            print(
                "INFO:     Связи TQR обновлены из реестра: "
                f"tqr={stats['tqr']}, unresolved={stats['unresolved']}"
            )
        except Exception as exc:
            print(f"  ! Не удалось обновить связи TQR: {exc}")

    reference_data_service = ReferenceDataService(
        object_repo=object_repo,
        discipline_repo=discipline_repo,
        document_type_repo=document_type_repo,
    )

    scan_orchestrator = ScanOrchestrator(
        scan_state_repository=SqliteScanStateRepository(db),
        scanner=scanner,
        hasher=hasher,
        text_extractor=text_extractor,
        indexer=indexer,
        module_lifecycle=module_lifecycle,
        event_bus=event_bus,
        process_runner=process_runner,
        index_plan_worker=index_plan_worker,
        scan_executor=scan_executor,
        document_cache=document_cache,
        document_metadata_service=document_metadata_service,
        document_relation_service=document_relation_service,
        native_file_service=native_file_service,
        scan_error_repository=scan_error_repository,
        scan_metrics_repository=scan_metrics_repository,
        identifier_indexer=identifier_indexer,
        suggestion_terms_rebuild=search_suggestion_service.rebuild_terms,
        suggestion_context_rebuild=search_suggestion_service.rebuild_context,
        tag_index_rebuild=_refresh_tag_index,
    )

    try:
        dwg_components = create_dwg_components(
            config,
            db.get_db_path(),
            db=db,
            rd_directory=rd_directory,
        )
    except (OSError, ValueError) as exc:
        print(f"WARNING:  DWG viewer/sidecar недоступны: {exc}")
        dwg_components = None
    return ApplicationComponents(
        db=db,
        database_manager=database_manager,
        scanner=scanner,
        hasher=hasher,
        text_extractor=text_extractor,
        document_repository=document_repository,
        indexer=indexer,
        search_engine=search_engine,
        search_suggestion_service=search_suggestion_service,
        module_lifecycle=module_lifecycle,
        scan_orchestrator=scan_orchestrator,
        rd_directory=rd_directory,
        document_metadata_service=document_metadata_service,
        document_relation_service=document_relation_service,
        document_set_export_service=document_set_export_service,
        native_file_service=native_file_service,
        native_file_repository=native_file_repository,
        editable_file_repository=editable_file_repository,
        dwg_pdf_link_repository=dwg_pdf_link_repository,
        database_maintenance_service=database_maintenance_service,
        tqr_registry_path=(str(registry_path) if registry_path is not None else ""),
        reference_data_service=reference_data_service,
        scan_error_repository=scan_error_repository,
        scan_metrics_repository=scan_metrics_repository,
        identifier_repository=identifier_repository,
        identifier_indexer=identifier_indexer,
        tag_lookup_service=tag_lookup_service,
        dwg_components=dwg_components,
    )


def initialize_modules(config: dict, components: ApplicationComponents) -> None:
    """Инициализирует модули из ``dds_modules/``.

    Операции:

    +---+-----------------------------------------------------+
    | № | Описание                                            |
    +===+=====================================================+
    | 1 | Извлечение ``config["modules"]`` →                  |
    |   | ``module_configs``.                                 |
    +---+-----------------------------------------------------+
    | 2 | ``module_lifecycle.initialize_all(module_configs)`` |
    |   | → ``(loaded, errors)``.                             |
    +---+-----------------------------------------------------+
    | 3 | Вывод списка загруженных модулей.                   |
    +---+-----------------------------------------------------+
    | 4 | Вывод списка ошибок загрузки.                       |
    +---+-----------------------------------------------------+

    Args:
        config: Словарь конфигурации из ``config.json``.
        components: Словарь созданных компонентов.
    """
    module_configs = config.get("modules", {})
    module_lifecycle = components.module_lifecycle
    loaded, errors = module_lifecycle.initialize_all(module_configs)

    if loaded:
        print(f"Загружено модулей: {len(loaded)}")
        for name in loaded:
            print(f"INFO:     {name}")

    if errors:
        print(f"Ошибки загрузки модулей: {len(errors)}")
        for error in errors:
            print(f"  ✗ {error}")
