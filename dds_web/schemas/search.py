"""Схемы поиска."""

from __future__ import annotations

from pydantic import BaseModel, Field, RootModel


class PageHitResponse(BaseModel):
    page_number: int = Field(description="Номер страницы (0-based)")
    snippet: str = Field(description="Фрагмент текста с маркерами подсветки")
    terms: list[str] = Field(
        default_factory=list,
        description="Уникальные термины подсветки на этой странице",
    )
    source: str = Field(default="pdf", description="Источник: pdf или dwg")
    layout: str = Field(default="", description="DWG layout для source=dwg")
    handle: str = Field(default="", description="DWG handle для source=dwg")


class SearchResultItem(BaseModel):
    doc_id: str = Field(description="Идентификатор документа")
    file_path: str = Field(description="Относительный путь к файлу")
    relevance_score: float = Field(description="Лучшая оценка BM25 (меньше — релевантнее)")
    last_modified: str = Field(default="", description="Дата последнего изменения файла")
    standard_name: str = Field(default="", description="Стандартная часть имени файла")
    doc_title: str = Field(default="", description="Наименование документа из RB_DocCard")
    building_object_code: str = Field(
        default="", description="ObjectCode (строительный объект) из RB_DocCard"
    )
    pages: list[PageHitResponse] = Field(description="Страницы документа с совпадениями")
    pages_total: int = Field(default=0, description="Всего страниц с совпадениями")
    has_tqr: bool = Field(default=False, description="На документ влияют TQR-запросы")
    has_as: bool = Field(default=False, description="В семействе есть авторский надзор (AS)")
    is_fd: bool = Field(
        default=False, description="Документ является листом полевого проектирования"
    )
    has_native: bool = Field(default=False, description="Есть редактируемая копия документа")
    native_file_name: str | None = Field(default=None, description="Имя редактируемой копии")
    native_extension: str | None = Field(default=None, description="Расширение редактируемой копии")


class SearchResponse(BaseModel):
    query: str = Field(description="Поисковый запрос")
    total: int = Field(description="Общее количество документов")
    sort: str = Field(default="relevance", description="Применённая сортировка")
    latest_only: bool = Field(default=False, description="Только последние ревизии")
    results: list[SearchResultItem] = Field(description="Сгруппированные результаты поиска")
    next_cursor: str | None = Field(
        default=None,
        description="Keyset-cursor для следующей страницы (relevance)",
    )


class SearchSuggestionItem(BaseModel):
    id: str = Field(description="Стабильный идентификатор подсказки")
    kind: str = Field(description="Тип подсказки")
    text: str = Field(description="Текст для подстановки в запрос")
    label: str = Field(description="Отображаемая подпись")
    hint: str = Field(default="", description="Короткая подсказка")
    score: float = Field(default=0.0, description="Оценка ранжирования")


class SearchSuggestionsResponse(BaseModel):
    query: str = Field(description="Исходный префикс")
    items: list[SearchSuggestionItem] = Field(
        default_factory=list, description="Подсказки документов"
    )


class SearchSuggestStatsResponse(RootModel[dict[str, int]]):
    """Per-worker suggestion counters."""
