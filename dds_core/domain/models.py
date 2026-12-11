"""
Модели данных ядра DDS.

Этот модуль содержит все модели данных, используемые в ядре DDS.
Модели являются простыми структурами данных (dataclasses) без
бизнес-логики. Бизнес-логика реализуется в application layer.

Принципы:
- Модели не содержат бизнес-логики.
- Модели не зависят от инфраструктурных компонентов.
- Модели являются неизменяемыми там, где это возможно.
- Модели используются во всех слоях архитектуры.

Модели:

Перечисления:
    ScanPhase — фаза сканирования (primary/secondary).
    ScanStatus — статус сканирования.
    ScanErrorCode — код ошибки обработки файла при сканировании.
    ScanError — запись об ошибке сканирования для отчёта.
    ModuleStatus — статус модуля.
    IndexState — состояние индексации системы.
    HashOutcome — результат операции ленивого хеширования.

Документ и текстовый индекс:
    Document — метаданные документа.
    DocumentInfo — информация о документе для передачи.

Поиск:
    PageHit — совпадение на странице документа (включая термины
        подсветки, извлечённые на сервере).
    SearchResult — сгруппированный результат поиска по документу.
    SearchFilters — фильтры для комбинированного поиска.

Сканирование:
    ScanProgress — прогресс сканирования.
    IndexStatus — фактическое состояние индексации.
    HashResult — результат хеширования файла для конвейера.

Модули:
    ModuleConfig — конфигурация модуля.
    ModuleDependency — зависимость модуля.
    ModuleManifest — манифест модуля.
    ModuleInfo — информация о модуле.

Предпросмотр документа (рендер и подсветка):
    WordEntry — слово страницы с координатами и нормализованной формой.
    WordIndex — индекс слов одной страницы.
    PageHighlight — прямоугольник подсветки в нормализованных координатах.

Скорректированный план (шаг 4.2 рефакторинга v5.0):

Из класса ``SearchResult`` удалены два property:

- ``best_page`` — возвращало страницу с наименьшим номером.
- ``representative_snippet`` — возвращало сниппет страницы с
  наименьшим номером.

Причина: оба property не использовались в коде. Единственные
потребители (клиентский ``search.js`` и внутренние обработчики
поиска) обращаются к ``result.pages[0]`` напрямую после
сортировки на стороне сервера (страницы внутри ``SearchResult``
отсортированы по возрастанию ``page_number`` бэкендом
``FTS5SearchBackend``). Property были добавлены как
преждевременная абстракция и не нашли применения; удаление
устраняет мёртвый код.

Скорректированный план (Фаза 3 рефакторинга v9):

В класс ``WordEntry`` добавлено поле ``block_no: int`` — номер
блока, к которому относится строка. Причина: ключ
``WordIndex.by_line`` — кортеж ``(block_no, line_no)``, потому что
PyMuPDF нумерует строки отдельно в каждом блоке, начиная с 0.
Ранее ``block_no`` отсутствовал в модели, и группировка по
``by_line`` выполнялась через параллельный список
``block_line_pairs`` с хрупким инвариантом «индекс i в обоих
списках соответствует одному слову». Добавление поля устраняет
инвариант: ``WordEntry`` теперь самодостаточен, а группировка
строится напрямую через ``entry.block_no``.

Скорректированный план (Фаза 6 рефакторинга v9):

В класс ``PageHit`` добавлено поле ``terms: tuple[str, ...]`` —
уникальные термины подсветки, извлечённые сервером из сниппета
FTS5. Причина: до Фазы 6 термины извлекались на клиенте
(``dds_web/static/js/search.js``) через регулярные выражения по
маркерам ``[[DDS_HIGHLIGHT_START]]`` / ``[[DDS_HIGHLIGHT_END]]``,
что создавало протечку FTS5-специфики в presentation layer.
Перенос извлечения на сервер (модуль
:mod:`dds_core.domain.snippet_builder`) устраняет
дублирование логики и делает сервер единственной точкой контроля
формата терминов. Поле имеет значение по умолчанию ``()`` для
обратной совместимости с существующими конструкторами
``PageHit`` (например, в ``_search_documents_only`` для пустого
запроса, где сниппет пуст и терминов нет). См. ADR-006.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    # Import the protocol from its defining module, not via the
    # ``interfaces`` re-export barrel: models -> interfaces -> models
    # was a type-only import cycle.
    from .event_bus import IEventBus


# ----------------------------------------------------------------------
# Перечисления
# ----------------------------------------------------------------------
class ScanPhase(StrEnum):
    """
    Фаза сканирования.
    Attributes:
    PRIMARY: Первичная фаза — индексирование текстового слоя.
    Выполняется для всех PDF-файлов в каталоге РД.
    После завершения этой фазы поиск становится доступен.
    SECONDARY: Вторичная фаза — обработка модулями.
    Выполняется для проиндексированных документов.
    Модули извлекают дополнительные данные (штампы, таблицы).
    """

    PRIMARY = "primary"
    SECONDARY = "secondary"


class ScanStatus(StrEnum):
    """
    Статус сканирования.
    Attributes:
    IDLE: Сканирование ещё не запускалось.
    RUNNING: Сканирование выполняется.
    COMPLETED: Сканирование завершено успешно: все файлы обработаны
    без ошибок.
    COMPLETED_WITH_ERRORS: Сканирование завершено, но часть файлов
    обработана с ошибками (некорректные/битые файлы, потерянный
    буфер записи). Инвариант ``processed == total`` соблюдён,
    поиск доступен по успешно проиндексированным документам.
    INTERRUPTED: Сканирование прервано пользователем или сбоем.
    ERROR: Сканирование завершено с ошибкой, при которой
    достоверность результата не гарантирована (например, нарушен
    инвариант прогресса).
    """

    IDLE = "idle"
    RUNNING = "running"
    COMPLETED = "completed"
    COMPLETED_WITH_ERRORS = "completed_with_errors"
    INTERRUPTED = "interrupted"
    ERROR = "error"


class ScanErrorCode(StrEnum):
    """Код ошибки обработки файла при сканировании.

    Используется в отчёте ``scan_errors`` (ADR-009) для
    классификации причин, по которым файл не был проиндексирован.

    Attributes:
        EMPTY_FILE: Файл нулевого размера.
        CORRUPT: Повреждённый или неоткрываемый PDF.
        ENCRYPTED: PDF защищён паролем.
        TOO_BIG: Файл превышает допустимые размеры/объём страниц.
        TIMEOUT: Извлечение не уложилось в таймаут.
        IO_ERROR: Ошибка файловой системы (нет доступа, удалён и т.п.).
        INDEX_PLAN_ERROR: Не удалось построить план индексации
            (причина не классифицирована worker'ом).
        FLUSH_LOSS: Буфер планов потерян при записи.
        WRITE_ERROR: Ошибка записи батча в БД (агрегированная).
    """

    EMPTY_FILE = "empty_file"
    CORRUPT = "corrupt"
    ENCRYPTED = "encrypted"
    TOO_BIG = "too_big"
    TIMEOUT = "timeout"
    IO_ERROR = "io_error"
    INDEX_PLAN_ERROR = "index_plan_error"
    FLUSH_LOSS = "flush_loss"
    WRITE_ERROR = "write_error"

    @property
    def is_excluded_file_issue(self) -> bool:
        """Является ли причина проблемой исходного файла, а не системы."""
        return self in {
            ScanErrorCode.EMPTY_FILE,
            ScanErrorCode.CORRUPT,
            ScanErrorCode.ENCRYPTED,
            ScanErrorCode.TOO_BIG,
            ScanErrorCode.INDEX_PLAN_ERROR,
        }


@dataclass(frozen=True)
class ScanError:
    """Запись об ошибке обработки файла при сканировании.

    Используется репозиторием ``IScanErrorRepository`` для
    долговременного отчёта (таблица ``scan_errors``, ADR-009).
    Модель иммутабельна и не зависит от инфраструктуры.

    Attributes:
        scan_id: Идентификатор сканирования (``scan_state.scan_id``).
        file_path: Относительный путь файла (от каталога РД).
            Для агрегированных ошибок записи может быть пустым.
        stage: Этап обработки: ``hashing``, ``indexing``, ``writing``.
        error_code: Классифицированная причина (``ScanErrorCode``).
        message: Человекочитаемое описание ошибки.
        doc_id: Идентификатор документа, если известен.
        occurred_at: Время возникновения в ISO 8601. Пустая строка —
            репозиторий подставляет ``datetime('now')``.
        error_id: Идентификатор записи в БД. ``0`` для новых записей
            (присваивается при вставке).
        page_number: Номер страницы для постраничной ошибки;
            ``None`` — ошибка документа.
        error_type: Класс исключения (например, ``RuntimeError``).
        attempt: Номер попытки обработки (1 — первая).
        duration_ms: Длительность операции к моменту ошибки.
        file_size: Размер файла в байтах.
    """

    scan_id: int
    file_path: str
    stage: str
    error_code: ScanErrorCode
    message: str = ""
    doc_id: str | None = None
    occurred_at: str = ""
    error_id: int = 0
    page_number: int | None = None
    error_type: str = ""
    attempt: int = 1
    duration_ms: float = 0.0
    file_size: int = 0


@dataclass(frozen=True)
class IdentifierHit:
    """Найденный идентификатор на странице (для tag-поиска)."""

    doc_id: str
    page_number: int
    original: str
    skeleton: str
    score: float = 0.0


@dataclass(frozen=True)
class ScanMetrics:
    """Метрика этапа сканирования (ADR-011).

    Используется для анализа производительности на больших выборках.

    Attributes:
        scan_id: Идентификатор сканирования.
        stage: Этап (``directory_scan``, ``hashing``, ``extracting``,
            ``writing``, ``total``).
        duration_ms: Длительность этапа в миллисекундах.
        files: Количество обработанных файлов.
        errors: Количество ошибок этапа.
        bytes: Суммарный размер файлов в байтах.
        avg_file_ms: Среднее время обработки файла.
        p50_file_ms: Медиана времени обработки файла.
        p95_file_ms: 95-й перцентиль времени обработки файла.
        processed_files: Обработано элементов этапа.
        indexed_files: Успешно проиндексировано/записано.
        skipped_files: Пропущено как неизменённое.
        duplicate_files: Дубликаты по хешу.
        max_file_ms: Максимальное время обработки файла.
        p99_file_ms: 99-й перцентиль времени обработки файла.
        bytes_read: Реально прочитанные байты (хеширование).
        bytes_written: Суммарный размер успешно записанных планов.
        config: JSON-снимок параметров прогона.
        details: Свободные детали (JSON-строка или текст).
        created_at: Время записи (ISO 8601); пустая строка —
            репозиторий подставляет ``datetime('now')``.
        metric_id: Идентификатор записи в БД (``0`` для новой).
    """

    scan_id: int
    stage: str
    duration_ms: float
    files: int = 0
    errors: int = 0
    bytes: int = 0
    avg_file_ms: float | None = None
    p50_file_ms: float | None = None
    p95_file_ms: float | None = None
    p99_file_ms: float | None = None
    max_file_ms: float | None = None
    processed_files: int = 0
    indexed_files: int = 0
    skipped_files: int = 0
    duplicate_files: int = 0
    bytes_read: int = 0
    bytes_written: int = 0
    config: str = ""
    details: str = ""
    created_at: str = ""
    metric_id: int = 0


class ModuleStatus(StrEnum):
    """
    Статус модуля.
    Attributes:
    DISCOVERED: Модуль обнаружен в каталоге dds_modules/.
    LOADING: Модуль в процессе загрузки.
    ACTIVE: Модуль загружен и готов к работе.
    ERROR: Модуль в состоянии ошибки.
    MIGRATION_ERROR: Ошибка миграции данных модуля.
    DEACTIVATED: Модуль деактивирован (зависимость отключена
    или администратор деактивировал).
    SHUTDOWN: Модуль завершил работу.
    REMOVED: Модуль удалён из реестра.
    """

    DISCOVERED = "discovered"
    LOADING = "loading"
    ACTIVE = "active"
    ERROR = "error"
    MIGRATION_ERROR = "migration_error"
    DEACTIVATED = "deactivated"
    SHUTDOWN = "shutdown"
    REMOVED = "removed"


class IndexState(StrEnum):
    """
    Состояние индексации системы.
    Определяется на основе фактических данных в БД и файловой
    системе, а не на основе таблицы scan_state.
    Attributes:
    UNKNOWN: Кэш состояния индексации не заполнен или устарел.
    Требуется пересчёт (нажатие кнопки «Обновить»).
    EMPTY: Система пуста. Нет проиндексированных документов,
    и в каталоге РД есть файлы для индексации.
    FULLY_INDEXED: Все файлы в каталоге РД проиндексированы.
    Поиск доступен по всем документам.
    PARTIALLY_INDEXED: Часть файлов проиндексирована, часть — нет.
    Поиск доступен по проиндексированным документам.
    Требуется сканирование для индексации оставшихся файлов.
    NEEDS_UPDATE: Есть новые или изменённые файлы, которые
    не проиндексированы или требуют переиндексации.
    Поиск доступен по ранее проиндексированным документам.
    NO_SOURCE_FILES: В каталоге РД нет файлов для индексации.
    """

    UNKNOWN = "unknown"
    EMPTY = "empty"
    FULLY_INDEXED = "fully_indexed"
    PARTIALLY_INDEXED = "partially_indexed"
    NEEDS_UPDATE = "needs_update"
    NO_SOURCE_FILES = "no_source_files"


class HashOutcome(StrEnum):
    """
    Результат операции ленивого хеширования файла.
    Определяет дальнейшую судьбу файла в конвейере сканирования
    и используется для точного подсчета статистики прогресса.
    Attributes:
    +-----------------------+--------------------------------------+
    | Исход                 | Описание                             |
    +=======================+======================================+
    | TO_INDEX              | Файл новый или изменённый, требует   |
    |                       | извлечения текста и записи в БД.     |
    +-----------------------+--------------------------------------+
    | DUPLICATE             | Файл не изменился по хешу, но хеш    |
    |                       | уже есть в БД (дубликат контента).   |
    +-----------------------+--------------------------------------+
    | SKIPPED_UNCHANGED     | Метаданные файла (размер, дата)      |
    |                       | совпали с кэшем в БД. Хеширование    |
    |                       | пропущено для ускорения.             |
    +-----------------------+--------------------------------------+
    | ERROR                 | Произошла ошибка при чтении файла    |
    |                       | или вычислении хеша.                 |
    +-----------------------+--------------------------------------+
    """

    TO_INDEX = "to_index"
    DUPLICATE = "duplicate"
    SKIPPED_UNCHANGED = "skipped_unchanged"
    ERROR = "error"


# ----------------------------------------------------------------------
# Документ и текстовый индекс
# ----------------------------------------------------------------------
@dataclass
class Document:
    """
    Метаданные проиндексированного документа.
    Соответствует записи в таблице documents.
    Attributes:
    doc_id: Уникальный идентификатор документа (UUID).
    file_path: Относительный путь к файлу в каталоге РД.
    file_hash: Хеш файла (SHA-256) для контроля дубликатов.
    file_size: Размер файла в байтах.
    page_count: Количество страниц в документе.
    indexed_at: Дата и время индексирования (ISO 8601).
    last_modified: Дата и время последнего изменения файла (ISO 8601).
    """

    doc_id: str
    file_path: str
    file_hash: str
    file_size: int = 0
    page_count: int = 0
    indexed_at: str = ""
    last_modified: str = ""


class DocumentInfo(Document):
    """Backward-compatible name for document metadata passed to modules.

    Historically this duplicated every field of :class:`Document`; it is
    kept as a named subclass so existing imports and annotations remain
    valid without a second field declaration.
    """


@dataclass(frozen=True)
class DocumentMetadata:
    """Метаданные документа для ленивого хеширования.

    Подмножество :class:`Document`, необходимое для проверки
    «изменился ли файл» на этапе хеширования: сравнение
    ``cached_size``/``cached_mtime`` с текущими значениями
    файловой системы.

    Используется ``IDocumentRepository.get_metadata`` и
    ``IDocumentRepository.load_all`` вместо прежних
    tuple[Any, ...]-представлений (``tuple[str, str, int, str]``).
    Типизация через dataclass устраняет риск перепутать порядок
    полей и делает код самодокументируемым.

    Attributes:
        doc_id: Идентификатор документа.
        file_hash: Хеш файла (SHA-256).
        cached_size: Размер файла в байтах на момент последней
            индексации.
        cached_mtime: Дата последнего изменения файла (ISO 8601)
            на момент последней индексации.
    """

    doc_id: str
    file_hash: str
    cached_size: int
    cached_mtime: str


# ----------------------------------------------------------------------
# Поиск
# ----------------------------------------------------------------------
@dataclass
class PageHit:
    """
    Одно совпадение на странице документа.
    Используется внутри сгруппированного :class:`SearchResult`
    для представления страницы, на которой найдено совпадение,
    её сниппета и терминов подсветки.
    Attributes:
    +---------------------+------------------------------------------+
    | Атрибут             | Описание                                 |
    +=====================+==========================================+
    | ``page_number``     | Номер страницы (0-based).                |
    +---------------------+------------------------------------------+
    | ``snippet``         | Фрагмент текста страницы с подсветкой    |
    |                     | совпадений. Совпадения выделены          |
    |                     | нейтральными маркерами, определёнными    |
    |                     | в ``config`` (``SNIPPET_HIGHLIGHT_START``|
    |                     | и ``SNIPPET_HIGHLIGHT_END``).            |
    +---------------------+------------------------------------------+
    | ``terms``           | Кортеж уникальных терминов подсветки,    |
    |                     | извлечённых сервером из ``snippet``      |
    |                     | (модуль                                  |
    |                     | :mod:`~dds_core.application.             |
    |                     | snippet_builder`). Порядок —     |
    |                     | порядок первого появления. Пустой        |
    |                     | кортеж, если сниппет пуст или маркеров   |
    |                     | в нём нет (например, для виртуальной     |
    |                     | страницы пустого запроса).               |
    +---------------------+------------------------------------------+

    Примечание:
        Поле ``terms`` добавлено в Фазе 6 рефакторинга v9 (ADR-006).
        До этого термины извлекались на клиенте из ``snippet``
        через регулярные выражения. Теперь сервер — единственная
        точка контроля формата терминов, а клиент использует
        готовые значения.

    Примечание:
        Тип ``tuple[str, ...]`` (не ``list[Any]``) обеспечивает
        иммутабельность, hashability и корректную
        pickle-сериализацию без модификаций. Значение по
        умолчанию ``()`` сохранено для обратной совместимости
        с существующими конструкторами (например,
        ``FTS5SearchBackend._search_documents_only`` создаёт
        ``PageHit`` для виртуальной страницы пустого запроса
        без указания ``terms``).
    """

    page_number: int
    snippet: str
    terms: tuple[str, ...] = ()
    source: str = "pdf"
    layout: str = ""
    handle: str = ""


@dataclass
class SearchResult:
    """
    Сгруппированный результат полнотекстового поиска по документу.
    Представляет один документ и все страницы этого документа,
    на которых найдены совпадения. Используется в поисковом
    бэкенде, application layer и API.
    Серверная группировка позволяет отображать в таблице результатов
    одну строку на документ с перечислением страниц. Сниппет
    страницы с наименьшим номером используется как
    «представительный» для свёрнутой строки.
    Attributes:
    +---------------------+------------------------------------------+
    | Атрибут             | Описание                                 |
    +=====================+==========================================+
    | ``doc_id``          | Идентификатор документа.                 |
    +---------------------+------------------------------------------+
    | ``file_path``       | Относительный путь к файлу документа.    |
    |                     | Извлекается из таблицы ``documents``.    |
    +---------------------+------------------------------------------+
    | ``pages``           | Список :class:`PageHit` — страниц,       |
    |                     | на которых найдены совпадения.           |
    |                     | Отсортирован по возрастанию              |
    |                     | ``page_number``. Дедуплицирован.         |
    +---------------------+------------------------------------------+
    | ``relevance_score`` | Лучшая (минимальная) оценка BM25 среди   |
    |                     | страниц документа. Чем меньше значение,  |
    |                     | тем выше релевантность.                  |
    +---------------------+------------------------------------------+
    Примечание:
        Для результатов пустого запроса (режим «показать все»)
        ``relevance_score`` устанавливается в ``0.0`` для всех
        документов. Такое значение не используется для сортировки;
        порядок документов определяется сервером по ``file_path``.
    Примечание:
        Список ``pages`` гарантированно отсортирован по
        возрастанию ``page_number`` на уровне поискового бэкенда
        (``FTS5SearchBackend``). Потребители (клиентский
        ``search.js``, обработчики API) обращаются к странице с
        наименьшим номером как ``result.pages[0]`` напрямую.
        Ранее существовавшие property ``best_page`` и
        ``representative_snippet`` были удалены в шаге 4.2
        рефакторинга v5.0 как неиспользуемые.
    """

    doc_id: str
    file_path: str
    pages: list[PageHit] = field(default_factory=list[Any])
    pages_total: int = 0
    relevance_score: float = 0.0
    last_modified: str = ""
    standard_name: str = ""
    doc_title: str = ""
    building_object_code: str = ""


SEARCH_SORT_OPTIONS = ("relevance", "date_desc", "date_asc", "name_asc", "name_desc")


@dataclass
class SearchFilters:
    """
    Фильтры для комбинированного поиска.
    Позволяет ограничить результаты поиска по пути файла,
    по данным модулей и по метаданным документов, полученным
    при парсинге имени файла.
    Attributes:
    file_path_pattern: Шаблон пути файла (SQL LIKE).
        Например, "%корпус%" найдёт все документы,
        содержащие "корпус" в пути.
        None — без фильтрации по пути.
    module_filters: Фильтры по данным модулей.
        Словарь: имя VIEW -> словарь условий.
        Пустой словарь — без фильтрации по модулям.
    object_code: Код объекта из имени файла (например, "7350").
        Фильтр по полю ``object_code`` таблицы documents.
        None — без фильтрации.
    discipline_code: Код дисциплины из имени файла (например, "265").
        Фильтр по полю ``discipline_code`` таблицы documents.
        None — без фильтрации.
    document_type_code: Код типа документа из имени файла
        (например, "DTL").
        Фильтр по полю ``document_type_code`` таблицы documents.
        None — без фильтрации.
    unmatched_only: Флаг, при установке которого отбираются только
        документы с ``unmatched_flag = 1``, т.е. те, которые не
        соответствуют ни одному из активных фильтров или справочнику.
        Используется для контроля полноты таблиц-справочников.
        По умолчанию False.
    file_name_pattern: Подстрока имени файла (SQL LIKE, без учёта
        регистра). При наличии этого фильтра остальные фильтры
        метаданных игнорируются — режим «поиск по имени» имеет
        приоритет над обычными фильтрами.
    """

    file_path_pattern: str | None = None
    module_filters: dict[str, dict[str, object]] = field(default_factory=dict[str, Any])
    object_code: str | None = None
    discipline_code: str | None = None
    document_type_code: str | None = None
    unmatched_only: bool = False
    roles: tuple[str, ...] = ()
    file_name_pattern: str | None = None
    sort_by: str = "relevance"
    latest_revisions_only: bool = False
    doc_id: str | None = None
    page_limit: int = 0
    tags_only: bool = False
    tag_query: str | None = None
    # D-01 keyset pagination: opaque cursor for relevance-sorted
    # document-level search. Empty/None means the first page/offset mode.
    cursor: str | None = None


# ----------------------------------------------------------------------
# Результаты хеширования (для конвейера)
# ----------------------------------------------------------------------
@dataclass
class HashResult:
    """
    Результат операции хеширования файла.
    Используется для передачи данных между этапами конвейера сканирования
    (от хешера к экстрактору). Инкапсулирует исход операции и данные,
    необходимые для дальнейшей обработки или пропуска файла.
    Attributes:
    +-------------------+----------------------------------------------+
    | Атрибут           | Описание                                     |
    +===================+==============================================+
    | outcome           | Исход операции (HashOutcome).                |
    +-------------------+----------------------------------------------+
    | abs_file_path     | Абсолютный путь к файлу на диске.            |
    +-------------------+----------------------------------------------+
    | relative_path     | Относительный путь к файлу (от каталога РД). |
    +-------------------+----------------------------------------------+
    | file_hash         | Хеш файла (SHA-256). Пустая строка, если     |
    |                   | файл пропущен (SKIPPED/ERROR).               |
    +-------------------+----------------------------------------------+
    | file_size         | Размер файла в байтах.                       |
    +-------------------+----------------------------------------------+
    | last_modified     | Дата последнего изменения (ISO 8601).        |
    +-------------------+----------------------------------------------+
    | doc_id            | Идентификатор документа в БД (если найдено   |
    |                   | совпадение по пути для переиндексации).      |
    +-------------------+----------------------------------------------+
    | error_message     | Сообщение об ошибке (если outcome == ERROR). |
    +-------------------+----------------------------------------------+
    """

    outcome: HashOutcome
    abs_file_path: str = ""
    relative_path: str = ""
    file_hash: str = ""
    file_size: int = 0
    last_modified: str = ""
    doc_id: str = ""
    error_message: str = ""
    file_bytes: bytes | None = None


# ----------------------------------------------------------------------
# Сканирование
# ----------------------------------------------------------------------
@dataclass
class ScanProgress:
    """
    Прогресс сканирования.
    Отображает состояние текущего или последнего сканирования.
    Используется для отображения прогресса в веб-интерфейсе.
    Обеспечивает детальную разбивку обработанных файлов для
    прозрачности работы конвейера.
    Attributes:
    +---------------------+--------------------------------------------+
    | Атрибут             | Описание                                   |
    +=====================+============================================+
    | phase               | Фаза сканирования (primary/secondary).     |
    +---------------------+--------------------------------------------+
    | status              | Статус сканирования.                       |
    +---------------------+--------------------------------------------+
    | total_files         | Общее количество файлов для обработки.     |
    +---------------------+--------------------------------------------+
    | processed_files     | Общее количество обработанных файлов       |
    |                     | (сумма всех нижеследующих счетчиков).      |
    +---------------------+--------------------------------------------+
    | indexed_files       | Количество файлов, успешно извлеченных и   |
    |                     | записанных в БД (новые или измененные).    |
    +---------------------+--------------------------------------------+
    | duplicate_files     | Количество файлов, пропущенных как         |
    |                     | дубликаты (хеш совпал с существующим в БД).|
    +---------------------+--------------------------------------------+
    | skipped_files       | Количество файлов, пропущенных без         |
    |                     | хеширования (метаданные совпали с кэшем).  |
    +---------------------+--------------------------------------------+
    | error_files         | Количество файлов, обработанных с ошибкой  |
    |                     | (поврежденные, недоступные и т.д.).        |
    +---------------------+--------------------------------------------+
    | current_file        | Путь к текущему обрабатываемому файлу.     |
    +---------------------+--------------------------------------------+
    | stage               | Текущий этап конвейера:                    |
    |                     | ``directory_scan``, ``hashing``,           |
    |                     | ``extracting``, ``finalizing``, ``done``.  |
    +---------------------+--------------------------------------------+
    | elapsed_seconds     | Время с начала сканирования (секунды).     |
    +---------------------+--------------------------------------------+
    | rate_files_per_second | Средняя скорость обработки (файлов/с).   |
    +---------------------+--------------------------------------------+
    | eta_seconds         | Оценка оставшегося времени (секунды) или   |
    |                     | ``None``, если данных недостаточно.        |
    +---------------------+--------------------------------------------+
    """

    phase: ScanPhase = ScanPhase.PRIMARY
    status: ScanStatus = ScanStatus.IDLE
    total_files: int = 0
    processed_files: int = 0
    current_file: str = ""
    # Детальные счетчики конвейера
    indexed_files: int = 0
    duplicate_files: int = 0
    skipped_files: int = 0
    error_files: int = 0
    # Индикация времени и этапа (обратная совместимость — defaults)
    stage: str = ""
    elapsed_seconds: float = 0.0
    rate_files_per_second: float = 0.0
    eta_seconds: float | None = None

    @property
    def progress_percent(self) -> float:
        """
        Возвращает прогресс в процентах (0.0–100.0).
        Returns:
        Процент обработки. 0.0, если total_files == 0.
        """
        if self.total_files == 0:
            return 0.0
        return (self.processed_files / self.total_files) * 100.0


@dataclass
class IndexStatus:
    """
    Фактическое состояние индексации системы.
    Определяется на основе анализа данных в БД и файловой системы,
    а не на основе таблицы scan_state. Это источник истины для
    отображения состояния системы.
    Attributes:
    +--------------------------+-----------------------------------------+
    | Атрибут                  | Описание                                |
    +==========================+=========================================+
    | state                    | Состояние индексации (IndexState).      |
    +--------------------------+-----------------------------------------+
    | total_files_in_directory | Общее количество файлов в каталоге РД.  |
    +--------------------------+-----------------------------------------+
    | indexed_files            | Количество проиндексированных файлов    |
    |                          | (уникальные записи в БД).               |
    +--------------------------+-----------------------------------------+
    | duplicate_files_on_disk  | Количество файлов на диске, которые     |
    |                          | являются дубликатами уже проиндекси-    |
    |                          | рованных файлов (их контент есть в БД). |
    +--------------------------+-----------------------------------------+
    | new_files                | Количество новых (непроиндексированных) |
    |                          | файлов, которых нет в БД даже как дубл. |
    +--------------------------+-----------------------------------------+
    | modified_files           | Количество изменённых файлов            |
    |                          | (хеш на диске не совпадает с хешем в БД)|
    +--------------------------+-----------------------------------------+
    | unindexed_files          | Количество непроиндексированных файлов  |
    |                          | (new_files + modified_files).           |
    | excluded_files           | Файлы, исключённые по свойствам источника|
    |                          | (пустые/битые/слишком большие).         |
    +--------------------------+-----------------------------------------+
    | search_available         | Доступен ли поиск.                      |
    |                          | True, если есть хотя бы один документ.  |
    +--------------------------+-----------------------------------------+
    | message                  | Человекочитаемое сообщение о состоянии. |
    +--------------------------+-----------------------------------------+
    """

    state: IndexState = IndexState.EMPTY
    total_files_in_directory: int = 0
    indexed_files: int = 0
    duplicate_files_on_disk: int = 0
    new_files: int = 0
    modified_files: int = 0
    unindexed_files: int = 0
    excluded_files: int = 0
    search_available: bool = False
    message: str = ""

    @property
    def progress_percent(self) -> float:
        """
        Возвращает прогресс индексации в процентах (0.0–100.0).
        Returns:
        Процент проиндексированных файлов от общего количества.
        0.0, если total_files_in_directory == 0.
        """
        if self.total_files_in_directory == 0:
            return 0.0
        return (self.indexed_files / self.total_files_in_directory) * 100.0

    @property
    def is_fully_indexed(self) -> bool:
        """
        Возвращает True, если все файлы проиндексированы.
        Returns:
        True, если состояние FULLY_INDEXED.
        """
        return self.state == IndexState.FULLY_INDEXED


# ----------------------------------------------------------------------
# Модули
# ----------------------------------------------------------------------
@dataclass
class ModuleConfig:
    """
    Конфигурация модуля.
    Передаётся модулю при инициализации через IModule.initialize().
    Attributes:
    db_path: Путь к файлу базы данных DDS.
    parameters: Словарь параметров конфигурации модуля.
    Параметры определяются в manifest.json (config_schema).
    event_bus: Объект шины событий (IEventBus), предоставляющий
    модулю возможность публиковать события. Может быть None,
    если модуль не использует события.
    """

    db_path: str
    parameters: dict[str, object] = field(default_factory=dict[str, Any])
    event_bus: IEventBus | None = None

    def get(self, key: str, default: object = None) -> object:
        """
        Возвращает параметр конфигурации.
        Args:
        key: Имя параметра.
        default: Значение по умолчанию, если параметр отсутствует.
        Returns:
        Значение параметра или default.
        """
        return self.parameters.get(key, default)

    def get_str(self, key: str, default: str = "") -> str:
        """
        Возвращает строковый параметр конфигурации.
        Args:
        key: Имя параметра.
        default: Значение по умолчанию.
        Returns:
        Строковое значение параметра.
        """
        value = self.parameters.get(key, default)
        return str(value) if value is not None else default

    def get_bool(self, key: str, default: bool = False) -> bool:
        """
        Возвращает булев параметр конфигурации.
        Args:
        key: Имя параметра.
        default: Значение по умолчанию.
        Returns:
        Булево значение параметра.
        """
        value = self.parameters.get(key, default)
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ("true", "1", "yes")
        return default

    def get_int(self, key: str, default: int = 0) -> int:
        """Возвращает целочисленный параметр конфигурации.

        Args:
            key: Имя параметра.
            default: Значение по умолчанию.

        Returns:
            Целочисленное значение параметра.
        """
        value = self.parameters.get(key, default)
        # bool — подкласс int, проверяем раньше.
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            try:
                return int(value)
            except ValueError:
                return default
        return default


@dataclass
class ModuleDependency:
    """
    Зависимость модуля от другого модуля.
    Attributes:
    module_name: Имя модуля-зависимости.
    api_version: Требуемая версия API модуля-зависимости.
    Например, ">=1.0" или "==1.2".
    Пустая строка — любая версия.
    """

    module_name: str
    api_version: str = ""


@dataclass
class ModuleManifest:
    """
    Манифест модуля.
    Содержит метаданные модуля, загружаемые из manifest.json.
    Attributes:
    module_name: Уникальное имя модуля.
    version: Версия модуля (semver).
    api_version: Версия API модуля.
    entry_point: Точка входа модуля (module.Class).
    scan_phase: Фаза сканирования, в которой участвует модуль.
    description: Описание модуля.
    dds_core_version: Требуемая версия ядра DDS.
    external_libraries: Список внешних библиотек, требуемых модулем.
    other_modules: Список зависимостей от других модулей.
    managed_tables: Список таблиц БД, управляемых модулем.
    data_version: Версия данных модуля (для миграций).
    config_schema: Схема конфигурации модуля (JSON Schema).
    """

    module_name: str
    version: str
    api_version: str
    entry_point: str
    scan_phase: ScanPhase
    description: str = ""
    dds_core_version: str = ">=1.0.0"
    external_libraries: list[str] = field(default_factory=list[Any])
    other_modules: list[ModuleDependency] = field(default_factory=list[Any])
    managed_tables: list[str] = field(default_factory=list[Any])
    data_version: int = 0
    config_schema: dict[str, object] = field(default_factory=dict[str, Any])


@dataclass
class ModuleInfo:
    """
    Информация о модуле.
    Возвращается модулем через IModule.get_module_info().
    Attributes:
    module_name: Уникальное имя модуля.
    version: Версия модуля.
    api_version: Версия API модуля.
    status: Текущий статус модуля.
    scan_phase: Фаза сканирования, в которой участвует модуль.
    description: Описание модуля.
    error_message: Сообщение об ошибке (если статус ERROR).
    """

    module_name: str
    version: str
    api_version: str
    status: ModuleStatus = ModuleStatus.DISCOVERED
    scan_phase: ScanPhase = ScanPhase.SECONDARY
    description: str = ""
    error_message: str = ""


# ----------------------------------------------------------------------
# Предпросмотр документа (рендер и подсветка)
# ----------------------------------------------------------------------
@dataclass(frozen=True)
class WordEntry:
    """Слово страницы с координатами и нормализованной формой.

    Единица индекса :class:`WordIndex`. Используется сервисом
    :class:`~dds_core.application.highlights_service.HighlightsService`
    для поиска совпадений и формирования прямоугольников подсветки.

    Attributes:
        x0: Левая граница bbox в PDF-points (система координат
            страницы до нормализации).
        y0: Верхняя граница bbox.
        x1: Правая граница bbox.
        y1: Нижняя граница bbox.
        original: Оригинальный текст слова (как в PDF).
        normalized: Нормализованная форма слова, полученная
            функцией
            :func:`~dds_core.domain.text_normalization.normalize_text`
            (lower + замена визуально похожих кириллических символов
            латиницей). Используется как ключ поиска.
        block_no: Номер блока, к которому относится слово. PyMuPDF
            группирует слова в блоки и строки; строки нумеруются
            отдельно внутри каждого блока, начиная с 0. Поэтому
            ключ :attr:`WordIndex.by_line` — кортеж
            ``(block_no, line_no)``.
        line_no: Номер строки внутри блока. PyMuPDF нумерует строки
            отдельно в каждом блоке, начиная с 0.
        word_no: Позиция слова внутри строки. Может быть разрывным:
            PyMuPDF пропускает токены, ставшие пустыми после
            ``.strip()``. Проверка непрерывности ``word_no``
            используется в сервисе подсветки для устранения ложных
            фраз на несмежных словах.

    Примечание:
        Dataclass помечен ``frozen=True`` — экземпляры
        иммутабельны. Это позволяет безопасно использовать их
        в общих структурах (например, в списках внутри
        :class:`WordIndex`, хранимых в кэше).
    """

    x0: float
    y0: float
    x1: float
    y1: float
    original: str
    normalized: str
    block_no: int
    line_no: int
    word_no: int


@dataclass
class WordIndex:
    """Индекс слов одной страницы для поиска подсветки.

    Формируется инфраструктурным слоем
    (:meth:`PyMuPDFTextDocument.build_word_index`) и передаётся в
    :class:`~dds_core.application.highlights_service.HighlightsService`.

    Хранит два представления слов страницы:

    - ``by_normalized`` — для поиска одиночных терминов: все
      вхождения одного слова на странице находятся за O(1).
    - ``by_line`` — для поиска фраз: слова сгруппированы по
      строкам внутри блоков, порядок внутри строки —
      по ``word_no``.

    Attributes:
        by_normalized: Словарь ``normalized_word → list[WordEntry]``.
            Все вхождения слова на странице. Список отсортирован
            по ``(line_no, word_no)``.
        by_line: Словарь ``(block_no, line_no) → list[WordEntry]``.
            Используется для поиска фраз внутри одной строки.
            Ключ включает ``block_no``, потому что PyMuPDF
            нумерует строки отдельно в каждом блоке. Список
            отсортирован по ``word_no``.
        page_width: Ширина страницы в PDF-points (``page.rect.width``).
            Используется для нормализации координат подсветки
            в диапазон ``[0..1]``.
        page_height: Высота страницы в PDF-points.
        rotation: Угол поворота страницы в градусах
            (``page.rotation``). Используется для диагностики.

    Примечание:
        Экземпляры хранятся в
        :class:`~dds_core.application.word_index_cache.WordIndexCache`
        **по ссылке**. Мутация словарей запрещена: изменение
        объекта испортит кэш для всех последующих запросов.
        При необходимости модификации — создать копию.
    """

    by_normalized: dict[str, list[WordEntry]]
    by_line: dict[tuple[int, int], list[WordEntry]]
    page_width: float
    page_height: float
    rotation: int


@dataclass(frozen=True)
class PageHighlight:
    """Прямоугольник подсветки в нормализованных координатах.

    Формируется
    :class:`~dds_core.application.highlights_service.HighlightsService`
    и передаётся в API-эндпоинт ``POST /api/documents/{id}/pages/{n}/highlights``.

    Координаты нормализованы делением на ``WordIndex.page_width`` и
    ``WordIndex.page_height``. Это делает подсветку независимой от
    DPI рендера: клиент умножает ``x``, ``y``, ``w``, ``h`` на 100
    и получает проценты для CSS-свойств ``left``, ``top``,
    ``width``, ``height``.

    Attributes:
        x: Левая граница (доля от ширины страницы, ``0..1``).
        y: Верхняя граница (доля от высоты страницы, ``0..1``).
        w: Ширина (доля от ширины страницы, ``0..1``).
        h: Высота (доля от высоты страницы, ``0..1``).
        term: Термин, породивший подсветку. Используется для
            отображения всплывающей подсказки (``title``)
            на элементе подсветки и для диагностики.

    Примечание:
        Dataclass помечен ``frozen=True`` — экземпляры
        иммутабельны. Это упрощает передачу через слои
        (application → presentation) и делает структуру
        безопасной при параллельном чтении.
    """

    x: float
    y: float
    w: float
    h: float
    term: str
