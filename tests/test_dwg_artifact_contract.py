"""Versioned DWG meta/mesh artifact contracts."""

from __future__ import annotations

import pytest
from dds_core.domain.dwg_artifacts import (
    DwgArtifactContractError,
    validate_mesh_payload,
    validate_meta_payload,
)


def test_meta_contract_accepts_versioned_payload() -> None:
    payload = {
        "meta_version": 1,
        "file_sha256": "a" * 64,
        "layouts": [],
        "layers": [],
    }
    assert validate_meta_payload(payload) is payload


@pytest.mark.parametrize("payload", [
    {},
    {"meta_version": 2, "layouts": [], "layers": []},
    {"meta_version": 1, "layouts": None, "layers": []},
])
def test_meta_contract_rejects_malformed_payload(payload) -> None:
    with pytest.raises(DwgArtifactContractError):
        validate_meta_payload(payload)


def test_mesh_contract_accepts_versioned_payload() -> None:
    payload = {"mesh_version": 1, "triangles": [], "stats": {}}
    assert validate_mesh_payload(payload) is payload


@pytest.mark.parametrize("payload", [
    {},
    {"mesh_version": 2, "triangles": []},
    {"mesh_version": 1, "triangles": None},
])
def test_mesh_contract_rejects_malformed_payload(payload) -> None:
    with pytest.raises(DwgArtifactContractError):
        validate_mesh_payload(payload)
