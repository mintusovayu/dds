/**
 * Плотность интерфейса: компактная / обычная.
 */
(function () {
    "use strict";

    var KEY = "dds_density";

    function normalize(value) {
        return value === "compact" ? "compact" : "comfortable";
    }

    function apply(value) {
        document.documentElement.setAttribute("data-density", normalize(value));
    }

    function get() {
        try {
            return normalize(window.localStorage.getItem(KEY));
        } catch (e) {
            return "comfortable";
        }
    }

    function set(value) {
        var next = normalize(value);
        try {
            window.localStorage.setItem(KEY, next);
        } catch (e) { /* storage может быть отключён */ }
        apply(next);
        return next;
    }

    function toggle() {
        return set(get() === "compact" ? "comfortable" : "compact");
    }

    apply(get());
    window.DDSDensity = { get: get, set: set, toggle: toggle };
})();
