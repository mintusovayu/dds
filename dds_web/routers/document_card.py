"""Document metadata and card endpoints."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter

from ..api_errors import ApiError
from ..context import DocumentDepsDep
from ..schemas.documents import DocumentCardResponse, DocumentResponse

router = APIRouter()


@router.get("/documents/{doc_id}", response_model=DocumentResponse)
async def get_document(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> DocumentResponse:
    """Возвращает метаданные документа."""
    loop = asyncio.get_running_loop()
    doc = await loop.run_in_executor(
        deps.api_executor,
        deps.search_engine.get_document_info,
        doc_id,
    )
    if doc is None:
        raise ApiError(
            status_code=404,
            detail=f"Документ не найден: {doc_id}",
        )
    return DocumentResponse(
        doc_id=doc.doc_id,
        file_path=doc.file_path,
        file_hash=doc.file_hash,
        file_size=doc.file_size,
        page_count=doc.page_count,
        indexed_at=doc.indexed_at,
        last_modified=doc.last_modified,
    )


@router.get("/documents/{doc_id}/card", response_model=DocumentCardResponse)
async def get_document_card(
    doc_id: str,
    *,
    deps: DocumentDepsDep,
) -> DocumentCardResponse:
    """Возвращает карточку состояния документа и его связи."""
    service = deps.document_relation_service
    if service is None:
        raise ApiError(status_code=503, detail="Связи документов недоступны.")
    loop = asyncio.get_running_loop()
    card_executor = deps.preview_executor or deps.api_executor
    card = await loop.run_in_executor(card_executor, service.get_card, doc_id)
    if card is None:
        raise ApiError(status_code=404, detail=f"Документ не найден: {doc_id}")
    return DocumentCardResponse.model_validate(card)
