const assert = require("node:assert/strict");
const fs = require("node:fs");

async function testBrowser() {
  const config = JSON.parse(fs.readFileSync(0, "utf8"));
  const { chromium } = require(config.playwright || "playwright");
  const manager = new URL(config.manager);
  const master = new URL(config.master);
  assert.equal(manager.hostname, "127.0.0.1");
  assert.equal(master.hostname, "127.0.0.1");
  assert.match(master.pathname, /^\/videos\/[a-f0-9]{32}\/[a-f0-9]{32}\/master\.m3u8$/);
  const browser = await chromium.launch({ executablePath: config.chrome, headless: true, timeout: 20000 });
  let context;
  try {
    context = await browser.newContext({
      httpCredentials: { username: "admin", password: config.password, origin: manager.origin },
    });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    const fragments = [];
    page.on("response", response => {
      const url = new URL(response.url());
      if (url.origin === master.origin && url.pathname.endsWith(".ts") && response.ok()) {
        fragments.push(url.pathname.split("/").slice(-2).join("/"));
      }
    });
    await page.goto(manager.href, {waitUntil: "domcontentloaded"});
    await page.locator('select[name="stream_type"]').selectOption("adaptive");
    await page.evaluate(masterURL => {
      if (!window.Hls?.isSupported()) throw new Error("MSE indisponível");
      const video = document.querySelector("video");
      video.closest("section").hidden = false;
      video.muted = true;
      const hls = new Hls({startLevel: 0, enableWorker: false, maxBufferLength: 3, maxMaxBufferLength: 4});
      window.abrTest = {hls, video, fatal: []};
      hls.on(Hls.Events.ERROR, (_event, data) => {
        if (data.fatal) window.abrTest.fatal.push(data.details);
      });
      hls.on(Hls.Events.MANIFEST_PARSED, () => { hls.currentLevel = 0; });
      hls.attachMedia(video);
      hls.loadSource(masterURL);
    }, master.href);
    await page.waitForFunction(() => window.abrTest.video.readyState >= 2);
    await page.evaluate(() => window.abrTest.video.play());
    await page.waitForFunction(() => window.abrTest.video.videoWidth === 640 &&
      window.abrTest.video.currentTime > 0.2);
    const initial = await page.evaluate(() => [window.abrTest.video.videoWidth, window.abrTest.video.currentTime]);
    await page.evaluate(() => {
      const {hls, video} = window.abrTest;
      hls.currentLevel = 1;
      video.currentTime = 3.1;
    });
    await page.waitForFunction(() => window.abrTest.video.videoHeight === 480 &&
      Math.abs(window.abrTest.video.videoWidth - 852) <= 2 &&
      window.abrTest.video.currentTime > 3.35);
    const switched = await page.evaluate(() => {
      const {hls, video, fatal} = window.abrTest;
      const result = {width: video.videoWidth, time: video.currentTime, hls: Hls.version, fatal};
      hls.destroy();
      video.pause();
      return result;
    });
    assert.deepEqual(switched.fatal, []);
    assert.ok(fragments.some(path => path.startsWith("360p/")));
    assert.ok(fragments.some(path => path.startsWith("480p/")));
    console.log(JSON.stringify({ chrome: browser.version(), initial, switched, fragments }));
  } finally {
    try {
      await context?.close();
    } finally {
      await browser.close();
    }
  }
}

testBrowser().catch(error => { console.error(error); process.exitCode = 1; });
