import test from "node:test";
import assert from "node:assert/strict";
import {sourceBase, objectPath, publicOptions} from "../portal/static/public-access.mjs";
import {validateTarget, getCatalog} from "../portal/static/network.mjs";
import {verifyRoute} from "../portal/static/controller.mjs";

const origin = "https://demo.example.test";
const base = origin + "/__public/edge1";
const asset = {id:"a".repeat(32), version:"b".repeat(32)};
const path = "/videos/" + asset.id + "/" + asset.version + "/720p/segment00001.ts";

test("local URLs and credentials are unchanged", () => {
  globalThis.location = new URL("http://127.0.0.1:8090/");
  const options = {credentials:"omit"};
  assert.equal(publicOptions("/config.json", options), options);
  const local = "http://127.0.0.1:47181";
  assert.equal(sourceBase(local), local);
  assert.equal(validateTarget(local + path, local, asset).pathname, path);
});

test("public URLs preserve edge namespace and credentials only on same origin", () => {
  globalThis.location = new URL(origin);
  assert.equal(sourceBase(base, true), base);
  assert.equal(objectPath(new URL(base + path), base), path);
  assert.equal(validateTarget(base + path, base, asset).href, base + path);
  assert.throws(() => validateTarget(origin + "/__public/edge2" + path, base, asset));
  assert.throws(() => validateTarget(base + path + "?x=1", base, asset));
  assert.throws(() => sourceBase(origin + "/arbitrary", true));
  assert.throws(() => sourceBase("https://other.example/__public/edge1", true));
  const options = publicOptions("/config.json", {credentials:"omit"});
  assert.equal(options.credentials, "same-origin");
  assert.equal(options.headers.get("ngrok-skip-browser-warning"), "1");
  assert.equal(publicOptions("https://other.example/", {credentials:"omit"}).credentials, "omit");
});

test("catalogue stays inside public namespace", async () => {
  globalThis.location = new URL(origin);
  await getCatalog(origin + "/__public/catalog", async (url, opts) => {
    assert.equal(url.href, origin + "/__public/catalog/api/v1/catalog?limit=20");
    assert.equal(opts.credentials, "same-origin");
    return new Response(JSON.stringify({items:[],next_after:null}), {status:200});
  });
});

test("controller still returns its original validated local address", () => {
  const source = {id:"edge-01", url:base, controller_url:"http://127.0.0.1:47181"};
  const route = {edge_id:source.id, manifest_path:path, policy:"manual",
    base_url:source.controller_url, session_id:"c".repeat(32),decision_id:"d".repeat(32),heartbeat_s:5};
  assert.equal(verifyRoute(route,[source],path,"manual"),source);
  assert.throws(() => verifyRoute({...route,base_url:"http://127.0.0.1:47182"},[source],path,"manual"));
});
