import assert from 'node:assert/strict';
import test from 'node:test';
import {membershipHistory, project} from './projection.js';

const team = {
  agents:['a','b','shared','c','outside','left'],
  groups:[
    {id:'root',parent:null,agents:['c']},
    {id:'left',parent:'root',agents:['shared']},
    {id:'nested',parent:'left',agents:['a','shared']},
    {id:'right',parent:'root',agents:['b','shared']},
    {id:'other',parent:null,agents:['outside']}
  ]
};
const record = (...events) => ({team,events:events.map((e,i)=>({seq:i+1,basis:'observed',...e}))});
const handoff = (source,target,basis='observed') => ({type:'handoff',source,target,basis});

test('shared members contribute once per ancestor, and once overall at every zoom',()=>{
  const run = record();
  const all = project(run,0,{zoom:.5});
  assert.deepEqual(all.visible,team.agents);
  assert.deepEqual(all.groups[0].agents,['a','b','shared','c']);
  assert.deepEqual(all.agents[2].groups,['left','nested','right']);
  assert.deepEqual(all.nodes.map(n=>n.id),['group:root','group:other','agent:left']);
  const scoped = project(run,0,{zoom:.79,group:'root'});
  assert.deepEqual(scoped.nodes.map(n=>n.agents),[['a'],['b'],['shared'],['c']]);
  assert.deepEqual(scoped.nodes.map(n=>n.id),['group:left','group:right','agent:shared','agent:c']);
  for (const zoom of [.8,1.3]) {
    assert.deepEqual(project(run,0,{zoom,group:'root'}).nodes.map(n=>n.label),scoped.visible);
  }
  assert.deepEqual(project(run,0,{group:'missing'}).visible,all.visible);
});

test('directed handoffs retain internal traffic, latest seq and separate basis',()=>{
  const run = record(handoff('a','outside'),handoff('outside','b'),handoff('shared','outside'),
    handoff('c','b','simulated'),{...handoff('a','outside','planned'),type:'plan'});
  assert.deepEqual(project(run,5,{zoom:.5}).edges,[
    {source:'group:root',target:'group:other',basis:'observed',count:2,seq:3},
    {source:'group:other',target:'group:root',basis:'observed',count:1,seq:2},
    {source:'group:root',target:'group:root',basis:'simulated',count:1,seq:4},
    {source:'group:root',target:'group:other',basis:'planned',count:1,seq:5}
  ]);
});

test('nested drill shows both boundary directions without unrelated edges',()=>{
  const run = record(handoff('a','b'),handoff('b','shared'),handoff('b','outside'));
  const p = project(run,3,{group:'nested'});
  assert.deepEqual(p.breadcrumbs,['root','left','nested']);
  assert.deepEqual(p.visible,['a','shared']);
  assert.deepEqual(p.nodes.map(n=>n.id),['agent:a','agent:shared','external:b']);
  assert.deepEqual(p.edges.map(e=>[e.source,e.target]),[['agent:a','external:b'],['external:b','agent:shared']]);
});

test('seeking restores temporary, promoted, ungrouped and retired roles without mutating the record',()=>{
  const run = record({type:'join',agent:'temp',group:'left'},handoff('temp','a'),
    {type:'leave',agent:'temp',group:'left'},{type:'join',agent:'temp',status:'promote'},
    {type:'leave',agent:'temp'},{type:'join',agent:'temp',basis:'planned'});
  const original = structuredClone(run);
  assert.equal(project(run,6).visible.includes('temp'),false);
  assert.equal(project(run,6).edges[0].source,'external:temp');
  assert.equal(project(run,4).agents.at(-1).temporary,false);
  assert.deepEqual(project(run,3).agents.at(-1),{id:'temp',temporary:true,groups:[]});
  assert.ok(project(run,2,{group:'root'}).visible.includes('temp'));
  assert.deepEqual(project(run,0).visible,team.agents);
  const history = membershipHistory(run,run.events);
  assert.deepEqual(history.get(2),new Map([['temp',['left']],['a',['nested']]]));
  assert.deepEqual(history.get(3).get('temp'),['left']);
  assert.deepEqual(history.get(4).get('temp'),[]);
  assert.deepEqual(run,original);
});

test('unknown legacy team and ambiguous evidence do not imply routes or references',()=>{
  const run = record({type:'step',agent:'a'},{type:'step',agent:'a'},
    {type:'evidence',agent:'a',source:'a',target:'b'},{type:'evidence',agent:'a',ref:1},
    handoff('a','b'));
  run.team = null;
  const p = project(run,4);
  assert.deepEqual(p.visible,['a']);
  assert.deepEqual(p.groups,[]);
  assert.deepEqual(p.edges,[]);
  assert.equal(p.events[2].ref,undefined);
  assert.equal(p.events[3].ref,1);
  assert.deepEqual(project(run,5).visible,['a','b']);
});

test('1000 synthetic agents retain exact traffic totals when collapsed',()=>{
  const agents = Array.from({length:1000},(_,i)=>'a'+i);
  const groups = Array.from({length:20},(_,i)=>({id:'g'+i,parent:null,agents:agents.slice(i*50,i*50+50)}));
  const events = Array.from({length:10000},(_,i)=>({seq:i+1,...handoff(agents[i%1000],agents[(i+50)%1000])}));
  const p = project({team:{agents,groups},events},10000,{zoom:.5});
  assert.equal(p.nodes.length,20);
  assert.deepEqual(p.nodes.flatMap(n=>n.agents),agents);
  assert.equal(p.edges.length,20);
  assert.ok(p.edges.every(e=>e.count===500));
});

test('flow follows the roster at the cursor while the timeline retains prior affiliations',()=>{
  const run = record({type:'join',agent:'temp',group:'left'},handoff('temp','outside'),
    {type:'leave',agent:'temp',group:'left'},{type:'join',agent:'temp',group:'right'},
    {type:'status',agent:'temp',status:'promote'});
  const scope = {group:'root',zoom:.5};
  assert.equal(project(run,2,scope).edges[0].source,'group:left');
  assert.equal(project(run,5,scope).edges[0].source,'group:right');
  assert.equal(project(run,5,scope).agents.at(-1).temporary,false);
  assert.deepEqual(membershipHistory(run,run.events).get(2).get('temp'),['left']);
});
