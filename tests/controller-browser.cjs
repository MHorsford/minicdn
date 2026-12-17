/* Executa Chrome real por CDP, com perfil temporário e prazo em todas as etapas. */
const {spawn, spawnSync} = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const assert = require("node:assert/strict");

const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
const base = "http://127.0.0.1:8090";
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "minicdn-045-profile-"));
const chrome = process.env.CONTROLLER_CHROME;
if (!chrome) throw new Error("Defina CONTROLLER_CHROME.");
const browser = spawn(chrome, ["--headless=new", "--no-first-run", "--no-default-browser-check",
  "--disable-background-networking", "--disable-component-update", "--disable-sync", "--mute-audio", "--no-proxy-server",
  "--autoplay-policy=no-user-gesture-required", "--remote-debugging-pipe",
  "--user-data-dir=" + profile, base + "/"], {stdio: ["ignore", "ignore", "ignore", "pipe", "pipe"], windowsHide: true});

let pageSession;
let input = "";
const pending = new Map();
const responses = [];
const browserErrors = [];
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
      if (event.method === "Network.responseReceived") responses.push(event.params.response);
      if (event.method === "Runtime.exceptionThrown") browserErrors.push(event.params.exceptionDetails.text);
    }
  });
  const target = await until(async () => {
    const {targetInfos} = await send("Target.getTargets", {}, false);
    return targetInfos.find(info => info.type === "page");
  });
  const {sessionId} = await send("Target.attachToTarget", {targetId: target.targetId, flatten: true}, false);
  pageSession = sessionId;
  await send("Network.enable");
  await send("Runtime.enable");
}

async function main() {
  const probe = await fetch(base + "/healthz", {signal: AbortSignal.timeout(10000)});
  assert.equal(probe.status, 200, "O Windows deve alcançar a porta do portal.");
  await attach();
  await until(() => evaluate('document.getElementById("start") && !document.getElementById("start").disabled'));
  const snapshots = [];
  for (const index of [0, 1]) {
    if (index) {
      await evaluate('document.querySelector("#asset").selectedIndex=1; document.querySelector("#asset").dispatchEvent(new Event("change")); true');
    }
    const first = responses.length;
    await evaluate(`document.querySelector("#source").value="automatic";
      document.querySelector("#source").dispatchEvent(new Event("change"));
      document.querySelector("#policy").value="least-latency";
      document.querySelector("#start").click(); true`);
    const playing = await until(() => evaluate(`(() => {
      const video = document.querySelector("video");
      return video.currentTime > .45 && !video.paused ?
        {position_s: video.currentTime, width: video.videoWidth,
         height: video.videoHeight, route: document.querySelector("#route-detail").textContent} : null;
    })()`), 18000);
    const media = responses.slice(first).filter(r => /\/videos\/.+\.(ts|m3u8)$/.test(r.url)).map(row => ({
      path: new URL(row.url).pathname, base: new URL(row.url).origin, status: row.status,
      headers: Object.fromEntries(Object.entries(row.headers).filter(([key]) => /^x-(edge-id|cache-status|request-id)$/i.test(key))
        .map(([key, value]) => [key.toLowerCase(), value])),
    }));
    assert(playing.route.includes("Menor latência"), playing.route);
    assert(media.some(entry => entry.path.endsWith(".ts") && entry.status === 200));
    const used = new Set(media.map(entry => entry.base));
    assert.equal(used.size, 1);
    const selected = media[0].headers["x-edge-id"];
    assert(["edge-01", "edge-02"].includes(selected));
    assert(playing.route.includes(selected === "edge-01" ? "Edge 01" : "Edge 02"));
    assert(media.every(entry => entry.headers["x-edge-id"] === selected &&
      entry.base === (selected === "edge-01" ? "http://127.0.0.1:47181" : "http://127.0.0.1:47182")));
    snapshots.push({kind: index ? "adaptive" : "fixed", source: selected, ...playing, media});
    await evaluate('document.querySelector("#stop").click(); true');
    await pause(250);
  }
  await evaluate('location.hash="#infraestrutura"; true');
  await until(() => evaluate('document.querySelectorAll("#edge-cards article").length === 2'));
  const summary = await evaluate('document.querySelector("#infra-status").textContent');
  const cards = await evaluate('[...document.querySelectorAll("#edge-cards article h2")].map(e=>e.textContent)');
  assert.equal(browserErrors.length, 0, JSON.stringify(browserErrors));
  console.log(JSON.stringify({chrome: await send("Browser.getVersion", {}, false), snapshots, dashboard: {summary, cards}}, null, 2));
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

for (const signal of ["SIGINT", "SIGTERM"]) {
  process.once(signal, () => { void cleanup().finally(() => process.exit(130)); });
}
const deadline = setTimeout(() => { void cleanup().finally(() => process.exit(124)); }, 70000);
main().catch(error => { console.error(error); process.exitCode = 1; }).finally(async () => {
  clearTimeout(deadline);
  await cleanup();
});
