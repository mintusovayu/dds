"""Aspect catalog completeness and report contracts."""

from __future__ import annotations

import json
from pathlib import Path

from tools.check_aspects import load_catalog, main, report, validate


def test_catalog_has_no_completeness_gaps() -> None:
    errors, aspects = validate(load_catalog())
    assert not errors, errors
    assert aspects


def test_backup_aspect_is_a_closed_review_slice() -> None:
    catalog = load_catalog()
    errors, aspects = validate(catalog)
    assert not errors
    data = report(aspects["backup_restore"], aspects)
    assert data["entrypoints"]
    assert any(item.endswith("database_backup.py") for item in data["files"])
    assert any(item["id"] == "maintenance-exclusive" for item in data["invariants"])
    assert any(item["id"] == "maintenance" for item in data["states"])
    assert "database_storage" in data["depends_on"]


def test_aspect_command_check_passes() -> None:
    assert main(["--check"]) == 0


def test_aspect_command_reports_json(capsys) -> None:
    assert main(["--aspect", "supervisor_control", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["id"] == "supervisor_control"
    assert payload["tests"]


def test_unknown_aspect_fails(capsys) -> None:
    assert main(["--aspect", "does-not-exist"]) == 2


def test_unowned_file_is_reported(tmp_path: Path) -> None:
    (tmp_path / "run.py").write_text("VALUE = 1\n", encoding="utf-8")
    (tmp_path / "other.py").write_text("VALUE = 2\n", encoding="utf-8")
    catalog = {
        "version": 1,
        "scope": {"include": ["*.py"], "exclude": []},
        "aspects": [
            {
                "id": "only_run",
                "title": "Run",
                "summary": "Only run.py",
                "entrypoints": ["run.py"],
                "files": ["run.py"],
                "tests": ["tests/test_aspect_catalog.py"],
                "invariants": [
                    {
                        "id": "run",
                        "statement": "run is present",
                        "checks": ["tests/test_aspect_catalog.py"],
                    }
                ],
                "depends_on": [],
            }
        ],
    }
    errors, _ = validate(catalog, tmp_path)
    assert any("other.py" in error for error in errors)
