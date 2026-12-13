"""Canonical query text, kept separate from query semantics."""

from __future__ import annotations

import re
import unicodedata

from ..text_normalization import normalize_text

_SPACES = re.compile(r"\s+")
_EDGE_PUNCTUATION = re.compile(r"^[\s\"'«».,;:!?()\[\]{}]+|[\s\"'«».,;:!?()\[\]{}]+$")


def _prepare(text: str) -> str:
    value = unicodedata.normalize("NFKC", text or "")
    value = _SPACES.sub(" ", value).strip()
    return _EDGE_PUNCTUATION.sub("", value)


def lexicalize(text: str) -> str:
    """Readable lowercase form used by synonyms/lemmas, before layout folding."""
    return _prepare(text).casefold()


def canonicalize(text: str) -> str:
    """NFKC + layout/case normalization without changing identifiers' meaning."""
    return normalize_text(_prepare(text))
