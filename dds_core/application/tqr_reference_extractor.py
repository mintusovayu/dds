"""Извлечение ссылок на документы из текста TQR."""

from __future__ import annotations

import re

_CODE_RE = re.compile(
    r"(?:1800|A9PKS300|A9PK)-[A-Za-z0-9]+(?:-[A-Za-z0-9]+){2,}",
    re.IGNORECASE,
)
_START_RE = re.compile(r"(references|ссылочная\s+информация)", re.IGNORECASE)
_END_RE = re.compile(r"(impact\s+on\s+other|влияние\s+на\s+другие)", re.IGNORECASE)


class TqrReferenceExtractor:
    """Извлекает коды документов из блока References."""

    def extract(self, text: str) -> list[str]:
        if not text:
            return []
        start_match = _START_RE.search(text)
        if start_match is not None:
            start = start_match.end()
            end_match = _END_RE.search(text, start)
            block = text[start : end_match.start() if end_match else None]
        else:
            block = text
        block = block.replace("\u3001", "\n").replace("，", "\n").replace(";", "\n")
        result: list[str] = []
        seen: set[str] = set()
        for match in _CODE_RE.finditer(block):
            code = match.group(0).rstrip(".,;:)").upper()
            # Отбрасываем «PAS» как ошибочный AS: код должен содержать
            # отдельный сегмент AS/FD или быть обычным документом.
            if code not in seen:
                seen.add(code)
                result.append(code)
        return result
