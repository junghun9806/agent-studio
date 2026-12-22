// This runs inside integration/editor.mjs, with the real editor and temporary SQLite.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';

export async function verifyNavigation({$, click, tick}) {
  const d = JSON.parse(readFileSync('agent-designer/examples/task-review.json','utf8'));
  d.name = 'Navigation fixture';
  d.agents['search-planner'].name = 'Icon Designer';
  d.agents['evidence-reviewer'].name = 'Result Analyst';
  d.groups = {
    research: {name:'Research', parent:'', agents:[], membership_only:[], inherit_access:true, description:''},
    analysis: {name:'Analysis <test>', parent:'research', agents:['evidence-reviewer']},
    structure: {name:'Structure', parent:'', agents:['evidence-reviewer'], membership_only:['evidence-reviewer']},
    icons: {name:'Icons', parent:'structure', agents:['search-planner']}
  };
  for (const group of Object.values(d.groups)) Object.assign(group,{x:120,y:140});
  $('#import-file').onchange({target:{files:[{text:async () => JSON.stringify(d)}]}});
  await tick();
  assert.equal($('#error').hidden, true, $('#error').textContent);
  const url = '/api/projects/' + location.hash.slice(1);
  const read = async () => (await (await fetch(url)).json()).design;
  const before = await read();
  assert.deepEqual(before.groups.analysis.agents, ['evidence-reviewer']);
  assert.equal(before.groups.icons.parent, 'structure');
  assert.equal(document.querySelectorAll('[data-node]').length, 3);
  const tree = $('#tree-items');
  const group = id => [...tree.querySelectorAll('[data-nav-group]')].find(button => button.dataset.navGroup === id);
  const member = (id, agent) => [...group(id).nextElementSibling.querySelectorAll('[data-nav-agent]')]
    .find(button => button.dataset.navAgent === agent);
  const overview = () => tree.querySelector('[data-nav-overview]');
  const startingHash = location.hash;
  const startingStatus = $('#status').textContent;
  assert.equal($('#tree summary').textContent,'Project navigation');
  assert.equal(overview().textContent,'Project overview');
  assert.equal(tree.querySelector('h3').textContent,'Ungrouped');
  assert.equal(group('research').textContent,'Research');
  assert.equal(group('analysis').textContent,'Analysis <test>');
  assert.equal(group('research').nextElementSibling.querySelector('[data-nav-group="analysis"]'),group('analysis'));
  assert.equal(group('analysis').nextElementSibling.querySelectorAll('[data-nav-agent]').length,1);
  assert.equal(member('analysis','evidence-reviewer').textContent,'Result Analyst');
  assert.equal(member('structure','evidence-reviewer').textContent,'Result Analyst');
  assert.equal(member('icons','search-planner').textContent,'Icon Designer');
  assert.equal(group('structure').nextElementSibling.querySelector('[data-nav-group="icons"]'),group('icons'));
  assert.equal(tree.querySelectorAll('[data-nav-agent="evidence-reviewer"]').length,2);
  assert.equal(tree.querySelectorAll('[data-nav-agent="search-planner"]').length,1);
  assert.equal(tree.querySelector('h3').nextElementSibling.querySelector('[data-nav-agent="review-writer"]').textContent,
    before.agents['review-writer'].name);
  assert.equal(tree.querySelector('test'),null);
  member('icons','search-planner').click();
  assert.equal(member('icons','search-planner').getAttribute('aria-current'),'true');
  member('analysis','evidence-reviewer').focus();
  member('analysis','evidence-reviewer').click();
  assert.equal(document.activeElement,member('analysis','evidence-reviewer'));
  assert.equal(member('analysis','evidence-reviewer').getAttribute('aria-current'),'true');
  assert.equal(member('structure','evidence-reviewer').getAttribute('aria-current'),'true');
  member('structure','evidence-reviewer').click();
  assert.equal(tree.querySelectorAll('[data-nav-agent][aria-current="true"]').length,2);
  group('analysis').focus();
  group('analysis').click();
  assert.equal(group('analysis').getAttribute('aria-expanded'),'false');
  assert.equal(group('analysis').nextElementSibling.hidden,true);
  assert.equal(document.activeElement,group('analysis'));
  group('analysis').click();
  assert.equal(group('analysis').getAttribute('aria-expanded'),'true');
  assert.equal(document.activeElement,group('analysis'));
  overview().click();
  assert.equal(overview().getAttribute('aria-current'),'true');
  assert.equal(tree.querySelectorAll('[data-nav-agent][aria-current="true"]').length,0);
  assert.match(document.querySelector('aside h2').textContent,/Design/);
  assert.equal(location.hash,startingHash);
  assert.equal($('#status').textContent,startingStatus);
  assert.equal(document.querySelectorAll('[data-node]').length,3);
  assert.deepEqual(await read(), before);
  $('#undo').click();
  $('#redo').click();
  assert.deepEqual(await read(), before);
  assert.equal(document.querySelectorAll('[data-node]').length,3);

  // A live agent rename updates both shared entries without replacing the focused editor.
  member('analysis','evidence-reviewer').click();
  const nameInput = $('#name');
  nameInput.focus();
  nameInput.value = 'Updated <Analyst>';
  nameInput.oninput();
  assert.equal(document.activeElement,nameInput);
  assert.equal($('#name'),nameInput);
  assert.equal(member('analysis','evidence-reviewer').textContent,'Updated <Analyst>');
  assert.equal(member('structure','evidence-reviewer').textContent,'Updated <Analyst>');
  assert.equal(tree.querySelector('analyst'),null);
  assert.equal(member('analysis','evidence-reviewer').getAttribute('aria-current'),'true');
  assert.equal(location.hash,startingHash);
  assert.deepEqual(await read(),before);

  // Group names are committed by Manage, which rerenders navigation from the new design.
  $('#manage').click();
  document.querySelector('#body [data-item="research"]').click();
  $('#item-name').value = 'Research <updated>';
  $('#apply-item').click();
  await tick();
  assert.equal($('#error').hidden,true,$('#error').textContent);
  assert.equal(group('research').textContent,'Research <updated>');
  assert.equal(tree.querySelector('updated'),null);
  assert.equal(member('analysis','evidence-reviewer').textContent,'Updated <Analyst>');
  assert.equal(location.hash,startingHash);
  $('#save').click();
  await tick();
  assert.equal($('#error').hidden,true,$('#error').textContent);
  const expected = structuredClone(before);
  expected.agents['evidence-reviewer'].name = 'Updated <Analyst>';
  expected.groups.research.name = 'Research <updated>';
  assert.deepEqual(await read(),expected);
  assert.equal(document.querySelectorAll('[data-node]').length,3);
}
