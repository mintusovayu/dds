/**
 * Native Office preview renderer: DOCX HTML and XLSX/XLS sheet tables.
 */
(function () {
    "use strict";

    var controllers = Object.create(null);

    function message(container, text) {
        container.innerHTML = "";
        var hint = document.createElement("p");
        hint.className = "native-preview__hint";
        hint.textContent = text;
        container.appendChild(hint);
    }

    function renderSheets(container, sheets) {
        container.innerHTML = "";
        if (!sheets || !sheets.length) {
            message(container, "В документе нет листов.");
            return;
        }
        var tabs = document.createElement("div");
        tabs.className = "native-sheet-tabs";
        var body = document.createElement("div");
        body.className = "native-sheet-body";
        container.appendChild(tabs);
        container.appendChild(body);

        function select(index) {
            tabs.querySelectorAll(".native-sheet-tab").forEach(function (button, i) {
                button.classList.toggle("is-active", i === index);
                button.setAttribute("aria-pressed", i === index ? "true" : "false");
            });
            body.innerHTML = sheets[index].html || "";
        }

        sheets.forEach(function (sheet, index) {
            var button = document.createElement("button");
            button.type = "button";
            button.className = "native-sheet-tab";
            button.textContent = sheet.name || ("Лист " + (index + 1));
            button.addEventListener("click", function () { select(index); });
            tabs.appendChild(button);
        });
        select(0);
    }

    function show(container, docId, signal) {
        if (!container) return Promise.resolve();
        if (controllers[docId]) controllers[docId].abort();
        var controller = new AbortController();
        controllers[docId] = controller;
        var requestSignal = signal || controller.signal;
        message(container, "Загрузка редактируемого документа…");
        return fetch(
            "/api/documents/" + encodeURIComponent(docId) + "/native/preview",
            { credentials: "same-origin", signal: requestSignal }
        ).then(function (response) {
            if (!response.ok) {
                return response.json().then(function (payload) {
                    throw new Error((payload && payload.detail) || "Формат не поддерживается");
                });
            }
            return response.json();
        }).then(function (payload) {
            if (requestSignal.aborted) return;
            if (payload.kind === "office_html") {
                container.innerHTML = payload.html || "";
            } else if (payload.kind === "office_sheet") {
                renderSheets(container, payload.sheets || []);
            } else {
                message(container, "Формат доступен только для скачивания.");
            }
        }).catch(function (error) {
            if (error && error.name === "AbortError") return;
            message(container, (error && error.message) || "Не удалось открыть документ.");
        });
    }

    function clear(docId) {
        if (controllers[docId]) {
            controllers[docId].abort();
            delete controllers[docId];
        }
    }

    window.DdsNativePreview = { show: show, clear: clear };
}());
