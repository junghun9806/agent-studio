// Extra editor workflows using the DOM and temporary service in editor.mjs.
import { strict as assert } from 'node:assert';

export async function verifyEditorChanges({$, click, fill}) {
  await click('#open');
  await click('[data-example="task-review"]');
  await click('#save');
  const path = '/api/projects/' + location.hash.slice(1);
  const readProject = async () => (await fetch(path)).json();

  await click('#add-edge');
  fill('#source','search-planner');
  fill('#target','evidence-reviewer');
  $('#create').click();
  assert.equal($('#error').hidden,false);
  assert.equal(document.querySelectorAll('[data-edge]').length,2);
  fill('#target','review-writer');
  await click('#create');
  assert.equal(document.querySelectorAll('[data-edge]').length,3);
  fill('#input','direct');
  await click('#link');
  fill('#source','review-writer');
  fill('#target','search-planner');
  await click('#create');
  assert.equal($('#input').value,'direct');
  await click('#save');

  // A cycle is valid in the design, but a repeated node fails in the run.
  await click('#run');
  await click('#add-step');
  await click('#execute');
  assert.equal($('#result').dataset.status,'failed');
  await click('#rerun');
  document.querySelectorAll('.remove-step')[3].click();
  await click('#execute');
  assert.equal($('#result').dataset.status,'succeeded');
  await click('#close');

  await click('#add-agent');
  fill('#node-id','a2');
  fill('#node-name','A2');
  await click('#create');
  fill('#role','custom');
  fill('#x','200');
  fill('#y','300');
  await click('#add-channel');
  fill('#node-id','telegram');
  await click('#create');
  fill('#account','local');
  await click('#link');
  fill('#target','a2');
  await click('#create');
  await click('#compare');
  assert.match($('#body').textContent,/Agent added/);
  await click('#close');
  await click('#save');
  const revision = await readProject();
  assert.equal(revision.design.agents.a2.role,'custom');
  assert.equal(revision.design.agents.a2.x,200);
  assert.equal(revision.design.agents.a2.y,300);
  assert.equal(revision.design.channels.telegram.account,'local');
  assert.equal(revision.design.connections[3].target,'a2');
  assert.equal(revision.design.connections[2].source,'review-writer');

  // A history record keeps its node types, even if the ID is reused.
  await click('#run');
  await click('#execute');
  assert.equal($('#result').dataset.status,'succeeded');
  assert.match($('#result').textContent,/telegram → a2/);
  await click('#close');
  await click('[data-node="a2"] .node');
  await click('#delete');
  await click('#add-channel');
  fill('#node-id','a2');
  await click('#create');
  await click('#save');
  const after = await readProject();
  assert.equal(after.design.connections.length,3);
  assert.ok(!Object.hasOwn(after.design.agents,'a2'));
  assert.ok(Object.hasOwn(after.design.channels,'a2'));
  await click('#history');
  await click('[data-run]');
  $('#rerun').click();
  assert.equal($('#error').hidden,false);
  assert.ok(!$('#execute'));
  await click('#close');

  // Forward original text for duplicate-key validation before changing projects.
  const file = $('#import-file');
  const raw = '{"name":"one","name":"two","agents":{},"connections":[]}';
  file.onchange({target:{files:[{text:async () => raw}]}});
  await new Promise(resolve => setImmediate(resolve));
  assert.equal($('#error').hidden,false);
  assert.match($('#error').textContent,/Duplicate JSON key/);
  assert.equal('/api/projects/' + location.hash.slice(1),path);
}
