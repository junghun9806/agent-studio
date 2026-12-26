import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {claims, linkStatements} from './claims.js';

const {JSDOM} = createRequire(import.meta.url)('jsdom');
const items = [
  {id:'a',kind:'source',text:'<img src=x>',locator:'<script>',seq:1,refs:[]},
  {id:'b',kind:'calculation',text:'Total',refs:[{id:'a',relation:'derived'}]},
  {id:'c',kind:'claim',text:'Conclusion',refs:[{id:'b',relation:'supports'},{id:'a',relation:'contradicts'}]}
];
async function mount(request, ko = false) {
  const root = new JSDOM('<div></div>').window.document.querySelector('div');
  const ctx = {record:{kind:'job',id:'a b',events:[{seq:1}]},cursor:0,seek:n=>ctx.cursor=n,
    tr:(en,label)=>ko ? label : en, esc:value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),
    request};
  await claims(root,ctx);
  return {root,ctx,$:selector=>root.querySelector(selector)};
}
const tick = () => new Promise(resolve => setImmediate(resolve));

test('browse evidence and downstream impact, escape text and seek original event',async () => {
  const {$,ctx} = await mount(async () => ({enabled:true,claims:items}));
  assert.equal($('[data-claim-select]').value,'c');
  assert.ok($('[data-relation=supports]'));
  assert.ok($('[data-relation=derived]'));
  $('[data-relation=contradicts]').click();
  assert.ok($('[data-claim-tree=impact] ul ul [data-claim-node=c]'));
  assert.equal($('img,script'),null);
  $('[data-claim-seek]').click();
  assert.equal(ctx.cursor,1);
});

test('draft survives detachment and failed save, then submits exact fields',async () => {
  let payload, fail = true;
  const {root,$,ctx} = await mount(async (url,body) => {
    assert.equal(url,'/api/claims/job/a%20b');
    if (!body) return {enabled:true,claims:items};
    payload = body;
    if (fail) throw Error();
    return {enabled:true,claims:[...items,body]};
  });
  $('[data-claim-add]').click();
  $('[name=text]').value = ' New ';
  $('[name=kind]').value = 'inference';
  $('[name=locator]').value = 'B2';
  $('[name=seq]').value = '1';
  $('[data-claim-ref=a]').value = 'supports';
  root.replaceChildren();
  claims(root,{...ctx,cursor:1});
  $('[data-claim-save]').click();
  await tick();
  assert.ok($('[role=alert]').textContent);
  assert.equal($('[name=text]').value,' New ');
  fail = false;
  $('[data-claim-save]').click();
  await tick();
  assert.deepEqual(payload,{id:$('[data-claim-select]').value,kind:'inference',text:'New',seq:1,locator:'B2',
    refs:[{id:'a',relation:'supports'}]});
});

test('disabled run and unsupported statements',async () => {
  const off = await mount(async () => ({enabled:false,claims:[]}),true);
  assert.match(off.root.textContent,/꺼져/);
  assert.equal(off.$('[data-claim-add]'),null);
  const {$} = await mount(async () => ({enabled:true,claims:[{...items[2],refs:[{id:'d',relation:'supports'}]}]}));
  assert.match($('.ex-claim-gap').textContent,/No supporting evidence/);
  assert.match($('[data-claim-tree=evidence]').textContent,/Missing reference/);
});

test('only unique agent statements get links, preserving literal text', () => {
  const pre = new JSDOM('<pre></pre>').window.document.querySelector('pre');
  const item = {origin:'agent',agent:'writer',kind:'claim',id:'x',text:'<a>'};
  for (const output of ['<a> <a>', 'different']) {
    pre.textContent = output;
    linkStatements(pre,[item],'writer',()=>{});
    assert.equal(pre.childElementCount,0);
  }
  pre.textContent = 'Note <a>';
  linkStatements(pre,[item,{...item,id:'y'}],'writer',()=>{});
  assert.equal(pre.childElementCount,0);
  let opened;
  linkStatements(pre,[item],'writer',id => opened=id);
  pre.querySelector('button').click();
  assert.equal(opened,'x');
  assert.equal(pre.textContent,'Note <a>');
  assert.equal(pre.querySelector('a'),null);
});

test('impact follows references forward and excludes unrelated branches',async () => {
  const {$} = await mount(async()=>({enabled:true,claims:items}));
  $('[data-mode=river]').click();
  $('[data-pick=b]').click();
  $('[data-impact]').click();
  assert.ok(!$('[data-pick=a]'));
  assert.ok($('[data-pick=b]'));
  assert.ok($('[data-pick=c]'));
  $('[data-mode=document]').click();
  $('[data-paste]').click();
  $('[data-local] textarea').value = 'Conclusion Conclusion';
  $('[data-apply]').click();
  assert.ok(!$('.cv-prose button'));
  assert.ok($('.cv-paper [data-pick=c]'));
});

test('shared team and nested agent entries each appear once',async () => {
  const rows = items.map((i,n)=>({...i,origin:'agent',agent:n?'w':'s',seq:n+1}));
  const {root,ctx,$} = await mount(async()=>({enabled:true,claims:rows}));
  ctx.record.team = {agents:['s','w'],groups:[
    {id:'org',agents:[]},{id:'a',parent:'org',agents:['s','w']},{id:'b',agents:['s']}
  ]};
  ctx.record.events = rows.map(i=>({seq:i.seq,type:'step',agent:i.agent}));
  $('[data-mode=hierarchy]').click();
  assert.match($('.cv-tree').textContent,/Shared · org \/ a \+ b/);
  assert.equal(root.querySelectorAll('.cv-tree [data-pick]').length,3);
  assert.ok($('.cv-tree details details details [data-pick=c]'));
});
