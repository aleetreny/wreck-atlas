/* Orthographic relief. Coordinates in metres, +x east, +y north, +z up.
   Never bridge gaps in a survey with invented triangles. */
(function () {
  "use strict";
  const VS = `#version 300 es
  layout(location=0) in vec3 pos;
  uniform vec2 angle, scale;
  uniform float gain;
  out vec3 p;
  void main(){
    gl_PointSize=3.0;
    p=pos;
    vec2 a=vec2(cos(angle.x),sin(angle.x)), b=vec2(cos(angle.y),sin(angle.y));
    float x=dot(pos.xy,a), y=dot(pos.xy,vec2(-a.y,a.x));
    gl_Position=vec4(x*scale.x,(b.y*y+b.x*pos.z*gain)*scale.y,(-b.x*y+b.y*pos.z*gain)*-.0001,1.);
  }`;
  const FS = `#version 300 es
  precision highp float;
  in vec3 p;
  uniform float span, stepZ, section, mark;
  uniform bool discrete;
  out vec4 ink;
  void main(){
    vec3 n=discrete?vec3(0.,0.,1.):normalize(cross(dFdx(p),dFdy(p)));
    if(n.z<0.) n=-n;
    float light=dot(normalize(n*vec3(3.,3.,1.)),normalize(vec3(-.55,.68,.5)));
    float f=clamp(.52+.73*p.z/span+(light-.45)*.55,0.,1.);
    vec3 paper=mix(vec3(.075,.23,.27),vec3(.59,.76,.70),min(1.,2.*f));
    paper=mix(paper,vec3(1.,.99,.88),max(0.,2.*f-1.));
    float z=p.z/stepZ;
    float edge=abs(fract(z+.5)-.5);
    float line=1.-smoothstep(0.,max(.001,fwidth(z)),edge);
    paper*=1.-.38*line*(1.-smoothstep(.18,.6,fwidth(z)));
    float d=section==0.?p.y:p.x;
    float hair=1.-smoothstep(.15,1.1,abs(d)/max(fwidth(d),.0001));
    if(discrete) paper=mix(vec3(.09,.20,.23),vec3(.48,.66,.59),clamp(.5+p.z/span,0.,1.));
    paper=mix(paper,vec3(.65,.12,.09),hair*.55);
    float rr=length(p.xy), fw=max(fwidth(rr),.0001);
    float ring=1.-smoothstep(.2,1.3,abs(rr-mark)/fw);
    paper=mix(paper,vec3(.65,.12,.09),ring);
    ink=vec4(paper,1.);
  }`;
  function relief(canvas, d) {
    const gl = canvas.getContext("webgl2", { alpha: true, antialias: true, preserveDrawingBuffer: true });
    if (!gl) throw Error("WebGL 2 unavailable");
    const { cols: w, rows: h, scale_m, offset_m, nodata } = d.mesh;
    const bytes = Uint8Array.from(atob(d.samples), (ch) => ch.charCodeAt(0));
    const view = new DataView(bytes.buffer),
      p = new Float32Array(w * h * 3),
      faces = [];
    const width = (w - 1) * d.dx_m,
      height = (h - 1) * d.dy_m;
    let min = Infinity,
      max = -Infinity;
    for (let i = 0; i < w * h; i++) {
      const v = view.getInt16(2 * i, true);
      p[3 * i] = (i % w) * d.dx_m - width / 2;
      p[3 * i + 1] = height / 2 - Math.floor(i / w) * d.dy_m;
      p[3 * i + 2] = v === nodata ? NaN : scale_m * v + offset_m;
      if (v !== nodata) {
        min = Math.min(min, p[3 * i + 2]);
        max = Math.max(max, p[3 * i + 2]);
      }
    }
    const span = Math.max(max - min, 0.01),
      mid = (min + max) / 2;
    for (let i = 2; i < p.length; i += 3) p[i] -= mid;
    const valid = (i) => Number.isFinite(p[3 * i + 2]);
    for (let y = 0; y < h - 1; y++)
      for (let x = 0; x < w - 1; x++) {
        const i = y * w + x;
        if (valid(i) && valid(i + w + 1)) {
          if (valid(i + w)) faces.push(i, i + w, i + w + 1);
          if (valid(i + 1)) faces.push(i, i + w + 1, i + 1);
        } else if (valid(i + 1) && valid(i + w)) {
          if (valid(i)) faces.push(i, i + w, i + 1);
          if (valid(i + w + 1)) faces.push(i + 1, i + w, i + w + 1);
        }
      }
    const discrete = !faces.length;
    if (discrete) for (let i = 0; i < w * h; i++) if (valid(i)) faces.push(i);
    if (!faces.length) throw Error("Empty grid");
    const prog = gl.createProgram();
    for (const [type, src] of [
      [gl.VERTEX_SHADER, VS],
      [gl.FRAGMENT_SHADER, FS],
    ]) {
      const sh = gl.createShader(type);
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      if (!gl.getShaderParameter(sh, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(sh));
      gl.attachShader(prog, sh);
      gl.deleteShader(sh);
    }
    gl.linkProgram(prog);
    gl.useProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(prog));
    const prop = (k) => gl.getUniformLocation(prog, k);
    gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ARRAY_BUFFER, p, gl.STATIC_DRAW);
    gl.enableVertexAttribArray(0);
    gl.vertexAttribPointer(0, 3, gl.FLOAT, false, 0, 0);
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, gl.createBuffer());
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, new Uint32Array(faces), gl.STATIC_DRAW);
    gl.enable(gl.DEPTH_TEST);
    const interval = 10 ** Math.floor(Math.log10(span / 4));
    gl.uniform1i(prop("discrete"), Number(discrete));
    gl.uniform1f(prop("span"), span);
    gl.uniform1f(prop("stepZ"), interval);
    gl.uniform1f(prop("mark"), 0.045 * Math.min(width, height));
    return {
      width,
      height,
      min,
      max,
      span,
      interval,
      discrete,
      render(v) {
        const density = Math.min(2, window.devicePixelRatio || 1);
        const cw = Math.round(canvas.clientWidth * density),
          ch = Math.round(canvas.clientHeight * density);
        if (!cw || !ch) return;
        if (canvas.width !== cw || canvas.height !== ch) {
          canvas.width = cw;
          canvas.height = ch;
        }
        gl.viewport(0, 0, cw, ch);
        gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
        const l = Math.hypot(width, height);
        const screen =
          0.94 * v.zoom * Math.min(cw / l, ch / (Math.sin(v.tilt) * l + Math.cos(v.tilt) * span * v.gain));
        gl.uniform2f(prop("angle"), v.spin, v.tilt);
        gl.uniform2f(prop("scale"), (2 * screen) / cw, (2 * screen) / ch);
        gl.uniform1f(prop("gain"), v.gain);
        gl.uniform1f(prop("section"), v.ns ? 1 : 0);
        gl.drawElements(discrete ? gl.POINTS : gl.TRIANGLES, faces.length, gl.UNSIGNED_INT, 0);
      },
      destroy() {
        gl.getExtension("WEBGL_lose_context")?.loseContext();
      },
    };
  }
  /* a slice through the centre of the survey: depth below the reference level, distance along */
  function section(canvas, d, ns, depthOf) {
    const { elevation_m: z, step_m: step } = ns ? d.north_south : d.west_east;
    const w = canvas.clientWidth,
      h = canvas.clientHeight;
    if (!w || !h) return;
    const ratio = Math.min(3, window.devicePixelRatio || 1);
    canvas.width = w * ratio;
    canvas.height = h * ratio;
    const ctx = canvas.getContext("2d");
    ctx.scale(ratio, ratio);
    const valid = z.filter(Number.isFinite);
    ctx.font = 'italic 11.5px "IM Fell English", Georgia';
    ctx.fillStyle = "#3b352f";
    if (!valid.length) {
      ctx.fillText("No measurements along this line.", 8, h / 2);
      return;
    }
    const lo = Math.min(...valid),
      hi = Math.max(...valid);
    const L = 64, R = 8, T = 8, B = 22;
    const x = (i) => L + ((w - L - R) * i) / (z.length - 1);
    const y = (v) => (lo === hi ? (T + h - B) / 2 : T + ((h - T - B) * (hi - v)) / (hi - lo));
    ctx.lineWidth = 0.6;
    ctx.strokeStyle = "#58473660";
    ctx.textAlign = "right";
    for (const v of lo === hi ? [lo] : [hi, (hi + lo) / 2, lo]) {
      ctx.beginPath();
      ctx.moveTo(L - 3, y(v));
      ctx.lineTo(w - R, y(v));
      ctx.stroke();
      ctx.fillText(depthOf(v), L - 6, y(v) + 4);
    }
    const total = step * (z.length - 1);
    ctx.textAlign = "left";
    ctx.fillText(ns ? "north" : "west", L, h - 6);
    ctx.textAlign = "right";
    ctx.fillText(ns ? "south" : "east", w - R, h - 6);
    ctx.textAlign = "center";
    ctx.fillText(fmtM(total) + " across", (L + w - R) / 2, h - 6);
    // the charted position: the centre of every survey window
    ctx.strokeStyle = "#a52c27";
    ctx.setLineDash([2, 2]);
    ctx.lineWidth = 0.8;
    ctx.beginPath();
    ctx.moveTo((L + w - R) / 2, T);
    ctx.lineTo((L + w - R) / 2, h - B);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.lineWidth = 1.4;
    ctx.strokeStyle = "#3b352f";
    ctx.fillStyle = "rgba(78,112,122,0.22)";
    let start = 0;
    for (let i = 0; i <= z.length; i++) {
      if (Number.isFinite(z[i])) {
        if (start === i) {
          ctx.beginPath();
          ctx.moveTo(x(i), y(z[i]));
        } else ctx.lineTo(x(i), y(z[i]));
      } else {
        if (i > start) {
          ctx.stroke();
          ctx.lineTo(x(i - 1), h - B);
          ctx.lineTo(x(start), h - B);
          ctx.closePath();
          ctx.fill();
        }
        start = i + 1;
      }
    }
  }
  const fmtM = (m) => (m >= 100 ? Math.round(m).toLocaleString("en-US") : m >= 10 ? m.toFixed(0) : m.toFixed(1)) + " m";
  const KIND = {
    multibeam: "multibeam sonar from a ship",
    multibeam_lidar: "sonar from a ship and a laser from the air",
    topobathy_lidar: "a laser from the air",
    blended_mbes_lidar_voidfilled: "sonar and a laser from the air; the provider filled small gaps",
  };
  function datumText(dt) {
    const s = String(dt || "");
    if (/lowest astronomical tide|^LAT/i.test(s)) return "measured from the lowest tide (LAT)";
    if (/BAG native|survey native/i.test(s)) return "measured from the survey’s own reference level";
    if (/newlyn/i.test(s)) return "measured from mean sea level in Britain (Ordnance Datum Newlyn)";
    if (/^NAP$/i.test(s)) return "measured from mean sea level in the Netherlands (NAP)";
    if (/NGF|IGN|GUAD|MART/i.test(s)) return "measured from the French mean sea level (" + s + ")";
    return s ? "measured from " + s : "reference level not recorded";
  }
  /* the measured seabed around a wreck, inside its record: drag to turn, a slice below */
  window.WASoundings = {
    mount(host, { h, b, load, ids, coarse, approximate = false }) {
      const box = h("div", "survey", null, host);
      let j = 0,
        revision = 0,
        dispose = null;
      const nav = h("p", "survey-nav", null, box);
      const prev = b("linklike", "‹ previous", nav, () => read(j - 1));
      const status = h("span", null, null, nav);
      const next = b("linklike", "next ›", nav, () => read(j + 1));
      nav.hidden = ids.length === 1;
      const pane = h("div", null, null, box);
      // stop the drawing when the record is closed
      const watch = setInterval(() => {
        if (!box.isConnected) {
          clearInterval(watch);
          dispose?.();
          dispose = null;
        }
      }, 1000);
      async function read(k) {
        dispose?.();
        dispose = null;
        const ticket = ++revision;
        j = k;
        prev.disabled = j === 0;
        next.disabled = j === ids.length - 1;
        status.textContent = "Survey " + (j + 1) + " of " + ids.length;
        pane.replaceChildren();
        h("p", "rec-note", "Opening the survey…", pane);
        const id = ids[j];
        let d;
        try {
          d = (await load("bed" + Math.floor(id / 8)))[id % 8];
        } catch {
          pane.replaceChildren();
          h("p", "rec-note", "The survey file could not be read.", pane);
          return;
        }
        if (ticket !== revision || !box.isConnected) return;
        pane.replaceChildren();
        const stage = h("div", "survey-stage", null, pane);
        const canvas = h("canvas", "surface", null, stage);
        canvas.setAttribute("aria-label", "The measured seabed in relief. Drag, or use the arrow keys, to turn it.");
        canvas.tabIndex = 0;
        const v = { spin: -0.52, tilt: 0.76, zoom: 1, gain: 1, ns: false };
        let model;
        try {
          model = relief(canvas, d);
        } catch {
          canvas.hidden = true;
          stage.classList.add("no-mesh");
          h("p", "rec-note", "This survey has too few points for a surface; the slice below shows what was measured.", stage);
        }
        // elevations below the reference level read as depths, the others as heights above it,
        // with as many decimals as the relief needs to show its differences
        const zs = d.west_east.elevation_m.concat(d.north_south.elevation_m).filter(Number.isFinite);
        const span = zs.length ? Math.max(...zs) - Math.min(...zs) : 0;
        const dec = span < 0.5 ? 2 : span < 5 ? 1 : 0;
        const m = (e) => Math.abs(e).toLocaleString("en-US", { minimumFractionDigits: dec, maximumFractionDigits: dec }) + " m";
        const depthOf = (e) => (e <= 0 ? m(e) + " deep" : m(e) + " above");
        const tools = h("div", "survey-tools", null, pane);
        const key = h("p", "survey-key", null, pane);
        const slice = h("div", "survey-slice", null, pane);
        const sliceHead = h("p", "survey-slice-head", null, slice);
        const sliceName = h("span", null, null, sliceHead);
        const axisBtn = b("linklike", "north to south", sliceHead, () => axis(!v.ns));
        const graph = h("canvas", "profile", null, slice);
        function axis(vertical) {
          v.ns = vertical;
          sliceName.textContent = (approximate ? "A slice through the survey centre, " : "A slice through the wreck’s position, ") + (vertical ? "north to south" : "west to east");
          axisBtn.textContent = vertical ? "west to east" : "north to south";
          axisBtn.setAttribute("aria-label", "Show the slice from " + axisBtn.textContent);
          const z = (vertical ? d.north_south : d.west_east).elevation_m.filter(Number.isFinite);
          graph.setAttribute("aria-label", (vertical ? "North to south" : "West to east") + " slice of the seabed. " + (z.length ? depthOf(Math.max(...z)) + " to " + depthOf(Math.min(...z)) + "." : "No samples."));
          section(graph, d, v.ns, depthOf);
          redraw();
        }
        function redraw() {
          if (model) model.render(v);
        }
        function rotate(dx, dy) {
          v.spin += dx * 0.01;
          v.tilt = Math.min(Math.PI / 2, Math.max(0.1, v.tilt + dy * 0.009));
          redraw();
        }
        if (model) {
          const auto = Math.max(1, Math.min(12, Math.round((0.14 * model.width) / model.span)));
          v.gain = auto;
          b("ink-action", "Turn", tools, () => rotate(78, 0)).title = "Turn the seabed an eighth of a circle";
          const plan = b("ink-action", "From above", tools, () => {
            const above = v.tilt > 1.5;
            Object.assign(v, above ? { tilt: 0.76, spin: -0.52 } : { tilt: Math.PI / 2, spin: 0 });
            plan.textContent = above ? "From above" : "At an angle";
            redraw();
          });
          const gain = b("ink-action", "Real heights", tools, () => {
            v.gain = v.gain === 1 ? auto : 1;
            gain.textContent = v.gain === 1 ? "Stretch heights" : "Real heights";
            keyLine();
            redraw();
          });
          gain.hidden = auto === 1;
          const keyLine = () => {
            key.replaceChildren();
            const ramp = h("span", "survey-ramp", null, key);
            ramp.setAttribute("aria-hidden", "true");
            key.append(model.max <= 0 ? " darker is deeper: from " + m(model.max) + " to " + m(model.min) + " deep. " : " darker is deeper: from " + depthOf(model.max) + " to " + depthOf(model.min) + ". ");
            key.append(v.gain > 1 ? "Heights are stretched " + v.gain + " times so that small shapes show. " : "Heights at their real scale. ");
            key.append(approximate ? "The red ring marks the centre of the survey window." : "The red ring marks the wreck’s charted position.");
          };
          keyLine();
          canvas.onkeydown = (e) => {
            const delta = { ArrowUp: [0, 20], ArrowDown: [0, -20], ArrowLeft: [-20, 0], ArrowRight: [20, 0] }[e.key];
            if (delta) {
              e.preventDefault();
              e.stopPropagation();
              rotate(...delta);
            }
          };
          // a phone scrolls the record with a vertical stroke, so only a sideways stroke turns it there
          canvas.style.touchAction = coarse ? "pan-y" : "none";
          let px, py;
          canvas.onpointerdown = (e) => {
            canvas.setPointerCapture(e.pointerId);
            px = e.clientX;
            py = e.clientY;
          };
          canvas.onpointermove = (e) => {
            if (!canvas.hasPointerCapture(e.pointerId)) return;
            rotate(e.clientX - px, e.pointerType === "touch" ? 0 : e.clientY - py);
            px = e.clientX;
            py = e.clientY;
          };
          h("p", "survey-hint", (coarse ? "Slide sideways" : "Drag") + " on the seabed to turn it.", stage);
        }
        const width = (d.mesh.cols - 1) * d.dx_m;
        h(
          "p",
          "rec-note",
          "Measured with " + (KIND[d.source_kind] || d.source_kind) + ": a square of about " + fmtM(width) + " a side, one depth every " + fmtM(d.dx_m) +
            ", " + (d.coverage >= 0.995 ? "covering all of it" : "covering " + Math.round(d.coverage * 100) + " % of it (blank parts have no measurements)") +
            ". Depths are " + datumText(d.datum) + ". The shape of the seabed alone cannot prove that a hull lies there.",
          pane,
        );
        h("p", "rec-credit", d.credit + " · survey " + (d.survey || d.product) + " · " + d.rid, pane);
        const observer = new ResizeObserver(() => axis(v.ns));
        observer.observe(graph);
        observer.observe(stage);
        dispose = () => {
          observer.disconnect();
          model?.destroy();
        };
        axis(false);
      }
      read(0);
    },
  };
})();
