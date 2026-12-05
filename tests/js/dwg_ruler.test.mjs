import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(
  new URL("../../dds_web/static/js/dwg_ruler.js", import.meta.url), "utf8"
);

function boot() {
  const window = {};
  vm.runInNewContext(SOURCE, { window, console, Math }, { filename: "dwg_ruler.js" });
  return window.DDSDwgRuler;
}

function state(overrides = {}) {
  return {
    ruler: { start: [0, 0], end: [10, 0], preview: null },
    paperMode: false,
    calibrationFactor: 1,
    viewportScales: {},
    scene: { drawing_units: "мм", paper_unit_mm: 1 },
    ...overrides,
  };
}

test("measurement applies calibration and angle", () => {
  const ruler = boot();
  const result = ruler.measurement(state({ calibrationFactor: 2 }));
  assert.equal(result.distance, 20);
  assert.equal(result.angle, 0);
  assert.match(ruler.text(state({ calibrationFactor: 2 })), /20\.00 мм/);
  assert.match(ruler.text(state({ calibrationFactor: 2 })), /×2\.00/);
});

test("paper max viewport scale is used", () => {
  const ruler = boot();
  const result = ruler.measurement(state({
    paperMode: true,
    viewportScales: {
      a: { bbox: [0, 0, 100, 100], scale: 50 },
      b: { bbox: [0, 0, 20, 20], scale: 10 },
    },
  }));
  assert.equal(result.scale, 10);
  assert.equal(result.distance, 100);
});

test("draw skips incomplete ruler and draws complete one", () => {
  const ruler = boot();
  const calls = { strokes: 0, arcs: 0 };
  const ctx = {
    save() {}, restore() {}, beginPath() {}, moveTo() {}, lineTo() {},
    arc() { calls.arcs += 1; }, fill() {}, fillRect() {}, strokeRect() {},
    stroke() { calls.strokes += 1; }, measureText() { return { width: 20 }; },
    setLineDash() {}, fillText() {},
  };
  ruler.draw(ctx, state({ ruler: { start: null, end: null, preview: null } }), (p) => p);
  assert.equal(calls.strokes, 0);
  ruler.draw(ctx, state(), (p) => p);
  assert.ok(calls.strokes > 0);
  assert.equal(calls.arcs, 2);
});
