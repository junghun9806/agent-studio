// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-projects.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, verify);

async function verify(lang) {
  const {JSDOM} = createRequire(import.meta.url)('jsdom');
  const ko = lang === 'ko';
  const id = 'a'.repeat(32);
  const projects = '/api/projects';
  const path = projects+'/'+id;
  const calls = [], prompts = [];
  let stored, allow = false, failRead = false;
  globalThis.confirm = question => { prompts.push(question); return allow; };
  globalThis.ResizeObserver = class { observe() {} };
  // Let the worker exit without waiting for transient toast timers.
  const timer = globalThis.setTimeout;
  globalThis.setTimeout = (...args) => timer(...args).unref();
  globalThis.fetch = async (url, options) => {
    const method = options.method || 'GET';
    calls.push([method,url,options.headers['X-Studio-Language']]);
    if (method === 'GET' && url === '/examples/task-review.json')
      return new Response(readFileSync('agent-designer/examples/'+(ko?'ko/':'')+'task-review.json'));
    if (url === projects && method === 'POST') {
      assert.equal(stored,undefined);
      stored = {id,version:1,design:JSON.parse(options.body)};
      return Response.json(stored,{status:201});
    }
    if (url === projects && method === 'GET')
      return Response.json({projects:stored ? [{id,version:stored.version,name:stored.design.name}] : []});
    if (url === path && method === 'GET')
      return failRead ? Response.json({error:'fixture unavailable'},{status:503}) : Response.json(stored);
    if (url === path && method === 'PUT') {
      const {version,design} = JSON.parse(options.body);
      if (version !== stored.version) return Response.json({error:'fixture conflict'},{status:409});
      stored = {id,version:version+1,design};
      return Response.json(stored);
    }
    throw new Error('Unexpected offline request '+method+' '+url);
  };
  const $ = selector => document.querySelector(selector);
  const tick = () => new Promise(resolve => setImmediate(resolve));
  let boot = 0;
  async function start(hash='') {
    globalThis.window?.close();
    const {window} = new JSDOM(readFileSync('frontend/index.html','utf8'),{url:'https://studio.invalid/?lang='+lang+hash});
    for (const key of ['window','document','history','location','Event','HTMLElement','HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement'])
      globalThis[key] = window[key];
    const dialog = $('dialog');
    dialog.close = () => { dialog.open = false; };
    dialog.showModal = () => { dialog.open = true; };
    Object.defineProperties($('#canvas'), {clientWidth:{value:990},clientHeight:{value:768}});
    await import('../frontend/app.js?boot='+ ++boot);
    await tick();
    assert.equal(document.documentElement.lang,lang);
  }
  async function click(selector, error=false) {
    const button = $(selector);
    assert.ok(button && !button.disabled,selector);
    button.click();
    await tick();
    assert.equal($('#error').hidden,!error,selector+' '+$('#error').textContent);
  }
  function edit(selector,value) {
    const input = $(selector);
    input.focus();
    input.value = value;
    input.dispatchEvent(new Event('input',{bubbles:true}));
    input.blur();
  }
  function state(version) {
    const dirty = version === 'dirty';
    const expected = dirty ? (ko?'저장 안 됨':'Unsaved') : version ?
      (ko?'저장됨 · v':'Saved · v')+version : (ko?'새 설계':'New design');
    assert.equal($('#status').textContent,expected);
    assert.equal(document.title.startsWith('* '),dirty);
    assert.equal(window.dispatchEvent(new Event('beforeunload',{cancelable:true})),!dirty);
  }
  await start();
  state(0);
  assert.equal($('#project-name').value,ko?'업무 리뷰':'Task review');
  assert.equal(document.querySelectorAll('[data-node]').length,3);
  await click('#projects');
  await click('#new');
  assert.equal($('#empty').hidden,false);
  const name = $("#project-name");
  assert.deepEqual([name.selectionStart,name.selectionEnd],[0,name.value.length]);
  edit('#project-name','Studio 한글');
  await click('#first');
  edit('#node-id','writer');
  await click('#create');
  edit('#role','local v1');
  state('dirty');
  await click('#save');
  state(1);
  assert.equal(location.hash,'#'+id);
  assert.equal(stored.design.agents.writer.role,'local v1');
  console.log(lang,'PR01 onboarding and create passed');

  await start(location.hash);
  state(1);
  assert.equal($('#role').value,'local v1');
  edit('#role','local v2');
  await click('#save');
  state(2);
  assert.equal(stored.design.agents.writer.role,'local v2');
  console.log(lang,'PR02 deep link and update passed');

  stored.design.agents.writer.role = 'remote v3';
  stored.version++;
  edit('#role','draft');
  await click('#save');
  assert.equal($('#title').textContent,ko?'저장 버전이 변경되었습니다':'Saved version changed');
  assert.equal(document.activeElement,$('#keep-editing'));
  await click('#reload');
  assert.equal(prompts.pop(),ko?'내 변경 사항을 버리고 최신 버전을 여시겠어요?':'Discard my edits and open latest version?');
  assert.equal(document.activeElement,$('#keep-editing'));
  await click('#keep-editing');
  state('dirty');
  assert.equal($('#role').value,'draft');
  assert.equal(stored.design.agents.writer.role,'remote v3');
  await click('#save');
  allow = failRead = true;
  await click('#reload',true);
  assert.equal($('#error').textContent,'fixture unavailable');
  assert.ok($('dialog').open);
  assert.equal($('#role').value,'draft');
  state('dirty');
  failRead = false;
  await click('#reload');
  state(3);
  assert.equal($('#role').value,'remote v3');
  assert.ok($('#undo').disabled);
  console.log(lang,'PR03 stale save, cancel, failed reload and retry passed');

  edit('#role','unsaved');
  allow = false;
  await click('#open');
  const saved = '[data-project="'+id+'"]';
  for (const target of ['#new','[data-example="task-review"]',saved]) {
    const count = calls.length;
    await click(target);
    assert.equal(prompts.pop(),ko?'저장하지 않은 변경 사항을 버리고 계속할까요?':'Discard unsaved changes and continue?');
    assert.equal(calls.length,count);
    assert.ok($('dialog').open);
    assert.equal($('#role').value,'unsaved');
    assert.equal(location.hash,'#'+id);
    state('dirty');
  }
  allow = true;
  await click('[data-example="task-review"]');
  state(0);
  assert.equal(location.hash,'');
  assert.ok($('#undo').disabled && $('#redo').disabled);
  edit('#project-name','temporary');
  await click('#projects');
  await click(saved);
  state(3);
  assert.equal($('#project-name').value,'Studio 한글');
  assert.equal($('#role').value,'remote v3');
  assert.ok($('#undo').disabled && $('#redo').disabled);
  assert.ok(calls.every(([, ,language]) => language === lang));
  assert.deepEqual(calls.filter(([method])=>method!=='GET').map(([method])=>method),['POST','PUT','PUT','PUT']);
  console.log(lang,'PR04 cancel and confirm dirty switches passed');
  window.close();
}
