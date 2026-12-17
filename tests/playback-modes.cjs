const assert = require("node:assert/strict");
const {run, attach, evaluate, until, responses} = require("./experiment-browser.cjs");

async function play(source, mode, adaptive) {
  const from = responses.length;
  await evaluate(`(() => {
    const chosen=${JSON.stringify({source,mode,adaptive})};
    const asset=document.getElementById("asset");
    asset.selectedIndex=chosen.adaptive?1:0;
    asset.dispatchEvent(new Event("change"));
    document.getElementById("source").value=chosen.source;
    document.getElementById("source").dispatchEvent(new Event("change"));
    document.getElementById("playback-mode").value=chosen.mode;
    document.getElementById("playback-mode").dispatchEvent(new Event("change"));
    if (chosen.adaptive) document.getElementById("quality").value="360p";
    document.getElementById("start").click();
    return true;
  })()`);
  try {
    await until(() => evaluate('document.querySelector("video").currentTime > .8'), 19000);
  } catch (error) {
    console.error(await evaluate('document.getElementById("player-status").textContent'));
    throw error;
  }
  assert(await evaluate('document.getElementById("playback-mode").disabled'));
  assert.match(await evaluate('document.getElementById("playback-mode-status").textContent'),
    mode === "normal" ? /Normal ativo/ : /Experimental ativo/);
  const session = await evaluate(`(() => {
    document.getElementById("stop").click();
    globalThis.captured=null;
    document.getElementById("export").click();
    return globalThis.captured.text().then(JSON.parse);
  })()`);
  const network = responses.slice(from).filter(row=>new URL(row.url).pathname.startsWith("/videos/")).map(row=>({
    path:new URL(row.url).pathname, status:row.status, disk:Boolean(row.fromDiskCache),
    worker:Boolean(row.fromServiceWorker),
    headers:Object.fromEntries(Object.entries(row.headers).filter(([name])=>
      /^(?:x-(?:request-id|cache-status|edge-id|minicdn-browser-cache)|cache-control|vary)$/i.test(name))
      .map(([name,value])=>[name.toLowerCase(),value])),
  }));
  assert.equal(session.browser_cache_mode,mode);
  assert.equal(session.browser_cache_mode_requested,mode);
  assert.equal(session.browser_cache_policy,mode==="normal"?"normal":source==="origin"?"origin-no-store":"edge-experimental-v1");
  assert(network.some(row=>row.path.endsWith(".ts")));
  if (mode==="experimental") {
    assert(network.every(row=>row.status===200 && !row.disk && !row.worker));
    if (source!=="origin") assert(network.every(row=>row.headers["x-minicdn-browser-cache"]==="experimental-v1" &&
      row.headers["cache-control"]==="no-store" && row.headers["x-cache-status"]!=="BYPASS"));
  }
  return {source,mode,adaptive,network,session};
}

async function main() {
  await attach();
  await until(() => evaluate('document.getElementById("asset")?.options.length>=2 && !document.getElementById("start").disabled'), 25000);
  assert.equal(await evaluate('document.getElementById("playback-mode").value'),"experimental");
  assert(await evaluate(`import("/static/network.mjs").then(m=>m.browserCachePolicy({id:"edge-01",
      url:"http://127.0.0.1:47080"},"experimental")).then(()=>false,()=>true)`));
  await evaluate(`(() => {const keep=URL.createObjectURL;
    URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.captured=blob;return keep(blob)};
    return true;})()`);
  for (const source of ["origin","edge-01","edge-02"]) {
    const initial = await play(source,"normal",false);
    const repeated = await play(source,"experimental",false);
    const old = initial.network.find(row=>row.path.endsWith(".ts"));
    const fresh = repeated.network.find(row=>row.path===old.path);
    assert(old.headers["x-request-id"] && fresh?.headers["x-request-id"]);
    assert.notEqual(old.headers["x-request-id"],fresh.headers["x-request-id"]);
    console.log(JSON.stringify(initial));
    console.log(JSON.stringify(repeated));
    if (source!=="origin") {
      assert.equal(fresh.headers["x-cache-status"],"HIT");
      const cold = await play(source,"experimental",true);
      const warm = await play(source,"experimental",true);
      console.log(JSON.stringify(cold));
      console.log(JSON.stringify(warm));
      assert(cold.network.every(row=>row.headers["x-cache-status"]==="MISS"));
      assert(warm.network.every(row=>row.headers["x-cache-status"]==="HIT"));
    }
  }
}
run(main,150000);
