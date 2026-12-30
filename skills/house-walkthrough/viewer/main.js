import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
import { Reflector } from 'three/addons/objects/Reflector.js';
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
import { createTour } from './tour.js';

const msg = document.getElementById('msg');
const renderer = new THREE.WebGLRenderer({ antialias: true });
const phone = matchMedia('(pointer: coarse)').matches;
// Sharp while standing still, fewer pixels while moving, so walking stays smooth on laptops and phones.
const SHARP = Math.min(devicePixelRatio, phone ? 1.5 : 2);
const FAST = SHARP * 0.65;
renderer.setPixelRatio(SHARP);
renderer.setSize(innerWidth, innerHeight);
renderer.toneMapping = THREE.NeutralToneMapping;
renderer.toneMappingExposure = 0.6;
document.body.prepend(renderer.domElement);

const scene = new THREE.Scene();
scene.background = new THREE.Color(0xbfd6ee);
const camera = new THREE.PerspectiveCamera(70, innerWidth / innerHeight, 0.05, 300);
scene.environment = new THREE.PMREMGenerator(renderer).fromScene(new RoomEnvironment(), 0.04).texture;
scene.environmentIntensity = 0.55;

// Baked surfaces take their diffuse light from the lightmap only; the environment just adds reflections.
function lightmapOnly(material) {
  material.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace('#include <lights_fragment_maps>',
      THREE.ShaderChunk.lights_fragment_maps.replace('iblIrradiance += getIBLIrradiance( geometryNormal );', ''));
  };
  material.customProgramCacheKey = () => 'baked';
}

const mirrors = [];
// Mirrors show a real reflection: a reflecting pane is laid over the room side of every mirror in the model.
function addMirrors(model) {
  model.updateMatrixWorld(true);
  const meshes = [];
  model.traverse((o) => { if (o.isMesh && o.material.name === 'w_mirror') meshes.push(o); });
  const boxes = [];
  for (const mesh of meshes) { // triangles that touch belong to the same mirror
    const pos = mesh.geometry.attributes.position, index = mesh.geometry.index;
    for (let i = 0; i < index.count; i += 3) {
      const box = new THREE.Box3();
      for (let k = 0; k < 3; k++) box.expandByPoint(new THREE.Vector3().fromBufferAttribute(pos, index.getX(i + k)).applyMatrix4(mesh.matrixWorld));
      for (let j = boxes.length - 1; j >= 0; j--) {
        if (boxes[j].clone().expandByScalar(0.005).intersectsBox(box)) box.union(boxes.splice(j, 1)[0]);
      }
      boxes.push(box);
    }
  }
  const panes = boxes.map((box) => {
    const size = box.getSize(new THREE.Vector3()), centre = box.getCenter(new THREE.Vector3());
    const axis = size.x < size.z ? 'x' : 'z'; // the thin side of the mirror
    const normal = new THREE.Vector3(axis === 'x' ? 1 : 0, 0, axis === 'z' ? 1 : 0);
    const free = (dir) => new THREE.Raycaster(centre.clone().addScaledVector(dir, size[axis] / 2 + 0.004), dir).intersectObject(model, true)[0]?.distance ?? 99;
    if (free(normal.clone().negate()) > free(normal)) normal.negate(); // face the open room, not the wall
    const pane = new Reflector(new THREE.PlaneGeometry(axis === 'x' ? size.z : size.x, size.y),
      { textureWidth: 384, textureHeight: 384, color: 0x8a8a8a });
    pane.position.copy(centre).addScaledVector(normal, size[axis] / 2 + 0.003);
    pane.lookAt(pane.position.clone().add(normal));
    return pane;
  });
  scene.add(...panes);
  mirrors.push(...panes);
}

async function load() {
  const info = await (await fetch('./assets/scene.json')).json();
  const textures = new THREE.TextureLoader();
  const maps = {};
  for (const name of info.baked) {
    const t = await textures.loadAsync(`./assets/lm_${name}.jpg`);
    t.flipY = false;
    t.channel = 1;
    t.colorSpace = THREE.SRGBColorSpace;
    maps[name] = t;
  }
  const gltf = await new GLTFLoader().setMeshoptDecoder(MeshoptDecoder).loadAsync('./assets/house.glb', (e) => {
    if (e.total) msg.textContent = `Loading… ${Math.round(100 * e.loaded / e.total)}%`;
  });
  const anisotropy = renderer.capabilities.getMaxAnisotropy();
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    const group = o.userData.lm ?? o.parent?.userData.lm;
    const m = o.material;
    if (m.map) m.map.anisotropy = anisotropy;
    if (group && maps[group]) {
      o.material = m.clone();
      o.material.lightMap = maps[group];
      o.material.lightMapIntensity = 4 * Math.PI;
      lightmapOnly(o.material);
    } else if (m.transparent) {
      m.depthWrite = false;
    }
  });
  scene.add(gltf.scene);
  addMirrors(gltf.scene);

  // Without a bake (or for plants and lamps) a sun and sky light the scene.
  const sun = new THREE.DirectionalLight(0xfff0d8, info.baked.length ? 0 : 2);
  sun.position.set(-8, 14, 12);
  scene.add(sun, new THREE.HemisphereLight(0xdcecff, 0x9a826a, info.baked.length ? 0 : 0.8));
  return info;
}

let info = null;
let x = 0, z = 0, eye = 1.6, yaw = 0, pitch = -0.05;
const keys = {};

function lookAt(spot) {
  x = spot.x;
  z = spot.z;
  yaw = Math.atan2(spot.lx - spot.x, spot.lz - spot.z);
  pitch = spot.pitch ?? -0.08;
  floorY = spot.y ?? (within(info.house, x, z) ? 0 : info.yard);
  eye = floorY + 1.6;
}

const RADIUS = 0.18;
const clear = (blocks, px, pz) => !blocks.some(([x0, x1, z0, z1]) =>
  px > x0 - RADIUS && px < x1 + RADIUS && pz > z0 - RADIUS && pz < z1 + RADIUS);
const within = ([x0, x1, z0, z1], px, pz) => px > x0 && px < x1 && pz > z0 && pz < z1;
let floorY = 0; // height of the floor under the walker, metres

// Two straight flights joined by a landing (only two-floor houses have info.stair).
// u climbs away from the side you enter, v runs across: the first flight has v below the split.
function stairHeight(px, pz) {
  const s = info.stair, half = s.steps * s.rise;
  const dx = px - s.origin[0], dz = pz - s.origin[1];
  const u = dx * s.u[0] + dz * s.u[1], v = dx * s.v[0] + dz * s.v[1];
  if (u >= s.landing) return half;
  if (v < s.split) return Math.min(half, s.rise * (1 + (u - s.start) / s.go));
  return Math.min(2 * half, half + s.rise * (1 + (s.landing - u) / s.go));
}

// The floor height at (px, pz) that can be stepped to from height h, or null if something is in the way.
function surface(px, pz, h) {
  const onStair = info.stair && within(info.stair.area, px, pz);
  const found = onStair
    ? [[stairHeight(px, pz), info.stair.blocks]]
    : [[within(info.house, px, pz) ? 0 : info.yard, info.blocks]];
  if (!onStair && info.upper && within(info.upper.area, px, pz)) found.push([info.upper.y, info.upper.blocks]);
  return found.find(([y, blocks]) => Math.abs(y - h) < 0.5 && clear(blocks, px, pz))?.[0] ?? null;
}

// About 94° across on a wide screen, close to what a person takes in when standing in a room.
function fitLens() {
  camera.aspect = innerWidth / innerHeight;
  camera.fov = Math.min(75, Math.max(50, 2 * Math.atan(Math.tan(THREE.MathUtils.degToRad(47)) / camera.aspect) * 180 / Math.PI));
  camera.updateProjectionMatrix();
}
fitLens();

// Room name with its clear inside size, and a mini-map drawn to scale.
const where = document.getElementById('msg');
const map = document.getElementById('map').getContext('2d');
const feet = (m) => {
  const inches = Math.round(m / 0.0254);
  return `${Math.floor(inches / 12)}′${inches % 12}″`;
};
function showWhere() {
  const rooms = info.upper && floorY > info.upper.y / 2 ? info.upper.rooms : info.rooms;
  const room = rooms.find((r) => x >= r.x0 && x <= r.x1 && z >= r.z0 && z <= r.z1);
  const text = room
    ? `${room.name} · ${feet(room.x1 - room.x0)} × ${feet(room.z1 - room.z0)} (${(room.x1 - room.x0).toFixed(2)} × ${(room.z1 - room.z0).toFixed(2)} m)`
    : 'Outside';
  if (where.textContent !== text) where.textContent = text;
  const [hx0, hx1, hz0, hz1] = info.house;
  const k = Math.min(110 / (hx1 - hx0), 150 / (hz1 - hz0));
  const px = (v) => 5 + (v - hx0) * k, pz = (v) => 5 + (v - hz0) * k;
  map.clearRect(0, 0, 120, 160);
  map.strokeStyle = '#666';
  for (const r of rooms) map.strokeRect(px(r.x0), pz(r.z0), (r.x1 - r.x0) * k, (r.z1 - r.z0) * k);
  map.fillStyle = '#d8432f';
  map.beginPath();
  for (const [turn, len] of [[0, 9], [2.5, 6], [-2.5, 6]]) map.lineTo(px(x) + Math.sin(yaw + turn) * len, pz(z) + Math.cos(yaw + turn) * len);
  map.fill();
}

// A slight head bob, one rise and fall per step.
const STRIDE = 0.7;
let walked = 0, bob = 0, moving = 0;
function onStep(metres) {
  walked += metres;
  moving = 0.12;
}
const caption = (text) => {
  const el = document.getElementById('caption');
  if (el.textContent !== text) el.textContent = text;
};
let tour = null;
function stopTour() {
  if (!tour?.active) return;
  tour.stop();
  document.getElementById('tour').textContent = '▶ Guided tour';
}

const clock = new THREE.Timer();
let drawn = ''; // the view on screen; cleared to force a redraw
function frame() {
  clock.update();
  const dt = Math.min(clock.getDelta(), 0.05);
  if (tour.active) {
    const view = { x, z, yaw, pitch };
    tour.update(view, dt);
    ({ x, z, yaw, pitch } = view);
    floorY = surface(x, z, floorY) ?? floorY;
    if (!tour.active) document.getElementById('tour').textContent = '▶ Guided tour';
  } else {
    if (keys.tl) yaw += 1.8 * dt;
    if (keys.tr) yaw -= 1.8 * dt;
    const f = (keys.f ? 1 : 0) - (keys.b ? 1 : 0);
    const s = (keys.r ? 1 : 0) - (keys.l ? 1 : 0);
    const v = (1.5 * dt) / Math.max(1, Math.hypot(f, s));
    const nx = x + (Math.sin(yaw) * f - Math.cos(yaw) * s) * v;
    const nz = z + (Math.cos(yaw) * f + Math.sin(yaw) * s) * v;
    const [px, pz] = [x, z];
    let h = surface(nx, z, floorY);
    if (h !== null) { x = nx; floorY = h; }
    h = surface(x, nz, floorY);
    if (h !== null) { z = nz; floorY = h; }
    if (x !== px || z !== pz) onStep(Math.hypot(x - px, z - pz));
  }
  eye += (floorY + 1.6 - eye) * Math.min(1, dt * 8);
  moving = Math.max(0, moving - dt);
  bob += ((moving ? Math.abs(Math.sin((walked / STRIDE) * Math.PI)) * 0.028 : 0) - bob) * Math.min(1, dt * 14);
  const h = eye + bob;
  const view = [x, z, h, yaw, pitch].map((v) => v.toFixed(4)).join();
  // nothing moved: keep the picture already on screen, after one last sharp redraw
  const still = view === drawn;
  if (still && renderer.getPixelRatio() === SHARP) return;
  drawn = view;
  renderer.setPixelRatio(still ? SHARP : FAST);
  // every mirror in use draws the house a second time, so only the ones close by are on
  for (const m of mirrors) {
    const r = m.userData.room;
    m.visible = !!r && x >= r.x0 && x <= r.x1 && z >= r.z0 && z <= r.z1 && Math.abs(m.position.y - h) < 1.5;
  }
  camera.position.set(x, h, z);
  camera.lookAt(x + Math.sin(yaw) * Math.cos(pitch), h + Math.sin(pitch), z + Math.cos(yaw) * Math.cos(pitch));
  showWhere();
  renderer.render(scene, camera);
}

const KEYS = { w: 'f', s: 'b', a: 'l', d: 'r', arrowup: 'f', arrowdown: 'b', arrowleft: 'tl', arrowright: 'tr' };
addEventListener('keydown', (e) => {
  const k = KEYS[e.key.toLowerCase()];
  if (k) { e.preventDefault(); stopTour(); keys[k] = true; }
});
addEventListener('keyup', (e) => {
  const k = KEYS[e.key.toLowerCase()];
  if (k) keys[k] = false;
});
addEventListener('blur', () => Object.keys(keys).forEach((k) => { keys[k] = false; }));
for (const b of document.querySelectorAll('#pad button')) {
  b.onpointerdown = (e) => { b.setPointerCapture(e.pointerId); stopTour(); keys[b.dataset.k] = true; };
  b.onpointerup = b.onpointercancel = b.onlostpointercapture = () => { keys[b.dataset.k] = false; };
}

const canvas = renderer.domElement;
canvas.addEventListener('webglcontextrestored', () => { drawn = ''; });
let drag = null;
canvas.onpointerdown = (e) => { stopTour(); drag = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
canvas.onpointermove = (e) => {
  if (!drag) return;
  yaw += (e.clientX - drag[0]) * 0.004;
  pitch = Math.max(-1, Math.min(1, pitch + (e.clientY - drag[1]) * 0.003));
  drag = [e.clientX, e.clientY];
};
canvas.onpointerup = canvas.onpointercancel = () => { drag = null; };
addEventListener('resize', () => {
  fitLens();
  renderer.setSize(innerWidth, innerHeight);
  drawn = '';
});

// phone controls: a Rooms menu, full screen (where the browser allows it) and the rotate hint
const roomMenu = document.getElementById('go'), roomButton = document.getElementById('rooms');
function showRooms(open) {
  roomMenu.classList.toggle('open', open);
  roomButton.setAttribute('aria-expanded', open);
}
roomButton.onclick = () => showRooms(!roomMenu.classList.contains('open'));
canvas.addEventListener('pointerdown', () => showRooms(false));
const full = document.getElementById('full');
const page = document.documentElement;
const request = page.requestFullscreen ?? page.webkitRequestFullscreen;
const current = () => document.fullscreenElement ?? document.webkitFullscreenElement;
// opened from a home-screen icon there are no browser bars left to hide
full.hidden = matchMedia('(display-mode: standalone)').matches || navigator.standalone === true;
full.onclick = async () => {
  if (current()) { await (document.exitFullscreen ?? document.webkitExitFullscreen).call(document); return; }
  if (!request) { // iPhone Safari does not let a web page go full screen by itself
    caption('On iPhone: tap Share, then "Add to Home Screen", and open the house from that icon.');
    setTimeout(() => caption(''), 7000);
    return;
  }
  await request.call(page);
  screen.orientation?.lock?.('landscape').catch(() => {}); // not every browser allows locking
};
for (const type of ['fullscreenchange', 'webkitfullscreenchange']) {
  document.addEventListener(type, () => { full.textContent = current() ? 'Exit full screen' : 'Full screen'; });
}
document.getElementById('stay').onclick = () => document.getElementById('rotate').classList.add('hidden');

load().then((data) => {
  info = data;
  if (info.title) document.title = `${info.title} – 3D walkthrough`;
  const go = document.getElementById('go');
  for (const spot of info.spots) {
    const b = document.createElement('button');
    b.textContent = spot.name;
    b.onclick = () => { stopTour(); lookAt(spot); showRooms(false); };
    go.appendChild(b);
  }
  for (const m of mirrors) { // the room each mirror faces
    const p = m.getWorldDirection(new THREE.Vector3()).multiplyScalar(0.2).add(m.position);
    const rooms = info.upper && p.y > info.upper.y ? info.upper.rooms : info.rooms;
    m.userData.room = rooms.find((r) => p.x >= r.x0 && p.x <= r.x1 && p.z >= r.z0 && p.z <= r.z1);
  }
  lookAt(info.spots.find((s) => s.name === 'Living'));
  tour = createTour(info, caption, onStep);
  const tourButton = document.getElementById('tour');
  tourButton.onclick = () => {
    showRooms(false);
    if (tour.active) { stopTour(); return; }
    const view = { x, z, yaw, pitch };
    tour.start(view);
    ({ x, z, yaw, pitch } = view);
    floorY = info.yard;
    tourButton.textContent = '■ Stop tour';
  };
  renderer.setAnimationLoop(frame);
  window.walkthrough = { ready: true, go: (name) => lookAt(info.spots.find((s) => s.name === name)),
    // used by the automated test: every metre of the tour route that runs into a wall or furniture
    routeClashes: () => {
      const bad = [];
      let at = null, h = info.yard;
      for (const step of tour.route) {
        if (step.start) at = tour.world(step.start);
        for (const point of step.walk ?? []) {
          const to = tour.world(point), n = Math.ceil(Math.hypot(to.x - at.x, to.z - at.z) / 0.05);
          for (let i = 0; i <= n; i++) {
            const px = at.x + ((to.x - at.x) * i) / (n || 1), pz = at.z + ((to.z - at.z) * i) / (n || 1);
            const next = surface(px, pz, h);
            if (next === null) { bad.push([point, px.toFixed(2), pz.toFixed(2), h.toFixed(2)]); break; }
            h = next;
          }
          at = to;
        }
      }
      return bad;
    } };
}).catch((err) => {
  msg.textContent = location.protocol === 'file:'
    ? 'Open this through a local server: python3 -m http.server'
    : `Could not load the house: ${err.message}`;
  console.error(err);
});
