"""Optional pymorphy3 lemmatizer for Russian query words."""

from __future__ import annotations

from typing import Any

from ...domain.query import ILemmatizer


class PymorphyLemmatizer(ILemmatizer):
    """Lazy pymorphy3 adapter; construction does not import at module load."""

    def __init__(self) -> None:
        self._morph: Any = None
        self._cache: dict[str, str] = {}

    def lemma(self, word: str) -> str:
        value = str(word or "").casefold().strip()
        if not value or not any("а" <= char <= "я" or char == "ё" for char in value):
            return value
        cached = self._cache.get(value)
        if cached is not None:
            return cached
        if self._morph is None:
            import pymorphy3

            self._morph = pymorphy3.MorphAnalyzer()
        parsed = self._morph.parse(value)
        normal = parsed[0].normal_form if parsed else value
        self._cache[value] = normal
        return normal


__all__ = ["PymorphyLemmatizer"]
