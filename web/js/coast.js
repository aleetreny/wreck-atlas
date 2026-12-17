/* WreckAtlas · coast engine.
   The coastline is a pyramid of land-coverage tiles (web/data/coast). Each visible tile of the
   map is turned, in a worker, into a signed distance field: how far every texel lies from the
   shore, in texels of its own level. The GPU then draws the coastal tint, the water-lines, the
   stippled shore and the shoreline from that field, at constant screen widths and at any zoom.
   Pages opened from disk cannot fetch files, so packs arrive as scripts and workers are
   started from a blob. */
(function () {
  "use strict";

  const INDEX = window.WA_COAST_INDEX;
  const SDF_MAX = 12;            // deepest level a distance field is computed for
  const PAD = 48;                // texels of margin around a tile (reach of the drawing)
  const CORE = 256;
  const TEX = CORE + 2;          // one texel of border on each side for seamless filtering
  const SS = 2;                  // supersampling of the land mask before the distance transform
  const MASK_CAP = 256;          // decoded 256x256 masks cached per worker (16 MB max each)
  const RESIDENT_MAX = 3;        // keep levels 0..3 resident as fast fallbacks
  const MAX_PREFETCH_PACKS = 2;  // cap concurrent speculative pack injections

  /* ------------------------------------------------------------------ worker */
  function workerMain() {
    /* eslint-disable no-restricted-globals */
    const PAD = 48;
    const CORE = 256;
    const TEX = CORE + 2;
    const SS = 2;
    const G = (CORE + 2 * PAD) * SS;              // 704
    const XMIN = (PAD - 1) * SS;                  // 94
    const XMAX = (PAD - 1 + TEX) * SS;            // 610
    const YMIN = XMIN;
    const YMAX = XMAX;
    const MASK_CAP = 256;
    // Maximum signed distances (in supersampled texels) the coast shader can read at each level,
    // with margin for the 2x2 average and bilinear filtering. Water reach rises with zoom (render.js
    // coastStyle); inland stipple stops at 22 css px (44 subpixels) at every zoom.
    const MAXDA_BY_L = [36, 36, 40, 54, 72, 96, 99, 99, 99, 99, 99, 99, 99];
    const WATER_FLAT = [17, 17, 19.5, 26, 35, 46.5, 47, 47, 47, 47, 47, 47, 47];
    const MAXDB = 52;
    const LAND_FLAT = -24;

    const hasFromB64 = typeof Uint8Array.fromBase64 === "function";
    const hasF16 = typeof Float16Array === "function";
    const f32 = new Float32Array(1);
    const u32 = new Uint32Array(f32.buffer);
    function half(v) {
      f32[0] = v;
      const x = u32[0];
      const sign = (x >>> 16) & 0x8000;
      const e = ((x >>> 23) & 0xff) - 127 + 15;
      const m = x & 0x7fffff;
      if (e <= 0) return sign;
      if (e >= 31) return sign | 0x7c00;
      // Add rather than OR so a mantissa rounding carry increments the exponent cleanly.
      return sign | ((e << 10) + ((m + 0x1000) >>> 13));
    }
    const HALF_POS = half(PAD);
    const HALF_NEG = half(-PAD);
    const NEG_VAL_B = -(MAXDB - 0.5) * 0.5;
    const HALF_NEG_B = half(NEG_VAL_B);
    const POS_VAL_BY_L = MAXDA_BY_L.map((m) => Math.min(PAD, (m - 0.5) * 0.5));
    const HALF_POS_BY_L = POS_VAL_BY_L.map((v) => half(v));

    function b64ToBytes(b64) {
      if (hasFromB64) return Uint8Array.fromBase64(b64);
      const bin = atob(b64);
      const u8 = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
      return u8;
    }

    // A file:// worker in WebKit cannot read its own blob:null images. Decode the
    // generator's 8-bit, non-interlaced grayscale tiles directly in that context.
    // Staying in one channel also avoids 256 KiB of RGBA readback per mask.
    async function grayPixels(bytes) {
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      if (view.getUint32(0) !== 0x89504e47 || view.getUint32(16) !== CORE ||
          view.getUint32(20) !== CORE || view.getUint16(24) !== 0x0800 || bytes[28] !== 0) {
        throw new Error("Unsupported coastal mask");
      }
      let written = 0;
      for (let p = 8; p + 12 <= bytes.length;) {
        const n = view.getUint32(p);
        if (p + n + 12 > bytes.length) throw new Error("Truncated PNG");
        if (view.getUint32(p + 4) === 0x49444154) { // IDAT, possibly split across chunks
          bytes.copyWithin(written, p + 8, p + 8 + n);
          written += n;
        }
        p += n + 12;
      }
      const input = new Response(bytes.subarray(0, written)).body;
      const stream = input.pipeThrough(new DecompressionStream("deflate"));
      const raw = new Uint8Array(await new Response(stream).arrayBuffer());
      if (raw.length !== (CORE + 1) * CORE) throw new Error("Invalid coastal mask length");
      const pixels = new Uint8Array(CORE * CORE);
      let p = 0;
      for (let start = 0; start < pixels.length; start += CORE) {
        const filter = raw[p++];
        if (filter > 4) throw new Error("Invalid PNG predictor");
        let left = 0, diagonal = 0;
        for (let j = start; j < start + CORE; j++) {
          const above = start ? pixels[j - CORE] : 0;
          let value = raw[p++];
          if (filter === 1) value += left;
          else if (filter === 2) value += above;
          else if (filter === 3) value += (left + above) >> 1;
          else if (filter === 4) { // Paeth predictor
            const a = Math.abs(above - diagonal), b = Math.abs(left - diagonal);
            const c = Math.abs(left + above - 2 * diagonal);
            value += a <= b && a <= c ? left : b <= c ? above : diagonal;
          }
          pixels[j] = value;
          left = pixels[j];
          diagonal = above;
        }
      }
      return pixels;
    }

    // rows[r] is 0 (all water), 1 (all land), or 2 (mixed).
    const masks = new Map();
    let ctx;
    const direct = typeof DecompressionStream === "function" && self.location.origin === "null";

    async function decodePng(b64) {
      const bytes = b64ToBytes(b64);
      let data;
      if (direct) {
        data = await grayPixels(bytes);
      } else {
        if (!ctx) ctx = new OffscreenCanvas(256, 256).getContext("2d", { willReadFrequently: true });
        const bmp = await createImageBitmap(new Blob([bytes], { type: "image/png" }));
        ctx.drawImage(bmp, 0, 0);
        if (bmp.close) bmp.close();
        const rgba = ctx.getImageData(0, 0, 256, 256).data;
        data = new Uint8Array(65536);
        for (let i = 0; i < data.length; i++) data[i] = rgba[i << 2];
      }
      const rows = new Uint8Array(256);
      for (let r = 0; r < 256; r++) {
        let lo = 255, hi = 0;
        const off = r << 8;
        for (let c = 0; c < 256; c++) {
          const v = data[off + c];
          if (v < lo) lo = v;
          if (v > hi) hi = v;
        }
        rows[r] = hi === 0 ? 0 : lo === 255 ? 1 : 2;
      }
      return { data, rows };
    }

    // Reusable scratch buffers (total ~560 KB per worker, vs 8 MB for two Float64 704x704 grids).
    const winU8 = new Uint8Array(360 * 360);
    const winRow = new Uint8Array(360);
    // Signed vertical distance to the nearest opposite pixel, clamped to [-MAXDB, +maxDA].
    // Positive values are water (distance to land); negative values are land (distance to water).
    const colDist = new Int8Array(G * G);
    const rowKind = new Int8Array(G);             // 1 all +maxDA, -1 all -MAXDB, 0 mixed
    const blend = new Uint16Array(360);
    const blendF = new Float32Array(360);
    const i0Lut = new Int16Array(G);
    const fxLut = new Float32Array(G);
    const hv = new Int16Array(G);
    const hfv = new Int32Array(G);
    const hf2v = new Int32Array(G);
    const hz = new Float64Array(G + 1);
    const inv2 = new Float64Array(G);
    for (let i = 1; i < G; i++) inv2[i] = 0.5 / i;
    const sqrtLut = new Float32Array(100 * 100 + 1);
    for (let i = 0; i < sqrtLut.length; i++) sqrtLut[i] = Math.sqrt(i) - 0.5;
    const sdf0 = new Float32Array(G);
    const sdf1 = new Float32Array(G);
    const localPool = [];                         // recycled ArrayBuffers kept after flat tiles

    function horizWater(rowOff, dst, q0, q1, maxDA, maxDA2, maxVal) {
      let k = -1;
      let hasWater = false;
      let hasLand = false;
      const last = q1 - 1;
      for (let q = q0; q < q1; q++) {
        const c = colDist[rowOff + q];
        if (c < 0) {
          hasLand = true;
          // Interior land pixels between two land neighbours never win the lower envelope for water.
          if (q > q0 && q < last && colDist[rowOff + q - 1] < 0 && colDist[rowOff + q + 1] < 0) continue;
          const q2 = q * q;
          while (k >= 0) {
            const s = (q2 - hf2v[k]) * inv2[q - hv[k]];
            if (s > hz[k]) { k++; hv[k] = q; hfv[k] = 0; hf2v[k] = q2; hz[k] = s; hz[k + 1] = 1e9; break; }
            k--;
          }
          if (k < 0) { k = 0; hv[0] = q; hfv[0] = 0; hf2v[0] = q2; hz[0] = -1e9; hz[1] = 1e9; }
        } else {
          hasWater = true;
          if (c >= maxDA) continue;
          const f = c * c;
          const fq2 = f + q * q;
          while (k >= 0) {
            const s = (fq2 - hf2v[k]) * inv2[q - hv[k]];
            if (s > hz[k]) { k++; hv[k] = q; hfv[k] = f; hf2v[k] = fq2; hz[k] = s; hz[k + 1] = 1e9; break; }
            k--;
          }
          if (k < 0) { k = 0; hv[0] = q; hfv[0] = f; hf2v[0] = fq2; hz[0] = -1e9; hz[1] = 1e9; }
        }
      }
      if (hasWater) {
        if (k < 0) {
          for (let q = XMIN; q < XMAX; q++) if (colDist[rowOff + q] > 0) dst[q] = maxVal;
        } else if (k === 0) {
          const v0 = hv[0], f0 = hfv[0];
          for (let q = XMIN; q < XMAX; q++) {
            if (colDist[rowOff + q] > 0) {
              const dq = q - v0;
              const d2 = dq * dq + f0;
              dst[q] = d2 < maxDA2 ? sqrtLut[d2] : maxVal;
            }
          }
        } else {
          let p = 0;
          for (let q = XMIN; q < XMAX; q++) {
            if (colDist[rowOff + q] > 0) {
              while (hz[p + 1] < q) p++;
              const dq = q - hv[p];
              const d2 = dq * dq + hfv[p];
              dst[q] = d2 < maxDA2 ? sqrtLut[d2] : maxVal;
            }
          }
        }
      }
      return hasLand;
    }

    function horizLand(rowOff, dst, q0, q1) {
      const maxDB = MAXDB, maxDB2 = maxDB * maxDB, minVal = -(maxDB - 0.5);
      let k = -1;
      const last = q1 - 1;
      for (let q = q0; q < q1; q++) {
        const c = colDist[rowOff + q];
        if (c > 0) {
          if (q > q0 && q < last && colDist[rowOff + q - 1] > 0 && colDist[rowOff + q + 1] > 0) continue;
          const q2 = q * q;
          while (k >= 0) {
            const s = (q2 - hf2v[k]) * inv2[q - hv[k]];
            if (s > hz[k]) { k++; hv[k] = q; hfv[k] = 0; hf2v[k] = q2; hz[k] = s; hz[k + 1] = 1e9; break; }
            k--;
          }
          if (k < 0) { k = 0; hv[0] = q; hfv[0] = 0; hf2v[0] = q2; hz[0] = -1e9; hz[1] = 1e9; }
        } else {
          if (c <= -maxDB) continue;
          const f = c * c;
          const fq2 = f + q * q;
          while (k >= 0) {
            const s = (fq2 - hf2v[k]) * inv2[q - hv[k]];
            if (s > hz[k]) { k++; hv[k] = q; hfv[k] = f; hf2v[k] = fq2; hz[k] = s; hz[k + 1] = 1e9; break; }
            k--;
          }
          if (k < 0) { k = 0; hv[0] = q; hfv[0] = f; hf2v[0] = fq2; hz[0] = -1e9; hz[1] = 1e9; }
        }
      }
      if (k < 0) {
        for (let q = XMIN; q < XMAX; q++) if (colDist[rowOff + q] < 0) dst[q] = minVal;
      } else if (k === 0) {
        const v0 = hv[0], f0 = hfv[0];
        for (let q = XMIN; q < XMAX; q++) {
          if (colDist[rowOff + q] < 0) {
            const dq = q - v0;
            const d2 = dq * dq + f0;
            dst[q] = d2 < maxDB2 ? -sqrtLut[d2] : minVal;
          }
        }
      } else {
        let p = 0;
        for (let q = XMIN; q < XMAX; q++) {
          if (colDist[rowOff + q] < 0) {
            while (hz[p + 1] < q) p++;
            const dq = q - hv[p];
            const d2 = dq * dq + hfv[p];
            dst[q] = d2 < maxDB2 ? -sqrtLut[d2] : minVal;
          }
        }
      }
    }

    function computeRow(y, dst, kind, qA0, qA1, qB0, qB1, maxDA, maxDA2, maxValA) {
      if (kind === 1) { dst.fill(maxValA, XMIN, XMAX); return; }
      if (kind === -1) { dst.fill(-(MAXDB - 0.5), XMIN, XMAX); return; }
      const rowOff = y * G;
      if (horizWater(rowOff, dst, qA0, qA1, maxDA, maxDA2, maxValA)) {
        horizLand(rowOff, dst, qB0, qB1);
      }
    }

    // Synchronous vertical/horizontal helpers kept outside async job() for fast TurboFan JIT.
    function forwardScanF1(ww, yStart, yEnd, maxDA) {
      let anyLand = false, anyWater = false;
      let prevKind = 0;
      for (let j = yStart; j < yEnd; j++) {
        const curOff = j * G;
        const prevOff = curOff - G;
        const j0 = 1 + ((j + 1) >> 1);
        const odd = j & 1;
        const w0 = odd ? 3 : 1;
        const w1 = odd ? 1 : 3;
        const r0k = winRow[j0], r1k = winRow[j0 + 1];
        if (r0k === 0 && r1k === 0) {
          anyWater = true;
          if (j === yStart || prevKind === 1) {
            colDist.fill(maxDA, curOff, curOff + G);
            prevKind = 1;
          } else {
            let allMax = true;
            for (let i = 0; i < G; i++) {
              const pv = colDist[prevOff + i];
              const nv = pv < 0 ? 1 : (pv < maxDA ? pv + 1 : maxDA);
              colDist[curOff + i] = nv;
              if (nv !== maxDA) allMax = false;
            }
            prevKind = allMax ? 1 : 0;
          }
          rowKind[j] = prevKind;
          continue;
        }
        if (r0k === 1 && r1k === 1) {
          anyLand = true;
          if (j === yStart || prevKind === -1) {
            colDist.fill(-MAXDB, curOff, curOff + G);
            prevKind = -1;
          } else {
            let allMin = true;
            for (let i = 0; i < G; i++) {
              const pv = colDist[prevOff + i];
              const nv = pv > 0 ? -1 : (pv > -MAXDB ? pv - 1 : -MAXDB);
              colDist[curOff + i] = nv;
              if (nv !== -MAXDB) allMin = false;
            }
            prevKind = allMin ? -1 : 0;
          }
          rowKind[j] = prevKind;
          continue;
        }
        const base0 = j0 * ww, base1 = base0 + ww;
        for (let i = 1; i <= 354; i++) blend[i] = w0 * winU8[base0 + i] + w1 * winU8[base1 + i];
        let allMax = true, allMin = true;
        if (j === yStart) {
          for (let u = 0; u < 352; u++) {
            const b1 = blend[u + 1], b2 = blend[u + 2], b3 = blend[u + 3];
            const q = curOff + (u << 1);
            if (b1 + 3 * b2 >= 2040) { colDist[q] = -MAXDB; anyLand = true; allMax = false; }
            else { colDist[q] = maxDA; anyWater = true; allMin = false; }
            if (3 * b2 + b3 >= 2040) { colDist[q + 1] = -MAXDB; anyLand = true; allMax = false; }
            else { colDist[q + 1] = maxDA; anyWater = true; allMin = false; }
          }
        } else {
          for (let u = 0; u < 352; u++) {
            const b1 = blend[u + 1], b2 = blend[u + 2], b3 = blend[u + 3];
            const i = u << 1;
            let pv = colDist[prevOff + i], nv;
            if (b1 + 3 * b2 >= 2040) { nv = pv > 0 ? -1 : (pv > -MAXDB ? pv - 1 : -MAXDB); anyLand = true; }
            else { nv = pv < 0 ? 1 : (pv < maxDA ? pv + 1 : maxDA); anyWater = true; }
            colDist[curOff + i] = nv;
            if (nv !== maxDA) allMax = false;
            if (nv !== -MAXDB) allMin = false;
            pv = colDist[prevOff + i + 1];
            if (3 * b2 + b3 >= 2040) { nv = pv > 0 ? -1 : (pv > -MAXDB ? pv - 1 : -MAXDB); anyLand = true; }
            else { nv = pv < 0 ? 1 : (pv < maxDA ? pv + 1 : maxDA); anyWater = true; }
            colDist[curOff + i + 1] = nv;
            if (nv !== maxDA) allMax = false;
            if (nv !== -MAXDB) allMin = false;
          }
        }
        prevKind = allMax ? 1 : allMin ? -1 : 0;
        rowKind[j] = prevKind;
      }
      return !anyLand ? 1 : !anyWater ? -1 : 0;
    }

    function forwardScanFn(f, gx0, gy0, mx0, my0, ww, wh, yStart, yEnd, maxDA) {
      const invF = 1 / f;
      for (let i = 0; i < G; i++) {
        const mx = (gx0 + (i + 0.5) * 0.5) * invF - 0.5 - mx0;
        const i0 = Math.max(0, Math.min(ww - 2, Math.floor(mx)));
        i0Lut[i] = i0;
        fxLut[i] = Math.max(0, Math.min(1, mx - i0));
      }
      let anyLand = false, anyWater = false;
      let prevKind = 0;
      for (let j = yStart; j < yEnd; j++) {
        const curOff = j * G;
        const prevOff = curOff - G;
        const my = (gy0 + (j + 0.5) * 0.5) * invF - 0.5 - my0;
        const j0 = Math.max(0, Math.min(wh - 2, Math.floor(my)));
        const fy = Math.max(0, Math.min(1, my - j0));
        const r0k = winRow[j0], r1k = winRow[j0 + 1];
        if (r0k === 0 && r1k === 0) {
          anyWater = true;
          if (j === yStart || prevKind === 1) {
            colDist.fill(maxDA, curOff, curOff + G);
            prevKind = 1;
          } else {
            let allMax = true;
            for (let i = 0; i < G; i++) {
              const pv = colDist[prevOff + i];
              const nv = pv < 0 ? 1 : (pv < maxDA ? pv + 1 : maxDA);
              colDist[curOff + i] = nv;
              if (nv !== maxDA) allMax = false;
            }
            prevKind = allMax ? 1 : 0;
          }
          rowKind[j] = prevKind;
          continue;
        }
        if (r0k === 1 && r1k === 1) {
          anyLand = true;
          if (j === yStart || prevKind === -1) {
            colDist.fill(-MAXDB, curOff, curOff + G);
            prevKind = -1;
          } else {
            let allMin = true;
            for (let i = 0; i < G; i++) {
              const pv = colDist[prevOff + i];
              const nv = pv > 0 ? -1 : (pv > -MAXDB ? pv - 1 : -MAXDB);
              colDist[curOff + i] = nv;
              if (nv !== -MAXDB) allMin = false;
            }
            prevKind = allMin ? -1 : 0;
          }
          rowKind[j] = prevKind;
          continue;
        }
        const ofy = 1 - fy;
        const base0 = j0 * ww, base1 = base0 + ww;
        for (let i = 0; i < ww; i++) blendF[i] = winU8[base0 + i] * ofy + winU8[base1 + i] * fy;
        let allMax = true, allMin = true;
        if (j === yStart) {
          for (let i = 0; i < G; i++) {
            const i0 = i0Lut[i];
            const val = blendF[i0] + (blendF[i0 + 1] - blendF[i0]) * fxLut[i];
            if (val >= 127.5) { colDist[curOff + i] = -MAXDB; anyLand = true; allMax = false; }
            else { colDist[curOff + i] = maxDA; anyWater = true; allMin = false; }
          }
        } else {
          for (let i = 0; i < G; i++) {
            const i0 = i0Lut[i];
            const val = blendF[i0] + (blendF[i0 + 1] - blendF[i0]) * fxLut[i];
            const pv = colDist[prevOff + i];
            let nv;
            if (val >= 127.5) { nv = pv > 0 ? -1 : (pv > -MAXDB ? pv - 1 : -MAXDB); anyLand = true; }
            else { nv = pv < 0 ? 1 : (pv < maxDA ? pv + 1 : maxDA); anyWater = true; }
            colDist[curOff + i] = nv;
            if (nv !== maxDA) allMax = false;
            if (nv !== -MAXDB) allMin = false;
          }
        }
        prevKind = allMax ? 1 : allMin ? -1 : 0;
        rowKind[j] = prevKind;
      }
      return !anyLand ? 1 : !anyWater ? -1 : 0;
    }

    function backwardScan(yEnd, maxDA) {
      let nextKind = rowKind[yEnd - 1];
      let outAllPos = true, outAllNeg = true;
      for (let j = yEnd - 2; j >= YMIN; j--) {
        const fk = rowKind[j];
        let rk = 0;
        if (fk === 1 && nextKind === 1) rk = 1;
        else if (fk === -1 && nextKind === -1) rk = -1;
        else {
          const curOff = j * G, nextOff = curOff + G;
          let allMax = true, allMin = true;
          for (let i = 0; i < G; i++) {
            let cv = colDist[curOff + i];
            const nv = colDist[nextOff + i];
            if (cv > 0) {
              if (nv < 0) cv = 1;
              else if (nv + 1 < cv) cv = nv + 1;
              colDist[curOff + i] = cv;
              if (cv !== maxDA) allMax = false;
              allMin = false;
            } else {
              if (nv > 0) cv = -1;
              else if (nv - 1 > cv) cv = nv - 1;
              colDist[curOff + i] = cv;
              if (cv !== -MAXDB) allMin = false;
              allMax = false;
            }
          }
          rk = allMax ? 1 : allMin ? -1 : 0;
        }
        rowKind[j] = rk;
        nextKind = rk;
        if (j < YMAX) {
          if (rk !== 1) outAllPos = false;
          if (rk !== -1) outAllNeg = false;
        }
      }
      return outAllPos ? 1 : outAllNeg ? -1 : 0;
    }

    function writeOutput(L, maxDA, waterFlat) {
      const ab = localPool.length ? localPool.pop() : new ArrayBuffer(TEX * TEX * 2);
      const outU16 = new Uint16Array(ab);
      const outF16 = hasF16 ? new Float16Array(ab) : null;
      const maxDA2 = maxDA * maxDA;
      const maxValA = maxDA - 0.5;
      // Fill uniform rows with the exact clamped value so fwidth(sd) stays continuous across rows.
      const posVal = POS_VAL_BY_L[L] || PAD;
      const halfPosL = HALF_POS_BY_L[L] || HALF_POS;
      const qA0 = XMIN > maxDA ? XMIN - maxDA : 0;
      const qA1 = XMAX + maxDA < G ? XMAX + maxDA : G;
      const qB0 = XMIN - MAXDB;
      const qB1 = XMAX + MAXDB;
      let minD = 1e9, maxD = -1e9;
      for (let j = 0; j < TEX; j++) {
        const y0 = YMIN + (j << 1), y1 = y0 + 1;
        const k0 = rowKind[y0], k1 = rowKind[y1];
        const oOff = j * TEX;
        if (k0 === 1 && k1 === 1) {
          outU16.fill(halfPosL, oOff, oOff + TEX);
          if (posVal < minD) minD = posVal;
          if (posVal > maxD) maxD = posVal;
          continue;
        }
        if (k0 === -1 && k1 === -1) {
          outU16.fill(HALF_NEG_B, oOff, oOff + TEX);
          if (NEG_VAL_B < minD) minD = NEG_VAL_B;
          if (NEG_VAL_B > maxD) maxD = NEG_VAL_B;
          continue;
        }
        computeRow(y0, sdf0, k0, qA0, qA1, qB0, qB1, maxDA, maxDA2, maxValA);
        computeRow(y1, sdf1, k1, qA0, qA1, qB0, qB1, maxDA, maxDA2, maxValA);
        if (hasF16) {
          for (let i = 0; i < TEX; i++) {
            const bx = XMIN + (i << 1);
            let d = (sdf0[bx] + sdf0[bx + 1] + sdf1[bx] + sdf1[bx + 1]) * 0.125;
            if (d > PAD) d = PAD; else if (d < -PAD) d = -PAD;
            outF16[oOff + i] = d;
            if (d < minD) minD = d;
            if (d > maxD) maxD = d;
          }
        } else {
          for (let i = 0; i < TEX; i++) {
            const bx = XMIN + (i << 1);
            let d = (sdf0[bx] + sdf0[bx + 1] + sdf1[bx] + sdf1[bx + 1]) * 0.125;
            if (d >= PAD) { d = PAD; outU16[oOff + i] = HALF_POS; }
            else if (d <= -PAD) { d = -PAD; outU16[oOff + i] = HALF_NEG; }
            else outU16[oOff + i] = half(d);
            if (d < minD) minD = d;
            if (d > maxD) maxD = d;
          }
        }
      }
      // If every texel lies past the shader's visible reach, report flat and skip the GPU texture.
      if (minD >= waterFlat) { if (localPool.length < 4) localPool.push(ab); return { flat: 1 }; }
      if (maxD <= LAND_FLAT) { if (localPool.length < 4) localPool.push(ab); return { flat: -1 }; }
      return { out: outU16, flat: 0 };
    }

    async function job(msg) {
      const { L, x, y, Lm, tiles, reqMasks } = msg;
      if (msg.recycle) {
        if (localPool.length < 4) localPool.push(msg.recycle);
      }

      // Update the mask LRU synchronously in message order so it stays locked with the main-thread shadow.
      const toDecode = [];
      for (let i = 0; i < reqMasks.length; i++) {
        const rm = reqMasks[i];
        if (rm.b64 !== null) {
          if (masks.has(rm.k)) masks.delete(rm.k);
          masks.set(rm.k, null);
          if (masks.size > MASK_CAP) masks.delete(masks.keys().next().value);
          toDecode.push(rm);
        } else {
          if (!masks.has(rm.k)) return { miss: rm.k };
          const v = masks.get(rm.k);
          masks.delete(rm.k);
          masks.set(rm.k, v);
        }
      }
      if (toDecode.length) {
        const entries = await Promise.all(toDecode.map((rm) => decodePng(rm.b64)));
        for (let i = 0; i < toDecode.length; i++) {
          if (masks.has(toDecode[i].k)) masks.set(toDecode[i].k, entries[i]);
        }
      }

      const shift = L - Lm;
      const f = 1 << shift;
      const nm = 1 << Lm;
      const nmask = nm - 1;
      const gx0 = x * CORE - PAD;
      const gy0 = y * CORE - PAD;
      const mx0 = Math.floor(gx0 / f) - 2;
      const my0 = Math.floor(gy0 / f) - 2;
      const mx1 = Math.ceil((gx0 + CORE + 2 * PAD) / f) + 2;
      const my1 = Math.ceil((gy0 + CORE + 2 * PAD) / f) + 2;
      const ww = mx1 - mx0;
      const wh = my1 - my0;

      // Resolve decoded mask references onto the small tile list (at most 9 entries).
      for (let i = 0; i < tiles.length; i++) {
        const t = tiles[i];
        t.dec = t.state === 2 ? masks.get(t.mk) || null : null;
      }
      const tx0 = Math.floor(mx0 / 256), tx1 = Math.floor((mx1 - 1) / 256);
      const ty0 = Math.floor(my0 / 256), ty1 = Math.floor((my1 - 1) / 256);

      // Copy intersecting rectangles directly into the reusable coverage window.
      let allWin0 = true, allWin1 = true;
      for (let ty = ty0; ty <= ty1; ty++) {
        const ry0 = my0 > (ty << 8) ? my0 : (ty << 8);
        const ry1 = my1 < ((ty + 1) << 8) ? my1 : ((ty + 1) << 8);
        const rh = ry1 - ry0;
        const jStart = ry0 - my0;
        if (ty < 0) {
          winU8.fill(0, jStart * ww, (jStart + rh) * ww);
          winRow.fill(0, jStart, jStart + rh);
          allWin1 = false;
          continue;
        }
        if (ty >= nm) {
          winU8.fill(255, jStart * ww, (jStart + rh) * ww);
          winRow.fill(1, jStart, jStart + rh);
          allWin0 = false;
          continue;
        }
        winRow.fill(3, jStart, jStart + rh);
        for (let tx = tx0; tx <= tx1; tx++) {
          const rx0 = mx0 > (tx << 8) ? mx0 : (tx << 8);
          const rx1 = mx1 < ((tx + 1) << 8) ? mx1 : ((tx + 1) << 8);
          const cw = rx1 - rx0;
          const iStart = rx0 - mx0;
          const wtx = tx & nmask;
          let t = null;
          for (let i = 0; i < tiles.length; i++) {
            if (tiles[i].tx === wtx && tiles[i].ty === ty) { t = tiles[i]; break; }
          }
          const st = t ? t.state : 0;
          if (st === 0 || (st === 2 && !t.dec)) {
            allWin1 = false;
            for (let r = 0; r < rh; r++) {
              const jr = jStart + r;
              const off = jr * ww + iStart;
              winU8.fill(0, off, off + cw);
              const wr = winRow[jr];
              winRow[jr] = wr === 3 || wr === 0 ? 0 : 2;
            }
          } else if (st === 1) {
            allWin0 = false;
            for (let r = 0; r < rh; r++) {
              const jr = jStart + r;
              const off = jr * ww + iStart;
              winU8.fill(255, off, off + cw);
              const wr = winRow[jr];
              winRow[jr] = wr === 3 || wr === 1 ? 1 : 2;
            }
          } else {
            const src = t.dec.data;
            const srows = t.dec.rows;
            const sx = rx0 - (tx << 8);
            const sy0 = ry0 - (ty << 8);
            for (let r = 0; r < rh; r++) {
              const sy = sy0 + r;
              const rf = srows[sy];
              const jr = jStart + r;
              const off = jr * ww + iStart;
              let flag;
              if (rf === 0) { winU8.fill(0, off, off + cw); flag = 0; allWin1 = false; }
              else if (rf === 1) { winU8.fill(255, off, off + cw); flag = 1; allWin0 = false; }
              else {
                const so = (sy << 8) + sx;
                winU8.set(src.subarray(so, so + cw), off);
                flag = 2; allWin0 = false; allWin1 = false;
              }
              const wr = winRow[jr];
              winRow[jr] = wr === 3 || wr === flag ? flag : 2;
            }
          }
        }
      }
      if (allWin0) return { flat: 1 };
      if (allWin1) return { flat: -1 };

      const maxDA = MAXDA_BY_L[L] || 99;
      const waterFlat = WATER_FLAT[L] || 47;
      const rMax = maxDA > MAXDB ? maxDA : MAXDB;
      const yStart = YMIN > rMax ? YMIN - rMax : 0;
      const yEnd = YMAX + rMax < G ? YMAX + rMax : G;

      const fFlat = f === 1
        ? forwardScanF1(ww, yStart, yEnd, maxDA)
        : forwardScanFn(f, gx0, gy0, mx0, my0, ww, wh, yStart, yEnd, maxDA);
      if (fFlat) return { flat: fFlat };
      const bFlat = backwardScan(yEnd, maxDA);
      if (bFlat) return { flat: bFlat };
      return writeOutput(L, maxDA, waterFlat);
    }

    self.onmessage = async (e) => {
      const msg = e.data;
      try {
        const r = await job(msg);
        if (r.miss) {
          self.postMessage({ id: msg.id, key: msg.key, miss: r.miss });
        } else if (r.flat) {
          self.postMessage({ id: msg.id, key: msg.key, flat: r.flat });
        } else {
          self.postMessage({ id: msg.id, key: msg.key, out: r.out, flat: 0 }, [r.out.buffer]);
        }
      } catch (err) {
        // Drop any placeholder entries written for this message on decode failure.
        if (msg && msg.reqMasks) {
          for (let i = 0; i < msg.reqMasks.length; i++) {
            if (msg.reqMasks[i].b64 !== null && masks.get(msg.reqMasks[i].k) === null) masks.delete(msg.reqMasks[i].k);
          }
        }
        self.postMessage({ id: msg.id, key: msg.key, error: String((err && err.message) || err) });
      }
    };
  }

  /* ------------------------------------------------------------------ main side */
  function decodeStates() {
    const out = [];
    const hasFromB64 = typeof Uint8Array.fromBase64 === "function";
    for (let z = 0; z <= INDEX.lmax; z++) {
      const n = 1 << z;
      const a = new Uint8Array(n * n);
      if (hasFromB64) {
        const bytes = Uint8Array.fromBase64(INDEX.states[z]);
        for (let i = 0; i < a.length; i++) a[i] = (bytes[i >> 2] >> ((i & 3) * 2)) & 3;
      } else {
        const bin = atob(INDEX.states[z]);
        for (let i = 0; i < a.length; i++) a[i] = (bin.charCodeAt(i >> 2) >> ((i & 3) * 2)) & 3;
      }
      out.push(a);
    }
    return out;
  }

  function create(gl, opts) {
    opts = opts || {};
    const LMAX = INDEX.lmax;
    const states = decodeStates();
    const packSet = new Set(INDEX.packs);
    const packs = new Map();         // key -> {tiles} or "loading"
    const packWaiters = new Map();   // key -> [tile]
    const base = opts.base || "data/coast/";
    const onChange = opts.onChange || (() => {});
    let errors = 0;
    function coastError() {
      if (++errors === 1 && opts.onError) opts.onError();
    }

    let packsLoading = 0;
    let waitingPackCount = 0;
    let seenPlan = false;

    // The printed voyage inset reads the same local masks as the large map.
    // Share in-flight packs without enqueueing extra GPU tiles.
    const insetWaiters = new Map();
    async function insetMask(z, x, y) {
      const n = 1 << z;
      x = ((x % n) + n) % n;
      const state = stateOf(z, x, y);
      if (state !== 2) return state;
      const key = packKey(z, x, y);
      ensurePack(key);
      if (packs.get(key) === "loading") {
        await new Promise(resolve => {
          if (!insetWaiters.has(key)) insetWaiters.set(key, []);
          insetWaiters.get(key).push(resolve);
        });
      }
      const png = packs.get(key)[x + "," + y];
      if (!png) throw new Error("Coastal mask unavailable");
      const image = new Image();
      image.src = "data:image/png;base64," + png;
      await image.decode();
      return image;
    }

    window.WA_COAST_PACK = function (key, body) {
      if (packs.get(key) === "loading") packsLoading = Math.max(0, packsLoading - 1);
      packs.set(key, body || {});
      const waiting = insetWaiters.get(key);
      if (waiting) {
        insetWaiters.delete(key);
        for (const resolve of waiting) resolve();
      }
      const ws = packWaiters.get(key);
      if (!ws) return;
      packWaiters.delete(key);
      let queuedAny = false;
      for (let i = 0; i < ws.length; i++) {
        const t = ws[i];
        t.packsLeft--;
        if (t.packsLeft === 0 && t.state === "waitpack") {
          waitingPackCount--;
          if (!isWanted(t)) {
            t.state = "dead";
            tiles.delete(t.key);
            continue;
          }
          t.state = "queued";
          t.inQueue = true;
          readyQueue.push(t);
          queuedAny = true;
        }
      }
      if (queuedAny) pump();
    };

    function packKey(z, x, y) {
      const s = Math.max(0, Math.min(INDEX.packShift, z));
      return z + "_" + (x >> s) + "_" + (y >> s);
    }

    function ensurePack(key) {
      const p = packs.get(key);
      if (p === "loading") return;
      if (p) return;
      if (!packSet.has(key)) { packs.set(key, {}); return; }
      packs.set(key, "loading");
      packsLoading++;
      const s = document.createElement("script");
      window.WAData(s, base + "p" + key + ".js");
      s.async = true;
      s.onerror = () => {
        s.remove();
        coastError();
        if (packs.get(key) === "loading") window.WA_COAST_PACK(key, {});
      };
      s.onload = () => s.remove();
      document.head.appendChild(s);
    }

    function stateOf(z, x, y) {
      const n = 1 << z;
      if (y < 0) return 0;
      if (y >= n) return 1;
      x = ((x % n) + n) % n;
      return states[z][y * n + x];
    }

    /* which mask tiles of level Lm a distance tile (L, x, y) reads, and whether it is flat */
    function needs(L, x, y) {
      const Lm = Math.min(L, LMAX);
      const f = 1 << (L - Lm);
      const gx0 = x * CORE - PAD, gy0 = y * CORE - PAD;
      const tx0 = Math.floor((gx0 / f - 2) / 256), tx1 = Math.floor(((gx0 + CORE + 2 * PAD) / f + 2) / 256);
      const ty0 = Math.floor((gy0 / f - 2) / 256), ty1 = Math.floor(((gy0 + CORE + 2 * PAD) / f + 2) / 256);
      const list = [];
      const n = 1 << Lm;
      const nmask = n - 1;
      let sum = 0, mixed = false;
      for (let ty = ty0; ty <= ty1; ty++) {
        for (let tx = tx0; tx <= tx1; tx++) {
          const wtx = tx & nmask;
          const st = ty < 0 ? 0 : ty >= n ? 1 : states[Lm][ty * n + wtx];
          if (st === 2) mixed = true;
          else if (st === 1) sum++;
          list.push({ tx: wtx, ty, state: st, mk: st === 2 ? Lm + "/" + wtx + "/" + ty : null, pk: st === 2 ? packKey(Lm, wtx, ty) : null });
        }
      }
      const flat = mixed ? 0 : sum === 0 ? 1 : sum === list.length ? -1 : 0;
      return { Lm, list, flat };
    }

    /* ---- workers ---- */
    const src = "(" + workerMain.toString() + ")()";
    const url = URL.createObjectURL(new Blob([src], { type: "text/javascript" }));
    const nWorkers = Math.max(2, Math.min(opts.workers || 6, (navigator.hardwareConcurrency || 4) - 1));
    const MAX_BUSY = 1;
    const workers = [];
    for (let i = 0; i < nWorkers; i++) {
      const w = new Worker(url);
      w.id = i;
      w.busy = 0;
      w.knownMasks = new Map();       // shadow of worker's decoded mask LRU (key -> 1)
      w.lastSent = new Map();         // jobId -> [maskKeys sent with b64]
      w.onmessage = (e) => onResult(w, e.data);
      workers.push(w);
    }

    /* ---- WebGL texture pool & upload queue ---- */
    const TEX_CAP = opts.cap || 640;
    const FLAT_CAP = 4096;
    const POOL_MAX = Math.min(TEX_CAP, 160);
    const UPLOAD_BUDGET = 24;
    const UPLOAD_MS = 1.8;
    const texPool = [];               // FIFO [{tex, frame}] with 2-frame quarantine before reuse
    const bufPool = [];               // recycled ArrayBuffers (TEX * TEX * 2 bytes)
    const pendingUploads = [];
    let texCount = 0;
    let flatCount = 0;

    function acquireTex() {
      if (texPool.length && frame - texPool[0].frame >= 2) return texPool.shift().tex;
      const tex = gl.createTexture();
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texStorage2D(gl.TEXTURE_2D, 1, gl.R16F, TEX, TEX);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      return tex;
    }

    function releaseTex(tex) {
      if (texPool.length < POOL_MAX) texPool.push({ tex, frame });
      else gl.deleteTexture(tex);
    }

    function uploadPrio(t) {
      if (t.visFrame === frame) return t.prio;
      if (t.L <= RESIDENT_MAX) return 1000 + t.L * 100 + t.prio;
      if (t.visFrame === frame - 1) return 2000 + t.prio;
      return 3000 + t.prio;
    }

    function drainUploads(budget, msBudget) {
      if (!pendingUploads.length) return;
      // Sort descending so pop() picks the highest-priority tile first.
      if (pendingUploads.length > 1) pendingUploads.sort((a, b) => uploadPrio(b) - uploadPrio(a));
      const t0 = performance.now();
      let done = 0;
      let bound = false;
      const now = t0;
      const limitMs = msBudget || UPLOAD_MS;
      while (pendingUploads.length && done < budget) {
        if (done >= 4 && performance.now() - t0 > limitMs) break;
        const t = pendingUploads.pop();
        t.inUpload = false;
        const buf = t.buf;
        t.buf = null;
        if (!buf || t.state !== "upload") {
          if (buf && bufPool.length < 32) bufPool.push(buf.buffer);
          continue;
        }
        // Drop stale off-screen buffers if the cache is already full.
        if (t.L > RESIDENT_MAX && t.visFrame < frame - 2 && t.kind !== 2 && texCount >= TEX_CAP) {
          t.state = "dead";
          tiles.delete(t.key);
          if (bufPool.length < 32) bufPool.push(buf.buffer);
          continue;
        }
        if (!bound) {
          gl.activeTexture(gl.TEXTURE0);
          gl.pixelStorei(gl.UNPACK_ALIGNMENT, 2);
          bound = true;
        }
        const tex = acquireTex();
        gl.bindTexture(gl.TEXTURE_2D, tex);
        gl.texSubImage2D(gl.TEXTURE_2D, 0, 0, 0, TEX, TEX, gl.RED, gl.HALF_FLOAT, buf);
        if (bufPool.length < 32) bufPool.push(buf.buffer);
        t.tex = tex;
        t.nd = null;
        t.state = "ready";
        t.born = now;
        texCount++;
        done++;
      }
      if (bound) gl.pixelStorei(gl.UNPACK_ALIGNMENT, 4);
    }

    /* ---- tiles & scheduling ---- */
    const tiles = new Map();          // "L/x/y" -> tile
    const readyQueue = [];            // tiles whose packs are loaded, waiting for a worker
    let jobId = 0, frame = 0, inFlight = 0, prefetchInFlight = 0;

    // Velocity estimate for pan/zoom prefetching
    let prevCx = NaN, prevCy = NaN, prevZ = NaN, prevT = 0;
    let vx = 0, vy = 0, vz = 0;
    let movingFast = false;
    let idlePrefetchKey = "";
    let warmedLow = false;
    let warmedL3 = false;

    // Metrics
    let lastFallback = 0, lastVisibleTotal = 0, lastVisiblePending = 0, lastVisibleUploads = 0;
    let settleStart = 0, lastSettleMs = 0, evictions = 0, cacheHits = 0;
    let maskHits = 0, maskMisses = 0;
    const visCells = [];
    const waterCells = [];            // reused: open-water cells of the last plan (first waterN)

    function keyOf(L, x, y) { return L + "/" + x + "/" + y; }

    function isWanted(t) {
      if (t.L <= RESIDENT_MAX) return true;
      if (t.visFrame >= frame - 1) return true;
      if (t.kind === 2 && frame - t.used <= (movingFast ? 3 : 16)) return true;
      return false;
    }

    function request(L, x, y, prio, kind) {
      const k = keyOf(L, x, y);
      let t = tiles.get(k);
      if (t) {
        t.used = frame;
        if (kind === 0) {
          if (t.visFrame !== frame) { t.visFrame = frame; t.prio = prio; t.kind = 0; }
          else if (prio < t.prio) t.prio = prio;
        } else if (kind === 1) {
          if (t.visFrame !== frame) { t.kind = 1; if (prio < t.prio) t.prio = prio; }
        } else if (t.visFrame !== frame && t.kind === 2 && prio < t.prio) {
          t.prio = prio;
        }
        return t;
      }
      const nd = needs(L, x, y);
      if (nd.flat !== 0) {
        t = { L, x, y, key: k, used: frame, visFrame: kind === 0 ? frame : -1, prio, kind, flat: nd.flat, tex: null, buf: null, state: "ready", born: 0, nd: null, packsLeft: 0, inQueue: false, inUpload: false };
        tiles.set(k, t);
        flatCount++;
        return t;
      }
      // Deduplicate missing packs required by this tile.
      const missing = [];
      let newPacks = 0;
      for (let i = 0; i < nd.list.length; i++) {
        const m = nd.list[i];
        if (m.state !== 2) continue;
        const pk = m.pk;
        let p = packs.get(pk);
        if (!p) {
          if (!packSet.has(pk)) { packs.set(pk, {}); continue; }
          if (missing.indexOf(pk) < 0) { missing.push(pk); newPacks++; }
        } else if (p === "loading") {
          if (missing.indexOf(pk) < 0) missing.push(pk);
        }
      }
      if (kind === 2 && newPacks > 0 && packsLoading + newPacks > MAX_PREFETCH_PACKS) return null;
      t = {
        L, x, y, key: k, used: frame, visFrame: kind === 0 ? frame : -1,
        prio, kind, flat: 0, tex: null, buf: null,
        state: missing.length ? "waitpack" : "queued",
        born: 0, nd, packsLeft: missing.length, inQueue: false, inUpload: false,
      };
      tiles.set(k, t);
      if (missing.length) {
        waitingPackCount++;
        for (let i = 0; i < missing.length; i++) {
          const pk = missing[i];
          let ws = packWaiters.get(pk);
          if (!ws) { ws = []; packWaiters.set(pk, ws); }
          ws.push(t);
          ensurePack(pk);
        }
      } else {
        t.inQueue = true;
        readyQueue.push(t);
      }
      return t;
    }

    function queuePrio(t) {
      if (t.visFrame >= frame - 1) return t.prio;
      if (t.L <= RESIDENT_MAX) return 500 + t.L * 100 + t.prio;
      return 1000 + t.prio;
    }

    function pickWorker(t) {
      const nd = t.nd;
      const shift = t.L - nd.Lm;
      const bx = t.x >> (shift + 1), by = t.y >> (shift + 1);
      const pref = (((bx * 73856093) ^ (by * 19349663) ^ (t.L * 83492791)) >>> 0) % nWorkers;
      let best = null, bestScore = -1;
      for (let i = 0; i < nWorkers; i++) {
        const w = workers[i];
        if (w.busy >= MAX_BUSY) continue;
        let hits = 0;
        const km = w.knownMasks;
        for (let j = 0; j < nd.list.length; j++) {
          const m = nd.list[j];
          if (m.state === 2 && km.has(m.mk)) hits++;
        }
        const score = hits * 4 + (w.id === pref ? 1 : 0);
        if (score > bestScore) { bestScore = score; best = w; }
      }
      return best;
    }

    function dispatch(w, t) {
      const nd = t.nd;
      const km = w.knownMasks;
      const list = [];
      const reqMasks = [];
      const seenMk = new Set();
      const sentB64 = [];
      for (let i = 0; i < nd.list.length; i++) {
        const m = nd.list[i];
        if (m.state !== 2) {
          list.push({ tx: m.tx, ty: m.ty, state: m.state, mk: null });
          continue;
        }
        const p = packs.get(m.pk);
        const b64 = p && p !== "loading" ? p[m.tx + "," + m.ty] || null : null;
        if (!b64) {
          list.push({ tx: m.tx, ty: m.ty, state: 0, mk: null });
          continue;
        }
        list.push({ tx: m.tx, ty: m.ty, state: 2, mk: m.mk });
        if (!seenMk.has(m.mk)) {
          seenMk.add(m.mk);
          if (km.has(m.mk)) {
            km.delete(m.mk);
            km.set(m.mk, 1);
            reqMasks.push({ k: m.mk, b64: null });
            maskHits++;
          } else {
            km.set(m.mk, 1);
            if (km.size > MASK_CAP) km.delete(km.keys().next().value);
            reqMasks.push({ k: m.mk, b64 });
            sentB64.push(m.mk);
            maskMisses++;
          }
        }
      }
      t.state = "inflight";
      t.wasPrefetch = t.kind === 2 && t.visFrame < frame - 1;
      const id = ++jobId;
      if (sentB64.length) w.lastSent.set(id, sentB64);
      w.busy++;
      inFlight++;
      if (t.wasPrefetch) prefetchInFlight++;
      const rec = bufPool.length ? bufPool.pop() : null;
      const msg = { id, key: t.key, L: t.L, x: t.x, y: t.y, Lm: nd.Lm, tiles: list, reqMasks, recycle: rec };
      if (rec) w.postMessage(msg, [rec]);
      else w.postMessage(msg);
    }

    function pump() {
      if (!readyQueue.length) return;
      // Quick check: do we have any idle worker?
      let free = 0;
      for (let i = 0; i < nWorkers; i++) if (workers[i].busy < MAX_BUSY) free++;
      if (!free) return;
      // Drop stale tiles in place before sorting.
      let write = 0;
      for (let i = 0; i < readyQueue.length; i++) {
        const t = readyQueue[i];
        if (t.state !== "queued") continue;
        if (!isWanted(t)) {
          t.inQueue = false;
          t.state = "dead";
          tiles.delete(t.key);
          continue;
        }
        readyQueue[write++] = t;
      }
      readyQueue.length = write;
      if (!write) return;
      if (write > 1) readyQueue.sort((a, b) => queuePrio(b) - queuePrio(a));
      while (free > 0 && readyQueue.length) {
        const t = readyQueue.pop();
        t.inQueue = false;
        const w = pickWorker(t);
        if (!w) { t.inQueue = true; readyQueue.push(t); break; }
        dispatch(w, t);
        free--;
      }
    }

    function onResult(w, d) {
      w.busy--;
      inFlight--;
      const sent = w.lastSent.get(d.id);
      if (sent) w.lastSent.delete(d.id);
      const t = tiles.get(d.key);
      if (t && t.wasPrefetch) { prefetchInFlight = Math.max(0, prefetchInFlight - 1); t.wasPrefetch = false; }

      if (d.miss) {
        w.knownMasks.delete(d.miss);
        if (t && t.state === "inflight") {
          t.state = "queued";
          t.inQueue = true;
          readyQueue.push(t);
        }
        pump();
        return;
      }

      if (t && t.state === "inflight" && !d.error) {
        const important = t.visFrame >= frame - 1 || t.L <= RESIDENT_MAX;
        if (d.flat) {
          t.flat = d.flat;
          t.nd = null;
          t.state = "ready";
          t.born = performance.now();
          flatCount++;
          if (seenPlan && important) onChange();
        } else {
          t.buf = d.out;
          t.state = "upload";
          t.inUpload = true;
          pendingUploads.push(t);
          if (seenPlan) onChange();
        }
      } else {
        if (d.error && sent) {
          for (let i = 0; i < sent.length; i++) w.knownMasks.delete(sent[i]);
        }
        if (d.out && bufPool.length < 32) bufPool.push(d.out.buffer);
        if (t && t.state === "inflight") {
          // A damaged or unsupported mask must not trigger a decode every frame.
          // Keep its cached ancestor on screen and report the error once.
          t.state = "failed";
          t.nd = null;
          coastError();
          onChange();
        }
      }
      pump();
    }

    function evict() {
      if (texCount > TEX_CAP) {
        const list = [];
        for (const t of tiles.values()) {
          if (t.state === "ready" && t.tex && t.L > RESIDENT_MAX && frame - t.used >= 2) list.push(t);
        }
        list.sort((a, b) => a.used - b.used);
        for (let i = 0; i < list.length && texCount > TEX_CAP; i++) {
          const t = list[i];
          releaseTex(t.tex);
          t.tex = null;
          t.state = "dead";
          tiles.delete(t.key);
          texCount--;
          evictions++;
        }
      }
      if (flatCount > FLAT_CAP) {
        const list = [];
        for (const t of tiles.values()) {
          if (t.state === "ready" && !t.tex && t.L > RESIDENT_MAX && frame - t.used >= 4) list.push(t);
        }
        list.sort((a, b) => a.used - b.used);
        for (let i = 0; i < list.length && flatCount > FLAT_CAP; i++) {
          const t = list[i];
          t.state = "dead";
          tiles.delete(t.key);
          flatCount--;
        }
      }
    }

    function prefetchBox(L, x0, x1, y0, y1, cx, cy, basePrio, cap) {
      const n = 1 << L;
      const nmask = n - 1;
      const tx0 = Math.floor(x0 * n), tx1 = Math.floor(x1 * n - 1e-9);
      const ty0 = Math.max(0, Math.floor(y0 * n)), ty1 = Math.min(n - 1, Math.floor(y1 * n - 1e-9));
      const ccx = cx * n, ccy = cy * n;
      const cands = [];
      for (let ty = ty0; ty <= ty1; ty++) {
        for (let txw = tx0; txw <= tx1; txw++) {
          const tx = txw & nmask;
          const k = keyOf(L, tx, ty);
          const ex = tiles.get(k);
          if (ex) {
            if (ex.visFrame !== frame && ex.kind === 2) ex.used = frame;
            continue;
          }
          cands.push({ tx, ty, d: Math.hypot(txw + 0.5 - ccx, ty + 0.5 - ccy) });
        }
      }
      if (!cands.length) return;
      if (cands.length > 1) cands.sort((a, b) => a.d - b.d);
      let added = 0;
      for (let i = 0; i < cands.length && added < cap; i++) {
        const c = cands[i];
        const t = request(L, c.tx, c.ty, basePrio + c.d, 2);
        if (t && !t.flat) added++;
      }
    }

    // A flight has a known destination and path. Use the same low-priority,
    // pack-limited queue as panning. The next plan() pumps visible tiles first.
    function anticipate(v, width, height) {
      const L = Math.min(SDF_MAX, Math.floor(v.z + 1e-6));
      if (L <= RESIDENT_MAX) return;
      // Cover the first frame of the new level, even when its exact
      // threshold falls between two animation samples.
      const S = 256 * Math.pow(2, Math.max(L, v.z - 0.22));
      const hw = width / (2 * S), hh = height / (2 * S);
      prefetchBox(L, v.cx - hw, v.cx + hw, Math.max(0, v.cy - hh), Math.min(1, v.cy + hh),
        v.cx, v.cy, 700, 20);
    }

    /* Tiles to draw for a view: at level floor(z), each replaced by its nearest ready ancestor
       while it is being computed. Returns [{t (ready tile), cx, cy, cL (the cell drawn), wrap}] */
    function plan(view) {
      seenPlan = true;
      if (!view || view.W <= 0 || view.H <= 0) return { L: 0, items: [], water: waterCells, waterN: 0, pending: 0 };
      const now = performance.now();
      frame++;
      const z = view.z;
      const L = Math.max(0, Math.min(SDF_MAX, Math.floor(z + 1e-6)));
      const n = 1 << L;
      const nmask = n - 1;
      const S = 256 * Math.pow(2, z);            // css px per world unit

      // Update smoothed camera velocity; reset on pauses or instant jumps.
      if (prevT > 0) {
        const dt = (now - prevT) * 0.001;
        if (dt > 0.0005 && dt < 0.2) {
          const dx = view.cx - prevCx - Math.round(view.cx - prevCx);
          const dy = view.cy - prevCy;
          const dz = z - prevZ;
          if (Math.hypot(dx, dy) * S > 800 || Math.abs(dz) > 1.5) {
            vx = 0; vy = 0; vz = 0;
          } else {
            const a = 0.35;
            vx = vx * (1 - a) + (dx / dt) * a;
            vy = vy * (1 - a) + (dy / dt) * a;
            vz = vz * (1 - a) + (dz / dt) * a;
          }
        } else if (dt >= 0.2) {
          vx = 0; vy = 0; vz = 0;
        }
      }
      prevCx = view.cx; prevCy = view.cy; prevZ = z; prevT = now;

      const x0 = view.cx - view.W / 2 / S, x1 = view.cx + view.W / 2 / S;
      const y0 = Math.max(0, view.cy - view.H / 2 / S), y1 = Math.min(1, view.cy + view.H / 2 / S);
      const tx0 = Math.floor(x0 * n), tx1 = Math.floor(x1 * n - 1e-9);
      const ty0 = Math.max(0, Math.floor(y0 * n)), ty1 = Math.min(n - 1, Math.floor(y1 * n - 1e-9));
      const ccx = view.cx * n, ccy = view.cy * n;

      // Mark and request all visible cells first so drainUploads can upload freshly finished ones
      // and draw them on this very frame.
      visCells.length = 0;
      for (let ty = ty0; ty <= ty1; ty++) {
        for (let txw = tx0; txw <= tx1; txw++) {
          const tx = txw & nmask;
          const wrap = Math.floor(txw / n);
          const d = Math.hypot(txw + 0.5 - ccx, ty + 0.5 - ccy);
          const t = request(L, tx, ty, d, 0);
          visCells.push({ t, tx, ty, wrap });
        }
      }

      // Allow a generous upload on the opening frame so pre-warmed low levels appear immediately.
      drainUploads(frame === 1 ? 80 : UPLOAD_BUDGET, frame === 1 ? 3.5 : UPLOAD_MS);

      const out = [];
      let waterN = 0;
      let fallback = 0, visTotal = 0, visPend = 0, visUp = 0;
      for (let i = 0; i < visCells.length; i++) {
        const cell = visCells[i];
        const t = cell.t;
        if (t.countedFrame !== frame) {
          t.countedFrame = frame;
          visTotal++;
          if (t.state === "ready") cacheHits++;
          else if (t.state !== "failed") {
            visPend++;
            if (t.state === "upload") visUp++;
          }
        }
        let use = t.state === "ready" ? t : null;
        if (!use) {
          for (let a = L - 1; a >= 0; a--) {
            const p = tiles.get(keyOf(a, cell.tx >> (L - a), cell.ty >> (L - a)));
            if (p && p.state === "ready") { use = p; p.used = frame; break; }
          }
        }
        if (use && !use.flat) {
          out.push({ t: use, cx: cell.tx, cy: cell.ty, cL: L, wrap: cell.wrap });
          if (use !== t) fallback++;
        } else if (use && use.flat === 1) {
          // open water: the sea-floor layers are drawn here; land cells stay blank paper
          if (waterN === waterCells.length) waterCells.push({ cx: 0, cy: 0, wrap: 0 });
          const wc = waterCells[waterN++];
          wc.cx = cell.tx; wc.cy = cell.ty; wc.wrap = cell.wrap;
        }
      }
      // Group fallback cells sharing an ancestor so render.js avoids redundant texture binds.
      if (fallback > 1) {
        out.sort((a, b) => (a.t.L - b.t.L) || (a.t.y - b.t.y) || (a.t.x - b.t.x));
      }

      lastFallback = fallback;
      lastVisibleTotal = visTotal;
      lastVisiblePending = visPend;
      lastVisibleUploads = visUp;
      if (visPend > 0 && settleStart === 0) settleStart = now;
      else if (visPend === 0 && settleStart > 0) { lastSettleMs = now - settleStart; settleStart = 0; }

      // Ensure low levels 0..2 are warmed (and level 3 once the user starts zooming/moving closer).
      if (!warmedLow && L <= 2 && visPend === 0) { warmedLow = true; warm([0, 1, 2]); }
      else if (!warmedLow) {
        for (let a = 0; a <= Math.min(2, L); a++) {
          const m = 1 << a;
          for (let yy = 0; yy < m; yy++) for (let xx = 0; xx < m; xx++) {
            if (!tiles.has(keyOf(a, xx, yy))) request(a, xx, yy, 500 + a * 16, 1);
          }
        }
        warmedLow = true;
      }
      if (!warmedL3 && visPend === 0 && (z >= 2.6 || vz > 0.2)) { warmedL3 = true; warm([3]); }

      // Speculative prefetching: strictly lower priority than visible tiles.
      const speedPx = Math.hypot(vx, vy) * S;
      movingFast = speedPx > 600 || Math.abs(vz) > 1.2;
      if (speedPx > 120 && speedPx <= 4000 && Math.abs(vz) < 0.8) {
        const maxShift = 2.5 / n;
        const dx = Math.max(-maxShift, Math.min(maxShift, vx * 0.3));
        const dy = Math.max(-maxShift, Math.min(maxShift, vy * 0.3));
        const pcx = view.cx + dx, pcy = Math.max(0, Math.min(1, view.cy + dy));
        prefetchBox(L, pcx - view.W / 2 / S, pcx + view.W / 2 / S, Math.max(0, pcy - view.H / 2 / S), Math.min(1, pcy + view.H / 2 / S), pcx, pcy, 1000, 14);
      } else if (visPend === 0 && vz > 0.25 && vz <= 4.5 && z - L > 0.42 && L < SDF_MAX && speedPx <= 2200) {
        const pcx = view.cx + vx * 0.15, pcy = Math.max(0, Math.min(1, view.cy + vy * 0.15));
        prefetchBox(L + 1, pcx - view.W / 2 / S, pcx + view.W / 2 / S, Math.max(0, pcy - view.H / 2 / S), Math.min(1, pcy + view.H / 2 / S), pcx, pcy, 2000, 16);
      } else if (visPend === 0 && speedPx <= 120 && Math.abs(vz) < 0.1) {
        const pk = L + ":" + tx0 + ":" + tx1 + ":" + ty0 + ":" + ty1 + ":" + (z - L > 0.55 ? 1 : 0);
        if (pk !== idlePrefetchKey) {
          idlePrefetchKey = pk;
          const padW = 1 / n;
          prefetchBox(L, x0 - padW, x1 + padW, Math.max(0, y0 - padW), Math.min(1, y1 + padW), view.cx, view.cy, 1500, 12);
          if (z - L > 0.55 && L < SDF_MAX) {
            prefetchBox(L + 1, x0 + (x1 - x0) * 0.2, x1 - (x1 - x0) * 0.2, y0 + (y1 - y0) * 0.2, y1 - (y1 - y0) * 0.2, view.cx, view.cy, 2500, 8);
          }
        }
      }

      pump();
      evict();
      // Only a backlog of decoded buffers needs another frame. Workers wake
      // the renderer themselves on completion, even for flat water/land.
      return { L, items: out, water: waterCells, waterN, pending: pendingUploads.length };
    }

    function warm(levels) {
      for (let li = 0; li < levels.length; li++) {
        const L = levels[li];
        const n = 1 << L;
        const c = n * 0.5;
        for (let y = 0; y < n; y++) {
          for (let x = 0; x < n; x++) {
            request(L, x, y, L * 16 + Math.hypot(x + 0.5 - c, y + 0.5 - c), 1);
          }
        }
      }
      pump();
    }

    // Warm levels 0..2 once the page load event fires so pack scripts never delay initial readiness,
    // while still decoding in the background before fonts finish loading.
    function startWarm() {
      if (warmedLow) return;
      warmedLow = true;
      warm([0, 1, 2]);
    }
    if (document.readyState === "complete") setTimeout(startWarm, 0);
    else window.addEventListener("load", () => setTimeout(startWarm, 0), { once: true });

    function stats() {
      const totalQueue = readyQueue.length + waitingPackCount + pendingUploads.length;
      return {
        tiles: tiles.size, errors,
        texCount,
        flatCount,
        poolSize: texPool.length,
        queue: totalQueue,
        inFlight,
        visiblePending: lastVisiblePending,
        visibleUploadsPending: lastVisibleUploads,
        visibleTotal: lastVisibleTotal,
        fallback: lastFallback,
        uploadsPending: pendingUploads.length,
        packsLoading,
        waitingPack: waitingPackCount,
        prefetchInFlight,
        workers: nWorkers,
        evictions,
        cacheHits,
        maskHits,
        maskMisses,
        lastSettleMs: +lastSettleMs.toFixed(1),
      };
    }

    return { plan, anticipate, insetMask, warm, TEX, CORE, PAD, stateOf, LMAX, SDF_MAX, stats };
  }

  window.WACoast = { create };
})();
