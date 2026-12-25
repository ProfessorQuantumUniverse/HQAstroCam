// Live view with zoom, reticle, histogram and focus meter.
// The analysis runs here in the browser and costs the Raspberry Pi nothing.
import { $, api, attempt, store } from './lib.js';
import { liveSummary } from './settings.js';

const live = $('live');
const frame = $('frame');
const ZOOMS = [1, 2, 4, 8];
let best = 0; // best focus score so far

/* Stream */

let retry;
let wanted = false;

export function startStream() {
  clearTimeout(retry);
  wanted = true;
  live.src = `/stream?${Date.now()}`;
}

export function stopStream() {
  clearTimeout(retry);
  wanted = false;
  live.removeAttribute('src');
}

live.addEventListener('error', () => {
  clearTimeout(retry);
  if (wanted) retry = setTimeout(startStream, 2000);
});

// A hidden tab would keep using the Wi-Fi of the Pi.
document.addEventListener('visibilitychange', () => {
  if (document.hidden) stopStream(); else startStream();
});

setInterval(() => {
  if (live.naturalWidth) {
    frame.style.setProperty('--ratio', live.naturalWidth / live.naturalHeight);
  }
}, 500);

document.addEventListener('settingschange', () => { $('hud').textContent = liveSummary(); });

/* Zoom */

let zoom = { factor: 1, x: 0.5, y: 0.5 };

/** Several devices can watch at once, so the server's zoom is the one that counts. */
export function showZoom(next) {
  if (next.factor === zoom.factor && next.x === zoom.x && next.y === zoom.y) return;
  zoom = next;
  $('zoom-value').textContent = `${zoom.factor}×`;
  $('zoom').ariaPressed = String(zoom.factor > 1);
  frame.classList.toggle('zoomed', zoom.factor > 1);
  best = 0;
}

const setZoom = async (next) => showZoom(await api('POST', '/api/zoom', next));

export const cycleZoom = () => attempt(() => {
  const factor = ZOOMS[(ZOOMS.indexOf(zoom.factor) + 1) % ZOOMS.length];
  return setZoom(factor === 1 ? { factor } : { ...zoom, factor });
});

$('zoom').addEventListener('click', cycleZoom);

frame.addEventListener('click', (event) => {
  if (zoom.factor === 1 || event.target.closest('button')) return;
  const box = frame.getBoundingClientRect();
  attempt(() => setZoom({
    factor: zoom.factor,
    x: Math.min(1, Math.max(0, zoom.x + ((event.clientX - box.left) / box.width - 0.5) / zoom.factor)),
    y: Math.min(1, Math.max(0, zoom.y + ((event.clientY - box.top) / box.height - 0.5) / zoom.factor)),
  }));
});

/* Overlays */

const overlays = { reticle: 'reticle', histogram: 'histogram', focus: 'focus' };

export function toggle(name, on = $(overlays[name]).hidden) {
  // SVG elements have no "hidden" property, only the attribute.
  $(overlays[name]).toggleAttribute('hidden', !on);
  $(`tool-${name}`).ariaPressed = String(on);
  store(`tool-${name}`, on ? '1' : '0');
  if (name === 'focus') best = 0;
}

const isOn = (name) => !$(overlays[name]).hasAttribute('hidden');

for (const name of Object.keys(overlays)) {
  $(`tool-${name}`).addEventListener('click', () => toggle(name, !isOn(name)));
  toggle(name, store(`tool-${name}`) === '1');
}
export const flip = (name) => toggle(name, !isOn(name));

$('tool-fullscreen').addEventListener('click', () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else $('view').requestFullscreen?.();
});
$('tool-fullscreen').hidden = !document.fullscreenEnabled;

/* Analysis */

const W = 320;
const H = 240;
const work = Object.assign(document.createElement('canvas'), { width: W, height: H });
const ctx = work.getContext('2d', { willReadFrequently: true });
let smooth = 0;

$('focus-reset').addEventListener('click', () => { best = 0; });

setInterval(() => {
  if (document.hidden || !live.naturalWidth || !$('progress').hidden) return;
  if (isOn('histogram')) drawHistogram();
  if (isOn('focus')) measureFocus();
}, 500);

function drawHistogram() {
  ctx.drawImage(live, 0, 0, W, H);
  const { data } = ctx.getImageData(0, 0, W, H);
  const bins = [new Uint32Array(256), new Uint32Array(256), new Uint32Array(256)];
  for (let i = 0; i < data.length; i += 4) {
    bins[0][data[i]]++; bins[1][data[i + 1]]++; bins[2][data[i + 2]]++;
  }
  const canvas = $('histogram');
  const out = canvas.getContext('2d');
  const colours = ['#ff5a4d', '#58c46a', '#5b8cff'];
  // Logarithmic: a night sky is almost all black, and the stars are what matters.
  const top = Math.log1p(Math.max(...bins.map((b) => Math.max(...b))));
  out.clearRect(0, 0, canvas.width, canvas.height);
  out.globalCompositeOperation = 'lighter';
  bins.forEach((bin, c) => {
    out.fillStyle = colours[c];
    out.globalAlpha = 0.6;
    bin.forEach((n, x) => {
      const height = (Math.log1p(n) / top) * canvas.height;
      out.fillRect(x, canvas.height - height, 1, height);
    });
  });
}

/** Variance of the Laplacian around the centre: it peaks when stars are smallest. */
function measureFocus() {
  ctx.drawImage(live, (live.naturalWidth - W) / 2, (live.naturalHeight - H) / 2, W, H, 0, 0, W, H);
  const { data } = ctx.getImageData(0, 0, W, H);
  const grey = new Float32Array(W * H);
  for (let i = 0; i < grey.length; i++) grey[i] = data[i * 4] + 2 * data[i * 4 + 1] + data[i * 4 + 2];
  let sum = 0;
  let squares = 0;
  for (let y = 1; y < H - 1; y++) {
    for (let x = 1; x < W - 1; x++) {
      const i = y * W + x;
      const v = 4 * grey[i] - grey[i - 1] - grey[i + 1] - grey[i - W] - grey[i + W];
      sum += v;
      squares += v * v;
    }
  }
  const n = (W - 2) * (H - 2);
  const score = squares / n - (sum / n) ** 2;
  smooth = best ? smooth * 0.5 + score * 0.5 : score;
  best = Math.max(best, smooth);
  const percent = best ? Math.round((smooth / best) * 100) : 0;
  $('focus-value').textContent = `${percent} %`;
  $('focus-meter').value = percent;
}
