import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const css = readFileSync(new URL("../../dds_web/static/css/design.css", import.meta.url), "utf8");
test("R-UI-06 covers document card surfaces", () => {
  for (const selector of [
    "doc-body", "doc-header", "doc-card", "doc-nav-controls",
    "doc-view-row", "doc-set-panel", "page-text",
  ]) {
    assert.match(css, new RegExp(`\\.${selector}\\s*\\{[^}]*var\\(--space-3\\)`));
  }
});
