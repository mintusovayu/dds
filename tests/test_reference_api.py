"""Тесты API тем и справочников."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

from dds_web.api import router as api_router
from dds_web.context import ReferenceDeps, get_reference_deps
from fastapi import FastAPI
from fastapi.testclient import TestClient


def _client(service=None) -> tuple[TestClient, ThreadPoolExecutor]:
    executor = ThreadPoolExecutor(max_workers=1)
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_reference_deps] = lambda: ReferenceDeps(
        api_executor=executor,
        reference_data_service=service,
    )
    return TestClient(app), executor


def test_themes_endpoint() -> None:
    client, executor = _client()
    with client:
        response = client.get("/api/themes")
    assert response.status_code == 200
    assert "dark" in response.json()
    executor.shutdown(wait=True)


def test_filter_metadata_requires_service() -> None:
    client, executor = _client()
    with client:
        response = client.get("/api/filters/metadata")
    assert response.status_code == 503
    executor.shutdown(wait=True)


def test_filter_metadata_returns_references() -> None:
    category = {"codes": ["A"], "aliases_en": [], "aliases_ru": []}
    references = {
        "objects": category,
        "disciplines": category,
        "documentTypes": category,
    }
    service = SimpleNamespace(get_references=lambda: references)
    client, executor = _client(service)
    with client:
        response = client.get("/api/filters/metadata")
    assert response.status_code == 200
    assert response.json() == references
    executor.shutdown(wait=True)


def test_filter_metadata_maps_service_error() -> None:
    def fail():
        raise RuntimeError("boom")

    client, executor = _client(SimpleNamespace(get_references=fail))
    with client:
        response = client.get("/api/filters/metadata")
    assert response.status_code == 500
    executor.shutdown(wait=True)
