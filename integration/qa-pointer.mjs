// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-pointer.mjs
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exercise);

async function exercise(lang) {
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const {window} = new JSDOM(readFileSync('frontend/index.html','utf8'), {url:'https://studio.invalid/?lang='+lang});
  for (const key of ['window','document','history','location','Event','HTMLElement','HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement'])
    globalThis[key] = window[key];
  const $ = s => document.querySelector(s);
  const all = s => [...document.querySelectorAll(s)];
  const canvas = $('#canvas');
  const errors = [];
  window.addEventListener('error', e => errors.push(e.message));
  globalThis.fetch = async path => {
    assert.equal(path,'/examples/task-review.json');
    return new Response(readFileSync('agent-designer/examples/task-review.json'));
  };
  globalThis.ResizeObserver = class { observe(){} };
  globalThis.confirm = () => true;
  $('dialog').close = function(){ this.open = false; };
  $('dialog').showModal = function(){ this.open = true; };
  Object.defineProperties(canvas,{clientWidth:{value:990},clientHeight:{value:768}});
  document.elementFromPoint = () => canvas;
  HTMLElement.prototype.setPointerCapture = () => {};
  // Bridge missing pointer event attributes in older jsdom versions.
  for (const type of ['pointerdown','pointermove','pointerup','pointercancel']) {
    // Some jsdom builds deliver a new event without MouseEvent expandos.
    // Carry the synthetic pointer ID through a native numeric field too.
    canvas.addEventListener(type, event=>{
      if (event.pointerId === undefined) Object.defineProperty(event,'pointerId',{value:event.detail});
      assert.equal(event.pointerId,event.detail);
    },true);
    if (!('on'+type in canvas)) canvas.addEventListener(type,e=>canvas['on'+type]?.(e));
  }
  await import('../frontend/app.js');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(document.documentElement.lang,lang);
  const ids = () => all('.card').map(c=>c.dataset.node);
  const selected = () => all('.node[aria-pressed=true]').map(b=>b.closest('.card').dataset.node);
  const edges = () => all('[data-edge]').map(e=>e.getAttribute('aria-label'));
  const points = () => all('.card').map(c=>[parseFloat(c.style.left),parseFloat(c.style.top)]);
  const original = ['search-planner','evidence-reviewer','review-writer'];
  const [a,b,c] = original;
  const node = id => $(`[data-node="${id}"] .node`);
  const click = (id,options={}) => node(id).dispatchEvent(new window.MouseEvent('click',{bubbles:true,...options}));
  function key(key,options={},target=document.body) {
    const event = new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...options});
    target.dispatchEvent(event);
    return event.defaultPrevented;
  }
  const ctrl = (k,opts={}) => assert.ok(key(k,{ctrlKey:true,...opts}),k);
  function pointer(type,x,y,target=canvas,pointerId=1,options={}) {
    const e = new window.MouseEvent('pointer'+type,{clientX:x,clientY:y,detail:pointerId,bubbles:true,cancelable:true,...options});
    Object.defineProperty(e,'pointerId',{value:pointerId});
    target.dispatchEvent(e);
    assert.deepEqual(errors,[]);
  }
  function passed(id) {
    assert.deepEqual(errors,[]);
    assert.ok($('#error').hidden,$('#error').textContent);
    console.log(lang,id,'PASS');
  }

  assert.deepEqual(ids(),original);
  const initial = points(), links = edges();
  assert.equal(links.length,2);
  click(a);
  click(b,{shiftKey:true});
  assert.deepEqual(selected(),[a,b]);
  click(a,{metaKey:true});
  assert.deepEqual(selected(),[b]);
  key('Escape');
  assert.deepEqual(selected(),[]);
  ctrl('a');
  assert.deepEqual(selected(),original);
  click(a);
  key('F2');
  assert.equal($('#name').selectionEnd,$('#name').value.length);
  $('#name').focus();
  for (const k of ['a','c','v','z']) assert.equal(key(k,{ctrlKey:true},$('#name')),false);
  assert.equal(key('Delete',{},$('#name')),false);
  $('#name').blur();
  assert.equal(key('Delete',{isComposing:true}),false);
  assert.deepEqual(ids(),original);
  passed('PTR01');

  click(b,{ctrlKey:true});
  assert.ok(key('ArrowRight',{shiftKey:true}));
  assert.deepEqual(points(),[[135,170],[385,170],initial[2]]);
  ctrl('z');
  assert.deepEqual(points(),initial);
  assert.deepEqual(selected(),[a,b]);
  ctrl('z',{shiftKey:true});
  assert.equal(points()[0][0],135);
  $('#undo').click();
  assert.deepEqual(points(),initial);
  passed('PTR02');

  ctrl(lang==='ko'?'ㅊ':'c',{code:'KeyC'});
  assert.ok(document.body.textContent.includes(lang==='ko'?'카드를 복사했습니다':'Cards copied'));
  ctrl('v',{repeat:true});
  assert.deepEqual(ids(),original);
  ctrl(lang==='ko'?'ㅍ':'v',{code:'KeyV'});
  assert.equal(ids().length,5);
  assert.equal(selected().length,2);
  assert.deepEqual(edges(),[...links,selected().join(' → ')]);
  assert.ok($('#redo').disabled);
  ctrl('z');
  click(b);
  ctrl('x');
  assert.deepEqual(ids(),[a,c]);
  assert.deepEqual(edges(),[]);
  ctrl('v');
  assert.deepEqual(ids(),original);
  assert.deepEqual(edges(),links);
  assert.deepEqual(selected(),[b]);
  ctrl('z');
  assert.deepEqual(ids(),[a,c]);
  ctrl('z');
  assert.deepEqual(edges(),links);
  passed('PTR03');

  click(c);
  all('.card').forEach((el,i)=>el.getBoundingClientRect=()=>({left:100+200*i,right:200+200*i,top:100,bottom:200}));
  pointer('down',220,220,canvas,1,{shiftKey:true});
  pointer('move',80,80);
  assert.deepEqual(selected(),[a,c]);
  pointer('up',80,80);
  assert.equal($('#marquee'),null);
  assert.deepEqual(selected(),[a,c]);
  pointer('down',100,100,node(a));
  pointer('move',102,101);
  assert.deepEqual(points(),initial);
  pointer('move',140,130);
  const preview = points();
  assert.ok(preview[0][0]>initial[0][0]);
  assert.deepEqual(preview[1],initial[1]);
  assert.equal(preview[2][0]-preview[0][0],500);
  key('Escape');
  pointer('up',140,130);
  assert.deepEqual(points(),initial);
  assert.ok($('#undo').disabled);
  passed('PTR04');

  pointer('down',100,100,node(a));
  pointer('move',140,130);
  pointer('cancel',140,130);
  assert.deepEqual(points(),initial);
  pointer('down',100,100,node(a));
  pointer('move',140,130);
  pointer('up',140,130);
  assert.deepEqual(points(),preview);
  ctrl('z');
  assert.deepEqual(points(),initial);
  assert.ok($('#undo').disabled);
  ctrl('y');
  assert.deepEqual(points(),preview);
  ctrl('z');
  passed('PTR05');

  globalThis.confirm = () => false;
  assert.ok(key('Delete'));
  assert.deepEqual(ids(),original);
  assert.ok($('#undo').disabled);
  globalThis.confirm = () => true;
  assert.ok(key('Backspace'));
  assert.deepEqual(ids(),[b]);
  assert.deepEqual(edges(),[]);
  ctrl('z');
  assert.deepEqual(selected(),[a,c]);
  assert.deepEqual(edges(),links);
  passed('PTR07');

  pointer('down',100,100,node(a));
  pointer('move',140,130);
  pointer('down',400,400,canvas,2);
  pointer('cancel',400,400,canvas,2);
  pointer('up',140,130);
  assert.deepEqual(points(),preview,lang+' PTR06 cancelling a second pointer must preserve the primary drag');
  ctrl('z');
  assert.deepEqual(points(),initial);
  ctrl('y');
  assert.deepEqual(points(),preview);
  passed('PTR06');
  window.close();
}
