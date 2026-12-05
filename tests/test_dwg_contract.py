"""Domain contract and JSON codec tests for DWG artifacts."""

from __future__ import annotations

import dataclasses

import pytest
from dds_core.domain.dwg import (
    DWG_EXTRACTOR_VERSION,
    DWG_FORMAT_VERSION,
    DwgArtifact,
    DwgContractError,
    DwgLimits,
    DwgStats,
    IDwgArtifactCache,
    IDwgExtractor,
)
from dds_core.infrastructure.dwg_artifact_codec import artifact_from_payload, artifact_to_payload
from tests.dwg.helpers import make_artifact


def test_valid_artifact_and_protocols() -> None:
    artifact = make_artifact()
    assert artifact.format_version == DWG_FORMAT_VERSION
    assert artifact.extractor_version == DWG_EXTRACTOR_VERSION
    assert artifact.status == "OK"
    assert isinstance(artifact, DwgArtifact)
    assert dataclasses.is_dataclass(artifact)
    with pytest.raises(dataclasses.FrozenInstanceError):
        artifact.status = "PARTIAL"  # type: ignore[misc]


def test_artifact_codec_roundtrip() -> None:
    artifact = make_artifact()
    payload = artifact_to_payload(artifact)
    restored = artifact_from_payload(payload)
    assert restored == artifact


def test_artifact_codec_rejects_bad_collection_item() -> None:
    payload = artifact_to_payload(make_artifact())
    payload["entities"] = ["not-an-object"]
    with pytest.raises(DwgContractError):
        artifact_from_payload(payload)


@pytest.mark.parametrize(
    "mutation",
    [
        lambda p: p.update({"format_version": 99}),
        lambda p: p.update({"extractor_version": 99}),
        lambda p: p.update({"status": "BROKEN"}),
        lambda p: p["file"].update({"sha256": "xyz"}),
        lambda p: p.update({"stats": {**p["stats"], "entities": 99}}),
        lambda p: p.update({"stats": {**p["stats"], "entities": -1}}),
        lambda p: p.update({"layers": []}),
        lambda p: p.update({"text_units": [{"handle": "1"}]}),
    ],
)
def test_artifact_codec_rejects_invalid_payload(mutation) -> None:
    payload = artifact_to_payload(make_artifact())
    mutation(payload)
    with pytest.raises(DwgContractError):
        artifact_from_payload(payload)


def test_limits_are_positive() -> None:
    assert DwgLimits().max_entities > 0
    with pytest.raises(ValueError):
        DwgLimits(max_file_bytes=0)
    with pytest.raises(ValueError):
        DwgLimits(max_entities=0)
    with pytest.raises(ValueError):
        DwgLimits(timeout_seconds=0)


def test_protocols_are_runtime_checkable() -> None:
    class FakeExtractor:
        extractor_version = 1

        def extract(self, path, *, limits):
            return make_artifact()

    class FakeCache:
        extractor_version = 1

        def get(self, file_sha256):
            return None

        def put(self, artifact):
            return None

    assert isinstance(FakeExtractor(), IDwgExtractor)
    assert isinstance(FakeCache(), IDwgArtifactCache)


def test_stats_rejects_negative_values() -> None:
    with pytest.raises(DwgContractError):
        DwgStats(entities=-1)


def test_constructor_validations() -> None:
    from dds_core.domain.dwg import (
        DwgEntity,
        DwgFileInfo,
        DwgLayer,
        DwgTextUnit,
    )

    with pytest.raises(DwgContractError):
        DwgFileInfo("", "x.dwg", "a" * 64, 1, "AC1032")
    with pytest.raises(DwgContractError):
        DwgFileInfo("/x", "", "a" * 64, 1, "AC1032")
    with pytest.raises(DwgContractError):
        DwgFileInfo("/x", "x", "a" * 64, -1, "AC1032")
    with pytest.raises(DwgContractError):
        DwgFileInfo("/x", "x", "a" * 64, 1, "")
    with pytest.raises(DwgContractError):
        DwgLayer("0", -1)
    with pytest.raises(DwgContractError):
        DwgEntity("", "LINE", "0")
    with pytest.raises(DwgContractError):
        DwgEntity("1", "", "0")
    with pytest.raises(DwgContractError):
        DwgTextUnit("", "TEXT", "0", "x", "x", "model", "Model")
    with pytest.raises(DwgContractError):
        DwgTextUnit("1", "", "0", "x", "x", "model", "Model")


@pytest.mark.parametrize(
    "field,value",
    [
        ("parse_ms", -1),
        ("status", "BROKEN"),
        ("text_units", (object(),)),
    ],
)
def test_artifact_rejects_invalid_direct_fields(field, value) -> None:
    artifact = make_artifact()
    payload = {name: getattr(artifact, name) for name in artifact.__dataclass_fields__}
    payload[field] = value
    with pytest.raises((DwgContractError, TypeError)):
        DwgArtifact(**payload)


def test_codec_rejects_missing_root_field() -> None:
    payload = artifact_to_payload(make_artifact())
    payload.pop("stats")
    with pytest.raises(DwgContractError):
        artifact_from_payload(payload)


@pytest.mark.parametrize(
    "field,value",
    [
        ("layers", (object(),)),
        ("entities", (object(),)),
        ("text_units", (object(),)),
    ],
)
def test_artifact_rejects_wrong_collection_types(field, value) -> None:
    artifact = make_artifact()
    payload = {name: getattr(artifact, name) for name in artifact.__dataclass_fields__}
    payload[field] = value
    with pytest.raises(DwgContractError):
        DwgArtifact(**payload)


def test_artifact_rejects_impossible_counts() -> None:
    artifact = make_artifact()
    payload = {name: getattr(artifact, name) for name in artifact.__dataclass_fields__}
    payload["text_units"] = (artifact.text_units[0], artifact.text_units[0])
    payload["stats"] = type(artifact.stats)(entities=2, text=0, mtext=0, attributes=0, geometry=2)
    with pytest.raises(DwgContractError):
        DwgArtifact(**payload)


def test_codec_rejects_non_object_and_bad_stats() -> None:
    with pytest.raises(DwgContractError):
        artifact_from_payload([])
    payload = artifact_to_payload(make_artifact())
    payload["stats"]["unknown_field"] = 1
    with pytest.raises(DwgContractError):
        artifact_from_payload(payload)
