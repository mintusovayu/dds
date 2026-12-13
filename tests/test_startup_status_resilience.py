"""Startup status must survive Windows replace/lock failures."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from dds_web.bootstrap import startup_status


def test_replace_retries_permission_error(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    target = tmp_path / "status.json"
    calls = {"n": 0}
    real_replace = os.replace

    def flaky(src, dst):
        calls["n"] += 1
        if calls["n"] <= 2:
            raise PermissionError("locked")
        return real_replace(src, dst)

    monkeypatch.setattr(startup_status.os, "replace", flaky)
    payload = startup_status.write_startup_status(target, phase="database", message="backup")
    assert "write_error" not in payload
    assert target.is_file()
    assert calls["n"] == 3


def test_replace_does_not_kill_caller_after_retries(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    target = tmp_path / "status.json"

    def always_locked(_src, _dst):
        raise PermissionError("locked")

    monkeypatch.setattr(startup_status.os, "replace", always_locked)
    payload = startup_status.write_startup_status(target, phase="database")
    assert payload["write_error"]
    assert not target.exists()
