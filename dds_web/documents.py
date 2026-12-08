"""Документные helper-функции (path safety, word index)."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

from dds_core.application.archive_service import ArchiveError, ArchiveService, is_archive
from dds_core.domain.models import WordIndex
from fastapi import HTTPException


def resolve_runtime_path(ctx: Any, relative: str) -> Path:
    """Resolve a runtime path under rd_directory without symlink escape."""
    raw = str(relative)
    if Path(raw).is_absolute() or ".." in Path(raw).parts:
        raise HTTPException(status_code=403, detail="Недопустимый путь к файлу")
    base = Path(ctx.rd_directory)
    try:
        base_real = os.path.normcase(os.path.realpath(str(base)))
        candidate = os.path.realpath(os.path.join(base_real, raw))
        if os.path.commonpath([base_real, os.path.normcase(candidate)]) != base_real:
            raise HTTPException(status_code=403, detail="Недопустимый путь к файлу")
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=403, detail="Недопустимый путь к файлу") from exc
    resolved = Path(candidate)
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден на диске")
    return resolved


def _resolve_runtime_path(ctx: Any, relative: str) -> Path:
    """Backward-compatible private alias."""
    return resolve_runtime_path(ctx, relative)


def resolve_document_file(ctx: Any, doc: Any) -> Path:
    return _resolve_runtime_path(ctx, doc.file_path)


def resolve_editable_primary(ctx: Any, doc_id: str) -> Path:
    """Возвращает безопасный путь к редактируемой копии документа."""
    repository = getattr(ctx, "native_file_repository", None)
    editable_repository = getattr(ctx, "editable_file_repository", None)
    record = None
    if editable_repository is not None:
        record = editable_repository.primary_for_doc(doc_id)
    if record is None and repository is not None:
        record = repository.for_doc(doc_id)
    if record is None:
        if repository is None and editable_repository is None:
            raise HTTPException(status_code=503, detail="Native-файлы недоступны.")
        raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")
    return _resolve_runtime_path(ctx, str(record[1]))


def build_or_get_word_index(
    ctx: Any,
    doc_id: str,
    page_number: int,
    file_hash: str,
    abs_path: Path,
) -> WordIndex:
    cache = ctx.word_index_cache
    text_extractor = ctx.text_extractor
    if cache is None or text_extractor is None:
        raise HTTPException(status_code=503, detail="Подсветка недоступна.")

    def build() -> WordIndex:
        try:
            document = text_extractor.open_document(str(abs_path))
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Не удалось открыть документ: {exc}",
            ) from exc
        try:
            return document.build_word_index(page_number)
        except IndexError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=f"Ошибка парсинга страницы: {exc}",
            ) from exc
        finally:
            document.close()

    return cache.get_or_build(doc_id, page_number, file_hash, build)


def resolve_dwg_source(ctx: Any, doc_id: str, file_id: int | None = None) -> Path:
    """Return the selected DWG path, extracting the first DWG from an archive."""
    if not isinstance(file_id, int):
        file_id = None
    path = (
        resolve_editable_file(ctx, doc_id, file_id)
        if file_id is not None
        else resolve_native_file(ctx, doc_id)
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


def resolve_editable_file(ctx: Any, doc_id: str, file_id: int | None = None) -> Path:
    """Resolve one editable file belonging to ``doc_id``."""
    repository = getattr(ctx, "editable_file_repository", None)
    if repository is None:
        if file_id is not None:
            raise HTTPException(status_code=503, detail="Редактируемые копии недоступны.")
        return resolve_native_file(ctx, doc_id)
    if file_id is None:
        record = repository.primary_for_doc(doc_id)
        if record is None:
            raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")
        return resolve_runtime_path(ctx, str(record[1]))
    for item in repository.list_for_doc(doc_id):
        if int(item.get("id") or 0) == file_id:
            return resolve_runtime_path(ctx, str(item.get("file_path") or ""))
    raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")


# Compatibility alias; new code should use resolve_editable_primary.
resolve_native_file = resolve_editable_primary
