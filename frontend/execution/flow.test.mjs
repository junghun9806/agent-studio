import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import test from 'node:test';
import {project} from './projection.js';
import {flow} from './flow.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const team = {agents:['a','b','c','<img>'], groups:[
  {id:'first',parent:null,agents:['a','b','c']},
  {id:'second',parent:null,agents:['c','<img>']}
]};
const events = [
  {type:'handoff',basis:'observed',source:'a',target:'b'},
  {type:'handoff',basis:'simulated',source:'b',target:'a'},
  {type:'plan',basis:'planned',source:'a',target:'<img>'},
  {type:'step',basis:'simulated',agent:'c'},
  {type:'handoff',basis:'observed',source:'a',target:'b'}
].map((e,i) => ({...e,seq:i+1}));

function render({cursor=5,group=null,zoom=1,ko=false}={}) {
  const root = new JSDOM('<main></main>').window.document.querySelector('main');
  const calls = [];
  flow(root, {projection:project({team,events},cursor,{group,zoom}),cursor,zoom,selected:'a',
    seek:s => calls.push(['seek',s]), drill:g => calls.push(['drill',g]), select:a => calls.push(['select',a]),
    tr:(en,kr) => ko ? kr : en, esc:t => t.replaceAll('<','&lt;').replaceAll('"','&quot;')});
  return {root,calls};
}

test('directed paths retain opposite directions and last-event navigation', () => {
  const {root,calls} = render();
  assert.equal(root.querySelectorAll('[data-flow-link]').length,3);
  assert.match(root.querySelector('[data-flow-link="5"] path').getAttribute('d'),/^M300 /);
  assert.match(root.querySelector('[data-flow-link="2"] path').getAttribute('d'),/^M100 /);
  const latest = root.querySelector('button[aria-current=true]');
  assert.match(latest.textContent,/a → b/);
  assert.match(latest.textContent,/×2/);
  latest.click();
  root.querySelector('[data-flow-node="agent:c"]').click();
  assert.deepEqual(calls,[['seek',5],['select','c']]);
  assert.equal(root.querySelector('img'),null);
});

test('group zoom keeps internal loops and one shared agent, drilldown marks external participants', () => {
  const {root,calls} = render({zoom:.6});
  assert.equal(root.querySelectorAll('[data-flow-node="agent:c"]').length,1);
  assert.match(root.querySelector('[data-flow-edge="5"]').textContent,/first → first/);
  root.querySelector('[data-flow-node="group:first"]').click();
  assert.deepEqual(calls,[['drill','first']]);
  const detail = render({group:'first',zoom:1.4,ko:true,cursor:4}).root;
  assert.match(detail.querySelector('[data-kind=external]').textContent,/외부.*<img>/s);
  assert.match(detail.querySelector('[data-flow-node="agent:c"]').textContent,/단계 1 · first · second/);
  assert.equal(detail.querySelector('[data-flow-edge="5"]'),null);
  assert.equal(detail.querySelector('.ex-flow-pulse'),null);
});
