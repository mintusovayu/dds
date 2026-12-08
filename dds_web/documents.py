"""Word-index helpers; path resolution lives in document_paths."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dds_core.domain.models import WordIndex
from fastapi import HTTPException

from .document_paths import (
    _resolve_runtime_path,
    resolve_document_file,
    resolve_dwg_source,
    resolve_editable_file,
    resolve_editable_primary,
    resolve_native_file,
    resolve_runtime_path,
)

__all__ = [
    "_resolve_runtime_path",
    "build_or_get_word_index",
    "resolve_document_file",
    "resolve_dwg_source",
    "resolve_editable_file",
    "resolve_editable_primary",
    "resolve_native_file",
    "resolve_runtime_path",
]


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
