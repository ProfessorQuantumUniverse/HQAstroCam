// The 3D scene behind the start page. The page scrolls normally; this file only
// turns the scroll position into a pose (see KEYS) and draws it.
import * as THREE from './vendor/three.module.min.js';
import { buildCamera } from './camera-model.js';

const { lerp, clamp, damp, smoothstep } = THREE.MathUtils;
const canvas = document.getElementById('sky');
const steps = [...document.querySelectorAll('[data-step]')];
const calm = matchMedia('(prefers-reduced-motion: reduce)');
const small = Math.min(innerWidth, innerHeight) < 700;

// One pose per step. mx/my/ms: Moon position and size, yaw: its rotation, sun: angle of
// the light (0 = full Moon), wipe: how much of the disc shows the photograph.
const KEYS = [
  { mx: 1.72, my: -0.15, ms: 1.75, yaw: -2.4, sun: -1.7, wipe: 0, photo: 0 },
  { mx: 1.35, my: 0, ms: 1.45, yaw: 0, sun: -0.12, wipe: 0, photo: 1 },
  { mx: 1.35, my: 0, ms: 1.45, yaw: 0, sun: 0, wipe: 1, photo: 1 },
  { mx: -0.35, my: 1.3, ms: 0.3, yaw: 0.6, sun: -0.8, wipe: 1, cam: 1, turn: 0 },
  { mx: -0.9, my: 1.35, ms: 0.24, yaw: 0.9, sun: -1, cam: 1, turn: 1, explode: 1 },
  { mx: -1.5, my: 2.9, ms: 0.24, yaw: 1.2, sun: -1.2, stack: 1 },
  { mx: -1.5, my: 2.9, ms: 0.24, yaw: 1.2, sun: -1.2, stack: 1, merge: 1 },
  { mx: 0, my: -5.5, ms: 4.4, yaw: 1.6, sun: -1.35, screen: 1 },
  { mx: 0, my: -5.5, ms: 4.4, yaw: 1.75, sun: -1.35, screen: 1, focus: 1 },
  { mx: 0, my: -5.5, ms: 4.4, yaw: 1.9, sun: -1.35, screen: 1, night: 1 },
  { mx: 1.35, my: 0, ms: 1.5, yaw: Math.PI, sun: -0.7 },
];
const NAMES = ['mx', 'my', 'ms', 'yaw', 'sun', 'wipe', 'photo', 'cam', 'turn', 'explode', 'stack', 'merge', 'screen', 'focus', 'night'];

const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
renderer.toneMapping = THREE.ACESFilmicToneMapping;
const scene = new THREE.Scene();
scene.background = new THREE.Color(0x030407);
const view = new THREE.PerspectiveCamera(28, 1, 0.1, 100);
view.position.z = 8;

let dirty = true;
const loader = new THREE.TextureLoader();
function texture(url, { color = false, wrap = false } = {}) {
  const t = loader.load(url, () => { renderer.initTexture(t); dirty = true; });
  if (color) t.colorSpace = THREE.SRGBColorSpace;
  if (wrap) t.wrapS = THREE.RepeatWrapping;
  t.anisotropy = 8;
  return t;
}

// ---- Moon ---------------------------------------------------------------------------

// Orientation of the Moon in the photograph, found by matching the photo with NASA's map.
// Rows are the Moon's own axes (0°N 0°E, 0°N 90°E, north pole), columns are right, up, towards us.
const PHOTO = [[-0.08706, -0.04301, 0.99527], [0.97999, 0.1758, 0.09332], [-0.17898, 0.98349, 0.02684]];
const photoPose = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().set(
  PHOTO[0][0], PHOTO[1][0], PHOTO[2][0], 0,
  PHOTO[0][1], PHOTO[1][1], PHOTO[2][1], 0,
  PHOTO[0][2], PHOTO[1][2], PHOTO[2][2], 0, 0, 0, 0, 1));

const moonUniforms = {
  uMap: { value: texture('img/moon-2048.webp', { wrap: true }) },
  uRelief: { value: texture('img/relief-1440.webp', { wrap: true }) },
  uPhoto: { value: texture(small ? 'img/photo-1300.webp' : 'img/photo-2600.webp') },
  uPhotoPose: { value: new THREE.Matrix3().set(...PHOTO.flat()).transpose() },
  uSun: { value: new THREE.Vector3() },
  uWipe: { value: 0 },
  uPhotoAmount: { value: 0 },
};
const moon = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 96), new THREE.ShaderMaterial({
  uniforms: moonUniforms,
  vertexShader: `
    varying vec3 vBody; varying vec3 vWorld;
    void main() {
      vBody = position;
      vec4 w = modelMatrix * vec4(position, 1.0);
      vWorld = w.xyz;
      gl_Position = projectionMatrix * viewMatrix * w;
    }`,
  fragmentShader: `
    uniform sampler2D uMap, uRelief, uPhoto; uniform mat3 uPhotoPose; uniform vec3 uSun;
    uniform float uWipe, uPhotoAmount;
    uniform mat4 modelMatrix;
    varying vec3 vBody; varying vec3 vWorld;
    void main() {
      vec3 b = normalize(vBody);
      float u = atan(b.y, b.x) / 6.2831853 + 0.5;
      vec2 uv = vec2(u, asin(clamp(b.z, -1.0, 1.0)) / 3.1415927 + 0.5);
      // The longitude jumps from 1 to 0 at the seam; take the derivative that does not.
      float o = fract(u + 0.5);
      vec2 dx = vec2(abs(dFdx(u)) < abs(dFdx(o)) ? dFdx(u) : dFdx(o), dFdx(uv.y));
      vec2 dy = vec2(abs(dFdy(u)) < abs(dFdy(o)) ? dFdy(u) : dFdy(o), dFdy(uv.y));
      vec3 albedo = pow(textureGrad(uMap, uv, dx, dy).rgb, vec3(2.2));
      vec2 slope = (textureGrad(uRelief, uv, dx, dy).rg - 0.5) * 1.2;

      vec3 east = normalize(vec3(-b.y, b.x, 1e-5)), north = cross(b, east);
      mat3 rot = mat3(modelMatrix);
      vec3 plain = normalize(rot * b);
      vec3 n = normalize(rot * (b - (slope.x * east + slope.y * north) * 2.2));
      vec3 eye = normalize(cameraPosition - vWorld);
      float mu0 = max(dot(n, uSun), 0.0) * smoothstep(-0.06, 0.1, dot(plain, uSun));
      float mu = max(dot(plain, eye), 0.0);
      // Lommel-Seeliger: dust scatters so that a full Moon looks like a flat disc.
      vec3 lit = albedo * (2.9 * mu0 / (mu0 + mu + 0.12) + 0.006);

      vec3 p = uPhotoPose * b;
      float shot = pow(texture2D(uPhoto, p.xy / 2.06 + 0.5).r, 2.2) * 1.5;
      float edge = mix(1.05, -1.05, uWipe) - p.x;
      float side = smoothstep(0.004, -0.004, edge) * smoothstep(0.0, 0.12, p.z) * uPhotoAmount;
      vec3 c = mix(lit, vec3(shot), side);
      float line = smoothstep(0.007, 0.002, abs(edge)) * step(0.002, uWipe) * step(uWipe, 0.998) * step(0.0, p.z);
      c = mix(c, vec3(1.0, 0.16, 0.07), line * smoothstep(0.7, 1.0, uPhotoAmount));
      gl_FragColor = vec4(c, 1.0);
      #include <tonemapping_fragment>
      #include <colorspace_fragment>
    }`,
}));
scene.add(moon);

// ---- Stars: the 5,044 brightest, at their real positions ------------------------------

const starGroup = new THREE.Group();
starGroup.rotation.set(0.5, 1.2, 0.2);
scene.add(starGroup);
fetch('img/stars.bin').then((r) => r.arrayBuffer()).then((buffer) => {
  const raw = new Int16Array(buffer), n = raw.length / 5;
  const position = new Float32Array(n * 3), look = new Float32Array(n * 4), c = new THREE.Color();
  for (let i = 0; i < n; i++) {
    const [x, y, z, mag, bv] = raw.subarray(i * 5, i * 5 + 5);
    position.set([x / 640, y / 640, z / 640], i * 3);
    const warm = clamp((bv / 1000 + 0.3) / 2, 0, 1), light = clamp(1.35 - mag / 7000, 0.45, 1);
    c.setRGB(lerp(0.68, 1, warm * 1.4), lerp(0.8, 0.78, warm), lerp(1, 0.5, warm));
    look.set([c.r * light, c.g * light, c.b * light, 2.4 + Math.pow(clamp((6 - mag / 1000) / 7, 0, 1), 1.5) * 9], i * 4);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.BufferAttribute(position, 3));
  g.setAttribute('look', new THREE.BufferAttribute(look, 4));
  starGroup.add(new THREE.Points(g, new THREE.ShaderMaterial({
    uniforms: { uScale: starScale }, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
    vertexShader: `attribute vec4 look; uniform float uScale; varying vec3 vC;
      void main() { vC = look.rgb; gl_PointSize = look.a * uScale; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }`,
    fragmentShader: `varying vec3 vC;
      void main() { float d = length(gl_PointCoord - 0.5) * 2.0; gl_FragColor = vec4(vC * pow(max(1.0 - d, 0.0), 1.5), 1.0); }`,
  })));
  dirty = true;
}).catch(() => {});
const starScale = { value: 1 };

// ---- Camera, frames, screens ----------------------------------------------------------

const hq = buildCamera(renderer);
scene.add(hq.group);

const FRAMES = 12;
const crop = texture('img/copernicus.webp');
const frames = Array.from({ length: FRAMES }, (_, i) => {
  const m = new THREE.Mesh(new THREE.PlaneGeometry(1.8, 1.2), new THREE.ShaderMaterial({
    uniforms: { uMap: { value: crop }, uNoise: { value: 1 }, uSeed: { value: i * 7.31 + 1 }, uAlpha: { value: 0 } },
    transparent: true, side: THREE.DoubleSide,
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `uniform sampler2D uMap; uniform float uNoise, uSeed, uAlpha; varying vec2 vUv;
      float h(vec2 p) { vec3 q = fract(vec3(p.xyx) * 0.1031 + uSeed * 0.013); q += dot(q, q.yzx + 33.33); return fract((q.x + q.y) * q.z); }
      void main() {
        vec2 cell = floor(vUv * vec2(420.0, 280.0));
        float n = (h(cell) + h(cell + 91.7) + h(cell + 47.3) - 1.5) * 0.5;
        float v = clamp((texture2D(uMap, vUv).r - 0.02) * 1.1 + n * uNoise, 0.0, 1.0);
        vec2 e = min(vUv, 1.0 - vUv) * vec2(1.8, 1.2);
        v = mix(0.85, v, smoothstep(0.004, 0.008, min(e.x, e.y)));
        gl_FragColor = vec4(vec3(v), uAlpha);
      }`,
  }));
  scene.add(m);
  return m;
});

function screen(width, height, radius, sources) {
  const uniforms = { uFocus: { value: 0 }, uNight: { value: 0 }, uAlpha: { value: 0 }, uSize: { value: new THREE.Vector2(width, height) }, uRadius: { value: radius } };
  ['uA', 'uB', 'uC'].forEach((k, i) => { uniforms[k] = { value: texture(sources[i]) }; });
  const m = new THREE.Mesh(new THREE.PlaneGeometry(width, height), new THREE.ShaderMaterial({
    uniforms, transparent: true,
    vertexShader: 'varying vec2 vUv; void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }',
    fragmentShader: `uniform sampler2D uA, uB, uC; uniform float uFocus, uNight, uAlpha, uRadius; uniform vec2 uSize; varying vec2 vUv;
      void main() {
        vec2 q = abs((vUv - 0.5) * uSize) - uSize * 0.5 + uRadius;
        float d = length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - uRadius, w = fwidth(d);
        float bezel = 0.022;
        vec2 uv = (vUv - 0.5) * uSize / (uSize - bezel * 2.0) + 0.5;
        vec3 c = mix(mix(texture2D(uA, uv).rgb, texture2D(uB, uv).rgb, uFocus), texture2D(uC, uv).rgb, uNight);
        c = mix(c, vec3(0.012), smoothstep(-bezel - w, -bezel + w, d));
        c = mix(c, vec3(0.36), smoothstep(-0.009, -0.004, d));
        gl_FragColor = vec4(c, uAlpha * smoothstep(w, -w, d));
      }`,
  }));
  scene.add(m);
  return m;
}
const laptop = screen(3.2, 2.0, 0.05, ['img/ui-main.webp', 'img/ui-focus.webp', 'img/ui-night.webp']);
const phone = screen(0.62, 1.34, 0.09, ['img/ui-phone.webp', 'img/ui-phone.webp', 'img/ui-phone-night.webp']);
phone.renderOrder = 2;

// Night vision: multiply everything with red, drawn last over the whole picture.
const red = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({
  uniforms: { uNight: { value: 0 } }, depthTest: false, depthWrite: false, transparent: true,
  blending: THREE.CustomBlending, blendSrc: THREE.ZeroFactor, blendDst: THREE.SrcColorFactor,
  vertexShader: 'void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }',
  fragmentShader: 'uniform float uNight; void main() { gl_FragColor = vec4(mix(vec3(1.0), vec3(0.85, 0.0, 0.0), uNight), 1.0); }',
}));
red.frustumCulled = false;
red.renderOrder = 99;
scene.add(red);

// ---- Layout and scrolling ---------------------------------------------------------------

let halfW = 1, portrait = false, centers = [];
const halfH = 8 * Math.tan(THREE.MathUtils.degToRad(14));

function layout() {
  // The canvas is taller than the visible part on phones (100lvh), so bars that slide away do not resize it.
  const w = canvas.clientWidth, h = canvas.clientHeight;
  const ratio = Math.min(devicePixelRatio, small ? 1.75 : 2);
  renderer.setPixelRatio(ratio);
  renderer.setSize(w, h, false);
  view.aspect = w / h;
  view.updateProjectionMatrix();
  halfW = halfH * view.aspect;
  portrait = view.aspect < 0.95;
  starScale.value = ratio;
  centers = steps.map((s) => { const r = s.getBoundingClientRect(); return r.top + scrollY + r.height / 2; });
  dirty = true;
}

function scrollStep() {
  const y = scrollY + innerHeight / 2;
  if (y <= centers[0]) return 0;
  for (let i = 1; i < centers.length; i++) {
    if (y < centers[i]) return i - 1 + (y - centers[i - 1]) / (centers[i] - centers[i - 1]);
  }
  return centers.length - 1;
}

const pose = {};
function poseAt(t) {
  const i = Math.min(Math.floor(t), KEYS.length - 2), f = smoothstep(t - i, 0.12, 0.88);
  for (const k of NAMES) pose[k] = lerp(KEYS[i][k] ?? 0, KEYS[i + 1][k] ?? 0, f);
  // Things that come and go do so early or late, so that two of them never overlap.
  for (const k of ['cam', 'stack', 'screen']) {
    const a = KEYS[i][k] ?? 0, b = KEYS[i + 1][k] ?? 0;
    if (a !== b) pose[k] = b > a ? smoothstep(t - i, 0.32, 0.85) : 1 - smoothstep(t - i, 0.12, 0.66);
  }
}

const slider = document.getElementById('wipe');
let manualWipe = null;
slider?.addEventListener('input', () => { manualWipe = slider.value / 100; dirty = true; });

const labels = [...document.querySelectorAll('#parts li')];
const axisY = new THREE.Vector3(0, 1, 0), turnQ = new THREE.Quaternion(), v = new THREE.Vector3(), facing = new THREE.Euler();
let now = 0, spin = 0, tiltX = 0, tiltY = 0, aimX = 0, aimY = 0;

function apply(t) {
  poseAt(t);
  const p = pose, k = portrait ? Math.min(1, halfW / 1.45) : Math.min(1, halfW / 2.9);
  const right = portrait ? 0 : halfW * 0.42;

  // Moon. On upright screens it moves to the upper half, the text is below.
  const big = p.ms > 3 ? 1 : k;
  const lift = portrait ? 0.62 * (1 - p.screen) * (p.ms > 0.5 && p.ms < 3 ? 1 : 0.3) : 0;
  moon.position.set(portrait ? p.mx < 0 ? p.mx * 0.55 : 0 : (p.mx / 1.35) * right, p.my + lift + (portrait ? smoothstep(t, 9.3, 10) * 0.42 : 0), 0);
  moon.scale.setScalar(p.ms * big);
  moon.quaternion.copy(turnQ.setFromAxisAngle(axisY, p.yaw + spin * (1 - smoothstep(t, 0, 0.8)))).multiply(photoPose);
  // Turn it towards the viewer: beside the centre, perspective would show it from the side.
  moon.quaternion.premultiply(turnQ.setFromEuler(facing.set(
    -Math.atan2(moon.position.y, 8) * (p.ms < 3 ? 1 : 0) + smoothstep(p.ms, 1.6, 4.2) * 0.75, Math.atan2(moon.position.x, 8) * -1, 0)));
  moonUniforms.uSun.value.set(Math.sin(p.sun), 0.12 * Math.sin(-p.sun), Math.cos(p.sun)).normalize();
  if (Math.abs(t - 2) > 0.45) manualWipe = null;
  moonUniforms.uWipe.value = manualWipe ?? p.wipe * 0.5;
  moonUniforms.uPhotoAmount.value = p.photo;
  if (manualWipe === null && slider) slider.value = p.wipe * 50;
  moon.visible = moon.position.y - moon.scale.x < halfH * 1.1;

  // Camera model: comes in turning, then comes apart along its optical axis.
  hq.group.visible = p.cam > 0.001;
  if (hq.group.visible) {
    const s = (portrait ? k * 1.05 : k * 1.25) * lerp(0.6, 1, p.cam) * lerp(1, portrait ? 0.62 : 0.72, p.explode);
    hq.group.scale.setScalar(s);
    hq.group.position.set(right + p.explode * (portrait ? 0.06 : 0.22) * halfW * 0.5, (portrait ? 0.62 : -0.1) - (1 - p.cam) * 3.2, 0);
    hq.group.rotation.set(lerp(0.12, 0.3, p.turn) + tiltY * 0.15, lerp(-0.62, -1.08, p.turn) - (1 - p.cam) * 3 + tiltX * 0.2, 0);
    hq.explode(p.explode);
  }
  const show = p.explode > 0.75 && p.cam > 0.9;
  document.getElementById('parts').classList.toggle('on', show);
  if (show) {
    hq.group.updateMatrixWorld(true);
    labels.forEach((el, i) => {
      hq.anchor(i, v).project(view);
      el.style.transform = `translate(${((v.x + 1) / 2) * canvas.clientWidth}px, ${((1 - v.y) / 2) * canvas.clientHeight}px)`;
    });
  }

  // Frames: a fanned-out series that slides together into one clean picture.
  frames.forEach((m, i) => {
    m.visible = p.stack > 0.001;
    if (!m.visible) return;
    const back = FRAMES - 1 - i, open = 1 - p.merge, s = k * lerp(1.15, 1.42, p.merge);
    m.position.set(right + (back * 0.075 - 0.4) * open * k, (portrait ? 0.68 : 0) + (back * 0.085 - 0.45) * open * k + (1 - p.stack) * (2.6 + back * 0.25), -back * lerp(0.004, 0.24, open));
    m.rotation.set(-0.16 * open + tiltY * 0.08, -0.5 * open + tiltX * 0.12, 0);
    m.scale.setScalar(s);
    m.renderOrder = i;
    m.material.uniforms.uAlpha.value = p.stack;
    m.material.uniforms.uNoise.value = i === FRAMES - 1 ? lerp(1, 1 / Math.sqrt(FRAMES), p.merge) : 1;
  });

  // Screens
  laptop.visible = phone.visible = p.screen > 0.001;
  if (laptop.visible) {
    const s = portrait ? halfW / 2.1 : k * Math.min(1, halfW / 3.3), up = (1 - p.screen) * -2.6;
    const y = portrait ? 0.95 : 0.12;
    laptop.scale.setScalar(s);
    laptop.position.set(right + (portrait ? 0.13 * halfW : 0.12), y + up, 0);
    laptop.rotation.set(-0.05 + tiltY * 0.08, lerp(-0.42, -0.16, p.focus + p.night) + tiltX * 0.12 - (1 - p.screen) * 0.9, 0);
    phone.scale.setScalar(s * 1.08);
    phone.position.set(right - (portrait ? 1.16 : 1.42) * s, y - 0.52 * s + up * 1.5, 0.75);
    phone.rotation.set(-0.03 + tiltY * 0.1, lerp(0.42, 0.2, p.focus + p.night) + tiltX * 0.16 + (1 - p.screen) * 1.2, 0);
    for (const m of [laptop, phone]) {
      const u = m.material.uniforms;
      u.uAlpha.value = p.screen; u.uFocus.value = p.focus; u.uNight.value = p.night;
    }
  }

  red.visible = p.night > 0.001;
  red.material.uniforms.uNight.value = p.night;
  document.documentElement.classList.toggle('red', p.night > 0.5);

  starGroup.rotation.y = 1.2 + t * 0.09 + tiltX * 0.02;
  starGroup.rotation.x = 0.5 + tiltY * 0.02;
}

let last = performance.now();
function frame(time) {
  requestAnimationFrame(frame);
  const dt = Math.min((time - last) / 1000, 0.1);
  last = time;
  const target = scrollStep(), before = now;
  now = calm.matches ? target : damp(now, target, 7, dt);
  if (Math.abs(now - target) < 0.0004) now = target;
  tiltX = damp(tiltX, aimX, 4, dt);
  tiltY = damp(tiltY, aimY, 4, dt);
  const turning = !calm.matches && now < 0.02;
  if (turning) spin = ((spin + dt * 0.07 + Math.PI) % (2 * Math.PI)) - Math.PI;
  const moving = now !== before || Math.abs(tiltX - aimX) + Math.abs(tiltY - aimY) > 0.002;
  if (!dirty && !turning && !moving) return; // nothing changed: save the battery
  if (scrollY > centers.at(-1) + innerHeight * 1.2 && !dirty) return; // covered by the page end
  dirty = false;
  apply(now);
  renderer.render(scene, view);
}

if (matchMedia('(hover: hover)').matches && !calm.matches) {
  addEventListener('pointermove', (e) => {
    aimX = (e.clientX / innerWidth) * 2 - 1;
    aimY = (e.clientY / innerHeight) * 2 - 1;
  }, { passive: true });
}
new ResizeObserver(layout).observe(canvas);
new ResizeObserver(layout).observe(document.body);
layout();
now = scrollStep();
// Draw every chapter once, so that nothing has to be compiled while scrolling.
for (const t of [4, 5, 7, 9]) { apply(t); renderer.render(scene, view); }
requestAnimationFrame(frame);

// Start with the light textures, then swap in the detailed ones on larger screens.
if (!small && !navigator.connection?.saveData) {
  addEventListener('load', () => {
    for (const [name, url] of [['uMap', 'img/moon-4096.webp'], ['uRelief', 'img/relief-2880.webp']]) {
      loader.load(url, (t) => {
        t.wrapS = THREE.RepeatWrapping;
        t.anisotropy = 8;
        renderer.initTexture(t);
        moonUniforms[name].value.dispose();
        moonUniforms[name].value = t;
        dirty = true;
      });
    }
  });
}
document.documentElement.classList.add('ready');
