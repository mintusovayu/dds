"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(
    "dds_web/static/js/dds_control_state.js", "utf8");
const attrs = {};
const classList = {
    _set: new Set(),
    toggle(name, on) { on ? this._set.add(name) : this._set.delete(name); },
};
const button = {
    dataset: {},
    title: "",
    classList,
    setAttribute(name, value) { attrs[name] = String(value); },
};
const label = {title: ""};
const input = {
    dataset: {},
    title: "",
    checked: false,
    closest() { return label; },
};
const window = {DocumentUtils: {syncToggleTitle(value) { label.title = value.title; }}};
vm.runInNewContext(source, {window, console, Set, String});
const state = window.DdsControlState;

state.setPressed(button, true, {
    onTitle: "on", offTitle: "off", onLabel: "on-label", offLabel: "off-label",
});
assert.equal(attrs["aria-pressed"], "true");
assert.equal(button.title, "on");
assert.equal(attrs["aria-label"], "on-label");
state.setPressed(button, false, {onTitle: "on", offTitle: "off"});
assert.equal(attrs["aria-pressed"], "false");
assert.equal(button.title, "off");

state.setExpanded(button, true);
assert.equal(attrs["aria-expanded"], "true");
assert.equal(button.dataset.controlState, "open");

state.setChecked(input, true, {onTitle: "checked", offTitle: "unchecked"});
assert.equal(input.checked, true);
assert.equal(input.title, "checked");
assert.equal(label.title, "checked");
process.stdout.write("dds_control_state contract ok\n");
