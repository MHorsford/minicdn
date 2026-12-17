
const assert = require("node:assert/strict");
const fs = require("node:fs/promises");

const portal = "http://127.0.0.1:8090/";
const [work, evidence] = process.argv.slice(2);
const playwright = process.env.PORTAL_TEST_PLAYWRIGHT || "playwright";
const { chromium } = require(playwright);

async function snapshot(page) {
  const promise = page.waitForEvent("download");
  await page.locator("#export").click();
  const file = await (await promise).path();
  return JSON.parse(await fs.readFile(file, "utf8"));
}

async function select(page, item, source, quality) {
  await page.goto(portal + "#reproducao");
  await page.waitForFunction(() => document.querySelector("#asset").options.length === 2);
  await page.locator("#asset").selectOption({label:"Sintético " + item});
  await page.locator("#source").selectOption(source);
  if (quality) await page.locator("#quality").selectOption(quality);
  await page.locator("#start").click();
  await page.waitForFunction(() => document.querySelector("video").currentTime > .21);
}

async function browserFlow() {
  const browser = await chromium.launch({headless:true, executablePath:process.env.PORTAL_TEST_CHROME, timeout:18000});
  const allRows = [];
  try {
    const focus = process.env.PORTAL_TEST_FOCUS;
    const sources = focus === "faults" ? [] : ["origin", "edge-01", "edge-02"];
    for (const source of sources) {
      const context = await browser.newContext();
      try {
        const page = await context.newPage();
        page.setDefaultTimeout(17000);
        page.on("pageerror", error => console.error(error));
        for (const mode of ["fixed","adaptive"]) {
          await select(page, mode, source, mode === "adaptive" ? "auto" : undefined);
          await page.waitForFunction(() => document.querySelector("#player-status").textContent.includes("concluída"));
          const data = await snapshot(page);
          assert.equal(data.status, "ended");
          assert.equal(data.incomplete, false);
          assert.equal(data.selection.source_id,source);
          assert.ok(data.summary.startup_ms > 0);
          assert.ok(data.summary.effective_resolution?.height > 0);
          assert.ok(data.summary.avg_played_bitrate_bps > 0);
          assert.equal(data.summary.stall_count, 0);
          const first = Math.min(...data.requests.map(r => r.offset_ms));
          assert.ok(first >= 0 && first < data.summary.startup_ms);
          assert.ok(data.requests.every(r => r.run_id === data.run_id && r.session_id === data.session_id));
          if (source !== "origin") {
            assert.ok(data.requests.some(r => r.cache_status === "MISS" && r.request_id && r.transport === "network"));
            assert.ok(!data.requests.some(r => r.cache_status === "BYPASS"));
          }
          await fs.writeFile(evidence + "/" + source + "-" + mode + ".json", JSON.stringify(data, null, 2) + "\n");
          allRows.push([source, mode, data.summary.startup_ms, data.summary.effective_resolution.height, data.requests.length]);
        }

        if (source === "edge-01") {
          await select(page, "adaptive", source, "360p");
          await page.waitForFunction(() => document.querySelector("#presented").textContent === "360p");
          const pausedAt = await page.locator("video").evaluate(v => {v.pause(); return v.currentTime;});
          await page.waitForTimeout(600);
          const paused = await snapshot(page);
          assert.equal(paused.summary.stall_count, 0);
          assert.ok(pausedAt >= .21);
          await page.locator("video").evaluate(async v => {
            v.currentTime = 2.25;
            await new Promise(ok => v.addEventListener("seeked", ok, {once:true}));
            await v.play();
          });
          await page.locator("#quality").selectOption("480p");
          await page.waitForFunction(() => document.querySelector("#presented").textContent === "480p");
          await page.locator("#stop").click();
          const data = await snapshot(page);
          assert.equal(data.status, "stopped");
          assert.equal(data.incomplete, true);
          assert.ok(data.summary.quality_switches >= 1);
          assert.ok(data.events.some(e => e.type === "paused") && data.events.some(e => e.type === "seeking"));
          assert.equal(data.summary.stall_count,0);
          assert.ok(data.requests.some(r => r.cache_status === "HIT" && r.request_id));
          assert.ok(!data.requests.some(r => ["BYPASS","browser-cache"].includes(r.cache_status ?? r.transport)));
          await fs.writeFile(evidence + "/switch-seek-pause.json", JSON.stringify(data, null, 2) + "\n");
        }
        if (source === "origin") {
          await fs.writeFile(work + "/catalog-state", "down");
          await page.locator("#refresh").click();
          await page.waitForFunction(() => document.querySelector("#catalog-status").textContent.includes("desatualizada"));
          assert.equal(await page.locator("#asset option").count(), 2);
          await fs.writeFile(work + "/catalog-state", "ok");
          await page.locator("#refresh").click();
          await page.waitForFunction(() => document.querySelector("#catalog-status").textContent.includes("2 no catálogo"));
        }
      } finally { await context.close(); }
    }

    const context = await browser.newContext({viewport:{width:390,height:850}});
    try {
      const p = await context.newPage();
      p.setDefaultTimeout(16000);
      await p.route("**/segment00002.ts", async route => {
        if (route.request().url().startsWith("http://127.0.0.1:47080/videos/")) {
          await p.waitForFunction(() => document.querySelector("video").currentTime > 3.5);
          await new Promise(ok => setTimeout(ok, 2300));
          console.log("Segmento 2 liberado depois de esgotar o buffer anterior.");
        }
        await route.continue();
      });
      await select(p, "fixed", "origin");
      await p.waitForFunction(() => document.querySelector("video").currentTime > 4.3);
      await p.locator("#stop").click();
      const stall = await snapshot(p);
      await fs.writeFile(evidence + "/stall.json", JSON.stringify(stall, null, 2) + "\n");
      assert.ok(stall.summary.stall_count >= 1 && stall.summary.stall_seconds >= .3);
      assert.ok(stall.summary.rebuffering_ratio_percent > 0);
      assert.equal(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      await p.locator("a[href='#resultados']").click();
      assert.ok(await p.locator("#resultados").isVisible());
      await p.locator("nav a[href='#streaming']").click();
      await p.getByRole("link", {name:"Player e controles"}).click();
      await p.unroute("**/segment00002.ts");
      await p.route("http://127.0.0.1:47080/videos/**/index.m3u8", route =>
        route.fulfill({status:503, headers:{"Access-Control-Allow-Origin":"http://127.0.0.1:8090"}}));
      await p.locator("#start").click();
      await p.waitForFunction(() => document.querySelector("#player-status").textContent.includes("Falha"));
      const error = await snapshot(p);
      assert.equal(error.status,"error");
      assert.equal(error.incomplete,true);
      assert.equal(error.summary.startup_ms,null);
      assert.equal(error.summary.stall_count,null);
      assert.ok(error.requests.some(r => r.status===503 && r.error));
      await fs.writeFile(evidence+"/error.json",JSON.stringify(error,null,2)+"\n");
      await p.unroute("http://127.0.0.1:47080/videos/**/index.m3u8");
      await select(p, "adaptive", "origin", "auto");
      await p.waitForFunction(() => document.querySelector("#bitrate").textContent !== "—");
      await p.locator("#stop").click();
      const abr = await snapshot(p);
      assert.ok(abr.summary.abr_estimate_bps > 0);
      assert.ok(abr.summary.avg_played_bitrate_bps > 0);
      await fs.writeFile(evidence+"/abr-estimate.json",JSON.stringify(abr,null,2)+"\n");

      await p.addInitScript(() => {
        HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException("Política de teste", "NotAllowedError"));
      });
      await p.reload();
      await p.waitForFunction(() => document.querySelector("#asset").options.length === 2);
      await p.locator("#start").click();
      await p.waitForFunction(() => document.querySelector("#player-status").textContent.includes("bloqueou"));
      const blocked = await snapshot(p);
      assert.equal(blocked.status,"autoplay-blocked");
      assert.equal(blocked.summary.startup_ms,null);
      assert.equal(blocked.summary.stall_count,null);
      await fs.writeFile(evidence+"/autoplay.json",JSON.stringify(blocked,null,2)+"\n");

    } finally { await context.close(); }
    console.log(JSON.stringify({chrome:browser.version(), sessions:allRows}));
  } finally { await browser.close(); }
}

browserFlow().catch(error => { console.error(error); process.exitCode=1; });
