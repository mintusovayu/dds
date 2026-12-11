"""Контракты документных API: наличие, скачивание, ошибки."""

from __future__ import annotations

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from types import SimpleNamespace

from dds_web.api import router as api_router
from dds_web.context import DocumentDeps, get_document_deps
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _deps(tmp_path, doc=None, *, native_repository=None):
    def get_document_info(doc_id):
        return doc if doc is not None and getattr(doc, "doc_id", None) == doc_id else None

    return DocumentDeps(
        search_engine=SimpleNamespace(
            get_document_info=get_document_info,
            get_page_text=lambda doc_id, _page, _file_hash: f"text-{doc_id}",
            invalidate_page_text_cache=lambda _doc_id: None,
            invalidate_search_cache=lambda: None,
        ),
        scan_orchestrator=SimpleNamespace(),
        api_executor=ThreadPoolExecutor(max_workers=1),
        scan_executor=None,
        preview_executor=None,
        rd_directory=str(tmp_path),
        text_extractor=None,
        word_index_cache=None,
        highlights_service=None,
        render_cache=None,
        document_relation_service=None,
        document_set_export_service=None,
        native_file_repository=native_repository,
        event_bus=SimpleNamespace(),
    )


def _client(deps):
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_document_deps] = lambda: deps
    return TestClient(app)


def test_get_document_404(tmp_path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        response = client.get("/api/documents/missing")
    assert response.status_code == 404
    deps.api_executor.shutdown(wait=True)


def test_get_document_ok(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=10,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.get("/api/documents/d1")
    assert response.status_code == 200
    assert response.json()["doc_id"] == "d1"
    deps.api_executor.shutdown(wait=True)


def test_download_document_missing_file(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="missing.pdf",
        file_hash="h",
        file_size=10,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.get("/api/documents/d1/download")
    assert response.status_code == 404
    deps.api_executor.shutdown(wait=True)


def test_download_document_full_file(tmp_path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.get("/api/documents/d1/download")
    assert response.status_code == 200
    assert response.content == b"pdf"
    deps.api_executor.shutdown(wait=True)


def test_download_native_unavailable(tmp_path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        response = client.get("/api/documents/d1/native")
    assert response.status_code == 503
    deps.api_executor.shutdown(wait=True)


def test_highlights_page_out_of_range(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=2,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.post(
            "/api/documents/d1/pages/5/highlights",
            json={"terms": ["x"]},
        )
    assert response.status_code == 400
    deps.api_executor.shutdown(wait=True)


def test_highlights_unavailable_services(tmp_path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.post(
            "/api/documents/d1/pages/0/highlights",
            json={"terms": ["x"]},
        )
    assert response.status_code == 503
    deps.api_executor.shutdown(wait=True)


def test_get_page_text_range_and_ok(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=2,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        bad = client.get("/api/documents/d1/pages/5")
        good = client.get("/api/documents/d1/pages/0")
    assert bad.status_code == 400
    assert good.status_code == 200
    assert good.json()["text"] == "text-d1"
    deps.api_executor.shutdown(wait=True)


def test_pages_batch_reports_missing_and_page_error(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        response = client.post(
            "/api/documents/pages/batch",
            json={"doc_ids": ["d1", "missing"], "page_number": 0},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["pages"]["d1"] == "text-d1"
    assert "missing" in data["errors"]
    deps.api_executor.shutdown(wait=True)


def test_render_page_range_and_unavailable(tmp_path) -> None:
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=2,
        indexed_at="t",
        last_modified="t",
    )
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    deps = _deps(tmp_path, doc)
    with _client(deps) as client:
        bad = client.get("/api/documents/d1/pages/5/render")
        unavailable = client.get("/api/documents/d1/pages/0/render")
    assert bad.status_code == 400
    assert unavailable.status_code == 503
    deps.api_executor.shutdown(wait=True)


def test_document_card_unavailable_and_missing(tmp_path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        assert client.get("/api/documents/d1/card").status_code == 503

    service = SimpleNamespace(get_card=lambda _doc_id: None)
    deps2 = replace(deps, document_relation_service=service)
    with _client(deps2) as client:
        assert client.get("/api/documents/d1/card").status_code == 404
    deps.api_executor.shutdown(wait=True)


def test_render_page_success(tmp_path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )

    class _TextDocument:
        def render_page(self, _page, _dpi):
            return b"png-bytes"

        def close(self):
            return None

    extractor = SimpleNamespace(open_document=lambda _path: _TextDocument())
    deps = _deps(tmp_path, doc)
    deps = replace(
        deps,
        text_extractor=extractor,
        preview_executor=ThreadPoolExecutor(max_workers=1),
        render_semaphore=asyncio.Semaphore(1),
    )
    with _client(deps) as client:
        response = client.get("/api/documents/d1/pages/0/render")
    assert response.status_code == 200
    assert response.content == b"png-bytes"
    etag = response.headers["etag"]
    assert etag.startswith('"2-h-') and etag.endswith('-0-300"'), etag
    (tmp_path / "a.pdf").write_bytes(b"pdf-updated")
    with _client(deps) as client:
        updated = client.get("/api/documents/d1/pages/0/render")
    assert updated.headers["etag"] != etag
    deps.api_executor.shutdown(wait=True)
    deps.preview_executor.shutdown(wait=True)


class _BusySemaphore:
    async def acquire(self):
        await asyncio.sleep(10)
        return True

    def release(self):
        return None


def test_render_overload_returns_503(tmp_path, monkeypatch) -> None:
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )
    deps = _deps(tmp_path, doc)
    deps = replace(
        deps,
        text_extractor=SimpleNamespace(open_document=lambda _p: None),
        preview_executor=ThreadPoolExecutor(max_workers=1),
        render_semaphore=_BusySemaphore(),  # type: ignore[arg-type]
    )
    monkeypatch.setattr("dds_core.domain.config.RENDER_QUEUE_TIMEOUT_SECONDS", 0.01)
    with _client(deps) as client:
        response = client.get("/api/documents/d1/pages/0/render")
    assert response.status_code == 503
    deps.api_executor.shutdown(wait=True)
    deps.preview_executor.shutdown(wait=True)


def test_thumbnail_uses_96_dpi(tmp_path) -> None:
    (tmp_path / "a.pdf").write_bytes(b"pdf")
    doc = SimpleNamespace(
        doc_id="d1",
        file_path="a.pdf",
        file_hash="h",
        file_size=3,
        page_count=1,
        indexed_at="t",
        last_modified="t",
    )

    class _TextDocument:
        def render_page(self, _page, dpi):
            assert dpi == 96
            return b"thumb"

        def close(self):
            return None

    deps = replace(
        _deps(tmp_path, doc),
        text_extractor=SimpleNamespace(open_document=lambda _p: _TextDocument()),
        preview_executor=ThreadPoolExecutor(max_workers=1),
    )
    with _client(deps) as client:
        response = client.get("/api/documents/d1/pages/0/thumbnail")
    assert response.status_code == 200
    assert response.content == b"thumb"
    etag = response.headers["etag"]
    assert etag.startswith('"2-h-') and etag.endswith('-0-96"'), etag
    deps.api_executor.shutdown(wait=True)
    deps.preview_executor.shutdown(wait=True)
