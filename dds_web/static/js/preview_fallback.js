/**
 * Shared fallback UI for unavailable previews.
 */
(function (root) {
    "use strict";

    function show(container, text, url) {
        if (!container) return;
        container.textContent = "";
        var hint = document.createElement("p");
        hint.className = "native-preview__hint";
        hint.textContent = text || "Предпросмотр недоступен.";
        container.appendChild(hint);
        if (!url) return;
        var link = document.createElement("a");
        link.className = "btn btn--ghost btn--sm";
        link.href = url;
        link.textContent = "Скачать оригинал";
        container.appendChild(link);
    }

    root.DdsPreviewFallback = { show: show };
}(typeof window !== "undefined" ? window : globalThis));
