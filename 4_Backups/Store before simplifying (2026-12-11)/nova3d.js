// 3D products: a small WebGL renderer with the models built in code, so it needs no library, files or internet.
// view3d(key) makes a <canvas>; one shared WebGL canvas draws every model and is copied into each of them.
const Nova3D = (() => {
  // ---------- mesh building ----------
  // A mesh is a flat list of triangles: position (3), normal (3), color (3), glow (1) per corner.
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255);
  const sub = (a, b) => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
  const add = (a, b) => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];
  const cross = (a, b) => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
  const norm = (a) => { const l = Math.hypot(...a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
  const sgnPow = (v, e) => Math.sign(v) * Math.abs(v) ** e;
  const { sin, cos, PI } = Math;

  class Mesh {
    constructor() { this.v = []; }
    // Any surface given as fn(u, v) -> [x, y, z] with u, v in 0..1.
    surf(nu, nv, fn, color, glow = 0) {
      const tint = typeof color === 'function' ? color : () => color;
      const E = 0.004, at = [];
      for (let i = 0; i <= nu; i++) for (let j = 0; j <= nv; j++) {
        const u = i / nu, v = j / nv;
        const cu = Math.min(Math.max(u, 2 * E), 1 - 2 * E), cv = Math.min(Math.max(v, 2 * E), 1 - 2 * E);
        const n = norm(cross(sub(fn(cu + E, cv), fn(cu - E, cv)), sub(fn(cu, cv + E), fn(cu, cv - E))));
        at.push([...fn(u, v), ...n, ...tint(u, v), glow]);
      }
      const id = (i, j) => at[i * (nv + 1) + j];
      for (let i = 0; i < nu; i++) for (let j = 0; j < nv; j++)
        this.v.push(...id(i, j), ...id(i + 1, j), ...id(i + 1, j + 1), ...id(i, j), ...id(i + 1, j + 1), ...id(i, j + 1));
      return this;
    }
    // Rounded box / ellipsoid: e = 1 is an ellipsoid, e near 0 is a sharp box.
    blob([x, y, z], [a, b, c], e, color, glow = 0, n = 18) {
      return this.surf(n, n * 2, (u, v) => {
        const p = (u - 0.5) * PI, t = v * 2 * PI;
        return [x + a * sgnPow(cos(p), e) * sgnPow(cos(t), e), y + b * sgnPow(sin(p), e), z + c * sgnPow(cos(p), e) * sgnPow(sin(t), e)];
      }, color, glow);
    }
    box([x, y, z], [a, b, c], color, glow = 0) {
      const face = (o, p, q) => this.surf(1, 1, (u, v) => add([x, y, z], add(o, add(p.map((k) => k * (2 * u - 1)), q.map((k) => k * (2 * v - 1))))), color, glow);
      face([0, 0, c], [a, 0, 0], [0, b, 0]); face([0, 0, -c], [a, 0, 0], [0, b, 0]);
      face([a, 0, 0], [0, b, 0], [0, 0, c]); face([-a, 0, 0], [0, b, 0], [0, 0, c]);
      face([0, b, 0], [a, 0, 0], [0, 0, c]); face([0, -b, 0], [a, 0, 0], [0, 0, c]);
      return this;
    }
    // Tube with radius r (or r x r2, for a flat band) along path(t); ref: a direction never parallel to it.
    tube(n, path, r, color, { r2 = r, ref = [0, 0, 1], m = 10, glow = 0 } = {}) {
      return this.surf(n, m, (u, v) => {
        const d = norm(sub(path(u + 0.002), path(u - 0.002)));
        const s = norm(cross(d, ref)), w = cross(s, d), t = v * 2 * PI;
        return add(path(u), add(s.map((k) => k * cos(t) * r), w.map((k) => k * sin(t) * r2)));
      }, color, glow);
    }
    // Spin a profile [[along, radius], ...] round the x axis, starting at `o` and facing dir (1 or -1).
    latheX(o, dir, profile, color, glow = 0) {
      const k = profile.length - 1;
      return this.surf(k * 2, 28, (u, v) => {
        const f = Math.min(u * k, k - 1e-6), i = Math.floor(f), w = f - i;
        const a = profile[i][0] + (profile[i + 1][0] - profile[i][0]) * w, r = profile[i][1] + (profile[i + 1][1] - profile[i][1]) * w;
        return add(o, [dir * a, r * cos(v * 2 * PI), r * sin(v * 2 * PI)]);
      }, color, glow);
    }
    // Centre the model and scale it to a radius of 1.
    done() {
      const lo = [9, 9, 9], hi = [-9, -9, -9], v = this.v;
      for (let i = 0; i < v.length; i += 10) for (let k = 0; k < 3; k++) { lo[k] = Math.min(lo[k], v[i + k]); hi[k] = Math.max(hi[k], v[i + k]); }
      const c = lo.map((l, k) => (l + hi[k]) / 2);
      let r = 0;
      for (let i = 0; i < v.length; i += 10) r = Math.max(r, Math.hypot(v[i] - c[0], v[i + 1] - c[1], v[i + 2] - c[2]));
      for (let i = 0; i < v.length; i += 10) for (let k = 0; k < 3; k++) v[i + k] = (v[i + k] - c[k]) / r;
      return new Float32Array(v);
    }
  }

  // ---------- the products ----------
  function headphones({ body = '#22212e', pad = '#12121a', accent = '#8b8b9c', band = body, cup = 0.4, deep = 0.24, mic = false, cable = false, ring = 0 } = {}) {
    const m = new Mesh(), B = hex(body), P = hex(pad), A = hex(accent), W = 0.74;
    const arc = (r, y = 0.1) => (t) => { const a = PI * (1 - t); return [r * cos(a), y + r * 1.02 * sin(a), 0]; };
    m.tube(48, arc(W + 0.06), 0.035, hex(band), { r2: 0.13 });
    m.tube(40, (t) => arc(W - 0.005)(0.14 + t * 0.72), 0.05, P, { r2: 0.12 });
    for (const s of [-1, 1]) {
      const x = s * (W + 0.06);
      m.tube(10, (t) => [x, 0.14 - t * 0.2, 0], 0.03, A, { r2: 0.07 });                    // slider
      for (const z of [-1, 1]) m.tube(14, (t) => [x, -0.1 - sin(t * PI / 2) * 0.17, z * (0.05 + (cup + 0.02) * sin(t * PI / 2) * 0.98)], 0.026, A, { ref: [1, 0, 0] });  // yoke
      const o = [s * (W - 0.08), -0.28, 0];
      m.latheX(o, s, [[0, cup * 0.55], [0, cup * 0.98], [deep * 0.5, cup], [deep * 0.85, cup * 0.9], [deep, cup * 0.66], [deep, 0]], B);
      m.latheX(o, s, [[deep + 0.004, cup * 0.62], [deep + 0.02, cup * 0.56], [deep + 0.02, 0]], A, ring);
      m.latheX(o, s, [[deep + 0.022, cup * 0.4], [deep + 0.032, cup * 0.36], [deep + 0.032, 0]], B);
      m.surf(36, 14, (u, v) => {                                                           // ear cushion
        const a = u * 2 * PI, b = v * 2 * PI, r = cup * 0.74 + cup * 0.24 * cos(b);
        return [o[0] - s * (0.05 - 0.08 * sin(b)), o[1] + r * cos(a), r * sin(a)];
      }, P);
    }
    if (mic) {
      const p = (t) => [-W + 0.02 + t * 0.34, -0.42 - sin(t * PI / 2) * 0.32, 0.24 + sin(t * PI / 2) * 0.52];
      m.tube(24, p, 0.022, P, { ref: [0, 1, 0.3] });
      m.blob(p(1), [0.09, 0.055, 0.06], 0.8, P, 0, 12);
    }
    if (cable) {
      m.tube(170, (t) => [-W + 0.02 + t * 0.5 + 0.05 * cos(t * 90), -0.66 - t * 0.34 + 0.05 * sin(t * 90), 0.04 * sin(t * 9)], 0.014, P, { m: 6, ref: [0.2, 0.1, 1] });
    }
    return m.done();
  }

  function earbuds() {
    const m = new Mesh(), W = hex('#eef0f4'), D = hex('#2c2d38'), G = hex('#c5c9d2');
    m.blob([0, -0.42, 0], [0.66, 0.28, 0.5], 0.55, W, 0, 24);
    m.blob([0, -0.2, 0], [0.56, 0.07, 0.42], 0.5, D);
    m.surf(16, 32, (u, v) => {                                                              // open lid
      const p = u * PI / 2, t = v * 2 * PI, x = 0.66 * sgnPow(cos(p), 0.55) * sgnPow(cos(t), 0.55), z = 0.5 * sgnPow(cos(p), 0.55) * sgnPow(sin(t), 0.55), y = 0.2 * sgnPow(sin(p), 0.55);
      const a = -1.75; return [x, -0.1 + y * cos(a) - (z + 0.5) * sin(a) * 1, -0.5 + y * sin(a) + (z + 0.5) * cos(a)];
    }, W);
    m.blob([0, -0.44, 0.49], [0.04, 0.02, 0.02], 1, hex('#4bde9f'), 1, 8);
    for (const s of [-1, 1]) {
      const x = s * 0.31;
      m.blob([x, 0.1, 0.02], [0.2, 0.23, 0.18], 0.85, W);
      m.blob([x - s * 0.13, 0.04, 0.16], [0.11, 0.11, 0.1], 1, G);
      m.blob([x - s * 0.2, 0, 0.25], [0.085, 0.1, 0.085], 0.9, D);
      m.tube(12, (t) => [x + s * 0.05 * t, 0.28 + 0.13 * sin(t * PI), 0.02 - 0.14 * t], 0.028, D, { ref: [1, 0, 0.3] });
    }
    return m.done();
  }

  function keyboard() {
    const m = new Mesh(), hue = (h) => [0, 2 / 3, 1 / 3].map((o) => 0.5 + 0.45 * cos(2 * PI * (h + o)));
    m.blob([0, 0, 0], [1.16, 0.075, 0.44], 0.12, hex('#20202b'), 0, 22);
    m.box([0, 0.066, 0], [1.1, 0.012, 0.39], hex('#0e0e15'));
    const rows = [[1, 0.5, 1, 1, 1, 1, 0.5, 1, 1, 1, 1, 0.5, 1, 1, 1, 1], Array(13).fill(1).concat(2), [1.5, ...Array(12).fill(1), 1.5], [1.75, ...Array(11).fill(1), 2.25], [2.25, ...Array(10).fill(1), 2.75], [1.25, 1.25, 1.25, 6.25, 1.25, 1.25, 1.25, 1.25]];
    const U = 0.118;
    rows.forEach((r, i) => {
      let x = -1.08; const z = -0.325 + i * 0.13;
      const scale = (15 * U) / (r.reduce((a, b) => a + b, 0) * U);
      r.forEach((w, j) => {
        const len = w * U * scale;
        if (!(i === 0 && w === 0.5)) key(x + len / 2, z, len, j);
        x += len;
      });
      if (i !== 3) for (let j = 0; j < 3; j++) if (i !== 4 || j === 1) key(0.77 + j * U + U / 2, z, U, 14 + j);
    });
    function key(x, z, len) {
      const c = hue((x + 1) * 0.42 + z * 0.4);
      m.box([x, 0.085, z], [len / 2 - 0.006, 0.006, 0.056], c, 0.9);
      m.surf(3, 8, (u, v) => {                                                             // key cap: narrower at the top
        const a = [[1, 0], [0.84, 0.95], [0.78, 1], [0, 1]][Math.round(u * 3)], t = v * 2 * PI + PI / 4;
        const q = (k) => Math.max(-1, Math.min(1, k * 1.42));
        return [x + (len / 2 - 0.012) * a[0] * q(cos(t)), 0.09 + 0.06 * a[1], z + 0.05 * a[0] * q(sin(t))];
      }, (u) => (u > 0.5 ? hex('#34343f') : hex('#292933')), 0);
      m.box([x, 0.152, z], [Math.min(0.018, len / 4), 0.002, 0.016], c, 0.85);
    }
    return m.done();
  }

  const screenTint = (a, b, c) => (u, v) => {
    const wave = v < 0.32 + 0.12 * sin(u * 5) ? 1 : 0;
    return [0, 1, 2].map((k) => a[k] + (b[k] - a[k]) * (u * 0.5 + v * 0.5) + wave * (c[k] - 0.3) * 0.25);
  };
  const SCREEN = screenTint(hex('#2b2160'), hex('#8a6bff'), hex('#ff9fd0'));

  function monitor() {
    const m = new Mesh(), D = hex('#1c1b26'), G = hex('#33323f'), R = hex('#d8392f');
    m.blob([0, 0.34, 0], [1.06, 0.62, 0.045], 0.08, D, 0, 22);
    m.blob([0, 0.32, -0.06], [0.5, 0.34, 0.08], 0.35, G);
    m.surf(24, 18, (u, v) => [-1.015 + 2.03 * u, -0.2 + 1.13 * v, 0.048], SCREEN, 0.85);
    m.box([0, -0.235, 0.048], [0.12, 0.012, 0.006], hex('#8f8ca5'));
    m.tube(14, (t) => [0, 0.3 - t * 1.05, -0.13 - 0.03 * sin(t * PI)], 0.1, D, { r2: 0.045 });
    m.surf(1, 24, (u, v) => [0.07 * cos(v * 2 * PI), -0.28 + 0.07 * sin(v * 2 * PI), -0.06 - 0.03 * u], R);
    m.surf(4, 40, (u, v) => { const r = [0, 1, 1, 0.96, 0][Math.round(u * 4)], y = [-0.8, -0.8, -0.77, -0.745, -0.74][Math.round(u * 4)]; return [0.46 * r * cos(v * 2 * PI), y, 0.02 + 0.3 * r * sin(v * 2 * PI)]; }, D);
    m.surf(1, 40, (u, v) => [(0.38 + 0.02 * u) * cos(v * 2 * PI), -0.738, 0.02 + (0.23 + 0.02 * u) * sin(v * 2 * PI)], R, 0.5);
    return m.done();
  }

  function laptop() {
    const m = new Mesh(), S = hex('#b9bcc9'), D = hex('#23232e');
    m.blob([0, -0.4, 0.1], [1, 0.04, 0.66], 0.1, S, 0, 22);
    for (let i = 0; i < 5; i++) for (let j = 0; j < 13; j++) m.box([-0.83 + j * 0.138, -0.352, -0.36 + i * 0.12], [0.058, 0.008, 0.048], D);
    m.box([0, -0.358, 0.5], [0.28, 0.003, 0.17], hex('#9ea2b2'));
    const L = (x, y, z) => { const a = -0.28; return [x, -0.38 + y * cos(a) - z * sin(a), -0.55 + y * sin(a) + z * cos(a)]; };
    m.surf(22, 44, (u, v) => { const p = (u - 0.5) * PI, t = v * 2 * PI, e = 0.1; return L(sgnPow(cos(p), e) * sgnPow(cos(t), e), 0.66 + 0.64 * sgnPow(sin(p), e), 0.03 * sgnPow(cos(p), e) * sgnPow(sin(t), e)); }, D);
    m.surf(20, 16, (u, v) => L(-0.94 + 1.88 * u, 0.08 + 1.16 * v, 0.034), SCREEN, 0.85);
    return m.done();
  }

  const BUILD = {
    'maono-au-mh601': () => headphones({ body: '#26262f', accent: '#b9bcc8', cup: 0.42, cable: true }),
    'hyperx-cloud-iii': () => headphones({ body: '#1d1d25', accent: '#d4232f', cup: 0.43, deep: 0.26, mic: true }),
    'samsung-galaxy-buds-fe': earbuds,
    'logitech-g435': () => headphones({ body: '#2b2d3a', pad: '#191a22', accent: '#d7f04a', cup: 0.41, deep: 0.28 }),
    'razer-blackshark-v2-x': () => headphones({ body: '#17181d', accent: '#3fd455', cup: 0.42, deep: 0.22, mic: true, ring: 0.45 }),
    'sony-wh-ch520': () => headphones({ body: '#e9e2d8', pad: '#cfc5b8', accent: '#d8cfc2', cup: 0.33, deep: 0.18 }),
    'logitech-g-pro-x-keyboard': keyboard,
    'asus-tuf-vg27aq': monitor,
    headphones: () => headphones({ body: '#2d2a45', accent: '#a190ff', cup: 0.42 }),
    keyboards: keyboard, monitors: monitor, laptops: laptop,
  };
  const FLAT = new Set(['logitech-g-pro-x-keyboard', 'keyboards']);  // seen from above at the start

  // ---------- drawing ----------
  let gl = null, glCanvas = null, loc = null;
  const buffers = {};
  const MAX = 1400;

  function init() {
    glCanvas = document.createElement('canvas');
    glCanvas.width = glCanvas.height = MAX;
    gl = glCanvas.getContext('webgl', { alpha: true, antialias: true, premultipliedAlpha: true });
    if (!gl) return false;
    const compile = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(s)); return s; };
    const prog = gl.createProgram();
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, `
      attribute vec3 aP, aN; attribute vec4 aC; uniform mat3 uR; uniform float uA, uZ; varying vec3 vN, vP; varying vec4 vC;
      void main() { vec3 q = uR * aP * uZ; vP = q; vN = uR * aN; vC = aC; float z = q.z - 3.6;
        float f = uA > 1. ? 2.75 / uA : 2.75; gl_Position = vec4(q.x * f, q.y * f * uA, -1.01 * z - .2, -z); }`));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, `
      precision mediump float; varying vec3 vN, vP; varying vec4 vC; uniform vec3 uGlow;
      void main() { vec3 n = normalize(vN), e = normalize(vec3(0., 0., 3.6) - vP); if (dot(n, e) < 0.) n = -n;
        vec3 l = normalize(vec3(-.5, .9, .8)), h = normalize(l + e);
        float d = max(dot(n, l), 0.), s = pow(max(dot(n, h), 0.), 42.), rim = pow(1. - max(dot(n, e), 0.), 3.);
        float fill = max(dot(n, normalize(vec3(.9, -.1, .4))), 0.);
        vec3 c = vC.rgb * (.42 + .26 * n.y * .5 + .75 * d + .22 * fill) + vec3(.34) * s + uGlow * rim * .55;
        gl_FragColor = vec4(mix(c, vC.rgb * 1.08, vC.a), 1.); }`));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    gl.enable(gl.DEPTH_TEST); gl.enable(gl.SCISSOR_TEST); gl.clearColor(0, 0, 0, 0);
    loc = { p: gl.getAttribLocation(prog, 'aP'), n: gl.getAttribLocation(prog, 'aN'), c: gl.getAttribLocation(prog, 'aC'),
      R: gl.getUniformLocation(prog, 'uR'), A: gl.getUniformLocation(prog, 'uA'), Z: gl.getUniformLocation(prog, 'uZ'), G: gl.getUniformLocation(prog, 'uGlow') };
    [loc.p, loc.n, loc.c].forEach((a) => gl.enableVertexAttribArray(a));
    return true;
  }

  function buffer(key) {
    if (!buffers[key]) {
      const data = BUILD[key]();
      buffers[key] = { b: gl.createBuffer(), n: data.length / 10 };
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers[key].b);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    }
    return buffers[key];
  }

  // 3x3 rotations, row by row
  const mul = (a, b) => [0, 1, 2].flatMap((r) => [0, 1, 2].map((c) => a[r * 3] * b[c] + a[r * 3 + 1] * b[3 + c] + a[r * 3 + 2] * b[6 + c]));
  const rx = (a) => [1, 0, 0, 0, cos(a), -sin(a), 0, sin(a), cos(a)];
  const ry = (a) => [cos(a), 0, sin(a), 0, 1, 0, -sin(a), 0, cos(a)];
  const rz = (a) => [cos(a), -sin(a), 0, sin(a), cos(a), 0, 0, 0, 1];
  const tilt = (key) => rx(FLAT.has(key) ? 0.95 : 0.22);

  const turned = {};  // key -> { R, zoom } once somebody has turned the big model by hand
  const pose = (key, t) => turned[key] || (turned[key] = { R: mul(tilt(key), ry(-0.5 + t)), zoom: 1 });
  const spin = () => performance.now() / 2600;
  // Turn around the screen's own axes, so any orientation can be reached. Angles in radians.
  function rotate(key, yaw, pitch, roll = 0) {
    const p = pose(key, spin());
    let R = mul(rz(roll), mul(ry(yaw), mul(rx(pitch), p.R)));
    const a = norm(R.slice(0, 3)), b0 = R.slice(3, 6), d = a[0] * b0[0] + a[1] * b0[1] + a[2] * b0[2];  // keep it a clean rotation
    const b = norm(sub(b0, a.map((k) => k * d)));
    p.R = [...a, ...b, ...cross(a, b)];
  }
  const zoom = (key, f) => { const p = pose(key, spin()); p.zoom = Math.min(1.8, Math.max(0.6, p.zoom * f)); };
  const reset = (key) => { delete turned[key]; };

  function draw(cv, glow) {
    const key = cv.dataset.model, w0 = cv.clientWidth, h0 = cv.clientHeight;
    if (!BUILD[key] || !w0 || !h0) return;
    const k = Math.min(window.devicePixelRatio || 1, 2, MAX / Math.max(w0, h0));
    const w = Math.round(w0 * k), h = Math.round(h0 * k);
    if (cv.width !== w || cv.height !== h) { cv.width = w; cv.height = h; }
    const { b, n } = buffer(key);
    const mine = cv.dataset.big !== undefined && turned[key];
    const R = mine ? mine.R : mul(tilt(key), ry(-0.5 + spin()));
    gl.viewport(0, 0, w, h); gl.scissor(0, 0, w, h);
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
    gl.bindBuffer(gl.ARRAY_BUFFER, b);
    gl.vertexAttribPointer(loc.p, 3, gl.FLOAT, false, 40, 0);
    gl.vertexAttribPointer(loc.n, 3, gl.FLOAT, false, 40, 12);
    gl.vertexAttribPointer(loc.c, 4, gl.FLOAT, false, 40, 24);
    gl.uniformMatrix3fv(loc.R, false, [R[0], R[3], R[6], R[1], R[4], R[7], R[2], R[5], R[8]]);
    gl.uniform1f(loc.A, w / h); gl.uniform1f(loc.Z, mine ? mine.zoom : 1); gl.uniform3fv(loc.G, glow);
    gl.drawArrays(gl.TRIANGLES, 0, n);
    const ctx = cv.getContext('2d');
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(glCanvas, 0, MAX - h, w, h, 0, 0, w, h);
  }

  function frame() {
    const list = document.querySelectorAll('canvas.p3d');
    if (list.length) {
      const glow = hex((getComputedStyle(document.body).getPropertyValue('--glow').trim() || '#a190ff').slice(0, 7));
      list.forEach((cv) => draw(cv, glow));
    }
    requestAnimationFrame(frame);
  }

  // Mouse or touch: drag turns, Shift + drag (or the right button) rolls, the wheel zooms.
  let drag = null;
  addEventListener('pointerdown', (e) => {
    const v = e.target.closest && e.target.closest('.viewer');
    if (v) { drag = { key: v.dataset.model, x: e.clientX, y: e.clientY, roll: e.button === 2 }; e.preventDefault(); }
  });
  addEventListener('pointermove', (e) => {
    if (!drag) return;
    const dx = (e.clientX - drag.x) / 120, dy = (e.clientY - drag.y) / 120;
    drag.x = e.clientX; drag.y = e.clientY;
    drag.roll || e.shiftKey ? rotate(drag.key, 0, 0, -dx) : rotate(drag.key, dx, dy);
  });
  addEventListener('pointerup', () => { drag = null; });
  addEventListener('contextmenu', (e) => { if (e.target.closest('.viewer')) e.preventDefault(); });
  addEventListener('wheel', (e) => { const v = e.target.closest && e.target.closest('.viewer'); if (v) { e.preventDefault(); zoom(v.dataset.model, e.deltaY < 0 ? 1.08 : 0.93); } }, { passive: false });

  let ok = false;
  try { ok = init(); } catch (err) { console.error('3D is not available:', err); }
  if (ok) requestAnimationFrame(frame);
  return { ok, rotate, zoom, reset, models: Object.keys(BUILD) };
})();

// The 3D model of a product or category; its flat drawing is the fallback when WebGL is missing.
function view3d(key, style = '', { big = false } = {}) {
  if (Nova3D.ok && Nova3D.models.includes(key)) return `<canvas class="p3d" data-model="${key}"${big ? ' data-big' : ''} style="${style}"></canvas>`;
  const item = PRODUCTS.find((p) => p.id === key) || CATEGORIES.find((c) => c.id === key);
  return `<img src="${item ? item.ill : ''}" style="${style}" alt="">`;
}
