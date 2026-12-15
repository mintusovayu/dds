/**
 * Viewer state shared by PDF, DWG and embedded Office viewers.
 *
 * State is kept in memory for the life of the document tab. Mode switches
 * restore the exact view; page/layout/content changes are resolved by the
 * mode adapters before they save the next state.
 */
(function () {
    "use strict";

    var states = Object.create(null);

    function selectedKey(docId) {
        var selected = window.DdsEditableFormat &&
            window.DdsEditableFormat.getSelected
            ? window.DdsEditableFormat.getSelected(docId)
            : null;
        if (!selected) return "";
        if (selected.kind === "file") {
            return "file:" + String(selected.file && selected.file.id);
        }
        return "entry:" + String(selected.archive && selected.archive.id) +
            ":" + String(selected.entry && selected.entry.path);
    }

    function contentKey(docId, mode) {
        // Office content is selected independently; PDF/DWG keep their
        // document-scoped view even when another editable source is chosen.
        return mode === "office" ? selectedKey(docId) : "";
    }

    function keyFor(docId, mode, content) {
        var resolved = content === undefined ? contentKey(docId, mode) : content;
        return String(docId) + "|" + String(mode) + "|" + String(resolved || "");
    }

    function get(docId, mode, content) {
        var state = states[keyFor(docId, mode, content)];
        return state ? Object.assign({}, state) : null;
    }

    function save(docId, mode, content, state) {
        if (!docId || !mode || !state) return;
        states[keyFor(docId, mode, content)] = Object.assign({}, state);
    }

    function clearDocument(docId) {
        Object.keys(states).forEach(function (key) {
            if (key.indexOf(String(docId) + "|") === 0) delete states[key];
        });
    }

    window.DdsViewerState = {
        get: get,
        save: save,
        clearDocument: clearDocument,
        contentKey: contentKey,
    };
}());
