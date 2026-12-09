"""Archive entries and shared predicates."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .archive_policy import ARCHIVE_EXTENSIONS


@dataclass(frozen=True)
class ArchiveEntry:
    path: str
    size: int
    kind: str

    def as_dict(self) -> dict[str, object]:
        return {"path": self.path, "size": self.size, "kind": self.kind}


def is_archive(path: str | Path) -> bool:
    return Path(path).suffix.lower() in ARCHIVE_EXTENSIONS


def kind(path: str) -> str:
    suffix = Path(path).suffix.lower()
    if suffix == ".dwg":
        return "dwg"
    if suffix == ".pdf":
        return "pdf"
    return "file"
