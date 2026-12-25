// The Raspberry Pi HQ Camera with a 16 mm lens, modelled in millimetres from simple shapes.
// The optical axis is z; the lens looks towards +z.
import * as THREE from './vendor/three.module.min.js';

const MM = 1 / 42;

function studio(renderer) {
  const room = new THREE.Scene();
  const lamp = (w, h, x, y, z, power) => {
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(power, power, power), side: THREE.DoubleSide }));
    m.position.set(x, y, z);
    m.lookAt(0, 0, 0);
    room.add(m);
  };
  room.background = new THREE.Color(0x0b0c10);
  lamp(9, 3, 0, 6, 2, 16);
  lamp(2.4, 8, -6, 1, 3, 13);
  lamp(3, 3, -2, 2, 7, 3);
  lamp(2, 7, 6, 0, 0, 12);
  lamp(5, 1, 0, -5, 4, 1.2);
  const generator = new THREE.PMREMGenerator(renderer);
  const map = generator.fromScene(room, 0.03).texture;
  generator.dispose();
  return map;
}

function drawn(w, h, paint) {
  const c = document.createElement('canvas');
  c.width = w; c.height = h;
  paint(c.getContext('2d'), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace;
  t.anisotropy = 8;
  return t;
}

export function buildCamera(renderer) {
  const env = studio(renderer);
  const mat = (color, roughness, metalness = 0, extra = {}) =>
    new THREE.MeshPhysicalMaterial({ color, roughness, metalness, envMap: env, ...extra });
  const black = mat(0x2a2c33, 0.34, 0.7), matte = mat(0x1b1c20, 0.6, 0.35), steel = mat(0xb9bcc4, 0.26, 1);
  const glass = mat(0x0a1024, 0.03, 0.1, { clearcoat: 1, clearcoatRoughness: 0.02, iridescence: 1, iridescenceIOR: 1.7, iridescenceThicknessRange: [180, 320], specularIntensity: 1 });

  const group = new THREE.Group(), parts = [];
  const part = (home, away, anchor) => {
    const g = new THREE.Group();
    g.scale.setScalar(MM);
    parts.push({ g, home, away, anchor });
    group.add(g);
    return g;
  };
  const add = (parent, geometry, material, x = 0, y = 0, z = 0) => {
    const m = new THREE.Mesh(geometry, material);
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  };
  // Turned part from a list of [radius, z] points.
  const turned = (points) => {
    const g = new THREE.LatheGeometry(points.map(([r, z]) => new THREE.Vector2(r, z)), 96);
    g.rotateX(Math.PI / 2);
    return g;
  };
  // Ring with grip ridges.
  const grip = (r, z0, z1, teeth, depth) => {
    const s = new THREE.Shape(), n = teeth * 4;
    for (let i = 0; i <= n; i++) {
      const a = (i / n) * Math.PI * 2, q = r - (i % 4 < 2 ? 0 : depth);
      s[i ? 'lineTo' : 'moveTo'](Math.cos(a) * q, Math.sin(a) * q);
    }
    const hole = new THREE.Path();
    hole.absarc(0, 0, r - 3, 0, Math.PI * 2, true);
    s.holes.push(hole);
    const g = new THREE.ExtrudeGeometry(s, { depth: z1 - z0, bevelEnabled: false, curveSegments: 48 });
    g.translate(0, 0, z0);
    return g;
  };
  const plate = (w, h, r, depth, holes) => {
    const s = new THREE.Shape(), x = w / 2, y = h / 2;
    s.moveTo(-x + r, -y); s.lineTo(x - r, -y); s.absarc(x - r, -y + r, r, -Math.PI / 2, 0);
    s.lineTo(x, y - r); s.absarc(x - r, y - r, r, 0, Math.PI / 2);
    s.lineTo(-x + r, y); s.absarc(-x + r, y - r, r, Math.PI / 2, Math.PI);
    s.lineTo(-x, -y + r); s.absarc(-x + r, -y + r, r, Math.PI, Math.PI * 1.5);
    for (const [hx, hy, hr] of holes) {
      const p = new THREE.Path();
      p.absarc(hx, hy, hr, 0, Math.PI * 2, true);
      s.holes.push(p);
    }
    return new THREE.ExtrudeGeometry(s, { depth, bevelEnabled: true, bevelSize: 0.25, bevelThickness: 0.25, bevelSegments: 2, curveSegments: 32 });
  };

  // Lens
  const lens = part(12, 66, [0, 20, 22]);
  add(lens, turned([[12, 0], [15.5, 0], [16.5, 1], [16.5, 7], [18, 8], [18, 30], [17.3, 31], [17.3, 33], [19.3, 34], [19.3, 45], [18.6, 46], [16.6, 46], [16.2, 45], [13.6, 40.5], [12.8, 40]]), black);
  add(lens, grip(19.1, 10, 17, 44, 0.8), matte);
  add(lens, grip(19.1, 21, 29, 44, 0.8), matte);
  add(lens, turned([[18.08, 18], [18.08, 20.2]]), mat(0xffffff, 0.6, 0, {
    map: drawn(2048, 48, (c, w, h) => {
      c.fillStyle = '#121317'; c.fillRect(0, 0, w, h);
      c.fillStyle = '#f1efe8'; c.font = '600 32px sans-serif'; c.textBaseline = 'middle';
      c.translate(0, h); c.scale(1, -1);
      for (let k = 0; k < 2; k++) ['1.4', '2', '2.8', '4', '5.6', '8', '11', '16'].forEach((s, i) => c.fillText(s, 40 + i * 122 + k * 1024, h / 2));
    }),
  }));
  add(lens, new THREE.SphereGeometry(26, 48, 24, 0, Math.PI * 2, 0, 0.52).rotateX(Math.PI / 2), glass, 0, 0, 17.6);
  add(lens, new THREE.CircleGeometry(10, 48).rotateY(Math.PI), glass, 0, 0, 1);

  // C-CS adapter
  const adapter = part(7, 40, [0, -19, 2.5]);
  add(adapter, turned([[12.7, 0], [15.2, 0], [15.2, 5], [12.7, 5], [12.7, 0]]), steel);
  add(adapter, grip(15.6, 1, 4, 60, 0.4), steel);

  // Housing with the back focus ring
  const mount = part(1.5, 14, [0, 21, 6]);
  add(mount, plate(34, 34, 5, 4, [[0, 0, 8]]), black);
  add(mount, turned([[12.6, 3], [17.5, 3], [17.5, 8], [16.8, 8.6], [12.9, 8.6], [12.6, 3]]), black);
  add(mount, grip(18, 4.4, 7.4, 70, 0.5), matte);
  add(mount, new THREE.BoxGeometry(14, 7, 9), black, 0, -19.5, 4);
  add(mount, new THREE.CylinderGeometry(3.2, 3.2, 0.4, 32), steel, 0, -23.1, 4);
  for (const x of [-14, 14]) for (const y of [-14, 14]) add(mount, new THREE.CylinderGeometry(1.4, 1.4, 0.8, 6).rotateX(Math.PI / 2), steel, x, y, 4.5);

  // Sensor
  const sensor = part(0.4, -10, [0, -9, 0.6]);
  add(sensor, new THREE.BoxGeometry(12.5, 11, 1.2), matte);
  add(sensor, new THREE.PlaneGeometry(11.4, 9.9), mat(0x8d7436, 0.35, 0.9), 0, 0, 0.62);
  add(sensor, new THREE.PlaneGeometry(8.2, 6.8), matte, 0, 0, 0.66);
  add(sensor, new THREE.PlaneGeometry(6.29, 4.71), mat(0x3a2f66, 0.12, 0.85, { iridescence: 1, iridescenceIOR: 2, iridescenceThicknessRange: [300, 520], clearcoat: 1 }), 0, 0, 0.7);

  // Circuit board
  const board = part(-2, -36, [0, 22, 0]);
  add(board, plate(38, 38, 3, 1.1, [[-15, -15, 1.4], [15, -15, 1.4], [-15, 15, 1.4], [15, 15, 1.4]]), mat(0x07331c, 0.42, 0.1, { clearcoat: 0.6, clearcoatRoughness: 0.25 }));
  for (const x of [-15, 15]) for (const y of [-15, 15]) add(board, new THREE.RingGeometry(1.4, 2.5, 32), mat(0xd9b45a, 0.3, 1), x, y, 1.4);
  const chip = mat(0x101114, 0.5), tin = mat(0xc9ccd2, 0.35, 0.9), tan = mat(0x9a7a55, 0.6);
  let seed = 5;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  for (let i = 0; i < 46; i++) {
    const a = rnd() * Math.PI * 2, r = 9.5 + rnd() * 6;
    const x = Math.max(-16.5, Math.min(16.5, Math.cos(a) * r * 1.15)), y = Math.max(-11, Math.min(16.5, Math.sin(a) * r * 1.15));
    if (Math.abs(x) > 11.5 && Math.abs(Math.abs(y) - 15) < 3.5) continue;
    const flat = rnd() > 0.5;
    add(board, new THREE.BoxGeometry(flat ? 1.7 : 0.9, flat ? 0.9 : 1.7, 0.7), rnd() > 0.45 ? tan : tin, x, y, 1.6);
  }
  add(board, new THREE.BoxGeometry(3.4, 3.4, 0.9), chip, -12.5, 5, 1.7);
  add(board, new THREE.BoxGeometry(2.6, 4, 0.9), chip, 12.8, -3, 1.7);
  add(board, new THREE.BoxGeometry(21, 4, 2.6), mat(0xe9e6dc, 0.55), 0, -16, -1.4);
  add(board, new THREE.BoxGeometry(21, 1.4, 2.8), chip, 0, -18.4, -1.4);

  const key = new THREE.DirectionalLight(0xffffff, 3);
  key.position.set(-3, 4, 5);
  group.add(key);

  return {
    group,
    explode(f) {
      const shift = THREE.MathUtils.lerp(26, 24, f);
      for (const p of parts) p.g.position.z = (THREE.MathUtils.lerp(p.home, p.away * 1.12, f) - shift) * MM;
    },
    anchor: (i, out) => parts[i].g.localToWorld(out.set(...parts[i].anchor)),
  };
}
