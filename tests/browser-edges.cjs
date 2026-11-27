const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function main() {
  const [fixture, ...manifests] = process.argv.slice(2);
  assert.equal(manifests.length, 4);
  for (const url of [fixture, ...manifests]) {
    assert.equal(new URL(url).hostname, "127.0.0.1");
  }
  const browser = await chromium.launch({ executablePath: process.env.MINICDN_BROWSER_PROGRAM });
  try {
    for (let i = 0; i < manifests.length; i++) {
      const page = await browser.newPage();
      try {
        const requests = [];
        page.on("response", response => {
          if (response.ok() && new URL(response.url()).pathname.startsWith("/videos/")) {
            requests.push([new URL(response.url()).host, response.headers()["x-edge-id"] || "origin"]);
          }
        });
        await page.goto(new URL("/player-test.html", fixture).href, { timeout: 15000 });
        await page.evaluate(source => {
          const video = document.querySelector("video");
          if (!window.Hls?.isSupported()) throw new Error("MSE/HLS.js indisponível");
          const hls = new Hls();
          hls.on(Hls.Events.ERROR, (_, detail) => {
            if (detail.fatal) video.dataset.error = detail.details;
          });
          hls.attachMedia(video);
          hls.loadSource(source);
        }, manifests[i]);
        const video = page.locator("video");
        try {
          await page.waitForFunction(() => {
            const el = document.querySelector("video");
            return el.dataset.error || el.readyState >= 2;
          }, null, { timeout: 30000 });
          assert.equal(await video.getAttribute("data-error"), null);
          await video.evaluate(el => el.play());
          await page.waitForFunction(() => {
            const el = document.querySelector("video");
            return el.currentTime >= 1 && el.getVideoPlaybackQuality().totalVideoFrames > 0;
          }, null, { timeout: 20000 });
        } catch (error) {
          const state = await video.evaluate(el => ({
            readyState: el.readyState, paused: el.paused, time: el.currentTime,
            buffered: el.buffered.length, error: el.dataset.error || el.error?.message,
          }));
          console.error("Estado do player", i, state);
          throw error;
        }
        const frames = await page.locator("video").evaluate(video => video.getVideoPlaybackQuality().totalVideoFrames);
        assert.ok(requests.length >= 2);
        assert.ok(requests.every(([host]) => host === new URL(manifests[i]).host));
        console.log(JSON.stringify({ browser: browser.version(), route: ["direct", "without-cache", "edge-01", "edge-02"][i],
          frames, hls_requests: requests.length, node: requests[0][1] }));
      } finally {
        await page.close();
      }
    }
  } finally {
    await browser.close();
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
