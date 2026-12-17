/* WreckAtlas · Shipwrecks of the World
   The map (camera, gestures, lettering drawn over the GPU layer), the panel (a record, a list
   from the archive, a reading of the sea, the legend, notes), the finder and the filters.
   Every text that comes from the data is written with textContent or fillText. */
(function () {
  "use strict";

  const META = window.WA_META, DATA = window.WA_WRECKS;
  const $ = (id) => document.getElementById(id);
  const sheet = $("sheet");

  function fail(msg) {
    const box = document.createElement("div");
    box.className = "load-error";
    box.textContent = msg;
    sheet.appendChild(box);
  }
  if (!META || !DATA || !window.WA_COAST_INDEX || !window.WARender || !window.WACoast) {
    fail(location.protocol === "file:" ? "Could not load the chart data. Check your internet connection or open the latest edition at aleetreny.github.io/wreck-atlas/." : "The chart could not load. Check your connection and reload this page.");
    return;
  }

  const SVGNS = "http://www.w3.org/2000/svg";
  const MQ_REDUCED = window.matchMedia("(prefers-reduced-motion: reduce)");
  const MQ_COMPACT = window.matchMedia("(max-width: 759px), (max-height: 500px)");
  const MQ_SHEET = window.matchMedia("(max-width: 759px)");
  const NUM = new Intl.NumberFormat("en-GB");
  const fmt = (n) => NUM.format(n);
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const smooth = (a, b, x) => { const t = clamp((x - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };

  /* ---------- elements ---------- */
  const mapEl = $("map"), glCv = $("glCanvas"), ovCv = $("ovCanvas"), frameCv = $("frameCanvas");
  const titleBlock = $("titleBlock"), dockEl = $("dock"), zoomEl = $("zoomCtl");
  const legendEl = $("legend"), legendBody = $("legendBody"), legendToggle = $("legendToggle");
  const scaleEl = $("scale"), compassEl = $("compass"), attribEl = $("attrib");
  const panelEl = $("panel"), panelBody = $("panelBody"), panelHead = $("panelHead"), panelGrip = $("panelGrip");
  const finder = $("finder"), finderList = $("finderList");
  const scaleBarEl = $("scaleBar"), scaleTextEl = $("scaleText"), scaleText2El = $("scaleText2");
  const ovCtx = ovCv.getContext("2d");
  const frameCtx = frameCv.getContext("2d");
  const hasLetterSpacing = "letterSpacing" in ovCtx;

  /* ---------- vocabulary ---------- */
  const CLASSES = [
    { k: "ship", label: "Ship", tip: "A full-rigged ship: three or more masts, all with square sails" },
    { k: "barque", label: "Barque", tip: "Three or more masts, the last one with fore-and-aft sails" },
    { k: "brig", label: "Brig", tip: "Two masts with square sails" },
    { k: "schooner", label: "Schooner", tip: "Two or more masts with fore-and-aft sails" },
    { k: "sail", label: "Sail", sub: "(rig unknown)", tip: "A sailing vessel whose rig the sources do not give" },
    { k: "motor", label: "Motor", sub: "(steam or diesel)", tip: "Driven by an engine: steam, diesel or petrol" },
    { k: "motorsail", label: "Motor and Sail", tip: "An engine and sails together" },
    { k: "unknown", label: "Unknown", sub: "(type not given)", tip: "A named vessel whose type the sources do not give" },
  ];
  const CLASS_KEYS = CLASSES.map((c) => c.k);
  /* the legend and the help page show one entry for every wreck we cannot put a name and a kind to:
     named vessels of unrecorded type (a question mark up close) and wrecks with no name (plain dots) */
  const UNKNOWN_KIND = {
    k: "unknown", label: "Unknown", sub: "(no name or type)",
    tip: "Wrecks whose name or type is not known. Those with no name stay plain dots; those with a name but no type turn into a question mark when you zoom in",
  };
  const LEGEND_KINDS = CLASSES.map((c) => (c.k === "unknown" ? UNKNOWN_KIND : c));
  function unknownIcon(parent) {
    const s = svg("svg", { viewBox: "0 0 36 26", "aria-hidden": "true", focusable: "false" }, parent);
    const q = svg("text", { x: 12.5, y: 21, "text-anchor": "middle", "font-family": "'IM Fell English', Georgia, serif", "font-size": 21, fill: "#1d1a17" }, s);
    q.textContent = "?";
    svg("circle", { cx: 26, cy: 15.5, r: 2.6, fill: "#786056" }, s);
    return s;
  }
  const CLASS_NOUN = {
    ship: "Full-rigged ship", barque: "Barque", brig: "Brig", schooner: "Schooner", sail: "Sailing vessel",
    motor: "Steam or motor vessel", motorsail: "Steam and sail", unknown: "Type not recorded",
  };
  const SOURCE_NAME = {
    UKHO: "UK Hydrographic Office", WIID: "Wreck Inventory of Ireland", INFOMAR: "INFOMAR, Geological Survey Ireland and Marine Institute",
    HED: "Historic Environment Division, Northern Ireland", NMRW: "National Monuments Record of Wales",
    NRHE: "Canmore, Historic Environment Scotland", HERITAGE: "EMODnet heritage shipwrecks", ENC: "NOAA electronic navigational charts",
    AWOIS: "NOAA Automated Wreck and Obstruction Information System", RAA: "Swedish National Heritage Board",
    AUCHD: "Australasian Underwater Cultural Heritage Database", KART: "Norwegian Mapping Authority", HELCOM: "HELCOM, Baltic Marine Environment Protection Commission",
    NZ_LINZ: "Land Information New Zealand", WAM: "Western Australian Museum", FHA: "Finnish Heritage Agency",
    ADRI: "ADRIREEF", ZUID: "Province of Zuid-Holland", PL_GDYNIA: "Maritime Offices in Gdynia and Szczecin",
    ADS: "Archaeology Data Service", NHLE: "National Heritage List for England",
    NS: "Maritime Museum of the Atlantic, Nova Scotia", NOAA_SBNMS: "Stellwagen Bank National Marine Sanctuary",
    NO_BRUKERMINNER: "Riksantikvaren, Kulturminnesøk",
    FKNMS: "Florida Keys National Marine Sanctuary", MKA: "Estonian National Heritage Board",
    external_gl_lake_ontario: "Lake Ontario wrecks", DARMC: "Digital Atlas of Roman and Medieval Civilizations",
    NMHR: "Historic England, National Marine Heritage Record", external_fr_shom: "Shom, the French hydrographic office",
    MASS: "Maritime Stepping Stones (MaSS), Netherlands", external_no_ra_kulturminner: "Riksantikvaren, Norway’s heritage register",
    OXREP: "Oxford Roman Economy Project, shipwrecks database", external_gl_wisconsin_dnr: "Wisconsin Historical Society and Wisconsin DNR",
    external_carib_bermuda: "Government of Bermuda, historic wrecks", FL_MITS: "Florida’s Museums in the Sea", WD: "Wikidata",
    VHD: "Victorian Heritage Database", BOEM_AK: "US Bureau of Ocean Energy Management, Alaska shipwrecks",
    NOAA_ONMS: "NOAA Office of National Marine Sanctuaries", NHHC_DANFS: "Dictionary of American Naval Fighting Ships",
    NPS: "US National Park Service", CA_CRHP: "Canadian Register of Historic Places", DANS: "DANS data archive, Netherlands",
    NOAA_SBNMS: "Stellwagen Bank National Marine Sanctuary",
  };
  const sourceName = (code) => SOURCE_NAME[code] || String(((META.sources || {})[code] || {}).credit || code).split(/[,.(]/)[0];
  const LANG_NAME = { sv: "Swedish", fi: "Finnish", fr: "French", no: "Norwegian", nl: "Dutch" };
  const FLAGS = {
    GB: "British", UK: "British", IE: "Irish", US: "American", FR: "French", ES: "Spanish", NL: "Dutch",
    DE: "German", NO: "Norwegian", SE: "Swedish", DK: "Danish", IT: "Italian", PT: "Portuguese", BE: "Belgian",
    GR: "Greek", RU: "Russian", FI: "Finnish", CA: "Canadian", PL: "Polish", PA: "Panamanian", LR: "Liberian",
    BRI: "British", AR: "Argentine", VC: "Vincentian", CY: "Cypriot", AU: "Australian", NZ: "New Zealand", JP: "Japanese",
  };
  const COUNTRY_ADJ = {
    "united kingdom": "British", "great britain": "British", ireland: "Irish", netherlands: "Dutch", spain: "Spanish",
    norway: "Norwegian", germany: "German", denmark: "Danish", sweden: "Swedish", france: "French", italy: "Italian",
  };
  function flagName(raw) {
    const s = String(raw).trim();
    const m = /,\s*([A-Za-z]{2,3})$/.exec(s);
    if (m && FLAGS[m[1].toUpperCase()]) return FLAGS[m[1].toUpperCase()];
    if (FLAGS[s.toUpperCase()]) return FLAGS[s.toUpperCase()];
    const k = s.toLowerCase();
    return COUNTRY_ADJ[k] || k.charAt(0).toUpperCase() + k.slice(1);
  }
  const FONT = {
    label: "13px 'IM Fell English', Georgia, serif",
    labelYear: "italic 11.2px 'IM Fell English', Georgia, serif",
    town: "700 8.6px Copperplate, 'IM Fell English SC', Georgia, serif",
    num: "700 17px 'IM Fell French Canon', Georgia, serif",
    grat: "10px 'IM Fell English', Georgia, serif",
  };
  const YEAR_LO = 1500, YEAR_HI = 2026;
  const Z_MAX = 12;

  /* ---------- data ---------- */
  function unb64(s, Type) {
    const bin = atob(s);
    const buf = new ArrayBuffer(bin.length);
    const u8 = new Uint8Array(buf);
    for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    return new Type(buf);
  }
  const N = DATA.n;
  const latI = unb64(DATA.lat, Int32Array), lonI = unb64(DATA.lon, Int32Array);
  const clsA = unb64(DATA.cls, Uint8Array), flagA = unb64(DATA.flags, Uint8Array);
  const yearA = unb64(DATA.year, Int16Array), revA = unb64(DATA.reveal, Uint8Array);
  // recorded depth in quarter metres; 65535 when the records give none
  const depthA = DATA.depth ? unb64(DATA.depth, Uint16Array) : new Uint16Array(DATA.n).fill(65535);
  const names = DATA.names;
  const WX = new Float32Array(N), WY = new Float32Array(N), REV = new Float32Array(N);
  const LAT = new Float64Array(N), LON = new Float64Array(N);
  let minRev = 99;
  for (let i = 0; i < N; i++) {
    const lat = latI[i] / 1000, lon = lonI[i] / 1000;
    LAT[i] = lat; LON[i] = lon;
    WX[i] = (lon + 180) / 360;
    const s = Math.sin((clamp(lat, -85.0511, 85.0511) * Math.PI) / 180);
    WY[i] = 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI);
    const rv = revA[i] === 255 ? 99 : revA[i] / 16;
    REV[i] = rv;
    if (rv < minRev) minRev = rv;
  }
  const idOf = (i) => "gw_" + DATA.ids.substr(i * 20, 20);
  let idIndex = null;
  function indexOfId(id) {
    if (!idIndex) { idIndex = new Map(); for (let i = 0; i < N; i++) idIndex.set(idOf(i), i); }
    const v = idIndex.get(id);
    return v === undefined ? -1 : v;
  }
  const isNamed = (i) => (flagA[i] & 1) !== 0;
  const isQ = (i) => (flagA[i] & 2) !== 0;
  const nameOf = (i) => (isNamed(i) ? names[i] : "Unidentified wreck");
  const clsOf = (i) => CLASS_KEYS[clsA[i]];

  const depthOf = (i) => (depthA[i] === 65535 ? null : depthA[i] / 4);
  let DEPTH_N = 0;
  for (let i = 0; i < N; i++) if (depthA[i] !== 65535) DEPTH_N++;
  // the depth slider runs on a cube-root scale: most recorded wrecks lie in shallow water
  const DEPTH_TOP = 5000;
  const depthAt = (v) => DEPTH_TOP * Math.pow(v / 1000, 3);
  const sliderAt = (d) => Math.round(1000 * Math.cbrt(Math.min(1, d / DEPTH_TOP)));

  /* ---------- world <-> screen (web Mercator, x wraps) ---------- */
  const mercY = (lat) => { const s = Math.sin((clamp(lat, -85.0511, 85.0511) * Math.PI) / 180); return 0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI); };
  const latOfY = (y) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * y))) * 180) / Math.PI;
  const Y_TOP = mercY(84), Y_BOT = mercY(-79);

  /* ---------- state ---------- */
  const state = {
    W: 0, H: 0, dpr: 1,
    view: { cx: 0.53, cy: mercY(25), z: 2.5 },
    home: null, zMin: 1, zMax: Z_MAX,
    anim: null, inertia: null, wheel: null,
    obstacles: [],
    selected: -1, lit: -1, hover: -1,
    classOn: Object.fromEntries(CLASS_KEYS.map((k) => [k, true])),
    unnamedOn: true,
    y0: YEAR_LO, y1: YEAR_HI,
    band: 12, margin: 12, rule: 8,
    compact: false, sheet: false,
    panel: { open: false, mode: null, back: null, expanded: false },
    layer: 0,                 // what lies beneath the water: 0 plain, 1 depth, 2 soundings, 3 wrecks per area, 4 model
    depthLo: 0, depthHi: DEPTH_TOP,
    note: null,               // the point of the sea being read: {lon, lat, wx, wy}
    voyage: null,             // the voyage of the open record, drawn on the chart: {i, d}
    stats: { frames: 0 },
  };
  const panel = state.panel;
  const S_ = () => 256 * Math.pow(2, state.view.z);
  function wrapDx(dx) { return dx - Math.round(dx); }
  function worldToScreen(wx, wy, v) {
    v = v || state.view;
    const S = 256 * Math.pow(2, v.z);
    return [state.W / 2 + wrapDx(wx - v.cx) * S, state.H / 2 + (wy - v.cy) * S];
  }
  function screenToWorld(px, py, v) {
    v = v || state.view;
    const S = 256 * Math.pow(2, v.z);
    return [v.cx + (px - state.W / 2) / S, v.cy + (py - state.H / 2) / S];
  }
  const llScreen = (lon, lat) => worldToScreen((lon + 180) / 360, mercY(lat));

  /* ---------- small helpers ---------- */
  function svg(tag, attrs, parent) {
    const el = document.createElementNS(SVGNS, tag);
    if (attrs) for (const k in attrs) el.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(el);
    return el;
  }
  function html(tag, cls, text, parent) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    if (parent) parent.appendChild(el);
    return el;
  }
  function button(cls, text, parent, onClick) {
    const b = html("button", cls, text, parent);
    b.type = "button";
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }
  const measureCtx = document.createElement("canvas").getContext("2d");
  const widthCache = new Map();
  let measureFont = "";
  let measureLS = "0px";
  function textW(str, font) {
    const key = font + "\u0001" + str;
    let v = widthCache.get(key);
    if (v === undefined) {
      if (measureFont !== font) { measureCtx.font = font; measureFont = font; }
      if (hasLetterSpacing && measureLS !== "0px") { measureCtx.letterSpacing = "0px"; measureLS = "0px"; }
      v = measureCtx.measureText(str).width;
      if (widthCache.size >= 4096) widthCache.clear();
      widthCache.set(key, v);
    }
    return v;
  }
  const cap = (s) => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
  function shouting(s) {
    const letters = String(s).replace(/[^A-Za-z]/g, "");
    if (letters.length < 4) return false;
    return letters.replace(/[^A-Z]/g, "").length / letters.length > 0.8;
  }
  function licenceName(id) {
    if (!id) return "";
    if (id === "multiple") return "several licences";
    if (/BY.?SA/i.test(id)) return "CC BY-SA 4.0";
    if (/^NLOD/i.test(id)) return "NLOD 1.0";
    if (/unresolved|unlabeled|no explicit/i.test(id)) return "no licence stated";
    if (id === "OGL-Canada") return "OGL – Canada";
    if (id === "OGL-NS") return "OGL – Nova Scotia";
    if (id === "OGL-3.0") return "OGL v3.0";
    if (id === "PDM-1.0") return "Public Domain Mark 1.0";
    if (/^CC0/i.test(id)) return "CC0";
    if (/^PD/i.test(id)) return "Public domain";
    return id.replace(/-/g, " ").replace(/^CC BY SA/i, "CC BY-SA");
  }
  // a record number a reader can look up; internal hashes are left out
  const recordRef = (rid) => { const r = String(rid || "").replace(/^[A-Za-z_]+:/, ""); return /^[0-9a-f]{32,}$/.test(r) ? "" : r; };
  const creditText = (c) => sourceName(c.source) + (recordRef(c.record) ? ", " + recordRef(c.record) : "");
  /* the licence a source is shown under, with what the atlas knows of its terms */
  function termsOf(code, licence) {
    const info = (META.sources || {})[code] || {};
    const name = licenceName(licence || info.license);
    if (info.atlas === "declared") return name + ", as the source declares (not yet checked)";
    if (info.atlas === "presumed") return "shared in public; " + (name === "no licence stated" ? "no licence stated" : "no reuse licence stated");
    return name;
  }
  /* MaSS runs the headings of its pages into the text ("History The Gier was…"); they are set
     apart again, the words unchanged */
  function massSections(text) {
    // the references come last, often straight after a number or another heading
    let refs = null, m;
    const tail = /(^|\s)References\s+(?=\S)/g;
    let at = -1, end = 0;
    while ((m = tail.exec(text))) { at = m.index + m[1].length; end = m.index + m[0].length; }
    if (at >= 0) { refs = text.slice(end).trim(); text = text.slice(0, at).trim().replace(/(?:^|(?<=[.!?)\]'"’”]\s))(?:History|Description|Status)$/, "").trim(); }
    const re = /(?:^|(?<=[.!?)\]'"’”]\s)|(?<=\b(?:History|Description|Status)\s))(History|Description|Status)\s+(?=\S)/g;
    const out = [];
    let last = 0, head = null;
    while ((m = re.exec(text))) {
      const body = text.slice(last, m.index).trim();
      if (body) out.push({ head, body });
      head = m[1];
      last = m.index + m[0].length;
    }
    const body = text.slice(last).trim();
    if (body) out.push({ head, body });
    if (refs) out.push({ head: "References", body: refs });
    return out.length ? out : [{ head: null, body: text }];
  }
  /* a text in the words of its source, with its credit; a text in another language comes with
     the short English summary the register holds, marked as written by a computer */
  function tellText(box, t, also) {
    if (!t || !t.text) return;
    const c = t.credit || {};
    if (also) html("p", "rec-also", "Another record of this wreck, from " + sourceName(c.source) + ":", box);
    if (t.lang && t.summary) {
      const p = html("p", "rec-text rec-summary", null, box);
      html("span", "say", "In English, in short: ", p);
      p.append(t.summary);
    }
    const parts = c.source === "MASS" ? massSections(t.text) : [{ head: null, body: t.text }];
    let refs = null;
    for (const part of parts) {
      let into = box;
      if (part.head === "References") {
        refs = refs || html("details", "rec-more rec-refs", null, box);
        if (!refs.firstChild) html("summary", null, "References", refs);
        into = refs;
      }
      const p = html("p", "rec-text", null, into);
      if (part.head && part.head !== "References") html("span", "say", part.head + " ", p);
      p.append(part.body);
      if (t.lang) p.lang = t.lang;
      if (shouting(part.body)) p.classList.add("allcaps");
    }
    const bits = [];
    if (t.lang) bits.push("In " + (LANG_NAME[t.lang] || "another language") + ", as the source wrote it." + (t.summary ? " The English line above was written by a computer from it and may have mistakes." : ""));
    if (c.source) {
      const by = c.source === "MASS" && c.by ? String(c.by).split(";")[0].trim() : "";
      const ref = recordRef(c.record);
      bits.push("From " + sourceName(c.source) + (ref ? ", record " + ref : "") + (by ? ", written by " + by : "") + " · " + termsOf(c.source, c.license) + "." +
        (/BY.?SA/i.test(c.license || "") ? " Shared under the same licence." : ""));
    }
    html("p", "rec-credit", bits.join(" "), box);
  }
  const overlaps = (a, b) => a.x0 < b.x1 && a.x1 > b.x0 && a.y0 < b.y1 && a.y1 > b.y0;
  let fClassMask = 255, fAllYears = true, fY0 = YEAR_LO, fY1 = YEAR_HI, fUnnamed = true, fDepth = false, fD0 = 0, fD1 = 1e9;
  const filterObj = { selection: null, classMask: 255, all: true, y0: YEAR_LO, y1: YEAR_HI, unnamed: true, depth: null };
  function syncFilterCache() {
    let mask = 0;
    const on = state.classOn;
    for (let j = 0; j < CLASS_KEYS.length; j++) if (on[CLASS_KEYS[j]]) mask |= 1 << j;
    fClassMask = mask;
    // The leftmost stop includes all known years before 1500. Zero means undated.
    fY0 = state.y0 === YEAR_LO ? META.stats.yearMin : state.y0;
    fY1 = state.y1;
    fAllYears = fY0 <= YEAR_LO && fY1 >= YEAR_HI;
    fUnnamed = !!state.unnamedOn;
    // the depth range applies while the depth engraving is shown and the range is narrowed
    fDepth = state.layer === 1 && (state.depthLo > 0 || state.depthHi < DEPTH_TOP);
    fD0 = state.depthLo;
    fD1 = state.depthHi >= DEPTH_TOP ? 1e9 : state.depthHi;
    if (!fDepth) filterObj.depth = null;
    else if (!filterObj.depth || filterObj.depth[0] !== fD0 || filterObj.depth[1] !== fD1) filterObj.depth = [fD0, fD1];
    filterObj.classMask = mask;
    filterObj.all = fAllYears;
    filterObj.y0 = fY0;
    filterObj.y1 = fY1;
    filterObj.unnamed = fUnnamed;
    return filterObj;
  }
  function passes(i, ignoreSelection = false) {
    if (!ignoreSelection && filterObj.selection && !filterObj.selection[i]) return false;
    const fl = flagA[i];
    if (fl & 1) { if (!((fClassMask >> clsA[i]) & 1)) return false; }
    else if (!fUnnamed) return false;
    if (fDepth) {
      const dq = depthA[i];
      if (dq === 65535 || dq / 4 < fD0 || dq / 4 > fD1) return false;
    }
    if (fAllYears) return true;
    const y = yearA[i];
    return y !== 0 && y >= fY0 && y <= fY1;
  }

  /* ---------- the GPU layer ---------- */
  let frameRaf = 0;
  let glDirty = true, ovDirty = true, frameDirty = true, scaleDirty = true;
  const renderer = window.WARender.create(glCv, {
    wrecks: { n: N, x: WX, y: WY, reveal: REV, cls: clsA, flags: flagA, year: yearA, depth: depthA },
    classes: CLASS_KEYS,
    onChange: () => scheduleGL(),
    onCoastError: () => fail("Some coastline data could not be read. Check the local coast files and reload this map."),
  });
  if (!renderer) { fail("This map needs WebGL 2, which this browser does not offer."); return; }

  /* how a wreck is drawn at a zoom: ship or dot, and its mark's centre on screen */
  // ships fade in over a band of zoom while the zoom changes; the band closes when it rests, so
  // that every ship ends either drawn or not, without ghosts
  const band = { v: 0.35, settle: 1, lastZ: null };
  function stepBand(dt) {
    const z = state.view.z;
    if (band.lastZ !== null && Math.abs(z - band.lastZ) > 1e-6) band.settle = Math.max(0, band.settle - dt / 120);
    else band.settle = Math.min(1, band.settle + dt / 260);
    band.lastZ = z;
    band.v = 0.35 * (1 - band.settle) + 0.004;
    return band.settle < 1;
  }
  function markInto(i, out) {
    const v = state.view, z = v.z;
    const S = 256 * Math.pow(2, z);
    const dx = WX[i] - v.cx;
    const sx = state.W * 0.5 + (dx - Math.round(dx)) * S;
    const sy = state.H * 0.5 + (WY[i] - v.cy) * S;
    const named = (flagA[i] & 1) !== 0;
    const t = named ? smooth(REV[i] - band.v, REV[i], z) : 0;
    const iw = renderer.iconWidth(z), ih = iw * renderer.ICON_ASPECT;
    out.sx = sx; out.sy = sy; out.iw = iw; out.ih = ih;
    if (t > 0.5) {
      out.kind = "icon";
      out.x = sx; out.y = sy - ih * 0.16; out.r = iw * 0.55;
    } else {
      out.kind = "dot";
      out.x = sx; out.y = sy; out.r = renderer.dotRadius(z, named) + 1;
    }
    return out;
  }
  function markOf(i) { return markInto(i, { kind: "", x: 0, y: 0, r: 0, iw: 0, ih: 0, sx: 0, sy: 0 }); }
  const _m = { kind: "", x: 0, y: 0, r: 0, iw: 0, ih: 0, sx: 0, sy: 0 };

  /* ---------- hit index: wrecks in a grid of the world ---------- */
  const GRID = 1024;
  const cellStart = new Int32Array(GRID * GRID + 1), cellItems = new Int32Array(N);
  (function buildGrid() {
    const cellOf = new Int32Array(N);
    for (let i = 0; i < N; i++) {
      const gx = clamp(Math.floor(WX[i] * GRID), 0, GRID - 1), gy = clamp(Math.floor(WY[i] * GRID), 0, GRID - 1);
      cellOf[i] = gy * GRID + gx;
      cellStart[cellOf[i] + 1]++;
    }
    for (let c = 0; c < GRID * GRID; c++) cellStart[c + 1] += cellStart[c];
    const fill = cellStart.slice(0, GRID * GRID);
    for (let i = 0; i < N; i++) cellItems[fill[cellOf[i]]++] = i;
  })();
  function nearby(px, py, radPx, fn) {
    const v = state.view;
    const S = 256 * Math.pow(2, v.z);
    const wx = v.cx + (px - state.W * 0.5) / S;
    const wy = v.cy + (py - state.H * 0.5) / S;
    const r = radPx / S;
    const gx0 = Math.floor((wx - r) * GRID), gx1 = Math.floor((wx + r) * GRID);
    const gy0 = clamp(Math.floor((wy - r) * GRID), 0, GRID - 1), gy1 = clamp(Math.floor((wy + r) * GRID), 0, GRID - 1);
    if ((gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 40000) return;
    const mask = GRID - 1;
    for (let gy = gy0; gy <= gy1; gy++) {
      const row = gy * GRID;
      for (let gxw = gx0; gxw <= gx1; gxw++) {
        const c = row + (gxw & mask);
        for (let k = cellStart[c], ke = cellStart[c + 1]; k < ke; k++) {
          if (fn(cellItems[k]) === true) return;
        }
      }
    }
  }

  /* ---------- measuring the furniture ---------- */
  const probe = html("div", null, null, sheet);
  probe.style.cssText = "position:absolute;visibility:hidden;pointer-events:none;left:0;top:0;box-sizing:content-box;width:var(--band);height:var(--m);padding-left:var(--rule)";
  probe.setAttribute("aria-hidden", "true");
  function panelRect() {
    const x0 = panelEl.offsetLeft - mapEl.offsetLeft, y0 = panelEl.offsetTop - mapEl.offsetTop;
    return { id: "panel", pad: 0, feather: 0, x0, y0, x1: x0 + panelEl.offsetWidth, y1: y0 + panelEl.offsetHeight };
  }
  let maskCanvas = null, maskKey = "", maskRects = new Int32Array(0);
  let mapLeft = 0, mapTop = 0, frameW = 0, frameH = 0, frameOffX = 0, frameOffY = 0, frameMapW = 0, frameMapH = 0, panelObsY0 = Infinity;
  let obsN = 0, obsX0 = new Float64Array(16), obsY0 = new Float64Array(16), obsX1 = new Float64Array(16), obsY1 = new Float64Array(16), obsZoom = new Uint8Array(16);
  const titleMains = titleBlock.querySelectorAll(".t-main");
  /* On a short window the legend never climbs over the title and its search box: what does not
     fit below them scrolls inside the legend. */
  function fitLegend() {
    const body = $("legendBody");
    if (!body || !legendEl) return;
    const was = body.style.maxHeight;
    body.style.maxHeight = "";
    let cap = "";
    if (!state.compact && !legendEl.classList.contains("collapsed")) {
      const t = document.querySelector(".title-card").getBoundingClientRect();
      const l = legendEl.getBoundingClientRect();
      const room = l.bottom - t.bottom - 16;
      if (l.height > room) cap = Math.max(140, Math.floor(room - (l.height - body.offsetHeight))) + "px";
    }
    body.style.maxHeight = cap;
    body.classList.toggle("scrolls", !!cap);
    legendEnd();
    if (cap !== was) drawLegendFrame();
  }
  // a fading foot says there is more below; it goes once the end is in view
  const legendEnd = () => {
    legendBody.classList.toggle("at-top", legendBody.scrollTop <= 1);
    legendBody.classList.toggle("at-end", legendBody.scrollTop + legendBody.clientHeight >= legendBody.scrollHeight - 2);
  };
  legendBody.addEventListener("scroll", legendEnd, { passive: true });
  function measure() {
    state.compact = MQ_COMPACT.matches;
    state.sheet = MQ_SHEET.matches;
    fitLegend();
    state.W = mapEl.clientWidth;
    state.H = mapEl.clientHeight;
    state.dpr = Math.min(2, window.devicePixelRatio || 1);
    const pr = probe.getBoundingClientRect();
    state.rule = parseFloat(getComputedStyle(probe).paddingLeft) || 8;
    state.band = pr.width - state.rule || 12;
    state.margin = pr.height || 12;
    const mr = mapEl.getBoundingClientRect();
    const fr = frameCv.getBoundingClientRect();
    mapLeft = mr.left; mapTop = mr.top;
    frameW = fr.width; frameH = fr.height;
    frameOffX = mr.left - fr.left; frameOffY = mr.top - fr.top;
    frameMapW = mr.width; frameMapH = mr.height;
    const fcw = Math.round(frameW * state.dpr), fch = Math.round(frameH * state.dpr);
    if (frameCv.width !== fcw || frameCv.height !== fch) { frameCv.width = fcw; frameCv.height = fch; }
    const list = [];
    const add = (el, id, pad, feather, parts) => {
      if (!el || el.hidden) return;
      let r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) return;
      if (parts) {
        let { left, top, right, bottom } = r;
        for (const q of parts) {
          const s = q.getBoundingClientRect();
          if (!s.width) continue;
          left = Math.min(left, s.left); top = Math.min(top, s.top);
          right = Math.max(right, s.left + Math.max(s.width, q.scrollWidth || 0)); bottom = Math.max(bottom, s.bottom);
        }
        r = { left, top, right, bottom };
      }
      const b = { id, pad, x0: r.left - mr.left - pad, y0: r.top - mr.top - pad, x1: r.right - mr.left + pad, y1: r.bottom - mr.top + pad, feather };
      if (b.x1 > 0 && b.y1 > 0 && b.x0 < state.W && b.y0 < state.H) list.push(b);
    };
    add(titleBlock, "title", 8, 14, titleMains);
    add(dockEl, "dock", 5, 6);
    add(zoomEl, "zoom", 4, 0);
    add(legendEl, "legend", 5, 7);
    add(scaleEl, "scale", 6, 10);
    add(compassEl, "compass", 2, 8);
    add(attribEl, "attrib", 3, 6);
    panelObsY0 = Infinity;
    if (panel.open) {
      const pRect = panelRect();
      panelObsY0 = pRect.y0;
      list.push(pRect);
    }
    state.obstacles = list;
    obsN = list.length;
    if (obsN > obsX0.length) {
      obsX0 = new Float64Array(obsN * 2); obsY0 = new Float64Array(obsN * 2);
      obsX1 = new Float64Array(obsN * 2); obsY1 = new Float64Array(obsN * 2);
      obsZoom = new Uint8Array(obsN * 2);
    }
    for (let i = 0; i < obsN; i++) {
      const r = list[i];
      obsX0[i] = r.x0; obsY0[i] = r.y0; obsX1[i] = r.x1; obsY1[i] = r.y1;
      obsZoom[i] = r.id === "zoom" ? 1 : 0;
    }
    renderer.resize(state.W, state.H, state.dpr);
    const cw = Math.round(state.W * state.dpr), ch = Math.round(state.H * state.dpr);
    if (ovCv.width !== cw || ovCv.height !== ch) { ovCv.width = cw; ovCv.height = ch; }
    // blank paper under the furniture, feathered, so the engraving never runs under the text;
    // an engraved sea runs right up to the cartouches that carry their own paper
    const own = state.layer ? new Set(["legend", "zoom", "dock"]) : null;
    // over an engraved sea the clearings hug their text, as the halo of a label does
    const halos = own ? list.filter((r) => !own.has(r.id)).map((r) => {
      const k = r.pad * 0.5;
      return { x0: r.x0 + k, y0: r.y0 + k, x1: r.x1 - k, y1: r.y1 - k, feather: r.feather * 0.55 };
    }) : list;
    const key = cw + "x" + ch + "|" + (own ? "s|" : "") + halos.map((r) => [r.x0, r.y0, r.x1, r.y1, r.feather].map(Math.round).join(",")).join(";");
    if (key !== maskKey) {
      maskKey = key;
      maskCanvas = maskCanvas || document.createElement("canvas");
      maskCanvas.width = cw; maskCanvas.height = ch;
      const c = maskCanvas.getContext("2d");
      const dpr = state.dpr;
      c.setTransform(dpr, 0, 0, dpr, 0, 0);
      c.clearRect(0, 0, state.W, state.H);
      const boxes = [];
      for (const r of halos) {
        if (!r.feather) continue;
        const OFF = 30000, blur = r.feather;
        c.save();
        c.shadowColor = "#fff";
        c.shadowBlur = blur * dpr;
        c.shadowOffsetX = OFF * dpr;
        c.fillStyle = "#fff";
        const g = blur * 0.9;
        for (let k = 0; k < 2; k++) c.fillRect(r.x0 - g - OFF, r.y0 - g, r.x1 - r.x0 + 2 * g, r.y1 - r.y0 + 2 * g);
        c.restore();
        const pad = Math.ceil((g + blur * 2.5) * dpr);
        const bx0 = Math.max(0, Math.floor(r.x0 * dpr) - pad);
        const by0 = Math.max(0, Math.floor(r.y0 * dpr) - pad);
        const bx1 = Math.min(cw, Math.ceil(r.x1 * dpr) + pad);
        const by1 = Math.min(ch, Math.ceil(r.y1 * dpr) + pad);
        if (bx1 > bx0 && by1 > by0) boxes.push([bx0, by0, bx1, by1]);
      }
      // merge overlapping feathered bounds so drawOverlay blits only the painted strips once
      let merged = true;
      while (merged) {
        merged = false;
        for (let i = 0; i < boxes.length && !merged; i++) {
          for (let j = i + 1; j < boxes.length; j++) {
            const a = boxes[i], b = boxes[j];
            if (a[0] <= b[2] && a[2] >= b[0] && a[1] <= b[3] && a[3] >= b[1]) {
              a[0] = Math.min(a[0], b[0]); a[1] = Math.min(a[1], b[1]);
              a[2] = Math.max(a[2], b[2]); a[3] = Math.max(a[3], b[3]);
              boxes.splice(j, 1);
              merged = true;
              break;
            }
          }
        }
      }
      maskRects = new Int32Array(boxes.length * 4);
      for (let i = 0; i < boxes.length; i++) {
        const b = boxes[i];
        maskRects[i * 4] = b[0]; maskRects[i * 4 + 1] = b[1];
        maskRects[i * 4 + 2] = b[2] - b[0]; maskRects[i * 4 + 3] = b[3] - b[1];
      }
    }
    readScaleMetrics();
    glDirty = ovDirty = frameDirty = true;
  }
  function underFurniture(x, y) {
    for (let i = 0; i < obsN; i++) {
      if (!obsZoom[i] && x > obsX0[i] && x < obsX1[i] && y > obsY0[i] && y < obsY1[i]) return true;
    }
    return false;
  }
  function hitsObstacles(x0, y0, x1, y1, skipZoom) {
    for (let i = 0; i < obsN; i++) {
      if (skipZoom && obsZoom[i]) continue;
      if (x0 < obsX1[i] && x1 > obsX0[i] && y0 < obsY1[i] && y1 > obsY0[i]) return true;
    }
    return false;
  }

  /* ---------- home and limits ---------- */
  function computeHome() {
    const W = state.W, H = state.H;
    // the world from the Bering Strait to Fiji fills the width; on a tall screen, the band of
    // latitudes from 62 S to 80 N fills the height instead
    const zW = Math.log2(W / 256);
    const zH = Math.log2(H / (256 * (mercY(-62) - mercY(80))));
    const z = clamp(Math.max(zW, zH), 0.5, 6);
    const cx = state.compact && W < 700 ? (W < H ? 0.47 : 0.5) : 0.528;
    return clampView({ cx, cy: mercY(state.compact && W < H ? 30 : 24), z });
  }
  function computeLimits() {
    state.zMin = Math.max(0.3, state.home.z - 0.35);
    state.zMax = Z_MAX;
  }
  function clampView(v) {
    v.z = clamp(v.z, state.zMin, state.zMax);
    const S = 256 * Math.pow(2, v.z);
    const hh = state.H / 2 / S;
    const top = Y_TOP;
    let bot = Y_BOT;
    if (panel.open && state.sheet && panelObsY0 < Infinity) bot += Math.max(0, state.H - panelObsY0) / S;
    if (bot - top <= 2 * hh) v.cy = (top + bot) / 2;
    else v.cy = clamp(v.cy, top + hh, bot - hh);
    v.cx = v.cx - Math.floor(v.cx);
    return v;
  }

  /* ---------- frame loop ---------- */
  let lastT = 0;
  let lastDrawCx = NaN, lastDrawCy = NaN, lastDrawZ = NaN, lastDrawBand = NaN;
  let lastDrawMask = -1, lastDrawY0 = NaN, lastDrawY1 = NaN, lastDrawUn = -1, lastDrawD = "";
  let lastPending = 0;
  let pendingHover = false, pendingHoverX = 0, pendingHoverY = 0;
  const viewObj = { cx: 0, cy: 0, z: 0, W: 0, H: 0, dpr: 1, band: 0.35 };
  function armRaf() { if (!frameRaf) frameRaf = requestAnimationFrame(tick); }
  function schedule() { glDirty = ovDirty = frameDirty = scaleDirty = true; armRaf(); }
  function scheduleGL() { glDirty = true; armRaf(); }
  function scheduleOv() { ovDirty = true; armRaf(); }
  const labelFade = new Map();     // label key -> {a, gen}
  let fadesActive = false, fadeGen = 0;
  function tick(now) {
    frameRaf = 0;
    const dt = lastT ? Math.min(64, now - lastT) : 16;
    if (state.anim) stepAnim(now);
    if (state.inertia) stepInertia(now, dt);
    if (state.wheel) stepWheel(dt);
    syncFilterCache();
    if (pendingHover) {
      pendingHover = false;
      if (!state.anim && !state.inertia && !state.wheel) {
        const h = hitTest(pendingHoverX, pendingHoverY);
        if (h !== state.hover) {
          state.hover = h;
          mapEl.classList.toggle("pointing", h >= 0);
          ovDirty = true;
        }
      }
    }
    const v = state.view;
    const banding = stepBand(dt);
    const viewMoved = v.cx !== lastDrawCx || v.cy !== lastDrawCy || v.z !== lastDrawZ;
    const bandMoved = band.v !== lastDrawBand;
    const dKey = fDepth ? fD0 + "," + fD1 : "";
    const filtChanged = fClassMask !== lastDrawMask || fY0 !== lastDrawY0 || fY1 !== lastDrawY1 || (fUnnamed ? 1 : 0) !== lastDrawUn || dKey !== lastDrawD;
    if (viewMoved) { glDirty = ovDirty = frameDirty = true; }
    if (bandMoved || filtChanged) { glDirty = ovDirty = true; }
    if (fadesActive) ovDirty = true;
    const scaleNeeded = viewMoved || scaleDirty;
    if (glDirty || ovDirty || frameDirty || scaleNeeded) {
      lastT = now;
      const t0 = performance.now();
      if (glDirty) {
        viewObj.cx = v.cx; viewObj.cy = v.cy; viewObj.z = v.z;
        viewObj.W = state.W; viewObj.H = state.H; viewObj.dpr = state.dpr; viewObj.band = band.v;
        const r = renderer.draw(viewObj, filterObj);
        lastPending = r.pending + r.seaPending;
        glDirty = false;
      }
      if (ovDirty) {
        drawOverlay(dt);
        ovDirty = false;
      }
      if (scaleNeeded) {
        scaleDirty = false;
        if (state.layer === 3) { clearTimeout(floorScaleTimer); floorScaleTimer = setTimeout(syncFloorScale, 160); }
        if (updateScale()) {
          const pw = state.W, ph = state.H, pd = state.dpr;
          measure();
          if (state.W === pw && state.H === ph && state.dpr === pd) glDirty = false;
          scaleDirty = false;
          if (scaleTxtDirty) updateScale();
          drawOverlay(0);
          ovDirty = false;
        }
      }
      if (frameDirty) {
        drawFrame();
        frameDirty = false;
      }
      lastDrawCx = v.cx; lastDrawCy = v.cy; lastDrawZ = v.z; lastDrawBand = band.v;
      lastDrawMask = fClassMask; lastDrawY0 = fY0; lastDrawY1 = fY1; lastDrawUn = fUnnamed ? 1 : 0; lastDrawD = dKey;
      state.stats.frames++;
      state.stats.lastFrameMs = performance.now() - t0;
    }
    const moving = state.anim || state.inertia || state.wheel;
    if (moving || fadesActive || banding || lastPending > 0) {
      if (lastPending > 0) glDirty = true;
      frameRaf = requestAnimationFrame(tick);
    } else lastT = 0;
  }

  /* ---------- camera animation ---------- */
  // smooth zoom-and-pan between two views (van Wijk & Nuij), in world units; x takes the short way round
  function zoomPath(a, b) {
    const rho = 1.42;
    const ux0 = a.cx, uy0 = a.cy, w0 = state.W / (256 * Math.pow(2, a.z));
    const ux1 = a.cx + wrapDx(b.cx - a.cx), uy1 = b.cy, w1 = state.W / (256 * Math.pow(2, b.z));
    const dx = ux1 - ux0, dy = uy1 - uy0, d2 = dx * dx + dy * dy, d1 = Math.sqrt(d2);
    if (d2 < 1e-14) {
      const S = Math.log(w1 / w0) / rho;
      return {
        S: Math.abs(S),
        apply(t, out) {
          out.cx = ux0; out.cy = uy0;
          out.z = Math.log2(state.W / (256 * w0 * Math.exp(rho * t * S)));
        },
      };
    }
    const r2 = rho * rho, r4 = r2 * r2;
    const b0 = (w1 * w1 - w0 * w0 + r4 * d2) / (2 * w0 * r2 * d1);
    const b1 = (w1 * w1 - w0 * w0 - r4 * d2) / (2 * w1 * r2 * d1);
    const r0 = Math.log(Math.sqrt(b0 * b0 + 1) - b0), r1 = Math.log(Math.sqrt(b1 * b1 + 1) - b1);
    const S = (r1 - r0) / rho;
    const coshr0 = Math.cosh(r0), sinhr0 = Math.sinh(r0);
    const kU = w0 / (r2 * d1), w0c = w0 * coshr0;
    return {
      S: Math.abs(S),
      apply(t, out) {
        const arg = rho * t * S + r0;
        const u = kU * (coshr0 * Math.tanh(arg) - sinhr0);
        out.cx = ux0 + u * dx;
        out.cy = uy0 + u * dy;
        out.z = Math.log2(state.W / (256 * (w0c / Math.cosh(arg))));
      },
    };
  }
  function flyTo(target, ms) {
    stopInertia();
    state.wheel = null;
    const to = clampView({ cx: target.cx, cy: target.cy, z: target.z });
    if (MQ_REDUCED.matches || ms === 0) {
      Object.assign(state.view, to);
      state.anim = null;
      clearHover();
      schedule();
      return;
    }
    const from = { cx: state.view.cx, cy: state.view.cy, z: state.view.z };
    const path = zoomPath(from, to);
    const dur = ms || clamp(path.S * 520, 420, 2600);
    state.anim = { path, to, t0: performance.now(), dur };
    if (dur >= 420) renderer.coast.anticipate(to, state.W, state.H);
    clearHover();
    schedule();
  }
  const ahead = { cx: 0, cy: 0, z: 0 };
  const easeFlight = t => t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  function stepAnim(now) {
    const a = state.anim;
    const t = clamp((now - a.t0) / a.dur, 0, 1);
    if (a.dur >= 420 && t < 1) {
      a.path.apply(easeFlight(Math.min(1, t + 150 / a.dur)), ahead);
      renderer.coast.anticipate(clampView(ahead), state.W, state.H);
    }
    a.path.apply(easeFlight(t), state.view);
    if (t >= 1) { state.view.cx = a.to.cx; state.view.cy = a.to.cy; state.view.z = a.to.z; state.anim = null; }
    clampView(state.view);
  }
  function stopAnim() { if (state.anim) { state.anim = null; schedule(); } }

  function startInertia(vx, vy) {
    if (MQ_REDUCED.matches) return false;
    const sp = Math.hypot(vx, vy);
    if (sp < 0.2) return false;
    const k = Math.min(1, 3.2 / sp);
    state.inertia = { vx: vx * k, vy: vy * k };
    schedule();
    return true;
  }
  function stepInertia(now, dt) {
    const q = state.inertia;
    const f = Math.exp(-dt / 325);
    q.vx *= f; q.vy *= f;
    const S = S_();
    const cy = state.view.cy;
    state.view.cx -= (q.vx * dt) / S;
    state.view.cy -= (q.vy * dt) / S;
    clampView(state.view);
    if (Math.abs(cy - state.view.cy) < 1e-12) q.vy = 0;
    if (Math.hypot(q.vx, q.vy) < 0.02) state.inertia = null;
  }
  function stopInertia() { if (!state.inertia) return false; state.inertia = null; return true; }

  function zoomAt(px, py, z1) {
    const v = state.view;
    const S0 = 256 * Math.pow(2, v.z);
    const wx = v.cx + (px - state.W * 0.5) / S0;
    const wy = v.cy + (py - state.H * 0.5) / S0;
    const z = clamp(z1, state.zMin, state.zMax);
    const S = 256 * Math.pow(2, z);
    v.cx = wx - (px - state.W * 0.5) / S;
    v.cy = wy - (py - state.H * 0.5) / S;
    v.z = z;
    clampView(v);
  }
  function zoomBy(dz, px, py) {
    const v = state.view;
    const tx = px == null ? state.W / 2 : px, ty = py == null ? state.H / 2 : py;
    const [wx, wy] = screenToWorld(tx, ty);
    const z = clamp(v.z + dz, state.zMin, state.zMax);
    const S = 256 * Math.pow(2, z);
    flyTo({ z, cx: wx - (tx - state.W / 2) / S, cy: wy - (ty - state.H / 2) / S }, 360);
  }
  // a mouse wheel moves in notches: each notch glides to its zoom; a trackpad is followed exactly
  function stepWheel(dt) {
    const w = state.wheel;
    const k = 1 - Math.exp(-dt / 70);
    zoomAt(w.px, w.py, state.view.z + (w.target - state.view.z) * k);
    const atEdge = (state.view.z <= state.zMin + 1e-6 && w.target < state.view.z) || (state.view.z >= state.zMax - 1e-6 && w.target > state.view.z);
    if (Math.abs(w.target - state.view.z) < 0.002 || atEdge) state.wheel = null;
  }

  /* ---------- the frame: triple rule, neatline, ticks ---------- */
  function drawFrame() {
    if (!frameCv.width || !frameCv.height || !frameMapW || !frameMapH) return;
    const dpr = state.dpr;
    frameCtx.setTransform(1, 0, 0, 1, 0, 0);
    frameCtx.clearRect(0, 0, frameCv.width, frameCv.height);
    frameCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const x0 = frameOffX, y0 = frameOffY, w = frameMapW, h = frameMapH, x1 = x0 + w, y1 = y0 + h;
    const bandPx = state.band, neat = 1.5, R = state.rule;
    frameCtx.strokeStyle = "#1f1b18";
    frameCtx.lineWidth = neat;
    frameCtx.strokeRect(x0 - neat * 0.5, y0 - neat * 0.5, w + neat, h + neat);
    const o = neat + bandPx;
    frameCtx.lineWidth = 1;
    const d1 = o + 0.5, d3 = o + R - 0.5;
    frameCtx.strokeRect(x0 - d1, y0 - d1, w + 2 * d1, h + 2 * d1);
    frameCtx.strokeRect(x0 - d3, y0 - d3, w + 2 * d3, h + 2 * d3);
    const d2 = o + R * 0.5;
    frameCtx.lineWidth = R >= 8 ? 2 : 1.6;
    frameCtx.strokeRect(x0 - d2, y0 - d2, w + 2 * d2, h + 2 * d2);
    // ticks on the band: every graticule step, longer on the labelled lines
    updateGrat();
    frameCtx.lineWidth = 0.8;
    const minor = bandPx * 0.36, major = bandPx * 0.62;
    const topY = y0 - neat, botY = y1 + neat, leftX = x0 - neat, rightX = x1 + neat;
    for (let li = 0; li < gratActive; li++) {
      const lv = gratLevels[li];
      if (lv.tickA < 0.02) continue;
      frameCtx.strokeStyle = lv.tickStyle;
      frameCtx.beginPath();
      const lp = lv.lonPos, lm = lv.lonMaj, ln = lv.lonN;
      for (let i = 0; i < ln; i++) {
        const px = x0 + lp[i], len = lm[i] ? major : minor;
        frameCtx.moveTo(px, topY); frameCtx.lineTo(px, topY - len);
        frameCtx.moveTo(px, botY); frameCtx.lineTo(px, botY + len);
      }
      const ap = lv.latPos, am = lv.latMaj, an = lv.latN;
      for (let i = 0; i < an; i++) {
        const py = y0 + ap[i], len = am[i] ? major : minor;
        frameCtx.moveTo(leftX, py); frameCtx.lineTo(leftX - len, py);
        frameCtx.moveTo(rightX, py); frameCtx.lineTo(rightX + len, py);
      }
      frameCtx.stroke();
    }
  }

  /* ---------- graticule: steps fade in as they gain room ---------- */
  const STEPS = [30, 10, 5, 2, 1, 0.5, 0.25, 1 / 6, 1 / 12];
  const gratLevels = STEPS.map((step) => ({
    step, a: 0, tickA: 0, labelA: 0,
    lastAQ: -1, strokeStyle: "", lastTQ: -1, tickStyle: "",
    lonPos: new Float64Array(256), lonVal: new Float64Array(256), lonMaj: new Uint8Array(256), lonN: 0,
    latPos: new Float64Array(256), latVal: new Float64Array(256), latMaj: new Uint8Array(256), latN: 0,
  }));
  let gratActive = 0;
  let gratCx = NaN, gratCy = NaN, gratZ = NaN, gratW = -1, gratH = -1;
  const isMult = (v, st) => Math.abs(v / st - Math.round(v / st)) < 1e-6;
  function isCoarserStep(v, li) {
    for (let p = 0; p < li; p++) if (isMult(v, STEPS[p])) return true;
    return false;
  }
  function updateGrat() {
    const v = state.view, W = state.W, H = state.H;
    if (v.cx === gratCx && v.cy === gratCy && v.z === gratZ && W === gratW && H === gratH) return;
    gratCx = v.cx; gratCy = v.cy; gratZ = v.z; gratW = W; gratH = H;
    const S = 256 * Math.pow(2, v.z);
    const invS = 1 / S, halfW = W * 0.5, halfH = H * 0.5;
    const pxDeg = S / 360;
    const lo0 = (v.cx - halfW * invS) * 360 - 180;
    const lo1 = (v.cx + halfW * invS) * 360 - 180;
    const la0 = latOfY(v.cy + halfH * invS);
    const la1 = latOfY(v.cy - halfH * invS);
    let active = 0;
    for (let li = 0; li < STEPS.length; li++) {
      const lv = gratLevels[li];
      const st = lv.step;
      const sp = st * pxDeg;
      const ta = smooth(9, 16, sp);
      if (ta <= 0.001) {
        lv.a = lv.tickA = lv.labelA = 0;
        lv.lonN = lv.latN = 0;
        break; // STEPS is strictly decreasing
      }
      active = li + 1;
      const a = smooth(70, 130, sp);
      lv.a = a;
      lv.tickA = ta;
      lv.labelA = smooth(85, 140, sp);
      const aQ = Math.round(0.3 * a * 1000);
      if (aQ !== lv.lastAQ) { lv.lastAQ = aQ; lv.strokeStyle = "rgba(38,33,28," + (aQ / 1000).toFixed(3) + ")"; }
      const tQ = Math.round(ta * 1000);
      if (tQ !== lv.lastTQ) { lv.lastTQ = tQ; lv.tickStyle = "rgba(31,27,24," + (tQ / 1000).toFixed(3) + ")"; }
      let ln = 0;
      const invSt = 1 / st;
      let kLo = Math.ceil(lo0 * invSt);
      for (let lo = kLo * st; lo <= lo1 + 1e-9; lo = ++kLo * st) {
        if (ln >= lv.lonPos.length) {
          const cap = lv.lonPos.length * 2;
          const np = new Float64Array(cap), nv = new Float64Array(cap), nm = new Uint8Array(cap);
          np.set(lv.lonPos); nv.set(lv.lonVal); nm.set(lv.lonMaj);
          lv.lonPos = np; lv.lonVal = nv; lv.lonMaj = nm;
        }
        lv.lonPos[ln] = ((lo + 180) / 360 - v.cx) * S + halfW;
        lv.lonVal[ln] = lo;
        lv.lonMaj[ln] = st >= 10 || isCoarserStep(lo, li) ? 1 : 0;
        ln++;
      }
      lv.lonN = ln;
      let an = 0;
      let kLa = Math.ceil(la0 * invSt);
      for (let la = kLa * st; la <= la1 + 1e-9; la = ++kLa * st) {
        if (Math.abs(la) > 85) continue;
        if (an >= lv.latPos.length) {
          const cap = lv.latPos.length * 2;
          const np = new Float64Array(cap), nv = new Float64Array(cap), nm = new Uint8Array(cap);
          np.set(lv.latPos); nv.set(lv.latVal); nm.set(lv.latMaj);
          lv.latPos = np; lv.latVal = nv; lv.latMaj = nm;
        }
        lv.latPos[an] = (mercY(la) - v.cy) * S + halfH;
        lv.latVal[an] = la;
        lv.latMaj[an] = st >= 10 || isCoarserStep(la, li) ? 1 : 0;
        an++;
      }
      lv.latN = an;
    }
    gratActive = active;
  }
  function fmtDeg(a) {
    let d = Math.floor(a + 1e-7);
    let m = Math.round((a - d) * 60);
    if (m === 60) { d += 1; m = 0; }
    return d + "°" + (m ? String(m).padStart(2, "0") + "′" : "");
  }
  const lonStrCache = new Map(), latStrCache = new Map();
  function fmtLon(v) {
    let a = (((v + 180) % 360) + 360) % 360 - 180;
    if (Math.abs(a + 180) < 1e-9) a = 180;
    const key = Math.round(a * 60);
    let s = lonStrCache.get(key);
    if (s === undefined) {
      s = fmtDeg(Math.abs(a)) + (Math.abs(a) < 1e-9 || Math.abs(Math.abs(a) - 180) < 1e-9 ? "" : a > 0 ? "E" : "W");
      if (lonStrCache.size >= 4096) lonStrCache.clear();
      lonStrCache.set(key, s);
    }
    return s;
  }
  function fmtLat(v) {
    const key = Math.round(v * 60);
    let s = latStrCache.get(key);
    if (s === undefined) {
      s = fmtDeg(Math.abs(v)) + (Math.abs(v) < 1e-9 ? "" : v > 0 ? "N" : "S");
      if (latStrCache.size >= 4096) latStrCache.clear();
      latStrCache.set(key, s);
    }
    return s;
  }

  /* ---------- cached label sprites (single atlas, two-phase blit) and precomputed place tables ---------- */
  const ATLAS_W = 2048, ATLAS_H = 1024, ATLAS_PER_FRAME = 8;
  const atlasCv = document.createElement("canvas");
  atlasCv.width = ATLAS_W; atlasCv.height = ATLAS_H;
  const atlasCtx = atlasCv.getContext("2d");
  let atlasDpr = 0, shelfX = 1, shelfY = 1, shelfH = 0, atlasResetPending = false, atlasBudget = ATLAS_PER_FRAME;
  let atlasFont = "", atlasLS = "";
  const gratWCache = new Map();
  const gratSprites = new Map();
  let seaList = [], townWX = null, townWY = null, townZ = null, townNm = null, townW = null, townSprites = null;

  // flat blit queue so every atlas write finishes before any drawImage(atlasCv) reads it (avoids CoW flushes)
  let bqCap = 512, bqN = 0;
  let bqKind = new Uint8Array(bqCap); // 0=sprite, 1=grat, 3=water, 4=town
  let bqSp = new Array(bqCap).fill(null);
  let bqRef = new Array(bqCap).fill(null);
  let bqX = new Float64Array(bqCap), bqY = new Float64Array(bqCap);
  let bqW = new Float64Array(bqCap), bqH = new Float64Array(bqCap);
  let bqA = new Float64Array(bqCap);
  let bqDx = new Float64Array(bqCap), bqDy = new Float64Array(bqCap);
  function growBlitQueue() {
    const nc = bqCap * 2;
    const growU8 = (a) => { const b = new Uint8Array(nc); b.set(a); return b; };
    const growF64 = (a) => { const b = new Float64Array(nc); b.set(a); return b; };
    bqKind = growU8(bqKind);
    bqSp.length = nc; bqRef.length = nc;
    bqX = growF64(bqX); bqY = growF64(bqY);
    bqW = growF64(bqW); bqH = growF64(bqH);
    bqA = growF64(bqA); bqDx = growF64(bqDx); bqDy = growF64(bqDy);
    bqCap = nc;
  }
  function pushBlit(sp, x, y, w, h, a, dx, dy) {
    if (bqN === bqCap) growBlitQueue();
    const k = bqN++;
    bqKind[k] = 0; bqSp[k] = sp;
    bqX[k] = x; bqY[k] = y; bqW[k] = w; bqH[k] = h; bqA[k] = a; bqDx[k] = dx; bqDy[k] = dy;
  }
  function pushFallback(kind, ref, x, y, w, h, a) {
    if (bqN === bqCap) growBlitQueue();
    const k = bqN++;
    bqKind[k] = kind; bqRef[k] = ref;
    bqX[k] = x; bqY[k] = y; bqW[k] = w; bqH[k] = h; bqA[k] = a;
  }

  function resetSpriteAtlas() {
    atlasDpr = state.dpr;
    shelfX = 1; shelfY = 1; shelfH = 0;
    atlasResetPending = false;
    atlasFont = ""; atlasLS = "";
    atlasCtx.setTransform(1, 0, 0, 1, 0, 0);
    atlasCtx.clearRect(0, 0, ATLAS_W, ATLAS_H);
    gratSprites.clear();
    if (townSprites) townSprites.fill(null);
    for (let i = 0; i < seaList.length; i++) seaList[i].sprite = null;
  }
  function setAtlasText(font, ls) {
    if (atlasFont !== font) { atlasCtx.font = font; atlasFont = font; }
    if (hasLetterSpacing && atlasLS !== ls) { atlasCtx.letterSpacing = ls; atlasLS = ls; }
  }
  function allocSprite(cssW, cssH) {
    if (atlasBudget <= 0) return null;
    const dpr = atlasDpr || state.dpr;
    const pw = Math.ceil(cssW * dpr), ph = Math.ceil(cssH * dpr);
    if (pw <= 0 || ph <= 0 || pw + 2 > ATLAS_W || ph + 2 > ATLAS_H) return null;
    if (shelfX + pw + 1 > ATLAS_W) { shelfX = 1; shelfY += shelfH + 1; shelfH = 0; }
    if (shelfY + ph + 1 > ATLAS_H) { atlasResetPending = true; return null; }
    atlasBudget--;
    const sx = shelfX, sy = shelfY;
    shelfX += pw + 1;
    if (ph > shelfH) shelfH = ph;
    atlasCtx.setTransform(dpr, 0, 0, dpr, sx, sy);
    return { sx, sy, pw, ph, w: pw / dpr, h: ph / dpr };
  }
  function gratTextW(txt) {
    let tw = gratWCache.get(txt);
    if (tw === undefined) {
      if (measureFont !== FONT.grat) { measureCtx.font = FONT.grat; measureFont = FONT.grat; }
      if (hasLetterSpacing && measureLS !== "0.7px") { measureCtx.letterSpacing = "0.7px"; measureLS = "0.7px"; }
      tw = measureCtx.measureText(txt).width;
      if (gratWCache.size >= 4096) gratWCache.clear();
      gratWCache.set(txt, tw);
    }
    return tw;
  }
  function getGratSprite(txt, tw) {
    let sp = gratSprites.get(txt);
    if (sp) return sp;
    const boxW = tw + 6;
    sp = allocSprite(boxW, 14);
    if (!sp) return null;
    setAtlasText(FONT.grat, "0.7px");
    atlasCtx.textBaseline = "middle";
    atlasCtx.textAlign = "left";
    atlasCtx.fillStyle = "#fff";
    atlasCtx.fillRect(0, 0, boxW, 14);
    atlasCtx.fillStyle = "#3b352f";
    atlasCtx.fillText(txt, 3, 7.5);
    gratSprites.set(txt, sp);
    return sp;
  }
  function getTownSprite(i, nm, tw) {
    let sp = townSprites[i];
    if (sp) return sp;
    sp = allocSprite(5 + 6.5 + tw + 4, 16);
    if (!sp) return null;
    atlasCtx.strokeStyle = "#1f1b18";
    atlasCtx.lineWidth = 0.9;
    atlasCtx.beginPath();
    atlasCtx.arc(5, 8, 3.3, 0, 6.2832);
    atlasCtx.stroke();
    atlasCtx.fillStyle = "#1f1b18";
    atlasCtx.beginPath();
    atlasCtx.arc(5, 8, 1.15, 0, 6.2832);
    atlasCtx.fill();
    setAtlasText(FONT.town, "0.2px");
    atlasCtx.textBaseline = "middle";
    atlasCtx.textAlign = "left";
    atlasCtx.lineJoin = "round";
    atlasCtx.lineWidth = 2.6;
    atlasCtx.strokeStyle = "rgba(255,255,255,0.85)";
    atlasCtx.strokeText(nm, 11.5, 8.5);
    atlasCtx.fillText(nm, 11.5, 8.5);
    townSprites[i] = sp;
    return sp;
  }
  function getWaterSprite(s) {
    let sp = s.sprite;
    if (sp) return sp;
    const ref = s.size;
    sp = allocSprite(Math.ceil(s.uTotal * ref + ref * 1.6), Math.ceil(ref * 1.8));
    if (!sp) return null;
    setAtlasText(ref.toFixed(2) + "px 'IM Fell English', Georgia, serif", "0px");
    atlasCtx.fillStyle = "#2a2622";
    atlasCtx.textAlign = "center";
    atlasCtx.textBaseline = "middle";
    const ox = sp.w * 0.5, oy = sp.h * 0.5;
    for (let i = 0; i < s.chars.length; i++) atlasCtx.fillText(s.chars[i], ox + s.uOff[i] * ref, oy);
    s.sprite = sp;
    return sp;
  }
  function flushBlits(ctx, dpr) {
    let curA = 1, rotated = false, dirtyStyle = false, fbKind = 0;
    for (let k = 0; k < bqN; k++) {
      const a = bqA[k];
      if (a !== curA) { ctx.globalAlpha = a; curA = a; }
      const kind = bqKind[k];
      if (kind === 0) {
        const sp = bqSp[k];
        const dx = bqDx[k], dy = bqDy[k];
        if (dx === 1 && dy === 0) {
          if (rotated) { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); rotated = false; }
          ctx.drawImage(atlasCv, sp.sx, sp.sy, sp.pw, sp.ph, bqX[k], bqY[k], bqW[k], bqH[k]);
        } else {
          ctx.setTransform(dpr * dx, dpr * dy, -dpr * dy, dpr * dx, bqX[k] * dpr, bqY[k] * dpr);
          ctx.drawImage(atlasCv, sp.sx, sp.sy, sp.pw, sp.ph, -bqW[k] * 0.5, -bqH[k] * 0.5, bqW[k], bqH[k]);
          rotated = true;
        }
      } else {
        if (rotated) { ctx.setTransform(dpr, 0, 0, dpr, 0, 0); rotated = false; }
        dirtyStyle = true;
        const ref = bqRef[k], x = bqX[k], y = bqY[k];
        if (kind === 1) {
          if (fbKind !== 1) {
            ctx.font = FONT.grat;
            if (hasLetterSpacing) ctx.letterSpacing = "0.7px";
            ctx.textBaseline = "middle"; ctx.textAlign = "left";
            fbKind = 1;
          }
          ctx.fillStyle = "#fff"; ctx.fillRect(x, y, bqW[k], 14);
          ctx.fillStyle = "#3b352f"; ctx.fillText(ref, x + 3, y + 7.5);
        } else if (kind === 3) {
          const sz = bqW[k];
          ctx.font = sz.toFixed(2) + "px 'IM Fell English', Georgia, serif";
          if (hasLetterSpacing) ctx.letterSpacing = "0px";
          ctx.fillStyle = "#2a2622"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
          ctx.setTransform(dpr * ref.dx, dpr * ref.dy, -dpr * ref.dy, dpr * ref.dx, x * dpr, y * dpr);
          for (let i = 0; i < ref.chars.length; i++) ctx.fillText(ref.chars[i], ref.uOff[i] * sz, 0);
          rotated = true;
          fbKind = 0;
        } else if (kind === 4) {
          if (fbKind !== 4) {
            ctx.font = FONT.town;
            if (hasLetterSpacing) ctx.letterSpacing = "0.2px";
            ctx.textBaseline = "middle"; ctx.textAlign = "left";
            ctx.lineJoin = "round"; ctx.fillStyle = "#1f1b18";
            fbKind = 4;
          }
          ctx.strokeStyle = "#1f1b18"; ctx.lineWidth = 0.9;
          ctx.beginPath(); ctx.arc(x, y, 3.3, 0, 6.2832); ctx.stroke();
          ctx.beginPath(); ctx.arc(x, y, 1.15, 0, 6.2832); ctx.fill();
          ctx.lineWidth = 2.6; ctx.strokeStyle = "rgba(255,255,255,0.85)";
          ctx.strokeText(ref, x + 6.5, y + 0.5);
          ctx.fillText(ref, x + 6.5, y + 0.5);
        }
        bqRef[k] = null;
      }
      bqSp[k] = null;
    }
    bqN = 0;
    if (rotated) ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (curA !== 1) ctx.globalAlpha = 1;
    if (dirtyStyle) {
      if (hasLetterSpacing) ctx.letterSpacing = "0px";
      ctx.lineJoin = "miter";
    }
  }
  function initMetaCaches() {
    // precompute sea Mercator coordinates and unit-size letter offsets (measured once after fonts load)
    const unitW = new Map();
    const uFont = "100px 'IM Fell English', Georgia, serif";
    measureCtx.font = uFont; measureFont = uFont;
    if (hasLetterSpacing) { measureCtx.letterSpacing = "0px"; measureLS = "0px"; }
    seaList = [];
    for (let li = 0; li < META.seas.length; li++) {
      const L = META.seas[li];
      const raw = Array.from(L.name);
      const ws = new Float64Array(raw.length);
      let uTotal = 0;
      for (let i = 0; i < raw.length; i++) {
        const ch = raw[i];
        let uw;
        if (ch === " ") uw = 0.34;
        else {
          uw = unitW.get(ch);
          if (uw === undefined) { uw = measureCtx.measureText(ch).width * 0.01; unitW.set(ch, uw); }
        }
        ws[i] = uw;
        uTotal += uw;
      }
      uTotal += L.track * (raw.length - 1);
      const chars = [];
      const offs = [];
      let pos = -uTotal * 0.5;
      for (let i = 0; i < raw.length; i++) {
        const c = pos + ws[i] * 0.5;
        pos += ws[i] + L.track;
        if (raw[i] !== " ") { chars.push(raw[i]); offs.push(c); }
      }
      if (!chars.length) continue;
      const ang = (L.a * Math.PI) / 180;
      seaList.push({
        key: "w" + li, wx: (L.lon + 180) / 360, wy: mercY(L.lat),
        dx: Math.cos(ang), dy: Math.sin(ang), angle0: L.a === 0,
        z0: L.z0, z1: L.z1, size: L.size, isOcean: L.kind === "ocean",
        worldScale: L.rank === -1 && L.z0 <= 2.5 ? clamp(0.5 + 0.14 * (L.z0 - 2), 0.5, 1) : 0,
        chars, uOff: Float64Array.from(offs), uTotal, uHalfSpan: uTotal * 0.5 + 0.5,
        sprite: null,
      });
    }
    const towns = META.towns;
    const nt = towns.length;
    townWX = new Float64Array(nt); townWY = new Float64Array(nt); townZ = new Float32Array(nt);
    townNm = new Array(nt); townW = new Float32Array(nt); townW.fill(-1);
    townSprites = new Array(nt).fill(null);
    for (let i = 0; i < nt; i++) {
      const t = towns[i];
      townNm[i] = t[0].toUpperCase();
      townWY[i] = mercY(t[1]);
      townWX[i] = (t[2] + 180) / 360;
      townZ[i] = t[3];
    }
    // warm the town font face once at startup so the first zoom into coastal towns does not stall on CoreText/HarfBuzz
    textW("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", FONT.town);
    textW("0123456789°′NSEW", FONT.grat);
    atlasCtx.font = FONT.town;
    atlasCtx.strokeText("A", 4, 12);
    atlasCtx.fillText("A", 4, 12);
    resetSpriteAtlas();
  }

  /* ---------- flat collision buffer (reused each frame) ---------- */
  let pX0 = new Float64Array(512), pY0 = new Float64Array(512), pX1 = new Float64Array(512), pY1 = new Float64Array(512), pN = 0;
  function pushPlaced(x0, y0, x1, y1) {
    if (pN >= pX0.length) {
      const cap = pX0.length * 2;
      const a0 = new Float64Array(cap), b0 = new Float64Array(cap), a1 = new Float64Array(cap), b1 = new Float64Array(cap);
      a0.set(pX0); b0.set(pY0); a1.set(pX1); b1.set(pY1);
      pX0 = a0; pY0 = b0; pX1 = a1; pY1 = b1;
    }
    pX0[pN] = x0; pY0[pN] = y0; pX1[pN] = x1; pY1[pN] = y1;
    pN++;
  }
  function hitsPlaced(x0, y0, x1, y1) {
    for (let i = 0; i < pN; i++) {
      if (x0 < pX1[i] && x1 > pX0[i] && y0 < pY1[i] && y1 > pY0[i]) return true;
    }
    return false;
  }

  /* ---------- lettering over the map ---------- */
  function fadeTo(key, target, dt) {
    let f = labelFade.get(key);
    if (!f) {
      if (target === 0) return 0;
      f = { a: MQ_REDUCED.matches ? target : 0, gen: fadeGen };
      labelFade.set(key, f);
    }
    const k = MQ_REDUCED.matches ? 1 : 1 - Math.exp(-dt / 140);
    f.a += (target - f.a) * k;
    if (Math.abs(target - f.a) < 0.01) f.a = target;
    else fadesActive = true;
    f.gen = fadeGen;
    return f.a;
  }

  const _gbX0 = new Float64Array(256), _gbY0 = new Float64Array(256), _gbX1 = new Float64Array(256), _gbY1 = new Float64Array(256);
  const _wgx = new Float64Array(64), _wgy = new Float64Array(64);
  const _staleKeys = [];
  const _collectStale = (f, k) => { if (f.gen !== fadeGen) _staleKeys.push(k); };

  function drawOverlay(dt) {
    fadesActive = false;
    fadeGen++;
    const ctx = ovCtx;
    const dpr = state.dpr, W = state.W, H = state.H, z = state.view.z;
    if (atlasDpr !== dpr || atlasResetPending) resetSpriteAtlas();
    atlasBudget = ATLAS_PER_FRAME;
    bqN = 0;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.clearRect(0, 0, ovCv.width, ovCv.height);
    if (state.voyage && panel.open && panel.mode === "record" && state.voyage.i === state.selected) {
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      drawVoyageLegs(ctx);
      ctx.setTransform(1, 0, 0, 1, 0, 0);
    }
    if (maskCanvas && maskRects.length) {
      for (let i = 0; i < maskRects.length; i += 4) {
        const rx = maskRects[i], ry = maskRects[i + 1], rw = maskRects[i + 2], rh = maskRects[i + 3];
        ctx.drawImage(maskCanvas, rx, ry, rw, rh, rx, ry, rw, rh);
      }
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    pN = 0;
    for (let i = 0; i < obsN; i++) pushPlaced(obsX0[i], obsY0[i], obsX1[i], obsY1[i]);

    /* graticule: a line is drawn once, at the strength of the coarsest step it belongs to */
    updateGrat();
    ctx.lineWidth = 0.7;
    for (let li = 0; li < gratActive; li++) {
      const lv = gratLevels[li];
      if (lv.a < 0.01) continue;
      ctx.strokeStyle = lv.strokeStyle;
      ctx.beginPath();
      const lp = lv.lonPos, lva = lv.lonVal, ln = lv.lonN;
      let any = false;
      for (let i = 0; i < ln; i++) {
        if (li > 0 && isCoarserStep(lva[i], li)) continue;
        const pos = lp[i];
        ctx.moveTo(pos, 0); ctx.lineTo(pos, H);
        any = true;
      }
      const ap = lv.latPos, ava = lv.latVal, an = lv.latN;
      for (let i = 0; i < an; i++) {
        if (li > 0 && isCoarserStep(ava[i], li)) continue;
        const pos = ap[i];
        ctx.moveTo(0, pos); ctx.lineTo(W, pos);
        any = true;
      }
      if (any) ctx.stroke();
    }
    // degree labels inside the neatline: latitudes on the left, longitudes along the foot
    let gbN = 0;
    for (let li = 0; li < gratActive; li++) {
      const lv = gratLevels[li];
      const a = lv.labelA;
      if (a < 0.02) continue;
      for (let axis = 0; axis < 2; axis++) {
        const posA = axis === 0 ? lv.latPos : lv.lonPos;
        const valA = axis === 0 ? lv.latVal : lv.lonVal;
        const cnt = axis === 0 ? lv.latN : lv.lonN;
        for (let i = 0; i < cnt && gbN < 256; i++) {
          const txt = axis === 0 ? fmtLat(valA[i]) : fmtLon(valA[i]);
          const w = gratTextW(txt);
          const bx = axis === 0 ? 7 : posA[i] - w * 0.5;
          const y = axis === 0 ? posA[i] : H - 9;
          const x0 = bx - 3, y0 = y - 7, x1 = bx + w + 3, y1 = y + 7;
          if (x0 < 0 || x1 > W || y0 < 0 || y1 > H) continue;
          if (hitsObstacles(x0, y0, x1, y1, true)) continue;
          let blocked = false;
          for (let j = 0; j < gbN; j++) {
            if (x0 < _gbX1[j] && x1 > _gbX0[j] && y0 < _gbY1[j] && y1 > _gbY0[j]) { blocked = true; break; }
          }
          if (blocked) continue;
          const sp = getGratSprite(txt, w);
          if (sp) pushBlit(sp, x0, y0, sp.w, sp.h, a, 1, 0);
          else pushFallback(1, txt, x0, y0, w + 6, 14, a);
          _gbX0[gbN] = x0; _gbY0[gbN] = y0; _gbX1[gbN] = x1; _gbY1[gbN] = y1;
          gbN++;
        }
      }
    }
    for (let i = 0; i < gbN; i++) pushPlaced(_gbX0[i], _gbY0[i], _gbX1[i], _gbY1[i]);

    const S = 256 * Math.pow(2, z);
    if (state.voyage && panel.open && panel.mode === "record" && state.voyage.i === state.selected) placeVoyagePorts();
    drawWaters(z, S, dt);
    drawTowns(z, S);
    if (bqN) flushBlits(ctx, dpr);
    if (voyagePortN) drawVoyagePorts(ctx);
    drawNote(ctx);
    drawFocus(ctx);
    if (labelFade.size) {
      _staleKeys.length = 0;
      labelFade.forEach(_collectStale);
      for (let i = 0; i < _staleKeys.length; i++) labelFade.delete(_staleKeys[i]);
    }
  }

  function drawWaters(z, S, dt) {
    const W = state.W, H = state.H, halfW = W * 0.5, halfH = H * 0.5;
    const vcx = state.view.cx, vcy = state.view.cy, bv = band.v;
    const scOcean = clamp(0.5 + 0.14 * (z - 2), 0.5, 1);
    const scSea = clamp(0.8 + 0.05 * (z - 4), 0.8, 1);
    for (let li = 0; li < seaList.length; li++) {
      const s = seaList[li];
      // At small widths, keep the ocean title inside its verified footprint.
      const small = s.worldScale && z < s.z0;
      const baseScale = small ? s.worldScale * 2 ** (z - s.z0) : s.isOcean ? scOcean : scSea;
      const sc = s.worldScale ? baseScale * (0.87 + 0.13 * smooth(s.z0, s.z0 + 0.6, z)) : baseScale;
      const enter = small ? smooth(9, 11, s.size * sc) : smooth(s.z0 - bv, s.z0, z);
      const zin = enter * (1 - smooth(s.z1, s.z1 + bv, z));
      if (zin <= 0 && !labelFade.has(s.key)) continue;
      const size = s.size * sc;
      const ddx = s.wx - vcx;
      const cx = halfW + (ddx - Math.round(ddx)) * S;
      const cy = halfH + (s.wy - vcy) * S;
      const span = size * s.uHalfSpan;
      if (cx + span < 4 || cx - span > W - 4 || cy + span < 4 || cy - span > H - 4) {
        if (labelFade.has(s.key)) fadeTo(s.key, 0, dt);
        continue;
      }
      const dx = s.dx, dy = s.dy, uOff = s.uOff, nc = s.chars.length;
      const r = size * 0.42;
      let ok = zin > 0;
      if (ok) {
        const f0 = uOff[0] * size, f1 = uOff[nc - 1] * size;
        const ex0 = cx + dx * f0, ey0 = cy + dy * f0, ex1 = cx + dx * f1, ey1 = cy + dy * f1;
        if ((ex0 < ex1 ? ex0 : ex1) + r < 4 || (ex0 > ex1 ? ex0 : ex1) - r > W - 4 ||
            (ey0 < ey1 ? ey0 : ey1) + r < 4 || (ey0 > ey1 ? ey0 : ey1) - r > H - 4) ok = false;
      }
      if (ok) {
        const r3 = r + 3;
        for (let i = 0; i < nc; i++) {
          const c = uOff[i] * size;
          const gx = cx + dx * c, gy = cy + dy * c;
          _wgx[i] = gx; _wgy[i] = gy;
          if (hitsPlaced(gx - r3, gy - r3, gx + r3, gy + r3)) { ok = false; break; }
        }
      }
      const a = fadeTo(s.key, ok ? zin : 0, dt);
      if (a < 0.01) continue;
      if (ok) {
        for (let i = 0; i < nc; i++) pushPlaced(_wgx[i] - r, _wgy[i] - r, _wgx[i] + r, _wgy[i] + r);
      }
      const sp = getWaterSprite(s);
      if (sp) {
        const dw = sp.w * sc, dh = sp.h * sc;
        if (s.angle0) pushBlit(sp, cx - dw * 0.5, cy - dh * 0.5, dw, dh, a, 1, 0);
        else pushBlit(sp, cx, cy, dw, dh, a, dx, dy);
      } else pushFallback(3, s, cx, cy, size, 0, a);
    }
  }

  function drawTowns(z, S) {
    if (!townWX) return;
    const W = state.W, H = state.H, halfW = W * 0.5, halfH = H * 0.5;
    const vcx = state.view.cx, vcy = state.view.cy, bv = band.v, zLim = z + bv + 0.001;
    const nt = townWX.length;
    for (let i = 0; i < nt; i++) {
      const tz = townZ[i];
      if (tz > zLim) break;          // sorted by the zoom they appear at
      const ddx = townWX[i] - vcx;
      const sx = halfW + (ddx - Math.round(ddx)) * S;
      if (sx < -80 || sx > W + 10) continue;
      const sy = halfH + (townWY[i] - vcy) * S;
      if (sy < -10 || sy > H + 10) continue;
      const nm = townNm[i];
      let tw = townW[i];
      if (tw < 0) { tw = textW(nm, FONT.town) + nm.length * 0.2; townW[i] = tw; }
      const x0 = sx - 4.5, y0 = sy - 6, x1 = sx + 7 + tw, y1 = sy + 6;
      if (x0 <= 2 || x1 >= W - 2 || y0 <= 2 || y1 >= H - 2 || hitsObstacles(x0, y0, x1, y1, true)) continue;
      if (voyagePortN && hitsVoyagePort(x0, y0, x1, y1)) continue;   // the port of a voyage names itself
      const a = smooth(tz - bv, tz, z);
      if (a < 0.01) continue;
      pushPlaced(x0, y0, x1, y1);
      const sp = getTownSprite(i, nm, tw);
      if (sp) pushBlit(sp, sx - 5, sy - 8, sp.w, sp.h, a, 1, 0);
      else pushFallback(4, nm, sx, sy, 0, 0, a);
    }
  }

  /* ---------- the chosen vessel: ring and name ---------- */
  const EMPTY_DASH = [], SEL_DASH = [2, 2.4];
  const _plX0 = new Float64Array(8), _plY0 = new Float64Array(8), _plX1 = new Float64Array(8), _plY1 = new Float64Array(8);
  function drawRing(ctx, i, kind) {
    const m = markInto(i, _m);
    ctx.strokeStyle = "#a52c27";
    ctx.beginPath();
    if (kind === 2) {
      ctx.lineWidth = 1;
      ctx.arc(m.x, m.y, m.kind === "dot" ? Math.max(6.5, m.r + 4) : 15.5, 0, 6.2832);
      ctx.stroke();
      return;
    }
    ctx.lineWidth = kind === 1 ? 0.9 : 1.2;
    ctx.arc(m.x, m.y, m.kind === "dot" ? 11 : 19, 0, 6.2832);
    ctx.stroke();
    if (kind === 0) {
      ctx.lineWidth = 0.6;
      ctx.setLineDash(SEL_DASH);
      ctx.beginPath();
      ctx.arc(m.x, m.y, m.kind === "dot" ? 15 : 23.5, 0, 6.2832);
      ctx.stroke();
      ctx.setLineDash(EMPTY_DASH);
    }
  }
  function drawFocus(ctx) {
    const sel = state.selected, lit = state.lit >= 0 && passes(state.lit) ? state.lit : -1, hov = state.hover;
    if (sel < 0 && lit < 0 && hov < 0) return;
    let plN = 0;
    if (sel >= 0) drawRing(ctx, sel, 0);
    if (lit >= 0 && lit !== sel) drawRing(ctx, lit, 1);
    if (hov >= 0 && hov !== sel && hov !== lit) drawRing(ctx, hov, 2);
    if (sel >= 0) plN = nameLabel(ctx, sel, 0, plN);
    if (lit >= 0 && lit !== sel) plN = nameLabel(ctx, lit, 1, plN);
    if (hov >= 0 && hov !== sel && hov !== lit) plN = nameLabel(ctx, hov, 2, plN);
  }
  const _cK = ["right", "left", "below", "above", "right", "right", "left", "left"];
  const _cD = [0, 0, 0, 0, 8, 8, 8, 8];
  const _cX0 = new Float64Array(8), _cY0 = new Float64Array(8), _cX1 = new Float64Array(8), _cY1 = new Float64Array(8);
  function nameLabel(ctx, i, kind, plN) {
    const W = state.W, H = state.H;
    const m = markInto(i, _m);
    const sx = m.x, sy = m.y;
    if (sx < -10 || sx > W + 10 || sy < -10 || sy > H + 10 || underFurniture(sx, sy)) return plN;
    const name = nameOf(i) + (isQ(i) ? " ?" : "");
    const year = yearA[i] ? String(yearA[i]) : "";
    const lw = Math.max(textW(name, FONT.label), year ? textW(year, FONT.labelYear) : 0) + 4;
    const lh = year ? 27 : 15;
    const R = kind === 2 ? (m.kind === "dot" ? Math.max(6.5, m.r + 4) : 15.5) : m.kind === "dot" ? 15 : 23.5;
    const gap = R + 3, dg = gap * 0.72, hlw = lw * 0.5, hlh = lh * 0.5;
    _cX0[0] = sx + gap; _cY0[0] = sy - hlh; _cX1[0] = sx + gap + lw; _cY1[0] = sy + hlh;
    _cX0[1] = sx - gap - lw; _cY0[1] = sy - hlh; _cX1[1] = sx - gap; _cY1[1] = sy + hlh;
    _cX0[2] = sx - hlw; _cY0[2] = sy + gap - 2; _cX1[2] = sx + hlw; _cY1[2] = sy + gap - 2 + lh;
    _cX0[3] = sx - hlw; _cY0[3] = sy - gap + 2 - lh; _cX1[3] = sx + hlw; _cY1[3] = sy - gap + 2;
    _cX0[4] = sx + dg; _cY0[4] = sy - dg - lh; _cX1[4] = sx + dg + lw; _cY1[4] = sy - dg;
    _cX0[5] = sx + dg; _cY0[5] = sy + dg; _cX1[5] = sx + dg + lw; _cY1[5] = sy + dg + lh;
    _cX0[6] = sx - dg - lw; _cY0[6] = sy - dg - lh; _cX1[6] = sx - dg; _cY1[6] = sy - dg;
    _cX0[7] = sx - dg - lw; _cY0[7] = sy + dg; _cX1[7] = sx - dg; _cY1[7] = sy + dg + lh;
    const v = state.view, z = v.z, S = 256 * Math.pow(2, z), halfW = W * 0.5, halfH = H * 0.5, bv = band.v;
    const iwBase = renderer.iconWidth(z), ihBase = iwBase * renderer.ICON_ASPECT;
    const mayIcon = z >= minRev - bv;
    const rad = Math.max(lw, lh) * 0.75;
    let pickIdx = -1, firstInside = -1, best = Infinity;
    for (let ci = 0; ci < 8; ci++) {
      const x0 = _cX0[ci], y0 = _cY0[ci], x1 = _cX1[ci], y1 = _cY1[ci];
      if (x0 < 4 || y0 < 4 || x1 > W - 4 || y1 > H - 4) continue;
      if (firstInside < 0) firstInside = ci;
      if (hitsObstacles(x0, y0, x1, y1, false)) continue;
      let blocked = false;
      for (let q = 0; q < plN; q++) {
        if (x0 < _plX1[q] && x1 > _plX0[q] && y0 < _plY1[q] && y1 > _plY0[q]) { blocked = true; break; }
      }
      if (blocked) continue;
      let c = _cD[ci] * 6;
      for (let q = 0; q < pN; q++) {
        const ix = (x1 < pX1[q] ? x1 : pX1[q]) - (x0 > pX0[q] ? x0 : pX0[q]);
        if (ix > 0) {
          const iy = (y1 < pY1[q] ? y1 : pY1[q]) - (y0 > pY0[q] ? y0 : pY0[q]);
          if (iy > 0) c += ix * iy * 2;
        }
      }
      const bx0 = x0 - 3, bx1 = x1 + 3, by0 = y0 - 3, by1 = y1 + 3;
      let count = 0;
      const wx = v.cx + ((x0 + x1) * 0.5 - halfW) / S, wy = v.cy + ((y0 + y1) * 0.5 - halfH) / S;
      const rw = rad / S;
      const gx0 = Math.floor((wx - rw) * GRID), gx1 = Math.floor((wx + rw) * GRID);
      const gy0 = clamp(Math.floor((wy - rw) * GRID), 0, GRID - 1), gy1 = clamp(Math.floor((wy + rw) * GRID), 0, GRID - 1);
      if ((gx1 - gx0 + 1) * (gy1 - gy0 + 1) <= 40000) {
        const gmask = GRID - 1;
        scan: for (let gy = gy0; gy <= gy1; gy++) {
          const row = gy * GRID;
          for (let gxw = gx0; gxw <= gx1; gxw++) {
            const cell = row + (gxw & gmask);
            for (let k = cellStart[cell], ke = cellStart[cell + 1]; k < ke; k++) {
              const j = cellItems[k];
              if (j === i || !passes(j)) continue;
              if (count > 400) break scan;
              count++;
              const ddx = WX[j] - v.cx;
              const qx = halfW + (ddx - Math.round(ddx)) * S;
              if (qx <= bx0 || qx >= bx1) continue;
              let qy = halfH + (WY[j] - v.cy) * S;
              const isIcon = mayIcon && (flagA[j] & 1) !== 0 && smooth(REV[j] - bv, REV[j], z) > 0.5;
              if (isIcon) qy -= ihBase * 0.16;
              if (qy > by0 && qy < by1) c += isIcon ? 60 : 6;
            }
          }
        }
      }
      if (c < best - 1) { best = c; pickIdx = ci; }
    }
    const pi = pickIdx >= 0 ? pickIdx : firstInside >= 0 ? firstInside : 0;
    const pk = _cK[pi], px0 = _cX0[pi], py0 = _cY0[pi], px1 = _cX1[pi], py1 = _cY1[pi];
    let ax;
    if (pk === "right") { ax = px0 + 2; ctx.textAlign = "left"; }
    else if (pk === "left") { ax = px1 - 2; ctx.textAlign = "right"; }
    else { ax = sx; ctx.textAlign = "center"; }
    ctx.textBaseline = "alphabetic";
    ctx.lineJoin = "round";
    ctx.font = FONT.label;
    ctx.lineWidth = 3.4;
    ctx.strokeStyle = "#fff";
    ctx.strokeText(name, ax, py0 + 11);
    ctx.fillStyle = "#a52c27";
    ctx.fillText(name, ax, py0 + 11);
    if (year) {
      ctx.font = FONT.labelYear;
      ctx.strokeText(year, ax, py0 + 23.5);
      ctx.fillStyle = "#3b352f";
      ctx.fillText(year, ax, py0 + 23.5);
    }
    ctx.textAlign = "left";
    if (plN < 8) { _plX0[plN] = px0; _plY0[plN] = py0; _plX1[plN] = px1; _plY1[plN] = py1; plN++; }
    return plN;
  }

  /* ---------- scale bar ---------- */
  const SCALE_NICE = [0.1, 0.2, 0.25, 0.5, 1, 2, 2.5, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000, 2000, 2500];
  let scaleCv = null, scaleCtx = null, scaleMetrics = null;
  let scaleNode1 = null, scaleNode2 = null, scaleDomTimer = 0, pendingT1 = "", pendingT2 = "";
  let lastScaleCy = NaN, lastScaleZ = NaN, lastScaleW = -1, lastScaleDpr = -1, lastScaleMode = -1;
  let lastScaleSeg = NaN, lastScaleBoxW = -1, lastScaleStep = -1, lastScaleEvery = -1, lastScaleRf = -1, lastScaleKc = -1;
  let lastScaleT1 = "", lastScaleT2 = "", lastScalePadL = NaN, scaleCtxFont = "", scaleCtxLS = "", scaleTxtDirty = true;
  const sig2 = (n) => { const p = Math.pow(10, Math.max(0, Math.floor(Math.log10(n)) - 1)); return Math.round(n / p) * p; };
  function lineBaseline(r, topRef, font, ls) {
    if (measureFont !== font) { measureCtx.font = font; measureFont = font; }
    if (hasLetterSpacing && measureLS !== ls) { measureCtx.letterSpacing = ls; measureLS = ls; }
    const tm = measureCtx.measureText("M");
    if (tm.fontBoundingBoxAscent != null && tm.fontBoundingBoxDescent != null) {
      return r.top - topRef + (r.height + tm.fontBoundingBoxAscent - tm.fontBoundingBoxDescent) * 0.5;
    }
    return r.top - topRef + r.height * 0.72;
  }
  function setScaleFont(font, ls) {
    if (scaleCtxFont !== font) { scaleCtx.font = font; scaleCtxFont = font; }
    if (hasLetterSpacing && scaleCtxLS !== ls) { scaleCtx.letterSpacing = ls; scaleCtxLS = ls; }
  }
  function readScaleMetrics() {
    const sbR = scaleBarEl.getBoundingClientRect();
    const s1 = getComputedStyle(scaleTextEl), r1 = scaleTextEl.getBoundingClientRect();
    const s2 = getComputedStyle(scaleText2El), r2 = scaleText2El.getBoundingClientRect();
    const f1 = s1.fontSize + " " + s1.fontFamily;
    const f2 = s2.fontSize + " " + s2.fontFamily;
    const ls1 = s1.letterSpacing === "normal" ? "0px" : s1.letterSpacing;
    const ls2 = s2.letterSpacing === "normal" ? "0px" : s2.letterSpacing;
    const show2 = s2.display !== "none" && r2.height > 1;
    const align = s1.textAlign === "left" || s1.textAlign === "start" ? "left" : "center";
    const totalH = Math.ceil(Math.max(30, r1.bottom - sbR.top, show2 ? r2.bottom - sbR.top : 0) + 6);
    const x1 = align === "left" ? r1.left - sbR.left : r1.left + r1.width * 0.5 - sbR.left;
    const x2 = show2 ? (align === "left" ? r2.left - sbR.left : r2.left + r2.width * 0.5 - sbR.left) : x1;
    scaleMetrics = {
      align, f1, ls1, x1, y1: lineBaseline(r1, sbR.top, f1, ls1),
      show2, f2, ls2, x2, y2: show2 ? lineBaseline(r2, sbR.top, f2, ls2) : 0,
      totalH, padL: align === "left" ? 24 : 140, padR: 160,
    };
    lastScaleSeg = NaN;
    scaleTxtDirty = true;
    scaleDirty = true;
  }
  function flushScaleDom() {
    scaleDomTimer = 0;
    if (scaleNode1 && scaleNode1.nodeValue !== pendingT1) scaleNode1.nodeValue = pendingT1;
    if (scaleNode2 && scaleNode2.nodeValue !== pendingT2) scaleNode2.nodeValue = pendingT2;
  }
  function updateScale(force) {
    const W = state.W, dpr = state.dpr;
    if (!W) return false;
    const v = state.view;
    const mode = (state.sheet ? 2 : 0) | (state.compact ? 1 : 0);
    if (!force && !scaleTxtDirty && scaleCv && v.cy === lastScaleCy && v.z === lastScaleZ && W === lastScaleW && dpr === lastScaleDpr && mode === lastScaleMode && !Number.isNaN(lastScaleSeg)) return false;
    lastScaleCy = v.cy; lastScaleZ = v.z; lastScaleW = W; lastScaleDpr = dpr; lastScaleMode = mode;
    const S = 256 * Math.pow(2, v.z);
    const lat = latOfY(v.cy);
    const kmPerPx = (40075.016686 * Math.cos((lat * Math.PI) / 180)) / S;
    const target = state.sheet ? clamp(W * 0.4, 110, 170) : state.compact ? clamp(W * 0.2, 120, 190) : clamp(W * 0.17, 170, 270);
    let step = SCALE_NICE[0];
    for (let i = 0; i < SCALE_NICE.length; i++) if ((4 * SCALE_NICE[i]) / kmPerPx <= target) step = SCALE_NICE[i];
    const seg = step / kmPerPx;
    const total = seg * 4;
    const boxW = Math.ceil(target + 50);
    const every = seg < 30 ? 4 : seg < 44 ? 2 : 1;
    const firstTime = !scaleCv || boxW !== lastScaleBoxW;
    if (!scaleCv) {
      scaleCv = document.createElement("canvas");
      scaleCtx = scaleCv.getContext("2d");
      scaleBarEl.appendChild(scaleCv);
      scaleEl.title = "Scale at the centre of the view, for a nominal screen of 96 pixels to the inch.";
      scaleNode1 = document.createTextNode("");
      scaleNode2 = document.createTextNode("");
      scaleTextEl.replaceChildren(scaleNode1);
      scaleText2El.replaceChildren(scaleNode2);
      scaleTextEl.style.color = "transparent";
      scaleText2El.style.color = "transparent";
    }
    const rf = sig2(Math.round((kmPerPx * 1000) / (0.0254 / 96)));
    const kc = rf / 100000;
    let textChanged = false;
    if (rf !== lastScaleRf) {
      lastScaleRf = rf;
      pendingT1 = "Scale: 1:" + fmt(rf);
      lastScaleT1 = pendingT1.toUpperCase();
      textChanged = true;
    }
    if (kc !== lastScaleKc) {
      lastScaleKc = kc;
      pendingT2 = "1 centimetre equals " + fmt(kc) + (kc === 1 ? " kilometre" : " kilometres");
      lastScaleT2 = pendingT2.toUpperCase();
      textChanged = true;
    }
    if (textChanged) {
      scaleTxtDirty = true;
      if (force) { clearTimeout(scaleDomTimer); flushScaleDom(); }
      else { clearTimeout(scaleDomTimer); scaleDomTimer = setTimeout(flushScaleDom, 180); }
    }
    const m = scaleMetrics;
    const padL = m ? m.padL : 24, padR = m ? m.padR : 24, totalH = m ? m.totalH : 30;
    const cssW = boxW + padL + padR;
    const cw = Math.round(cssW * dpr), ch = Math.round(totalH * dpr);
    const resized = boxW !== lastScaleBoxW || scaleCv.width !== cw || scaleCv.height !== ch || lastScalePadL !== padL;
    if (resized) {
      if (boxW !== lastScaleBoxW) scaleBarEl.style.width = boxW + "px";
      lastScalePadL = padL;
      scaleCv.style.left = -padL + "px";
      scaleCv.style.width = cssW + "px";
      scaleCv.style.height = totalH + "px";
      scaleCv.width = cw;
      scaleCv.height = ch;
      scaleCtxFont = ""; scaleCtxLS = "";
      scaleCtx.textBaseline = "alphabetic";
      scaleCtx.strokeStyle = "#1f1b18";
      scaleTxtDirty = true;
    }
    const barH = Math.min(ch, Math.round(30 * dpr));
    const barDirty = force || resized || Number.isNaN(lastScaleSeg) || Math.abs(seg - lastScaleSeg) >= 0.05 || step !== lastScaleStep || every !== lastScaleEvery;
    if (barDirty) {
      lastScaleSeg = seg; lastScaleBoxW = boxW; lastScaleStep = step; lastScaleEvery = every;
      const vx = -(boxW - total) * 0.5 - 8;
      scaleCtx.setTransform(1, 0, 0, 1, 0, 0);
      scaleCtx.clearRect(0, 0, cw, barH);
      scaleCtx.setTransform(dpr, 0, 0, dpr, (padL - vx) * dpr, 16 * dpr);
      scaleCtx.fillStyle = "#2b2621";
      scaleCtx.fillRect(0, 0, seg, 5.5);
      scaleCtx.fillRect(seg * 2, 0, seg, 5.5);
      scaleCtx.fillStyle = "#fff";
      scaleCtx.fillRect(seg, 0, seg, 5.5);
      scaleCtx.fillRect(seg * 3, 0, seg, 5.5);
      scaleCtx.lineWidth = 0.8;
      scaleCtx.beginPath();
      for (let i = 0; i < 4; i++) scaleCtx.rect(i * seg, 0, seg, 5.5);
      for (let i = 0; i <= 4; i++) { const x = i * seg; scaleCtx.moveTo(x, 0); scaleCtx.lineTo(x, -2.5); }
      scaleCtx.stroke();
      scaleCtx.lineWidth = 1.1;
      scaleCtx.strokeRect(0, 0, total, 5.5);
      scaleCtx.fillStyle = "#1f1b18";
      setScaleFont(FONT.grat, "0.8px");
      scaleCtx.textAlign = "center";
      for (let i = 0; i <= 4; i++) {
        if (i % every) continue;
        scaleCtx.fillText(String(+(step * i).toFixed(2)), i * seg, -5);
      }
      scaleCtx.textAlign = "start";
      scaleCtx.fillText("KM", total + 8, 5);
    }
    if (m && m.totalH > 30 && (scaleTxtDirty || force)) {
      scaleTxtDirty = false;
      scaleCtx.setTransform(1, 0, 0, 1, 0, 0);
      scaleCtx.clearRect(0, barH, cw, ch - barH);
      scaleCtx.setTransform(dpr, 0, 0, dpr, 0, 0);
      scaleCtx.fillStyle = "#1f1b18";
      scaleCtx.textAlign = m.align;
      setScaleFont(m.f1, m.ls1);
      scaleCtx.fillText(lastScaleT1, padL + m.x1, m.y1);
      if (m.show2) {
        setScaleFont(m.f2, m.ls2);
        scaleCtx.fillText(lastScaleT2, padL + m.x2, m.y2);
      }
    }
    return firstTime;
  }

  /* ---------- pointing, choosing ---------- */
  // what is drawn on top wins: a ship under the pointer, then the nearest mark; every wreck alike
  function hitTest(px, py, slack) {
    const sl = slack || 3;
    if (underFurniture(px, py)) return -1;
    syncFilterCache();
    const v = state.view, z = v.z, bv = band.v;
    const S = 256 * Math.pow(2, z), halfW = state.W * 0.5, halfH = state.H * 0.5;
    const vcx = v.cx, vcy = v.cy;
    const mayIcon = z >= minRev - bv;
    const iwBase = renderer.iconWidth(z), ihBase = iwBase * renderer.ICON_ASPECT;
    const drNamed = renderer.dotRadius(z, true), drUnnamed = renderer.dotRadius(z, false);
    const dotPad = sl + 3; // m.r + sl + 2 with m.r = dr + 1
    const radPx = mayIcon ? Math.max(iwBase, 12) + sl : drNamed + dotPad;
    const wx = vcx + (px - halfW) / S, wy = vcy + (py - halfH) / S;
    const rw = radPx / S;
    const gx0 = Math.floor((wx - rw) * GRID), gx1 = Math.floor((wx + rw) * GRID);
    const gy0 = clamp(Math.floor((wy - rw) * GRID), 0, GRID - 1), gy1 = clamp(Math.floor((wy + rw) * GRID), 0, GRID - 1);
    if ((gx1 - gx0 + 1) * (gy1 - gy0 + 1) > 40000) return -1;
    const gmask = GRID - 1;
    const invBv = 1 / bv;
    const rUnLim = drUnnamed + dotPad, rUnLim2 = rUnLim * rUnLim;
    const rNmLim = drNamed + dotPad, rNmLim2 = rNmLim * rNmLim;
    let best = -1, bd2 = Infinity, layer = 0;
    for (let gy = gy0; gy <= gy1; gy++) {
      const row = gy * GRID;
      for (let gxw = gx0; gxw <= gx1; gxw++) {
        const c = row + (gxw & gmask);
        for (let k = cellStart[c], ke = cellStart[c + 1]; k < ke; k++) {
          const i = cellItems[k];
          const named = (flagA[i] & 1) !== 0;
          if (!passes(i)) continue;
          const ddx = WX[i] - vcx;
          const sx = halfW + (ddx - Math.round(ddx)) * S;
          const sy = halfH + (WY[i] - vcy) * S;
          if (mayIcon && named) {
            const rv = REV[i];
            let t = (z - (rv - bv)) * invBv;
            if (t > 0.5) {
              const iw = iwBase, ih = ihBase;
              const mx = sx, my = sy - ih * 0.16;
              const dx = mx - px, dy = my - py, d2 = dx * dx + dy * dy;
              let L = 0;
              if (px >= sx - iw * 0.5 + 2 && px <= sx + iw * 0.5 - 2 && py >= sy - ih * 0.66 + 1 && py <= sy + ih * 0.3 + 1) L = 3;
              else { const lim = iw * 0.55 + sl; if (d2 < lim * lim) L = 2; }
              if (L > layer || (L && L === layer && d2 < bd2)) { layer = L; bd2 = d2; best = i; }
              continue;
            }
          }
          const L = named ? 1.5 : 1;
          if (L < layer) continue;
          const dx = sx - px, dy = sy - py, d2 = dx * dx + dy * dy;
          const lim2 = named ? rNmLim2 : rUnLim2;
          if (d2 < lim2 && (L > layer || d2 < bd2)) { layer = L; bd2 = d2; best = i; }
        }
      }
    }
    return best;
  }
  function mapPoint(e) {
    return { px: e.clientX - mapLeft, py: e.clientY - mapTop };
  }
  function setHover(i) {
    if (i === state.hover) return;
    state.hover = i;
    mapEl.classList.toggle("pointing", i >= 0);
    scheduleOv();
  }
  function clearHover() {
    pendingHover = false;
    mapEl.classList.remove("pointing");
    if (state.hover >= 0) { state.hover = -1; scheduleOv(); }
  }

  function freeRect() {
    const f = { x0: 0, y0: 0, x1: state.W, y1: state.H };
    if (panel.open) {
      const p = panelRect();
      if (state.sheet) f.y1 = Math.min(f.y1, p.y0);
      else f.x1 = Math.min(f.x1, p.x0);
    }
    const t = state.obstacles.find((r) => r.id === "title");
    if (state.compact && t) f.y0 = Math.max(f.y0, t.y1);
    return f;
  }
  function centreOn(i, z, instant) {
    const f = freeRect();
    const fx = (f.x0 + f.x1) / 2, fy = f.y0 + (f.y1 - f.y0) * 0.5;
    const S = 256 * Math.pow(2, z);
    flyTo({ z, cx: WX[i] - (fx - state.W / 2) / S, cy: WY[i] - (fy - state.H / 2) / S }, instant ? 0 : undefined);
  }
  function flyToWreck(i, instant) {
    const zt = clamp(Math.max(state.view.z, Math.min(REV[i] + 0.6, 9.5), 6), state.zMin, state.zMax);
    centreOn(i, zt, instant);
  }
  function keepInSight(i) {
    const f = freeRect(), m = 46;
    const [sx, sy] = worldToScreen(WX[i], WY[i]);
    if (sx > f.x0 + m && sx < f.x1 - m && sy > f.y0 + m && sy < f.y1 - m) return;
    centreOn(i, state.view.z);
  }
  function select(i, opts) {
    opts = opts || {};
    // a record opened from a list keeps the list's wrecks alone on the chart
    if (filterObj.selection && !(opts.back === "list" && filterObj.selection[i])) archive.mask(null);
    if (!passes(i)) showAgain(i);
    state.selected = i;
    $("hint").classList.add("done");
    setFragment("#w=" + idOf(i));
    openPanel("record", { i, back: opts.back || null, keepSelection: true });
    if (opts.fly) flyToWreck(i, opts.instant);
    else keepInSight(i);
    schedule();
  }
  function deselect() {
    if (state.selected < 0) return;
    state.selected = -1;
    state.voyage = null;
    setFragment("");
    schedule();
  }
  function setLit(i) {
    if (i === state.lit) return;
    state.lit = i;
    scheduleOv();
  }
  function dismissRecord() {
    if (panel.open && (panel.mode === "record" || panel.mode === "document")) {
      if (panel.back === "list" && archive.current()) openPanel("list", { resume: true });
      else if (panel.back === "sea" && state.note) openPanel("sea", { resume: true });
      else closePanel();
    } else deselect();
  }

  /* ---------- details: record cards arrive in chunks ---------- */
  const chunks = new Map();
  const chunkWaiters = new Map();
  window.WA_DETAILS = function (k, arr) {
    chunks.set(k, arr);
    const ws = chunkWaiters.get(k) || [];
    chunkWaiters.delete(k);
    ws.forEach((fn) => fn());
  };
  function detailsOf(i) {
    const k = Math.floor(i / DATA.chunk);
    const c = chunks.get(k);
    return c && c !== "loading" ? c[i - k * DATA.chunk] : null;
  }
  /* share-alike texts (CC BY-SA 4.0) live in files of their own, read with the card that needs them */
  const shared = new Map();
  window.WA_DETAILS_SA = (k, obj) => { const job = shared.get(k); if (job && job.resolve) job.resolve(obj); };
  function sharedOf(k) {
    if (shared.has(k)) return shared.get(k).promise;
    const job = {};
    job.promise = new Promise((resolve) => {
      job.resolve = resolve;
      const s = document.createElement("script");
      window.WAData(s, "data/details/sa" + k + ".js");
      s.onload = () => s.remove();
      s.onerror = () => { s.remove(); shared.delete(k); resolve(null); };
      document.head.appendChild(s);
    });
    shared.set(k, job);
    return job.promise;
  }
  function withDetails(i, fn0) {
    const k = Math.floor(i / DATA.chunk);
    const fn = (d) => {
      if (!d || !d.sa || d.saMerged) { fn0(d); return; }
      sharedOf(k).then((obj) => {
        const x = obj && obj[i - k * DATA.chunk];
        if (x) {
          for (const [key, v] of Object.entries(x)) if (key !== "accounts" && v != null) d[key] = v;
          d.accounts = (d.accounts || []).concat(x.accounts || []);
          d.saMerged = true;
        }
        fn0(d);
      });
    };
    const c = chunks.get(k);
    if (c && c !== "loading") { fn(c[i - k * DATA.chunk]); return; }
    (chunkWaiters.get(k) || chunkWaiters.set(k, []).get(k)).push(() => fn(chunks.get(k)[i - k * DATA.chunk]));
    if (c === "loading") return;
    chunks.set(k, "loading");
    const s = document.createElement("script");
    window.WAData(s, "data/details/d" + k + ".js");
    s.onload = () => s.remove();
    s.onerror = () => {
      s.remove();
      window.WA_DETAILS(k, []);
      chunks.delete(k);
    };
    document.head.appendChild(s);
  }

  /* ---------- pointer, wheel and keys ---------- */
  const pointers = new Map();
  let drag = null, pinch = null, lastTap = null, pointersWereOne = true;
  mapEl.addEventListener("pointerdown", (e) => {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    try { mapEl.setPointerCapture(e.pointerId); } catch (err) { /* gone */ }
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    pendingHover = false;
    stopAnim();
    state.wheel = null;
    const caught = stopInertia();
    if (pointers.size === 1) {
      drag = { x: e.clientX, y: e.clientY, x0: e.clientX, y0: e.clientY, moved: false, caught, trail: [{ t: e.timeStamp, x: e.clientX, y: e.clientY }] };
    } else if (pointers.size === 2) {
      const it = pointers.values();
      const a = it.next().value, b = it.next().value;
      const mx = (a.x + b.x) * 0.5 - mapLeft, my = (a.y + b.y) * 0.5 - mapTop;
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) || 1, z: state.view.z, w: screenToWorld(mx, my) };
      if (drag) drag.moved = true;
      lastTap = null;
      clearHover();
    }
  });
  mapEl.addEventListener("pointermove", (e) => {
    const pt = pointers.get(e.pointerId);
    if (pt) {
      pt.x = e.clientX; pt.y = e.clientY;
      if (pointers.size >= 2 && pinch) {
        const it = pointers.values();
        const a = it.next().value, b = it.next().value;
        const mx = (a.x + b.x) * 0.5 - mapLeft, my = (a.y + b.y) * 0.5 - mapTop;
        const z = clamp(pinch.z + Math.log2(Math.hypot(a.x - b.x, a.y - b.y) / pinch.d), state.zMin, state.zMax);
        const S = 256 * Math.pow(2, z);
        state.view.z = z;
        state.view.cx = pinch.w[0] - (mx - state.W * 0.5) / S;
        state.view.cy = pinch.w[1] - (my - state.H * 0.5) / S;
        clampView(state.view);
        armRaf();
        return;
      }
      if (!drag) return;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (!drag.moved && Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < (e.pointerType === "mouse" ? 4 : 8)) return;
      if (!drag.moved) { drag.moved = true; clearHover(); mapEl.classList.add("dragging"); }
      drag.x = e.clientX;
      drag.y = e.clientY;
      const tr = drag.trail;
      if (tr.length >= 8) {
        const slot = tr.shift();
        slot.t = e.timeStamp; slot.x = e.clientX; slot.y = e.clientY;
        tr.push(slot);
      } else tr.push({ t: e.timeStamp, x: e.clientX, y: e.clientY });
      const S = 256 * Math.pow(2, state.view.z);
      state.view.cx -= dx / S;
      state.view.cy -= dy / S;
      clampView(state.view);
      armRaf();
      return;
    }
    if (e.pointerType !== "mouse" || state.anim || state.inertia || state.wheel) return;
    pendingHoverX = e.clientX - mapLeft;
    pendingHoverY = e.clientY - mapTop;
    pendingHover = true;
    armRaf();
  });
  const endPointer = (e) => {
    if (!pointers.has(e.pointerId)) return;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (pointers.size === 0) {
      mapEl.classList.remove("dragging");
      if (drag && !drag.moved && !drag.caught && e.type === "pointerup") onTap(e);
      if (drag && drag.moved) {
        const tr = drag.trail, last = tr[tr.length - 1];
        let first = last;
        for (let i = tr.length - 1; i >= 0 && last.t - tr[i].t <= 100; i--) first = tr[i];
        const dt = last.t - first.t, idle = e.timeStamp - last.t;
        if (e.type === "pointerup" && dt > 8 && idle < 60 && pointersWereOne) startInertia((last.x - first.x) / dt, (last.y - first.y) / dt);
      }
      drag = null;
      pointersWereOne = true;
    } else if (pointers.size === 1) {
      const [a] = [...pointers.values()];
      drag = { x: a.x, y: a.y, x0: a.x, y0: a.y, moved: true, trail: [{ t: e.timeStamp, x: a.x, y: a.y }] };
      pointersWereOne = false;
    }
  };
  function onTap(e) {
    const p = mapPoint(e);
    const touch = e.pointerType !== "mouse";
    if (touch) {
      if (lastTap && e.timeStamp - lastTap.t < 320 && Math.hypot(e.clientX - lastTap.x, e.clientY - lastTap.y) < 34) {
        lastTap = null;
        zoomBy(1, p.px, p.py);
        return;
      }
      lastTap = { t: e.timeStamp, x: e.clientX, y: e.clientY };
    }
    const i = hitTest(p.px, p.py, touch ? 9 : 3);
    if (i >= 0) {
      clearHover();
      const from = panel.mode === "record" || panel.mode === "document" ? panel.back : panel.mode;
      select(i, { back: from === "list" ? "list" : from === "sea" ? "sea" : null });
      return;
    }
    if (underFurniture(p.px, p.py)) return;
    // the first tap on empty water closes what is open; then the sea can be read
    if (panel.open && panel.mode !== "sea" && panel.mode !== "legend") {
      if (panel.mode === "record" || panel.mode === "document") dismissRecord();
      else closePanel();
      return;
    }
    if (state.selected >= 0) { deselect(); return; }
    if (state.layer > 0) readSea(p.px, p.py);
    else if (panel.open) closePanel();
  }

  /* ---------- reading the sea at a point ---------- */
  let seaTicket = 0;
  function readSea(px, py) {
    const q = screenToWorld(px, py);
    const wx = q[0] - Math.floor(q[0]), wy = q[1];
    if (wy < Y_TOP || wy > Y_BOT) return;
    const lon = wx * 360 - 180, lat = latOfY(wy);
    readSeaAt(lon, lat);
  }
  function readSeaAt(lon, lat) {
    const ticket = ++seaTicket;
    state.note = { lon, lat, wx: (lon + 180) / 360, wy: mercY(lat), pending: true, sample: null };
    scheduleOv();
    const sea = renderer.sea;
    const sample = sea && sea.ok ? sea.sampleAt(lon, lat) : Promise.resolve(null);
    return sample.then((s) => {
      if (ticket !== seaTicket || !state.note) return false;
      if (s && s.water < 0.5) {
        // land: there is nothing beneath the water to read
        state.note = null;
        scheduleOv();
        if (panel.open && panel.mode === "sea") closePanel();
        return false;
      }
      state.note.pending = false;
      state.note.sample = s;
      openPanel("sea", {});
      return true;
    });
  }
  mapEl.addEventListener("pointerup", endPointer);
  mapEl.addEventListener("pointercancel", endPointer);
  mapEl.addEventListener("pointerleave", () => { if (!pointers.size) clearHover(); });

  mapEl.addEventListener("wheel", (e) => {
    e.preventDefault();
    stopAnim();
    stopInertia();
    clearHover();
    const px = e.clientX - mapLeft, py = e.clientY - mapTop;
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? 400 : 1;
    const dy = e.deltaY * unit;
    const notch = e.deltaMode !== 0 || (Math.abs(dy) >= 50 && Number.isInteger(dy) && !e.ctrlKey);
    if (notch && !MQ_REDUCED.matches) {
      const base = state.wheel ? state.wheel.target : state.view.z;
      const target = clamp(base - dy * 0.0042, state.zMin, state.zMax);
      if (state.wheel) { state.wheel.target = target; state.wheel.px = px; state.wheel.py = py; }
      else state.wheel = { target, px, py };
    } else {
      state.wheel = null;
      zoomAt(px, py, state.view.z - dy * (e.ctrlKey ? 0.0152 : 0.003));
    }
    armRaf();
  }, { passive: false });

  mapEl.addEventListener("dblclick", (e) => {
    e.preventDefault();
    zoomBy(e.shiftKey ? -1 : 1, e.clientX - mapLeft, e.clientY - mapTop);
  });

  mapEl.addEventListener("keydown", (e) => {
    const step = 120 / S_();
    let handled = true;
    const v = state.view;
    switch (e.key) {
      case "ArrowLeft": flyTo({ z: v.z, cx: v.cx - step, cy: v.cy }, 220); break;
      case "ArrowRight": flyTo({ z: v.z, cx: v.cx + step, cy: v.cy }, 220); break;
      case "ArrowUp": flyTo({ z: v.z, cx: v.cx, cy: v.cy - step }, 220); break;
      case "ArrowDown": flyTo({ z: v.z, cx: v.cx, cy: v.cy + step }, 220); break;
      case "+": case "=": zoomBy(0.7); break;
      case "-": case "_": zoomBy(-0.7); break;
      case "0": case "Home": flyTo(state.home); break;
      default: handled = false;
    }
    if (handled) e.preventDefault();
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || document.activeElement === finder) return;
    if (panel.open) { closePanel(); e.preventDefault(); }
    else if (state.selected >= 0) deselect();
  });
  $("zoomIn").addEventListener("click", () => zoomBy(0.85));
  $("zoomOut").addEventListener("click", () => zoomBy(-0.85));
  $("zoomHome").addEventListener("click", () => flyTo(state.home));

  /* ---------- the panel ---------- */
  let panelTimer = 0, returnFocus = null;
  function togglePanel(mode) {
    if (panel.open && panel.mode === mode) closePanel();
    else openPanel(mode);
  }
  function openPanel(mode, opts) {
    opts = opts || {};
    if ((panel.mode === "document" || location.hash === "#cite") && mode !== "record") setFragment("");
    if (mode === "legend" && !state.compact) {
      setLegendOpen(true);
      legendToggle.focus();
      return;
    }
    if (!panel.open) returnFocus = document.activeElement;
    if (mode !== panel.mode && panel.expanded) setExpanded(false, true);
    if (panel.mode === "legend" && mode !== "legend") returnLegend();
    if (mode !== "record" && state.selected >= 0 && !opts.keepSelection) deselect();
    const behind = mode === "record" || mode === "document" ? opts.back || null : null;
    // a list keeps its wrecks alone on the chart while one of its records is read
    if (mode !== "list" && behind !== "list") { archive.leave(); if (mode !== "record" && mode !== "document") archive.forget(); }
    if (mode !== "sea" && behind !== "sea") state.note = null;
    if (mode !== "record") state.voyage = null;
    panel.open = true;
    panel.mode = mode;
    panel.back = behind;
    if (mode === "about") renderAbout(opts.section);
    else if (mode === "legend") panelBody.replaceChildren(legendBody);
    else if (mode === "record") renderRecord(opts.i);
    else if (mode === "document") renderDocument(opts.i);
    else if (mode === "list") renderList(opts);
    else if (mode === "sea") renderSea();
    panelEl.inert = false;
    panelEl.dataset.mode = mode;
    panelEl.classList.add("is-open");
    sheet.classList.add("panel-open");
    syncPanelButtons();
    if (!opts.resume) panelBody.scrollTop = 0;
    const head = panelBody.querySelector("h2");
    if (opts.focus !== false) (head && head.tabIndex === -1 ? head : panelBody).focus({ preventScroll: true });
    afterPanelChange();
  }
  function openList(spec) {
    if (spec.kind === "archive") finder.value = "";
    openPanel("list", { spec });
  }
  function closePanel(opts) {
    if (!panel.open) return;
    if (panel.mode === "document" || location.hash === "#cite") setFragment("");
    if (panel.mode === "legend") returnLegend();
    archive.leave();
    archive.forget();
    panel.open = false;
    panel.mode = null;
    panel.back = null;
    state.note = null;
    state.voyage = null;
    setExpanded(false, true);
    panelEl.classList.remove("is-open");
    panelEl.inert = true;
    sheet.classList.remove("panel-open");
    if (state.selected >= 0) deselect();
    if (state.lit >= 0) setLit(-1);
    syncPanelButtons();
    afterPanelChange();
    const v = clampView({ cx: state.view.cx, cy: state.view.cy, z: state.view.z });
    if (Math.abs(v.cy - state.view.cy) * S_() > 0.5) flyTo(v, 420);
    if (!(opts && opts.noFocus)) {
      const back = returnFocus && document.contains(returnFocus) && returnFocus !== document.body ? returnFocus : mapEl;
      back.focus({ preventScroll: true });
    }
    returnFocus = null;
  }
  function afterPanelChange() {
    measure();
    schedule();
    clearTimeout(panelTimer);
    panelTimer = setTimeout(() => { measure(); schedule(); }, 340);
  }
  const PANEL_NAME = { record: "Shipwreck", document: "Shipwreck · no exact position", list: "List", sea: "A spot in the sea", about: "How to read this chart", legend: "Legend" };
  function syncPanelButtons() {
    for (const b of document.querySelectorAll("[data-panel]")) b.setAttribute("aria-expanded", String(panel.open && panel.mode === b.dataset.panel));
    panelEl.setAttribute("aria-label", PANEL_NAME[panel.mode] || "Panel");
    panelNameEl.textContent = panel.open ? PANEL_NAME[panel.mode] || "" : "";
  }
  const panelNameEl = $("panelName");
  function setExpanded(flag, quiet) {
    panel.expanded = !!flag && state.sheet;
    panelEl.classList.toggle("expanded", panel.expanded);
    if (!quiet) afterPanelChange();
  }
  function returnLegend() { if (legendBody.parentNode !== legendEl) legendEl.appendChild(legendBody); }
  for (const b of document.querySelectorAll("[data-panel]")) b.addEventListener("click", () => togglePanel(b.dataset.panel));
  $("panelClose").addEventListener("click", () => closePanel());

  (function sheetGestures() {
    let g = null;
    const down = (e) => {
      if (!state.sheet || !panel.open) return;
      if (e.target.closest("button")) return;
      g = { id: e.pointerId, y: e.clientY, t: e.timeStamp, moved: false, el: e.currentTarget };
      try { e.currentTarget.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
    };
    const move = (e) => {
      if (!g || e.pointerId !== g.id) return;
      const dy = e.clientY - g.y;
      if (!g.moved && Math.abs(dy) < 6) return;
      g.moved = true;
      panelEl.classList.add("dragging");
      panelEl.style.transform = dy > 0 ? `translateY(${dy}px)` : "";
    };
    const up = (e) => {
      if (!g || e.pointerId !== g.id) return;
      const dy = e.clientY - g.y, v = dy / Math.max(1, e.timeStamp - g.t);
      panelEl.classList.remove("dragging");
      panelEl.style.transform = "";
      if (!g.moved) { if (g.el === panelGrip) setExpanded(!panel.expanded); }
      else if (dy > 80 || v > 0.7) { if (panel.expanded) setExpanded(false); else closePanel(); }
      else if (dy < -40 || v < -0.5) setExpanded(true);
      g = null;
    };
    for (const el of [panelGrip, panelHead]) {
      el.addEventListener("pointerdown", down);
      el.addEventListener("pointermove", move);
      el.addEventListener("pointerup", up);
      el.addEventListener("pointercancel", up);
    }
  })();


  /* ---------- the way back from a record ---------- */
  function backLink(box) {
    if (panel.back === "list" && archive.current()) {
      button("linklike rec-back", "← " + archive.current().spec.title, box, () => openPanel("list", { resume: true }));
    } else if (panel.back === "sea" && state.note) {
      button("linklike rec-back", "← Back to the spot at " + fmtPos(state.note.lat, state.note.lon), box, () => openPanel("sea", { resume: true }));
    }
  }

  /* ---------- a record ---------- */
  function shipPattern(names) {
    const set = new Set();
    for (const n of names) {
      if (!n) continue;
      set.add(n);
      set.add(n.replace(/^(HMS|RMS|SS|PS|HMY|USS|HMHS|SMS|HMAS|HMCS|MV|SV)\s+/, ""));
    }
    const list = [...set].filter((n) => n.length > 2).sort((a, b) => b.length - a.length);
    if (!list.length) return null;
    const esc = list.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    try { return new RegExp("(?<![\\p{L}\\p{N}])(" + esc.join("|") + ")(?![\\p{L}\\p{N}])", "gu"); }
    catch (err) { return new RegExp("\\b(" + esc.join("|") + ")\\b", "g"); }
  }
  function appendWithShips(el, text, re) {
    if (!re) { el.textContent = text; return; }
    let last = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(text))) {
      if (m.index > last) el.append(text.slice(last, m.index));
      html("span", "ship", m[0], el);
      last = m.index + m[0].length;
    }
    if (last < text.length) el.append(text.slice(last));
  }
  function renderRecord(i) {
    panelBody.replaceChildren();
    const box = html("article", "record", null, panelBody);
    backLink(box);
    const h = html("h2", "rec-name", nameOf(i), box);
    h.tabIndex = -1;
    const dp = html("p", "rec-date", lostLine(null, yearA[i]), box);
    const rest = html("div", "rec-rest", null, box);
    html("p", "rec-note", "Opening the record…", rest);
    withDetails(i, (d) => {
      if (state.selected !== i || panel.mode !== "record") return;
      rest.replaceChildren();
      if (!d) {
        html("p", "rec-note", "The record file could not be loaded. Reopen this wreck to retry.", rest);
        return;
      }
      fillRecord(i, d, rest, dp);
    });
  }
  function cargoNote(row, raw) {
    if (!raw) return;
    const c = String(raw).replace(/,(?=\S)/g, ", ");
    const note = /\b(sank|sunk|sinking|foundered|capsized|minutes|survivors|torpedoed|abandoned|ashore|aground|stranded|wrecked|struck|collision|recovered|rescued|passengers|crew|lives|lost|flagship|squadron|drifting|charter|lying|intact|scour|engines?|shaft|nhp|trawler|reported(?:ly)? built|built (?:by|as|at|in|for))\b/i;
    row(note.test(c) ? "Note" : "Cargo", c);
  }
  const roundDepth = (m) => (m < 10 ? +m.toFixed(1) : m < 100 ? Math.round(m) : m < 1000 ? Math.round(m / 5) * 5 : Math.round(m / 10) * 10);
  /* "From A to B": the ports as the records give them */
  function voyageSentence(p, from, to) {
    from = from && archive.niceCase(from);
    to = to && archive.niceCase(to);
    const port = (name) => html("span", "port", name, p);
    if (from && to) { p.append("Sailing from "); port(from); p.append(" to "); port(to); p.append("."); }
    else if (from) { p.append("Sailing from "); port(from); p.append("; where it was going is not recorded."); }
    else if (to) { p.append("Sailing to "); port(to); p.append("; where it came from is not recorded."); }
  }
  /* the date line: "Lost on 15 April 1912", "Lost in 1912" */
  function lostLine(date, year) {
    const t = String(date || (year ? year : "")).trim();
    if (!t) return "Date of loss unknown";
    const range = t.match(/^(\d{1,4}(?: BC)?)\s*[–-]\s*(\d{1,4}(?: BC)?)$/);
    if (range) return "Lost sometime between " + range[1] + " and " + range[2];
    return "Lost " + (/^\d{1,4}( BC)?$/.test(t) ? "in " : /^(\d{1,2} )?[A-Z][a-z]+ \d|^[A-Z][a-z]+ \d{1,2},/.test(t) ? "on " : "") + t;
  }
  /* a named period, as words: "in the post-medieval period", "during the First World War";
     several periods ("20th Century; Modern") give the narrowest, unknown names give nothing */
  const PERIODS = {
    "modern": "in modern times", "post medieval": "in the post-medieval period", "medieval": "in the medieval period",
    "early medieval": "in the early medieval period", "roman": "in Roman times", "late roman": "in late Roman times",
    "roman imperial": "in the time of the Roman Empire", "early roman imperial": "in the early Roman Empire",
    "roman republic": "in the time of the Roman Republic", "roman republican": "in the time of the Roman Republic",
    "late republican": "in the late Roman Republic", "hellenistic": "in the Hellenistic period",
    "classical": "in the Classical period", "classical greek": "in the Classical period of Greece",
    "archaic": "in the Archaic period", "greek": "in Greek times", "phoenician": "in Phoenician times",
    "etruscan": "in Etruscan times", "byzantine": "in the Byzantine period", "early byzantine": "in the early Byzantine period",
    "late byzantine": "in the late Byzantine period", "late antique": "in late antiquity", "late antiquity": "in late antiquity",
    "iron age": "in the Iron Age", "bronze age": "in the Bronze Age", "late bronze age": "in the late Bronze Age",
    "middle bronze age": "in the middle Bronze Age", "later prehistoric": "in later prehistory",
  };
  function periodPart(raw) {
    let p = String(raw).trim();
    const inner = p.match(/\(((?:early |mid |late )?\d{1,2}(?:st|nd|rd|th) century)\)/i);
    if (/[()]/.test(p)) { if (!inner) return null; p = inner[1]; }
    p = p.toLowerCase().replace(/\s+/g, " ");
    if (/world war/.test(p)) return "during the " + p.replace(/\b[a-z]/g, (c) => c.toUpperCase());
    if (/^(early |mid |late )?\d{1,2}(st|nd|rd|th) century$/.test(p)) return "in the " + p;
    return PERIODS[p] || null;
  }
  function periodPhrase(raw) {
    let best = null;
    for (const part of String(raw || "").split(/\s*;\s*/)) {
      const p = part && periodPart(part);
      if (p && /century|World War/.test(p)) return p;
      best = best || p;
    }
    return best;
  }
  const yearWord = (y) => (y < 0 ? -y + " BC" : String(y));
  const yearPair = (lo, hi, and) => (lo < 0 && hi < 0 ? -lo + and + -hi + " BC" : lo < 0 ? -lo + " BC" + and + "AD " + hi : lo + and + hi);
  /* the date line of any record: its date or year, else the period or span its sources give */
  function whenLost(o) {
    if (o.label) return lostLine(o.label);
    if (o.year) return lostLine(null, yearWord(o.year));
    const lo = o.ymin, hi = o.ymax, span = lo != null && hi != null && lo < hi;
    const period = periodPhrase(o.period);
    if (period) return "Lost " + period + (span && !/century|World War|modern/.test(period) ? ", " + yearPair(lo, hi, " to ") : "");
    if (span) return "Lost sometime between " + yearPair(lo, hi, " and ");
    if (lo != null) return "Lost in " + yearWord(lo);
    return "Date of loss unknown";
  }
  /* every dated wreck of the chart, five years to a bar: the background of a record's history */
  let allYearBins = null;
  function historyFigure(box, year, built) {
    if (!year) return;
    if (!allYearBins) {
      allYearBins = new Float64Array(Math.ceil((YEAR_HI - YEAR_LO) / 5));
      for (let k = 0; k < N; k++) { const y = yearA[k]; if (y) allYearBins[y < YEAR_LO ? 0 : Math.min(allYearBins.length - 1, Math.floor((y - YEAR_LO) / 5))]++; }
    }
    window.WAFigures.history(box, { bins: allYearBins, per: 5, lo: YEAR_LO, hi: YEAR_HI, year, built: built && built < year ? built : null });
    html("p", "fig-cap", "The grey bars are all the dated wrecks on this chart, five years to a bar.", box);
  }
  function factsList(box) {
    const dl = html("dl", "facts", null, box);
    const row = (k, val) => {
      if (val == null || val === "") return;
      html("dt", null, k, dl);
      const dd = html("dd", null, String(val), dl);
      if (shouting(val)) dd.classList.add("allcaps");
    };
    return row;
  }
  function fillRecord(i, d, box, dp) {
    dp.textContent = lostLine(d.date, yearA[i]);
    if (d.dateNote) {
      dp.append(" ");
      const n = html("span", "note", "*", dp);
      n.title = d.dateNote;
    }
    const name = nameOf(i), cls = clsOf(i);
    /* what it was, in one line */
    const kind = [];
    if (!isNamed(i) && !d.type) kind.push("Vessel not identified");
    else if (d.clsInferred || cls === "unknown") kind.push(d.type ? cap(d.type) : "Type of vessel not recorded");
    else kind.push(cap(d.type) || CLASS_NOUN[cls]);
    if (d.flag) kind.push(flagName(d.flag) + " flag");
    if (d.tons) kind.push(fmt(d.tons) + " tons");
    html("p", "rec-kind", kind.join(" · "), box);
    const history = html("div", "rec-history", null, box);
    /* the account, in the words of its source */
    const story = html("section", "rec-story", null, box);
    if (d.lede) {
      const p = html("p", "rec-text lede", null, story);
      appendWithShips(p, d.lede, shipPattern([name, d.raw]));
      const cased = (d.ledeCredits || []).some((c) => c.source === "UKHO");
      html("p", "rec-credit", "From " + (d.ledeCredits || []).map(creditText).join("; ") + ". Shortened, words unchanged" + (cased ? ", capitals lowered" : "") + ".", story);
      if (d.text) {
        const more = html("details", "rec-more", null, story);
        html("summary", null, "Read the whole record", more);
        tellText(more, { text: d.text, credit: d.textCredit, lang: d.textLang, summary: d.textSummary });
      }
    } else if (d.text) {
      tellText(story, { text: d.text, credit: d.textCredit, lang: d.textLang, summary: d.textSummary });
    } else if (d.accounts && d.accounts.length) {
      /* no text of its own: the first further record is told as the story */
    } else {
      html("p", "rec-note", isNamed(i) ? "The sources tell no more about this loss than the facts below." : "The sources mark this wreck on their charts without naming the vessel or telling its story.", story);
    }
    (d.accounts || []).forEach((a, j) => tellText(story, a, !!(d.text || d.lede) || j > 0));
    /* the last voyage */
    if (d.from || d.to) {
      html("h3", "rec-h", "The last voyage", box);
      voyageSentence(html("p", "rec-text", null, box), d.from, d.to);
      if (d.fromPos || d.toPos) {
        state.voyage = { i, d };
        window.WAVoyage.mount(box, d, {
          name, named: isNamed(i), cls, year: yearA[i], lat: LAT[i], lon: LON[i],
          coast: renderer.coast, mercY, wrapDx, frame: () => frameVoyage(i, d),
        });
        scheduleOv();
      }
    }
    /* where it lies: depth, the seabed, the wrecks around, those never found */
    html("h3", "rec-h", "Where it lies", box);
    const sea = seaBlock(box, { lon: LON[i], lat: LAT[i], i, recorded: d.depth != null ? +d.depth : null, kind: cls, water: d.sea });
    /* the seabed up close, when it has been surveyed */
    const closeUp = html("div", null, null, box);
    /* the vessel */
    html("h3", "rec-h", "The vessel", box);
    const particulars = html("div", null, null, box);
    const row = factsList(particulars);
    if (!isNamed(i) && !d.type) row("Type", "Not identified");
    else if (d.clsInferred) row("Type", "Not recorded");
    else {
      const bits = [cap(d.type) || CLASS_NOUN[cls]];
      if (d.hull) bits.push(d.hull + " hull");
      if (d.prop && !(d.type || "").toLowerCase().includes(String(d.prop).toLowerCase())) bits.push(d.prop);
      row("Type", bits.join(", "));
    }
    if (d.raw && foldS(d.raw) !== foldS(name)) row("Name in the source", d.raw);
    if (d.built || d.yard || d.buildCity) row("Built", [d.built, d.yard ? "by " + d.yard : null, d.buildCity ? "at " + d.buildCity : null].filter(Boolean).join(" "));
    if (d.tons) row("Size", fmt(d.tons) + " tons" + (d.tonsType ? " (" + d.tonsType + ")" : ""));
    if (d.length) row("Length", fmt(d.length) + " m");
    if (d.flag) row("Flag", flagName(d.flag));
    if (d.cause) row("What happened", cap(d.cause) + (d.cause2 && d.cause2 !== d.cause ? "; " + d.cause2 : "") + (d.attacker ? ", by " + d.attacker : ""));
    else if (d.attacker) row("What happened", "Attacked by " + d.attacker);
    if (d.lost != null) row("People lost", fmt(d.lost));
    if (d.saved != null) row("Survivors", fmt(d.saved));
    if (d.crew != null) row("Crew", fmt(d.crew));
    cargoNote(row, d.cargo);
    if (d.length) window.WAFigures.length(particulars, { metres: +d.length, kind: cls });
    /* sources and notes */
    html("h3", "rec-h", "Sources", box);
    const sources = html("div", null, null, box);
    const ul = html("ul", "rec-list", null, sources);
    for (const code of d.sources || []) {
      const li = html("li", null, sourceName(code), ul);
      const info = (META.sources || {})[code];
      if (!info) continue;
      li.append(" · ");
      html("span", "lic", termsOf(code), li);
    }
    if (d.attribution) html("p", "rec-note", d.attribution, sources);
    const notes = [];
    if (d.dateNote) notes.push(d.dateNote);
    if (isQ(i) || d.qualified) notes.push("A source is not sure of this identification (it says possibly or probably).");
    if (d.yearConflict) notes.push("The sources disagree on the year of loss.");
    if (d.clsInferred) notes.push("The type of vessel is not recorded; its symbol on the chart follows the date of loss.");
    if (d.depth != null) notes.push("Each source measures depth from its own reference level, such as low tide.");
    notes.push("The position is rounded to about 100 m. This chart is not for navigation.");
    const nl = html("ul", "rec-list rec-notes", null, sources);
    notes.forEach((n) => html("li", null, n, nl));
    recordCitation(sources, idOf(i), name);
    let built = d.built ? parseInt(d.built, 10) : null;
    const after = () => historyFigure(history, yearA[i], built);
    archive.enrich(i, Object.assign({ name }, d), {
      row, particulars, sources,
      /* with no date of its own, the record may still give a period or a span of years */
      when: (x) => {
        if (d.date || yearA[i]) return false;
        dp.textContent = whenLost({ period: x.period, ymin: x.year_min, ymax: x.year_max });
        return !!periodPhrase(x.period);
      },
      built: (y) => { if (!built) built = y; },
      place: (pl) => sea.place(pl),
      relief: (ids) => {
        html("h3", "rec-h", "The seabed up close", closeUp);
        html("p", "rec-text", "This survey shows the shape of the seabed around the wreck’s recorded position.", closeUp);
        window.WASoundings.mount(closeUp, { h: html, b: button, load: archive.load, ids, coarse });
      },
      done: after, fail: after,
    });
    scheduleOv();
  }

  /* ---------- where a wreck lies, or what lies at a spot of sea ----------
     The same figures in a record and in a reading of the sea: depth, how the seabed was mapped, the
     wrecks around, and the model's estimate of those never found. */
  function seaBlock(box, o) {
    const block = html("div", "sea-block", null, box);
    const where = html("p", "rec-where", fmtPos(o.lat, o.lon), block);
    const waterName = html("span", "rec-water", o.water ? archive.niceCase(cap(o.water.replace(/^(in|off|near) the /i, "the ").replace(/^the /, ""))) : "", where);
    const self = o.i != null && o.i >= 0 ? o.i : -1;
    /* depth */
    const depthBox = html("div", "fig-block", null, block);
    const depthCap = html("p", "fig-cap", null, block);
    /* the seabed */
    const surveyHead = html("h4", "fig-h", "How well the seabed here is mapped", block);
    const surveyBox = html("div", "fig-block", null, block);
    const surveyCap = html("p", "fig-cap", null, block);
    surveyHead.hidden = true;
    /* the wrecks around */
    const R = 10;
    const near = wrecksNear(o.lon, o.lat, R).filter(([, j]) => j !== self);
    const other = self >= 0 ? " other" : "";
    html("h4", "fig-h", (self >= 0 ? "Other wrecks" : "Wrecks") + " within " + R + " km", block);
    const around = html("div", "fig-pair", null, block);
    const pts = near.map(([, j]) => {
      const e = kmBetween(o.lat, o.lon, o.lat, LON[j]) * Math.sign(wrapDx((LON[j] - o.lon) / 360));
      const n = kmBetween(o.lat, o.lon, LAT[j], o.lon) * Math.sign(LAT[j] - o.lat);
      return [e, n, isNamed(j)];
    });
    window.WAFigures.rose(around, { pts, km: R });
    const aroundText = html("div", "fig-side", null, around);
    const pw = html("p", "rec-text", null, aroundText);
    if (near.length) {
      const named = near.filter(([, j]) => isNamed(j));
      pw.append(near.length === 1 ? "One" + other + " wreck lies within " + R + " km." : fmt(near.length) + other + " wrecks lie within " + R + " km" + (named.length && named.length < near.length ? ", " + fmt(named.length) + " of them named." : "."));
      const show = (named.length ? named : near).slice(0, 3);
      const pl = html("p", "rec-text near-names", show.length === 1 ? "Nearest: " : "Nearest: ", aroundText);
      show.forEach(([dk, j], k) => {
        if (k) pl.append(k === show.length - 1 ? " and " : ", ");
        wreckLink(pl, j, self >= 0 ? "record" : "sea");
        pl.append(" (" + kmText(dk) + (yearA[j] ? ", " + yearA[j] : "") + ")");
      });
      pl.append(".");
    } else {
      const far = wrecksNear(o.lon, o.lat, 300).filter(([, j]) => j !== self);
      if (far.length) {
        pw.append("No" + other + " wreck is charted within " + R + " km. The nearest is ");
        wreckLink(pw, far[0][1], self >= 0 ? "record" : "sea");
        pw.append(", " + kmText(far[0][0]) + " away.");
      } else pw.append("No" + other + " wreck is charted within 300 km.");
    }
    const placeP = html("p", "rec-text", null, aroundText);
    placeP.hidden = true;
    /* the estimate */
    const estHead = html("h4", "fig-h", "Wrecks never found around here, by estimate", block);
    const estBox = html("div", "fig-block", null, block);
    const estCap = html("p", "fig-cap", null, block);
    estHead.hidden = true;
    const sea = renderer.sea;
    let basinName = "";
    const drawDepth = (s) => {
      if (!depthBox.isConnected || depthBox.firstChild) return;
      const floor = s && s.depth != null && s.depth > 0 ? roundDepth(s.depth) : null;
      const rec = o.recorded != null ? roundDepth(o.recorded) : null;
      if (rec == null && floor == null) { depthCap.textContent = "The depth here is not known."; return; }
      window.WAFigures.depth(depthBox, { wreck: rec, floor, kind: o.kind, spot: self < 0, here: self >= 0 ? "The wreck" : "This spot" });
      const m = rec != null ? rec : floor;
      const parts = [];
      if (self >= 0) parts.push(rec != null ? "The records give the wreck a depth of " + fmt(m) + " m." : "The records give no depth; the seabed here is about " + fmt(m) + " m deep.");
      else parts.push("The seabed here is about " + fmt(m) + " m deep.");
      if (rec != null && floor != null && Math.abs(rec - floor) > Math.max(5, floor * 0.25)) parts.push("The depth map gives the seabed around it about " + fmt(floor) + " m; it averages " + (s.kmPx < 1 ? "1 km" : Math.round(s.kmPx) + " km") + " squares, so it can differ from the wreck itself.");
      depthCap.textContent = parts.join(" ");
      archive.pressure(m).then((atm) => {
        if (atm != null && depthCap.isConnected && m >= 5) depthCap.append(" There the water presses " + (atm < 10 ? atm.toFixed(1) : fmt(Math.round(atm))) + " times harder than the air at the surface.");
      });
    };
    if (sea && sea.ok) {
      sea.sampleAt(o.lon, o.lat).then((s) => {
        drawDepth(s);
        if (!s || s.depth == null || !surveyBox.isConnected) return;
        const direct = s.direct, unknown = Math.min(1 - s.direct, s.unknown);
        surveyHead.hidden = false;
        window.WAFigures.survey(surveyBox, { direct, unknown });
        const rest = Math.max(0, 1 - direct - unknown);
        surveyCap.textContent = direct >= 0.99 ? "GEBCO shows direct measurements across this area." :
          rest >= 0.99 ? "GEBCO uses estimated depths here. Other surveys may exist." :
          "Direct measurements cover " + Math.round(direct * 100) + "% of this area in GEBCO." + (unknown > 0.01 ? " The source is unknown for " + Math.round(unknown * 100) + "%." : "") + (rest > 0.01 ? " The rest is estimated." : "");
      }, () => drawDepth(null));
      sea.cells().then((cells) => {
        if (!estBox.isConnected) return;
        const r = nearestCell(cells, o.lon, o.lat);
        if (!r) return;
        const k = cells.k;
        basinName = cap(BASIN[cells.basins[r[k.basin]]] || "open ocean");
        estHead.hidden = false;
        window.WAFigures.estimate(estBox, { known: r[k.recorded], est: r[k.unfound], lo: r[k.q05], hi: r[k.q95] });
        estCap.textContent = "In the " + fmt(r[k.area]) + " km² around " + (self >= 0 ? "the wreck" : "this spot") + ", the sources chart " + (r[k.recorded] === 1 ? "one wreck" : r[k.recorded] ? fmt(r[k.recorded]) + " wrecks" : "no wreck") + ". A statistical model estimates about " + sig(r[k.unfound]) +
          (r[k.recorded] ? " more" : "") + " that have never been found, most likely between " + sig(r[k.q05]) + " and " + sig(r[k.q95]) + ". It is an estimate for the whole area: it cannot say where any of them lie.";
      }, () => {});
    } else drawDepth(null);
    if (!waterName.textContent) {
      const fallback = () => { if (waterName.isConnected && !waterName.textContent && basinName) waterName.textContent = basinName; };
      archive.ensureIndex().then(() => {
        if (!waterName.isConnected || waterName.textContent) return;
        const rows = archive.rows(), seas = new Map();
        for (const [, j] of wrecksNear(o.lon, o.lat, 60)) { const w = rows[j][2]; if (w && w !== "Unlocated") seas.set(w, (seas.get(w) || 0) + 1); }
        const top = [...seas].sort((a, b) => b[1] - a[1])[0];
        if (top) waterName.textContent = archive.niceCase(top[0]);
        else if (basinName) fallback();
        else setTimeout(fallback, 1500);
      }, () => setTimeout(fallback, 1500));
    }
    return {
      place(pl) {
        if (!placeP.isConnected || !pl) return;
        const [, , n, positions, , first, last, area] = pl;
        placeP.hidden = false;
        placeP.textContent = (self >= 0 ? "It lies" : "This spot lies") + " in one of the busiest wreck sites on the chart: " + fmt(n) + " wrecks within about " + fmt(area) + " km²" + (first && last && first !== last ? ", lost between " + first + " and " + last : "") + ".";
        void positions;
      },
    };
  }
  function renderDocument(i) {
    panelBody.replaceChildren();
    setFragment("#w=" + archive.rows()[i][12]);
    const box = html("article", "record", null, panelBody);
    archive.documentPage(box, i, backLink);
  }
  function renderList(opts) {
    panelBody.replaceChildren();
    const box = html("article", "record list", null, panelBody);
    const cur = archive.current();
    if (opts.resume && cur) archive.list(box, cur.spec, true);
    else archive.list(box, opts.spec, false);
  }
  /* frame the voyage of a record on the chart, beside the open panel */
  /* show the charted members of a list: the box of most of them, cut where the world wraps */
  function frameSet(ids, near) {
    if (!ids.length) return;
    const xs = ids.map((i) => WX[i]).sort((a, b) => a - b);
    let gap = xs[0] + 1 - xs[xs.length - 1], cut = 0;
    for (let k = 1; k < xs.length; k++) { const g = xs[k] - xs[k - 1]; if (g > gap) { gap = g; cut = k; } }
    const ux = xs.slice(cut).concat(xs.slice(0, cut).map((x) => x + 1));
    const ys = ids.map((i) => WY[i]).sort((a, b) => a - b);
    const q = (arr, t) => arr[Math.min(arr.length - 1, Math.max(0, Math.round(t * (arr.length - 1))))];
    const lo = ids.length > 40 ? 0.04 : 0;
    const x0 = q(ux, lo), x1 = q(ux, 1 - lo), y0 = q(ys, lo), y1 = q(ys, 1 - lo);
    const f = freeRect();
    const pad = 56;
    const w = Math.max(60, f.x1 - f.x0 - 2 * pad), h = Math.max(60, f.y1 - f.y0 - 2 * pad);
    const minSpan = near ? 0.0006 : 0.0012;
    const spanX = Math.max(minSpan, x1 - x0), spanY = Math.max(minSpan, y1 - y0);
    const z = clamp(Math.log2(Math.min(w / spanX, h / spanY) / 256), state.home ? state.home.z : state.zMin, 9);
    const S = 256 * Math.pow(2, z);
    const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
    const fx = (f.x0 + f.x1) / 2, fy = (f.y0 + f.y1) / 2;
    flyTo(clampView({ z, cx: cx - (fx - state.W / 2) / S, cy: cy - (fy - state.H / 2) / S }));
  }
  function frameVoyage(i, d) {
    const x0 = WX[i];
    const pts = [[x0, WY[i]]];
    for (const pos of [d.fromPos, d.toPos]) if (pos) pts.push([x0 + wrapDx((pos[1] + 180) / 360 - x0), mercY(pos[0])]);
    flyTo(fitPoints(pts, 70, state.zMin, 9));
  }
  /* the view that shows a few world points in the free part of the chart and clear of its furniture:
     the widest fit first, slid within the free space, then a little wider until no point lies under
     the title, the legend, the scale or the compass */
  function fitPoints(pts, pad, zLo, zHi) {
    const f = freeRect();
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const bx0 = Math.min(...xs), bx1 = Math.max(...xs), by0 = Math.min(...ys), by1 = Math.max(...ys);
    const fw = Math.max(60, f.x1 - f.x0 - 2 * pad), fh = Math.max(60, f.y1 - f.y0 - 2 * pad);
    const spanX = Math.max(1e-6, bx1 - bx0), spanY = Math.max(1e-6, by1 - by0);
    const zFit = clamp(Math.log2(Math.min(fw / spanX, fh / spanY) / 256), zLo, zHi);
    const furn = state.obstacles.filter((r) => r.id !== "panel");
    const clear = (sx, sy) => !furn.some((r) => sx > r.x0 - 24 && sx < r.x1 + 24 && sy > r.y0 - 24 && sy < r.y1 + 24);
    const at = [0.5, 0.35, 0.65, 0.2, 0.8, 0.05, 0.95];
    for (let z = zFit; z >= Math.max(zLo, zFit - 1.5) - 1e-9; z -= 0.25) {
      const S = 256 * Math.pow(2, z);
      const roomX = Math.max(0, fw - spanX * S), roomY = Math.max(0, fh - spanY * S);
      let best = null;
      for (const ax of at) for (const ay of at) {
        const left = f.x0 + pad + roomX * ax, top = f.y0 + pad + roomY * ay;
        if (!pts.every((p) => clear(left + (p[0] - bx0) * S, top + (p[1] - by0) * S))) continue;
        const cost = (ax - 0.5) * (ax - 0.5) + (ay - 0.5) * (ay - 0.5);
        if (!best || cost < best.cost) best = { cost, left, top };
      }
      if (best) return { z, cx: bx0 + (state.W / 2 - best.left) / S, cy: by0 + (state.H / 2 - best.top) / S };
    }
    const S = 256 * Math.pow(2, zFit);
    const fx = (f.x0 + f.x1) / 2, fy = (f.y0 + f.y1) / 2;
    return { z: zFit, cx: (bx0 + bx1) / 2 - (fx - state.W / 2) / S, cy: (by0 + by1) / 2 - (fy - state.H / 2) / S };
  }

  /* A record link is a catalogue identifier, including for documents without a point. */
  const atlasURL = document.querySelector('link[rel="canonical"]').href;
  const coreURL = "https://doi.org/10.5281/zenodo.25254271";
  const atlasTitle = document.querySelector('meta[name="citation_title"]').content;
  function setFragment(fragment) {
    try { history.replaceState(null, "", location.pathname + location.search + fragment); } catch { /* local files */ }
  }
  function copyButton(parent, label, text) {
    let reset;
    const btn = button("linklike", label, parent, async () => {
      try {
        await navigator.clipboard.writeText(text);
        btn.textContent = "Copied";
        clearTimeout(reset);
        reset = setTimeout(() => { btn.textContent = label; }, 2400);
      } catch {
        // Clipboard access can be unavailable in a local file or a locked-down browser.
        let field = parent.nextElementSibling;
        if (!field || !field.matches(".manual-copy")) {
          field = document.createElement("textarea");
          field.className = "manual-copy";
          field.readOnly = true;
          field.setAttribute("aria-label", "Select and copy this text");
          parent.after(field);
        }
        field.value = text;
        field.focus();
        field.select();
      }
    });
    btn.setAttribute("aria-live", "polite");
  }
  function recordCitation(parent, id, name) {
    const code = html("p", "rec-note", "Catalogue number ", parent);
    html("span", "rec-id", id, code);
    const actions = html("p", "rec-note cite-actions", null, parent);
    const url = atlasURL + "#w=" + id;
    copyButton(actions, "Copy record link", url);
    copyButton(actions, "Copy citation", "Treny Ortega, A. (2026). “" + name +
      "” (" + id + "). In " + atlasTitle + " (v1.0.0). " + url);
  }
  function citations(box) {
    const head = html("h3", "rec-h", "Cite this work", box);
    head.id = "about-cite";
    head.tabIndex = -1;
    function entry(key, title, url) {
      const p = html("p", "citation", title + " ", box);
      const a = html("a", null, url, p);
      a.href = url;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      const actions = html("p", "cite-actions", null, box);
      copyButton(actions, "Copy citation", p.textContent);
      for (const [label, ext] of [["BibTeX", "bib"], ["RIS", "ris"]]) {
        const file = html("a", "linklike", label, actions);
        file.href = "cite/" + key + "." + ext;
        file.download = (key === "atlas" ? "WreckAtlas" : "GlobalWrecks-Core") + "-1.0.0." + ext;
        file.setAttribute("aria-label", "Download " + label + " for " + (key === "atlas" ? "WreckAtlas" : "GlobalWrecks Core"));
      }
    }
    entry("atlas", "Treny Ortega, A. (2026). " + atlasTitle + " (v1.0.0) [Interactive atlas].", atlasURL);
    const note = html("p", "cite-note", "For research, ", box);
    const link = html("a", "linklike", "download GlobalWrecks Core", note);
    link.href = coreURL;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    note.append(" from Zenodo. Its 145,464 records omit individual positions and archive texts. The chart includes additional sources.");
    entry("core", "Treny Ortega, A. (2026). GlobalWrecks Core — Historical shipwreck records, intended voyages and seafloor profiles (v1.0.0) [Data set]. Zenodo.", coreURL);
    html("p", "rec-note", "Each record has its own citation at the foot of the page. When quoting or reusing material, keep the original source credits and licence terms.", box);
    return head;
  }

  /* ---------- notes on the chart ---------- */
  function renderAbout(section) {
    panelBody.replaceChildren();
    const st = META.stats || {};
    const box = html("div", "about", null, panelBody);
    const h = html("h2", "rec-name about-title", "How to read this chart", box);
    h.tabIndex = -1;
    html("p", "lede", "A map of the world’s known shipwrecks. Each dot marks the position given for a wreck in the archives.", box);
    function jumpToCitation() {
      setFragment("#cite");
      citeHeading.focus({ preventScroll: true });
      citeHeading.scrollIntoView({ block: "start" });
    }
    button("linklike cite-jump", "Cite the atlas or download the data", box, jumpToCitation);
    const act = coarse ? "Tap" : "Click";
    html("h3", "rec-h", "Using it", box);
    const ol = html("ol", "about-steps", null, box);
    [
      coarse ? "Move the map with one finger. Pinch to zoom in and out, or use the + and − buttons." : "Drag the map to move it. Zoom with the mouse wheel or with the + and − buttons.",
      "Each dot is a shipwreck. Zoom in and the dots of named wrecks turn into small ships that show what kind of vessel each was.",
      act + " a dot to open the wreck’s page. Everything about it is there: its story, its last voyage, how deep it lies, the wrecks around it and the vessel itself.",
      "Type in the search box to find a ship, a port or a sea by name, or any word in the stories.",
      "In the legend, " + act.toLowerCase() + " a kind of vessel to hide or show it, and drag the two red pointers under Years of loss to choose a period.",
      "Under Beneath the water, choose one of four ways to show the sea. Then " + act.toLowerCase() + " any spot of sea to see what the chart knows about it.",
    ].forEach((t) => html("li", null, t, ol));
    html("h3", "rec-h", "Kinds of vessel", box);
    const kinds = html("dl", "facts about-key about-kinds", null, box);
    for (const c of LEGEND_KINDS) {
      const dt = html("dt", null, null, kinds);
      if (c.k === "unknown") unknownIcon(dt);
      else shipIcon(c.k, dt, null);
      dt.append(c.label);
      html("dd", null, c.tip + ".", kinds);
    }
    html("h3", "rec-h", "Beneath the water", box);
    const dl = html("dl", "facts about-key about-kinds", null, box);
    const k = (term, text, how) => { const dt = html("dt", null, null, dl); dt.append(swatch(FLOOR.find((f) => f.label === term).k), term); const dd = html("dd", null, text, dl); if (how) html("span", "about-how", " " + how, dd); };
    k("Depth", "How deep the sea is: the darker the blue, the deeper. The thicker line marks a depth of 200 m. While it is shown you can keep only the wrecks lying between two depths.",
      "From the GEBCO 2026 map of the seabed, drawn in squares of about 2.4 km at the equator.");
    k("Surveyed", "Dark dots mark direct measurements of the seabed. Pale dots mark areas where the source is unclear. Blank areas use estimated depths. It shows survey work, not depth or danger.",
      "From the GEBCO 2026 record of how each square was measured.");
    k("Wrecks per area", "How many known wrecks lie in each area: the denser the lines, the more wrecks. It follows what the legend shows. It tells where losses were recorded, not how dangerous the sea is.",
      "Counted per 1,000 km² (a square about 32 km wide) and smoothed over a distance that grows as you zoom out.");
    k("Undiscovered", "How many wrecks probably lie in each area but have never been found: the bigger the dots, the more. It is an estimate for whole regions; it cannot point to any single wreck.",
      "From a statistical model of the GlobalWrecks project, built on squares of about 12,000 km² and smoothed over 70 km. Each ocean region has a model of its own, so a seam can show where two meet.");
    const cov = html("div", null, null, box);
    archive.places().then((pl) => {
      const s2 = pl.stats || {};
      const m = s2.mappedFacets || {}, a = s2.allFacets || {};
      let dated = 0;
      for (let i = 0; i < N; i++) if (yearA[i]) dated++;
      html("h3", "rec-h", "What the chart holds", cov);
      const list = html("ul", "about-list", null, cov);
      [
        fmt(st.records) + " records of wrecks from the GlobalWrecks register. " + fmt(st.sites || N) + " of them give an exact position and are drawn on the map; " + fmt(st.named) + " of those have a name. Search also finds the remaining records, including losses without an exact site.",
        "They come from " + Object.keys(META.sources || {}).length + " registers and archives. Most share their records under an open licence. Some have no stated licence. Historic England records declare an open licence that we have yet to verify. Shom and MaSS share their texts under CC BY-SA. Each record names its source and any stated licence. Public access alone does not establish reuse rights.",
        fmt(m.text) + " wrecks on the map have a written account.",
        fmt(dated) + " wrecks on the map have a known year of loss.",
        fmt(a.passage) + " records name both the port the ship left and the port it was going to.",
        fmt(DEPTH_N) + " wrecks on the map have a recorded depth.",
        fmt(s2.surveyed) + " records have a detailed view of the surrounding seabed, " + fmt(s2.surveys) + " survey windows in all.",
        fmt(s2.places) + " busy wreck sites gather " + fmt(s2.inPlaces) + " wrecks on the map.",
      ].forEach((t) => html("li", null, t, list));
      if (document.activeElement === citeHeading) citeHeading.scrollIntoView({ block: "start" });
    }).catch(() => {});
    html("h3", "rec-h", "Good to know", box);
    const good = html("ul", "about-list", null, box);
    [
      "Wrecks appear only where someone reported them. Busy coasts and well-surveyed seas have far more records than the open ocean.",
      "The depth map averages squares of about 2 km, so it can differ from the depth the records give for a wreck.",
      "None of the four ways of showing the sea says how dangerous a place is.",
      "Some texts are in French, Dutch, Norwegian, Swedish or Finnish, as their sources wrote them. Where the register has one, a short summary in English comes first. A computer wrote it, so it may have mistakes.",
      "Positions are rounded to about 100 m. This chart is not for navigation.",
    ].forEach((t) => html("li", null, t, good));
    const citeHeading = citations(box);
    const sh = html("h3", "rec-h", "Sources and licences", box);
    sh.id = "about-sources";
    sh.tabIndex = -1;
    const credits = html("ul", "credits", null, box);
    const item = (head, text, link) => {
      const li = html("li", null, null, credits);
      html("b", null, head, li);
      li.append(text);
      if (link) {
        li.append(" ");
        const a = html("a", null, link.text, li);
        a.href = link.href; a.target = "_blank"; a.rel = "noopener noreferrer";
      }
    };
    item("Wreck records", "GlobalWrecks (WreckAtlas): the Core register of records with a checked open licence, and records from further public sources of the wider Unified register, each under its own terms, listed below. Texts under CC BY-SA 4.0 (Shom, MaSS) are kept in files of their own and shared under the same licence; each names its record and author.");
    for (const code of Object.keys(META.sources || {})) {
      const info = META.sources[code];
      item(SOURCE_NAME[code] || code, (info.credit || "") + " ", info.terms ? { text: licenceName(info.license), href: info.terms } : null);
    }
    const left = META.excluded || {};
    if (Object.keys(left).length) item("Left out", "The register also holds records from " + Object.values(left).map((v) => String(v.credit).split(/[,.(]/)[0].trim() + " (" + v.why + ")").join("; ") + ". They are not shown.");
    item("Curated accounts", "Twenty-five records carry an account shortened from the UK Hydrographic Office (OGL v3.0), the Wreck Inventory of Ireland (CC BY 4.0) and the Australasian Underwater Cultural Heritage Database (CC BY 3.0 AU), wording unchanged; records in capitals are set in sentence case. Each keeps the full text it quotes.");
    item("Coastline, depth and soundings", (META.gebco || "GEBCO 2026 Grid") + ", with its type identifier grid. Land and water from the type identifier; lakes are drawn where GEBCO charts them.");
    item("Undiscovered wrecks", "Regional scenarios of the Unified analysis of the GlobalWrecks project (descriptive scenarios only).");
    item("Water names", META.naturalEarth || "Natural Earth (public domain).");
    item("Towns", META.geonames || "GeoNames (CC BY 4.0).");
    if (META.ports) item("Ports", META.ports);
    item("Type", "IM Fell types, digitized by Igino Marini (SIL Open Font License). Ship symbols drawn for this chart.");
    item("Snapshot", (META.snapshot || "") + ", built " + (META.built || "") + ".");
    html("p", "rec-note", "Positions are rounded to 0.001° (about 100 m). Inset voyages join recorded places and do not trace a course. Links to other sites open only when chosen. Not for navigation.", box);
    html("p", "sign", "Alejandro Treny Ortega · WreckAtlas · 2026", box);
    if (section === "cite") requestAnimationFrame(() => { if (box.isConnected) jumpToCitation(); });
    if (section === "sources") requestAnimationFrame(() => sh.scrollIntoView({ block: "start" }));
  }

  /* ---------- a reading of the sea ---------- */
  const BASIN = {
    arctic: "Arctic", caribbean_gulf: "Caribbean and Gulf of Mexico", indian_ocean: "Indian Ocean",
    mediterranean_black: "Mediterranean and Black Sea", ne_pacific: "North-east Pacific", north_atlantic: "North Atlantic",
    north_sea_baltic: "North Sea and Baltic", nw_pacific: "North-west Pacific", open_ocean_other: "open ocean",
    se_pacific: "South-east Pacific", south_atlantic: "South Atlantic", southern_ocean: "Southern Ocean",
    sw_pacific_oceania: "South-west Pacific and Oceania", "": "open ocean",
  };
  function fmtPos(lat, lon) {
    return fmtDeg(Math.abs(lat)) + " " + (lat < 0 ? "S" : "N") + ", " + fmtDeg(Math.abs(lon)) + " " + (lon < 0 ? "W" : "E");
  }
  function kmBetween(lat1, lon1, lat2, lon2) {
    const r = Math.PI / 180;
    const a = Math.sin(((lat2 - lat1) * r) / 2) ** 2 + Math.cos(lat1 * r) * Math.cos(lat2 * r) * Math.sin(((lon2 - lon1) * r) / 2) ** 2;
    return 12742.0 * Math.asin(Math.min(1, Math.sqrt(a)));
  }
  /* every charted wreck within km of a point, nearest first */
  function wrecksNear(lon, lat, km) {
    const wx = (lon + 180) / 360, wy = mercY(lat);
    const r = km / (40075.017 * Math.max(0.05, Math.cos((lat * Math.PI) / 180)));
    const gx0 = Math.floor((wx - r) * GRID), gx1 = Math.floor((wx + r) * GRID);
    const gy0 = clamp(Math.floor((wy - r) * GRID), 0, GRID - 1), gy1 = clamp(Math.floor((wy + r) * GRID), 0, GRID - 1);
    const out = [];
    for (let gy = gy0; gy <= gy1; gy++) {
      for (let gxw = gx0; gxw <= gx1; gxw++) {
        const c = gy * GRID + (gxw & (GRID - 1));
        for (let k = cellStart[c], ke = cellStart[c + 1]; k < ke; k++) {
          const i = cellItems[k];
          const d = kmBetween(lat, lon, LAT[i], LON[i]);
          if (d <= km) out.push([d, i]);
        }
      }
    }
    out.sort((a, b) => a[0] - b[0]);
    return out;
  }
  const kmText = (d) => (d < 1 ? (Math.round(d * 10) / 10).toFixed(1) : d < 10 ? d.toFixed(1) : fmt(Math.round(d))) + " km";
  function wreckLink(p, i, from) {
    const b = button("linklike", nameOf(i), p, () => select(i, { fly: true, back: from === "sea" ? "sea" : null }));
    b.addEventListener("mouseenter", () => setLit(i));
    b.addEventListener("mouseleave", () => setLit(-1));
    return b;
  }
  function nearestCell(cells, lon, lat) {
    const k = cells.k;
    let best = null, bd = Infinity;
    const gy = Math.floor((lat + 90) / 2), gx = Math.floor(((((lon + 180) % 360) + 360) % 360) / 2);
    for (let dy = -2; dy <= 2; dy++) {
      for (let dx = -3; dx <= 3; dx++) {
        const list = cells.grid.get((gy + dy) * 1000 + (((gx + dx) % 180) + 180) % 180);
        if (!list) continue;
        for (const j of list) {
          const r = cells.rows[j];
          const d = kmBetween(lat, lon, r[k.lat], r[k.lon]);
          if (d < bd) { bd = d; best = r; }
        }
      }
    }
    return best && bd < 130 ? best : null;
  }
  const sig = (v) => (v >= 10 ? fmt(Math.round(v)) : v >= 1 ? v.toFixed(1) : v >= 0.1 ? v.toFixed(2) : v.toFixed(3));
  function renderSea() {
    const note = state.note;
    panelBody.replaceChildren();
    if (!note) return;
    const box = html("article", "record sea-note", null, panelBody);
    const head = html("h2", "rec-name", "This spot in the sea", box);
    head.tabIndex = -1;
    html("p", "rec-date", "What the chart knows about the point you chose", box);
    const sea = seaBlock(box, { lon: note.lon, lat: note.lat, i: -1, recorded: null, kind: null });
    html("p", "rec-note sea-key-note", "Depths and surveys come from the GEBCO 2026 map of the seabed; the wrecks are those of this chart. None of these figures says that a place is dangerous.", box);
    /* the busiest wreck site around the point, when there is one */
    archive.ensureIndex().then(() => {
      if (!box.isConnected) return;
      const rows = archive.rows(), counts = new Map();
      for (const [d, i] of wrecksNear(note.lon, note.lat, 8)) if (rows[i][13] != null) counts.set(rows[i][13], (counts.get(rows[i][13]) || 0) + 1);
      const place = [...counts].sort((a, b) => b[1] - a[1])[0];
      if (place) archive.places().then((pl) => sea.place(pl.rows[place[0]]), () => {});
    }, () => {});
    scheduleOv();
  }

  /* ---------- marks on the chart: the point being read, the voyage of the open record ---------- */
  function drawNote(ctx) {
    const n = state.note;
    if (!n) return;
    const [x, y] = worldToScreen(n.wx, n.wy);
    if (x < -20 || x > state.W + 20 || y < -20 || y > state.H + 20 || underFurniture(x, y)) return;
    ctx.strokeStyle = "#a52c27";
    ctx.lineWidth = 1.1;
    ctx.beginPath();
    ctx.arc(x, y, 6, 0, 6.2832);
    ctx.moveTo(x - 12, y); ctx.lineTo(x - 3, y);
    ctx.moveTo(x + 3, y); ctx.lineTo(x + 12, y);
    ctx.moveTo(x, y - 12); ctx.lineTo(x, y - 3);
    ctx.moveTo(x, y + 3); ctx.lineTo(x, y + 12);
    ctx.stroke();
    if (n.pending) {
      ctx.lineWidth = 0.6;
      ctx.setLineDash(SEL_DASH);
      ctx.beginPath(); ctx.arc(x, y, 10, 0, 6.2832); ctx.stroke();
      ctx.setLineDash(EMPTY_DASH);
    }
  }
  function voyagePoints() {
    const { i, d } = state.voyage;
    const [sx, sy] = worldToScreen(WX[i], WY[i]);
    const pts = [null, [sx, sy], null];
    const S = S_();
    const at = (pos) => [sx + wrapDx((pos[1] + 180) / 360 - WX[i]) * S, sy + (mercY(pos[0]) - WY[i]) * S];
    if (d.fromPos) pts[0] = at(d.fromPos);
    if (d.toPos) pts[2] = at(d.toPos);
    return pts;
  }
  function drawVoyageLegs(ctx) {
    const pts = voyagePoints();
    const [cx, cy] = pts[1];
    const m = markInto(state.voyage.i, _m);
    const stop = m.kind === "dot" ? 16 : 25;
    ctx.save();
    const f = freeRect();
    ctx.beginPath();
    ctx.rect(f.x0, f.y0, f.x1 - f.x0 - 2, f.y1 - f.y0);
    ctx.clip();
    ctx.strokeStyle = "#1f1b18";
    ctx.lineCap = "round";
    for (const side of [0, 2]) {
      if (!pts[side]) continue;
      const [px, py] = pts[side];
      const dx = px - cx, dy = py - cy, len = Math.hypot(dx, dy);
      if (len < stop + 6) continue;
      const bend = Math.min(60, len * 0.12) * (dx < 0 ? -1 : 1);
      const qx = cx + dx / 2 + (dy / len) * bend, qy = cy + dy / 2 - (dx / len) * bend;
      ctx.beginPath();
      ctx.moveTo(px, py);
      for (let k = 1; k <= 128; k++) {
        const t = k / 128, u = 1 - t;
        const x = u * u * px + 2 * u * t * qx + t * t * cx, y = u * u * py + 2 * u * t * qy + t * t * m.y;
        if (Math.hypot(x - cx, y - m.y) < stop) break;
        ctx.lineTo(x, y);
      }
      ctx.lineWidth = side ? 1.3 : 1.1;
      ctx.setLineDash(side ? [0.1, 3.4] : [4.4, 2.8]);
      ctx.stroke();
    }
    ctx.restore();
  }
  let voyagePortN = 0;
  const voyagePorts = [];
  function placeVoyagePorts() {
    voyagePortN = 0;
    const pts = voyagePoints();
    const d = state.voyage.d;
    for (const side of [0, 2]) {
      if (!pts[side]) continue;
      const [x, y] = pts[side];
      const f = freeRect();
      if (x < f.x0 + 6 || x > f.x1 - 6 || y < f.y0 + 6 || y > f.y1 - 6 || underFurniture(x, y)) continue;
      const nm = String(side ? d.to : d.from || "").toUpperCase();
      const tw = textW(nm, FONT.town) + nm.length * 0.2;
      let lx = x + 6.5;
      if (lx + tw > state.W - 4 || hitsObstacles(lx - 2, y - 6, lx + tw + 2, y + 6, true)) lx = x - 6.5 - tw;
      voyagePorts[voyagePortN++] = { x, y, nm, lx, tw };
      pushPlaced(x - 5, y - 6, Math.max(x + 5, lx + tw + 2), y + 6);
      pushPlaced(Math.min(x - 5, lx - 2), y - 6, x + 5, y + 6);
    }
  }
  function hitsVoyagePort(x0, y0, x1, y1) {
    for (let k = 0; k < voyagePortN; k++) {
      const p = voyagePorts[k];
      if (x0 < Math.max(p.x + 5, p.lx + p.tw + 2) && x1 > Math.min(p.x - 5, p.lx - 2) && y0 < p.y + 7 && y1 > p.y - 7) return true;
    }
    return false;
  }
  function drawVoyagePorts(ctx) {
    ctx.save();
    ctx.font = FONT.town;
    if (hasLetterSpacing) ctx.letterSpacing = "0.2px";
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.lineJoin = "round";
    for (let k = 0; k < voyagePortN; k++) {
      const p = voyagePorts[k];
      ctx.strokeStyle = "#1f1b18"; ctx.lineWidth = 0.9;
      ctx.fillStyle = "#fff";
      ctx.beginPath(); ctx.arc(p.x, p.y, 3.3, 0, 6.2832); ctx.fill(); ctx.stroke();
      ctx.fillStyle = "#1f1b18";
      ctx.beginPath(); ctx.arc(p.x, p.y, 1.15, 0, 6.2832); ctx.fill();
      ctx.lineWidth = 2.6; ctx.strokeStyle = "rgba(255,255,255,0.85)";
      ctx.strokeText(p.nm, p.lx, p.y + 0.5);
      ctx.fillText(p.nm, p.lx, p.y + 0.5);
    }
    if (hasLetterSpacing) ctx.letterSpacing = "0px";
    ctx.restore();
    voyagePortN = 0;
  }

  /* ---------- legend and filters ---------- */
  function shipIcon(cls, parent, klass) {
    const s = svg("svg", { class: klass, viewBox: "0 0 36 26", "aria-hidden": "true", focusable: "false" }, parent);
    svg("use", { href: "#i-" + cls }, s);
    return s;
  }
  /* ---------- a range on an engraved rule ----------
     Two pointers on a printed scale, with the counts above it drawn as a small bar chart. A pointer
     follows the finger or the mouse and the chart answers at once; a press on the rule sends the
     nearer pointer there; the arrow keys nudge it; a double click shows the whole range again. */
  function rangeRule(host, o) {
    host.replaceChildren();
    const cv = html("canvas", "rr-cv", null, host);
    cv.setAttribute("aria-hidden", "true");
    const v = o.values.slice();
    const hs = [0, 1].map((k) => {
      const el = html("div", "rr-h rr-h" + k, null, host);
      el.tabIndex = 0;
      el.setAttribute("role", "slider");
      el.setAttribute("aria-label", o.labels[k]);
      el.setAttribute("aria-valuemin", "0");
      el.setAttribute("aria-valuemax", String(o.n));
      return el;
    });
    let bins = null, per = 1, drag = null;
    const PAD = 7;
    const unitAt = (clientX) => {
      const r = host.getBoundingClientRect();
      return clamp(Math.round(((clientX - r.left - PAD) / Math.max(1, r.width - 2 * PAD)) * o.n), 0, o.n);
    };
    function layout() {
      for (let k = 0; k < 2; k++) {
        hs[k].style.left = "calc(" + PAD + "px + (100% - " + 2 * PAD + "px) * " + (v[k] / o.n).toFixed(5) + ")";
        hs[k].setAttribute("aria-valuenow", String(v[k]));
        hs[k].setAttribute("aria-valuetext", o.text(v[k], k));
      }
      host.classList.toggle("narrowed", v[0] > 0 || v[1] < o.n);
      draw();
    }
    function draw() {
      const W = Math.round(host.clientWidth), H = Math.round(host.clientHeight);
      if (!W || !H) return;
      const d = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
      if (cv.width !== W * d || cv.height !== H * d) { cv.width = W * d; cv.height = H * d; }
      const ctx = cv.getContext("2d");
      ctx.setTransform(d, 0, 0, d, 0, 0);
      ctx.clearRect(0, 0, W, H);
      const x = (u) => PAD + ((W - 2 * PAD) * u) / o.n;
      const base = H - 7, top = 1;
      // the chosen span: a wash under the bars
      if (v[0] > 0 || v[1] < o.n) {
        ctx.fillStyle = "rgba(165, 44, 39, 0.05)";
        ctx.fillRect(x(v[0]), top, Math.max(1, x(v[1]) - x(v[0])), base - top);
      }
      if (bins) {
        let max = 1;
        for (let k = 0; k < bins.length; k++) if (bins[k] > max) max = bins[k];
        const bw = (W - 2 * PAD) * per / o.n;
        for (let k = 0; k < bins.length; k++) {
          const c = bins[k];
          if (!c) continue;
          const u0 = k * per, u1 = Math.min(o.n, u0 + per);
          const inside = u1 > v[0] && u0 <= v[1] && !(u0 === v[1] && per > 1 && v[1] < o.n && u1 > v[1] + 1);
          const hgt = Math.max(1.2, (base - top - 1) * Math.sqrt(c / max));
          ctx.fillStyle = inside ? "#2b2621" : "#c7bcae";
          ctx.fillRect(x(u0) + Math.min(0.6, bw * 0.15), base - hgt, Math.max(0.8, bw - Math.min(1.2, bw * 0.3)), hgt);
        }
      }
      // the rule: a heavy line and a hairline, as the border of the chart is drawn
      ctx.fillStyle = "#1f1b18";
      ctx.fillRect(PAD - 1, base, W - 2 * PAD + 2, 1.2);
      ctx.fillRect(PAD - 1, base + 2.6, W - 2 * PAD + 2, 0.5);
      for (const [u, major] of o.ticks || []) ctx.fillRect(Math.round(x(u)) - 0.3, base + 2.6, 0.7, major ? 4.2 : 2.4);
    }
    function set(k, u, quiet) {
      u = k === 0 ? Math.min(u, v[1]) : Math.max(u, v[0]);
      if (u === v[k]) return;
      v[k] = u;
      layout();
      if (!quiet) o.onInput(v[0], v[1]);
    }
    host.addEventListener("pointerdown", (e) => {
      if (e.button) return;
      const u = unitAt(e.clientX);
      let k = e.target === hs[0] ? 0 : e.target === hs[1] ? 1 : Math.abs(u - v[0]) < Math.abs(u - v[1]) ? 0 : Math.abs(u - v[0]) > Math.abs(u - v[1]) ? 1 : u < v[0] ? 0 : 1;
      drag = { k, id: e.pointerId, tie: v[0] === v[1] && (e.target === hs[0] || e.target === hs[1]) };
      try { host.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
      host.classList.add("dragging");
      hs[k].focus({ preventScroll: true });
      if (e.target !== hs[k]) set(k, u);
      e.preventDefault();
    });
    host.addEventListener("pointermove", (e) => {
      if (!drag || e.pointerId !== drag.id) return;
      const u = unitAt(e.clientX);
      if (drag.tie) {
        // two pointers on one mark: the first movement says which one is taken
        if (u === v[0]) return;
        drag.k = u < v[0] ? 0 : 1;
        drag.tie = false;
        hs[drag.k].focus({ preventScroll: true });
      }
      set(drag.k, u);
    });
    const end = (e) => { if (drag && e.pointerId === drag.id) { drag = null; host.classList.remove("dragging"); } };
    host.addEventListener("pointerup", end);
    host.addEventListener("pointercancel", end);
    host.addEventListener("dblclick", () => { v[0] = 0; v[1] = o.n; layout(); o.onInput(v[0], v[1]); });
    hs.forEach((el, k) => el.addEventListener("keydown", (e) => {
      const big = o.page || 10;
      const step = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -big, PageUp: big }[e.key];
      if (step) set(k, clamp(v[k] + step * (e.shiftKey ? big : 1), 0, o.n));
      else if (e.key === "Home") set(k, k ? v[0] : 0);
      else if (e.key === "End") set(k, k ? o.n : v[1]);
      else return;
      e.preventDefault();
      e.stopPropagation();
    }));
    if (window.ResizeObserver) new ResizeObserver(() => draw()).observe(host);
    layout();
    return {
      bars(b, unitsPerBin) { bins = b; per = unitsPerBin; draw(); },
      set(a, b) { v[0] = a; v[1] = b; layout(); },
      draw,
      values: () => v.slice(),
    };
  }
  function buildLegend() {
    const grid = $("legendGrid");
    grid.replaceChildren();
    for (const c of LEGEND_KINDS) {
      const b = button("lg", null, grid);
      b.dataset.k = c.k;
      b.setAttribute("aria-pressed", "true");
      if (c.k === "unknown") unknownIcon(b);
      else shipIcon(c.k, b, null);
      const lbl = html("span", "lbl", c.label, b);
      html("span", "n", "", lbl);
      if (c.sub) html("span", "sub", c.sub, lbl);
      const only = () => {
        for (const k in state.classOn) state.classOn[k] = k === c.k;
        state.unnamedOn = c.k === "unknown";
      };
      b.addEventListener("click", () => {
        const v = !kindOn(c.k);
        state.classOn[c.k] = v;
        if (c.k === "unknown") state.unnamedOn = v;
        if (!Object.values(state.classOn).some(Boolean)) only();
        filtersChanged();
      });
      // two quick taps are two toggles, never "show only these": a finger cannot aim a double click
      let touched = false;
      b.addEventListener("pointerdown", (e) => { touched = e.pointerType === "touch"; });
      b.addEventListener("dblclick", (e) => {
        e.preventDefault();
        if (touched) return;
        only();
        filtersChanged();
      });
    }
    yearRule = rangeRule($("yearRule"), {
      n: YEAR_HI - YEAR_LO, values: [0, YEAR_HI - YEAR_LO], page: 10,
      labels: ["Earliest year shown", "Latest year shown"],
      text: (u, k) => (k === 0 && u === 0 ? "1500 and earlier" : String(YEAR_LO + u)),
      ticks: [0, 50, 100, 150, 200, 250, 300, 350, 400, 450, 500].map((u) => [u, u % 100 === 0]),
      onInput: (a, b) => { state.y0 = YEAR_LO + a; state.y1 = YEAR_LO + b; filtersChanged(); },
    });
    const ticks = $("periodTicks");
    ticks.replaceChildren();
    for (const y of [1500, 1600, 1700, 1800, 1900, 2000]) {
      const sp = html("span", null, String(y), ticks);
      sp.style.left = ((100 * (y - YEAR_LO)) / (YEAR_HI - YEAR_LO)).toFixed(2) + "%";
    }
    let dated = 0;
    for (let i = 0; i < N; i++) if (yearA[i]) dated++;
    $("kindsOut").textContent = (coarse ? "Tap" : "Click") + " one to hide or show it";
    $("periodNote").textContent = "The bars count the " + fmt(dated) + " wrecks whose year is known. The other " + fmt(N - dated) + " appear only with all years.";
    legendToggle.addEventListener("click", () => setLegendOpen(legendEl.classList.contains("collapsed")));
    buildFloor();
    syncLegend();
  }
  let legendRaf = 0, yearRule = null, depthRule = null;
  const kindOn = (k) => (k === "unknown" ? state.classOn.unknown || state.unnamedOn : state.classOn[k]);
  function filtersChanged() {
    syncFilterCache();
    clearHover();
    if (state.selected >= 0 && !passes(state.selected)) dismissRecord();
    glDirty = ovDirty = true;
    armRaf();
    // the counts follow a dragged pointer frame by frame
    if (!legendRaf) legendRaf = requestAnimationFrame(() => { legendRaf = 0; syncLegend(); });
  }
  function setLegendOpen(open) {
    legendEl.classList.toggle("collapsed", !open);
    legendToggle.setAttribute("aria-expanded", String(open));
    drawLegendFrame();
    measure();
    schedule();
  }
  function syncLegend() {
    const counts = {};
    let total = 0, unnamed = 0;
    syncFilterCache();
    for (let i = 0; i < N; i++) {
      if (filterObj.selection && !filterObj.selection[i]) continue;
      const y = yearA[i];
      if (!fAllYears && (!y || y < fY0 || y > fY1)) continue;
      if (fDepth) { const dq = depthA[i]; if (dq === 65535 || dq / 4 < fD0 || dq / 4 > fD1) continue; }
      if (isNamed(i)) {
        const k = clsOf(i);
        counts[k] = (counts[k] || 0) + 1;
        if (state.classOn[k]) total++;
      } else {
        unnamed++;
        if (state.unnamedOn) total++;
      }
    }
    counts.unknown = (counts.unknown || 0) + unnamed;
    for (const b of $("legendGrid").children) {
      const k = b.dataset.k;
      const on = kindOn(k);
      const c = LEGEND_KINDS.find((q) => q.k === k);
      b.setAttribute("aria-pressed", on ? "true" : "false");
      b.querySelector(".n").textContent = fmt(counts[k] || 0);
      b.setAttribute("aria-label", c.label + ", " + fmt(counts[k] || 0) + (c.sub ? " " + c.sub : ""));
      b.title = c.tip + ". " + (coarse ? "Tap" : "Click") + " to " + (on ? "hide" : "show") + " them" + (coarse ? "." : "; double-click to show only these.");
    }
    const from = state.y0 <= YEAR_LO ? "Up to " + state.y1 : state.y0 + " – " + state.y1;
    $("periodOut").textContent = fAllYears ? "All years · " + fmt(total) + (total === 1 ? " wreck" : " wrecks")
      : from + " · " + fmt(total) + (total === 1 ? " dated wreck" : " dated wrecks");
    if (state.layer === 1) syncDepthOut();
    drawHistogram();
  }
  /* wrecks lost in every five years, as the rule's bar chart; undated wrecks have no bar */
  const yearBins = new Float64Array(Math.ceil((YEAR_HI - YEAR_LO) / 5));
  function drawHistogram() {
    yearBins.fill(0);
    const nb = yearBins.length;
    for (let i = 0; i < N; i++) {
      if (filterObj.selection && !filterObj.selection[i]) continue;
      const y = yearA[i];
      if (!y) continue;
      if (isNamed(i) ? !state.classOn[clsOf(i)] : !state.unnamedOn) continue;
      if (fDepth) { const dq = depthA[i]; if (dq === 65535 || dq / 4 < fD0 || dq / 4 > fD1) continue; }
      yearBins[y < YEAR_LO ? 0 : Math.min(nb - 1, Math.floor((y - YEAR_LO) / 5))]++;
    }
    if (yearRule) yearRule.bars(yearBins, 5);
  }
  function drawLegendFrame() {
    const frame = legendEl.querySelector(".legend-frame");
    const w = legendEl.offsetWidth, h = legendEl.offsetHeight;
    if (!w || !h) return;
    frame.setAttribute("viewBox", `0 0 ${w} ${h}`);
    frame.setAttribute("preserveAspectRatio", "none");
    frame.replaceChildren();
    const R = Math.min(15, h / 3);
    const notched = (o, r) => {
      const k = Math.sqrt(Math.max(0, r * r - o * o));
      return `M${k} ${o}H${w - k}A${r} ${r} 0 0 0 ${w - o} ${k}V${h - k}A${r} ${r} 0 0 0 ${w - k} ${h - o}H${k}A${r} ${r} 0 0 0 ${o} ${h - k}V${k}A${r} ${r} 0 0 0 ${k} ${o}Z`;
    };
    svg("path", { class: "lf-shadow", d: notched(1, R), transform: "translate(4.5 4.5)" }, frame);
    svg("path", { class: "lf-outer", d: notched(1, R) }, frame);
    svg("path", { class: "lf-inner", d: notched(4.6, R + 3.6) }, frame);
  }

  /* ---------- the legend: beneath the water ----------
     Four engravings of the sea, one at a time, each with a sample of its own marks drawn the way the
     GPU draws them on the chart. A second press on the chosen one leaves the sea plain. */
  const FLOOR = [
    { n: 1, k: "depth", label: "Depth" },
    { n: 2, k: "soundings", label: "Surveyed" },
    { n: 3, k: "density", label: "Wrecks per area" },
    { n: 4, k: "model", label: "Undiscovered" },
  ];
  const INK = {
    depth: "rgb(78,112,122)", iso: "rgb(58,88,98)", sound: "rgb(34,52,58)", soundPale: "rgb(110,132,136)",
    dens: "rgb(128,72,52)", model: "rgb(72,74,116)",
  };
  const DEPTH_BANDS = window.WARender.DEPTH_LEVELS, DEPTH_ALPHAS = window.WARender.DEPTH_ALPHA;
  function seeded(seed) { let s = seed >>> 0 || 1; return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296); }
  /* a small engraved sample in a rectangle: the same marks as the chart, at the same size */
  function engrave(ctx, kind, x, y, w, h, v) {
    ctx.save();
    ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    if (kind === "depth") {
      ctx.fillStyle = INK.depth;
      ctx.globalAlpha = v; ctx.fillRect(x, y, w, h);
    } else if (kind === "sound") {
      const rnd = seeded(7 + Math.round(v.p * 100));
      const n = Math.round(w * h * v.p * 0.16);
      ctx.fillStyle = v.pale ? INK.soundPale : INK.sound;
      for (let k = 0; k < n; k++) { ctx.beginPath(); ctx.arc(x + rnd() * w, y + rnd() * h, 0.42 + rnd() * 0.2, 0, 6.2832); ctx.fill(); }
    } else if (kind === "dens") {
      const c = v, lw = 0.24 + 0.27 * c;
      ctx.strokeStyle = INK.dens; ctx.globalAlpha = 0.8; ctx.lineWidth = lw;
      ctx.beginPath();
      for (let u = -h; u < w + h; u += 4) { ctx.moveTo(x + u, y + h); ctx.lineTo(x + u + h, y); }
      if (c >= 3) for (let u = -h; u < w + h; u += 4) { ctx.moveTo(x + u, y); ctx.lineTo(x + u + h, y + h); }
      ctx.stroke();
    } else if (kind === "model") {
      const cover = clamp((v.t + 1.2) / 2.2, 0, 1), r = 3 * 0.94 * Math.sqrt(cover);
      ctx.fillStyle = INK.model; ctx.globalAlpha = 0.86;
      for (let yy = y + 3; yy < y + h; yy += 6) for (let xx = x + 3; xx < x + w; xx += 6) { ctx.beginPath(); ctx.arc(xx, yy, r, 0, 6.2832); ctx.fill(); }
    }
    ctx.restore();
  }
  function swatch(kind) {
    const cv = document.createElement("canvas");
    cv.className = "fl-swatch";
    cv.setAttribute("aria-hidden", "true");
    const W = 26, H = 16, d = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
    cv.width = W * d; cv.height = H * d;
    const ctx = cv.getContext("2d");
    ctx.scale(d, d);
    if (kind === "depth") {
      [0.065, 0.165, 0.265, 0.355].forEach((a, j) => engrave(ctx, "depth", 0, j * 4, W, H - j * 4, a));
      ctx.strokeStyle = INK.iso; ctx.lineWidth = 0.8; ctx.beginPath(); ctx.moveTo(0, 4.5); ctx.lineTo(W, 4.5); ctx.stroke();
    } else if (kind === "soundings") {
      engrave(ctx, "sound", 0, 0, W * 0.6, H, { p: 1 });
      engrave(ctx, "sound", W * 0.6, 0, W * 0.4, H, { p: 0.5, pale: true });
    } else if (kind === "density") {
      engrave(ctx, "dens", 0, 0, W * 0.5, H, 1);
      engrave(ctx, "dens", W * 0.5, 0, W * 0.5, H, 4);
    } else { engrave(ctx, "model", 0, 0, W * 0.5, H, { t: -0.8 }); engrave(ctx, "model", W * 0.5, 0, W * 0.5, H, { t: 0.6 }); }
    ctx.strokeStyle = "#1f1b18"; ctx.lineWidth = 0.7; ctx.strokeRect(0.35, 0.35, W - 0.7, H - 0.7);
    return cv;
  }
  const coarse = window.matchMedia ? window.matchMedia("(pointer: coarse)").matches : false;
  let floorKeyCv = null;
  function buildFloor() {
    const box = $("floorChoice");
    box.replaceChildren();
    for (const f of FLOOR) {
      const b = button("lg fl", null, box, () => setLayer(state.layer === f.n ? 0 : f.n));
      b.dataset.n = f.n;
      b.setAttribute("aria-pressed", "false");
      b.append(swatch(f.k));
      html("span", "lbl", f.label, b);
    }
    floorKeyCv = $("floorKey");
    const depthText = (u, k) => (k === 1 && u >= 1000 ? "deeper than 5,000 m" : fmt(u <= 0 ? 0 : niceDepth(depthAt(u))) + " m");
    depthRule = rangeRule($("depthRule"), {
      n: 1000, values: [0, 1000], page: 50,
      labels: ["Shallowest depth shown", "Deepest depth shown"], text: depthText,
      ticks: [0, 10, 50, 200, 1000, 5000].map((m) => [sliderAt(m), true]),
      onInput: (a, b) => {
        state.depthLo = a <= 0 ? 0 : niceDepth(depthAt(a));
        state.depthHi = b >= 1000 ? DEPTH_TOP : niceDepth(depthAt(b));
        filtersChanged();
      },
    });
    const ticks = $("depthTicks");
    ticks.replaceChildren();
    for (const d of [0, 10, 50, 200, 1000, 5000]) {
      const sp = html("span", null, d === 5000 ? "5,000 m" : fmt(d), ticks);
      if (d === 5000) { sp.style.right = "-6px"; sp.style.transform = "none"; }   // the last mark ends at the track
      else sp.style.left = (sliderAt(d) / 10).toFixed(2) + "%";
    }
    syncFloor();
  }
  function niceDepth(d) {
    if (d < 10) return Math.round(d * 2) / 2;
    if (d < 100) return Math.round(d);
    if (d < 1000) return Math.round(d / 5) * 5;
    return Math.round(d / 50) * 50;
  }
  function setLayer(n) {
    const was = state.layer;
    state.layer = renderer.setLayer(n);
    if (state.layer === was) { syncFloor(); return; }
    if (!state.layer) {
      state.note = null;
      if (panel.open && panel.mode === "sea") closePanel({ noFocus: true });
    }
    filtersChanged();
    syncFloor();
    if (state.note) readSeaAt(state.note.lon, state.note.lat);
    if (state.sheet && panel.open && panel.mode === "legend" && state.layer) {
      /* on a phone the legend covers the sea: fold it so the engraving can be seen and touched */
      setTimeout(() => { if (panel.mode === "legend") closePanel({ noFocus: true }); }, 420);
    }
  }
  let floorKmShown = -1, floorScaleTimer = 0;
  function densityKm() {
    const S = S_(), lat = latOfY(state.view.cy);
    const km = (renderer.densityRadius() * 40075.017 * Math.cos((lat * Math.PI) / 180)) / S;
    return km >= 100 ? Math.round(km / 50) * 50 : km >= 10 ? Math.round(km / 5) * 5 : Math.max(1, Math.round(km));
  }
  function syncFloor() {
    const L = state.layer;
    for (const b of $("floorChoice").children) {
      const on = +b.dataset.n === L;
      b.setAttribute("aria-pressed", on ? "true" : "false");
      const f = FLOOR[+b.dataset.n - 1];
      b.title = on ? "Hide it and leave the sea plain" : { depth: "Show how deep the sea is", soundings: "Show coverage of direct seabed measurements", density: "Show how many known wrecks lie in each area", model: "Show an estimate of wrecks never found" }[f.k];
    }
    $("floor").classList.toggle("on", L > 0);
    $("floorOut").textContent = (coarse ? "Tap" : "Click") + (L ? " the sea to read a spot" : " one to show it");
    $("depthRange").hidden = L !== 1;
    const cap = $("floorCap");
    floorKmShown = -1;
    if (L === 1) cap.textContent = "Darker blue is deeper water. The thicker line is 200 m, where the shallow coastal shelf ends. The scale below shows only the wrecks lying between two depths.";
    else if (L === 2) cap.textContent = "Dark dots mark direct measurements. Pale dots mean the source is unclear. Blank areas use estimated depths. This shows survey work, not depth or danger.";
    else if (L === 3) { floorKmShown = densityKm(); cap.textContent = densCaption(floorKmShown); }
    else if (L === 4) cap.textContent = "Wrecks that probably lie here but have never been found, per 1,000 km². Bigger dots mean more. A statistical estimate for whole regions: it cannot point to any single wreck.";
    else cap.textContent = "";
    if (L === 1) syncDepthOut();
    drawFloorKey();
    if (!state.compact) drawLegendFrame();
    measure();
    // on a short window, bring the newly shown depth rule into the legend's view
    if (L === 1 && !state.compact && legendBody.classList.contains("scrolls")) legendBody.scrollTop = legendBody.scrollHeight;
    legendEnd();
    schedule();
  }
  const densCaption = (km) => "Known wrecks per 1,000 km² (a square about 32 km wide), counted over about " + fmt(km) + " km at this zoom. Denser lines mean more wrecks. It shows where losses were recorded, not how dangerous the sea is.";
  /* the smoothing of the wrecks-per-area engraving follows the scale: keep its caption true */
  function syncFloorScale() {
    if (state.layer !== 3) return;
    const km = densityKm();
    if (km !== floorKmShown) { floorKmShown = km; $("floorCap").textContent = densCaption(km); }
  }
  /* the depths that the records give, as the bar chart of the depth rule, and the wrecks within range */
  const depthBins = new Float64Array(50);
  function syncDepthOut() {
    const lo = state.depthLo, hi = state.depthHi;
    const all = lo <= 0 && hi >= DEPTH_TOP;
    let n = 0;
    depthBins.fill(0);
    for (let i = 0; i < N; i++) {
      const dq = depthA[i];
      if (dq === 65535) continue;
      if (filterObj.selection && !filterObj.selection[i]) continue;
      if (isNamed(i) ? !state.classOn[clsOf(i)] : !state.unnamedOn) continue;
      if (!fAllYears) { const y = yearA[i]; if (!y || y < fY0 || y > fY1) continue; }
      const m = dq / 4;
      depthBins[Math.min(49, Math.floor(sliderAt(m) / 20))]++;
      if (m >= lo && (hi >= DEPTH_TOP || m <= hi)) n++;
    }
    if (depthRule) depthRule.bars(depthBins, 20);
    $("depthOut").textContent = all ? fmt(DEPTH_N) + " wrecks have a known depth" :
      (lo <= 0 ? "0 – " + fmt(hi) + " m" : hi >= DEPTH_TOP ? "Deeper than " + fmt(lo) + " m" : fmt(lo) + " – " + fmt(hi) + " m") + " · " + fmt(n) + (n === 1 ? " wreck" : " wrecks");
  }
  function drawFloorKey() {
    const cv = floorKeyCv, L = state.layer;
    if (!cv) return;
    cv.hidden = !L;
    if (!L) return;
    const W = Math.max(200, Math.round(cv.parentNode.clientWidth || 260)), H = 30;
    const d = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
    if (cv.width !== W * d || cv.height !== H * d) { cv.width = W * d; cv.height = H * d; cv.style.width = W + "px"; cv.style.height = H + "px"; }
    const ctx = cv.getContext("2d");
    ctx.setTransform(d, 0, 0, d, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.font = "italic " + Math.round(parseFloat(getComputedStyle(document.body).fontSize) * 0.74) + "px 'IM Fell English', Georgia, serif";
    ctx.fillStyle = "#3b352f";
    ctx.textBaseline = "alphabetic";
    const bh = 12, by = 2, ty = H - 3;
    const label = (t, x, align) => { ctx.textAlign = align || "center"; ctx.fillText(t, x, ty); };
    if (L === 1) {
      /* fourteen bands of equal width, as the chart steps them */
      const nb = DEPTH_ALPHAS.length, bw = (W - 2) / nb;
      for (let j = 0; j < nb; j++) engrave(ctx, "depth", 1 + j * bw, by, bw + 0.5, bh, DEPTH_ALPHAS[j]);
      ctx.strokeStyle = INK.iso;
      for (let j = 1; j < nb; j++) {
        ctx.lineWidth = j === 4 ? 1 : 0.6; ctx.globalAlpha = j === 4 ? 0.95 : 0.7;
        ctx.beginPath(); ctx.moveTo(1 + j * bw, by); ctx.lineTo(1 + j * bw, by + bh); ctx.stroke();
      }
      ctx.globalAlpha = 1;
      ctx.strokeStyle = "#1f1b18"; ctx.lineWidth = 0.7; ctx.strokeRect(1, by, W - 2, bh);
      const at = (lv) => 1 + DEPTH_BANDS.indexOf(lv) * bw;
      label("0", at(0) + 2, "left"); label("200", at(200)); label("1,000", at(1000)); label("4,000", at(4000)); label("8,000 m", at(8000));
    } else {
      const items = L === 2 ? [["sound", { p: 1 }, "measured"], ["sound", { p: 0.5, pale: true }, "source unknown"], [null, null, "estimated"]]
        : L === 3 ? [["dens", 0, "0.1"], ["dens", 1, "1"], ["dens", 2, "10"], ["dens", 3, "100"], ["dens", 4, "1,000"]]
        : [["model", { t: -1 }, "0.1"], ["model", { t: Math.log10(0.2) }, "0.2"], ["model", { t: Math.log10(0.5) }, "0.5"], ["model", { t: 0 }, "1"], ["model", { t: Math.log10(5) }, "5 or more"]];
      const n = items.length, gap = 6, bw = (W - 2 - gap * (n - 1)) / n;
      items.forEach(([k, v, t], j) => {
        const x = 1 + j * (bw + gap);
        if (k) engrave(ctx, k, x, by, bw, bh, v);
        ctx.strokeStyle = "#1f1b18"; ctx.lineWidth = 0.6; ctx.strokeRect(x, by, bw, bh);
        if (L === 2 || L === 4) label(t, x + bw / 2);
        else label(t, x, j ? "center" : "left");
      });
    }
  }

  /* ---------- title, credit line ---------- */
  function buildTitle() {
    const st = META.stats || {};
    const sub = $("subtitle");
    sub.replaceChildren();
    html("span", "sub-n", fmt(st.sites || N) + " shipwrecks, each drawn where it lies.", sub);
    html("span", "sub-how", (coarse ? "Tap" : "Click") + " a dot to read its story. Zoom in to see the ships.", sub);
    $("hint").textContent = (coarse ? "Tap" : "Click") + " a dot to read its story · pinch to zoom";
  }
  function buildAttrib() {
    attribEl.replaceChildren();
    const n = Object.keys(META.sources || {}).length;
    button("linklike", "Sources and licences", attribEl, () => openPanel("about", { section: "sources" }));
    attribEl.append(" · ");
    button("linklike", "Cite", attribEl, () => openPanel("about", { section: "cite" }));
    html("span", "at-long", " · UKHO, NOAA and " + Math.max(0, n - 2) + " other sources · GEBCO 2026", attribEl);
    attribEl.append(" · Not for navigation");
  }

  /* ---------- finder: a vessel, a port, a sea, or words in the texts ----------
     The charted names answer at once; the archive index (every record, ports and waters) is fetched
     when the finder is first touched and then joins the answers. */
  let finderKeys = null, finderItems = [], finderIndex = -1, finderQ = "";
  const foldS = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  function localNames(q, lim) {
    if (!finderKeys) {
      finderKeys = new Array(N);
      for (let i = 0; i < N; i++) finderKeys[i] = isNamed(i) ? foldS(names[i]) : null;
    }
    const starts = [], contains = [];
    // the arrays run from the least to the most documented wreck: search from the end
    for (let i = N - 1; i >= 0; i--) {
      const k = finderKeys[i];
      if (!k) continue;
      const at = k.indexOf(q);
      if (at < 0) continue;
      (at === 0 || /[\s\-'(.]/.test(k.charAt(at - 1)) ? starts : contains).push(i);
      if (starts.length > 40) break;
    }
    return starts.concat(contains).slice(0, lim);
  }
  function finderOption(cls, onPick) {
    const li = html("li", cls, null, finderList);
    const j = finderItems.length;
    li.id = "fi-" + j;
    li.setAttribute("role", "option");
    li.setAttribute("aria-selected", "false");
    li.addEventListener("mousedown", (e) => { e.preventDefault(); onPick(); });
    finderItems.push({ li, pick: onPick });
    return li;
  }
  function runFinder() {
    const raw = finder.value.trim(), q = foldS(raw);
    finderQ = q;
    finderList.replaceChildren();
    finderItems = [];
    finderIndex = -1;
    finder.removeAttribute("aria-activedescendant");
    if (q.length < 2) { closeFinder(); return; }
    const full = archive.ready();
    const res = full ? archive.search(q, 7) : { names: localNames(q, 7), nNames: 0, ports: [], waters: [] };
    const vessels = () => {
      for (const i of res.names) {
        const li = finderOption(null, () => pickRecord(i));
        html("span", "fn", archive.label(i), li);
        const y = i < N ? yearA[i] : full ? archive.rows()[i][7] : 0;
        html("span", "fy", y ? (y < 0 ? -y + " BC" : String(y)) : "", li);
        if (i >= N) html("span", "fk", "not on map", li);
      }
      if (res.nNames > res.names.length) {
        const li = finderOption("f-names", () => pickList({ kind: "name", q, title: "“" + raw + "”", sub: "Ships with a name like this" }, raw));
        html("span", "fn", "Show all " + fmt(res.nNames) + " ships with a name like this", li);
      }
    };
    const places = () => {
      for (const p of res.ports) {
        const li = finderOption("f-port", () => pickList(archive.portSpec(p), p.name));
        html("span", "fn", p.name, li);
        const where = archive.portPlace(p);
        html("span", "fk", "port" + (where && (p.twin || where.length < 18) ? ", " + where : p.twin ? ", place not identified" : "") + " · " + fmt(p.from + p.to) + " ships", li);
      }
      for (const w of res.waters) {
        const li = finderOption("f-water", () => pickList({ kind: "water", name: w.name, title: w.name, sub: "Wrecks the records place in this sea" }, w.name));
        html("span", "fn", w.name, li);
        html("span", "fk", "sea · " + fmt(w.n) + " wrecks", li);
      }
    };
    // a port or a sea of exactly that name leads; otherwise the vessels do
    const exact = res.ports.some((p) => p.fold === q) || res.waters.some((w) => w.fold === q);
    if (exact) { places(); vessels(); } else { vessels(); places(); }
    if (q.length >= 3 && !/^gw_[a-f0-9]{20}$/.test(q)) {
      const li = finderOption("f-text", () => pickList({ kind: "text", q: raw, title: "“" + raw + "”", sub: "Stories with these words" }, raw));
      html("span", "fn", "Find “" + raw + "” in the stories", li);
    }
    if (!res.names.length && !res.ports.length && !res.waters.length) {
      const li = html("li", "f-none", null, finderList);
      li.prepend(html("span", "fx", full ? "No ship, port or sea by that name." : "Nothing on the map by that name. Looking through all the records…", null));
    }
    if (!full) archive.ensureIndex().then(() => { if (finderQ === q && document.activeElement === finder) runFinder(); }, () => {});
    finderList.hidden = false;
    finderList.scrollTop = 0;
    finder.setAttribute("aria-expanded", "true");
  }
  function closeFinder() {
    finderQ = "";
    finderList.hidden = true;
    finder.setAttribute("aria-expanded", "false");
    finder.removeAttribute("aria-activedescendant");
  }
  function showAgain(i) {
    const k = isNamed(i) ? clsOf(i) : "unknown";
    state.classOn[k] = true;
    if (k === "unknown") state.unnamedOn = true;
    if (!yearA[i] || yearA[i] < fY0 || yearA[i] > fY1) {
      state.y0 = YEAR_LO; state.y1 = YEAR_HI;
      if (yearRule) yearRule.set(0, YEAR_HI - YEAR_LO);
    }
    if (fDepth) {
      state.depthLo = 0; state.depthHi = DEPTH_TOP;
      if (depthRule) depthRule.set(0, 1000);
    }
    syncFilterCache();
    syncLegend();
    schedule();
  }
  function pickRecord(i) {
    closeFinder();
    finder.value = archive.label(i);
    finder.blur();
    if (i < N) {
      if (filterObj.selection && !filterObj.selection[i]) closePanel({ noFocus: true });
      select(i, { fly: true });
    } else openPanel("document", { i });
  }
  function pickList(spec, text) {
    closeFinder();
    finder.value = text;
    finder.blur();
    openList(spec);
  }
  let finderBlur;
  finder.addEventListener("input", runFinder);
  finder.addEventListener("focus", () => {
    clearTimeout(finderBlur);
    archive.ensureIndex().catch(() => {});
    if (finder.value.trim().length >= 2) runFinder();
  });
  finder.addEventListener("blur", () => {
    clearTimeout(finderBlur);
    finderBlur = setTimeout(() => {
      if (document.activeElement !== finder) closeFinder();
    }, 120);
  });
  finder.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!finderItems.length) return;
      e.preventDefault();
      finderIndex = (finderIndex + (e.key === "ArrowDown" ? 1 : -1) + finderItems.length) % finderItems.length;
      finderItems.forEach((it, j) => it.li.setAttribute("aria-selected", j === finderIndex ? "true" : "false"));
      finder.setAttribute("aria-activedescendant", "fi-" + finderIndex);
      finderItems[finderIndex].li.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      const it = finderItems[finderIndex >= 0 ? finderIndex : 0];
      if (it) { e.preventDefault(); it.pick(); }
    } else if (e.key === "Escape") {
      e.preventDefault();
      if (!finderList.hidden) closeFinder();
      else { finder.value = ""; finder.blur(); }
    }
  });

  /* ---------- resize ---------- */
  function nearHome() {
    const h = state.home, v = state.view;
    if (!h) return true;
    return Math.abs(v.z - h.z) < 0.02 && Math.hypot(wrapDx(v.cx - h.cx), v.cy - h.cy) * S_() < 3;
  }
  let resizeTimer = 0;
  function onResize() {
    const was = state.compact + "|" + state.sheet, wasHome = nearHome();
    measure();
    if (was !== state.compact + "|" + state.sheet) {
      if (panel.mode === "legend") closePanel({ noFocus: true });
      returnLegend();
      setExpanded(false, true);
      measure();
    }
    drawLegendFrame();
    state.home = computeHome();
    computeLimits();
    if (wasHome) Object.assign(state.view, state.home);
    else clampView(state.view);
    lastScaleCy = NaN; lastScaleSeg = NaN; lastScaleBoxW = -1; lastScaleRf = -1; lastScaleKc = -1;
    schedule();
  }
  window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(onResize, 60); });

  /* ---------- start ---------- */
  const readPxBuf = new Uint8Array(4);
  let archive;
  function start() {
    archive = window.WAArchive({
      html, button, fmt, foldS, nameOf, isNamed, N, panelBody, state, filterObj, syncLegend, schedule, clearHover, setLit,
      DATA, idOf, select, openPanel, openList, shouting, flagName, licenceName, cargoNote, voyageSentence, frame: frameSet,
      tellText, termsOf, sourceName, recordCitation,
      lostLine: (t) => lostLine(t), whenLost, periodPhrase, history: (box, year, built) => historyFigure(box, year, built), coarse,
    });
    syncFilterCache();
    initMetaCaches();
    buildTitle();
    buildAttrib();
    buildLegend();
    measure();
    if (!state.compact && state.H < 640) setLegendOpen(false);
    drawLegendFrame();
    state.zMin = 0.3;
    state.home = computeHome();
    computeLimits();
    Object.assign(state.view, state.home);
    updateScale(true);
    measure();
    const id = new URLSearchParams(location.hash.slice(1)).get("w");
    const wi = id ? indexOfId(id) : -1;
    if (wi >= 0) select(wi, { fly: true, instant: true });
    else if (location.hash === "#cite") openPanel("about", { section: "cite" });
    else if (/^gw_[a-f0-9]{20}$/.test(id)) {
      archive.ensureIndex().then(() => {
        if (panel.open || location.hash !== "#w=" + id) return;
        const i = archive.rows().findIndex((row) => row[12] === id);
        if (i >= N) openPanel("document", { i });
      }).catch(() => fail("This record could not be loaded. Reload the page to try again."));
    }
    schedule();
    document.documentElement.classList.add("ready");
    window.WAAtlas = {
      state, deselect, flyTo, openPanel, closePanel, zoomAt, schedule, renderer, N,
      select: (id) => { const i = typeof id === "number" ? id : indexOfId(id); if (i >= 0) select(i, { fly: true }); },
      home: () => flyTo(state.home),
      indexOf: indexOfId, markOf, worldToScreen, screenToWorld, hitTest, openList, readSeaAt, setLayer, archive: () => archive,
      passes, nameOf, filter: () => filterObj,
      screenOf: (lon, lat) => llScreen(lon, lat),
      lonLatOf: (px, py) => { const q = screenToWorld(px, py); return [q[0] * 360 - 180, latOfY(q[1])]; },
      coastStats: () => renderer.coast.stats(),
      // benchmark hook: draw one whole frame now and wait for the GPU, returning milliseconds
      frameOnce: () => {
        const t0 = performance.now();
        const v = state.view;
        syncFilterCache();
        viewObj.cx = v.cx; viewObj.cy = v.cy; viewObj.z = v.z;
        viewObj.W = state.W; viewObj.H = state.H; viewObj.dpr = state.dpr; viewObj.band = band.v;
        renderer.draw(viewObj, filterObj);
        drawOverlay(16);
        updateScale();
        drawFrame();
        const gl = renderer.gl;
        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, readPxBuf);   // waits for the GPU
        return performance.now() - t0;
      },
    };
  }
  const fontsToLoad = [FONT.label, FONT.labelYear, FONT.town, FONT.num, FONT.grat, "40px 'IM Fell French Canon'", "italic 14px 'IM Fell English'", "14px 'IM Fell English SC'"];
  const fontsReady = document.fonts && document.fonts.load ? Promise.all(fontsToLoad.map((f) => document.fonts.load(f).catch(() => null))) : Promise.resolve();
  Promise.race([fontsReady, new Promise((r) => setTimeout(r, 2500))]).then(start);
})();
