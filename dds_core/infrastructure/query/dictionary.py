"""Curated DDS synonyms used by query expansion."""

from __future__ import annotations

_SYNONYMS: dict[str, tuple[str, ...]] = {
    "резервная копия": ("backup",),
    "резервное копирование": ("backup",),
    "бэкап": ("backup",),
    "backup": ("резервная копия",),
    "журнал": ("лог", "logs"),
    "лог": ("журнал", "logs"),
    "сканирование": ("индексация", "scan"),
    "индексация": ("сканирование", "scan"),
    "вакуум": ("vacuum",),
    "vacuum": ("вакуум",),
}


class StaticSynonymProvider:
    """Small versioned dictionary for the first query-understanding slice."""

    def expansions(self, phrase: str) -> tuple[str, ...]:
        return _SYNONYMS.get(" ".join(str(phrase or "").casefold().split()), ())


__all__ = ["StaticSynonymProvider"]
