"""API-level selection of LibreOffice PDF preview."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from dds_core.application.documents.office_pdf_preview_service import (
    OfficePdfPreviewService,
)
from dds_web.routers.documents import native_document_preview


class _Converter:
    async def version(self) -> str:
        return "LibreOffice-test"

    async def convert(self, source: Path, workdir: Path, *, timeout: float | None = None) -> Path:
        out = workdir / "out"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"{source.stem}.pdf"
        document = pymupdf.open()
        document.new_page().insert_text((72, 72), "PDF preview")
        document.new_page().insert_text((72, 72), "Second page")
        document.save(path)
        document.close()
        return path


class _Repo:
    def list_for_doc(self, doc_id: str) -> list[dict]:
        return [
            {
                "id": 5,
                "doc_id": doc_id,
                "file_path": "a.docx",
                "file_name": "a.docx",
                "extension": ".docx",
            }
        ]


def test_route_returns_office_pdf_payload(tmp_path: Path) -> None:
    from docx import Document

    source = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("preview")
    document.save(source)
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=_Repo(),
        office_pdf_service=service,
    )
    payload = asyncio.run(native_document_preview("doc", file_id=5, deps=deps))
    assert payload["kind"] == "office_pdf"
    assert payload["provider"] == "libreoffice"
    assert payload["page_count"] == 2
    assert len(payload["pages"]) == 2
    assert payload["pages"][0]["url"].endswith("/0/render?file_id=5")
    assert payload["pdf_url"].endswith("/preview.pdf?file_id=5")


def test_page_route_renders_png(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
    from dds_web.routers.document_preview import editable_office_page
    from docx import Document
    from starlette.requests import Request

    source = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("preview")
    document.save(source)
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=_Repo(),
        office_pdf_service=service,
        text_extractor=PyMuPDFTextExtractor(),
        render_cache=None,
        render_semaphore=None,
        preview_executor=ThreadPoolExecutor(max_workers=1),
        api_executor=ThreadPoolExecutor(max_workers=1),
        event_bus=None,
    )
    request = Request({"type": "http", "headers": []})
    response = asyncio.run(
        editable_office_page("doc", 0, file_id=5, dpi=96, deps=deps, request=request)
    )
    assert response.media_type == "image/png"
    assert response.body[:8] == b"\x89PNG\r\n\x1a\n"


def test_readiness_reports_native_and_libreoffice() -> None:
    from types import SimpleNamespace

    from dds_web.routers.office_renderer import office_renderer_status

    native = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(api_context=SimpleNamespace(office_pdf_service=None))
        )
    )
    assert asyncio.run(office_renderer_status(native)).available is False

    class _Service:
        async def status(self):
            return {"provider": "libreoffice", "formats": [".docx"]}

    office = SimpleNamespace(
        app=SimpleNamespace(
            state=SimpleNamespace(api_context=SimpleNamespace(office_pdf_service=_Service()))
        )
    )
    payload = asyncio.run(office_renderer_status(office))
    assert payload.available is True
    assert payload.provider == "libreoffice"


def test_preview_pdf_route_and_page_etag(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor

    from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
    from dds_web.routers.document_preview import (
        editable_office_page,
        editable_office_preview_pdf,
    )
    from docx import Document
    from starlette.requests import Request

    source = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("preview")
    document.save(source)
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=_Repo(),
        office_pdf_service=service,
        text_extractor=PyMuPDFTextExtractor(),
        render_cache=None,
        render_semaphore=None,
        preview_executor=ThreadPoolExecutor(max_workers=1),
        api_executor=ThreadPoolExecutor(max_workers=1),
        event_bus=None,
    )
    pdf_response = asyncio.run(editable_office_preview_pdf("doc", file_id=5, deps=deps))
    assert pdf_response.media_type == "application/pdf"

    request = Request({"type": "http", "headers": []})
    first = asyncio.run(
        editable_office_page("doc", 0, file_id=5, dpi=96, deps=deps, request=request)
    )
    etag = first.headers["etag"]
    cached = Request({"type": "http", "headers": [(b"if-none-match", etag.encode())]})
    second = asyncio.run(
        editable_office_page("doc", 0, file_id=5, dpi=96, deps=deps, request=cached)
    )
    assert second.status_code == 304
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        asyncio.run(editable_office_page("doc", 99, file_id=5, dpi=96, deps=deps, request=request))


def test_preview_payload_caps_pages(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from dds_core.application.documents.office_pdf_preview_service import PreparedOfficePdf
    from dds_web.routers.document_preview import _office_pdf_payload

    monkeypatch.setenv("DDS_OFFICE_PREVIEW_PAGES", "1")
    prepared = PreparedOfficePdf(
        pdf_path=tmp_path / "x.pdf",
        page_count=3,
        cache_key="key",
        lo_version="v",
        filter_name="f",
        source_suffix=".docx",
        from_cache=True,
    )
    payload = _office_pdf_payload("doc", 5, prepared)
    assert payload["page_count"] == 3
    assert len(payload["pages"]) == 1
    assert payload["warnings"]


def test_doc_route_returns_office_pdf_payload(tmp_path: Path) -> None:
    class _DocRepo:
        def list_for_doc(self, doc_id: str) -> list[dict]:
            return [
                {
                    "id": 6,
                    "doc_id": doc_id,
                    "file_path": "legacy.doc",
                    "file_name": "legacy.doc",
                    "extension": ".doc",
                }
            ]

    source = tmp_path / "legacy.doc"
    source.write_bytes(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 32)
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=_DocRepo(),
        office_pdf_service=service,
    )
    payload = asyncio.run(native_document_preview("doc", file_id=6, deps=deps))
    assert payload["kind"] == "office_pdf"
    assert payload["page_count"] == 2
    assert payload["pages"][0]["url"].endswith("/0/render?file_id=6")


def test_archive_entry_uses_libreoffice_pdf(tmp_path: Path) -> None:
    import zipfile

    from dds_web.routers.document_archive_preview import editable_archive_entry_preview

    archive = tmp_path / "set.7z.zip"
    source = tmp_path / "a.docx"
    from docx import Document

    document = Document()
    document.add_paragraph("archive preview")
    document.save(source)
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(source, "a.docx")
    repo = SimpleNamespace(list_for_doc=lambda _doc_id: [{"id": 5, "file_path": archive.name}])
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=repo,
        office_pdf_service=service,
        preview_executor=None,
        api_executor=None,
    )
    payload = asyncio.run(editable_archive_entry_preview("doc", 5, path="a.docx", deps=deps))
    assert payload["kind"] == "office_pdf"
    assert payload["provider"] == "libreoffice"
    assert payload["pages"][0]["url"].endswith(
        "/editable/archives/5/entries/pages/0/render?path=a.docx"
    )
    assert payload["pdf_url"].endswith("/editable/archives/5/entries/preview.pdf?path=a.docx")


def test_archive_entry_page_renders_png(tmp_path: Path) -> None:
    import zipfile
    from concurrent.futures import ThreadPoolExecutor

    from dds_core.infrastructure.pymupdf_text_extractor import PyMuPDFTextExtractor
    from dds_web.routers.document_archive_preview import editable_archive_entry_page
    from docx import Document
    from starlette.requests import Request

    source = tmp_path / "a.docx"
    document = Document()
    document.add_paragraph("archive preview")
    document.save(source)
    archive = tmp_path / "set.zip"
    with zipfile.ZipFile(archive, "w") as bundle:
        bundle.write(source, "a.docx")
    repo = SimpleNamespace(list_for_doc=lambda _doc_id: [{"id": 5, "file_path": archive.name}])
    service = OfficePdfPreviewService(_Converter(), tmp_path / "cache")
    deps = SimpleNamespace(
        rd_directory=str(tmp_path),
        editable_file_repository=repo,
        office_pdf_service=service,
        text_extractor=PyMuPDFTextExtractor(),
        render_cache=None,
        render_semaphore=None,
        preview_executor=ThreadPoolExecutor(max_workers=1),
        api_executor=ThreadPoolExecutor(max_workers=1),
        event_bus=None,
    )
    request = Request({"type": "http", "headers": []})
    response = asyncio.run(
        editable_archive_entry_page("doc", 5, 0, path="a.docx", dpi=96, deps=deps, request=request)
    )
    assert response.media_type == "image/png"
    assert response.body[:8] == b"\x89PNG\r\n\x1a\n"
