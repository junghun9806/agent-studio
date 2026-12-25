import assert from 'node:assert/strict';
import test from 'node:test';
import { simulate } from './review-capacity.js';

test('reservation buys two completed reviews at a measurable author cost', () => {
  const shared = simulate(100, 4, false);
  const reserved = simulate(100, 4, true);
  assert.deepEqual([shared.completed, shared.wait], [0, 6]);
  assert.deepEqual([reserved.completed, reserved.wait], [2, 19]);
  for (const run of [shared, reserved]) {
    assert.equal(run.tokens, 0);
    assert.equal(run.used, 4);
  }
});

test('a reviewer gets the final ten tokens but cannot finish', () => {
  const run = simulate(40, 4, true);
  assert.deepEqual(run.timeline.at(-1), { active: ['R1', 'A2'], queued: ['A3', 'A4'], tokens: 10 });
  assert.equal(run.starts, 1);
  assert.equal(run.tokens, 0);
  assert.equal(run.completed, simulate(40, 4, false).completed);
  assert.equal(run.completed, 0);
});

test('registration exhaustion leaves tokens unused, ample limits give equal completions', () => {
  for (const reserved of [true, false]) {
    const capped = simulate(200, 4, reserved);
    assert.equal(capped.used, 4);
    assert.ok(capped.tokens > 0);
    const full = simulate(200, 8, reserved);
    assert.equal(full.completed, 4);
    assert.equal(full.used, 8);
    assert.ok(full.timeline.every(row => row.active.length <= 2));
    assert.deepEqual(simulate(200, 4, reserved), capped);
  }
});

test('rejects a single registration that would block all authors under reservation', () => {
  assert.throws(() => simulate(40, 1, true), RangeError);
});
