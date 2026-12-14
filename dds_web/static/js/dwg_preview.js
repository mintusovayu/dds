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
    var grayCache = Object.create(null);

    function grayColor(value) {
        var key = String(value || "");
        if (grayCache[key]) return grayCache[key];
        var match = /^#([0-9a-f]{6})$/i.exec(key);
        if (!match) return value;
        var number = parseInt(match[1], 16);
        var red = (number >> 16) & 255;
        var green = (number >> 8) & 255;
        var blue = number & 255;
        var gray = Math.round(red * 0.299 + green * 0.587 + blue * 0.114);
        var result = "rgb(" + gray + "," + gray + "," + gray + ")";
        grayCache[key] = result;
        return result;
    }

    function defaultInk() {
        try {
            var value = getComputedStyle(document.documentElement)
                .getPropertyValue("--fg-secondary").trim();
            return value || "#d8dee9";
        } catch (e) {
            return "#d8dee9";
        }
    }

    var escapeHtml = window.DocumentUtils.escapeHtml;

    function icon(name) {
        var paths = {
            plus: '<path d="M12 4v16M4 12h16"/>',
            minus: '<path d="M4 12h16"/>',
            full: '<path d="M8 3H3v5M16 3h5v5M21 16v5h-5M3 16v5h5"/>',
            fullExit: '<path d="M9 3v6H3M15 3v6h6M21 15h-6v6M3 15h6v6"/>',
            gray: '<circle cx="12" cy="12" r="8"/><path d="M12 4a8 8 0 0 1 0 16z" fill="currentColor"/>',
            overlay: '<rect x="3" y="4" width="11" height="14"/><rect x="9" y="2" width="11" height="14" opacity=".65"/>',
        };
        return '<svg viewBox="0 0 24 24" class="icon" aria-hidden="true">' +
            (paths[name] || "") + "</svg>";
    }

    function _eventPoint(event, canvas) {
        var rect = canvas.getBoundingClientRect();
        var sx = rect.width ? canvas.clientWidth / rect.width : 1;
        var sy = rect.height ? canvas.clientHeight / rect.height : 1;
        if (typeof event.offsetX === "number") {
            return [event.offsetX, event.offsetY];
        }
        return [(event.clientX - rect.left) * sx, (event.clientY - rect.top) * sy];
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
        this.layerOrder = [];
        this.layerOrderTouched = false;
        this.previewOrder = null;
        this.dragLayerCache = null;
        this.solo = null;
        this.soloSnapshot = null;
        this.view = { scale: 1, ox: 0, oy: 0 };
        this.userAdjusted = false;
        this._fitScale = 1;
        this._fitMode = "page";
        this._toolbar = null;
        this._layouts = [];
        this.gray = false;
        this.overlay = false;
        this.overlayCompatible = null;
        this.overlayCrop = null;
        this.overlayPage = null;
        this.overlayResult = (this.opts && this.opts.overlayResult) || null;
        if (this.overlayResult && this.overlayResult.compatible) {
            this.overlayCompatible = true;
            this.overlayCrop = this.overlayResult.crop || null;
            this.overlayPage = this.overlayResult.page_rect || null;
        }
        this.overlayCheckPromise = null;
        this.overlayRatio = 0.5;
        this.pdfImage = null;
        this.destroyed = false;
        this._build();
        this._restoreGray();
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
            '<button type="button" data-tool="gray" title="Серое изображение" aria-label="Серое изображение" aria-pressed="false">' + icon("gray") + "</button>" +
            '<button type="button" data-tool="overlay" title="Проверка совмещения DWG/PDF" aria-label="Наложение DWG/PDF" aria-pressed="false" disabled>' + icon("overlay") + "</button>" +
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
        var grayButton = this.root.querySelector('[data-tool="gray"]');
        grayButton.addEventListener("click", function () { self.setGray(!self.gray); });
        var overlayButton = this.root.querySelector('[data-tool="overlay"]');
        if (overlayButton) overlayButton.addEventListener("click", function () {
            if (self.overlayCompatible) self.setOverlay(!self.overlay);
        });
        var slider = document.createElement("input");
        slider.type = "range"; slider.min = "0"; slider.max = "100"; slider.value = "50";
        slider.className = "dwg-embed__overlay-slider"; slider.hidden = true;
        slider.style.cssText = "position:absolute;left:20%;right:20%;bottom:14px;width:60%;z-index:5";
        slider.addEventListener("input", function () { self.overlayRatio = Number(slider.value) / 100; self.draw(); });
        this.root.querySelector(".dwg-embed__canvas-wrap").appendChild(slider);
        this.overlaySlider = slider;
        this.ctx = this.canvas.getContext("2d");
        this.canvas.addEventListener("wheel", function (event) {
            event.preventDefault();
            var point = _eventPoint(event, self.canvas);
            self.zoom(event.deltaY > 0 ? 0.9 : 1.1, point[0], point[1]);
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
            self._notifyToolbar();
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
            self._notifyToolbar();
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

    Preview.prototype._grayKey = function () { return "dds.dwg.gray." + this.docId; };

    Preview.prototype._pdf = function () {
        var self = this;
        if (!this.opts.pdfUrl || this.pdfImage) return;
        var image = new Image();
        image.onload = function () {
            self.pdfImage = image;
            self.draw();
        };
        image.src = this.opts.pdfUrl;
    };

    Preview.prototype.setOverlay = function (value) {
        this.overlay = !!value;
        var button = this.root.querySelector('[data-tool="overlay"]');
        if (button) {
            button.classList.toggle("is-active", this.overlay);
            button.setAttribute("aria-pressed", this.overlay ? "true" : "false");
        }
        if (this.overlaySlider) this.overlaySlider.hidden = !this.overlay;
        if (this.overlay) this._pdf();
        this.draw();
        this._notifyToolbar();
    };

    Preview.prototype._checkOverlay = function () {
        var self = this;
        var button = this.root.querySelector('[data-tool="overlay"]');
        var precomputed = this.overlayResult;
        this.overlayCompatible = null;
        this.overlayCrop = null;
        this.overlayPage = null;
        this.overlayResult = null;
        if (!this.opts.pdfUrl) {
            if (button) {
                button.disabled = true;
                button.title = "PDF недоступен";
            }
            return;
        }
        if (precomputed && (!precomputed.layout || precomputed.layout === this.layout)) {
            this.overlayCompatible = !!precomputed.compatible;
            this.overlayCrop = this.overlayCompatible && precomputed.crop ? precomputed.crop : null;
            this.overlayPage = this.overlayCompatible && precomputed.page_rect ? precomputed.page_rect : null;
            if (button) {
                button.disabled = !this.overlayCompatible;
                button.title = this.overlayCompatible
                    ? "Наложение DWG/PDF"
                    : "Совмещение недоступно: " + (precomputed.reason || "нет границы");
            }
            if (this.overlayCompatible) self.fit(); else self.draw();
            return;
        }
        if (button) {
            button.disabled = true;
            button.title = "Проверка совмещения…";
        }
        if (!this.opts.overlayCheck) {
            if (button) {
                button.disabled = true;
                button.title = "Совмещение недоступно";
            }
            return;
        }
        this.overlayCheckPromise = this.opts.overlayCheck(this.layout).then(function (result) {
            if (self.destroyed) return;
            self.overlayCompatible = !!(result && result.compatible);
            self.overlayCrop = self.overlayCompatible && result.crop ? result.crop : null;
            self.overlayPage = self.overlayCompatible && result.page_rect ? result.page_rect : null;
            if (self.overlayCompatible && result.layout && result.layout !== self.layout &&
                    (self.meta && (self.meta.layouts || []).some(function (item) {
                        return item.name === result.layout;
                    }))) {
                self.setLayout(result.layout);
                return;
            }
            if (button) {
                button.disabled = !self.overlayCompatible;
                button.title = self.overlayCompatible
                    ? "Наложение DWG/PDF"
                    : "Совмещение недоступно: " + ((result && result.reason) || "нет границы");
            }
            if (self.overlayCompatible) self.fit(); else self.draw();
        }).catch(function () {
            if (self.destroyed) return;
            self.overlayCompatible = false;
            self.overlayCrop = null;
            self.overlayPage = null;
            if (button) {
                button.disabled = true;
                button.title = "Совмещение недоступно";
            }
            self.draw();
            self._notifyToolbar();
        });
    };

    Preview.prototype._restoreGray = function () {
        try { this.gray = window.localStorage.getItem(this._grayKey()) === "1"; } catch (e) { this.gray = false; }
        this._updateGrayButton();
        this.draw();
    };

    Preview.prototype._updateGrayButton = function () {
        var button = this.root && this.root.querySelector('[data-tool="gray"]');
        if (!button) return;
        button.classList.toggle("is-active", this.gray);
        window.DdsControlState.setPressed(button, this.gray, {
            onTitle: "Цветное изображение",
            offTitle: "Серое изображение",
        });
    };

    Preview.prototype.setGray = function (value) {
        this.gray = !!value;
        try { window.localStorage.setItem(this._grayKey(), this.gray ? "1" : "0"); } catch (e) { /* ignore */ }
        this._updateGrayButton();
        this.draw();
        this._notifyToolbar();
    };

    Preview.prototype._updateFullButton = function () {
        var button = this.root && this.root.querySelector('[data-tool="full"]');
        if (!button) return;
        var full = document.body.classList.contains("doc-fullscreen-active");
        button.innerHTML = icon(full ? "fullExit" : "full");
        window.DdsControlState.setPressed(button, full, {
            onTitle: "Выйти из полного экрана",
            offTitle: "Полный экран",
        });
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
                self._prepareColors();
                self._initLayerOrder(payload);
                self.publishLayers();
                self.fit();
                self.setStatus("");
                self._checkOverlay();
                self.opts.onScene && self.opts.onScene(payload);
                return payload;
            });
        }).catch(function (error) {
            self.loading = null;
            if (error && error.name === "AbortError") return null;
            self.setStatus(error.code === "unavailable" ? "DWG для документа недоступен" : (error.message || "Ошибка DWG"));
            self._pdfFallback(error);
            return null;
        });
        return this.loading;
    };

    Preview.prototype._resetLayers = function (layers) {
        var previous = this.layers;
        var previousOrder = this.layerOrder || [];
        var order = previousOrder.filter(function (name) {
            return (layers || []).some(function (layer) { return layer.name === name; });
        });
        this.layers = Object.create(null);
        (layers || []).forEach(function (layer) {
            var old = previous[layer.name];
            if (order.indexOf(layer.name) < 0) order.push(layer.name);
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
        this.layerNames = order.slice();
        this.publishLayers();
    };

    Preview.prototype._initLayerOrder = function (scene) {
        var names = (this.layerNames || []).slice();
        Object.keys(this.layers).forEach(function (name) {
            if (names.indexOf(name) < 0) names.push(name);
        });
        var maxOrder = Object.create(null);
        names.forEach(function (name) { maxOrder[name] = -Infinity; });
        ((scene && scene.entities) || []).forEach(function (entity) {
            if (entity && entity.layer && maxOrder[entity.layer] !== undefined) {
                maxOrder[entity.layer] = Math.max(
                    maxOrder[entity.layer], Number(entity.draw_order) || 0
                );
            }
        });
        if (this.layerOrderTouched) {
            var current = this.layerOrder.filter(function (name) { return names.indexOf(name) >= 0; });
            names.forEach(function (name) {
                if (current.indexOf(name) < 0) current.push(name);
            });
            this.layerOrder = current;
            return;
        }
        this.layerOrder = names.slice().sort(function (a, b) {
            var diff = (Number.isFinite(maxOrder[a]) ? maxOrder[a] : 0) -
                (Number.isFinite(maxOrder[b]) ? maxOrder[b] : 0);
            return diff || names.indexOf(a) - names.indexOf(b);
        });
    };

    Preview.prototype._activeOrder = function () {
        return this.previewOrder || this.layerOrder || [];
    };

    Preview.prototype.layersPayload = function () {
        var self = this;
        var order = (this.layerOrder || []).slice().reverse();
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
        this._layouts = (layouts || []).map(function (layout) { return layout.name; });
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
            self._prepareColors();
            self._initLayerOrder(payload);
            self.fit();
            self.setStatus("");
            self._checkOverlay();
            self.publishLayers();
        }).catch(function (error) {
            if (self.destroyed || self._layoutRequest !== request) return;
            self.setStatus(error.message || "Ошибка листа");
            self._pdfFallback(error);
        });
    };

    Preview.prototype._pdfFallback = function (error) {
        if (!this.statusEl) return;
        var code = error && error.code ? String(error.code) : "DWG-500";
        var link = document.createElement("button");
        link.type = "button";
        link.className = "dwg-embed__fallback";
        link.textContent = "Открыть PDF";
        link.addEventListener("click", function () {
            if (window.DdsWorkspace && window.DdsWorkspace.showPdf) {
                window.DdsWorkspace.showPdf(this.docId);
            }
        }.bind(this));
        this.statusEl.textContent = "Ошибка " + code + ": " + ((error && error.message) || "DWG недоступен") + " ";
        this.statusEl.appendChild(link);
    };

    Preview.prototype.setStatus = function (text) {
        this.status = text;
        if (this.statusEl) this.statusEl.textContent = text || "";
        this.statusEl.hidden = !text;
    };

    Preview.prototype.fit = function () {
        if (!this.scene || !this.canvas) return;
        var ext = this.overlayCrop
            ? [this.overlayCrop[0], this.overlayCrop[1], 0,
               this.overlayCrop[2], this.overlayCrop[3], 0]
            : this.scene.extents;
        if (!this.overlayCrop && this.meta && this.meta.layout_extents && this.meta.layout_extents[this.layout]) {
            ext = this.meta.layout_extents[this.layout];
        }
        var width = this.canvas.clientWidth || 1;
        var height = this.canvas.clientHeight || 1;
        if (!ext || ext.length !== 6) {
            this.view = { scale: 1, ox: width / 2, oy: height / 2 };
            this._fitScale = 1;
            this._fitMode = "page";
            this.userAdjusted = false;
            this.draw();
            this._notifyToolbar();
            return;
        }
        var spanX = Math.max(1e-9, ext[3] - ext[0]);
        var spanY = Math.max(1e-9, ext[4] - ext[1]);
        var scale = Math.min(width / spanX, height / spanY) * 0.9;
        this._fitScale = scale;
        this._fitMode = "page";
        this.view.scale = scale;
        this.view.ox = width / 2 - ((ext[0] + ext[3]) / 2) * scale;
        this.view.oy = height / 2 + ((ext[1] + ext[4]) / 2) * scale;
        this.userAdjusted = false;
        this.draw();
        this._notifyToolbar();
    };

    Preview.prototype.fitWidth = function () {
        if (!this.scene || !this.canvas) return;
        var ext = this.overlayCrop
            ? [this.overlayCrop[0], this.overlayCrop[1], 0,
               this.overlayCrop[2], this.overlayCrop[3], 0]
            : this.scene.extents;
        if (!this.overlayCrop && this.meta && this.meta.layout_extents &&
            this.meta.layout_extents[this.layout]) {
            ext = this.meta.layout_extents[this.layout];
        }
        var width = this.canvas.clientWidth || 1;
        var height = this.canvas.clientHeight || 1;
        if (!ext || ext.length !== 6) {
            this.fit();
            return;
        }
        var spanX = Math.max(1e-9, ext[3] - ext[0]);
        var scale = width / spanX;
        this._fitMode = "width";
        this.view.scale = scale;
        this.view.ox = width / 2 - ((ext[0] + ext[3]) / 2) * scale;
        this.view.oy = height / 2 + ((ext[1] + ext[4]) / 2) * scale;
        this.userAdjusted = true;
        this.draw();
        this._notifyToolbar();
    };

    Preview.prototype.resetZoom = function () {
        this.fit();
    };

    Preview.prototype.zoomIn = function () { this.zoom(1.2); };
    Preview.prototype.zoomOut = function () { this.zoom(1 / 1.2); };
    Preview.prototype.getZoomPercent = function () {
        if (!this.view || !this.view.scale || !this._fitScale) return 100;
        return Math.round(this.view.scale / this._fitScale * 100);
    };

    Preview.prototype._notifyToolbar = function () {
        if (this._toolbar && this._toolbar.parentNode) this._updateToolbar();
        document.dispatchEvent(new CustomEvent("dds:viewer-state", {
            detail: { docId: this.docId, mode: "dwg" }
        }));
    };

    Preview.prototype._updateToolbar = function () {
        if (!this._toolbar) return;
        var label = this._toolbar.querySelector("[data-dwg-zoom-label]");
        if (label) label.textContent = this.getZoomPercent() + "%";
        var select = this._toolbar.querySelector("[data-dwg-layout]");
        if (select && this.layout) select.value = this.layout;
        this._toolbar.querySelectorAll("[data-dwg-action^='fit-']").forEach(function (button) {
            var active = (button.dataset.dwgAction === "fit-width" && this._fitMode === "width") ||
                (button.dataset.dwgAction === "fit-page" && this._fitMode === "page");
            button.classList.toggle("is-active", active);
            button.setAttribute("aria-pressed", active ? "true" : "false");
        }, this);
        var gray = this._toolbar.querySelector('[data-dwg-toolbar="gray"]');
        if (gray) {
            gray.classList.toggle("is-active", !!this.gray);
            gray.setAttribute("aria-pressed", this.gray ? "true" : "false");
            gray.title = this.gray ? "Цветное изображение" : "Серое изображение";
        }
        var overlay = this._toolbar.querySelector('[data-dwg-toolbar="overlay"]');
        if (overlay) {
            overlay.disabled = !this.overlayCompatible;
            overlay.classList.toggle("is-active", !!this.overlay);
            overlay.setAttribute("aria-pressed", this.overlay ? "true" : "false");
            overlay.title = this.overlayCompatible
                ? (this.overlay ? "Выключить наложение DWG/PDF" : "Проверка совмещения DWG/PDF")
                : "Совмещение недоступно";
        }
    };

    Preview.prototype.renderToolbar = function (host) {
        if (!host || !this.meta) return;
        host.innerHTML = "";
        var toolbar = document.createElement("div");
        toolbar.className = "viewer-toolbar dwg-embed__toolbar";
        toolbar.setAttribute("role", "toolbar");
        toolbar.setAttribute("aria-label", "Инструменты DWG");
        var layouts = this.meta.layouts || [];
        var options = layouts.map(function (layout) {
            var escaped = String(layout.name).replace(/&/g, "&amp;")
                .replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
            return '<option value="' + escaped + '"' +
                (layout.name === this.layout ? " selected" : "") + ">" +
                escaped + "</option>";
        }, this).join("");
        toolbar.innerHTML =
            '<div class="doc-pager" role="group" aria-label="Лист">' +
            '<span class="doc-page-jump">Лист <select class="doc-viewer-layout" ' +
            'data-dwg-layout aria-label="Лист DWG">' + options + "</select></span></div>" +
            '<div class="doc-zoom-controls" role="group" aria-label="Масштаб">' +
            '<button type="button" class="doc-nav-btn" data-dwg-action="zoom-out" ' +
            'title="Отдалить" aria-label="Отдалить">−</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-value" data-dwg-action="reset" ' +
            'title="Сбросить масштаб"><span data-dwg-zoom-label>100%</span></button>' +
            '<button type="button" class="doc-nav-btn" data-dwg-action="zoom-in" ' +
            'title="Приблизить" aria-label="Приблизить">+</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-dwg-action="fit-width" ' +
            'title="По ширине окна">По ширине</button>' +
            '<button type="button" class="doc-nav-btn doc-zoom-fit" data-dwg-action="fit-page" ' +
            'title="Вся страница">Страница</button></div>' +
            '<div class="doc-viewer-tools" role="group" aria-label="DWG">' +
            '<button type="button" class="doc-nav-btn" data-dwg-toolbar="gray" ' +
            'title="Серое изображение" aria-label="Серое изображение" aria-pressed="false">Серый</button>' +
            '<button type="button" class="doc-nav-btn" data-dwg-toolbar="overlay" ' +
            'title="Совмещение недоступно" aria-label="Наложение DWG/PDF" aria-pressed="false" disabled>Совмещение</button>' +
            "</div>";
        host.appendChild(toolbar);
        this._toolbar = toolbar;
        var self = this;
        toolbar.querySelector("[data-dwg-layout]").addEventListener("change", function () {
            self.setLayout(this.value);
        });
        toolbar.querySelectorAll("[data-dwg-action]").forEach(function (button) {
            button.addEventListener("click", function () {
                var action = button.dataset.dwgAction;
                if (action === "zoom-in") self.zoomIn();
                else if (action === "zoom-out") self.zoomOut();
                else if (action === "reset") self.resetZoom();
                else if (action === "fit-width") self.fitWidth();
                else if (action === "fit-page") self.fit();
            });
        });
        toolbar.querySelector('[data-dwg-toolbar="gray"]').addEventListener("click", function () {
            self.setGray(!self.gray);
        });
        toolbar.querySelector('[data-dwg-toolbar="overlay"]').addEventListener("click", function () {
            if (self.overlayCompatible) self.setOverlay(!self.overlay);
        });
        this._updateToolbar();
    };

    Preview.prototype.zoom = function (factor, x, y) {
        var width = this.canvas.clientWidth;
        var height = this.canvas.clientHeight;
        x = x === undefined ? width / 2 : x;
        y = y === undefined ? height / 2 : y;
        // Keep the world point under the cursor fixed.  Computing it
        // explicitly avoids accumulating error from screen-space deltas.
        var next = window.DDSDwgZoomMath.anchor(this.view, factor, x, y);
        this.view.scale = next.scale;
        this.view.ox = next.ox;
        this.view.oy = next.oy;
        this.userAdjusted = true;
        this._fitMode = "custom";
        this.draw();
        this._notifyToolbar();
    };

    Preview.prototype._screen = function (point) {
        return [point[0] * this.view.scale + this.view.ox,
            -point[1] * this.view.scale + this.view.oy];
    };

    Preview.prototype.paperBounds = function () {
        if (!this.scene) return null;
        if (this.overlayCrop) {
            return [this.overlayCrop[0], this.overlayCrop[1], 0,
                this.overlayCrop[2], this.overlayCrop[3], 0];
        }
        var ext = this.scene.extents;
        if (this.meta && this.meta.layout_extents &&
                this.meta.layout_extents[this.layout]) {
            ext = this.meta.layout_extents[this.layout];
        }
        return ext && ext.length === 6
            ? [ext[0], ext[1], 0, ext[3], ext[4], 0]
            : null;
    };

    Preview.prototype._prepareColors = function () {
        if (!this.scene) return;
        var paperMode = this.layout && this.layout !== "Model";
        var entities = this.scene.entities || [];
        var grayList = this.scene.color_gray || [];
        for (var index = 0; index < entities.length; index++) {
            var entity = entities[index];
            var layer = this.layers[entity.layer];
            var base = entity.color || (layer && layer.color) || "#d8dee9";
            var sourceWhite = /^#(?:fff|ffffff)$/i.test(String(base));
            var stamp = /ШТАМП|STAMP/i.test(String(entity.layer || ""));
            var isFill = entity.geometry && (entity.geometry.kind === "fill" || entity.geometry.kind === "wipeout");
            var isWipeout = entity.geometry && entity.geometry.kind === "wipeout";
            var normal = paperMode && (sourceWhite || stamp) && sourceWhite ? "#1f2937" : base;
            if (paperMode && sourceWhite && isWipeout) {
                normal = "#ffffff";
            }
            var gray = grayList[index];
            if (paperMode && sourceWhite && isFill) {
                gray = "#ffffff";
            } else if (paperMode && sourceWhite) {
                gray = grayColor("#1f2937");
            } else if (!gray) {
                gray = grayColor(normal);
            }
            entity._colorNormal = normal;
            entity._colorGray = gray;
        }
    };

    Preview.prototype.draw = function (options) {
        if (!this.scene || !this.ctx) return;
        options = options || {};
        var cacheLayer = options.cacheLayer || null;
        var baseOnly = !!options.baseOnly;
        var previewMode = !cacheLayer && !baseOnly &&
            !!(this.previewOrder && this.dragLayerCache);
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
            if (!value) return self.gray ? grayColor(ink) : ink;
            var resolved = paperMode && !isFill && isWhite(value) ? "#1f2937" : value;
            return self.gray ? grayColor(resolved) : resolved;
        };
        var aci = function () { return null; };
        var plot = function (value) { return value; };
        var clip = function () { return null; };
        var hatch = window.DDSDwgHatch && window.DDSDwgHatch.draw;
        if (previewMode) {
            ctx.drawImage(this.dragLayerCache.base, 0, 0, width, height);
            this._activeOrder().forEach(function (name) {
                var layerCanvas = self.dragLayerCache.layers[name];
                if (layerCanvas) ctx.drawImage(layerCanvas, 0, 0, width, height);
            });
        } else if (paperMode) {
            ctx.save();
            if (paperBounds) {
                var p0 = screen([paperBounds[0], paperBounds[1]]);
                var p1 = screen([paperBounds[3], paperBounds[4]]);
                var left = Math.min(p0[0], p1[0]);
                var top = Math.min(p0[1], p1[1]);
                var right = Math.max(p0[0], p1[0]);
                var bottom = Math.max(p0[1], p1[1]);
                if (!cacheLayer) {
                    ctx.fillStyle = "#ffffff";
                    ctx.fillRect(left, top, right - left, bottom - top);
                }
                ctx.beginPath();
                ctx.rect(left, top, right - left, bottom - top);
                ctx.clip();
            } else if (!cacheLayer) {
                ctx.fillStyle = "#ffffff";
                ctx.fillRect(0, 0, width, height);
            }
        }
        var entities = baseOnly || previewMode ? [] : (this.scene.entities || []).slice();
        if (cacheLayer) {
            entities = entities.filter(function (entity) { return entity.layer === cacheLayer; });
        }
        var order = this._activeOrder().slice();
        var layerRank = Object.create(null);
        order.forEach(function (name, index) { layerRank[name] = index; });
        var textRank = function (entity) {
            return ["TEXT", "MTEXT", "ATTRIB"].includes(String(entity.kind || "").toUpperCase()) ? 1 : 0;
        };
        entities.sort(function (a, b) {
            var layerDelta = (layerRank[a.layer] === undefined ? 100000 : layerRank[a.layer]) -
                (layerRank[b.layer] === undefined ? 100000 : layerRank[b.layer]);
            if (layerDelta) return layerDelta;
            var textDelta = textRank(a) - textRank(b);
            if (textDelta) return textDelta;
            var aStamp = /ШТАМП|STAMP/i.test(String(a.layer || ""));
            var bStamp = /ШТАМП|STAMP/i.test(String(b.layer || ""));
            if (aStamp !== bStamp) return (aStamp ? 1 : 0) - (bStamp ? 1 : 0);
            return (Number(a.draw_order) || 0) - (Number(b.draw_order) || 0);
        });
        entities.forEach(function (entity) {
            if (paperMode && entity.kind === "VIEWPORT") return;
            var layer = self.layers[entity.layer];
            if (entity.visible === false || (layer && !layer.visible)) return;
            // White HATCH is a real ACI 7 tick/mask; draw it as the resolved
            // dark paper color. Wipeouts keep their white background behavior.
            var fill = entity.color || (layer && layer.color) || ink;
            entity._renderColor = self.gray
                ? (entity._colorGray || grayColor(entity._colorNormal || entity.color))
                : (entity._colorNormal || entity.color);
            var entityColor = function () { return entity._renderColor; };
            var entityLineweight = entity.lineweight;
            if (/ШТАМП|STAMP/i.test(String(entity.layer || ""))) {
                entityLineweight = Math.max(0.8, Number(entityLineweight) || 0);
            }
            window.DDSDwgRender.drawEntity(
                ctx, state, entity, entityLineweight, screen,
                entityColor, aci, plot, clip, hatch
            );
        });
        if (!cacheLayer && !baseOnly && this.overlay && this.pdfImage) {
            var bounds = this.overlayPage || (paperMode ? this.paperBounds() : this.scene.extents);
            if (bounds) {
                var q0 = this._screen([bounds[0], bounds[1]]);
                var q1 = bounds.length === 4
                    ? this._screen([bounds[2], bounds[3]])
                    : this._screen([bounds[3], bounds[4]]);
                ctx.save();
                ctx.globalAlpha = 1 - this.overlayRatio;
                ctx.drawImage(this.pdfImage, Math.min(q0[0], q1[0]), Math.min(q0[1], q1[1]), Math.abs(q1[0] - q0[0]), Math.abs(q1[1] - q0[1]));
                ctx.restore();
            }
        }
        if (paperMode && !previewMode) ctx.restore();
    };

    Preview.prototype._buildLayerCache = function () {
        var width = Math.max(1, this.canvas.clientWidth);
        var height = Math.max(1, this.canvas.clientHeight);
        var dpr = window.devicePixelRatio || 1;
        var make = function () {
            var canvas = document.createElement("canvas");
            canvas.width = Math.round(width * dpr);
            canvas.height = Math.round(height * dpr);
            return canvas;
        };
        var cloneDraw = function (canvas, options) {
            var clone = Object.create(self);
            clone.canvas = canvas;
            clone.ctx = canvas.getContext("2d");
            clone.previewOrder = null;
            clone.dragLayerCache = null;
            clone.overlay = false;
            clone.pdfImage = null;
            clone.draw(options);
        };
        var self = this;
        var base = make();
        cloneDraw(base, { baseOnly: true });
        var layers = Object.create(null);
        var names = this._activeOrder().slice();
        Object.keys(this.layers).forEach(function (name) {
            if (names.indexOf(name) < 0) names.push(name);
        });
        names.forEach(function (name) {
            var canvas = make();
            cloneDraw(canvas, { cacheLayer: name });
            layers[name] = canvas;
        });
        return { width: width, height: height, dpr: dpr, base: base, layers: layers };
    };

    Preview.prototype.beginLayerDrag = function () {
        if (!this.dragLayerCache) this.dragLayerCache = this._buildLayerCache();
    };

    Preview.prototype.previewLayerOrder = function (order) {
        this.previewOrder = (order || []).slice();
        if (!this.dragLayerCache) this.dragLayerCache = this._buildLayerCache();
        this.draw();
    };

    Preview.prototype.commitLayerOrder = function (order) {
        this.layerOrder = (order || []).slice();
        this.layerOrderTouched = true;
        this.previewOrder = null;
        this.dragLayerCache = null;
        this.publishLayers();
        this.draw();
    };

    Preview.prototype.cancelLayerOrder = function () {
        this.previewOrder = null;
        this.dragLayerCache = null;
        this.draw();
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
