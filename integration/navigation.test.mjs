// This runs inside integration/editor.mjs, with the real editor and temporary SQLite.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';

export async function verifyNavigation({$, click, tick}) {
  const d = JSON.parse(readFileSync('agent-designer/examples/task-review.json','utf8'));
  d.name = 'Navigation fixture';
  d.agents['search-planner'].name = 'Icon Designer';
  d.agents['evidence-reviewer'].name = 'Result Analyst';
  d.groups = {
    research: {name:'Research', parent:'', agents:[]},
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
  // Add tree interactions here. review-writer is ungrouped.
  assert.deepEqual(await read(), before);
}
