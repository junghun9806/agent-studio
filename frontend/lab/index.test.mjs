import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { runLocales } from '../../integration/locales.mjs';

await runLocales(import.meta.url, async lang => {
  const ko = lang === 'ko';
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const { window } = new JSDOM(readFileSync('frontend/index.html','utf8'), {url:'http://localhost/?lang='+lang});
  for (const key of ['window','document','location','history','HTMLElement','Event']) globalThis[key] = window[key];
  globalThis.ResizeObserver = class { observe(){} };
  const $ = selector => document.querySelector(selector);
  const dialog = $('dialog');
  dialog.showModal = () => { dialog.open = true; };
  dialog.close = () => { dialog.open = false; };
  const calls = [];
  globalThis.fetch = async url => {
    calls.push(url);
    assert.equal(url,'/examples/task-review.json');
    return new Response(readFileSync('agent-designer'+url));
  };
  await import('../app.js');
  await new Promise(resolve=>setImmediate(resolve));
  const before = $('#world').innerHTML;
  assert.ok($('[data-node]'));
  const change = (el,index) => {
    el.selectedIndex = index;
    el.dispatchEvent(new Event('change',{bubbles:true}));
  };
  {
    $('#lab').click();
    assert.equal($('#title').textContent,ko ? '워크플로 실험실' : 'Workflow lab');
    assert.ok(dialog.open);
    const select = $('#workflow-lab select');
    assert.equal(select.options.length,7);
    assert.match(select.value,ko ? /누락/ : /missing review/);
    $('#lab-panel input').click();
    $('#lab-panel form select').value = 'delegate';
    $('#lab-panel button').click();
    assert.equal(document.querySelectorAll('#lab-panel .lab-card').length,2);
    const panel = $('#lab-panel');
    change(panel.querySelector('form select'),2);
    assert.equal(panel.querySelectorAll('.lab-card').length,1);
    assert.equal(panel.querySelector('.lab-result').textContent,'');
    for (let i=1; i<select.options.length; i++) {
      change(select,i);
      assert.ok(panel.querySelector('input,select,button'));
      if (ko) assert.match(panel.textContent,/[가-힣]/);
    }
    change(select,1);
    panel.querySelector('[data-hop]').value = '2';
    panel.querySelector('[data-cause]').value = 'failed';
    panel.querySelector('button').click();
    assert.match(panel.querySelector('.lab-result').textContent,ko ? /정답.*1200 px/ : /Correct.*1200 px/);
    change(select,5);
    panel.querySelector('button').click();
    assert.equal(panel.querySelectorAll('.lab-card').length,3);
    assert.match(panel.textContent,/R8/);
    change(select,6);
    change(panel.querySelector('[name=tokens]'),0);
    assert.match(panel.textContent,ko ? /검토 도중 토큰/ : /Tokens ran out during review/);
    change(select,0);
    assert.ok($('#lab-panel input').checked);
    $('#close').click();
    assert.ok(!dialog.open);
  }
  $('#lab').click();
  assert.ok(!$('#lab-panel input').checked);
  assert.deepEqual(calls,['/examples/task-review.json']);
  assert.equal($('#world').innerHTML,before);
});
