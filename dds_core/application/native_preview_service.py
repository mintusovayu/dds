"""Deprecated compatibility import for OfficePreviewService."""

from .office_preview_service import (
    OfficePreviewError,
    OfficePreviewService,
)

NativePreviewError = OfficePreviewError
NativePreviewService = OfficePreviewService

__all__ = [
    "NativePreviewError",
    "NativePreviewService",
    "OfficePreviewError",
    "OfficePreviewService",
]
