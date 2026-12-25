import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, verify);

async function verify(lang) {
  const {JSDOM} = createRequire(import.meta.url)('jsdom');
  const id = 'a'.repeat(32);
  const {window} = new JSDOM(readFileSync('frontend/index.html','utf8'),
    {url:`https://offline.invalid/?lang=${lang}#${id}`});
  for (const key of ['window','document','history','location','Event','HTMLElement',
    'HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement']) globalThis[key] = window[key];
  const $ = selector => document.querySelector(selector);
  const local = (en,ko) => lang === 'ko' ? ko : en;
  const tick = () => new Promise(resolve => setImmediate(resolve));
  const modal = $('dialog');
  modal.close = () => { modal.open = false; };
  modal.showModal = () => { modal.open = true; };
  globalThis.ResizeObserver = class { observe(){} };
  Object.defineProperties($('#canvas'), {clientWidth:{value:990},clientHeight:{value:768}});
  const project = {id,version:7,design:JSON.parse(readFileSync('agent-designer/examples/task-review.json','utf8'))};
  const base = '/api/projects/'+id;
  const team = base+'/membership';
  const actor = 'evidence-reviewer';
  const policy = {enabled:false,paused:false,persistent:false,managers:[],roles:['reviewer','assistant'],
    limits:{concurrent:2,registrations:4,depth:2,tokens:32000,seconds:600},
    criteria:{demand:2,quality:80,cost:8000,inactivity:3}};
  let state = {version:3,project_version:7,policy,members:{},history:[],live_authorized:false};
  const event = {actor,role:'reviewer',action:'register',agent:'temp',runtime:'simulated',
    before:[actor],after:[actor,'temp'],reason:'Check <details>',budget:{...policy.limits,tokens:40,
      limits:policy.limits,missing_usage:true}};
  const calls = [];
  const stale = local('Reload the current team.','현재 팀을 다시 불러오세요.');
  globalThis.fetch = async (url,{method='GET',body,headers}) => {
    const data = body && JSON.parse(body);
    calls.push({url,method,data,lang:headers['X-Studio-Language']});
    if (method==='GET' && url===base) return Response.json(project);
    if (method==='GET' && url===team) return Response.json(state);
    if (url===team || url===team+'/simulate') {
      if (data.version!==state.version) return Response.json({error:stale},{status:409});
      if (method==='PUT' && url===team) {
        state = {...state,version:state.version+1,policy:data.policy};
        return Response.json(state);
      }
      if (method==='POST' && url===team+'/simulate') return Response.json({...state,decisions:[event]});
    }
    if (method==='POST' && url===base+'/runs') return Response.json({
      ...data,id:'b'.repeat(32),project_id:id,design:project.design,status:'succeeded',steps:[],events:[event]});
    throw Error('Unexpected offline request '+url);
  };
  async function click(selector,error='') {
    assert.ok($(selector),selector);
    $(selector).click();
    await tick();
    if (error !== null) assert.equal($('#error').hidden ? '' : $('#error').textContent,error,selector);
  }
  function fill(name,value) {
    const field = $('#team-policy [name='+name+']');
    field.value = value;
    assert.equal(field.value,value);
    for (const type of ['input','change']) field.dispatchEvent(new Event(type,{bubbles:true}));
  }
  await import('../frontend/app.js');
  await tick();
  await click('#automation');
  assert.equal($('#title').textContent,local('Team automation','팀 자동 관리'));
  await click('[name=enabled]');
  await click('[name=managers][value=evidence-reviewer]');
  const count = calls.length;
  for (const [key,value] of [['concurrent','5'],['quality','101'],['tokens',''],['depth','1.5']]) {
    fill(key,value);
    await click('#team-settings .primary');
    assert.equal(calls.length,count);
    fill(key,String(policy.limits[key] ?? policy.criteria[key]));
  }
  fill('quality','0');
  await click('#team-settings .primary');
  assert.deepEqual(calls.at(-1),{url:team,method:'PUT',lang,data:{version:3,policy:{...policy,
    enabled:true,managers:[actor],criteria:{...policy.criteria,quality:0}}}});
  assert.equal($('#team-authorization').hidden,false);
  assert.equal($('#team-preview [name=actor]').value,actor);
  console.log(lang,'AUT-01 policy validation, save and authorization notice passed');

  await click('#team-add');
  fill('need','independent');
  assert.ok($('#team-preview [name=skill]').disabled);
  await click('#team-add');
  await click('#team-preview li button');
  fill('need','finished');
  fill('tokens','800');
  const simulate = '#team-preview .primary';
  await click(simulate);
  const decisions = [{actor,role:'reviewer',need:'independent'}];
  assert.deepEqual(calls.at(-1),{url:team+'/simulate',method:'POST',lang,data:{version:4,requests:decisions}});
  for (const target of ['#team-output','#team-snapshot']) {
    assert.ok($(target).textContent.includes(event.reason));
    assert.ok($(target).textContent.includes(local('Incomplete token usage','일부 토큰 사용량 누락')));
    assert.equal($(target+' dd details'),null);
  }
  console.log(lang,'AUT-02 queue removal, saved-policy preview and budget details passed');

  await click('#team-pause');
  assert.equal(state.policy.limits.tokens,32000);
  assert.equal($('#team-status').textContent,local('v5 · Paused','v5 · 일시 중지됨'));
  assert.equal($('#team-output').textContent,'');
  assert.equal($('#team-snapshot'),null);
  state = {...state,version:6,policy:{...state.policy,limits:{...policy.limits,seconds:90}}};
  await click('#team-pause',stale);
  assert.equal(document.activeElement,$('#team-refresh'));
  await click('#team-refresh',null);
  assert.equal($('#team-status').textContent,local('v6 · Paused','v6 · 일시 중지됨'));
  if (!$('#error').hidden) {
    console.error(lang,'AUT-05 successful v6 refresh still displays', $('#error').textContent);
    process.exitCode = 1;
  }
  assert.equal($('[name=seconds]').value,'90');
  assert.equal($('[name=tokens]').value,'800');
  assert.ok($('#team-preview li'));
  await click('#team-pause',null);
  assert.equal(state.policy.paused,false);
  await click('#team-preview details summary',null);
  fill('path',' search-planner, evidence-reviewer ');
  fill('sample','테스트 <data>');
  await click('#team-record');
  assert.deepEqual(calls.at(-1),{url:base+'/runs',method:'POST',lang,data:{version:7,team_version:7,
    decisions,path:['search-planner',actor],input:'테스트 <data>'}});
  assert.equal($('#result pre').textContent,'테스트 <data>');
  assert.ok($('#result .team-event'));
  console.log(lang,'AUT-03 pause conflict, draft recovery and recording passed');

  await click('#close');
  await click('#automation');
  fill('need','independent');
  await click(simulate);
  assert.ok($('#team-output .team-event'));
  state = {...state,version:8,policy:{...state.policy,paused:true}};
  fill('need','finished');
  await click(simulate,stale);
  assert.equal(calls.at(-1).data.requests[0].need,'finished');
  assert.equal($('#conflict'),null);
  // After a rejected preview, old decisions must be removed or marked out of date.
  const staleResults = ['#team-output','#team-snapshot'].filter(selector =>
    $(selector+' .team-event') && !$(selector).hidden &&
    !/out of date|stale|previous simulation|이전 시뮬레이션|최신이 아/.test($(selector).textContent.toLowerCase()));
  assert.deepEqual(staleResults,[],'AUT-04 rejected preview left unmarked results in '+staleResults.join(', '));
  console.log(lang,'AUT-04 stale preview cleared or labeled');
}
