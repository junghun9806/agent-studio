import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {lineage} from './lineage.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const step = {type:'step', agent:'writer', basis:'observed', round:1, tokens:0};
const proof = {type:'evidence', agent:'writer', basis:'observed', skill:'edit', ref:1, status:'confirmed'};
function mount(events, opts = {}) {
  const root = new JSDOM('<div></div>').window.document.querySelector('div');
  const record = {kind:'job', id:'example', events:events.map((e,i) => ({seq:i+1,...e}))};
  const ctx = {record, cursor:events.length, zoom:1, selected:null, group:null, tr:en=>en,
    esc:value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
    select:selected=>render({selected}), seek:cursor=>render({cursor}), ...opts};
  function render(changes) {
    Object.assign(ctx,changes);
    ctx.projection = {visible:['writer'],events:record.events.filter(e=>e.seq<=ctx.cursor)};
    lineage(root,ctx);
  }
  render();
  return {root,ctx,render,find:s=>root.querySelector(s)};
}

test('only a referenced step links, replay removes later evidence and focuses the step', () => {
  const {find,ctx,root,render} = mount([step,step,proof]);
  find('[data-lineage-filter=linked]').click();
  assert.equal(root.querySelectorAll('li').length,1);
  find('[data-lineage-ref="1"]').click();
  assert.equal(ctx.cursor,1);
  assert.equal(root.ownerDocument.activeElement,find('[data-lineage-seq="1"]'));
  assert.match(root.textContent,/Usage is unknown/);
  assert.doesNotMatch(root.textContent,/edit|tokens/);
  render({zoom:1.3});
  assert.match(root.textContent,/0 tokens/);
});

test('missing, simulated, conflicting and non-unique sources cannot support attribution', () => {
  for (const [source,event,state] of [
    [step,{...proof,ref:undefined},'missing'],[step,{...proof,ref:3},'missing'],
    [step,{...proof,status:'unknown'},'missing'],[{...step,basis:'simulated'},proof,'missing'],
    [step,{...proof,agent:'reader'},'ambiguous'],[step,{...proof,round:2},'ambiguous'],
    [{...step,type:'plan'},proof,'ambiguous'],[{...step,skill:'other'},proof,'ambiguous']
  ]) {
    const {find} = mount([source,event]);
    assert.ok(find(`[data-lineage-state="${state}"]`));
    assert.equal(find('[data-lineage-ref]'),null);
  }
  const {find} = mount([step,{...step,seq:1},proof]);
  assert.ok(find('[data-lineage-state=ambiguous]'));
});

test('scope keeps boundary handoffs and agent filters, escapes identifiers and hides raw fields', () => {
  const {root,ctx,find} = mount([step,{...step,agent:'outside'},
    {type:'handoff',basis:'simulated',source:'outside',target:'writer'},
    {...proof,skill:'<img src=x>',output:'private',ref:undefined}],{group:'team',tr:(en,ko)=>ko});
  assert.equal(find('[data-lineage-seq="2"]'),null);
  assert.equal(find('img'),null);
  assert.doesNotMatch(root.textContent,/private/);
  assert.match(root.textContent,/가상 실행/);
  find('[data-lineage-agent="outside"]').click();
  assert.equal(ctx.selected,'outside');
  assert.equal(root.querySelectorAll('li').length,1);
  find('[data-lineage-clear]').click();
  find('[data-lineage-filter=unresolved]').click();
  assert.equal(root.querySelectorAll('li').length,1);
  assert.match(root.textContent,/근거 부족/);
});

test('large histories page through context while keeping rare evidence discoverable', () => {
  const {find,root} = mount([step,proof,...Array(10000).fill(step)]);
  assert.ok(root.querySelectorAll('li').length <= 40);
  find('[data-lineage-page="1"]').click();
  assert.equal(find('[data-lineage-seq="10002"]'),null);
  find('[data-lineage-filter=linked]').click();
  assert.ok(find('[data-lineage-ref="1"]'));
});

test('explicit jumps override restored list and panel scroll even from another page', () => {
  for (const attr of ['ref','seq']) {
    const {root,find,ctx,render} = mount([...Array(30).fill(step),{...proof,ref:30},...Array(60).fill(step)]);
    find('[data-lineage-page="1"]').click();
    root.scrollTop = 1040;
    find('ol').scrollTop = 990;
    ctx.seek = cursor => {
      const saved = find('ol').scrollTop;
      render({cursor});
      find('ol').scrollTop = saved;
    };
    const dest = attr === 'ref' ? 30 : 31;
    find(`[data-lineage-${attr}="${dest}"]`).click();
    assert.equal(ctx.cursor,dest);
    assert.equal(find('ol').scrollTop,0);
    assert.equal(root.scrollTop,0);
    assert.equal(root.ownerDocument.activeElement,find('li:first-child [data-lineage-seq]'));
    assert.equal(find('li:first-child [data-lineage-seq]').dataset.lineageSeq,String(dest));
  }
});
