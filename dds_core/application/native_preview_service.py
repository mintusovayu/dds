"""Native Office preview without Word/LibreOffice.

DOCX is converted to semantic HTML with mammoth; XLSX/XLSM is read with
openpyxl; legacy XLS is read with xlrd. The service returns a small,
renderer-neutral payload for the web layer.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

MAX_FILE_BYTES = 64 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLUMNS = 100

_SCRIPT_RE = re.compile(r"<(script|style|iframe|object|embed)\b[^>]*>.*?</\1>", re.I | re.S)
_EVENT_RE = re.compile(r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*')", re.I)


class NativePreviewError(RuntimeError):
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


def _sanitize(value: str) -> str:
    value = _SCRIPT_RE.sub("", value)
    return _EVENT_RE.sub("", value)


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


class NativePreviewService:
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
