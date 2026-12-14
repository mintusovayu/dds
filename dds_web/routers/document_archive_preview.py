"""Office preview routes for files selected inside an archive."""

from __future__ import annotations

from pathlib import Path

from dds_core.application.documents.office_pdf_preview_service import (
    OfficePdfError,
    OfficePdfQueueFullError,
    OfficePdfTimeoutError,
)
from dds_core.application.documents.office_preview_service import OfficePreviewError
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import APIRouter, Query, Request
from fastapi.responses import FileResponse, Response

from ..context import DocumentDepsDep
from ..schemas.documents import EditablePreviewResponse
from .document_preview import (
    _archive_office_pdf_payload,
    _extract_archive_entry,
    _office_pdf_service,
    _prepare_office_pdf,
    _read_office,
    _render_prepared_office_page,
)

router = APIRouter()


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/preview",
    response_model=EditablePreviewResponse,
)
async def editable_archive_entry_preview(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    return await native_archive_entry_preview(
        doc_id,
        file_id=archive_id,
        path=path,
        deps=deps,
    )


@router.get(
    "/documents/{doc_id}/native/editable/archive/entry",
    response_model=EditablePreviewResponse,
    include_in_schema=False,
)
async def native_archive_entry_preview(
    doc_id: str,
    file_id: int = Query(ge=1),
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> dict:
    """Extract and preview a supported file from a selected archive."""
    extracted = await _extract_archive_entry(doc_id, file_id, path, deps)
    prepared = await _prepare_office_pdf(extracted, deps)
    if prepared is not None:
        return _archive_office_pdf_payload(doc_id, file_id, path, prepared)
    try:
        preview = await _read_office(extracted, deps)
        payload = preview.as_dict()
        payload["warnings"] = [
            str(getattr(warning, "message", warning)) for warning in payload.get("warnings", [])
        ]
        return payload
    except OfficePreviewError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/pages/{page_number}/render",
)
async def editable_archive_entry_page(
    doc_id: str,
    archive_id: int,
    page_number: int,
    path: str = Query(min_length=1, max_length=1024),
    dpi: int = Query(default=150, ge=72, le=300),
    *,
    deps: DocumentDepsDep,
    request: Request,
) -> Response:
    """Render one LibreOffice page of an Office file extracted from an archive."""
    extracted = await _extract_archive_entry(doc_id, archive_id, path, deps)
    service = _office_pdf_service(deps)
    if service is None:
        raise ApiError(status_code=503, detail="LibreOffice недоступен.")
    try:
        prepared = await service.prepare(extracted)
    except OfficePdfQueueFullError as exc:
        raise ApiError(status_code=503, detail=str(exc)) from exc
    except OfficePdfTimeoutError as exc:
        raise ApiError(status_code=504, detail=str(exc)) from exc
    except OfficePdfError as exc:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, str(exc)) from exc
    return await _render_prepared_office_page(
        prepared,
        page_number,
        dpi,
        deps,
        request,
        operation="office.archive.render",
        context=f"{doc_id}:archive:{archive_id}:{page_number}",
    )


@router.get(
    "/documents/{doc_id}/editable/archives/{archive_id}/entries/preview.pdf",
)
async def editable_archive_entry_preview_pdf(
    doc_id: str,
    archive_id: int,
    path: str = Query(min_length=1, max_length=1024),
    *,
    deps: DocumentDepsDep,
) -> FileResponse:
    """Return the cached LibreOffice PDF for an archive entry."""
    extracted = await _extract_archive_entry(doc_id, archive_id, path, deps)
    prepared = await _prepare_office_pdf(extracted, deps)
    if prepared is None:
        raise ApiError(422, ErrorCode.PREVIEW_UNAVAILABLE, "PDF предпросмотр недоступен.")
    return FileResponse(
        prepared.pdf_path,
        media_type="application/pdf",
        filename=f"{Path(path).stem}.pdf",
        headers={"Cache-Control": "private, no-cache"},
    )
