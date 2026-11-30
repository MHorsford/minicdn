/* Executa Chrome real por CDP, com perfil temporário e prazo em todas as etapas. */
const {spawn, spawnSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const assert = require("node:assert/strict");

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const base = "http://127.0.0.1:8090";
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "minicdn-046-profile-"));
const chrome = process.env.EXPERIMENT_CHROME;
if (!chrome) throw new Error("Defina EXPERIMENT_CHROME.");
const browser = spawn(chrome, ["--headless=new", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--disable-component-update", "--disable-sync", "--mute-audio", "--no-proxy-server",
  "--autoplay-policy=no-user-gesture-required", "--remote-debugging-pipe",
  "--user-data-dir=" + profile, base + "/"], {stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"], windowsHide: true});

let pageSession;
let input = "";
const pending = new Map();
const responses = [];
const eventListeners = new Set();

function onEvent(fn) { eventListeners.add(fn); }
const browserErrors = [];
const pausedRequests = [];
let sequence = 0;

async function until(fn, timeout = 15000) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    const value = await fn();
    if (value) return value;
    await pause(150);
  }
  throw new Error("Prazo do teste no navegador esgotado.");
}

function send(method, params = {}, page = true) {
  const id = ++sequence;
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id);
      reject(new Error("Timeout CDP " + method));
    }, 12000);
    pending.set(id, {resolve, reject, timer});
    const session = page && pageSession ? {sessionId: pageSession} : {};
    browser.stdio[3].write(JSON.stringify({id, method, params, ...session}) + "\0");
  });
}

async function evaluate(expression) {
  const result = await send("Runtime.evaluate", {expression, returnByValue: true, awaitPromise: true});
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.exception?.description ?? "Exceção na página.");
  return result.result.value;
}

async function attach() {
  browser.stdio[3].on("error", () => {});
  browser.stdio[4].setEncoding("utf8");
  browser.stdio[4].on("data", chunk => {
    input += chunk;
    let boundary;
    while ((boundary = input.indexOf("\0")) >= 0) {
      const event = JSON.parse(input.slice(0, boundary));
      input = input.slice(boundary + 1);
      if (event.id && pending.has(event.id)) {
        const {resolve, reject, timer} = pending.get(event.id);
        pending.delete(event.id);
        clearTimeout(timer);
        if (event.error) reject(new Error(event.error.message));
        else resolve(event.result);
      }
      for (const listener of eventListeners) listener(event);
      if (event.method === "Fetch.requestPaused") pausedRequests.push(event.params);
      if (event.method === "Network.responseReceived") responses.push(event.params.response);
      if (event.method === "Runtime.exceptionThrown") browserErrors.push(event.params.exceptionDetails.text);
    }
  });
  const target = await until(async () => {
    try {
      const {targetInfos} = await send("Target.getTargets", {}, false);
      return targetInfos.find(info => info.type === "page");
    } catch (error) {
      if (browser.exitCode !== null) throw error;
      return null;
    }
  }, 42000);
  const {sessionId} = await send("Target.attachToTarget", {targetId: target.targetId, flatten: true}, false);
  pageSession = sessionId;
  await send("Network.enable");
  await send("Runtime.enable");
}

async function main() {
  const health = await fetch(base + "/healthz", {signal: AbortSignal.timeout(10000)});
  assert.equal(health.status, 200);
  await attach();
  await until(() => evaluate('document.getElementById("start") && !document.getElementById("start").disabled'));
  const history = await evaluate(`fetch("/api/lab/runs", {headers: {"X-MiniCDN-Control":"1"}}).then(r=>r.json())`);
  const pilot = history.runs.find(run => run.state === "completed" && run.condition === "D");
  assert(pilot, "Piloto D para consultar nos resultados.");
  await evaluate('location.hash="#resultados"; true');
  await until(() => evaluate(`Array.from(document.querySelector("#results-run").options).some(o=>o.value==="${pilot.id}")`));
  await evaluate(`document.querySelector("#results-run").value="${pilot.id}";
    document.querySelector("#results-run").dispatchEvent(new Event("change"));true`);
  const result = await until(() => evaluate(`document.querySelector("#results-summary .lab-row") ?
    document.querySelector("#results-status").textContent : null`));
  await until(() => evaluate('document.querySelectorAll("#results-charts svg").length > 0'));
  const results = await evaluate(`({rows:document.querySelectorAll("#results-summary .lab-row").length,
      exports:document.querySelectorAll("#results-downloads button").length,
      plots:document.querySelectorAll("#results-charts svg").length})`);
  assert(results.rows >= 2 && results.exports >= 5);
  await evaluate('location.hash="#infraestrutura"; true');
  const edges = await until(() => evaluate(`(() => {const list=[...document.querySelectorAll("#edge-cards h2")];
    return list.length===2 ? list.map(node=>node.textContent) : null;})()`));

  const data = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
  await evaluate(`location.hash="#laboratorio";
    (()=>{const input=document.querySelector("#lab-import"); const transfer=new DataTransfer();
    transfer.items.add(new File([${JSON.stringify(JSON.stringify(data))}],"explore.json",{type:"application/json"}));
    input.files=transfer.files; input.dispatchEvent(new Event("change")); return true;})()`);
  await until(() => evaluate(`document.querySelector("#lab-status").textContent.includes("Cenário importado")`));
  await evaluate('document.querySelector("#lab-validate").click(); true');
  await until(() => evaluate(`document.querySelector("#lab-status").textContent.includes("Plano válido")`));
  const exported = await evaluate(`(() => {
    const original=URL.createObjectURL;
    URL.createObjectURL=blob=>{globalThis.capturedPlan=blob;return original(blob);};
    document.querySelector("#lab-export").click(); return true;
  })()`);
  assert(exported);
  const imported = await until(() => evaluate('globalThis.capturedPlan ? globalThis.capturedPlan.text().then(JSON.parse) : null'));
  assert.equal(imported.load.seed,data.load.seed);
  await evaluate('document.querySelector("#lab-start").click(); location.hash="#clientes"; true');
  const load = await until(() => evaluate(`(() => {
    const node=document.querySelector("#group-delivery .lab-row");
    return node ? document.querySelector("#group-list").textContent : null;
  })()`), 40000);
  assert(load.includes("fixo") && load.includes("abr"));
  await evaluate(`location.hash="#streaming"; document.querySelector("#source").value="edge-01";
    document.querySelector("#source").dispatchEvent(new Event("change")); document.querySelector("#start").click(); true`);
  const watching = await until(() => evaluate(`(() => {
    const vid=document.querySelector("video");
    return vid.currentTime>.45 && vid.videoWidth ? {position:vid.currentTime, width:vid.videoWidth,
      height:vid.videoHeight, totals:document.querySelector("#delivery-totals").textContent,
      plots:document.querySelectorAll("#stream-series figure").length} : null;
  })()`), 11000);
  assert(watching.totals.includes("Rede confirmada"), watching);
  await evaluate('document.querySelector("#stop").click(); location.hash="#clientes"; true');
  const session = await until(() => evaluate(`(async () => {
    const h={"X-MiniCDN-Control":"1"}; const state=await fetch("/api/lab",{headers:h}).then(r=>r.json());
    if (!state.active) return null;
    const url="/api/lab/runs/"+state.active.id+"/files/run/browser.json";
    const response=await fetch(url,{headers:h}); if (!response.ok) return null;
    const rows=await response.json(); return {run:state.active.id, browser:rows.at(-1)};
  })()`), 8000);
  await evaluate('document.querySelector("#cancel-run").click(); true');
  const end = await until(() => evaluate(`fetch("/api/lab/runs/${session.run}",{headers:{"X-MiniCDN-Control":"1"}})
    .then(r=>r.json()).then(data=>data.state==="cancelled" ? data : null)`), 55000);
  assert(end.cache_restored);
  const objects = responses.filter(row => /\/videos\/.+\.(ts|m3u8)$/.test(row.url)).map(row => ({
    base:new URL(row.url).origin, path:new URL(row.url).pathname, status:row.status,
    headers:Object.fromEntries(Object.entries(row.headers).filter(([key])=>/^x-(request-id|cache-status|edge-id)$/i.test(key))
      .map(([key,value])=>[key.toLowerCase(),value])),
  }));
  assert(objects.some(row=>row.status===200 && row.headers["x-edge-id"]==="edge-01"));
  assert(objects.every(row=>row.headers["x-cache-status"]!=="BYPASS"));
  assert.equal(browserErrors.length,0,JSON.stringify(browserErrors));
  console.log(JSON.stringify({chrome:await send("Browser.getVersion",{},false), result, results, edges,
    load, watching, session, objects, end:{state:end.state,cache_restored:end.cache_restored}},null,2));
}

async function cleanup() {
  if (browser.exitCode === null) {
    try { await send("Browser.close", {}, false); } catch {}
    browser.stdio[3].destroy();
    browser.stdio[4].destroy();
  }
  await Promise.race([new Promise(resolve => browser.once("exit", resolve)), pause(1500)]);
  if (browser.exitCode === null && browser.pid) {
    if (process.platform === "win32") spawnSync("taskkill.exe", ["/T", "/F", "/PID", String(browser.pid)], {timeout: 4000, stdio: "ignore"});
    else browser.kill("SIGKILL");
  }
}

function run(test, duration = 135000) {
  for (const signal of ["SIGINT", "SIGTERM"]) {
    process.once(signal, () => { void cleanup().finally(() => process.exit(130)); });
  }
  const deadline = setTimeout(() => { void cleanup().finally(() => process.exit(124)); }, duration);
  test().catch(error => { console.error(error); process.exitCode = 1; }).finally(async () => {
    clearTimeout(deadline);
    await cleanup();
  });
}

if (require.main === module) run(main);
module.exports = {run, attach, evaluate, until, send, responses, pausedRequests, onEvent};
