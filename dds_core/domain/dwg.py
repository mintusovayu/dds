"""DWG extraction contracts shared by the application and infrastructure layers.

The Rust sidecar emits a versioned, immutable JSON document. These models are
the Python contract for that artifact; they intentionally contain no subprocess,
filesystem or SQL logic.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Protocol, runtime_checkable

DWG_FORMAT_VERSION = 2
DWG_EXTRACTOR_VERSION = 4
DWG_STATUSES = frozenset({"OK", "PARTIAL"})
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class DwgContractError(ValueError):
    """Artifact does not satisfy the versioned DWG contract."""


class DwgExtractorError(RuntimeError):
    """The sidecar could not be started or returned an invalid result."""


@dataclass(frozen=True)
class DwgLimits:
    """Resource limits applied by the service and sidecar."""

    max_file_bytes: int = 512 * 1024 * 1024
    max_entities: int = 250_000
    timeout_seconds: int = 120

    def __post_init__(self) -> None:
        if self.max_file_bytes <= 0:
            raise ValueError("max_file_bytes must be positive")
        if self.max_entities <= 0:
            raise ValueError("max_entities must be positive")
        if self.timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")


@dataclass(frozen=True)
class DwgFileInfo:
    path: str
    name: str
    sha256: str
    size_bytes: int
    acad_version: str

    def __post_init__(self) -> None:
        if not self.path:
            raise DwgContractError("file.path is empty")
        if not self.name:
            raise DwgContractError("file.name is empty")
        if not _SHA256_RE.fullmatch(self.sha256):
            raise DwgContractError("file.sha256 must be 64 lowercase hex characters")
        if self.size_bytes < 0:
            raise DwgContractError("file.size_bytes must be non-negative")
        if not self.acad_version:
            raise DwgContractError("file.acad_version is empty")


@dataclass(frozen=True)
class DwgLayer:
    name: str
    entity_count: int

    def __post_init__(self) -> None:
        if self.entity_count < 0:
            raise DwgContractError("layer.entity_count must be non-negative")


@dataclass(frozen=True)
class DwgLayout:
    name: str
    kind: str

    def __post_init__(self) -> None:
        if not self.name:
            raise DwgContractError("layout.name is empty")
        if self.kind not in {"model", "paper"}:
            raise DwgContractError(f"unsupported layout.kind={self.kind!r}")


@dataclass(frozen=True)
class DwgEntity:
    handle: str
    kind: str
    layer: str

    def __post_init__(self) -> None:
        if not self.handle:
            raise DwgContractError("entity.handle is empty")
        if not self.kind:
            raise DwgContractError("entity.kind is empty")


@dataclass(frozen=True)
class DwgTextUnit:
    handle: str
    source_type: str
    layer: str
    raw_text: str
    clean_text: str
    space: str
    layout: str
    block_path: tuple[str, ...] = ()
    parent_handle: str | None = None
    bbox: tuple[float, ...] | None = None

    def __post_init__(self) -> None:
        if not self.handle:
            raise DwgContractError("text_unit.handle is empty")
        if not self.source_type:
            raise DwgContractError("text_unit.source_type is empty")
        if self.space not in {"model", "paper"}:
            raise DwgContractError(f"unsupported text_unit.space={self.space!r}")
        if not self.layout:
            raise DwgContractError("text_unit.layout is empty")
        if self.bbox is not None and (
            len(self.bbox) != 6
            or not all(
                isinstance(value, (int, float))
                and not isinstance(value, bool)
                and math.isfinite(value)
                for value in self.bbox
            )
            or self.bbox[0] > self.bbox[3]
            or self.bbox[1] > self.bbox[4]
        ):
            raise DwgContractError("text_unit.bbox must contain six plausible numbers")


@dataclass(frozen=True)
class DwgDiagnostic:
    code: str
    severity: str
    message: str


@dataclass(frozen=True)
class DwgStats:
    entities: int = 0
    text: int = 0
    mtext: int = 0
    attributes: int = 0
    dimensions: int = 0
    tables: int = 0
    inserts: int = 0
    geometry: int = 0
    unknown: int = 0
    nonempty_text: int = 0
    text_chars: int = 0
    effective_text_units: int = 0

    def __post_init__(self) -> None:
        for name in self.__dataclass_fields__:
            if getattr(self, name) < 0:
                raise DwgContractError(f"stats.{name} must be non-negative")


@dataclass(frozen=True)
class DwgArtifact:
    """Validated result of one DWG extraction."""

    format_version: int
    extractor_version: int
    status: str
    file: DwgFileInfo
    layers: tuple[DwgLayer, ...]
    layouts: tuple[DwgLayout, ...]
    entities: tuple[DwgEntity, ...]
    text_units: tuple[DwgTextUnit, ...]
    diagnostics: tuple[DwgDiagnostic, ...]
    stats: DwgStats
    parse_ms: int

    def __post_init__(self) -> None:
        if self.format_version != DWG_FORMAT_VERSION:
            raise DwgContractError(
                f"unsupported format_version={self.format_version}; "
                f"expected {DWG_FORMAT_VERSION}"
            )
        if self.extractor_version != DWG_EXTRACTOR_VERSION:
            raise DwgContractError(
                f"unsupported extractor_version={self.extractor_version}; "
                f"expected {DWG_EXTRACTOR_VERSION}"
            )
        if self.status not in DWG_STATUSES:
            raise DwgContractError(f"unsupported status={self.status!r}")
        if self.parse_ms < 0:
            raise DwgContractError("parse_ms must be non-negative")
        if any(not isinstance(layer, DwgLayer) for layer in self.layers):
            raise DwgContractError("layers must contain DwgLayer objects")
        if any(not isinstance(layout, DwgLayout) for layout in self.layouts):
            raise DwgContractError("layouts must contain DwgLayout objects")
        if any(not isinstance(entity, DwgEntity) for entity in self.entities):
            raise DwgContractError("entities must contain DwgEntity objects")
        if any(not isinstance(unit, DwgTextUnit) for unit in self.text_units):
            raise DwgContractError("text_units must contain DwgTextUnit objects")
        if self.stats.entities != len(self.entities):
            raise DwgContractError("stats.entities does not match entities")
        if sum(layer.entity_count for layer in self.layers) != len(self.entities):
            raise DwgContractError("layer counts do not match entities")
        if self.stats.effective_text_units != len(self.text_units):
            raise DwgContractError("effective_text_units does not match text_units")
        if self.stats.nonempty_text > len(self.text_units):
            raise DwgContractError("nonempty_text exceeds text_units")
        keys = [(unit.handle, unit.source_type) for unit in self.text_units]
        if len(keys) != len(set(keys)):
            raise DwgContractError("duplicate text unit handle/source_type")


@runtime_checkable
class IDwgExtractor(Protocol):
    """Infrastructure adapter that produces a validated DWG artifact."""

    @property
    def extractor_version(self) -> int: ...

    def extract(self, path: str, *, limits: DwgLimits) -> DwgArtifact: ...


@runtime_checkable
class IDwgArtifactCache(Protocol):
    """Persistent cache keyed by source SHA-256 and extractor version."""

    @property
    def extractor_version(self) -> int: ...

    def get(self, file_sha256: str) -> DwgArtifact | None: ...

    def put(self, artifact: DwgArtifact) -> None: ...
