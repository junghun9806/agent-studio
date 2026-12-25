import test from 'node:test';
import assert from 'node:assert/strict';
import {acceptsJobUpdate,bottlenecks,renderBottlenecks} from './bottlenecks.js';

const time = s=>'2026-01-01T00:00:0'+s+'+00:00';
const run = {live:true,status:'running',mode:'parallel',path:['a','b','c','join'],
  design:{connections:[['a','b'],['a','c'],['b','join'],['c','join']].map(([source,target])=>({source,target}))},
  steps:[{agent:'a'},{agent:'b'}],running_agents:['c'],updated_at:time(8),
  logs:[time(0)+' a started',time(1)+' a completed',time(1)+' b started',time(2)+' c 시작',time(3)+' b 완료']};
const states = job=>bottlenecks(job).rows.map(row=>row.state);

test('parallel dependencies use recorded time, including ongoing Korean starts',()=>{
  const {rows,longest} = bottlenecks(run);
  assert.deepEqual(rows.at(-1).pending,['c']);
  assert.deepEqual(states(run),['done','done','active','waiting']);
  assert.deepEqual(longest,{agent:'join',dependency:'c',seconds:6});
  assert.match(renderBottlenecks(run,String,'ko'),/join ← c · 6초/);
  const failed = {...run,status:'failed',running_agents:[],logs:[...run.logs,time(9)+' c 실패']};
  assert.deepEqual(states(failed),['done','done','blocked','blocked']);
  assert.equal(bottlenecks(failed).longest.seconds,7);
});

test('no timing invented for missing, reversed, previous round or omitted evidence',()=>{
  const job = {...run,mode:'sequential',path:['a','b'],logs:run.logs.slice(0,2)};
  for (const change of [{logs:[]},{logs:job.logs.slice(1)},{logs:[time(2)+' a started',job.logs[1]]},
    {round:2},{skipped:['b']},{mode:'delegate'}]) {
    assert.equal(bottlenecks({...job,...change}).longest,null);
  }
  const logs = [...job.logs,time(2)+' Starting review round 2 · revision targets a',time(3)+' a started',time(3)+' a completed'];
  assert.match(renderBottlenecks({...job,logs,round:2},String,'en'),/b ← a · 0 s/);
  assert.match(renderBottlenecks({...job,logs:[]},String,'en'),/Unknown duration/);
});

test('same-status progress refreshes, stale logs and post-stop updates cannot revive work',()=>{
  assert.equal(acceptsJobUpdate(run,structuredClone(run)),false);
  const next = {...run,logs:[...run.logs,time(8)+' c completed'],steps:[...run.steps,{agent:'c'}],running_agents:[]};
  assert.equal(acceptsJobUpdate(run,next),true);
  assert.equal(acceptsJobUpdate(next,run),false);
  const stopping = {...run,status:'stopping'}, stopped = {...run,status:'stopped'};
  assert.equal(acceptsJobUpdate(stopping,stopped),true);
  for (const job of [stopping,stopped]) {
    assert.equal(acceptsJobUpdate(job,next),false);
    assert.deepEqual(states(job),['done','done','unknown','unknown']);
  }
});

test('reused steps and truncated logs provide no start time',()=>{
  const job = {...run,resumed_from:'old',logs:[time(0)+' reused 2 completed steps',time(2)+' c call 1']};
  assert.equal(bottlenecks(job).longest,null);
  assert.equal(acceptsJobUpdate(run,{...run,logs:run.logs.slice(1)}),false);
});

test('only recorded delegate choices count, and cyclic history terminates',()=>{
  const job = {...run,mode:'delegate',steps:[{agent:'a',next:['b']},{agent:'b',next:[]}],
    status:'failed',logs:[...run.logs,time(8)+' c failed']};
  assert.deepEqual(states(job),['done','done','blocked','unknown']);
  assert.equal(bottlenecks(job).longest,null);
  const design = {connections:[...run.design.connections,{source:'join',target:'a'}]};
  assert.deepEqual(states({...run,design,steps:[],running_agents:[],logs:[]}),Array(4).fill('waiting'));
});

test('resumed rounds have fresh logs without an initial round marker',()=>{
  const job = {...run,resumed_from:'old',round:3,logs:[time(0)+' reused 2 completed steps',time(2)+' c 시작']};
  assert.deepEqual(bottlenecks(job).longest,{agent:'join',dependency:'c',seconds:6});
  const logs = [...job.logs,time(5)+' 4차 검토 시작 · 수정 담당 c',time(7)+' c 시작'];
  assert.equal(bottlenecks({...job,round:4,logs}).longest.seconds,1);
});

test('a selected delegate join waits for unresolved siblings without inferring a start time',()=>{
  const job = {...run,mode:'delegate',steps:[{agent:'a',next:['b','c']},{agent:'b',next:['join']}]};
  assert.equal(states(job).at(-1),'waiting');
  assert.deepEqual(bottlenecks(job).rows.at(-1).pending,['c']);
  assert.equal(bottlenecks(job).longest,null);
  assert.equal(states({...job,skipped:['c']}).at(-1),'unknown');
});

test('draining siblings cannot extend wait and a Stop cancellation does not imply blockage',()=>{
  const logs = [...run.logs.slice(0,4),time(3)+' b failed'];
  const job = {...run,steps:[{agent:'a'}],logs};
  assert.equal(bottlenecks(job).longest.seconds,2);
  assert.equal(bottlenecks({...job,status:'failed',logs:[...logs,time(9)+' c completed']}).longest.seconds,2);
  assert.deepEqual(states({...job,status:'stopped'}),['done','unknown','unknown','unknown']);
});
