// This runs inside integration/editor.mjs, with the real editor and temporary SQLite.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';

export async function verifyNavigation({$, click, tick}) {
  // Open the shipped example through the same UI used by a reader, not an inlined fixture.
  const shipped = JSON.parse(readFileSync('agent-designer/examples/nested-teams.json','utf8'));
  $('#open').click();
  await tick();
  assert.ok(document.querySelector('#body [data-example="task-review"]'));
  assert.ok(document.querySelector('#body [data-example="experiment-analysis"]'));
  assert.ok(document.querySelector('#body [data-example="parallel-review"]'));
  document.querySelector('#body [data-example="nested-teams"]').click();
  await tick();
  assert.equal($('#error').hidden,true,$('#error').textContent);
  assert.equal(location.hash,'');
  assert.equal($('#project-name').value,shipped.name);
  const shippedTree = $('#tree-items');
  const shippedGroup = id => [...shippedTree.querySelectorAll('[data-nav-group]')].find(button => button.dataset.navGroup === id);
  const shippedMember = (id,agent) => [...shippedGroup(id).nextElementSibling.querySelectorAll('[data-nav-agent]')]
    .find(button => button.dataset.navAgent === agent);
  assert.equal(shippedGroup('empty').getAttribute('aria-expanded'),'true');
  assert.equal(shippedGroup('empty').nextElementSibling.querySelectorAll('[data-nav-agent]').length,0);
  assert.equal(shippedTree.querySelectorAll('[data-nav-agent="evidence-reviewer"]').length,2);
  assert.equal(shippedTree.querySelectorAll('[data-nav-agent="search-planner"]').length,1);
  assert.equal(document.querySelectorAll('[data-node="evidence-reviewer"]').length,1);
  assert.equal(shippedTree.querySelector('h3').nextElementSibling.querySelector('[data-nav-agent="review-writer"]').textContent,
    shipped.agents['review-writer'].name);
  const sampleDownload = async () => {
    const make = URL.createObjectURL, revoke = URL.revokeObjectURL;
    const anchor = window.HTMLAnchorElement.prototype.click;
    let blob;
    URL.createObjectURL = value => {blob = value; return 'blob:design';};
    URL.revokeObjectURL = () => {};
    window.HTMLAnchorElement.prototype.click = () => {};
    try { $('#download').click(); return JSON.parse(await blob.text()); }
    finally { URL.createObjectURL = make; URL.revokeObjectURL = revoke; window.HTMLAnchorElement.prototype.click = anchor; }
  };
  const baseline = await sampleDownload();
  assert.deepEqual(baseline,shipped);
  {
    const canvasHeader = id => [...document.querySelectorAll('[data-canvas-group]')].find(button => button.dataset.canvasGroup === id);
    const canvasGroup = id => [...document.querySelectorAll('[data-canvas-disclosure]')].find(button => button.dataset.canvasDisclosure === id);
    const focusButton = id => [...document.querySelectorAll('[data-canvas-focus]')].find(button => button.dataset.canvasFocus === id);
    const originalView = $('#world').style.transform;
    const header = canvasHeader('research');
    assert.equal(header.tagName,'BUTTON');
    assert.equal(header.type,'button');
    assert.equal(canvasGroup('research').tagName,'BUTTON');
    assert.equal(canvasGroup('research').type,'button');
    assert.equal(focusButton('research').tagName,'BUTTON');
    assert.equal(focusButton('research').type,'button');
    assert.deepEqual([...header.parentElement.querySelectorAll('button')],
      [header,canvasGroup('research'),focusButton('research')], 'keyboard tab order follows three sibling controls');
    header.focus();
    header.click();
    assert.equal(canvasHeader('research'),header,'selection must not replace the header before dblclick');
    assert.equal(document.activeElement,header);
    assert.equal(header.getAttribute('aria-pressed'),'true');
    assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'true');
    assert.equal($('#focus-overview').hidden,true);
    assert.equal($('#world').style.transform,originalView);
    assert.match(document.querySelector('aside h2').textContent,/Group/);
    assert.equal(document.querySelector('aside #delete'),null);
    assert.equal(document.querySelector('aside #link'),null);
    assert.equal(header.getAttribute('aria-label'),'Select department: Research');
    assert.equal(focusButton('research').getAttribute('aria-label'),'Focus department: Research');
    assert.equal(focusButton('research').textContent,'Focus');
    const shortcutErrors = [];
    const captureError = event => shortcutErrors.push(event.message);
    window.addEventListener('error',captureError);
    const shortcut = key => document.dispatchEvent(new window.KeyboardEvent('keydown',{key,bubbles:true}));
    for (const key of ['Delete','Backspace','ArrowLeft','ArrowRight','ArrowUp','ArrowDown']) {
      shortcut(key);
      assert.equal(canvasHeader('research').getAttribute('aria-pressed'),'true',key);
      assert.deepEqual(await sampleDownload(),baseline,`${key} must not edit a selected group`);
    }
    window.removeEventListener('error',captureError);
    assert.deepEqual(shortcutErrors,[]);
    canvasGroup('research').focus();
    canvasGroup('research').click();
    assert.equal(document.activeElement,canvasGroup('research'));
    assert.equal(canvasGroup('research').getAttribute('aria-label'),'Expand department: Research');
    assert.equal(canvasHeader('research').getAttribute('aria-pressed'),'true');
    assert.equal($('#focus-overview').hidden,true);
    canvasGroup('research').click();
    canvasGroup('research').dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true}));
    assert.equal($('#focus-overview').hidden,true,'disclosure double-click must not focus');
    const liveHeader = canvasHeader('research');
    liveHeader.focus();
    liveHeader.click();
    liveHeader.click();
    liveHeader.dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true}));
    assert.equal($('#focus-overview').hidden,false);
    assert.equal($('#focus-overview').tagName,'BUTTON');
    assert.equal($('#focus-overview').type,'button');
    assert.equal($('#focus-overview').textContent,'Back to overview');
    assert.equal(canvasHeader('research'),liveHeader);
    assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'true');
    const focusedView = $('#world').style.transform;
    liveHeader.dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true}));
    assert.equal($('#world').style.transform,focusedView,'repeated focus is idempotent');
    $('#focus-overview').click();
    assert.equal($('#focus-overview').hidden,true);
    assert.equal($('#world').style.transform,originalView);
    assert.equal(document.activeElement,liveHeader);
    for (const id of ['empty','structure']) {
      focusButton(id).focus();
      focusButton(id).click();
      assert.equal($('#focus-overview').hidden,false,`${id} can focus`);
      assert.equal(document.querySelectorAll('[data-node="evidence-reviewer"]').length,1,
        'shared membership must not duplicate a card');
      $('#focus-overview').click();
      assert.equal(document.activeElement,focusButton(id));
      assert.equal($('#world').style.transform,originalView);
    }
    assert.ok(canvasHeader('icons'),'nested team has a selectable canvas header');
    const nested = canvasHeader('icons');
    nested.focus();
    nested.click();
    assert.equal(canvasHeader('icons'),nested);
    assert.equal(nested.getAttribute('aria-pressed'),'true');
    assert.equal(canvasGroup('icons').getAttribute('aria-expanded'),'true');
    assert.equal(canvasGroup('structure').getAttribute('aria-expanded'),'true');
    assert.equal($('#world').style.transform,originalView);
    assert.equal($('#focus-overview').hidden,true);
    assert.equal(document.querySelectorAll('[data-node="search-planner"]').length,1);
    const nestedDisclosure = canvasGroup('icons');
    nestedDisclosure.focus();
    nestedDisclosure.click();
    assert.equal(document.activeElement,canvasGroup('icons'));
    assert.equal(canvasGroup('icons').getAttribute('aria-expanded'),'false');
    assert.equal(canvasHeader('icons').getAttribute('aria-pressed'),'true');
    assert.equal(canvasGroup('structure').getAttribute('aria-expanded'),'true');
    assert.equal($('#focus-overview').hidden,true);
    assert.equal(document.querySelectorAll('[data-node="search-planner"]').length,0);
    assert.equal(document.querySelectorAll('[data-edge]').length,baseline.connections.length);
    canvasGroup('icons').click();
    assert.equal(document.querySelectorAll('[data-node="search-planner"]').length,1);
    const nestedHeader = canvasHeader('icons');
    nestedHeader.focus();
    nestedHeader.click();
    nestedHeader.click();
    nestedHeader.dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true}));
    assert.equal(canvasHeader('icons'),nestedHeader);
    assert.equal($('#focus-overview').hidden,false);
    assert.equal(canvasGroup('icons').getAttribute('aria-expanded'),'true');
    $('#focus-overview').click();
    assert.equal(document.activeElement,nestedHeader);
    assert.equal($('#world').style.transform,originalView);
    focusButton('icons').focus();
    focusButton('icons').click();
    assert.equal($('#focus-overview').hidden,false);
    $('#focus-overview').focus();
    $('#focus-overview').click();
    assert.equal(document.activeElement,focusButton('icons'));
    assert.equal($('#world').style.transform,originalView);
    const koControls = (await import('../frontend/ko.js')).default;
    for (const key of ['Select department','Expand department','Collapse department','Focus department','Focus','Back to overview'])
      assert.ok(koControls[key] && koControls[key] !== key,`${key} has a Korean label`);
    assert.deepEqual(await sampleDownload(),baseline);
    assert.deepEqual((await sampleDownload()).connections,baseline.connections);
    assert.equal($('#undo').disabled,true);
    assert.equal($('#redo').disabled,true);
    focusButton('research').click();
    focusButton('structure').click();
    $('#focus-overview').click();
    assert.equal($('#world').style.transform,originalView,'switching teams returns to initial overview');
    canvasHeader('research').click();
    document.querySelector('[data-canvas-ref="evidence-reviewer"]').click();
    assert.equal($('#focus-overview').hidden,true,'reference-agent activation must not focus a team');
    $('#fit').click();
    assert.deepEqual(await sampleDownload(),baseline);
    assert.equal($('#undo').disabled,true);
    assert.equal($('#redo').disabled,true);
    const canvasCard = id => [...document.querySelectorAll('[data-node]')].find(card => card.dataset.node === id);
    const stable = Object.fromEntries(['search-planner','review-writer'].map(id =>
      [id,[canvasCard(id).style.left,canvasCard(id).style.top]]));
    assert.equal(canvasGroup('empty').getAttribute('aria-expanded'),'true');
    assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'true');
    assert.equal(document.querySelectorAll('[data-canvas-ref="evidence-reviewer"]').length,1);
    for (let i=0; i<3; i++) {
      canvasGroup('research').click();
      assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'false');
      assert.equal(canvasCard('evidence-reviewer'),undefined);
      assert.equal(document.querySelectorAll('[data-edge]').length,shipped.connections.length);
      assert.equal(document.querySelectorAll('[data-department]').length,3);
      assert.deepEqual([canvasCard('search-planner').style.left,canvasCard('search-planner').style.top],stable['search-planner']);
      canvasGroup('research').click();
      assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'true');
      assert.deepEqual([canvasCard('review-writer').style.left,canvasCard('review-writer').style.top],stable['review-writer']);
    }
    canvasGroup('research').click();
    shippedMember('structure','evidence-reviewer').click();
    assert.equal(canvasGroup('research').getAttribute('aria-expanded'),'true');
    assert.equal(document.querySelectorAll('[data-node="evidence-reviewer"]').length,1);
    assert.deepEqual(await sampleDownload(),baseline);

    // UI zoom is approximately 2x (207%); 24 CSS px must retain a 12-unit drag.
    const canvas = $('#canvas'), cardBefore = [canvasCard('review-writer').style.left,canvasCard('review-writer').style.top];
    const others = Object.fromEntries(['search-planner','evidence-reviewer'].map(id =>
      [id,[canvasCard(id).style.left,canvasCard(id).style.top]]));
    $('#percent').click();
    for (let i=0; i<4; i++) $('#in').click();
    assert.equal($('#percent').textContent,'207%');
    const target = canvasCard('review-writer').querySelector('.node');
    const captureNode = target.setPointerCapture, captureCanvas = canvas.setPointerCapture;
    const hitTest = document.elementFromPoint;
    target.setPointerCapture = canvas.setPointerCapture = () => {};
    document.elementFromPoint = () => target;
    try {
      canvas.onpointerdown({button:0,target,clientX:100,clientY:100,pointerId:21,shiftKey:false});
      canvas.onpointermove({clientX:124,clientY:100,pointerId:21});
      assert.equal(parseFloat(canvasCard('review-writer').style.left)-parseFloat(cardBefore[0]),12);
      canvas.onpointerup({clientX:124,clientY:100,pointerId:21});
      assert.equal(parseFloat(canvasCard('review-writer').style.left)-parseFloat(cardBefore[0]),12);
      assert.equal(canvasCard('review-writer').style.top,cardBefore[1]);
      for (const [id,position] of Object.entries(others))
        assert.deepEqual([canvasCard(id).style.left,canvasCard(id).style.top],position);
      assert.deepEqual((await sampleDownload()).connections,baseline.connections);
    } finally {
      if (captureNode === undefined) delete target.setPointerCapture;
      else target.setPointerCapture = captureNode;
      if (captureCanvas === undefined) delete canvas.setPointerCapture;
      else canvas.setPointerCapture = captureCanvas;
      if (hitTest === undefined) delete document.elementFromPoint;
      else document.elementFromPoint = hitTest;
    }
    $('#undo').click();
    assert.deepEqual(await sampleDownload(),baseline);
    assert.deepEqual([canvasCard('review-writer').style.left,canvasCard('review-writer').style.top],cardBefore);
    $('#fit').click();
  }
  const statusBefore = $('#status').textContent, hashBefore = location.hash;
  const undoBefore = $('#undo').disabled, redoBefore = $('#redo').disabled;
  shippedGroup('structure').click();
  shippedGroup('icons').click();
  shippedGroup('glyphs').click();
  const findShipped = term => { $('#tree-search').value = term; $('#tree-search').dispatchEvent(new Event('input',{bubbles:true})); };
  const shippedResult = groups => [...$('#tree-results').querySelectorAll('[data-result]')]
    .find(button => JSON.stringify(JSON.parse(button.dataset.result)[0]) === JSON.stringify(groups));
  findShipped('Icon Designer');
  assert.equal(shippedResult(['structure','icons','glyphs']).textContent,'Structure / Icons / Glyphs / Icon Designer');
  shippedResult(['structure','icons','glyphs']).click();
  assert.equal(shippedGroup('structure').getAttribute('aria-expanded'),'true');
  assert.equal(shippedGroup('icons').getAttribute('aria-expanded'),'true');
  assert.equal(shippedGroup('glyphs').getAttribute('aria-expanded'),'true');
  assert.equal(document.activeElement,shippedMember('glyphs','search-planner'));
  assert.equal(document.querySelector('[data-node="search-planner"] .node').getAttribute('aria-pressed'),'true');
  for (const groups of [['research','analysis'],['structure']]) {
    findShipped('Result Analyst');
    shippedResult(groups).click();
    assert.equal(document.activeElement,shippedMember(groups.at(-1),'evidence-reviewer'));
    assert.equal(document.querySelector('[data-node="evidence-reviewer"] .node').getAttribute('aria-pressed'),'true');
    assert.equal(shippedTree.querySelectorAll('[data-nav-agent="evidence-reviewer"][aria-current="true"]').length,2);
  }
  shippedTree.querySelector('[data-nav-overview]').click();
  assert.equal(shippedTree.querySelector('[data-nav-overview]').getAttribute('aria-current'),'true');
  assert.deepEqual(await sampleDownload(),baseline);
  assert.equal($('#status').textContent,statusBefore);
  assert.equal(location.hash,hashBefore);
  assert.equal($('#undo').disabled,undoBefore);
  assert.equal($('#redo').disabled,redoBefore);
  assert.equal(document.querySelectorAll('[data-node]').length,3);
  $('#save').click();
  await tick();
  assert.equal($('#error').hidden,true,$('#error').textContent);
  const sampleHash = location.hash;
  const sampleUrl = '/api/projects/' + sampleHash.slice(1);
  assert.deepEqual((await (await fetch(sampleUrl)).json()).design,baseline);
  $('#open').click();
  await tick();
  document.querySelector('#body [data-project="'+sampleHash.slice(1)+'"]').click();
  await tick();
  assert.deepEqual(await sampleDownload(),baseline);
  assert.equal(document.querySelectorAll('[data-node="evidence-reviewer"]').length,1);

  // Existing group-free example and a fully empty new design exercise both tree boundaries.
  $('#open').click();
  await tick();
  document.querySelector('#body [data-example="task-review"]').click();
  await tick();
  assert.equal(shippedTree.querySelectorAll('[data-nav-group]').length,0);
  assert.equal(shippedTree.querySelectorAll('[data-nav-agent]').length,3);
  assert.equal(shippedTree.querySelectorAll('h3 + ul [data-nav-agent]').length,3);
  $('#open').click();
  await tick();
  $('#new').click();
  assert.equal(shippedTree.querySelectorAll('[data-nav-agent], [data-nav-group]').length,0);
  findShipped('anything');
  assert.match($('#tree-results').textContent,/No matching agents/);
  findShipped('');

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
  // jsdom exposes transforms but cannot prove rendered visibility or overlay occlusion.
  const canvas = $('#canvas');
  const node = id => [...document.querySelectorAll('[data-node]')].find(card => card.dataset.node === id).querySelector('.node');
  const view = () => [...$('#world').style.transform.matchAll(/-?\d+(?:\.\d+)?/g)].map(match => Number(match[0]));
  const live = async () => {
    const make = URL.createObjectURL, revoke = URL.revokeObjectURL;
    const clickAnchor = window.HTMLAnchorElement.prototype.click;
    let blob;
    URL.createObjectURL = value => { blob = value; return 'blob:design'; };
    URL.revokeObjectURL = () => {};
    window.HTMLAnchorElement.prototype.click = () => {};
    try { $('#download').click(); return JSON.parse(await blob.text()); }
    finally { URL.createObjectURL = make; URL.revokeObjectURL = revoke; window.HTMLAnchorElement.prototype.click = clickAnchor; }
  };
  const liveBefore = await live();
  const originalUndo = $('#undo').disabled, originalRedo = $('#redo').disabled;
  for (let i=0; i<18; i++) canvas.onwheel({preventDefault(){},deltaY:-1,clientX:0,clientY:0});
  const distant = view();
  member('icons','search-planner').click();
  const revealed = view();
  assert.notDeepEqual(revealed,distant);
  assert.equal(node('search-planner').getAttribute('aria-pressed'),'true');
  const pos = before.agents['search-planner'];
  assert.ok(revealed[0] + (pos.x-97)*revealed[2] >= 0);
  assert.ok(revealed[0] + (pos.x+97)*revealed[2] <= canvas.clientWidth);
  assert.ok(revealed[1] + (pos.y-62)*revealed[2] >= 0);
  assert.ok(revealed[1] + (pos.y+62)*revealed[2] <= canvas.clientHeight);
  member('icons','search-planner').click();
  assert.deepEqual(view(),revealed);
  node('evidence-reviewer').click();
  assert.equal(member('analysis','evidence-reviewer').getAttribute('aria-current'),'true');
  assert.equal(member('structure','evidence-reviewer').getAttribute('aria-current'),'true');
  assert.equal(member('icons','search-planner').getAttribute('aria-current'),'false');
  group('analysis').click();
  assert.equal(member('analysis','evidence-reviewer').getAttribute('aria-current'),'true');
  group('analysis').click();
  document.querySelector('[data-edge]').dispatchEvent(new window.MouseEvent('click',{bubbles:true}));
  assert.equal(tree.querySelectorAll('[data-nav-agent][aria-current="true"]').length,0);
  overview().click();
  assert.equal(tree.querySelectorAll('[data-nav-agent][aria-current="true"]').length,0);
  assert.deepEqual(await live(),liveBefore);
  assert.deepEqual(await read(),before);
  assert.equal($('#undo').disabled,originalUndo);
  assert.equal($('#redo').disabled,originalRedo);
  assert.equal(location.hash,startingHash);
  $('#fit').click();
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

  // Run search scenarios after the original save regression: Manage rewrites group fields.
  const search = $('#tree-search');
  const results = () => [...$('#tree-results').querySelectorAll('[data-result]')];
  const find = value => { search.value = value; search.dispatchEvent(new Event('input',{bubbles:true})); };
  const occurrence = groups => results().find(button => JSON.stringify(JSON.parse(button.dataset.result)[0]) === JSON.stringify(groups));
  const saved = await read(), status = $('#status').textContent;
  const undoDisabled = $('#undo').disabled, redoDisabled = $('#redo').disabled;
  group('structure').click();
  group('icons').click();
  find('Icon Designer');
  assert.deepEqual(results().map(button => button.textContent),['Structure / Icons / Icon Designer']);
  occurrence(['structure','icons']).click();
  assert.equal(group('structure').getAttribute('aria-expanded'),'true');
  assert.equal(group('icons').getAttribute('aria-expanded'),'true');
  assert.equal(document.activeElement,member('icons','search-planner'));
  assert.equal(document.querySelector('[data-node="search-planner"] .node').getAttribute('aria-pressed'),'true');
  assert.equal(search.value,'');
  group('research').click();
  group('analysis').click();
  group('structure').click();
  find('Updated <Analyst>');
  assert.deepEqual(results().map(button => button.textContent),
    ['Research <updated> / Analysis <test> / Updated <Analyst>','Structure / Updated <Analyst>']);
  assert.equal($('#tree-results').querySelector('test'),null);
  occurrence(['research','analysis']).click();
  assert.equal(group('research').getAttribute('aria-expanded'),'true');
  assert.equal(group('analysis').getAttribute('aria-expanded'),'true');
  assert.equal(group('structure').getAttribute('aria-expanded'),'false');
  assert.equal(document.activeElement,member('analysis','evidence-reviewer'));
  find('Updated <Analyst>');
  occurrence(['structure']).click();
  assert.equal(document.activeElement,member('structure','evidence-reviewer'));
  assert.equal(tree.querySelectorAll('[data-nav-agent="evidence-reviewer"]').length,2);
  find('no such agent');
  assert.match($('#tree-results').textContent,/No matching agents/);
  find('review-writer');
  assert.match(results()[0].textContent,/Ungrouped \/ /);
  results()[0].click();
  find('');
  assert.equal($('#tree-results').hidden,true);
  overview().click();
  assert.equal(overview().getAttribute('aria-current'),'true');
  assert.equal($('#undo').disabled,undoDisabled);
  assert.equal($('#redo').disabled,redoDisabled);
  assert.equal($('#status').textContent,status);
  assert.equal(location.hash,startingHash);
  assert.equal(document.querySelectorAll('[data-node]').length,3);
  assert.deepEqual(await read(),saved);

  member('icons','search-planner').click();
  $('#name').value = 'Updated <Analyst>';
  $('#name').oninput();
  find('Updated <Analyst>');
  assert.equal(results().length,3);
  occurrence(['structure','icons']).click();
  assert.equal(document.activeElement,member('icons','search-planner'));
  assert.equal(document.querySelector('[data-node="search-planner"] .node').getAttribute('aria-pressed'),'true');
  find('Updated <Analyst>');
  occurrence(['research','analysis']).click();
  assert.equal(document.activeElement,member('analysis','evidence-reviewer'));

  const renameGroup = async (id, name) => {
    $('#manage').click();
    document.querySelector(`#body [data-item="${id}"]`).click();
    $('#item-name').value = name;
    $('#apply-item').click();
    await tick();
    assert.equal($('#error').hidden,true,$('#error').textContent);
  };
  await renameGroup('structure','Research <updated>');
  await renameGroup('icons','Analysis <test>');
  find('Updated <Analyst>');
  const collisions = results().filter(button => button.textContent.startsWith('Research <updated> / Analysis <test> / Updated <Analyst>'));
  assert.equal(collisions.length,2);
  assert.notEqual(collisions[0].textContent,collisions[1].textContent);
  assert.equal($('#tree-results').querySelector('test'),null);
  const collision = groups => collisions.find(button => JSON.stringify(JSON.parse(button.dataset.result)[0]) === JSON.stringify(groups));
  collision(['structure','icons']).click();
  assert.equal(document.activeElement,member('icons','search-planner'));
  assert.equal(document.querySelector('[data-node="search-planner"] .node').getAttribute('aria-pressed'),'true');
  find('Updated <Analyst>');
  occurrence(['research','analysis']).click();
  assert.equal(document.activeElement,member('analysis','evidence-reviewer'));
  assert.equal(document.querySelector('[data-node="evidence-reviewer"] .node').getAttribute('aria-pressed'),'true');

  member('icons','search-planner').click();
  $('#name').value = 'Icon & "Designer" <test>';
  $('#name').oninput();
  find('Icon & "Designer" <test>');
  assert.equal(results().length,1);
  assert.equal(results()[0].textContent,'Research <updated> / Analysis <test> / Icon & "Designer" <test>');
  assert.equal(results()[0].querySelector('test'),null);
  results()[0].click();
  assert.equal(document.activeElement,member('icons','search-planner'));
  assert.equal(member('icons','search-planner').textContent,'Icon & "Designer" <test>');
  assert.equal(document.querySelector('[data-node="search-planner"] .node').getAttribute('aria-pressed'),'true');
  assert.deepEqual(await read(),saved);

  // SQLite rejects the malformed import; keep its actual error and saved design intact.
  const malformed = structuredClone(saved);
  malformed.groups.research.name = 'Research <test> & "';
  malformed.groups.research.parent = 'missing<&"';
  malformed.groups.structure.parent = 'icons';
  malformed.groups.icons.parent = 'structure';
  $('#import-file').onchange({target:{files:[{text:async () => JSON.stringify(malformed)}]}});
  await tick();
  assert.equal($('#error').hidden,false);
  assert.ok($('#error').textContent.trim());
  assert.deepEqual(await read(),saved);
  $('#close').click();
  const persisted = await (await fetch(url)).json();
  const loadFixture = async design => {
    const transport = globalThis.fetch;
    globalThis.fetch = async (path, options) => path === url && (!options || !options.method || options.method === 'GET')
      ? Response.json({...persisted,design}) : transport(path,options);
    try {
      $('#open').click();
      await tick();
      document.querySelector('#body [data-project="'+persisted.id+'"]').click();
      await tick();
      assert.equal($('#error').hidden,true,$('#error').textContent);
    } finally { globalThis.fetch = transport; }
  };
  await loadFixture(malformed);
  const malformedLive = await live(), malformedHash = location.hash;
  const malformedStatus = $('#status').textContent;
  const malformedUndo = $('#undo').disabled, malformedRedo = $('#redo').disabled;
  const malformedCamera = $('#world').style.transform;
  const cyclicFocus = [...document.querySelectorAll('[data-canvas-focus]')]
    .find(button => button.dataset.canvasFocus === 'structure');
  assert.ok(cyclicFocus,'cyclic team remains focusable');
  cyclicFocus.focus();
  cyclicFocus.click();
  assert.equal($('#focus-overview').hidden,false);
  assert.equal(document.querySelectorAll('[data-node="evidence-reviewer"]').length,1);
  assert.equal(document.querySelectorAll('[data-node="search-planner"]').length,1);
  assert.equal(document.querySelectorAll('[data-edge]').length,malformed.connections.length);
  $('#focus-overview').focus();
  $('#focus-overview').click();
  assert.equal($('#focus-overview').hidden,true);
  assert.equal(document.activeElement,cyclicFocus);
  assert.equal($('#world').style.transform,malformedCamera);
  assert.deepEqual(await live(),malformedLive);
  assert.deepEqual((await live()).connections,malformed.connections);
  assert.equal($('#status').textContent,malformedStatus);
  assert.equal($('#undo').disabled,malformedUndo);
  assert.equal($('#redo').disabled,malformedRedo);
  const issues = $('#tree-diagnostics');
  assert.equal(issues.hidden,false);
  assert.equal(issues.getAttribute('role'),'note');
  assert.equal(issues.getAttribute('aria-label'),'Group issues');
  assert.equal(issues.querySelectorAll('li').length,2);
  assert.match(issues.textContent,/Research <test> & " \(research\): Missing parent \(missing<&"\)/);
  assert.match(issues.textContent,/Group cycle: Structure \(structure\), Icons \(icons\)/);
  assert.equal(issues.querySelector('test'),null);
  assert.equal(tree.querySelectorAll('[data-nav-group]').length,4);
  assert.equal(member('analysis','evidence-reviewer').textContent,'Updated <Analyst>');
  assert.equal(member('structure','evidence-reviewer').textContent,'Updated <Analyst>');
  assert.equal(member('icons','search-planner').textContent,'Icon Designer');
  find('Updated <Analyst>');
  occurrence(['research','analysis']).click();
  assert.equal(document.activeElement,member('analysis','evidence-reviewer'));
  member('structure','evidence-reviewer').click();
  assert.equal(tree.querySelectorAll('[data-nav-agent="evidence-reviewer"][aria-current="true"]').length,2);
  find('Icon Designer');
  occurrence(['structure','icons']).click();
  assert.equal(document.activeElement,member('icons','search-planner'));
  assert.equal(node('search-planner').getAttribute('aria-pressed'),'true');
  overview().click();
  assert.equal(overview().getAttribute('aria-current'),'true');
  assert.equal(document.querySelectorAll('[data-node]').length,3);
  assert.deepEqual(await read(),saved);
  assert.deepEqual(await live(),malformedLive);
  assert.equal($('#status').textContent,malformedStatus);
  assert.equal($('#undo').disabled,malformedUndo);
  assert.equal($('#redo').disabled,malformedRedo);
  assert.equal(location.hash,malformedHash);

  // Manage validates the fully corrected draft of a single missing-parent fixture.
  const repairable = structuredClone(saved);
  repairable.groups.research.parent = 'missing-parent';
  await loadFixture(repairable);
  assert.match(issues.textContent,/Missing parent \(missing-parent\)/);
  $('#manage').click();
  document.querySelector('#body [data-item="research"]').click();
  $('#parent').value = '';
  $('#apply-item').click();
  await tick();
  assert.equal($('#error').hidden,true,$('#error').textContent);
  assert.equal(issues.hidden,true);
  $('#undo').click();
  assert.match(issues.textContent,/Missing parent \(missing-parent\)/);
  $('#redo').click();
  assert.equal(issues.hidden,true);
  assert.deepEqual(await read(),saved);
  assert.equal(location.hash,malformedHash);

  // jsdom does not reload on language changes; browser checks cover reload and viewport.
  const language = window.localStorage.getItem('agent-studio-language');
  $('#language').click();
  assert.notEqual(window.localStorage.getItem('agent-studio-language'),language);
  const ko = (await import('../frontend/ko.js')).default;
  assert.equal(ko['Find agent'],'에이전트 찾기');
  assert.equal(ko['No matching agents.'],'일치하는 에이전트가 없습니다.');
  assert.equal(ko['Group issues'],'그룹 문제');
  assert.equal(ko['Missing parent'],'없는 상위 그룹');
  assert.equal(ko['Group cycle'],'그룹 순환');
  assert.equal(ko['Nested teams'],'중첩 팀');
}
