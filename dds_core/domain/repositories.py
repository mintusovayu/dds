"""Контракты repository/read-side доступа."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any, Protocol, runtime_checkable

from .document_card_records import (
    BaseRelationRecord,
    DocumentPathRecord,
    DocumentRelationRecord,
    FamilyDocumentRecord,
    FamilyMemberRecord,
    IndexedHashRecord,
    OfficialFamilyDocRecord,
    SetAllMemberRecord,
    SetGenIdentifierRecord,
    SetMemberRecord,
    TqrFamilyRecord,
    TqrRelationRecord,
)
from .editable_files import NativeFileRecord
from .models import (
    Document,
    DocumentMetadata,
    IdentifierHit,
    ScanError,
    ScanMetrics,
)
from .scan_state_records import ScanMetaRecord, ScanMetricsRecord, ScanStateRecord


@runtime_checkable
class IScanStateRepository(Protocol):
    """SQL-репозиторий состояния сканирования."""

    def indexed_documents(self) -> list[Any]: ...
    def last_scan_state(self) -> ScanStateRecord | None: ...
    def last_scan_state_for_phase(self, phase: str) -> ScanStateRecord | None: ...
    def last_scan_metrics(self, scan_id: int) -> ScanMetricsRecord | None: ...
    def interrupt_running(self, completed_at: str) -> None: ...
    def interrupt_stale_running(self, completed_at: str, stale_before: str) -> int: ...
    def last_scan_meta(self) -> ScanMetaRecord | None: ...
    def touch_scan(self, scan_id: int, heartbeat_at: str) -> None: ...
    def set_total_files(self, scan_id: int, total_files: int) -> None: ...
    def request_cancel(self, scan_id: int) -> None: ...
    def indexed_hash_rows(self) -> list[IndexedHashRecord]: ...
    def has_documents(self) -> bool: ...

    def document_count(self) -> int: ...
    def create_scan(self, phase: str, started_at: str, owner_id: str = "") -> int: ...
    def complete_scan(
        self,
        scan_id: int,
        status: str,
        completed_at: str,
        total_files: int,
        processed_files: int,
        current_file: str,
        errors: int,
    ) -> None: ...


@runtime_checkable
class IDocumentMetadataRepository(Protocol):
    """SQL-репозиторий метаданных фильтрации."""

    def documents(self) -> list[tuple[str, str]]: ...
    def has_pending_documents(self) -> bool: ...
    def update_metadata(
        self,
        rows: list[tuple[str, str | None, str | None, str | None, int]],
    ) -> None: ...


@runtime_checkable
class IDocumentRelationRepository(Protocol):
    """Write/read SQL relation-слоя."""

    def all_documents(self) -> list[DocumentRelationRecord]: ...
    def clear_auto_relations(self) -> None: ...
    def clear_members(self) -> None: ...
    def upsert_family(
        self,
        family_id: str,
        family_key: str,
        project_code: str,
        object_code: str,
        discipline_code: str,
        document_type: str,
        sequence_code: str,
        now: str,
    ) -> None: ...
    def upsert_member(
        self,
        doc_id: str,
        family_id: str,
        role: str,
        official_revision: str | None,
        construction_kind: str | None,
        construction_number: str | None,
        construction_revision: str | None,
    ) -> None: ...
    def insert_relation(
        self,
        source_doc_id: str,
        target_family_id: str | None,
        target_doc_id: str | None,
        relation_type: str,
        raw_target_code: str | None,
        source: str,
        confidence: float,
        evidence: str,
        review_status: str,
        now: str,
    ) -> None: ...
    def families(self) -> dict[str, str]: ...
    def official_family_docs(self) -> list[OfficialFamilyDocRecord]: ...
    def all_doc_paths(self) -> list[DocumentPathRecord]: ...
    def pending_documents(self) -> list[DocumentRelationRecord]: ...
    def page_text(self, doc_id: str) -> str | None: ...
    def tqr_members(self) -> list[OfficialFamilyDocRecord]: ...
    def delete_auto_tqr_relations(self) -> None: ...


@runtime_checkable
class IDocumentCardRepository(Protocol):
    """Read-side SQL для карточки документа."""

    def document(self, doc_id: str) -> dict[str, Any] | None: ...
    def is_indexing(self) -> bool: ...
    def member(self, doc_id: str) -> FamilyMemberRecord | None: ...
    def family_key(self, family_id: str) -> str | None: ...
    def members(self, family_id: str) -> list[FamilyDocumentRecord]: ...
    def set_members(self, set_prefix: str) -> list[SetMemberRecord]: ...
    def set_all_members(self, set_prefix: str) -> list[SetAllMemberRecord]: ...
    def set_gen_identifiers(self, set_prefix: str) -> list[SetGenIdentifierRecord]: ...
    def tqr_relations(self, doc_id: str) -> list[TqrRelationRecord]: ...
    def base_relation(self, doc_id: str) -> BaseRelationRecord | None: ...
    def tqr_for_family(self, family_id: str) -> list[TqrFamilyRecord]: ...
    def native_for_docs(self, doc_ids: list[str]) -> dict[str, NativeFileRecord]: ...
    def search_flags(self, doc_ids: list[str]) -> dict[str, tuple[bool, bool, bool]]: ...
    def tags_for_doc(self, doc_id: str) -> list[str]: ...


@runtime_checkable
class ITqrResolutionRepository(Protocol):
    """Хранилище TQR-решений и связанных read-model."""

    def load_resolution(self, doc_id: str) -> dict[str, Any] | None: ...
    def save_resolution(
        self,
        doc_id: str,
        customer_resolution: str,
        as_resolution: str,
        source: str,
        extracted_at: str,
        confidence: float,
        pages: list[int],
    ) -> None: ...
    def invalidate(self, doc_id: str | None = None) -> None: ...
    def load_registry(self) -> dict[str, dict[str, Any]]: ...
    def page_texts(self, doc_id: str) -> tuple[list[str], list[int]]: ...
    def document(self, doc_id: str) -> dict[str, Any] | None: ...
    def tqr_document_ids(self) -> list[str]: ...


@runtime_checkable
class IDocumentSetExportService(Protocol):
    """Экспорт комплекта в ZIP и объединённый PDF."""

    def build_zip(self, set_key: str) -> tuple[Any, str]: ...
    def build_merged_pdf(self, set_key: str) -> tuple[Any, str]: ...


@runtime_checkable
class IDocumentCardQuery(Protocol):
    """Read-only построение карточки документа."""

    def get_card(self, doc_id: str) -> dict[str, Any] | None:
        """Возвращает карточку или None."""
        ...


@runtime_checkable
class IFileNamesExporter(Protocol):
    """Выгрузка имён файлов и SHA-256 в отдельный файл."""

    @property
    def default_path(self) -> str:
        """Путь, который будет отображён пользователю."""
        ...

    def export(self) -> tuple[str, int]:
        """Сохраняет файл и возвращает (путь, число строк)."""
        ...

    def count(self) -> int:
        """Возвращает число документов для выгрузки."""
        ...


@runtime_checkable
class IIdentifierIndexer(Protocol):
    """Перестройка индекса идентификаторов из page_text."""

    def rebuild(self) -> int:
        """Перестраивает индекс и возвращает число записей."""
        ...

    def rebuild_changed_since(
        self,
        since_iso: str,
        progress: Callable[[int, int], None] | None = None,
    ) -> int:
        """Обновляет identifiers документов, изменённых после ``since_iso``."""
        ...


@runtime_checkable
class IIdentifierRepository(Protocol):
    """Поиск по индексу технических идентификаторов (ADR-013)."""

    def search(self, query: str, limit: int = 50) -> list[IdentifierHit]:
        """Возвращает идентификаторы, похожие на запрос."""
        ...

    def count(self) -> int:
        """Возвращает число записей индекса."""
        ...


@runtime_checkable
class IDocumentRepository(Protocol):
    """Read-side доступ к документам и их текстовому содержимому.

    Реализуется инфраструктурным слоем. Заменяет прямые SQL-запросы
    к таблицам ``documents`` и ``text_index_fts`` в application-слое
    (Фаза 8, ADR-008). Read-side контракт отделён от write-side
    (:class:`IIndexWriter`) и от общего доступа к БД
    (:class:`IDatabase`).

    Application-слой (``TextIndexer``, ``SearchEngine``,
    ``DocumentCache``) зависит только от этого Protocol, не зная
    о конкретной схеме БД. Замена SQLite на другой бэкенд требует
    лишь новой реализации Protocol.

    Реализации:
        ``dds_core/infrastructure/sqlite_document_repository.py``
        → ``SqliteDocumentRepository``.
    """

    def get_by_hash(self, file_hash: str) -> str | None:
        """Возвращает ``doc_id`` документа с указанным хешем.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT doc_id FROM documents                       |
        |   | WHERE file_hash = ?``.                              |
        +---+-----------------------------------------------------+
        | 2 | Если строка найдена → возврат ``doc_id``.           |
        +---+-----------------------------------------------------+
        | 3 | Иначе — возврат ``None``.                           |
        +---+-----------------------------------------------------+

        Args:
            file_hash: Хеш файла (SHA-256).

        Returns:
            ``doc_id`` документа или ``None``, если документ с
            таким хешем не найден.
        """
        ...

    def get_by_path(self, file_path: str) -> str | None:
        """Возвращает ``doc_id`` документа по относительному пути.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT doc_id FROM documents                       |
        |   | WHERE file_path = ?``.                              |
        +---+-----------------------------------------------------+
        | 2 | Если строка найдена → возврат ``doc_id``.           |
        +---+-----------------------------------------------------+
        | 3 | Иначе — возврат ``None``.                           |
        +---+-----------------------------------------------------+

        Args:
            file_path: Относительный путь к файлу документа
                (относительно каталога РД).

        Returns:
            ``doc_id`` документа или ``None``, если документ с
            таким путём не найден.
        """
        ...

    def get_metadata(self, file_path: str) -> DocumentMetadata | None:
        """Возвращает метаданные документа для ленивого хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT doc_id, file_hash, cached_size,             |
        |   | cached_mtime FROM documents WHERE file_path = ?``.   |
        +---+-----------------------------------------------------+
        | 2 | Если строка найдена → возврат :class:`DocumentMetadata`.|
        +---+-----------------------------------------------------+
        | 3 | Иначе — возврат ``None``.                           |
        +---+-----------------------------------------------------+

        Args:
            file_path: Относительный путь к файлу документа.

        Returns:
            :class:`DocumentMetadata` или ``None``.
        """
        ...

    def get_by_id(self, doc_id: str) -> Document | None:
        """Возвращает полные метаданные документа по идентификатору.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT doc_id, file_path, file_hash, file_size,    |
        |   | page_count, indexed_at, last_modified                |
        |   | FROM documents WHERE doc_id = ?``.                  |
        +---+-----------------------------------------------------+
        | 2 | Если строка найдена → возврат :class:`Document`.    |
        +---+-----------------------------------------------------+
        | 3 | Иначе — возврат ``None``.                           |
        +---+-----------------------------------------------------+

        Args:
            doc_id: Идентификатор документа.

        Returns:
            :class:`Document` или ``None``.
        """
        ...

    def load_all(self) -> dict[str, DocumentMetadata]:
        """Загружает метаданные всех документов одним SELECT-запросом.

        Используется :class:`DocumentCache` для предзагрузки
        таблицы ``documents`` в память перед фазой хеширования.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT doc_id, file_path, file_hash, cached_size,  |
        |   | cached_mtime FROM documents``.                       |
        +---+-----------------------------------------------------+
        | 2 | Формирование словаря ``{file_path: DocumentMetadata}``.|
        +---+-----------------------------------------------------+

        Returns:
            Словарь с ключом ``file_path``. Пустой словарь,
            если таблица ``documents`` пуста.
        """
        ...

    def get_page_text(self, doc_id: str, page_number: int) -> str:
        """Возвращает текстовое содержимое страницы документа.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | ``SELECT text_content FROM text_index_fts            |
        |   | WHERE doc_id = ? AND page_number = ?``.              |
        +---+-----------------------------------------------------+
        | 2 | Если строка найдена → возврат текста.               |
        +---+-----------------------------------------------------+
        | 3 | Иначе — возврат пустой строки.                      |
        +---+-----------------------------------------------------+

        Args:
            doc_id: Идентификатор документа.
            page_number: Номер страницы (0-based).

        Returns:
            Текст страницы или пустая строка, если страница
            отсутствует.
        """
        ...


# ======================================================================
# Интерфейс отчёта об ошибках сканирования (ADR-009)
# ======================================================================


@runtime_checkable
class IScanErrorRepository(Protocol):
    """Абстракция долговременного отчёта об ошибках сканирования.

    Реализуется инфраструктурным слоем (таблица ``scan_errors``,
    ADR-009). Используется ``ScanPipeline`` для записи ошибок и
    веб-слоем — для чтения, удаления и мониторинга объёма.

    Инварианты:

    - ``record_many`` не влияет на ``documents``/``text_index_fts``
      и не меняет статус сканирования;
    - ``delete_by_scan`` удаляет только записи указанного ``scan_id``
      и не затрагивает ``scan_state``;
    - методы чтения не изменяют состояние.
    """

    def record_many(self, errors: Sequence[ScanError]) -> int:
        """Записывает пакет ошибок.

        Args:
            errors: Записи об ошибках. Пустая последовательность —
                no-op.

        Returns:
            Количество вставленных записей.
        """
        ...

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanError]:
        """Возвращает ошибки сканирования постранично.

        Args:
            scan_id: Идентификатор сканирования.
            limit: Максимальное число записей.
            offset: Смещение.

        Returns:
            Список ошибок, упорядоченный по ``error_id``.
        """
        ...

    def count_by_scan(self, scan_id: int) -> int:
        """Возвращает количество ошибок сканирования.

        Args:
            scan_id: Идентификатор сканирования.

        Returns:
            Количество записей (0, если ошибок нет).
        """
        ...

    def delete_by_scan(self, scan_id: int) -> int:
        """Удаляет ошибки одного сканирования.

        Args:
            scan_id: Идентификатор сканирования.

        Returns:
            Количество удалённых записей (0, если записей не было).
        """
        ...

    def get_scan_counts(self) -> dict[int, int]:
        """Возвращает количество ошибок по сканированиям.

        Returns:
            Словарь ``{scan_id: error_count}``. Пустой словарь,
            если ошибок нет.
        """
        ...

    def get_stats(self) -> dict[str, int]:
        """Возвращает статистику хранения отчёта.

        Returns:
            Словарь с ключами:

            - ``rows_total`` — всего строк;
            - ``scans_total`` — сканирований с ошибками;
            - ``size_bytes`` — оценка размера таблицы (0, если
              оценка недоступна).
        """
        ...


@runtime_checkable
class IScanMetricsRepository(Protocol):
    """Абстракция хранения метрик этапов сканирования (ADR-011).

    Используется ``ScanPipeline`` для записи и веб-слоем — для
    чтения. Запись не должна влиять на статус сканирования.
    """

    def record_many(self, metrics: Sequence[ScanMetrics]) -> int:
        """Записывает пакет метрик.

        Args:
            metrics: Записи метрик. Пустая последовательность — no-op.

        Returns:
            Количество вставленных записей.
        """
        ...

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanMetrics]:
        """Возвращает метрики сканирования постранично.

        Args:
            scan_id: Идентификатор сканирования.
            limit: Максимум записей.
            offset: Смещение.

        Returns:
            Список метрик, упорядоченный по ``metric_id``.
        """
        ...

    def count_by_scan(self, scan_id: int) -> int:
        """Возвращает количество метрик сканирования."""
        ...

    def delete_by_scan(self, scan_id: int) -> int:
        """Удаляет метрики сканирования и возвращает их количество."""
        ...


# ======================================================================
# Внутренние интерфейсы ядра: извлечение текста
# ======================================================================


# ======================================================================
# Внутренние интерфейсы ядра: извлечение текста (экстрактор)
# ======================================================================


# ======================================================================
# Внутренние интерфейсы ядра: поисковый бэкенд
# ======================================================================


# ======================================================================
# Внутренние интерфейсы ядра: сканер каталога
# ======================================================================
