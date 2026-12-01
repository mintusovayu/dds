"""Скачивание PDF комплекта: Range не должен обрезать файл."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymupdf
from dds_web.api import APIContext, get_context
from dds_web.routers import documents as documents_router
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Export:
    def __init__(self, path: Path) -> None:
        self.path = path

    def build_merged_pdf(self, set_key: str):
        assert set_key == "1800-1000-270"
        return self.path, "1800-1000-270.pdf"


def test_merged_pdf_ignores_byte_range(tmp_path: Path) -> None:
    path = tmp_path / "merged.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "PDF")
    doc.save(str(path))
    doc.close()
    size = path.stat().st_size

    service = _Export(path)
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=None,  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory=str(tmp_path),
        api_executor=ThreadPoolExecutor(max_workers=1),
    )
    context.document_set_export_service = service  # type: ignore[assignment]
    app = FastAPI()
    app.include_router(documents_router.router, prefix="/api")
    app.dependency_overrides[get_context] = lambda: context
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/documents/sets/1800-1000-270/merged",
                headers={"Range": "bytes=0-30"},
            )
        assert response.status_code == 200
        assert len(response.content) == size
        assert len(response.content) > 31
        assert response.headers["content-type"] == "application/octet-stream"
        assert response.headers["accept-ranges"] == "none"
        assert "1800-1000-270.pdf" in response.headers["content-disposition"]
    finally:
        context.api_executor.shutdown(wait=True)  # type: ignore[union-attr]
