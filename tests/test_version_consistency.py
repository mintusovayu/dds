"""APP_VERSION and package version must move together."""

from __future__ import annotations

import tomllib
from pathlib import Path

from dds_core.domain.config import APP_VERSION


def test_app_version_matches_pyproject() -> None:
    project = tomllib.loads(
        (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8")
    )
    assert project["project"]["version"] == APP_VERSION
