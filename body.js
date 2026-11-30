// Yui's body: an outer shell with a living nerve network inside, drawn on the graphics card.
// It reads "mood" and "level" from ui.html. Right-drag rotates, the mouse wheel zooms.
(() => {
// ---------- settings (edit these) ----------
const SHELL_NODES = 1400;     // dots on the outer shell
const NEURONS = 60;           // nerve cells inside (63 at most)
const FINE_FIBRES = 750;      // thin background nerves
const GLOW = 0.65;            // strength of the soft light around her
const FPS = 40;
// How each state looks: spin, breathing speed, depth of movement, signals per second, brightness
const LOOKS = {
  loading:   { spin: .05, breath: .7,  wave: .025, fire: 1,   shell: 1,   light: .4 },
  idle:      { spin: .08, breath: 1.1, wave: .04,  fire: 4,   shell: 4,   light: .68 },
  listening: { spin: .05, breath: 1.7, wave: .05,  fire: 12,  shell: 10,  light: .85 },
  thinking:  { spin: .26, breath: 2.4, wave: .08,  fire: 30,  shell: 35,  light: .72 },
  speaking:  { spin: .12, breath: 1.5, wave: .055, fire: 20,  shell: 16,  light: .9 },
};

const canvas = document.getElementById("body");
const floating = new URLSearchParams(location.search).has("mini");  // see-through background
const gl = canvas.getContext("webgl2", { alpha: floating, premultipliedAlpha: true, antialias: false });
if (!gl) { document.getElementById("hint").textContent = "This browser can't draw Yui's body (WebGL 2 is off)."; return; }

// The same random numbers every time, so her brain keeps its shape
let seed = 20261130;
const random = () => {
  seed = seed + 0x6D2B79F5 | 0;
  let t = Math.imul(seed ^ seed >>> 15, 1 | seed);
  t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
  return ((t ^ t >>> 14) >>> 0) / 4294967296;
};
const between = (a, b) => a + random() * (b - a);
const add = (a, b, s = 1) => [a[0] + b[0] * s, a[1] + b[1] * s, a[2] + b[2] * s];
const sub = (a, b) => add(a, b, -1);
const len = a => Math.hypot(a[0], a[1], a[2]);
const unit = a => { const l = len(a) || 1; return [a[0] / l, a[1] / l, a[2] / l]; };
const direction = () => unit([between(-1, 1), between(-1, 1), between(-1, 1)]);
const inBall = r => { const d = direction(), k = Math.cbrt(random()) * r; return [d[0] * k, d[1] * k, d[2] * k]; };

// ---------- building the body ----------
const lines = [];   // 6 corners per piece of nerve
const dots = [];    // x y z, size, brightness, kind, cell, seed
const CORNERS = [[0, -1], [0, 1], [1, -1], [1, -1], [0, 1], [1, 1]];
function line(a, b, wa, wb, bright, cell = 63, tone = 0) {
  const phase = random() * 6.28;
  for (const [end, side] of CORNERS) lines.push(...a, ...b, end, side, wa, wb, bright, cell, tone, phase);
}
function dot(p, size, bright, kind, cell = 63) { dots.push(...p, size, bright, kind, cell, random() * 6.28); }

// 1. outer shell
const shell = [];
while (shell.length < SHELL_NODES) {
  const y = between(-1, 1), a = random() * 6.2832, r = Math.sqrt(1 - y * y);
  const x = r * Math.cos(a), z = r * Math.sin(a);
  const clump = Math.sin(4 * x + 1) + Math.sin(5 * y + 2) + Math.sin(4.5 * z) + Math.sin(7 * (x - z));
  if (random() > .22 + Math.max(0, clump) * .5) continue;
  const d = between(.94, 1.03);
  shell.push([x * d, y * d, z * d]);
}
const shellNear = shell.map(() => []);
shell.forEach((n, i) => {
  shell.map((m, j) => [j, len(sub(n, m)) ** 2]).filter(([j, d]) => j !== i && d < .08)
    .sort((a, b) => a[1] - b[1]).slice(0, 7).forEach(([j]) => {
      if (shellNear[i].includes(j)) return;
      shellNear[i].push(j); shellNear[j].push(i);
      line(n, shell[j], .0017, .0017, .27, 63, 1);
    });
  const big = random() < .05;
  dot(n, big ? .016 : .008, big ? .9 : .55, 0);
});

// 2. nerve cells
const cells = [[.04, .02, 0]];
for (let tries = 0; cells.length < Math.min(NEURONS, 63) && tries < 20000; tries++) {
  const p = inBall(.78);
  if (cells.every(c => len(sub(c, p)) > .24)) cells.push(p);
}
// a wandering, branching nerve (dendrite) that gets thinner as it grows
function branch(from, way, steps, width, bright, cell, depth) {
  let p = from;
  for (let i = 0; i < steps; i++) {
    way = unit(add(way, direction(), .55));
    if (len(p) > .84) way = unit(add(way, p, -.9));
    const next = add(p, way, between(.022, .04));
    const w = width * (1 - i / steps), w2 = width * (1 - (i + 1) / steps);
    line(p, next, w + .0007, w2 + .0007, bright, cell);
    p = next;
    if (depth > 0 && random() < .24)
      branch(p, unit(add(way, direction(), 1.1)), Math.ceil((steps - i) * .8), w2 * .75, bright * .85, cell, depth - 1);
  }
  if (random() < .35) dot(p, .011, .8, 0, cell);
}
cells.forEach((c, i) => {
  const hub = i === 0, size = hub ? .2 : between(.055, .115);
  dot(c, size, 0.55, 1, i);
  dot(c, size * .35, 1, 0, i);
  for (let k = 0; k < (hub ? 16 : 6); k++)
    branch(c, direction(), Math.floor(between(6, hub ? 17 : 11)), size * (hub ? .11 : .13), .5, i, 2);
});

// 3. long nerves (axons) that join the cells, signals travel along these
const paths = [], links = cells.map(() => []);
function wiggle(a, b, amount, levels) {
  if (levels === 0) return [a, b];
  const middle = add(add(a, b).map(v => v / 2), direction(), len(sub(b, a)) * amount);
  return [...wiggle(a, middle, amount, levels - 1), ...wiggle(middle, b, amount, levels - 1).slice(1)];
}
function join(i, j) {
  if (i === j || links[i].some(l => l.to === j)) return;
  const points = wiggle(cells[i], cells[j], .17, 5), n = points.length - 1;
  const strand = add([0, 0, 0], direction(), .014);
  for (let k = 0; k < n; k++) {
    const thick = s => .0014 + .011 * Math.pow(Math.abs(s / n * 2 - 1), 3);
    line(points[k], points[k + 1], thick(k), thick(k + 1), .62, k < n / 2 ? i : j);
    const side = s => add(points[s], strand, Math.sin(s / n * Math.PI));
    line(side(k), side(k + 1), .001, .001, .25, k < n / 2 ? i : j);
  }
  paths.push(points);
  links[i].push({ to: j, path: paths.length - 1, forward: true });
  links[j].push({ to: i, path: paths.length - 1, forward: false });
}
cells.forEach((c, i) => {
  cells.map((d, j) => [j, len(sub(c, d))]).filter(([j]) => j !== i)
    .sort((a, b) => a[1] - b[1]).slice(0, 3).forEach(([j]) => join(i, j));
  if (i % 5 === 1) join(0, i);
  // roots that reach out and hold the shell
  const closest = shell.map(s => [s, len(sub(c, s))]).sort((a, b) => a[1] - b[1])[0];
  if (len(c) > .45 && closest[1] < .6) {
    const points = wiggle(c, closest[0], .16, 4);
    for (let k = 0; k < points.length - 1; k++)
      line(points[k], points[k + 1], .0045 * (1 - k / 18), .0045 * (1 - (k + 1) / 18), .35, i);
  }
});

// 4. fine nerves, sparks and soft blue mist
for (let i = 0; i < FINE_FIBRES; i++) branch(inBall(.82), direction(), Math.floor(between(5, 12)), .0016, .2, 63, 0);
for (let i = 0; i < 1500; i++) dot(inBall(.95), random() < .04 ? .015 : .0055, between(.25, .8), 0);
for (let i = 0; i < 70; i++) dot(inBall(.65), between(.22, .5), between(.025, .06), 2);

// ---------- shaders ----------
const COMMON = `#version 300 es
precision highp float;
uniform float yaw, pitch, dist, time, flow, breath, wave, voice, light;
uniform vec2 focal, screen;
uniform float act[64];
vec3 alive(vec3 p) {                       // breathing, ripples and swaying
  float depth = length(p);
  float ripple = 1.0 + wave * sin(3.0*p.x + flow*1.7) * sin(3.0*p.y - flow*1.3)
    + wave * 0.7 * sin(4.0*p.z + flow*2.1)
    + voice * 0.09 * sin(dot(p, vec3(17.0, 29.0, 23.0)) + flow*9.0);
  float lungs = 1.0 + 0.04 * sin(breath - depth*1.8) + 0.11 * voice;   // starts at the core
  vec3 sway = 0.014 * vec3(sin(7.0*p.y + time*1.3), sin(7.0*p.z + time*1.1), sin(7.0*p.x + time*0.9));
  return p * ripple * lungs + sway;
}
vec3 toView(vec3 p) {
  float c = cos(yaw), s = sin(yaw), a = cos(pitch), b = sin(pitch);
  vec3 q = vec3(p.x*c + p.z*s, p.y, p.z*c - p.x*s);
  return vec3(q.x, q.y*a - q.z*b, q.y*b + q.z*a - dist);
}
vec4 project(vec3 v) { return vec4(v.xy * focal, -v.z * 0.999 - 0.04, -v.z); }
float fog(float z) { return smoothstep(0.04, 0.45, -z) * mix(1.0, 0.3, smoothstep(dist - 0.5, dist + 1.1, -z)); }
`;
const LINE_VS = COMMON + `
layout(location=0) in vec3 a; layout(location=1) in vec3 b;
layout(location=2) in vec4 shape;          // end, side, width at a, width at b
layout(location=3) in vec4 look;           // brightness, cell, tone, phase
out vec3 colour; out float side;
void main() {
  vec3 va = toView(alive(a)), vb = toView(alive(b));
  float near = -0.05;
  if (va.z > near && vb.z > near) { gl_Position = vec4(2.0, 2.0, 2.0, 1.0); return; }
  if (va.z > near) va = mix(va, vb, (va.z - near) / (va.z - vb.z));
  if (vb.z > near) vb = mix(vb, va, (vb.z - near) / (vb.z - va.z));
  vec4 pa = project(va), pb = project(vb);
  vec2 along = (pb.xy/pb.w - pa.xy/pa.w) * screen;
  vec2 across = normalize(vec2(-along.y, along.x) + 0.00001);
  bool second = shape.x > 0.5;
  vec4 p = second ? pb : pa;
  float z = second ? vb.z : va.z;
  float pixels = (second ? shape.w : shape.z) * focal.y * screen.y * 0.5 / -z * 2.2;
  float wide = clamp(pixels, 1.2, 17.0);
  p.xy += across * shape.y * wide / screen * p.w;
  gl_Position = p;
  side = shape.y;
  float fired = act[int(look.y)];
  vec3 base = look.z > 0.5 ? vec3(0.22, 0.62, 0.88) : vec3(0.07, 0.34, 0.95);
  base = mix(base, vec3(0.55, 0.9, 1.0), clamp(fired + shape.z * 28.0, 0.0, 0.8));
  float pulse = 1.0 + 0.3 * sin(breath - length(a) * 4.0) + 0.18 * sin(time * 2.0 + look.w);
  colour = base * look.x * light * pulse * (1.0 + 2.2 * fired) * fog(z) * min(1.0, pixels / 1.2 + 0.4);
}`;
const LINE_FS = `#version 300 es
precision highp float; in vec3 colour; in float side; out vec4 o;
void main() { float edge = 1.0 - side*side; o = vec4(colour * edge * (0.45 + 1.0*edge*edge), 1.0); }`;
const DOT_VS = COMMON + `
layout(location=0) in vec3 p; layout(location=1) in vec4 d;   // size, brightness, kind, cell
layout(location=2) in float seed;
out vec3 colour; out float kind, phase;
void main() {
  vec3 v = toView(alive(p));
  gl_Position = project(v);
  float fired = act[int(d.w)];
  float pixels = d.x * focal.y * screen.y / -v.z * (1.0 + 0.35 * fired);
  gl_PointSize = clamp(pixels, 1.5, 220.0);
  kind = d.z; phase = seed + time * 0.15;
  float twinkle = 0.7 + 0.3 * sin(seed * 5.0 + time * (1.0 + seed * 0.3));
  vec3 base = d.z > 1.5 ? vec3(0.03, 0.22, 0.75) : d.z > 0.5 ? vec3(0.15, 0.62, 1.0) : vec3(0.6, 0.88, 1.0);
  colour = base * d.y * light * twinkle * (1.0 + 1.8 * fired) * fog(v.z);
  if (d.z > 1.5) colour *= smoothstep(0.2, 1.3, -v.z);
}`;
const DOT_FS = `#version 300 es
precision highp float; in vec3 colour; in float kind, phase; out vec4 o;
void main() {
  vec2 q = gl_PointCoord * 2.0 - 1.0; float r = length(q); if (r > 1.0) discard;
  vec3 c;
  if (kind > 1.5) c = colour * pow(1.0 - r, 2.0);
  else if (kind > 0.5) {                     // a cell body with uneven arms
    float a = atan(q.y, q.x);
    float edge = 0.3 + 0.14*sin(a*3.0 + phase) + 0.09*sin(a*5.0 - phase*1.7) + 0.05*sin(a*9.0 + phase*2.3);
    float body = smoothstep(edge + 0.2, edge - 0.1, r);
    float grain = 0.75 + 0.25*sin(q.x*13.0 + phase*3.0)*sin(q.y*11.0 - phase*2.0);
    c = colour * (body * grain * 0.8 + 0.3*pow(1.0 - r, 3.0)) + vec3(0.8, 0.95, 1.0) * length(colour) * 0.4 * exp(-r*r*40.0);
  } else c = colour * (smoothstep(0.45, 0.1, r) + 0.3*(1.0 - r));
  o = vec4(c, 1.0);
}`;
// soft light (bloom)
const FULL_VS = `#version 300 es
out vec2 uv;
void main() { uv = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2); gl_Position = vec4(uv * 2.0 - 1.0, 0.0, 1.0); }`;
const BLUR_FS = `#version 300 es
precision highp float; uniform sampler2D image; uniform vec2 step_; in vec2 uv; out vec4 o;
void main() {
  vec3 c = texture(image, uv).rgb * 0.227;
  c += (texture(image, uv + step_*1.385).rgb + texture(image, uv - step_*1.385).rgb) * 0.316;
  c += (texture(image, uv + step_*3.231).rgb + texture(image, uv - step_*3.231).rgb) * 0.070;
  o = vec4(c, 1.0);
}`;
const MIX_FS = `#version 300 es
precision highp float; uniform sampler2D image, soft, wide; uniform float glow, floating; in vec2 uv; out vec4 o;
void main() {
  vec3 c = texture(image, uv).rgb + (texture(soft, uv).rgb * 0.75 + texture(wide, uv).rgb * 0.9) * glow;
  c = 1.0 - exp(-c * 1.25);
  if (floating > 0.5) {                      // glow over a soft dark disc, so she shows on any screen
    float shade = 0.6 * smoothstep(0.98, 0.45, length(uv - 0.5) * 2.0);
    float a = clamp(max(c.r, max(c.g, c.b)) * 1.3, 0.0, 1.0);
    float fade = smoothstep(1.0, 0.86, length(uv - 0.5) * 2.0);
    o = vec4(c, a + shade * (1.0 - a)) * fade;
  } else o = vec4(c + vec3(0.019, 0.019, 0.031) * (1.0 - c), 1.0);
}`;

function program(vs, fs) {
  const p = gl.createProgram();
  for (const [type, code] of [[gl.VERTEX_SHADER, vs], [gl.FRAGMENT_SHADER, fs]]) {
    const s = gl.createShader(type);
    gl.shaderSource(s, code); gl.compileShader(s);
    if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
    gl.attachShader(p, s);
  }
  gl.linkProgram(p);
  if (!gl.getProgramParameter(p, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(p));
  const places = {};
  return { use: () => gl.useProgram(p), at: n => places[n] ??= gl.getUniformLocation(p, n) };
}
function shapeBuffer(data, sizes, usage = gl.STATIC_DRAW) {
  const vao = gl.createVertexArray(), buffer = gl.createBuffer(), stride = sizes.reduce((a, b) => a + b);
  gl.bindVertexArray(vao); gl.bindBuffer(gl.ARRAY_BUFFER, buffer);
  gl.bufferData(gl.ARRAY_BUFFER, data, usage);
  let offset = 0;
  sizes.forEach((n, i) => {
    gl.enableVertexAttribArray(i); gl.vertexAttribPointer(i, n, gl.FLOAT, false, stride * 4, offset * 4); offset += n;
  });
  return { vao, buffer, count: data.length / stride };
}
const lineProgram = program(LINE_VS, LINE_FS), dotProgram = program(DOT_VS, DOT_FS);
const blurProgram = program(FULL_VS, BLUR_FS), mixProgram = program(FULL_VS, MIX_FS);
const lineShape = shapeBuffer(new Float32Array(lines), [3, 3, 4, 4]);
const dotShape = shapeBuffer(new Float32Array(dots), [3, 4, 1]);
const sparkData = new Float32Array(2400 * 8);
const sparkShape = shapeBuffer(sparkData, [3, 4, 1], gl.DYNAMIC_DRAW);
const empty = gl.createVertexArray();

function target() {
  const texture = gl.createTexture(), frame = gl.createFramebuffer();
  gl.bindTexture(gl.TEXTURE_2D, texture);
  for (const [k, v] of [[gl.TEXTURE_MIN_FILTER, gl.LINEAR], [gl.TEXTURE_MAG_FILTER, gl.LINEAR],
    [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE]]) gl.texParameteri(gl.TEXTURE_2D, k, v);
  return { texture, frame, w: 1, h: 1 };
}
const deep = !!gl.getExtension("EXT_color_buffer_float");  // smoother light when available
function size(t, w, h) {
  t.w = Math.max(1, w | 0); t.h = Math.max(1, h | 0);
  gl.bindTexture(gl.TEXTURE_2D, t.texture);
  gl.texImage2D(gl.TEXTURE_2D, 0, deep ? gl.RGBA16F : gl.RGBA8, t.w, t.h, 0, gl.RGBA, deep ? gl.HALF_FLOAT : gl.UNSIGNED_BYTE, null);
  gl.bindFramebuffer(gl.FRAMEBUFFER, t.frame);
  gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, t.texture, 0);
}
const scene = target(), small = [target(), target()], tiny = [target(), target()];
let quality = 1;              // drops by itself if your PC can't keep up
function resize() {
  const dpr = Math.min(devicePixelRatio || 1, 1.5) * quality;
  canvas.width = Math.max(1, canvas.clientWidth * dpr | 0); canvas.height = Math.max(1, canvas.clientHeight * dpr | 0);
  size(scene, canvas.width, canvas.height);
  small.forEach(t => size(t, canvas.width / 4, canvas.height / 4));
  tiny.forEach(t => size(t, canvas.width / 10, canvas.height / 10));
}
new ResizeObserver(resize).observe(canvas);

// ---------- touching her: rotate and zoom ----------
const HOME = { pitch: .35, dist: floating ? 3.2 : 3.45 };
let yaw = 0, pitch = HOME.pitch, dist = HOME.dist, wanted = HOME.dist;
let drag = null, speedX = 0, speedY = 0, touched = -1e9;
canvas.addEventListener("contextmenu", e => e.preventDefault());
canvas.addEventListener("pointerdown", e => {
  if (e.pointerType === "mouse" && e.button !== 2) return;
  e.preventDefault(); canvas.setPointerCapture(e.pointerId);
  drag = { x: e.clientX, y: e.clientY, t: performance.now() }; speedX = speedY = 0;
  canvas.style.cursor = "grabbing";
});
canvas.addEventListener("pointermove", e => {
  if (!drag) return;
  const dx = (e.clientX - drag.x) * .006, dy = (e.clientY - drag.y) * .006, now = performance.now();
  const dt = Math.max(8, now - drag.t) / 1000;
  yaw += dx; pitch = Math.max(-1.45, Math.min(1.45, pitch + dy));
  speedX = dx / dt; speedY = dy / dt; drag = { x: e.clientX, y: e.clientY, t: now }; touched = now;
});
const release = () => {
  if (drag && performance.now() - drag.t > 90) speedX = speedY = 0;
  drag = null; canvas.style.cursor = "";
};
canvas.addEventListener("pointerup", release);
canvas.addEventListener("pointercancel", release);
canvas.addEventListener("lostpointercapture", release);
canvas.addEventListener("wheel", e => {
  e.preventDefault();
  const turn = e.deltaY * (e.deltaMode === 1 ? 33 : 1);
  wanted = Math.max(.3, Math.min(6, wanted * Math.exp(turn * .0012)));
}, { passive: false });
canvas.addEventListener("dblclick", () => { wanted = HOME.dist; pitch = HOME.pitch; speedX = speedY = 0; });
canvas.addEventListener("webglcontextlost", e => e.preventDefault());
canvas.addEventListener("webglcontextrestored", () => location.reload());

// ---------- signals: the thinking you can see ----------
const act = new Float32Array(64);
let signals = [], sparks = [], owed = 0, owedShell = 0;
function send(from, hops) {
  const options = links[from];
  if (!options || !options.length || signals.length > 140) return;
  const link = options[Math.random() * options.length | 0];
  signals.push({ ...link, t: 0, hops, speed: .8 + Math.random() * .7 });
}
function think(dt, now) {
  owed += now.fire * dt; owedShell += now.shell * dt;
  for (; owed >= 1; owed--) { const c = Math.random() * cells.length | 0; act[c] = Math.max(act[c], .6); send(c, 4); }
  for (; owedShell >= 1; owedShell--) {
    const from = Math.random() * shell.length | 0;
    if (shellNear[from].length) sparks.push({ from, to: shellNear[from][0], t: 0, hops: 5 });
  }
  for (let i = 0; i < 63; i++) act[i] *= Math.exp(-dt * 2.6);
  let n = 0;
  const put = (p, s, b) => {
    if (n < 2400) sparkData.set([p[0], p[1], p[2], s, b, 0, 63, 1], n++ * 8);
  };
  const mix = (a, b, t) => a.map((v, i) => v + (b[i] - v) * t);
  const arrived = [];
  signals = signals.filter(s => {
    const points = paths[s.path], last = points.length - 1;
    s.t += dt * s.speed;
    for (let tail = 0; tail < 9; tail++) {
      const t = Math.min(1, s.t) - tail * .022;
      if (t < 0) break;
      const at = (s.forward ? t : 1 - t) * last, i = Math.min(last - 1, at | 0);
      put(mix(points[i], points[i + 1], at - i), .05 * (1 - tail / 11), 1.5 * (1 - tail / 9));
    }
    if (s.t < 1) return true;
    arrived.push(s); return false;
  });
  for (const s of arrived) {                 // one cell wakes the next
    act[s.to] = 1;
    if (s.hops > 0 && Math.random() < .75) send(s.to, s.hops - 1);
  }
  sparks = sparks.filter(s => {
    s.t += dt * 4;
    if (s.t >= 1) {
      const next = shellNear[s.to].filter(j => j !== s.from);
      if (--s.hops <= 0 || !next.length) return false;
      s.from = s.to; s.to = next[Math.random() * next.length | 0]; s.t = 0;
    }
    put(mix(shell[s.from], shell[s.to], s.t), .022, 1.3);
    return true;
  });
  return n;
}

// ---------- drawing ----------
const look = { ...LOOKS.loading };
let time = 0, flow = 0, breath = 0, voiceSize = 0, previous = 0, slow = 0;
function pass(to, from, dx, dy) {
  gl.bindFramebuffer(gl.FRAMEBUFFER, to.frame); gl.viewport(0, 0, to.w, to.h);
  gl.bindTexture(gl.TEXTURE_2D, from.texture);
  gl.uniform2f(blurProgram.at("step_"), dx / to.w, dy / to.h);
  gl.drawArrays(gl.TRIANGLES, 0, 3);
}
function draw(stamp) {
  requestAnimationFrame(draw);
  const gap = stamp - previous;
  if (gap < 1000 / FPS - 3) return;
  const dt = Math.min(.1, gap / 1000); previous = stamp;
  if (gap < 500) slow = slow * .97 + (gap > 55 ? .03 : 0);
  if (slow > .6 && quality > .55) { quality -= .15; slow = 0; resize(); }

  const goal = LOOKS[mood] || LOOKS.idle;
  for (const k in look) look[k] += (goal[k] - look[k]) * Math.min(1, dt * 3);
  voiceSize += (level - voiceSize) * Math.min(1, dt * 14); level *= Math.exp(-dt * 3);
  time += dt; flow += dt * (.5 + look.spin * 3); breath += look.breath * dt;
  dist += (wanted - dist) * Math.min(1, dt * 7);
  if (!drag) {
    yaw += speedX * dt; pitch = Math.max(-1.45, Math.min(1.45, pitch + speedY * dt));
    speedX *= Math.exp(-dt * 3); speedY *= Math.exp(-dt * 3);
    // she turns by herself again a moment after you let go (slower when you are close)
    if (performance.now() - touched > 1500) yaw += look.spin * dt * Math.min(1, dist / HOME.dist);
  }
  const sparkCount = think(dt, look);
  const w = canvas.width, h = canvas.height, f = 2.45;
  const close = Math.max(0, Math.min(1, (HOME.dist - dist) / 2.8));

  gl.bindFramebuffer(gl.FRAMEBUFFER, scene.frame); gl.viewport(0, 0, w, h);
  gl.clearColor(0, 0, 0, 1); gl.clear(gl.COLOR_BUFFER_BIT);
  gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE);
  for (const [p, draws] of [
    [lineProgram, [[lineShape, gl.TRIANGLES, lineShape.count]]],
    [dotProgram, [[dotShape, gl.POINTS, dotShape.count], [sparkShape, gl.POINTS, sparkCount]]]]) {
    p.use();
    const values = { yaw, pitch, dist, time, flow, breath, wave: look.wave, voice: voiceSize,
      light: look.light * (1 - .3 * close) };
    for (const k in values) gl.uniform1f(p.at(k), values[k]);
    gl.uniform2f(p.at("focal"), f * Math.min(w, h) / w, f * Math.min(w, h) / h);
    gl.uniform2f(p.at("screen"), w, h);
    gl.uniform1fv(p.at("act[0]"), act);
    for (const [shape, mode, count] of draws) {
      gl.bindVertexArray(shape.vao);
      if (shape === sparkShape) {
        gl.bindBuffer(gl.ARRAY_BUFFER, shape.buffer);
        gl.bufferSubData(gl.ARRAY_BUFFER, 0, sparkData, 0, count * 8);
      }
      gl.drawArrays(mode, 0, count);
    }
  }
  gl.disable(gl.BLEND); gl.bindVertexArray(empty); gl.activeTexture(gl.TEXTURE0);
  blurProgram.use();
  pass(small[0], scene, 1, 0); pass(small[1], small[0], 0, 1);
  pass(tiny[0], small[1], 1, 0); pass(tiny[1], tiny[0], 0, 1);
  pass(tiny[0], tiny[1], 2, 0); pass(tiny[1], tiny[0], 0, 2);
  gl.bindFramebuffer(gl.FRAMEBUFFER, null); gl.viewport(0, 0, w, h);
  mixProgram.use();
  [scene, small[1], tiny[1]].forEach((t, i) => { gl.activeTexture(gl.TEXTURE0 + i); gl.bindTexture(gl.TEXTURE_2D, t.texture); });
  gl.uniform1i(mixProgram.at("image"), 0); gl.uniform1i(mixProgram.at("soft"), 1); gl.uniform1i(mixProgram.at("wide"), 2);
  gl.uniform1f(mixProgram.at("floating"), floating ? 1 : 0);
  gl.uniform1f(mixProgram.at("glow"), GLOW * (.55 + .3 * voiceSize));
  gl.drawArrays(gl.TRIANGLES, 0, 3);
  gl.activeTexture(gl.TEXTURE0);
}
resize();
requestAnimationFrame(draw);
})();
