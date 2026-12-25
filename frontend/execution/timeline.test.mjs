import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {project} from './projection.js';
import {timeline} from './timeline.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const team = {agents:['a','b'],groups:[
  {id:'parent', parent:null, agents:[]},
  {id:'left', parent:'parent', agents:['a','b']},
  {id:'right', parent:'parent', agents:['b']}
]};
const changes = [
  {type:'handoff',source:'a',target:'b'}, {type:'leave',agent:'a',group:'left'},
  {type:'step',agent:'a'}, {type:'join',agent:'a',group:'right'}, {type:'step',agent:'a',tokens:0},
  {type:'status',status:'completed'}
];
function setup(list = changes, options = {}) {
  const {window} = new JSDOM('<main></main>');
  const root = window.document.querySelector('main'), calls = [];
  const record = {team, events:list.map((event,i) => ({seq:i+1,basis:'observed',...event}))};
  const ctx = {record, cursor:list.length, zoom:1, group:null, selected:null,
    select:id=>calls.push(id), seek:seq=>calls.push(seq), tr:en=>en,
    esc:s=>String(s).replaceAll('<','&lt;').replaceAll('"','&quot;'), ...options};
  const render = () => {
    ctx.projection = project(record,ctx.cursor,ctx);
    timeline(root,ctx);
  };
  render();
  const find = selector => root.querySelector(selector);
  const seqs = key => [...find('[data-ex-key="' + key + '"]').parentElement.querySelectorAll('[data-ex-seq]')]
    .map(el => +el.dataset.exSeq);
  return {window, root, ctx, calls, find, render, seqs};
}

test('historic membership, ungrouped work and shared handoffs use unique ancestor sequences', () => {
  const {seqs,ctx,render,find} = setup();
  assert.deepEqual(seqs('g:'), [1,2,3,4,5,6]);
  assert.deepEqual(seqs('g:parent'), [1,2,4,5]);
  assert.deepEqual(seqs('a:left:a'), [1,2]);
  assert.deepEqual(seqs('a::a'), [3]);
  assert.deepEqual(seqs('a:right:a'), [4,5]);
  ctx.group = 'left';
  ctx.cursor = 4;
  render();
  assert.deepEqual(seqs('g:left'), [1,2]);
  assert.equal(find('[data-ex-toggle=right]'), null);
  assert.equal(find('[data-ex-seq="5"]'), null);
});

test('compact groups expand, retain focus and select or seek via keyboard-accessible buttons', () => {
  const {window,ctx,render,find,calls} = setup(changes,{zoom:.7});
  const parent = '[data-ex-toggle=parent]';
  assert.equal(find(parent).getAttribute('aria-expanded'),'false');
  find(parent).click();
  assert.equal(window.document.activeElement,find(parent));
  find('[data-ex-toggle=left]').click();
  render();
  const agent = find('[data-ex-agent=a][data-ex-key="a:left:a"]');
  agent.click();
  agent.dispatchEvent(new window.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true}));
  window.document.activeElement.click();
  assert.deepEqual(calls,['a',1]);
  ctx.zoom = 1.4;
  ctx.tr = (_,ko)=>ko;
  render();
  assert.match(find('[data-ex-seq="5"]').textContent,/0 토큰/);
  assert.match(find('[data-ex-seq="1"]').textContent,/a → b/);
});

test('long histories are paged and scoped to the replay prefix', () => {
  const {find,seqs,ctx,render} = setup(Array(101).fill({type:'status',basis:'planned'}));
  assert.equal(seqs('g:').length,40);
  find('[data-page=back]').click();
  assert.equal(seqs('g:').at(-1),61);
  find('[data-page=next]').click();
  assert.equal(seqs('g:').at(-1),101);
  find('[data-page=back]').click();
  ctx.cursor = 85;
  render();
  assert.equal(seqs('g:').at(-1),85);
  find('[data-page=back]').click();
  ctx.cursor++;
  render();
  assert.equal(seqs('g:').at(-1),86);
  ctx.cursor = 0;
  render();
  assert.equal(find('[data-ex-seq]'),null);
});

test('detail renders event metadata as text', () => {
  const {find} = setup([{type:'step',agent:'a',skill:'"><img src=x>'}], {zoom:1.4});
  assert.equal(find('img'),null);
  assert.match(find('[data-ex-seq]').textContent,/<img/);
});

test('Korean status text appears in detail, tooltips and accessible names', () => {
  const statuses = 'running stopping stopped failed succeeded blocked skipped completed working final direct skill handoff confirmed unknown reuse register remove promote retire'.split(' ');
  const labels = ['실행 중','중지 중','중지됨','실패','성공','차단','생략','완료','작업 중','최종',
    '직접 실행','스킬','인계','확인됨','알 수 없음','재사용','등록','제거','승격','퇴역'];
  const {find} = setup(statuses.map(status => ({type:'status',status})), {zoom:1.4,tr:(_,ko)=>ko});
  labels.forEach((label, i) => {
    const chip = find('[data-ex-seq="' + (i + 1) + '"]');
    for (const text of [chip.textContent,chip.title,chip.getAttribute('aria-label')]) {
      assert.ok(text.includes(label));
      assert.ok(!text.includes(statuses[i]));
    }
  });
});
