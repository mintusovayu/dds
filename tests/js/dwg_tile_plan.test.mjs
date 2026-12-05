import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(
  new URL("../../dds_web/static/js/dwg_tile_plan.js", import.meta.url),
  "utf8"
);

function boot() {
  const window = {};
  vm.runInNewContext(SOURCE, { window, console }, { filename: "dwg_tile_plan.js" });
  return window.DDSDwgTilePlan;
}

test("full view is split into a bounded set of tiles", () => {
  const plan = boot().plan([0, 0, 0, 100, 100, 0], [0, 0, 100, 100], 6);
  assert.ok(plan && plan.length >= 1 && plan.length <= 6);
  assert.ok(plan.every((tile) => tile.z >= 0 && tile.x >= 0 && tile.y >= 0));
});

test("zoomed view uses a higher zoom level with bounded tiles", () => {
  const plan = boot().plan([0, 0, 0, 100, 100, 0], [40, 40, 60, 60], 6);
  assert.ok(plan && plan.length >= 1 && plan.length <= 6);
  assert.ok(plan.every((tile) => tile.z >= 2));
});

test("invalid extents or bbox returns null", () => {
  const helper = boot();
  assert.equal(helper.plan(null, [0, 0, 1, 1], 6), null);
  assert.equal(helper.plan([10, 0, 0, 0, 10, 0], [0, 0, 1, 1], 6), null);
  assert.equal(helper.plan([0, 0, 0, 10, 10, 0], null, 6), null);
});
