/**
 * Shared collapse control used by the influence panel and the tag card.
 *
 * The icon and chevron geometry and the 160ms rotation motion are part of
 * the common panel vocabulary; owners only provide state and persistence.
 */
(function () {
    "use strict";

    var ICON_PATH = "M4 6h16M7 12h10M10 18h4";
    var CHEVRON_PATH = "M9 18l6-6-6-6";

    function svg(path, className) {
        return '<svg viewBox="0 0 24 24" class="icon icon--sm ' + className +
            '" aria-hidden="true"><path d="' + path + '"/></svg>';
    }

    function icon(extraClass) {
        return svg(ICON_PATH, "panel-toggle__icon" +
            (extraClass ? " " + extraClass : ""));
    }

    function chevron(extraClass) {
        return svg(CHEVRON_PATH, "panel-toggle__chevron" +
            (extraClass ? " " + extraClass : ""));
    }

    function apply(panel, button, body, open, options) {
        var expanded = !!open;
        if (panel) panel.classList.toggle("is-open", expanded);
        if (body) {
            body.hidden = !expanded;
            body.setAttribute("aria-hidden", expanded ? "false" : "true");
        }
        if (!button) return;
        button.setAttribute("aria-expanded", expanded ? "true" : "false");
        if (options && (options.onTitle || options.offTitle) && window.DdsControlState) {
            window.DdsControlState.setExpanded(button, expanded, options);
        }
    }

    window.DdsPanelToggle = {
        icon: icon,
        chevron: chevron,
        apply: apply,
    };
}());
