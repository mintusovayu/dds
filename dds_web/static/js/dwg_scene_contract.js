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
        if (entity.line_type) {
            if (!Array.isArray(entity.line_type.pattern) || !entity.line_type.pattern.length ||
                !entity.line_type.pattern.every(finite) ||
                !finite(entity.line_type.scale) || entity.line_type.scale <= 0) {
                return "entity.line_type";
            }
        }
        if (entity.underlay) {
            if (typeof entity.underlay.file_path !== "string" ||
                typeof entity.underlay.page_name !== "string" ||
                !Array.isArray(entity.underlay.insertion) ||
                !finite(entity.underlay.insertion[0]) ||
                !finite(entity.underlay.insertion[1]) ||
                !finite(entity.underlay.x_scale) || entity.underlay.x_scale === 0 ||
                !finite(entity.underlay.y_scale) || entity.underlay.y_scale === 0 ||
                !finite(entity.underlay.rotation)) {
                return "entity.underlay";
            }
            if (entity.underlay.clip && (!Array.isArray(entity.underlay.clip) ||
                entity.underlay.clip.length < 3 ||
                !entity.underlay.clip.every(function (point) {
                    return Array.isArray(point) && finite(point[0]) && finite(point[1]);
                }))) return "entity.underlay.clip";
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

    function expandPointBuffer(scene) {
        if (!scene || !scene.point_buffer || !scene.entities) return;
        var binary;
        try {
            binary = atob(scene.point_buffer);
        } catch (error) {
            throw new Error("DWG scene contract: point_buffer");
        }
        var bytes = new Uint8Array(binary.length);
        for (var index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
        if (bytes.length % 16) throw new Error("DWG scene contract: point_buffer length");
        var view = new DataView(bytes.buffer);
        var count = bytes.length / 16;
        if (scene.point_count !== undefined && scene.point_count !== count) {
            throw new Error("DWG scene contract: point_count");
        }
        for (var entityIndex = 0; entityIndex < scene.entities.length; entityIndex++) {
            var entity = scene.entities[entityIndex];
            var geometry = entity && entity.geometry;
            if (!geometry || geometry.points_ref === undefined) continue;
            var reference = geometry.points_ref;
            if (!Array.isArray(reference) || reference.length !== 2 ||
                !Number.isInteger(reference[0]) || !Number.isInteger(reference[1]) ||
                reference[0] < 0 || reference[1] < 0 ||
                reference[0] + reference[1] > count) {
                throw new Error("DWG scene contract: geometry.points_ref");
            }
            var points = [];
            for (var pointIndex = 0; pointIndex < reference[1]; pointIndex++) {
                var offset = (reference[0] + pointIndex) * 16;
                points.push([view.getFloat64(offset, true), view.getFloat64(offset + 8, true)]);
            }
            geometry.points = points;
        }
        ["fill_loops", "hatch_loops", "text_paths"].forEach(function (field) {
            for (var itemIndex = 0; itemIndex < scene.entities.length; itemIndex++) {
                var entity = scene.entities[itemIndex];
                var refs = entity && entity[field + "_ref"];
                if (!Array.isArray(refs)) continue;
                entity[field] = refs.map(function (reference) {
                    if (!Array.isArray(reference) || reference.length !== 2 ||
                        !Number.isInteger(reference[0]) || !Number.isInteger(reference[1]) ||
                        reference[0] < 0 || reference[1] < 0 ||
                        reference[0] + reference[1] > count) {
                        throw new Error("DWG scene contract: " + field + "_ref");
                    }
                    var loop = [];
                    for (var pointIndex = 0; pointIndex < reference[1]; pointIndex++) {
                        var offset = (reference[0] + pointIndex) * 16;
                        loop.push([view.getFloat64(offset, true), view.getFloat64(offset + 8, true)]);
                    }
                    return loop;
                });
            }
        });
    }

    function expandClips(scene) {
        if (!scene || !Array.isArray(scene.clips) || !Array.isArray(scene.entities)) return;
        if (scene.line_types !== undefined && !Array.isArray(scene.line_types)) {
            throw new Error("DWG scene contract: line_types");
        }
        for (var i = 0; i < scene.clips.length; i++) {
            var points = scene.clips[i];
            if (!Array.isArray(points) || points.length < 3 ||
                !points.every(function (point) {
                    return Array.isArray(point) && finite(point[0]) && finite(point[1]);
                })) {
                throw new Error("DWG scene contract: clips[" + i + "]");
            }
        }
        for (var j = 0; j < scene.entities.length; j++) {
            var entity = scene.entities[j];
            if (!entity) continue;
            if (entity.clip_ref !== undefined && entity.clip_ref !== null) {
                if (!Number.isInteger(entity.clip_ref) || entity.clip_ref < 0 ||
                    entity.clip_ref >= scene.clips.length) {
                    throw new Error("DWG scene contract: entities[" + j + "].clip_ref");
                }
                if (!entity.clip) entity.clip = { points: scene.clips[entity.clip_ref] };
            }
            if (entity.line_type_ref !== undefined && entity.line_type_ref !== null) {
                if (!Array.isArray(scene.line_types) ||
                    !Number.isInteger(entity.line_type_ref) || entity.line_type_ref < 0 ||
                    entity.line_type_ref >= scene.line_types.length) {
                    throw new Error("DWG scene contract: entities[" + j + "].line_type_ref");
                }
                if (!entity.line_type) entity.line_type = scene.line_types[entity.line_type_ref];
            }
        }
    }

    /**
     * @param {Object} scene
     */
    function assertScene(scene) {
        expandPointBuffer(scene);
        expandClips(scene);
        var error = sceneError(scene);
        if (error) throw new Error("DWG scene contract: " + error);
    }

    window.DDSDwgSceneContract = {
        formatVersion: META.formatVersion,
        extractorVersion: META.extractorVersion,
        geometryKinds: GEOMETRY_KINDS,
        sceneError: sceneError,
        expandPointBuffer: expandPointBuffer,
        expandClips: expandClips,
        assertScene: assertScene
    };
}());
