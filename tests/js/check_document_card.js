"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");

function makeElement() {
    return {
        hidden: false,
        innerHTML: "",
        dataset: {},
        classList: { add() {}, remove() {} },
        querySelectorAll() { return []; },
        querySelector() { return null; },
        addEventListener() {},
        scrollWidth: 0,
        clientWidth: 0
    };
}

const elements = {};
global.document = {
    getElementById(id) {
        if (!elements[id]) elements[id] = makeElement();
        return elements[id];
    },
    querySelectorAll() { return []; },
    createElement() { return makeElement(); },
    body: { appendChild() {}, removeChild() {} }
};
global.window = {
    DocumentUtils: {
        escapeHtml(value) {
            return String(value === null || value === undefined ? "" : value)
                .replace(/&/g, "&amp;").replace(/</g, "&lt;")
                .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
        }
    },
    addEventListener() {}
};

const railSource = fs.readFileSync(
    path.join(__dirname, "..", "..", "dds_web", "static", "js", "document_rail.js"),
    "utf8"
);
vm.runInThisContext(railSource, {filename: "document_rail.js"});

const source = fs.readFileSync(
    path.join(__dirname, "..", "..", "dds_web", "static", "js", "document_card.js"),
    "utf8"
);
vm.runInThisContext(source, {filename: "document_card.js"});
const Card = global.window.DocumentCard;
assert.ok(Card, "DocumentCard is not exported");

const document = {
    doc_id: "doc",
    file_path: "RD/1800-0000-000-DTL-001-0.pdf",
    file_hash: "h",
    file_size: 1,
    page_count: 1
};
const family = {
    family_key: "1800-0000-000-DTL-001",
    official_revisions: [
        {doc_id: "old", revision: "0", file_path: "RD/1800-0000-000-DTL-001-0.pdf"},
        {doc_id: "new", revision: "1", file_path: "RD/1800-0000-000-DTL-001-1.pdf"}
    ],
    as: [],
    fd: [],
    tqr: []
};
const setData = {
    set_key: "1800-0000-000",
    active_doc_id: "old",
    items: [{
        family_key: "1800-0000-000-DTL-001",
        type_code: "DTL",
        current: true,
        missing: false,
        revisions: family.official_revisions
    }],
    related_tags: ["1550-XV-0008", "1550-TNK-0001"]
};

Card.render("doc", {
    document: document,
    role: "official",
    family: family,
    related: {},
    document_set: setData,
    diagnostics: {status: "built", indexing: false}
});
const setHtml = elements["doc-set-doc"].innerHTML;
assert.match(setHtml, /data-download-doc-id="old"/);
assert.doesNotMatch(setHtml, /data-download-doc-id="new"/);
assert.match(setHtml, /data-card-doc-id="new"/);
assert.match(setHtml, /Связанные теги/);
assert.match(setHtml, /data-related-tag="1550-XV-0008"/);
assert.match(setHtml, /data-rail-section="set"/);
assert.match(setHtml, /data-rail-section="layers"/);

Card.render("doc2", {
    document: Object.assign({}, document, {doc_id: "doc2"}),
    role: "official",
    family: {family_key: null, official_revisions: [], as: [], fd: [], tqr: []},
    related: {},
    diagnostics: {status: "built", indexing: false}
});
const missing = elements["doc-set-doc2"];
assert.equal(missing.hidden, false);
assert.match(missing.innerHTML, /комплект не обнаружен/);
console.log("document_card: ok");
