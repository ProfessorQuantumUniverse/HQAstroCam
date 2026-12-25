// Camera controls and presets. Changes apply by themselves shortly after the last input.
import { $, api, ask, attempt, formatExposure, h, icon, parseExposure, toast } from './lib.js';

const GROUPS = {
  exposure: ['AeEnable', 'ExposureTime', 'AnalogueGain', 'FastPreview'],
  colour: ['AwbEnable', 'ColourGains'],
  focus: ['AfMode', 'LensPosition'],
  image: ['Brightness', 'Contrast', 'Saturation', 'Sharpness', 'NoiseReductionMode'],
};
const FAST_PREVIEW = 500_000;

export const camera = { settings: {}, meta: {}, presets: {} };

let pending = {};
let timer;
let activePreset = null;

const changed = () => document.dispatchEvent(new Event('settingschange'));

export async function loadSettings() {
  Object.assign(camera, await api('GET', '/api/settings'));
  pending = {};
  renderPresets();
  renderControls();
  changed();
}

function set(key, value) {
  camera.settings[key] = value;
  pending[key] = value;
  activePreset = null;
  markPreset();
  updateDependent();
  changed();
  clearTimeout(timer);
  timer = setTimeout(flush, 200);
}

/** Send what has not been sent yet. Called before a capture so that it uses it. */
export async function flush() {
  clearTimeout(timer);
  if (!Object.keys(pending).length) return;
  const settings = pending;
  pending = {};
  try {
    await api('POST', '/api/settings', { settings });
  } catch (error) {
    pending = { ...settings, ...pending };
    toast(error.message, true);
    throw error;
  }
}

/* Controls */

function renderControls() {
  for (const [group, keys] of Object.entries(GROUPS)) {
    const rows = keys.filter((k) => k in camera.meta && k in camera.settings).map(buildControl);
    $(`controls-${group}`).replaceChildren(...rows);
  }
  $('section-focus').hidden = !$('controls-focus').childElementCount;
  updateDependent();
}

function row(key, meta, line, ...rest) {
  const el = h('div', { className: 'control' }, h('div', { className: 'line' }, ...line), ...rest);
  if (meta.hint) el.append(h('p', { className: 'hint' }, meta.hint));
  el.dataset.key = key;
  return el;
}

function buildControl(key) {
  const meta = camera.meta[key];
  const value = camera.settings[key];
  const id = `control-${key}`;
  const label = h('label', { htmlFor: id }, meta.label);

  if (meta.type === 'bool') {
    const box = h('input', { type: 'checkbox', id, checked: value });
    box.addEventListener('change', () => set(key, box.checked));
    return row(key, meta, [label, box]);
  }
  if (meta.type === 'select') {
    const select = h('select', { id }, ...Object.entries(meta.options)
      .map(([k, text]) => h('option', { value: k, selected: Number(k) === value }, text)));
    select.addEventListener('change', () => set(key, Number(select.value)));
    return row(key, meta, [label, select]);
  }
  if (meta.type === 'tuple2') {
    const values = [...value];
    const parts = ['Red', 'Blue'].map((name, i) => slider(
      `${id}-${i}`, h('label', { htmlFor: `${id}-${i}` }, name), values[i], meta,
      (v) => { values[i] = v; set(key, [...values]); },
    ));
    return row(key, meta, [], ...parts.flat());
  }
  const [line, range] = key === 'ExposureTime'
    ? exposureSlider(id, label, value, meta, (v) => set(key, v))
    : slider(id, label, value, meta, (v) => set(key, v));
  return row(key, meta, [...line.childNodes], range);
}

/** Colour the part of the track left of the thumb. */
function fill(range) {
  const part = (range.value - range.min) / (range.max - range.min);
  range.style.setProperty('--fill', `${part * 100}%`);
}
document.addEventListener('input', (event) => { if (event.target.type === 'range') fill(event.target); });

function slider(id, label, value, meta, onChange) {
  const { min, max, step } = meta;
  const digits = step < 0.1 ? 2 : 1;
  const range = h('input', { type: 'range', min, max, step, value, tabIndex: -1 });
  const number = h('input', { type: 'number', id, min, max, step: 'any', value: value.toFixed(digits) });
  range.setAttribute('aria-label', label.textContent);
  range.addEventListener('input', () => {
    number.value = Number(range.value).toFixed(digits);
    onChange(Number(range.value));
  });
  number.addEventListener('change', () => {
    const v = Math.min(max, Math.max(min, Number(number.value) || 0));
    range.value = v;
    number.value = v.toFixed(digits);
    fill(range);
    onChange(v);
  });
  fill(range);
  return [h('div', { className: 'line' }, label, number), range];
}

/** Exposure spans six orders of magnitude, so the slider is logarithmic in 1/3 stops. */
function exposureSlider(id, label, value, { min, max }, onChange) {
  const toStep = (us) => Math.log2(us / min) * 3;
  const range = h('input', { type: 'range', min: 0, max: Math.ceil(toStep(max)), step: 1, tabIndex: -1 });
  const text = h('input', { type: 'text', id, inputMode: 'text', autocomplete: 'off' });
  range.setAttribute('aria-label', label.textContent);
  text.title = 'For example 30, 2.5 s, 1/250 or 10 ms';
  let current;
  const show = (us) => { current = us; range.value = toStep(us); fill(range); text.value = formatExposure(us); };
  range.addEventListener('input', () => {
    const us = Math.min(max, Number((min * 2 ** (range.value / 3)).toPrecision(2)));
    current = us;
    text.value = formatExposure(us);
    onChange(us);
  });
  text.addEventListener('change', () => {
    const us = parseExposure(text.value);
    if (us === null) {
      toast('Enter an exposure such as 30 s, 1/250 or 10 ms.', true);
      show(current);
      return;
    }
    show(Math.min(max, Math.max(min, us)));
    onChange(current);
  });
  show(value);
  return [h('div', { className: 'line' }, label, text), range];
}

/** Grey out what the camera currently decides by itself. */
function updateDependent() {
  const { AeEnable, AwbEnable, AfMode } = camera.settings;
  const off = { ExposureTime: AeEnable, AnalogueGain: AeEnable, ColourGains: AwbEnable, LensPosition: AfMode };
  for (const [key, isOff] of Object.entries(off)) {
    const el = document.querySelector(`[data-key=${key}]`);
    if (!el) continue;
    el.classList.toggle('off', Boolean(isOff));
    for (const input of el.querySelectorAll('input')) input.disabled = Boolean(isOff);
  }
}

/** What the live view shows, which differs from the photo settings in fast mode. */
export function liveSummary() {
  const s = camera.settings;
  if (s.ExposureTime === undefined) return '';
  if (s.AeEnable) return 'Auto exposure';
  const shot = `${formatExposure(s.ExposureTime)}, gain ${s.AnalogueGain.toFixed(1)}`;
  return s.FastPreview && s.ExposureTime > FAST_PREVIEW ? `${shot} (live view 0.5 s)` : shot;
}

/* Presets */

function renderPresets() {
  $('presets').replaceChildren(...Object.entries(camera.presets).map(([key, preset]) => {
    const apply = h('button', { type: 'button' }, preset.label);
    apply.dataset.preset = key;
    apply.addEventListener('click', () => attempt(() => applyPreset(key), apply));
    const el = h('div', { className: preset.custom ? 'preset custom' : 'preset' }, apply);
    if (preset.custom) {
      const remove = h('button', { type: 'button', ariaLabel: `Delete preset ${preset.label}` }, icon('close'));
      remove.addEventListener('click', () => attempt(() => deletePreset(key)));
      el.append(remove);
    }
    return el;
  }));
  markPreset();
}

function markPreset() {
  for (const button of document.querySelectorAll('[data-preset]')) {
    const active = button.dataset.preset === activePreset;
    button.classList.toggle('active', active);
    button.ariaPressed = String(active);
  }
}

async function applyPreset(key) {
  clearTimeout(timer);
  pending = {};
  camera.settings = (await api('POST', '/api/preset', { preset: key })).settings;
  activePreset = key;
  markPreset();
  renderControls();
  changed();
}

async function deletePreset(key) {
  if (!await ask(`Delete the preset “${camera.presets[key].label}”?`, { ok: 'Delete' })) return;
  camera.presets = (await api('DELETE', `/api/presets/${key}`)).presets;
  renderPresets();
}

$('save-preset').addEventListener('click', () => attempt(async () => {
  const label = await ask('Name for the current settings', { ok: 'Save', input: true });
  if (!label) return;
  await flush();
  const saved = await api('POST', '/api/presets', { label });
  camera.presets = saved.presets;
  activePreset = saved.key;
  renderPresets();
}));
