// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-skills.mjs
import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exercise);

async function exercise(lang) {
  const {JSDOM} = createRequire(import.meta.url)('jsdom');
  const {window} = new JSDOM(readFileSync('frontend/index.html','utf8'), {url:'https://studio.invalid/?lang='+lang});
  for (const key of ['window','document','history','location','Event','HTMLElement','HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement'])
    globalThis[key] = window[key];
  const $ = selector => document.querySelector(selector);
  const modal = $('dialog');
  modal.close = () => { modal.open = false; };
  modal.showModal = () => { modal.open = true; };
  Object.defineProperties($('#canvas'), {clientWidth:{value:990},clientHeight:{value:768}});
  globalThis.ResizeObserver = class { observe(){} };
  globalThis.confirm = () => false;
  const example = name => JSON.parse(readFileSync('agent-designer/examples/'+(lang==='ko'?'ko/':'')+name+'.json'));
  const chart = example('chart-comparison');
  const original = chart.skill_library.chart['1.0'];
  const content = original+'\nCheck <units> & 색상.';
  const unexpected = [];
  let preview;
  globalThis.fetch = async (path,options={}) => {
    if (path==='/examples/task-review.json') return Response.json(example('task-review'));
    if (path==='/api/projects') return Response.json({projects:[]});
    if (path==='/examples/chart-comparison.json') return Response.json(chart);
    if (path==='/api/chart/compare') {
      assert.equal(options.method,'POST');
      return new Response(execFileSync('python3',['-B','-c',
        'import json,sys; from backend import chart,i18n; i18n.language.set(sys.argv[1]); print(json.dumps(chart.compare()))',
        lang],{stdio:['ignore','pipe','inherit'],timeout:10000}));
    }
    if (path==='/api/skills/preview') {
      preview = JSON.parse(options.body);
      const {design,agent,route} = preview;
      const version = design.agents[agent].skill_refs?.[route.skill];
      return Response.json({...route,version,procedure:design.skill_library[route.skill]?.[version],
        reason:'fixture',conflicts:[],rules:[],available:[],handoffs:[],files:[]});
    }
    unexpected.push(path);
    throw Error('Unexpected request');
  };
  const tick = () => new Promise(resolve=>setImmediate(resolve));
  async function click(selector) {
    const el = $(selector);
    assert.ok(el,selector);
    el.focus();
    el.click();
    await tick();
    assert.ok($('#error').hidden,$('#error').textContent);
  }
  function fill(selector,value) {
    const el = $(selector);
    el.focus();
    el.value = value;
    for (const type of ['input','change']) el.dispatchEvent(new Event(type,{bubbles:true}));
  }
  await import('../frontend/app.js');
  await tick();
  assert.equal(document.documentElement.lang,lang);
  await click('#open');
  await click('[data-example="chart-comparison"]');
  await click('[data-node="analyst"] .node');
  assert.equal($('#edit-route').textContent,lang==='ko'?'작업 및 스킬 편집':'Edit task and skills');

  await click('#compare-chart');
  const images = [...document.querySelectorAll('#body img')];
  assert.equal(images.length,2);
  for (const img of images) {
    assert.ok(img.alt);
    assert.match(img.src,/^data:image\/svg\+xml/);
    const svg = new window.DOMParser().parseFromString(decodeURIComponent(img.src.split(',')[1]),'image/svg+xml');
    assert.ok(svg.querySelector('svg #units'));
  }
  assert.equal(document.querySelectorAll('#body .route-checks span').length,6);
  assert.equal($('#body .route-checks .fail'),null);
  await click('#close');
  assert.ok(!$('#status').classList.contains('dirty'));
  console.log(lang,'CH01 chart PASS');

  async function check(name,test) {
    try {
      await click('#edit-route');
      await click('#task-library summary');
      await click('#copy-ref');
      assert.equal($('#task-content').value,original);
      await test();
      console.log(lang,name,'PASS');
    } catch (error) {
      process.exitCode = 1;
      console.error(lang,name,error.message);
    } finally {
      // Reset the native dialog between independent reproductions.
      modal.close();
    }
  }
  function draft() {
    fill('#task-version','1.1');
    fill('#task-content',content);
  }
  function retained() {
    assert.ok(modal.open,'dialog closed without discard confirmation');
    assert.ok($('#task-editor'),'routing form replaced');
    assert.equal($('#task-version').value,'1.1','version overwritten');
    assert.equal($('#task-content').value,content,'procedure overwritten');
  }
  for (const exit of ['close','escape']) {
    await check('SK-01 '+exit,async()=>{
      draft();
      if (exit==='close') await click('#close');
      else if (modal.dispatchEvent(new Event('cancel',{cancelable:true}))) modal.close();
      assert.ok(modal.open && !$('#task-discard').hidden,'uncreated version lost without discard prompt');
      await click('#task-keep');
      retained();
    });
  }
  await check('SK-02 copy again',async()=>{
    draft();
    await click('#copy-ref');
    assert.ok($('#task-content').value===content,'procedure overwritten');
    retained();
    await click('#task-keep');
    retained();
    await click('#copy-ref');
    await click('#task-drop');
    assert.equal($('#task-content').value,original);
    assert.equal($('#task-version').value,'');
  });
  for (const transition of ['simulate','apply']) {
    await check('SK-03 '+transition,async()=>{
      if (transition==='apply') fill('#task-rule',$('#task-rule').value+' Check labels.');
      fill('#task-choice','1');
      await click('#task-preview');
      assert.match($('#task-report').textContent,/chart @ 1\.0/);
      assert.ok(!$('#task-'+transition).disabled);
      draft();
      await click('#task-'+transition);
      retained();
      assert.equal($('#task-discard').hidden,false);
      await click('#task-keep');
      retained();
      assert.equal($('#task-editor').hidden,false);
    });
  }
  await check('SK-03 preview after typing',async()=>{
    fill('#task-choice','1');
    draft();
    await click('#task-preview');
    await click('#task-simulate');
    retained();
  });
  await check('SK-04 create and apply',async()=>{
    draft();
    await click('#create-ref');
    await click('#task-preview');
    assert.equal(preview.design.skill_library.chart['1.0'],original);
    assert.equal(preview.design.skill_library.chart['1.1'],content);
    assert.equal(preview.design.agents.analyst.skill_refs.chart,'1.1');
    assert.ok($('#task-report').textContent.includes(content));
    await click('#task-apply');
    assert.ok(!modal.open);
    assert.match($('aside .route-checks').textContent,/chart @ 1\.1/);
  });
  assert.deepEqual(unexpected,[]);
  window.close();
}
