"""Извлечение и хранение решений TQR (Заказчик/АН)."""

from __future__ import annotations

import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from ..domain.documents import ITextExtractor
from ..domain.file_name_parser import parse_document_name
from ..domain.repositories import ITqrResolutionRepository
from .tqr_resolution_extractor import TqrResolutionExtractor


class TqrResolutionService:
    """Отвечает только за решения TQR, не за family/relation-слой."""

    def __init__(
        self,
        repository: ITqrResolutionRepository,
        text_extractor: ITextExtractor | None = None,
        rd_directory: str | Path | None = None,
    ) -> None:
        self._repository = repository
        self._text_extractor = text_extractor
        self._rd_directory = Path(rd_directory) if rd_directory else None
        self._resolution_extractor = TqrResolutionExtractor()

    def invalidate_all(self) -> None:
        """Сбрасывает весь кэш TQR-решений."""
        self._repository.invalidate(None)

    def load_registry(self) -> dict[str, dict[str, Any]]:
        """Читает реестр TQR через repository."""
        return self._repository.load_registry()

    def precompute_all(
        self,
        *,
        force: bool = True,
        limit: int | None = None,
        progress_callback: Callable[[int, int], None] | None = None,
    ) -> dict[str, int]:
        """Пересчитывает решения TQR вне карточки (offline/фоновый режим)."""
        doc_ids = self._repository.tqr_document_ids()
        if limit is not None:
            doc_ids = doc_ids[:limit]
        counts: dict[str, int] = {
            "documents": len(doc_ids),
            "updated": 0,
            "errors": 0,
            "pdf_layout": 0,
            "page_text": 0,
            "registry": 0,
            "none": 0,
        }
        for index, doc_id in enumerate(doc_ids, start=1):
            try:
                result = self.ensure_tqr_resolution(doc_id, force=force)
            except Exception:
                counts["errors"] += 1
                continue
            counts["updated"] += 1
            source = str(result.get("source") or "none")
            if source in counts:
                counts[source] += 1
            if progress_callback is not None:
                progress_callback(index, len(doc_ids))
        return counts

    def ensure_tqr_resolution(
        self,
        doc_id: str,
        force: bool = False,
        *,
        allow_layout: bool = True,
    ) -> dict[str, Any]:
        """Возвращает решения TQR, извлекая их при первом открытии."""
        if force:
            self._repository.invalidate(doc_id)
        existing = self._repository.load_resolution(doc_id)
        if existing:
            existing_customer = str(existing.get("customer_resolution") or "")
            existing_as = str(existing.get("as_resolution") or "")
            customer_usable = (
                not existing_customer
                or (
                    not self._has_encoding_artifacts(existing_customer)
                    and not self._resolution_extractor.looks_like_form_only(
                        existing_customer
                    )
                )
            )
            if (existing_customer or existing_as) and customer_usable:
                return existing
        doc = self._repository.document(doc_id)
        if doc is None:
            return {
                "customer_resolution": "",
                "as_resolution": "",
                "source": "missing",
                "extracted_at": "",
                "confidence": 0.0,
                "pages": [],
            }
        parsed = parse_document_name(str(doc["file_path"]))
        code = ""
        if parsed.is_valid and parsed.family_key and parsed.official_revision:
            code = f"{parsed.family_key}-{parsed.official_revision}"
        registry_entry = self._repository.load_registry().get(code.upper())
        registry_customer = (
            str(registry_entry.get("customer_resolution") or "") if registry_entry else ""
        )
        registry_as = str(registry_entry.get("as_resolution") or "") if registry_entry else ""
        pages, page_numbers = self._repository.page_texts(doc_id)
        extracted = self._resolution_extractor.extract(pages)
        customer = str(extracted["customer_resolution"] or "")
        as_resolution = str(extracted["as_resolution"] or "")
        source = "page_text" if (customer or as_resolution) else "none"
        confidence = float(extracted["confidence"] or 0.0)
        needs_layout = (
            not customer
            or self._has_encoding_artifacts(customer)
            or self._resolution_extractor.looks_like_form_only(customer)
        )
        if needs_layout and allow_layout:
            layout = self._pdf_layout(str(doc["file_path"]))
            if layout:
                extracted = self._resolution_extractor.extract_layout(layout)
                layout_customer = str(extracted["customer_resolution"] or "")
                layout_as = str(extracted["as_resolution"] or "")
                if layout_customer and not self._has_encoding_artifacts(layout_customer):
                    # Layout знает колонки формы: если он нашёл
                    # содержательный Customer-ответ, он важнее
                    # последовательного page_text (где ответ мог
                    # оказаться после AS-блока).
                    customer = layout_customer
                    as_resolution = layout_as
                    source = "pdf_layout"
                    confidence = float(extracted["confidence"] or 0.0)
                elif not as_resolution and layout_as:
                    as_resolution = layout_as
                    source = "pdf_layout"
                    confidence = float(extracted["confidence"] or 0.0)
        if not (customer or as_resolution) and allow_layout:
            pages, page_numbers = self._pdf_texts(str(doc["file_path"]))
            extracted = self._resolution_extractor.extract(pages)
            customer = str(extracted["customer_resolution"] or "")
            as_resolution = str(extracted["as_resolution"] or "")
            if customer or as_resolution:
                source = "pdf"
                confidence = float(extracted["confidence"] or 0.0)
        if registry_customer or registry_as:
            # Registry rows can be partial (AS-only or customer-only).
            # Merge field-by-field; an empty registry field must not erase
            # a resolution already extracted from page text/layout.
            customer = registry_customer or customer
            as_resolution = registry_as or as_resolution
            source = "registry"
            confidence = 1.0
        extracted_at = datetime.now(UTC).isoformat()
        self._repository.save_resolution(
            doc_id,
            customer,
            as_resolution,
            source,
            extracted_at,
            confidence,
            page_numbers,
        )
        return {
            "customer_resolution": customer,
            "as_resolution": as_resolution,
            "source": source,
            "extracted_at": extracted_at,
            "confidence": confidence,
            "pages": page_numbers,
        }

    def _pdf_layout(self, file_path: str) -> list[list[tuple[float, float, float, float, str]]]:
        if self._text_extractor is None or self._rd_directory is None:
            return []
        try:
            absolute = self._rd_directory / str(file_path).replace("\\", "/")
            document = self._text_extractor.open_document(str(absolute))
        except Exception:
            return []
        try:
            return [document.get_page_words(i) for i in range(document.page_count())]
        except Exception:
            return []
        finally:
            document.close()

    def _pdf_texts(self, file_path: str) -> tuple[list[str], list[int]]:
        if self._text_extractor is None or self._rd_directory is None:
            return [], []
        try:
            absolute = self._rd_directory / str(file_path).replace("\\", "/")
            document = self._text_extractor.open_document(str(absolute))
        except Exception:
            return [], []
        try:
            pages = [document.get_page_text(i) for i in range(document.page_count())]
            return pages, list(range(len(pages)))
        except Exception:
            return [], []
        finally:
            document.close()

    @staticmethod
    def _has_encoding_artifacts(text: str) -> bool:
        if not text:
            return False
        if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):
            return True
        suspicious = sum(
            1
            for ch in text
            if unicodedata.category(ch) in {"Mn", "Co"}
            or 0x0370 <= ord(ch) <= 0x03FF
            or 0x2C80 <= ord(ch) <= 0x2CFF
        )
        return suspicious / max(1, len(text)) > 0.15
