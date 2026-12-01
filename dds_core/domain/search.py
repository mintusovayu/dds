"""Контракт поискового backend."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, runtime_checkable

from .models import SearchFilters, SearchResult


@runtime_checkable
class ISearchBackend(Protocol):
    """
    Абстракция поискового бэкенда.

    Реализуется инфраструктурным слоем (например, ``fts5_search_backend.py``).
    Ядро DDS использует этот интерфейс для полнотекстового поиска,
    не зная о конкретной реализации (SQLite FTS5, Elasticsearch и т.д.).

    Используется ``capability-based`` подход: бэкенд возвращает набор
    поддерживаемых возможностей через ``get_capabilities()``. Ядро DDS
    проверяет возможности по имени, а не по типу реализации.

    Возможности:

    +----------------------------------+----------------------------------+
    | Возможность                      | Описание                         |
    +==================================+==================================+
    | ``"basic_search"``               | Полнотекстовый поиск             |
    |                                  | (обязательна).                   |
    +----------------------------------+----------------------------------+
    | ``"count"``                      | Подсчёт результатов              |
    |                                  | (обязательна).                   |
    +----------------------------------+----------------------------------+
    | ``"snippet"``                    | Фрагменты текста в результатах.  |
    +----------------------------------+----------------------------------+
    | ``"relevance"``                  | Ранжирование по релевантности.   |
    +----------------------------------+----------------------------------+
    | ``"aggregations"``               | Агрегации (будущая версия).      |
    +----------------------------------+----------------------------------+
    | ``"facets"``                     | Фасеты (будущая версия).         |
    +----------------------------------+----------------------------------+

    Реализации:
        ``dds_core/infrastructure/fts5_search_backend.py``
    """

    def get_capabilities(self) -> set[str]:
        """
        Возвращает набор поддерживаемых возможностей.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Формирование множества строк с именами              |
        |   | поддерживаемых возможностей.                        |
        +---+-----------------------------------------------------+
        | 2 | Возврат множества.                                  |
        +---+-----------------------------------------------------+

        Returns:
            Множество строк с именами возможностей.
            Обязательно содержит ``"basic_search"`` и ``"count"``.
        """
        ...

    def search(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[SearchResult]:
        """
        Выполняет полнотекстовый поиск.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Построение поискового запроса с учётом фильтров.    |
        +---+-----------------------------------------------------+
        | 2 | Выполнение запроса к поисковому движку.             |
        +---+-----------------------------------------------------+
        | 3 | Ранжирование результатов по релевантности.          |
        +---+-----------------------------------------------------+
        | 4 | Применение ``limit`` и ``offset``.                  |
        +---+-----------------------------------------------------+
        | 5 | Возврат списка результатов.                         |
        +---+-----------------------------------------------------+

        Args:
            query: Поисковый запрос. Формат зависит от бэкенда
                (для FTS5 — синтаксис ``MATCH``).
            filters: Фильтры для комбинированного поиска.
                ``None`` — без фильтрации.
            limit: Максимальное количество результатов.
            offset: Смещение для постраничного вывода.

        Returns:
            Список результатов поиска, отсортированных
            по релевантности.
        """
        ...

    def search_with_count(
        self,
        query: str,
        filters: SearchFilters | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[SearchResult], int]:
        """Выполняет поиск и возвращает total за один проход.

        Оптимизация: ``search()`` + ``count()`` дважды сканируют
        совпадения. Бэкенд, поддерживающий объединённый запрос,
        реализует этот метод; ``SearchEngine`` использует его,
        если он есть, иначе fallback на ``search`` + ``count``.

        Args:
            query: Поисковый запрос.
            filters: Фильтры поиска.
            limit: Максимум документов.
            offset: Смещение по документам.

        Returns:
            Кортеж ``(результаты, количество уникальных документов)``.
        """
        ...

    def count(
        self,
        query: str,
        filters: SearchFilters | None = None,
    ) -> int:
        """
        Подсчитывает количество результатов поиска.

        Используется для постраничного вывода.

        Операции:

        +---+-----------------------------------------------------+
        | № | Описание                                            |
        +===+=====================================================+
        | 1 | Построение поискового запроса с учётом фильтров.    |
        +---+-----------------------------------------------------+
        | 2 | Выполнение запроса подсчёта.                        |
        +---+-----------------------------------------------------+
        | 3 | Возврат количества результатов.                     |
        +---+-----------------------------------------------------+

        Args:
            query: Поисковый запрос.
            filters: Фильтры для комбинированного поиска.
                ``None`` — без фильтрации.

        Returns:
            Количество результатов.
        """
        ...


@dataclass(frozen=True)
class SearchSuggestion:
    """Document-title/file-name suggestion for search autocomplete."""

    doc_id: str
    text: str
    hint: str
    score: float = 0.0
    kind: str = "document"


@runtime_checkable
class ISearchSuggestionRepository(Protocol):
    """Read-side contract for document suggestions."""

    def suggest_documents(
        self,
        prefix: str,
        *,
        object_code: str | None = None,
        discipline_code: str | None = None,
        document_type_code: str | None = None,
        limit: int = 10,
    ) -> list[SearchSuggestion]:
        """Returns document suggestions matching ``prefix``."""
        ...


@runtime_checkable
class ISuggestionTermRepository(Protocol):
    """Read/rebuild contract for the materialized term dictionary."""

    def suggest_terms(
        self,
        prefix: str,
        limit: int = 8,
        *,
        object_code: str | None = None,
        discipline_code: str | None = None,
        document_type_code: str | None = None,
    ) -> list[SearchSuggestion]:
        """Returns term suggestions matching ``prefix``."""
        ...

    def rebuild_terms(self) -> int:
        """Rebuilds the materialized dictionary and returns term count."""
        ...

    def rebuild_context(self) -> int:
        """Rebuilds filter-scoped title terms and returns row count."""
        ...


@runtime_checkable
@runtime_checkable
class ITagSuggestionRepository(Protocol):
    """Read-only prefix contract for the tag directory."""

    def suggest_tags(self, prefix: str, limit: int = 8) -> list[SearchSuggestion]:
        """Returns tag suggestions matching ``prefix``."""
        ...


class IQueryPopularityRepository(Protocol):
    """Anonymous aggregate of successful search queries."""

    def record_query(self, query: str) -> None:
        """Increments the popularity counter for a successful query."""
        ...

    def suggest_popular(self, prefix: str, limit: int = 8) -> list[SearchSuggestion]:
        """Returns popular queries matching ``prefix``."""
        ...
