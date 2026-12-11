"""Contracts for PDF ↔ editable/native file links."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple, Protocol, TypedDict, runtime_checkable


class NativeFileRecord(NamedTuple):
    """Typed row of the one-primary native compatibility read model."""

    doc_id: str
    file_path: str
    extension: str
    file_size: int
    match_kind: str
    confidence: float


class ArchiveRecord(NamedTuple):
    """Minimal archive row: only the path is needed by the preview API."""

    file_path: str


class EditableFileRecord(TypedDict):
    """Typed read row returned by IEditableFileRepository."""

    id: int
    doc_id: str
    file_path: str
    file_name: str
    extension: str
    role: str
    variant: str
    is_primary: bool
    file_size: int
    match_kind: str
    confidence: float
    updated_at: str


@runtime_checkable
class INativeFileService(Protocol):
    """Service rebuilding PDF → editable-file links."""

    def rebuild(self, on_progress: Callable[[int, int], None] | None = None) -> dict[str, int]: ...


@runtime_checkable
class INativeFileRepository(Protocol):
    """Legacy one-to-one PDF ↔ editable copy links."""

    def replace_all(self, rows: list[tuple[Any, ...]]) -> None: ...
    def for_doc(self, doc_id: str) -> NativeFileRecord | None: ...
    def for_docs(self, doc_ids: list[str]) -> dict[str, NativeFileRecord]: ...


@runtime_checkable
class IDwgPdfLinkRepository(Protocol):
    """Audit map DWG → PDF."""

    def replace_all(self, rows: list[tuple[Any, ...]]) -> None: ...
    def for_dwg(self, dwg_path: str) -> tuple[Any, ...] | None: ...
    def for_pdf(self, pdf_path: str) -> list[tuple[Any, ...]]: ...
    def count(self) -> dict[str, int]: ...


@runtime_checkable
class IEditableFileRepository(Protocol):
    """One-to-many PDF ↔ editable/native file links."""

    def replace_all(self, rows: list[tuple[Any, ...]]) -> None: ...
    def primary_for_doc(self, doc_id: str) -> NativeFileRecord | None: ...
    def archive_for_doc(self, doc_id: str) -> ArchiveRecord | None: ...
    def for_doc(self, doc_id: str) -> list[tuple[Any, ...]]: ...
    def list_for_doc(self, doc_id: str) -> list[EditableFileRecord]: ...
    def list_for_docs(self, doc_ids: list[str]) -> dict[str, list[EditableFileRecord]]: ...
