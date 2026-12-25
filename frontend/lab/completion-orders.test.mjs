import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { compareOrders, mount } from './completion-orders.js';

test('both legal orders wait for both reviewers and produce identical UTF-8', () => {
  const result = compareOrders();
  assert.deepEqual(result.runs.map(run => run.order), [['A','B'], ['B','A']]);
  for (const run of result.runs) {
    assert.deepEqual(run.ready, [false, true]);
    assert.equal(run.input, 'A · 12 ms\nB · ±2 ms');
    assert.deepEqual(run.bytes, [...Buffer.from(run.input)]);
  }
  assert.ok(result.sameBytes && result.sameReady);
});

test('early dispatch regression preserves the first reply despite late completion', () => {
  const result = compareOrders('early');
  assert.deepEqual(result.runs.map(run => [run.ready, run.input]), [
    [[true, true], 'A · 12 ms'], [[true, true], 'B · ±2 ms']
  ]);
  assert.ok(result.sameReady && !result.sameBytes);
  const arrival = compareOrders('arrival');
  assert.equal(arrival.runs[0].bytes.length, arrival.runs[1].bytes.length);
  assert.ok(arrival.sameReady && !arrival.sameBytes);
});

test('Korean panel exports replayable divergent cases and clears stale links', () => {
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const { window } = new JSDOM('<main></main>');
  const root = window.document.querySelector('main');
  mount(root, true);
  const select = root.querySelector('select');
  for (const mode of ['early', 'arrival', 'both']) {
    select.value = mode;
    select.dispatchEvent(new window.Event('change'));
    const link = root.querySelector('a');
    if (mode === 'both') assert.equal(link, null);
    else {
      assert.match(root.textContent, /불일치/);
      assert.deepEqual(JSON.parse(decodeURIComponent(link.href.split(',')[1])), compareOrders(mode));
    }
  }
});
