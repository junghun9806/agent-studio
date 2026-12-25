import test from 'node:test';
import assert from 'node:assert/strict';
import {heatmap, heatTiles} from './heatmap.js';
import {project} from './projection.js';

const record = {
  team:{agents:['a','b','c','d'], groups:[
    {id:'one',agents:['a','c']}, {id:'two',agents:['b','c']},
    {id:'nested',parent:'one',agents:['a']}
  ]},
  events:[
    {type:'step',agent:'a',tokens:0},
    {type:'step',agent:'b',duration_ms:0},
    {type:'step',agent:'c',tokens:10},
    {type:'handoff',source:'a',target:'b'},
    {type:'handoff',source:'c',target:'c'},
    {type:'handoff',source:'b',target:'a',basis:'planned'},
    {type:'step',agent:'c'}
  ].map((event,i) => ({seq:i+1,basis:'observed',...event}))
};
function values(metric, options, cursor = 7) {
  return Object.fromEntries(heatTiles(project(record,cursor,options),metric,record).map(t => [t.node.id,t.value]));
}

test('group zoom keeps shared agents separate and counts each handoff once', () => {
  assert.deepEqual(values('events',{zoom:.6}),{'group:one':2,'group:two':1,'agent:c':3,'agent:d':0});
  assert.deepEqual(values('handoffs',{group:'one'}),{'agent:a':1,'agent:c':1});
  assert.deepEqual(values('steps',{},2),{'agent:a':1,'agent:b':1,'agent:c':0,'agent:d':0});
});

test('unreported measurements differ from explicit zeros and partial sums', () => {
  assert.deepEqual(values('tokens'),{'agent:a':0,'agent:b':null,'agent:c':10,'agent:d':null});
  assert.deepEqual(values('duration_ms'),{'agent:a':null,'agent:b':0,'agent:c':null,'agent:d':null});
  const tile = cursor => heatTiles(project(record,cursor),'tokens',record).find(t => t.node.label === 'c');
  assert.equal(tile(6).missing,0);
  assert.equal(tile(7).missing,1);
});

test('localized detail distinguishes missing and partial measurements and forwards changes', () => {
  const select = {}, grid = {}, calls = [];
  const root = {querySelector:key => key === '[data-ex-metric]' ? select : grid};
  heatmap(root,{record,projection:project(record,7),zoom:1.5,metric:'tokens',tr:(en,ko)=>ko,
    esc:String, setMetric:key=>calls.push(key), select:id=>calls.push(id)});
  assert.match(root.innerHTML,/알 수 없음/);
  assert.match(root.innerHTML,/≥ 10/);
  assert.match(root.innerHTML,/<strong>0<\/strong>/);
  select.onchange({target:{value:'steps'}});
  grid.onclick({target:{closest:()=>({value:'1'})}});
  assert.deepEqual(calls,['steps','b']);
});

test('moving and leaving never reassign prior work to the latest group', () => {
  const run = {team:{agents:[],groups:[{id:'g',agents:[]},{id:'h',agents:[]}]},
    events:[{type:'join',group:'g'},{type:'step',tokens:12},{type:'leave',group:'g'},
      {type:'join',group:'h'},{type:'step',tokens:6},{type:'leave'}]
      .map((e,i)=>({...e,seq:i+1,agent:'temp',basis:'observed'}))};
  const amounts = (cursor,options) => heatTiles(project(run,cursor,options),'tokens',run).map(t=>t.value);
  assert.deepEqual(amounts(4,{zoom:.6}),[12,null]);
  assert.deepEqual(amounts(6,{zoom:.6}),[12,6]);
  assert.deepEqual(amounts(6,{group:'g'}),[12]);
  assert.deepEqual(amounts(6,{}),[18]);
});

test('grid edges consume arrow keys without changing replay and group tiles drill down', t => {
  const grid = {children:[]}, calls = [];
  const root = {querySelector:key => key === '[data-ex-metric]' ? {} : grid};
  heatmap(root,{record,projection:project(record,7,{zoom:.6}),zoom:.6,metric:'events',tr:en=>en,
    esc:String, drill:id=>calls.push(id)});
  grid.onclick({target:{closest:()=>({value:'0'})}});
  Object.defineProperty(globalThis,'getComputedStyle',{configurable:true,value:()=>({gridTemplateColumns:'145px 145px'})});
  t.after(()=>delete globalThis.getComputedStyle);
  grid.children[2] = {focus:()=>calls.push('focused')};
  for (const key of ['ArrowLeft','ArrowDown']) {
    grid.onkeydown({key,target:{value:'0'},preventDefault:()=>calls.push('prevent'),stopPropagation:()=>calls.push('stop')});
  }
  assert.deepEqual(calls,['one','prevent','stop','prevent','stop','focused']);
});

test('repeat completions count additional steps of the same identity within the cursor', () => {
  assert.equal(values('repeats',{zoom:.6},6)['agent:c'],0);
  assert.deepEqual(values('repeats',{zoom:.6}),{'group:one':0,'group:two':0,'agent:c':1,'agent:d':0});
});
