"""Russian lemmatization for suggestion terms."""

from __future__ import annotations

import re

import pymorphy3

_CYRILLIC = re.compile(r"[а-яё]", re.IGNORECASE)


class TermNormalizer:
    """Normalizes Russian words to nominative singular / dictionary form.

    English and technical Latin tokens are intentionally kept as-is:
    the domain dictionary has many established English abbreviations.
    """

    def __init__(self) -> None:
        self._morph = pymorphy3.MorphAnalyzer()
        self._cache: dict[str, str] = {}

    def normalize(self, word: str) -> str:
        value = (word or "").strip().casefold()
        if not value or not _CYRILLIC.search(value):
            return value
        cached = self._cache.get(value)
        if cached is not None:
            return cached
        parsed = self._morph.parse(value)
        noun = next(
            (item for item in parsed if "NOUN" in item.tag),
            None,
        )
        normal = (noun or (parsed[0] if parsed else None))
        normal = normal.normal_form if normal else value
        normal = normal.strip().casefold()
        self._cache[value] = normal
        return normal
