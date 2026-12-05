"""Экспорт комплекта: ZIP с последними ревизиями и единый PDF."""

from __future__ import annotations

import logging
import re
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import pymupdf

from ..domain.document_set import DocumentSetMember, latest_members, pdf_members
from ..domain.repositories import IDocumentCardRepository

_SAFE_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe(value: str, fallback: str = "document") -> str:
    result = _SAFE_RE.sub("_", value).strip("._")
    return result or fallback


_LOGGER = logging.getLogger(__name__)


class DocumentSetExportService:
    """Собирает архив и объединённый PDF по префиксу комплекта."""

    def __init__(self, repository: IDocumentCardRepository, rd_directory: str | Path) -> None:
        self._repository = repository
        self._base = Path(rd_directory).resolve()

    def _latest_items(self, set_key: str) -> list[DocumentSetMember]:
        rows = self._repository.set_all_members(set_key)
        if not rows:
            raise FileNotFoundError(f"Комплект не найден: {set_key}")
        members = latest_members(rows)
        native_map = self._repository.native_for_docs([m.doc_id for m in members])
        return [
            DocumentSetMember(
                family_key=m.family_key,
                doc_id=m.doc_id,
                role=m.role,
                revision=m.revision,
                construction_kind=m.construction_kind,
                construction_number=m.construction_number,
                file_path=m.file_path,
                file_size=m.file_size,
                page_count=m.page_count,
                native_path=(str(native_map[m.doc_id][1]) if m.doc_id in native_map else None),
            )
            for m in members
        ]

    def _resolve(self, relative: str | None) -> Path | None:
        if not relative:
            return None
        try:
            path = (self._base / relative).resolve()
        except OSError:
            return None
        if not path.is_relative_to(self._base) or not path.is_file():
            return None
        return path

    def _directory(self, item: DocumentSetMember) -> str:
        suffix = ""
        if item.role != "official":
            suffix = f"_{_safe(item.role.upper())}"
        if item.construction_number:
            suffix += f"_{_safe(item.construction_kind + item.construction_number)}"
        return _safe(f"{item.family_key}{suffix}")

    def build_zip(self, set_key: str) -> tuple[Path, str]:
        items = self._latest_items(set_key)
        with tempfile.NamedTemporaryFile(
            prefix=f"{_safe(set_key)}-", suffix=".zip", delete=False
        ) as handle:
            tmp = Path(handle.name)
        added = 0
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
                for item in items:
                    directory = self._directory(item)
                    pdf = self._resolve(item.file_path)
                    if pdf is not None:
                        zf.write(pdf, f"{directory}/{pdf.name}")
                        added += 1
                    native = self._resolve(item.native_path)
                    if native is not None:
                        zf.write(native, f"{directory}/{native.name}")
                        added += 1
                if added == 0:
                    raise FileNotFoundError("В комплекте нет доступных файлов для архива.")
                zf.writestr(
                    "manifest.txt",
                    "DDS document set archive\n"
                    f"set: {set_key}\n"
                    f"documents: {len(items)}\n"
                    f"files: {added}\n",
                )
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        return tmp, f"{_safe(set_key)}.zip"

    def build_merged_pdf(self, set_key: str) -> tuple[Path, str]:
        items = pdf_members(self._latest_items(set_key))
        output = pymupdf.open()
        toc: list[list[Any]] = []
        page_no = 1
        added = 0
        try:
            for item in items:
                pdf = self._resolve(item.file_path)
                if pdf is None:
                    continue
                try:
                    source = pymupdf.open(str(pdf))
                except Exception:
                    _LOGGER.warning(
                        "Пропущен повреждённый/недоступный PDF комплекта: %s",
                        pdf,
                        exc_info=True,
                    )
                    continue
                try:
                    if source.page_count == 0:
                        continue
                    output.insert_pdf(source)
                    # Закладка должна совпадать с именем PDF-файла,
                    # без служебного суффикса роли.
                    toc.append([1, pdf.stem, page_no])
                    page_no += source.page_count
                    added += 1
                finally:
                    source.close()
            if added == 0:
                raise FileNotFoundError("В комплекте нет доступных PDF для объединения.")
            output.set_toc(toc)
            with tempfile.NamedTemporaryFile(
                prefix=f"{_safe(set_key)}-", suffix=".pdf", delete=False
            ) as handle:
                tmp = Path(handle.name)
            output.save(str(tmp), garbage=0, deflate=False)
            return tmp, f"{_safe(set_key)}.pdf"
        finally:
            output.close()
