// Uses editor.mjs's real DOM event handlers and offline SQLite transport.
import { strict as assert } from 'node:assert';

export async function verifyAdaptive({$, click, fill, tick}) {
  const all = selector => [...document.querySelectorAll(selector)];
  async function example(id) {
    await click('#open');
    await click(`[data-example="${id}"]`);
    assert.equal(location.hash, '');
  }
  async function reopen(id) {
    await click('#open');
    await click(`[data-project="${id}"]`);
    assert.equal(location.hash, '#'+id);
  }
  async function saved() {
    assert.ok(location.hash);
    const res = await fetch('/api/projects/'+location.hash.slice(1));
    assert.equal(res.status, 200);
    return res.json();
  }
  async function activate(selector) {
    assert.ok($(selector), selector);
    $(selector).dispatchEvent(new window.KeyboardEvent('keydown', {key:'Enter', bubbles:true}));
    await tick();
    assert.equal($('#error').hidden, true, $('#error').textContent);
  }

  // Two organizational links select one agent without adding executable routes.
  await example('nested-teams');
  const reviewer = '[data-member-link="evidence-reviewer"]';
  assert.equal(all(reviewer).length, 2);
  await activate('[data-membership="structure"]'+reviewer);
  assert.equal(all('[data-node="evidence-reviewer"]').length, 1);
  assert.equal(all('#memberships button').length, 2);
  await click('#save');
  const before = await saved();
  await click('#manage');
  await click('[data-item="structure"]');
  fill('#parent', 'glyphs');
  $('#apply-item').click();
  await tick();
  assert.equal($('#error').hidden, false);
  assert.match($('#error').textContent, /glyphs → icons → structure/);
  await click('#close');
  await click('#manage');
  await click('#move-member');
  fill('#move-agent', 'evidence-reviewer');
  fill('#move-from', 'structure');
  fill('#move-to', 'empty');
  assert.equal($('#move-access').value, 'only');
  await click('#preview-move');
  await click('#undo');
  assert.ok($('[data-membership="structure"]'+reviewer));
  await click('#redo');
  await click('#save');
  const moved = await saved();
  assert.equal(moved.version, before.version+1);
  assert.deepEqual(moved.design.groups.empty.membership_only, ['evidence-reviewer']);
  assert.deepEqual(moved.design.groups.structure.agents, []);
  assert.deepEqual(moved.design.groups.analysis, before.design.groups.analysis);
  assert.deepEqual(moved.design.connections, before.design.connections);
  await reopen(moved.id);
  await click('#manage');
  await click('#registration-review');
  fill('#review-agent', 'evidence-reviewer');
  await click('#review-impact');
  assert.match($('#body details summary').textContent, /evidence-reviewer/);
  assert.deepEqual(await saved(), moved);
  await click('#close');
  assert.ok($('[data-membership="empty"]'+reviewer));

  // Fold a team with two outgoing edges and one internal edge.
  const graph = structuredClone(before.design);
  graph.groups = {left:{name:'Left', parent:'', agents:['search-planner','evidence-reviewer'], x:120,y:140}};
  const [internal, outgoing] = graph.connections;
  graph.connections = [{...outgoing,source:'search-planner'},outgoing,internal];
  const created = await fetch('/api/projects', {method:'POST', body:JSON.stringify(graph)});
  assert.equal(created.status, 201);
  await reopen((await created.json()).id);
  const indices = () => all('#body [data-route-index]').map(el=>Number(el.dataset.routeIndex));
  await click('[data-canvas-disclosure="left"]');
  await activate('[data-edge="0"][data-indices="0,1"]');
  assert.deepEqual(indices(), [0,1]);
  await click('[data-route-index="1"]');
  assert.equal($('[data-edge="0"]').getAttribute('aria-pressed'), 'true');
  await click('[data-canvas-group="left"]');
  await click('#team-routes');
  assert.deepEqual(indices(), [2]);
  await click('#close');
  await click('#routes');
  assert.deepEqual(indices(), [0,1,2]);
  await click('#close');
  assert.deepEqual((await saved()).design.connections, graph.connections);

  await example('research-handoffs');
  await click('[data-canvas-group="analysis"]');
  assert.equal($('#team-entry').value, 'result-analyst');
  await click('#save');
  const research = await saved();
  assert.equal(research.design.groups.icons.entry_agent, 'icon-designer');
  await click('#run');
  fill('#run-input', 'Synthetic test brief');
  await click('#execute');
  assert.equal($('#result').dataset.status, 'succeeded');
  assert.equal(all('.handoff-preview [data-state="succeeded"]').length, 4);
  await click('#show-handoffs');
  assert.equal($('[data-canvas-group="research"]').dataset.handoff, 'succeeded');
  assert.equal($('[data-nav-group="structure"]').dataset.handoff, 'succeeded');
  await click('[data-canvas-group="analysis"]');
  assert.equal(all('aside .handoff-detail').length, 2);
  assert.match($('aside .handoff-detail').textContent, /experiment-designer → result-analyst/);

  await example('chart-comparison');
  assert.equal($('.handoff-bar'), null);
  await click('[data-node="analyst"] .node');
  await click('#compare-chart');
  assert.equal(all('#body img[src^="data:image/svg+xml"]').length, 2);
  assert.equal(all('#body .route-checks .fail').length, 0);
  await click('#close');
  await click('#edit-route');
  await click('#task-library summary');
  await click('#copy-ref');
  fill('#task-version', '1.1');
  const content = $('#task-content').value+'\nUse consistent colors.';
  fill('#task-content', content);
  await click('#create-ref');
  await click('#task-preview');
  assert.match($('#task-report').textContent, /chart @ 1\.1/);
  await click('#task-simulate');
  fill('#run-input', 'Plot measurements');
  await click('#execute');
  assert.equal($('#result').dataset.status, 'succeeded');
  await click('#close');
  const chart = await saved();
  assert.equal(chart.design.agents.analyst.skill_refs.chart, '1.1');
  assert.equal(chart.design.skill_library.chart['1.1'], content);
  assert.ok(!chart.design.skill_library.chart['1.0'].includes('consistent colors'));
  await reopen(chart.id);
  await click('#history');
  await click('[data-run]');
  assert.match($('.route-log').textContent, /chart @ 1\.1/);
  await click('#close');

  // Policy revisions and simulated decisions must leave the saved design alone.
  await click('#automation');
  await click('#team-settings [name="enabled"]');
  await click('#team-settings [name="managers"][value="analyst"]');
  await click('#team-settings .primary');
  fill('#team-preview [name="need"]', 'independent');
  await click('#team-preview .primary');
  assert.match($('#team-output .team-event summary').textContent, /^(reuse|register) · /);
  await click('#close');
  assert.ok($('#team-snapshot'));
  await reopen(research.id);
  assert.equal($('#team-snapshot'), null);
  await reopen(chart.id);
  await click('#history');
  await click('#automation-history');
  assert.equal($('#team-settings [name="enabled"]').checked, true);
  assert.equal($('#team-settings [name="managers"][value="analyst"]').checked, true);
  await click('#close');
  assert.deepEqual(await saved(), chart);
}
