/**
 * Карточка документа: metadata, family/relations, TQR, file actions.
 */
(function () {
    "use strict";

    var DocumentUtils = window.DocumentUtils;
    var escapeHtml = DocumentUtils.escapeHtml;
    var _setScrollMemory = null;

    function _docBaseName(path) {
        if (!path) return "";
        return String(path).replace(/\\/g, "/").split("/").pop();
    }

    function _downloadSvg(kind) {
        if (kind === "native") {
            return (
                '<svg class="file-action__icon" viewBox="0 0 24 24" ' +
                'aria-hidden="true" focusable="false">' +
                '<path d="M4 20l4-1L19 8l-3-3L5 16l-1 4z"></path>' +
                '<path d="M14 5l3 3"></path>' +
                '<path d="M17 13v6m0 0l-2-2m2 2l2-2"></path>' +
                "</svg>"
            );
        }
        return (
            '<svg class="file-action__icon" viewBox="0 0 24 24" ' +
            'aria-hidden="true" focusable="false">' +
            '<path d="M12 3v11m0 0l-4-4m4 4l4-4"></path>' +
            '<path d="M5 19h14"></path>' +
            "</svg>"
        );
    }

    function _fileActions(docId, pdfName, nativePath, nativeName) {
        var native = nativePath
            ? '<button type="button" class="file-action file-action--native" ' +
              'data-download-kind="native" data-download-doc-id="' +
              escapeHtml(docId) + '" data-download-name="' +
              escapeHtml(nativeName || "") + '" title="Скачать редактируемую копию" ' +
              'aria-label="Скачать редактируемую копию">' +
              _downloadSvg("native") + "</button>"
            : '<button type="button" class="file-action file-action--native" ' +
              'disabled title="Редактируемая копия не найдена" ' +
              'aria-label="Редактируемая копия не найдена">' +
              _downloadSvg("native") + "</button>";
        var viewer = nativeName && /\.dwg$/i.test(nativeName)
            ? '<button type="button" class="file-action file-action--viewer" ' +
              'data-dwg-viewer-doc-id="' + escapeHtml(docId) + '" ' +
              'data-dwg-viewer-name="' + escapeHtml(nativeName) + '" ' +
              'title="Открыть DWG" aria-label="Открыть DWG">' +
              'DWG</button>'
            : "";
        var pdf =
            '<button type="button" class="file-action" ' +
            'data-download-kind="pdf" data-download-doc-id="' +
            escapeHtml(docId) + '" data-download-name="' +
            escapeHtml(pdfName) + '" title="Скачать PDF" ' +
            'aria-label="Скачать PDF">' + _downloadSvg("pdf") + "</button>";
        return '<span class="file-actions">' + viewer + pdf + native + "</span>";
    }

    function _downloadFile(docId, kind, fileName) {
        var a = document.createElement("a");
        a.href = "/api/documents/" + encodeURIComponent(docId) +
            (kind === "native" ? "/native" : "/download");
        a.download = fileName || "";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    }

    function _cardLink(docId, path, label, native) {
        if (!docId) return escapeHtml(label || "");
        var fileName = _docBaseName(path) || label || docId;
        return (
            _fileActions(
                docId,
                fileName,
                native && native.native_file_path,
                native && native.native_file_name
            ) +
            '<a href="#" class="doc-card__link" data-card-doc-id="' +
            escapeHtml(docId) + '" data-card-file-name="' +
            escapeHtml(fileName) + '">' +
            escapeHtml(label || fileName) +
            "</a>"
        );
    }

    function _cardItems(items, renderItem, emptyText) {
        if (!items || items.length === 0) {
            return '<div class="doc-card__empty">' + escapeHtml(emptyText) + "</div>";
        }
        return '<ul class="doc-card__list">' +
            items.map(function (item) {
                return "<li>" + renderItem(item) + "</li>";
            }).join("") +
            "</ul>";
    }

    var RESOLUTION_MAX_LINES = 8;

    function _resolutionHtml(text, id) {
        if (!text) {
            return '<span class="doc-card__empty">Не найдено</span>';
        }
        var lineCount = String(text).split("\n").length;
        var collapsed = lineCount > RESOLUTION_MAX_LINES;
        var html = '<div id="' + escapeHtml(id) + '" class="doc-card__resolution-text' +
            (collapsed ? " is-collapsed" : "") + '">' +
            escapeHtml(text).replace(/\n/g, "<br>") + "</div>";
        if (collapsed) {
            html += '<button type="button" class="doc-card__resolution-toggle" ' +
                'data-resolution-target="' + escapeHtml(id) + '" ' +
                'aria-expanded="false">Показать полностью</button>';
        }
        return html;
    }

    var SET_TYPE_LABELS = {
        GEN: "Общие данные",
        DTL: "Чертежи",
        DIA: "Схемы",
        CND: "Схемы подключения",
        GAD: "Общие виды",
        LYD: "Планы",
        LOG: "Журналы",
        SPC: "Спецификации",
        CAL: "Расчёты",
        DST: "Ведомости",
        LST: "Перечни",
        BLD: "Здания",
        ERM: "Оборудование"
    };

    function _setTypeLabel(typeCode) {
        return SET_TYPE_LABELS[typeCode] || typeCode || "Прочее";
    }

    function _setRevisionLabel(revision) {
        if (revision === null || revision === undefined || revision === "") {
            return "без ревизии";
        }
        return String(revision);
    }

    function _revisionBadges(revisions, activeDocId) {
        var ordered = revisions.slice().reverse();
        var activeId = activeDocId || (revisions.length
            ? revisions[revisions.length - 1].doc_id
            : "");
        return '<span class="doc-card__set-rev-list">' +
            ordered.map(function (revision) {
                var active = revision.doc_id === activeId ? " is-active" : "";
                return '<a href="#" class="doc-card__set-rev' + active + '" ' +
                    'data-card-doc-id="' + escapeHtml(revision.doc_id) + '" ' +
                    'data-card-file-name="' +
                    escapeHtml(_docBaseName(revision.file_path) || revision.doc_id) + '" ' +
                    'title="Открыть ревизию ' +
                    escapeHtml(String(revision.revision || "")) + '">' +
                    escapeHtml(_setRevisionLabel(revision.revision)) +
                    "</a>";
            }).join("") +
            "</span>";
    }

    function _setItemHtml(item, activeDocId) {
        var code = escapeHtml(item.family_key || "");
        if (item.missing) {
            return '<li class="doc-card__set-item is-missing" ' +
                'data-set-code="' + code + '">' +
                '<span class="doc-card__set-code">' + code + "</span>" +
                '<span class="doc-card__set-badge is-missing">нет в каталоге</span>' +
                "</li>";
        }
        var revisions = item.revisions || [];
        var latest = revisions.length ? revisions[revisions.length - 1] : null;
        // Для открытой старой ревизии её file actions должны скачивать
        // именно её, а не последнюю ревизию позиции комплекта.
        var activeRevision = null;
        for (var i = 0; i < revisions.length; i++) {
            if (revisions[i].doc_id === activeDocId) {
                activeRevision = revisions[i];
                break;
            }
        }
        var actionRevision = activeRevision || latest;
        var link = actionRevision
            ? _cardLink(
                actionRevision.doc_id,
                actionRevision.file_path,
                code,
                actionRevision
            )
            : '<span class="doc-card__set-code">' + code + "</span>";
        return '<li class="doc-card__set-item' +
            (item.current ? " is-current" : "") + '" data-set-code="' + code + '">' +
            '<div class="doc-card__set-row">' + link +
            _revisionBadges(revisions, activeDocId) + "</div>" +
            "</li>";
    }

    function _renderMissingSet() {
        return '<div class="doc-card__set doc-card__set--missing">' +
            '<div class="doc-card__set-summary">' +
            '<span class="doc-card__set-title">комплект не обнаружен</span>' +
            _setActionIcons(true) +
            '<span class="doc-card__set-note">Связи ещё не рассчитаны или документ не входит в комплект.</span>' +
            "</div>" +
            "</div>";
    }

    function _setGroupHtml(typeCode, items, openGroup, activeDocId) {
        var title = typeCode === "Нет в каталоге"
            ? "Нет в каталоге"
            : (typeCode || "Прочее") + " · " + _setTypeLabel(typeCode);
        return '<details class="doc-card__set-group"' +
            (openGroup ? " open" : "") + ">" +
            '<summary><span class="doc-card__set-group-title">' +
            escapeHtml(title) + "</span>" +
            '<span class="doc-card__set-count">' + items.length + "</span>" +
            "</summary>" +
            '<ul class="doc-card__set-list">' +
            items.map(function (item) {
                return _setItemHtml(item, activeDocId);
            }).join("") +
            "</ul></details>";
    }

    function _setActionIcons(disabled) {
        var disabledAttr = disabled ? ' disabled aria-disabled="true"' : "";
        return '<span class="doc-card__set-actions">' +
            '<button type="button" class="doc-card__set-action"' + disabledAttr + ' ' +
            'data-set-archive="1" title="Скачать ZIP комплекта" ' +
            'aria-label="Скачать ZIP комплекта">' +
            '<svg viewBox="0 0 24 24" class="icon" aria-hidden="true">' +
            '<path d="M4 5h16v14H4z"></path>' +
            '<path d="M9 5v5h6V5"></path>' +
            '<path d="M10 14h4"></path></svg></button>' +
            '<button type="button" class="doc-card__set-action"' + disabledAttr + ' ' +
            'data-set-pdf="1" title="Скачать единый PDF комплекта" ' +
            'aria-label="Скачать единый PDF комплекта">' +
            '<svg viewBox="0 0 24 24" class="icon" aria-hidden="true">' +
            '<path d="M6 3h8l4 4v14H6z"></path>' +
            '<path d="M14 3v4h4"></path>' +
            '<path d="M9 12h6M9 16h6"></path></svg></button>' +
            "</span>";
    }

    function _relatedTagsHtml(tags) {
        if (!tags || !tags.length) return "";
        return '<details class="doc-card__set-group doc-card__related-tags">' +
            '<summary><span class="doc-card__set-group-title">' +
            'Связанные теги</span>' +
            '<span class="doc-card__set-count">' + tags.length + "</span>" +
            "</summary>" +
            '<ul class="doc-card__set-list doc-card__related-tags-list">' +
            tags.map(function (tag) {
                return '<li><button type="button" class="doc-card__related-tag" ' +
                    'data-related-tag="' + escapeHtml(tag) + '">' +
                    escapeHtml(tag) + "</button></li>";
            }).join("") +
            "</ul></details>";
    }

    function _renderSet(setData, familyKey) {
        if (!setData || !setData.items || !setData.items.length) return "";
        var groups = {};
        var missing = [];
        setData.items.forEach(function (item) {
            if (item.missing) {
                missing.push(item);
                return;
            }
            var type = item.type_code || "Прочее";
            (groups[type] = groups[type] || []).push(item);
        });
        var typeOrder = ["GEN", "DTL", "DIA", "CND", "GAD", "LYD", "LOG", "SPC", "CAL", "DST", "LST"];
        var typeNames = Object.keys(groups).sort(function (a, b) {
            var ia = typeOrder.indexOf(a);
            var ib = typeOrder.indexOf(b);
            if (ia === -1) ia = 999;
            if (ib === -1) ib = 999;
            if (ia !== ib) return ia - ib;
            return a.localeCompare(b);
        });
        var openTypes = {};
        setData.items.forEach(function (item) {
            if (item.current) openTypes[item.type_code || "Прочее"] = true;
        });
        var html = '<div class="doc-card__set">' +
            '<div class="doc-card__set-summary">' +
            '<span class="doc-card__set-title">Комплект документации ' +
            escapeHtml(setData.set_key) + "</span>" +
            _setActionIcons() + "</div>";
        html += '<div class="doc-card__set-toolbar">' +
            '<input type="search" class="doc-card__set-filter" ' +
            'placeholder="Фильтр по коду или типу…" ' +
            'aria-label="Фильтр документов комплекта">' +
            "</div>";
        var activeDocId = setData.active_doc_id || "";
        html += typeNames.map(function (type) {
            return _setGroupHtml(
                type, groups[type], Boolean(openTypes[type]), activeDocId
            );
        }).join("");
        if (missing.length) {
            html += _setGroupHtml("Нет в каталоге", missing, false, activeDocId);
        }
        // «Связанные теги» — последний элемент дерева комплекта.
        html += _relatedTagsHtml(setData.related_tags || []);
        return html + "</div>";
    }

    var _exportStatusTimer = null;

    function _setExportStatus(text, busy) {
        var el = document.getElementById("statusbar-operation");
        if (!el) return;
        if (_exportStatusTimer) {
            window.clearTimeout(_exportStatusTimer);
            _exportStatusTimer = null;
        }
        if (!text) {
            el.hidden = true;
            el.textContent = "";
            return;
        }
        el.hidden = false;
        el.textContent = text;
        el.classList.toggle("status-bar__item--busy", Boolean(busy));
    }

    function _scheduleExportStatusHide(delay) {
        if (_exportStatusTimer) window.clearTimeout(_exportStatusTimer);
        _exportStatusTimer = window.setTimeout(function () {
            _setExportStatus("", false);
        }, delay);
    }

    function _exportFilename(response, fallback) {
        var disposition = response.headers.get("Content-Disposition") || "";
        var match = disposition.match(/filename="?([^";]+)"?/i);
        return match ? match[1] : fallback;
    }

    function _needsNativeDownload() {
        var ua = navigator.userAgent || "";
        var isFirefox = /Firefox|FxiOS/i.test(ua);
        var isSafari = /Safari/i.test(ua) &&
            !/Chrome|Chromium|CriOS|Edg|OPR/i.test(ua);
        return isFirefox || isSafari;
    }

    function _nativeDownload(url) {
        var link = document.createElement("a");
        link.href = url;
        link.download = "";
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
    }

    async function _downloadSetExport(panel, setKey, kind) {
        if (!panel || panel.dataset.exportBusy === "1") return;
        var label = kind === "pdf" ? "PDF" : "ZIP";
        var url = "/api/documents/sets/" + encodeURIComponent(setKey) +
            (kind === "pdf" ? "/merged" : "/archive");
        var buttons = panel.querySelectorAll(".doc-card__set-action");
        panel.dataset.exportBusy = "1";
        buttons.forEach(function (button) {
            button.disabled = true;
            button.classList.add("is-busy");
        });
        _setExportStatus("Формирование " + label + " комплекта…", true);
        if (_needsNativeDownload()) {
            _nativeDownload(url);
            _setExportStatus("Скачивание " + label + " комплекта…", true);
            _scheduleExportStatusHide(15000);
            window.setTimeout(function () {
                panel.dataset.exportBusy = "";
                buttons.forEach(function (button) {
                    button.disabled = false;
                    button.classList.remove("is-busy");
                });
            }, 5000);
            return;
        }
        try {
            var response = await fetch(url);
            if (!response.ok) {
                var detail = "ошибка " + response.status;
                try {
                    var payload = await response.json();
                    if (payload && payload.detail) detail = payload.detail;
                } catch (_error) {
                    /* тело ответа не JSON */
                }
                throw new Error(String(detail));
            }
            var total = Number(response.headers.get("Content-Length") || 0);
            var chunks = [];
            var received = 0;
            if (response.body && response.body.getReader) {
                var reader = response.body.getReader();
                while (true) {
                    var chunk = await reader.read();
                    if (chunk.done) break;
                    chunks.push(chunk.value);
                    received += chunk.value.length;
                    if (total > 0) {
                        var percent = Math.min(99, Math.round(received / total * 100));
                        _setExportStatus(
                            "Формирование " + label + " комплекта: " + percent + "%",
                            true
                        );
                    }
                }
            } else {
                var blob = await response.blob();
                chunks.push(blob);
                received = blob.size;
            }
            var result = new Blob(chunks, {
                type: kind === "pdf" ? "application/pdf" : "application/zip"
            });
            var filename = _exportFilename(
                response, setKey + (kind === "pdf" ? ".pdf" : ".zip")
            );
            var objectUrl = URL.createObjectURL(result);
            var link = document.createElement("a");
            link.href = objectUrl;
            link.download = filename;
            document.body.appendChild(link);
            link.click();
            document.body.removeChild(link);
            window.setTimeout(function () { URL.revokeObjectURL(objectUrl); }, 60000);
            _setExportStatus(label + " комплекта готов: " + filename, false);
            _scheduleExportStatusHide(5000);
        } catch (error) {
            _setExportStatus(
                "Ошибка экспорта " + label + ": " + (error.message || "неизвестно"),
                false
            );
            _scheduleExportStatusHide(8000);
        } finally {
            panel.dataset.exportBusy = "";
            buttons.forEach(function (button) {
                button.disabled = false;
                button.classList.remove("is-busy");
            });
        }
    }

    function _bindCardInteractions(root) {
        if (!root) return;
        root.querySelectorAll("[data-card-doc-id]").forEach(function (link) {
            if (link.dataset.cardBound === "true") return;
            link.dataset.cardBound = "true";
            link.addEventListener("click", function (event) {
                event.preventDefault();
                var setPanel = link.closest(".doc-set-panel");
                if (setPanel) {
                    _setScrollMemory = {
                        setKey: setPanel.dataset.setKey || "",
                        top: setPanel.scrollTop
                    };
                }
                var target = link.getAttribute("data-card-doc-id");
                var targetName = link.getAttribute("data-card-file-name") || target;
                if (target && window.DDSApp && window.DDSApp.openDocumentTab) {
                    window.DDSApp.openDocumentTab(target, targetName, 0, {});
                }
            });
        });
        root.querySelectorAll("[data-dwg-viewer-doc-id]").forEach(function (button) {
            if (button.dataset.cardBound === "true") return;
            button.dataset.cardBound = "true";
            button.addEventListener("click", function (event) {
                event.preventDefault();
                event.stopPropagation();
                if (window.DwgViewer) {
                    window.DwgViewer.open(
                        button.getAttribute("data-dwg-viewer-doc-id"),
                        button.getAttribute("data-dwg-viewer-name") || "DWG"
                    );
                }
            });
        });
        root.querySelectorAll("[data-download-kind]").forEach(function (button) {
            if (button.dataset.cardBound === "true") return;
            button.dataset.cardBound = "true";
            button.addEventListener("click", function (event) {
                event.preventDefault();
                event.stopPropagation();
                if (button.disabled) return;
                _downloadFile(
                    button.getAttribute("data-download-doc-id"),
                    button.getAttribute("data-download-kind"),
                    button.getAttribute("data-download-name") || ""
                );
            });
        });
        root.querySelectorAll("[data-set-archive], [data-set-pdf]").forEach(function (button) {
            if (button.dataset.cardBound === "true") return;
            button.dataset.cardBound = "true";
            button.addEventListener("click", function (event) {
                event.preventDefault();
                event.stopPropagation();
                var panel = button.closest(".doc-set-panel");
                var setKey = panel && panel.dataset.setKey;
                if (!setKey) return;
                _downloadSetExport(
                    panel,
                    setKey,
                    button.hasAttribute("data-set-pdf") ? "pdf" : "archive"
                );
            });
        });
        var setFilter = root.querySelector(".doc-card__set-filter");
        if (setFilter && setFilter.dataset.cardBound !== "true") {
            setFilter.dataset.cardBound = "true";
            setFilter.addEventListener("input", function () {
                var query = String(setFilter.value || "").trim().toLowerCase();
                root.querySelectorAll(".doc-card__set-item").forEach(function (item) {
                    var code = String(item.getAttribute("data-set-code") || "").toLowerCase();
                    item.hidden = query !== "" && code.indexOf(query) === -1;
                });
                root.querySelectorAll(".doc-card__set-group").forEach(function (group) {
                    var visible = Array.prototype.some.call(
                        group.querySelectorAll(".doc-card__set-item"),
                        function (item) { return !item.hidden; }
                    );
                    group.hidden = !visible;
                });
            });
        }
        root.querySelectorAll(".doc-card__resolution-toggle").forEach(function (button) {
            if (button.dataset.cardBound === "true") return;
            button.dataset.cardBound = "true";
            button.addEventListener("click", function () {
                var target = document.getElementById(
                    button.getAttribute("data-resolution-target")
                );
                if (!target) return;
                var expanded = target.classList.toggle("is-collapsed");
                button.setAttribute("aria-expanded", expanded ? "false" : "true");
                button.textContent = expanded
                    ? "Показать полностью"
                    : "Свернуть";
            });
        });
    }

    /**
     * Скрывает старые ревизии, пока имя документа не помещается
     * в строку. Активная и последняя ревизии сохраняются.
     *
     * @param {HTMLElement} root — контейнер комплекта.
     */
    function _fitSetRevisionBadges(root) {
        if (!root) return;
        root.querySelectorAll(".doc-card__set-row").forEach(function (row) {
            var link = row.querySelector(":scope > .doc-card__link");
            var revList = row.querySelector(":scope > .doc-card__set-rev-list");
            if (!link || !revList || !link.clientWidth) return;
            var badges = Array.prototype.slice.call(
                revList.querySelectorAll(".doc-card__set-rev")
            );
            if (!badges.length) return;
            badges.forEach(function (badge) {
                badge.style.display = "";
            });
            link.classList.add("is-measuring-name");
            var active = revList.querySelector(".doc-card__set-rev.is-active");
            for (var i = badges.length - 1; i >= 0; i--) {
                if (link.scrollWidth <= link.clientWidth) break;
                if (badges[i] === active) continue;
                badges[i].style.display = "none";
            }
            link.classList.remove("is-measuring-name");
        });
    }

    function _renderSetPanel(docId, setData, familyKey) {
        var panel = document.getElementById("doc-set-" + docId);
        var body = document.getElementById("doc-body-" + docId);
        if (!panel) return;
        if (!setData || !setData.items || !setData.items.length) {
            panel.hidden = false;
            if (body) body.classList.remove("no-set");
            panel.dataset.setKey = "";
            panel.innerHTML = _renderMissingSet();
            _bindCardInteractions(panel);
            return;
        }
        panel.hidden = false;
        if (body) body.classList.remove("no-set");
        panel.dataset.setKey = setData.set_key || "";
        panel.innerHTML = _renderSet(setData, familyKey || "");
        _bindCardInteractions(panel);
        panel.querySelectorAll(".doc-card__related-tag").forEach(function (button) {
            if (button.dataset.cardBound === "true") return;
            button.dataset.cardBound = "true";
            button.addEventListener("click", function (event) {
                event.preventDefault();
                event.stopPropagation();
                if (window.TagCardModule && typeof window.TagCardModule.showModal === "function") {
                    window.TagCardModule.showModal(button.dataset.relatedTag);
                }
            });
        });
        _fitSetRevisionBadges(panel);
        panel.querySelectorAll("details").forEach(function (details) {
            if (details.dataset.fitBound === "true") return;
            details.dataset.fitBound = "true";
            details.addEventListener("toggle", function () {
                _fitSetRevisionBadges(panel);
            });
        });
        if (_setScrollMemory && _setScrollMemory.setKey === panel.dataset.setKey) {
            panel.scrollTop = _setScrollMemory.top;
        }
    }

    function _documentCode(data, fallbackName) {
        var family = data.family || {};
        if (family.family_key) return family.family_key;
        var name = fallbackName || "";
        name = String(name).replace(/\.pdf$/i, "");
        return name.replace(/-[A-Za-z0-9]{1,2}$/, "");
    }

    function _renderDocumentTitle(docId, data) {
        var title = document.getElementById("doc-title-" + docId);
        if (!title) return;
        var family = data.family || {};
        var docData = data.document || {};
        var code = _documentCode(data, _docBaseName(docData.file_path || ""));
        var codeEl = title.querySelector(".doc-title__code");
        var revsEl = title.querySelector(".doc-title__revs");
        if (codeEl) codeEl.textContent = code || "—";
        if (!revsEl) return;
        var revisions = data.role === "official"
            ? (family.official_revisions || [])
            : [];
        if (!revisions.length) {
            revsEl.innerHTML = "";
            return;
        }
        revsEl.innerHTML = _revisionBadges(revisions, docData.doc_id || "");
        _bindCardInteractions(revsEl);
    }

    function _renderHeaderActions(docId, data) {
        var target = document.getElementById("doc-header-downloads-" + docId);
        if (!target) return;
        var doc = data.document || {};
        if (!doc.doc_id) {
            target.innerHTML = "";
            return;
        }
        var pdfName = _docBaseName(doc.file_path) || doc.doc_id;
        target.innerHTML = _fileActions(
            doc.doc_id,
            pdfName,
            doc.native_file_path,
            doc.native_file_name
        );
        _bindCardInteractions(target);
    }

    function renderDocumentCard(docId, data) {
        var el = document.getElementById("doc-card-" + docId);
        if (!el) return;
        var role = data.role || "official";
        var family = data.family || {};
        var related = data.related || {};
        var html = "";

        if (data.diagnostics && data.diagnostics.status === "not_built") {
            html += '<div class="doc-card__empty">Связи ещё не рассчитаны. ' +
                "Данные индексируются или требуется пересборка связей.</div>";
            el.innerHTML = html;
            _bindCardInteractions(el);
            _renderDocumentTitle(docId, data);
            _renderHeaderActions(docId, data);
            _renderSetPanel(docId, data.document_set, family.family_key || "");
            return;
        }
        if (data.diagnostics && data.diagnostics.indexing) {
            html += '<div class="doc-card__warning">Индексация ещё идёт: ' +
                "список AS/FD/TQR может быть неполным.</div>";
        }

        if (role === "tqr") {
            var resolutions = data.resolutions || {};
            var customer = resolutions.customer_resolution || "";
            var asResolution = resolutions.as_resolution || "";
            var resolutionSource = resolutions.source === "registry"
                ? "реестр TQR"
                : (resolutions.source === "page_text" ? "текст TQR" : "не найдено");
            html += '<div class="doc-card__section doc-card__resolution">' +
                '<h4>Решение Заказчика</h4>' +
                "<div>" +
                _resolutionHtml(customer, docId + "-customer") +
                "</div></div>" +
                '<div class="doc-card__section doc-card__resolution">' +
                '<h4>Решение АН</h4>' +
                "<div>" +
                _resolutionHtml(asResolution, docId + "-as") +
                "</div>" +
                '<div class="doc-card__meta">Источник: ' +
                escapeHtml(resolutionSource) + "</div></div>";
        }

        if (role === "as" || role === "fd") {
            html += '<div class="doc-card__section"><h4>Базовый документ</h4>';
            if (related.base && related.base.doc_id) {
                html += _cardLink(
                    related.base.doc_id,
                    related.base.file_path,
                    related.base.family_key,
                    related.base
                );
            } else {
                html += '<div class="doc-card__empty">Базовая ревизия не найдена в DDS.</div>';
            }
            html += "</div>";
        }

        if (role === "tqr") {
            html += '<div class="doc-card__section"><h4>Влияет на документы</h4>';
            html += _cardItems(
                related.affected_documents,
                function (item) {
                    return _cardLink(
                        item.doc_id, item.file_path,
                        item.family_key || item.file_path, item
                    );
                },
                "Разрешённых документов нет."
            );
            html += "</div>";
            if (related.unresolved && related.unresolved.length) {
                html += '<div class="doc-card__section"><h4>Не удалось сопоставить</h4>' +
                    _cardItems(related.unresolved, function (item) {
                        return '<span class="doc-card__unresolved">' +
                            escapeHtml(item.raw_code || item.family_key || "") + "</span>";
                    }, "") + "</div>";
            }
        } else {
            html += '<div class="doc-card__relations-grid">';
            html += '<section class="doc-card__relation-column">' +
                '<h4>Авторский надзор (AS) <span class="doc-card__relation-count">' +
                (family.as || []).length + '</span></h4>' +
                _cardItems(family.as || [], function (item) {
                    return _cardLink(
                        item.doc_id,
                        item.file_path,
                        _docBaseName(item.file_path) || item.doc_id,
                        item
                    );
                }, "AS-листов нет.") + "</section>";
            html += '<section class="doc-card__relation-column">' +
                '<h4>Полевое проектирование (FD) <span class="doc-card__relation-count">' +
                (family.fd || []).length + '</span></h4>' +
                _cardItems(family.fd || [], function (item) {
                    return _cardLink(
                        item.doc_id,
                        item.file_path,
                        _docBaseName(item.file_path) || item.doc_id,
                        item
                    );
                }, "FD-листов нет.") + "</section>";
            html += '<section class="doc-card__relation-column">' +
                '<h4>TQR по документу <span class="doc-card__relation-count">' +
                (family.tqr || []).length + '</span></h4>' +
                _cardItems(family.tqr || [], function (item) {
                    var src = item.source === "registry" ? "реестр" : "текст";
                    return _cardLink(
                        item.doc_id, item.file_path,
                        item.tqr_code || item.raw_code || item.file_path, item
                    ) +
                        ' <span class="doc-card__meta">' + escapeHtml(src) + "</span>";
                }, "Связанных TQR нет.") + "</section>";
            html += "</div>";
        }

        el.innerHTML = html;
        _bindCardInteractions(el);
        _renderDocumentTitle(docId, data);
        _renderHeaderActions(docId, data);
        _renderSetPanel(docId, data.document_set, family.family_key || "");
    }

    if (typeof window !== "undefined") {
        window.addEventListener("resize", function () {
            document.querySelectorAll(".doc-set-panel").forEach(function (panel) {
                _fitSetRevisionBadges(panel);
            });
        });
    }

    function loadDocumentCard(docId) {
        // Отдельный запрос карточки не должен прерываться сменой
        // страницы/режима предпросмотра (у него свой AbortController).
        fetch("/api/documents/" + encodeURIComponent(docId) + "/card")
            .then(function (response) {
                if (!response.ok) {
                    throw new Error("Ошибка загрузки карточки: " + response.status);
                }
                return response.json();
            })
            .then(function (data) {
                renderDocumentCard(docId, data);
            })
            .catch(function (error) {
                if (error.name === "AbortError") return;
                var el = document.getElementById("doc-card-" + docId);
                if (el) {
                    el.innerHTML = '<div class="doc-card__error">' +
                        escapeHtml(error.message || "Не удалось загрузить карточку.") +
                        "</div>";
                }
                var body = document.getElementById("doc-body-" + docId);
                var panel = document.getElementById("doc-set-" + docId);
                if (panel) panel.hidden = true;
                if (body) body.classList.add("no-set");
            });
    }


    window.DocumentCard = {
        render: renderDocumentCard,
        load: loadDocumentCard,
        downloadFile: _downloadFile,
        fileActions: _fileActions,
        baseName: _docBaseName
    };
})();
