"""Compatibility wrapper for OfficePreviewService."""

from .documents.office_preview_service import OfficePreviewError, OfficePreviewService

NativePreviewError = OfficePreviewError
NativePreviewService = OfficePreviewService

__all__ = ["NativePreviewError", "NativePreviewService", "OfficePreviewError", "OfficePreviewService"]
