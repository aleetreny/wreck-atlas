/* WreckAtlas · the archive behind the chart.
   Every record of the atlas, read only when asked for: by the finder, by a port, a water or a word
   of the texts, or by a record that wants its surveys and further particulars. A list shows its
   charted members alone on the map; archive files without a precise site are listed and can be
   read, but they are never drawn. */
window.WAArchive = function (api) {
  "use strict";
  const { html: h, button: b, fmt, foldS, nameOf, isNamed, N, panelBody: body, state, filterObj, syncLegend, schedule, clearHover, setLit } = api;

  /* ---------- plates: compressed JSON delivered as scripts ---------- */
  async function inflate(bytes) {
    // a stream fed by hand: WebKit reads Blob.stream() through a blob: URL, which file: pages may not load
    const ds = new DecompressionStream("deflate");
    const wr = ds.writable.getWriter();
    wr.write(bytes).catch(() => {});
    wr.close().catch(() => {});
    const rd = ds.readable.getReader();
    const parts = [];
    let n = 0;
    for (;;) {
      const { done, value } = await rd.read();
      if (done) break;
      parts.push(value);
      n += value.length;
    }
    const out = new Uint8Array(n);
    let o = 0;
    for (const q of parts) { out.set(q, o); o += q.length; }
    return out;
  }

  const pending = new Map(), cache = new Map();
  const KEEP = new Set(["index", "words", "words-sa", "abyss", "credits", "places"]);
  window.WA_PLATE = async (key, encoded) => {
    const job = pending.get(key);
    if (!job) return;
    try {
      const raw = Uint8Array.from(atob(encoded), (ch) => ch.charCodeAt(0));
      job.resolve(JSON.parse(new TextDecoder().decode(await inflate(raw))));
    } catch (err) {
      job.reject(err);
    }
  };
  function load(key) {
    if (cache.has(key)) return Promise.resolve(cache.get(key));
    if (pending.has(key)) return pending.get(key).promise;
    const s = document.createElement("script");
    s.src = "data/plates/" + key + ".js";
    const job = {};
    const promise = new Promise((resolve, reject) => {
      job.resolve = resolve;
      job.reject = reject;
      s.onerror = () => reject(new Error(key));
    })
      .then((data) => {
        if (cache.size >= 24) {
          const old = [...cache.keys()].find((k) => !KEEP.has(k));
          if (old) cache.delete(old);
        }
        cache.set(key, data);
        return data;
      })
      .finally(() => {
        pending.delete(key);
        s.remove();
      });
    job.promise = promise;
    pending.set(key, job);
    document.head.appendChild(s);
    return promise;
  }
  /* a record's page; its share-alike texts (CC BY-SA 4.0) come from a page of their own */
  async function pageOf(i) {
    const k = Math.floor(i / 256);
    const x = (await load("page" + k))[i % 256];
    if (x && x.sa && !x.saMerged) {
      try {
        const sa = (await load("sapage" + k))[String(i % 256)];
        if (sa) {
          for (const [key, v] of Object.entries(sa)) if (key !== "accounts" && v != null) x[key] = v;
          x.accounts = (x.accounts || []).concat(sa.accounts || []);
          x.saMerged = true;
        }
      } catch (err) { /* the record shows without them */ }
    }
    return x;
  }

  /* ---------- the index of every record ---------- */
  // Rows follow build_collections.py: [facets, depth, sea, departure, destination, departureId,
  // destinationId, year, richness, fileName, cause, detectionYear, fileId, place].
  let rows = null, bits = null, indexP = null, gaz = {};
  let nameKeys = null, portList = null, portByName = null, waterList = null, words = null, wordsP = null, originals = null;
  let depKey = null, destKey = null;          // the port each record sailed from and was bound for
  function ensureIndex() {
    if (indexP) return indexP;
    indexP = (async () => {
      const data = await load("index");
      const fingerprint = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(api.DATA.ids));
      const hex = Array.from(new Uint8Array(fingerprint), (v) => v.toString(16).padStart(2, "0")).join("");
      if (data.n !== N || hex !== data.fingerprint) throw new Error("The archive index does not match the chart");
      rows = data.rows;
      gaz = data.ports || {};
      bits = Object.fromEntries(data.keys.map((k, j) => [k, 1 << j]));
      return data;
    })();
    indexP.catch(() => { indexP = null; });
    return indexP;
  }
  const ready = () => !!rows;
  const has = (i, k) => !!(rows[i][0] & bits[k]);
  const label = (i) => (i < N ? nameOf(i) : (rows && rows[i][9]) || "Unnamed wreck");
  const clean = (x) => String(x || "").replaceAll("_", " ");
  /* names the sources set in capitals ("PRESERVATION ISLAND") are printed in ordinary case */
  const KEEP_CAPS = new Set(["tas", "nsw", "vic", "qld", "nz", "usa", "uk", "ind", "wa", "sa", "nt", "hms", "uss", "ss", "hmas", "rms"]);
  const SMALL = new Set(["of", "the", "and", "de", "la", "le", "du", "des", "van", "von", "da", "do", "di", "y", "en", "on", "upon", "in", "for"]);
  function niceCase(x) {
    const t = String(x || "");
    // "Gulf Of Maine": the little words of a name in ordinary case
    if (/[a-z]/.test(t)) return t.replace(/(\S) (Of|The|And|De|La|Du|Van|Von|Da|Upon) (?=\S)/g, (m, a, w) => a + " " + w.toLowerCase() + " ");
    if (!t || !/[A-Z]{2}/.test(t)) return t;
    return t.toLowerCase().replace(/[a-zà-ÿ]+(?:'[a-z]+)?/g, (w, at) => {
      if (KEEP_CAPS.has(w)) return w.toUpperCase();
      if (at > 0 && SMALL.has(w)) return w;
      return w.charAt(0).toUpperCase() + w.slice(1);
    });
  }
  const yearLabel = (y) => (y < 0 ? -y + " BC" : y ? String(y) : "");
  let placesP = null;
  function places() {
    if (!placesP) placesP = load("places").catch((e) => { placesP = null; throw e; });
    return placesP;
  }

  function buildKeys() {
    if (nameKeys) return;
    nameKeys = new Array(rows.length);
    for (let i = 0; i < rows.length; i++) {
      const nm = i < N ? (isNamed(i) ? nameOf(i) : null) : rows[i][9];
      nameKeys[i] = nm ? foldS(nm) : null;
    }
    /* Ports: those with an identifier in the gazetteer are one port each, even where two share a
       name (Sydney in Australia, Sydney in Canada). A record that names a port without an
       identifier joins the port of that name when only one such port exists. */
    portList = new Map();
    portByName = new Map();
    waterList = new Map();
    const idsOf = new Map();
    for (const r of rows) {
      for (const [id, name] of [[r[5], r[3]], [r[6], r[4]]]) {
        if (!id || !name) continue;
        const f = foldS(name);
        (idsOf.get(f) || idsOf.set(f, new Set()).get(f)).add(id);
      }
    }
    const portOf = (id, name) => {
      if (!name) return null;
      const f = foldS(name);
      let key;
      if (id) key = "p" + id;
      else { const set = idsOf.get(f); key = set && set.size === 1 ? "p" + [...set][0] : "n" + f; }
      let p = portList.get(key);
      if (!p) {
        const pid = key.charAt(0) === "p" ? key.slice(1) : null;
        const g = pid ? gaz[pid] : null;
        p = { key, id: pid, name: niceCase(name), fold: f, country: (g && g[0]) || "", lat: g ? g[1] : null, lon: g ? g[2] : null, from: 0, to: 0, twin: false };
        portList.set(key, p);
        if (!portByName.has(f)) portByName.set(f, p);
        else portByName.get(f).twin = p.twin = true;
      }
      return p;
    };
    depKey = new Array(rows.length);
    destKey = new Array(rows.length);
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      const a = portOf(r[5], r[3]), c = portOf(r[6], r[4]);
      if (a) { a.from++; depKey[i] = a.key; }
      if (c) { c.to++; destKey[i] = c.key; }
      if (r[2] && r[2] !== "Unlocated") {
        let w = waterList.get(r[2]);
        if (!w) { w = { name: r[2], fold: foldS(r[2]), n: 0 }; waterList.set(r[2], w); }
        w.n++;
      }
    }
  }
  /* how a port is called in a heading: its name, and its country where another port shares the name */
  const portPlace = (p) => p.country ? (p.country === "United States" ? "the United States" : p.country === "United Kingdom" ? "the United Kingdom" : p.country === "Netherlands" ? "the Netherlands" : p.country) : "";
  function portSpec(p, dir) {
    const where = portPlace(p);
    const pos = p.lat != null ? " · " + Math.abs(p.lat).toFixed(2) + "° " + (p.lat < 0 ? "S" : "N") + ", " + Math.abs(p.lon).toFixed(2) + "° " + (p.lon < 0 ? "W" : "E") : "";
    return { kind: "port", port: p, dir: dir || "any", title: p.name, sub: (where ? "A port in " + where : "A port of departure or destination") + pos };
  }

  /* the finder: vessels by name across all records, ports and waters */
  function search(q, limit) {
    buildKeys();
    const lim = limit || 8;
    if (/^gw_[a-f0-9]{20}$/.test(q)) {
      const i = rows.findIndex((row, i) => (i < N ? api.idOf(i) : row[12]) === q);
      return { names: i < 0 ? [] : [i], nNames: i < 0 ? 0 : 1, ports: [], waters: [] };
    }
    const hits = [];
    for (let i = rows.length - 1; i >= 0; i--) {
      const k = nameKeys[i];
      if (!k) continue;
      const at = k.indexOf(q);
      if (at < 0) continue;
      const word = at === 0 || /[\s\-'(.]/.test(k.charAt(at - 1));
      const score = (word ? 4 : 0) + (at === 0 ? 1 : 0) + (k === q ? 3 : 0) + (i < N ? 1 : 0) + (rows[i][8] || 0) / 100;
      hits.push([score, i]);
    }
    hits.sort((a, c) => c[0] - a[0] || c[1] - a[1]);
    const ports = [];
    for (const p of portList.values()) if (p.fold.includes(q)) ports.push(p);
    ports.sort((a, c) => (c.fold.startsWith(q) ? 1 : 0) - (a.fold.startsWith(q) ? 1 : 0) || c.from + c.to - a.from - a.to);
    const waters = [];
    for (const w of waterList.values()) if (w.fold.includes(q)) waters.push(w);
    waters.sort((a, c) => (c.fold.startsWith(q) ? 1 : 0) - (a.fold.startsWith(q) ? 1 : 0) || c.n - a.n);
    return { names: hits.slice(0, lim).map((x) => x[1]), nNames: hits.length, ports: ports.slice(0, 3), waters: waters.slice(0, 2) };
  }
  function portByKey(key) { buildKeys(); return portList.get(key) || null; }
  function portById(id, name) {
    buildKeys();
    if (id) return portList.get("p" + id) || null;
    const key = foldS(name);
    // An unresolved name shared by several ports stays in the unlocated list.
    const p = portByName.get(key);
    return portList.get("n" + key) || (p && !p.twin ? p : null);
  }
  function waterByName(name) { buildKeys(); return waterList.get(name) || null; }

  async function loadWords() {
    if (words) return words;
    if (!wordsP) {
      wordsP = Promise.all([load("words"), load("words-sa").catch(() => ({}))]).then(([texts, sa]) => {
        originals = texts.slice();
        for (const k in sa) originals[+k] = (originals[+k] ? originals[+k] + " " : "") + sa[k];
        words = originals.map((t) => (t ? foldS(t) : ""));
        return words;
      });
      wordsP.catch(() => { wordsP = null; });
    }
    return wordsP;
  }

  /* ---------- the map follows a list ---------- */
  function mask(selection) {
    if (filterObj.selection === selection) return;
    filterObj.selection = selection;
    clearHover();
    syncLegend();
    schedule();
  }

  /* ---------- lists: a port, a water, a word, the wrecks about a point, a crowded place ---------- */
  let current = null;         // the list on show, with its page and order, so a record can return to it
  function members(spec) {
    const out = [];
    if (spec.kind === "port") {
      buildKeys();
      const key = spec.port.key;
      for (let i = 0; i < rows.length; i++) {
        const from = depKey[i] === key, to = destKey[i] === key;
        if ((spec.dir !== "to" && from) || (spec.dir !== "from" && to)) out.push(i);
      }
    } else if (spec.kind === "name") {
      buildKeys();
      for (let i = 0; i < rows.length; i++) if (nameKeys[i]?.includes(spec.q)) out.push(i);
    } else if (spec.kind === "archive") {
      for (let i = 0; i < rows.length; i++) if (!spec.facet || has(i, spec.facet)) out.push(i);
    } else if (spec.kind === "water") {
      for (let i = 0; i < rows.length; i++) if (rows[i][2] === spec.name) out.push(i);
    } else if (spec.kind === "text") {
      const q = foldS(spec.q);
      for (let i = 0; i < words.length; i++) if (words[i] && words[i].includes(q)) out.push(i);
    } else if (spec.kind === "place") {
      for (let i = 0; i < N; i++) if (rows[i][13] === spec.place) out.push(i);
    } else if (spec.kind === "near") return spec.ids.slice();
    return out;
  }
  function order(items, how) {
    const r = rows;
    if (how === "rich") items.sort((a, c) => (r[c][8] || 0) - (r[a][8] || 0) || c - a);
    else items.sort((a, c) => (r[a][7] || 1e9) - (r[c][7] || 1e9) || (r[c][8] || 0) - (r[a][8] || 0));
    return items;
  }
  function toggles(box, label, opts, value, change) {
    const p = h("p", "ink-choice", null, box);
    p.setAttribute("role", "radiogroup");
    p.setAttribute("aria-label", label);
    opts.forEach(([k, text], j) => {
      if (j) h("span", "sep", " · ", p).setAttribute("aria-hidden", "true");
      const el = b("ink-opt", text, p, () => { if (k !== value) change(k); });
      el.setAttribute("role", "radio");
      el.setAttribute("aria-checked", String(k === value));
    });
    return p;
  }
  function entry(box, i, info, cur) {
    const el = b("entry", null, box, () => inspect(i));
    h("span", "e-date", yearLabel(rows[i][7]) || "—", el);
    const t = h("span", "e-name", label(i), el);
    if (info) h("span", "e-cap", info, t);
    if (i >= N) h("i", "e-file", "not on map", el);
    else {
      el.addEventListener("mouseenter", () => setLit(i));
      el.addEventListener("mouseleave", () => setLit(-1));
      el.addEventListener("focus", () => setLit(i));
      el.addEventListener("blur", () => setLit(-1));
    }
    if (cur && cur.last === i) el.classList.add("last-read");
    return el;
  }
  function inspect(i) {
    if (current) { current.last = i; current.scroll = body.scrollTop; }
    setLit(-1);
    if (i < N) api.select(i, { fly: true, back: "list" });
    else api.openPanel("document", { i, back: "list" });
  }
  function caption(spec, i) {
    const r = rows[i];
    if (spec.kind === "port" || spec.facet === "passage") return niceCase(r[3] || "?") + " → " + niceCase(r[4] || "?");
    if (spec.kind === "near") return spec.info ? spec.info(i) : r[2] || "";
    if (spec.kind === "text" && words && words[i]) {
      const q = foldS(spec.q), pos = words[i].indexOf(q);
      const original = (originals || [])[i] || words[i];
      return (pos > 40 ? "…" : "") + original.slice(Math.max(0, pos - 40), pos + q.length + 60).trim() + (pos + q.length + 60 < original.length ? "…" : "");
    }
    return [spec.kind !== "water" ? r[2] : null, clean(r[10]) || null].filter(Boolean).join(" · ");
  }
  async function list(box, spec, resume) {
    if (!resume || !current || current.spec !== spec) current = { spec, page: 0, how: spec.kind === "near" ? "near" : spec.kind === "archive" ? "rich" : "date", dir: spec.dir || "any", scroll: 0, last: -1, framed: false };
    const cur = current;
    box.replaceChildren();
    h("p", "rec-note", spec.kind === "text" ? "Reading the stories…" : "Looking through the records…", box);
    try {
      await ensureIndex();
      if (spec.kind === "text") await loadWords();
    } catch (err) {
      box.replaceChildren();
      h("p", "rec-note", "The records could not be opened. Check that the data folder sits next to index.html, then try again.", box);
      return;
    }
    if (!box.isConnected || current !== cur) return;
    draw();
    if (resume) requestAnimationFrame(() => { body.scrollTop = cur.scroll || 0; });

    function draw() {
      box.replaceChildren();
      // A full register may have close to 190,000 entries. Page the same sorted result.
      if (!cur.items || cur.previousDir !== cur.dir || cur.previousOrder !== cur.how) {
        cur.items = members(Object.assign({}, spec, { dir: cur.dir }));
        if (cur.how !== "near") order(cur.items, cur.how);
        cur.previousDir = cur.dir;
        cur.previousOrder = cur.how;
      }
      const all = cur.items;
      const sel = new Uint8Array(N);
      let mapped = 0;
      for (const i of all) if (i < N) { sel[i] = 1; mapped++; }
      mask(mapped ? sel : new Uint8Array(N));
      if (!cur.framed) {
        cur.framed = true;
        if (mapped && mapped < N && api.frame) api.frame(all.filter((i) => i < N), spec.kind === "near");
      }
      const head = h("h2", "rec-name", spec.title, box);
      head.tabIndex = -1;
      if (spec.sub) h("p", "rec-date", spec.sub, box);
      h("hr", "rec-rule", null, box);
      const files = all.length - mapped;
      const one = all.length === 1;
      let lede = one ? "One wreck" : fmt(all.length) + " wrecks";
      if (spec.kind === "port") lede += cur.dir === "from" ? " had sailed from this port." : cur.dir === "to" ? (one ? " was heading for this port." : " were heading for this port.") : (one ? " had sailed from this port or was heading for it." : " had sailed from this port or were heading for it.");
      else if (spec.kind === "water") lede += one ? " is placed in this sea by the records." : " are placed in this sea by the records.";
      else if (spec.kind === "name") lede += one ? " has a name like this." : " have a name like this.";
      else if (spec.kind === "text") lede += one ? " has these words in its story." : " have these words in their stories.";
      else if (spec.kind === "place") lede += one ? " lies in this crowded place." : " lie in this crowded place.";
      else lede = spec.lede || lede + ".";
      lede += " " + (mapped ? (mapped === all.length ? (one ? "It is" : "All are") : fmt(mapped) + (mapped === 1 ? " is" : " are")) + " on the map, shown alone while this list is open" : "None has an exact position, so none is on the map") + (files && mapped ? "; " + fmt(files) + (files === 1 ? " has" : " have") + " no exact position." : ".");
      h("p", "list-lede", lede, box);
      if (spec.kind === "port") toggles(box, "Show", [["any", "All"], ["from", "Leaving here"], ["to", "Heading here"]], cur.dir, (k) => { cur.dir = k; cur.page = 0; draw(); });
      if (spec.kind !== "near") toggles(box, "Order", [["date", "Oldest first"], ["rich", "Most details first"]], cur.how, (k) => { cur.how = k; cur.page = 0; draw(); });
      const holder = h("div", "entries", null, box);
      const size = 25;
      const pages = Math.max(1, Math.ceil(all.length / size));
      cur.page = Math.max(0, Math.min(cur.page, pages - 1));
      const pager = () => {
        if (all.length <= size) return;
        const bar = h("p", "pager", null, holder);
        const prev = b("linklike", "‹ Earlier", bar, () => { cur.page--; draw(); body.scrollTop = 0; });
        prev.disabled = cur.page === 0;
        h("span", null, fmt(cur.page * size + 1) + "–" + fmt(Math.min(all.length, (cur.page + 1) * size)) + " of " + fmt(all.length), bar);
        const next = b("linklike", "Later ›", bar, () => { cur.page++; draw(); body.scrollTop = 0; });
        next.disabled = cur.page >= pages - 1;
        if (cur.how === "rich") { prev.textContent = "‹ Previous"; next.textContent = "Next ›"; }
      };
      for (const i of all.slice(cur.page * size, cur.page * size + size)) entry(holder, i, caption(spec, i), cur);
      pager();
      if (!all.length) h("p", "rec-note", "No wreck matches.", holder);
    }
  }

  /* ---------- a record: its further particulars, surveys and places ---------- */
  function extraFacts(x, row, cargo, periodTold) {
    if (x.period && !periodTold) row("Period", x.period);
    if (x.cargo_category && !foldS(cargo || "").includes(foldS(x.cargo_category))) row("Kind of cargo", clean(x.cargo_category));
    if (x.historical_significance && x.historical_significance !== x.event_or_storm_name) row("Background", x.historical_significance);
    row("Owner", x.owner);
    if (x.engine_hp != null) row("Engine power", fmt(x.engine_hp) + " " + (x.engine_hp_unit || "HP"));
    if (x.discovery_year) row("Wreck found or reported", [x.discovery_year, x.sensor && x.sensor !== "None reported" ? "(" + String(x.sensor).toLowerCase() + ")" : null].filter(Boolean).join(" "));
    if (x.event_or_storm_name) row("Event", x.event_or_storm_name);
    if (x.via && x.via.length) row("Planned stops", x.via.join(", "));
    if (x.ppw_risk_proxy) row("Fuel or oil", {
      powered_gross_400_plus: "A powered vessel of 400 tons or more, so it may have carried fuel",
      oil_cargo_or_tanker: "It carried oil as cargo, or was a tanker",
      fuel_reported: "The sources mention fuel on board",
    }[x.ppw_risk_proxy] + ". Nothing says whether any is left.");
  }
  function mediaLinks(box, media) {
    if (!media || !media.length) return;
    const p = h("p", "rec-note", null, box);
    const n = media.length;
    const more = b("linklike", "Show " + (n === 1 ? "the link" : "the " + n + " links") + " to pictures and 3D models kept elsewhere", p, () => {
      p.replaceChildren();
      const ul = h("ul", "rec-list", null, p.parentNode);
      p.remove();
      for (const m of media) {
        const li = h("li", null, null, ul);
        const a = h("a", null, m.kind === "image" ? "Survey picture" : "3D model", li);
        a.href = m.url; a.target = "_blank"; a.rel = "noopener noreferrer";
        li.append(" · " + ([m.publisher || new URL(m.url).hostname.replace(/^www\./, ""), m.attribution, m.license].filter(Boolean).join(" · ")));
      }
      h("p", "rec-credit", "Kept by their publishers, who hold the rights. They open outside this chart.", ul.parentNode);
    });
    more.setAttribute("aria-expanded", "false");
  }
  async function pressure(depth) {
    try {
      const p = (await load("abyss")).pressure;
      return p[Math.max(0, Math.min(p.length - 1, Math.round(depth)))];
    } catch (err) { return null; }
  }
  /* parts: { row, particulars, sources, built(year), place(row), relief(ids), done(), fail() } */
  async function enrich(i, d, parts) {
    let x;
    try {
      x = await pageOf(i);
      if (!parts.particulars.isConnected) return;
      if (x.wreck_id !== api.idOf(i)) throw new Error("Stale record pack");
    } catch (err) {
      if (parts.particulars.isConnected) h("p", "rec-note", "Some details could not be read.", parts.particulars);
      parts.fail && parts.fail();
      return;
    }
    extraFacts(x, parts.row, d.cargo, parts.when ? parts.when(x) : false);
    if (x.year_built && !d.built) { parts.row("Built", String(x.year_built)); parts.built && parts.built(x.year_built); }
    if (x.beds && x.beds.length && parts.relief) parts.relief(x.beds);
    if (x.place != null && parts.place) {
      try {
        const pl = await places();
        if (pl.rows[x.place]) parts.place(pl.rows[x.place]);
      } catch (err) { /* the place is a note, not essential */ }
    }
    mediaLinks(parts.sources, x.media);
    parts.done && parts.done();
  }

  /* ---------- an archive file: a record without a precise site, never drawn ---------- */
  async function documentPage(box, i, back) {
    box.replaceChildren();
    h("p", "rec-note", "Opening the record…", box);
    let x, credits;
    try {
      await ensureIndex();
      [x, credits] = await Promise.all([pageOf(i), load("credits")]);
      if (x.wreck_id !== rows[i][12]) throw new Error("Stale record pack");
    } catch (err) {
      box.replaceChildren();
      h("p", "rec-note", "This record could not be read. Please reload the page and try again.", box);
      return;
    }
    if (!box.isConnected) return;
    const r = rows[i];
    box.replaceChildren();
    if (back) back(box);
    const head = h("h2", "rec-name", label(i), box);
    head.tabIndex = -1;
    const dated = x.loss_label || yearLabel(r[7]);
    h("p", "rec-date", api.whenLost({ label: dated, period: x.period, ymin: x.year_min, ymax: x.year_max }), box);
    const periodTold = !dated && !!api.periodPhrase(x.period);
    h("p", "rec-file", /approx|rough|vague|general/i.test(x.coord_precision || "") ? "Not on the map, because the sources give only a rough idea of where this wreck lies." : "Not on the map, because the sources do not say exactly where this wreck lies.", box);
    const year = r[7] || null;
    if (year && year >= 1000) api.history(h("div", "rec-history", null, box), year, x.year_built || null);
    const story = h("section", "rec-story", null, box);
    if (x.narrative) {
      let lineage = {};
      try { lineage = JSON.parse(x.lineage || "{}"); } catch (err) { /* plain */ }
      const rid = lineage.narrative || x.anchor;
      api.tellText(story, { text: x.narrative, lang: x.text_lang, summary: x.summary,
        credit: x.text_credit || { source: String(rid || "").split(":")[0], record: rid, license: x.license_raw } });
    }
    (x.accounts || []).forEach((a, j) => api.tellText(story, a, !!x.narrative || j > 0));
    if (!x.narrative && !(x.accounts || []).length) h("p", "rec-note", "The sources tell no more about this loss than the facts below.", story);
    if (r[3] || r[4]) {
      h("h3", "rec-h", "The last voyage", box);
      api.voyageSentence(h("p", "rec-text", null, box), r[3], r[4]);
    }
    if (x.beds) {
      h("h3", "rec-h", "The seabed up close", box);
      h("p", "rec-text", "This survey shows the seabed near the reported location. The wreck’s exact position is unknown.", box);
      window.WASoundings.mount(box, { h, b, load, ids: x.beds, coarse: api.coarse, approximate: true });
    }
    h("h3", "rec-h", "The vessel", box);
    const facts = h("div", null, null, box);
    const dl = h("dl", "facts", null, facts);
    const row = (k, v) => {
      if (v == null || v === "") return;
      h("dt", null, k, dl);
      const dd = h("dd", null, String(v), dl);
      if (api.shouting(v)) dd.classList.add("allcaps");
    };
    const kinds = [...new Set(String(x.vessel_type || x.ship_type || "").split(/\s*\|\s*/).map((k) => clean(k).trim()).filter(Boolean))];
    row("Type", kinds.map((k, j) => (j ? k.toLowerCase() : k)).join(", ") || null);
    row("Hull", x.hull_material);
    if (x.propulsion_type && !kinds.some((k) => k.toLowerCase() === String(x.propulsion_type).toLowerCase())) row("Driven by", x.propulsion_type);
    row("Built", [x.year_built, x.shipyard ? "by " + x.shipyard : null, x.build_city ? "at " + x.build_city : null].filter(Boolean).join(" ") || null);
    if (x.nationality_flag) row("Flag", api.flagName(x.nationality_flag));
    if (x.length_m != null) row("Length", fmt(x.length_m) + " m");
    if (x.tonnage != null) row("Size", [fmt(x.tonnage), "tons", x.tonnage_type ? "(" + x.tonnage_type + ")" : null].filter(Boolean).join(" "));
    api.cargoNote(row, x.cargo_detail || x.cargo);
    row("What happened", clean(x.cause_primary) || null);
    if (x.cause_secondary && x.cause_secondary !== x.cause_primary) row("Also reported", clean(x.cause_secondary));
    if (x.attacking_vessel) row("Attacked by", x.attacking_vessel);
    if (x.crew_count != null) row("Crew", fmt(x.crew_count));
    if (x.survivors != null) row("Survivors", fmt(x.survivors));
    if (x.lives_lost != null) row("People lost", fmt(x.lives_lost));
    if (x.depth_m != null) row("Depth", fmt(x.depth_m) + " m");
    if (r[2] && r[2] !== "Unlocated") row("Sea", niceCase(r[2]));
    extraFacts(x, row, x.cargo_detail || x.cargo, periodTold);
    if (x.length_m != null && x.length_m > 0) window.WAFigures.length(facts, { metres: x.length_m, kind: null });
    h("h3", "rec-h", "Sources", box);
    const ul = h("ul", "rec-list", null, box);
    for (const src of String(x.sources || x.source || "").split(/[|,;]/)) {
      const info = credits.sources[src.trim()];
      if (info) h("li", null, api.sourceName(src.trim()) + " · " + api.termsOf(src.trim(), info.license), ul);
    }
    mediaLinks(box, x.media);
    const nl = h("ul", "rec-list rec-notes", null, box);
    if (x.identity_qualified) h("li", null, "The sources are not sure which vessel this was.", nl);
    if (x.year_disagreement || x.year_outside_interval) h("li", null, "The sources disagree on the year or period of loss.", nl);
    api.recordCitation(box, x.wreck_id, label(i));
  }

  function leave() {
    mask(null);
    setLit(-1);
  }
  function forget() { current = null; }

  return {
    load, pageOf, ensureIndex, ready, rows: () => rows, has, label, search, portByKey, portById, portSpec, portPlace, waterByName, niceCase,
    loadWords, list, enrich, documentPage, mask, leave, forget, places, pressure,
    current: () => current, state,
  };
};
