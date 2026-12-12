/**
 * DdsControlState — единая проекция логического состояния контрола в DOM.
 *
 * Логическое состояние принадлежит владельцу (renderer, rail, preview).
 * Этот модуль только синхронизирует aria/title/label; он не хранит state.
 */
(function (root) {
    "use strict";

    function _title(options, on, fallbackOn, fallbackOff) {
        if (!options) return on ? fallbackOn : fallbackOff;
        return on
            ? (options.onTitle || fallbackOn)
            : (options.offTitle || fallbackOff);
    }

    function _label(options, on, fallbackOn, fallbackOff) {
        if (!options) return on ? fallbackOn : fallbackOff;
        return on
            ? (options.onLabel || options.onTitle || fallbackOn)
            : (options.offLabel || options.offTitle || fallbackOff);
    }

    function setPressed(button, pressed, options) {
        if (!button) return;
        var on = !!pressed;
        button.setAttribute("aria-pressed", on ? "true" : "false");
        button.dataset.controlState = on ? "on" : "off";
        button.title = _title(options, on, "Включено", "Выключено");
        button.setAttribute("aria-label", _label(options, on, button.title, button.title));
    }

    function setExpanded(button, expanded, options) {
        if (!button) return;
        var on = !!expanded;
        button.setAttribute("aria-expanded", on ? "true" : "false");
        button.dataset.controlState = on ? "open" : "closed";
        if (options && (options.onTitle || options.offTitle)) {
            button.title = _title(options, on, "", "");
        }
    }

    function setChecked(input, checked, options) {
        if (!input) return;
        var on = !!checked;
        input.checked = on;
        input.dataset.controlState = on ? "on" : "off";
        if (options && options.title !== undefined) {
            input.title = options.title;
        } else if (options && (options.onTitle || options.offTitle)) {
            input.title = _title(options, on, "", "");
        }
        if (options && options.disabled !== undefined) {
            input.disabled = !!options.disabled;
        }
        if (root.DocumentUtils && root.DocumentUtils.syncToggleTitle) {
            root.DocumentUtils.syncToggleTitle(input);
        }
    }

    root.DdsControlState = {
        setPressed: setPressed,
        setExpanded: setExpanded,
        setChecked: setChecked,
    };
}(typeof window !== "undefined" ? window : globalThis));
