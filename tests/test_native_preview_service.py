"""Native preview: DOCX/XLSX/XLS and API envelope."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_core.application.documents.office_preview_service import (
    OfficePreviewError,
    OfficePreviewService,
)


def _docx(path: Path) -> Path:
    from docx import Document

    document = Document()
    document.add_heading("Схема", level=1)
    document.add_paragraph("Насос НАСОС-1")
    table = document.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "Поз."
    table.cell(1, 0).text = "1"
    document.save(path)
    return path


def _xlsx(path: Path) -> Path:
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Кабели"
    sheet.append(["Марка", "Длина"])
    sheet.append(["ВВГ", 12])
    workbook.create_sheet("Второй").append(["x"])
    workbook.save(path)
    return path


def _xls(path: Path) -> Path:
    import xlwt

    workbook = xlwt.Workbook()
    sheet = workbook.add_sheet("Лист1")
    sheet.write(0, 0, "Поз.")
    sheet.write(1, 0, "1")
    workbook.save(str(path))
    return path


def test_docx_to_semantic_html(tmp_path: Path) -> None:
    preview = OfficePreviewService().read(_docx(tmp_path / "a.docx"))
    assert preview.kind == "office_html"
    assert preview.provider == "mammoth-docx"
    assert "Схема" in preview.html
    assert "НАСОС-1" in preview.html
    assert "<table" in preview.html


def test_xlsx_sheets_and_values(tmp_path: Path) -> None:
    preview = OfficePreviewService().read(_xlsx(tmp_path / "a.xlsx"))
    assert preview.kind == "office_sheet"
    assert [sheet["name"] for sheet in preview.sheets] == ["Кабели", "Второй"]
    assert "ВВГ" in preview.sheets[0]["html"]


def test_xls_legacy_reader(tmp_path: Path) -> None:
    preview = OfficePreviewService().read(_xls(tmp_path / "a.xls"))
    assert preview.provider == "xlrd"
    assert "Поз." in preview.sheets[0]["html"]


def test_legacy_doc_is_unsupported(tmp_path: Path) -> None:
    path = tmp_path / "a.doc"
    path.write_bytes(b"OLE")
    with pytest.raises(OfficePreviewError, match=r"\.doc"):
        OfficePreviewService().read(path)


def test_size_limit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "a.xlsx"
    path.write_bytes(b"x")
    monkeypatch.setattr("dds_core.application.documents.office_preview_service.MAX_FILE_BYTES", 0)
    with pytest.raises(OfficePreviewError, match="too large"):
        OfficePreviewService().read(path)


def test_native_preview_route(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from dds_web.routers.documents import native_document_preview

    path = _xlsx(tmp_path / "route.xlsx")
    repository = SimpleNamespace(for_doc=lambda _doc_id: ("doc", path.name))
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        native_file_repository=repository,
        editable_file_repository=None,
        office_pdf_service=None,
        preview_executor=None,
        api_executor=None,
        event_bus=None,
    )
    payload = asyncio.run(native_document_preview("doc", deps=deps))
    assert payload["kind"] == "office_sheet"
    assert payload["provider"] == "openpyxl"


def test_sanitizer_blocks_javascript_links_and_scripts() -> None:
    from dds_core.application.documents.office_preview_service import _sanitize

    value = (
        '<p>ok</p><a href="javascript:alert(1)">bad</a>'
        '<script>alert(1)</script><img src="javascript:alert(1)">'
        '<a href="https://example.com/a">safe</a>'
    )
    result = _sanitize(value)
    assert "javascript:" not in result
    assert "<script" not in result
    assert 'href="https://example.com/a"' in result
    assert "ok" in result
    assert "bad" in result


def test_native_files_endpoint_exposes_editable_variants(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from dds_web.routers.documents import native_document_files

    class _Repo:
        def list_for_doc(self, doc_id):
            return [
                {
                    "id": 1,
                    "doc_id": doc_id,
                    "file_name": "a_NATIVE.dwg",
                    "extension": ".dwg",
                    "is_primary": True,
                },
                {
                    "id": 2,
                    "doc_id": doc_id,
                    "file_name": "a_NATIVE.docx",
                    "extension": ".docx",
                    "is_primary": False,
                },
            ]

    deps = SimpleNamespace(rd_directory=str(tmp_path), editable_file_repository=_Repo())
    payload = asyncio.run(native_document_files("d", deps=deps))
    assert [item["extension"] for item in payload["files"]] == [".dwg", ".docx"]


def test_docx_editable_is_available_when_primary_is_dwg(tmp_path: Path) -> None:
    import asyncio
    from types import SimpleNamespace

    from dds_web.routers.documents import native_document_preview

    docx_path = _docx(tmp_path / "a_NATIVE.docx")
    (tmp_path / "a_NATIVE.dwg").write_bytes(b"dwg")

    class _Repo:
        def list_for_doc(self, doc_id):
            return [
                {
                    "id": 1,
                    "doc_id": doc_id,
                    "file_path": "a_NATIVE.dwg",
                    "file_name": "a_NATIVE.dwg",
                    "extension": ".dwg",
                    "is_primary": True,
                },
                {
                    "id": 2,
                    "doc_id": doc_id,
                    "file_path": docx_path.name,
                    "file_name": docx_path.name,
                    "extension": ".docx",
                    "is_primary": False,
                },
            ]

    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=_Repo(),
        native_file_repository=SimpleNamespace(for_doc=lambda _id: ("d", "a_NATIVE.dwg")),
        office_pdf_service=None,
        preview_executor=None,
        api_executor=None,
        event_bus=None,
    )
    payload = asyncio.run(native_document_preview("d", file_id=2, deps=deps))
    assert payload["kind"] == "office_html"
    assert "НАСОС-1" in payload["html"]


def test_docx_rejects_ooxml_zip_bomb(tmp_path: Path) -> None:
    import zipfile

    path = tmp_path / "bomb.docx"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", b"<Types/>")
        archive.writestr("word/document.xml", b"\0" * (2 * 1024 * 1024))
    with pytest.raises(OfficePreviewError, match="ratio"):
        OfficePreviewService().read(path)


def test_docx_rejects_too_many_ooxml_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zipfile

    monkeypatch.setattr("dds_core.application.documents.office_preview_service.MAX_ZIP_ENTRIES", 2)
    path = tmp_path / "many.docx"
    with zipfile.ZipFile(path, "w") as archive:
        for index in range(3):
            archive.writestr(f"part{index}.xml", b"<x/>")
    with pytest.raises(OfficePreviewError, match="too many"):
        OfficePreviewService().read(path)


def test_docx_rejects_unsafe_ooxml_name(tmp_path: Path) -> None:
    import zipfile

    path = tmp_path / "unsafe.docx"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("../evil.xml", b"<x/>")
    with pytest.raises(OfficePreviewError, match="unsafe"):
        OfficePreviewService().read(path)


def test_xls_rejects_non_ole_header(tmp_path: Path) -> None:
    path = tmp_path / "fake.xls"
    path.write_bytes(b"not an OLE file")
    with pytest.raises(OfficePreviewError, match="XLS"):
        OfficePreviewService().read(path)


def test_docx_extracts_header_and_footer(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "header.docx"
    document = Document()
    section = document.sections[0]
    section.header.paragraphs[0].text = "HEADER-TEXT"
    section.footer.paragraphs[0].text = "FOOTER-TEXT"
    document.add_paragraph("BODY-TEXT")
    document.save(path)
    preview = OfficePreviewService().read(path)
    assert "HEADER-TEXT" in preview.html
    assert "FOOTER-TEXT" in preview.html
    assert "BODY-TEXT" in preview.html


def test_xlsx_merged_cells_are_preserved(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "merged.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "MERGED"
    ws.merge_cells("A1:B2")
    wb.save(path)
    preview = OfficePreviewService().read(path)
    assert 'colspan="2"' in preview.sheets[0]["html"]
    assert 'rowspan="2"' in preview.sheets[0]["html"]


def test_xlsx_widths_heights_and_hidden_sheets(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "layout.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "A"
    ws.column_dimensions["A"].width = 30
    ws.row_dimensions[1].height = 25
    hidden = wb.create_sheet("Hidden")
    hidden.sheet_state = "hidden"
    wb.save(path)
    preview = OfficePreviewService().read(path)
    assert "colgroup" in preview.sheets[0]["html"]
    assert "height:25" in preview.sheets[0]["html"]
    assert any("hidden sheet" in warning for warning in preview.warnings)


def test_xls_merged_and_date_cells(tmp_path: Path) -> None:
    import datetime

    import xlwt

    path = tmp_path / "legacy.xls"
    wb = xlwt.Workbook()
    ws = wb.add_sheet("Лист1")
    ws.write_merge(0, 1, 0, 1, "MERGED")
    ws.write(2, 0, datetime.date(2026, 12, 9), xlwt.easyxf(num_format_str="YYYY-MM-DD"))
    wb.save(str(path))
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert 'colspan="2"' in html
    assert 'rowspan="2"' in html
    assert "2026-12-09" in html


def test_oversized_html_is_not_silently_truncated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from docx import Document

    path = tmp_path / "large.docx"
    document = Document()
    document.add_paragraph("x" * 1000)
    document.save(path)
    monkeypatch.setattr("dds_core.application.documents.office_preview_service.MAX_HTML_BYTES", 100)
    with pytest.raises(OfficePreviewError, match="too large"):
        OfficePreviewService().read(path)


def test_large_docx_uses_bounded_text_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from docx import Document

    path = tmp_path / "large.docx"
    document = Document()
    document.add_paragraph("LARGE-BODY")
    document.save(path)
    monkeypatch.setattr(
        "dds_core.application.documents.office_preview_service.LARGE_DOCX_TEXT_BYTES", 1
    )
    preview = OfficePreviewService().read(path)
    assert preview.provider == "python-docx-text"
    assert "LARGE-BODY" in preview.html
    assert any("images omitted" in warning for warning in preview.warnings)


def test_xlsx_cell_colors_are_preserved(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    path = tmp_path / "style.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "COLOR"
    ws["A1"].fill = PatternFill("solid", fgColor="FFCC00")
    ws["A1"].font = Font(bold=True, color="FF0000")
    wb.save(path)
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert "background-color:#ffcc00" in html
    assert "color:#ff0000" in html
    assert "font-weight:bold" in html


def test_xlsx_images_are_rendered(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.drawing.image import Image as XLImage
    from PIL import Image

    image_path = tmp_path / "pic.png"
    Image.new("RGB", (4, 4), "red").save(image_path)
    path = tmp_path / "image.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "IMAGE"
    ws.add_image(XLImage(str(image_path)), "C3")
    wb.save(path)
    preview = OfficePreviewService().read(path)
    assert 'class="office-sheet-image"' in preview.sheets[0]["html"]


def test_docx_page_width_and_comments(tmp_path: Path) -> None:
    import zipfile

    from docx import Document

    path = tmp_path / "layout.docx"
    document = Document()
    document.add_paragraph("BODY")
    document.save(path)
    with zipfile.ZipFile(path, "a") as archive:
        archive.writestr(
            "word/comments.xml",
            '<w:comments xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:comment w:id="0" w:author="Reviewer"><w:p><w:r><w:t>COMMENT-TEXT</w:t></w:r></w:p>'
            "</w:comment></w:comments>",
        )
    preview = OfficePreviewService().read(path)
    assert "office-docx-page" in preview.html
    assert "padding:" in preview.html
    assert "COMMENT-TEXT" in preview.html
    assert "Reviewer" in preview.html


def test_docx_generates_toc_from_headings(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "toc.docx"
    document = Document()
    document.add_heading("SECTION-ONE", level=1)
    document.add_paragraph("BODY")
    document.save(path)
    preview = OfficePreviewService().read(path)
    assert "office-docx-toc" in preview.html
    assert "SECTION-ONE" in preview.html
    assert "office-heading-1" in preview.html


def test_xlsx_freeze_panes_marked(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "freeze.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = "HEADER"
    ws["B2"] = "VALUE"
    ws.freeze_panes = "B2"
    wb.save(path)
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert "office-freeze-row" in html
    assert "office-freeze-col" in html


def test_xlsx_formula_without_cache_is_visible(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "formula.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = 2
    ws["A2"] = 3
    ws["A3"] = "=SUM(A1:A2)"
    wb.save(path)
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert "=SUM(A1:A2)" in html
    assert "office-formula" in html
    assert any("without cached" in warning for warning in preview.warnings)


def test_docx_vml_textbox_is_rendered(tmp_path: Path) -> None:
    from docx import Document
    from docx.oxml import parse_xml

    path = tmp_path / "vml.docx"
    document = Document()
    paragraph = document.add_paragraph("BODY")
    paragraph._p.append(
        parse_xml(
            '<w:pict xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
            ' xmlns:v="urn:schemas-microsoft-com:vml">'
            "<v:shape><v:textbox><w:txbxContent><w:p><w:r><w:t>VML-TEXT</w:t>"
            "</w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict>"
        )
    )
    document.save(path)
    preview = OfficePreviewService().read(path)
    assert "office-docx-textbox" in preview.html
    assert "VML-TEXT" in preview.html


def test_xlsx_percent_number_format(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "percent.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["A1"] = 0.25
    ws["A1"].number_format = "0%"
    wb.save(path)
    preview = OfficePreviewService().read(path)
    assert "25%" in preview.sheets[0]["html"]


def test_xlsx_chart_summary_is_rendered(tmp_path: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.chart import BarChart, Reference

    path = tmp_path / "chart.xlsx"
    wb = Workbook()
    ws = wb.active
    for row in (("A", 1), ("B", 2)):
        ws.append(row)
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=2, min_row=1, max_row=2), titles_from_data=False)
    ws.add_chart(chart, "D2")
    wb.save(path)
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert "office-sheet-chart" in html
    assert "office-chart-svg" in html
    assert "<svg" in html


def test_xlsx_widths_beyond_column_z(tmp_path: Path) -> None:
    from openpyxl import Workbook

    path = tmp_path / "wide.xlsx"
    wb = Workbook()
    ws = wb.active
    ws["AD1"] = "WIDE"
    ws.column_dimensions["AD"].width = 20
    wb.save(path)
    preview = OfficePreviewService().read(path)
    html = preview.sheets[0]["html"]
    assert html.count("<col ") >= 30
    assert "width:140px" in html


def test_docx_page_break_is_marked(tmp_path: Path) -> None:
    from docx import Document

    path = tmp_path / "pagebreak.docx"
    document = Document()
    document.add_paragraph("BEFORE")
    document.add_page_break()
    document.add_paragraph("AFTER")
    document.save(path)
    preview = OfficePreviewService().read(path)
    assert "office-page-break" in preview.html
    assert "BEFORE" in preview.html
    assert "AFTER" in preview.html
