import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import vm from "node:vm";

const SOURCE = readFileSync(new URL("../../dds_web/static/js/sse.js", import.meta.url), "utf8");

function boot() {
  const instances = [];
  class FakeEventSource {
    constructor(url) {
      this.url = url;
      this.closed = false;
      instances.push(this);
    }
    close() { this.closed = true; }
  }
  const window = {};
  const context = {
    window,
    console,
    EventSource: FakeEventSource,
    setTimeout: () => 1,
    clearTimeout: () => {},
  };
  vm.runInNewContext(SOURCE, context, { filename: "sse.js" });
  return { window, instances };
}

test("manual reconnect carries lastEventId", () => {
  const { window, instances } = boot();
  window.SSEModule.connect();
  assert.equal(instances.length, 1);
  assert.equal(instances[0].url, "/api/scan/progress");

  instances[0].onmessage({ data: JSON.stringify({ event: "scan.progress" }), lastEventId: "7" });
  window.SSEModule.disconnect();
  window.SSEModule.connect();
  assert.equal(instances.length, 2);
  assert.match(instances[1].url, /lastEventId=7/);
});

test("gap event is delivered as warning", () => {
  const { window, instances } = boot();
  const warnings = [];
  window.SSEModule.onWarning((data) => warnings.push(data));
  window.SSEModule.connect();
  instances[0].onmessage({
    data: JSON.stringify({ event: "gap", dropped: 5 }),
    lastEventId: "9",
  });
  assert.equal(warnings.length, 1);
  assert.match(warnings[0].message, /5/);
});
