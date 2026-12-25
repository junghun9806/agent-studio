import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { policyDialog, teamCanvas, teamHistory } from './automation.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const {window} = new JSDOM('<section id="canvas"></section><div id="body"></div>');
globalThis.document = window.document;
const $ = s => document.querySelector(s);
const esc = s => String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;');
const project = {id:'demo',version:14};
const d = {agents:{dev:{skills:{lint:{}}},another:{}}};
const policy = {enabled:false,paused:false,persistent:false,roles:['reviewer','assistant'],managers:[],
  criteria:{demand:2,quality:80,cost:8000,inactivity:3},
  limits:{concurrent:2,registrations:4,depth:2,tokens:32000,seconds:600}};
const event = {actor:'dev',role:'reviewer',agent:'temp',action:'register',before:['dev'],after:['dev','temp'],
  budget:{tokens:0},runtime:'simulated',reason:'<img src=x>',requested_reason:'Check totals'};
let state = {version:1,project_version:14,policy,members:{},history:[{version:1,members:{},reason:'Initial team',decisions:[]}]};
const url = '/api/projects/demo/membership';
const calls = [];
let pending, error, conflict, recorded;
const ctx = {d,project,esc,dialog:(_,html)=>$('#body').innerHTML=html,
  result:run=>{recorded=run;},
  action:fn=> pending=fn(), message:m=>{error=m;},
  async request(path,data,method) {
    calls.push({path,data,method});
    if (conflict) throw Object.assign(new Error('Stale policy'),{status:409});
    if (path===url && !data) return state;
    if (path===url && method==='PUT') return state = {...state,...data,version:data.version+1};
    if (path===url+'/simulate') return {decisions:[event]};
    if (path==='/api/projects/demo/runs') return {events:[event]};
    if (path===url+'/reconcile') return {states:{temp:'removed'}};
    if (path===url+'/restore') return state;
    throw Error(path);
  }};
const click = async selector => { $(selector).click(); await pending; assert.equal(error,undefined); };
teamCanvas(project,esc,()=>{});
await policyDialog(ctx);
await click('[name=enabled]');
await click('[value=dev][name=managers]');
await click('[name=persistent]');
$('[name=tokens]').value='1000';
await click('#team-settings button');
assert.deepEqual(calls.at(-1),{path:url,method:'PUT',data:{version:1,policy:{...policy,
  enabled:true,persistent:true,managers:['dev'],limits:{...policy.limits,tokens:1000}}}});
$('[name=skill]').value='lint';
await click('#team-add');
$('[name=need]').value='independent';
await click('#team-add');
await click('#team-preview .primary');
assert.deepEqual(calls.at(-1).data,{version:2,requests:[
  {actor:'dev',role:'reviewer',need:'routine',skill:'lint'},
  {actor:'dev',role:'reviewer',need:'independent'}]});
for (const id of ['#team-output','#team-snapshot']) {
  assert.equal($(id+' img'),null);
  for (const text of ['dev','temp','tokens','0','simulated','<img src=x>','Check totals']) assert.ok($(id).textContent.includes(text));
}
const sequence = calls.at(-1).data.requests;
await click('#team-record');
assert.deepEqual(calls.at(-1).data,{path:['dev'],input:'',decisions:sequence,version:14,team_version:2});
assert.deepEqual(recorded.events,[event]);
await click('#team-pause');
assert.equal(state.policy.paused,true);
await click('#team-reconcile');
assert.match($('#team-states').textContent,/temp · removed/);
globalThis.confirm = ()=>false;
await click('[data-restore-team]');
assert.equal(calls.at(-1).path,url+'/reconcile');
globalThis.confirm = ()=>true;
await click('[data-restore-team]');
assert.deepEqual(calls.at(-1).data,{version:3,target:1});
assert.ok(teamHistory({project_id:'demo',version:14,team_events:[event]},esc).includes('register'));
assert.ok($('#team-snapshot'));
teamCanvas(null,esc,()=>{});
assert.equal($('#team-snapshot'),null);
conflict = true;
$('#team-pause').click();
await pending;
assert.equal(error,'Stale policy');
conflict = false;
state.project_version++;
$('#body').innerHTML = '';
await policyDialog(ctx);
assert.equal($('#team-settings'),null);
assert.match(error,/project changed/);
