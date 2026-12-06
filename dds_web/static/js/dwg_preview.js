/**
 * Embedded DWG preview: lazy client, prefetch, canvas controller.
 *
 * Keeps the document tab shell free of the legacy DWG modal. The
 * controller renders into a container inside the document page area and
 * publishes layer changes to the document rail.
 */
(function () {
    "use strict";
    var Client = window.DdsDwgClient;
    var meta = Client.meta;
    var scene = Client.scene;
    var defaultLayout = Client.defaultLayout;
    var previews = Object.create(null);
    function defaultInk() {
        try {
            var value = getComputedStyle(document.documentElement)
                .getPropertyValue("--fg-secondary").trim();
            return value || "#d8dee9";
        } catch (e) {
            return "#d8dee9";
        }
    }

    function escapeHtml(value) {
        return String(value === null || value === undefined ? "" : value)
            .replace(/&/g, "&amp;").replace(/</g, "&lt;")
            .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
    }

    function icon(name) {
        var paths = {
            plus: '<path d="M12 4v16M4 12h16"/>',
            minus: '<path d="M4 12h16"/>',
            full: '<path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"/>',
            fullExit: '<path d="M9 3v6H3M15 3v6h6M21 15h-6v6M3 15h6v6"/>',
        };
        return '<svg viewBox="0 0 24 24" class="icon" aria-hidden="true">' +
            (paths[name] || "") + "</svg>";
    }

    function Preview(container, docId, fileName, opts) {
        this.container = container;
        this.docId = docId;
        this.fileName = fileName || "DWG";
        this.opts = opts || {};
        this.meta = null;
        this.scene = null;
        this.layout = "";
        this.status = "idle";
        this.layers = Object.create(null);
        this.solo = null;
        this.soloSnapshot = null;
        this.view = { scale: 1, ox: 0, oy: 0 };
        this.userAdjusted = false;
        this.destroyed = false;
        this._build();
    }

    Preview.prototype._build = function () {
        var self = this;
        this.root = document.createElement("div");
        this.root.className = "dwg-embed";
        this.root.innerHTML =
            '<div class="dwg-embed__tools">' +
            '<button type="button" data-tool="zoomin" title="Приблизить" aria-label="Приблизить">' + icon("plus") + "</button>" +
            '<button type="button" data-tool="zoomout" title="Отдалить" aria-label="Отдалить">' + icon("minus") + "</button>" +
            '<button type="button" data-tool="full" title="Полный экран" aria-label="Полный экран" aria-pressed="false">' + icon("full") + "</button>" +
            "</div>" +
            '<div class="dwg-embed__canvas-wrap"><canvas class="dwg-embed__canvas" tabindex="0" ' +
            'role="img" aria-label="Просмотр DWG. Стрелки — панорама, плюс и минус — масштаб."></canvas>' +
            '<div class="dwg-embed__status" role="status"></div></div>' +
            '<div class="dwg-embed__footer"><select class="dwg-embed__layout-select" aria-label="Лист DWG"></select></div>';
        this.container.innerHTML = "";
        this.container.appendChild(this.root);
        this.canvas = this.root.querySelector(".dwg-embed__canvas");
        this.statusEl = this.root.querySelector(".dwg-embed__status");
        this.footer = this.root.querySelector(".dwg-embed__layout-select");
        this.footer.addEventListener("change", function () { self.setLayout(self.footer.value); });
        this.ctx = this.canvas.getContext("2d");
        this.canvas.addEventListener("wheel", function (event) {
            event.preventDefault();
            var rect = self.canvas.getBoundingClientRect();
            self.zoom(event.deltaY > 0 ? 0.9 : 1.1,
                event.clientX - rect.left, event.clientY - rect.top);
        }, { passive: false });
        var drag = null;
        this.canvas.addEventListener("pointerdown", function (event) {
            drag = { x: event.clientX, y: event.clientY, ox: self.view.ox, oy: self.view.oy };
            self.canvas.setPointerCapture(event.pointerId);
            self.canvas.classList.add("is-panning");
        });
        this.canvas.addEventListener("pointermove", function (event) {
            if (!drag) return;
            self.view.ox = drag.ox + event.clientX - drag.x;
            self.view.oy = drag.oy + event.clientY - drag.y;
            self.userAdjusted = true;
            self.draw();
        });
        this.canvas.addEventListener("pointerup", function () { drag = null; self.canvas.classList.remove("is-panning"); });
        this.canvas.addEventListener("pointercancel", function () { drag = null; self.canvas.classList.remove("is-panning"); });
        this.canvas.addEventListener("keydown", function (event) {
            var step = 30;
            if (event.key === "+" || event.key === "=") self.zoom(1.2);
            else if (event.key === "-" || event.key === "_") self.zoom(1 / 1.2);
            else if (event.key === "ArrowLeft") { self.view.ox -= step; self.userAdjusted = true; self.draw(); }
            else if (event.key === "ArrowRight") { self.view.ox += step; self.userAdjusted = true; self.draw(); }
            else if (event.key === "ArrowUp") { self.view.oy -= step; self.userAdjusted = true; self.draw(); }
            else if (event.key === "ArrowDown") { self.view.oy += step; self.userAdjusted = true; self.draw(); }
            else return;
            event.preventDefault();
        });
        this.root.querySelectorAll("[data-tool]").forEach(function (button) {
            button.addEventListener("click", function () {
                var tool = button.dataset.tool;
                if (tool === "zoomin") self.zoom(1.2);
                else if (tool === "zoomout") self.zoom(1 / 1.2);
                else if (tool === "full") self.opts.onFullscreen && self.opts.onFullscreen();
            });
        });
        this.resizeObserver = new ResizeObserver(function () {
            if (self.userAdjusted) self.draw();
            else self.fit();
        });
        this.resizeObserver.observe(this.root);
        this._fullscreenListener = function (event) {
            var detail = event.detail || {};
            if (detail.fullscreen !== false && detail.docId &&
                    detail.docId !== self.docId) return;
            self._updateFullButton();
        };
        document.addEventListener("dds:fullscreen-change", this._fullscreenListener);
        this._updateFullButton();
        this.ensure();
    };

    Preview.prototype._updateFullButton = function () {
        var button = this.root && this.root.querySelector('[data-tool="full"]');
        if (!button) return;
        var full = document.body.classList.contains("doc-fullscreen-active");
        button.innerHTML = icon(full ? "fullExit" : "full");
        button.title = full ? "Выйти из полного экрана" : "Полный экран";
        button.setAttribute("aria-label", button.title);
        button.setAttribute("aria-pressed", full ? "true" : "false");
    };

    Preview.prototype.ensure = function () {
        var self = this;
        if (this.loading) return this.loading;
        this.setStatus("Загрузка DWG…");
        this.loading = meta(this.docId).then(function (payload) {
            if (self.destroyed) return null;
            self.meta = payload;
            self.layout = self.opts.layout || defaultLayout(payload);
            self._fillLayouts(payload.layouts || []);
            self.footer.value = self.layout;
            self._resetLayers(payload.layers || []);
            self.opts.onMeta && self.opts.onMeta(payload);
            return scene(self.docId, self.layout).then(function (payload) {
                if (self.destroyed) return null;
                self.scene = payload;
                if (window.DDSDwgSceneContract) window.DDSDwgSceneContract.assertScene(payload);
                self.fit();
                self.setStatus("");
                self.opts.onScene && self.opts.onScene(payload);
                return payload;
            });
        }).catch(function (error) {
            self.loading = null;
            if (error && error.name === "AbortError") return null;
            self.setStatus(error.code === "unavailable" ? "DWG для документа недоступен" : (error.message || "Ошибка DWG"));
            return null;
        });
        return this.loading;
    };

    Preview.prototype._resetLayers = function (layers) {
        var previous = this.layers;
        var order = [];
        this.layers = Object.create(null);
        (layers || []).forEach(function (layer) {
            var old = previous[layer.name];
            order.push(layer.name);
            this.layers[layer.name] = {
                name: layer.name,
                color: layer.color || defaultInk(),
                count: layer.entity_count || 0,
                plottable: layer.plottable !== false,
                visible: old ? old.visible : layer.visible !== false,
                opacity: old ? old.opacity : 1,
            };
        }, this);
        this.layerOrder = order;
        this.publishLayers();
    };

    Preview.prototype.layersPayload = function () {
        var self = this;
        var order = this.layerOrder.slice();
        Object.keys(this.layers).forEach(function (name) {
            if (order.indexOf(name) === -1) order.push(name);
        });
        return order.filter(function (name) {
            return !!self.layers[name];
        }).map(function (name) {
            var layer = self.layers[name];
            return {
                name: name, color: layer.color, count: layer.count,
                visible: layer.visible, opacity: layer.opacity,
                solo: self.solo === name,
            };
        });
    };

    Preview.prototype.publishLayers = function () {
        this.opts.onLayers && this.opts.onLayers(this.layersPayload(), {
            docId: this.docId, layout: this.layout, status: "ready",
        });
    };

    Preview.prototype.setLayerVisibility = function (name, visible) {
        if (!this.layers[name]) return;
        if (this.solo && this.solo !== name) this.restoreSolo();
        this.layers[name].visible = !!visible;
        this.publishLayers();
        this.draw();
    };

    Preview.prototype.soloLayer = function (name) {
        if (!this.layers[name]) return;
        if (this.solo === name) {
            this.restoreSolo();
            return;
        }
        if (!this.solo) {
            this.soloSnapshot = {};
            Object.keys(this.layers).forEach(function (key) {
                this.soloSnapshot[key] = this.layers[key].visible;
            }, this);
        }
        Object.keys(this.layers).forEach(function (key) {
            this.layers[key].visible = key === name;
        }, this);
        this.solo = name;
        this.publishLayers();
        this.draw();
    };

    Preview.prototype.restoreSolo = function () {
        if (!this.solo) return;
        var snapshot = this.soloSnapshot || {};
        Object.keys(this.layers).forEach(function (key) {
            this.layers[key].visible = snapshot[key] !== false;
        }, this);
        this.solo = null;
        this.soloSnapshot = null;
        this.publishLayers();
        this.draw();
    };

    Preview.prototype._fillLayouts = function (layouts) {
        if (!this.footer) return;
        this.footer.innerHTML = "";
        (layouts || []).forEach(function (layout) {
            var option = document.createElement("option");
            option.value = layout.name;
            option.textContent = layout.name;
            this.footer.appendChild(option);
        }, this);
    };

    Preview.prototype.setLayout = function (layout) {
        if (!layout || layout === this.layout) return;
        var self = this;
        this.layout = layout;
        var request = (this._layoutRequest || 0) + 1;
        this._layoutRequest = request;
        if (this.footer) this.footer.value = layout;
        this.setStatus("Загрузка листа…");
        scene(this.docId, layout).then(function (payload) {
            if (self.destroyed || self._layoutRequest !== request) return;
            self.scene = payload;
            if (window.DDSDwgSceneContract) window.DDSDwgSceneContract.assertScene(payload);
            self.fit();
            self.setStatus("");
            self.publishLayers();
        }).catch(function (error) {
            if (self.destroyed || self._layoutRequest !== request) return;
            self.setStatus(error.message || "Ошибка листа");
        });
    };

    Preview.prototype.setStatus = function (text) {
        this.status = text;
        if (this.statusEl) this.statusEl.textContent = text || "";
        this.statusEl.hidden = !text;
    };

    Preview.prototype.fit = function () {
        if (!this.scene || !this.canvas) return;
        var ext = this.scene.extents;
        if (this.meta && this.meta.layout_extents && this.meta.layout_extents[this.layout]) {
            ext = this.meta.layout_extents[this.layout];
        }
        var width = this.canvas.clientWidth || 1;
        var height = this.canvas.clientHeight || 1;
        if (!ext || ext.length !== 6) {
            this.view = { scale: 1, ox: width / 2, oy: height / 2 };
            this.userAdjusted = false;
            this.draw();
            return;
        }
        var spanX = Math.max(1e-9, ext[3] - ext[0]);
        var spanY = Math.max(1e-9, ext[4] - ext[1]);
        var scale = Math.min(width / spanX, height / spanY) * 0.9;
        this.view.scale = scale;
        this.view.ox = width / 2 - ((ext[0] + ext[3]) / 2) * scale;
        this.view.oy = height / 2 + ((ext[1] + ext[4]) / 2) * scale;
        this.userAdjusted = false;
        this.draw();
    };

    Preview.prototype.zoom = function (factor, x, y) {
        var width = this.canvas.clientWidth;
        var height = this.canvas.clientHeight;
        x = x === undefined ? width / 2 : x;
        y = y === undefined ? height / 2 : y;
        this.view.ox = x - (x - this.view.ox) * factor;
        this.view.oy = y - (y - this.view.oy) * factor;
        this.view.scale = Math.max(1e-12, Math.min(1e9, this.view.scale * factor));
        this.userAdjusted = true;
        this.draw();
    };

    Preview.prototype._screen = function (point) {
        return [point[0] * this.view.scale + this.view.ox,
            -point[1] * this.view.scale + this.view.oy];
    };

    Preview.prototype.paperBounds = function () {
        if (!this.scene) return null;
        var ext = this.scene.extents;
        if (this.meta && this.meta.layout_extents &&
                this.meta.layout_extents[this.layout]) {
            ext = this.meta.layout_extents[this.layout];
        }
        var minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
        var found = false;
        (this.scene.entities || []).forEach(function (entity) {
            if (entity.space !== "paper" || entity.kind === "VIEWPORT" ||
                    entity.viewport_id !== undefined && entity.viewport_id !== null) {
                return;
            }
            var bbox = entity.bbox;
            if (!bbox || bbox.length !== 6 ||
                    !isFinite(bbox[0]) || !isFinite(bbox[1]) ||
                    !isFinite(bbox[3]) || !isFinite(bbox[4])) {
                return;
            }
            minX = Math.min(minX, bbox[0]);
            minY = Math.min(minY, bbox[1]);
            maxX = Math.max(maxX, bbox[3]);
            maxY = Math.max(maxY, bbox[4]);
            found = true;
        });
        if (!found) return ext && ext.length === 6 ? ext : null;
        // Only trust the paper-entity union when it covers a meaningful
        // part of the layout; otherwise fall back to the layout extents.
        if (ext && ext.length === 6) {
            var spanX = Math.max(1e-9, ext[3] - ext[0]);
            var spanY = Math.max(1e-9, ext[4] - ext[1]);
            if (maxX - minX < spanX * 0.5 || maxY - minY < spanY * 0.5) {
                return ext;
            }
        }
        return [minX, minY, 0, maxX, maxY, 0];
    };

    Preview.prototype.draw = function () {
        if (!this.scene || !this.ctx) return;
        var canvas = this.canvas;
        var dpr = window.devicePixelRatio || 1;
        var width = Math.max(1, canvas.clientWidth);
        var height = Math.max(1, canvas.clientHeight);
        if (canvas.width !== Math.round(width * dpr) ||
            canvas.height !== Math.round(height * dpr)) {
            canvas.width = Math.round(width * dpr);
            canvas.height = Math.round(height * dpr);
        }
        var ctx = this.ctx;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, width, height);
        var paperMode = this.layout !== "Model";
        var state = {
            scene: this.scene,
            view: this.view,
            canvas: canvas,
            paperMode: paperMode,
            layers: {},
        };
        var self = this;
        Object.keys(this.layers).forEach(function (name) {
            state.layers[name] = { checked: self.layers[name].visible, opacity: self.layers[name].opacity };
        });
        var screen = function (point) { return self._screen(point); };
        var paperBounds = paperMode ? this.paperBounds() : null;
        var ink = paperMode ? "#1f2937" : defaultInk();
        var isWhite = function (value) {
            return /^#(?:fff|ffffff)$/i.test(String(value || ""));
        };
        var color = function (value, isFill) {
            if (!value) return ink;
            return paperMode && !isFill && isWhite(value) ? "#1f2937" : value;
        };
        var aci = function () { return null; };
        var plot = function (value) { return value; };
        var clip = function () { return null; };
        var hatch = window.DDSDwgHatch && window.DDSDwgHatch.draw;
        if (paperMode) {
            ctx.save();
            if (paperBounds) {
                var p0 = screen([paperBounds[0], paperBounds[1]]);
                var p1 = screen([paperBounds[3], paperBounds[4]]);
                var left = Math.min(p0[0], p1[0]);
                var top = Math.min(p0[1], p1[1]);
                var right = Math.max(p0[0], p1[0]);
                var bottom = Math.max(p0[1], p1[1]);
                ctx.fillStyle = "#ffffff";
                ctx.fillRect(left, top, right - left, bottom - top);
                ctx.beginPath();
                ctx.rect(left, top, right - left, bottom - top);
                ctx.clip();
            } else {
                ctx.fillStyle = "#ffffff";
                ctx.fillRect(0, 0, width, height);
            }
        }
        (this.scene.entities || []).forEach(function (entity) {
            if (paperMode && entity.kind === "VIEWPORT") return;
            var layer = self.layers[entity.layer];
            if (entity.visible === false || (layer && !layer.visible)) return;
            var fill = entity.color || (layer && layer.color) || ink;
            window.DDSDwgRender.drawEntity(
                ctx, state, entity, entity.lineweight, screen,
                color, aci, plot, clip, hatch
            );
        });
        if (paperMode) ctx.restore();
    };

    Preview.prototype.destroy = function () {
        this.destroyed = true;
        if (this.resizeObserver) this.resizeObserver.disconnect();
        if (this._fullscreenListener) {
            document.removeEventListener("dds:fullscreen-change", this._fullscreenListener);
        }
        if (this.loading && this.loading.abort) this.loading.abort();
        this.container.innerHTML = "";
        delete previews[this.docId];
    };

    function mount(container, docId, fileName, opts) {
        if (!container) return null;
        if (previews[docId]) previews[docId].destroy();
        var preview = new Preview(container, docId, fileName, opts || {});
        previews[docId] = preview;
        return preview;
    }

    function get(docId) { return previews[docId] || null; }

    function destroy(docId) {
        if (previews[docId]) previews[docId].destroy();
        Client.cancel(docId);
    }

    window.DdsDwgPreview = {
        mount: mount,
        get: get,
        destroy: destroy,
    };
}());
