"""Pure text correlation and source-selection policy for DWG vs PDF."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .dwg import DwgArtifact
from .models import SearchResult
from .text_normalization import normalize_text

_TOKEN_RE = re.compile(r"[a-zа-яё0-9]+(?:[-_/][a-zа-яё0-9]+)*", re.IGNORECASE)
_SOURCE_PDF_PRIMARY = "PDF_PRIMARY"
_SOURCE_DWG_PRIMARY = "DWG_PRIMARY"
_SOURCE_MERGE = "MERGE"
_SOURCE_PDF_ONLY = "PDF_ONLY"
_SOURCE_MANUAL = "MANUAL_REVIEW"
_SOURCE_OCR = "PDF_OCR_CANDIDATE"


@dataclass(frozen=True)
class DwgTextDecision:
    source: str
    confidence: float
    reason: str

    def __post_init__(self) -> None:
        if self.source not in {
            _SOURCE_PDF_PRIMARY,
            _SOURCE_DWG_PRIMARY,
            _SOURCE_MERGE,
            _SOURCE_PDF_ONLY,
            _SOURCE_MANUAL,
            _SOURCE_OCR,
        }:
            raise ValueError(f"unknown text source decision: {self.source}")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("decision confidence must be in [0, 1]")


@dataclass(frozen=True)
class DwgTextCorrelation:
    dwg_path: str
    pdf_pages: int
    pdf_tokens: int
    dwg_tokens: int
    intersection: int
    dwg_only: int
    pdf_only: int
    recall: float
    precision: float
    f1: float
    unique_units: int
    total_units: int
    sources: tuple[tuple[str, int], ...]
    layout_pages: tuple[tuple[str, int, float], ...]
    decision: DwgTextDecision


@dataclass(frozen=True)
class DwgSearchHit:
    doc_id: str
    handle: str
    source_type: str
    layout: str
    snippet: str
    rank: float
    clean_text: str


@runtime_checkable
class IDwgSearchService(Protocol):
    def search(
        self, query: str, limit: int, offset: int = 0
    ) -> list[SearchResult]: ...


@runtime_checkable
class IDwgTextIndexingService(Protocol):
    """Index one document's effective DWG text into SQLite/FTS."""

    def index_document(self, doc_id: str) -> bool: ...


@runtime_checkable
class IDwgTextIndexRepository(Protocol):
    """Persistence boundary for effective DWG text/correlation."""

    def replace_document(
        self,
        doc_id: str,
        artifact: DwgArtifact,
        correlation: DwgTextCorrelation,
    ) -> None: ...

    def search(self, query: str, limit: int = 20) -> list[dict[str, Any]]: ...

    def search_documents(
        self, query: str, limit: int = 20, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]: ...


@runtime_checkable
class IPdfTextSource(Protocol):
    """Read page text from a PDF without exposing a PDF library to application."""

    def page_texts(self, path: str) -> tuple[str, ...]: ...


@runtime_checkable
class IStoredTextSource(Protocol):
    """Read page text already stored in the DDS database for a document."""

    def page_texts_for_doc(self, doc_id: str) -> tuple[str, ...]: ...


def text_tokens(text: str) -> set[str]:
    """Return normalized searchable tokens (numbers/equipment tags preserved)."""
    normalized = normalize_text(unicodedata.normalize("NFKC", text))
    return set(_TOKEN_RE.findall(normalized))


def correlate_text_units(
    dwg_path: str,
    units: tuple[Any, ...],
    pdf_page_texts: tuple[str, ...],
) -> DwgTextCorrelation:
    """Compare effective DWG text with PDF text.

    ``units`` is intentionally duck-typed: any object with ``clean_text``,
    ``layout`` and ``source_type`` accepted by the artifact contract can be
    correlated without application importing infrastructure.
    """
    page_tokens = [text_tokens(text) for text in pdf_page_texts]
    pdf_tokens: set[str] = set().union(*page_tokens) if page_tokens else set()
    dwg_tokens: set[str] = set()
    unique_texts: set[str] = set()
    sources: dict[str, int] = {}
    by_layout: dict[str, set[str]] = {}
    for unit in units:
        clean = str(getattr(unit, "clean_text", ""))
        if not clean:
            continue
        tokens = text_tokens(clean)
        dwg_tokens |= tokens
        unique_texts.add(clean)
        source = str(getattr(unit, "source_type", "UNKNOWN"))
        sources[source] = sources.get(source, 0) + 1
        layout = str(getattr(unit, "layout", "Model"))
        by_layout.setdefault(layout, set()).update(tokens)
    intersection = dwg_tokens & pdf_tokens
    recall = len(intersection) / len(pdf_tokens) if pdf_tokens else 0.0
    precision = len(intersection) / len(dwg_tokens) if dwg_tokens else 0.0
    f1 = 2 * recall * precision / (recall + precision) if recall + precision else 0.0
    layout_pages: list[tuple[str, int, float]] = []
    for layout, tokens in sorted(by_layout.items()):
        best_page = -1
        best_recall = 0.0
        for index, page in enumerate(page_tokens):
            if not page:
                continue
            value = len(tokens & page) / len(page)
            if value > best_recall:
                best_recall = value
                best_page = index + 1
        layout_pages.append((layout, best_page, round(best_recall, 6)))
    decision = choose_text_source(
        pdf_tokens=len(pdf_tokens),
        dwg_tokens=len(dwg_tokens),
        unit_count=len(unique_texts),
        recall=recall,
        precision=precision,
    )
    return DwgTextCorrelation(
        dwg_path=dwg_path,
        pdf_pages=len(pdf_page_texts),
        pdf_tokens=len(pdf_tokens),
        dwg_tokens=len(dwg_tokens),
        intersection=len(intersection),
        dwg_only=len(dwg_tokens - pdf_tokens),
        pdf_only=len(pdf_tokens - dwg_tokens),
        recall=round(recall, 6),
        precision=round(precision, 6),
        f1=round(f1, 6),
        unique_units=len(unique_texts),
        total_units=sum(sources.values()),
        sources=tuple[Any, ...](sorted(sources.items())),
        layout_pages=tuple[Any, ...](layout_pages),
        decision=decision,
    )


def choose_text_source(
    *,
    pdf_tokens: int,
    dwg_tokens: int,
    unit_count: int,
    recall: float,
    precision: float,
) -> DwgTextDecision:
    """Choose a document-level policy from measured evidence.

    The policy deliberately prefers the published PDF as the page baseline and
    keeps DWG as a structured/extra source. It never silently replaces PDF.
    """
    if unit_count == 0 and pdf_tokens > 0:
        return DwgTextDecision(_SOURCE_PDF_ONLY, 0.0, "DWG has no effective text")
    if pdf_tokens == 0 and unit_count > 0:
        return DwgTextDecision(_SOURCE_DWG_PRIMARY, 0.6, "PDF text is empty; OCR candidate")
    if pdf_tokens < 5 and unit_count > 0:
        return DwgTextDecision(_SOURCE_OCR, 0.5, "PDF text layer is sparse")
    if recall >= 0.6 and precision >= 0.6:
        return DwgTextDecision(_SOURCE_MERGE, min(1.0, (recall + precision) / 2), "high mutual overlap")
    if recall >= 0.6:
        return DwgTextDecision(_SOURCE_PDF_PRIMARY, recall, "DWG matches PDF, but has extra tokens")
    if dwg_tokens == 0:
        return DwgTextDecision(_SOURCE_PDF_ONLY, 0.2, "no DWG tokens")
    return DwgTextDecision(_SOURCE_MANUAL, max(0.0, recall * 0.5), "low overlap requires review")
