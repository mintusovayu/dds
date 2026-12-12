#!/usr/bin/env python3
"""Validate DDS behavior contracts and their traceability.

Every contract belongs to an aspect and declares commands, state machines,
invariants, locks, events and condition tables.  Every behavioral item must
point to an executable test.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.check_aspects import load_catalog, validate  # noqa: E402

BEHAVIOR_DIR = ROOT / "architecture" / "behavior"
REQUIRED = BEHAVIOR_DIR / "required.yaml"


def _items(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _exists_ref(ref: str, root: Path) -> bool:
    if any(char in ref for char in "*?["):
        return any(root.glob(ref))
    return (root / ref).is_file()


def _test_refs(items: list[Any], where: str, errors: list[str], root: Path) -> None:
    for test in items:
        ref = str(test)
        if not _exists_ref(ref, root):
            errors.append(f"{where}: test not found: {ref}")


def load_contract(path: Path) -> dict[str, Any]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ValueError(f"behavior contract must be a mapping: {path}")
    return raw


def validate_contract(
    path: Path,
    contract: dict[str, Any],
    aspect_ids: set[str],
    errors: list[str],
    root: Path = ROOT,
) -> None:
    name = path.name
    aspect = str(contract.get("aspect") or "")
    if aspect not in aspect_ids:
        errors.append(f"{name}: unknown aspect {aspect!r}")
    if not isinstance(contract.get("version"), int):
        errors.append(f"{name}: version must be an integer")
    if not _items(contract.get("invariants")):
        errors.append(f"{name}: at least one invariant is required")
    if not any(_items(contract.get(key)) for key in ("commands", "state_machines", "conditions")):
        errors.append(f"{name}: at least one command/state machine/condition is required")

    command_ids: set[str] = set()
    for command in _items(contract.get("commands")):
        if not isinstance(command, dict):
            errors.append(f"{name}: command must be a mapping")
            continue
        cid = str(command.get("id") or "")
        if not cid or cid in command_ids:
            errors.append(f"{name}: command id missing/duplicate: {cid!r}")
        command_ids.add(cid)
        for key in ("entrypoint", "preconditions", "effects", "tests"):
            if key not in command:
                errors.append(f"{name}/{cid}: command requires {key}")
        _test_refs(_items(command.get("tests")), f"{name}/{cid}", errors, root)
        for failure in _items(command.get("failure_modes")):
            if not isinstance(failure, dict) or "code" not in failure or "when" not in failure:
                errors.append(f"{name}/{cid}: failure_mode requires code/when")

    machine_ids: set[str] = set()
    for machine in _items(contract.get("state_machines")):
        if not isinstance(machine, dict):
            errors.append(f"{name}: state_machine must be a mapping")
            continue
        mid = str(machine.get("id") or "")
        if not mid or mid in machine_ids:
            errors.append(f"{name}: state machine id missing/duplicate: {mid!r}")
        machine_ids.add(mid)
        states = {str(item) for item in _items(machine.get("states"))}
        initial = str(machine.get("initial") or "")
        if not states or initial not in states:
            errors.append(f"{name}/{mid}: initial state must be declared")
        transition_ids: set[str] = set()
        for transition in _items(machine.get("transitions")):
            if not isinstance(transition, dict):
                errors.append(f"{name}/{mid}: transition must be a mapping")
                continue
            tid = str(transition.get("id") or "")
            if not tid or tid in transition_ids:
                errors.append(f"{name}/{mid}: transition id missing/duplicate: {tid!r}")
            transition_ids.add(tid)
            source = str(transition.get("from") or "")
            target = str(transition.get("to") or "")
            if source not in states or target not in states:
                errors.append(f"{name}/{mid}/{tid}: unknown state {source!r}->{target!r}")
            if not transition.get("event"):
                errors.append(f"{name}/{mid}/{tid}: transition requires event name (event:)")
            _test_refs(_items(transition.get("tests")), f"{name}/{mid}/{tid}", errors, root)

    invariant_ids: set[str] = set()
    for invariant in _items(contract.get("invariants")):
        if not isinstance(invariant, dict):
            errors.append(f"{name}: invariant must be a mapping")
            continue
        iid = str(invariant.get("id") or "")
        if not iid or iid in invariant_ids:
            errors.append(f"{name}: invariant id missing/duplicate: {iid!r}")
        invariant_ids.add(iid)
        for key in ("statement", "enforcement", "tests"):
            if key not in invariant:
                errors.append(f"{name}/{iid}: invariant requires {key}")
        _test_refs(_items(invariant.get("tests")), f"{name}/{iid}", errors, root)

    lock_ids: set[str] = set()
    for lock in _items(contract.get("locks")):
        if not isinstance(lock, dict):
            errors.append(f"{name}: lock must be a mapping")
            continue
        lid = str(lock.get("id") or "")
        if not lid or lid in lock_ids:
            errors.append(f"{name}: lock id missing/duplicate: {lid!r}")
        lock_ids.add(lid)
        for key in ("scope", "order", "stale_after", "release", "tests"):
            if key not in lock:
                errors.append(f"{name}/{lid}: lock requires {key}")
        if not isinstance(lock.get("order"), int):
            errors.append(f"{name}/{lid}: lock order must be an integer")
        _test_refs(_items(lock.get("tests")), f"{name}/{lid}", errors, root)

    event_ids: set[str] = set()
    for event in _items(contract.get("events")):
        if not isinstance(event, dict):
            errors.append(f"{name}: event must be a mapping")
            continue
        eid = str(event.get("id") or "")
        if not eid or eid in event_ids:
            errors.append(f"{name}: event id missing/duplicate: {eid!r}")
        event_ids.add(eid)
        for key in ("producer", "consumers", "ordering", "tests"):
            if key not in event:
                errors.append(f"{name}/{eid}: event requires {key}")
        if not _items(event.get("consumers")):
            errors.append(f"{name}/{eid}: event needs a consumer")
        _test_refs(_items(event.get("tests")), f"{name}/{eid}", errors, root)

    condition_ids: set[str] = set()
    for condition in _items(contract.get("conditions")):
        if not isinstance(condition, dict):
            errors.append(f"{name}: condition must be a mapping")
            continue
        cid = str(condition.get("id") or "")
        if not cid or cid in condition_ids:
            errors.append(f"{name}: condition id missing/duplicate: {cid!r}")
        condition_ids.add(cid)
        rows = _items(condition.get("table"))
        if not rows:
            errors.append(f"{name}/{cid}: condition table is empty")
        for row in rows:
            if not isinstance(row, dict) or "result" not in row:
                errors.append(f"{name}/{cid}: each condition row needs result")


def load_all(
    root: Path = ROOT,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    errors: list[str] = []
    required_raw = yaml.safe_load(REQUIRED.read_text(encoding="utf-8"))
    required = [str(item) for item in _items((required_raw or {}).get("required_aspects"))]
    aspect_errors, aspects = validate(load_catalog(root / "architecture" / "aspects.yaml"), root)
    errors.extend(aspect_errors)
    aspect_ids = set(aspects)
    contracts: dict[str, dict[str, Any]] = {}
    for path in sorted((root / "architecture" / "behavior").glob("*.yaml")):
        if path.name == "required.yaml":
            continue
        try:
            contract = load_contract(path)
        except (OSError, ValueError, yaml.YAMLError) as exc:
            errors.append(f"{path.name}: {exc}")
            continue
        validate_contract(path, contract, aspect_ids, errors, root)
        aspect = str(contract.get("aspect") or "")
        if aspect in contracts:
            errors.append(f"duplicate behavior contract for aspect {aspect}")
        contracts[aspect] = contract
    for aspect in required:
        if aspect not in contracts:
            errors.append(f"required aspect has no behavior contract: {aspect}")
    return contracts, errors


def report(contract: dict[str, Any]) -> dict[str, Any]:
    return {
        "aspect": contract.get("aspect"),
        "commands": [item.get("id") for item in _items(contract.get("commands"))],
        "state_machines": [
            {
                "id": item.get("id"),
                "initial": item.get("initial"),
                "states": item.get("states"),
                "transitions": [t.get("id") for t in _items(item.get("transitions"))],
            }
            for item in _items(contract.get("state_machines"))
        ],
        "invariants": [item.get("id") for item in _items(contract.get("invariants"))],
        "locks": [item.get("id") for item in _items(contract.get("locks"))],
        "events": [item.get("id") for item in _items(contract.get("events"))],
        "conditions": [item.get("id") for item in _items(contract.get("conditions"))],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--aspect")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        contracts, errors = load_all()
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.aspect:
        contract = contracts.get(args.aspect)
        if contract is None:
            print(f"ERROR: unknown behavior aspect {args.aspect}", file=sys.stderr)
            return 2
        data = report(contract)
        print(
            json.dumps(data, ensure_ascii=False, indent=2)
            if args.json
            else "\n".join(f"{key}: {value}" for key, value in data.items())
        )
    if errors:
        for error in errors:
            print(f"BEHAVIOR ERROR: {error}", file=sys.stderr)
        return 1
    if args.check and not args.aspect:
        print(f"behavior OK: {len(contracts)} contracts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
