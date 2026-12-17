/* Quatro sessões de reprodução na mesma aba e no mesmo perfil Chromium, sem desativar o cache via CDP. */
const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, responses} = require("./experiment-browser.cjs");

async function play(source) {
  const from = responses.length;
  await evaluate(`(() => {
    const asset=document.querySelector("#asset");
    asset.value="${"0".repeat(31)}2";
    asset.dispatchEvent(new Event("change"));
    document.querySelector("#quality").value="360p";
    const select=document.querySelector("#source");
    select.value=${JSON.stringify(source)};
    select.dispatchEvent(new Event("change"));
    document.querySelector("#start").click();
    return true;
  })()`);
  await until(() => evaluate('document.querySelector("video").currentTime > .7'));
  const data = await evaluate(`(() => {
    const button=document.querySelector("#export");
    const stop=document.querySelector("#stop");
    stop.click();
    globalThis.captured=null;
    button.click();
    return globalThis.captured.text().then(JSON.parse);
  })()`);
  const observed = responses.slice(from).filter(row => new URL(row.url).pathname.startsWith("/videos/"))
    .map(row => ({path:new URL(row.url).pathname, status:row.status,
      disk:Boolean(row.fromDiskCache), worker:Boolean(row.fromServiceWorker), protocol:row.protocol,
      headers:Object.fromEntries(Object.entries(row.headers).filter(([key])=>
        /^(?:x-(?:request-id|cache-status|edge-id)|cache-control)$/i.test(key)).map(([key,value])=>[key.toLowerCase(),value]))}));
  return {source, mode:data.browser_cache_mode, session_id:data.session_id, observed, requests:data.requests,
    cache:data.summary.cache_statistics};
}

async function test() {
  await attach();
  await send("Page.navigate", {url:"http://127.0.0.1:8090/"});
  try {
    await until(() => evaluate('Boolean(document.getElementById("start") && !document.getElementById("start").disabled)'),
      24000);
  } catch (error) {
    console.error(await evaluate(`({url:location.href, title:document.title,
      catalog:document.getElementById("catalog-status")?.textContent, hls:globalThis.Hls?.version,
      environment:document.getElementById("environment")?.textContent})`));
    throw error;
  }
  await evaluate(`(() => {const keep=URL.createObjectURL;
    URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.captured=blob;return keep(blob)};
    return true;})()`);
  const data = [];
  for (const source of ["origin","origin","edge-02","edge-02"]) data.push(await play(source));
  console.log(JSON.stringify(data,null,2));
  assert(data.every(row=>row.mode==="experimental"));
  for (const [first, second] of [[data[0],data[1]],[data[2],data[3]]]) {
    assert.notEqual(first.session_id,second.session_id);
    const match = first.observed.find(row=>row.path.endsWith(".ts") &&
      second.observed.some(next=>next.path===row.path && next.status===200));
    assert(match, "Nenhum segmento repetido entre sessões.");
    const repeated = second.observed.find(row=>row.path===match.path);
    assert(!repeated.disk && !repeated.worker);
    assert(match.headers["x-request-id"] && repeated.headers["x-request-id"]);
    assert.notEqual(match.headers["x-request-id"],repeated.headers["x-request-id"]);
    assert(first.requests.some(row=>row.path===match.path && row.transport==="network"));
    assert(second.requests.some(row=>row.path===match.path && row.transport==="network"));
    if (first.source==="edge-02") {
      assert.equal(match.headers["x-cache-status"],"MISS");
      assert.equal(repeated.headers["x-cache-status"],"HIT");
      assert.equal(repeated.headers["cache-control"],"no-store");
      assert(second.observed.every(row=>row.headers["x-cache-status"]!=="BYPASS"));
      const eligible=second.requests.filter(row=>row.transport==="network" && row.status===200 &&
        !row.error && ["HIT","MISS","EXPIRED","REVALIDATED","STALE","UPDATING"].includes(row.cache_status));
      const hits=eligible.filter(row=>row.cache_status==="HIT");
      assert.equal(second.cache.eligible,eligible.length);
      assert.equal(second.cache.request_hit_percent,100*hits.length/eligible.length);
      const bytes=rows=>rows.reduce((sum,row)=>sum+row.bytes,0);
      assert.equal(second.cache.byte_hit_percent,100*bytes(hits)/bytes(eligible));
    }
  }
}
run(test,64000);
