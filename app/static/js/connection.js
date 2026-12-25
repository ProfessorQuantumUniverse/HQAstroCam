// Network status, hotspot, joining Wi-Fi and shutting down.
import { $, api, ask, attempt, h, toast } from './lib.js';

const MODES = { hotspot: 'Hotspot', wifi: 'Wi-Fi', ethernet: 'Ethernet', offline: 'Not connected' };
const SLOW = { timeout: 90000 };
let status = {};

function list(el, rows) {
  el.replaceChildren(...rows.filter(([, v]) => v).flatMap(([k, v]) => [h('dt', {}, k), h('dd', {}, v)]));
}

function render(data) {
  status = data;
  list($('net-status'), [
    ['Connected by', data.available ? MODES[data.mode] : 'Unknown, NetworkManager is not available'],
    ['Network', data.wifi],
    ['Address', data.addresses.map((a) => `http://${a}:${location.port || 80}`).join(', ')],
    ['Name', data.hostname],
  ]);
  list($('hotspot-details'), [
    ['Name', data.hotspot_ssid],
    ['Password', data.hotspot_password || 'Not set, see /etc/astrocam.conf'],
  ]);
  $('hotspot').textContent = data.hotspot ? 'Turn off hotspot' : 'Turn on hotspot';
  $('hotspot').disabled = $('scan').disabled = !data.available;
}

$('open-connection').addEventListener('click', () => {
  $('connection').showModal();
  attempt(async () => render(await api('GET', '/api/network')));
});

$('hotspot').addEventListener('click', () => attempt(async () => {
  const text = status.hotspot
    ? 'Turn off the hotspot? You lose this connection unless the camera is also on another network.'
    : `Turn on the hotspot? Then join “${status.hotspot_ssid}” and open http://10.42.0.1:8080.`;
  if (!await ask(text, { ok: status.hotspot ? 'Turn off' : 'Turn on' })) return;
  render(await api(status.hotspot ? 'DELETE' : 'POST', '/api/network/hotspot', undefined, SLOW));
}));

$('scan').addEventListener('click', (event) => attempt(async () => {
  event.target.textContent = 'Searching…';
  try {
    const { networks } = await api('GET', '/api/network/scan', undefined, SLOW);
    $('wifi').hidden = !networks.length;
    if (!networks.length) toast('No networks found');
    $('networks').replaceChildren(...networks.map((n, i) => h('label', {},
      h('input', { type: 'radio', name: 'ssid', value: n.ssid, checked: n.in_use || i === 0 }),
      n.ssid,
      h('small', {}, `${n.in_use ? 'connected, ' : ''}${n.secure ? '' : 'open, '}${n.signal} %`),
    )));
  } finally {
    event.target.textContent = 'Search again';
  }
}, event.target));

$('wifi').addEventListener('submit', (event) => {
  event.preventDefault();
  attempt(async () => {
    const ssid = new FormData(event.target).get('ssid');
    const password = $('wifi-password').value;
    toast(`Joining ${ssid}…`);
    render(await api('POST', '/api/network/connect', { ssid, password }, SLOW));
    $('wifi-password').value = '';
    toast(`Joined ${ssid}`);
  }, $('wifi-join'));
});

for (const [action, text, ok] of [
  ['poweroff', 'Shut down the Raspberry Pi? A running capture is stopped.', 'Shut down'],
  ['reboot', 'Restart the Raspberry Pi? A running capture is stopped.', 'Restart'],
]) {
  $(action).addEventListener('click', () => attempt(async () => {
    if (!await ask(text, { ok })) return;
    await api('POST', '/api/system/power', { action });
    toast(action === 'poweroff' ? 'Shutting down. Unplug when the green light stays off.' : 'Restarting…');
  }));
}
