"""API поиска: сортировка и только последние ревизии."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_core.domain.models import PageHit, SearchFilters, SearchResult
from dds_web.api import router as api_router
from dds_web.auth import require_admin  # noqa: F401
from dds_web.context import get_search_deps
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Engine:
    def __init__(self) -> None:
        self.calls: list[SearchFilters] = []

    def search_with_count(self, *, query, filters, limit, offset):
        self.calls.append(filters)
        return [
            SearchResult(
                doc_id="d1",
                file_path="A.pdf",
                pages=[PageHit(page_number=0, snippet="alpha")],
                relevance_score=1.0,
                last_modified="2024-01-02T00:00:00+00:00",
            )
        ], 1


def test_search_sort_and_latest_params_reach_backend() -> None:
    engine = _Engine()
    deps = SimpleNamespace(
        search_engine=engine,
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
        search_suggestion_service=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/search",
                params={"q": "alpha", "sort": "date_desc", "latest_only": "true"},
            )
            assert response.status_code == 200
            body = response.json()
            assert body["sort"] == "date_desc"
            assert body["latest_only"] is True
            assert body["results"][0]["last_modified"].startswith("2024")
            assert engine.calls[0].sort_by == "date_desc"
            assert engine.calls[0].latest_revisions_only is True
            bad = client.get("/api/search", params={"q": "alpha", "sort": "bad"})
            assert bad.status_code == 422
    finally:
        deps.api_executor.shutdown(wait=True)


def test_search_page_limit_and_doc_id_reach_backend() -> None:
    class _PagedEngine:
        def __init__(self) -> None:
            self.filters: SearchFilters | None = None

        def search_with_count(self, *, query, filters, limit, offset):
            self.filters = filters
            return [
                SearchResult(
                    doc_id="d1",
                    file_path="A.pdf",
                    pages=[PageHit(page_number=0, snippet="alpha")],
                    pages_total=3,
                    relevance_score=1.0,
                )
            ], 1

    engine = _PagedEngine()
    deps = SimpleNamespace(
        search_engine=engine,
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
        search_suggestion_service=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/search",
                params={
                    "q": "alpha",
                    "doc_id": "d1",
                    "page_limit": 1,
                },
            )
        assert response.status_code == 200
        assert engine.filters is not None
        assert engine.filters.doc_id == "d1"
        assert engine.filters.page_limit == 1
        assert response.json()["results"][0]["pages_total"] == 3
    finally:
        deps.api_executor.shutdown(wait=True)


def test_tags_only_param_reaches_backend() -> None:
    engine = _Engine()
    deps = SimpleNamespace(
        search_engine=engine,
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
        search_suggestion_service=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            response = client.get(
                "/api/search",
                params={"q": "1550", "tags_only": "true"},
            )
            assert response.status_code == 200
            assert engine.calls[0].tags_only is True
            assert engine.calls[0].tag_query == "1550"
    finally:
        deps.api_executor.shutdown(wait=True)


def test_empty_query_does_not_emit_keyset_cursor() -> None:
    class _ManyEngine:
        def search_with_count(self, *, query, filters, limit, offset):
            assert query == ""
            return [
                SearchResult(
                    doc_id="d1",
                    file_path="A.pdf",
                    pages=[PageHit(page_number=0, snippet="alpha")],
                    relevance_score=1.0,
                )
            ], 10

    engine = _ManyEngine()
    deps = SimpleNamespace(
        search_engine=engine,
        api_executor=ThreadPoolExecutor(max_workers=1),
        document_relation_service=None,
        native_file_repository=None,
        event_bus=SimpleNamespace(publish=lambda _event: None),
        enrichment_cache=None,
        search_suggestion_service=None,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_search_deps] = lambda: deps
    try:
        with TestClient(app) as client:
            empty = client.get("/api/search", params={"q": "", "limit": 1})
            assert empty.status_code == 200
            assert empty.json()["next_cursor"] is None
    finally:
        deps.api_executor.shutdown(wait=True)
