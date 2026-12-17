/* WreckAtlas · the voyage, as an inset of the chart.
   A small piece of the same engraved chart, cut to the ports of a voyage and the site of loss:
   paper land with its stippled shore, the aquamarine wash and water-lines of the coast, the
   graticule and a double neatline. Ports are lettered as the chart letters its towns; the wreck
   keeps its symbol, its red ring and its red name. A dashed line joins the port of departure to
   the site of loss, a dotted one the site to the destination: they link recorded places and do
   not reconstruct a course. Never draw a port from a place name alone. */
(function () {
  "use strict";

  const DPR = 2;
  const INK = "#1f1b18", RED = "#a52c27";
  const TOWN_FONT = "700 8.6px Copperplate, 'IM Fell English SC', Georgia, serif";
  const NAME_FONT = "13px 'IM Fell English', Georgia, serif";
  const YEAR_FONT = "italic 11.2px 'IM Fell English', Georgia, serif";
  const GRAT_FONT = "9px 'IM Fell English', Georgia, serif";

  function node(parent, tag, cls, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (text != null) el.textContent = text;
    parent.appendChild(el);
    return el;
  }

  // Unwrap around the site of loss so a leg may cross the date line.
  function extent(d, site, w, h) {
    const x = (site.lon + 180) / 360;
    const point = (pos) => pos && [x + site.wrapDx((pos[1] - site.lon) / 360), site.mercY(pos[0])];
    const points = [point(d.fromPos), [x, site.mercY(site.lat)], point(d.toPos)];
    const axes = [0, 1].map((axis) => points.filter(Boolean).map((p) => p[axis]));
    const [l, t] = axes.map((a) => Math.min(...a));
    const [r, b] = axes.map((a) => Math.max(...a));
    const padX = 92, padY = 58;
    const scale = Math.min((w - padX) / Math.max(1e-9, r - l), (h - padY) / Math.max(1e-9, b - t), 256 * Math.pow(2, 9));
    return { points, scale, left: (l + r - w / scale) / 2, top: (t + b - h / scale) / 2 };
  }

  /* the land mask at drawing resolution: 1 for land, 0 for water */
  async function landMask(view, coast, W, H) {
    const cv = document.createElement("canvas");
    cv.width = W; cv.height = H;
    const ctx = cv.getContext("2d", { willReadFrequently: true });
    const S = view.scale * DPR;
    const level = Math.max(0, Math.min(coast.LMAX, Math.ceil(Math.log2(S / 256))));
    const n = 2 ** level, span = S / n;
    const left = view.left * n, top = view.top * n;
    ctx.fillStyle = "#000";
    ctx.fillRect(0, 0, W, H);
    const tasks = [];
    for (let y = Math.max(0, Math.floor(top)); y < Math.min(n, top + H / span); y++) {
      for (let x = Math.floor(left); x < left + W / span; x++) {
        const x0 = Math.round((x - left) * span), y0 = Math.round((y - top) * span);
        const dx = Math.round((x + 1 - left) * span) - x0, dy = Math.round((y + 1 - top) * span) - y0;
        tasks.push(coast.insetMask(level, x, y).then((mask) => {
          if (mask === 1) { ctx.fillStyle = "#fff"; ctx.fillRect(x0, y0, dx, dy); }
          else if (mask) { ctx.imageSmoothingEnabled = true; ctx.drawImage(mask, x0, y0, dx, dy); }
        }));
      }
    }
    // beyond the poles of the projection there is only paper
    await Promise.all(tasks);
    const px = ctx.getImageData(0, 0, W, H).data;
    const land = new Uint8Array(W * H);
    for (let i = 0; i < land.length; i++) land[i] = px[i * 4] >= 128 ? 1 : 0;
    return land;
  }

  /* squared Euclidean distance transform (Felzenszwalb and Huttenlocher), in device pixels */
  function edt(isSeed, W, H) {
    const INF = 1e20;
    const g = new Float64Array(W * H);
    for (let i = 0; i < g.length; i++) g[i] = isSeed[i] ? 0 : INF;
    const n = Math.max(W, H);
    const f = new Float64Array(n), d = new Float64Array(n), v = new Int32Array(n), z = new Float64Array(n + 1);
    const pass = (len) => {
      let k = 0;
      v[0] = 0; z[0] = -INF; z[1] = INF;
      for (let q = 1; q < len; q++) {
        let s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]);
        while (s <= z[k]) { k--; s = ((f[q] + q * q) - (f[v[k]] + v[k] * v[k])) / (2 * q - 2 * v[k]); }
        k++; v[k] = q; z[k] = s; z[k + 1] = INF;
      }
      k = 0;
      for (let q = 0; q < len; q++) {
        while (z[k + 1] < q) k++;
        d[q] = (q - v[k]) * (q - v[k]) + f[v[k]];
      }
    };
    for (let x = 0; x < W; x++) {
      for (let y = 0; y < H; y++) f[y] = g[y * W + x];
      pass(H);
      for (let y = 0; y < H; y++) g[y * W + x] = d[y];
    }
    for (let y = 0; y < H; y++) {
      const o = y * W;
      for (let x = 0; x < W; x++) f[x] = g[o + x];
      pass(W);
      for (let x = 0; x < W; x++) g[o + x] = d[x];
    }
    return g;
  }

  function hash(x, y) {
    let h = (x * 374761393 + y * 668265263) | 0;
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }

  /* the engraved coast: the chart's own wash, water-lines, shoreline and stipple */
  function engrave(ctx, land, W, H, wide) {
    const dW = edt(land, W, H);                    // to the nearest land, for water pixels
    const water = new Uint8Array(land.length);
    for (let i = 0; i < land.length; i++) water[i] = land[i] ? 0 : 1;
    const dL = edt(water, W, H);                   // to the nearest water, for land pixels
    const img = ctx.createImageData(W, H);
    const a = img.data;
    const reach = wide ? 16 : 13, spacing = 2.5, first = 1.2, lines = wide ? 8 : 6;
    for (let i = 0; i < land.length; i++) {
      const sd = land[i] ? -(Math.sqrt(dL[i]) - 0.5) / DPR : (Math.sqrt(dW[i]) - 0.5) / DPR;   // css px, > 0 at sea
      let r = 0, g = 0, b = 0, al = 0;
      const over = (cr, cg, cb, ca) => {
        r = cr * ca + r * (1 - ca); g = cg * ca + g * (1 - ca); b = cb * ca + b * (1 - ca);
        al = ca + al * (1 - ca);
      };
      if (sd > 0) {
        if (sd < reach) {
          const nb = 16 * (1 - Math.pow(sd / reach, 0.741));
          over(199, 219, 205, (1 - Math.pow(0.92, nb)) * 0.95);
        }
        const k = Math.round((sd - first) / spacing);
        if (k >= 1 && k <= lines) {
          const dist = Math.abs(sd - (first + k * spacing));
          const fade = Math.pow(Math.max(0, 1 - (k - 1) / lines), 1.15);
          const la = 0.42 * fade * (1 - Math.min(1, Math.max(0, (dist - 0.18) / 0.45)));
          if (la > 0) over(112, 146, 144, la);
        }
      }
      const asd = Math.abs(sd);
      if (asd < 0.75) over(92, 66, 58, 0.72 * (1 - Math.max(0, (asd - 0.2) / 0.55)));
      // premultiplied in our sums: store straight colour
      if (al > 0) {
        const j = i * 4;
        a[j] = r / al; a[j + 1] = g / al; a[j + 2] = b / al; a[j + 3] = al * 255;
      }
    }
    ctx.putImageData(img, 0, 0);
    // stipple along the land side of the shore, denser near it, as on the chart
    ctx.save();
    ctx.scale(DPR, DPR);
    const w = W / DPR, h = H / DPR;
    const cols = [[92, 70, 63], [146, 104, 95], [206, 156, 141]];
    for (let y = 0; y < h; y++) {
      for (let x = 0; x < w; x++) {
        const ix = Math.min(W - 1, Math.round(x * DPR + DPR * 0.5)), iy = Math.min(H - 1, Math.round(y * DPR + DPR * 0.5));
        const i = iy * W + ix;
        if (!land[i]) continue;
        const dIn = Math.sqrt(dL[i]) / DPR;
        if (dIn > 18) continue;
        const dd = dIn + 0.35;
        const dens = 0.9 * ((3.8 * 0.7 / 2.1) * Math.exp(-dd / 2.1) + (3.8 * 0.26 / 6) * Math.exp(-dd / 6) + (dd > 5 ? 0.012 : 0));
        if (hash(x, y) >= Math.min(0.9, dens)) continue;
        const jx = hash(x + 911, y), jy = hash(x, y + 577), pick = hash(x + 33, y + 71);
        const c = dIn < 2.4 ? (pick < 0.66 ? cols[0] : pick < 0.88 ? cols[1] : cols[2]) : (pick < 0.3 ? cols[0] : pick < 0.62 ? cols[1] : cols[2]);
        ctx.fillStyle = "rgba(" + c[0] + "," + c[1] + "," + c[2] + ",0.9)";
        ctx.beginPath();
        ctx.arc(x + jx, y + jy, 0.38 + hash(x + 5, y + 9) * 0.36, 0, 6.2832);
        ctx.fill();
      }
    }
    ctx.restore();
  }

  function graticule(ctx, view, w, h, site) {
    const lonAt = (px) => ((view.left + px / view.scale) * 360) - 180;
    const latAt = (py) => (Math.atan(Math.sinh(Math.PI * (1 - 2 * (view.top + py / view.scale)))) * 180) / Math.PI;
    const spanLon = lonAt(w) - lonAt(0);
    const steps = [60, 30, 20, 10, 5, 2, 1, 0.5, 0.25];
    let step = steps[0];
    for (const s of steps) if (spanLon / s >= 2.2) { step = s; break; }
    ctx.save();
    ctx.lineWidth = 0.6;
    ctx.strokeStyle = "rgba(38,33,28,0.24)";
    ctx.beginPath();
    const labels = [];
    for (let lo = Math.ceil(lonAt(0) / step) * step; lo <= lonAt(w); lo += step) {
      const x = ((lo + 180) / 360 - view.left) * view.scale;
      ctx.moveTo(x, 0); ctx.lineTo(x, h);
      labels.push([0, x, lo]);
    }
    for (let la = Math.ceil(latAt(h) / step) * step; la <= latAt(0); la += step) {
      if (Math.abs(la) > 85) continue;
      const y = (site.mercY(la) - view.top) * view.scale;
      ctx.moveTo(0, y); ctx.lineTo(w, y);
      labels.push([1, y, la]);
    }
    ctx.stroke();
    ctx.font = GRAT_FONT;
    ctx.fillStyle = "#3b352f";
    ctx.textBaseline = "middle";
    const deg = (v) => {
      const a = Math.abs(v), d = Math.floor(a + 1e-7), m = Math.round((a - d) * 60);
      return d + "°" + (m ? String(m).padStart(2, "0") + "′" : "");
    };
    for (const [axis, pos, v] of labels) {
      let wrapped = ((v + 540) % 360) - 180;
      if (axis === 1) wrapped = v;
      const txt = deg(wrapped) + (Math.abs(wrapped) < 1e-9 || Math.abs(Math.abs(wrapped) - 180) < 1e-9 ? "" : axis ? (wrapped > 0 ? "N" : "S") : (wrapped > 0 ? "E" : "W"));
      const tw = ctx.measureText(txt).width;
      const x = axis ? 4 : pos - tw / 2, y = axis ? pos : h - 7;
      if (x < 2 || x + tw > w - 2 || y < 8 || y > h - 5) continue;
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.fillRect(x - 2, y - 6, tw + 4, 12);
      ctx.fillStyle = "#3b352f";
      ctx.fillText(txt, x, y + 0.5);
    }
    ctx.restore();
  }

  function shipImage(cls) {
    const sym = document.getElementById("i-" + cls);
    if (!sym || cls === "unknown") return Promise.resolve(null);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="144" height="104" viewBox="0 0 36 26">${sym.innerHTML.replace(/#fffdf6/g, "#ffffff")}</svg>`;
    const img = new Image();
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
    return img.decode().then(() => img, () => null);
  }

  /* routes, ports and the site, lettered like the chart */
  async function etch(ctx, view, w, h, d, site) {
    const pts = view.points.map((p) => p && [(p[0] - view.left) * view.scale, (p[1] - view.top) * view.scale]);
    const [cx, cy] = pts[1];
    const boxes = [];
    // legs: links between recorded places, gently bowed so they read as a passage, never as a track;
    // each stops at the outer ring of the site
    const shipLike = !!site.named && site.cls !== "unknown";
    const stopR = shipLike ? 21 : 14;
    for (const side of [0, 2]) {
      if (!pts[side]) continue;
      const [px, py] = pts[side];
      const dx = px - cx, dy = py - cy, len = Math.hypot(dx, dy);
      if (len < stopR + 6) continue;
      const bend = Math.min(18, len * 0.12) * (dx < 0 ? -1 : 1);
      const qx = cx + dx / 2 + (dy / len) * bend, qy = cy + dy / 2 - (dx / len) * bend;
      ctx.beginPath();
      ctx.moveTo(px, py);
      for (let k = 1; k <= 96; k++) {
        const t = k / 96, u = 1 - t;
        const x = u * u * px + 2 * u * t * qx + t * t * cx, y = u * u * py + 2 * u * t * qy + t * t * cy;
        if (Math.hypot(x - cx, y - cy) < stopR) break;
        ctx.lineTo(x, y);
      }
      ctx.lineCap = "round";
      ctx.lineWidth = side ? 1.25 : 1.05;
      ctx.setLineDash(side ? [0.1, 3.2] : [4.2, 2.6]);
      ctx.strokeStyle = INK;
      ctx.stroke();
    }
    ctx.setLineDash([]);
    // the site: the ship of its kind (or a dot) inside the red ring of the chosen wreck
    const ship = site.named ? await shipImage(site.cls) : null;
    const iw = 22, ih = iw * (26 / 36), ry = ship ? cy - ih * 0.16 : cy;
    ctx.strokeStyle = RED;
    ctx.lineWidth = 1.1;
    ctx.beginPath();
    ctx.arc(cx, ry, ship ? 15 : 9, 0, 6.2832);
    ctx.stroke();
    ctx.lineWidth = 0.6;
    ctx.setLineDash([2, 2.4]);
    ctx.beginPath();
    ctx.arc(cx, ry, ship ? 19 : 12.5, 0, 6.2832);
    ctx.stroke();
    ctx.setLineDash([]);
    if (ship) ctx.drawImage(ship, cx - iw / 2, ry - ih / 2, iw, ih);
    else {
      ctx.fillStyle = INK;
      ctx.beginPath(); ctx.arc(cx, cy, 2, 0, 6.2832); ctx.fill();
    }
    boxes.push([cx - 20, cy - 20, cx + 20, cy + 20]);
    // ports, as towns
    ctx.textBaseline = "middle";
    ctx.lineJoin = "round";
    const portLabel = (x, y, name) => {
      ctx.strokeStyle = INK; ctx.lineWidth = 0.9;
      ctx.beginPath(); ctx.arc(x, y, 3.3, 0, 6.2832);
      ctx.fillStyle = "rgba(255,255,255,0.9)"; ctx.fill(); ctx.stroke();
      ctx.fillStyle = INK; ctx.beginPath(); ctx.arc(x, y, 1.15, 0, 6.2832); ctx.fill();
      boxes.push([x - 5, y - 5, x + 5, y + 5]);
      const txt = name.toUpperCase();
      ctx.font = TOWN_FONT;
      if ("letterSpacing" in ctx) ctx.letterSpacing = "0.2px";
      const tw = ctx.measureText(txt).width + 1;
      const cands = [[x + 6.5, y + 0.5, "left"], [x - 6.5 - tw, y + 0.5, "left"], [x - tw / 2, y - 10, "left"], [x - tw / 2, y + 11, "left"]];
      for (const [lx, ly] of cands) {
        const bx = [lx - 2, ly - 6, lx + tw + 2, ly + 6];
        if (bx[0] < 3 || bx[2] > w - 3 || bx[1] < 3 || bx[3] > h - 3) continue;
        if (boxes.some((o) => bx[0] < o[2] && bx[2] > o[0] && bx[1] < o[3] && bx[3] > o[1])) continue;
        boxes.push(bx);
        ctx.lineWidth = 2.6; ctx.strokeStyle = "rgba(255,255,255,0.85)";
        ctx.strokeText(txt, lx, ly);
        ctx.fillStyle = INK; ctx.fillText(txt, lx, ly);
        break;
      }
      if ("letterSpacing" in ctx) ctx.letterSpacing = "0px";
    };
    if (pts[0]) portLabel(pts[0][0], pts[0][1], d.from || "");
    if (pts[2]) portLabel(pts[2][0], pts[2][1], d.to || "");
    // the wreck's name in red, with its year, where the chart would put it
    ctx.font = NAME_FONT;
    const name = site.name, year = site.year ? String(site.year) : "";
    const nw = Math.max(ctx.measureText(name).width, year ? (ctx.font = YEAR_FONT, ctx.measureText(year).width) : 0) + 2;
    const lh = year ? 26 : 14, R = ship ? 22 : 15;
    const cands = [[cx + R, cy - lh / 2], [cx - R - nw, cy - lh / 2], [cx - nw / 2, cy + R - 2], [cx - nw / 2, cy - R - lh + 2]];
    let at = cands[0];
    for (const c of cands) {
      const bx = [c[0], c[1], c[0] + nw, c[1] + lh];
      if (bx[0] < 3 || bx[2] > w - 3 || bx[1] < 3 || bx[3] > h - 3) continue;
      if (boxes.some((o) => bx[0] < o[2] && bx[2] > o[0] && bx[1] < o[3] && bx[3] > o[1])) continue;
      at = c;
      break;
    }
    ctx.textBaseline = "alphabetic";
    ctx.font = NAME_FONT;
    ctx.lineWidth = 3.4; ctx.strokeStyle = "#fff";
    ctx.strokeText(name, at[0], at[1] + 11);
    ctx.fillStyle = RED; ctx.fillText(name, at[0], at[1] + 11);
    if (year) {
      ctx.font = YEAR_FONT;
      ctx.strokeText(year, at[0], at[1] + 23.5);
      ctx.fillStyle = "#3b352f"; ctx.fillText(year, at[0], at[1] + 23.5);
    }
  }

  function neatline(ctx, w, h) {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 1;
    ctx.strokeRect(0.5, 0.5, w - 1, h - 1);
  }

  function plate(holder, d, site, w) {
    const pts = [d.fromPos, d.toPos].filter(Boolean);
    const span = Math.max(...pts.map((p) => Math.abs(site.mercY(p[0]) - site.mercY(site.lat))), 0);
    const spanX = Math.max(...pts.map((p) => Math.abs(site.wrapDx((p[1] - site.lon) / 360))), 1e-9);
    const h = Math.round(Math.max(150, Math.min(Math.round(w * 0.72), 64 + (w - 92) * (span / spanX))));
    const view = extent(d, site, w, h);
    const cv = node(holder, "canvas", "voyage-chart");
    cv.width = w * DPR; cv.height = h * DPR;
    cv.style.width = w + "px"; cv.style.height = h + "px";
    cv.setAttribute("role", "img");
    cv.setAttribute("aria-label", "Inset chart of the voyage" + (d.from ? " from " + d.from : "") + (d.to ? " for " + d.to : "") + ", with the site of loss.");
    const ctx = cv.getContext("2d");
    const start = async () => {
      if (!cv.isConnected) return;
      try {
        const land = await landMask(view, site.coast, w * DPR, h * DPR);
        if (!cv.isConnected) return;
        engrave(ctx, land, w * DPR, h * DPR, w > 400);
        ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
        graticule(ctx, view, w, h, site);
        await etch(ctx, view, w, h, d, site);
        neatline(ctx, w, h);
        cv.classList.add("printed");
      } catch (err) {
        holder.classList.add("unavailable");
        cv.remove();
        node(holder, "p", "rec-note", "The inset chart could not be drawn.");
      }
    };
    requestAnimationFrame(start);
    return cv;
  }

  /* the voyage section of a record: a sentence with the ports, the inset and its key */
  function mount(box, d, site) {
    if (!d.fromPos && !d.toPos) return null;
    const fig = node(box, "figure", "voyage");
    const holder = site.frame ? node(fig, "button", "voyage-plate") : node(fig, "div", "voyage-plate");
    if (site.frame) {
      holder.type = "button";
      holder.setAttribute("aria-label", "Show the voyage on the chart");
      holder.addEventListener("click", () => site.frame());
    }
    const w = Math.max(240, Math.min(420, Math.floor(box.clientWidth || 320)));
    plate(holder, d, site, w);
    const cap = node(fig, "figcaption", "voyage-key");
    const legs = [];
    if (d.fromPos) legs.push("dashes join the port of departure to the site of loss");
    if (d.toPos) legs.push((d.fromPos ? "dots" : "Dots") + " join the site to the destination");
    cap.append((legs[0].charAt(0).toUpperCase() + legs[0].slice(1)) + (legs[1] ? "; " + legs[1].charAt(0).toLowerCase() + legs[1].slice(1) : "") + ". The course actually sailed is not recorded.");
    if (site.frame) {
      cap.append(" ");
      const go = node(cap, "button", "linklike", "Show it on the chart");
      go.type = "button";
      go.addEventListener("click", () => site.frame());
      cap.append(".");
    }
    return fig;
  }

  window.WAVoyage = { mount };
})();
