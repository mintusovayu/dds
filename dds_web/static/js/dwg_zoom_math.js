/**
 * Pure zoom-anchor math for the DWG canvas.
 */
(function (root) {
    "use strict";

    function anchor(view, factor, x, y) {
        var scale = Number(view.scale);
        var worldX = (x - view.ox) / scale;
        var worldY = (view.oy - y) / scale;
        var nextScale = Math.max(1e-12, Math.min(1e9, scale * factor));
        return {
            scale: nextScale,
            ox: x - worldX * nextScale,
            oy: y + worldY * nextScale
        };
    }

    function worldPoint(view, x, y) {
        return {
            x: (x - view.ox) / view.scale,
            y: (view.oy - y) / view.scale
        };
    }

    root.DDSDwgZoomMath = { anchor: anchor, worldPoint: worldPoint };
}(typeof window !== "undefined" ? window : globalThis));
