"""Stable machine-readable API error codes."""

from __future__ import annotations

from enum import StrEnum

from fastapi import HTTPException


class ErrorCode(StrEnum):
    PATH_FORBIDDEN = "path_forbidden"
    FILE_NOT_FOUND = "file_not_found"
    PDF_TOO_LARGE = "pdf_too_large"
    PDF_ENCRYPTED = "pdf_encrypted"
    PREVIEW_TIMEOUT = "preview_timeout"
    MEMORY_LIMIT = "memory_limit"
    ARCHIVE_INVALID = "archive_invalid"
    EDITABLE_UNAVAILABLE = "editable_unavailable"
    PREVIEW_UNAVAILABLE = "preview_unavailable"
    DWG_UNAVAILABLE = "dwg_unavailable"
    DWG_NOT_FOUND = "dwg_not_found"
    DWG_TOO_LARGE = "dwg_too_large"
    DWG_TIMEOUT = "dwg_timeout"
    ASSET_NOT_FOUND = "asset_not_found"


class ApiError(HTTPException):
    """HTTPException with a stable ``code`` for clients and logs."""

    def __init__(self, status_code: int, code: ErrorCode, detail: str) -> None:
        super().__init__(status_code=status_code, detail=detail)
        self.code = code.value
