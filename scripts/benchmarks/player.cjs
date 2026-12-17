/* Chrome descartável com o portal real. A seleção de cache ocorre no Runner isolado. */
const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, responses} = require("./experiment-browser.cjs");

async function play() {
  const [condition, mid, destination] = process.argv.slice(2);
  assert(["A","B","C","D","ABR"].includes(condition));
  assert(/^[a-f0-9]{32}$/.test(mid));
  assert(["origin","edge-01","edge-02"].includes(destination));
  await attach();
  const browser = await send("Browser.getVersion", {}, false);
  await until(() => evaluate(`Boolean(document.getElementById("asset")?.querySelector('option[value="${mid}"]')
    && !document.getElementById("start").disabled)`), 28000);
  await evaluate(`(() => {
    const keep=URL.createObjectURL;
    URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.payload=blob;return keep(blob)};
    const asset=document.getElementById("asset"), source=document.getElementById("source");
    asset.value="${mid}"; asset.dispatchEvent(new Event("change"));
    source.value="${destination}"; source.dispatchEvent(new Event("change"));
    const q=document.getElementById("quality");
    q.value="${condition === "ABR" ? "auto" : "fixed"}";
    document.getElementById("start").click();
    return true;
  })()`);
  await until(() => evaluate(`!document.querySelector("#export").disabled &&
      document.querySelector("#stop").disabled`), 25500);
  const session = await evaluate(`(() => {
    document.getElementById("export").click();
    return globalThis.payload.text().then(JSON.parse);
  })()`);
  const network = responses.filter(row=>new URL(row.url).pathname.startsWith("/videos/")).map(row=>({
    path:new URL(row.url).pathname, status:row.status, disk:Boolean(row.fromDiskCache),
    worker:Boolean(row.fromServiceWorker), protocol:row.protocol, fromPrefetch:Boolean(row.fromPrefetchCache),
    headers:Object.fromEntries(Object.entries(row.headers).filter(([name])=>
      /^(?:x-(?:request-id|cache-status|edge-id)|cache-control)$/i.test(name)).map(([k,v])=>[k.toLowerCase(),v])),
  }));
  console.log(JSON.stringify({condition,browser:browser.product, viewport:await evaluate(
    '({ width:innerWidth, height:innerHeight, dpr: devicePixelRatio })'),session,network},null,2));
  assert.equal(session.status,"ended");
  assert.equal(session.selection.source_id,destination);
  assert.equal(session.browser_cache_mode,"experimental");
  assert(session.summary.active_seconds>10 && session.summary.startup_ms>0);
  assert(network.some(row=>row.path.endsWith(".ts") && row.status===200));
  assert(network.every(row=>!row.disk && !row.worker && !row.fromPrefetch));
  if (["B","C","D"].includes(condition))
    assert(network.every(row=>row.headers["x-cache-status"]==={B:"DISABLED",C:"MISS",D:"HIT"}[condition]));
  if (condition==="ABR") {
    assert.equal(session.stream_type,"adaptive");
    assert(["360p","480p","720p"].includes(session.summary.played_quality));
    assert(session.requests.some(row=>row.path?.endsWith("/master.m3u8")));
  }
}

run(play,87000);
