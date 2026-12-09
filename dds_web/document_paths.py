"""Safe path resolution for document, editable and DWG sources."""

from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from dds_core.application.archive_service import ArchiveError, ArchiveService, is_archive
from dds_web.api_errors import ApiError, ErrorCode
from fastapi import HTTPException

_logger = logging.getLogger("dds.paths")


def _within(base: str, candidate: str) -> bool:
    try:
        return os.path.commonpath([base, os.path.normcase(candidate)]) == base
    except (OSError, ValueError):
        return False


def resolve_runtime_path(ctx: Any, relative: str) -> Path:
    """Resolve a runtime path under rd_directory without symlink escape.

    Absolute paths are accepted only when they resolve inside ``rd_directory``.
    Relative paths are joined to the configured root.  The resolved path must
    stay inside the root; otherwise the request is rejected with 403.
    """
    raw = str(relative)
    base = Path(ctx.rd_directory)
    base_real = os.path.normcase(os.path.realpath(str(base)))
    raw_path = Path(raw)
    if raw_path.is_absolute():
        candidate_input = raw
    else:
        if ".." in raw_path.parts:
            raise ApiError(403, ErrorCode.PATH_FORBIDDEN, "Недопустимый путь к файлу")
        candidate_input = os.path.join(base_real, raw)
    try:
        candidate = os.path.realpath(candidate_input)
    except (OSError, ValueError) as exc:
        raise ApiError(403, ErrorCode.PATH_FORBIDDEN, "Недопустимый путь к файлу") from exc
    selected = candidate
    if not _within(base_real, candidate):
        # Some read-only libraries contain junctions that resolve outside
        # the nominal root (for example 3D\...\PlotFiles).  Permit them
        # only when the operator explicitly lists the logical prefix.
        prefixes = [
            item.strip().replace("/", "\\")
            for item in os.environ.get("DDS_RD_TRUSTED_PREFIXES", "").split(";")
            if item.strip()
        ]
        logical = os.path.normcase(os.path.abspath(candidate_input))
        if any(
            os.path.normcase(raw.replace("/", "\\")).startswith(
                os.path.normcase(prefix.rstrip("\\") + "\\")
            )
            and _within(base_real, logical)
            for prefix in prefixes
        ):
            selected = logical
            _logger.warning(
                "path_trusted_junction raw=%r resolved=%r",
                raw,
                candidate,
            )
        else:
            _logger.warning(
                "path_outside_rd raw=%r base=%r resolved=%r",
                raw,
                base_real,
                candidate,
            )
            raise ApiError(403, ErrorCode.PATH_FORBIDDEN, "Недопустимый путь к файлу")
    resolved = Path(selected)
    if not resolved.is_file():
        raise ApiError(404, ErrorCode.FILE_NOT_FOUND, "Файл не найден на диске")
    return resolved


def _resolve_runtime_path(ctx: Any, relative: str) -> Path:
    """Backward-compatible private alias."""
    return resolve_runtime_path(ctx, relative)


def resolve_document_file(ctx: Any, doc: Any) -> Path:
    return _resolve_runtime_path(ctx, doc.file_path)


def resolve_editable_primary(ctx: Any, doc_id: str) -> Path:
    """Return the primary editable copy for a PDF."""
    repository = getattr(ctx, "native_file_repository", None)
    editable_repository = getattr(ctx, "editable_file_repository", None)
    record = None
    if editable_repository is not None:
        record = editable_repository.primary_for_doc(doc_id)
    if record is None and repository is not None:
        record = repository.for_doc(doc_id)
    if record is None:
        if repository is None and editable_repository is None:
            raise HTTPException(status_code=503, detail="Редактируемые копии недоступны.")
        raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")
    return _resolve_runtime_path(ctx, str(record[1]))


def resolve_editable_file(ctx: Any, doc_id: str, file_id: int | None = None) -> Path:
    """Resolve one editable file belonging to ``doc_id``."""
    repository = getattr(ctx, "editable_file_repository", None)
    if repository is None:
        if file_id is not None:
            raise HTTPException(status_code=503, detail="Редактируемые копии недоступны.")
        return resolve_editable_primary(ctx, doc_id)
    if file_id is None:
        return resolve_editable_primary(ctx, doc_id)
    for item in repository.list_for_doc(doc_id):
        if int(item.get("id") or 0) == file_id:
            return resolve_runtime_path(ctx, str(item.get("file_path") or ""))
    raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")


def resolve_dwg_source(ctx: Any, doc_id: str, file_id: int | None = None) -> Path:
    """Return selected DWG, extracting the first DWG from an archive."""
    if not isinstance(file_id, int):
        file_id = None
    path = (
        resolve_editable_file(ctx, doc_id, file_id)
        if file_id is not None
        else resolve_editable_primary(ctx, doc_id)
    )
    if not is_archive(path):
        return path
    service = ArchiveService(
        os.environ.get("DDS_DWG_ASSET_CACHE", Path(tempfile.gettempdir()) / "dds-dwg-assets")
    )
    try:
        entry = service.first_dwg(path)
        if entry is None:
            raise HTTPException(status_code=404, detail="DWG inside archive not found")
        return service.extract(path, entry.path)
    except ArchiveError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


# Compatibility aliases; new code should use editable terminology.
resolve_native_file = resolve_editable_primary
