"""Phase A composition helpers."""

from __future__ import annotations

from pathlib import Path

import pytest
from dds_web.bootstrap.dwg import (
    DwgRuntimeConfig,
    create_dwg_components,
    create_dwg_text_index_service,
    dwg_enabled,
    dwg_text_indexing_enabled,
)


def _config() -> dict:
    return {"dds": {}, "dwg": {}}


def test_disabled_and_config_resolution(tmp_path: Path) -> None:
    assert dwg_enabled({"DDS_DWG_ENABLED": "0"}) is False
    assert create_dwg_components(_config(), str(tmp_path / "db"), environ={"DDS_DWG_ENABLED": "0"}) is None
    config = DwgRuntimeConfig.from_config(
        _config(),
        str(tmp_path / "db"),
        {
            "DDS_DWG_EXTRACTOR_BIN": str(tmp_path / "extract"),
            "DDS_DWG_MAX_FILE_MB": "2",
            "DDS_DWG_MAX_ENTITIES": "17",
            "DDS_DWG_TIMEOUT_SECONDS": "9",
        },
    )
    assert config.binary_path == str(tmp_path / "extract")
    assert config.limits.max_file_bytes == 2 * 1024 * 1024
    assert config.limits.max_entities == 17
    assert config.limits.timeout_seconds == 9


def test_invalid_limits_are_rejected() -> None:
    with pytest.raises(ValueError):
        DwgRuntimeConfig.from_config(
            _config(), "db", {"DDS_DWG_MAX_ENTITIES": "0"}
        )
    with pytest.raises(ValueError):
        DwgRuntimeConfig.from_config(
            _config(), "db", {"DDS_DWG_TIMEOUT_SECONDS": "nope"}
        )


def test_components_can_be_built_with_explicit_binary(tmp_path: Path) -> None:
    binary = tmp_path / "extract"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    components = create_dwg_components(
        _config(),
        str(tmp_path / "db"),
        environ={
            "DDS_DWG_EXTRACTOR_BIN": str(binary),
            "DDS_DWG_CACHE_DIR": str(tmp_path / "cache"),
        },
    )
    assert components is not None
    assert components.cache.root == tmp_path / "cache"
    assert components.extraction_service.limits.max_entities > 0


def test_default_cache_is_next_to_db(tmp_path: Path) -> None:
    config = DwgRuntimeConfig.from_config(_config(), str(tmp_path / "dds.db"), {})
    assert config.cache_directory == str(tmp_path / "dwg-cache")


def test_non_dict_dwg_section_is_ignored(tmp_path: Path) -> None:
    config = DwgRuntimeConfig.from_config(
        {"dwg": "bad"}, str(tmp_path / "dds.db"), {}
    )
    assert config.binary_path == "dds-dwg-extract"


def test_text_index_service_is_composed_from_db(tmp_path: Path) -> None:
    from dds_core.infrastructure.database import DatabaseManager
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        DatabaseManager(db).ensure_all()
        service = create_dwg_text_index_service(db)
        assert service.search("nothing") == []
    finally:
        db.close()


def test_dwg_text_indexing_is_opt_in(tmp_path: Path) -> None:
    from dds_core.infrastructure.sqlite_adapter import SQLiteAdapter

    binary = tmp_path / "extract"
    binary.write_text("#!/bin/sh\n", encoding="utf-8")
    binary.chmod(0o755)
    db = SQLiteAdapter(str(tmp_path / "dds.db"))
    try:
        base_env = {
            "DDS_DWG_EXTRACTOR_BIN": str(binary),
            "DDS_DWG_CACHE_DIR": str(tmp_path / "cache"),
        }
        assert dwg_text_indexing_enabled(base_env) is False
        disabled = create_dwg_components(_config(), str(tmp_path / "dds.db"), environ=base_env, db=db)
        assert disabled is not None and disabled.text_indexing_service is None

        enabled = create_dwg_components(
            _config(),
            str(tmp_path / "dds.db"),
            environ={**base_env, "DDS_DWG_TEXT_INDEXING": "1"},
            db=db,
        )
        assert enabled is not None and enabled.text_indexing_service is not None
    finally:
        db.close()
