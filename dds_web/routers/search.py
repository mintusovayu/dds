"""Поиск по документам."""

from __future__ import annotations

import asyncio
from typing import Any

from dds_core.application.timeout_guard import run_with_timeout
from dds_core.domain.models import SEARCH_SORT_OPTIONS, SearchFilters
from dds_core.domain.search_cursor import encode_cursor
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query

from ..context import SearchDepsDep, require_event_bus
from ..schemas.search import (
    PageHitResponse,
    SearchResponse,
    SearchResultItem,
    SearchSuggestionItem,
    SearchSuggestionsResponse,
    SearchSuggestStatsResponse,
)

router = APIRouter()

# Search responses carry snippets, not full documents. Cap the number of
# page hits per selected document even when a legacy caller sends
# page_limit=0 ("all pages"). Full page text has a separate endpoint.
MAX_PAGE_HITS_PER_DOCUMENT = 100


@router.get("/search/suggest/stats", response_model=SearchSuggestStatsResponse)
async def search_suggest_stats(*, deps: SearchDepsDep) -> SearchSuggestStatsResponse:
    service = deps.search_suggestion_service
    if service is None:
        raise HTTPException(status_code=503, detail="Сервис подсказок не инициализирован.")
    return SearchSuggestStatsResponse.model_validate(service.stats())


@router.get("/search/suggest", response_model=SearchSuggestionsResponse)
async def search_suggest(
    q: str = Query(default="", max_length=100, description="Префикс запроса"),
    object_code: str | None = Query(default=None),
    discipline_code: str | None = Query(default=None),
    document_type_code: str | None = Query(default=None),
    limit: int = Query(default=8, ge=1, le=20),
    profile: str = Query(default="balanced", pattern="^(balanced|terms|popular)$"),
    *,
    deps: SearchDepsDep,
) -> SearchSuggestionsResponse:
    service = deps.search_suggestion_service
    if service is None:
        raise HTTPException(status_code=503, detail="Сервис подсказок не инициализирован.")
    loop = asyncio.get_running_loop()
    event_bus = require_event_bus(deps)

    def _suggest() -> list[Any]:
        return service.suggest(
            q,
            object_code=object_code,
            discipline_code=discipline_code,
            document_type_code=document_type_code,
            limit=limit,
            profile=profile,
        )

    try:
        items = await run_with_timeout(
            loop.run_in_executor(deps.api_executor, _suggest),
            operation="search.suggest",
            event_bus=event_bus,
            context=q or "(пустой префикс)",
            recovery_action="Подсказки прерваны по таймауту.",
        )
    except TimeoutError:
        raise HTTPException(status_code=504, detail="Подсказки не получены.") from None
    return SearchSuggestionsResponse(
        query=q,
        items=[
            SearchSuggestionItem(
                id="doc:" + item.doc_id,
                kind=item.kind,
                text=item.text,
                label=item.text,
                hint=item.hint,
                score=item.score,
            )
            for item in items
        ],
    )


@router.get("/search", response_model=SearchResponse)
async def search(
    q: str | None = Query(default=None, description="Поисковый запрос (может быть пустым)"),
    file_path: str | None = Query(default=None, description="Фильтр по пути файла (SQL LIKE)"),
    file_name: str | None = Query(
        default=None, description="Фильтр по имени файла (подстрока, без учёта регистра)"
    ),
    doc_id: str | None = Query(
        default=None, description="Фильтр по идентификатору документа (для lazy pages)."
    ),
    page_limit: int = Query(
        default=0,
        ge=0,
        le=1000,
        description=(f"Максимум страниц на документ; 0 — до {MAX_PAGE_HITS_PER_DOCUMENT} страниц."),
    ),
    object_code: str | None = Query(default=None, description="Фильтр по коду объекта"),
    discipline_code: str | None = Query(default=None, description="Фильтр по коду дисциплины"),
    document_type_code: str | None = Query(
        default=None, description="Фильтр по коду типа документа"
    ),
    unmatched_only: bool = Query(default=False, description="Только несоответствующие документы"),
    only_fd: bool = Query(default=False, description="Только листы FD"),
    only_as: bool = Query(default=False, description="Только листы AS"),
    only_tqr: bool = Query(default=False, description="Только листы TQR"),
    tags_only: bool = Query(default=False, description="Искать только по тегам"),
    sort: str = Query(
        default="relevance",
        pattern="^(" + "|".join(SEARCH_SORT_OPTIONS) + ")$",
        description="Сортировка: relevance, date_desc, date_asc, name_asc, name_desc",
    ),
    latest_only: bool = Query(
        default=False,
        description="Только последние официальные ревизии (AS/FD/TQR сохраняются)",
    ),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    cursor: str | None = Query(
        default=None,
        max_length=512,
        description="Opaque keyset cursor для relevance-пагинации",
    ),
    *,
    deps: SearchDepsDep,
    background_tasks: BackgroundTasks,
) -> SearchResponse:
    event_bus = require_event_bus(deps)
    query = q.strip() if q and q.strip() else ""
    effective_offset = 0 if cursor else offset
    effective_page_limit = min(
        page_limit or MAX_PAGE_HITS_PER_DOCUMENT,
        MAX_PAGE_HITS_PER_DOCUMENT,
    )
    filters = SearchFilters(
        file_path_pattern=file_path,
        file_name_pattern=file_name.strip() if file_name and file_name.strip() else None,
        object_code=object_code,
        discipline_code=discipline_code,
        document_type_code=document_type_code,
        unmatched_only=unmatched_only,
        roles=tuple(
            role
            for role, selected in (
                ("fd", only_fd),
                ("as", only_as),
                ("tqr", only_tqr),
            )
            if selected
        ),
        sort_by=sort,
        latest_revisions_only=latest_only,
        doc_id=doc_id,
        page_limit=effective_page_limit,
        tags_only=tags_only,
        tag_query=query if tags_only else None,
        cursor=cursor,
    )
    loop = asyncio.get_running_loop()

    def _search_bundle() -> tuple[Any, int, dict[str, tuple[bool, bool, bool]], dict[str, tuple]]:
        results, total = deps.search_engine.search_with_count(
            query=query,
            filters=filters,
            limit=limit,
            offset=effective_offset,
        )
        doc_ids = [item.doc_id for item in results]
        cache = deps.enrichment_cache
        flags: dict[str, tuple[bool, bool, bool]] = {}
        native_files: dict[str, tuple] = {}
        if cache is not None:
            for doc_id in doc_ids:
                cached_flags = cache.get_flags(doc_id)
                if cached_flags is not None:
                    flags[doc_id] = cached_flags
                cached_native = cache.get_native(doc_id)
                if cached_native is not None:
                    native_files[doc_id] = cached_native
        missing_flags = [doc_id for doc_id in doc_ids if doc_id not in flags]
        if deps.document_relation_service is not None and missing_flags:
            fetched_flags = deps.document_relation_service.get_search_flags(missing_flags)
            flags.update(fetched_flags)
            if cache is not None:
                for doc_id, value in fetched_flags.items():
                    cache.put_flags(doc_id, value)
        missing_native = [doc_id for doc_id in doc_ids if doc_id not in native_files]
        native_repository = deps.native_file_repository
        if native_repository is not None and missing_native:
            fetched_native = native_repository.for_docs(missing_native)
            native_files.update(fetched_native)
            if cache is not None:
                for doc_id, native_value in fetched_native.items():
                    cache.put_native(doc_id, native_value)
        return results, total, flags, native_files

    try:
        results, total, flags, native_files = await run_with_timeout(
            loop.run_in_executor(deps.api_executor, _search_bundle),
            operation="search.query",
            event_bus=event_bus,
            context=query or "(пустой запрос)",
            recovery_action="Поиск прерван по таймауту.",
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Поиск не завершился. Попробуйте позже.",
        ) from None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    suggestion_service = deps.search_suggestion_service
    if suggestion_service is not None and query and total > 0:
        # Popularity is analytics, not part of the search result. Run it after
        # the response so a busy scan write-lock cannot turn search into a 504.
        background_tasks.add_task(suggestion_service.record_query, query)
    return SearchResponse(
        query=query,
        total=total,
        sort=sort,
        latest_only=latest_only,
        results=[
            SearchResultItem(
                doc_id=item.doc_id,
                file_path=item.file_path,
                relevance_score=item.relevance_score,
                last_modified=item.last_modified,
                standard_name=item.standard_name,
                doc_title=item.doc_title,
                building_object_code=item.building_object_code,
                pages=[
                    PageHitResponse(
                        page_number=page.page_number,
                        snippet=page.snippet,
                        terms=list(page.terms),
                        source=page.source,
                        layout=page.layout,
                        handle=page.handle,
                    )
                    for page in item.pages
                ],
                pages_total=item.pages_total,
                has_tqr=flags.get(item.doc_id, (False, False, False))[0],
                has_as=flags.get(item.doc_id, (False, False, False))[1],
                is_fd=flags.get(item.doc_id, (False, False, False))[2],
                has_native=item.doc_id in native_files,
                native_file_name=(
                    str(native_files[item.doc_id][1]).replace("\\", "/").rsplit("/", 1)[-1]
                    if item.doc_id in native_files
                    else None
                ),
                native_extension=(
                    str(native_files[item.doc_id][2]) if item.doc_id in native_files else None
                ),
            )
            for item in results
        ],
        next_cursor=(
            encode_cursor(results[-1].relevance_score, results[-1].doc_id)
            if (
                query
                and sort == "relevance"
                and len(results) == limit
                and (bool(cursor) or effective_offset + len(results) < total)
            )
            else None
        ),
    )
