/**
 * Pure tile-plan helper for the DWG viewer.
 *
 * Computes the normalized tile grid (z/x/y) that covers a world-space bbox
 * inside the drawing extents. No DOM, no fetch, no Canvas.
 */
(function (global) {
    "use strict";

    function _plausible(values) {
        if (!values || values.length !== 6) return false;
        for (var i = 0; i < values.length; i += 1) {
            if (!isFinite(values[i]) || Math.abs(values[i]) >= 1e30) return false;
        }
        return values[0] <= values[3] && values[1] <= values[4];
    }

    function plan(extents, bbox, maxTiles) {
        if (!_plausible(extents) || !bbox || bbox.length !== 4) return null;
        var minX = extents[0], minY = extents[1], maxX = extents[3], maxY = extents[4];
        var extW = maxX - minX, extH = maxY - minY;
        if (!(extW > 0) || !(extH > 0)) return null;
        var room = Math.max(1, Number(maxTiles) || 6);
        var viewW = Math.max(1e-12, bbox[2] - bbox[0]);
        var viewH = Math.max(1e-12, bbox[3] - bbox[1]);
        var ratio = Math.max(extW / viewW, extH / viewH);
        var z = Math.max(0, Math.min(8, Math.ceil(Math.log(Math.max(2, ratio * 2)) / Math.LN2)));
        while (z >= 0) {
            var count = 1 << z;
            var x0 = Math.max(0, Math.min(count - 1, Math.floor((bbox[0] - minX) / extW * count)));
            var x1 = Math.max(0, Math.min(count - 1, Math.floor((bbox[2] - minX) / extW * count)));
            var y0 = Math.max(0, Math.min(count - 1, Math.floor((bbox[1] - minY) / extH * count)));
            var y1 = Math.max(0, Math.min(count - 1, Math.floor((bbox[3] - minY) / extH * count)));
            if (x1 < x0) { var tx = x0; x0 = x1; x1 = tx; }
            if (y1 < y0) { var ty = y0; y0 = y1; y1 = ty; }
            var total = (x1 - x0 + 1) * (y1 - y0 + 1);
            if (total <= room || z === 0) {
                var tiles = [];
                for (var x = x0; x <= x1; x += 1) {
                    for (var y = y0; y <= y1; y += 1) tiles.push({ z: z, x: x, y: y });
                }
                return tiles;
            }
            z -= 1;
        }
        return null;
    }

    global.DDSDwgTilePlan = { plan: plan };
}(window));
