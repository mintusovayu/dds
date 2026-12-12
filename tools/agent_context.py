#!/usr/bin/env python3
"""Build a bounded context pack for one DDS aspect.

The pack is the contract between a human planner and a coding agent.  It
contains references and behavior, not the whole repository.
"""

from __future__ import annotations

import argparse
import json
import sys
from functools import lru_cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.check_aspects import load_catalog, owner_map, report, validate  # noqa: E402
from tools.check_behavior import load_all  # noqa: E402


@lru_cache(maxsize=1)
def _catalog_state() -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    catalog = load_catalog(ROOT / "architecture" / "aspects.yaml")
    errors, aspects = validate(catalog, ROOT)
    if errors:
        raise ValueError("aspect catalog invalid: " + "; ".join(errors))
    return catalog, aspects, owner_map(catalog, ROOT)


@lru_cache(maxsize=1)
def _contract_state() -> tuple[dict[str, Any], list[str]]:
    return load_all(ROOT)


def build(aspect_id: str) -> dict[str, Any]:
    _catalog, aspects, owners = _catalog_state()
    aspect = aspects.get(aspect_id)
    if aspect is None:
        raise ValueError(f"unknown aspect: {aspect_id}")
    data = report(aspect, aspects, ROOT, owners)
    contracts, contract_errors = _contract_state()
    contract = contracts.get(aspect_id)
    if contract_errors and contract is None:
        raise ValueError("behavior catalog invalid: " + "; ".join(contract_errors))
    behavior = {
        "commands": contract.get("commands", []) if contract else [],
        "state_machines": contract.get("state_machines", []) if contract else [],
        "invariants": contract.get("invariants", []) if contract else data["invariants"],
        "locks": contract.get("locks", []) if contract else [],
        "events": contract.get("events", []) if contract else [],
        "conditions": contract.get("conditions", []) if contract else [],
    }
    return {
        "aspect": {
            "id": data["id"],
            "title": data["title"],
            "summary": data["summary"],
            "entrypoints": data["entrypoints"],
            "dependencies": data["depends_on"],
            "influences": data["influences"],
            "external_aspects": data["external_aspects"],
            "behavior_contract": data.get("behavior", ""),
        },
        "files": data["files"],
        "tests": data["tests"],
        "behavior": behavior,
        "acceptance": [
            item.get("statement") for item in behavior["invariants"] if item.get("statement")
        ],
        "agent_rules": [
            "Read the behavior contract before editing.",
            "Edit only files in this aspect slice; report boundary changes.",
            "One writer per aspect; parallelize read/review only.",
            "Update the behavior contract in the same change.",
            "Run aspect tests, full pytest, and the aspects/behavior gates.",
            "Do not claim success without command output.",
        ],
    }


def render(data: dict[str, Any]) -> str:
    aspect = data["aspect"]
    lines = [
        f"# Agent context: {aspect['id']}",
        f"{aspect['title']}",
        "",
        aspect["summary"],
        "",
        "## Behavior contract",
        f"`{aspect.get('behavior_contract') or '-'}`",
        "",
        "## Entrypoints",
        *[f"- `{item}`" for item in aspect["entrypoints"]],
        "",
        "## Aspect files",
        *[f"- `{item}`" for item in data["files"]],
        "",
        "## Behavior",
    ]
    for command in data["behavior"]["commands"]:
        lines.append(f"- command `{command.get('id')}`: `{command.get('entrypoint')}`")
    for machine in data["behavior"]["state_machines"]:
        lines.append(
            f"- state `{machine.get('id')}`: "
            + " / ".join(str(state) for state in machine.get("states", []))
        )
    for invariant in data["behavior"]["invariants"]:
        lines.append(f"- invariant `{invariant.get('id')}`: {invariant.get('statement')}")
    for lock in data["behavior"]["locks"]:
        lines.append(
            f"- lock `{lock.get('id')}`: scope={lock.get('scope')} order={lock.get('order')}"
        )
    for event in data["behavior"]["events"]:
        lines.append(
            f"- event `{event.get('id')}`: {event.get('producer')} → {event.get('consumers')}"
        )
    lines += [
        "",
        "## Tests",
        *[f"- `{item}`" for item in data["tests"]],
        "",
        "## Boundaries",
        f"- dependencies: {', '.join(aspect['dependencies']) or '-'}",
        f"- declared influences: {', '.join(aspect['influences']) or '-'}",
        f"- imported external aspects: {', '.join(aspect['external_aspects']) or '-'}",
        "",
        "## Acceptance",
        *[f"- {item}" for item in data["acceptance"]],
        "",
        "## Agent rules",
        *[f"- {item}" for item in data["agent_rules"]],
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aspect", required=True)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--budget", type=int, default=20_000)
    args = parser.parse_args(argv)
    try:
        data = build(args.aspect)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    text = json.dumps(data, ensure_ascii=False, indent=2) if args.json else render(data)
    if len(text) > args.budget:
        print(f"ERROR: context pack exceeds budget: {len(text)} > {args.budget}", file=sys.stderr)
        return 2
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
