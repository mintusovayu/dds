import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const root = new URL("../../", import.meta.url);
const read = (path) => readFileSync(new URL(path, root), "utf8");

test("compatibility is prepared when the card is prefetched", () => {
  const card = read("dds_web/static/js/document_card.js");
  const workspace = read("dds_web/static/js/document_workspace.js");
  assert.match(card, /ensureCompatibility\(docId/);
  assert.match(workspace, /function ensureCompatibility/);
  assert.match(workspace, /DdsDwgClient\.overlayCheck/);
});

test("DWG is not mounted before compatibility is ready", () => {
  const workspace = read("dds_web/static/js/document_workspace.js");
  assert.match(workspace, /!state \|\| !state\.ready \|\| state\.page !== page/);
  assert.match(workspace, /page-render-skeleton/);
});

test("four-point overlay page rect is supported", () => {
  const preview = read("dds_web/static/js/dwg_preview.js");
  assert.match(
    preview,
    /bounds\.length === 4[\s\S]{0,120}\[bounds\[2\], bounds\[3\]\]/
  );
  assert.match(preview, /overlayPage/);
  assert.doesNotMatch(preview, /data-tool="crop"/);
});

test("workspace destroy clears per-document compatibility and keyed rail state", () => {
  const workspace = read("dds_web/static/js/document_workspace.js");
  assert.match(workspace, /delete compatibility\[docId\]/);
  assert.match(workspace, /key\.indexOf\(docId \+ ":"\)/);
});

test("DWG overlay cache is source-aware and cleared", () => {
  const client = read("dds_web/static/js/dwg_client.js");
  assert.match(client, /docId \+ ":" \+ sourceKey\(docId\) \+ ":" \+ layout/);
  assert.match(client, /overlayCache\.clear\(\)/);
});
