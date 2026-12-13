"""Technical-identifier protection for query analysis."""

from __future__ import annotations

import re

from .models import QueryIdentifier

# Codes, standards, dates and equipment tags. Deliberately conservative:
# a false positive only keeps a token exact; a false negative can corrupt it.
_IDENTIFIER = re.compile(
    r"(?<![\w-])("
    r"\d{4}[-_][A-Za-zА-Яа-я]{2,6}[-_]\d{3,4}(?:[-_][A-Za-z0-9А-Яа-я]{1,4})?"
    r"|[A-Za-zА-Яа-я]{1,8}[-_.]?\d[\w./-]*"
    r"|\d{4}[-_.]\d{2}[-_.]\d{2}"
    r")(?![\w-])"
)


def find_identifiers(text: str) -> tuple[QueryIdentifier, ...]:
    """Return protected identifiers in their original spelling."""
    found: list[QueryIdentifier] = []
    for match in _IDENTIFIER.finditer(text or ""):
        raw = match.group(1)
        if not any(char.isdigit() for char in raw):
            continue
        found.append(
            QueryIdentifier(
                raw=raw,
                canonical=raw.lower().replace("_", "-"),
                start=match.start(1),
                end=match.end(1),
            )
        )
    return tuple(found)


def is_protected(value: str, identifiers: tuple[QueryIdentifier, ...]) -> bool:
    lowered = value.casefold()
    return any(lowered in {item.raw.casefold(), item.canonical.casefold()} for item in identifiers)
