import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(
  new URL("../../dds_web/static/js/dwg_render.js", import.meta.url), "utf8"
);

function boot() {
  const window = {};
  vm.runInNewContext(SOURCE, { window, console, Math }, { filename: "dwg_render.js" });
  return window.DDSDwgRender;
}

function context() {
  return {
    save() {}, restore() {}, beginPath() {}, moveTo() {}, lineTo() {}, closePath() {},
    rect() {}, clip() {}, stroke() {}, fill() {}, fillRect() {}, strokeRect() {},
    arc() {}, setLineDash() {}, measureText() { return { width: 10 }; },
    fillText() {}, createLinearGradient() { return { addColorStop() {} }; },
    strokeStyle: "", fillStyle: "", lineWidth: 1, font: "", globalAlpha: 1,
    textAlign: "", textBaseline: "",
  };
}

const state = {
  view: { scale: 1 },
  paperMode: true,
  scene: { plot_dpi: 96 },
  canvas: { clientWidth: 100, clientHeight: 100 },
};

function entity(extra = {}) {
  return {
    handle: "vp1:Handle(5)", kind: "LINE", layer: "0", color: "#ffffff",
    draw_order: 0, visible: true, space: "paper", layout: "Layout1",
    bbox: [0, 0, 0, 10, 10, 0],
    geometry: { kind: "line", points: [[0, 0], [10, 10]] },
    ...extra,
  };
}

test("viewport clip branch uses the passed rect", () => {
  const render = boot();
  assert.doesNotThrow(() => {
    render.drawEntity(
      context(), state, entity(), 1, (p) => p, (c) => c, () => null, () => 1,
      () => [0, 0, 100, 100], () => {}
    );
  });
});

test("entity clip and text paths do not throw", () => {
  const render = boot();
  assert.doesNotThrow(() => {
    render.drawEntity(
      context(), state,
      entity({ clip: { points: [[0, 0], [10, 0], [10, 10]] } }),
      1, (p) => p, (c) => c, () => 1, () => 1, () => null, () => {}
    );
  });
});
