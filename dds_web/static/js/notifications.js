/**
 * Уведомления о завершении фоновых операций.
 */
(function () {
    "use strict";

    function container() {
        var el = document.getElementById("dds-toasts");
        if (!el) {
            el = document.createElement("div");
            el.id = "dds-toasts";
            el.className = "dds-toasts";
            el.setAttribute("aria-live", "polite");
            document.body.appendChild(el);
        }
        return el;
    }

    function show(message, kind) {
        var root = container();
        var toast = document.createElement("div");
        toast.className = "dds-toast" + (kind === "error" ? " dds-toast--error" : "");
        var text = document.createElement("span");
        text.className = "dds-toast__text";
        text.textContent = message;
        var close = document.createElement("button");
        close.type = "button";
        close.className = "dds-toast__close";
        close.textContent = "×";
        close.setAttribute("aria-label", "Закрыть уведомление");
        close.addEventListener("click", function () {
            toast.remove();
        });
        toast.appendChild(text);
        toast.appendChild(close);
        root.appendChild(toast);
        window.setTimeout(function () {
            toast.remove();
        }, 6000);
    }

    window.addEventListener("dds:operation-complete", function (event) {
        var detail = event.detail || {};
        if (detail.ok) {
            show((detail.label || "Операция") + ": завершено", "ok");
        } else {
            show((detail.label || "Операция") + ": " + (detail.error || "ошибка"), "error");
        }
    });

    window.DDSNotifications = { show: show };
})();
