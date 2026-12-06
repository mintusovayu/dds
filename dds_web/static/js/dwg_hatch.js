/**
 * DWG hatch pattern renderer.
 *
 * Kept separate from the viewer state/DOM so pattern math can evolve and be
 * tested independently. The viewer passes screen/scale explicitly.
 */
(function () {
    "use strict";

    function hatchIntervals(loops, origin, dir, bbox) {
        var hits = [];
        var minX = bbox[0], minY = bbox[1], maxX = bbox[2], maxY = bbox[3];
        loops.forEach(function (loop) {
            for (var i = 0; i < loop.length; i++) {
                var a = loop[i];
                var b = loop[(i + 1) % loop.length];
                var ex = b[0] - a[0], ey = b[1] - a[1];
                var den = dir[0] * ey - dir[1] * ex;
                if (Math.abs(den) < 1e-12) continue;
                var dx = a[0] - origin[0], dy = a[1] - origin[1];
                var t = (dx * ey - dy * ex) / den;
                var u = (dx * dir[1] - dy * dir[0]) / den;
                if (u < -1e-9 || u >= 1 - 1e-9) continue;
                var x = origin[0] + dir[0] * t;
                var y = origin[1] + dir[1] * t;
                if (x < minX - 1e-6 || x > maxX + 1e-6 || y < minY - 1e-6 || y > maxY + 1e-6) continue;
                hits.push(t);
            }
        });
        hits.sort(function (a, b) { return a - b; });
        var intervals = [];
        for (var i = 0; i + 1 < hits.length; i += 2) {
            if (hits[i + 1] - hits[i] > 1e-6) intervals.push([hits[i], hits[i + 1]]);
        }
        return intervals;
    }

    function canvasDash(dashes, scale) {
        var pattern = [];
        var index = 0;
        var leadingGap = 0;
        while (index < dashes.length && dashes[index] < 0) {
            leadingGap += -dashes[index];
            index++;
        }
        if (leadingGap > 0) pattern.push(0, leadingGap * scale);
        for (; index < dashes.length; index++) {
            pattern.push(Math.abs(dashes[index]) * scale);
        }
        return pattern;
    }

    function paintHatch(ctx, loops, pattern, color, bbox, viewScale, screen) {
        if (!pattern || !pattern.lines || !pattern.lines.length) return;
        color = pattern.color || color;
        if (!loops || !loops.length || !bbox || bbox.length < 4) return;
        var minX = bbox[0], minY = bbox[1], maxX = bbox[3], maxY = bbox[4];
        var worldBbox = [minX, minY, maxX, maxY];
        var span = Math.hypot(maxX - minX, maxY - minY);
        if (!isFinite(span) || span <= 0) return;
        ctx.save();
        ctx.strokeStyle = color;
        ctx.lineWidth = 0.6;
        var stipple = String(pattern.name || "").indexOf("FP_") === 0;
        pattern.lines.forEach(function (line) {
            var angle = Number(line.angle) || 0;
            var dir = [Math.cos(angle), Math.sin(angle)];
            var normal = [-dir[1], dir[0]];
            var offset = line.offset || [0, 0];
            var spacing = Math.abs(offset[0] * normal[0] + offset[1] * normal[1]);
            if (!isFinite(spacing) || spacing <= 0) spacing = Math.max(1, span / 20);
            var base = line.base || [0, 0];
            var normalSpan = Math.abs((maxX - minX) * normal[0]) + Math.abs((maxY - minY) * normal[1]);
            var count = Math.min(2000, Math.ceil(normalSpan / spacing) + 2);
            if (line.dashes && line.dashes.length) {
                ctx.setLineDash(canvasDash(line.dashes, viewScale));
            } else {
                ctx.setLineDash([]);
            }
            var projection = (maxX - base[0]) * normal[0] + (maxY - base[1]) * normal[1];
            for (var k = -count; k <= count; k++) {
                var shift = projection - k * spacing;
                var origin = [base[0] + normal[0] * shift, base[1] + normal[1] * shift];
                var intervals = hatchIntervals(loops, origin, dir, worldBbox);
                intervals.forEach(function (interval) {
                    if (stipple) {
                        var dotStep = Math.max(1.8, Math.min(4.2, spacing * 1.15));
                        var offset = Math.abs((k * 1.618 + line.angle * 7.0) % dotStep);
                        for (var t = interval[0] + offset; t < interval[1]; t += dotStep) {
                            var dot = screen([origin[0] + dir[0] * t, origin[1] + dir[1] * t]);
                            ctx.beginPath();
                            ctx.arc(dot[0], dot[1], 0.5, 0, Math.PI * 2);
                            ctx.fill();
                        }
                        return;
                    }
                    var p0 = screen([origin[0] + dir[0] * interval[0], origin[1] + dir[1] * interval[0]]);
                    var p1 = screen([origin[0] + dir[0] * interval[1], origin[1] + dir[1] * interval[1]]);
                    ctx.beginPath();
                    ctx.moveTo(p0[0], p0[1]);
                    ctx.lineTo(p1[0], p1[1]);
                    ctx.stroke();
                });
            }
        });
        ctx.setLineDash([]);
        ctx.restore();
    }

    var CACHE = new Map();
    var CACHE_ORDER = [];
    var CACHE_PIXELS = 0;
    var CACHE_MAX_PIXELS = 32 * 1024 * 1024;
    var CACHE_MAX_ITEMS = 64;

    function signature(loops, pattern, color, bbox, viewScale) {
        var coords = 0;
        for (var i = 0; i < loops.length; i++) {
            coords = (coords * 31 + loops[i].length) | 0;
            for (var j = 0; j < loops[i].length; j++) {
                coords = (coords * 31 + Math.round(loops[i][j][0] * 1000)) | 0;
                coords = (coords * 31 + Math.round(loops[i][j][1] * 1000)) | 0;
            }
        }
        return [
            String(pattern.name || ""), Number(pattern.scale || 1).toFixed(4),
            Number(pattern.angle || 0).toFixed(4), JSON.stringify(pattern.lines || []),
            color, coords, Number(viewScale).toFixed(4),
            bbox.map(function (value) { return Number(value).toFixed(3); }).join(",")
        ].join("|");
    }

    function remember(key, canvas, pixels) {
        CACHE.set(key, { canvas: canvas, pixels: pixels });
        CACHE_ORDER.push(key);
        CACHE_PIXELS += pixels;
        while (CACHE_ORDER.length > CACHE_MAX_ITEMS || CACHE_PIXELS > CACHE_MAX_PIXELS) {
            var old = CACHE_ORDER.shift();
            var entry = CACHE.get(old);
            if (!entry) continue;
            CACHE.delete(old);
            CACHE_PIXELS -= entry.pixels;
        }
    }

    function drawHatchPattern(ctx, loops, pattern, color, bbox, viewScale, screen) {
        if (!pattern || !pattern.lines || !pattern.lines.length ||
            !loops || !loops.length || !bbox || bbox.length < 4) {
            return paintHatch(ctx, loops, pattern, color, bbox, viewScale, screen);
        }
        var minX = bbox[0], minY = bbox[1], maxX = bbox[3], maxY = bbox[4];
        var width = Math.ceil((maxX - minX) * viewScale);
        var height = Math.ceil((maxY - minY) * viewScale);
        if (!isFinite(width) || !isFinite(height) || width <= 0 || height <= 0 ||
            width > 2048 || height > 2048 || width * height > 4 * 1024 * 1024) {
            return paintHatch(ctx, loops, pattern, color, bbox, viewScale, screen);
        }
        if (typeof OffscreenCanvas === "undefined" && typeof document === "undefined") {
            return paintHatch(ctx, loops, pattern, color, bbox, viewScale, screen);
        }
        var key = signature(loops, pattern, color, bbox, viewScale);
        var cached = CACHE.get(key);
        if (!cached) {
            var canvas = typeof OffscreenCanvas !== "undefined"
                ? new OffscreenCanvas(width, height)
                : document.createElement("canvas");
            canvas.width = width;
            canvas.height = height;
            var local = canvas.getContext("2d");
            paintHatch(local, loops, pattern, color, bbox, viewScale, function (point) {
                return [(point[0] - minX) * viewScale, (maxY - point[1]) * viewScale];
            });
            cached = { canvas: canvas, pixels: width * height };
            remember(key, canvas, width * height);
        }
        var topLeft = screen([minX, maxY]);
        var bottomRight = screen([maxX, minY]);
        ctx.drawImage(cached.canvas, topLeft[0], topLeft[1],
            bottomRight[0] - topLeft[0], bottomRight[1] - topLeft[1]);
    }

    function clearCache() {
        CACHE.clear();
        CACHE_ORDER.length = 0;
        CACHE_PIXELS = 0;
    }

    window.DDSDwgHatch = { draw: drawHatchPattern, clear: clearCache };
}());
