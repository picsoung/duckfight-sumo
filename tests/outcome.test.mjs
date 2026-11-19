import assert from 'node:assert/strict';
import { test } from 'node:test';
import { outcomeNotice, replaySeekTime } from '../src/duckfight/static/outcome.js';

const timeout = { number: 1, winner: null, reason: 'timeout' };
const summary = {
  status: 'draw', winner: null, score: [0, 0],
  rules: { max_rounds: 1, time_limit: 30 },
  policies: [{ name: 'Alpha' }, { name: 'Velstand' }], rounds: [timeout],
};

test('scrubbing to End reaches the final float32 frame and can show its verdict', () => {
  for (const duration of [29.9950008392334, 4.994999885559082]) {
    const sliderEnd = Number(duration.toFixed(3));
    assert.equal(replaySeekTime(sliderEnd, duration), duration);
  }
  assert.equal(replaySeekTime(12, 30), 12);
  assert.equal(replaySeekTime(0, 30), 0);
});

test('a timeout explicitly names the time limit in the on-screen title', () => {
  const notice = outcomeNotice(summary);
  assert.equal(notice.title, 'DRAW · TIME LIMIT');
  assert.match(notice.detail, /30-second limit reached/);
});

test('live and replay round notices use the round verdict, even if the series has a winner', () => {
  const match = { ...summary, status: 'finished', winner: 0, score: [2, 0],
    rules: { ...summary.rules, max_rounds: 5 } };
  assert.equal(outcomeNotice(match).title, 'CORNER A WINS');
  const replay = outcomeNotice(match, { ...timeout, number: 2 });
  assert.equal(replay.title, 'DRAW · TIME LIMIT');
  assert.match(replay.detail, /^Round 2/);
});

test('a series of timeout draws explains why the whole match ended in a draw', () => {
  const notice = outcomeNotice({ ...summary,
    rules: { ...summary.rules, max_rounds: 5 },
    rounds: Array.from({ length: 5 }, (_, i) => ({ ...timeout, number: i + 1 })),
  });
  assert.equal(notice.title, 'MATCH DRAWN · TIME LIMIT');
  assert.match(notice.detail, /All 5 rounds reached the 30-second limit/);
});

test('mixed series draws do not claim every round timed out', () => {
  const notice = outcomeNotice({ ...summary,
    rules: { ...summary.rules, max_rounds: 5 },
    rounds: [{ ...timeout, reason: 'double_ringout' }, timeout],
  });
  assert.equal(notice.title, 'MATCH DRAWN');
  assert.match(notice.detail, /Final round: draw · time limit/);
  assert.doesNotMatch(notice.detail, /All .* rounds reached/);
});

test('double exits and simulation faults retain their own reason', () => {
  assert.equal(outcomeNotice(summary, { ...timeout, reason: 'double_ringout' }).title,
    'DRAW · DOUBLE RING-OUT');
  assert.equal(outcomeNotice({ ...summary, status: 'void' }).title, 'MATCH VOID');
  assert.equal(outcomeNotice(summary, { ...timeout, reason: 'simulation_fault' }).title,
    'MATCH VOID');
});
