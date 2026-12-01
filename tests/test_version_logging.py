"""Проверки версионности в событии запуска приложения."""

from __future__ import annotations

from pathlib import Path

from dds_core.domain import config as core_config
from dds_core.domain.events import ApplicationStarted

ROOT = Path(__file__).resolve().parents[1]
STARTUP = (ROOT / "dds_web" / "bootstrap" / "startup.py").read_text(encoding="utf-8")


def test_app_started_contains_app_and_database_versions() -> None:
    event = ApplicationStarted(
        version=core_config.APP_VERSION,
        build_hash="test-build",
        db_schema_version=15,
        db_schema_target=15,
        config_path="config.json",
    )
    payload = event.to_dict()
    assert payload["version"] == core_config.APP_VERSION
    assert payload["build_hash"] == "test-build"
    assert payload["db_schema_version"] == 15
    assert payload["db_schema_target"] == 15


def test_startup_passes_database_schema_version_to_event() -> None:
    assert 'getattr(components, "database_manager", None)' in STARTUP
    assert "database_manager.get_schema_version()" in STARTUP
    assert "database_manager.schema_status().target_version" in STARTUP
    assert 'os.environ.get("DDS_BUILD_HASH") or core_config.APP_VERSION' in STARTUP
    assert "run_id = str(uuid.uuid4())" in STARTUP
    assert "set_log_context(" in STARTUP
    assert "resolve_log_file_path(config, config_path)" in STARTUP
    assert "db_id = os.path.basename(active_db_path)" in STARTUP
