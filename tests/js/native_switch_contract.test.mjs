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
