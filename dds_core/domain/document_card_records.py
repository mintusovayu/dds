"""Typed rows for document-card read-side queries."""

from __future__ import annotations

from typing import NamedTuple


class FamilyMemberRecord(NamedTuple):
    family_id: str
    role: str
    official_revision: str
    construction_kind: str
    construction_number: str
    construction_revision: str


class FamilyDocumentRecord(NamedTuple):
    doc_id: str
    role: str
    official_revision: str
    file_path: str
    file_hash: str
    file_size: int
    page_count: int


class SetMemberRecord(NamedTuple):
    family_key: str
    doc_id: str
    official_revision: str
    file_path: str
    file_hash: str
    file_size: int
    page_count: int


class SetAllMemberRecord(NamedTuple):
    family_key: str
    doc_id: str
    role: str
    official_revision: str
    construction_kind: str
    construction_number: str
    file_path: str
    file_size: int
    page_count: int


class SetGenIdentifierRecord(NamedTuple):
    family_key: str
    doc_id: str
    page_number: int
    original: str


class TqrRelationRecord(NamedTuple):
    target_doc_id: str
    target_family_id: str
    raw_target_code: str
    source: str
    confidence: float
    review_status: str
    family_key: str
    file_path: str


class BaseRelationRecord(NamedTuple):
    target_family_id: str
    target_doc_id: str
    family_key: str
    file_path: str


class TqrFamilyRecord(NamedTuple):
    source_doc_id: str
    raw_target_code: str
    source: str
    confidence: float
    review_status: str
    file_path: str


class IndexedHashRecord(NamedTuple):
    file_path: str
    file_hash: str
    cached_size: int
    cached_mtime: str


class DocumentPathRecord(NamedTuple):
    doc_id: str
    file_path: str


class DocumentRelationRecord(NamedTuple):
    doc_id: str
    file_path: str
    file_hash: str


class OfficialFamilyDocRecord(NamedTuple):
    family_key: str
    official_revision: str
    doc_id: str
