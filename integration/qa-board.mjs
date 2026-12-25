// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-board.mjs
import {createRequire} from 'node:module';
import {strict as assert} from 'node:assert';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exercise);

async function exercise(lang) {
  const {JSDOM} = createRequire(import.meta.url)('jsdom');
  globalThis.window = new JSDOM('<main></main>',{url:'https://studio.invalid/?lang='+lang}).window;
  globalThis.document = window.document;
  const {teamBoard} = await import('../frontend/board.js');
  const $ = s => document.querySelector(s);
  const posts = [], errors = [], events = [];
  let pending, failRead = false, failPost = false;
  async function click(s) {
    pending = null;
    $(s).click();
    assert.ok(pending, s);
    await pending;
  }
  await teamBoard({
    project:{id:'demo',version:1}, d:{agents:{editor:{name:'Editor'}}},
    dialog:(_,html)=>{$('main').innerHTML=html;},
    esc:value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;'),
    action:fn=>{pending=fn().catch(e=>errors.push(e.message));},
    request:async (path,body)=>{
      if (body) {
        assert.equal(path,'/api/projects/demo/board/1');
        posts.push(body);
        if (failPost) throw Error('post failed');
        if (!body.body.trim()) throw Error('empty note');
        events.push({...body,seq:posts.length,created:'12:00'});
        return {};
      }
      if (failRead) throw Error('read failed');
      return {events:events.slice(Number(path.split('/').pop())),cursor:events.length,jobs:[]};
    }
  });
  function type(text) {
    $('#board-draft').value=text;
    $('#board-draft').dispatchEvent(new window.Event('input'));
  }
  type('memo 메모');
  await click('#board-refresh');
  assert.equal($('#board-draft').value,'memo 메모');
  console.log(lang,'B1 refresh preserves unsent text');
  failRead=true;
  await click('#board-form button');
  assert.deepEqual(errors,['read failed']);
  assert.equal(posts.length,1);
  const status = '#team-board [role=status]';
  assert.match($(status).textContent, lang==='ko' ? /게시했습니다.*새로고침/ : /Posted.*Refresh/);
  assert.equal($('#board-draft').value,'');
  const stillOffered = $('#board-draft').value && !$('#board-form button').disabled;
  failRead=false;
  if (stillOffered) await click('#board-form button');
  else await click('#board-refresh');
  assert.equal(posts.length,1,'B2 retry must not submit a second request: '+JSON.stringify(posts));
  assert.equal($(status),null);
  assert.equal($('#team-board article p').textContent,'memo 메모');
  type('another note');
  failRead = true;
  await click('#board-form button');
  assert.ok($(status));
  type('retry me');
  failPost = true;
  await click('#board-form button');
  assert.equal(errors.at(-1),'post failed');
  assert.equal($(status),null);
  assert.equal($('#board-draft').value,'retry me');
  console.log(lang,'B2 accepted message, refresh and later failed post passed');
  window.close();
}
