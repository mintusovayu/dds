"""Readiness for optional LibreOffice-backed Office preview."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter()


@router.get("/system/office-renderer")
async def office_renderer_status(request: Request) -> dict[str, object]:
    """Report whether LibreOffice-backed Office preview is available."""
    context = getattr(request.app.state, "api_context", None)
    service = getattr(context, "office_pdf_service", None)
    if service is None:
        return {
            "available": False,
            "provider": "native",
            "formats": [".docx", ".xlsx", ".xls"],
        }
    status = await service.status()
    status["available"] = True
    return status
