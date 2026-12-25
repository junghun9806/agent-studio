// Start a fresh module graph so every editor reads the Korean locale at import.
import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
const {JSDOM} = createRequire(import.meta.url)('jsdom');
const {window} = new JSDOM('<aside></aside><main></main>', {url:'http://localhost/?lang=ko'});
globalThis.window = window;
globalThis.document = window.document;
const {mountRouting, routingHistory} = await import('./routing.js');
const {mountOverlay} = await import('./handoffs.js');
const {teamHistory,policyDialog} = await import('./automation.js');
const {checkParent} = await import('./organization.js');
const example = name => JSON.parse(readFileSync('agent-designer/examples/ko/'+name+'.json'));
const box = document.querySelector('aside');
const esc = value => String(value).replaceAll('&','&amp;').replaceAll('<','&lt;');
mountOverlay({box, id:'analysis', d:example('research-handoffs'), esc});
assert.match(box.textContent,/진입 에이전트/);
assert.match(box.textContent,/허용 입력/);
mountRouting({box, kind:'agent', id:'analyst', d:example('chart-comparison'), esc});
assert.match(box.textContent,/차트 작업 경로 비교/);
assert.match(routingHistory({steps:[{agent:'analyst',plan:{kind:'skill',skill:'chart'}}]},esc),/알 수 없음/);
assert.match(teamHistory({events:[{action:'register',agent:'auto-reviewer'}]},esc),/예산 영향/);
assert.throws(()=>checkParent({sub:{parent:'root'}},'root','sub'),/이동할 수 없습니다/);
const policy = {enabled:true,paused:false,persistent:false,managers:['dev'],roles:['assistant'],
  limits:{concurrent:1,registrations:2,depth:2,tokens:500,seconds:60},
  criteria:{demand:2,quality:80,cost:1000,inactivity:2}};
let pending, error;
await policyDialog({
  project:{id:'demo',version:1},d:{agents:{dev:{}}},esc,
  dialog:(_,html)=>box.innerHTML=html, action:fn=>pending=fn(), message:text=>error=text,
  async request(_,data) {
    if (data?.version===2) throw Object.assign(new Error('정책이 변경되었습니다.'),{status:409});
    return {version:data?2:1,project_version:1,policy:data?.policy ?? policy,members:{},history:[]};
  }
});
const pause = box.querySelector('#team-pause');
const status = box.querySelector('#team-status');
const tokens = box.querySelector('[name=tokens]');
tokens.value = '300';
pause.focus();
pause.click();
await pending;
assert.equal(status.getAttribute('role'),'status');
assert.match(status.textContent,/일시 중지됨/);
assert.equal(document.activeElement,pause);
assert.equal(pause.textContent,'재개');
assert.match(box.querySelector('#team-draft').textContent,/저장하지 않은/);
pause.click();
await pending;
assert.equal(tokens.value,'300');
assert.equal(error,'정책이 변경되었습니다.');
assert.match(status.textContent,/재개 여부를 확인하지 못했습니다/);
assert.equal(document.activeElement.textContent,'상태 새로고침');
window.close();
