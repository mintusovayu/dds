"""Read-only scene contract for the DDS DWG viewer (Phase C)."""

from __future__ import annotations

import base64
import heapq
import math
import re
from array import array as double_array
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, Protocol, runtime_checkable

from .dwg import DwgLimits
from .dwg_artifacts import DwgMeshArtifact, DwgMetaArtifact
from .dwg_scene_contract_generated import (
    DWG_SCENE_EXTRACTOR_VERSION,
    DWG_SCENE_FORMAT_VERSION,
    DWG_SCENE_GEOMETRY_KINDS,
)

_SHA_RE = re.compile(r"^[0-9a-f]{64}$")
_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_GEOMETRY_KINDS = set(DWG_SCENE_GEOMETRY_KINDS)


def _finite(value: float) -> bool:
    return math.isfinite(value)


def _valid_points(points: tuple[tuple[float, float], ...], minimum: int = 0) -> bool:
    return len(points) >= minimum and all(_finite(x) and _finite(y) for x, y in points)


def _valid_loop(loop: tuple[tuple[float, float], ...]) -> bool:
    return _valid_points(loop, 3)


def _valid_clip(clip: DwgSceneClip | None) -> bool:
    return clip is None or _valid_loop(clip.points)


def _plausible_bbox(values: tuple[float, ...] | None) -> bool:
    return bool(
        values
        and len(values) == 6
        and all(_finite(value) and abs(value) < 1e30 for value in values)
        and values[0] <= values[3]
        and values[1] <= values[4]
        and values[2] <= values[5]
    )


def _bbox_area(bbox: tuple[float, ...] | None) -> float:
    if bbox is None or len(bbox) != 6:
        return 0.0
    return abs((bbox[3] - bbox[0]) * (bbox[4] - bbox[1]))


class DwgSceneContractError(ValueError):
    """Scene payload violates the versioned viewer contract."""


@dataclass(frozen=True, slots=True)
class DwgSceneGeometry:
    kind: str
    points: tuple[tuple[float, float], ...] = ()
    closed: bool | None = None
    center: tuple[float, float] | None = None
    radius: float | None = None
    start_angle: float | None = None
    end_angle: float | None = None
    text: str | None = None
    anchor: tuple[float, float] | None = None
    height: float | None = None
    rotation: float | None = None
    image_ref: str | None = None


@dataclass(frozen=True, slots=True)
class DwgSceneLayer:
    name: str
    color: str
    visible: bool
    plottable: bool
    entity_count: int
    aci: int | None = None


@dataclass(frozen=True, slots=True)
class DwgSceneLayout:
    name: str
    kind: str
    paper_width_mm: float | None = None
    paper_height_mm: float | None = None
    paper_size: str | None = None
    plot_rotation: int | None = None


@dataclass(frozen=True, slots=True)
class DwgSceneFont:
    style: str = ""
    family: str | None = None
    file: str | None = None
    kind: str | None = None
    big_font: str | None = None


@dataclass(frozen=True, slots=True)
class DwgSceneClip:
    points: tuple[tuple[float, float], ...]

    def __post_init__(self) -> None:
        if not _valid_loop(self.points):
            raise DwgSceneContractError("clip must have at least three finite points")


@dataclass(frozen=True, slots=True)
class DwgScenePatternLine:
    angle: float
    base: tuple[float, float]
    offset: tuple[float, float]
    dashes: tuple[float, ...] = ()

    def __post_init__(self) -> None:
        if not all(
            _finite(value) for value in (self.angle, *self.base, *self.offset, *self.dashes)
        ):
            raise DwgSceneContractError("pattern line must be finite")


@dataclass(frozen=True, slots=True)
class DwgSceneFillPattern:
    name: str
    scale: float = 1.0
    angle: float = 0.0
    lines: tuple[DwgScenePatternLine, ...] = ()

    def __post_init__(self) -> None:
        if not _finite(self.scale) or self.scale <= 0 or not _finite(self.angle):
            raise DwgSceneContractError("pattern scale/angle must be finite and positive")


@dataclass(frozen=True, slots=True)
class DwgSceneGradient:
    name: str
    angle: float
    colors: tuple[tuple[float, str], ...]

    def __post_init__(self) -> None:
        if not _finite(self.angle):
            raise DwgSceneContractError("gradient angle must be finite")
        for position, color in self.colors:
            if not _finite(position) or not 0.0 <= position <= 1.0:
                raise DwgSceneContractError("gradient position out of range")
            if not _COLOR_RE.fullmatch(color):
                raise DwgSceneContractError("invalid gradient color")


@dataclass(frozen=True, slots=True)
class DwgSceneLineType:
    pattern: tuple[float, ...]
    scale: float = 1.0


@dataclass(frozen=True, slots=True)
class DwgSceneUnderlay:
    file_path: str
    page_name: str
    insertion: tuple[float, float]
    x_scale: float = 1.0
    y_scale: float = 1.0
    rotation: float = 0.0
    clip: tuple[tuple[float, float], ...] | None = None


@dataclass(frozen=True, slots=True)
class DwgSceneTextLayout:
    halign: str = "left"
    valign: str = "baseline"
    attach: int | None = None
    width: float | None = None
    line_spacing: float | None = None
    width_factor: float = 1.0
    oblique: float = 0.0
    style: str = ""
    generation: int = 0


@dataclass(frozen=True, slots=True)
class DwgSceneEntity:
    handle: str
    kind: str
    layer: str
    color: str
    space: str
    layout: str
    block_path: tuple[str, ...]
    bbox: tuple[float, ...] | None
    geometry: DwgSceneGeometry
    draw_order: int = 0
    viewport_id: int | None = None
    model_units_per_paper: float | None = None
    clip: DwgSceneClip | None = None
    visible: bool = True
    aci: int | None = None
    font: DwgSceneFont | None = None
    lineweight: float | None = None
    line_type: DwgSceneLineType | None = None
    underlay: DwgSceneUnderlay | None = None
    fill_pattern: DwgSceneFillPattern | None = None
    fill_gradient: DwgSceneGradient | None = None
    fill_loops: tuple[tuple[tuple[float, float], ...], ...] | None = None
    hatch_loops: tuple[tuple[tuple[float, float], ...], ...] | None = None
    text_paths: tuple[tuple[tuple[float, float], ...], ...] | None = None
    text_layout: DwgSceneTextLayout | None = None


def _pattern_payload(pattern: DwgSceneFillPattern) -> dict[str, Any]:
    return {
        "name": pattern.name,
        "scale": pattern.scale,
        "angle": pattern.angle,
        "lines": [
            {
                "angle": line.angle,
                "base": list[Any](line.base),
                "offset": list[Any](line.offset),
                "dashes": list[Any](line.dashes),
            }
            for line in pattern.lines
        ],
    }


def _gradient_payload(gradient: DwgSceneGradient) -> dict[str, Any]:
    return {
        "name": gradient.name,
        "angle": gradient.angle,
        "colors": [[position, color] for position, color in gradient.colors],
    }


def _text_layout_payload(layout: DwgSceneTextLayout) -> dict[str, Any]:
    return {
        "halign": layout.halign,
        "valign": layout.valign,
        **({"attach": layout.attach} if layout.attach is not None else {}),
        **({"width": layout.width} if layout.width is not None else {}),
        **({"line_spacing": layout.line_spacing} if layout.line_spacing is not None else {}),
        "width_factor": layout.width_factor,
        "oblique": layout.oblique,
        "style": layout.style,
        "generation": layout.generation,
    }


def _aligned_color_gray(
    source_entities: tuple[Any, ...],
    source_colors: tuple[str, ...],
    target_entities: tuple[Any, ...],
) -> tuple[str, ...]:
    if not source_colors or len(source_colors) != len(source_entities):
        return ()
    by_handle = {
        entity.handle: color for entity, color in zip(source_entities, source_colors, strict=True)
    }
    aligned = tuple(by_handle.get(entity.handle, "") for entity in target_entities)
    return aligned if all(aligned) else ()


@dataclass(frozen=True)
class DwgSceneArtifact:
    scene_format_version: int
    extractor_version: int
    file_sha256: str
    acad_version: str
    layouts: tuple[DwgSceneLayout, ...]
    layers: tuple[DwgSceneLayer, ...]
    entities: tuple[DwgSceneEntity, ...]
    extents: tuple[float, ...] | None
    stats: tuple[tuple[str, int], ...]
    paper_unit_mm: float = 1.0
    drawing_units: str = "ед."
    plot_dpi: int = 96
    clip: DwgSceneClip | None = None
    color_gray: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.scene_format_version != DWG_SCENE_FORMAT_VERSION:
            raise DwgSceneContractError("unsupported scene format")
        if self.extractor_version != DWG_SCENE_EXTRACTOR_VERSION:
            raise DwgSceneContractError("unsupported scene extractor")
        if not _SHA_RE.fullmatch(self.file_sha256):
            raise DwgSceneContractError("file_sha256 must be lowercase SHA-256")
        if not _finite(self.paper_unit_mm) or self.paper_unit_mm <= 0:
            raise DwgSceneContractError("paper_unit_mm must be finite and positive")
        if not isinstance(self.plot_dpi, int) or self.plot_dpi <= 0:
            raise DwgSceneContractError("plot_dpi must be positive")
        if self.color_gray:
            if len(self.color_gray) != len(self.entities):
                raise DwgSceneContractError("color_gray must align with entities")
            if any(not isinstance(value, str) or not value for value in self.color_gray):
                raise DwgSceneContractError("color_gray entries must be non-empty strings")
        if not _valid_clip(self.clip):
            raise DwgSceneContractError("clip must have at least three finite points")
        if self.extents is not None and not _plausible_bbox(self.extents):
            raise DwgSceneContractError("extents must be six plausible values")
        layout_names = {layout.name for layout in self.layouts}
        if len(layout_names) != len(self.layouts) or any(not name for name in layout_names):
            raise DwgSceneContractError("layout names must be unique and non-empty")
        if any(layout.kind not in {"model", "paper"} for layout in self.layouts):
            raise DwgSceneContractError("unsupported layout kind")
        for layout in self.layouts:
            for value in (layout.paper_width_mm, layout.paper_height_mm):
                if value is not None and (not _finite(value) or value <= 0):
                    raise DwgSceneContractError("layout paper dimensions must be positive")
            if layout.plot_rotation is not None and layout.plot_rotation not in {0, 1, 2, 3}:
                raise DwgSceneContractError("valid layout plot rotation is required")
            if layout.paper_size is not None and not layout.paper_size.strip():
                raise DwgSceneContractError("layout paper size must be non-empty")
        layer_names = {layer.name for layer in self.layers}
        if len(layer_names) != len(self.layers) or any(not name for name in layer_names):
            raise DwgSceneContractError("layer names must be unique and non-empty")
        for layer in self.layers:
            if layer.aci is not None and not 0 <= layer.aci <= 257:
                raise DwgSceneContractError("layer aci out of range")
        if any(entity.layout not in layout_names for entity in self.entities):
            raise DwgSceneContractError("entity references unknown layout")
        if any(entity.layer not in layer_names for entity in self.entities):
            raise DwgSceneContractError("entity references unknown layer")
        seen: set[str] = set()
        for entity in self.entities:
            if entity.handle in seen:
                raise DwgSceneContractError(f"duplicate entity handle: {entity.handle}")
            seen.add(entity.handle)
            if entity.space not in {"model", "paper"}:
                raise DwgSceneContractError("entity space must be model or paper")
            if not isinstance(entity.visible, bool):
                raise DwgSceneContractError("visible must be boolean")
            if not isinstance(entity.draw_order, int) or entity.draw_order < 0:
                raise DwgSceneContractError("draw_order must be a non-negative integer")
            if entity.viewport_id is not None and (
                not isinstance(entity.viewport_id, int) or entity.viewport_id < 0
            ):
                raise DwgSceneContractError("viewport_id must be a non-negative integer")
            if entity.model_units_per_paper is not None and (
                not _finite(entity.model_units_per_paper) or entity.model_units_per_paper <= 0
            ):
                raise DwgSceneContractError("model_units_per_paper must be finite and positive")
            if entity.aci is not None and not 0 <= entity.aci <= 257:
                raise DwgSceneContractError("aci out of range")
            if not _valid_clip(entity.clip):
                raise DwgSceneContractError("entity clip must have at least three finite points")
            if entity.bbox is not None and not _plausible_bbox(entity.bbox):
                raise DwgSceneContractError("bbox must be six plausible values")
            geometry = entity.geometry
            if geometry.kind not in _GEOMETRY_KINDS:
                raise DwgSceneContractError(f"unsupported geometry kind: {geometry.kind}")
            if geometry.closed is not None and not isinstance(geometry.closed, bool):
                raise DwgSceneContractError("geometry.closed must be boolean")
            if geometry.kind in {"line", "polyline"} and not _valid_points(geometry.points, 2):
                raise DwgSceneContractError("line/polyline requires two finite points")
            if geometry.kind in {"fill", "wipeout", "wipeout_inverted"} and not _valid_loop(
                geometry.points
            ):
                raise DwgSceneContractError("fill/wipeout requires three finite points")
            if geometry.kind in {"circle", "arc"}:
                if geometry.center is None or geometry.radius is None:
                    raise DwgSceneContractError("circle/arc requires center and radius")
                if (
                    not _valid_points((geometry.center,), 1)
                    or not _finite(geometry.radius)
                    or geometry.radius <= 0
                ):
                    raise DwgSceneContractError("circle/arc requires finite positive radius")
            if geometry.kind in {"rect"} and not _valid_points(geometry.points, 2):
                raise DwgSceneContractError("rect requires two finite points")
            if geometry.kind == "image" and not _valid_points(geometry.points, 3):
                raise DwgSceneContractError("image requires three finite points")
            if geometry.image_ref is not None and (
                not isinstance(geometry.image_ref, str) or len(geometry.image_ref) > 256
            ):
                raise DwgSceneContractError("image_ref must be a short string")
            if geometry.kind == "text":
                if geometry.anchor is None or geometry.height is None:
                    raise DwgSceneContractError("text requires anchor and height")
                if (
                    not _valid_points((geometry.anchor,), 1)
                    or not _finite(geometry.height)
                    or geometry.height <= 0
                ):
                    raise DwgSceneContractError("text requires finite positive height")

    def to_payload(self) -> dict[str, Any]:
        """Serializable wire form; keeps HTTP layer free of infrastructure."""

        def coord(value: float) -> float:
            if not math.isfinite(value) or value == 0:
                return value
            if abs(value) < 1e-6 or abs(value) >= 1e9:
                return value
            return round(value, 6)

        def point(value: tuple[float, ...]) -> list[float]:
            return [coord(value[0]), coord(value[1])]

        def points(value: tuple[tuple[float, float], ...]) -> list[list[float]]:
            return [point(item) for item in value]

        def geometry(item: DwgSceneGeometry) -> dict[str, Any]:
            value: dict[str, Any] = {"kind": item.kind}
            if item.points:
                value["points"] = points(item.points)
            if item.closed is not None:
                value["closed"] = item.closed
            for key in (
                "center",
                "radius",
                "start_angle",
                "end_angle",
                "text",
                "anchor",
                "height",
                "rotation",
                "image_ref",
            ):
                raw = getattr(item, key)
                if raw is not None:
                    value[key] = point(raw) if key in ("center", "anchor") else raw
            return value

        clip_table: list[list[list[float]]] = []
        clip_by_key: dict[tuple[tuple[float, float], ...], int] = {}
        line_type_table: list[dict[str, Any]] = []
        line_type_by_key: dict[tuple[tuple[float, ...], float], int] = {}

        def clip_ref(clip: DwgSceneClip) -> int:
            key = tuple[Any, ...](clip.points)
            existing = clip_by_key.get(key)
            if existing is not None:
                return existing
            index = len(clip_table)
            clip_by_key[key] = index
            clip_table.append(points(clip.points))
            return index

        def line_type_ref(value: DwgSceneLineType) -> int:
            key = (tuple[Any, ...](value.pattern), value.scale)
            existing = line_type_by_key.get(key)
            if existing is not None:
                return existing
            index = len(line_type_table)
            line_type_by_key[key] = index
            line_type_table.append({"pattern": list[Any](value.pattern), "scale": value.scale})
            return index

        payload: dict[str, Any] = {
            "scene_format_version": self.scene_format_version,
            "extractor_version": self.extractor_version,
            "file_sha256": self.file_sha256,
            "acad_version": self.acad_version,
            "layouts": [
                {
                    "name": item.name,
                    "kind": item.kind,
                    **(
                        {"paper_width_mm": item.paper_width_mm}
                        if item.paper_width_mm is not None
                        else {}
                    ),
                    **(
                        {"paper_height_mm": item.paper_height_mm}
                        if item.paper_height_mm is not None
                        else {}
                    ),
                    **({"paper_size": item.paper_size} if item.paper_size is not None else {}),
                    **(
                        {"plot_rotation": item.plot_rotation}
                        if item.plot_rotation is not None
                        else {}
                    ),
                }
                for item in self.layouts
            ],
            "layers": [
                {
                    "name": item.name,
                    "color": item.color,
                    **({"aci": item.aci} if item.aci is not None else {}),
                    "visible": item.visible,
                    "plottable": item.plottable,
                    "entity_count": item.entity_count,
                }
                for item in self.layers
            ],
            "entities": [
                {
                    "handle": item.handle,
                    "kind": item.kind,
                    "layer": item.layer,
                    "color": item.color,
                    "draw_order": item.draw_order,
                    **({"viewport_id": item.viewport_id} if item.viewport_id is not None else {}),
                    **(
                        {"model_units_per_paper": item.model_units_per_paper}
                        if item.model_units_per_paper is not None
                        else {}
                    ),
                    **({"clip_ref": clip_ref(item.clip)} if item.clip is not None else {}),
                    "visible": item.visible,
                    **({"aci": item.aci} if item.aci is not None else {}),
                    **(
                        {
                            "font": {
                                "style": item.font.style,
                                **({"family": item.font.family} if item.font.family else {}),
                                **({"file": item.font.file} if item.font.file else {}),
                                **({"kind": item.font.kind} if item.font.kind else {}),
                                **({"big_font": item.font.big_font} if item.font.big_font else {}),
                            }
                        }
                        if item.font
                        else {}
                    ),
                    "space": item.space,
                    "layout": item.layout,
                    "block_path": list[Any](item.block_path),
                    "bbox": [coord(value) for value in item.bbox]
                    if item.bbox is not None
                    else None,
                    "geometry": geometry(item.geometry),
                    **({"lineweight": item.lineweight} if item.lineweight is not None else {}),
                    **({"line_type_ref": line_type_ref(item.line_type)} if item.line_type else {}),
                    **(
                        {
                            "underlay": {
                                "file_path": item.underlay.file_path,
                                "page_name": item.underlay.page_name,
                                "insertion": point(item.underlay.insertion),
                                "x_scale": item.underlay.x_scale,
                                "y_scale": item.underlay.y_scale,
                                "rotation": item.underlay.rotation,
                                **(
                                    {"clip": points(item.underlay.clip)}
                                    if item.underlay.clip
                                    else {}
                                ),
                            }
                        }
                        if item.underlay
                        else {}
                    ),
                    **(
                        {"fill_pattern": _pattern_payload(item.fill_pattern)}
                        if item.fill_pattern
                        else {}
                    ),
                    **(
                        {"fill_gradient": _gradient_payload(item.fill_gradient)}
                        if item.fill_gradient
                        else {}
                    ),
                    **(
                        {"fill_loops": [points(loop) for loop in item.fill_loops]}
                        if item.fill_loops
                        else {}
                    ),
                    **(
                        {"hatch_loops": [points(loop) for loop in item.hatch_loops]}
                        if item.hatch_loops
                        else {}
                    ),
                    **(
                        {"text_paths": [points(path) for path in item.text_paths]}
                        if item.text_paths
                        else {}
                    ),
                    **(
                        {"text_layout": _text_layout_payload(item.text_layout)}
                        if item.text_layout
                        else {}
                    ),
                }
                for item in self.entities
            ],
            **({"color_gray": list[Any](self.color_gray)} if self.color_gray else {}),
            "extents": [coord(value) for value in self.extents]
            if self.extents is not None
            else None,
            "paper_unit_mm": self.paper_unit_mm,
            "drawing_units": self.drawing_units,
            "plot_dpi": self.plot_dpi,
            **({"clip": {"points": points(self.clip.points)}} if self.clip is not None else {}),
            "stats": dict[str, Any](self.stats),
        }
        if clip_table:
            payload["clips"] = clip_table
        if line_type_table:
            payload["line_types"] = line_type_table
        point_values = double_array("d")
        for entity in payload["entities"]:
            geometry_value = entity.get("geometry") or {}
            raw_points = geometry_value.get("points")
            if raw_points:
                start = len(point_values) // 2
                for x_value, y_value in raw_points:
                    point_values.append(float(x_value))
                    point_values.append(float(y_value))
                geometry_value["points_ref"] = [start, len(raw_points)]
                del geometry_value["points"]
            for field in ("fill_loops", "hatch_loops", "text_paths"):
                loops = entity.get(field)
                if not loops:
                    continue
                refs = []
                for loop in loops:
                    start = len(point_values) // 2
                    for x_value, y_value in loop:
                        point_values.append(float(x_value))
                        point_values.append(float(y_value))
                    refs.append([start, len(loop)])
                entity[field + "_ref"] = refs
                del entity[field]
        if point_values:
            payload["point_buffer"] = base64.b64encode(point_values.tobytes()).decode("ascii")
            payload["point_count"] = len(point_values) // 2
        return payload

    def filter_bbox(
        self,
        bbox: tuple[float, float, float, float] | None,
        limit: int,
        min_span: float = 0.0,
        candidates: Iterable[DwgSceneEntity] | None = None,
    ) -> tuple[DwgSceneArtifact, bool]:
        """Return entities intersecting a world-space bbox, capped by limit.

        Text and larger entities are prioritised so a panned viewport keeps
        meaningful labels before dense linework.
        """
        if limit <= 0:
            raise ValueError("limit must be positive")
        if min_span < 0:
            raise ValueError("min_span must be non-negative")
        source = list[Any](candidates) if candidates is not None else list[Any](self.entities)
        if bbox is None:
            selected = [
                entity
                for entity in source
                if min_span == 0.0
                or entity.geometry.kind == "text"
                or entity.bbox is None
                or max(
                    entity.bbox[3] - entity.bbox[0],
                    entity.bbox[4] - entity.bbox[1],
                )
                >= min_span
            ]
        else:
            min_x, min_y, max_x, max_y = bbox
            if min_x > max_x or min_y > max_y:
                raise ValueError("invalid bbox")
            selected = [
                entity
                for entity in source
                if entity.bbox is not None
                and len(entity.bbox) == 6
                and entity.bbox[0] <= max_x
                and entity.bbox[3] >= min_x
                and entity.bbox[1] <= max_y
                and entity.bbox[4] >= min_y
                and (
                    min_span == 0.0
                    or entity.geometry.kind == "text"
                    or max(entity.bbox[3] - entity.bbox[0], entity.bbox[4] - entity.bbox[1])
                    >= min_span
                )
            ]

        def selection_key(entity: DwgSceneEntity) -> tuple[int, float, str]:
            return (
                0 if entity.geometry.kind == "text" else 1,
                -_bbox_area(entity.bbox),
                entity.handle,
            )

        truncated = len(selected) > limit
        selected = heapq.nsmallest(limit, selected, key=selection_key)
        filtered_stats = dict[str, Any](self.stats)
        filtered_stats["returned"] = len(selected)
        filtered_stats["truncated"] = int(truncated)
        return (
            DwgSceneArtifact(
                scene_format_version=self.scene_format_version,
                extractor_version=self.extractor_version,
                file_sha256=self.file_sha256,
                acad_version=self.acad_version,
                layouts=self.layouts,
                layers=self.layers,
                entities=tuple[Any, ...](selected),
                color_gray=_aligned_color_gray(self.entities, self.color_gray, tuple(selected)),
                extents=self.extents,
                stats=tuple[Any, ...](filtered_stats.items()),
                paper_unit_mm=self.paper_unit_mm,
                drawing_units=self.drawing_units,
                plot_dpi=self.plot_dpi,
                clip=self.clip,
            ),
            truncated,
        )

    def tile_bbox(self, z: int, x: int, y: int) -> tuple[float, float, float, float]:
        """Return the world bbox for a normalized tile grid."""
        if z < 0 or z > 20:
            raise ValueError("tile z out of range")
        count = 1 << z
        if not 0 <= x < count or not 0 <= y < count:
            raise ValueError("tile x/y out of range")
        if self.extents is None or len(self.extents) != 6:
            raise ValueError("scene has no extents")
        min_x, min_y, max_x, max_y = (
            self.extents[0],
            self.extents[1],
            self.extents[3],
            self.extents[4],
        )
        width = (max_x - min_x) / count
        height = (max_y - min_y) / count
        return (
            min_x + x * width,
            min_y + y * height,
            min_x + (x + 1) * width,
            min_y + (y + 1) * height,
        )

    def for_layout(self, name: str) -> DwgSceneArtifact:
        if name not in {layout.name for layout in self.layouts}:
            raise KeyError(name)
        entities = tuple[Any, ...](entity for entity in self.entities if entity.layout == name)
        counts: dict[str, int] = {}
        for entity in entities:
            counts[entity.layer] = counts.get(entity.layer, 0) + 1
        layers = tuple[Any, ...](
            DwgSceneLayer(
                name=layer.name,
                color=layer.color,
                visible=layer.visible,
                plottable=layer.plottable,
                entity_count=counts.get(layer.name, 0),
                aci=layer.aci,
            )
            for layer in self.layers
        )
        extents = self.extents
        clip = self.clip
        if name != "Model":
            table_entities = [
                entity for entity in entities if entity.kind == "TABLE" and entity.bbox
            ]
            viewport_entities = [entity for entity in entities if entity.viewport_id is not None]
            frame_entities = [
                entity for entity in entities if entity.kind == "VIEWPORT" and entity.bbox
            ]
            base = table_entities or viewport_entities or list[Any](entities)
            source = base + frame_entities if frame_entities else base
            values = [entity.bbox for entity in source if entity.bbox and len(entity.bbox) == 6]
            if values and not frame_entities:
                extents = (
                    min(item[0] for item in values),
                    min(item[1] for item in values),
                    min(item[2] for item in values),
                    max(item[3] for item in values),
                    max(item[4] for item in values),
                    max(item[5] for item in values),
                )
            if frame_entities:
                # Multiple viewports are common: the paper/page viewport is the
                # largest one, title-block and detail viewports are smaller.
                plausible = []
                for item in frame_entities:
                    bbox = item.bbox
                    if not bbox or len(bbox) != 6:
                        continue
                    width = abs(bbox[3] - bbox[0])
                    height = abs(bbox[4] - bbox[1])
                    if width <= 0 or height <= 0:
                        continue
                    ratio = max(width, height) / min(width, height)
                    if 0.5 <= ratio <= 2.05:
                        plausible.append(item)
                frame = max(
                    plausible or frame_entities,
                    key=lambda item: _bbox_area(item.bbox),
                )
                if len(frame.geometry.points) >= 3:
                    clip = DwgSceneClip(points=tuple[Any, ...](frame.geometry.points))
                else:
                    frame_bbox = frame.bbox
                    if frame_bbox and len(frame_bbox) == 6:
                        clip = DwgSceneClip(
                            points=(
                                (frame_bbox[0], frame_bbox[1]),
                                (frame_bbox[3], frame_bbox[1]),
                                (frame_bbox[3], frame_bbox[4]),
                                (frame_bbox[0], frame_bbox[4]),
                            )
                        )
                if clip is not None:
                    xs = [point[0] for point in clip.points]
                    ys = [point[1] for point in clip.points]
                    extents = (min(xs), min(ys), 0.0, max(xs), max(ys), 0.0)
        return DwgSceneArtifact(
            scene_format_version=self.scene_format_version,
            extractor_version=self.extractor_version,
            file_sha256=self.file_sha256,
            acad_version=self.acad_version,
            layouts=self.layouts,
            layers=layers,
            entities=entities,
            color_gray=_aligned_color_gray(self.entities, self.color_gray, entities),
            extents=extents,
            stats=self.stats,
            paper_unit_mm=self.paper_unit_mm,
            drawing_units=self.drawing_units,
            plot_dpi=self.plot_dpi,
            clip=clip,
        )


@runtime_checkable
class ISceneEnricher(Protocol):
    def __call__(self, artifact: DwgSceneArtifact) -> DwgSceneArtifact: ...


@runtime_checkable
class IDwgSceneService(Protocol):
    def extract(self, path: str) -> DwgSceneArtifact: ...

    def extract_layout(self, path: str, layout: str) -> DwgSceneArtifact: ...

    @property
    def timeout_seconds(self) -> int: ...

    def query(
        self,
        artifact: DwgSceneArtifact,
        layout: str,
        bbox: tuple[float, float, float, float] | None,
        limit: int,
        min_span: float = 0.0,
    ) -> tuple[DwgSceneArtifact, bool]: ...


@runtime_checkable
class IPlotStyleService(Protocol):
    @property
    def available(self) -> bool: ...

    def load(self) -> dict[str, object]: ...


@runtime_checkable
class IDwgSceneExtractor(Protocol):
    @property
    def extractor_version(self) -> int: ...

    def extract(
        self, path: str, *, limits: DwgLimits, layout: str | None = None
    ) -> DwgSceneArtifact: ...


@runtime_checkable
class IDwgMetaExtractor(Protocol):
    def extract(self, path: str, *, limits: DwgLimits) -> DwgMetaArtifact: ...


@runtime_checkable
class IDwgMeshExtractor(Protocol):
    """Read-only shaded mesh sidecar contract."""

    def extract(
        self,
        path: str,
        *,
        limits: DwgLimits,
        max_triangles: int | None = None,
    ) -> DwgMeshArtifact: ...


@runtime_checkable
class IDwgSceneCache(Protocol):
    @property
    def extractor_version(self) -> int: ...

    def get(self, file_sha256: str) -> DwgSceneArtifact | None: ...

    def put(self, artifact: DwgSceneArtifact) -> None: ...

    def get_layout(self, file_sha256: str, layout: str) -> DwgSceneArtifact | None: ...

    def put_layout(self, artifact: DwgSceneArtifact, layout: str) -> None: ...


@runtime_checkable
class IDwgAssetRenderer(Protocol):
    """Renderer port for DWG underlay image/PDF assets."""

    def render_pdf(
        self, path: str, mtime_ns: int, page_name: str, dpi: int
    ) -> tuple[bytes, float, float, int]: ...

    def render_tiff(self, content: bytes) -> bytes: ...

    def render_image(self, path: str, mtime_ns: int, dpi: int) -> tuple[bytes, float, float]: ...
