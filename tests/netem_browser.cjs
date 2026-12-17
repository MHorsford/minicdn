const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, responses} = require("./experiment-browser.cjs");

async function main() {
  await attach();
  await send("Network.setBlockedURLs", {urls: ["https://*"]});
  await until(() => evaluate('document.querySelector("#start") && !document.querySelector("#start").disabled'), 18000);
  const from = responses.length;
  const playing = await evaluate(`(async () => {
    const selector=document.querySelector("#source");
    const mode=document.querySelector("#playback-mode");
    if (mode.value!=="experimental") throw new Error("Modo padrão inesperado");
    const keep=URL.createObjectURL;
    URL.createObjectURL=blob=>{if(blob.type==="application/json") globalThis.netemExport=blob;return keep(blob)};
    const controller=await import("/static/controller.mjs");
    await controller.probeBrowser([{id:"edge-01",url:"http://127.0.0.1:47181"},
                                   {id:"edge-02",url:"http://127.0.0.1:47182"}]);
    selector.value="edge-01";
    selector.dispatchEvent(new Event("change"));
    document.querySelector("#start").click();
    return true;
  })()`);
  assert(playing);
  const seen = await until(() => evaluate(`(() => {
    const video=document.querySelector("video");
    return video.currentTime>.5 ? {seconds:video.currentTime,width:video.videoWidth,height:video.videoHeight,
        mode:document.querySelector("#playback-mode-status").textContent} : null;
  })()`), 14000);
  const session = await evaluate(`(() => {
    document.querySelector("#stop").click();
    document.querySelector("#export").click();
    return globalThis.netemExport.text().then(JSON.parse);
  })()`);
  const observations = await evaluate('fetch("/api/edges",{headers:{"X-MiniCDN-Control":"1"}}).then(r=>r.json())');
  const network = responses.slice(from).map(row=>({
    url:row.url,status:row.status,fromDiskCache:row.fromDiskCache,
    headers:Object.fromEntries(Object.entries(row.headers).map(([k,v])=>[k.toLowerCase(),v])
      .filter(([k])=>/^(access-control-allow-origin|x-(request-id|edge-id|cache-status|minicdn-browser-cache))$/.test(k))),
  }));
  const media = network.filter(row=>new URL(row.url).pathname.startsWith("/videos/"));
  console.log(JSON.stringify({seen,session,observations,network},null,2));
  assert.match(seen.mode,/Experimental ativo/);
  assert.equal(session.browser_cache_mode,"experimental");
  assert.equal(session.browser_cache_policy,"edge-experimental-v1");
  assert(media.some(row=>row.url.endsWith(".ts")));
  assert(media.every(row=>row.status===200 && !row.fromDiskCache &&
    row.headers["x-edge-id"]==="edge-01" && row.headers["x-cache-status"]!=="BYPASS" &&
    row.headers["x-minicdn-browser-cache"]==="experimental-v1" &&
    row.headers["access-control-allow-origin"]==="http://127.0.0.1:8090"));
  const allowed = new Set([8090,47080,47089,47181,47182].map(port=>`http://127.0.0.1:${port}`));
  const outside = network.filter(row=>{
    const url=new URL(row.url);
    // O MSE usa uma URL blob da própria página, sem transferência HTTP.
    return !allowed.has(url.origin) && url.protocol!=="data:";
  });
  assert.equal(outside.length,0,JSON.stringify(outside.map(row=>row.url)));
}
run(main,42000);
