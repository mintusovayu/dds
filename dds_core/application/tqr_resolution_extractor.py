"""Извлечение решений Заказчика и АН из текста TQR."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

_CUSTOMER_RE = re.compile(
    r"(customer\s+resolution(?:\s*/\s*решение\s+заказчика)?|"
    r"решение\s+заказчика)",
    re.IGNORECASE,
)
_AS_RE = re.compile(
    r"(as\s+resolution(?:\s*/\s*решение\s+ан)?|"
    r"решение\s+ан(?:торского\s+надзора)?)",
    re.IGNORECASE,
)
_END_RE = re.compile(
    r"(query\s+classification|классификация\s+запроса|"
    r"impact\s+on\s+other|влияние\s+на\s+другие|"
    r"introduction\s+of\s+changes|внесение\s+изменений)",
    re.IGNORECASE,
)
_FORM_LINE_RE = re.compile(
    r"^(name|фио|signature|подпись|job\s+title|должность|date|дата)\s*$",
    re.IGNORECASE,
)
_DATE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\d{4}\s*[./]\s*\d{1,2}\s*[./]\s*\d{1,2}"
    r"|\d{1,2}\s*[./]\s*\d{1,2}\s*[./]\s*\d{2,4}"
    r"|\d{1,2}\s+[А-Яа-яЁёA-Za-z]+\s+\d{4}(?:\s*г\.?)?"
    r")(?!\d)",
    re.IGNORECASE,
)
_POSITION_RE = re.compile(
    r"(специалист|инженер|гип|начальник|директор|author|supervision|engineer|"
    r"manager|architect|координатор|руководитель)",
    re.IGNORECASE,
)
_NAME_LINE_RE = re.compile(r"^[А-ЯЁA-Z][А-Яа-яЁёA-Za-z.'’\- ]{2,60}$")
_NOISE_RE = re.compile(
    r"^(comments?\s*/|комментари|ООО|АО\s|ПАО\s|ИНН\b|тел\.|\+7\b|"
    r"ARCTIC\s+CONSTRUCTION|Presnenskaya|info\.|www\.)",
    re.IGNORECASE,
)
_FORM_PREFIX_RE = re.compile(
    r"^(?:V\s+)?(?:□\s*)?(?:"
    r"Accepted\s*/\s*Принято|"
    r"Accepted\s+with(?:\s+comments?)?(?:\s*/\s*Принято\s+с\s+комментариями)?|"
    r"Rejected\s*/\s*Отклонено)\s*",
    re.IGNORECASE,
)
_CHECKBOX_LINE_RE = re.compile(
    r"^(accepted\s*/\s*принято|accepted\s+with(?:\s+comments?)?"
    r"(?:\s*/\s*принято\s+с\s+комментариями)?"
    r"|comments?\s*/\s*принято\s+с\s+комментариями"
    r"|rejected\s*/\s*отклонено|принято|принято\s+с\s+комментариями"
    r"|отклонено)$",
    re.IGNORECASE,
)
_DROP_PHRASES = (
    "digitally signed by",
    "customer resolution",
    "решение заказчика",
    "as resolution",
    "решение ан",
)


def _is_name_line(value: str) -> bool:
    normalized = unicodedata.normalize("NFKD", value)
    normalized = "".join(char for char in normalized if not unicodedata.combining(char))
    return bool(_NAME_LINE_RE.match(normalized.strip()))


class TqrResolutionExtractor:
    """Извлекает два обязательных решения TQR из страниц PDF."""

    def extract(self, pages: list[str]) -> dict[str, str | int | float]:
        """Возвращает customer/as решения и число использованных страниц."""
        text = "\n".join(page for page in pages if page)
        customer_match = _CUSTOMER_RE.search(text)
        as_match = _AS_RE.search(text)
        end_match = _END_RE.search(text)
        customer = ""
        as_resolution = ""
        used_pages = 0

        if customer_match is not None:
            customer_end = (
                as_match.start() if as_match else (end_match.start() if end_match else len(text))
            )
            customer = self._extract_section(text[customer_match.end() : customer_end])
            used_pages += 1
        if as_match is not None:
            as_end = (
                end_match.start()
                if end_match and end_match.start() > as_match.start()
                else len(text)
            )
            as_resolution = self._extract_section(text[as_match.end() : as_end])
            used_pages += 1

        return {
            "customer_resolution": customer,
            "as_resolution": as_resolution,
            "pages": used_pages,
            "confidence": 1.0 if customer or as_resolution else 0.0,
        }

    def extract_layout(
        self,
        pages_words: list[list[tuple[float, float, float, float, str]]],
    ) -> dict[str, str | int | float]:
        """Разбирает ответы по координатам слов, а не по порядку текста.

        Форма TQR — таблица: Customer-ответ находится в правой колонке
        между заголовками Customer и AS; AS-ответ — ниже своего
        заголовка. Порядок текстового слоя может быть обратным.
        """
        lines = _word_lines(pages_words)
        customer = self._extract_layout_customer(lines)
        as_resolution = self._extract_layout_as(lines)
        return {
            "customer_resolution": customer,
            "as_resolution": as_resolution,
            "pages": len(pages_words),
            "confidence": 1.0 if customer or as_resolution else 0.0,
        }

    @staticmethod
    def _extract_layout_customer(lines: list[_LayoutLine]) -> str:
        customer_index = next(
            (i for i, line in enumerate(lines) if _CUSTOMER_RE.search(line.text)),
            None,
        )
        if customer_index is None:
            return ""
        heading = lines[customer_index]
        as_heading = next(
            (
                line
                for line in lines[customer_index + 1 :]
                if line.page == heading.page and _AS_RE.search(line.text)
            ),
            None,
        )
        # Правая колонка начинается заметно правее heading/чекбоксов.
        left_boundary = heading.x0 + 80.0
        parts: list[str] = []
        for line in lines[customer_index + 1 :]:
            if line.page != heading.page:
                break
            if as_heading is not None and line.y0 >= as_heading.y0:
                break
            if line.y0 < heading.y1:
                continue
            if line.x1 < left_boundary:
                continue
            parts.append(line.text)
        return TqrResolutionExtractor._extract_section("\n".join(parts))

    @staticmethod
    def _extract_layout_as(lines: list[_LayoutLine]) -> str:
        as_index = next(
            (i for i, line in enumerate(lines) if _AS_RE.search(line.text)),
            None,
        )
        if as_index is None:
            return ""
        heading = lines[as_index]
        parts: list[str] = []
        for line in lines[as_index + 1 :]:
            # AS-блок ограничиваем страницей заголовка: следующая
            # страница часто является приложением/чертежом.
            if line.page != heading.page:
                break
            if line.y0 < heading.y1:
                continue
            if _CUSTOMER_RE.search(line.text) or _AS_RE.search(line.text):
                break
            if _END_RE.search(line.text):
                break
            parts.append(line.text)
        return TqrResolutionExtractor._extract_section("\n".join(parts))

    @staticmethod
    def looks_like_form_only(text: str) -> bool:
        """True, если текст состоит только из labels/чекбоксов формы."""
        meaningful = [line.strip() for line in (text or "").splitlines() if line.strip()]
        if not meaningful:
            return True
        for line in meaningful:
            if _FORM_LINE_RE.match(line) or _CHECKBOX_LINE_RE.match(line):
                continue
            if re.fullmatch(
                r"(name|signature|job\s+title|date)\s*/?",
                line,
                re.IGNORECASE,
            ):
                continue
            return False
        return True

    @classmethod
    def _extract_section(cls, block: str) -> str:
        """Оставляет ответ и подпись, отбрасывая приложения после даты."""
        lines = block.splitlines()
        signature_end = cls._find_signature_end(lines)
        if signature_end is not None:
            lines = lines[: signature_end + 1]
        return cls._clean("\n".join(lines))

    @classmethod
    def _find_signature_end(cls, lines: list[str]) -> int | None:
        """Ищет наиболее раннюю подпись: дата или должность+дата."""
        candidates: list[int] = []

        # 1. Дата с именем перед ней — основной вариант.
        for index, line in enumerate(lines):
            if not _DATE_RE.search(line):
                continue
            window = lines[max(0, index - 12) : index]
            if any(_is_name_line(item) for item in window):
                candidates.append(index)

        # 2. Повреждённая кодировка даты: должность + следующая
        # строка с цифрами (например, ``19͘ 12͘ ϮϬϮϱ``).
        for index, line in enumerate(lines):
            if not _POSITION_RE.search(line):
                continue
            window = lines[max(0, index - 8) : index]
            if not any(_is_name_line(item) for item in window):
                continue
            for next_index in range(index + 1, min(len(lines), index + 5)):
                candidate = lines[next_index].strip()
                if not candidate:
                    continue
                if _DATE_RE.search(candidate) or any(ch.isdigit() for ch in candidate):
                    candidates.append(next_index)
                    break

        return min(candidates) if candidates else None

    @staticmethod
    def _clean(block: str) -> str:
        lines: list[str] = []
        for raw_line in block.splitlines():
            line = raw_line.strip().replace("\uf0a8", "").replace("☐", "")
            # Управляющие/невидимые символы из PDF-слоя.
            line = (
                "".join(
                    char
                    for char in line
                    if char == "\t"
                    or (ord(char) >= 32 and unicodedata.category(char) not in {"Cc", "Cf", "Co"})
                )
                .replace("\u200b", "")
                .replace("\ufeff", "")
            )
            line = re.sub(r"^[□■▪◦]+\s*", "", line)
            if not line:
                if lines and lines[-1] != "":
                    lines.append("")
                continue
            line = re.sub(
                r"^(?:Name\s+Signature|ФИО\s+Подпись|"
                r"Job Title\s+Date|Должность\s+Дата)\s*",
                "",
                line,
                flags=re.IGNORECASE,
            ).strip()
            line = re.sub(r"^[^A-Za-zА-Яа-яЁё0-9]+", "", line).strip()
            line = _FORM_PREFIX_RE.sub("", line).strip()
            if not line:
                continue
            lowered = line.lower()
            if _FORM_LINE_RE.match(line) or _CHECKBOX_LINE_RE.match(line):
                continue
            if re.fullmatch(
                r"(name|signature|job\s+title|date)\s*/?",
                line,
                re.IGNORECASE,
            ):
                continue
            if _NOISE_RE.match(line):
                continue
            if re.fullmatch(r"[Xx]+", line.strip()):
                continue
            if not re.search(r"[A-Za-zА-Яа-яЁё0-9]", line):
                continue
            suspicious = sum(
                1
                for char in line
                if unicodedata.category(char) in {"Mn", "Co"}
                or 0x0370 <= ord(char) <= 0x03FF
                or 0x2C80 <= ord(char) <= 0x2CFF
            )
            if (
                suspicious / max(1, len(line)) > 0.25
                and not re.search(r"[А-Яа-яЁё]", line)
                and not any(char.isdigit() for char in line)
            ):
                continue
            if any(phrase in lowered for phrase in _DROP_PHRASES):
                continue
            lines.append(line)
        while lines and lines[-1] == "":
            lines.pop()
        return "\n".join(lines).strip()


def _line_text(words: list[tuple[float, float, float, float, str]]) -> str:
    return " ".join(word[4] for word in words)


@dataclass
class _LayoutLine:
    page: int
    y0: float
    y1: float
    x0: float
    x1: float
    text: str


def _word_lines(
    pages_words: list[list[tuple[float, float, float, float, str]]],
) -> list[_LayoutLine]:
    result: list[_LayoutLine] = []
    for page_index, words in enumerate(pages_words):
        ordered = sorted(words, key=lambda word: (word[1], word[0]))
        current: list[tuple[float, float, float, float, str]] = []
        current_y: float | None = None
        for word in ordered:
            if current_y is None or abs(word[1] - current_y) <= 3.0:
                current.append(word)
                current_y = word[1] if current_y is None else current_y
                continue
            result.append(
                _LayoutLine(
                    page_index,
                    min(item[1] for item in current),
                    max(item[3] for item in current),
                    min(item[0] for item in current),
                    max(item[2] for item in current),
                    _line_text(sorted(current, key=lambda item: item[0])),
                )
            )
            current = [word]
            current_y = word[1]
        if current:
            result.append(
                _LayoutLine(
                    page_index,
                    min(item[1] for item in current),
                    max(item[3] for item in current),
                    min(item[0] for item in current),
                    max(item[2] for item in current),
                    _line_text(sorted(current, key=lambda item: item[0])),
                )
            )
    return result
