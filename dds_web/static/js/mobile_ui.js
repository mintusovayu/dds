/**
 * Мобильные панели DDS: фильтры и дерево комплекта.
 *
 * Не меняет desktop-разметку: активируется только на узком viewport.
 */
(function () {
    "use strict";

    var MOBILE_QUERY = "(max-width: 768px)";

    function _isMobile() {
        return window.matchMedia && window.matchMedia(MOBILE_QUERY).matches;
    }

    function _setupFilters() {
        var sidebar = document.getElementById("filters-sidebar");
        var toggle = document.getElementById("mobile-filters-toggle");
        var close = document.getElementById("mobile-filters-close");
        if (!sidebar || !toggle) return;

        var backdrop = document.createElement("div");
        backdrop.className = "mobile-backdrop";
        backdrop.hidden = true;
        backdrop.setAttribute("aria-hidden", "true");
        document.body.appendChild(backdrop);

        var lastFocus = null;

        function setOpen(open) {
            if (!_isMobile()) open = false;
            document.body.classList.toggle("mobile-filters-open", open);
            toggle.setAttribute("aria-expanded", open ? "true" : "false");
            sidebar.setAttribute("aria-hidden", open || !_isMobile() ? "false" : "true");
            backdrop.hidden = !open;
            if (open) {
                lastFocus = document.activeElement;
                var first = sidebar.querySelector("input, button, select, a");
                if (first && first.focus) first.focus();
            } else if (lastFocus && lastFocus.focus) {
                lastFocus.focus();
            }
        }

        toggle.addEventListener("click", function () {
            setOpen(!document.body.classList.contains("mobile-filters-open"));
        });
        if (close) close.addEventListener("click", function () { setOpen(false); });
        backdrop.addEventListener("click", function () { setOpen(false); });
        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") setOpen(false);
        });
        var form = document.getElementById("search-form");
        if (form) form.addEventListener("submit", function () { setOpen(false); });

        function sync() {
            if (_isMobile()) {
                if (!document.body.classList.contains("mobile-filters-open")) {
                    sidebar.setAttribute("aria-hidden", "true");
                }
            } else {
                setOpen(false);
                sidebar.removeAttribute("aria-hidden");
            }
        }
        if (window.matchMedia) {
            var mq = window.matchMedia(MOBILE_QUERY);
            if (mq.addEventListener) mq.addEventListener("change", sync);
            else if (mq.addListener) mq.addListener(sync);
        }
        sync();
    }

    function _setupSetPanel() {
        document.addEventListener("click", function (event) {
            var button = event.target.closest(".doc-mobile-set-toggle");
            if (!button) return;
            var docId = button.getAttribute("data-doc-id");
            var body = document.getElementById("doc-body-" + docId);
            var panel = document.getElementById("doc-set-" + docId);
            if (!body || !panel) return;
            var open = !body.classList.contains("mobile-set-open");
            document.querySelectorAll(".doc-body.mobile-set-open").forEach(function (other) {
                other.classList.remove("mobile-set-open");
            });
            document.querySelectorAll(".doc-mobile-set-toggle[aria-expanded='true']").forEach(function (other) {
                other.setAttribute("aria-expanded", "false");
            });
            if (open) {
                body.classList.add("mobile-set-open");
                if (panel.hidden) panel.hidden = false;
                button.setAttribute("aria-expanded", "true");
                panel.scrollIntoView({ block: "nearest", behavior: "smooth" });
            }
        });
    }

    function start() {
        _setupFilters();
        _setupSetPanel();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", start, { once: true });
    } else {
        start();
    }
})();
