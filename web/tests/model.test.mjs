import assert from "node:assert/strict";
import test from "node:test";
import {
  configOf,
  defaultConfig,
  freshness,
  request,
  resolveMonitor,
  validate,
} from "../.test-build/model.js";

const approved = ["example.org"];
const config = { ...defaultConfig, url: "https://example.org/foo/", name: "Docs", expected: "b82f614" };
const monitor = {
  ...config,
  paused: false,
  stale: false,
  source_state: "manual",
  latest: { verdict: "verified" },
};
test("a monitor dialog cannot target another site during a background refresh", () => {
  const first = { id: 1 },
    second = { id: 2 };
  assert.equal(resolveMonitor([second, first], 1, true), first);
  assert.equal(resolveMonitor([second], 1, true), undefined);
  assert.equal(resolveMonitor([second], 1, false), second);
});
test("paused or stale samples never present as verified", () => {
  assert.equal(freshness(monitor, true), "Unknown");
  assert.equal(freshness({ ...monitor, stale: true }, false), "Unknown");
  assert.equal(freshness({ ...monitor, paused: true }, true), "Paused");
  assert.equal(freshness({ ...monitor, latest: null }, false), "Awaiting check");
  assert.equal(freshness(monitor, false), "Verified");
});
test("assertions, health and deployment failures remain distinct", () => {
  assert.equal(freshness({ ...monitor, mode: "health" }, false), "Reachable");
  assert.equal(freshness({ ...monitor, mode: "text" }, false), "Text found");
  assert.equal(freshness({ ...monitor, mode: "file" }, false), "File matched");
  assert.equal(freshness({ ...monitor, source_state: "failed" }, false), "Last revision matched");
  assert.equal(freshness({ ...monitor, latest: { verdict: "mismatch" } }, false), "Revision mismatch");
});
test("setup form accepts approved public paths and validates sources", () => {
  assert.equal(validate(config, approved), "");
  for (const url of [
    "http://other.example.org",
    "https://user:password@example.org",
    "https://example.org/?token=private",
    "file://example.org",
    "https://example.org:4433",
    "https://example.org/#a",
    "docs",
  ])
    assert.ok(validate({ ...config, url }, approved));
  assert.ok(validate({ ...config, expected: "bad value" }, approved));
  assert.equal(validate({ ...config, repo: "owner/docs", expected: "" }, approved), "");
  assert.ok(validate({ ...config, repo: "docs", expected: "" }, approved));
  assert.ok(validate({ ...config, mode: "text", expected: "a".repeat(161) }, approved));
  assert.equal(validate({ ...config, mode: "health", expected: "" }, approved), "");
});
test("editing only submits supported configuration fields", () => {
  const data = configOf({ ...monitor, repo: "owner/docs", token: "secret" });
  assert.deepEqual(Object.keys(data), Object.keys(defaultConfig));
  assert.equal(data.expected, "");
  assert.equal(configOf({ ...data, mode: "health" }).repo, "");
});
test("owner mutations send only the same-origin JSON contract", async (t) => {
  const call = t.mock.method(
    globalThis,
    "fetch",
    async () => new Response('{"error":"Monitor paused"}', { status: 400 }),
  );
  await assert.rejects(request("monitors/1/check", {}), /Monitor paused/);
  const [path, options] = call.mock.calls[0].arguments;
  assert.equal(path, "/api/monitors/1/check");
  assert.equal(options.headers["X-Pulse"], "1");
  assert.equal(options.method, "POST");
  assert.equal(options.body, "{}");
});

test("Pages workflow is scoped to GitHub marker monitors", () => {
  const pages = { ...config, pages_workflow: "deploy.yml", repo: "owner/site" };
  assert.equal(validate(pages, approved), "");
  assert.equal(configOf(pages).expected, "");
  assert.equal(configOf({ ...pages, repo: "" }).pages_workflow, "");
  assert.equal(configOf({ ...pages, mode: "file" }).pages_workflow, "");
  for (const pages_workflow of ["../actions.yml", "path/file.yml", "file.yml?test"]) {
    assert.ok(validate({ ...pages, pages_workflow }, approved));
  }
});
