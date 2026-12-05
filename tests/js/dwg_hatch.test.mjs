import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(
  new URL("../../dds_web/static/js/dwg_hatch.js", import.meta.url), "utf8"
);

function boot() {
  const window = {};
  vm.runInNewContext(SOURCE, { window, console, Math }, { filename: "dwg_hatch.js" });
  return window.DDSDwgHatch;
}

function fakeContext() {
  const calls = { strokes: 0, arcs: 0, dashes: [] };
  return {
    calls,
    strokeStyle: "", lineWidth: 0,
    save() {}, restore() {},
    beginPath() {}, moveTo() {}, lineTo() {}, arc() { calls.arcs += 1; },
    fill() {}, stroke() { calls.strokes += 1; },
    setLineDash(value) { calls.dashes.push(value); },
  };
}

const loops = [[[0, 0], [10, 0], [10, 10], [0, 10]]];
const screen = (point) => point;

test("hatch pattern draws clipped line intervals", () => {
  const hatch = boot();
  const ctx = fakeContext();
  const pattern = {
    name: "ANSI31",
    lines: [{ angle: 0, base: [0, 0], offset: [0, 2], dashes: [1, 0.5] }],
  };
  hatch.draw(ctx, loops, pattern, "#ffffff", [0, 0, 0, 10, 10, 0], 1, screen);
  assert.ok(ctx.calls.strokes > 0);
  assert.ok(ctx.calls.dashes.some((value) => value.length > 0));
});

test("vendor FP_ stipple draws dots", () => {
  const hatch = boot();
  const ctx = fakeContext();
  const pattern = {
    name: "FP_DOTS",
    lines: [{ angle: 0, base: [0, 0], offset: [0, 1], dashes: [] }],
  };
  hatch.draw(ctx, loops, pattern, "#ffffff", [0, 0, 0, 10, 10, 0], 1, screen);
  assert.ok(ctx.calls.arcs > 0);
  assert.equal(ctx.calls.strokes, 0);
});

test("empty pattern or bbox is ignored", () => {
  const hatch = boot();
  const ctx = fakeContext();
  hatch.draw(ctx, loops, { lines: [] }, "#fff", [0, 0, 0, 1, 1, 0], 1, screen);
  hatch.draw(ctx, [], { lines: [{ angle: 0 }] }, "#fff", [0, 0], 1, screen);
  assert.equal(ctx.calls.strokes, 0);
});
