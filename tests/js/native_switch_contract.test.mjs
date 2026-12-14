import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const workspace = readFileSync(
  new URL("../../dds_web/static/js/document_workspace.js", import.meta.url),
  "utf8"
);
const editable = readFileSync(
  new URL("../../dds_web/static/js/editable_format.js", import.meta.url),
  "utf8"
);

test("editable selection refreshes an already-open Native view", () => {
  assert.match(
    workspace,
    /if \(getMode\(docId\) === "native"\) \{\s*showNative\(docId\);\s*\}/s
  );
});

test("editable selection has one refresh path (event, not duplicate direct call)", () => {
  assert.doesNotMatch(editable, /refreshForSelection\s*\(/);
});

test("PDF office preview navigates pages but has no download toolbar", () => {
  const native = readFileSync(
    new URL("../../dds_web/static/js/native_preview.js", import.meta.url),
    "utf8"
  );
  assert.match(native, /native-office-pdf__toolbar/);
  assert.match(native, /data-office-page/);
  assert.match(native, /data-office-zoom/);
  assert.doesNotMatch(native, /Скачать PDF/);
  assert.doesNotMatch(native, /Скачать оригинал/);
});

test("editable format never renders a NO fallback badge", () => {
  assert.doesNotMatch(editable, /"NO"/);
  assert.match(editable, /docx\|doc\|xlsx/);
});
