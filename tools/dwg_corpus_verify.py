"""Verify determinism and scene/audit agreement for DWG corpus samples."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

_ROOT = Path(__file__).resolve().parents[1]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from dds_core.infrastructure.dwg_scene_codec import scene_from_payload  # noqa: E402

_REQUIRED = {
    "audit_version",
    "scene_format_version",
    "extractor_version",
    "file_sha256",
    "entities",
    "layouts",
    "kinds",
    "extents",
    "extents_valid",
}


def fingerprint(audit: dict[str, Any]) -> dict[str, Any]:
    """Stable fields that must not change between two audit runs."""
    return {
        "scene_format_version": audit.get("scene_format_version"),
        "extractor_version": audit.get("extractor_version"),
        "file_sha256": audit.get("file_sha256"),
        "acad_version": audit.get("acad_version"),
        "entities": audit.get("entities"),
        "layouts": [
            {
                "name": item.get("name"),
                "kind": item.get("kind"),
                "entities": item.get("entities"),
                "unsupported": item.get("unsupported"),
                "invalid_bbox": item.get("invalid_bbox"),
            }
            for item in audit.get("layouts") or []
        ],
        "layers": [
            {
                "name": item.get("name"),
                "entities": item.get("entities"),
                "unsupported": item.get("unsupported"),
                "invalid_bbox": item.get("invalid_bbox"),
            }
            for item in audit.get("layers") or []
        ],
        "spaces": audit.get("spaces") or {},
        "kinds": audit.get("kinds") or {},
        "unsupported_kinds": audit.get("unsupported_kinds") or {},
        "invalid_bbox": audit.get("invalid_bbox"),
        "empty_bbox": audit.get("empty_bbox"),
        "duplicate_handles": audit.get("duplicate_handles"),
        "paper_entities": audit.get("paper_entities"),
        "clip_entities": audit.get("clip_entities"),
        "fill_entities": audit.get("fill_entities"),
        "font_entities": audit.get("font_entities"),
        "viewport_entities": audit.get("viewport_entities"),
        "max_block_depth": audit.get("max_block_depth"),
        "extents": audit.get("extents"),
        "extents_valid": audit.get("extents_valid"),
    }


def scene_agreement(audit: dict[str, Any], scene: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entities = scene.get("entities") or []
    if len(entities) != audit.get("entities"):
        errors.append(f"entity count: audit={audit.get('entities')} scene={len(entities)}")
    if scene.get("file_sha256") != audit.get("file_sha256"):
        errors.append("file_sha256 differs")
    scene_layouts = sorted(
        (str(item.get("name")), str(item.get("kind"))) for item in scene.get("layouts") or []
    )
    audit_layouts = sorted(
        (str(item.get("name")), str(item.get("kind"))) for item in audit.get("layouts") or []
    )
    if scene_layouts != audit_layouts:
        errors.append(f"layouts differ: audit={audit_layouts} scene={scene_layouts}")
    if scene.get("extents") != audit.get("extents"):
        errors.append("extents differ")
    kinds: dict[str, int] = {}
    spaces: dict[str, int] = {}
    for entity in entities:
        kind = str(entity.get("kind"))
        kinds[kind] = kinds.get(kind, 0) + 1
        space = str(entity.get("space") or "")
        spaces[space] = spaces.get(space, 0) + 1
    if kinds != (audit.get("kinds") or {}):
        errors.append("entity kinds differ")
    if spaces != (audit.get("spaces") or {}):
        errors.append("entity spaces differ")
    return errors


def _run(sidecar: Path, *args: str, timeout: float) -> dict[str, Any]:
    completed = subprocess.run(
        [str(sidecar), *args], capture_output=True, text=True, timeout=timeout, check=False
    )
    if completed.returncode != 0:
        raise RuntimeError((completed.stderr or completed.stdout).strip()[-2000:])
    return json.loads(completed.stdout)


def verify(
    records: list[dict[str, Any]],
    *,
    source: Path,
    sidecar: Path,
    timeout: float,
    check_scene: bool,
) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "checked": 0,
        "deterministic": 0,
        "scene_match": 0,
        "failures": [],
        "skipped": 0,
    }
    for record in records:
        if not record.get("ok"):
            summary["skipped"] += 1
            continue
        path = source / str(record.get("path") or "")
        if not path.is_file():
            summary["failures"].append({"path": str(path), "errors": ["file not found"]})
            continue
        summary["checked"] += 1
        try:
            first = _run(sidecar, "--audit", "--input", str(path), timeout=timeout)
            second = _run(sidecar, "--audit", "--input", str(path), timeout=timeout)
            missing = sorted(_REQUIRED - set(first))
            if missing:
                raise ValueError(f"missing audit keys: {missing}")
            if fingerprint(first) != fingerprint(second):
                raise ValueError("audit is not deterministic")
            summary["deterministic"] += 1
            if check_scene:
                scene = _run(sidecar, "--scene", "--input", str(path), timeout=timeout)
                scene_from_payload(scene)
                errors = scene_agreement(first, scene)
                if errors:
                    raise ValueError("; ".join(errors))
                summary["scene_match"] += 1
        except Exception as exc:
            summary["failures"].append(
                {"path": str(record.get("path")), "errors": [f"{type(exc).__name__}: {exc}"]}
            )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit-jsonl", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--sidecar", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--scene", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)

    records: list[dict[str, Any]] = []
    for line in args.audit_jsonl.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if args.limit is not None:
        records = records[: args.limit]
    summary = verify(
        records,
        source=args.source,
        sidecar=args.sidecar,
        timeout=args.timeout,
        check_scene=args.scene,
    )
    text = json.dumps(summary, ensure_ascii=False, indent=2)
    if args.output is not None:
        args.output.write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0 if not summary["failures"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
