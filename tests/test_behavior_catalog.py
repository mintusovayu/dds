"""Behavior contracts and agent context completeness."""

from __future__ import annotations

import json

import pytest
from tools.agent_context import build
from tools.check_behavior import load_all, main


def test_behavior_contracts_are_valid_and_required() -> None:
    contracts, errors = load_all()
    assert not errors, errors
    assert len(contracts) == 33
    assert {
        "backup_restore",
        "startup_lifecycle",
        "supervisor_control",
        "scan_indexing",
        "rust_code_quality",
        "zig_code_quality",
        "target_platform",
    } <= set(contracts)
    for contract in contracts.values():
        assert contract["invariants"]
        assert any(contract.get(key) for key in ("commands", "state_machines", "conditions"))


def test_behavior_command_passes() -> None:
    assert main(["--check"]) == 0


def test_agent_context_is_bounded_and_complete() -> None:
    data = build("backup_restore")
    assert data["aspect"]["id"] == "backup_restore"
    assert data["files"]
    assert data["tests"]
    assert data["behavior"]["state_machines"]
    assert data["behavior"]["locks"]
    assert data["behavior"]["events"]
    assert data["acceptance"]
    assert "Read the behavior contract" in data["agent_rules"][0]


def test_agent_context_json_is_machine_readable(capsys: pytest.CaptureFixture[str]) -> None:
    from tools.agent_context import main as context_main

    assert context_main(["--aspect", "scan_indexing", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["aspect"]["id"] == "scan_indexing"
    assert payload["behavior"]["state_machines"]
