"""Тесты helper-модулей bootstrap и application."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from dds_core.application.database_maintenance_service import (
    DatabaseMaintenanceService,
)
from dds_core.application.document_cache import DocumentCache
from dds_core.application.reference_data_initializer import (
    ReferenceDataInitializer,
)
from dds_core.domain.models import DocumentMetadata
from dds_web.bootstrap.app_state import StartupTasks, bind_app_state
from dds_web.bootstrap.auth_setup import _env_var_name, create_auth_service
from dds_web.bootstrap.auto_login_setup import configure_auto_login


class _FakeDB:
    def __init__(self) -> None:
        self.count = 0
        self.queries: list[tuple[str, tuple]] = []

    def execute(self, _query: str) -> list[tuple[int]]:
        return [(self.count,)]

    def execute_write_many(self, queries: list[tuple[str, tuple]]) -> None:
        self.queries = queries


def _reference_json(path, *, object_codes=("1000",)) -> None:
    payload = {
        "objects": {
            "codes": list(object_codes),
            "aliases_en": [{"alias": "station", "code": "1000"}],
            "aliases_ru": [{"alias": "станция", "code": "1000"}],
        },
        "disciplines": {"codes": ["214"], "aliases_en": [], "aliases_ru": []},
        "documentTypes": {"codes": ["DTL"], "aliases_en": [], "aliases_ru": []},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_reference_initializer_success_and_idempotency(tmp_path) -> None:
    path = tmp_path / "refs.json"
    _reference_json(path)
    db = _FakeDB()
    initializer = ReferenceDataInitializer(db, str(path))
    result = initializer.initialize()
    assert result == {"codes_inserted": 3, "aliases_inserted": 2}
    assert len(db.queries) == 5

    db.count = 1
    assert initializer.initialize() == {
        "codes_inserted": 0,
        "aliases_inserted": 0,
    }


def test_reference_initializer_bad_json_returns_zero(tmp_path) -> None:
    path = tmp_path / "bad.json"
    path.write_text("{", encoding="utf-8")
    assert ReferenceDataInitializer(_FakeDB(), str(path)).initialize() == {
        "codes_inserted": 0,
        "aliases_inserted": 0,
    }


class _FakeDocumentRepository:
    def load_all(self) -> dict[str, DocumentMetadata]:
        return {"a.pdf": DocumentMetadata("d1", "hash1", 10, "2026-01-01")}


def test_document_cache_roundtrip() -> None:
    cache = DocumentCache(_FakeDocumentRepository())
    cache.load()
    assert cache.get_by_path("a.pdf") == ("d1", "hash1", 10, "2026-01-01")
    assert cache.get_by_path("missing.pdf") is None
    assert cache.get_doc_id_by_hash("hash1") == "d1"
    cache.register_hash("hash2", "d2")
    assert cache.get_doc_id_by_hash("hash2") == "d2"


def test_auth_setup_env_and_config_fallback(monkeypatch) -> None:
    config = {
        "auth": {"users": [{"username": "admin", "password": "StrongPass1!", "role": "admin"}]}
    }
    monkeypatch.delenv("DDS_USER_ADMIN_PASSWORD", raising=False)
    service = create_auth_service(config)
    assert service.login("admin", "StrongPass1!") is not None

    monkeypatch.setenv("DDS_USER_ADMIN_PASSWORD", "EnvPass12!")
    service = create_auth_service(config)
    assert service.login("admin", "EnvPass12!") is not None
    assert _env_var_name("john.doe", "PASSWORD") == "DDS_USER_JOHN_DOE_PASSWORD"


def test_auto_login_setup_and_invalid_cidr(monkeypatch) -> None:
    config = {
        "auth": {
            "users": [{"username": "admin", "password": "StrongPass1!", "role": "admin"}],
            "auto_login": {
                "enabled": True,
                "allowed_networks": ["10.0.0.0/8"],
                "ip_user_map": {"10.1.2.3": "admin"},
            },
        }
    }
    service = create_auth_service(config)
    result = configure_auto_login(config, service)
    assert result.enabled is True
    assert str(next(iter(result.allowed_networks))) == "10.0.0.0/8"

    config["auth"]["auto_login"]["allowed_networks"] = ["not-a-cidr"]
    with pytest.raises(RuntimeError):
        configure_auto_login(config, service)


class _FakeBackend:
    def inspect_database(self, path: str, deep: bool = False) -> dict:
        return {"path": path, "deep": deep}

    def recommendations(self, active, original) -> list[str]:
        return ["ok"]

    def list_backup_candidates(self, original_path: str) -> list[dict]:
        return [{"path": "backup.db"}]

    def create_compressed_backup(
        self, db_path: str, backup_dir: str, keep: int = 0, progress=None
    ) -> dict:
        return {"backup": backup_dir, "source": db_path, "keep": keep}

    def restore_from_backup(self, original_path: str, backup_path: str, progress=None) -> dict:
        return {"restored": True, "path": original_path, "from": backup_path}


def test_database_maintenance_service_delegates() -> None:
    service = DatabaseMaintenanceService(_FakeBackend())
    health = service.health("/active.db", "/original.db", deep=True)
    assert health["active"]["deep"] is True
    assert health["recommendations"] == ["ok"]
    assert service.candidates("/original.db") == [{"path": "backup.db"}]
    assert service.backup("/active.db", "/original.db")["source"] == "/active.db"
    assert service.restore("/original.db", "/b.db")["restored"] is True


def test_bind_app_state_sets_attributes() -> None:
    app = SimpleNamespace(state=SimpleNamespace())
    components = SimpleNamespace()
    runtime = SimpleNamespace(
        event_bus=object(),
        logging_subscriber=object(),
        api_executor=object(),
        scan_executor=object(),
        preview_executor=object(),
        process_runner=object(),
    )
    context = SimpleNamespace(
        api_context=object(),
        word_index_cache=object(),
        document_relation_service=object(),
    )
    tasks = StartupTasks(*(object() for _ in range(4)))
    bind_app_state(
        app,
        components=components,
        auth_service=object(),
        runtime=runtime,
        context=context,
        tasks=tasks,
        database_mode="normal",
        active_db_path="/a.db",
        original_db_path="/o.db",
        degraded_reason="",
        recovery_source="",
        auto_login_config=object(),
    )
    assert app.state.components is components
    assert app.state.database_mode == "normal"
    assert app.state.relation_refresh_task is tasks.relation_refresh


def test_auth_setup_skips_existing_shared_users(tmp_path, capsys) -> None:
    from dds_core.infrastructure.sqlite_auth_store import SqliteAuthStore

    config = {
        "auth": {"users": [{"username": "admin", "password": "StrongPass1!", "role": "admin"}]}
    }
    store = SqliteAuthStore(tmp_path / "auth.sqlite")
    try:
        first = create_auth_service(config, store=store)
        second = create_auth_service(config, store=store)
        assert first.user_exists("admin")
        assert second.user_exists("admin")
        out = capsys.readouterr().out
        assert "уже есть в shared auth store" in out
    finally:
        store.close()


def test_database_maintenance_health_deduplicates_same_path(tmp_path: Path) -> None:
    class _Backend:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def inspect_database(self, path: str, deep: bool = False) -> dict:
            self.calls.append(path)
            return {"path": path, "deep": deep}

        def recommendations(self, active: dict, original: dict) -> list[str]:
            return []

    backend = _Backend()
    service = DatabaseMaintenanceService(backend)
    path = str(tmp_path / "dds.db")
    result = service.health(path, path)
    assert backend.calls == [path]
    assert result["active"] == result["original"]
