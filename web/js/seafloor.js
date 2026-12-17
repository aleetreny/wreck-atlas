/* WreckAtlas · the sea floor beneath the chart.
   A pyramid of RGBA tiles built from GEBCO 2026 (web/tools/build_sea_floor.py): depth, the share
   of the floor measured directly, the share taken from grids of unspecified source, and the share
   of water. Tiles are read only while a sea-floor layer is shown or the sea is sounded, decoded in
   a worker, and handed to the GPU a few at a time, so panning never waits for them.
   The regional model comes as one smooth Mercator texture and, for the soundings note, as the
   table of its cells. Pages opened from disk cannot fetch: every file arrives as a script. */
(function () {
  "use strict";

  const INDEX = window.WA_SEA_INDEX || null;

  /* a worker that turns 8-bit PNG files (grey, RGB, grey + alpha or RGBA) into raw bytes */
  function workerMain() {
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
    function b64(s) {
      if (Uint8Array.fromBase64) return Uint8Array.fromBase64(s);
      const bin = atob(s), u = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
      return u;
    }
    async function decode(bytes) {
      const v = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      if (v.getUint32(0) !== 0x89504e47) throw new Error("not a PNG");
      const w = v.getUint32(16), h = v.getUint32(20), depth = bytes[24], type = bytes[25];
      const ch = { 0: 1, 2: 3, 4: 2, 6: 4 }[type];
      if (depth !== 8 || !ch || bytes[28] !== 0) throw new Error("unsupported PNG");
      const parts = [];
      let total = 0;
      for (let p = 8; p + 12 <= bytes.length;) {
        const n = v.getUint32(p);
        if (v.getUint32(p + 4) === 0x49444154) { parts.push(bytes.subarray(p + 8, p + 8 + n)); total += n; }
        p += n + 12;
      }
      const idat = new Uint8Array(total);
      let o = 0;
      for (const q of parts) { idat.set(q, o); o += q.length; }
      const raw = await inflate(idat);
      const stride = w * ch;
      if (raw.length !== (stride + 1) * h) throw new Error("bad PNG length");
      const out = new Uint8Array(w * h * 4);
      const line = new Uint8Array(stride), prev = new Uint8Array(stride);
      let p = 0;
      for (let y = 0; y < h; y++) {
        const f = raw[p++];
        for (let i = 0; i < stride; i++) {
          const a = i >= ch ? line[i - ch] : 0, b = prev[i], c = i >= ch ? prev[i - ch] : 0;
          let x = raw[p++];
          if (f === 1) x += a;
          else if (f === 2) x += b;
          else if (f === 3) x += (a + b) >> 1;
          else if (f === 4) {
            const pa = Math.abs(b - c), pb = Math.abs(a - c), pc = Math.abs(a + b - 2 * c);
            x += pa <= pb && pa <= pc ? a : pb <= pc ? b : c;
          }
          line[i] = x & 255;
        }
        const row = y * w * 4;
        for (let x = 0; x < w; x++) {
          const s = x * ch, d = row + x * 4;
          if (ch === 4) { out[d] = line[s]; out[d + 1] = line[s + 1]; out[d + 2] = line[s + 2]; out[d + 3] = line[s + 3]; }
          else if (ch === 3) { out[d] = line[s]; out[d + 1] = line[s + 1]; out[d + 2] = line[s + 2]; out[d + 3] = 255; }
          else if (ch === 2) { out[d] = out[d + 1] = out[d + 2] = line[s]; out[d + 3] = line[s + 1]; }
          else { out[d] = out[d + 1] = out[d + 2] = line[s]; out[d + 3] = 255; }
        }
        prev.set(line);
      }
      return { w, h, out };
    }
    self.onmessage = async (e) => {
      const { id, png } = e.data;
      try {
        const r = await decode(b64(png));
        self.postMessage({ id, w: r.w, h: r.h, buf: r.out.buffer }, [r.out.buffer]);
      } catch (err) {
        self.postMessage({ id, error: String(err && err.message || err) });
      }
    };
  }

  function create(gl, opts) {
    opts = opts || {};
    const onChange = opts.onChange || (() => {});
    const base = opts.base || "data/sea/";
    if (!INDEX) {
      return {
        ok: false, prepare() { return 0; }, cell() { return null; }, model: () => null, modelMeta: () => null, warm() {},
        wantModel() {}, cells: () => Promise.reject(new Error("no sea-floor data")),
        sampleAt: () => Promise.resolve(null), modelAt: () => null, stats: () => ({}),
      };
    }
    const ZMAX = INDEX.zmax;
    const present = INDEX.present.map((s) => {
      const bin = atob(s), u = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u[i] = bin.charCodeAt(i);
      return u;
    });
    const has = (z, x, y) => {
      const n = 1 << z, i = y * n + x;
      return y >= 0 && y < n && ((present[z][i >> 3] >> (i & 7)) & 1) === 1;
    };
    const packSet = new Set(INDEX.packs);
    const packKey = (z, x, y) => {
      const s = Math.min(INDEX.packShift, z);
      return z + "_" + (x >> s) + "_" + (y >> s);
    };

    const url = URL.createObjectURL(new Blob(["(" + workerMain.toString() + ")()"], { type: "text/javascript" }));
    const worker = new Worker(url);
    const jobs = new Map();
    let jobId = 0;
    worker.onmessage = (e) => {
      const d = e.data, job = jobs.get(d.id);
      if (!job) return;
      jobs.delete(d.id);
      if (d.error) job.reject(new Error(d.error));
      else job.resolve({ w: d.w, h: d.h, data: new Uint8Array(d.buf) });
    };
    function decode(png) {
      return new Promise((resolve, reject) => {
        const id = ++jobId;
        jobs.set(id, { resolve, reject });
        worker.postMessage({ id, png });
      });
    }

    /* ---- packs ---- */
    const packs = new Map();          // key -> body | "loading"
    const packWait = new Map();
    let loadingPacks = 0;
    window.WA_SEA_PACK = (key, body) => {
      if (packs.get(key) === "loading") loadingPacks--;
      packs.set(key, body || {});
      const ws = packWait.get(key);
      packWait.delete(key);
      if (ws) ws.forEach((fn) => fn());
    };
    function withPack(key, fn) {
      const p = packs.get(key);
      if (p && p !== "loading") { fn(p); return; }
      (packWait.get(key) || packWait.set(key, []).get(key)).push(() => fn(packs.get(key)));
      if (p === "loading") return;
      if (!packSet.has(key)) { window.WA_SEA_PACK(key, {}); return; }
      packs.set(key, "loading");
      loadingPacks++;
      const s = document.createElement("script");
      s.src = base + "p" + key + ".js";
      s.async = true;
      s.onload = () => s.remove();
      s.onerror = () => { s.remove(); window.WA_SEA_PACK(key, {}); };
      document.head.appendChild(s);
    }

    /* ---- tiles ---- */
    const tiles = new Map();          // "z/x/y" -> {z, x, y, state, tex, data, used, waiters}
    const uploads = [];
    let frame = 0, texCount = 0;
    const TEX_CAP = 220;
    function key(z, x, y) { return z + "/" + x + "/" + y; }
    function request(z, x, y) {
      const k = key(z, x, y);
      let t = tiles.get(k);
      if (t) { t.used = frame; return t; }
      t = { z, x, y, k, state: "none", tex: null, data: null, used: frame, waiters: null };
      tiles.set(k, t);
      if (!has(z, x, y)) return t;           // no water here
      t.state = "loading";
      withPack(packKey(z, x, y), (body) => {
        const png = body[x + "," + y];
        if (!png) { t.state = "none"; done(t); return; }
        decode(png).then((r) => {
          t.data = r.data;
          t.state = "decoded";
          uploads.push(t);
          onChange();
          done(t);
        }, () => { t.state = "none"; done(t); });
      });
      return t;
    }
    function done(t) {
      const ws = t.waiters;
      t.waiters = null;
      if (ws) ws.forEach((fn) => fn(t));
    }
    function whenReady(t) {
      if (t.state !== "loading") return Promise.resolve(t);
      return new Promise((resolve) => (t.waiters || (t.waiters = [])).push(resolve));
    }
    function makeTex(w, h, data, format) {
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.pixelStorei(gl.UNPACK_ALIGNMENT, 1);
      gl.texImage2D(gl.TEXTURE_2D, 0, format || gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, data);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }
    /* upload a few decoded tiles; returns how many still wait */
    function prepare(budget) {
      frame++;
      let n = 0;
      const t0 = performance.now();
      while (uploads.length && n < (budget || 4) && performance.now() - t0 < 2.5) {
        const t = uploads.shift();
        if (t.state !== "decoded") continue;
        t.tex = makeTex(256, 256, t.data);
        t.state = "ready";
        texCount++;
        n++;
      }
      if (texCount > TEX_CAP) evict();
      return uploads.length;
    }
    function evict() {
      const ready = [...tiles.values()].filter((t) => t.state === "ready" && t.z > 2 && frame - t.used > 2);
      ready.sort((a, b) => a.used - b.used);
      for (let i = 0; i < ready.length && texCount > TEX_CAP * 0.8; i++) {
        const t = ready[i];
        gl.deleteTexture(t.tex);
        texCount--;
        tiles.delete(t.k);
      }
    }
    /* the sea tile to draw for the map cell (L, cx, cy): {tex, ox, oy, s} in the tile's uv, or null */
    const _out = { tex: null, ox: 0, oy: 0, s: 1, z: 0 };
    function cell(L, cx, cy) {
      const Ls = Math.min(L, ZMAX);
      let d = L - Ls;
      let tx = cx >> d, ty = cy >> d;
      const want = request(Ls, tx, ty);
      let t = want;
      let z = Ls;
      while (t.state !== "ready" && z > 0) {
        z--; d++;
        tx = cx >> d; ty = cy >> d;
        t = tiles.get(key(z, tx, ty));
        if (!t) { t = request(z, tx, ty); }
        else t.used = frame;
      }
      if (t.state !== "ready") return null;
      const f = 1 << d;
      _out.tex = t.tex;
      _out.s = 1 / f;
      _out.ox = (cx - (tx << d)) / f;
      _out.oy = (cy - (ty << d)) / f;
      _out.z = z;
      return _out;
    }
    /* keep the low levels at hand so a first sea layer never draws empty */
    let warmed = false;
    function warm() {
      if (warmed) return;
      warmed = true;
      for (let z = 0; z <= 2; z++) {
        const n = 1 << z;
        for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) request(z, x, y);
      }
    }

    /* values at a point, for the soundings note: the finest tile available, read on the CPU */
    function tileXY(z, lon, lat) {
      const n = 1 << z;
      const s = Math.sin((Math.max(-85.0511, Math.min(85.0511, lat)) * Math.PI) / 180);
      const fx = (((lon + 180) / 360) % 1 + 1) % 1 * n;
      const fy = (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) * n;
      return [Math.floor(fx), Math.floor(fy), fx, fy];
    }
    function readTile(t, fx, fy) {
      const px = Math.min(255, Math.max(0, Math.floor((fx - t.x) * 256)));
      const py = Math.min(255, Math.max(0, Math.floor((fy - t.y) * 256)));
      const o = (py * 256 + px) * 4, a = t.data;
      const code = a[o];
      const depth = code > 0 ? Math.pow((code - 1) / 254, 2) * INDEX.depthMax : null;
      return { depth, direct: a[o + 1] / 255, unknown: a[o + 2] / 255, water: a[o + 3] / 255, z: t.z, kmPx: 0 };
    }
    async function sampleAt(lon, lat) {
      for (let z = ZMAX; z >= 0; z--) {
        const [x, y, fx, fy] = tileXY(z, lon, lat);
        if (!has(z, x, y)) continue;
        const t = await whenReady(request(z, x, y));
        if (!t.data) continue;
        const r = readTile(t, fx, fy);
        r.kmPx = (40075.016686 * Math.cos((lat * Math.PI) / 180)) / (256 << z);
        return r;
      }
      return null;
    }

    /* ---- the regional model ---- */
    let model = null, modelData = null, modelState = 0, modelMeta = null;
    window.WA_SEA_MODEL = (obj) => {
      modelMeta = obj;
      decode(obj.png).then((r) => {
        modelData = r;
        model = makeTex(r.w, r.h, r.data);
        gl.bindTexture(gl.TEXTURE_2D, model);
        gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.REPEAT);
        modelState = 2;
        onChange();
      }, () => { modelState = 3; });
    };
    function wantModel() {
      if (modelState) return;
      modelState = 1;
      const s = document.createElement("script");
      s.src = base + "model.js";
      s.onload = () => s.remove();
      s.onerror = () => { s.remove(); modelState = 3; };
      document.head.appendChild(s);
    }
    function modelAt(lon, lat) {
      if (!modelData) return null;
      const n = modelData.w;
      const [x, y] = tileXY(0, lon, lat).slice(2);
      const px = Math.min(n - 1, Math.floor(x * n)), py = Math.min(n - 1, Math.max(0, Math.floor(y * n)));
      const o = (py * n + px) * 4, a = modelData.data;
      if (!a[o]) return null;
      const lo = modelMeta.lo, hi = modelMeta.hi;
      return { perK: Math.pow(10, lo + ((a[o] - 1) / 254) * (hi - lo)), width: (a[o + 1] / 255) * modelMeta.widthHi };
    }

    /* ---- model cells, for the note ---- */
    let cellsP = null;
    function cells() {
      if (cellsP) return cellsP;
      cellsP = new Promise((resolve, reject) => {
        window.WA_SEA_CELLS = (obj) => {
          const k = Object.fromEntries(obj.keys.map((name, i) => [name, i]));
          const rows = obj.rows;
          // buckets of 2 degrees for the nearest-centre search
          const grid = new Map();
          rows.forEach((r, i) => {
            const g = Math.floor((r[0] + 90) / 2) * 1000 + Math.floor((((r[1] + 180) % 360) + 360) % 360 / 2);
            (grid.get(g) || grid.set(g, []).get(g)).push(i);
          });
          resolve({ k, rows, grid, basins: obj.basins, res: obj.res });
        };
        const s = document.createElement("script");
        s.src = base + "cells.js";
        s.onload = () => s.remove();
        s.onerror = () => { s.remove(); cellsP = null; reject(new Error("cells")); };
        document.head.appendChild(s);
      });
      return cellsP;
    }

    function stats() {
      return { tiles: tiles.size, textures: texCount, uploads: uploads.length, packsLoading: loadingPacks, jobs: jobs.size, model: modelState };
    }

    return { ok: true, ZMAX, prepare, cell, warm, model: () => model, modelMeta: () => modelMeta, wantModel, modelAt, cells, sampleAt, stats };
  }

  window.WASea = { create };
})();
