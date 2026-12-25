// Small helpers shared by all modules.

export const $ = (id) => document.getElementById(id);

/** Create an element. Text always goes in as text, never as HTML. */
export function h(tag, props = {}, ...children) {
  const el = Object.assign(document.createElement(tag), props);
  el.append(...children.filter((c) => c != null));
  return el;
}

export function icon(name) {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
}

export async function api(method, path, body, { timeout = 15000 } = {}) {
  let res;
  try {
    res = await fetch(path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(timeout),
    });
  } catch {
    throw new Error('No answer from the camera. Check the connection.');
  }
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const detail = Array.isArray(data?.detail) ? data.detail[0]?.msg : data?.detail;
    throw new Error(detail || `Request failed (${res.status})`);
  }
  return data;
}

export function toast(message, isError = false) {
  const box = $('toasts');
  const item = h('div', { className: isError ? 'toast error' : 'toast' }, message);
  box.append(item);
  // Showing it again moves it above dialogs that were opened later.
  if (box.matches(':popover-open')) box.hidePopover();
  box.showPopover();
  setTimeout(() => {
    item.remove();
    if (!box.childElementCount) box.hidePopover();
  }, isError ? 7000 : 3500);
}

/** Run an action and report failures; the button is disabled meanwhile. */
export async function attempt(action, button) {
  if (button) button.disabled = true;
  try {
    return await action();
  } catch (error) {
    toast(error.message, true);
    return undefined;
  } finally {
    if (button) button.disabled = false;
  }
}

/** Themed replacement for confirm() and prompt(), which would glare at night. */
export function ask(text, { ok = 'OK', input = false } = {}) {
  const dialog = $('ask');
  $('ask-text').textContent = text;
  $('ask-ok').textContent = ok;
  $('ask-input').hidden = !input;
  $('ask-input').required = input;
  $('ask-input').value = '';
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) => {
    dialog.addEventListener('close', () => {
      const accepted = dialog.returnValue === 'ok';
      resolve(input ? (accepted ? $('ask-input').value.trim() : '') : accepted);
    }, { once: true });
  });
}

export function store(key, value) {
  try {
    if (value === undefined) return localStorage[key];
    localStorage[key] = value;
  } catch { /* private mode */ }
  return value;
}

export function formatBytes(bytes) {
  const units = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (bytes >= 1000 && i < units.length - 1) { bytes /= 1000; i++; }
  return `${bytes.toFixed(i > 1 && bytes < 100 ? 1 : 0)} ${units[i]}`;
}

export function formatDuration(seconds) {
  const s = Math.round(seconds);
  if (s < 60) return `${s} s`;
  if (s < 3600) return `${Math.floor(s / 60)} min ${s % 60 ? `${s % 60} s` : ''}`.trim();
  return `${Math.floor(s / 3600)} h ${Math.floor((s % 3600) / 60)} min`;
}

export function formatExposure(us) {
  const round = (v) => String(Number(v.toPrecision(3)));
  if (us >= 1e6) return `${round(us / 1e6)} s`;
  if (us >= 1e3) return `${round(us / 1e3)} ms`;
  return `${Math.round(us)} µs`;
}

/** Understands "30", "2,5 s", "1/250", "10 ms" and "500 us"; returns µs or null. */
export function parseExposure(text) {
  const match = text.trim().toLowerCase().replace(',', '.')
    .match(/^(\d*\.?\d+)(?:\s*\/\s*(\d*\.?\d+))?\s*(s|ms|us|µs|μs)?$/);
  if (!match) return null;
  const unit = { ms: 1e3, us: 1, 'µs': 1, 'μs': 1 }[match[3]] ?? 1e6;
  const value = (Number(match[1]) / Number(match[2] ?? 1)) * unit;
  return Number.isFinite(value) && value > 0 ? Math.round(value) : null;
}

for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('click', (event) => {
    if (event.target === dialog || event.target.closest('[data-close]')) dialog.close();
  });
}
