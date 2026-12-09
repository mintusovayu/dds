import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(
  new URL("../../dds_web/static/js/dwg_zoom_math.js", import.meta.url), "utf8"
);

function boot() {
  const context = { window: {} };
  vm.runInNewContext(SOURCE, context, { filename: "dwg_zoom_math.js" });
  return context.window.DDSDwgZoomMath;
}

test("zoom keeps the world point under the cursor", () => {
  const math = boot();
  const view = { scale: 2, ox: 100, oy: 200 };
  const before = math.worldPoint(view, 300, 250);
  const next = math.anchor(view, 1.5, 300, 250);
  const after = math.worldPoint(next, 300, 250);
  assert.ok(Math.abs(before.x - after.x) < 1e-9);
  assert.ok(Math.abs(before.y - after.y) < 1e-9);
  assert.equal(next.scale, 3);
});

test("repeated zoom does not drift", () => {
  const math = boot();
  let view = { scale: 1, ox: 0, oy: 0 };
  const point = math.worldPoint(view, 640, 360);
  for (let i = 0; i < 20; i += 1) {
    const next = math.anchor(view, 1.1, 640, 360);
    view = next;
  }
  const after = math.worldPoint(view, 640, 360);
  assert.ok(Math.abs(point.x - after.x) < 1e-6);
  assert.ok(Math.abs(point.y - after.y) < 1e-6);
});
