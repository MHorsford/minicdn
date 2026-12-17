const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function testBrowser() {
  const origin = new URL(process.env.MINICDN_BROWSER_URL);
  assert.ok(["127.0.0.1", "localhost"].includes(origin.hostname));
  const browser = await chromium.launch({ executablePath: process.env.MINICDN_BROWSER_PROGRAM, headless: true });
  try {
    const context = await browser.newContext({
      httpCredentials: {
        username: process.env.MINICDN_BROWSER_USER,
        password: process.env.MINICDN_BROWSER_PASSWORD,
      },
      permissions: ["clipboard-read", "clipboard-write"],
    });
    const page = await context.newPage();
    const forceMSE = process.env.MINICDN_BROWSER_FORCE_MSE === "1";
    if (forceMSE) {
      await page.addInitScript(() => {
        const canPlayType = HTMLMediaElement.prototype.canPlayType;
        HTMLMediaElement.prototype.canPlayType = function (type) {
          return type === "application/vnd.apple.mpegurl" ? "" : canPlayType.call(this, type);
        };
      });
    }
    const errors = [];
    const delivered = new Set();
    page.on("pageerror", error => errors.push(error.message));
    page.on("response", response => {
      const url = new URL(response.url());
      if (response.ok() && url.origin !== origin.origin &&
          url.pathname.startsWith("/videos/") && ["127.0.0.1", "localhost"].includes(url.hostname)) {
        delivered.add(url.pathname.split("/").at(-1));
      }
    });
    const response = await page.goto(origin.href);
    assert.equal(response.status(), 200, "Painel autenticado");
    const title = "Navegador sintético " + Date.now();
    await page.getByLabel("Título").fill(title);
    await page.getByLabel("Arquivo MP4").setInputFiles(process.argv[2]);
    const accepted = page.waitForResponse(item =>
      new URL(item.url()).pathname === "/api/media" && item.request().method() === "POST");
    await page.getByRole("button", {name: "Enviar e converter"}).click();
    assert.equal((await accepted).status(), 202, "Upload multipart real pelo formulário");
    const card = page.getByRole("article").filter({hasText: title});
    await card.getByText(/Publicado/).waitFor({timeout: 45000});
    const hls = await card.getByRole("textbox", {name: "URL HLS de " + title}).inputValue();
    await card.getByRole("button", {name: "Copiar URL"}).click();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), hls);
    await card.getByRole("button", {name: "Abrir player"}).click();
    await page.waitForFunction(() => document.querySelector("video").readyState >= 2);
    await page.locator("video").evaluate(video => video.play());
    await page.waitForFunction(() => {
      const video = document.querySelector("video");
      const frames = video.getVideoPlaybackQuality().totalVideoFrames;
      return video.currentTime >= 2 && frames > 0 && video.videoWidth > 0;
    }, undefined, {timeout: 15000});
    const media = await page.locator("video").evaluate(video => ({
      currentTime: video.currentTime,
      frames: video.getVideoPlaybackQuality().totalVideoFrames,
      width: video.videoWidth,
      height: video.videoHeight,
      hlsJs: window.Hls?.version,
      usingMSE: video.currentSrc.startsWith("blob:"),
    }));
    if (forceMSE) assert.equal(media.usingMSE, true, "O player usou a rota MSE de HLS.js");
    assert.ok(delivered.has("index.m3u8") && [...delivered].some(name => name.endsWith(".ts")));
    assert.deepEqual(errors, []);
    page.once("dialog", dialog => dialog.dismiss());
    await card.getByRole("button", {name: "Remover"}).click();
    assert.equal(await card.count(), 1);
    page.once("dialog", dialog => dialog.accept());
    await card.getByRole("button", {name: "Remover"}).click();
    await card.waitFor({state: "detached"});
    console.log("O06/O11 PASSOU · Chrome " + browser.version() + " · upload multipart, "
      + "estado publicado, URL copiada, reprodução e exclusão confirmada pela interface.");
    console.log(JSON.stringify({...media, delivered: [...delivered].sort()}));
  } finally {
    await browser.close();
  }
}

testBrowser().catch(error => { console.error(error); process.exitCode = 1; });
