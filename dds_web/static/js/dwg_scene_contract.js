/**
 * Runtime scene contract for the DWG viewer.
 *
 * JSDoc types mirror schemas/dwg_scene.schema.json. The backend enforces
 * the same invariants; this guard catches stale/mixed payloads in the
 * browser before they reach the renderer.
 */
(function () {
    "use strict";

    /**
     * @typedef {Object} ScenePoint
     * @property {number} 0
     * @property {number} 1
     */

    /**
     * @typedef {Object} SceneClip
     * @property {ScenePoint[]} points
     */

    /**
     * @typedef {Object} SceneEntity
     * @property {string} handle
     * @property {string} kind
     * @property {string} layer
     * @property {string} color
     * @property {number} draw_order
     * @property {number|undefined} viewport_id
     * @property {SceneClip|undefined} clip
     * @property {boolean} visible
     * @property {number|undefined} aci
     * @property {Object} geometry
     * @property {number[]|null} bbox
     */

    var META = window.DDS_DWG_SCENE_META;
    if (!META) throw new Error("DWG scene contract metadata is not loaded");
    var GEOMETRY_KINDS = META.geometryKinds;

    /**
     * @param {unknown} value
     * @returns {value is number}
     */
    function finite(value) {
        return typeof value === "number" && Number.isFinite(value);
    }

    /**
     * @param {SceneEntity} entity
     * @returns {string|null}
     */
    function plausibleBox(values) {
        return Array.isArray(values) && values.length === 6 &&
            values.every(function (value) { return finite(value) && Math.abs(value) < 1e30; }) &&
            values[0] <= values[3] && values[1] <= values[4] && values[2] <= values[5];
    }

    function entityError(entity) {
        if (!entity || typeof entity !== "object") return "entity is not an object";
        if (typeof entity.handle !== "string" || !entity.handle) return "entity.handle";
        if (typeof entity.kind !== "string" || !entity.kind) return "entity.kind";
        if (typeof entity.layer !== "string") return "entity.layer";
        if (typeof entity.color !== "string") return "entity.color";
        var drawOrder = entity.draw_order === undefined ? 0 : entity.draw_order;
        if (!Number.isInteger(drawOrder) || drawOrder < 0) return "entity.draw_order";
        var visible = entity.visible === undefined ? true : entity.visible;
        if (typeof visible !== "boolean") return "entity.visible";
        if (entity.viewport_id !== undefined && entity.viewport_id !== null &&
            (!Number.isInteger(entity.viewport_id) || entity.viewport_id < 0)) {
            return "entity.viewport_id";
        }
        if (entity.aci !== undefined && entity.aci !== null &&
            (!Number.isInteger(entity.aci) || entity.aci < 0 || entity.aci > 257)) {
            return "entity.aci";
        }
        if (entity.bbox !== null && entity.bbox !== undefined) {
            if (!plausibleBox(entity.bbox)) return "entity.bbox";
        }
        var geometry = entity.geometry;
        if (!geometry || !GEOMETRY_KINDS[geometry.kind]) return "entity.geometry.kind";
        if (geometry.kind === "line" || geometry.kind === "polyline") {
            if (!Array.isArray(geometry.points) || geometry.points.length < 2) return "geometry.points";
        }
        if (geometry.kind === "fill" || geometry.kind === "wipeout" || geometry.kind === "wipeout_inverted") {
            if (!Array.isArray(geometry.points) || geometry.points.length < 3) return "geometry.points";
        }
        if (geometry.kind === "rect" && (!Array.isArray(geometry.points) || geometry.points.length < 2)) {
            return "geometry.points";
        }
        if (geometry.kind === "image" && (!Array.isArray(geometry.points) || geometry.points.length < 3)) {
            return "geometry.points";
        }
        if (geometry.kind === "circle" || geometry.kind === "arc") {
            if (!Array.isArray(geometry.center) || !finite(geometry.radius) || geometry.radius <= 0) {
                return "geometry.circle";
            }
        }
        if (geometry.kind === "text" &&
            (!Array.isArray(geometry.anchor) || !finite(geometry.height) || geometry.height <= 0)) return "geometry.text";
        if (geometry.closed !== undefined && geometry.closed !== null &&
            typeof geometry.closed !== "boolean") return "geometry.closed";
        if (geometry.points) {
            for (var i = 0; i < geometry.points.length; i++) {
                var point = geometry.points[i];
                if (!Array.isArray(point) || point.length < 2 || !finite(point[0]) || !finite(point[1])) {
                    return "geometry.points[" + i + "]";
                }
            }
        }
        if (entity.clip) {
            if (!entity.clip || !Array.isArray(entity.clip.points) ||
                entity.clip.points.length < 3 ||
                !entity.clip.points.every(function (point) { return Array.isArray(point) && finite(point[0]) && finite(point[1]); })) {
                return "entity.clip";
            }
        }
        if (entity.fill_pattern) {
            if (!Array.isArray(entity.fill_pattern.lines)) return "entity.fill_pattern";
            for (var k = 0; k < entity.fill_pattern.lines.length; k++) {
                var line = entity.fill_pattern.lines[k];
                if (!line || !finite(line.angle) || !Array.isArray(line.base) || !Array.isArray(line.offset)) {
                    return "entity.fill_pattern.lines[" + k + "]";
                }
            }
        }
        return null;
    }

    /**
     * @param {Object} scene
     * @returns {string|null}
     */
    function sceneError(scene) {
        if (!scene || typeof scene !== "object") return "scene is not an object";
        if (scene.scene_format_version !== META.formatVersion) return "scene_format_version";
        if (scene.extractor_version !== META.extractorVersion) return "extractor_version";
        if (!Array.isArray(scene.entities)) return "entities";
        if (!Array.isArray(scene.layers) || !Array.isArray(scene.layouts)) return "layers/layouts";
        var layerNames = Object.create(null);
        for (var li = 0; li < scene.layers.length; li++) {
            var layer = scene.layers[li];
            if (!layer || typeof layer.name !== "string" || typeof layer.color !== "string" ||
                typeof layer.visible !== "boolean") return "layers[" + li + "]";
            if (layerNames[layer.name]) return "duplicate layer " + layer.name;
            layerNames[layer.name] = true;
        }
        if (scene.extents !== null && scene.extents !== undefined &&
            !plausibleBox(scene.extents)) return "extents";
        if (scene.paper_unit_mm !== undefined && (!finite(scene.paper_unit_mm) || scene.paper_unit_mm <= 0)) {
            return "paper_unit_mm";
        }
        if (scene.plot_dpi !== undefined && (!Number.isInteger(scene.plot_dpi) || scene.plot_dpi <= 0)) {
            return "plot_dpi";
        }
        var seen = Object.create(null);
        for (var i = 0; i < scene.entities.length; i++) {
            var entity = scene.entities[i];
            var error = entityError(entity);
            if (error) return "entities[" + i + "]." + error;
            if (seen[entity.handle]) return "duplicate handle " + entity.handle;
            seen[entity.handle] = true;
        }
        return null;
    }

    /**
     * @param {Object} scene
     */
    function assertScene(scene) {
        var error = sceneError(scene);
        if (error) throw new Error("DWG scene contract: " + error);
    }

    window.DDSDwgSceneContract = {
        formatVersion: META.formatVersion,
        extractorVersion: META.extractorVersion,
        geometryKinds: GEOMETRY_KINDS,
        sceneError: sceneError,
        assertScene: assertScene
    };
}());
