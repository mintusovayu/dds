"""Tag card API."""

from __future__ import annotations

import asyncio

from dds_core.domain.tags import TagCard
from fastapi import APIRouter, Query

from ..api_errors import ApiError
from ..context import SearchDepsDep
from ..schemas.tags import (
    TagCardResponse,
    TagEvidenceResponse,
    TagRelationResponse,
    TagSearchItemResponse,
    TagSearchResponse,
)

router = APIRouter()


@router.get("/tags/search", response_model=TagSearchResponse)
async def search_tags(
    q: str,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    *,
    deps: SearchDepsDep,
) -> TagSearchResponse:
    """Returns canonical tags for the tags-only results table."""
    service = deps.tag_lookup_service
    if service is None:
        raise ApiError(status_code=503, detail="Сервис тегов не инициализирован.")
    loop = asyncio.get_running_loop()
    items, total = await loop.run_in_executor(
        deps.api_executor, lambda: service.search_tags(q, limit=limit, offset=offset)
    )
    return TagSearchResponse(
        query=q,
        total=int(total),
        items=[
            TagSearchItemResponse(
                tag=item.tag,
                kind=item.kind,
                wbs=item.wbs,
                type_code=item.type_code,
                service=item.service,
                instrument_type=item.instrument_type,
                equipment=item.equipment,
                panel=item.panel,
                location_drawing=item.location_drawing,
                source_title=item.source_title,
                confidence=item.confidence,
            )
            for item in items
        ],
    )


@router.get("/tags/{tag}", response_model=TagCardResponse)
async def get_tag(tag: str, *, deps: SearchDepsDep) -> TagCardResponse:
    """Returns the evidence-backed card for a tag."""
    service = deps.tag_lookup_service
    if service is None:
        raise ApiError(status_code=503, detail="Сервис тегов не инициализирован.")
    loop = asyncio.get_running_loop()

    def _lookup() -> TagCard | None:
        return service.get(tag)

    card = await loop.run_in_executor(deps.api_executor, _lookup)
    if card is None:
        raise ApiError(status_code=404, detail=f"Тег не найден: {tag}")
    return TagCardResponse(
        tag=card.tag,
        alias_of=card.alias_of,
        kind=card.kind,
        wbs=card.wbs,
        type_code=card.type_code,
        service=card.service,
        instrument_type=card.instrument_type,
        equipment=card.equipment,
        panel=card.panel,
        pid=card.pid,
        location_drawing=card.location_drawing,
        datasheet=card.datasheet,
        io_type=card.io_type,
        line=card.line,
        manufacturer=card.manufacturer,
        model=card.model,
        building=card.building,
        cable_from=card.cable_from,
        cable_to=card.cable_to,
        cable_brand=card.cable_brand,
        cable_size=card.cable_size,
        cable_length=card.cable_length,
        source_doc_id=card.source_doc_id,
        source_page=card.source_page,
        source_title=card.source_title,
        source_path=card.source_path,
        confidence=card.confidence,
        evidence=[
            TagEvidenceResponse(
                kind=item.kind,
                field=item.field,
                value=item.value,
                doc_id=item.doc_id,
                page=item.page,
                doc_title=item.doc_title,
                file_path=item.file_path,
                snippet=item.snippet,
                confidence=item.confidence,
            )
            for item in card.evidence
        ],
        relations=[
            TagRelationResponse(
                relation_type=item.relation_type,
                target_tag=item.target_tag,
                doc_id=item.doc_id,
                page=item.page,
                confidence=item.confidence,
            )
            for item in card.relations
        ],
    )
