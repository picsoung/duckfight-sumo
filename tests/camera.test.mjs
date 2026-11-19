import assert from 'node:assert/strict';
import { test } from 'node:test';
import { CAMERA_PRESETS, cameraShot, fitShot } from '../src/duckfight/static/camera.js';

test('every preset stays finite and above the mat throughout a full director cycle', () => {
  for (const [mode] of CAMERA_PRESETS) {
    for (let seconds = 0; seconds <= 72; seconds += 0.1) {
      const shot = cameraShot(mode, seconds, [0.8, 0.12, -0.6]);
      assert.ok([...shot.position, ...shot.target].every(Number.isFinite), mode);
      assert.ok(shot.position[1] > 0.5, mode);
      assert.ok(Math.hypot(...shot.position.map((v, i) => v - shot.target[i])) > 2, mode);
    }
  }
});

test('director paths meet without a cut at each shot and loop boundary', () => {
  for (const boundary of [9, 12, 21, 24, 33, 36, 48, 72]) {
    const a = cameraShot('director', boundary - 0.0001);
    const b = cameraShot('director', boundary + 0.0001);
    assert.ok(Math.hypot(...a.position.map((v, i) => v - b.position[i])) < 0.001);
  }
});

test('follow tracks the fight while keeping its focus inside the boundary', () => {
  const shot = cameraShot('follow', 0, [5, 0, -5]);
  assert.equal(shot.target[0], 0.72);
  assert.equal(shot.target[2], -0.72);
  assert.ok(cameraShot('follow', 0, [-0.5, 0, 0]).position[0] < shot.position[0]);
});

test('framing scales with the ring and portrait fitting preserves the aim point', () => {
  const shot = cameraShot('ringside', 0);
  const fitted = fitShot(shot, 1.5, 2);
  assert.deepEqual(fitted.target, shot.target.map((v) => v * 1.5));
  assert.deepEqual(fitted.position.map((v, i) => v - fitted.target[i]),
    shot.position.map((v, i) => (v - shot.target[i]) * 3));
});
