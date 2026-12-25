// Entry point: shutter, status polling, night vision and keyboard shortcuts.
import { $, api, attempt, formatBytes, formatDuration, store, toast } from './lib.js';
import { camera, flush, loadSettings } from './settings.js';
import { cycleZoom, flip, showZoom, startStream } from './view.js';
import * as gallery from './gallery.js';
import './connection.js';

/* Shutter */

let mode = store('mode') || 'photo';
let status = null;
let receivedAt = 0;

const busy = () => status && status.state !== 'idle';

function updateShutter() {
  for (const el of $('options').children) {
    if (el.dataset.mode) el.hidden = !el.dataset.mode.split(' ').includes(mode);
  }
  document.querySelector(`[name=mode][value=${mode}]`).checked = true;
  $('modes').disabled = $('options').inert = Boolean(busy());
  $('shutter').classList.toggle('busy', Boolean(busy()));
  $('fire').textContent = busy()
    ? { recording: 'Stop recording', capturing: 'Cancel' }[status.state]
    : { photo: 'Take photo', sequence: 'Start sequence', video: 'Record' }[mode];

  const count = $('seq-count').valueAsNumber || 0;
  const pause = $('seq-interval').valueAsNumber || 0;
  const exposure = (camera.settings.ExposureTime || 0) / 1e6;
  $('estimate').hidden = mode !== 'sequence' || camera.settings.AeEnable;
  $('estimate').textContent = `About ${formatDuration(count * exposure + Math.max(0, count - 1) * pause)}`;
}

$('modes').addEventListener('change', (event) => {
  mode = store('mode', event.target.value);
  updateShutter();
});
$('options').addEventListener('input', updateShutter);
document.addEventListener('settingschange', updateShutter);

$('raw').checked = store('raw') === '1';
$('raw').addEventListener('change', () => store('raw', $('raw').checked ? '1' : '0'));

async function fire() {
  if (status?.state === 'capturing') {
    await api('POST', '/api/capture/cancel');
  } else if (status?.state === 'recording') {
    await api('POST', '/api/video/stop');
  } else {
    try { await flush(); } catch { return; } // already reported
    if (mode === 'video') {
      await api('POST', '/api/video/start', {
        fps: Number($('video-fps').value), duration: Number($('video-duration').value),
      }, { timeout: 30000 });
    } else {
      const sequence = mode === 'sequence';
      await api('POST', '/api/capture', {
        type: sequence ? $('seq-type').value : 'photo',
        count: sequence ? $('seq-count').valueAsNumber : 1,
        interval: sequence ? $('seq-interval').valueAsNumber : 0,
        raw: $('raw').checked,
      });
    }
  }
  await poll();
}

$('shutter').addEventListener('submit', (event) => {
  event.preventDefault();
  attempt(fire, $('fire'));
});

/* Status */

let pollTimer;
let online = true;

async function poll() {
  clearTimeout(pollTimer);
  try {
    const next = await api('GET', '/api/status', undefined, { timeout: 6000 });
    receivedAt = performance.now();
    if (!online) { online = true; startStream(); attempt(loadSettings); }
    const previous = status;
    status = next;
    showZoom(next.zoom);
    react(previous, next);
  } catch {
    online = false;
  }
  updateNotice();
  updateShutter();
  updateProgress();
  clearTimeout(pollTimer);
  if (!document.hidden) pollTimer = setTimeout(poll, busy() || !online ? 1000 : 2500);
}

function react(previous, next) {
  if (!previous) return;
  if (previous.files_rev !== next.files_rev && $('gallery').open) attempt(gallery.refresh);
  const { job } = next;
  if (previous.state === 'capturing' && next.state === 'idle' && job) {
    if (job.error) toast(`Capture failed: ${job.error}`, true);
    else if (job.cancelled) toast(job.done ? `Stopped after ${job.done} of ${job.count} frames` : 'Cancelled');
    else toast(job.count > 1 ? `${job.count} frames saved` : `Saved ${job.last_file}`);
  }
  if (previous.state === 'recording' && next.state === 'idle') toast(`Saved ${previous.video?.file ?? 'video'}`);
}

function updateNotice() {
  let text = '';
  if (!online) text = 'Connection to the camera lost. Trying again…';
  else if (status?.error) text = status.demo ? `${status.error}. Showing a simulated sky, nothing real is recorded.` : status.error;
  else if (status?.demo) text = 'Demo mode: no Raspberry Pi camera here, so the sky is simulated.';
  $('notice').hidden = !text;
  $('notice').textContent = text;
}

/** Runs between polls too, so that the bar moves smoothly. */
function updateProgress() {
  const since = (performance.now() - receivedAt) / 1000;
  const { job, video, state } = status ?? {};
  $('progress').hidden = state !== 'capturing' || !job;
  if (state === 'recording' && video) {
    const elapsed = formatDuration(video.elapsed + since);
    $('fire').textContent = `Stop, ${elapsed}`;
  }
  document.title = state === 'recording' ? 'Recording, HQAstroCam' : 'HQAstroCam';
  if (state !== 'capturing' || !job) return;

  const elapsed = job.phase_elapsed + since;
  const phases = {
    preparing: ['Preparing', 0, 0],
    exposing: ['Exposing', elapsed, job.exposure],
    saving: ['Saving', 1, 1],
    waiting: ['Waiting', elapsed, job.interval],
    finished: ['Returning to live view', 1, 1],
  };
  const [name, value, max] = phases[job.phase];
  $('progress-title').textContent = job.count > 1
    ? `${name}, frame ${Math.min(job.done + 1, job.count)} of ${job.count}` : name;
  const timed = job.phase === 'exposing' || job.phase === 'waiting';
  $('progress-detail').textContent = timed && max >= 1
    ? `${formatDuration(Math.min(value, max))} of ${formatDuration(max)}` : '';
  const part = max ? Math.min(1, value / max) : 0;
  $('progress-bar').value = job.count > 1 ? (job.done + (job.phase === 'exposing' ? part : 0)) / job.count : part;

  const shot = $('progress-shot');
  const src = job.last_file ? `/api/files/${encodeURIComponent(job.last_file)}/thumbnail` : '';
  shot.hidden = !src;
  if (src && shot.getAttribute('src') !== src) shot.src = src;
}
setInterval(() => { if (busy()) updateProgress(); }, 200);

async function updateHealth() {
  if (document.hidden) return;
  const data = await api('GET', '/api/system').catch(() => null);
  if (!data) return;
  const parts = [];
  if (data.cpu_temp !== null) parts.push(`${Math.round(data.cpu_temp)} °C`);
  parts.push(`${formatBytes(data.disk.free)} free`);
  $('health').textContent = parts.join('  ');
  if (data.undervoltage) {
    const warning = document.createElement('b');
    warning.textContent = 'Low voltage  ';
    warning.title = 'The power supply or cable is too weak.';
    $('health').prepend(warning);
  }
}

document.addEventListener('visibilitychange', () => {
  if (!document.hidden) { poll(); updateHealth(); }
});

/* Night vision */

function setNight(on) {
  document.documentElement.toggleAttribute('data-night', on);
  $('night').ariaPressed = String(on);
  document.querySelector('meta[name=theme-color]').content = on ? '#000000' : '#0b0c0f';
  store('night', on ? '1' : '0');
}
const toggleNight = () => setNight(!document.documentElement.hasAttribute('data-night'));
$('night').addEventListener('click', toggleNight);
setNight(document.documentElement.hasAttribute('data-night'));

/* Keyboard */

const shortcuts = {
  ' ': () => $('fire').click(),
  n: toggleNight,
  g: gallery.openGallery,
  z: cycleZoom,
  r: () => flip('reticle'),
  h: () => flip('histogram'),
  f: () => flip('focus'),
};
document.addEventListener('keydown', (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
  if (document.querySelector('dialog[open]') || event.target.closest('input, select, button, summary, a')) return;
  const action = shortcuts[event.key.toLowerCase()];
  if (action) { event.preventDefault(); action(); }
});

/* Start */

updateShutter();
startStream();
attempt(loadSettings);
poll();
updateHealth();
setInterval(updateHealth, 15000);
