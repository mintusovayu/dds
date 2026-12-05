"""Prefix suggestions for the tag directory."""

from __future__ import annotations

import re

from ..domain.search import SearchSuggestion
from .sqlite_adapter import SQLiteAdapter

_COMPACT_PREFIX = re.compile(r"^(\d{4})([A-Z]{2,6}.*)$")


class SqliteTagSuggestionRepository:
    """Read-only prefix lookup over ``tag_entity``."""

    def __init__(self, db: SQLiteAdapter) -> None:
        self._db = db

    def suggest_tags(self, prefix: str, limit: int = 8) -> list[SearchSuggestion]:
        value = "".join((prefix or "").split()).upper()
        if len(value) < 2:
            return []
        variants = {value}
        compact = _COMPACT_PREFIX.match(value)
        if compact and "-" not in value[:5]:
            variants.add(f"{compact.group(1)}-{compact.group(2)}")
        clauses = " OR ".join("(tag >= ? AND tag < ?)" for _ in variants)
        params: list[object] = []
        for variant in sorted(variants):
            params.extend([variant, variant + "\uffff"])
        params.append(max(1, min(int(limit), 20)))
        rows = self._db.execute(
            "SELECT tag, kind, service, instrument_type, confidence FROM tag_entity "
            f"WHERE {clauses} ORDER BY length(tag), tag LIMIT ?",
            tuple(params),
        )
        result: list[SearchSuggestion] = []
        seen: set[str] = set()
        for tag, kind, service, instrument_type, confidence in rows:
            value = str(tag)
            if value in seen:
                continue
            seen.add(value)
            kind_label = {
                "instrument": "прибор",
                "equipment": "оборудование",
                "building": "здание",
                "cable": "кабель",
            }.get(str(kind), "тег")
            if (
                str(kind) == "cable"
                or str(confidence) in {"A", "B"}
            ) and service:
                hint = str(service)
            else:
                hint = str(instrument_type or kind_label)
            result.append(
                SearchSuggestion(
                    doc_id="tag:" + value,
                    text=value,
                    hint=hint,
                    score=1.0,
                    kind="tag",
                )
            )
        return result
