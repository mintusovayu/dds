"""Compatibility wrapper for OfficePreviewService."""

from .documents.office_preview_service import (
    NativePreview,
    OfficePreviewError,
    OfficePreviewService,
)

NativePreviewError = OfficePreviewError
NativePreviewService = OfficePreviewService

__all__ = ["NativePreview", "NativePreviewError", "NativePreviewService", "OfficePreviewError", "OfficePreviewService"]
