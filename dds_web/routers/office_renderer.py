"""Readiness for optional LibreOffice-backed Office preview."""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..schemas.system import OfficeRendererStatusResponse

router = APIRouter()


@router.get("/system/office-renderer", response_model=OfficeRendererStatusResponse)
async def office_renderer_status(request: Request) -> OfficeRendererStatusResponse:
    """Report whether LibreOffice-backed Office preview is available."""
    context = getattr(request.app.state, "api_context", None)
    service = getattr(context, "office_pdf_service", None)
    if service is None:
        return OfficeRendererStatusResponse(
            available=False,
            provider="native",
            formats=[".docx", ".doc", ".xlsx", ".xls"],
        )
    status = await service.status()
    status["available"] = True
    return OfficeRendererStatusResponse.model_validate(status)
