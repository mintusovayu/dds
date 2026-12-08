import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const GENERATED = readFileSync(
  new URL("../../dds_web/static/js/dwg_scene_contract.generated.js", import.meta.url), "utf8"
);
const CONTRACT = readFileSync(
  new URL("../../dds_web/static/js/dwg_scene_contract.js", import.meta.url), "utf8"
);
const EXTRACTOR_VERSION = Number(
  /extractorVersion:\s*(\d+)/.exec(GENERATED)?.[1] || "0"
);

function boot() {
  const window = {};
  const context = {
    window,
    console,
    atob: (value) => Buffer.from(value, "base64").toString("binary"),
  };
  vm.runInNewContext(GENERATED, context, { filename: "dwg_scene_contract.generated.js" });
  vm.runInNewContext(CONTRACT, context, { filename: "dwg_scene_contract.js" });
  return window.DDSDwgSceneContract;
}

function scene() {
  return {
    scene_format_version: 3,
    extractor_version: EXTRACTOR_VERSION,
    file_sha256: "a".repeat(64),
    acad_version: "AC1032",
    layouts: [{ name: "Model", kind: "model" }],
    layers: [{ name: "0", color: "#ffffff", visible: true, plottable: true, entity_count: 1 }],
    entities: [{
      handle: "1", kind: "LINE", layer: "0", color: "#ffffff",
      draw_order: 0, visible: true, space: "model", layout: "Model",
      block_path: [], bbox: [0, 0, 0, 10, 10, 0],
      geometry: { kind: "line", points: [[0, 0], [10, 10]] },
    }],
    extents: [0, 0, 0, 10, 10, 0],
    paper_unit_mm: 1,
    plot_dpi: 96,
  };
}

test("valid scene passes", () => {
  const contract = boot();
  assert.equal(contract.sceneError(scene()), null);
});

test("duplicate layer and bad extents fail", () => {
  const contract = boot();
  const duplicate = scene();
  duplicate.layers.push({ ...duplicate.layers[0] });
  assert.match(contract.sceneError(duplicate), /duplicate layer/);

  const badExtents = scene();
  badExtents.extents = [0, 0, 1];
  assert.equal(contract.sceneError(badExtents), "extents");
});

test("implausible extents and bbox fail", () => {
  const contract = boot();
  const badExtents = scene();
  badExtents.extents = [10, 0, 0, 0, 10, 0];
  assert.equal(contract.sceneError(badExtents), "extents");

  const huge = scene();
  huge.entities[0].bbox = [0, 0, 0, 1e300, 10, 0];
  assert.match(contract.sceneError(huge), /entity.bbox/);
});

test("invalid clip and pattern lines fail", () => {
  const contract = boot();
  const badClip = scene();
  badClip.entities[0].clip = { points: [[0, 0], [1, 1]] };
  assert.equal(contract.sceneError(badClip), "entities[0].entity.clip");

  const badPattern = scene();
  badPattern.entities[0].fill_pattern = { lines: [{ angle: 0, base: null, offset: [1, 1] }] };
  assert.equal(contract.sceneError(badPattern), "entities[0].entity.fill_pattern.lines[0]");
});

function pointBuffer(values) {
  const buffer = Buffer.alloc(values.length * 8);
  values.forEach((value, index) => buffer.writeDoubleLE(value, index * 8));
  return buffer.toString("base64");
}

test("binary point and loop refs expand before contract validation", () => {
  const contract = boot();
  const payload = scene();
  const entity = payload.entities[0];
  entity.geometry = { kind: "polyline", points_ref: [0, 3] };
  const values = [0, 0, 5, 10, 10, 0];
  payload.point_buffer = pointBuffer(values);
  payload.point_count = 3;
  contract.assertScene(payload);
  assert.equal(
    JSON.stringify(entity.geometry.points),
    JSON.stringify([[0, 0], [5, 10], [10, 0]]),
  );

  const loops = scene();
  loops.entities[0].geometry = {
    kind: "fill",
    points: [[0, 0], [10, 0], [10, 10]],
  };
  loops.entities[0].fill_loops_ref = [[0, 3]];
  loops.point_buffer = pointBuffer([0, 0, 10, 0, 10, 10]);
  loops.point_count = 3;
  contract.assertScene(loops);
  assert.equal(
    JSON.stringify(loops.entities[0].fill_loops),
    JSON.stringify([[[0, 0], [10, 0], [10, 10]]]),
  );
});

test("binary point refs with bad range fail", () => {
  const contract = boot();
  const payload = scene();
  payload.entities[0].geometry = { kind: "line", points_ref: [0, 2] };
  payload.point_buffer = pointBuffer([0, 0]);
  payload.point_count = 1;
  assert.throws(() => contract.assertScene(payload), /point_buffer|points_ref|point_count/);
});
