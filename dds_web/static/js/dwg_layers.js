/**
 * DWG layer panel. DOM/state are injected by the viewer.
 *
 * Rows are displayed top-to-bottom (top = frontmost). The viewer keeps the
 * canonical bottom-to-top order in ``state.layerOrder``.
 */
(function () {
    "use strict";

    var current = null;

    function displayOrder() {
        if (!current) return [];
        return Array.prototype.map.call(
            current.list.querySelectorAll(".dwg-viewer__layer"),
            function (row) { return row.dataset.layer; }
        );
    }

    function bottomOrder(order) {
        return order.slice().reverse();
    }

    function clearDragArtifacts(drag) {
        if (!drag) return;
        if (drag.placeholder && drag.placeholder.parentNode) {
            drag.placeholder.parentNode.removeChild(drag.placeholder);
        }
        if (drag.row) {
            drag.row.classList.remove("is-dragging");
            drag.row.removeAttribute("aria-grabbed");
        }
        if (current && current.list) current.list.classList.remove("is-dragging");
        if (drag.keyHandler) {
            window.removeEventListener("keydown", drag.keyHandler, true);
        }
        if (drag.handle && drag.handle.hasPointerCapture &&
            drag.handle.hasPointerCapture(drag.pointerId)) {
            drag.handle.releasePointerCapture(drag.pointerId);
        }
        current.drag = null;
    }

    function cancelDrag() {
        if (!current || !current.drag) return;
        var drag = current.drag;
        clearDragArtifacts(drag);
        if (current.opts.cancelOrder) current.opts.cancelOrder();
    }

    function finishDrag(commit) {
        if (!current || !current.drag) return;
        var drag = current.drag;
        var order = drag.lastOrder || bottomOrder(displayOrder());
        clearDragArtifacts(drag);
        if (commit) {
            if (current.opts.commitOrder) current.opts.commitOrder(order);
        } else if (current.opts.cancelOrder) {
            current.opts.cancelOrder();
        }
    }

    function outside(list, event) {
        var rect = list.getBoundingClientRect();
        return event.clientX < rect.left || event.clientX > rect.right ||
            event.clientY < rect.top || event.clientY > rect.bottom;
    }

    function insertionIndex(event, drag) {
        var names = displayOrder().filter(function (name) { return name !== drag.name; });
        var target = names.length;
        for (var index = 0; index < names.length; index += 1) {
            var row = current.rows[names[index]];
            if (!row) continue;
            var rect = row.getBoundingClientRect();
            if (event.clientY < rect.top + rect.height / 2) {
                target = index;
                break;
            }
        }
        return { names: names, index: target };
    }

    function movePlaceholder(event, drag) {
        var result = insertionIndex(event, drag);
        var names = result.names.slice();
        names.splice(result.index, 0, drag.name);
        if (!drag.placeholder) {
            drag.placeholder = current.opts.el("div", "dwg-viewer__layer-drop");
        }
        var beforeName = result.names[result.index];
        var before = beforeName ? current.rows[beforeName] : null;
        current.list.insertBefore(drag.placeholder, before || null);
        var order = bottomOrder(names);
        if (order.join("|") !== (drag.lastOrder || []).join("|")) {
            drag.lastOrder = order;
            if (current.opts.previewOrder) current.opts.previewOrder(order);
        }
    }

    function onPointerMove(event) {
        if (!current || !current.drag || event.pointerId !== current.drag.pointerId) return;
        event.preventDefault();
        if (outside(current.list, event)) {
            cancelDrag();
            return;
        }
        movePlaceholder(event, current.drag);
    }

    function onPointerUp(event) {
        if (!current || !current.drag || event.pointerId !== current.drag.pointerId) return;
        event.preventDefault();
        if (outside(current.list, event)) {
            cancelDrag();
            return;
        }
        finishDrag(true);
    }

    function onPointerCancel(event) {
        if (!current || !current.drag || event.pointerId !== current.drag.pointerId) return;
        event.preventDefault();
        cancelDrag();
    }

    function startDrag(name, event) {
        var row = current.rows[name];
        if (!row || !event.isPrimary || event.button !== 0) return;
        event.preventDefault();
        var handle = row.querySelector(".dwg-viewer__layer-drag");
        var drag = {
            name: name,
            row: row,
            handle: handle,
            pointerId: event.pointerId,
            lastOrder: current.opts.state.layerOrder.slice(),
            placeholder: null,
            keyHandler: null
        };
        drag.keyHandler = function (keyEvent) {
            if (keyEvent.key === "Escape") {
                keyEvent.preventDefault();
                cancelDrag();
            }
        };
        window.addEventListener("keydown", drag.keyHandler, true);
        current.drag = drag;
        row.classList.add("is-dragging");
        row.setAttribute("aria-grabbed", "true");
        current.list.classList.add("is-dragging");
        if (current.opts.beginDrag) current.opts.beginDrag();
        if (handle) {
            handle.addEventListener("pointermove", onPointerMove);
            handle.addEventListener("pointerup", onPointerUp);
            handle.addEventListener("pointercancel", onPointerCancel);
            if (handle.setPointerCapture) handle.setPointerCapture(event.pointerId);
        }
        movePlaceholder(event, drag);
    }

    function makeRow(layer) {
        var opts = current.opts;
        var row = opts.el("div", "dwg-viewer__layer");
        row.dataset.layer = layer.name;
        var checkbox = document.createElement("input");
        checkbox.type = "checkbox";
        checkbox.checked = layer.visible !== false;
        checkbox.addEventListener("change", function () {
            opts.state.layers[layer.name].checked = checkbox.checked;
            opts.state.layerRevision += 1;
            opts.state.staticKey = "";
            opts.invalidate();
        });
        var swatch = opts.el("span", "dwg-viewer__swatch");
        swatch.style.backgroundColor = layer.color;
        var only = opts.el("button", "dwg-viewer__layer-only", "Только");
        only.type = "button";
        only.title = "Показать только этот слой";
        only.addEventListener("click", function () {
            Object.keys(opts.state.layers).forEach(function (name) {
                opts.state.layers[name].checked = name === layer.name;
                opts.state.layers[name].checkbox.checked = name === layer.name;
            });
            opts.invalidate();
        });
        var opacity = document.createElement("input");
        opacity.type = "range";
        opacity.min = "0";
        opacity.max = "1";
        opacity.step = "0.1";
        opacity.value = "1";
        opacity.className = "dwg-viewer__opacity";
        opacity.title = "Прозрачность слоя";
        opacity.addEventListener("input", function () {
            opts.state.layers[layer.name].opacity = Number(opacity.value);
            opts.invalidate();
        });
        var drag = opts.el("span", "dwg-viewer__layer-drag", "⠿");
        drag.title = "Перетащить слой";
        drag.setAttribute("aria-label", "Перетащить слой " + layer.name);
        drag.setAttribute("role", "button");
        drag.addEventListener("pointerdown", function (event) {
            startDrag(layer.name, event);
        });
        row.appendChild(checkbox);
        row.appendChild(swatch);
        row.appendChild(opts.el("span", "dwg-viewer__layer-name", layer.name));
        row.appendChild(opts.el("span", "dwg-viewer__layer-count", String(layer.entity_count)));
        row.appendChild(only);
        row.appendChild(opacity);
        row.appendChild(drag);
        opts.state.layers[layer.name] = {
            checked: checkbox.checked,
            opacity: 1,
            plottable: layer.plottable !== false,
            checkbox: checkbox,
            label: row
        };
        row.addEventListener("lostpointercapture", function (event) {
            if (current && current.drag && current.drag.pointerId === event.pointerId) {
                cancelDrag();
            }
        });
        current.rows[layer.name] = row;
        return row;
    }

    function setOrder(order) {
        if (!current) return;
        var names = (order || []).slice().reverse();
        names.forEach(function (name) {
            var row = current.rows[name];
            if (row) current.list.appendChild(row);
        });
        current.opts.state.layerOrder = (order || []).slice();
    }

    function render(meta, opts) {
        var list = opts.overlay.querySelector(".dwg-viewer__layers");
        while (list.firstChild) list.removeChild(list.firstChild);
        opts.state.layers = Object.create(null);
        current = {
            opts: opts,
            list: list,
            rows: Object.create(null),
            drag: null
        };
        var names = Array.isArray(opts.state.layerOrder) && opts.state.layerOrder.length
            ? opts.state.layerOrder.slice()
            : meta.layers.map(function (layer) { return layer.name; });
        var byName = Object.create(null);
        meta.layers.forEach(function (layer) { byName[layer.name] = layer; });
        names.slice().reverse().forEach(function (name) {
            var layer = byName[name];
            if (layer) list.appendChild(makeRow(layer));
        });
        meta.layers.forEach(function (layer) {
            if (!current.rows[layer.name]) list.appendChild(makeRow(layer));
        });
    }

    window.DDSDwgLayers = { render: render, setOrder: setOrder };
}());
