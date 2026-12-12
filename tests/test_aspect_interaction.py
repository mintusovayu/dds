"""Aspect graph integrity: explicit edges, no cycles, bounded overlap."""

from __future__ import annotations

from pathlib import Path

from tools.check_aspects import load_catalog, matched_files, owner_map, report, validate


def _aspects():
    catalog = load_catalog()
    errors, aspects = validate(catalog)
    assert not errors, errors
    return catalog, aspects


def test_cross_aspect_edges_are_declared() -> None:
    catalog, aspects = _aspects()
    owners = owner_map(catalog)
    for aspect in aspects.values():
        data = report(aspect, aspects, Path.cwd(), owners)
        declared = set(aspect.depends_on) | set(aspect.influences)
        assert set(data["external_aspects"]) <= declared, (
            aspect.id,
            data["external_aspects"] - declared,
        )


def test_depends_on_graph_is_acyclic() -> None:
    _catalog, aspects = _aspects()
    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(name: str) -> None:
        assert name not in visiting, f"cycle at {name}"
        if name in visited:
            return
        visiting.add(name)
        for dep in aspects[name].depends_on:
            visit(dep)
        visiting.remove(name)
        visited.add(name)

    for name in aspects:
        visit(name)


def test_file_overlap_is_explicit() -> None:
    _catalog, aspects = _aspects()
    ownership: dict[str, list[str]] = {}
    for aspect in aspects.values():
        for path in matched_files(aspect.files):
            ownership.setdefault(path, []).append(aspect.id)
    overlap = {path: ids for path, ids in ownership.items() if len(ids) > 1}
    # Overlap is allowed only when the pair declares an influence/dependency.
    _catalog, aspects = _aspects()
    for path, ids in overlap.items():
        for left in ids:
            for right in ids:
                if left >= right:
                    continue
                declared = (
                    right in aspects[left].depends_on
                    or right in aspects[left].influences
                    or left in aspects[right].depends_on
                    or left in aspects[right].influences
                )
                assert declared, (path, left, right)
