"""API настроек: путь к реестру TQR."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from dds_web.api import APIContext, get_context
from dds_web.api import router as api_router
from dds_web.auth import require_admin
from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_settings_returns_registry_path(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "dds": {
                    "rd_directory": "/tmp/rd",
                    "db_path": "dds.db",
                    "modules_directory": "dds_modules",
                    "tqr_registry_path": "/tmp/registry.xlsx",
                }
            }
        ),
        encoding="utf-8",
    )
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=SimpleNamespace(
            get_scan_status=lambda: SimpleNamespace(status=SimpleNamespace(value="idle"))
        ),  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory="/tmp/rd",
        config_path=str(config),
        tqr_registry_path="/tmp/registry.xlsx",
        api_executor=ThreadPoolExecutor(max_workers=1),
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_context] = lambda: context
    app.dependency_overrides[require_admin] = lambda: None
    with TestClient(app) as client:
        response = client.get("/api/settings")
        assert response.status_code == 200
        assert response.json()["tqr_registry_path"] == "/tmp/registry.xlsx"
    context.api_executor.shutdown(wait=True)  # type: ignore[union-attr]


def test_settings_update_validates_registry_path(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps({"dds": {"rd_directory": "/tmp/rd", "db_path": "dds.db"}}),
        encoding="utf-8",
    )
    context = APIContext(
        search_engine=None,  # type: ignore[arg-type]
        scan_orchestrator=SimpleNamespace(
            get_scan_status=lambda: SimpleNamespace(status=SimpleNamespace(value="idle"))
        ),  # type: ignore[arg-type]
        module_lifecycle=None,  # type: ignore[arg-type]
        rd_directory="/tmp/rd",
        config_path=str(config),
        tqr_registry_path="",
        api_executor=ThreadPoolExecutor(max_workers=1),
    )
    app = FastAPI()
    app.include_router(api_router)
    app.dependency_overrides[get_context] = lambda: context
    app.dependency_overrides[require_admin] = lambda: None
    with TestClient(app) as client:
        bad = client.post("/api/settings", json={"tqr_registry_path": "/missing.xlsx"})
        assert bad.status_code == 400
        valid = tmp_path / "registry.xlsx"
        valid.write_bytes(b"x")
        good = client.post("/api/settings", json={"tqr_registry_path": str(valid)})
        assert good.status_code == 200
        assert good.json()["requires_restart"] is True
        assert json.loads(config.read_text(encoding="utf-8"))["dds"]["tqr_registry_path"] == str(
            valid
        )
    context.api_executor.shutdown(wait=True)  # type: ignore[union-attr]
