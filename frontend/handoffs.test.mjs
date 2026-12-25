import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import test from 'node:test';
import {addTeamSteps, clearRun, decorateTeams, mountOverlay, showRun, traceRun} from './handoffs.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const design = JSON.parse(readFileSync('agent-designer/examples/research-handoffs.json'));
const path = Object.keys(design.agents);
const steps = path.map((agent,i) => ({agent,input:String(i),output:String(i+1)}));
const run = {design,path,steps,status:'succeeded',input:'0',version:2,handoff_preview:{path,matches:true}};
const esc = text => String(text).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
function setup(html) {
  clearRun();
  globalThis.document = new JSDOM(html).window.document;
}

test('expanded route retains shared membership and counts an internal handoff once', () => {
  const original = structuredClone(run);
  const trace = traceRun(run);
  assert.deepEqual(trace.teams.get('research').map(row=>row.number),[1,2,3]);
  assert.deepEqual(trace.teams.get('analysis'),trace.teams.get('structure'));
  assert.equal(trace.rows.at(-1).target,'document-writer');
  assert.deepEqual(run,original);
});

test('channel starts, blocked and unattempted steps remain distinct', () => {
  const routed = {...run,design:{...design,channels:{start:{}}},handoff_preview:null,
    path:['start',...path],status:'blocked',steps:steps.slice(0,1),error:'Missing link'};
  const {rows} = traceRun(routed);
  assert.equal(rows[0].source,'start');
  assert.deepEqual(rows.map(row=>row.status),['succeeded','blocked','skipped','skipped']);
  assert.equal(rows[1].request,'1');
  assert.equal(rows[1].result,'Missing link');
  assert.equal(rows[2].request,undefined);
});

test('overlay drilldown reads the saved attempt, escapes content and opens its parent without a new run', async () => {
  setup('<div id="tree-items"><li><button data-nav-group="research">Research</button></li></div><button data-canvas-group="research"></button><aside></aside><button id="rerun"></button>');
  const box = document.querySelector('aside');
  const blocked = {...run,steps:steps.slice(0,1),status:'blocked',error:'<img src=x>',retry_of:'prior',
    handoff_preview:{path,matches:false}};
  const calls = [];
  const ctx = {box,d:structuredClone(design),esc,close(){},request:url=>{calls.push(url);return run;},
    result:r=>calls.push(r.id),action:f=>f(),run:blocked,
    render:()=>decorateTeams(ctx),choose:({id})=>mountOverlay({...ctx,id})};
  ctx.d.groups.analysis.agents = [];
  showRun(ctx);
  assert.match(document.body.textContent,/Sequence mismatch/);
  document.querySelector('#show-handoffs').click();
  assert.equal(document.querySelector('[data-canvas-group]').dataset.handoff,'blocked');
  document.querySelector('.handoff-status').click();
  const detail = box.querySelector('details[data-state=blocked]');
  assert.deepEqual([...detail.querySelectorAll('pre')].map(el=>el.textContent),['1','<img src=x>']);
  assert.equal(document.querySelector('img'),null);
  assert.deepEqual(calls,[]);
  await box.querySelector('button').onclick();
  assert.equal(calls[0],'/api/runs/prior');
});

test('entry edits use a copy and team paths preserve contracts while previewing agent IDs', () => {
  setup('<aside></aside><div id="path"><select class="run-step"><option value="result-analyst">Analyst</option></select></div>');
  const box = document.querySelector('aside');
  let edited;
  mountOverlay({box,d:design,id:'analysis',esc,apply:d=>edited=d});
  box.querySelector('#team-input').value = 'New input';
  box.querySelector('button').click();
  assert.equal(edited.groups.analysis.accepted_input,'New input');
  assert.equal(design.groups.analysis.accepted_input,'Sample measurements');
  const select = document.querySelector('select.run-step');
  const chosen = [];
  let refreshed;
  select.onchange = () => refreshed = select.value;
  addTeamSteps({d:edited,path:chosen,esc});
  select.value = 'analysis';
  select.onchange();
  assert.deepEqual(chosen,['analysis']);
  assert.equal(refreshed,'analysis');
  assert.match(document.querySelector('#path p').textContent,/result-analyst/);
});

test('sequential jobs keep missing records distinct from failures and reopen without running', async () => {
  setup('<div id="tree-items"></div><aside></aside>');
  const {showLiveOverlay} = await import('./handoffs.js');
  const opened = [];
  const job = {id:'second',resumed_from:'first',mode:'sequential',status:'failed',path,version:2,
    steps:[{agent:path[0],output:'upstream'}],input:'question',error:'worker unavailable'};
  const render = () => decorateTeams({d:design});
  showLiveOverlay({job,d:design,render,reopen:id=>opened.push(id),close(){}});
  const box = document.querySelector('aside');
  mountOverlay({box,id:'analysis',d:design,esc});
  assert.equal(box.querySelector('details[data-state=failed]'),null);
  assert.equal(box.querySelector('details[data-state=unknown] pre').textContent,'upstream');
  assert.match(box.textContent,/Upstream output/);
  assert.doesNotMatch(box.textContent,/worker unavailable/);
  assert.match(document.querySelector('.handoff-bar').textContent,/Failed/);
  box.querySelector('button').click();
  document.querySelector('.handoff-bar button').click();
  assert.deepEqual(opened,['first','second']);
});

test('a repeated node rejected before simulation does not blame the first agent', () => {
  const trace = traceRun({...run,status:'failed',steps:[],path:[path[0],path[0]],handoff_preview:null});
  assert.deepEqual(trace.rows.map(row=>row.status),['skipped','skipped']);
});

const fork = {
  live:true,mode:'parallel',status:'failed',path:['a','b','c','d'],input:'task',
  design:{
    agents:{a:{},b:{},c:{},d:{}},
    groups:{team:{agents:['a','b','c','d']}},
    connections:[['a','b'],['a','c'],['b','d'],['c','d']].map(([source,target])=>({source,target}))
  },
  steps:[{agent:'a',output:'start'},{agent:'c',output:'right'},{agent:'b',output:'left'},
    {agent:'d',input:'actual prompt',status:'failed',error:'recorded failure'}]
};

test('parallel join uses both graph parents and exact step evidence despite completion order',()=>{
  const {rows,teams} = traceRun(fork);
  assert.deepEqual(rows.map(row=>row.sources),[[],['a'],['a'],['b','c']]);
  assert.deepEqual(rows[3].upstream,[{source:'b',output:'left'},{source:'c',output:'right'}]);
  assert.equal(rows[3].request,'actual prompt');
  assert.equal(rows[3].status,'failed');
  assert.equal(rows[3].error,'recorded failure');
  assert.equal(rows[1].request,undefined);
  assert.equal(rows[0].jobInput,'task');
  assert.deepEqual(teams.get('team'),rows);
});

test('delegation only uses recorded recipients on design edges',()=>{
  const {rows} = traceRun({...fork,mode:'delegate',skipped:['b'],steps:[
    {agent:'a',next:['c','d'],output:'start'},{agent:'c',next:[],output:'right'}
  ]});
  assert.deepEqual(rows.map(row=>row.sources),[[],[],['a'],[]]);
  assert.deepEqual(rows.map(row=>row.status),['recorded','skipped','recorded','unknown']);
});

test('rounds isolate scheduler and output evidence and display latest status safely',async()=>{
  setup('<div id="tree-items"><button data-nav-group="team"></button></div><aside></aside>');
  const {showLiveOverlay} = await import('./handoffs.js');
  const job = {...fork,loop:{},round:2,rounds:[fork.steps],status:'running',running_agents:['b'],
    partial:{b:'<img>'},steps:[{agent:'a',status:'final',output:'new'}]};
  const {rows} = traceRun(job);
  assert.deepEqual(rows.map(row=>row.status),['recorded','recorded','recorded','failed','final','running','unknown','unknown']);
  assert.equal(rows[1].partial,undefined);
  assert.deepEqual(rows[5].upstream,[{source:'a',output:'new'}]);
  assert.deepEqual(rows[7].upstream,[]);
  showLiveOverlay({job,d:fork.design,render:()=>decorateTeams({}),close(){}});
  const box = document.querySelector('aside');
  mountOverlay({box,d:fork.design,id:'team',esc});
  assert.equal(document.querySelector('.handoff-status').dataset.state,'running');
  assert.match(box.textContent,/Round 1/);
  assert.match(box.textContent,/Round 2/);
  assert.match(box.textContent,/recorded failure/);
  assert.match(box.textContent,/<img>/);
  assert.equal(box.querySelector('img'),null);
});

test('organization snapshot refreshes running evidence and rejects a late read after Stop', async () => {
  setup('<div id="tree-items"></div>');
  const {showLiveOverlay,refreshLiveOverlay} = await import('./handoffs.js');
  const job = {id:'job',project_id:'project',version:1,status:'running',path,steps:[],
    running_agents:[path[0]],logs:['2026-01-01T00:00:01Z '+path[0]+' started'],updated_at:'2026-01-01T00:00:01Z'};
  const next = {...job,updated_at:'2026-01-01T00:00:04Z'};
  let read = async () => next;
  const nav = document.querySelector('#tree-items');
  const render = () => { nav.replaceChildren(); decorateTeams({d:design}); };
  showLiveOverlay({job,d:design,esc,render,close(){},readJob:()=>read()});
  const refresh = () => nav.querySelector('.refresh-job').onclick();
  assert.match(nav.textContent,/0 s/);
  await refresh();
  assert.match(nav.textContent,/3 s/);
  assert.match(nav.textContent,/Waiting/);
  let finish;
  read = () => new Promise(resolve=>{finish=resolve;});
  const pending = refresh();
  refreshLiveOverlay({...next,status:'stopped'});
  finish({...next,updated_at:'2026-01-01T00:00:08Z'});
  await pending;
  assert.match(nav.textContent,/Stopped/);
  assert.doesNotMatch(nav.textContent,/Active|Waiting|Refresh job/);
  clearRun();
});
