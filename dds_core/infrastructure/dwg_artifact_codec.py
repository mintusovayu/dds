"""Strict JSON codec for the versioned DWG artifact contract."""

from __future__ import annotations

from typing import Any

from ..domain.dwg import (
    DwgArtifact,
    DwgContractError,
    DwgDiagnostic,
    DwgEntity,
    DwgFileInfo,
    DwgLayer,
    DwgLayout,
    DwgStats,
    DwgTextUnit,
)


def _objects(value: list[Any], field: str) -> list[dict[str, Any]]:
    if any(not isinstance(item, dict) for item in value):
        raise DwgContractError(f"artifact field {field} must contain objects")
    return value


def _require(mapping: dict[str, Any], key: str, kind: type) -> Any:
    if key not in mapping:
        raise DwgContractError(f"missing artifact field: {key}")
    value = mapping[key]
    if not isinstance(value, kind):
        raise DwgContractError(f"artifact field {key} has invalid type")
    return value


def artifact_from_payload(payload: Any) -> DwgArtifact:
    """Map JSON to domain models and let domain validation reject bad data."""
    if not isinstance(payload, dict):
        raise DwgContractError("artifact root must be an object")
    try:
        file_payload = _require(payload, "file", dict)
        stats_payload = _require(payload, "stats", dict)
        layers_payload = _require(payload, "layers", list)
        layouts_payload = _require(payload, "layouts", list)
        entities_payload = _require(payload, "entities", list)
        text_payload = _require(payload, "text_units", list)
        diagnostics_payload = _require(payload, "diagnostics", list)
        artifact = DwgArtifact(
            format_version=_require(payload, "format_version", int),
            extractor_version=_require(payload, "extractor_version", int),
            status=_require(payload, "status", str),
            file=DwgFileInfo(
                path=_require(file_payload, "path", str),
                name=_require(file_payload, "name", str),
                sha256=_require(file_payload, "sha256", str),
                size_bytes=_require(file_payload, "size_bytes", int),
                acad_version=_require(file_payload, "acad_version", str),
            ),
            layers=tuple(
                DwgLayer(
                    name=_require(item, "name", str),
                    entity_count=_require(item, "entity_count", int),
                )
                for item in _objects(layers_payload, "layers")
            ),
            layouts=tuple(
                DwgLayout(
                    name=_require(item, "name", str),
                    kind=_require(item, "kind", str),
                )
                for item in _objects(layouts_payload, "layouts")
            ),
            entities=tuple(
                DwgEntity(
                    handle=_require(item, "handle", str),
                    kind=_require(item, "kind", str),
                    layer=_require(item, "layer", str),
                )
                for item in _objects(entities_payload, "entities")
            ),
            text_units=tuple(
                DwgTextUnit(
                    handle=_require(item, "handle", str),
                    source_type=_require(item, "source_type", str),
                    layer=_require(item, "layer", str),
                    raw_text=_require(item, "raw_text", str),
                    clean_text=_require(item, "clean_text", str),
                    space=_require(item, "space", str),
                    layout=_require(item, "layout", str),
                    block_path=tuple(_require(item, "block_path", list)),
                    parent_handle=item.get("parent_handle"),
                    bbox=tuple(item["bbox"]) if item.get("bbox") is not None else None,
                )
                for item in _objects(text_payload, "text_units")
            ),
            diagnostics=tuple(
                DwgDiagnostic(
                    code=_require(item, "code", str),
                    severity=_require(item, "severity", str),
                    message=_require(item, "message", str),
                )
                for item in _objects(diagnostics_payload, "diagnostics")
            ),
            stats=DwgStats(**stats_payload),
            parse_ms=_require(payload, "parse_ms", int),
        )
    except (TypeError, ValueError) as exc:
        if isinstance(exc, DwgContractError):
            raise
        raise DwgContractError(str(exc)) from exc
    return artifact


def artifact_to_payload(artifact: DwgArtifact) -> dict[str, Any]:
    """Serialize an already validated artifact without private state."""
    return {
        "format_version": artifact.format_version,
        "extractor_version": artifact.extractor_version,
        "status": artifact.status,
        "file": {
            "path": artifact.file.path,
            "name": artifact.file.name,
            "sha256": artifact.file.sha256,
            "size_bytes": artifact.file.size_bytes,
            "acad_version": artifact.file.acad_version,
        },
        "layers": [
            {"name": layer.name, "entity_count": layer.entity_count}
            for layer in artifact.layers
        ],
        "layouts": [
            {"name": layout.name, "kind": layout.kind}
            for layout in artifact.layouts
        ],
        "entities": [
            {"handle": entity.handle, "kind": entity.kind, "layer": entity.layer}
            for entity in artifact.entities
        ],
        "text_units": [
            {
                "handle": unit.handle,
                "source_type": unit.source_type,
                "layer": unit.layer,
                "raw_text": unit.raw_text,
                "clean_text": unit.clean_text,
                "space": unit.space,
                "layout": unit.layout,
                "block_path": list(unit.block_path),
                "parent_handle": unit.parent_handle,
                "bbox": list(unit.bbox) if unit.bbox is not None else None,
            }
            for unit in artifact.text_units
        ],
        "diagnostics": [
            {
                "code": diagnostic.code,
                "severity": diagnostic.severity,
                "message": diagnostic.message,
            }
            for diagnostic in artifact.diagnostics
        ],
        "stats": {
            name: getattr(artifact.stats, name)
            for name in artifact.stats.__dataclass_fields__
        },
        "parse_ms": artifact.parse_ms,
    }
