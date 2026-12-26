import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {createRequire} from 'node:module';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exercise);

async function exercise(lang) {
  const {JSDOM}=createRequire(import.meta.url)('jsdom');
  const id='a'.repeat(32), project='/api/projects/'+id, oc='/api/openclaw/', jobs=oc+'jobs';
  const {window}=new JSDOM(readFileSync('frontend/index.html','utf8'),{url:'https://offline.invalid/?lang='+lang+'#'+id});
  for(const key of ['window','document','history','location','Event','HTMLElement','HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement'])
    globalThis[key]=window[key];
  window.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
  window.HTMLDialogElement.prototype.close=function(){this.open=false;this.dispatchEvent(new Event('close'));};
  globalThis.Option=window.Option;
  const $=s=>document.querySelector(s), modal=$('dialog');
  modal.showModal=()=>{modal.open=true;};
  modal.close=()=>{modal.open=false;};
  Object.defineProperties($('#canvas'),{clientWidth:{value:990},clientHeight:{value:768}});
  globalThis.ResizeObserver=class {observe(){}};
  // A transient error banner may still have its dismissal timer after recovery.
  const timeout=globalThis.setTimeout;
  globalThis.setTimeout=(...args)=>timeout(...args).unref();
  const tick=()=>new Promise(resolve=>setImmediate(resolve));
  const tr=(en,ko)=>lang==='ko'?ko:en;
  const click=async s=>{
    const button=$(s);
    assert.ok(button && !button.matches(':disabled') && !button.closest('[hidden]'),s+' unavailable');
    button.click();
    await tick();
  };
  const pass=code=>console.log(lang,code,'PASS');
  const design=JSON.parse(readFileSync('agent-designer/examples/task-review.json','utf8'));
  const path=Object.keys(design.agents);
  design.groups.review={name:'Review',agents:path,parent:'',x:100,y:100};
  const revision={project_id:id,version:2};
  const run={design,id:'original',version:1,path,status:'blocked',input:'<sample>',error:'blocked <input>',steps:[]};
  const job={...revision,id:'partial',path,deployment:'current',status:'failed',input:'job input',logs:['line'],
    steps:[{agent:path[0],output:'<fixture>done</fixture>'}],error:'interrupted'};
  const active={...job,id:'active',status:'running',error:'',running_agents:[path[1]]};
  const records=[job,active,{...job,id:'old',version:1},{...job,id:'foreign',project_id:'b'.repeat(32)},
    {...job,id:'replaced',deployment:'older'},{...job,id:'pending',team_pending:[path[1]]}];
  const resumed={...active,id:'child',resumed_from:job.id,status:'stopped',running_agents:[]};
  const routes=new Map([
    [project,{id,design,version:2}],[project+'/runs',{runs:[]}],['/api/runs/original',run],
    [oc+'status',{enabled:true,installed:true,authenticated:true,gateway:{running:true,healthy:true},
      deployment:{...revision,generation:'current',agents:path},model:'offline',logs:[]}],
    [jobs,{jobs:[]}],...[...records,resumed].map(j=>[jobs+'/'+j.id,j])
  ]);
  const stream={
    schema:1,kind:'simulation',id:run.id,status:'blocked',version:1,team_version:2,
    team:{agents:path,groups:[{id:'review',agents:path.slice(1),parent:'outer'},
      {id:'outer',agents:[],parent:null}]},
    events:[
      {seq:1,type:'step',basis:'simulated',agent:path[0]},
      {seq:2,type:'handoff',basis:'simulated',source:path[0],target:path[1]},
      {seq:3,type:'step',basis:'simulated',agent:path[1]},
      {seq:4,type:'status',basis:'simulated',status:'blocked'}
    ]
  };
  routes.set('/api/execution/simulation/original',stream);
  routes.set('/api/execution/job/partial',{...stream,kind:'job',id:job.id,status:'failed'});
  const change=(selector,value)=>{
    const select=$(selector);
    select.value=value;
    select.dispatchEvent(new Event('change',{bubbles:true}));
  };
  const posts=[],unexpected=[];
  let fail, pending, allowed=false, prompt;
  globalThis.confirm=text=>{prompt=text;return allowed;};
  globalThis.fetch=async (url,opts={})=>{
    const key=(opts.method?opts.method+' ':'')+url;
    if(!routes.has(key) || opts.headers['X-Studio-Language']!==lang){
      unexpected.push(key);
      throw new Error('Unexpected request '+key);
    }
    if(opts.method) posts.push([key,JSON.parse(opts.body)]);
    if(key===fail){fail=null;return Response.json({error:'offline fixture'},{status:503});}
    if(pending && key===jobs+'/active') return pending;
    return Response.json(routes.get(key));
  };
  // Drive the job poll explicitly so the response order is deterministic.
  let poll;
  const schedule=window.setTimeout.bind(window);
  window.setTimeout=(fn,ms,...args)=>ms===1500?(poll=fn,0):schedule(fn,ms,...args);
  try {
    await import('../frontend/app.js');
    await tick();
    assert.equal(document.documentElement.lang,lang);
    await click('#history');
    assert.match(modal.textContent,tr(/No runs for this project/,/실행 기록이 없습니다/));
    await click('#close');
    routes.set(project+'/runs',{runs:[run]});
    await click('#history');
    assert.equal($('[data-run] b').textContent,tr('Blocked','차단'));
    await click('[data-execution-run]');
    assert.ok($('#ex-shell').open);
    assert.equal($('#ex-cursor').value,'4');
    assert.ok(!$('#ex-shell').textContent.includes(run.input));
    await click('#ex-prev');
    change('#ex-group','review');
    assert.ok($('#ex-path').textContent.includes('outer'));
    assert.ok($('[data-flow-node="external:search-planner"]'));
    await click('[data-ex-view="timeline"]');
    assert.ok($('[data-ex-seq="3"]'));
    await click('[data-ex-view="lineage"]');
    assert.ok($('[data-lineage-seq="3"]'));
    await click('[data-ex-view="heatmap"]');
    change('[data-ex-metric]','tokens');
    assert.ok($('[data-ex-heat]').textContent.includes(tr('Unknown','알 수 없음')));
    assert.equal($('#ex-cursor').value,'3');
    await click('#ex-live');
    assert.equal($('#ex-cursor').value,'4');
    await click('#ex-close');
    assert.ok(modal.open);
    fail='/api/runs/original';
    await click('[data-run]');
    assert.equal($('#error').textContent,'offline fixture');
    await click('[data-run]');
    assert.equal($('#error').hidden,true);
    assert.equal($('#result .fail').textContent,run.error);
    await click('#run-execution');
    assert.ok($('#ex-panel svg'));
    await click('#ex-close');
    await click('#rerun');
    assert.equal($('#run-input').value,run.input);
    $('#run-input').value='edited 재시도';
    $('#run-input').dispatchEvent(new Event('input',{bubbles:true}));
    const submit='POST '+project+'/runs';
    routes.set(submit,{...run,id:'retry',version:2,input:'edited 재시도',retry_of:run.id});
    fail=submit;
    await click('#execute');
    assert.equal($('#error').hidden,false);
    assert.equal($('#run-input').value,'edited 재시도');
    await click('#execute');
    assert.equal(posts.length,2);
    assert.deepEqual(posts[0],posts[1]);
    const {version,retry_of,input,path:steps}=posts[1][1];
    assert.deepEqual([version,retry_of,input,steps],[2,run.id,'edited 재시도',path]);
    await click('.handoff-preview button:last-child');
    assert.equal($('#result pre').textContent,run.input);
    await click('#close');
    pass('H01');

    await click('#openclaw');
    assert.equal($('#oc-jobs').textContent,tr('Jobs','작업 기록'));
    fail=jobs;
    await click('#oc-jobs');
    assert.equal($('#oc-message.fail').textContent,'offline fixture');
    await click('#oc-jobs');
    assert.equal($('#oc-message').hidden,true);
    assert.match($('#oc-content').textContent,tr(/No live jobs yet/,/실제 실행 기록이 없습니다/));
    routes.set(jobs,{jobs:records});
    await click('#oc-jobs');
    for(const key of ['old','foreign','replaced','pending']){
      await click('[data-job="'+key+'"]');
      assert.equal($('#oc-resume').disabled,true,key);
      assert.equal($('#oc-control').disabled,key!=='pending',key);
      assert.equal($('#oc-overlay').hidden,['old','foreign'].includes(key),key);
      await click('#oc-back');
    }
    pass('H02');

    await click('[data-job="partial"]');
    assert.equal($('#oc-results pre').textContent,job.steps[0].output);
    await click('#oc-execution');
    assert.ok($('#ex-meta').textContent.includes('OpenClaw'));
    assert.ok(!$('#ex-shell').textContent.includes(job.steps[0].output));
    await click('#ex-close');
    assert.equal($('#oc-resume').textContent,tr('Resume','이어서 실행'));
    await click('#oc-resume');
    assert.ok(!prompt.includes(path[0]) && path.slice(1).every(a=>prompt.includes(a)));
    await click('#oc-control');
    assert.ok(path.every(a=>prompt.includes(a)));
    assert.equal(posts.length,2);
    allowed=true;
    const resume='POST '+jobs+'/partial/resume';
    routes.set(resume,resumed);
    fail=resume;
    await click('#oc-resume');
    assert.equal($('#oc-message.fail').textContent,'offline fixture');
    await click('#oc-resume');
    assert.deepEqual(posts.slice(2),[[resume,{}],[resume,{}]]);
    assert.match($('#oc-content').textContent,/partial/);
    await click('#oc-overlay');
    assert.equal(modal.open,false);
    assert.ok($('[data-handoff]'));
    await click('.handoff-bar button');
    assert.match($('#oc-content small').textContent,/child/);
    await click('#close');
    await click('.handoff-bar button:last-child');
    assert.equal($('[data-handoff]'),null);
    pass('H03');

    await click('#openclaw');
    await click('#oc-jobs');
    await click('[data-job="active"]');
    fail=jobs+'/active';
    await poll();
    assert.match($('#oc-message.fail').textContent,tr(/Click the tab again/,/탭을 다시/));
    await click('#oc-jobs');
    await click('[data-job="active"]');
    await click('#oc-overlay');
    await click('.handoff-status');
    $('#team-entry').selectedIndex = 1;
    const entry = $('#team-entry').value;
    assert.ok(entry);
    $('#team-input').value = 'pending input';
    $('#handoff-team-output').value = 'pending output';
    const runningLabel = $('.handoff-bar button').textContent;
    await click('.handoff-bar button');
    let release;
    pending=new Promise(resolve=>{release=resolve;});
    const late=poll();
    const stop='POST '+jobs+'/active/stop';
    routes.set(stop,{...active,status:'stopped',running_agents:[]});
    await click('#oc-control');
    assert.deepEqual(posts.at(-1),[stop,{}]);
    release(Response.json(active));
    await late;
    pending=null;
    assert.equal($('#oc-content').dataset.status,'stopped');
    assert.equal($('#oc-control').textContent,tr('Restart from scratch','처음부터 다시 실행'));
    pass('H04');
    await click('#close');
    assert.equal($('#team-entry').value,entry);
    assert.equal($('#team-input').value,'pending input');
    assert.equal($('#handoff-team-output').value,'pending output');
    const stale = $('.handoff-bar button')?.textContent === runningLabel;
    await click('#openclaw');
    await click('#oc-jobs');
    routes.set(jobs+'/active', routes.get(stop));
    await click('[data-job="active"]');

    const restart='POST '+jobs+'/active/restart';
    routes.set(restart,{...active,id:'fresh',steps:[],running_agents:[path[0]]});
    await click('#oc-control');
    assert.deepEqual(posts.slice(5),[[restart,{}]]);
    assert.match($('#oc-content small').textContent,/fresh/);
    assert.equal($('#oc-content').dataset.status,'running');
    assert.equal($('#oc-results').childElementCount,0);
    assert.deepEqual(unexpected,[]);
    pass('H05');
    assert.ok(!stale,'H06 after stopping the job its overlay still reads '+runningLabel);
    pass('H06');
  } finally { window.close(); }
}
