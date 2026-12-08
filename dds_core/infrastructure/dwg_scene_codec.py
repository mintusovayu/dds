"""Strict JSON codec for the DWG scene contract."""

from __future__ import annotations

import base64
import math
import struct
from typing import Any

from ..domain.dwg_scene import (
    DWG_SCENE_EXTRACTOR_VERSION,
    DWG_SCENE_FORMAT_VERSION,
    DwgSceneArtifact,
    DwgSceneClip,
    DwgSceneContractError,
    DwgSceneEntity,
    DwgSceneFillPattern,
    DwgSceneFont,
    DwgSceneGeometry,
    DwgSceneGradient,
    DwgSceneLayer,
    DwgSceneLayout,
    DwgSceneLineType,
    DwgScenePatternLine,
    DwgSceneTextLayout,
    DwgSceneUnderlay,
)


def _require(mapping: dict[str, Any], key: str, kind: type) -> Any:
    if key not in mapping or not isinstance(mapping[key], kind):
        raise DwgSceneContractError(f"invalid scene field: {key}")
    if kind is int and isinstance(mapping[key], bool):
        raise DwgSceneContractError(f"invalid scene field: {key}")
    return mapping[key]


def _unknown(mapping: dict[str, Any], allowed: set[str], where: str) -> None:
    extra = sorted(set(mapping) - allowed)
    if extra:
        raise DwgSceneContractError(f"unknown {where} fields: {', '.join(extra)}")


_ROOT_KEYS = {
    "scene_format_version", "extractor_version", "file_sha256", "acad_version",
    "layouts", "layers", "entities", "extents", "stats", "paper_unit_mm",
    "drawing_units", "plot_dpi", "clip", "clips", "line_types",
    "point_buffer", "point_count", "color_gray",
}
_LAYER_KEYS = {"name", "color", "visible", "plottable", "entity_count", "aci"}
_LAYOUT_KEYS = {"name", "kind", "paper_width_mm", "paper_height_mm", "paper_size", "plot_rotation"}
_ENTITY_KEYS = {
    "handle", "kind", "layer", "color", "draw_order", "viewport_id",
    "model_units_per_paper", "clip", "clip_ref", "line_type_ref", "visible", "aci", "font", "space",
    "layout", "block_path", "bbox", "lineweight", "line_type", "underlay", "fill_pattern",
    "fill_gradient", "fill_loops", "fill_loops_ref", "hatch_loops", "hatch_loops_ref",
    "text_paths", "text_paths_ref",
    "geometry", "text_layout",
}
_GEOMETRY_KEYS = {
    "kind", "points", "points_ref", "closed", "center", "radius", "start_angle",
    "end_angle", "text", "anchor", "height", "rotation", "image_ref",
}


def _pair(value: Any) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise DwgSceneContractError("expected a 2D point")
    x, y = float(value[0]), float(value[1])
    if not math.isfinite(x) or not math.isfinite(y):
        raise DwgSceneContractError("point coordinates must be finite")
    return (x, y)


def _optional_int(value: Any, name: str) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise DwgSceneContractError(f"{name} must be an integer")
    return value


def _optional_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DwgSceneContractError(f"{name} must be a number")
    result = float(value)
    if not math.isfinite(result):
        raise DwgSceneContractError(f"{name} must be finite")
    return result


def _extents(value: Any) -> tuple[float, ...] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        raise DwgSceneContractError("extents must have six values")
    result = tuple(float(item) for item in value)
    if not all(math.isfinite(item) for item in result):
        raise DwgSceneContractError("extents must be finite")
    return result


def _bbox(value: Any) -> tuple[float, ...] | None:
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 6:
        raise DwgSceneContractError("bbox must have six values")
    result = tuple(float(item) for item in value)
    if not all(math.isfinite(item) for item in result):
        raise DwgSceneContractError("bbox coordinates must be finite")
    return result


def _font(value: Any) -> DwgSceneFont | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("font must be an object")
    style = value.get("style")
    if not isinstance(style, str):
        raise DwgSceneContractError("font.style must be a string")
    return DwgSceneFont(
        style=style,
        family=str(value["family"]) if value.get("family") else None,
        file=str(value["file"]) if value.get("file") else None,
        kind=str(value["kind"]) if value.get("kind") else None,
        big_font=str(value["big_font"]) if value.get("big_font") else None,
    )


def _loops(value: Any, minimum: int = 0) -> tuple[tuple[tuple[float, float], ...], ...] | None:
    if value is None:
        return None
    if not isinstance(value, list):
        raise DwgSceneContractError("loops must be a list")
    result = []
    for loop in value:
        if not isinstance(loop, list):
            raise DwgSceneContractError("each loop must be a list")
        points = tuple(_pair(point) for point in loop)
        if len(points) < minimum:
            raise DwgSceneContractError(f"loop requires at least {minimum} points")
        result.append(points)
    return tuple(result)


def _clip(value: Any) -> DwgSceneClip | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("clip must be an object")
    points = value.get("points")
    if not isinstance(points, list) or len(points) < 3:
        raise DwgSceneContractError("clip requires at least three points")
    return DwgSceneClip(points=tuple(_pair(point) for point in points))


def _layout(item: Any, strict: bool) -> DwgSceneLayout:
    if not isinstance(item, dict):
        raise DwgSceneContractError("layout must be an object")
    if strict:
        _unknown(item, _LAYOUT_KEYS, "layout")
    return DwgSceneLayout(
        name=_require(item, "name", str),
        kind=_require(item, "kind", str),
        paper_width_mm=_optional_float(item.get("paper_width_mm"), "layout.paper_width_mm"),
        paper_height_mm=_optional_float(item.get("paper_height_mm"), "layout.paper_height_mm"),
        paper_size=(str(item["paper_size"]) if item.get("paper_size") is not None else None),
        plot_rotation=_optional_int(item.get("plot_rotation"), "layout.plot_rotation"),
    )


def _layer(item: Any, strict: bool) -> DwgSceneLayer:
    if not isinstance(item, dict):
        raise DwgSceneContractError("layer must be an object")
    if strict:
        _unknown(item, _LAYER_KEYS, "layer")
    return DwgSceneLayer(
        name=_require(item, "name", str),
        color=_require(item, "color", str),
        aci=_optional_int(item.get("aci"), "layer.aci"),
        visible=_require(item, "visible", bool),
        plottable=_require(item, "plottable", bool),
        entity_count=_require(item, "entity_count", int),
    )


def _geometry(
    payload: dict[str, Any],
    strict: bool = False,
    point_buffer: list[tuple[float, float]] | None = None,
) -> DwgSceneGeometry:
    if strict:
        _unknown(payload, _GEOMETRY_KEYS, "geometry")
    points_payload = payload.get("points") or []
    reference = payload.get("points_ref")
    if reference is not None:
        if (
            not isinstance(reference, (list, tuple))
            or len(reference) != 2
            or not all(isinstance(value, int) and not isinstance(value, bool) for value in reference)
            or point_buffer is None
        ):
            raise DwgSceneContractError("geometry.points_ref must be [start,count]")
        start, count = reference
        if start < 0 or count < 0 or start + count > len(point_buffer):
            raise DwgSceneContractError("geometry.points_ref out of range")
        points_payload = [[x, y] for x, y in point_buffer[start : start + count]]
    if not isinstance(points_payload, list):
        raise DwgSceneContractError("geometry.points must be a list")
    points = tuple(_pair(point) for point in points_payload)
    center = payload.get("center")
    anchor = payload.get("anchor")
    closed = payload.get("closed")
    if closed is not None and not isinstance(closed, bool):
        raise DwgSceneContractError("geometry.closed must be boolean")
    return DwgSceneGeometry(
        kind=_require(payload, "kind", str),
        points=points,
        closed=closed,
        center=_pair(center) if center else None,
        radius=float(payload["radius"]) if payload.get("radius") is not None else None,
        start_angle=float(payload["start_angle"]) if payload.get("start_angle") is not None else None,
        end_angle=float(payload["end_angle"]) if payload.get("end_angle") is not None else None,
        text=payload.get("text") if isinstance(payload.get("text"), str) else None,
        anchor=_pair(anchor) if anchor else None,
        height=float(payload["height"]) if payload.get("height") is not None else None,
        rotation=float(payload["rotation"]) if payload.get("rotation") is not None else None,
        image_ref=str(payload["image_ref"]) if payload.get("image_ref") is not None else None,
    )


_PATTERN_LINE_KEYS = {"angle", "base", "offset", "dashes"}
_PATTERN_KEYS = {"name", "scale", "angle", "lines"}
_GRADIENT_KEYS = {"name", "angle", "colors"}
_TEXT_LAYOUT_KEYS = {
    "halign", "valign", "attach", "width", "line_spacing", "width_factor",
    "oblique", "style", "generation",
}


def _pattern(value: Any) -> DwgSceneFillPattern | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("fill_pattern must be an object")
    _unknown(value, _PATTERN_KEYS, "fill_pattern")
    lines = []
    for raw in _require(value, "lines", list):
        if not isinstance(raw, dict):
            raise DwgSceneContractError("pattern line must be an object")
        _unknown(raw, _PATTERN_LINE_KEYS, "pattern line")
        lines.append(
            DwgScenePatternLine(
                angle=float(raw.get("angle") or 0.0),
                base=_pair(raw.get("base")),
                offset=_pair(raw.get("offset")),
                dashes=tuple(float(item) for item in (raw.get("dashes") or [])),
            )
        )
    return DwgSceneFillPattern(
        name=_require(value, "name", str),
        scale=float(value.get("scale") or 1.0),
        angle=float(value.get("angle") or 0.0),
        lines=tuple(lines),
    )


def _gradient(value: Any) -> DwgSceneGradient | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("fill_gradient must be an object")
    _unknown(value, _GRADIENT_KEYS, "fill_gradient")
    colors = []
    for raw in _require(value, "colors", list):
        if not isinstance(raw, (list, tuple)) or len(raw) != 2:
            raise DwgSceneContractError("gradient color must be [position, color]")
        colors.append((float(raw[0]), str(raw[1])))
    return DwgSceneGradient(
        name=_require(value, "name", str),
        angle=float(value.get("angle") or 0.0),
        colors=tuple(colors),
    )


def _text_layout(value: Any) -> DwgSceneTextLayout | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("text_layout must be an object")
    _unknown(value, _TEXT_LAYOUT_KEYS, "text_layout")
    return DwgSceneTextLayout(
        halign=str(value.get("halign") or "left"),
        valign=str(value.get("valign") or "baseline"),
        attach=int(value["attach"]) if isinstance(value.get("attach"), int) else None,
        width=float(value["width"]) if isinstance(value.get("width"), (int, float)) else None,
        line_spacing=float(value["line_spacing"]) if isinstance(value.get("line_spacing"), (int, float)) else None,
        width_factor=float(value.get("width_factor") or 1.0),
        oblique=float(value.get("oblique") or 0.0),
        style=str(value.get("style") or ""),
        generation=int(value.get("generation") or 0),
    )


def _line_type(value: Any) -> DwgSceneLineType | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("line_type must be an object")
    pattern = value.get("pattern")
    if not isinstance(pattern, (list, tuple)) or not pattern:
        raise DwgSceneContractError("line_type.pattern must be a non-empty list")
    values = []
    for item in pattern:
        if isinstance(item, bool) or not isinstance(item, (int, float)):
            raise DwgSceneContractError("line_type.pattern must contain numbers")
        number = float(item)
        if not math.isfinite(number) or abs(number) > 1e9:
            raise DwgSceneContractError("line_type.pattern value is invalid")
        values.append(number)
    scale = value.get("scale", 1.0)
    if isinstance(scale, bool) or not isinstance(scale, (int, float)):
        raise DwgSceneContractError("line_type.scale must be a number")
    scale = float(scale)
    if not math.isfinite(scale) or scale <= 0:
        raise DwgSceneContractError("line_type.scale must be positive")
    return DwgSceneLineType(pattern=tuple(values), scale=scale)


def _underlay(value: Any) -> DwgSceneUnderlay | None:
    if value is None:
        return None
    if not isinstance(value, dict):
        raise DwgSceneContractError("underlay must be an object")
    if not isinstance(value.get("file_path"), str) or not isinstance(value.get("page_name"), str):
        raise DwgSceneContractError("underlay path/page must be strings")
    insertion = _pair(value.get("insertion"))
    def number(name: str, default: float = 1.0) -> float:
        raw = value.get(name, default)
        if isinstance(raw, bool) or not isinstance(raw, (int, float)):
            raise DwgSceneContractError(f"underlay.{name} must be a number")
        result = float(raw)
        if not math.isfinite(result):
            raise DwgSceneContractError(f"underlay.{name} must be finite")
        return result
    raw_clip = value.get("clip")
    clip_loops = _loops([raw_clip], 3) if raw_clip is not None else None
    return DwgSceneUnderlay(
        file_path=value["file_path"],
        page_name=value["page_name"],
        insertion=insertion,
        x_scale=number("x_scale"),
        y_scale=number("y_scale"),
        rotation=number("rotation", 0.0),
        clip=clip_loops[0] if clip_loops else None,
    )


def _ref_loops(
    item: dict[str, Any],
    field: str,
    minimum: int,
    point_buffer: list[tuple[float, float]] | None,
) -> tuple[tuple[tuple[float, float], ...], ...] | None:
    raw = item.get(field + "_ref")
    if raw is None:
        return _loops(item.get(field), minimum)
    if not isinstance(raw, list) or point_buffer is None:
        raise DwgSceneContractError(f"{field}_ref must be a list")
    loops: list[tuple[tuple[float, float], ...]] = []
    for reference in raw:
        if (
            not isinstance(reference, (list, tuple))
            or len(reference) != 2
            or not all(isinstance(value, int) and not isinstance(value, bool) for value in reference)
        ):
            raise DwgSceneContractError(f"{field}_ref must contain [start,count]")
        start, count = reference
        if count < minimum or start < 0 or start + count > len(point_buffer):
            raise DwgSceneContractError(f"{field}_ref out of range")
        loops.append(tuple(point_buffer[start : start + count]))
    return tuple(loops)


def _entity(
    item: Any,
    strict: bool,
    clips: list[DwgSceneClip] | None = None,
    line_types: list[DwgSceneLineType] | None = None,
    point_buffer: list[tuple[float, float]] | None = None,
) -> DwgSceneEntity:
    if not isinstance(item, dict):
        raise DwgSceneContractError("entity must be an object")
    if strict:
        _unknown(item, _ENTITY_KEYS, "entity")
    block_path = item.get("block_path") or ()
    if not isinstance(block_path, (list, tuple)) or not all(
        isinstance(part, str) for part in block_path
    ):
        raise DwgSceneContractError("block_path must be a list of strings")
    geometry = _require(item, "geometry", dict)
    draw_order = _require(item, "draw_order", int) if strict else int(item.get("draw_order") or 0)
    visible = _require(item, "visible", bool) if strict else item.get("visible", True)
    scale = item.get("model_units_per_paper")
    model_scale = float(scale) if isinstance(scale, (int, float)) and not isinstance(scale, bool) else None
    line_type = _line_type(item.get("line_type"))
    if line_type is None and item.get("line_type_ref") is not None:
        reference = item.get("line_type_ref")
        if (
            not isinstance(reference, int)
            or isinstance(reference, bool)
            or line_types is None
            or reference < 0
            or reference >= len(line_types)
        ):
            raise DwgSceneContractError("line_type_ref must reference a scene line type")
        line_type = line_types[reference]
    clip = _clip(item.get("clip"))
    if clip is None and item.get("clip_ref") is not None:
        reference = item.get("clip_ref")
        if (
            not isinstance(reference, int)
            or isinstance(reference, bool)
            or clips is None
            or reference < 0
            or reference >= len(clips)
        ):
            raise DwgSceneContractError("clip_ref must reference a scene clip")
        clip = clips[reference]
    return DwgSceneEntity(
        handle=_require(item, "handle", str),
        kind=_require(item, "kind", str),
        layer=_require(item, "layer", str),
        color=_require(item, "color", str),
        draw_order=draw_order,
        viewport_id=_optional_int(item.get("viewport_id"), "viewport_id"),
        model_units_per_paper=model_scale,
        clip=clip,
        visible=visible,
        aci=_optional_int(item.get("aci"), "aci"),
        font=_font(item.get("font")),
        space=_require(item, "space", str),
        layout=_require(item, "layout", str),
        block_path=tuple(block_path),
        bbox=_bbox(item.get("bbox")),
        geometry=_geometry(geometry, strict, point_buffer),
        lineweight=float(item["lineweight"]) if isinstance(item.get("lineweight"), (int, float)) else None,
        line_type=line_type,
        underlay=_underlay(item.get("underlay")),
        fill_pattern=_pattern(item.get("fill_pattern")),
        fill_gradient=_gradient(item.get("fill_gradient")),
        fill_loops=_ref_loops(item, "fill_loops", 3, point_buffer),
        hatch_loops=_ref_loops(item, "hatch_loops", 3, point_buffer),
        text_paths=_ref_loops(item, "text_paths", 2, point_buffer),
        text_layout=_text_layout(item.get("text_layout")),
    )


def scene_from_payload(payload: Any) -> DwgSceneArtifact:
    if not isinstance(payload, dict):
        raise DwgSceneContractError("scene root must be an object")
    try:
        raw_version = _require(payload, "scene_format_version", int)
        if raw_version != DWG_SCENE_FORMAT_VERSION:
            raise DwgSceneContractError(
                f"unsupported scene format: {raw_version}; "
                f"expected {DWG_SCENE_FORMAT_VERSION}; legacy payloads require explicit migration"
            )
        strict = True
        _unknown(payload, _ROOT_KEYS, "scene")
        raw_extractor = _require(payload, "extractor_version", int)
        if raw_extractor != DWG_SCENE_EXTRACTOR_VERSION:
            raise DwgSceneContractError("unsupported scene extractor")
        raw_clips = payload.get("clips") or []
        if not isinstance(raw_clips, list):
            raise DwgSceneContractError("clips must be a list")
        clips: list[DwgSceneClip] = []
        for raw_clip in raw_clips:
            clip = _clip({"points": raw_clip})
            if clip is None:
                raise DwgSceneContractError("clips entries must be polygons")
            clips.append(clip)
        point_buffer: list[tuple[float, float]] = []
        raw_point_buffer = payload.get("point_buffer")
        point_count = payload.get("point_count")
        if raw_point_buffer is not None:
            if not isinstance(raw_point_buffer, str):
                raise DwgSceneContractError("point_buffer must be base64")
            try:
                raw = base64.b64decode(raw_point_buffer, validate=True)
            except (ValueError, TypeError) as exc:
                raise DwgSceneContractError("point_buffer is not valid base64") from exc
            if len(raw) % 16:
                raise DwgSceneContractError("point_buffer has invalid length")
            values = struct.unpack(f"<{len(raw) // 8}d", raw)
            point_buffer = [(values[index], values[index + 1]) for index in range(0, len(values), 2)]
            if point_count is not None and point_count != len(point_buffer):
                raise DwgSceneContractError("point_count does not match point_buffer")
        raw_line_types = payload.get("line_types") or []
        if not isinstance(raw_line_types, list):
            raise DwgSceneContractError("line_types must be a list")
        line_types: list[DwgSceneLineType] = []
        for raw_line_type in raw_line_types:
            line_type = _line_type(raw_line_type)
            if line_type is None:
                raise DwgSceneContractError("line_types entries must be objects")
            line_types.append(line_type)
        stats_payload = payload.get("stats") or {}
        if not isinstance(stats_payload, dict):
            raise DwgSceneContractError("stats must be an object")
        stats = []
        for key, value in stats_payload.items():
            if not isinstance(key, str) or not isinstance(value, int) or isinstance(value, bool):
                raise DwgSceneContractError("stats must map strings to integers")
            stats.append((key, value))
        return DwgSceneArtifact(
            scene_format_version=DWG_SCENE_FORMAT_VERSION,
            extractor_version=DWG_SCENE_EXTRACTOR_VERSION,
            file_sha256=_require(payload, "file_sha256", str),
            acad_version=_require(payload, "acad_version", str),
            layouts=tuple(_layout(item, strict) for item in _require(payload, "layouts", list)),
            layers=tuple(_layer(item, strict) for item in _require(payload, "layers", list)),
            entities=tuple(
                _entity(item, strict, clips, line_types, point_buffer)
                for item in _require(payload, "entities", list)
            ),
            color_gray=tuple(
                str(item) for item in (payload.get("color_gray") or [])
            ),
            extents=_extents(payload.get("extents")),
            stats=tuple(stats),
            paper_unit_mm=float(payload.get("paper_unit_mm") or 1.0),
            drawing_units=str(payload.get("drawing_units") or "ед."),
            plot_dpi=(
                int(payload["plot_dpi"])
                if isinstance(payload.get("plot_dpi"), int)
                and not isinstance(payload.get("plot_dpi"), bool)
                else 96
            ),
            clip=_clip(payload.get("clip")),
        )
    except (TypeError, ValueError, AttributeError) as exc:
        if isinstance(exc, DwgSceneContractError):
            raise
        raise DwgSceneContractError(str(exc)) from exc


def scene_to_payload(artifact: DwgSceneArtifact) -> dict[str, Any]:
    """Compatibility wrapper for infrastructure callers/tests."""
    return artifact.to_payload()
