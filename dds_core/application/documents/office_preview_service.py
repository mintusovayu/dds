"""Native Office preview without Word/LibreOffice.

DOCX is converted to semantic HTML with mammoth; XLSX/XLSM is read with
openpyxl; legacy XLS is read with xlrd. The service returns a small,
renderer-neutral payload for the web layer.
"""

from __future__ import annotations

import base64
import html
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

MAX_FILE_BYTES = 256 * 1024 * 1024
LARGE_DOCX_TEXT_BYTES = 64 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_ZIP_ENTRIES = 1000
MAX_COMPRESSION_RATIO = 100
MAX_HTML_BYTES = 8 * 1024 * 1024
MAX_CELL_CHARS = 4096
MAX_SHEETS = 50
MAX_ROWS = 2000
MAX_COLUMNS = 500
_OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"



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
        raise OfficePreviewError("native file not found")
    if path.stat().st_size > MAX_FILE_BYTES:
        raise OfficePreviewError("native file is too large")


def _preflight_ooxml(path: Path) -> None:
    """Reject OOXML zip bombs and malformed containers before parsing."""
    if path.suffix.lower() not in {".docx", ".xlsx", ".xlsm"}:
        return
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
    except (OSError, zipfile.BadZipFile) as exc:
        raise OfficePreviewError("native file is not a valid OOXML container") from exc
    if len(infos) > MAX_ZIP_ENTRIES:
        raise OfficePreviewError("OOXML container has too many entries")
    total = 0
    compressed_total = 0
    for info in infos:
        name = info.filename.replace("\\", "/")
        if info.flag_bits & 0x1:
            raise OfficePreviewError("encrypted OOXML container is not supported")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise OfficePreviewError("OOXML container contains a symlink")
        if name.startswith("../") or "/../" in name or name.startswith("/"):
            raise OfficePreviewError("unsafe OOXML entry name")
        size = max(0, int(info.file_size))
        compressed = max(0, int(info.compress_size))
        if size and size > max(1, compressed) * MAX_COMPRESSION_RATIO:
            raise OfficePreviewError("OOXML compression ratio is too large")
        total += size
        compressed_total += compressed
        if total > MAX_UNCOMPRESSED_BYTES:
            raise OfficePreviewError("OOXML container is too large")
    if compressed_total and total > compressed_total * MAX_COMPRESSION_RATIO:
        raise OfficePreviewError("OOXML compression ratio is too large")


def _check_legacy_xls(path: Path) -> None:
    try:
        with path.open("rb") as stream:
            header = stream.read(8)
    except OSError as exc:
        raise OfficePreviewError("native file cannot be read") from exc
    if header != _OLE_MAGIC:
        raise OfficePreviewError("native file is not a valid XLS container")


def _xml_text(value: bytes) -> str:
    try:
        root = ET.fromstring(value)
    except ET.ParseError:
        return ""
    return " ".join("".join(root.itertext()).split())


_PAGE_BREAK_MARKER = "__DDS_PAGE_BREAK__"


def _docx_with_page_markers(path: Path) -> Path | None:
    """Create a temporary copy with page breaks replaced by text markers."""
    import tempfile

    try:
        with zipfile.ZipFile(path) as source:
            document = source.read("word/document.xml")
            if b'w:type="page"' not in document:
                return None
            replacement = (
                '<w:p><w:r><w:t>' + _PAGE_BREAK_MARKER + "</w:t></w:r></w:p>"
            ).encode()
            updated = re.sub(rb'<w:br[^>]*w:type="page"[^>]*/>', replacement, document)
            if updated == document:
                return None
            directory = Path(tempfile.mkdtemp(prefix="dds-docx-"))
            target = directory / "preview.docx"
            with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as out:
                for info in source.infolist():
                    data = updated if info.filename == "word/document.xml" else source.read(info)
                    out.writestr(info, data)
            return target
    except (OSError, KeyError, zipfile.BadZipFile):
        return None


def _with_toc(value: str) -> str:
    """Add a simple contents block derived from rendered headings."""
    pattern = re.compile(r"<h([1-6])>(.*?)</h\1>", re.S | re.I)
    items: list[str] = []
    counter = 0

    def _rewrite(match: re.Match[str]) -> str:
        nonlocal counter
        counter += 1
        level = int(match.group(1))
        label = re.sub(r"<[^>]+>", "", match.group(2)).strip()
        anchor = f"office-heading-{counter}"
        items.append(
            f'<li class="office-toc-level-{level}"><a href="#{anchor}">{html.escape(label)}</a></li>'
        )
        return f'<h{level} id="{anchor}">{match.group(2)}</h{level}>'

    body = pattern.sub(_rewrite, value)
    if not items:
        return value
    return (
        '<nav class="office-docx-toc"><h4>Contents</h4><ul>'
        + "".join(items)
        + "</ul></nav>"
        + body
    )


def _chart_values(worksheet: Any, reference: str) -> list[float]:
    import re

    from openpyxl.utils.cell import range_boundaries

    match = re.search(r"!\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)", reference or "")
    if not match:
        return []
    try:
        min_col, min_row, max_col, max_row = range_boundaries(
            f"{match.group(1)}{match.group(2)}:{match.group(3)}{match.group(4)}"
        )
    except ValueError:
        return []
    values: list[float] = []
    for row in range(min_row, max_row + 1):
        for col in range(min_col, max_col + 1):
            value = worksheet.cell(row=row, column=col).value
            if isinstance(value, (int, float)):
                values.append(float(value))
    return values


def _chart_svg(worksheet: Any, chart: Any, title: str) -> str:
    series = []
    for item in list(getattr(chart, "series", []))[:3]:
        reference = ""
        try:
            reference = item.val.numRef.f or ""
        except AttributeError:
            reference = ""
        values = _chart_values(worksheet, reference)
        if values:
            series.append(values)
    if not series:
        return ""
    width, height = 520, 220
    left, top, bottom = 36, 18, 28
    maximum = max(max(values) for values in series) or 1
    count = max(len(values) for values in series)
    group = (width - left - 20) / max(1, count)
    bar = group / (len(series) + 0.6)
    colors = ("#3B82F6", "#22C55E", "#F59E0B")
    parts = [
        f'<svg class="office-chart-svg" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{html.escape(title or "chart")}">',
        f'<line x1="{left}" y1="{height - bottom}" x2="{width - 12}" y2="{height - bottom}" stroke="#64748b"/>',
        f'<line x1="{left}" y1="{top}" x2="{left}" y2="{height - bottom}" stroke="#64748b"/>',
    ]
    for index, values in enumerate(series):
        for position, value in enumerate(values):
            bar_height = max(1.0, (height - top - bottom) * value / maximum)
            x = left + position * group + 8 + index * bar
            y = height - bottom - bar_height
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{max(1, bar - 2):.1f}" '
                f'height="{bar_height:.1f}" fill="{colors[index]}"/>'
            )
    parts.append("</svg>")
    return "".join(parts)


def _docx_layout(path: Path) -> tuple[str, str]:
    """Return a page-width wrapper from the first section properties."""
    try:
        with zipfile.ZipFile(path) as archive:
            root = ET.fromstring(archive.read("word/document.xml"))
    except (OSError, KeyError, ET.ParseError, zipfile.BadZipFile):
        return "", ""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    size = root.find(f".//{ns}pgSz")
    if size is None:
        return "", ""
    try:
        width = int(size.get(f"{ns}w", "0")) // 15
    except ValueError:
        return "", ""
    if width <= 0:
        return "", ""
    margins = root.find(f".//{ns}pgMar")
    padding = "0"
    if margins is not None:
        values = []
        for key in ("top", "right", "bottom", "left"):
            try:
                values.append(str(max(0, int(margins.get(f"{ns}{key}", "0")) // 15)))
            except ValueError:
                values.append("0")
        padding = " ".join(values)
    return (
        f'<div class="office-docx-page" style="max-width:{width}px;padding:{padding}px">',
        "</div>",
    )


def _docx_extras(path: Path) -> tuple[str, str]:
    """Extract headers, footers and notes that mammoth does not expose."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            headers = [
                _xml_text(archive.read(name))
                for name in sorted(names)
                if re.fullmatch(r"word/header\d+\.xml", name)
            ]
            footers = [
                _xml_text(archive.read(name))
                for name in sorted(names)
                if re.fullmatch(r"word/footer\d+\.xml", name)
            ]
            notes = [
                _xml_text(archive.read(name))
                for name in ("word/footnotes.xml", "word/endnotes.xml")
                if name in names
            ]
            textboxes: list[str] = []
            try:
                document = ET.fromstring(archive.read("word/document.xml"))
                vml = "{urn:schemas-microsoft-com:vml}"
                for textbox in document.iter(f"{vml}textbox"):
                    text = " ".join("".join(textbox.itertext()).split())
                    if text:
                        textboxes.append(text)
            except (KeyError, ET.ParseError):
                textboxes = []
            comments: list[str] = []
            if "word/comments.xml" in names:
                try:
                    root = ET.fromstring(archive.read("word/comments.xml"))
                    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
                    for comment in root.iter(f"{ns}comment"):
                        text = " ".join("".join(comment.itertext()).split())
                        author = comment.get(f"{ns}author", "")
                        if text:
                            comments.append(
                                f"<p><strong>{html.escape(author)}</strong>: {html.escape(text)}</p>"
                            )
                except ET.ParseError:
                    comments = []
    except (OSError, KeyError, zipfile.BadZipFile):
        return "", ""
    headers = list(dict.fromkeys(text for text in headers if text))
    footers = list(dict.fromkeys(text for text in footers if text))
    notes = list(dict.fromkeys(text for text in notes if text))
    head = "".join(
        f'<section class="office-docx-extra office-docx-header"><p>{html.escape(text)}</p></section>'
        for text in headers
    )
    foot = "".join(
        f'<section class="office-docx-extra office-docx-footer"><p>{html.escape(text)}</p></section>'
        for text in [*notes, *footers]
    )
    if textboxes:
        head += "".join(
            f'<section class="office-docx-textbox"><p>{html.escape(text)}</p></section>'
            for text in textboxes
        )
    if comments:
        foot += '<section class="office-docx-comments"><h4>Comments</h4>' + "".join(comments) + "</section>"
    return head, foot


def _cap_html(value: str) -> str:
    if len(value.encode("utf-8")) <= MAX_HTML_BYTES:
        return value
    raise OfficePreviewError(
        "native preview is too large; download the original file"
    )


def _cell(value: object) -> str:
    text = "" if value is None else str(value)
    if len(text) > MAX_CELL_CHARS:
        text = text[:MAX_CELL_CHARS] + "…"
    return html.escape(text)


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


def _docx_text_preview(path: Path, warnings: list[str]) -> NativePreview:
    """Bounded text/table fallback for large DOCX without media inflation."""
    from docx import Document

    document = Document(str(path))
    parts: list[str] = []
    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        if text:
            parts.append("<p>" + html.escape(text) + "</p>")
    for table in document.tables:
        rows = []
        for row in table.rows:
            rows.append(
                "<tr>"
                + "".join("<td>" + _cell(cell.text) + "</td>" for cell in row.cells)
                + "</tr>"
            )
        parts.append("<table>" + "".join(rows) + "</table>")
    warnings.append("large DOCX: text/tables only, images omitted")
    return NativePreview(
        "office_html",
        "python-docx-text",
        _cap_html("".join(parts)),
        warnings=warnings[:20],
    )


def _docx(path: Path) -> NativePreview:
    import mammoth

    _preflight_ooxml(path)
    if path.stat().st_size > LARGE_DOCX_TEXT_BYTES:
        return _docx_text_preview(path, warnings=[])
    marked = _docx_with_page_markers(path)
    source_path = marked or path
    try:
        with source_path.open("rb") as source:
            result = mammoth.convert_to_html(source)
    finally:
        if marked is not None:
            import shutil

            shutil.rmtree(marked.parent, ignore_errors=True)
    warnings = [message for message in (result.messages or []) if str(message)]
    head, foot = _docx_extras(path)
    page_open, page_close = _docx_layout(path)
    body = _sanitize(result.value).replace(
        _PAGE_BREAK_MARKER, '<hr class="office-page-break">'
    )
    html_value = _cap_html(
        head + page_open + _with_toc(body) + page_close + foot
    )
    return NativePreview("office_html", "mammoth-docx", html_value, warnings=warnings[:20])


def _xlsx(path: Path) -> NativePreview:
    _preflight_ooxml(path)
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=False, data_only=True)
    formula_workbook = (
        load_workbook(path, read_only=False, data_only=False)
        if path.stat().st_size <= 8 * 1024 * 1024
        else None
    )
    sheets: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        for worksheet in workbook.worksheets[:MAX_SHEETS]:
            if worksheet.sheet_state != "visible":
                warnings.append(f"hidden sheet skipped: {worksheet.title}")
                continue
            freeze_row = 0
            freeze_col = 0
            if worksheet.freeze_panes:
                from openpyxl.utils import coordinate_to_tuple

                freeze_row, freeze_col = coordinate_to_tuple(worksheet.freeze_panes)
                freeze_row -= 1
                freeze_col -= 1
            max_col = min(worksheet.max_column or 0, MAX_COLUMNS)
            if (worksheet.max_column or 0) > MAX_COLUMNS:
                warnings.append("sheet truncated by column limit")
            from openpyxl.utils import get_column_letter

            colgroup = "<colgroup>" + "".join(
                f'<col style="width:{(worksheet.column_dimensions[get_column_letter(c)].width or 8) * 7:.0f}px">'
                for c in range(1, max_col + 1)
            ) + "</colgroup>"
            merged = {}
            for cell_range in worksheet.merged_cells.ranges:
                merged[(cell_range.min_row, cell_range.min_col)] = (
                    max(1, cell_range.max_row - cell_range.min_row + 1),
                    max(1, cell_range.max_col - cell_range.min_col + 1),
                )
            covered = set()
            for (row, col), (rowspan, colspan) in merged.items():
                for rr in range(row, row + rowspan):
                    for cc in range(col, col + colspan):
                        if (rr, cc) != (row, col):
                            covered.add((rr, cc))
            rows = []
            for row_index, row in enumerate(worksheet.iter_rows(), 1):
                if row_index > MAX_ROWS:
                    warnings.append("sheet truncated by row limit")
                    break
                cells = []
                for column, cell in enumerate(row[:MAX_COLUMNS], 1):
                    if (row_index, column) in covered:
                        continue
                    value = cell.value
                    formula = False
                    if value is None and formula_workbook is not None:
                        raw = formula_workbook[worksheet.title][cell.coordinate].value
                        if isinstance(raw, str) and raw.startswith("="):
                            value = raw
                            formula = True
                            if "formulas shown without cached values" not in warnings:
                                warnings.append("formulas shown without cached values")
                    style = []
                    fill = getattr(cell.fill, "fgColor", None)
                    color = str(getattr(fill, "rgb", "") or "")
                    if getattr(cell.fill, "patternType", None) == "solid" and color and color != "00000000":
                        style.append(f"background-color:#{color[-6:].lower()}")
                    font_color = str(getattr(getattr(cell.font, "color", None), "rgb", "") or "")
                    if font_color and font_color != "00000000":
                        style.append(f"color:#{font_color[-6:].lower()}")
                    if getattr(cell.font, "bold", False):
                        style.append("font-weight:bold")
                    if getattr(cell.font, "italic", False):
                        style.append("font-style:italic")
                    if cell.is_date and hasattr(value, "isoformat"):
                        value = value.isoformat()[:10]
                    elif isinstance(value, (int, float)):
                        number_format = str(cell.number_format or "")
                        if "%" in number_format:
                            value = f"{value * 100:g}%"
                        elif number_format in {"0.00", "#,##0.00"}:
                            value = f"{value:,.2f}"
                    style_attr = f' style="{";".join(style)}"' if style else ""
                    span = merged.get((row_index, column))
                    attrs = ""
                    if span:
                        attrs = f' colspan="{span[1]}" rowspan="{span[0]}"'
                    classes = []
                    if column <= freeze_col:
                        classes.append("office-freeze-col")
                    if classes:
                        attrs += f' class="{" ".join(classes)}"'
                    if formula:
                        if ' class="' in attrs:
                            attrs = attrs.replace('class="', 'class="office-formula ', 1)
                        else:
                            attrs += ' class="office-formula"'
                    cells.append("<td" + attrs + style_attr + ">" + _cell(value) + "</td>")
                height = worksheet.row_dimensions[row_index].height
                height_attr = f' style="height:{height}pt"' if height else ""
                if (row_index, 1) in covered:
                    continue
                row_class = ' class="office-freeze-row"' if row_index <= freeze_row else ""
                rows.append(
                    "<tr" + row_class + height_attr + ">" + "".join(cells) + "</tr>"
                )
            gallery = []
            image_bytes = 0
            for image in list(getattr(worksheet, "_images", []))[:20]:
                try:
                    data = image._data()
                except Exception:
                    continue
                if len(data) > 2 * 1024 * 1024 or image_bytes + len(data) > 8 * 1024 * 1024:
                    warnings.append("sheet image skipped by size limit")
                    continue
                image_bytes += len(data)
                encoded = base64.b64encode(data).decode("ascii")
                gallery.append(
                    f'<img class="office-sheet-image" src="data:image/png;base64,{encoded}"'
                    f' alt="{html.escape(worksheet.title)}">'
                )
            chart_sections = []
            for chart in list(getattr(worksheet, "_charts", []))[:10]:
                title = ""
                try:
                    title = "".join(chart.title.tx.rich.p[0].r[0].t) if chart.title else ""
                except (AttributeError, IndexError, TypeError):
                    title = ""
                names = []
                for series in list(getattr(chart, "series", []))[:20]:
                    try:
                        names.append(str(series.tx.strRef.f or ""))
                    except AttributeError:
                        names.append("")
                chart_sections.append(
                    '<section class="office-sheet-chart"><h4>Chart</h4>'
                    f"<p>{html.escape(title)}</p>"
                    + _chart_svg(worksheet, chart, title)
                    + "<ul>"
                    + "".join(f"<li>{html.escape(name)}</li>" for name in names if name)
                    + "</ul></section>"
                )
            if chart_sections:
                warnings.append("sheet charts rendered as SVG approximations")
            if gallery:
                warnings.append("sheet images shown after table")
            sheet_html = _cap_html(
                colgroup
                + "<table>"
                + "".join(rows)
                + "</table>"
                + "".join(gallery)
                + "".join(chart_sections)
            )
            sheets.append({"name": worksheet.title, "html": sheet_html})
    finally:
        workbook.close()
        if formula_workbook is not None:
            formula_workbook.close()
    return NativePreview("office_sheet", "openpyxl", sheets=sheets, warnings=warnings)


def _xls(path: Path) -> NativePreview:
    _check_legacy_xls(path)
    import xlrd

    workbook = xlrd.open_workbook(str(path), on_demand=True, formatting_info=True)
    sheets: list[dict[str, str]] = []
    warnings: list[str] = []
    try:
        for sheet in workbook.sheets()[:MAX_SHEETS]:
            merged = {}
            for rlo, rhi, clo, chi in getattr(sheet, "merged_cells", []):
                merged[(rlo + 1, clo + 1)] = (rhi - rlo, chi - clo)
            covered = set()
            for (row, col), (rowspan, colspan) in merged.items():
                for rr in range(row, row + rowspan):
                    for cc in range(col, col + colspan):
                        if (rr, cc) != (row, col):
                            covered.add((rr, cc))
            rows = []
            for row_index in range(min(sheet.nrows, MAX_ROWS)):
                cells = []
                for column in range(min(sheet.ncols, MAX_COLUMNS)):
                    if (row_index + 1, column + 1) in covered:
                        continue
                    value = sheet.cell_value(row_index, column)
                    cell_type = sheet.cell_type(row_index, column)
                    if cell_type == xlrd.XL_CELL_DATE:
                        value = xlrd.xldate.xldate_as_datetime(value, workbook.datemode).date().isoformat()
                    span = merged.get((row_index + 1, column + 1))
                    attrs = ""
                    if span:
                        attrs = f' colspan="{span[1]}" rowspan="{span[0]}"'
                    cells.append("<td" + attrs + ">" + _cell(value) + "</td>")
                rows.append("<tr>" + "".join(cells) + "</tr>")
            if sheet.nrows > MAX_ROWS:
                warnings.append("sheet truncated by row limit")
            sheet_html = _cap_html("<table>" + "".join(rows) + "</table>")
            sheets.append({"name": sheet.name, "html": sheet_html})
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
            raise OfficePreviewError("legacy .doc preview is not supported")
        raise OfficePreviewError(f"native preview is not supported: {suffix}")
