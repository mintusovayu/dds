"""Доменные правила состава комплекта документации."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any

_REV_SPLIT = re.compile(r"(\d+)")


def revision_sort_key(value: Any) -> tuple[object, ...]:
    """Единый natural-sort ключ для ревизий и кодов комплектов."""
    return tuple[Any, ...](
        int(part) if part.isdigit() else str(part).lower()
        for part in _REV_SPLIT.split(str(value or ""))
    )


@dataclass(frozen=True)
class DocumentSetMember:
    """Одна последняя ревизия документа в составе комплекта."""

    family_key: str
    doc_id: str
    role: str
    revision: str
    construction_kind: str
    construction_number: str
    file_path: str
    file_size: int
    page_count: int
    native_path: str | None = None


PDF_ROLE_ORDER = {"official": 0, "as": 1, "fd": 2}


def pdf_members(members: Iterable[DocumentSetMember]) -> list[DocumentSetMember]:
    """Выбирает и упорядочивает роли, попадающие в объединённый PDF."""
    selected = [member for member in members if member.role in PDF_ROLE_ORDER]
    return sorted(
        selected,
        key=lambda member: (
            PDF_ROLE_ORDER[member.role],
            revision_sort_key(member.family_key),
            revision_sort_key(member.construction_number),
        ),
    )


def latest_members(rows: Iterable[Sequence[object]]) -> list[DocumentSetMember]:
    """Оставляет последнюю ревизию для каждого семейства/роли.

    Строка результата ``set_all_members``:
    family_key, doc_id, role, revision, construction_kind,
    construction_number, file_path, file_size, page_count.
    """
    latest: dict[tuple[str, str, str, str], DocumentSetMember] = {}
    for row in rows:
        (
            family_key,
            doc_id,
            role,
            revision,
            construction_kind,
            construction_number,
            file_path,
            file_size,
            page_count,
        ) = row
        member = DocumentSetMember(
            family_key=str(family_key),
            doc_id=str(doc_id),
            role=str(role),
            revision=str(revision or ""),
            construction_kind=str(construction_kind or ""),
            construction_number=str(construction_number or ""),
            file_path=str(file_path),
            file_size=int(str(file_size or 0)),
            page_count=int(str(page_count or 0)),
        )
        key = (
            member.family_key,
            member.role,
            member.construction_kind,
            member.construction_number,
        )
        current = latest.get(key)
        if current is None or revision_sort_key(member.revision) > revision_sort_key(
            current.revision
        ):
            latest[key] = member
    return list[Any](latest.values())
