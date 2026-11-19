// Camera paths use ring radii, independently of simulation/replay time.
export const CAMERA_PRESETS = [
  ['wide', 'Wide'],
  ['ringside', 'Ringside'],
  ['overhead', 'Overhead'],
  ['orbit', 'Slow orbit'],
  ['follow', 'Follow fight'],
  ['director', 'Director'],
];

export function cameraShot(mode, seconds, focus = [0, 0.1, 0]) {
  const center = [0, 0.04, 0];
  if (mode === 'ringside')
    return { position: [0.3, 0.65, 2.35], target: [0, 0.09, 0] };
  if (mode === 'overhead')
    return { position: [0, 3.65, 0.05], target: center };
  if (mode === 'orbit') {
    // A front-side arc keeps the marquee and stands behind the fighting ring.
    const angle = 0.68 * Math.sin(seconds * Math.PI / 24);
    return {
      position: [2.65 * Math.sin(angle), 1.35, 2.65 * Math.cos(angle)],
      target: center,
    };
  }
  if (mode === 'follow') {
    const x = Math.max(-0.72, Math.min(0.72, focus[0]));
    const z = Math.max(-0.72, Math.min(0.72, focus[2]));
    return { position: [x + 0.55, 0.95, z + 2.1], target: [x, 0.12, z] };
  }
  if (mode === 'director') {
    // Dissolves between a moving wide shot, ringside and overhead: no hard cuts.
    const modes = ['orbit', 'ringside', 'overhead'];
    const step = seconds / 12;
    const index = Math.floor(step) % modes.length;
    const a = cameraShot(modes[index], seconds, focus);
    const b = cameraShot(modes[(index + 1) % modes.length], seconds, focus);
    const mix = Math.max(0, ((step % 1) - 0.75) / 0.25);
    const eased = mix * mix * (3 - 2 * mix);
    return Object.fromEntries(['position', 'target'].map((key) => [
      key, a[key].map((value, i) => value + (b[key][i] - value) * eased),
    ]));
  }
  return { position: [1.46, 1.2, 2], target: center };
}

export function fitShot(shot, radius, viewportFit) {
  const target = shot.target.map((value) => value * radius);
  return {
    target,
    position: shot.position.map((value, i) =>
      target[i] + (value * radius - target[i]) * viewportFit),
  };
}
