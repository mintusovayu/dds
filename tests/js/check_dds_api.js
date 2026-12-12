"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(
    "dds_web/static/js/dds_api.js", "utf8");
const calls = [];
let next = null;
const window = {
    fetch(url, options) {
        calls.push({url, options});
        return next();
    },
};
window.window = window;
vm.runInNewContext(source, {window, fetch: window.fetch, console, Error, Object, JSON, encodeURIComponent});
const api = window.DdsApi;

(async () => {
    next = async () => ({
        ok: true,
        status: 200,
        headers: {get: () => "application/json"},
        json: async () => ({ok: true}),
        text: async () => "",
    });
    assert.deepEqual(await api.getJson("/api/x"), {ok: true});
    assert.equal(calls[0].options.credentials, "same-origin");
    assert.equal(api.documentUrl("a b", "/pages/1"),
        "/api/documents/a%20b/pages/1");

    next = async () => ({
        ok: false,
        status: 404,
        headers: {get: () => "application/json"},
        json: async () => ({message: "missing"}),
        text: async () => "",
    });
    await assert.rejects(api.getJson("/api/x"), (error) => {
        assert.equal(error.name, "DdsApiError");
        assert.equal(error.status, 404);
        assert.equal(error.message, "missing");
        return true;
    });
    process.stdout.write("dds_api contract ok\n");
})().catch((error) => {
    console.error(error);
    process.exit(1);
});
