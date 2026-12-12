"""Системные API: выгрузка имён, диагностика, БД."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from dds_web.api import router as api_router
from dds_web.auth import require_admin
from dds_web.context import SystemDeps, get_system_deps
from fastapi import FastAPI
from fastapi.testclient import TestClient


class _Bus:
    def __init__(self) -> None:
        self.events: list[object] = []

    def get_queue_stats(self) -> dict[str, int]:
        return {"queue": 0}

    def publish(self, event) -> None:
        self.events.append(event)


class _Exporter:
    default_path = "/tmp/file-names.xlsx"

    def __init__(self, fail=False):
        self.fail = fail

    def count(self) -> int:
        return 3

    def export(self):
        if self.fail:
            raise RuntimeError("busy")
        return "/tmp/file-names.xlsx", 3


def _deps(tmp_path: Path, **overrides) -> SystemDeps:
    base = {
        "api_executor": ThreadPoolExecutor(max_workers=1),
        "scan_executor": ThreadPoolExecutor(max_workers=1),
        "scan_orchestrator": SimpleNamespace(
            get_scan_status=lambda: SimpleNamespace(status=SimpleNamespace(value="idle")),
        ),
        "search_engine": SimpleNamespace(get_backend_capabilities=lambda: ["fts5"]),
        "config_path": str(tmp_path / "config.json"),
        "tqr_registry_path": "",
        "rd_directory": str(tmp_path),
        "event_bus": _Bus(),
        "word_index_cache": SimpleNamespace(get_stats=lambda: {"entries": 1}),
        "file_names_exporter": _Exporter(),
        "database_maintenance_service": None,
        "database_mode": "normal",
        "active_db_path": str(tmp_path / "active.db"),
        "original_db_path": str(tmp_path / "original.db"),
        "degraded_reason": "",
        "recovery_source": "",
        "db_pool_stats": lambda: {"size": 1},
        "rd_directory_setter": lambda _value: None,
    }
    base.update(overrides)
    return SystemDeps(**base)


def _client(deps: SystemDeps) -> TestClient:
    from dds_web.database_operations import DatabaseOperationRegistry

    app = FastAPI()
    app.state.database_operations = DatabaseOperationRegistry()
    app.include_router(api_router)
    app.dependency_overrides[get_system_deps] = lambda: deps
    app.dependency_overrides[require_admin] = lambda: None
    return TestClient(app)


def _close(deps: SystemDeps) -> None:
    deps.api_executor.shutdown(wait=True)
    if deps.scan_executor:
        deps.scan_executor.shutdown(wait=True)


def test_file_names_info_unavailable(tmp_path: Path) -> None:
    deps = _deps(tmp_path, file_names_exporter=None)
    with _client(deps) as client:
        assert client.get("/api/system/file-names-export").status_code == 503
    _close(deps)


def test_file_names_info_and_export(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        info = client.get("/api/system/file-names-export")
        exported = client.post("/api/system/file-names-export")
    assert info.status_code == 200
    assert info.json()["document_count"] == 3
    assert exported.status_code == 200
    _close(deps)


def test_file_names_export_conflict(tmp_path: Path) -> None:
    deps = _deps(tmp_path, file_names_exporter=_Exporter(fail=True))
    with _client(deps) as client:
        assert client.post("/api/system/file-names-export").status_code == 409
    _close(deps)


def test_diagnostics_collects_stats(tmp_path: Path) -> None:
    render_cache = SimpleNamespace(stats=lambda: {"entries": 1, "evictions": 2})
    enrichment = SimpleNamespace(stats=lambda: {"flags": 3, "evictions": 4})
    deps = _deps(
        tmp_path,
        render_cache=render_cache,
        enrichment_cache=enrichment,
        cache_budget=SimpleNamespace(stats=lambda: {"used": 5, "limit": 10}),
        telemetry_ring=SimpleNamespace(
            snapshot=lambda _limit: [{"event_type": "scan.started"}],
            stats=lambda: {"size": 1},
        ),
    )
    with _client(deps) as client:
        response = client.get("/api/diagnostics")
    assert response.status_code == 200
    data = response.json()
    assert data["event_bus"] == {"queue": 0}
    assert data["search_capabilities"] == ["fts5"]
    assert data["db_pool"] == {"size": 1}
    assert data["render_cache"] == {"entries": 1, "evictions": 2}
    assert data["search_enrichment_cache"] == {"flags": 3, "evictions": 4}
    assert data["cache_budget"] == {"used": 5, "limit": 10}
    assert "process" in data
    assert data["process"]["memory_limit_mb"] >= 0
    _close(deps)


def test_database_health_unavailable(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        assert client.get("/api/database/health").status_code == 503
    _close(deps)


def test_database_health_ok(tmp_path: Path) -> None:
    service = SimpleNamespace(health=lambda _active, _original, deep: {"ok": True, "deep": deep})
    deps = _deps(tmp_path, database_maintenance_service=service)
    with _client(deps) as client:
        response = client.get("/api/database/health", params={"deep": True})
    assert response.status_code == 200
    assert response.json()["ok"] is True
    assert response.json()["deep"] is True
    _close(deps)


def test_restore_requires_recovery_and_confirmation(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        normal = client.post("/api/database/restore", json={"backup_path": "x", "confirm": True})
        recovery = _deps(
            tmp_path,
            database_mode="recovery",
            database_maintenance_service=SimpleNamespace(candidates=lambda _p: []),
        )
        app = _client(recovery)
        with app as client2:
            no_confirm = client2.post(
                "/api/database/restore", json={"backup_path": "x", "confirm": False}
            )
        _close(recovery)
    assert normal.status_code == 409
    assert no_confirm.status_code == 400
    _close(deps)


def test_restore_rejects_unknown_backup(tmp_path: Path) -> None:
    service = SimpleNamespace(candidates=lambda _p: [{"path": "/backup/a.db"}])
    deps = _deps(
        tmp_path,
        database_mode="recovery",
        database_maintenance_service=service,
    )
    with _client(deps) as client:
        response = client.post(
            "/api/database/restore", json={"backup_path": "/backup/bad.db", "confirm": True}
        )
    assert response.status_code == 400
    _close(deps)


def test_restore_success_publishes_event(tmp_path: Path) -> None:
    service = SimpleNamespace(
        candidates=lambda _p: [{"path": "/backup/a.db"}],
        restore=lambda _original, backup: {"restored": backup},
    )
    deps = _deps(
        tmp_path,
        database_mode="recovery",
        database_maintenance_service=service,
    )
    with _client(deps) as client:
        response = client.post(
            "/api/database/restore", json={"backup_path": "/backup/a.db", "confirm": True}
        )
    assert response.status_code == 200
    assert response.json()["restart_required"] is True
    assert deps.event_bus.events
    _close(deps)


def test_backup_unavailable_and_error(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        assert client.post("/api/database/backup").status_code == 503

    def fail(*_args):
        raise RuntimeError("disk")

    bad = _deps(tmp_path, database_maintenance_service=SimpleNamespace(backup=fail))
    with _client(bad) as client:
        assert client.post("/api/database/backup").status_code == 500
    _close(deps)
    _close(bad)


def test_file_names_download_returns_file(tmp_path: Path) -> None:
    export_path = tmp_path / "dds_file_names.db"
    export_path.write_bytes(b"SQLite-export")
    exporter = SimpleNamespace(default_path=str(export_path), count=lambda: 3)
    deps = _deps(tmp_path, file_names_exporter=exporter)
    with _client(deps) as client:
        response = client.get("/api/system/file-names-export/download")
    assert response.status_code == 200
    assert response.content == b"SQLite-export"
    assert "attachment" in response.headers["content-disposition"]
    _close(deps)


def test_file_names_download_requires_existing_file(tmp_path: Path) -> None:
    exporter = SimpleNamespace(default_path=str(tmp_path / "missing.db"), count=lambda: 0)
    deps = _deps(tmp_path, file_names_exporter=exporter)
    with _client(deps) as client:
        response = client.get("/api/system/file-names-export/download")
    assert response.status_code == 404
    _close(deps)


def test_upload_tqr_registry_saves_to_docs(tmp_path: Path, monkeypatch) -> None:
    config = tmp_path / "config.json"
    config.write_text('{"dds": {}}', encoding="utf-8")
    deps = _deps(
        tmp_path,
        config_path=str(config),
        active_db_path=str(tmp_path / "active.db"),
        tqr_registry_importer=lambda _path: 7,
    )
    with _client(deps) as client:
        response = client.post(
            "/api/system/tqr-registry/upload",
            files={"file": ("registry.xlsx", b"PK-fake", "application/vnd.ms-excel")},
        )
    assert response.status_code == 200
    data = response.json()
    assert data["path"] == "docs/registry.xlsx"
    assert data["imported"] == 7
    assert (tmp_path / "docs" / "registry.xlsx").read_bytes() == b"PK-fake"
    saved = json.loads(config.read_text(encoding="utf-8"))
    assert saved["dds"]["tqr_registry_path"] == "docs/registry.xlsx"
    _close(deps)


def test_upload_tqr_registry_rejects_non_xlsx(tmp_path: Path) -> None:
    deps = _deps(tmp_path)
    with _client(deps) as client:
        response = client.post(
            "/api/system/tqr-registry/upload",
            files={"file": ("registry.csv", b"a,b", "text/csv")},
        )
    assert response.status_code == 400
    _close(deps)


def test_settings_log_directory_default_and_update(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text('{"dds": {}}', encoding="utf-8")
    deps = _deps(tmp_path, config_path=str(config))
    with _client(deps) as client:
        info = client.get("/api/settings")
        assert info.status_code == 200
        assert info.json()["log_directory"] == "dds_logs"
        updated = client.post(
            "/api/settings",
            json={"log_directory": str(tmp_path / "custom_logs")},
        )
    assert updated.status_code == 200
    assert updated.json()["settings"]["log_directory"] == str(tmp_path / "custom_logs")
    assert updated.json()["requires_restart"] is True
    assert (tmp_path / "custom_logs").is_dir()
    _close(deps)


def test_settings_log_directory_relative_to_config(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text('{"dds": {}}', encoding="utf-8")
    deps = _deps(tmp_path, config_path=str(config))
    with _client(deps) as client:
        response = client.post("/api/settings", json={"log_directory": "custom_logs"})
    assert response.status_code == 200
    assert response.json()["settings"]["log_directory"] == "custom_logs"
    assert (tmp_path / "custom_logs").is_dir()
    _close(deps)


def test_observability_metrics_and_readyz(tmp_path: Path) -> None:
    class _DBService:
        def health(self, active, original, deep=False):
            return {
                "path": active,
                "exists": True,
                "schema_version": 16,
                "documents": 10,
                "fts_rows": 20,
                "quick_check": "ok",
                "error": "",
            }

        def candidates(self, _original):
            return []

    db_file = tmp_path / "active.db"
    db_file.write_bytes(b"x")
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "dds": {"log_directory": "logs"},
                "observability": {"disk_free_min_mb": 1},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "logs").mkdir()
    deps = _deps(
        tmp_path,
        database_maintenance_service=_DBService(),
        config_path=str(config),
        active_db_path=str(db_file),
        scan_error_repository=SimpleNamespace(get_stats=lambda: {"rows_total": 2}),
    )
    with _client(deps) as client:
        response = client.get("/api/system/metrics")
        assert response.status_code == 200
        body = response.json()
        assert body["database"]["documents"] == 10
        assert body["errors"]["rows_total"] == 2
        assert any(item["code"] == "backup_missing" for item in body["alerts"])
        ready = client.get("/api/readyz")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"
    _close(deps)


def test_readyz_reports_database_error(tmp_path: Path) -> None:
    class _DBService:
        def health(self, _active, _original, deep=False):
            return {"exists": False, "error": "missing"}

    deps = _deps(tmp_path, database_maintenance_service=_DBService())
    with _client(deps) as client:
        response = client.get("/api/readyz")
        assert response.status_code == 503
    _close(deps)


def test_logs_list_download_and_traversal_are_safe(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    (log_dir / "dds.log").write_text("hello log\n", encoding="utf-8")
    (log_dir / "dds.log.1").write_text("old log\n", encoding="utf-8")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"dds": {"log_directory": str(log_dir)}}), encoding="utf-8")
    deps = _deps(tmp_path, config_path=str(config_path))
    try:
        with _client(deps) as client:
            listed = client.get("/api/system/logs")
            assert listed.status_code == 200
            data = listed.json()
            assert {item["name"] for item in data["files"]} == {
                "dds.log",
                "dds.log.1",
            }
            downloaded = client.get("/api/system/logs/download", params={"name": "dds.log"})
            assert downloaded.status_code == 200
            assert downloaded.text == "hello log\n"
            traversal = client.get("/api/system/logs/download", params={"name": "../config.json"})
            assert traversal.status_code == 400
            backslash = client.get("/api/system/logs/download", params={"name": "..\\config.json"})
            assert backslash.status_code == 400
            archive = client.get("/api/system/logs/archive")
            assert archive.status_code == 200
            assert archive.content[:4] == b"PK\x03\x04"
    finally:
        _close(deps)


def test_logs_download_does_not_accept_symlink(tmp_path: Path) -> None:
    log_dir = tmp_path / "logs"
    log_dir.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    (log_dir / "link.log").symlink_to(outside)
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps({"dds": {"log_directory": str(log_dir)}}), encoding="utf-8")
    deps = _deps(tmp_path, config_path=str(config_path))
    try:
        with _client(deps) as client:
            assert (
                client.get("/api/system/logs/download", params={"name": "link.log"}).status_code
                == 404
            )
    finally:
        _close(deps)


def test_rb_doc_card_preview_and_apply(tmp_path: Path) -> None:
    from dds_core.infrastructure.database import DatabaseManager
    from dds_core.infrastructure.rb_doc_card_importer import RbDocCardImporter
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter
    from openpyxl import Workbook

    db = SQLiteAdapter(str(tmp_path / "rb.db"))
    DatabaseManager(db).ensure_all()
    db.execute_write(
        "INSERT INTO documents (doc_id, file_path, file_hash) VALUES (?, ?, ?)",
        ("d1", r"TDM\A9PKS300-3100-225-PFD-001-0.PDF", "h1"),
    )
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["DocCardName", "WBScode", "Discipline", "DocTitle", "ObjectCode"])
    sheet.append(["A9PKS300-3100-225-PFD-001", "3100", "225", "PUMP HOUSE", "04a"])
    xlsx = tmp_path / "rb.xlsx"
    workbook.save(xlsx)
    deps = _deps(
        tmp_path,
        rb_doc_card_importer=RbDocCardImporter(db),
        search_engine=SimpleNamespace(
            get_backend_capabilities=lambda: ["fts5"],
            invalidate_search_cache=lambda: None,
        ),
    )
    try:
        with _client(deps) as client:
            preview = client.post(
                "/api/system/rb-doc-card/preview",
                files={
                    "file": (
                        "rb.xlsx",
                        xlsx.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            assert preview.status_code == 200
            assert preview.json()["matched_documents"] == 1
            apply = client.post(
                "/api/system/rb-doc-card/apply",
                files={
                    "file": (
                        "rb.xlsx",
                        xlsx.read_bytes(),
                        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    )
                },
            )
            assert apply.status_code == 200
            assert apply.json()["updated_documents"] == 1
        assert db.execute(
            "SELECT object_code, discipline_code, doc_title, building_object_code "
            "FROM documents WHERE doc_id = 'd1'"
        )[0] == ("3100", "225", "PUMP HOUSE", "04a")
    finally:
        _close(deps)
        db.close()


def test_backup_returns_409_when_maintenance_busy(tmp_path: Path) -> None:
    from dds_core.domain.maintenance import MaintenanceBusyError

    def busy(*_args):
        raise MaintenanceBusyError("restore")

    deps = _deps(tmp_path, database_maintenance_service=SimpleNamespace(backup=busy))
    with _client(deps) as client:
        assert client.post("/api/database/backup").status_code == 409
    _close(deps)


def test_restore_returns_409_when_maintenance_busy(tmp_path: Path) -> None:
    from dds_core.domain.maintenance import MaintenanceBusyError

    def busy(*_args):
        raise MaintenanceBusyError("backup")

    service = SimpleNamespace(
        candidates=lambda _p: [{"path": "/backup/a.db"}],
        restore=busy,
    )
    deps = _deps(
        tmp_path,
        database_mode="recovery",
        database_maintenance_service=service,
    )
    with _client(deps) as client:
        response = client.post(
            "/api/database/restore",
            json={"backup_path": "/backup/a.db", "confirm": True},
        )
    assert response.status_code == 409
    _close(deps)


def test_background_backup_reports_progress(tmp_path: Path) -> None:
    def backup(_active, _original, keep=0, progress=None):
        if progress is not None:
            progress("snapshot", 1, 2)
            progress("verify", 2, 2)
        return {"backup": "/tmp/b.db", "documents": 0, "quick_check": "ok"}

    deps = _deps(tmp_path, database_maintenance_service=SimpleNamespace(backup=backup))
    with _client(deps) as client:
        response = client.post("/api/database/backup?background=true")
        assert response.status_code == 202
        operation_id = response.json()["operation_id"]
        for _ in range(50):
            state = client.get(f"/api/database/operations/{operation_id}").json()
            if state["status"] in {"done", "failed"}:
                break
        assert state["status"] == "done", state
        assert state["progress"] == 100.0
    _close(deps)


def test_background_restore_reports_progress(tmp_path: Path) -> None:
    def restore(_original, _backup, progress=None):
        if progress is not None:
            progress("materialize", 1, 2)
            progress("replace", 2, 2)
        return {"restored": True}

    service = SimpleNamespace(
        candidates=lambda _p: [{"path": "/backup/a.db"}],
        restore=restore,
    )
    deps = _deps(
        tmp_path,
        database_mode="recovery",
        database_maintenance_service=service,
    )
    with _client(deps) as client:
        response = client.post(
            "/api/database/restore?background=true",
            json={"backup_path": "/backup/a.db", "confirm": True},
        )
        assert response.status_code == 202
        operation_id = response.json()["operation_id"]
        for _ in range(50):
            state = client.get(f"/api/database/operations/{operation_id}").json()
            if state["status"] in {"done", "failed"}:
                break
        assert state["status"] == "done", state
        assert state["progress"] == 100.0
    _close(deps)


def test_background_health_reports_completion(tmp_path: Path) -> None:
    service = SimpleNamespace(
        health=lambda _active, _original, _deep: {
            "active": {"exists": True, "error": ""},
            "original": {"exists": True, "error": ""},
            "recommendations": [],
        }
    )
    deps = _deps(tmp_path, database_maintenance_service=service)
    with _client(deps) as client:
        response = client.get("/api/database/health?background=true")
        assert response.status_code == 202
        operation_id = response.json()["operation_id"]
        for _ in range(50):
            state = client.get(f"/api/database/operations/{operation_id}").json()
            if state["status"] in {"done", "failed"}:
                break
        assert state["status"] == "done", state
        assert state["result"]["active"]["exists"] is True
    _close(deps)
