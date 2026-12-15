import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const root = new URL("../../", import.meta.url);
const read = (path) => readFileSync(new URL(path, root), "utf8");

test("R-UI-01 filters stretch inside search", () => {
  const css = read("dds_web/static/css/design.css");
  assert.match(css, /\.search-workspace\s*\{[^}]*align-items:\s*stretch/);
  assert.match(css, /#panel-search \.search-filters\s*\{[^}]*align-self:\s*stretch/);
});

test("R-UI-02 set click opens target set rail", () => {
  const card = read("dds_web/static/js/document_card.js");
  const rail = read("dds_web/static/js/document_rail.js");
  assert.match(card, /DdsDocumentRail\.openSet\(target\)/);
  assert.match(card, /doc-card__set-item\.is-current/);
  assert.match(rail, /openSet:\s*openSet/);
});

test("R-UI-03 no fullscreen/new-tab or inline PDF fallback", () => {
  const dwg = read("dds_web/static/js/dwg_preview.js");
  assert.doesNotMatch(dwg, /_showPdfImage|_pdfFallbackImage/);
  assert.doesNotMatch(dwg, /target\s*=\s*"_blank"/);
  assert.match(dwg, /DdsWorkspace\.showPdf/);
  assert.match(dwg, /DWG-/);
});

test("R-UI-04 pagination stays sticky and auto reflows", () => {
  const css = read("dds_web/static/css/design.css");
  const js = read("dds_web/static/js/search.js");
  assert.match(css, /#search-pagination\s*\{[^}]*position:\s*sticky/);
  assert.match(js, /autoReflowPending/);
  assert.match(js, /measuredSize/);
});

test("R-UI-05 render label is PDF", () => {
  const mode = read("dds_web/static/js/document_view_mode.js");
  assert.match(mode, /data-view-mode="render"[^>]*>PDF</);
  assert.doesNotMatch(mode, /data-view-mode="render"[^>]*>Рендер</);
});

test("R-UI-06 search uses one 10px gutter", () => {
  const css = read("dds_web/static/css/design.css");
  assert.match(css, /body\.search-panel-active \{ --space-3: 10px; \}/);
  assert.match(css, /body\.search-panel-active \.editor-content\s*\{[^}]*padding:\s*var\(--space-3\)/);
  assert.match(css, /\.search-workspace\s*\{[^}]*gap:\s*var\(--space-3\)/);
});

test("R-UI-06 name section and fullscreen settings", () => {
  const css = read("dds_web/static/css/design.css");
  assert.match(css, /#panel-search \.filter-name-section\s*\{[^}]*margin-top:\s*0/);
  assert.match(css, /body\.doc-fullscreen-active \.settings-fab\s*\{[^}]*z-index:\s*2100/);
});

test("R-UI-15 PDF initial fit width uses the viewport and centers", () => {
  const doc = read("dds_web/static/js/document.js");
  const css = read("dds_web/static/css/base.css");
  assert.match(doc, /_computeFitWidthZoom/);
  assert.match(doc, /_computeFitPageZoom/);
  assert.match(doc, /_centerScroll/);
  assert.match(css, /\.page-render-container\s*\{[^}]*display:\s*flex/);
  assert.match(css, /\.page-render-container\s*\{[^}]*overflow:\s*hidden/);
  assert.match(css, /\.page-render-wrapper\s*\{[^}]*margin:\s*auto/);
  assert.match(doc, /addEventListener\("wheel"[\s\S]{0,160}e\.preventDefault\(\)/);
  assert.doesNotMatch(doc, /if \(!e\.ctrlKey\) return/);
  assert.match(doc, /_installResizeObserver/);
  assert.match(doc, /_resizeObserver\.disconnect\(\)/);
  assert.match(doc, /Panning must always move this viewport/);
});
