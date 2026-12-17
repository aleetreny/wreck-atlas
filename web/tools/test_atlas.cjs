// Regression checks for the world atlas. Run from the repository root:
//   PLAYWRIGHT_PATH=… node web/tools/test_atlas.cjs ch        (Chrome)
//   PLAYWRIGHT_PATH=… WEBKIT_PATH=… node web/tools/test_atlas.cjs wk   (WebKit)
// An optional width runs one layout only; SHOTS=<dir> keeps a screenshot of every step.
const { chromium, webkit } = require(process.env.PLAYWRIGHT_PATH || "playwright");
const url = require("node:url").pathToFileURL(process.cwd() + (process.env.PAGES ? "/web/dist" : "/web") + "/index.html").href;
const assert = require("node:assert");

(async () => {
  const engine = process.argv[2] === "wk" ? webkit : chromium;
  const b = await engine.launch(
    engine === webkit ? { executablePath: process.env.WEBKIT_PATH } : { channel: "chrome", args: ["--enable-gpu"] },
  );
  try {
    for (const width of process.argv[3] ? [+process.argv[3]] : [1440, 390]) {
      const mobile = width < 760;
      const p = await b.newPage({
        viewport: { width, height: mobile ? 844 : 900 },
        hasTouch: mobile,
        isMobile: mobile,
        deviceScaleFactor: 2,
        reducedMotion: "reduce",
      });
      p.setDefaultTimeout(15000);
      const errors = [];
      p.on("pageerror", (e) => { errors.push(String(e)); console.error(e); });
      p.on("console", (m) => {
        if (m.type() === "error" || m.type() === "warning") console.log(m.text().slice(0, 200));
        if (m.type() === "error") errors.push(m.text());
      });
      // offline: nothing may leave the page unless a reader asks for a link
      await p.route(/^https?:/, (r) => { errors.push(r.request().url()); return r.abort(); });
      const $ = (s) => p.locator(s).first();
      const click = async (s) => { if (mobile) await $(s).tap(); else await $(s).click(); };
      const txt = (s) => $(s).textContent();
      const wait = (s) => $(s).waitFor();
      const body = () => p.evaluate(() => document.querySelector(".panel-body").innerText);
      const num = (s) => parseInt(String(s).replaceAll(",", ""), 10);
      const shot = async (s) => {
        await p.waitForTimeout(250);
        const issue = await p.evaluate(() =>
          [...document.querySelectorAll(".panel-body,.panel-head,.title-links,.legend-body,dialog")]
            .filter((n) => n.clientWidth && n.scrollWidth > n.clientWidth + 3)
            .map((n) => [n.className, n.scrollWidth, n.clientWidth]),
        );
        assert.deepStrictEqual(issue, [], s);
        if (process.env.SHOTS) await p.screenshot({ path: process.env.SHOTS + "/" + engine.name() + width + "-" + s + ".png", scale: "css" });
      };
      const settle = () => p.waitForFunction(() => {
        const A = window.WAAtlas;
        return A && !A.state.anim && A.frameOnce() >= 0;
      });
      const panelIs = (mode) => p.waitForFunction((m) => window.WAAtlas.state.panel.open && document.getElementById("panel").dataset.mode === m, mode);
      const closePanel = async () => { if (await p.evaluate(() => window.WAAtlas.state.panel.open)) { await click("#panelClose"); await p.waitForFunction(() => !window.WAAtlas.state.panel.open); } };
      const openLegend = async () => { if (mobile) { await click("[data-panel=legend]"); await panelIs("legend"); } };
      const layer = async (n) => {
        await openLegend();
        await click(`#floorChoice [data-n="${n}"]`);
        await p.waitForFunction((n) => window.WAAtlas.state.layer === n, n);
        if (mobile) await p.waitForFunction(() => !window.WAAtlas.state.panel.open);
      };

      await p.goto(url);
      await p.waitForFunction(() => window.WAAtlas && document.documentElement.classList.contains("ready"));
      await settle();
      await shot("home");

      /* the opening view: plain, quick, nothing from the archive yet */
      assert.equal(await p.evaluate(() => performance.getEntriesByType("resource").filter((e) => /\/data\/(plates|sea)\//.test(e.name) && !/sea\/index\.js$/.test(e.name)).length), 0);
      assert.equal(await p.evaluate(() => "stories" in window.WAAtlas || !!document.querySelector(".ptab, [data-panel=stories], [data-panel=explore], #sourcesLink, dialog")), false);
      assert((await txt("#subtitle")).includes("76,370") || mobile);
      // one way in for help: "How to read this chart" (the dock also holds the legend)
      assert.equal(await p.locator(mobile ? ".dock .dk" : ".title-links .tl").count(), mobile ? 2 : 1);
      assert.equal(await p.locator("#floorChoice .fl").count(), 4);
      assert.deepStrictEqual(await p.evaluate(() => [...document.querySelectorAll("#floorChoice .fl .lbl")].map((n) => n.textContent)), ["Depth", "Surveyed", "Wrecks per area", "Undiscovered"]);

      /* fluidity: one whole frame, drawn and waited for, at home and with every engraving of the sea */
      const frames = {};
      for (const n of [0, 1, 2, 3, 4]) {
        await p.evaluate((n) => window.WAAtlas.setLayer(n), n);
        await p.waitForTimeout(n === 1 || n === 2 ? 2500 : 800);
        frames[n] = await p.evaluate(() => {
          const t = [];
          for (let k = 0; k < 9; k++) t.push(window.WAAtlas.frameOnce());
          return t.sort((a, c) => a - c)[4];
        });
      }
      console.log(engine.name(), width, "median frame ms by layer", JSON.stringify(Object.fromEntries(Object.entries(frames).map(([k, v]) => [k, +v.toFixed(1)]))));
      for (const v of Object.values(frames)) assert(v < 80, "frame time " + v);
      await p.evaluate(() => window.WAAtlas.setLayer(0));

      /* beneath the water: four engravings from the legend, one at a time, each told in plain words */
      for (const n of [1, 2, 3, 4]) {
        await layer(n);
        await openLegend();
        const cap = await txt("#floorCap");
        assert(cap.length > 40, "caption " + n);
        assert(n !== 2 || /not depth or danger/.test(cap), cap);
        assert(n !== 3 || (/counted over about [\d,]+ km/.test(cap) && /not how dangerous/.test(cap)), cap);
        assert(n !== 4 || (/never been found/.test(cap) && /cannot point to any single wreck/.test(cap)), cap);
        assert.equal(await $("#floorKey").isVisible(), true);
        assert.equal(await $("#depthRange").isVisible(), n === 1);
        await shot("layer" + n);
        if (mobile) await closePanel();
      }
      // a second press leaves the sea plain
      await openLegend();
      await click('#floorChoice [data-n="4"]');
      await p.waitForFunction(() => window.WAAtlas.state.layer === 0);
      if (mobile) await closePanel();

      /* the years of loss: the count answers while the pointer moves, not after */
      const shownNow = () => p.evaluate(() => { const A = window.WAAtlas; let n = 0; for (let i = 0; i < A.N; i++) if (A.passes(i)) n++; return n; });
      await openLegend();
      assert(/^All years · 76,370 wrecks$/.test(await txt("#periodOut")), await txt("#periodOut"));
      assert(/18,495 wrecks whose year is known/.test(await txt("#periodNote")));
      /* eight kinds in two even columns; "Unknown" holds both the untyped and the unnamed wrecks */
      const kinds = await p.evaluate(() => [...document.querySelectorAll("#legendGrid .lg")].map((b) => {
        const r = b.getBoundingClientRect();
        return { k: b.dataset.k, t: b.querySelector(".lbl").textContent, x: Math.round(r.left) };
      }));
      assert.equal(kinds.length, 8, JSON.stringify(kinds));
      assert.equal(kinds.filter((q) => q.x === kinds[0].x).length, 4, JSON.stringify(kinds));
      const unk = kinds.find((q) => q.k === "unknown");
      assert(/^Unknown60,641\(no name or type\)$/.test(unk.t), unk.t);
      await click('#legendGrid .lg[data-k="unknown"]');
      await p.waitForFunction(() => /^All years · 15,729 wrecks$/.test(document.getElementById("periodOut").textContent));
      assert.equal(await shownNow(), 15729);
      assert.equal(await p.evaluate(() => window.WAAtlas.filter().unnamed), false);
      await click('#legendGrid .lg[data-k="unknown"]');
      await p.waitForFunction(() => /^All years · 76,370 wrecks$/.test(document.getElementById("periodOut").textContent));
      if (!mobile) {
        const hb = await $("#yearRule .rr-h1").boundingBox();
        await p.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
        await p.mouse.down();
        const seen = [];
        for (let k = 1; k <= 6; k++) {
          await p.mouse.move(hb.x + hb.width / 2 - k * 22, hb.y + hb.height / 2);
          await p.waitForTimeout(40);
          seen.push(await txt("#periodOut"));
        }
        // still pressed: the legend has already followed every step
        assert(new Set(seen).size >= 4 && seen.every((x) => /^Up to \d{4} · [\d,]+ dated wrecks$/.test(x)), JSON.stringify(seen));
        await p.mouse.up();
      } else {
        await $("#yearRule .rr-h1").focus();
        for (let k = 0; k < 4; k++) await p.keyboard.press("PageDown");
      }
      await p.waitForFunction(() => /^Up to/.test(document.getElementById("periodOut").textContent));
      const per = await txt("#periodOut");
      const inPeriod = await shownNow();
      assert(/^Up to \d{4} · [\d,]+ dated wrecks$/.test(per) && per.includes(inPeriod.toLocaleString("en-US")), per + " " + inPeriod);
      await shot("years");
      await $("#yearRule .rr-h1").focus();
      await p.keyboard.press("End");
      await p.waitForFunction(() => /^All years/.test(document.getElementById("periodOut").textContent));
      if (mobile) await closePanel();

      /* the depth rule keeps only wrecks recorded within it, and only while depth is shown */
      await layer(1);
      await openLegend();
      assert((await txt("#depthOut")).includes("30,157 wrecks have a known depth"));
      await $("#depthRule .rr-h1").focus();
      for (let k = 0; k < 10; k++) await p.keyboard.press("PageDown");
      await $("#depthRule .rr-h0").focus();
      for (let k = 0; k < 4; k++) await p.keyboard.press("PageUp");
      // the legend answers on the next frame; wait until it tells the count the chart shows
      await p.waitForFunction(() => {
        const A = window.WAAtlas, f = A.filter().depth, out = document.getElementById("depthOut").textContent;
        if (!f || f[0] < 20) return false;
        let n = 0;
        for (let i = 0; i < A.N; i++) if (A.passes(i)) n++;
        return out.includes(n.toLocaleString("en-US") + " wrecks") && out.startsWith(f[0].toLocaleString("en-US") + " –");
      });
      const counted = await p.evaluate(() => {
        const A = window.WAAtlas;
        let n = 0;
        for (let i = 0; i < A.N; i++) if (A.passes(i)) n++;
        return { n, out: document.getElementById("depthOut").textContent, period: document.getElementById("periodOut").textContent, depth: A.filter().depth };
      });
      assert(counted.n > 1000 && counted.depth && counted.out.includes(counted.n.toLocaleString("en-US")) && counted.period.includes(counted.n.toLocaleString("en-US")), JSON.stringify(counted));
      await shot("depthRange");
      await p.evaluate(() => window.WAAtlas.setLayer(2));
      assert.equal(await p.evaluate(() => window.WAAtlas.filter().depth), null);
      await p.evaluate(() => window.WAAtlas.setLayer(1));
      await $("#depthRule .rr-h0").focus();
      await p.keyboard.press("Home");
      await $("#depthRule .rr-h1").focus();
      await p.keyboard.press("End");
      await p.waitForFunction(() => /30,157 wrecks have a known depth/.test(document.getElementById("depthOut").textContent));
      // with a way of showing the sea chosen, a touch on the water reads that spot
      await p.evaluate(() => window.WAAtlas.setLayer(2));
      if (mobile) await closePanel();

      /* a reading of the sea, by a touch on open water (at world scale a finger finds a wreck almost anywhere) */
      await p.evaluate(() => {
        const s = Math.sin((6 * Math.PI) / 180);
        window.WAAtlas.flyTo({ cx: (-28 + 180) / 360, cy: 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI), z: 4.6 }, 0);
      });
      await settle();
      const spot = await p.evaluate(() => {
        const A = window.WAAtlas, r = document.getElementById("map").getBoundingClientRect();
        // open ocean, far from any coast, where nothing of the furniture lies over the chart
        for (const [lon, lat] of [[-28, 6], [-30, 8], [-26, 4], [-32, 10], [-24, 2], [-30, 3], [-26, 9], [-33, 6], [-23, 7]]) {
          const [x, y] = A.screenOf(lon, lat);
          if (x < 10 || y < 10 || x > r.width - 10 || y > r.height * (innerWidth < 760 ? 0.55 : 0.92)) continue;
          const top = document.elementFromPoint(x + r.x, y + r.y);
          if (top && top.closest("#map") && A.hitTest(x, y, 14) < 0) return [x + r.x, y + r.y];
        }
        return null;
      });
      assert(spot, "no open water in view");
      if (mobile) await p.touchscreen.tap(...spot); else await p.mouse.click(...spot);
      await panelIs("sea");
      await p.waitForFunction(() => /A statistical model estimates about/.test(document.querySelector(".panel-body").innerText) && /The seabed here is about [\d,]+ m deep/.test(document.querySelector(".panel-body").innerText));
      let t = await body();
      assert(/This spot in the sea/i.test(t) && /\bWrecks within 10 km/.test(t) && /cannot say where any of them lie/.test(t) && /None of these figures says that a place is dangerous/.test(t), t);
      for (const f of [".fig-depth", ".fig-rose", ".fig-estimate"]) assert.equal(await p.locator(".panel-body " + f + " canvas").count(), 1, f);
      await shot("seaOpen");

      /* a reading where wrecks crowd the water: a neighbour opens, and the way back leads to the spot */
      await p.evaluate(() => window.WAAtlas.readSeaAt(-5.05, 50.1));
      await panelIs("sea");
      await p.waitForFunction(() => /[\d,]+ wrecks lie within 10 km/.test(document.querySelector(".panel-body").innerText));
      await shot("seaCrowded");
      await click(".near-names .linklike");
      await panelIs("record");
      await click("button.rec-back");
      await panelIs("sea");
      assert(/This spot in the sea/i.test(await body()));
      await p.evaluate(() => window.WAAtlas.setLayer(0));
      await closePanel();

      /* the finder: a vessel; a whole record on one page, its voyage, its sea and the vessel drawn to scale */
      await $("#finder").fill("RMS Titanic");
      await wait("#finderList li");
      await p.keyboard.press("Enter");
      await panelIs("record");
      await wait(".voyage-chart.printed");
      // The survey tile and the regional estimates arrive independently.
      await wait(".fig-depth canvas");
      await wait(".fig-survey canvas");
      await wait(".fig-length canvas");
      await p.waitForFunction(() => /A statistical model estimates about/.test(document.querySelector(".panel-body").innerText));
      t = await body();
      assert(/Lost on April 15, 1912/.test(t) && /Sailing from Southampton to New York\./.test(t) && /The course actually sailed is not recorded/.test(t) && /UK Hydrographic Office, 54309/.test(t), t.slice(0, 600));
      assert(/The records give no depth; the seabed here is about [\d,]+ m deep/.test(t) && /Other wrecks within 10 km/.test(t) && /The vessel/.test(t) && /259\.7 m/.test(t), t);
      // nothing sends the reader away to learn more about this wreck
      assert(!/Read the sea around it|List them|archive file/.test(t), t);
      assert(t.includes("Copy record link") && t.includes("Copy citation"));
      for (const f of [".fig-history", ".fig-depth", ".fig-survey", ".fig-rose", ".fig-estimate", ".fig-length"]) assert.equal(await p.locator(".panel-body " + f + " canvas").count(), 1, f);
      await shot("record");
      const before = await p.evaluate(() => window.WAAtlas.state.view.z);
      await click(".voyage-key .linklike");
      await p.waitForFunction((z) => window.WAAtlas.state.view.z < z - 0.5, before);
      await settle();
      await shot("voyage");
      await closePanel();

      /* a port, from the finder: every wreck that sailed from it or for it */
      await $("#finder").fill("Southampton");
      await wait("#finderList .f-port");
      assert(/port · [\d,]+ ships/.test(await txt("#finderList .f-port")));
      await click("#finderList .f-port");
      await panelIs("list");
      t = await body();
      assert(/A port in the United Kingdom/.test(t) && /had sailed from this port or were heading for it/.test(t), t.slice(0, 300));
      const shown = await shownNow();
      assert(t.includes(shown.toLocaleString("en-US") + " are on the map"), shown + " " + t.slice(0, 300));
      await click('.ink-opt:has-text("Leaving here")');
      await click('.ink-opt:has-text("Most details first")');
      await shot("portList");
      await click(".entry:not(:has(.e-file))");
      await panelIs("record");
      await click("button.rec-back");
      await panelIs("list");
      assert(await p.locator(".entry.last-read").count());

      /* ports of one name are told apart; words of the stories open a list; files open without moving the chart */
      await $("#finder").fill("sydney");
      await p.waitForFunction(() => document.querySelectorAll("#finderList .f-port").length >= 2);
      t = await txt("#finderList");
      assert(/port, Australia/.test(t) && /port, Canada/.test(t), t);
      assert.equal(await p.evaluate(() => WAAtlas.archive().portById(null, "Sydney").id), null);
      // A name with many matches must remain browsable beyond the short list.
      await $("#finder").fill("Mary");
      await wait("#finderList .f-names");
      const count = await p.evaluate(() => WAAtlas.archive().search("mary", 7).nNames);
      assert(count > 1000);
      assert((await txt("#finderList .f-names")).includes(count.toLocaleString("en-US") + " ships with a name like this"));
      await click("#finderList .f-names");
      await panelIs("list");
      await wait(".pager");
      assert((await txt(".list-lede")).includes(count.toLocaleString("en-US") + " wrecks have a name like this"));
      await click(".pager button:last-child");
      assert((await txt(".pager")).includes("26–50"));
      await click(".entry");
      await wait(".rec-id");
      assert(/mary/i.test(await txt(".rec-name")));
      await closePanel();
      // A nameless, unlocated file can still be found by its catalogue identifier.
      const fileId = await p.evaluate(() => {
        const a = WAAtlas.archive();
        return a.rows().find((r, i) => i >= WAAtlas.N && !r[9] && !r[2] && !r[3] && !r[4] && !a.has(i, "text"))[12];
      });
      await $("#finder").fill(fileId);
      await wait("#finderList .fk");
      await p.keyboard.press("Enter");
      await panelIs("document");
      await wait(".rec-id");
      assert.equal(await txt(".rec-id"), fileId);
      assert(/Unnamed wreck/.test(await txt(".rec-name")) && /Not on the map, because the sources/.test(await body()));
      await closePanel();
      await $("#finder").fill("iceberg");
      await wait("#finderList .f-text");
      assert(/Find “iceberg” in the stories/.test(await txt("#finderList .f-text")));
      await click("#finderList .f-text");
      await panelIs("list");
      await p.waitForFunction(() => document.querySelectorAll(".entry").length > 0);
      t = await body();
      assert(/have these words in their stories/.test(t) && /iceberg/i.test(t), t.slice(0, 400));
      const view = await p.evaluate(() => JSON.stringify(window.WAAtlas.state.view));
      await click(".entry:has(.e-file)");
      await panelIs("document");
      await wait(".rec-file");
      assert(/iceberg/i.test(await body()));
      await p.waitForTimeout(400);
      assert.equal(await p.evaluate(() => JSON.stringify(window.WAAtlas.state.view)), view);
      await shot("file");
      await closePanel();

      /* the sources added from the Unified register: each text names its source, language, licence
         and author; dates read as a year, a named period or a span, never as a false year */
      const openByName = async (q, mode, until) => {
        await $("#finder").fill(q);
        await wait("#finderList li");
        await p.keyboard.press("Enter");
        await panelIs(mode);
        await p.waitForFunction((re) => new RegExp(re).test(document.querySelector(".panel-body").innerText), until.source);
        return body();
      };
      t = await openByName("Gier", "document", /Lost in 1799/);       // MaSS (CC BY-SA 4.0), its year from "Gier (+1799)"
      const gierId = await txt(".rec-id");
      assert(/^gw_[a-f0-9]{20}$/.test(gierId) && t.includes("Copy record link"));
      assert(/written by .+ · CC BY-SA 4\.0\. Shared under the same licence/.test(t), t.slice(0, 600));
      // MaSS's headings, run into its text, are set apart again; its references fold away
      assert.deepEqual(await p.evaluate(() => [...document.querySelectorAll(".rec-story .rec-text .say")].map((e) => e.textContent.trim())), ["History"]);
      assert(await p.evaluate(() => { const d = document.querySelector(".rec-story details.rec-refs"); return !!d && !d.open && /De Jonge/.test(d.textContent); }));
      await closePanel();
      t = await openByName("Bay of Panama", "document", /Historic England/);   // NMHR: a period, not a year
      assert(/Lost in the post-medieval period, 1540 to 1901/.test(t) && /Sailing from Calcutta to Dundee/.test(t), t.slice(0, 400));
      assert(!/lost 1540/.test(t) && !/\bOwner\b/.test(t));
      await closePanel();
      t = await openByName("Ancona 3", "record", /Roman Republic, 200 to 50 BC/);   // OXREP completes an EMODnet wreck; its period comes with the page
      assert(/Lost in the time of the Roman Republic, 200 to 50 BC/.test(t) && /no licence stated/.test(t));
      assert.equal(await p.locator(".rec-story .rec-credit").count(), 1);   // the longer text in place of the one it repeats
      await closePanel();
      t = await openByName("Rutenfjell", "record", /In French, as the source wrote it/);   // Shom, a further account
      assert(/In English, in short:/.test(t) && /Shom, the French hydrographic office, record FR \d+ \d+ · CC BY-SA 4\.0/.test(t));
      await closePanel();
      t = await openByName("Klungerholmen", "document", /In Norwegian, as the source wrote it/);   // Riksantikvaren
      assert(/NLOD 1\.0/.test(t) && !/Kind of cargo/.test(t));
      await closePanel();

      /* a record with a measured seabed in a crowded place: the survey inside the record, and the place told there too */
      const pick = await p.evaluate(async () => {
        const A = window.WAAtlas, ar = A.archive();
        await ar.ensureIndex();
        const rows = ar.rows();
        for (let i = A.N - 1; i >= 0; i--) if (ar.has(i, "bed") && rows[i][13] != null && A.passes(i)) return i;
        return -1;
      });
      assert(pick >= 0);
      await p.evaluate((i) => window.WAAtlas.select(i), pick);
      await panelIs("record");
      await wait(".panel-body .survey .surface");
      await wait(".panel-body .survey .profile");
      t = await body();
      assert(/The seabed up close/.test(t) && /This survey shows the shape of the seabed around the wreck/.test(t) && /darker is deeper/.test(t) && /The red ring marks the wreck’s charted position/.test(t), t);
      assert.equal(await p.locator("dialog").count(), 0);
      const placeN = await p.evaluate(async (i) => {
        const ar = window.WAAtlas.archive();
        const pl = await ar.places();
        return pl.rows[ar.rows()[i][13]][2];
      }, pick);
      await p.waitForFunction((n) => document.querySelector(".panel-body").innerText.includes("busiest wreck sites on the chart: " + n + " wrecks"), placeN.toLocaleString("en-US"));
      await $(".panel-body .survey").scrollIntoViewIfNeeded();
      await shot("relief");
      // the slice turns from west–east to north–south
      await click('.panel-body .survey .linklike:has-text("north to south")');
      await p.waitForFunction(() => /north to south$/.test(document.querySelector(".survey-slice-head span").textContent));

      /* how to read this chart: plain steps, every term, the real coverage, then the sources */
      if (mobile) { await closePanel(); await click(".dock [data-panel=about]"); }
      else await click('.title-links [data-panel=about]');
      await panelIs("about");
      await p.waitForFunction(() => /What the chart holds/.test(document.querySelector(".panel-body").innerText));
      t = await body();
      for (const n of ["187,231", "76,370", "24,528", "26,215", "18,495", "9,870", "30,157", "11,324", "7,880", "1,567", "33,761"]) assert(t.includes(n), n);
      for (const w of ["Using it", "Kinds of vessel", "Barque", "Beneath the water", "Surveyed", "Undiscovered", "Good to know"]) assert(t.includes(w), w);
      assert(/descriptive scenarios/.test(t) && /not how dangerous the sea is/.test(t) && /not for navigation/i.test(t));
      assert.equal(await p.locator(".about .fl-swatch").count(), 4);
      await shot("about");
      await click(".cite-jump");
      await shot("cite");
      assert.equal(await p.locator(".about a[download]").count(), 4);
      assert.equal(await p.locator('.about a[href="https://doi.org/10.5281/zenodo.25254271"]').count(), 2);
      await p.evaluate(() => Object.defineProperty(navigator, "clipboard", {
        configurable: true, value: { writeText: async (text) => { window.copiedText = text; } }
      }));
      await click(".cite-actions button");
      assert((await p.evaluate(() => window.copiedText)).includes("https://aleetreny.github.io/wreck-atlas/"));
      await p.evaluate(() => Object.defineProperty(navigator, "clipboard", { value: null }));
      await click(".cite-note + .citation + .cite-actions button");
      assert((await $(".manual-copy").inputValue()).includes("10.5281/zenodo.25254271"));
      if (!mobile) {
        await closePanel();
        await click("#attrib .linklike");
        await panelIs("about");
        await p.waitForFunction(() => { const r = document.getElementById("about-sources").getBoundingClientRect(), q = document.querySelector(".panel-body").getBoundingClientRect(); return r.top < q.top + q.height * 0.5 && r.top >= q.top - 4; });
      }
      assert.equal(await p.locator('.panel-body a[href^="http"]').count() > 0, true);

      // A shared link must open the correct document without creating a map point.
      await p.goto("about:blank");
      await p.goto(url + "#w=" + gierId);
      await wait(".rec-file");
      assert((await body()).includes("Lost in 1799") && await txt(".rec-id") === gierId);
      assert.equal(await p.evaluate(() => window.WAAtlas.state.selected), -1);

      assert.deepStrictEqual(errors, []);
      console.log(engine.name(), width, "OK");
      await p.close();
    }
  } finally {
    await b.close();
  }
})().catch((e) => { console.error(e); process.exit(1); });
