import test from 'node:test';
import assert from 'node:assert/strict';
import { diagnose, mount } from './missing-review.js';

const fact = { source: 'Iris §2', value: 1280, unit: 'px' };
const full = { source: fact.source, recipient: 'editor', measured: true,
  delegates: ['style', 'evidence'], input: [fact], output: [fact] };

test('first missed expectation follows the condition and source passage', () => {
  const before = structuredClone(full);
  const skip = { ...full, delegates: ['style'] };
  assert.equal(diagnose(skip), 'delegate');
  assert.equal(diagnose({ ...skip, measured: false }), 'optional');
  assert.equal(diagnose({ ...full, output: [] }), 'finding');
  const other = { ...fact, source: 'Vega §4' };
  assert.equal(diagnose({ ...full, output: [other] }), 'finding');
  assert.equal(diagnose({ ...full, output: [other, { ...fact, unit: '' }] }), 'unit');
  assert.equal(diagnose(full), 'pass');
  assert.deepEqual(full, before);
});

test('incomplete records cannot establish a failure', () => {
  for (const field of Object.keys(full)) {
    assert.equal(diagnose({ ...full, [field]: undefined }), 'unknown', field);
  }
  assert.equal(diagnose({ ...full, output: [{ ...fact, unit: undefined }] }), 'unknown');
});

test('each rehearsal reveals a paired trace only after prediction', () => {
  const input = {}, choice = {selectedIndex: 0}, prediction = {}, button = {};
  const form = { querySelector: () => button };
  const grid = {}, status = {};
  const nodes = { input, form, '.lab-grid': grid, '.lab-result': status };
  mount({ querySelector: key => nodes[key], querySelectorAll: () => [choice, prediction] }, false);
  assert.equal(button.disabled, true);
  input.checked = true;
  for (const [i, action] of ['delegate','finding','unit','optional','unknown'].entries()) {
    choice.selectedIndex = i;
    choice.onchange();
    assert.equal(prediction.value, '');
    assert.doesNotMatch(grid.innerHTML, /Passing example/);
    prediction.value = action;
    form.onsubmit({ preventDefault() {} });
    assert.match(status.textContent, /^Correct/);
    assert.match(grid.innerHTML, /Passing example/);
    if (action === 'optional') assert.doesNotMatch(grid.innerHTML, /Evidence input/);
    if (action === 'unknown') assert.match(grid.innerHTML, /Inconclusive/);
  }
});
