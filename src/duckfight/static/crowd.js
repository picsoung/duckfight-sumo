import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { mergeGeometries, toCreasedNormals } from 'three/addons/utils/BufferGeometryUtils.js';

// The same lightweight model + kinematics used by Microduck Arena's tug crowd.
// Asset origins and terms are recorded in simulator/PROVENANCE.md.
const POSE = [0, -0.087266, -0.457924, -0.00494, 0.452984,
  0.349066, 0.349066, 0, 0, 0, 0.087266, 0.457924, 0.00494, -0.452984];
const SHELLS = [0xeee8d8, 0x2dd4bf, 0xffd43d, 0xf53d7a, 0xb69be8];

function paint(name, shell) {
  if (/shell/.test(name)) return shell;
  if (/jaw|mouth|foot|sole/.test(name)) return 0xf0b347;
  if (/xl330|bearing|pcb|speaker|support|np_f970|lens|noenoeil|face_part/.test(name)) return 0x29313a;
  return 0xd7d9d1;
}

function posedParts(kinematics, sources) {
  const root = new THREE.Group();
  root.rotation.x = -Math.PI / 2;
  const bodies = new Map();
  for (const body of kinematics.bodies) {
    const group = new THREE.Group();
    group.position.fromArray(body.pos);
    group.quaternion.set(body.quat[1], body.quat[2], body.quat[3], body.quat[0]);
    if (body.joint) {
      const joint = body.joint;
      group.quaternion.multiply(new THREE.Quaternion().setFromAxisAngle(
        new THREE.Vector3(...joint.axis).normalize(), POSE[joint.actuator_index],
      ));
    }
    bodies.set(body.name, group);
  }
  for (const body of kinematics.bodies)
    (bodies.get(body.parent) || root).add(bodies.get(body.name));
  root.updateMatrixWorld(true);
  const parts = [];
  for (const body of kinematics.bodies) {
    for (const geom of body.geoms) {
      const source = sources.get(geom.mesh);
      if (!source) throw new Error(`Crowd model is missing ${geom.mesh}`);
      const local = new THREE.Matrix4().compose(
        new THREE.Vector3(...geom.pos),
        new THREE.Quaternion(geom.quat[1], geom.quat[2], geom.quat[3], geom.quat[0]),
        new THREE.Vector3(1, 1, 1),
      );
      const geometry = source.clone().applyMatrix4(
        new THREE.Matrix4().multiplyMatrices(bodies.get(body.name).matrixWorld, local),
      );
      parts.push({ geometry, name: geom.mesh });
    }
  }
  return parts;
}

export async function addMicroduckCrowd(parent, seats, reducedMotion) {
  const [gltf, kinematics] = await Promise.all([
    new GLTFLoader().loadAsync(new URL('./robot/microduck-crowd.glb', import.meta.url).href),
    fetch(new URL('./robot/crowd-kinematics.json', import.meta.url).href).then((response) => {
      if (!response.ok) throw new Error('Could not load spectator kinematics');
      return response.json();
    }),
  ]);
  const sources = new Map();
  gltf.scene.traverse((node) => {
    if (!node.isMesh) return;
    const raw = node.geometry.clone();
    raw.deleteAttribute('normal');
    raw.deleteAttribute('uv');
    // The normal utility's weld grid is in model units; evaluate in millimetres.
    raw.scale(1000, 1000, 1000);
    const geometry = toCreasedNormals(raw, Math.PI / 5);
    geometry.scale(0.001, 0.001, 0.001);
    sources.set(node.userData.meshFile || node.geometry.name, geometry);
    raw.dispose();
    node.geometry.dispose();
    const materials = Array.isArray(node.material) ? node.material : [node.material];
    materials.forEach((material) => material.dispose());
  });
  const parts = posedParts(kinematics, sources);
  const flocks = SHELLS.map((shell, colorIndex) => {
    const pieces = parts.map(({ geometry, name }) => {
      const copy = geometry.clone();
      const count = copy.getAttribute('position').count;
      const colors = new Float32Array(count * 3);
      const color = new THREE.Color(paint(name, shell));
      for (let i = 0; i < count; i++) color.toArray(colors, i * 3);
      copy.setAttribute('color', new THREE.BufferAttribute(colors, 3));
      return copy;
    });
    const fused = mergeGeometries(pieces);
    if (!fused) throw new Error('Could not assemble the Microduck spectators');
    pieces.forEach((piece) => piece.dispose());
    // Place the feet on the tier even if the source stand keyframe changes.
    fused.computeBoundingBox();
    fused.translate(0, -fused.boundingBox.min.y, 0);
    const mine = seats.filter((_, i) => i % SHELLS.length === colorIndex);
    const instances = new THREE.InstancedMesh(fused,
      new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.75 }), mine.length);
    instances.name = `Microduck audience ${colorIndex + 1}`;
    instances.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
    parent.add(instances);
    return { instances, seats: mine };
  });
  parts.forEach(({ geometry }) => geometry.dispose());
  sources.forEach((geometry) => geometry.dispose());
  const dummy = new THREE.Object3D();
  const update = (seconds) => {
    for (const { instances, seats: mine } of flocks) {
      mine.forEach((seat, index) => {
        const phase = index * 2.4 + seconds * 1.7;
        dummy.position.set(seat.x, seat.y, seat.z);
        // The model's forward axis becomes +X after the Z-up conversion.
        dummy.rotation.set(0, seat.yaw - Math.PI / 2 +
          (reducedMotion() ? 0 : Math.sin(phase) * 0.035), 0);
        dummy.updateMatrix();
        instances.setMatrixAt(index, dummy.matrix);
      });
      instances.instanceMatrix.needsUpdate = true;
    }
  };
  update(0);
  flocks.forEach(({ instances }) => {
    instances.computeBoundingSphere();
    instances.boundingSphere.radius += 0.1;
  });
  return update;
}
