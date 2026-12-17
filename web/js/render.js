/* WreckAtlas · GPU renderer.
   One WebGL2 canvas draws, every frame, the engraved coast (from distance-field tiles), what lies
   beneath the water when the reader asks for it, and every wreck: a dot of ink that grows with the
   zoom and, where there is room for it, turns into the ship of its kind. Nothing is laid out again
   while the map moves: what a wreck looks like depends only on the zoom, so the drawing is
   continuous.

   Beneath the water there are four engravings, one at a time, each in its own technique so they
   are never confused:
     1  depth            stepped tints and isobaths from GEBCO 2026
     2  soundings        stipple where the floor was measured directly by ships
     3  wrecks per area  sepia hatching from the wrecks shown, recomputed on the GPU with the filters
     4  model estimate   a halftone screen of wrecks the regional model expects but nobody has found
   All of them stop at the coastline of the chart. */
(function () {
  "use strict";

  const PAPER = [244, 237, 217];
  // the page multiplies a paper grain over the drawing: inks are divided by the paper colour
  const ink = (rgb) => rgb.map((c, i) => Math.min(1, c / PAPER[i]));
  const STYLE = {
    aqua: [199, 219, 205],
    tintCover: 0.74,
    lineCol: ink([112, 146, 144]),
    dotDark: ink([92, 70, 63]),
    dotMid: ink([146, 104, 95]),
    dotLight: ink([206, 156, 141]),
    shore: ink([92, 66, 58]),
    wreckInk: ink([38, 30, 26]),
    wreckFaint: ink([120, 92, 82]),
    red: ink([165, 44, 39]),
    // beneath the water
    depth: ink([78, 112, 122]),
    iso: ink([58, 88, 98]),
    sound: ink([34, 52, 58]),
    soundPale: ink([110, 132, 136]),
    dens: ink([128, 72, 52]),
    model: ink([72, 74, 116]),
  };
  /* the sea-floor keys, shared with the legend so the printed key matches the chart */
  const DEPTH_LEVELS = [0, 20, 50, 100, 200, 500, 1000, 2000, 3000, 4000, 5000, 6000, 7000, 8000, 11000];
  const DEPTH_ALPHA = [0.035, 0.065, 0.095, 0.125, 0.165, 0.2, 0.235, 0.265, 0.295, 0.325, 0.355, 0.385, 0.415, 0.445];
  const DENS_KERNEL = 26;                 // css px: smoothing radius of the wrecks-per-area surface
  const DENS_STEP = 3;                    // css px per texel of that surface
  const PATTERN = 48;                     // css px: period of the world-anchored hatching and screens
  const HATCH = 4;                        // css px between hatching lines (measured along x)
  const SCREEN = 6;                       // css px between halftone dots

  function tintInk() {
    const cover = STYLE.tintCover;
    return STYLE.aqua.map((c, i) => {
      const target = c / PAPER[i];
      return Math.max(0, Math.min(1, (target - (1 - cover)) / cover));
    });
  }

  /* how the coast is drawn at a zoom: everything is in css pixels and eases with the zoom */
  const _st = { reach: 0, spacing: 0, lines: 0, lineAlpha: 0, lineW: 0.55, first: 1.2, stip: 0, shoreW: 0, shoreA: 0 };
  function coastStyle(z) {
    const t = Math.max(0, Math.min(1, (z - 1.5) / 4.5));       // 0 at the whole world, 1 from z 6
    const e = t * t * (3 - 2 * t);
    _st.reach = 9 + 31 * e;            // px of tint
    _st.spacing = 2.3 + 1.0 * e;       // px between water-lines
    _st.lines = 5 + 8 * e;             // number of water-lines (fractional: the last one fades)
    _st.lineAlpha = 0.3 + 0.1 * e;
    _st.stip = 0.55 + 0.45 * e;        // stipple density factor
    _st.shoreW = 0.5 + 0.05 * e;
    _st.shoreA = 0.55 + 0.15 * e;
    return _st;
  }

  const ICON_ASPECT = 26 / 36;
  function iconWidth(z) { return Math.min(24, Math.max(11, 11 + 2 * (z - 5.5))); }
  function dotRadius(z, named) {
    const t = Math.max(0, Math.min(1, (z - 2) / 8));
    return named ? 0.62 + 1.6 * t : 0.45 + 1.1 * t;
  }

  const VS_CELL = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 a_pos;
  uniform vec4 u_rect;      // x0, y0, w, h of the cell in css px
  uniform vec4 u_uv;        // texel offset (xy) and span (zw) inside the texture's core
  uniform vec2 u_invView;   // 2 / css size of the map
  uniform float u_invTex;   // 1 / texture size (core + 2)
  uniform float u_m0;       // stipple cells per tile side for octave 0
  uniform vec3 u_seaUV;     // the cell inside its sea-floor tile: offset (xy), span (z)
  uniform vec3 u_cell;      // the cell in the world: column, row, 1 / cells per side
  out vec2 v_uv;
  out vec2 v_g0;
  out vec2 v_suv;
  out vec2 v_wuv;
  void main() {
    v_uv = (u_uv.xy + a_pos * u_uv.zw + 1.0) * u_invTex;
    v_g0 = a_pos * u_m0;
    v_suv = u_seaUV.xy + a_pos * u_seaUV.z;
    v_wuv = (u_cell.xy + a_pos) * u_cell.z;
    vec2 p = u_rect.xy + a_pos * u_rect.zw;
    vec2 c = p * u_invView - 1.0;
    gl_Position = vec4(c.x, -c.y, 0.0, 1.0);
  }`;

  /* shared by the coast and the open-water programs */
  const GLSL_COMMON = `
  uniform ivec2 u_base0;      // cell tile coordinates * m0 (for octave 0 stipple)
  uniform int u_wrapMask0;    // power-of-two mask for octave 0 x wrap
  uniform uint u_seed0;
  uniform uint u_seed1;
  uniform float u_cpx0;       // css px per octave 0 stipple cell
  uniform float u_w0;         // (1 - zf) * cpx0 * cpx0
  uniform float u_w1;         // zf * cpx1 * cpx1
  uniform float u_aaD;
  uniform float u_maxR2;      // (0.82 + aaD)^2
  uniform float u_reach0;     // (0.82 + aaD) / cpx0
  uniform float u_reach02;    // reach0^2

  uint hash3(uvec3 v) {
    v = v * 1664525u + 1013904223u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    v ^= v >> 16u;
    v.x += v.y * v.z; v.y += v.z * v.x; v.z += v.x * v.y;
    return v.x ^ v.y ^ v.z;
  }
  float h01(uint h) { return float(h & 0xffffffu) * (1.0 / 16777216.0); }
  vec4 over(vec4 dst, vec3 c, float a) { return vec4(c * a + dst.rgb * (1.0 - a), a + dst.a * (1.0 - a)); }
  `;

  const GLSL_SEA = `
  in vec2 v_suv;
  in vec2 v_wuv;
  uniform int u_layer;        // 0 none, 1 depth, 2 soundings, 3 wrecks per area, 4 model estimate
  uniform sampler2D u_sea;
  uniform sampler2D u_model;
  uniform sampler2D u_dens;
  uniform float u_seaOK;      // a sea-floor tile is bound for this cell
  uniform float u_pxH;        // drawing buffer height in device px
  uniform float u_dpr;
  uniform vec2 u_densUV;      // 1 / css size covered by the density texture
  uniform float u_densK;      // undoes the gain of an 8-bit density target
  uniform vec2 u_anchor;      // world-anchored pattern offset, css px modulo ${PATTERN}
  uniform float u_S;          // css px per world unit
  uniform vec2 u_modelRange;  // log10 per 1,000 km2 at codes 1 and 255
  uniform float u_modelW;     // log10(q95 / q05) at code 255
  uniform float u_isoA;
  uniform float u_sndDens;    // stipple dots per css px2 over a floor measured everywhere
  uniform vec3 u_cDepth; uniform vec3 u_cIso; uniform vec3 u_cSound; uniform vec3 u_cSoundPale;
  uniform vec3 u_cDens; uniform vec3 u_cModel;

  const float LV[15] = float[15](${DEPTH_LEVELS.map((v) => v.toFixed(1)).join(", ")});
  const float BA[14] = float[14](${DEPTH_ALPHA.map((v) => v.toFixed(4)).join(", ")});

  float bandT(float d) {
    for (int i = 1; i < 15; i++) {
      if (d < LV[i]) return float(i - 1) + (d - LV[i - 1]) / (LV[i] - LV[i - 1]);
    }
    return 14.0;
  }
  // a line of css width w where t crosses a whole number; fw = fwidth(t) in device px
  float isoline(float t, float fw, float w) {
    fw = max(fw, 1e-5);
    float dist = abs(fract(t + 0.5) - 0.5) / fw;
    float hw = 0.5 * w * u_dpr;
    float a = 1.0 - smoothstep(hw - 0.5, hw + 0.6, dist);
    return a * clamp(1.7 - fw * 2.4, 0.0, 1.0);     // fade where the lines crowd together
  }
  // distance (device px) from p to the nearest line of a family spaced 'period' css px along x
  float hatchDist(float u, float period) {
    float f = abs(fract(u / period + 0.5) - 0.5) * period;
    return f * 0.70710678 * u_dpr;
  }
  vec4 soundDots(vec4 col, float dens, vec3 inkC, vec2 g, ivec2 base, int wrapMask, uint seed, float cpx, float wCpx2, float reach, float reach2) {
    float p = min(0.9, dens * wCpx2);
    if (p <= 0.0) return col;
    uint pU = uint(ceil(p * 16777216.0));
    vec2 b = floor(g);
    vec2 f = g - b;
    ivec2 ib = base + ivec2(b);
    float aa = u_aaD;
    for (int j = -1; j <= 1; j++) {
      float dyMin = j < 0 ? f.y : (j > 0 ? 1.0 - f.y : 0.0);
      if (dyMin >= reach) continue;
      float rem2 = reach2 - dyMin * dyMin;
      uint gy = uint(ib.y + j);
      for (int i = -1; i <= 1; i++) {
        float dxMin = i < 0 ? f.x : (i > 0 ? 1.0 - f.x : 0.0);
        if (dxMin * dxMin >= rem2) continue;
        uint gx = uint((ib.x + i) & wrapMask);
        uint h = hash3(uvec3(gx, gy, seed ^ 0x5bd1e995u));
        if ((h & 0xffffffu) >= pU) continue;
        uint h2 = hash3(uvec3(h, 3u, 9u));
        uint h3 = hash3(uvec3(h2, 5u, 1u));
        vec2 jit = vec2(h01(h2), h01(h3));
        vec2 dp = (f - vec2(float(i), float(j)) - jit) * cpx;
        float dp2 = dot(dp, dp);
        float r = 0.36 + h01(hash3(uvec3(h3, 7u, 2u))) * 0.22;
        float rMax = r + aa;
        if (dp2 >= rMax * rMax) continue;
        float a = 1.0 - smoothstep(r - aa, rMax, sqrt(dp2));
        col = over(col, inkC, a * 0.9);
      }
    }
    return col;
  }

  /* what lies beneath the water at this fragment, premultiplied, as if the water were everywhere */
  vec4 seaLayer() {
    vec4 col = vec4(0.0);
    vec2 css = vec2(gl_FragCoord.x, u_pxH - gl_FragCoord.y) / u_dpr;
    vec2 pp = css + u_anchor;
    if (u_layer == 1) {
      vec4 s = texture(u_sea, v_suv);
      float q = max(0.0, (s.r * 255.0 - 1.0) / 254.0);
      float t = bandT(q * q * 11000.0);
      float fw = fwidth(t);
      if (u_seaOK < 0.5 || s.r <= 0.0) return col;
      col = over(col, u_cDepth, BA[int(min(13.0, floor(t)))]);
      float k = floor(t + 0.5);
      float w = k == 4.0 ? 1.0 : (k >= 1.0 ? 0.6 : 0.0);
      if (w > 0.0) col = over(col, u_cIso, isoline(t, fw, w) * u_isoA * (k == 4.0 ? 0.95 : 0.7));
    } else if (u_layer == 2) {
      vec4 s = texture(u_sea, v_suv);
      if (u_seaOK < 0.5 || s.r <= 0.0) return col;
      float direct = s.g, pale = s.b;
      float dd = u_sndDens * pow(direct, 0.85);
      float dp = u_sndDens * 0.55 * pow(pale, 0.85);
      if (dd > 0.0) {
        col = soundDots(col, dd, u_cSound, v_g0, u_base0, u_wrapMask0, u_seed0, u_cpx0, u_w0, u_reach0, u_reach02);
        if (u_w1 > 0.0) col = soundDots(col, dd, u_cSound, v_g0 * 2.0, u_base0 * 2, (u_wrapMask0 << 1) | 1, u_seed1, u_cpx0 * 0.5, u_w1, u_reach0 * 2.0, u_reach02 * 4.0);
      }
      if (dp > 0.0) {
        col = soundDots(col, dp, u_cSoundPale, v_g0, u_base0, u_wrapMask0, u_seed0 + 101u, u_cpx0, u_w0, u_reach0, u_reach02);
        if (u_w1 > 0.0) col = soundDots(col, dp, u_cSoundPale, v_g0 * 2.0, u_base0 * 2, (u_wrapMask0 << 1) | 1, u_seed1 + 101u, u_cpx0 * 0.5, u_w1, u_reach0 * 2.0, u_reach02 * 4.0);
      }
    } else if (u_layer == 3) {
      float v = texture(u_dens, css * u_densUV).r * u_densK;     // wrecks per css px2
      float lat = atan(sinh(3.14159265 * (1.0 - 2.0 * v_wuv.y)));
      float kmPx = 40075.017 * cos(lat) / u_S;
      float t = log2(max(v / (kmPx * kmPx) * 1000.0, 1e-6)) * 0.30103;   // log10 per 1,000 km2
      float fw = fwidth(t);
      // five decades from 0.1 per 1,000 km2: single hatching that thickens, then crossed from 100
      if (t < -1.0) return col;
      float c = min(4.0, floor(t + 1.0));
      float hw = (0.24 + 0.27 * c) * 0.5 * u_dpr;
      float d1 = hatchDist(pp.x + pp.y, ${HATCH.toFixed(1)});
      float a = 1.0 - smoothstep(hw - 0.5, hw + 0.5, d1);
      if (c >= 3.0) a = max(a, 1.0 - smoothstep(hw - 0.5, hw + 0.5, hatchDist(pp.x - pp.y, ${HATCH.toFixed(1)})));
      col = over(col, u_cDens, a * 0.78);
      col = over(col, u_cDens, isoline(t, fw, 0.7) * 0.85);
    } else if (u_layer == 4) {
      vec4 m = texture(u_model, v_wuv);
      float t = u_modelRange.x + max(0.0, (m.r * 255.0 - 1.0) / 254.0) * (u_modelRange.y - u_modelRange.x);
      float fw = fwidth(t);
      if (m.r <= 0.0) return col;
      // the area of a dot grows with the logarithm of the estimate, from nothing at 0.06 per
      // 1,000 km2 to a full dot from 10: most of the open ocean lies between 0.1 and 0.3, the busy
      // margins far above, and both must read at a glance
      float cover = clamp((t + 1.2) / 2.2, 0.0, 1.0);
      vec2 cc = (floor(pp / ${SCREEN.toFixed(1)}) + 0.5) * ${SCREEN.toFixed(1)};
      float r = ${(SCREEN * 0.5).toFixed(2)} * 0.94 * sqrt(cover) * u_dpr;
      float dist = length(pp - cc) * u_dpr;
      float a = r < 0.3 ? 0.0 : (1.0 - smoothstep(r - 0.55, r + 0.55, dist)) * min(1.0, r / 0.9);
      col = over(col, u_cModel, a * 0.86);
      if (t > -1.5) col = over(col, u_cModel, isoline(t, fw, 0.6) * 0.4);
    }
    return col;
  }`;

  const FS_COAST = `#version 300 es
  precision highp float;
  precision highp int;
  in vec2 v_uv;
  in vec2 v_g0;
  out vec4 o;
  uniform sampler2D u_sdf;
  uniform float u_k;          // css px per texture texel
  ${GLSL_COMMON}
  uniform vec3 u_tint; uniform float u_reach; uniform float u_invReach;
  uniform vec3 u_lineCol; uniform float u_invSpacing; uniform float u_spacing;
  uniform float u_lines; uniform float u_invLines; uniform float u_ceilLines;
  uniform float u_lineA; uniform float u_lineW; uniform float u_first; uniform float u_lineMax;
  uniform float u_maxSea;
  uniform vec3 u_dDark; uniform vec3 u_dMid; uniform vec3 u_dLight; uniform vec3 u_shore;
  uniform float u_stip; uniform float u_shoreW; uniform float u_shoreA;
  ${GLSL_SEA}

  // density of stipple dots (per css px^2) at a depth inland, after the printed sheet
  float density(float d) {
    float dd = d + 0.35;
    float eNear = exp(dd * (-1.0 / 2.1));
    float eFar = exp(dd * (-1.0 / 6.0));
    float tail = (dd > 5.0 && dd < 18.0) ? (0.04 / 13.0) : 0.0;
    return u_stip * ((3.8 * 0.7 / 2.1) * eNear + (3.8 * 0.26 / 6.0) * eFar + 3.8 * tail);
  }

  // one octave of stipple: cells of 'cpx' css px, power-of-two wrapped along x
  vec4 stipple(vec4 col, float dIn, float dens, vec2 g, ivec2 base, int wrapMask, uint seed, float cpx, float wCpx2, float reach, float reach2) {
    float p = min(0.92, dens * wCpx2);
    if (p <= 0.0) return col;
    uint pU = uint(ceil(p * 16777216.0));
    vec2 b = floor(g);
    vec2 f = g - b;
    ivec2 ib = base + ivec2(b);
    float aa = u_aaD;
    for (int j = -1; j <= 1; j++) {
      float dyMin = j < 0 ? f.y : (j > 0 ? 1.0 - f.y : 0.0);
      if (dyMin >= reach) continue;
      float rem2 = reach2 - dyMin * dyMin;
      uint gy = uint(ib.y + j);
      for (int i = -1; i <= 1; i++) {
        float dxMin = i < 0 ? f.x : (i > 0 ? 1.0 - f.x : 0.0);
        if (dxMin * dxMin >= rem2) continue;
        uint gx = uint((ib.x + i) & wrapMask);
        uint h = hash3(uvec3(gx, gy, seed));
        if ((h & 0xffffffu) >= pU) continue;
        uint h2 = hash3(uvec3(h, 3u, 9u));
        uint h3 = hash3(uvec3(h2, 5u, 1u));
        vec2 jit = vec2(h01(h2), h01(h3));
        vec2 dp = (f - vec2(float(i), float(j)) - jit) * cpx;
        float dp2 = dot(dp, dp);
        if (dp2 >= u_maxR2) continue;
        float r = 0.4 + h01(hash3(uvec3(h3, 7u, 2u))) * 0.42;
        float rMax = r + aa;
        if (dp2 >= rMax * rMax) continue;
        float a = 1.0 - smoothstep(r - aa, rMax, sqrt(dp2));
        if (a <= 0.0) continue;
        float pick = h01(hash3(uvec3(h, 11u, 13u)));
        vec3 dc = dIn < 2.4 ? (pick < 0.66 ? u_dDark : pick < 0.88 ? u_dMid : u_dLight)
                            : (pick < 0.3 ? u_dDark : pick < 0.62 ? u_dMid : u_dLight);
        float da = pick < 0.66 ? 0.92 : pick < 0.88 ? 0.88 : 0.9;
        col = over(col, dc, a * da);
      }
    }
    return col;
  }

  vec4 waterLine(vec4 col, float sd, float kk, float aa) {
    if (kk < 1.0 || kk > u_ceilLines) return col;
    float dk = u_first + kk * u_spacing;
    float hw = u_lineW * 0.5;
    float dist = abs(sd - (dk - hw));
    float outer = hw + aa;
    if (dist >= outer) return col;
    float fade = pow(max(0.0, 1.0 - (kk - 1.0) * u_invLines), 1.15);
    float last = clamp(u_lines - kk + 1.0, 0.0, 1.0);
    float la = u_lineA * fade * last * (1.0 - smoothstep(hw - aa * 0.5, outer, dist));
    return over(col, u_lineCol, la);
  }

  void main() {
    float sd = texture(u_sdf, v_uv).r * u_k;          // css px from the shore; > 0 at sea
    float aa = max(0.35, fwidth(sd) * 0.75);
    vec4 sea = vec4(0.0);
    if (u_layer > 0) sea = seaLayer();                // uniform branch: derivatives stay defined
    if (sd <= -max(22.0, 1.0 + aa)) { o = vec4(0.0); return; }
    if (sd >= u_maxSea + aa) { o = sea; return; }
    vec4 col = sea * clamp(sd / aa + 0.5, 0.0, 1.0);
    if (sd > 0.0) {
      // coastal tint: translucent bands that build up towards the shore
      if (sd < u_reach) {
        float nb = 16.0 * (1.0 - pow(sd * u_invReach, 0.741));
        float a = 1.0 - exp2(nb * -0.1202942337);     // log2(0.92)
        col = over(col, u_tint, a);
      }
      // water-lines at fixed screen distances from the shore
      if (sd <= u_lineMax + aa) {
        float k = floor((sd - u_first) * u_invSpacing);
        col = waterLine(col, sd, k, aa);
        col = waterLine(col, sd, k + 1.0, aa);
      }
    } else {
      float dIn = -sd;
      if (dIn < 22.0) {
        float dens = density(dIn);
        col = stipple(col, dIn, dens, v_g0, u_base0, u_wrapMask0, u_seed0, u_cpx0, u_w0, u_reach0, u_reach02);
        if (u_w1 > 0.0) {
          col = stipple(col, dIn, dens, v_g0 * 2.0, u_base0 * 2, (u_wrapMask0 << 1) | 1, u_seed1, u_cpx0 * 0.5, u_w1, u_reach0 * 2.0, u_reach02 * 4.0);
        }
      }
    }
    // the shoreline, a hair
    float asd = abs(sd);
    float sOuter = u_shoreW * 0.5 + aa;
    if (asd < sOuter) {
      float sa = u_shoreA * (1.0 - smoothstep(u_shoreW * 0.5, sOuter, asd));
      col = over(col, u_shore, sa);
    }
    o = col;
  }`;

  /* cells of open water: only what lies beneath it */
  const FS_WATER = `#version 300 es
  precision highp float;
  precision highp int;
  in vec2 v_uv;
  in vec2 v_g0;
  out vec4 o;
  ${GLSL_COMMON}
  ${GLSL_SEA}
  void main() { o = seaLayer(); }`;

  /* the visibility rules every wreck obeys, shared by the drawing and the wrecks-per-area surface */
  const GLSL_SHOWN = `
  layout(location=1) in vec2 a_world;
  layout(location=2) in uint a_pack;      // bits 0..11: round(reveal * 16), 12..14: class, 15..17: flags, 18: outside the list
  layout(location=3) in uint a_yd;        // bits 0..15: year (0 unknown), 16..31: depth in quarter metres (65535 unknown)
  uniform int u_classMask;
  uniform vec2 u_years;     // shown range; x <= -9999 for all
  uniform int u_showUnnamed;
  uniform vec2 u_depthR;    // metres; x < 0 for every wreck
  bool shown() {
    int cls = int((a_pack >> 12u) & 7u);
    bool named = (int((a_pack >> 15u) & 7u) & 1) != 0;
    if ((a_pack & (1u << 18u)) != 0u) return false;
    if (named ? ((u_classMask >> cls) & 1) == 0 : u_showUnnamed == 0) return false;
    float year = float(a_yd & 0xffffu);
    if (u_years.x > -9999.0 && (year < u_years.x || year > u_years.y || year == 0.0)) return false;
    if (u_depthR.x >= 0.0) {
      uint dq = a_yd >> 16u;
      float dm = float(dq) * 0.25;
      if (dq == 65535u || dm < u_depthR.x || dm > u_depthR.y) return false;
    }
    return true;
  }`;

  const VS_WRECK = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 a_corner;
  ${GLSL_SHOWN}
  uniform vec2 u_center;
  uniform float u_scale;    // css px per world unit
  uniform vec2 u_view;      // css size
  uniform vec2 u_halfView;
  uniform vec2 u_invView;   // 2 / css size
  uniform float u_maxMargin;
  uniform float u_wrap;
  uniform float u_zoom;
  uniform float u_iconW;
  uniform vec2 u_dotR;      // named, unnamed
  uniform float u_dotAA;
  uniform float u_dotA;
  uniform float u_lod;
  uniform vec3 u_ink; uniform vec3 u_faint;
  uniform float u_invBand;
  out vec2 v_uv;
  out vec2 v_auv;
  out vec2 v_px;
  flat out float v_icon;
  flat out float v_lod;
  flat out float v_dotMax2;
  flat out vec2 v_dotEdge;
  flat out vec4 v_dotCol;
  void main() {
    vec2 p = (vec2(a_world.x + u_wrap, a_world.y) - u_center) * u_scale + u_halfView;
    if (p.x < -u_maxMargin || p.x > u_view.x + u_maxMargin || p.y < -u_maxMargin || p.y > u_view.y + u_maxMargin || !shown()) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      return;
    }
    int cls = int((a_pack >> 12u) & 7u);
    bool named = (int((a_pack >> 15u) & 7u) & 1) != 0;
    float rev = float(a_pack & 0xfffu) * (1.0 / 16.0);
    // the band lies below the zoom a ship is due at: a ship once drawn never dims while zooming in
    float icon = named ? clamp((u_zoom - rev) * u_invBand + 1.0, 0.0, 1.0) : 0.0;
    icon = icon * icon * (3.0 - 2.0 * icon);
    float dr = named ? u_dotR.x : u_dotR.y;
    vec2 half_;
    vec2 off;
    if (icon > 0.001) {
      float iw = u_iconW;
      float ih = iw * ${ICON_ASPECT.toFixed(6)};
      half_ = vec2(iw * 0.5 + 1.0, ih * 0.5 + 1.0);
      off = vec2(0.0, -ih * 0.16);
      v_uv = vec2((a_corner.x * half_.x) / iw + 0.5, (a_corner.y * half_.y) / ih + 0.5);
      v_auv = vec2((float(cls) * 160.0 + 8.0 + v_uv.x * 144.0) * (1.0 / 1280.0), v_uv.y);
      v_lod = u_lod;
    } else {
      half_ = vec2(dr + u_dotAA + 0.05);
      off = vec2(0.0);
      v_uv = vec2(-1.0);
      v_auv = vec2(0.0);
      v_lod = 0.0;
    }
    vec2 corner = p + off + a_corner * half_;
    v_px = a_corner * half_ + off;     // relative to the wreck's own point
    v_icon = icon;
    float rMax = dr + u_dotAA;
    v_dotEdge = vec2(dr - u_dotAA, rMax);
    v_dotMax2 = rMax * rMax;
    vec3 col = named ? u_ink : u_faint;
    float al = (named ? u_dotA : u_dotA * 0.8) * (1.0 - icon);
    v_dotCol = vec4(col * al, al);
    vec2 c = corner * u_invView - 1.0;
    gl_Position = vec4(c.x, -c.y, 0.0, 1.0);
  }`;

  const FS_WRECK = `#version 300 es
  precision highp float;
  in vec2 v_uv;
  in vec2 v_auv;
  in vec2 v_px;
  flat in float v_icon;
  flat in float v_lod;
  flat in float v_dotMax2;
  flat in vec2 v_dotEdge;
  flat in vec4 v_dotCol;
  out vec4 o;
  uniform sampler2D u_atlas;
  void main() {
    if (v_icon <= 0.001) {
      float d2 = dot(v_px, v_px);
      if (d2 >= v_dotMax2) discard;
      float a = 1.0 - smoothstep(v_dotEdge.x, v_dotEdge.y, sqrt(d2));
      if (v_dotCol.a * a < 0.003) discard;
      o = v_dotCol * a;
      return;
    }
    vec4 col = vec4(0.0);
    if (v_icon < 0.999) {
      float d2 = dot(v_px, v_px);
      if (d2 < v_dotMax2) {
        float a = 1.0 - smoothstep(v_dotEdge.x, v_dotEdge.y, sqrt(d2));
        col = v_dotCol * a;
      }
    }
    // explicit mip level lets dot-only quads skip sampling the atlas completely
    if (v_uv.x >= 0.0 && v_uv.x <= 1.0 && v_uv.y >= 0.0 && v_uv.y <= 1.0) {
      vec4 t = textureLod(u_atlas, v_auv, v_lod) * v_icon;   // premultiplied
      col = t + col * (1.0 - t.a);
    }
    if (col.a < 0.003) discard;
    o = col;
  }`;

  /* wrecks per area: every shown wreck adds a smooth bump of unit volume, in css px */
  const VS_DENS = `#version 300 es
  precision highp float;
  layout(location=0) in vec2 a_corner;
  ${GLSL_SHOWN}
  uniform vec2 u_center;
  uniform float u_scale;
  uniform vec2 u_halfView;
  uniform vec2 u_area;      // css size covered by the surface
  uniform float u_wrap;
  uniform float u_r;        // kernel radius, css px
  out vec2 v_k;
  void main() {
    vec2 p = (vec2(a_world.x + u_wrap, a_world.y) - u_center) * u_scale + u_halfView;
    if (p.x < -u_r || p.x > u_area.x + u_r || p.y < -u_r || p.y > u_area.y + u_r || !shown()) {
      gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
      return;
    }
    v_k = a_corner;
    // row 0 of the surface holds the top of the view, as it is sampled with css coordinates
    vec2 c = (p + a_corner * u_r) / u_area * 2.0 - 1.0;
    gl_Position = vec4(c.x, c.y, 0.0, 1.0);
  }`;
  const FS_DENS = `#version 300 es
  precision highp float;
  in vec2 v_k;
  out vec4 o;
  uniform float u_norm;     // 3 / (pi r^2): the biweight kernel integrates to one (times a gain for 8-bit targets)
  void main() {
    float r2 = dot(v_k, v_k);
    if (r2 >= 1.0) discard;
    float w = 1.0 - r2;
    o = vec4(w * w * u_norm, 0.0, 0.0, 0.0);
  }`;

  function compile(gl, type, src) {
    const s = gl.createShader(type);
    gl.shaderSource(s, src);
    gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s) + "\n" + src.split("\n").map((l, i) => (i + 1) + ": " + l).join("\n"));
    return s;
  }
  function program(gl, vs, fs) {
    const p = gl.createProgram();
    gl.attachShader(p, compile(gl, gl.VERTEX_SHADER, vs));
    gl.attachShader(p, compile(gl, gl.FRAGMENT_SHADER, fs));
    gl.linkProgram(p);
    if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
    const u = {};
    const n = gl.getProgramParameter(p, gl.ACTIVE_UNIFORMS);
    for (let i = 0; i < n; i++) {
      const info = gl.getActiveUniform(p, i);
      u[info.name.replace(/\[0\]$/, "")] = gl.getUniformLocation(p, info.name);
    }
    return { p, u, c: {} };
  }

  /* ship symbols, drawn once from the page's SVG into a texture strip (8 classes) */
  function buildAtlas(gl, classes, done) {
    const CW = 144, CH = 104, PADX = 8;      // 4x the 36 x 26 symbol box, with a gutter against bleeding
    const cv = document.createElement("canvas");
    cv.width = (CW + 2 * PADX) * classes.length;
    cv.height = CH;
    const cx = cv.getContext("2d");
    window.__waAtlas = cv;
    const tex = gl.createTexture();
    let left = classes.length;
    const upload = () => {
      gl.activeTexture(gl.TEXTURE0);
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, true);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, cv);
      gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL, false);
      gl.generateMipmap(gl.TEXTURE_2D);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      done && done();
    };
    classes.forEach((k, i) => {
      const ox = i * (CW + 2 * PADX) + PADX;
      if (k === "unknown") {
        // a question mark in the map's own type (an SVG drawn as an image cannot reach page fonts)
        const drawQ = () => {
          cx.fillStyle = "#1d1a17";
          cx.font = "68px 'IM Fell English', Georgia, serif";
          cx.textAlign = "center";
          cx.textBaseline = "alphabetic";
          cx.fillText("?", ox + CW / 2, 78);
          if (--left === 0) upload();
        };
        if (document.fonts && document.fonts.load) document.fonts.load("68px 'IM Fell English'").then(drawQ, drawQ);
        else drawQ();
        return;
      }
      const sym = document.getElementById("i-" + k);
      if (!sym) { if (--left === 0) upload(); return; }
      const inner = sym.innerHTML.replace(/#fffdf6/g, "#ffffff");
      const svgTxt = `<svg xmlns="http://www.w3.org/2000/svg" width="${CW}" height="${CH}" viewBox="0 0 36 26">${inner}</svg>`;
      const img = new Image();
      img.onload = () => { cx.drawImage(img, ox, 0, CW, CH); if (--left === 0) upload(); };
      img.onerror = () => { if (--left === 0) upload(); };
      img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svgTxt);
    });
    return tex;
  }

  const mod = (a, n) => ((a % n) + n) % n;

  function create(canvas, opts) {
    const gl = canvas.getContext("webgl2", { antialias: false, alpha: true, premultipliedAlpha: true, depth: false, stencil: false, preserveDrawingBuffer: false, powerPreference: "high-performance", desynchronized: false });
    if (!gl) return null;
    const coastProg = program(gl, VS_CELL, FS_COAST);
    const waterProg = program(gl, VS_CELL, FS_WATER);
    const wreckProg = program(gl, VS_WRECK, FS_WRECK);
    const densProg = program(gl, VS_DENS, FS_DENS);
    const quad = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([0, 0, 1, 0, 0, 1, 1, 1]), gl.STATIC_DRAW);
    const corner = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, corner);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);

    const cellVao = gl.createVertexArray();
    gl.bindVertexArray(cellVao);
    gl.bindBuffer(gl.ARRAY_BUFFER, quad);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
    gl.bindVertexArray(null);

    // wrecks: 16 bytes per instance (world xy float32 x2, packed reveal/class/flags uint32, year and depth uint32)
    const W = opts.wrecks;
    const N = W.n;
    const instRaw = new ArrayBuffer(N * 16);
    const instF = new Float32Array(instRaw);
    const instU = new Uint32Array(instRaw);
    for (let i = 0; i < N; i++) {
      const o = i * 4;
      instF[o] = W.x[i];
      instF[o + 1] = W.y[i];
      const rev16 = Math.min(4095, Math.max(0, Math.round(W.reveal[i] * 16)));
      instU[o + 2] = rev16 | ((W.cls[i] & 7) << 12) | ((W.flags[i] & 3) << 15);
      const yr = Math.max(0, Math.min(65535, W.year[i] | 0));
      const dq = W.depth ? W.depth[i] : 65535;
      instU[o + 3] = (yr | (dq << 16)) >>> 0;
    }
    const instBuf = gl.createBuffer();
    gl.bindBuffer(gl.ARRAY_BUFFER, instBuf);
    gl.bufferData(gl.ARRAY_BUFFER, instRaw, gl.STATIC_DRAW);
    function instVao() {
      const vao = gl.createVertexArray();
      gl.bindVertexArray(vao);
      gl.bindBuffer(gl.ARRAY_BUFFER, corner);
      gl.enableVertexAttribArray(0);
      gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
      gl.bindBuffer(gl.ARRAY_BUFFER, instBuf);
      gl.enableVertexAttribArray(1);
      gl.vertexAttribPointer(1, 2, gl.FLOAT, false, 16, 0);
      gl.vertexAttribDivisor(1, 1);
      gl.enableVertexAttribArray(2);
      gl.vertexAttribIPointer(2, 1, gl.UNSIGNED_INT, 16, 8);
      gl.vertexAttribDivisor(2, 1);
      gl.enableVertexAttribArray(3);
      gl.vertexAttribIPointer(3, 1, gl.UNSIGNED_INT, 16, 12);
      gl.vertexAttribDivisor(3, 1);
      gl.bindVertexArray(null);
      return vao;
    }
    const wreckVao = instVao();
    const densVao = instVao();

    let atlasReady = false;
    const atlas = buildAtlas(gl, opts.classes, () => { atlasReady = true; opts.onChange && opts.onChange(); });

    const coast = window.WACoast.create(gl, { onChange: opts.onChange, onError: opts.onCoastError, workers: opts.workers });
    const sea = window.WASea ? window.WASea.create(gl, { onChange: opts.onChange }) : null;
    const tint = tintInk();

    // a blank texture keeps every sampler valid while its layer is not shown
    const blank = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, blank);
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, 1, 1, 0, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
    for (const u of [1, 2, 3]) { gl.activeTexture(gl.TEXTURE0 + u); gl.bindTexture(gl.TEXTURE_2D, blank); }
    gl.activeTexture(gl.TEXTURE0);

    // upload constant uniforms and static GL state once
    gl.clearColor(0, 0, 0, 0);
    gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
    for (const P of [coastProg, waterProg]) {
      const u = P.u;
      gl.useProgram(P.p);
      if (u.u_sdf) gl.uniform1i(u.u_sdf, 0);
      gl.uniform1i(u.u_sea, 1);
      gl.uniform1i(u.u_model, 2);
      gl.uniform1i(u.u_dens, 3);
      gl.uniform1f(u.u_invTex, 1 / coast.TEX);
      gl.uniform3fv(u.u_cDepth, STYLE.depth);
      gl.uniform3fv(u.u_cIso, STYLE.iso);
      gl.uniform3fv(u.u_cSound, STYLE.sound);
      gl.uniform3fv(u.u_cSoundPale, STYLE.soundPale);
      gl.uniform3fv(u.u_cDens, STYLE.dens);
      gl.uniform3fv(u.u_cModel, STYLE.model);
      gl.uniform1i(u.u_layer, 0);
    }
    {
      const u = coastProg.u;
      gl.useProgram(coastProg.p);
      gl.uniform3f(u.u_tint, tint[0], tint[1], tint[2]);
      gl.uniform3f(u.u_lineCol, STYLE.lineCol[0], STYLE.lineCol[1], STYLE.lineCol[2]);
      gl.uniform1f(u.u_lineW, 0.55);
      gl.uniform1f(u.u_first, 1.2);
      gl.uniform3f(u.u_dDark, STYLE.dotDark[0], STYLE.dotDark[1], STYLE.dotDark[2]);
      gl.uniform3f(u.u_dMid, STYLE.dotMid[0], STYLE.dotMid[1], STYLE.dotMid[2]);
      gl.uniform3f(u.u_dLight, STYLE.dotLight[0], STYLE.dotLight[1], STYLE.dotLight[2]);
      gl.uniform3f(u.u_shore, STYLE.shore[0], STYLE.shore[1], STYLE.shore[2]);
    }
    gl.useProgram(wreckProg.p);
    gl.uniform1i(wreckProg.u.u_atlas, 0);
    gl.uniform3f(wreckProg.u.u_ink, STYLE.wreckInk[0], STYLE.wreckInk[1], STYLE.wreckInk[2]);
    gl.uniform3f(wreckProg.u.u_faint, STYLE.wreckFaint[0], STYLE.wreckFaint[1], STYLE.wreckFaint[2]);
    gl.useProgram(densProg.p);
    gl.uniform1f(densProg.u.u_r, DENS_KERNEL);
    gl.useProgram(null);

    /* the wrecks-per-area surface: half floats where the browser can draw into them */
    const dens = { ok: false, fbo: null, tex: null, w: 0, h: 0, half: false, gain: 1, key: "" };
    function densInit() {
      if (dens.fbo || dens.failed) return dens.ok;
      const f = gl.getExtension("EXT_color_buffer_float") || gl.getExtension("EXT_color_buffer_half_float");
      dens.tex = gl.createTexture();
      dens.fbo = gl.createFramebuffer();
      dens.half = !!f;
      dens.gain = f ? 1 : 48;
      dens.ok = true;
      return true;
    }
    function densSize(w, h) {
      if (w === dens.w && h === dens.h) return;
      dens.w = w; dens.h = h;
      gl.activeTexture(gl.TEXTURE3);
      gl.bindTexture(gl.TEXTURE_2D, dens.tex);
      if (dens.half) gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA16F, w, h, 0, gl.RGBA, gl.HALF_FLOAT, null);
      else gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA8, w, h, 0, gl.RGBA, gl.UNSIGNED_BYTE, null);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.bindTexture(gl.TEXTURE_2D, blank);
      gl.activeTexture(gl.TEXTURE0);
      gl.bindFramebuffer(gl.FRAMEBUFFER, dens.fbo);
      gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, dens.tex, 0);
      if (gl.checkFramebufferStatus(gl.FRAMEBUFFER) !== gl.FRAMEBUFFER_COMPLETE && dens.half) {
        dens.half = false;
        dens.gain = 48;
        gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        dens.w = 0;
        densSize(w, h);
        return;
      }
      gl.bindFramebuffer(gl.FRAMEBUFFER, null);
    }

    let lastCW = -1, lastCH = -1;
    let wViewW = -1, wViewH = -1, wDpr = -1, wZ = NaN, wBand = NaN;
    let lastSelection = null;
    const ret = { pending: 0, fading: false, seaPending: 0 };
    let layer = 0;

    function resize(w, h, dpr) {
      const cw = Math.round(w * dpr), ch = Math.round(h * dpr);
      if (canvas.width !== cw || canvas.height !== ch) { canvas.width = cw; canvas.height = ch; }
      if (cw !== lastCW || ch !== lastCH) { lastCW = cw; lastCH = ch; gl.viewport(0, 0, cw, ch); }
    }

    /* the visibility uniforms of the wreck and the density programs follow the same filters */
    function setShown(P, filters) {
      const c = P.c, u = P.u;
      const fy0 = filters.all ? -1e5 : filters.y0;
      const fy1 = filters.all ? 1e5 : filters.y1;
      const fun = filters.unnamed ? 1 : 0;
      const d0 = filters.depth ? filters.depth[0] : -1, d1 = filters.depth ? filters.depth[1] : 1e9;
      if (filters.classMask !== c.mask || fy0 !== c.y0 || fy1 !== c.y1 || fun !== c.un || d0 !== c.d0 || d1 !== c.d1) {
        c.mask = filters.classMask; c.y0 = fy0; c.y1 = fy1; c.un = fun; c.d0 = d0; c.d1 = d1;
        gl.uniform1i(u.u_classMask, c.mask);
        gl.uniform2f(u.u_years, fy0, fy1);
        gl.uniform1i(u.u_showUnnamed, fun);
        gl.uniform2f(u.u_depthR, d0, d1);
      }
    }

    /* the per-zoom uniforms of a cell program (stipple grid, coast style) */
    function setCellZoom(P, z, dpr, L, m0, isCoast) {
      const c = P.c, pu = P.u;
      if (z === c.z && dpr === c.dpr && L === c.L) return;
      const zl = Math.floor(z);
      const zf = z - zl;
      const aaD = 0.5 / dpr + 0.25;
      const maxR = 0.82 + aaD;
      const cpx0 = Math.pow(2, zf);
      const cpx1 = cpx0 * 0.5;
      const cellN = 1 << L;
      gl.uniform1ui(pu.u_seed0, (zl * 7919 + 17) >>> 0);
      gl.uniform1ui(pu.u_seed1, ((zl + 1) * 7919 + 17) >>> 0);
      gl.uniform1f(pu.u_cpx0, cpx0);
      gl.uniform1f(pu.u_w0, (1 - zf) * cpx0 * cpx0);
      gl.uniform1f(pu.u_w1, zf * cpx1 * cpx1);
      gl.uniform1f(pu.u_aaD, aaD);
      gl.uniform1f(pu.u_maxR2, maxR * maxR);
      const reach0 = maxR / cpx0;
      gl.uniform1f(pu.u_reach0, reach0);
      gl.uniform1f(pu.u_reach02, reach0 * reach0);
      gl.uniform1f(pu.u_m0, m0);
      gl.uniform1i(pu.u_wrapMask0, (m0 | 0) * cellN - 1);
      gl.uniform1f(pu.u_dpr, dpr);
      if (isCoast && z !== c.z) {
        const st = coastStyle(z);
        const ceilLines = Math.ceil(st.lines);
        const lineMax = st.first + ceilLines * st.spacing;
        gl.uniform1f(pu.u_reach, st.reach);
        gl.uniform1f(pu.u_invReach, 1 / st.reach);
        gl.uniform1f(pu.u_spacing, st.spacing);
        gl.uniform1f(pu.u_invSpacing, 1 / st.spacing);
        gl.uniform1f(pu.u_lines, st.lines);
        gl.uniform1f(pu.u_invLines, 1 / Math.max(1, st.lines));
        gl.uniform1f(pu.u_ceilLines, ceilLines);
        gl.uniform1f(pu.u_lineA, st.lineAlpha);
        gl.uniform1f(pu.u_lineMax, lineMax);
        gl.uniform1f(pu.u_maxSea, Math.max(st.reach, lineMax));
        gl.uniform1f(pu.u_stip, st.stip);
        gl.uniform1f(pu.u_shoreW, st.shoreW);
        gl.uniform1f(pu.u_shoreA, st.shoreA);
      }
      if (z !== c.z) {
        const e = Math.max(0, Math.min(1, (z - 1) / 5));
        gl.uniform1f(pu.u_isoA, 0.55 + 0.45 * e);
        gl.uniform1f(pu.u_sndDens, 0.2 + 0.08 * e);
      }
      c.z = z; c.dpr = dpr; c.L = L;
    }

    /* per-frame uniforms of what lies beneath the water */
    function setSea(P, view, S) {
      const pu = P.u, c = P.c;
      if (c.layer !== layer) { c.layer = layer; gl.uniform1i(pu.u_layer, layer); }
      if (!layer) return;
      gl.uniform1f(pu.u_pxH, canvas.height);
      gl.uniform1f(pu.u_S, S);
      gl.uniform2f(pu.u_anchor, mod(view.cx * S - view.W * 0.5, PATTERN), mod(view.cy * S - view.H * 0.5, PATTERN));
      if (layer === 3) {
        gl.uniform2f(pu.u_densUV, 1 / (dens.w * DENS_STEP), 1 / (dens.h * DENS_STEP));
        gl.uniform1f(pu.u_densK, 1 / dens.gain);
      }
      if (layer === 4 && c.mR !== modelMeta) {
        const m = modelMeta;
        c.mR = m;
        if (m) { gl.uniform2f(pu.u_modelRange, m.lo, m.hi); gl.uniform1f(pu.u_modelW, m.widthHi); }
      }
    }
    let modelMeta = null;

    /* view: {cx, cy (world, cx unbounded), z, W, H, dpr};
       filters: {classMask, y0, y1, all, unnamed, selection, depth: [lo, hi] | null} */
    function draw(view, filters) {
      // Only upload when the archive changes its selection, never while panning.
      if (lastSelection !== filters.selection) {
        lastSelection = filters.selection;
        for (let i = 0; i < N; i++) {
          const k = 4 * i + 2;
          instU[k] = (instU[k] & ~(1 << 18)) | (lastSelection && !lastSelection[i] ? 1 << 18 : 0);
        }
        gl.bindBuffer(gl.ARRAY_BUFFER, instBuf);
        gl.bufferSubData(gl.ARRAY_BUFFER, 0, instU);
        dens.key = "";
      }
      const cw = canvas.width, ch = canvas.height;
      if (!cw || !ch) { ret.pending = 0; return ret; }
      const dpr = view.dpr, Wv = view.W, Hv = view.H, halfW = Wv * 0.5, halfH = Hv * 0.5;
      const z = view.z;
      const S = 256 * Math.pow(2, z);
      const iw = iconWidth(z);

      /* wrecks per area, before anything that samples it */
      if (layer === 3 && densInit()) {
        const fw = Math.ceil(Wv / DENS_STEP), fh = Math.ceil(Hv / DENS_STEP);
        densSize(fw, fh);
        const key = view.cx + "," + view.cy + "," + z + "," + Wv + "," + Hv + "," + filters.classMask + "," + filters.all + "," + filters.y0 + "," + filters.y1 + "," + filters.unnamed + "," + (filters.depth || "");
        if (key !== dens.key) {
          dens.key = key;
          gl.activeTexture(gl.TEXTURE3);
          gl.bindTexture(gl.TEXTURE_2D, blank);         // never sample the surface being drawn
          gl.activeTexture(gl.TEXTURE0);
          gl.bindFramebuffer(gl.FRAMEBUFFER, dens.fbo);
          gl.viewport(0, 0, fw, fh);
          gl.clear(gl.COLOR_BUFFER_BIT);
          gl.enable(gl.BLEND);
          gl.blendFunc(gl.ONE, gl.ONE);
          const D = densProg;
          gl.useProgram(D.p);
          gl.bindVertexArray(densVao);
          setShown(D, filters);
          gl.uniform2f(D.u.u_center, view.cx, view.cy);
          gl.uniform1f(D.u.u_scale, S);
          gl.uniform2f(D.u.u_halfView, halfW, halfH);
          gl.uniform2f(D.u.u_area, fw * DENS_STEP, fh * DENS_STEP);
          gl.uniform1f(D.u.u_norm, (3 / (Math.PI * DENS_KERNEL * DENS_KERNEL)) * dens.gain);
          const m = DENS_KERNEL / S;
          const k0 = Math.floor(view.cx - halfW / S - m), k1 = Math.floor(view.cx + halfW / S + m);
          for (let k = k0; k <= k1; k++) {
            gl.uniform1f(D.u.u_wrap, k);
            gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, N);
          }
          gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA);
          gl.bindFramebuffer(gl.FRAMEBUFFER, null);
        }
        gl.viewport(0, 0, cw, ch);
        lastCW = cw; lastCH = ch;
      }
      if (cw !== lastCW || ch !== lastCH) { lastCW = cw; lastCH = ch; gl.viewport(0, 0, cw, ch); }
      gl.clear(gl.COLOR_BUFFER_BIT);

      // textures beneath the water
      ret.seaPending = 0;
      if (layer === 1 || layer === 2) ret.seaPending = sea ? sea.prepare(4) : 0;
      if (layer === 4 && sea) {
        sea.wantModel();
        const mt = sea.model();
        modelMeta = sea.modelMeta ? sea.modelMeta() : modelMeta;
        gl.activeTexture(gl.TEXTURE2);
        gl.bindTexture(gl.TEXTURE_2D, mt || blank);
      }
      if (layer === 3 && dens.ok) {
        gl.activeTexture(gl.TEXTURE3);
        gl.bindTexture(gl.TEXTURE_2D, dens.tex);
      }
      gl.activeTexture(gl.TEXTURE0);
      let boundTex = null;
      let boundSea = null;
      const useSea = (layer === 1 || layer === 2) && sea && sea.ok;

      /* coast: disjoint cells, written directly without blending */
      const plan = coast.plan(view);
      ret.pending = plan.pending;
      const items = plan.items;
      const cellN = 1 << plan.L;
      const cellPx = S / cellN;
      const m0 = 256 * Math.pow(2, Math.floor(z) - plan.L);
      const m0i = m0 | 0;
      gl.disable(gl.BLEND);
      gl.bindVertexArray(cellVao);
      const seaCell = (P, cx, cy) => {
        if (!useSea) return;
        const sc = sea.cell(plan.L, cx, cy);
        if (sc) {
          if (sc.tex !== boundSea) {
            gl.activeTexture(gl.TEXTURE1);
            gl.bindTexture(gl.TEXTURE_2D, sc.tex);
            gl.activeTexture(gl.TEXTURE0);
            boundSea = sc.tex;
          }
          gl.uniform3f(P.u.u_seaUV, sc.ox, sc.oy, sc.s);
          gl.uniform1f(P.u.u_seaOK, 1);
        } else gl.uniform1f(P.u.u_seaOK, 0);
      };
      if (items.length) {
        const P = coastProg;
        const pu = P.u;
        gl.useProgram(P.p);
        if (Wv !== P.c.W || Hv !== P.c.H) { P.c.W = Wv; P.c.H = Hv; gl.uniform2f(pu.u_invView, 2 / Wv, 2 / Hv); }
        setCellZoom(P, z, dpr, plan.L, m0, true);
        setSea(P, view, S);
        let lastTL = -1;
        for (let i = 0; i < items.length; i++) {
          const it = items[i];
          const t = it.t;
          if (!t || !t.tex) continue;
          const wx = (it.cx + it.wrap * cellN) / cellN, wy = it.cy / cellN;
          const x0 = (wx - view.cx) * S + halfW, y0 = (wy - view.cy) * S + halfH;
          const d = plan.L - t.L;
          const span = 256 / (1 << d);
          const ox = (it.cx - (t.x << d)) * span, oy = (it.cy - (t.y << d)) * span;
          if (t.tex !== boundTex) { gl.bindTexture(gl.TEXTURE_2D, t.tex); boundTex = t.tex; }
          if (t.L !== lastTL) { gl.uniform1f(pu.u_k, S / (256 * (1 << t.L))); lastTL = t.L; }
          gl.uniform4f(pu.u_rect, x0, y0, cellPx, cellPx);
          gl.uniform4f(pu.u_uv, ox, oy, span, span);
          gl.uniform2i(pu.u_base0, it.cx * m0i, it.cy * m0i);
          if (layer) {
            gl.uniform3f(pu.u_cell, it.cx, it.cy, 1 / cellN);
            seaCell(P, it.cx, it.cy);
          }
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
      }
      /* open water: drawn only while something lies beneath it */
      if (layer && plan.waterN) {
        const P = waterProg;
        const pu = P.u;
        gl.useProgram(P.p);
        if (Wv !== P.c.W || Hv !== P.c.H) { P.c.W = Wv; P.c.H = Hv; gl.uniform2f(pu.u_invView, 2 / Wv, 2 / Hv); }
        setCellZoom(P, z, dpr, plan.L, m0, false);
        setSea(P, view, S);
        const wcs = plan.water;
        for (let i = 0; i < plan.waterN; i++) {
          const wc = wcs[i];
          const x0 = ((wc.cx + wc.wrap * cellN) / cellN - view.cx) * S + halfW, y0 = (wc.cy / cellN - view.cy) * S + halfH;
          gl.uniform4f(pu.u_rect, x0, y0, cellPx, cellPx);
          gl.uniform2i(pu.u_base0, wc.cx * m0i, wc.cy * m0i);
          gl.uniform3f(pu.u_cell, wc.cx, wc.cy, 1 / cellN);
          seaCell(P, wc.cx, wc.cy);
          gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
        }
      }

      /* wrecks */
      if (atlasReady) {
        gl.enable(gl.BLEND);
        const Q = wreckProg;
        const qu = Q.u;
        gl.useProgram(Q.p);
        gl.bindVertexArray(wreckVao);
        gl.uniform2f(qu.u_center, view.cx, view.cy);
        gl.uniform1f(qu.u_scale, S);
        if (Wv !== wViewW || Hv !== wViewH) {
          wViewW = Wv; wViewH = Hv;
          gl.uniform2f(qu.u_view, Wv, Hv);
          gl.uniform2f(qu.u_halfView, halfW, halfH);
          gl.uniform2f(qu.u_invView, 2 / Wv, 2 / Hv);
        }
        const wzChanged = z !== wZ;
        const wdChanged = dpr !== wDpr;
        if (wzChanged) {
          wZ = z;
          gl.uniform1f(qu.u_zoom, z);
          gl.uniform1f(qu.u_iconW, iw);
          gl.uniform1f(qu.u_maxMargin, iw * 0.61 + 2.0);
          gl.uniform2f(qu.u_dotR, dotRadius(z, true), dotRadius(z, false));
          gl.uniform1f(qu.u_dotA, Math.min(0.9, 0.42 + 0.075 * Math.max(0, z - 2)));
        }
        if (wdChanged) {
          wDpr = dpr;
          gl.uniform1f(qu.u_dotAA, 0.6 / dpr + 0.2);
        }
        if (wzChanged || wdChanged) gl.uniform1f(qu.u_lod, Math.max(0, Math.log2(144 / (iw * dpr))));
        const bnd = view.band || 0.35;
        if (bnd !== wBand) {
          wBand = bnd;
          gl.uniform1f(qu.u_invBand, 1 / bnd);
        }
        setShown(Q, filters);
        if (atlas !== boundTex) gl.bindTexture(gl.TEXTURE_2D, atlas);
        const x0 = view.cx - halfW / S, x1 = view.cx + halfW / S;
        const m = (iw * 0.61 + 2.0) / S;
        const k0 = Math.floor(x0 - m), k1 = Math.floor(x1 + m);
        for (let k = k0; k <= k1; k++) {
          gl.uniform1f(qu.u_wrap, k);
          gl.drawArraysInstanced(gl.TRIANGLE_STRIP, 0, 4, N);
        }
      }
      gl.bindVertexArray(null);
      return ret;
    }

    function setLayer(n) {
      n = n | 0;
      if (n === 3 && !densInit()) n = 0;
      if (n === layer) return layer;
      layer = n;
      dens.key = "";
      if ((n === 1 || n === 2) && sea) sea.warm();
      if (n === 4 && sea) sea.wantModel();
      opts.onChange && opts.onChange();
      return layer;
    }

    return {
      gl, draw, resize, coast, sea, iconWidth, dotRadius, ICON_ASPECT, STYLE,
      setLayer, layer: () => layer, densityOK: () => densInit(),
      densityRadius: () => DENS_KERNEL,
    };
  }

  window.WARender = { create, iconWidth, dotRadius, ICON_ASPECT, PAPER, ink, STYLE, DEPTH_LEVELS, DEPTH_ALPHA, DENS_KERNEL, HATCH, SCREEN };
})();
