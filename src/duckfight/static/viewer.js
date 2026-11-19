import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { buildVenue } from './venue.js';
import { cameraShot, fitShot, CAMERA_PRESETS } from './camera.js';

const COLORS = [0x8ce6b8, 0xfa7d61];

export class ArenaView {
  constructor(mount, onTime, onEnded) {
    this.mount = mount;
    this.onTime = onTime;
    this.onEnded = onEnded;
    this.playing = false;
    this.liveFrames = null;
    this.rate = 1;
    this.elapsed = 0;
    this.cameraMode = 'wide';
    this.cameraSeconds = 0;
    this.reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
    this.fightFocus = new THREE.Vector3(0, 0.1, 0);
    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x10121b);
    this.scene.fog = new THREE.Fog(0x10121b, 5, 14);
    this.camera = new THREE.PerspectiveCamera(42, 1, 0.01, 50);
    this.camera.position.set(1.46, 1.2, 2.0);
    this.renderer = new THREE.WebGLRenderer({ antialias: true });
    this.renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.15;
    mount.append(this.renderer.domElement);
    this.controls = new OrbitControls(this.camera, this.renderer.domElement);
    this.controls.target.set(0, 0.04, 0);
    this.controls.minDistance = 0.5;
    this.controls.maxDistance = 8;
    this.controls.maxPolarAngle = Math.PI * 0.48;
    this.controls.update();
    this.controls.addEventListener('start', () => {
      this.cameraMode = 'manual';
      this.cameraTransition = null;
      this.onCameraChange?.('manual');
    });
    this.scene.add(new THREE.HemisphereLight(0xfff3b8, 0x492968, 1.4));
    const key = new THREE.DirectionalLight(0xfff7df, 3.0);
    key.position.set(-1.5, 4, 2.5);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    key.shadow.camera.left = key.shadow.camera.bottom = -3;
    key.shadow.camera.right = key.shadow.camera.top = 3;
    key.shadow.bias = -0.0002;
    this.scene.add(key);
    const rim = new THREE.DirectionalLight(0x2dd4bf, 1.3);
    rim.position.set(2, 2, -3);
    this.scene.add(rim);
    const pinkFill = new THREE.DirectionalLight(0xf53d7a, 0.8);
    pinkFill.position.set(-3, 1.5, -1);
    this.scene.add(pinkFill);
    const floor = new THREE.Mesh(
      new THREE.PlaneGeometry(30, 30),
      new THREE.MeshStandardMaterial({ color: 0x10121b, roughness: 1 }),
    );
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -0.004;
    floor.receiveShadow = true;
    this.scene.add(floor);
    this.venue = buildVenue(this.scene, this.renderer.capabilities.getMaxAnisotropy(),
      () => this.reducedMotion.matches);
    this.ready = this.venue.userData.ready;
    this.world = new THREE.Group();
    this.world.rotation.x = -Math.PI / 2; // MuJoCo Z-up -> Three.js Y-up.
    this.scene.add(this.world);
    this.materials = COLORS.map(
      (color) =>
        new THREE.MeshStandardMaterial({
          color,
          roughness: 0.58,
          metalness: 0.08,
        }),
    );
    this.plastic = new THREE.MeshStandardMaterial({
      color: 0xdce0dc,
      roughness: 0.6,
    });
    this.hardware = new THREE.MeshStandardMaterial({
      color: 0x343e47,
      roughness: 0.65,
      metalness: 0.25,
    });
    this.face = new THREE.MeshStandardMaterial({
      color: 0x101820,
      roughness: 0.3,
    });
    this.beak = new THREE.MeshStandardMaterial({
      color: 0xf0b347,
      roughness: 0.65,
    });
    this.bodyGroups = [];
    this.geometries = [];
    this.qa = new THREE.Quaternion();
    this.qb = new THREE.Quaternion();
    this.resize = new ResizeObserver(() => {
      const { width, height } = mount.getBoundingClientRect();
      this.renderer.setSize(width, height);
      this.camera.aspect = width / height;
      // Preserve the full apron on portrait screens, retaining the operator's orbit.
      const fit = Math.max(1, 1.25 / this.camera.aspect);
      this.camera.position
        .sub(this.controls.target)
        .multiplyScalar(fit / (this.viewportFit || 1))
        .add(this.controls.target);
      this.viewportFit = fit;
      this.camera.updateProjectionMatrix();
      this.controls.maxDistance = Math.max(8, (this.radius || 1) * fit * 6);
      this.controls.update();
    });
    this.resize.observe(mount);
    this.lastTick = performance.now();
    this.renderer.setAnimationLoop((now) => {
      const delta = Math.min((now - this.lastTick) / 1000, 0.1);
      this.lastTick = now;
      if (this.liveFrames?.length) {
        this.renderLive(now);
      } else if (this.playing && this.replay) {
        this.seek(this.elapsed + delta * this.rate);
        if (this.elapsed >= this.duration) {
          this.playing = false;
          this.onEnded();
        }
      }
      this.cameraSeconds += delta;
      this.updateCamera(delta);
      this.venue.userData.update(this.cameraSeconds);
      this.renderer.render(this.scene, this.camera);
    });
  }

  setCamera(mode) {
    if (!CAMERA_PRESETS.some(([id]) => id === mode)) return;
    this.cameraMode = mode;
    this.cameraSeconds = 0;
    this.cameraTransition = this.reducedMotion.matches ? null : {
      position: this.camera.position.clone(), target: this.controls.target.clone(), elapsed: 0,
    };
    this.onCameraChange?.(mode);
    this.updateCamera(0);
  }

  updateCamera(delta) {
    if (this.cameraMode === 'manual') return;
    const radius = this.radius || 1;
    // Reduced-motion users still get each preset, held at its starting composition.
    const seconds = this.reducedMotion.matches ? 0 : this.cameraSeconds;
    const focus = this.reducedMotion.matches ? [0, 0.1, 0] :
      this.fightFocus.clone().divideScalar(radius).toArray();
    const shot = fitShot(cameraShot(this.cameraMode, seconds, focus), radius, this.viewportFit || 1);
    const position = new THREE.Vector3(...shot.position);
    const target = new THREE.Vector3(...shot.target);
    if (this.cameraTransition) {
      const transition = this.cameraTransition;
      transition.elapsed += delta;
      const fraction = Math.min(1, transition.elapsed / 1.1);
      const eased = 1 - (1 - fraction) ** 3;
      position.lerpVectors(transition.position, position, eased);
      target.lerpVectors(transition.target, target, eased);
      if (fraction === 1) this.cameraTransition = null;
    } else if (this.cameraMode === 'follow' && !this.reducedMotion.matches) {
      const fraction = 1 - Math.exp(-delta * 3);
      position.lerpVectors(this.camera.position, position, fraction);
      target.lerpVectors(this.controls.target, target, fraction);
    }
    this.camera.position.copy(position);
    this.controls.target.copy(target);
    this.controls.update();
  }

  loadScene(descriptor, pose) {
    this.world.clear();
    this.geometries.forEach((g) => g.dispose());
    this.geometries = [];
    const geometry = new Map();
    for (const [id, mesh] of Object.entries(descriptor.meshes)) {
      const g = new THREE.BufferGeometry();
      g.setAttribute(
        'position',
        new THREE.Float32BufferAttribute(mesh.vertices, 3),
      );
      g.setIndex(mesh.faces);
      g.computeVertexNormals();
      geometry.set(id, g);
      this.geometries.push(g);
    }
    this.bodyGroups = Array.from(
      { length: descriptor.body_count },
      () => new THREE.Group(),
    );
    this.bodyGroups.forEach((group) => this.world.add(group));
    this.fighterBodies = [0, 1].map((side) =>
      (descriptor.geoms.find((geom) => geom.side === side && geom.part === 'trunk_base') ||
        descriptor.geoms.find((geom) => geom.side === side))?.body,
    );
    for (const geom of descriptor.geoms) {
      const part = geom.part || '';
      const material =
        !part || /shell|foot_|ankle/.test(part)
          ? this.materials[geom.side]
          : /jaw|mouth/.test(part)
            ? this.beak
            : /lens|noenoeil|face_part/.test(part)
              ? this.face
              : /xl330|bearing|pcb|support|np_f970|speaker/.test(part)
                ? this.hardware
                : this.plastic;
      const mesh = new THREE.Mesh(geometry.get(geom.mesh), material);
      mesh.position.fromArray(geom.pos);
      mesh.quaternion.set(
        geom.quat[1],
        geom.quat[2],
        geom.quat[3],
        geom.quat[0],
      );
      mesh.castShadow = true;
      this.bodyGroups[geom.body].add(mesh);
    }
    if (pose) this.pose(pose, pose, 0);
  }

  setSides(entrants) {
    entrants.forEach((entrant, side) =>
      this.materials[side].color.setHex(COLORS[entrant]),
    );
  }

  setRadius(radius) {
    this.venue.scale.setScalar(radius);
    if (this.radius !== radius) {
      const ratio = radius / (this.radius || 1);
      this.camera.position
        .sub(this.controls.target)
        .multiplyScalar(ratio)
        .add(this.controls.target);
      this.controls.update();
      this.radius = radius;
    }
  }

  setReplay(replay) {
    this.liveFrames = null;
    this.replay = replay;
    this.playing = false;
    this.duration = replay.time.at(-1);
    this.seek(0);
  }

  startLive(duration) {
    this.playing = false;
    this.replay = null;
    this.liveFrames = [];
    this.duration = duration;
    this.elapsed = 0;
  }

  pushLive(elapsed, poses, final = false) {
    if (!this.liveFrames) return;
    this.liveFrames.push({ time: elapsed, poses });
    this.liveArrival = performance.now();
    // Reconnection delivers the latest state rather than replaying a backlog.
    if (final) this.liveFrames = [this.liveFrames.at(-1)];
    if (this.liveFrames.length > 8)
      this.liveFrames.splice(0, this.liveFrames.length - 8);
  }

  renderLive(now) {
    const frames = this.liveFrames;
    const latest = frames.at(-1);
    // Interpolate with a small buffer; never extrapolate uncomputed robot motion.
    const target = Math.max(
      frames[0].time,
      Math.min(
        latest.time,
        latest.time - 0.06 + (now - this.liveArrival) / 1000,
      ),
    );
    while (frames.length > 2 && frames[1].time <= target) frames.shift();
    const a = frames[0],
      b = frames[1] || a;
    const alpha =
      b.time > a.time
        ? Math.max(0, Math.min(1, (target - a.time) / (b.time - a.time)))
        : 0;
    this.pose(a.poses, b.poses, alpha);
    this.elapsed = target;
    this.onTime(target, this.duration);
  }

  seek(seconds) {
    if (!this.replay) return;
    this.elapsed = Math.max(0, Math.min(seconds, this.duration));
    const { time, poses } = this.replay;
    let lo = 0,
      hi = time.length - 1;
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1;
      if (time[mid] <= this.elapsed) lo = mid;
      else hi = mid - 1;
    }
    const next = Math.min(lo + 1, time.length - 1);
    const span = time[next] - time[lo];
    this.pose(
      poses[lo],
      poses[next],
      span > 0 ? (this.elapsed - time[lo]) / span : 0,
    );
    this.onTime(this.elapsed, this.duration);
  }

  pose(a, b, fraction) {
    this.bodyGroups.forEach((group, i) => {
      const x = a[i],
        y = b[i];
      group.position.set(
        x[0] + (y[0] - x[0]) * fraction,
        x[1] + (y[1] - x[1]) * fraction,
        x[2] + (y[2] - x[2]) * fraction,
      );
      this.qa.set(x[4], x[5], x[6], x[3]);
      this.qb.set(y[4], y[5], y[6], y[3]);
      group.quaternion.copy(this.qa).slerp(this.qb, fraction);
    });
    const fighters = this.fighterBodies.map((index) => this.bodyGroups[index]);
    if (fighters.every(Boolean)) {
      this.fightFocus.copy(fighters[0].position).add(fighters[1].position).multiplyScalar(0.5);
      this.fightFocus.set(this.fightFocus.x, this.fightFocus.z, -this.fightFocus.y);
    }
  }
}
