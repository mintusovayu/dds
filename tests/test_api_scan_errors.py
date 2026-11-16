"""Тесты API отчёта об ошибках сканирования (ADR-009).

Проверяют admin-only эндпоинты без поднятия полного приложения:
router подключается в минимальный FastAPI, зависимости ``get_context``
и ``require_admin`` подменяются через ``dependency_overrides``.

Сценарии:

1. статистика отчёта (``/api/scan/errors/stats``);
2. постраничный список ошибок (``/api/scan/{scan_id}/errors``);
3. удаление ошибок сканирования (``DELETE``);
4. ``503``, если репозиторий не сконфигурирован.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from dds_core.domain.models import ScanError, ScanErrorCode, ScanMetrics
from dds_web.api import APIContext, get_context
from dds_web.api import router as api_router
from dds_web.auth import require_admin
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _StubErrorRepository:
    """Минимальная заглушка ``IScanErrorRepository``."""

    def __init__(self, errors: list[ScanError]) -> None:
        self._errors = errors

    def record_many(self, errors: list[ScanError]) -> int:
        self._errors.extend(errors)
        return len(errors)

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanError]:
        selected = [e for e in self._errors if e.scan_id == scan_id]
        return selected[offset : offset + limit]

    def count_by_scan(self, scan_id: int) -> int:
        return sum(1 for e in self._errors if e.scan_id == scan_id)

    def delete_by_scan(self, scan_id: int) -> int:
        before = len(self._errors)
        self._errors = [e for e in self._errors if e.scan_id != scan_id]
        return before - len(self._errors)

    def get_scan_counts(self) -> dict[int, int]:
        counts: dict[int, int] = {}
        for error in self._errors:
            counts[error.scan_id] = counts.get(error.scan_id, 0) + 1
        return counts

    def get_stats(self) -> dict[str, int]:
        return {
            "rows_total": len(self._errors),
            "scans_total": len({e.scan_id for e in self._errors}),
            "size_bytes": 4096,
        }


def _error(
    scan_id: int,
    file_path: str = "a.pdf",
    code: ScanErrorCode = ScanErrorCode.CORRUPT,
    message: str = "boom",
) -> ScanError:
    """Создаёт доменную ошибку для заглушки."""
    return ScanError(
        scan_id=scan_id,
        file_path=file_path,
        stage="indexing",
        error_code=code,
        message=message,
        doc_id="doc-1",
        occurred_at="2026-01-01T00:00:00+00:00",
        error_id=1,
    )


class _StubMetricsRepository:
    """Минимальная заглушка ``IScanMetricsRepository``."""

    def __init__(self, metrics: list[ScanMetrics]) -> None:
        self._metrics = metrics

    def record_many(self, metrics: list[ScanMetrics]) -> int:
        self._metrics.extend(metrics)
        return len(metrics)

    def list_by_scan(
        self,
        scan_id: int,
        limit: int = 100,
        offset: int = 0,
    ) -> list[ScanMetrics]:
        selected = [m for m in self._metrics if m.scan_id == scan_id]
        return selected[offset : offset + limit]

    def count_by_scan(self, scan_id: int) -> int:
        return sum(1 for m in self._metrics if m.scan_id == scan_id)

    def delete_by_scan(self, scan_id: int) -> int:
        before = len(self._metrics)
        self._metrics = [m for m in self._metrics if m.scan_id != scan_id]
        return before - len(self._metrics)


def _make_client(
    repository: Any,
    metrics_repository: Any = None,
) -> Iterator[TestClient]:
    """Создаёт TestClient с подменёнными зависимостями."""
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=None,  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory="",
        scan_error_repository=repository,
        scan_metrics_repository=metrics_repository,
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_context] = lambda: context
    app.dependency_overrides[require_admin] = lambda: object()
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client() -> Iterator[TestClient]:
    """Клиент с репозиторием, содержащим ошибки сканов 1 и 2."""
    repository = _StubErrorRepository([_error(1), _error(1, "b.pdf"), _error(2)])
    yield from _make_client(repository)


def test_stats_returns_counts(client: TestClient) -> None:
    """Статистика содержит агрегаты и список сканирований."""
    response = client.get("/api/scan/errors/stats")

    assert response.status_code == 200
    data = response.json()
    assert data["rows_total"] == 3
    assert data["scans_total"] == 2
    assert data["size_bytes"] == 4096
    assert data["scans"] == [
        {"scan_id": 2, "errors": 1},
        {"scan_id": 1, "errors": 2},
    ]


def test_list_errors_paginated(client: TestClient) -> None:
    """Список ошибок отдаёт total и сериализует код."""
    response = client.get("/api/scan/1/errors?limit=1&offset=1")

    assert response.status_code == 200
    data = response.json()
    assert data["scan_id"] == 1
    assert data["total"] == 2
    assert len(data["errors"]) == 1
    error = data["errors"][0]
    assert error["file_path"] == "b.pdf"
    assert error["error_code"] == "corrupt"
    assert error["stage"] == "indexing"


def test_delete_errors_scoped(client: TestClient) -> None:
    """Удаление затрагивает только выбранный скан."""
    response = client.delete("/api/scan/1/errors")

    assert response.status_code == 200
    assert response.json() == {"scan_id": 1, "deleted": 2}

    assert client.get("/api/scan/1/errors").json()["total"] == 0
    assert client.get("/api/scan/2/errors").json()["total"] == 1


def test_missing_repository_returns_503() -> None:
    """Без репозитория эндпоинты возвращают 503."""
    client = next(_make_client(None))
    try:
        response = client.get("/api/scan/errors/stats")
    finally:
        client.close()

    assert response.status_code == 503


def test_metrics_endpoint_returns_rows() -> None:
    """Метрики сканирования отдаются admin-API."""
    metrics_repo = _StubMetricsRepository(
        [
            ScanMetrics(
                scan_id=1,
                stage="total",
                duration_ms=12.5,
                files=2,
                errors=0,
                bytes=100,
                avg_file_ms=5.0,
                p50_file_ms=5.0,
                p95_file_ms=6.0,
                p99_file_ms=7.0,
                max_file_ms=8.0,
                processed_files=2,
                indexed_files=2,
                bytes_read=100,
                bytes_written=90,
                config='{"commit_interval": 500}',
            )
        ]
    )
    client = next(_make_client(_StubErrorRepository([]), metrics_repo))
    try:
        response = client.get("/api/scan/1/metrics")
    finally:
        client.close()

    assert response.status_code == 200
    data = response.json()
    assert data["total"] == 1
    assert data["metrics"][0]["stage"] == "total"
    assert data["metrics"][0]["p95_file_ms"] == pytest.approx(6.0)
    assert data["metrics"][0]["p99_file_ms"] == pytest.approx(7.0)
    assert data["metrics"][0]["max_file_ms"] == pytest.approx(8.0)
    assert data["metrics"][0]["processed_files"] == 2
    assert data["metrics"][0]["bytes_written"] == 90
    assert data["metrics"][0]["config"] == '{"commit_interval": 500}'
