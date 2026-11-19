import assert from 'node:assert/strict';
import { test } from 'node:test';
import { BoutSound } from '../src/duckfight/static/sound.js';

function audio(t) {
  const created = [],
    strikes = [];
  const parameter = () => ({
    value: 0,
    setValueAtTime() {},
    exponentialRampToValueAtTime() {},
  });
  class Context {
    state = 'suspended';
    currentTime = 1;
    destination = {};
    constructor() {
      created.push(this);
    }
    resume() {
      this.state = 'running';
      return Promise.resolve();
    }
    createGain() {
      return { gain: parameter(), connect() {}, disconnect() {} };
    }
    createOscillator() {
      return {
        frequency: parameter(),
        connect() {},
        disconnect() {},
        start(at) {
          strikes.push(at);
        },
        stop() {},
      };
    }
  }
  const previous = globalThis.window;
  globalThis.window = { AudioContext: Context };
  t.after(() => {
    globalThis.window = previous;
  });
  return { created, strikes };
}

test('bell is silent until audio is armed by the operator', (t) => {
  const { created, strikes } = audio(t);
  const sound = new BoutSound();
  assert.equal(sound.bell(), false);
  assert.equal(created.length, 0);
  assert.equal(strikes.length, 0);
});

test('repeated Start clicks reuse the audio context and can ring the bell', (t) => {
  const { created, strikes } = audio(t);
  const sound = new BoutSound();
  sound.arm();
  sound.arm();
  assert.equal(created.length, 1);
  assert.equal(sound.bell(), true);
  assert.ok(strikes.length > 0);
  assert.ok(strikes.every((at) => at === 1));
});

test('muting prevents further bell strikes until sound is enabled again', (t) => {
  const { strikes } = audio(t);
  const sound = new BoutSound();
  sound.arm();
  assert.equal(sound.toggle(), false);
  assert.equal(sound.bell(), false);
  assert.equal(strikes.length, 0);
  assert.equal(sound.toggle(), true);
  assert.equal(sound.bell(), true);
  assert.ok(strikes.length > 0);
});
