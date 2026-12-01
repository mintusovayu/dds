"""Phase F reproducibility and configuration guards."""

from __future__ import annotations

import json
from pathlib import Path

from dds_web.bootstrap.config_contract import validate_config


def test_config_example_is_valid_contract() -> None:
    path = Path("config.json.example")
    check = validate_config(
        json.loads(path.read_text(encoding="utf-8")),
        str(path),
        check_paths=False,
    )
    assert check.ok, check.errors
    assert "tqr_registry_path" in check.resolved["dds"]


def test_deployment_docs_use_single_root() -> None:
    source = Path("docs/deployment.md").read_text(encoding="utf-8")
    assert "/opt/dds/python" not in source
    assert "/opt/dds/.venv/bin/python" in source


def test_auth_has_no_unused_aliases() -> None:
    source = Path("dds_web/auth.py").read_text(encoding="utf-8")
    assert "CurrentSessionDep" not in source
    assert "AdminPageDep" not in source
    assert "OptionalSessionDep" not in source
