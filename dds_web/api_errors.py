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
    BAD_REQUEST = "bad_request"
    UNAUTHORIZED = "unauthorized"
    FORBIDDEN = "forbidden"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    TOO_LARGE = "too_large"
    UNPROCESSABLE = "unprocessable"
    RATE_LIMITED = "rate_limited"
    INTERNAL = "internal_error"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"


class ApiError(HTTPException):
    """HTTPException with a stable ``code`` for clients and logs."""

    def __init__(
        self,
        status_code: int,
        code: ErrorCode | None = None,
        detail: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.code = (code or _STATUS_CODES.get(status_code, ErrorCode.INTERNAL)).value


_STATUS_CODES = {
    400: ErrorCode.BAD_REQUEST,
    401: ErrorCode.UNAUTHORIZED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    409: ErrorCode.CONFLICT,
    413: ErrorCode.TOO_LARGE,
    422: ErrorCode.UNPROCESSABLE,
    429: ErrorCode.RATE_LIMITED,
    500: ErrorCode.INTERNAL,
    503: ErrorCode.UNAVAILABLE,
    504: ErrorCode.TIMEOUT,
}
