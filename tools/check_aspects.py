#!/usr/bin/env python3
"""Validate and report DDS aspect slices.

An aspect is a closed-world review unit: entrypoints, files, tests,
invariants, state machines and declared dependencies.  The catalog is the
source of truth in ``architecture/aspects.yaml``.
"""

from __future__ import annotations

import argparse
import ast
import fnmatch
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

try:
    import yaml
except ImportError as exc:  # pragma: no cover - environment guard
    raise SystemExit("PyYAML is required for aspect checks") from exc

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "architecture" / "aspects.yaml"


@dataclass(frozen=True)
class Aspect:
    id: str
    title: str
    summary: str
    entrypoints: tuple[str, ...]
    files: tuple[str, ...]
    tests: tuple[str, ...]
    invariants: tuple[dict[str, Any], ...]
    states: tuple[dict[str, Any], ...]
    depends_on: tuple[str, ...]
    influences: tuple[str, ...]
    behavior: str


def _strings(value: Any) -> tuple[str, ...]:
    return tuple(str(item) for item in value) if isinstance(value, list) else ()


def load_catalog(path: str | Path = DEFAULT_CATALOG) -> dict[str, Any]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("aspects"), list):
        raise ValueError("aspect catalog must contain an aspects list")
    return raw


def owner_map(catalog: dict[str, Any], root: Path = ROOT) -> dict[str, str]:
    """Map every scoped file to its first matching primary owner."""
    ownership = catalog.get("ownership") or {}
    default = str(ownership.get("default") or "platform_shared")
    rules = ownership.get("rules") or ()
    rule_files: list[tuple[set[str], str]] = []
    for rule in rules:
        if not isinstance(rule, list) or len(rule) != 2:
            continue
        pattern, aspect_id = str(rule[0]), str(rule[1])
        rule_files.append((matched_files((pattern,), root), aspect_id))
    result: dict[str, str] = {}
    for relative in sorted(scope_files(catalog, root)):
        owner = default
        for files, aspect_id in rule_files:
            if relative in files:
                owner = aspect_id
                break
        result[relative] = owner
    return result


def parse_aspect(raw: dict[str, Any]) -> Aspect:
    return Aspect(
        id=str(raw["id"]),
        title=str(raw.get("title", "")),
        summary=str(raw.get("summary", "")),
        entrypoints=_strings(raw.get("entrypoints")),
        files=_strings(raw.get("files")),
        tests=_strings(raw.get("tests")),
        invariants=tuple(raw.get("invariants") or ()),
        states=tuple(raw.get("states") or ()),
        depends_on=_strings(raw.get("depends_on")),
        influences=_strings(raw.get("influences")),
        behavior=str(raw.get("behavior") or ""),
    )


def scope_files(catalog: dict[str, Any], root: Path = ROOT) -> set[str]:
    scope = catalog.get("scope") or {}
    included: set[str] = set()
    for pattern in scope.get("include") or ():
        included.update(
            path.relative_to(root).as_posix() for path in root.glob(str(pattern)) if path.is_file()
        )
    excluded = set(scope.get("exclude") or ())
    return {
        path for path in included if not any(fnmatch.fnmatch(path, pattern) for pattern in excluded)
    }


def matched_files(patterns: tuple[str, ...], root: Path = ROOT) -> set[str]:
    result: set[str] = set()
    for pattern in patterns:
        result.update(
            path.relative_to(root).as_posix() for path in root.glob(pattern) if path.is_file()
        )
    return result


def _entry_path(entrypoint: str) -> str:
    return entrypoint.split("::", 1)[0]


def _imports(path: Path, root: Path) -> set[str]:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError):
        return set()
    package = path.parent.relative_to(root)
    result: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                parts = list(package.parts)
                if node.level > 1:
                    parts = parts[: -(node.level - 1)]
                module = ".".join([*parts, node.module]) if node.module else ".".join(parts)
            else:
                module = node.module or ""
            names = [module]
        else:
            continue
        for name in names:
            target = root / Path(*name.split("."))
            candidate = target.with_suffix(".py")
            if candidate.is_file():
                result.add(candidate.relative_to(root).as_posix())
            init = target / "__init__.py"
            if init.is_file():
                result.add(init.relative_to(root).as_posix())
    return result


def validate(
    catalog: dict[str, Any],
    root: Path = ROOT,
) -> tuple[list[str], dict[str, Aspect]]:
    errors: list[str] = []
    aspects: dict[str, Aspect] = {}
    raw_aspects = catalog.get("aspects") or []
    for raw in raw_aspects:
        if not isinstance(raw, dict):
            errors.append("aspect entry must be a mapping")
            continue
        try:
            aspect = parse_aspect(raw)
        except KeyError as exc:
            errors.append(f"aspect missing key: {exc}")
            continue
        if aspect.id in aspects:
            errors.append(f"duplicate aspect id: {aspect.id}")
        aspects[aspect.id] = aspect
        if not aspect.title or not aspect.summary:
            errors.append(f"{aspect.id}: title and summary are required")
        if not aspect.entrypoints:
            errors.append(f"{aspect.id}: entrypoints are required")
        if not aspect.files:
            errors.append(f"{aspect.id}: files are required")
        if not aspect.tests:
            errors.append(f"{aspect.id}: tests are required")
        if not aspect.invariants:
            errors.append(f"{aspect.id}: at least one invariant is required")
        if aspect.behavior and not (root / aspect.behavior).is_file():
            errors.append(f"{aspect.id}: behavior contract missing: {aspect.behavior}")
        for entrypoint in aspect.entrypoints:
            if not (root / _entry_path(entrypoint)).exists():
                errors.append(f"{aspect.id}: entrypoint missing: {entrypoint}")
        if aspect.files and not matched_files(aspect.files, root):
            errors.append(f"{aspect.id}: file patterns match nothing")
        if aspect.tests and not matched_files(aspect.tests, root):
            errors.append(f"{aspect.id}: test patterns match nothing")
        for invariant in aspect.invariants:
            inv_id = str(invariant.get("id") or "")
            statement = str(invariant.get("statement") or "")
            checks = _strings(invariant.get("checks"))
            if not inv_id or not statement or not checks:
                errors.append(f"{aspect.id}: invariant requires id/statement/checks")
                continue
            if not matched_files(checks, root):
                errors.append(f"{aspect.id}/{inv_id}: check patterns match nothing")
        for machine in aspect.states:
            machine_id = str(machine.get("id") or "")
            states = set(_strings(machine.get("states")))
            transitions = machine.get("transitions") or ()
            if not machine_id or not states:
                errors.append(f"{aspect.id}: state machine requires id/states")
            for transition in transitions:
                if (
                    len(transition) != 2
                    or str(transition[0]) not in states
                    or str(transition[1]) not in states
                ):
                    errors.append(f"{aspect.id}/{machine_id}: invalid transition {transition}")
            if not matched_files(_strings(machine.get("checks")), root):
                errors.append(f"{aspect.id}/{machine_id}: state checks match nothing")

    for aspect in aspects.values():
        for dependency in aspect.depends_on:
            if dependency not in aspects:
                errors.append(f"{aspect.id}: unknown dependency {dependency}")
        for influence in aspect.influences:
            if influence not in aspects:
                errors.append(f"{aspect.id}: unknown influence {influence}")

    ownership = catalog.get("ownership")
    if not isinstance(ownership, dict):
        errors.append("ownership mapping is required")
    else:
        default_owner = str(ownership.get("default") or "")
        if default_owner not in aspects:
            errors.append(f"ownership.default is unknown: {default_owner!r}")
        for rule in ownership.get("rules") or ():
            if not isinstance(rule, list) or len(rule) != 2:
                errors.append(f"ownership rule must be [pattern, aspect]: {rule!r}")
                continue
            pattern, aspect_id = str(rule[0]), str(rule[1])
            if aspect_id not in aspects:
                errors.append(f"ownership rule references unknown aspect: {aspect_id}")
            if not matched_files((pattern,), root):
                errors.append(f"ownership pattern matches nothing: {pattern}")

    if isinstance(ownership, dict):
        owners = owner_map(catalog, root)
        for aspect in aspects.values():
            missing = sorted(
                _external_aspects(aspect, owners, root)
                - set(aspect.depends_on)
                - set(aspect.influences)
            )
            if missing:
                errors.append(f"{aspect.id}: undeclared external aspects: {', '.join(missing)}")

    scoped = scope_files(catalog, root)
    owned: set[str] = set()
    for aspect in aspects.values():
        owned.update(matched_files(aspect.files, root))
    unowned = sorted(scoped - owned)
    if unowned:
        errors.append("unowned scoped files: " + ", ".join(unowned[:40]))
        if len(unowned) > 40:
            errors.append(f"... and {len(unowned) - 40} more unowned files")
    return errors, aspects


def _external_aspects(
    aspect: Aspect,
    owners: dict[str, str],
    root: Path = ROOT,
) -> set[str]:
    files = matched_files(aspect.files, root)
    external: set[str] = set()
    for relative in files:
        if relative.endswith(".py"):
            external.update(_imports(root / relative, root))
    external -= set(files)
    return {
        owners[relative]
        for relative in external
        if relative in owners and owners[relative] != aspect.id
    }


def report(
    aspect: Aspect,
    aspects: dict[str, Aspect],
    root: Path = ROOT,
    owners: dict[str, str] | None = None,
) -> dict[str, Any]:
    files = sorted(matched_files(aspect.files, root))
    tests = sorted(matched_files(aspect.tests, root))
    external: set[str] = set()
    for relative in files:
        if relative.endswith(".py"):
            external.update(_imports(root / relative, root))
    external -= set(files)
    external_aspects: set[str] = set()
    if owners is not None:
        external_aspects = _external_aspects(aspect, owners, root)
    else:
        for other in aspects.values():
            if other.id == aspect.id:
                continue
            if external & matched_files(other.files, root):
                external_aspects.add(other.id)
    declared = set(aspect.depends_on) | set(aspect.influences)
    return {
        "id": aspect.id,
        "title": aspect.title,
        "summary": aspect.summary,
        "entrypoints": list(aspect.entrypoints),
        "behavior": aspect.behavior,
        "files": files,
        "tests": tests,
        "invariants": [dict(item) for item in aspect.invariants],
        "states": [dict(item) for item in aspect.states],
        "depends_on": list(aspect.depends_on),
        "influences": list(aspect.influences),
        "external_files": sorted(external),
        "external_aspects": sorted(external_aspects),
        "undeclared_external_aspects": sorted(external_aspects - declared),
    }


def render_text(data: dict[str, Any]) -> str:
    lines = [
        f"ASPECT {data['id']}: {data['title']}",
        data["summary"],
        "",
        f"Behavior contract: {data.get('behavior') or '-'}",
        "",
        f"Entrypoints ({len(data['entrypoints'])}):",
        *[f"  - {item}" for item in data["entrypoints"]],
        "",
        f"Files ({len(data['files'])}):",
        *[f"  - {item}" for item in data["files"]],
        "",
        f"Tests ({len(data['tests'])}):",
        *[f"  - {item}" for item in data["tests"]],
        "",
        f"Dependencies: {', '.join(data['depends_on']) or '-'}",
        f"Declared influences: {', '.join(data['influences']) or '-'}",
        f"External aspects detected by imports: {', '.join(data['external_aspects']) or '-'}",
        f"Undeclared external aspects: {', '.join(data['undeclared_external_aspects']) or '-'}",
        f"External files detected by imports: {len(data['external_files'])}",
        "",
        "Invariants:",
        *[
            f"  - {item.get('id')}: {item.get('statement')} "
            f"[{', '.join(_strings(item.get('checks')))}]"
            for item in data["invariants"]
        ],
        "",
        "States:",
        *[
            f"  - {item.get('id')}: {' / '.join(_strings(item.get('states')))}"
            for item in data["states"]
        ],
    ]
    if data["external_files"]:
        lines.extend(["", "Boundary imports:", *[f"  - {item}" for item in data["external_files"]]])
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default=str(DEFAULT_CATALOG))
    parser.add_argument("--root", default=str(ROOT))
    parser.add_argument("--check", action="store_true", help="fail on any catalog gap")
    parser.add_argument("--list", action="store_true", help="list aspect ids")
    parser.add_argument("--aspect", help="print a complete slice for one aspect")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        catalog = load_catalog(args.catalog)
        errors, aspects = validate(catalog, root)
    except (OSError, ValueError, yaml.YAMLError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    if args.list:
        for aspect in aspects.values():
            print(f"{aspect.id}\t{aspect.title}")
    if args.aspect:
        selected = aspects.get(args.aspect)
        if selected is None:
            print(f"ERROR: unknown aspect {args.aspect}", file=sys.stderr)
            return 2
        data = report(selected, aspects, root, owner_map(catalog, root))
        print(json.dumps(data, ensure_ascii=False, indent=2) if args.json else render_text(data))
    if errors:
        for error in errors:
            print(f"ASPECT ERROR: {error}", file=sys.stderr)
        return 1
    if args.check and not args.aspect and not args.list:
        print(f"aspects OK: {len(aspects)} aspects, every scoped file claimed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
