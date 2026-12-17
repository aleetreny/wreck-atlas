// Post-deployment checks. Only contact the public chart. No authenticated session.
const { chromium } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const url = "https://aleetreny.github.io/wreck-atlas/";
const root = path.resolve(__dirname, "../dist");

(async () => {
  const browser = await chromium.launch({channel: "chrome", args: ["--enable-gpu"]});
  try {
    const p = await browser.newPage({reducedMotion: "reduce", viewport: {width: 1440, height: 900}});
    const errors = [];
    p.on("pageerror", e => errors.push(e.message));
    p.on("response", r => { if (r.status() >= 400) errors.push([r.status(), r.url()]); });
    await p.route(/^https?:/, r => {
      if (r.request().url().startsWith(url)) return r.continue();
      errors.push(r.request().url());
      return r.abort();
    });
    await p.context().grantPermissions(["clipboard-read", "clipboard-write"], { origin: new URL(url).origin });
    const goto = async hash => {
      await p.goto("about:blank");
      await p.goto(url + hash, {waitUntil: "load", timeout: 60000});
      await p.waitForFunction(() => window.WAAtlas?.N === 76370);
    };
    const visible = selector => p.locator(selector).first().waitFor({state:"visible", timeout:45000});
    await goto("#cite");
    await visible("#about-cite");
    await p.locator(".about .cite-actions button").last().click();
    const doi = "https://doi.org/10.5281/zenodo.25254271";
    await p.waitForFunction(async doi => (await navigator.clipboard.readText()).includes(doi), doi);
    for (const asset of ["index.html", "CITATION.cff", "cite/core.ris", "cite/atlas.ris", "cite/core.bib",
        "cite/atlas.bib", "js/atlas.js", "css/atlas.css", "assets/chart.jpg", "data/meta.js", "data/plates/bed0.js"]) {
      const res = await p.request.get(url + asset);
      assert.equal(res.status(), 200, asset);
      assert.ok((await res.body()).equals(fs.readFileSync(path.join(root, asset))), asset);
    }
    console.log("Citations, clipboard and live asset bytes OK");
    await goto("#w=gw_ce321f997ea6ccf3966d");
    await visible(".voyage-chart.printed");
    await visible(".fig-depth canvas");
    await visible(".fig-estimate canvas");
    assert.match(await p.locator(".panel-body").innerText(), /Southampton to New York/);
    await p.locator(".cite-actions button").first().click();
    await p.waitForFunction(async () => (await navigator.clipboard.readText()) === location.href);
    console.log("Charted record, water column, regional model and voyage OK");
    await p.setViewportSize({width:390, height:844});
    await goto("#w=gw_f25cc5b62261b9f0824d");
    await visible(".rec-file");
    assert.equal(await p.evaluate(() => WAAtlas.state.selected), -1);
    assert.match(await p.locator(".panel-body").innerText(), /Lost in 1799/);
    assert.match(await p.locator(".panel-body").innerText(), /CC BY-SA 4\.0/);
    console.log("Unmapped archive record and share-alike credit OK");
    await goto("#w=gw_599f571e6c9bc6d1cb3e");
    await visible(".survey .profile");
    await visible(".survey .surface");
    await p.locator(".survey .linklike").filter({hasText:"north to south"}).click();
    await p.waitForFunction(() => /north to south$/.test(document.querySelector(".survey-slice-head span").textContent));
    assert.deepEqual(errors, []);
    console.log("Seabed relief and both profiles OK");
  } finally {
    await browser.close();
  }
})().catch(e => { console.error(e); process.exitCode = 1; });
