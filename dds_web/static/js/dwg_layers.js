/**
 * DWG layer panel. DOM/state are injected by the viewer.
 */
(function () {
    "use strict";

    function render(meta, opts) {
        var list = opts.overlay.querySelector(".dwg-viewer__layers");
        while (list.firstChild) list.removeChild(list.firstChild);
        opts.state.layers = Object.create(null);
        meta.layers.forEach(function (layer) {
            var row = opts.el("div", "dwg-viewer__layer");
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
            row.appendChild(checkbox);
            row.appendChild(swatch);
            row.appendChild(opts.el("span", "dwg-viewer__layer-name", layer.name));
            row.appendChild(opts.el("span", "dwg-viewer__layer-count", String(layer.entity_count)));
            row.appendChild(only);
            row.appendChild(opacity);
            opts.state.layers[layer.name] = {
                checked: checkbox.checked,
                opacity: 1,
                plottable: layer.plottable !== false,
                checkbox: checkbox,
                label: row
            };
            list.appendChild(row);
        });
    }

    window.DDSDwgLayers = { render: render };
}());
