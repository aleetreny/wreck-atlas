/* WreckAtlas · figures of a record
   Small engravings that say at a glance what a sentence would say slowly, drawn the same way in every
   record so that one learnt is learnt for all: how deep the wreck lies, how much of the seabed has
   been measured, the wrecks around it, the model's estimate of those never found, the wreck among
   all the dated losses, and the length of the vessel. Each draws itself again when its width changes. */
(function () {
  "use strict";
  const INK = "#1f1b18", INK2 = "#3b352f", INK3 = "#6b6259", RED = "#a52c27", PALE = "#c7bcae";
  const WATER = [78, 112, 122], DENS = "rgb(128,72,52)", MODEL = "rgb(72,74,116)";
  const SERIF = "'IM Fell English', Georgia, serif";
  const fmt = (n) => Math.round(n).toLocaleString("en-US");
  const num = (n) => (n < 10 ? (Math.round(n * 10) / 10).toString() : fmt(n));

  function fig(host, cls, height, draw, label) {
    const f = document.createElement("figure");
    f.className = "fig " + cls;
    const cv = document.createElement("canvas");
    cv.setAttribute("role", "img");
    if (label) cv.setAttribute("aria-label", label);
    f.append(cv);
    host.append(f);
    const paint = () => {
      const W = Math.round(f.clientWidth);
      if (!W) return;
      const H = typeof height === "function" ? height(W) : height;
      const d = Math.max(2, Math.ceil(window.devicePixelRatio || 1));
      if (cv.width !== W * d || cv.height !== H * d) { cv.width = W * d; cv.height = H * d; }
      cv.style.height = H + "px";
      const ctx = cv.getContext("2d");
      ctx.setTransform(d, 0, 0, d, 0, 0);
      ctx.clearRect(0, 0, W, H);
      draw(ctx, W, H);
    };
    let lastW = 0;
    if (window.ResizeObserver) new ResizeObserver(() => { const w = Math.round(f.clientWidth); if (w !== lastW) { lastW = w; paint(); } }).observe(f);
    requestAnimationFrame(paint);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(paint);
    return f;
  }
  const font = (ctx, px, italic) => { ctx.font = (italic ? "italic " : "") + px + "px " + SERIF; };
  function text(ctx, s, x, y, o) {
    o = o || {};
    font(ctx, o.size || 12, o.italic !== false);
    ctx.textAlign = o.align || "left";
    ctx.textBaseline = o.base || "alphabetic";
    if (o.halo) { ctx.lineWidth = 3; ctx.strokeStyle = "rgba(255,255,255,0.9)"; ctx.lineJoin = "round"; ctx.strokeText(s, x, y); }
    ctx.fillStyle = o.color || INK2;
    ctx.fillText(s, x, y);
    return ctx.measureText(s).width;
  }
  function seeded(seed) { let s = seed >>> 0 || 1; return () => ((s = (Math.imul(s, 1664525) + 1013904223) >>> 0) / 4294967296); }
  function stipple(ctx, x, y, w, h, density, colour, seed) {
    const rnd = seeded(seed || 7);
    const n = Math.round(w * h * density * 0.16);
    ctx.fillStyle = colour;
    for (let k = 0; k < n; k++) { ctx.beginPath(); ctx.arc(x + rnd() * w, y + rnd() * h, 0.45 + rnd() * 0.2, 0, 6.2832); ctx.fill(); }
  }
  function hatch(ctx, x, y, w, h, colour, gap, lw) {
    ctx.save();
    ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    ctx.strokeStyle = colour; ctx.lineWidth = lw || 0.6;
    ctx.beginPath();
    for (let u = -h; u < w + h; u += gap || 4) { ctx.moveTo(x + u, y + h); ctx.lineTo(x + u + h, y); }
    ctx.stroke();
    ctx.restore();
  }
  function screen(ctx, x, y, w, h, colour) {
    ctx.save();
    ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    ctx.fillStyle = colour;
    for (let yy = y + 3; yy < y + h; yy += 6) for (let xx = x + 3; xx < x + w; xx += 6) { ctx.beginPath(); ctx.arc(xx, yy, 2.2, 0, 6.2832); ctx.fill(); }
    ctx.restore();
  }
  /* a small vessel in profile, its length given: hull and sheer, then masts or a funnel */
  function vessel(ctx, x0, x1, yWater, kind, colour) {
    const L = Math.max(6, x1 - x0), hh = Math.max(3, Math.min(7, L * 0.09));
    ctx.fillStyle = colour; ctx.strokeStyle = colour;
    ctx.beginPath();
    ctx.moveTo(x0, yWater - hh);
    ctx.lineTo(x1, yWater - hh * 1.25);
    ctx.quadraticCurveTo(x1 - L * 0.06, yWater + 0.2, x1 - L * 0.14, yWater + 0.4);
    ctx.lineTo(x0 + L * 0.06, yWater + 0.4);
    ctx.quadraticCurveTo(x0, yWater - hh * 0.3, x0, yWater - hh);
    ctx.fill();
    ctx.lineWidth = 0.8;
    const top = yWater - hh;
    if (kind === "motor" || kind === "motorsail") {
      ctx.fillRect(x0 + L * 0.38, top - hh * 0.9, L * 0.26, hh * 0.9);
      ctx.fillRect(x0 + L * 0.48, top - hh * 1.9, Math.max(2, L * 0.06), hh);
    }
    const masts = { ship: 3, barque: 3, brig: 2, schooner: 2, sail: 2, motorsail: 2 }[kind] || 0;
    for (let m = 0; m < masts; m++) {
      const mx = x0 + L * (masts === 3 ? 0.22 + 0.27 * m : 0.28 + 0.42 * m);
      ctx.beginPath(); ctx.moveTo(mx, top); ctx.lineTo(mx, top - hh * 3.2); ctx.stroke();
    }
  }

  /* ---------- how deep: the water column above the wreck, on the depth scale of the legend ---------- */
  const DEPTH_MAX = 6000;
  const DEPTH_LEVELS = [0, 20, 50, 100, 200, 500, 1000, 2000, 3000, 4000, 5000, 6000];
  const DEPTH_ALPHA = [0.035, 0.065, 0.095, 0.125, 0.165, 0.2, 0.235, 0.265, 0.295, 0.325, 0.355];
  const REFS = [[40, "40 m · as deep as sport divers go"], [200, "200 m · sunlight fades out"], [3800, "3,800 m · the Titanic"]];
  function depth(host, o) {
    // o: { wreck: metres or null, floor: metres or null, kind, here: label for the mark }
    const wreck = o.wreck != null ? Math.max(0, o.wreck) : null;
    const floor = o.floor != null && o.floor > 0 ? o.floor : null;
    const mark = wreck != null ? wreck : floor;
    const label = mark == null ? "Depth unknown" : (o.here || "The wreck") + " lies about " + fmt(mark) + " m down.";
    return fig(host, "fig-depth", 158, (ctx, W, H) => {
      const top = 14, bot = H - 8, x0 = 44, x1 = W - 2;
      const y = (m) => top + (bot - top) * Math.cbrt(Math.min(DEPTH_MAX, Math.max(0, m)) / DEPTH_MAX);
      // water, in the tints of the depth engraving
      for (let j = 0; j < DEPTH_ALPHA.length; j++) {
        const a = y(DEPTH_LEVELS[j]), b = y(DEPTH_LEVELS[j + 1]);
        ctx.fillStyle = `rgba(${WATER[0]},${WATER[1]},${WATER[2]},${DEPTH_ALPHA[j] * 1.25})`;
        ctx.fillRect(x0, a, x1 - x0, b - a + 0.5);
      }
      // the seabed: a band of engraved ground, and below it the scale runs on unused
      if (floor != null) {
        const yf = y(floor), gb = Math.min(bot, yf + 11);
        ctx.fillStyle = "#fffdf6"; ctx.fillRect(x0, yf, x1 - x0, bot - yf + 1);
        hatch(ctx, x0, yf, x1 - x0, gb - yf, "rgba(59,53,47,0.6)", 3, 0.55);
        ctx.fillStyle = INK; ctx.fillRect(x0, yf - 0.4, x1 - x0, 1.1);
      }
      // the surface
      ctx.fillStyle = INK; ctx.fillRect(x0 - 4, top - 1, x1 - x0 + 4, 1.3); ctx.fillRect(x0 - 4, top - 3.6, x1 - x0 + 4, 0.5);
      ctx.fillRect(x0 - 0.5, top, 0.8, bot - top);
      // the scale
      for (const m of [0, 10, 50, 200, 1000, 6000]) {
        const yy = y(m);
        ctx.fillStyle = INK; ctx.fillRect(x0 - 4, yy - 0.3, 4, 0.7);
        text(ctx, m === 0 ? "0" : fmt(m) + (m === 6000 ? " m" : ""), x0 - 7, yy + 4, { align: "right", size: 10.5, color: INK3 });
      }
      const xm = x0 + Math.min(70, (x1 - x0) * 0.26);
      const wy = mark != null ? y(mark) : null;
      // references a reader may know, faint, where they leave the mark's label clear
      ctx.setLineDash([1.2, 2.4]);
      for (const [m, t] of REFS) {
        const yy = y(m);
        if (floor != null && yy > y(floor) + 2) continue;
        ctx.strokeStyle = "rgba(59,53,47,0.5)"; ctx.lineWidth = 0.6;
        ctx.beginPath(); ctx.moveTo(x0, yy); ctx.lineTo(x1, yy); ctx.stroke();
        if (wy == null || Math.abs(yy - wy) > 13) text(ctx, t, x1 - 3, yy - 3, { align: "right", size: 10.5, color: INK3, halo: true });
      }
      ctx.setLineDash([]);
      if (wy != null) {
        // the wreck: a small vessel, red, lying at its depth, its depth written above it
        ctx.strokeStyle = RED; ctx.lineWidth = 0.7;
        if (o.spot) {
          // a spot of sea, not a wreck: the mark of a reading, as on the chart
          ctx.lineWidth = 1.1;
          ctx.beginPath(); ctx.arc(xm, wy - 6, 5, 0, 6.2832); ctx.stroke();
          ctx.beginPath(); ctx.moveTo(xm, wy - 13); ctx.lineTo(xm, wy); ctx.moveTo(xm - 7, wy - 6); ctx.lineTo(xm + 7, wy - 6); ctx.stroke();
        } else {
          vessel(ctx, xm - 13, xm + 13, wy - 1, o.kind, RED);
          ctx.beginPath(); ctx.moveTo(x0, wy); ctx.lineTo(xm - 16, wy); ctx.stroke();
        }
        // the longest wording that fits beside the mark
        const d = fmt(mark) + " m";
        const say = o.spot ? [d + " to the seabed", d] : wreck == null ? [d + ", the depth of the seabed here", d + " to the seabed", "about " + d] : [d];
        font(ctx, 13, false);
        const t = say.find((w) => xm + 18 + ctx.measureText(w).width <= x1 - 3) || say[say.length - 1];
        text(ctx, t, xm + 18, Math.max(top + 12, wy - 5), { size: 13, italic: false, color: RED, halo: true });
      } else text(ctx, "Depth not known", xm, top + 26, { size: 12 });
      if (floor != null && wreck != null && Math.abs(y(floor) - wy) > 13) {
        text(ctx, "seabed about " + fmt(floor) + " m", x1 - 3, y(floor) - 4, { align: "right", size: 10.5, color: INK2, halo: true });
      }
    }, label);
  }

  /* ---------- how the seabed was mapped: one bar, the marks of the survey engraving ---------- */
  function survey(host, o) {
    const m = Math.max(0, Math.min(1, o.direct || 0)), u = Math.max(0, Math.min(1 - m, o.unknown || 0)), r = Math.max(0, 1 - m - u);
    const parts = [[m, "measured", "dark"], [u, "source unknown", "pale"], [r, "estimated", null]].filter((p) => p[0] > 0.004);
    const label = parts.map((p) => Math.round(p[0] * 100) + " % " + p[1]).join(", ");
    return fig(host, "fig-survey", 40, (ctx, W) => {
      const x0 = 1, x1 = W - 1, y0 = 3, h = 14;
      let x = x0;
      for (const [share, t, kind] of parts) {
        const w = (x1 - x0) * share;
        ctx.fillStyle = "#fffdf6"; ctx.fillRect(x, y0, w, h);
        if (kind) stipple(ctx, x, y0, w, h, kind === "dark" ? 1 : 0.5, kind === "dark" ? "rgb(34,52,58)" : "rgb(110,132,136)", 11);
        ctx.strokeStyle = INK; ctx.lineWidth = 0.6; ctx.strokeRect(x + 0.3, y0 + 0.3, w - 0.6, h - 0.6);
        const s = Math.round(share * 100) + " % " + t;
        font(ctx, 11, true);
        const tw = ctx.measureText(s).width;
        if (w > tw + 4 || parts.length === 1) text(ctx, s, x + (parts.length === 1 ? 0 : 1), y0 + h + 13, { size: 11 });
        else if (w > 22) text(ctx, Math.round(share * 100) + " %", x + 1, y0 + h + 13, { size: 11 });
        x += w;
      }
    }, "How the seabed here was mapped: " + label + ".");
  }

  /* ---------- the wrecks around: a rose of ten kilometres, north up ---------- */
  function rose(host, o) {
    // o: { pts: [[eastKm, northKm, named]], km }
    const R = o.km || 10;
    return fig(host, "fig-rose", (W) => Math.min(132, W), (ctx, W, H) => {
      const s = Math.min(W, H), cx = s / 2, cy = s / 2 + 2, r = s / 2 - 12;
      ctx.fillStyle = "rgba(78,112,122,0.08)"; ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.2832); ctx.fill();
      ctx.strokeStyle = INK; ctx.lineWidth = 1.1; ctx.beginPath(); ctx.arc(cx, cy, r, 0, 6.2832); ctx.stroke();
      ctx.lineWidth = 0.45; ctx.beginPath(); ctx.arc(cx, cy, r + 2.6, 0, 6.2832); ctx.stroke();
      ctx.setLineDash([1.4, 2.2]); ctx.strokeStyle = INK3; ctx.lineWidth = 0.6;
      ctx.beginPath(); ctx.arc(cx, cy, r / 2, 0, 6.2832); ctx.stroke(); ctx.setLineDash([]);
      for (let k = 0; k < 16; k++) {
        const a = (k * Math.PI) / 8, long = k % 4 === 0;
        ctx.strokeStyle = INK; ctx.lineWidth = long ? 0.8 : 0.5;
        ctx.beginPath(); ctx.moveTo(cx + Math.sin(a) * r, cy - Math.cos(a) * r); ctx.lineTo(cx + Math.sin(a) * (r - (long ? 5 : 3)), cy - Math.cos(a) * (r - (long ? 5 : 3))); ctx.stroke();
      }
      text(ctx, "N", cx, cy - r - 4, { align: "center", size: 10.5, italic: false, color: INK });
      text(ctx, (R / 2) + " km", cx + r / 2 * 0.72 + 2, cy + r / 2 * 0.72 + 9, { size: 9.5, color: INK3 });
      text(ctx, R + " km", cx + r * 0.72 + 3, cy + r * 0.72 + 10, { size: 9.5, color: INK3 });
      for (const [e, n, named] of o.pts) {
        const px = cx + (e / R) * r, py = cy - (n / R) * r;
        ctx.fillStyle = named ? INK : "#8a7d70";
        ctx.beginPath(); ctx.arc(px, py, named ? 1.9 : 1.5, 0, 6.2832); ctx.fill();
      }
      ctx.strokeStyle = RED; ctx.lineWidth = 1.3;
      ctx.beginPath(); ctx.moveTo(cx - 5, cy - 5); ctx.lineTo(cx + 5, cy + 5); ctx.moveTo(cx + 5, cy - 5); ctx.lineTo(cx - 5, cy + 5); ctx.stroke();
      ctx.lineWidth = 0.8; ctx.beginPath(); ctx.arc(cx, cy, 8, 0, 6.2832); ctx.stroke();
    }, o.pts.length + " other wrecks within " + R + " km, north at the top.");
  }

  /* ---------- the model's estimate: the wrecks known in the area beside those never found ---------- */
  function estimate(host, o) {
    // o: { known, est, lo, hi }
    const label = "Known wrecks: " + fmt(o.known) + ". Never found, by estimate: about " + num(o.est) + ", likely between " + num(o.lo) + " and " + num(o.hi) + ".";
    return fig(host, "fig-estimate", 80, (ctx, W) => {
      const lx = 92, x1 = W - 70, bh = 13;
      const max = Math.max(1, o.known, o.hi) * 1.02;
      const x = (v) => lx + ((x1 - lx) * Math.max(0, v)) / max;
      const rows = [[6, "known", o.known, "known"], [32, "never found", o.est, "est"]];
      for (const [y0, t, v, kind] of rows) {
        text(ctx, t, lx - 8, y0 + bh - 2, { align: "right", size: 12 });
        const w = Math.max(1.5, x(v) - lx);
        ctx.fillStyle = "#fffdf6"; ctx.fillRect(lx, y0, w, bh);
        if (kind === "known") hatch(ctx, lx, y0, w, bh, DENS, 3.2, 0.9); else screen(ctx, lx, y0, w, bh, MODEL);
        ctx.strokeStyle = INK; ctx.lineWidth = 0.6; ctx.strokeRect(lx + 0.3, y0 + 0.3, w - 0.6, bh - 0.6);
        if (kind === "est") {
          text(ctx, "about " + num(o.est), x(v) + 5, y0 + bh - 2, { size: 12.5, italic: false, color: MODEL });
          // the range the model gives, under the bar: nine times in ten the number lies within it
          const a = x(o.lo), b = x(o.hi), ym = y0 + bh + 9;
          ctx.strokeStyle = MODEL; ctx.lineWidth = 1;
          ctx.beginPath(); ctx.moveTo(a, ym); ctx.lineTo(b, ym); ctx.moveTo(a, ym - 3.5); ctx.lineTo(a, ym + 3.5); ctx.moveTo(b, ym - 3.5); ctx.lineTo(b, ym + 3.5); ctx.stroke();
          const say = "likely " + num(o.lo) + " to " + num(o.hi);
          font(ctx, 11, true);
          const tw = ctx.measureText(say).width;
          const cx = Math.min(W - 2 - tw / 2, Math.max(lx + tw / 2, (a + b) / 2));
          text(ctx, say, cx, ym + 15, { align: "center", size: 11, color: MODEL });
        } else text(ctx, fmt(v), x(v) + 5, y0 + bh - 2, { size: 12.5, italic: false, color: DENS });
      }
    }, label);
  }

  /* ---------- in history: the wreck among every dated loss, as the legend counts them ---------- */
  function history(host, o) {
    // o: { bins, per, lo, hi, year, built }
    const span = o.hi - o.lo;
    return fig(host, "fig-history", 46, (ctx, W, H) => {
      const pad = 7, base = H - 16;
      const x = (yr) => pad + ((W - 2 * pad) * (Math.max(o.lo, Math.min(o.hi, yr)) - o.lo)) / span;
      let max = 1;
      for (let k = 0; k < o.bins.length; k++) if (o.bins[k] > max) max = o.bins[k];
      const bw = ((W - 2 * pad) * o.per) / span;
      for (let k = 0; k < o.bins.length; k++) {
        const c = o.bins[k];
        if (!c) continue;
        const hgt = Math.max(1, (base - 14) * Math.sqrt(c / max));
        ctx.fillStyle = PALE;
        ctx.fillRect(pad + k * bw + 0.3, base - hgt, Math.max(0.8, bw - 0.6), hgt);
      }
      ctx.fillStyle = INK; ctx.fillRect(pad - 1, base, W - 2 * pad + 2, 1.1); ctx.fillRect(pad - 1, base + 2.4, W - 2 * pad + 2, 0.5);
      for (let yr = 1500; yr <= 2000; yr += 100) {
        const xx = x(yr);
        ctx.fillRect(Math.round(xx) - 0.3, base + 2.4, 0.7, 3.6);
        text(ctx, String(yr), xx, H - 2, { align: yr === 1500 ? "left" : "center", size: 10, color: INK3 });
      }
      if (o.built && o.built < o.year) {
        const a = x(o.built), b = x(o.year);
        ctx.strokeStyle = INK2; ctx.lineWidth = 0.8;
        ctx.beginPath(); ctx.moveTo(a, 9); ctx.lineTo(a, 5); ctx.lineTo(b, 5); ctx.stroke();
      }
      const xy = x(o.year);
      ctx.fillStyle = RED; ctx.fillRect(xy - 0.6, 4, 1.3, base - 4);
      ctx.beginPath(); ctx.moveTo(xy, base - 7); ctx.lineTo(xy + 4, base); ctx.lineTo(xy - 4, base); ctx.fill();
      const t = (o.built && o.built < o.year ? "built " + o.built + ", " : "") + "lost " + o.year;
      font(ctx, 12, false);
      const tw = ctx.measureText(t).width;
      const right = xy + 6 + tw < W;
      text(ctx, t, right ? xy + 6 : xy - 6, 14, { align: right ? "left" : "right", size: 12, italic: false, color: RED, halo: true });
    }, (o.built ? "Built in " + o.built + ", lost in " + o.year : "Lost in " + o.year) + ", among all the dated wrecks of the chart.");
  }

  /* ---------- how long: the vessel on a ruler of metres, the same ruler for every record ---------- */
  function length(host, o) {
    // o: { metres, kind }
    const top = Math.max(300, Math.ceil(o.metres / 50) * 50);
    return fig(host, "fig-length", 50, (ctx, W, H) => {
      const pad = 7, base = H - 16;
      const x = (m) => pad + ((W - 2 * pad - 20) * m) / top;
      vessel(ctx, x(0), x(o.metres), base - 3, o.kind, INK);
      ctx.fillStyle = INK; ctx.fillRect(pad - 1, base, x(top) - pad + 2, 1.1);
      for (let m = 0; m <= top; m += 50) {
        const xx = x(m), major = m % 100 === 0;
        ctx.fillRect(Math.round(xx) - 0.3, base, 0.7, major ? 5 : 3);
        if (major) text(ctx, fmt(m) + (m === top || m + 100 > top ? " m" : ""), xx, H - 2, { align: m ? "center" : "left", size: 10, color: INK3 });
      }
      text(ctx, fmt(o.metres) + " m", Math.min(W - 40, x(o.metres) + 6), base - 4, { size: 12.5, italic: false, color: INK });
    }, "The vessel was " + fmt(o.metres) + " metres long.");
  }

  window.WAFigures = { depth, survey, rose, estimate, history, length };
})();
