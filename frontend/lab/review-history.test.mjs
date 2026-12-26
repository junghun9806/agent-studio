import assert from 'node:assert/strict';
import test from 'node:test';
import { historySample, replay, minimize, changeOne } from './review-history.js';

for (const flat of [false, true]) {
  test(`repeated objection wins with ${flat ? 'unchanged' : 'improving'} final gap`, () => {
    const original = historySample(flat);
    const snapshot = structuredClone(original);
    const reduced = minimize(original);
    assert.deepEqual(reduced, original.slice(2));
    assert.deepEqual(replay(reduced), replay(original));
    assert.deepEqual(replay(reduced), {
      reason: 'repeated_objection', issues: ['R5', 'R7'], repeated: ['R5']
    });
    for (const row of original) assert.equal(replay([row]).reason, 'retry');
    const control = changeOne(reduced);
    assert.deepEqual(control, [original[2], { ...original[3], issues: ['R8', 'R7'] }]);
    assert.deepEqual(replay(control), {
      reason: flat ? 'no_progress' : 'retry', issues: ['R7', 'R8'], repeated: []
    });
    assert.deepEqual(reduced, snapshot.slice(2));
    assert.deepEqual(original, snapshot);
  });
}
