/** DWG ruler math and drawing. */
(function () {
    "use strict";

    function formatDistance(value) {
        var digits = value < 1 ? 4 : (value < 10 ? 3 : (value < 1000 ? 2 : 0));
        return value.toFixed(digits);
    }

    function unitLabel(state) {
        var label = state.scene && state.scene.drawing_units;
        if (!label || label === "0" || label === "ед.") {
            if (state.paperMode && state.scene && Number(state.scene.paper_unit_mm) === 1) return "мм";
            if (state.paperMode && state.scene && Number(state.scene.paper_unit_mm) === 25.4) return "in";
            return "ед.";
        }
        return label;
    }

    function viewportScaleAt(state, point) {
        if (!point) return 1;
        var entries = state.viewportScales || {};
        var keys = Object.keys(entries);
        var bestScale = 1;
        var bestArea = Infinity;
        for (var i = 0; i < keys.length; i++) {
            var entry = entries[keys[i]];
            var bbox = entry && entry.bbox;
            if (!bbox || bbox.length !== 4) continue;
            if (point[0] >= bbox[0] && point[0] <= bbox[2] &&
                point[1] >= bbox[1] && point[1] <= bbox[3] &&
                Number(entry.scale) > 0) {
                var area = Math.abs((bbox[2] - bbox[0]) * (bbox[3] - bbox[1]));
                if (area < bestArea) {
                    bestArea = area;
                    bestScale = Number(entry.scale);
                }
            }
        }
        return bestScale;
    }

    function measurement(state) {
        var ruler = state.ruler;
        var a = ruler.start;
        var b = ruler.end || ruler.preview;
        if (!a || !b) return null;
        var dx = b[0] - a[0];
        var dy = b[1] - a[1];
        var paperDistance = Math.sqrt(dx * dx + dy * dy);
        var scale = state.paperMode
            ? viewportScaleAt(state, [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2])
            : 1;
        var baseDistance = paperDistance * scale;
        var factor = Number(state.calibrationFactor) || 1;
        return {
            paperDistance: paperDistance,
            scale: scale,
            baseDistance: baseDistance,
            factor: factor,
            distance: baseDistance * factor,
            angle: Math.atan2(dy, dx) * 180 / Math.PI
        };
    }

    function text(state) {
        var result = measurement(state);
        if (!result) return "";
        var label = formatDistance(result.distance) + " " + unitLabel(state);
        if (state.paperMode && state.scene && Number(state.scene.paper_unit_mm) > 0 &&
            result.scale !== 1) {
            label += " · " + formatDistance(
                result.paperDistance * Number(state.scene.paper_unit_mm)
            ) + " мм бумаги";
        }
        if (result.factor !== 1) {
            label += " · ×" + formatDistance(result.factor);
        }
        return label + " · " + result.angle.toFixed(1) + "°";
    }

    function draw(ctx, state, screen) {
        var ruler = state.ruler;
        var a = ruler.start;
        var b = ruler.end || ruler.preview;
        if (!a || !b) return;
        var p1 = screen(a);
        var p2 = screen(b);
        var paper = state.paperMode;
        ctx.save();
        ctx.strokeStyle = paper ? "#d97706" : "#ffd166";
        ctx.fillStyle = paper ? "#d97706" : "#ffd166";
        ctx.lineWidth = 1.5;
        ctx.setLineDash([6, 4]);
        ctx.beginPath();
        ctx.moveTo(p1[0], p1[1]);
        ctx.lineTo(p2[0], p2[1]);
        ctx.stroke();
        ctx.setLineDash([]);
        [p1, p2].forEach(function (p) {
            ctx.beginPath();
            ctx.arc(p[0], p[1], 3.5, 0, Math.PI * 2);
            ctx.fill();
        });
        var label = text(state);
        var mx = (p1[0] + p2[0]) / 2;
        var my = (p1[1] + p2[1]) / 2;
        ctx.font = "12px Arial, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        var metrics = ctx.measureText(label);
        var w = metrics.width + 14;
        ctx.fillStyle = paper ? "rgba(255,255,255,0.94)" : "rgba(15,23,42,0.94)";
        ctx.fillRect(mx - w / 2, my - 22, w, 20);
        ctx.strokeStyle = paper ? "#d97706" : "#ffd166";
        ctx.lineWidth = 1;
        ctx.strokeRect(mx - w / 2, my - 22, w, 20);
        ctx.fillStyle = paper ? "#92400e" : "#ffd166";
        ctx.fillText(label, mx, my - 12);
        ctx.restore();
    }

    window.DDSDwgRuler = {
        formatDistance: formatDistance,
        unitLabel: unitLabel,
        measurement: measurement,
        text: text,
        draw: draw
    };
}());
