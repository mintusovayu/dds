"""
Поисковый движок DDS.

Этот модуль содержит класс ``SearchEngine``, который обеспечивает
полнотекстовый поиск по проиндексированным документам. Модуль
находится в application layer и использует абстракцию
``ISearchBackend`` для выполнения поиска и
``IDocumentRepository`` для read-side доступа к документам
(метаданные, текстовое содержимое страниц).

Capability-based подход:
``SearchEngine`` проверяет возможности бэкенда через
``get_capabilities()`` и использует только поддерживаемые функции.

Серверная группировка результатов:

Поисковый бэкенд возвращает результаты, сгруппированные по
документу: одна строка на документ с массивом страниц с их
сниппетами. ``SearchEngine`` не выполняет дополнительной
группировки — он лишь передаёт результаты через свой интерфейс.
Метод ``search_with_count`` возвращает кортеж
``(список документов, количество уникальных документов)``.

Фильтрация:
Поисковый движок принимает объект ``SearchFilters``, который может
содержать как стандартные фильтры (по пути файла, по данным модулей),
так и фильтры по метаданным имени файла: код объекта, код дисциплины,
код типа документа, а также режим отбора только несоответствующих
документов. Эти фильтры передаются в бэкенд без изменений.

Поддержка пустого запроса:
Если ``query`` пустая строка, поисковый движок не выбрасывает
исключение, а передаёт её в бэкенд. В этом случае бэкенд
возвращает документы, соответствующие только фильтрам (или все
документы, если фильтры отсутствуют).

LRU-кэш текста страниц (скорректированный план, шаг 3.2):

``SearchEngine.get_page_text`` кэширует результаты чтения из
``text_index_fts`` в LRU-кэше ``OrderedDict`` с ключом
``(doc_id, page_number, file_hash)``. Включение ``file_hash``
обеспечивает **автоинвалидацию** при переиндексации файла:
изменение хеша делает старые записи недостижимыми, и они
постепенно вытесняются LRU.

Размер кэша задаётся ``config.PAGE_TEXT_CACHE_SIZE`` (по умолчанию
500 страниц). При переполнении вытесняется наименее недавно
использованная запись.

Сигнатура ``get_page_text`` расширена параметром ``file_hash``:
вызывающий код обязан передать актуальное значение. Это устраняет
необходимость в отдельном кэше ``doc_id → file_hash`` (который
мог бы устареть при переиндексации) и делает инвалидацию
естественной частью ключа.

Явная инвалидация кэша при удалении документа выполняется
методом ``invalidate_page_text_cache(doc_id)``. Вызывается из
``dds_web/api.py::delete_document``.

Потокобезопасность кэша:

Все операции над ``OrderedDict`` защищены ``threading.Lock``.
При гонке (два потока одновременно промахиваются по одному
ключу) возможно двойное чтение из БД — операция идемпотентна,
результат совпадает, поэтому дополнительная синхронизация
не требуется.

Разделение записи и чтения (Фаза 8, ADR-008):

До Фазы 8 методы ``get_document_info`` и ``get_page_text``
содержали SQL-строки в application-слое и использовали
``IDatabase.execute(...)`` напрямую. Фаза 8 делегирует read-side
в ``IDocumentRepository``: SQL сосредоточен в infrastructure,
application-слой зависит только от доменного контракта. Это
завершает работу, начатую Фазой 5 (ADR-005) для write-side:
application-слой больше не содержит SQL-строк ни на запись,
ни на чтение.

Принципы:
    - Модуль зависит от абстракций (``ISearchBackend``,
      ``IDocumentRepository``), а не от конкретных реализаций
      (инверсия зависимостей).
    - Конкретные реализации передаются через конструктор.
    - Модуль не содержит бизнес-логики индексирования.
    - Модуль не выполняет логирование. Логирование — ответственность
      presentation layer.

Классы:
    ``SearchEngine`` — поисковый движок.
"""

from __future__ import annotations

import threading
import time
from collections import OrderedDict

from ..domain import config
from ..domain.dwg_text import IDwgSearchService
from ..domain.models import Document, PageHit, SearchFilters, SearchResult
from ..domain.repositories import IDocumentRepository, IIdentifierRepository
from ..domain.search import ISearchBackend
from .file_name_parser import parse_document_name
from .identifier_extraction import (
    confusable_query_variants,
    is_identifier_query,
    is_letter_tag_query,
)
from .snippet_builder import build_snippet

# ----------------------------------------------------------------------
# Поисковый движок
# ----------------------------------------------------------------------


class SearchEngine:
    """Поисковый движок DDS.

    Обеспечивает полнотекстовый поиск по проиндексированным
    документам. Использует абстракцию ``ISearchBackend`` для
    выполнения поиска и ``IDocumentRepository`` для read-side
    доступа к документам (метаданные, текст страниц).

    Результаты поиска сгруппированы по документу: одна строка
    на документ с массивом страниц с их сниппетами. Группировка
    выполняется на уровне поискового бэкенда.

    Поддерживаемые фильтры:
    - по пути файла (SQL LIKE);
    - по данным модулей (через VIEW);
    - по коду объекта, коду дисциплины, коду типа документа;
    - режим отбора только несоответствующих документов
      (``unmatched_only``).

    Пустой запрос:
    Если ``query`` является пустой строкой, поиск выполняется
    только по фильтрам (или вообще по всем документам, если
    фильтров нет). Это позволяет реализовать режим «показать
    все документы».

    LRU-кэш текста страниц:
    ``get_page_text`` использует LRU-кэш с ключом
    ``(doc_id, page_number, file_hash)``. Размер — из
    ``config.PAGE_TEXT_CACHE_SIZE``. При удалении документа
    кэш инвалидируется через ``invalidate_page_text_cache``.

    Пример использования::

        engine = SearchEngine(search_backend, document_repository)
        results = engine.search("гидрошпонка", limit=20)
        results, total = engine.search_with_count(
            "",
            filters=SearchFilters(object_code="7350"),
        )
        doc_info = engine.get_document_info("doc_001")
        text = engine.get_page_text("doc_001", 0, doc_info.file_hash)

    Attributes:

    +--------------------------+------------------------------------------+
    | Атрибут                  | Описание                                 |
    +==========================+==========================================+
    | ``_backend``             | Поисковый бэкенд.                        |
    +--------------------------+------------------------------------------+
    | ``_document_repository`` | Репозиторий для read-side доступа        |
    |                          | к документам.                            |
    +--------------------------+------------------------------------------+
    | ``_page_text_cache``     | LRU-кэш текста страниц. Ключ —           |
    |                          | ``(doc_id, page_number, file_hash)``,    |
    |                          | значение — текст. Порядок — от старых    |
    |                          | к новым; при переполнении удаляется      |
    |                          | первый элемент.                          |
    +--------------------------+------------------------------------------+
    | ``_page_text_cache_lock``| Блокировка для потокобезопасного         |
    |                          | доступа к кэшу.                          |
    +--------------------------+------------------------------------------+
    | ``_page_text_cache_size``| Максимальный размер кэша                 |
    |                          | (из ``config.PAGE_TEXT_CACHE_SIZE``).    |
    +--------------------------+------------------------------------------+
    """

    def __init__(
        self,
        backend: ISearchBackend,
        document_repository: IDocumentRepository,
        identifier_repository: IIdentifierRepository | None = None,
        dwg_search_service: IDwgSearchService | None = None,
    ) -> None:
        """Инициализирует поисковый движок.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Сохранение ссылки на ``ISearchBackend``.            |
        +---+-----------------------------------------------------+
        | 2 | Сохранение ссылки на ``IDocumentRepository``.       |
        +---+-----------------------------------------------------+
        | 3 | Инициализация пустого LRU-кэша текста страниц.      |
        +---+-----------------------------------------------------+
        | 4 | Создание ``threading.Lock`` для защиты кэша.        |
        +---+-----------------------------------------------------+
        | 5 | Чтение ``config.PAGE_TEXT_CACHE_SIZE`` в поле       |
        |   | ``_page_text_cache_size``.                          |
        +---+-----------------------------------------------------+

        Примечание:
            До Фазы 8 второй параметр имел тип ``IDatabase``
            и использовался для прямых SQL-запросов к таблицам
            ``documents`` и ``text_index_fts``. Замена на
            ``IDocumentRepository`` устраняет SQL-строки из
            application-слоя (ADR-008).

        Args:
            backend: Реализация ``ISearchBackend`` для выполнения
                полнотекстового поиска.
            document_repository: Реализация ``IDocumentRepository``
                для read-side доступа к документам (метаданные,
                текст страниц).
        """
        self._backend = backend
        self._document_repository = document_repository
        self._identifier_repository = identifier_repository
        self._dwg_search_service = dwg_search_service

        # LRU-кэш текста страниц: ключ (doc_id, page, file_hash) → текст.
        # file_hash в ключе обеспечивает автоинвалидацию при
        # переиндексации: старые записи становятся недостижимыми.
        self._page_text_cache: OrderedDict[tuple[str, int, str], str] = OrderedDict()
        self._page_text_cache_lock = threading.Lock()
        self._page_text_cache_size: int = config.PAGE_TEXT_CACHE_SIZE

        # Краткоживущий кэш результатов для повторяющихся запросов.
        self._search_cache: OrderedDict[
            tuple[str, int, int, str], tuple[float, list[SearchResult], int]
        ] = OrderedDict()
        self._search_cache_lock = threading.Lock()
        self._search_cache_size = config.SEARCH_RESULT_CACHE_SIZE
        self._search_cache_ttl = config.SEARCH_RESULT_CACHE_TTL_SECONDS
        self._search_build_locks: dict[tuple[str, int, int, str], threading.Lock] = {}
        self._search_build_locks_guard = threading.Lock()
        self._exact_total_cache: dict[tuple[str, str], int] = {}
        self._exact_total_lock = threading.Lock()

    def search(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = config.SEARCH_DEFAULT_LIMIT,
        offset: int = 0,
    ) -> list[SearchResult]:
        """Выполняет поиск документов.

        Возвращает список сгруппированных результатов: по одному
        :class:`SearchResult` на документ, с массивом страниц
        внутри.

        Args:
            query: Поисковый запрос. Может быть пустой строкой.
            filters: Фильтры для комбинированного поиска.
                Может содержать фильтры по пути файла, данным модулей,
                а также по метаданным имени файла
                (object_code, discipline_code, document_type_code,
                unmatched_only). ``None`` — без фильтрации.
            limit: Максимальное количество документов.
            offset: Смещение по документам.

        Returns:
            Список :class:`SearchResult`, по одному на документ,
            отсортированных по релевантности (или по имени файла
            для пустого запроса). Пустой список, если ничего
            не найдено.
        """
        # Не выбрасываем исключение при пустом запросе.
        query = query.strip() if query else ""
        identifier_results = self._search_identifiers(query, filters, limit, offset)
        if identifier_results is not None:
            return identifier_results[0]
        return self._backend.search(
            query=query,
            filters=filters,
            limit=limit,
            offset=offset,
        )

    def search_with_count(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = config.SEARCH_DEFAULT_LIMIT,
        offset: int = 0,
    ) -> tuple[list[SearchResult], int]:
        """PDF search plus effective DWG text when available.

        DWG hits augment matching PDF documents and become DWG-only rows.
        Pagination/total remain PDF-authoritative; DWG-only total is
        approximate for the current page and is documented for Phase E.
        """
        results, total = self._search_with_count_cached(query, filters, limit, offset)
        return self._merge_dwg(query, filters, limit, offset, results, total)

    def _merge_dwg(
        self,
        query: str,
        filters: SearchFilters | None,
        limit: int,
        offset: int,
        results: list[SearchResult],
        total: int,
    ) -> tuple[list[SearchResult], int]:
        service = self._dwg_search_service
        query = query.strip() if query else ""
        if service is None or not query or not self._filters_empty(filters):
            return results, total
        try:
            combined = getattr(service, "search_with_count", None)
            if callable(combined):
                dwg_results, _dwg_total = combined(query, limit, offset)
            else:
                dwg_results = service.search(query, limit, offset)
        except Exception:
            # Viewer/text index must never break the primary PDF search.
            return results, total
        if not dwg_results:
            return results, total
        # Search cache stores the PDF result objects. Never mutate them in
        # place: build copies so DWG pages are not appended twice.
        merged = [
            SearchResult(
                doc_id=result.doc_id,
                file_path=result.file_path,
                pages=list(result.pages),
                pages_total=result.pages_total,
                relevance_score=result.relevance_score,
                last_modified=result.last_modified,
                standard_name=result.standard_name,
                doc_title=result.doc_title,
                building_object_code=result.building_object_code,
            )
            for result in results
        ]
        by_id = {result.doc_id: result for result in merged}
        dwg_only = 0
        exact_total: int | None = None
        pdf_ids_method = getattr(self._backend, "document_ids_for_query", None)
        dwg_ids_method = getattr(service, "document_ids", None)
        if callable(pdf_ids_method) and callable(dwg_ids_method):
            total_key = (query, repr(filters))
            with self._exact_total_lock:
                exact_total = self._exact_total_cache.get(total_key)
            if exact_total is None:
                try:
                    exact_total = len(
                        set(pdf_ids_method(query, filters)) | set(dwg_ids_method(query))
                    )
                    with self._exact_total_lock:
                        self._exact_total_cache[total_key] = exact_total
                        while len(self._exact_total_cache) > 256:
                            self._exact_total_cache.pop(next(iter(self._exact_total_cache)))
                except Exception:
                    exact_total = None
        for result in dwg_results:
            current = by_id.get(result.doc_id)
            if current is None:
                merged.append(result)
                by_id[result.doc_id] = result
                dwg_only += 1
                continue
            current.pages.extend(result.pages)
            current.pages_total += result.pages_total
            current.relevance_score = min(current.relevance_score, result.relevance_score)
        return merged[:limit], exact_total if exact_total is not None else total + dwg_only

    def _search_with_count_cached(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = config.SEARCH_DEFAULT_LIMIT,
        offset: int = 0,
    ) -> tuple[list[SearchResult], int]:
        """Search with short-lived cache and single-flight."""
        query = query.strip() if query else ""
        if not query:
            return self._search_with_count_uncached(query, filters, limit, offset)
        key = self._search_cache_key(query, filters, limit, offset)
        now = time.monotonic()
        with self._search_cache_lock:
            cached = self._search_cache.get(key)
            if cached is not None and now - cached[0] <= self._search_cache_ttl:
                self._search_cache.move_to_end(key)
                return cached[1], cached[2]
        with self._search_build_locks_guard:
            lock = self._search_build_locks.setdefault(key, threading.Lock())
        try:
            with lock:
                now = time.monotonic()
                with self._search_cache_lock:
                    cached = self._search_cache.get(key)
                    if cached is not None and now - cached[0] <= self._search_cache_ttl:
                        return cached[1], cached[2]
                result = self._search_with_count_uncached(query, filters, limit, offset)
                with self._search_cache_lock:
                    self._search_cache[key] = (time.monotonic(), result[0], result[1])
                    self._search_cache.move_to_end(key)
                    while len(self._search_cache) > self._search_cache_size:
                        self._search_cache.popitem(last=False)
                return result
        finally:
            with self._search_build_locks_guard:
                if self._search_build_locks.get(key) is lock:
                    self._search_build_locks.pop(key, None)

    @staticmethod
    def _search_cache_key(
        query: str,
        filters: SearchFilters | None,
        limit: int,
        offset: int,
    ) -> tuple[str, int, int, str]:
        filter_key = repr(
            (
                filters.file_path_pattern if filters else None,
                filters.module_filters if filters else {},
                filters.object_code if filters else None,
                filters.discipline_code if filters else None,
                filters.document_type_code if filters else None,
                filters.unmatched_only if filters else False,
                filters.roles if filters else (),
                filters.file_name_pattern if filters else None,
                filters.sort_by if filters else "relevance",
                filters.latest_revisions_only if filters else False,
                filters.tags_only if filters else False,
                filters.tag_query if filters else "",
                filters.doc_id if filters else None,
                filters.page_limit if filters else 0,
                filters.cursor if filters else None,
            )
        )
        return query, limit, offset, filter_key

    def _search_with_count_uncached(
        self,
        query: str,
        filters: SearchFilters | None,
        limit: int,
        offset: int,
    ) -> tuple[list[SearchResult], int]:
        """Выполняет поиск документов с подсчётом общего количества.

        Возвращает сгруппированные результаты: по одному
        :class:`SearchResult` на документ, с массивом страниц
        внутри. Используется для постраничного вывода по документам.

        Семантика ``total``:

        - ``total`` — количество **уникальных документов**,
          соответствующих запросу и фильтрам, а не количество
          страниц или совпадений.
        - Пагинация (``limit``/``offset``) также работает по
          документам: ``offset`` отсчитывается в документах.

        Args:
            query: Поисковый запрос. Может быть пустой строкой.
            filters: Фильтры для комбинированного поиска
                (включая фильтры по метаданным).
            limit: Максимальное количество документов.
            offset: Смещение по документам.

        Returns:
            Кортеж ``(результаты, общее количество документов)``.

        """
        query = query.strip() if query else ""

        identifier_results = self._search_identifiers(query, filters, limit, offset)
        if identifier_results is not None:
            return identifier_results

        # Объединённый проход: search + total без повторного
        # сканирования FTS (иначе частые термы дают ~2× задержку).
        combined = getattr(self._backend, "search_with_count", None)
        if combined is not None:
            return combined(
                query=query,
                filters=filters,
                limit=limit,
                offset=offset,
            )

        results = self._backend.search(
            query=query,
            filters=filters,
            limit=limit,
            offset=offset,
        )
        if "count" in self._backend.get_capabilities():
            total = self._backend.count(query=query, filters=filters)
        else:
            total = len(results) + offset

        return results, total

    def invalidate_search_cache(self) -> None:
        """Сбрасывает краткоживущий кэш результатов после изменения БД."""
        with self._search_cache_lock:
            self._search_cache.clear()
        with self._exact_total_lock:
            self._exact_total_cache.clear()

    @staticmethod
    def _filters_empty(filters: SearchFilters | None) -> bool:
        if filters is None:
            return True
        return not (
            filters.file_path_pattern
            or filters.module_filters
            or filters.object_code
            or filters.discipline_code
            or filters.document_type_code
            or filters.unmatched_only
            or filters.roles
            or filters.file_name_pattern
            or filters.latest_revisions_only
            or filters.tags_only
            or filters.tag_query
            or filters.doc_id
            or filters.page_limit
            or filters.cursor
            or filters.sort_by != "relevance"
        )

    def _search_identifiers(
        self,
        query: str,
        filters: SearchFilters | None,
        limit: int,
        offset: int,
    ) -> tuple[list[SearchResult], int] | None:
        """Ищет тег-подобный запрос по skeleton-индексу идентификаторов.

        Возвращает ``None``, если запрос не идентификатор, индекс
        не подключён, заданы фильтры или совпадений нет — тогда
        используется обычный FTS.
        """
        repository = self._identifier_repository
        if (
            repository is None
            or not query
            or not (is_identifier_query(query) or is_letter_tag_query(query))
            or not self._filters_empty(filters)
        ):
            return None
        if is_letter_tag_query(query):
            # Pure-letter теги не индексируются, чтобы не тянуть
            # заголовки; используем OR-варианты обычного FTS.
            variants = confusable_query_variants(query)
            expression = " OR ".join(
                f'"{value.replace(chr(34), chr(34) * 2)}"' for value in variants
            )
            return self._backend.search_with_count(
                query=expression,
                filters=filters,
                limit=limit,
                offset=offset,
            )
        hits = repository.search(query, limit=max(100, limit + offset))
        if not hits:
            return None

        docs_order: list[tuple[str, Document]] = []
        pages_by_doc: dict[str, set[int]] = {}
        for hit in hits:
            if hit.doc_id not in pages_by_doc:
                document = self._document_repository.get_by_id(hit.doc_id)
                if document is None:
                    continue
                docs_order.append((hit.doc_id, document))
                pages_by_doc[hit.doc_id] = set()
            pages_by_doc[hit.doc_id].add(hit.page_number)

        total = len(docs_order)
        selected = docs_order[offset : offset + limit]
        results: list[SearchResult] = []
        for doc_id, document in selected:
            pages: list[PageHit] = []
            for page_number in sorted(pages_by_doc[doc_id]):
                original = self.get_page_text(doc_id, page_number, document.file_hash)
                snippet, terms = build_snippet(original, query)
                pages.append(
                    PageHit(
                        page_number=page_number,
                        snippet=snippet,
                        terms=terms,
                    )
                )
            results.append(
                SearchResult(
                    doc_id=doc_id,
                    file_path=document.file_path,
                    pages=pages,
                    relevance_score=0.0,
                    last_modified=document.last_modified,
                    standard_name=parse_document_name(document.file_path).standard_name,
                )
            )
        return results, total

    def get_document_info(self, doc_id: str) -> Document | None:
        """Возвращает метаданные документа.

        Делегирует чтение в
        ``self._document_repository.get_by_id(doc_id)``.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Делегирование в                                     |
        |   | ``self._document_repository.get_by_id(doc_id)``.    |
        +---+-----------------------------------------------------+
        | 2 | Возврат результата (``Document`` или ``None``).     |
        +---+-----------------------------------------------------+

        Args:
            doc_id: Идентификатор документа.

        Returns:
            ``Document`` с метаданными документа, или ``None``,
            если документ не найден.
        """
        return self._document_repository.get_by_id(doc_id)

    def get_page_text(
        self,
        doc_id: str,
        page_number: int,
        file_hash: str,
    ) -> str:
        """Возвращает текст страницы документа с использованием LRU-кэша.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Формирование ключа кэша из ``(doc_id, page_number,   |
        |   | file_hash)``.                                       |
        +---+-----------------------------------------------------+
        | 2 | Проверка кэша под блокировкой. При попадании —      |
        |   | перемещение записи в конец ``OrderedDict``          |
        |   | (становится свежей) и возврат значения.             |
        +---+-----------------------------------------------------+
        | 3 | При промахе — чтение через                           |
        |   | ``self._document_repository.get_page_text(doc_id,    |
        |   | page_number)``.                                     |
        +---+-----------------------------------------------------+
        | 4 | Запись результата в кэш под блокировкой;            |
        |   | вытеснение наименее свежих записей при превышении   |
        |   | ``_page_text_cache_size``.                          |
        +---+-----------------------------------------------------+
        | 5 | Возврат текста.                                     |
        +---+-----------------------------------------------------+

        Примечание:
            Чтение из репозитория выполняется **вне** блокировки,
            чтобы не блокировать другие потоки на время SQL-запроса.
            При гонке (два потока одновременно промахиваются по
            одному ключу) возможно двойное чтение из БД — операция
            идемпотентна, результат совпадает, дополнительная
            синхронизация не требуется.

        Args:
            doc_id: Идентификатор документа.
            page_number: Номер страницы (0-based).
            file_hash: Хеш файла документа. Часть ключа кэша для
                автоинвалидации при переиндексации. Вызывающий код
                обязан передать актуальное значение (обычно берётся
                из ``doc.file_hash``, полученного через
                ``get_document_info``).

        Returns:
            Текст страницы. Пустая строка, если страница не найдена
            или в FTS-индексе отсутствует запись для неё.
        """
        key = (doc_id, page_number, file_hash)

        # 1. Проверка кэша.
        with self._page_text_cache_lock:
            if key in self._page_text_cache:
                self._page_text_cache.move_to_end(key)
                return self._page_text_cache[key]

        # 2. Чтение через репозиторий (вне блокировки, чтобы не
        # блокировать другие потоки на время SQL-запроса).
        text = self._document_repository.get_page_text(doc_id, page_number)

        # 3. Запись в кэш под блокировкой + вытеснение.
        with self._page_text_cache_lock:
            self._page_text_cache[key] = text
            self._page_text_cache.move_to_end(key)
            while len(self._page_text_cache) > self._page_text_cache_size:
                self._page_text_cache.popitem(last=False)

        return text

    def invalidate_page_text_cache(self, doc_id: str) -> None:
        """Удаляет из кэша все записи для указанного документа.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Захват ``_page_text_cache_lock``.                   |
        +---+-----------------------------------------------------+
        | 2 | Формирование списка ключей с ``key[0] == doc_id``.  |
        +---+-----------------------------------------------------+
        | 3 | Удаление каждой такой записи из ``OrderedDict``.    |
        +---+-----------------------------------------------------+
        | 4 | Освобождение блокировки.                            |
        +---+-----------------------------------------------------+

        Примечание:
            При переиндексации инвалидация не требуется: изменение
            ``file_hash`` делает старые записи недостижимыми
            (новые обращения используют новый ключ). Метод
            предназначен для случаев полного удаления документа —
            вызывается из ``dds_web/api.py::delete_document`` после
            ``ScanOrchestrator.remove_document``.

        Args:
            doc_id: Идентификатор документа, записи которого нужно
                удалить из кэша.
        """
        with self._page_text_cache_lock:
            keys_to_remove = [k for k in self._page_text_cache if k[0] == doc_id]
            for k in keys_to_remove:
                del self._page_text_cache[k]

    def get_backend_capabilities(self) -> set[str]:
        """Возвращает возможности поискового бэкенда.

        Используется веб-интерфейсом для определения
        доступных функций поиска.

        Returns:
            Множество строк с именами возможностей.
        """
        return self._backend.get_capabilities()
