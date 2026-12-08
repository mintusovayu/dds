"""Native Office preview without Word/LibreOffice.

DOCX is converted to semantic HTML with mammoth; XLSX/XLSM is read with
openpyxl; legacy XLS is read with xlrd. The service returns a small,
renderer-neutral payload for the web layer.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLUMNS = 100



class OfficePreviewError(RuntimeError):
    """Native preview is unavailable or the file is unsupported."""


@dataclass
class NativePreview:
    kind: str
    provider: str
    html: str = ""
    sheets: list[dict[str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "provider": self.provider,
            "html": self.html,
            "sheets": self.sheets,
            "warnings": self.warnings,
        }


def _check_size(path: Path) -> None:
    if not path.is_file():
        raise NativePreviewError("native file not found")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise NativePreviewError("native file is too large")


_ALLOWED_TAGS = {
    "a", "b", "blockquote", "br", "code", "div", "em", "h1", "h2", "h3",
    "h4", "h5", "h6", "i", "img", "li", "ol", "p", "pre", "s", "span",
    "strong", "sub", "sup", "table", "tbody", "td", "th", "thead", "tr", "u", "ul",
}
_ALLOWED_ATTRS = {"colspan", "rowspan", "href", "src", "alt", "title"}
_VOID_TAGS = {"br", "img"}
_DROP_TAGS = {"script", "style", "iframe", "object", "embed", "svg", "math", "form", "input", "button", "link", "meta", "base"}


def _safe_href(value: str) -> str | None:
    parsed = urlsplit(value.strip())
    if parsed.scheme.lower() in {"http", "https", "mailto"}:
        return value.strip()
    return None


def _safe_src(value: str) -> str | None:
    value = value.strip()
    if re.match(r"^data:image/(?:png|jpeg|gif|webp);base64,", value, re.I):
        return value
    parsed = urlsplit(value)
    if parsed.scheme.lower() in {"http", "https"}:
        return value
    return None


class _Sanitizer(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip_depth = 0
        self._skip_tag = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth += 1
            return
        if tag in _DROP_TAGS:
            self._skip_depth = 1
            self._skip_tag = tag
            return
        if tag not in _ALLOWED_TAGS:
            return
        clean: list[tuple[str, str]] = []
        for name, value in attrs:
            name = name.lower()
            if name not in _ALLOWED_ATTRS or value is None:
                continue
            if name == "href":
                safe = _safe_href(value)
                if safe is None:
                    continue
                clean.append((name, safe))
            elif name == "src":
                safe = _safe_src(value)
                if safe is None:
                    continue
                clean.append((name, safe))
            elif name in {"colspan", "rowspan"}:
                if value.isdigit() and 1 <= int(value) <= 1000:
                    clean.append((name, value))
            else:
                clean.append((name, value))
        rendered = " ".join(f'{name}="{html.escape(value, quote=True)}"' for name, value in clean)
        self.parts.append("<" + tag + (" " + rendered if rendered else "") + ">")

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if self._skip_depth:
            if tag == self._skip_tag:
                self._skip_depth -= 1
            return
        if tag in _ALLOWED_TAGS and tag not in _VOID_TAGS:
            self.parts.append(f"</{tag}>")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if not self._skip_depth:
            self.handle_starttag(tag, attrs)
            if tag.lower() not in _VOID_TAGS:
                self.handle_endtag(tag)

    def handle_data(self, data: str) -> None:
        if not self._skip_depth:
            self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str) -> None:
        if not self._skip_depth:
            self.parts.append(html.escape(f"&{name};", quote=False))

    def handle_charref(self, name: str) -> None:
        if not self._skip_depth:
            self.parts.append(html.escape(f"&#{name};", quote=False))


def _sanitize(value: str) -> str:
    parser = _Sanitizer()
    parser.feed(value)
    parser.close()
    return "".join(parser.parts)


def _docx(path: Path) -> NativePreview:
    import mammoth

    with path.open("rb") as source:
        result = mammoth.convert_to_html(source)
    html_value = _sanitize(result.value)
    warnings = [message for message in (result.messages or []) if str(message)]
    return NativePreview("office_html", "mammoth-docx", html_value, warnings=warnings[:20])


def _xlsx(path: Path) -> NativePreview:
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=True)
    sheets: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        for worksheet in workbook.worksheets:
            rows = []
            for row_index, row in enumerate(worksheet.iter_rows(values_only=True), 1):
                if row_index > MAX_ROWS:
                    warnings.append("sheet truncated by row limit")
                    break
                cells = []
                for value in row[:MAX_COLUMNS]:
                    cells.append(
                        "<td>" + html.escape("" if value is None else str(value)) + "</td>"
                    )
                rows.append("<tr>" + "".join(cells) + "</tr>")
            sheets.append(
                {
                    "name": worksheet.title,
                    "html": "<table>" + "".join(rows) + "</table>",
                }
            )
    finally:
        workbook.close()
    return NativePreview("office_sheet", "openpyxl", sheets=sheets, warnings=warnings)


def _xls(path: Path) -> NativePreview:
    import xlrd

    workbook = xlrd.open_workbook(str(path), on_demand=True)
    sheets: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        for sheet in workbook.sheets():
            rows = []
            for row_index in range(min(sheet.nrows, MAX_ROWS)):
                cells = []
                for column in range(min(sheet.ncols, MAX_COLUMNS)):
                    value = sheet.cell_value(row_index, column)
                    cells.append(
                        "<td>" + html.escape("" if value is None else str(value)) + "</td>"
                    )
                rows.append("<tr>" + "".join(cells) + "</tr>")
            if sheet.nrows > MAX_ROWS:
                warnings.append("sheet truncated by row limit")
            sheets.append({"name": sheet.name, "html": "<table>" + "".join(rows) + "</table>"})
    finally:
        workbook.release_resources()
    return NativePreview("office_sheet", "xlrd", sheets=sheets, warnings=warnings)


class OfficePreviewService:
    """Read-only native preview dispatcher."""

    def read(self, path: str | Path) -> NativePreview:
        source = Path(path)
        _check_size(source)
        suffix = source.suffix.lower()
        if suffix == ".docx":
            return _docx(source)
        if suffix in {".xlsx", ".xlsm"}:
            return _xlsx(source)
        if suffix == ".xls":
            return _xls(source)
        if suffix == ".doc":
            raise NativePreviewError("legacy .doc preview is not supported")
        raise NativePreviewError(f"native preview is not supported: {suffix}")


# Compatibility aliases; new code should use OfficePreview*.
NativePreviewError = OfficePreviewError
NativePreviewService = OfficePreviewService
