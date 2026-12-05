"""Strict JSON codec for the DWG scene contract."""

from __future__ import annotations

import math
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
    DwgScenePatternLine,
    DwgSceneTextLayout,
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
    "drawing_units", "plot_dpi", "clip",
}
_LAYER_KEYS = {"name", "color", "visible", "plottable", "entity_count", "aci"}
_LAYOUT_KEYS = {"name", "kind"}
_ENTITY_KEYS = {
    "handle", "kind", "layer", "color", "draw_order", "viewport_id",
    "model_units_per_paper", "clip", "visible", "aci", "font", "space",
    "layout", "block_path", "bbox", "lineweight", "fill_pattern",
    "fill_gradient", "fill_loops", "hatch_loops", "text_paths",
    "geometry", "text_layout",
}
_GEOMETRY_KEYS = {
    "kind", "points", "closed", "center", "radius", "start_angle",
    "end_angle", "text", "anchor", "height", "rotation",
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


def _geometry(payload: dict[str, Any], strict: bool = False) -> DwgSceneGeometry:
    if strict:
        _unknown(payload, _GEOMETRY_KEYS, "geometry")
    points_payload = payload.get("points") or []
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


def _entity(item: Any, strict: bool) -> DwgSceneEntity:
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
    return DwgSceneEntity(
        handle=_require(item, "handle", str),
        kind=_require(item, "kind", str),
        layer=_require(item, "layer", str),
        color=_require(item, "color", str),
        draw_order=draw_order,
        viewport_id=_optional_int(item.get("viewport_id"), "viewport_id"),
        model_units_per_paper=model_scale,
        clip=_clip(item.get("clip")),
        visible=visible,
        aci=_optional_int(item.get("aci"), "aci"),
        font=_font(item.get("font")),
        space=_require(item, "space", str),
        layout=_require(item, "layout", str),
        block_path=tuple(block_path),
        bbox=_bbox(item.get("bbox")),
        geometry=_geometry(geometry, strict),
        lineweight=float(item["lineweight"]) if isinstance(item.get("lineweight"), (int, float)) else None,
        fill_pattern=_pattern(item.get("fill_pattern")),
        fill_gradient=_gradient(item.get("fill_gradient")),
        fill_loops=_loops(item.get("fill_loops"), 3),
        hatch_loops=_loops(item.get("hatch_loops"), 3),
        text_paths=_loops(item.get("text_paths"), 2),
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
            entities=tuple(_entity(item, strict) for item in _require(payload, "entities", list)),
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
