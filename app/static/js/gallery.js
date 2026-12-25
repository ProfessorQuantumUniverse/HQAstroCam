// Captured files: grid, selection, ZIP download and full-size viewer.
import { $, api, ask, attempt, formatBytes, h, icon, toast } from './lib.js';

const PAGE = 60;
const url = (name) => `/api/files/${encodeURIComponent(name)}`;

let files = [];
let shown = PAGE;
let filter = 'all';
let current = null;
const selected = new Set();

const visible = () => (filter === 'all' ? files : files.filter((f) => f.kind === filter));

export async function refresh() {
  files = (await api('GET', '/api/files')).files;
  const names = new Set(files.map((f) => f.name));
  for (const name of selected) if (!names.has(name)) selected.delete(name);
  render();
}

function render() {
  const list = visible();
  $('grid').replaceChildren(...list.slice(0, shown).map(card));
  $('more').hidden = list.length <= shown;
  $('gallery-empty').hidden = list.length > 0;
  $('gallery-empty').textContent = files.length
    ? 'Nothing of this type yet.' : 'No captures yet. Photos and videos you take appear here.';
  updateSelection();
}

function card(file) {
  let preview = icon(file.kind === 'video' ? 'film' : 'raw');
  if (file.kind === 'image') {
    preview = h('img', { src: `${url(file.name)}/thumbnail?${file.mtime}`, alt: '', loading: 'lazy' });
    preview.addEventListener('error', () => preview.replaceWith(icon('images')), { once: true });
  }
  const open = h('button', { className: 'open', ariaLabel: `Open ${file.name}` }, preview);
  open.dataset.open = file.name;
  const box = h('input', { type: 'checkbox', value: file.name, checked: selected.has(file.name), ariaLabel: `Select ${file.name}` });
  return h('article', { className: 'card' }, open, h('label', { className: 'pick' }, box), h('div', {},
    // Only the start may be cut off: frames of a sequence differ in their last digits.
    h('b', { title: file.name }, h('span', {}, file.name.slice(0, -9)), h('span', {}, file.name.slice(-9))),
    h('small', {}, `${formatBytes(file.size)}, ${new Date(file.mtime * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' })}`),
  ));
}

function updateSelection() {
  const chosen = files.filter((f) => selected.has(f.name));
  const size = chosen.reduce((sum, f) => sum + f.size, 0);
  $('selection').textContent = chosen.length ? `${chosen.length} selected, ${formatBytes(size)}` : `${visible().length} files`;
  $('zip').disabled = $('delete').disabled = !chosen.length;
  $('select-all').textContent = allSelected() ? 'Select none' : 'Select all';
  $('select-all').disabled = !visible().length;
}

const allSelected = () => visible().length > 0 && visible().every((f) => selected.has(f.name));

$('open-gallery').addEventListener('click', () => openGallery());
export function openGallery() {
  shown = PAGE;
  if (!$('gallery').open) $('gallery').showModal();
  attempt(refresh);
}

$('gallery-filter').addEventListener('change', (event) => {
  filter = event.target.value;
  shown = PAGE;
  selected.clear();
  render();
});
$('more').addEventListener('click', () => { shown += PAGE; render(); });
$('grid').addEventListener('change', (event) => {
  if (event.target.checked) selected.add(event.target.value);
  else selected.delete(event.target.value);
  updateSelection();
});
$('grid').addEventListener('click', (event) => {
  const name = event.target.closest('[data-open]')?.dataset.open;
  if (name) show(name);
});
$('select-all').addEventListener('click', () => {
  if (allSelected()) selected.clear();
  else visible().forEach((f) => selected.add(f.name));
  render();
});

$('delete').addEventListener('click', () => attempt(async () => {
  const names = [...selected];
  const what = names.length === 1 ? names[0] : `${names.length} files`;
  if (!await ask(`Delete ${what}? This cannot be undone.`, { ok: 'Delete' })) return;
  const { deleted } = await api('POST', '/api/files/delete', { names }, { timeout: 60000 });
  selected.clear();
  await refresh();
  toast(deleted === 1 ? '1 file deleted' : `${deleted} files deleted`);
}));

$('zip').addEventListener('click', () => {
  // A real form lets the browser stream gigabytes to disk instead of into memory.
  const form = h('form', { method: 'post', action: '/api/files/zip' },
    ...[...selected].map((name) => h('input', { type: 'hidden', name: 'name', value: name })));
  document.body.append(form);
  form.submit();
  form.remove();
});

/* Viewer */

function show(name) {
  const file = files.find((f) => f.name === name);
  if (!file) return;
  current = name;
  const source = url(name);
  $('lightbox-media').replaceChildren(
    file.kind === 'image' ? h('img', { src: source, alt: name })
      : file.kind === 'video' ? h('video', { src: source, controls: true, autoplay: true, muted: true, loop: true })
        : h('p', { className: 'empty' }, 'RAW files cannot be shown in the browser. Download it to develop or stack it.'),
  );
  $('lightbox-name').textContent = `${name} (${formatBytes(file.size)})`;
  $('lightbox-download').href = `${source}?download=true`;
  const list = visible();
  const index = list.indexOf(file);
  $('lightbox-prev').disabled = index <= 0;
  $('lightbox-next').disabled = index === list.length - 1;
  if (!$('lightbox').open) $('lightbox').showModal();
}

function step(offset) {
  const list = visible();
  const next = list[list.findIndex((f) => f.name === current) + offset];
  if (next) show(next.name);
}
$('lightbox-prev').addEventListener('click', () => step(-1));
$('lightbox-next').addEventListener('click', () => step(1));
$('lightbox').addEventListener('keydown', (event) => {
  if (event.key === 'ArrowLeft') step(-1);
  if (event.key === 'ArrowRight') step(1);
});
// Stops video playback and frees the picture.
$('lightbox').addEventListener('close', () => $('lightbox-media').replaceChildren());
