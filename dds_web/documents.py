"""Документные helper-функции (path safety, word index)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from dds_core.domain.models import WordIndex
from fastapi import HTTPException


def resolve_document_file(ctx: Any, doc: Any) -> Path:
    base_dir = Path(ctx.rd_directory).resolve()
    file_path = (base_dir / doc.file_path).resolve()
    if not file_path.is_relative_to(base_dir):
        raise HTTPException(status_code=403, detail="Недопустимый путь к файлу")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден на диске")
    return file_path


def resolve_native_file(ctx: Any, doc_id: str) -> Path:
    """Возвращает безопасный путь к редактируемой копии документа."""
    repository = getattr(ctx, "native_file_repository", None)
    if repository is None:
        raise HTTPException(status_code=503, detail="Native-файлы недоступны.")
    record = repository.for_doc(doc_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Редактируемая копия не найдена")
    base_dir = Path(ctx.rd_directory).resolve()
    file_path = (base_dir / str(record[1])).resolve()
    if not file_path.is_relative_to(base_dir):
        raise HTTPException(status_code=403, detail="Недопустимый путь к native-файлу")
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="Native-файл не найден на диске")
    return file_path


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
