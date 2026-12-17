// Run with a local installation of Playwright and either Chromium or WebKit.
const assert = require("node:assert/strict");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium, webkit } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const chart = pathToFileURL(path.resolve(__dirname, "../web/index.html")).href;
const site = "https://aleetreny.github.io/wreck-atlas/";

async function visit(browser, width) {
  const page = await browser.newPage({
    viewport: { width, height: width > 760 ? 900 : 844 },
    hasTouch: width < 760,
    isMobile: width < 760,
    reducedMotion: "reduce",
  });
  const errors = [];
  const failures = [];
  const files = new Set();
  page.setDefaultTimeout(90000);
  page.on("pageerror", e => errors.push(e.message));
  page.on("response", r => {
    if (r.status() >= 400) errors.push(r.status() + " " + r.url());
  });
  page.on("requestfailed", req => {
    const reason = req.failure()?.errorText || "request failed";
    if (!/cancelled|aborted/i.test(reason)) failures.push(reason + " " + req.url());
  });
  page.on("request", req => {
    if (!/^https?:/.test(req.url())) return;
    if (!req.url().startsWith(site + "data/") || req.method() !== "GET") errors.push(req.url());
    files.add(req.url().slice(site.length));
  });
  async function open(hash, selector) {
    await page.goto("about:blank");
    await page.goto(chart + hash, { waitUntil: "load" });
    await page.waitForFunction(() => window.WAAtlas?.N === 76370 || document.querySelector(".load-error"));
    assert.equal(await page.locator(".load-error").count(), 0, errors.join("\n") || "Chart did not load");
    await page.locator(selector).first().waitFor({ state: "visible" });
  }

  try {
    await open("#cite", "#about-cite");
    assert.equal(await page.locator(".about a[download]").count(), 4);
    assert.match(await page.locator(".about").innerText(), /10\.5281\/zenodo\.25254271/);
    await open("#w=gw_ce321f997ea6ccf3966d", ".voyage-chart.printed");
    await page.locator(".fig-estimate canvas").first().waitFor();
    assert.match(await page.locator(".panel-body").innerText(), /Southampton to New York/);
    await open("#w=gw_f25cc5b62261b9f0824d", ".rec-file");
    assert.equal(await page.evaluate(() => WAAtlas.state.selected), -1);
    const record = await page.locator(".panel-body").innerText();
    assert.match(record, /Lost in 1799/);
    assert.match(record, /CC BY-SA 4\.0/);
    await open("#w=gw_599f571e6c9bc6d1cb3e", ".survey .profile");
    await page.locator(".survey .surface").first().waitFor();
    await page.locator(".survey .linklike").filter({hasText:"north to south"}).click();
    await page.waitForFunction(() => /north to south$/.test(document.querySelector(".survey-slice-head span").textContent));
    for (const prefix of ["data/coast/p", "data/plates/bed", "data/details/d", "data/plates/sapage", "data/sea/cells"]) {
      assert.ok([...files].some(file => file.startsWith(prefix)), prefix);
    }
    assert.deepEqual(errors, []);
    console.log(width + "px · citations, chart, voyage, document, survey and credits passed");
  } catch (error) {
    console.error(width + "px", page.url(), [...errors, ...failures]);
    throw error;
  } finally {
    await page.close();
  }
}

(async () => {
  const useWebKit = process.argv[2] === "webkit";
  const browser = useWebKit
    ? await webkit.launch({ executablePath: process.env.WEBKIT_PATH })
    : await chromium.launch({ channel: process.env.CHROME_CHANNEL, args: ["--enable-gpu"] });
  try {
    for (const width of [1440, 390]) await visit(browser, width);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
