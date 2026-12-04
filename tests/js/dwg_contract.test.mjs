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

function boot() {
  const window = {};
  const context = { window, console };
  vm.runInNewContext(GENERATED, context, { filename: "dwg_scene_contract.generated.js" });
  vm.runInNewContext(CONTRACT, context, { filename: "dwg_scene_contract.js" });
  return window.DDSDwgSceneContract;
}

function scene() {
  return {
    scene_format_version: 3,
    extractor_version: 41,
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
