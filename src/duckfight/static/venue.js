import * as THREE from 'three';
import { addMicroduckCrowd } from './crowd.js';

// The website's ArenaStage/SponsorArena palette and circular apron proportions.
// The yellow edge is the judged radius. All scenery is visual, outside physics.
const CLUB = {
  ink: 0x171717,
  yellow: 0xffd43d,
  pink: 0xf53d7a,
  teal: 0x2dd4bf,
  cream: 0xfff7df,
};

function canvasTexture(width, height, paint) {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  paint(canvas.getContext('2d'), width, height);
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = 16;
  return texture;
}

function wordmark(ctx, width, y, size) {
  const words = [
    ['DUCK', '#ffd43d'],
    ['FIGHT', '#f53d7a'],
    ['CLUB', '#2dd4bf'],
  ];
  ctx.font = `400 ${size}px Anton, sans-serif`;
  ctx.textAlign = 'left';
  ctx.textBaseline = 'middle';
  let x =
    (width -
      words.reduce((sum, [word]) => sum + ctx.measureText(word).width, 0)) /
    2;
  for (const [word, color] of words) {
    ctx.fillStyle = color;
    ctx.fillText(word, x, y);
    x += ctx.measureText(word).width;
  }
}

function mesh(parent, geometry, material, position, rotation) {
  const object = new THREE.Mesh(geometry, material);
  if (position) object.position.fromArray(position);
  if (rotation) object.rotation.fromArray(rotation);
  parent.add(object);
  return object;
}

function tube(parent, from, to, radius, material) {
  const a = new THREE.Vector3(...from),
    b = new THREE.Vector3(...to);
  const object = mesh(
    parent,
    new THREE.CylinderGeometry(radius, radius, a.distanceTo(b), 8),
    material,
  );
  object.position.copy(a).add(b).multiplyScalar(0.5);
  object.quaternion.setFromUnitVectors(
    new THREE.Vector3(0, 1, 0),
    b.sub(a).normalize(),
  );
  return object;
}

function flatBand(parent, inner, outer, material, height = -0.0015) {
  const object = mesh(
    parent,
    new THREE.RingGeometry(inner, outer, 128),
    material,
    [0, height, 0],
    [-Math.PI / 2, 0, 0],
  );
  object.receiveShadow = true;
  return object;
}

function crowd(parent) {
  const seats = [];
  const stand = new THREE.MeshStandardMaterial({
    color: 0x24222e,
    roughness: 0.95,
    side: THREE.DoubleSide,
  });
  const stepEdge = new THREE.MeshBasicMaterial({ color: 0x594a67 });
  for (let row = 0; row < 3; row++) {
    const radius = 1.8 + row * 0.27;
    for (const [inner, outer, mat, y] of [
      [radius - 0.14, radius + 0.16, stand, 0.015 + row * 0.13],
      [radius - 0.14, radius - 0.125, stepEdge, 0.016 + row * 0.13],
    ]) {
      mesh(
        parent,
        new THREE.RingGeometry(inner, outer, 64, 1, Math.PI, Math.PI),
        mat,
        [0, y, 0],
        [Math.PI / 2, 0, 0],
      );
    }
    for (let seat = 0; seat < 22; seat++) {
      const theta = Math.PI * (1.035 + (seat * 0.93) / 21);
      seats.push({
        x: Math.cos(theta) * radius,
        z: Math.sin(theta) * radius,
        y: 0.04 + row * 0.13,
        yaw: Math.atan2(-Math.cos(theta), -Math.sin(theta)),
      });
    }
  }
  return seats;
}

function apron(parent) {
  const pink = new THREE.MeshStandardMaterial({
    color: CLUB.pink,
    roughness: 0.7,
  });
  const black = new THREE.MeshStandardMaterial({
    color: CLUB.ink,
    roughness: 0.8,
  });
  // Keep the run-off apron coplanar with the physics floor: there is no artificial drop.
  flatBand(parent, 1, 1.27, pink, -0.0021);
  flatBand(parent, 1.27, 1.31, black, -0.0025);
}

function marquee(parent, badge, anisotropy) {
  // 4K lettering remains sharp in a full-screen 1080p/4K broadcast.
  const texture = canvasTexture(4096, 1024, (ctx, w, h) => {
    ctx.fillStyle = '#11121a';
    ctx.fillRect(0, 0, w, h);
    ctx.fillStyle = '#f53d7a';
    ctx.fillRect(0, 0, w, 24);
    ctx.drawImage(badge.image, 96, 175, 720, 720);
    ctx.save();
    ctx.translate(840, 0);
    wordmark(ctx, w - 936, h * 0.44, 390);
    ctx.fillStyle = '#fff7df';
    ctx.font = '500 80px "DM Sans", sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText("FIRST RULE: DON'T QUACK ABOUT IT.", (w - 936) / 2, h * 0.75);
    ctx.restore();
  });
  texture.anisotropy = anisotropy;
  mesh(parent, new THREE.PlaneGeometry(2.56, 0.64),
    new THREE.MeshBasicMaterial({ map: texture, toneMapped: false }), [0, 0.78, -2.02]);
  [-1, 1].forEach((side) => {
    const flag = new THREE.MeshStandardMaterial({
      color: side < 0 ? CLUB.teal : CLUB.pink,
      roughness: 0.9, side: THREE.DoubleSide,
    });
    mesh(parent, new THREE.PlaneGeometry(0.24, 0.72), flag, [side * 1.51, 0.65, -1.88]);
    mesh(parent, new THREE.PlaneGeometry(0.22, 0.22),
      new THREE.MeshBasicMaterial({ map: badge, transparent: true, depthWrite: false,
        toneMapped: false }), [side * 1.51, 0.71, -1.875]);
  });
}

async function addBranding(parent, anisotropy) {
  const loader = new THREE.TextureLoader();
  const [badge, paired, fost] = await Promise.all([
    loader.loadAsync(new URL('./brand/duckfightclub-badge.png', import.meta.url).href),
    loader.loadAsync(new URL('./brand/paired-summit.svg', import.meta.url).href),
    loader.loadAsync(new URL('./brand/fost.png', import.meta.url).href),
  ]);
  for (const texture of [badge, paired, fost]) {
    texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = anisotropy;
  }
  mesh(parent, new THREE.PlaneGeometry(0.65, 0.65),
    new THREE.MeshBasicMaterial({ map: badge, transparent: true, depthWrite: false,
      toneMapped: false }), [0, -0.0006, 0], [-Math.PI / 2, 0, 0]);
  const sponsors = canvasTexture(2340, 480, (ctx, w, h) => {
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, w, h);
    ctx.drawImage(paired.image, 64, 85, 310, 310);
    ctx.fillStyle = '#16191e';
    ctx.font = '700 205px "DM Sans", sans-serif';
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText('PAIR(ED)', 420, h / 2, 870);
    ctx.font = '400 150px "DM Sans", sans-serif';
    ctx.fillText('+', 1310, h / 2);
    const width = 820;
    const height = width * fost.image.height / fost.image.width;
    ctx.drawImage(fost.image, 1440, (h - height) / 2, width, height);
  });
  sponsors.anisotropy = anisotropy;
  // Three legible lockups sit wholly within the pink apron, outside the boundary.
  for (let index = 0; index < 3; index++) {
    const pivot = new THREE.Group();
    pivot.rotation.y = index * Math.PI * 2 / 3;
    mesh(pivot, new THREE.PlaneGeometry(0.78, 0.16),
      new THREE.MeshBasicMaterial({ map: sponsors, toneMapped: false }),
      [0, -0.0006, 1.12], [-Math.PI / 2, 0, 0]);
    parent.add(pivot);
  }
  marquee(parent, badge, anisotropy);
}

function truss(parent) {
  const metal = new THREE.MeshStandardMaterial({
    color: 0x525061,
    metalness: 0.7,
    roughness: 0.5,
  });
  for (const x of [-1.72, 1.72]) {
    tube(parent, [x, 0, -1.62], [x, 1.18, -1.62], 0.018, metal);
    tube(parent, [x + 0.07, 0, -1.62], [x + 0.07, 1.18, -1.62], 0.012, metal);
    for (let y = 0; y < 1.1; y += 0.19)
      tube(parent, [x, y, -1.62], [x + 0.07, y + 0.18, -1.62], 0.007, metal);
  }
  tube(parent, [-1.72, 1.18, -1.62], [1.79, 1.18, -1.62], 0.016, metal);
  tube(parent, [-1.72, 1.26, -1.62], [1.79, 1.26, -1.62], 0.012, metal);
  for (let x = -1.7; x < 1.7; x += 0.25)
    tube(parent, [x, 1.18, -1.62], [x + 0.25, 1.26, -1.62], 0.007, metal);
  const housing = new THREE.MeshStandardMaterial({
    color: 0x23232e,
    metalness: 0.4,
    roughness: 0.5,
  });
  for (const [x, color] of [
    [-1.33, CLUB.teal],
    [-0.5, CLUB.cream],
    [0.5, CLUB.cream],
    [1.33, CLUB.pink],
  ]) {
    const lamp = new THREE.Group();
    lamp.position.set(x, 1.13, -1.59);
    lamp.rotation.x = -0.32;
    mesh(lamp, new THREE.BoxGeometry(0.18, 0.1, 0.07), housing);
    const glow = new THREE.MeshBasicMaterial({ color });
    for (let row = 0; row < 2; row++)
      for (let col = 0; col < 3; col++)
        mesh(lamp, new THREE.SphereGeometry(0.019, 8, 6), glow, [
          (col - 1) * 0.049,
          (row - 0.5) * 0.043,
          0.035,
        ]);
    parent.add(lamp);
  }
}

export function buildVenue(scene, anisotropy, reducedMotion) {
  const group = new THREE.Group();
  const mat = mesh(
    group,
    new THREE.CircleGeometry(1, 128),
    new THREE.MeshStandardMaterial({ color: CLUB.ink, roughness: 0.78 }),
    [0, -0.0018, 0],
    [-Math.PI / 2, 0, 0],
  );
  mat.receiveShadow = true;
  apron(group);
  flatBand(
    group,
    0.976,
    1,
    new THREE.MeshBasicMaterial({ color: CLUB.yellow }),
  );
  for (const [x, color] of [
    [-0.2, CLUB.yellow],
    [0.2, CLUB.teal],
  ]) {
    mesh(
      group,
      new THREE.PlaneGeometry(0.012, 0.18),
      new THREE.MeshBasicMaterial({ color }),
      [x, -0.001, 0],
      [-Math.PI / 2, 0, 0],
    );
  }
  const seats = crowd(group);
  let animateCrowd = () => {};
  group.userData.ready = Promise.all([
    addBranding(group, anisotropy),
    addMicroduckCrowd(group, seats, reducedMotion).then((update) => { animateCrowd = update; }),
  ]);
  group.userData.update = (seconds) => animateCrowd(seconds);
  truss(group);
  scene.add(group);
  return group;
}
