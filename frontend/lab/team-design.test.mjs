import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mount, rehearse } from './team-design.js';
const { JSDOM } = createRequire(import.meta.url)('jsdom');

test('review gaps and stale citations prevent apparent agreement', () => {
  const draft = Object.freeze({ reviewers: Object.freeze(['setup', 'evidence']), revision: 'r2' });
  assert.deepEqual(rehearse(draft, 'missing').replies[1], { role: 'evidence', skipped: true });
  for (const id of ['missing', 'stale', 'split', 'agree']) {
    assert.deepEqual(rehearse(draft, id).issues, id === 'agree' ? [] : [id]);
  }
  assert.deepEqual(rehearse({ ...draft, reviewers: ['setup'] }, 'agree').issues, ['incomplete']);
  assert.deepEqual(rehearse({ ...draft, revision: 'r1' }, 'split').issues, ['stale', 'split']);
});

test('draft requires four judgments, preserves saved assessment across edits', () => {
  const { window } = new JSDOM('<main></main>');
  const root = window.document.querySelector('main');
  const find = s => root.querySelector(s);
  mount(root, false);
  const save = find('[data-save]');
  assert.ok(save.disabled);
  for (const select of root.querySelectorAll('[data-preview] select')) {
    select.selectedIndex = 3;
    select.dispatchEvent(new window.Event('change', { bubbles: true }));
  }
  assert.equal(save.disabled, false);
  save.click();
  const saved = find('[role=status]').textContent;
  assert.match(saved, /#4 Unresolved/);
  find('[data-role=evidence]').click();
  assert.ok(save.disabled);
  assert.match(find('[data-preview]').textContent, /Both roles/);
  find('[data-role=evidence]').click();
  assert.ok(save.disabled);
  assert.equal(find('[role=status]').textContent, saved);
  mount(root, true);
  find('[data-claim]').click();
  assert.match(find('[data-preview]').textContent, /필수 주장/);
});

test('restoring delegation keeps the original gap and rechecks the pin', () => {
  const { window } = new JSDOM('<main></main>');
  const root = window.document.querySelector('main');
  const find = s => root.querySelector(s);
  mount(root, false);
  find('[data-restore]').click();
  assert.match(find('[data-preview]').textContent, /No assignment/);
  assert.match(find('[data-replay]').textContent, /Evidence reviewer · r2.*Both reviews agree/s);
  const pin = find('[data-pin]');
  pin.value = 'r1';
  pin.dispatchEvent(new window.Event('change', { bubbles: true }));
  assert.match(find('[data-preview]').textContent, /Return to r2/);
  assert.equal(find('[data-preview]').textContent.match(/Citation differs/g).length, 4);
  find('[data-restore]').click();
  assert.match(find('[data-replay]').textContent, /Citation differs/);
});
