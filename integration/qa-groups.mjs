// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-groups.mjs
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exercise);

async function exercise(lang) {
  const ko = lang === 'ko';
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const {window} = new JSDOM(readFileSync('frontend/index.html','utf8'), {url:'https://offline.invalid/?lang='+lang});
  for (const key of ['window','document','history','location','Event','HTMLElement','HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement'])
    globalThis[key] = window[key];
  const get = selector => {
    const el = document.querySelector(selector);
    assert.ok(el, lang+' '+selector);
    return el;
  };
  const tick = () => new Promise(resolve=>setImmediate(resolve));
  const dialog = get('dialog');
  dialog.close = () => { dialog.open = false; };
  dialog.showModal = () => { dialog.open = true; };
  Object.defineProperties(get('#canvas'), {clientWidth:{value:990},clientHeight:{value:768}});
  globalThis.ResizeObserver = class { observe(){} };
  let accept = false;
  const prompts = [];
  globalThis.confirm = text => { prompts.push(text); return accept; };
  const design = JSON.parse(readFileSync('agent-designer/examples/task-review.json','utf8'));
  const planner = 'search-planner', reviewer = 'evidence-reviewer', writer = 'review-writer';
  design.groups = {
    root:{name:'Research',parent:'',agents:[],x:10,y:10},
    team:{name:'Review',parent:'root',agents:[],x:35,y:35},
    leaf:{name:'Evidence',parent:'team',agents:[reviewer,writer],membership_only:[writer],x:60,y:60},
    other:{name:'Planning',parent:'',agents:[planner],x:700,y:10}
  };
  design.resources = {vault:{name:'Archive',type:'private',owner:'root',default_access:'write',readers:[]}};
  let compared;
  // Mirror the two stateless service handlers. No database or network transport.
  globalThis.fetch = async (url,options) => {
    if (url === '/examples/task-review.json') return Response.json(design);
    assert.ok(['/api/designs/analyze','/api/designs/compare'].includes(url),url);
    assert.equal(options.method,'POST');
    assert.equal(options.headers['X-Studio-Language'],lang);
    if (url.endsWith('/compare')) compared = JSON.parse(options.body);
    return new Response(execFileSync('python3',['-B','-c',`
import sys, json
from backend import designer as api
from backend.i18n import language
language.set(sys.argv[2])
d = api.parse(sys.argv[3].encode())
result = (api.analyze(api.validate(d)) if sys.argv[1].endswith('/analyze')
          else api.compare(api.validate(d['before']), api.validate(d['after'])))
print(json.dumps(result))
`,url,lang,options.body],{stdio:['ignore','pipe','inherit'],timeout:10000}));
  };
  async function click(selector, expectedError) {
    const el = get(selector);
    assert.ok(!el.disabled && !el.closest('[hidden]'), selector);
    el.click();
    await tick();
    const error = get('#error');
    assert.equal(error.hidden,!expectedError,selector+' '+error.textContent);
    if (expectedError) assert.match(error.textContent,expectedError);
  }
  function select(selector,value) {
    const el = get(selector);
    el.value = value;
    assert.equal(el.value,value,selector);
    el.dispatchEvent(new Event('change',{bubbles:true}));
  }
  async function access(id,mode) {
    await click('[data-nav-agent="'+id+'"]');
    await click('#access');
    assert.equal(get('[data-resource="vault"]').dataset.mode,mode,id);
  }
  async function changes() {
    compared = null;
    await click('#compare');
    assert.deepEqual(compared.before,design);
    assert.deepEqual(compared.after.connections,design.connections);
    const rows = [...document.querySelectorAll('#body p')].map(p=>p.textContent);
    await click('#close');
    return rows;
  }
  await import('../frontend/app.js');
  await tick();
  assert.equal(document.documentElement.lang,lang);
  await access(reviewer,'write');
  await access(writer,'none');
  await access(planner,'none');
  await click('[data-canvas-group="root"]');
  assert.equal(get('#team-routes').textContent,(ko?'팀 내부 연결':'Internal routes')+' · 1');
  await click('#team-routes');
  assert.deepEqual([...document.querySelectorAll('[data-route-index]')].map(b=>b.dataset.routeIndex),['1']);
  await click('[data-route-index="1"]');
  assert.equal(get('.identity small').textContent,reviewer+' → '+writer);
  await click('#routes');
  assert.equal(get('#title').textContent,ko?'연결 경로':'Routes');
  assert.equal(document.querySelectorAll('[data-route-index]').length,2);
  await click('[data-route-index="0"]');
  assert.equal(get('.identity small').textContent,planner+' → '+reviewer);
  console.log(lang,'GR01 inherited access and GR02 nested routes passed');

  await click('#manage');
  await click('[data-item="root"]');
  select('#parent','leaf');
  await click('#apply-item',/leaf → team → root/);
  assert.equal(prompts.length,0);
  await click('#back');
  await click('[data-item="team"]');
  select('#inherit','no');
  await click('#apply-item');
  assert.equal(dialog.open,true);
  assert.equal(prompts.length,1);
  assert.match(prompts[0],ko?/리소스 권한 변경/:/Resource access changes/);
  assert.match(prompts[0],/evidence-reviewer · vault · write → none/);
  assert.ok(!prompts[0].includes(writer+' · vault'));
  await click('#close');
  assert.deepEqual(await changes(),[ko?'변경된 항목이 없습니다.':'No changes.']);
  await access(reviewer,'write');
  console.log(lang,'GR03 cycle rejection and GR04 preview cancellation passed');

  accept = true;
  await click('#manage');
  await click('[data-item="team"]');
  select('#inherit','no');
  await click('#apply-item');
  assert.equal(prompts[1],prompts[0]);
  assert.equal(dialog.open,false);
  await access(reviewer,'none');
  const rows = await changes();
  assert.equal(compared.after.groups.team.inherit_access,false);
  assert.ok(rows.includes(reviewer+' · vault · '+(ko?'읽기 및 쓰기 → 접근 불가':'Read and write → No access')),rows.join('\n'));
  await click('#undo');
  await access(reviewer,'write');
  await click('#redo');
  await access(reviewer,'none');
  await click('#undo');
  console.log(lang,'GR05 applied access, compare and history passed');

  await click('#manage');
  await click('#move-member');
  select('#move-agent',reviewer);
  assert.equal(get('#move-from').value,'leaf');
  select('#move-to','other');
  assert.equal(get('#move-access').value,'only');
  await click('#preview-move');
  assert.match(prompts[2],/evidence-reviewer · vault · write → none/);
  await changes();
  assert.deepEqual(compared.after.groups.leaf.agents,[writer]);
  assert.deepEqual(compared.after.groups.other.membership_only,[reviewer]);
  await access(reviewer,'none');
  await click('#undo');
  await access(reviewer,'write');
  console.log(lang,'GR06 membership-only move passed');
  window.close();
  assert.ok(rows.some(row=>row.includes(ko?'상위 권한 상속':'Inherit parent access')), lang+' GR07 Changes field label: '+rows.join('\n'));
}
