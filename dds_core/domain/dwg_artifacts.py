"""Versioned runtime contracts for DWG sidecar meta/mesh artifacts."""

from __future__ import annotations

from typing import Any, TypedDict

DWG_META_VERSION = 1
DWG_MESH_VERSION = 1


class DwgMetaArtifact(TypedDict, total=False):
    meta_version: int
    file_sha256: str
    acad_version: str
    layouts: list[dict[str, Any]]
    layers: list[dict[str, Any]]
    extents: list[float] | None
    layout_extents: dict[str, list[float] | None]
    stats: dict[str, Any]


class DwgMeshArtifact(TypedDict, total=False):
    mesh_version: int
    triangles: list[Any]
    stats: dict[str, Any]


class DwgArtifactContractError(ValueError):
    """Malformed sidecar artifact."""


def validate_meta_payload(payload: Any) -> DwgMetaArtifact:
    if not isinstance(payload, dict):
        raise DwgArtifactContractError("meta payload must be an object")
    if payload.get("meta_version") != DWG_META_VERSION:
        raise DwgArtifactContractError("unsupported meta_version")
    if not isinstance(payload.get("layouts"), list):
        raise DwgArtifactContractError("meta layouts must be a list[Any]")
    if not isinstance(payload.get("layers"), list):
        raise DwgArtifactContractError("meta layers must be a list[Any]")
    return payload  # type: ignore[return-value]


def validate_mesh_payload(payload: Any) -> DwgMeshArtifact:
    if not isinstance(payload, dict):
        raise DwgArtifactContractError("mesh payload must be an object")
    if payload.get("mesh_version") != DWG_MESH_VERSION:
        raise DwgArtifactContractError("unsupported mesh_version")
    if not isinstance(payload.get("triangles"), list):
        raise DwgArtifactContractError("mesh triangles must be a list[Any]")
    return payload  # type: ignore[return-value]
