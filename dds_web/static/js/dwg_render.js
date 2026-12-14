/**
 * DWG Canvas renderer: text, primitives, fills, hatch dispatch.
 * Pure rendering functions receive viewer state and screen/color helpers.
 */
(function () {
    "use strict";

    function fontFamily(layout) {
        var family = String((layout && layout.family) || "").trim();
        if (family) {
            if (/^(GOST|GOST 2\.304)/i.test(family)) family = "GOST 2.304 type A";
            if (/^ISOCPEUR$/i.test(family)) family = "ISOCPEUR";
            if (/^MIPGOST$/i.test(family)) family = "Mipgost";
            return '"' + family.replace(/"/g, "") + '", Arial, "Liberation Sans", sans-serif';
        }
        var style = String((layout && layout.style) || "").toLowerCase();
        if (style.indexOf("times") !== -1 || style.indexOf("serif") !== -1) {
            return "\"Times New Roman\", \"Liberation Serif\", serif";
        }
        if (style.indexOf("courier") !== -1 || style.indexOf("mono") !== -1) {
            return "\"Courier New\", monospace";
        }
        if (style.indexOf("gost") !== -1) return "\"GOST 2.304 type A\", Arial, sans-serif";
        if (style.indexOf("isocpeur") !== -1) return "\"ISOCPEUR\", Arial, sans-serif";
        if (style.indexOf("mipgost") !== -1) return "\"Mipgost\", Arial, sans-serif";
        return "Arial, \"Liberation Sans\", sans-serif";
    }

    function wrapText(ctx, text, maxWidth) {
        if (!maxWidth || maxWidth <= 0) return [text];
        var words = text.split(/\s+/);
        var lines = [];
        var line = "";
        words.forEach(function (word) {
            var candidate = line ? line + " " + word : word;
            if (line && ctx.measureText(candidate).width > maxWidth) {
                lines.push(line);
                line = word;
            } else {
                line = candidate;
            }
        });
        if (line) lines.push(line);
        return lines.length ? lines : [""];
    }

    function textAlign(halign) {
        var value = String(halign || "Left").toLowerCase();
        if (value === "center" || value === "middle" || value === "aligned" || value === "fit") return "center";
        if (value === "right") return "right";
        return "left";
    }

    function textBaseline(valign) {
        var value = String(valign || "Baseline").toLowerCase();
        if (value === "top") return "top";
        if (value === "middle") return "middle";
        if (value === "bottom") return "bottom";
        return "alphabetic";
    }

    function drawText(ctx, state, geom, layout, bbox, toScreen) {
        if (!geom.anchor || !geom.text) return;
        var size = Math.abs((geom.height || 1.0) * state.view.scale);
        // Do not force every PDF-imported text span to 8 px: at fit that
        // turns thousands of labels into an unreadable raster.
        if (!isFinite(size) || size < 0.6) return;
        // PDF-imported text is often sub-pixel at fit. Keep it legible
        // without the old 8 px minimum that turned whole tables into noise.
        size = Math.max(1.2, size);
        var info = layout || {};
        var widthFactor = Number(info.width_factor || 1);
        if (!isFinite(widthFactor) || widthFactor <= 0) widthFactor = 1;
        var rotation = Number(geom.rotation || 0);
        if (!isFinite(rotation)) rotation = 0;
        var lineSpacing = Number(info.line_spacing || 1);
        if (!isFinite(lineSpacing) || lineSpacing <= 0) lineSpacing = 1;
        var at = toScreen(geom.anchor);
        ctx.save();
        ctx.translate(at[0], at[1]);
        ctx.rotate(-rotation);
        ctx.scale(widthFactor, 1);
        ctx.font = size + "px " + fontFamily(info);
        ctx.textBaseline = "alphabetic";
        ctx.fillStyle = ctx.strokeStyle;
        var text = String(geom.text).replace(/\r/g, "");
        var rawLines = text.split("\n");
        var isMText = info.attach !== undefined && info.attach !== null;
        // Only an explicit MTEXT rectangle width enables wrapping. Using the
        // entity bbox here wrapped cell labels such as "3rd Party" at their
        // own width whenever the fallback font was a few pixels wider.
        var width = Number(info.width || 0) * state.view.scale;
        if (!isFinite(width) || width <= 0) width = 0;
        var lines = [];
        rawLines.forEach(function (raw) {
            wrapText(ctx, raw, width / Math.max(widthFactor, 0.001)).forEach(function (line) {
                lines.push(line);
            });
        });
        if (!lines.length) lines.push("");
        var widths = lines.map(function (line) { return ctx.measureText(line).width; });
        var blockWidth = Math.max.apply(null, widths);
        var lineHeight = size * 1.2 * lineSpacing;
        var blockHeight = lineHeight * Math.max(0, lines.length - 1) + size;
        var column = 0;
        var row = 0;
        if (isMText) {
            var attach = Math.max(1, Math.min(9, Number(info.attach) || 1));
            column = (attach - 1) % 3;
            row = Math.floor((attach - 1) / 3);
        } else {
            var align = textAlign(info.halign);
            column = align === "center" ? 1 : (align === "right" ? 2 : 0);
            var baseline = textBaseline(info.valign);
            row = baseline === "top" ? 0 : (baseline === "middle" ? 1 : 2);
        }
        var offsetY = row === 0 ? size : (row === 1 ? -(blockHeight / 2) + size : -blockHeight + size);
        lines.forEach(function (line, index) {
            var lineWidth = widths[index];
            var offsetX = column === 0 ? 0 : (column === 1 ? -lineWidth / 2 : -lineWidth);
            ctx.fillText(line, offsetX, offsetY + index * lineHeight);
        });
        ctx.restore();
    }

    function drawGeometry(ctx, state, geom, color, textLayout, bbox, lineweight, fillPattern, fillGradient, fillLoops, textPaths, aci, toScreen, displayColor, hatchDraw, lineType) {
        var sourceWhite = /^#ffffff$/i.test(String(color || ""));
        // Only wipeouts need the paper-white fill escape. A white ACI 7
        // hatch/tick must become dark on a white sheet, otherwise the
        // dimension ticks disappear.
        color = displayColor(
            color,
            geom.kind === "wipeout" || geom.kind === "wipeout_inverted",
            aci
        );
        if (
            sourceWhite
            && state.paperMode
            && (geom.kind === "wipeout" || geom.kind === "wipeout_inverted")
        ) {
            color = "#ffffff";
        }
        ctx.strokeStyle = color || "#d8dee9";
        ctx.fillStyle = color || "#d8dee9";
        var width = Number(lineweight);
        var dpi = Number(state.scene && state.scene.plot_dpi) || 96;
        ctx.lineWidth = isFinite(width) && width > 0
            ? Math.max(0.4, Math.min(8, width * (dpi / 25.4)))
            : 1;
        var invertedWipeout = geom.kind === "wipeout_inverted";
        if (geom.kind === "wipeout" || invertedWipeout) {
            color = state.paperMode ? "#ffffff" : "#0b1220";
            ctx.fillStyle = color;
        }
        if (geom.kind === "fill" || geom.kind === "wipeout" || invertedWipeout) {
            var fillPoints = geom.points || [];
            var loops = fillLoops && fillLoops.length ? fillLoops : [fillPoints];
            if (invertedWipeout) {
                var width = state.canvas.clientWidth;
                var height = state.canvas.clientHeight;
                ctx.beginPath();
                ctx.rect(0, 0, width, height);
                loops.forEach(function (loop) {
                    if (!loop || loop.length < 2) return;
                    var first = toScreen(loop[0]);
                    ctx.moveTo(first[0], first[1]);
                    for (var j = 1; j < loop.length; j++) {
                        var p = toScreen(loop[j]);
                        ctx.lineTo(p[0], p[1]);
                    }
                    ctx.closePath();
                });
                ctx.fill("evenodd");
                return;
            }
            if (!loops.length || loops[0].length < 3) return;
            ctx.beginPath();
            loops.forEach(function (loop) {
                if (!loop || loop.length < 2) return;
                var first = toScreen(loop[0]);
                ctx.moveTo(first[0], first[1]);
                for (var i = 1; i < loop.length; i++) {
                    var point = toScreen(loop[i]);
                    ctx.lineTo(point[0], point[1]);
                }
                ctx.closePath();
            });
            ctx.globalAlpha *= 1;
            var hasPattern = !!(fillPattern && fillPattern.lines && fillPattern.lines.length);
            if (fillGradient && fillGradient.colors && fillGradient.colors.length) {
                var screenFill = fillPoints.map(toScreen);
                var minFx = Math.min.apply(null, screenFill.map(function (p) { return p[0]; }));
                var maxFx = Math.max.apply(null, screenFill.map(function (p) { return p[0]; }));
                var minFy = Math.min.apply(null, screenFill.map(function (p) { return p[1]; }));
                var maxFy = Math.max.apply(null, screenFill.map(function (p) { return p[1]; }));
                var ga = Number(fillGradient.angle) || 0;
                var gx = Math.cos(ga), gy = -Math.sin(ga);
                var cxg = (minFx + maxFx) / 2, cyg = (minFy + maxFy) / 2;
                var span = Math.abs((maxFx - minFx) * gx) + Math.abs((maxFy - minFy) * gy);
                var grad = ctx.createLinearGradient(cxg - gx * span / 2, cyg - gy * span / 2, cxg + gx * span / 2, cyg + gy * span / 2);
                fillGradient.colors.forEach(function (entry) {
                    grad.addColorStop(Math.max(0, Math.min(1, Number(entry[0]) || 0)), entry[1]);
                });
                ctx.fillStyle = grad;
            }
            if (!hasPattern || fillGradient) {
                ctx.fill("evenodd");
            }
            if (hasPattern && window.DDSDwgHatch) {
                hatchDraw(
                    ctx, loops, fillPattern, color, bbox, state.view.scale, toScreen
                );
            }
            ctx.globalAlpha /= 1;
        } else if (geom.kind === "line" || geom.kind === "polyline") {
            var points = geom.points || [];
            if (points.length < 2) return;
            ctx.save();
            if (lineType && Array.isArray(lineType.pattern)) {
                var dashScale = Number(lineType.scale) > 0 ? Number(lineType.scale) : 1;
                var dash = lineType.pattern.map(function (value) {
                    return Math.max(0.01, Math.abs(Number(value) || 0) * dashScale * state.view.scale);
                });
                ctx.setLineDash(dash);
            }
            ctx.beginPath();
            var first = toScreen(points[0]);
            ctx.moveTo(first[0], first[1]);
            for (var i = 1; i < points.length; i++) {
                var p = toScreen(points[i]);
                ctx.lineTo(p[0], p[1]);
            }
            if (geom.closed) ctx.closePath();
            ctx.stroke();
            ctx.restore();
        } else if (geom.kind === "point" && geom.points && geom.points.length >= 1) {
            var point = toScreen(geom.points[0]);
            ctx.beginPath();
            ctx.moveTo(point[0] - 2, point[1]);
            ctx.lineTo(point[0] + 2, point[1]);
            ctx.moveTo(point[0], point[1] - 2);
            ctx.lineTo(point[0], point[1] + 2);
            ctx.stroke();
        } else if (geom.kind === "circle" && geom.center) {
            var c = toScreen(geom.center);
            ctx.beginPath();
            ctx.arc(c[0], c[1], Math.abs(geom.radius * state.view.scale), 0, Math.PI * 2);
            ctx.stroke();
        } else if (geom.kind === "arc" && geom.center) {
            var ac = toScreen(geom.center);
            ctx.beginPath();
            ctx.arc(ac[0], ac[1], Math.abs(geom.radius * state.view.scale),
                -geom.end_angle, -geom.start_angle);
            ctx.stroke();
        } else if (geom.kind === "text" && geom.anchor) {
            if (textPaths && textPaths.length) {
                ctx.beginPath();
                textPaths.forEach(function (path) {
                    if (!path || path.length < 2) return;
                    var first = toScreen(path[0]);
                    ctx.moveTo(first[0], first[1]);
                    for (var i = 1; i < path.length; i++) {
                        var point = toScreen(path[i]);
                        ctx.lineTo(point[0], point[1]);
                    }
                });
                ctx.stroke();
                return;
            }
            drawText(ctx, state, geom, textLayout, bbox, toScreen);
        } else if (geom.kind === "image" && geom.points && geom.points.length >= 4) {
            var image = geom._image;
            if (image) {
                var imageCorners = geom.points.map(toScreen);
                var iw = Math.abs(Math.max.apply(null, imageCorners.map(function (p) { return p[0]; })) - Math.min.apply(null, imageCorners.map(function (p) { return p[0]; })));
                var ih = Math.abs(Math.max.apply(null, imageCorners.map(function (p) { return p[1]; })) - Math.min.apply(null, imageCorners.map(function (p) { return p[1]; })));
                var icx = (Math.max.apply(null, imageCorners.map(function (p) { return p[0]; })) + Math.min.apply(null, imageCorners.map(function (p) { return p[0]; }))) / 2;
                var icy = (Math.max.apply(null, imageCorners.map(function (p) { return p[1]; })) + Math.min.apply(null, imageCorners.map(function (p) { return p[1]; }))) / 2;
                if (icx + iw / 2 < 0 || icx - iw / 2 > ctx.canvas.width || icy + ih / 2 < 0 || icy - ih / 2 > ctx.canvas.height) return;
            }
            if (image && (geom.image_ref || (geom.text && /^data:image\//.test(String(geom.text))))) {
                var corners = geom.points.map(toScreen);
                var minX = Math.min.apply(null, corners.map(function (p) { return p[0]; }));
                var maxX = Math.max.apply(null, corners.map(function (p) { return p[0]; }));
                var minY = Math.min.apply(null, corners.map(function (p) { return p[1]; }));
                var maxY = Math.max.apply(null, corners.map(function (p) { return p[1]; }));
                ctx.drawImage(image, minX, minY, maxX - minX, maxY - minY);
                return;
            }
            ctx.beginPath();
            geom.points.forEach(function (point, index) {
                var p = toScreen(point);
                if (index === 0) ctx.moveTo(p[0], p[1]);
                else ctx.lineTo(p[0], p[1]);
            });
            ctx.closePath();
            ctx.globalAlpha *= 0.08;
            ctx.fill();
            ctx.globalAlpha /= 0.08;
            ctx.stroke();
            if (geom.text) {
                var label = toScreen(geom.points[0]);
                ctx.font = "10px Arial, sans-serif";
                ctx.fillStyle = color;
                ctx.fillText(String(geom.text).slice(-48), label[0] + 3, label[1] - 3);
            }
        } else if (geom.kind === "rect" && geom.points && geom.points.length >= 2) {
            var r0 = toScreen(geom.points[0]);
            var r1 = toScreen(geom.points[1]);
            ctx.strokeRect(Math.min(r0[0], r1[0]), Math.min(r0[1], r1[1]),
                Math.abs(r1[0] - r0[0]), Math.abs(r1[1] - r0[1]));
        }
    }

    function drawEntity(ctx, state, entity, lineweight, toScreen, displayColor, entityAci, plotLineweight, clipForEntity, hatchDraw) {
        var geometry = entity.geometry;
        var baseColor = entity._renderColor || entity.color;
        if (entity.kind === "TABLE" && Array.isArray(entity.bbox) && entity.bbox.length === 6) {
            geometry = Object.assign({}, geometry, {
                kind: "rect",
                points: [[entity.bbox[0], entity.bbox[1]], [entity.bbox[3], entity.bbox[4]]]
            });
        }
        var textLayout = entity.text_layout;
        var clip = entity.clip && entity.clip.points;
        if (clip && clip.length >= 3) {
            ctx.save();
            ctx.beginPath();
            clip.forEach(function (point, index) {
                var pointScreen = toScreen(point);
                if (index === 0) ctx.moveTo(pointScreen[0], pointScreen[1]);
                else ctx.lineTo(pointScreen[0], pointScreen[1]);
            });
            ctx.closePath();
            ctx.clip();
            drawGeometry(ctx, state, geometry, baseColor, textLayout, entity.bbox,
                lineweight === undefined ? entity.lineweight : lineweight,
                entity.fill_pattern, entity.fill_gradient, entity.hatch_loops || entity.fill_loops,
                entity.text_paths, entityAci(entity), toScreen, displayColor, hatchDraw, entity.line_type);
            ctx.restore();
            return;
        }
        var clipRect = clipForEntity(entity);
        if (!clipRect) {
            drawGeometry(ctx, state, geometry, baseColor, textLayout, entity.bbox,
                lineweight === undefined ? entity.lineweight : lineweight,
                entity.fill_pattern, entity.fill_gradient, entity.hatch_loops || entity.fill_loops,
                entity.text_paths, entityAci(entity), toScreen, displayColor, hatchDraw, entity.line_type);
            return;
        }
        var a = toScreen([clipRect[0], clipRect[1]]);
        var b = toScreen([clipRect[2], clipRect[3]]);
        ctx.save();
        ctx.beginPath();
        ctx.rect(Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.abs(b[0] - a[0]), Math.abs(b[1] - a[1]));
        ctx.clip();
        drawGeometry(ctx, state, geometry, baseColor, textLayout, entity.bbox,
            lineweight === undefined ? entity.lineweight : lineweight,
            entity.fill_pattern, entity.fill_gradient, entity.hatch_loops || entity.fill_loops,
            entity.text_paths, entityAci(entity), toScreen, displayColor, hatchDraw, entity.line_type);
        ctx.restore();
    }

    window.DDSDwgRender = { drawEntity: drawEntity };
}());
