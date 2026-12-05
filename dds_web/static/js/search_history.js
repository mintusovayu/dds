/**
 * Local, per-user search query history.
 *
 * Stage 1 of search autocomplete stores only successful, non-empty
 * queries in localStorage. It never sends history to the server.
 */
(function () {
    "use strict";

    var KEY = "dds_query_history";
    var LIMIT = 20;

    function _suffix() {
        var initData = document.getElementById("main-init-data");
        var username = initData ? (initData.dataset.username || "") : "";
        return username ? ":" + encodeURIComponent(username) : "";
    }

    function _storageKey() {
        return KEY + _suffix();
    }

    function _normalizeFilters(filters) {
        filters = filters || {};
        return {
            object_code: filters.object_code || null,
            discipline_code: filters.discipline_code || null,
            document_type_code: filters.document_type_code || null,
            file_name: filters.file_name || null,
            only_fd: Boolean(filters.only_fd),
            only_as: Boolean(filters.only_as),
            only_tqr: Boolean(filters.only_tqr)
        };
    }

    function _describeFilters(filters) {
        filters = filters || {};
        var parts = [];
        if (filters.object_code) parts.push(filters.object_code);
        if (filters.discipline_code) parts.push(filters.discipline_code);
        if (filters.document_type_code) parts.push(filters.document_type_code);
        if (filters.file_name) parts.push("файл " + filters.file_name);
        if (filters.only_fd) parts.push("FD");
        if (filters.only_as) parts.push("AS");
        if (filters.only_tqr) parts.push("TQR");
        return parts.join(" · ");
    }

    function _read() {
        try {
            var raw = window.localStorage.getItem(_storageKey());
            var value = raw ? JSON.parse(raw) : [];
            if (!Array.isArray(value)) return [];
            return value.filter(function (item) {
                return item && typeof item.query === "string" && item.query.trim();
            });
        } catch (e) {
            return [];
        }
    }

    function _write(items) {
        try {
            window.localStorage.setItem(
                _storageKey(), JSON.stringify(items.slice(0, LIMIT))
            );
        } catch (e) { /* storage may be disabled */ }
    }

    function _emit() {
        document.dispatchEvent(new CustomEvent("dds:query-history-changed"));
    }

    function record(entry) {
        entry = entry || {};
        var query = String(entry.query || "").trim();
        if (!query) return false;
        var filters = _normalizeFilters(entry.filters);
        var lower = query.toLocaleLowerCase("ru");
        var items = _read().filter(function (item) {
            return item.query.toLocaleLowerCase("ru") !== lower;
        });
        items.unshift({
            query: query,
            filters: filters,
            latest_only: Boolean(entry.latest_only),
            total: Number(entry.total) || 0,
            ts: Date.now()
        });
        _write(items);
        _emit();
        return true;
    }

    function getAll() {
        return _read();
    }

    function clear() {
        try {
            window.localStorage.removeItem(_storageKey());
        } catch (e) { /* ignore */ }
        _emit();
    }

    window.DDSQueryHistory = {
        record: record,
        getAll: getAll,
        clear: clear,
        describeFilters: _describeFilters
    };
})();
