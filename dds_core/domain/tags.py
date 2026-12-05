"""Tag card domain models and normalization."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_SPACES = re.compile(r"\s+")
_COMPACT = re.compile(r"^(\d{4})([A-Z]{2,6})(\d{3,4})(-[A-Z0-9]{1,4})?$")
_STANDARD = re.compile(r"^(\d{4})-([A-Z]{2,6})-(\d{3,4})(-[A-Z0-9]{1,4})?$")


def normalize_tag(value: str) -> str:
    """Normalizes tag input and expands compact WBS-TYPE-SEQ tags."""
    text = _SPACES.sub("", (value or "").strip().upper())
    match = _COMPACT.match(text)
    if match is not None:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}{match.group(4) or ''}"
    return text


def tag_wbs(tag: str) -> str:
    return tag[:4] if len(tag) >= 4 else ""


def tag_type(tag: str) -> str:
    match = _STANDARD.match(tag)
    return match.group(2) if match is not None else ""


@dataclass(frozen=True)
class TagEvidence:
    kind: str
    field: str
    value: str
    doc_id: str = ""
    page: int = 0
    doc_title: str = ""
    file_path: str = ""
    snippet: str = ""
    confidence: float = 0.5


@dataclass(frozen=True)
class TagRelation:
    relation_type: str
    target_tag: str
    doc_id: str = ""
    page: int = 0
    confidence: float = 0.5


@dataclass(frozen=True)
class TagCard:
    tag: str
    kind: str = "unknown"
    wbs: str = ""
    type_code: str = ""
    service: str = ""
    instrument_type: str = ""
    equipment: str = ""
    panel: str = ""
    pid: str = ""
    location_drawing: str = ""
    datasheet: str = ""
    io_type: str = ""
    line: str = ""
    manufacturer: str = ""
    model: str = ""
    building: str = ""
    cable_from: str = ""
    cable_to: str = ""
    cable_brand: str = ""
    cable_size: str = ""
    cable_length: str = ""
    source_doc_id: str = ""
    source_page: int = 0
    source_title: str = ""
    source_path: str = ""
    confidence: str = "C"
    alias_of: str = ""
    evidence: tuple[TagEvidence, ...] = ()
    relations: tuple[TagRelation, ...] = ()


@dataclass(frozen=True)
class TagSearchItem:
    tag: str
    kind: str = "unknown"
    wbs: str = ""
    type_code: str = ""
    service: str = ""
    instrument_type: str = ""
    equipment: str = ""
    panel: str = ""
    location_drawing: str = ""
    source_title: str = ""
    confidence: str = "C"


class ITagRepository(Protocol):
    """Read/build contract for the tag evidence index."""

    def get(self, tag: str) -> TagCard | None: ...

    def rebuild(self) -> int: ...

    def count(self) -> int: ...
