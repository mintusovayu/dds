"use strict";

const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const assert = require("node:assert/strict");

global.window = {};
const source = fs.readFileSync(
    path.join(__dirname, "..", "..", "dds_web", "static", "js", "document_utils.js"),
    "utf8"
);
vm.runInThisContext(source, { filename: "document_utils.js" });

const utils = global.window.DocumentUtils;
assert.ok(utils, "DocumentUtils is not exported");
assert.equal(utils.formatFileSize(2048), "2.0 КБ");
assert.equal(utils.formatFileSize(2 * 1024 * 1024), "2.0 МБ");
assert.equal(utils.formatFileSize(100), "100 Б");
assert.equal(utils.formatDateOnly("2025-07-15T15:53:10+00:00"), "15.07.2025");
assert.equal(utils.formatDateOnly(""), "—");
assert.equal(utils.getBaseName("a/b/file.pdf"), "file.pdf");
assert.equal(utils.getBaseName("a\\b\\file.pdf", false), "file");
assert.equal(utils.getBaseName(""), "");
assert.equal(
    utils.escapeHtml('x" onmouseover=alert(1) & <script>'),
    "x&quot; onmouseover=alert(1) &amp; &lt;script&gt;"
);
console.log("document_utils: ok");
