/* Captura CDP passiva. O portal conserva suas métricas próprias. */
const assert = require("node:assert/strict");
const {run, attach, evaluate, until, send, onEvent} = require("./experiment-browser.cjs");
const [runId, mode, version] = process.argv.slice(2);
const canonical = /^http:\/\/127\.0\.0\.1:47181\/videos\/[a-f0-9]{32}\/[a-f0-9]{32}\/(?:master\.m3u8|(?:\d{3}p\/)?(?:index\.m3u8|segment\d{5}\.ts))$/;
const requests = new Map();
const bodyLimit = 128 * 1024 ** 2;
let bytes = 0;
let unexpected = null;
const allowed = new Set(["http://127.0.0.1:8090", "http://127.0.0.1:47080", "http://127.0.0.1:47089", "http://127.0.0.1:47181", "http://127.0.0.1:47182"]);

onEvent(({method, params: p}) => {
  if (method === "Network.requestWillBeSent") {
    const url = new URL(p.request.url);
    if (["http:", "https:"].includes(url.protocol) && !allowed.has(url.origin)) unexpected = url.origin;
    if (!canonical.test(p.request.url)) return;
    requests.set(p.requestId, {id: p.requestId, url: p.request.url, cdp_start_s: p.timestamp,
      utc_epoch_s: p.wallTime, method: p.request.method, redirect: Boolean(p.redirectResponse)});
  } else if (p && requests.has(p.requestId)) {
    const item = requests.get(p.requestId);
    if (method === "Network.responseReceived") {
      const response = p.response;
      const headers = Object.fromEntries(Object.entries(response.headers).map(([key, value]) => [key.toLowerCase(), value]));
      Object.assign(item, {status: response.status, from_disk: response.fromDiskCache ?? false,
        from_service_worker: response.fromServiceWorker ?? false, from_prefetch: response.fromPrefetchCache ?? false,
        headers: Object.fromEntries(Object.entries(headers).filter(([key]) =>
          /^(x-request-id|x-cache-status|x-edge-id|content-length|timing-allow-origin|access-control-allow-origin|cache-control|x-minicdn-browser-cache)$/.test(key))),
        cdp_headers_s: p.timestamp, protocol: response.protocol});
    }
    if (method === "Network.requestServedFromCache") item.from_cache_event = true;
    if (method === "Network.loadingFinished") Object.assign(item, {wire_bytes: p.encodedDataLength, cdp_end_s: p.timestamp, finished: true});
    if (method === "Network.loadingFailed") Object.assign(item, {error: p.errorText, cancelled: p.canceled ?? false});
    if (method === "Network.dataReceived") {
      bytes += p.dataLength;
      item.payload_bytes = (item.payload_bytes ?? 0) + p.dataLength;
      if (p.dataLength && item.cdp_first_body_s == null) item.cdp_first_body_s = p.timestamp;
    }
  }
});

async function main() {
  await attach();
  await send("Network.setBlockedURLs", {urls:["https://*"]});
  const experiment = await until(async () => {
    try {
      return await evaluate(`(async()=>{
        const asset = document.querySelector("#asset");
        if (!asset?.querySelector("option[value='00000000000000000000000000000002']")) return null;
        const response = await fetch("/api/lab", {headers: {"X-MiniCDN-Control":"1"}});
        const state = (await response.json()).active;
        return state?.id === "${runId}" && state.state === "running" ? state : null;
      })()`);
    } catch (error) {
      if (/context.*destroyed|cannot find context/i.test(error.message)) return null;
      throw error;
    }
  }, 105000);
  assert(experiment.browser_allowed && experiment.demand_epoch);
  await evaluate(`(() => {
    const byId = id => document.getElementById(id);
    performance.setResourceTimingBufferSize(2000);
    const asset = byId("asset");
    asset.value = "00000000000000000000000000000002";
    asset.dispatchEvent(new Event("change"));
    byId("source").value = "edge-01";
    byId("source").dispatchEvent(new Event("change"));
    const quality = byId("quality");
    const prefix = ${JSON.stringify(mode === "fixed" ? "720p" : "auto")};
    if (!Array.from(quality.options).some(o => o.value === prefix)) throw new Error("Qualidade indisponível: " + Array.from(quality.options).map(o=>o.value).join(","));
    quality.value = prefix;
    quality.dispatchEvent(new Event("change"));
    byId("video").addEventListener("ended", () => {globalThis.scienceEnded = true;});
    const previous = URL.createObjectURL;
    URL.createObjectURL = blob => {
      if (blob.type === "application/json") globalThis.scienceExport = blob;
      return previous(blob);
    };
    if (byId("start").disabled) throw new Error("Início indisponível.");
    byId("start").click();
    return true;
  })()`);
  const stopAt = performance.now() + 176000;
  let nativeEnded = false;
  while (performance.now() < stopAt) {
    if (unexpected) throw new Error("Destino fora da topologia de laboratório.");
    if (bytes > bodyLimit) throw new Error("Teto de bytes do navegador excedido.");
    nativeEnded = await evaluate("Boolean(globalThis.scienceEnded)");
    if (nativeEnded) break;
    if (await evaluate('!document.querySelector("#export").disabled && !document.querySelector("#start").disabled')) break;
    await new Promise(resolve => setTimeout(resolve, 550));
  }
  if (!nativeEnded) await evaluate('document.querySelector("#stop").click(); true');
  await evaluate('document.querySelector("#export").click(); true');
  const data = await evaluate(`(async()=>({session:JSON.parse(await scienceExport.text()), resources:performance.getEntriesByType("resource")
    .filter(e=>e.name.includes("/videos/")).map(e=>e.toJSON()), origin_ms:performance.timeOrigin,
    position:document.querySelector("video").currentTime}))()`);
  const chrome = await send("Browser.getVersion", {}, false);
  console.log(JSON.stringify({type:"qoe", experiment:experiment.demand_epoch, chrome, ...data, nativeEnded, bytes,
    network:[...requests.values()]}));
  assert(data.session.experiment_id === runId && data.session.browser_cache_mode === "experimental");
  assert([...requests.values()].some(row => row.url.includes(version) && row.status === 200));
  assert([...requests.values()].every(row => row.headers?.["x-cache-status"] !== "BYPASS"));
}
run(main, 291000);
