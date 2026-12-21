import { manageDesign } from './manage.js';
import { icon } from './icons.js';
import { openClaw } from './openclaw.js';
import { agent, bounds, camera, clamp, edgePath, height, nodes, removeNode, route, suggestedPath, width, zoomAt } from './graph.js';

const $ = s => document.querySelector(s);
const canvas = $('#canvas'), panel = $('aside'), modal = $('dialog'), body = $('#body');
const esc = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const projects = '/api/projects';
const examples = {'task-review':'업무 리뷰','experiment-analysis':'실험 분석','parallel-review':'병렬 검토'};
const item = id => agent(d,id) ? d.agents[id] : d.channels[id];
const label = id => item(id)?.name || id;
const types = {agents:'에이전트', channels:'채널', groups:'그룹', resources:'리소스'};
const mode = {read:'읽기 전용',write:'읽기 및 쓰기',none:'접근 불가'};
const status = {succeeded:'성공',blocked:'차단',failed:'실패'};
const fields = {name:'이름',role:'역할',input:'입력',output:'예상 출력',model:'모델',account:'계정',recipient:'수신자',x:'X',y:'Y'};
let d, baseline, project, selection, view, drag, tab, pending, busy = false, dirty = false;
let undo = [], redo = [];
let messageTimer;

document.querySelectorAll('[data-icon]').forEach(el => {
  el.insertAdjacentHTML('afterbegin',icon(el.dataset.icon));
  if (!el.textContent) el.setAttribute('aria-label',el.title);
});

function message(msg, error = false) {
  clearTimeout(messageTimer);
  $('#error').hidden = $('#notice').hidden = true;
  const box = $(error ? '#error' : '#notice');
  (modal.open ? modal : document.body).append(box);
  box.textContent = msg;
  box.hidden = false;
  messageTimer = setTimeout(() => box.hidden = true, error ? 9000 : 3000);
}
function dialog(title, content) {
  $('#error').hidden = true;
  $('#title').textContent = title;
  body.innerHTML = content;
  body.scrollTop = 0;
  if (!modal.open) modal.showModal();
  body.querySelector('input,select,button')?.focus({preventScroll:true});
}
function close() {
  $('#error').hidden = true;
  modal.close();
}
$('#close').onclick = close;
modal.oncancel = e => { if (busy) e.preventDefault(); };
// Keep the launch secret out of HTTP URLs, project files, and project hashes.
if (location.hash.startsWith('#access=')) {
  window.sessionStorage.setItem('studioAccess', location.hash.slice(8));
  history.replaceState(null,'',location.pathname);
}
async function request(url, payload, method = 'POST') {
  const access = url.startsWith('/api/') && window.sessionStorage.getItem('studioAccess');
  const headers = access ? {Authorization:'Bearer '+access} : {};
  const res = await fetch(url,payload === undefined ? {headers} : {
    method, headers:{...headers,'Content-Type':'application/json'},
    body:typeof payload === 'string' ? payload : JSON.stringify(payload)
  });
  const data = await res.json();
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText),{status:res.status});
  return data;
}
async function action(fn) {
  if (busy) return;
  busy = true;
  document.body.classList.add('waiting');
  try { await fn(); }
  catch (e) {
    if (e.status === 409) conflict(e.message);
    else message(e.message,true);
  } finally {
    busy = false;
    document.body.classList.remove('waiting');
  }
}

function updateStatus() {
  dirty = JSON.stringify(d) !== baseline;
  $('#status').className = dirty ? 'dirty' : '';
  $('#status').innerHTML = dirty ? '저장 안 됨' : project ? icon('check')+'저장됨 · v'+project.version : '새 설계';
  $('#undo').disabled = !undo.length;
  $('#redo').disabled = !redo.length;
  $('#project-name').style.width = Math.max(70, Math.min(320, 22 + Array.from(d.name).reduce((n,c) => n+(c.charCodeAt(0)>127 ? 16 : 8.7),0)))+'px';
  document.title = (dirty ? '* ' : '')+(d.name || '새 설계')+' · Agent Studio';
}
function remember() {
  undo.push({design:JSON.stringify(d),selection});
  if (undo.length > 60) undo.shift();
  redo = [];
}
function change(fn) {
  remember();
  fn();
  tab = 'edit';
  render();
}
function restore(from,to) {
  if (!from.length) return;
  to.push({design:JSON.stringify(d),selection});
  const state = from.pop();
  d = JSON.parse(state.design);
  selection = state.selection;
  tab = 'edit';
  render();
}
$('#undo').onclick = () => restore(undo,redo);
$('#redo').onclick = () => restore(redo,undo);
function setProject(record) {
  project = record && {id:record.id,version:record.version};
  history.replaceState(null,'',location.pathname + (project ? '#'+encodeURIComponent(project.id) : ''));
}
function load(design,record) {
  showPanel(!mobile.matches);
  close();
  setProject(record);
  d = design;
  baseline = JSON.stringify(d);
  undo = [];
  redo = [];
  selection = Object.keys(nodes(d))[0] ?? null;
  tab = 'edit';
  render();
  fit();
}
function openProject(id) {
  return action(async () => {
    const p = await request(projects+'/'+encodeURIComponent(id));
    load(p.design,p);
  });
}
function discard() {
  return !dirty || confirm('저장하지 않은 변경 사항을 버리고 계속할까요?');
}
function library() {
  action(async () => {
    const list = (await request(projects)).projects;
    dialog('프로젝트 열기',`
      <div class="row"><button class="outline" id="new">${icon('plus')}새 프로젝트</button>
      <button class="outline" id="import">${icon('upload')}JSON 가져오기</button></div>
      <h3>예제</h3>
      ${Object.entries(examples).map(([key,name])=>`<button class="entry" data-example="${key}">${icon('grid')}${name}</button>`).join('')}
      <h3>저장된 프로젝트</h3>
      ${list.map(p=>`<button class="entry" data-project="${esc(p.id)}">${icon('folder')}${esc(p.name || '이름 없음')}<small>v${p.version} · ${esc(p.id.slice(0,8))}</small></button>`).join('') || '<p>저장된 프로젝트가 없습니다.</p>'}`);
    $('#new').onclick = () => {
      if (discard()) {
        load({name:'새 프로젝트',agents:{},channels:{},connections:[],resources:{},groups:{}});
        $('#project-name').select();
      }
    };
    $('#import').onclick = () => $('#import-file').click();
    body.querySelectorAll('[data-example]').forEach(el => el.onclick = () => {
      if (discard()) action(async () => load(await request('/examples/'+el.dataset.example+'.json')));
    });
    body.querySelectorAll('[data-project]').forEach(el => el.onclick = () => {
      if (discard()) openProject(el.dataset.project);
    });
  });
}
$('#open').onclick = $('#projects').onclick = library;
$('#import-file').onchange = e => {
  const file = e.target.files[0];
  e.target.value = '';
  if (!file || !discard()) return;
  action(async () => {
    const p = await request(projects,await file.text());
    load(p.design,p);
    message('새 프로젝트로 가져왔습니다.');
  });
};
async function save() {
  const p = project ? await request(projects+'/'+project.id,{version:project.version,design:d},'PUT') :
    await request(projects,d);
  setProject(p);
  baseline = JSON.stringify(p.design);
  updateStatus();
  message('프로젝트를 저장했습니다.');
}
$('#save').onclick = () => action(save);
function runtimeDialog(model) {
  openClaw({
    d, project, dirty, model, request, dialog, esc, discard, load, choices,
    assignModel(id, value, selected) {
      if (d.agents[id].model !== value) change(() => { d.agents[id].model = value; });
      runtimeDialog(selected);
    },
    saveProject: selected => action(async () => { await save(); runtimeDialog(selected); })
  });
}
$('#openclaw').onclick = () => runtimeDialog();
function download() {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([JSON.stringify(d,null,2)+'\n'],{type:'application/json'}));
  link.download = (d.name || 'design')+'.json';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
$('#download').onclick = download;
function conflict(detail) {
  dialog('저장 버전이 변경되었습니다',`<p id="conflict">${esc(detail)}</p><p>편집 내용은 유지됩니다. 최신 버전을 열면 현재 변경 내용이 사라집니다.</p>
    <div class="row"><button class="outline" id="copy">JSON 사본 다운로드</button>
    <button class="primary" id="reload">최신 버전 열기</button></div>`);
  $('#copy').onclick = download;
  $('#reload').onclick = () => openProject(project.id);
}
window.addEventListener('beforeunload',e => {
  if (dirty) { e.preventDefault(); e.returnValue = ''; }
});

function badge(id) {
  if (!agent(d,id)) return `<i class="badge amber">${icon('channel')}</i>`;
  const key = id.toLowerCase();
  const [color,shape] = key.includes('search') ? ['blue','search'] : key.includes('reviewer') ? ['green','review'] :
    key.includes('writ') ? ['violet','write'] : [['blue','bot'],['green','bot'],['violet','bot']][Object.keys(d.agents).indexOf(id)%3];
  return `<i class="badge ${color}">${icon(shape)}</i>`;
}
function drawNodes() {
  const entries = Object.entries(nodes(d));
  $('#empty').hidden = !!entries.length;
  $('#counts').innerHTML = `${icon('bot')}에이전트 ${Object.keys(d.agents).length} <b>·</b> 채널 ${Object.keys(d.channels).length} <b>·</b> 연결 ${d.connections.length}`;
  $('#nodes').innerHTML = entries.map(([id,n],i) => `
    <div class="card" data-node="${id}">
      <button class="node" aria-label="${esc(label(id))}" aria-pressed="${selection === id}">
        <span class="row">${badge(id)}<small>${agent(d,id) ? 'AGENT' : 'CHANNEL'} ${String(i+1).padStart(2,'0')}</small></span>
        <strong>${esc(label(id))}</strong>
        <span class="description">${esc((agent(d,id) ? n.role : n.account) || id)}</span>
      </button>
      <span class="port left"></span>
      <button class="port right" title="연결 추가" aria-label="${esc(label(id))}에서 연결 추가"></button>
    </div>`).join('');
  document.querySelectorAll('[data-node]').forEach(element => {
    const id = element.dataset.node;
    position(element,item(id));
    element.querySelector('.node').onclick = () => choose(id);
    element.querySelector('.right').onclick = () => edgeDialog(id);
  });
  drawEdges();
}
function position(element,n) {
  element.style.left = n.x+'px';
  element.style.top = n.y+'px';
}
function drawEdges() {
  const all = nodes(d);
  $('#edges g').innerHTML = d.connections.map(({source,target},i) => {
    const path = edgePath(all[source],all[target],all);
    return `<g data-edge="${i}" tabindex="0" role="button" aria-label="${source} → ${target}" aria-pressed="${selection === i}">
      <path d="${path}" class="hit"/><path d="${path}" marker-end="url(#arrow)"/></g>`;
  }).join('');
  document.querySelectorAll('[data-edge]').forEach(el => {
    el.onclick = () => choose(Number(el.dataset.edge));
    el.onkeydown = e => { if (e.key === 'Enter') el.onclick(); };
  });
  minimap();
}
function minimap() {
  if (!view) return;
  const all = nodes(d), b = bounds(all);
  const {x,y,z} = view;
  const mini = $('#minimap');
  mini.setAttribute('viewBox',`${b.x-90} ${b.y-180} ${b.w+180} ${b.h+360}`);
  mini.innerHTML = `<rect class="frame" x="${-x/z}" y="${-y/z}" width="${canvas.clientWidth/z}" height="${canvas.clientHeight/z}"/>` +
    Object.entries(all).map(([id,n])=>`<rect x="${n.x-width/2}" y="${n.y-height/2}" width="${width}" height="${height}" rx="16" fill="${selection===id?'#598bfb':'#b0c0db'}"/>`).join('');
}
$('#minimap').onclick = e => {
  const pt = new DOMPoint(e.clientX,e.clientY).matrixTransform($('#minimap').getScreenCTM().inverse());
  view.x = canvas.clientWidth/2 - pt.x*view.z;
  view.y = canvas.clientHeight/2 - pt.y*view.z;
  transform();
};
function transform() {
  const {x,y,z} = view;
  $('#world').style.transform = `translate(${x}px,${y}px) scale(${z})`;
  $('#percent').textContent = Math.round(z*100)+'%';
  canvas.style.backgroundPosition = x+'px '+y+'px';
  const size = z*20*Math.max(1,Math.ceil(.55/z));
  canvas.style.backgroundSize = size+'px '+size+'px';
  minimap();
}
function fit() {
  view = camera(nodes(d),canvas.clientWidth,canvas.clientHeight);
  transform();
}
function zoom(z,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
  view = zoomAt(view,x,y,Math.max(.001,Math.min(3,z)));
  transform();
}
$('#fit').onclick = fit;
$('#out').onclick = () => zoom(view.z/1.2);
$('#in').onclick = () => zoom(view.z*1.2);
$('#percent').onclick = () => zoom(1);
canvas.onwheel = e => {
  e.preventDefault();
  const rect = canvas.getBoundingClientRect();
  zoom(view.z*(e.deltaY>0 ? .9 : 1/.9),e.clientX-rect.left,e.clientY-rect.top);
};
function hand(on) {
  $('#pan').ariaPressed = String(on);
  $('#select').ariaPressed = String(!on);
  canvas.classList.toggle('pan',on);
}
$('#pan').onclick = () => hand(true);
$('#select').onclick = () => hand(false);
canvas.onpointerdown = e => {
  if (e.button !== 0 || e.target.closest('.toolbar,#toggle,#minimap,#empty,[data-edge]')) return;
  const card = e.target.closest('.card');
  const id = card?.dataset.node;
  const link = !!e.target.closest('.right');
  const pan = canvas.classList.contains('pan') || !card;
  drag = {id,link,pan,card,x:e.clientX,y:e.clientY,start:{...(pan ? view : item(id))}};
};
canvas.onpointermove = e => {
  if (!drag) return;
  const {id,link,pan,card,x,y,start} = drag;
  const dx = e.clientX-x, dy = e.clientY-y;
  if (!drag.moved && Math.hypot(dx,dy)<4) return;
  if (!drag.moved) {
    drag.moved = true;
    canvas.setPointerCapture(e.pointerId);
    if (!pan && !link) {
      choose(id,false);
      remember();
    }
  }
  if (pan) {
    view.x = start.x+dx;
    view.y = start.y+dy;
    transform();
  } else if (link) {
    const rect = canvas.getBoundingClientRect();
    $('#ghost')?.remove();
    $('#edges').insertAdjacentHTML('beforeend',`<path id="ghost" d="M${start.x+width/2},${start.y} L${(e.clientX-rect.left-view.x)/view.z},${(e.clientY-rect.top-view.y)/view.z}"/>`);
  } else {
    const n = item(id);
    n.x = clamp(Math.round(start.x+dx/view.z));
    n.y = clamp(Math.round(start.y+dy/view.z));
    position(card,n);
    if ($('#x')) { $('#x').value = n.x; $('#y').value = n.y; }
    drawEdges();
    updateStatus();
  }
};
canvas.onpointerup = e => {
  if (!drag) return;
  const {id,link,moved,pan} = drag;
  drag = null;
  $('#ghost')?.remove();
  if (link && moved && !pan) {
    const target = document.elementFromPoint(e.clientX,e.clientY)?.closest('.card')?.dataset.node;
    if (target) edgeDialog(id,target);
  }
};
canvas.onpointercancel = () => { drag = null; $('#ghost')?.remove(); };
new ResizeObserver(() => { if (d) fit(); }).observe(canvas);


const mobile = window.matchMedia?.('(max-width: 800px)') ?? {matches:false};
function showPanel(visible) {
  panel.hidden = !visible;
  panel.classList.toggle("collapsed",!visible);
  $('#toggle').setAttribute('aria-expanded',String(visible));
}
mobile.addEventListener?.('change',()=>showPanel(!mobile.matches));
$('#toggle').onclick = () => showPanel(panel.hidden);

function render() {
  bindField($('#project-name'),d,'name');
  drawNodes();
  inspect();
  updateStatus();
}

function choose(id, show = true) {
  selection = id;
  tab = 'edit';
  document.querySelectorAll('.node').forEach(button => {
    button.setAttribute('aria-pressed',String(button.closest('.card').dataset.node === id));
  });
  document.querySelectorAll('[data-edge]').forEach(edge => {
    edge.setAttribute('aria-pressed',String(Number(edge.dataset.edge) === id));
  });
  if (show) showPanel(true);
  inspect();
  minimap();
}

// One undo record per editing session. Keep the focused control in place for IME input.
function bindField(control, object, key) {
  const numeric = control.type === 'number';
  control.value = object[key] ?? '';
  control.oninput = () => {
    if (numeric && !control.validity.valid) return;
    const value = numeric ? control.valueAsNumber : control.value;
    if (value === object[key]) return;
    if (pending !== control) {
      remember();
      pending = control;
    }
    object[key] = value;
    if (object !== d && ['name','role','account','x','y'].includes(key)) {
      drawNodes();
      if (key === 'name') $('.identity strong').textContent = label(selection);
    }
    updateStatus();
  };
  control.onblur = () => {
    pending = null;
    if (numeric && !control.validity.valid) {
      control.value = object[key];
      message('좌표는 0부터 100000 사이의 숫자로 입력하세요.',true);
    }
  };
}

function field(key) {
  const numeric = key === 'x' || key === 'y';
  const area = ['role','input','output'].includes(key);
  return `<label>${fields[key]}${area
    ? `<textarea id="${key}" rows="${key==='role' ? 4 : 2}"></textarea>`
    : `<input id="${key}" ${numeric ? 'type="number" min="0" max="100000" step="any" required' : ''}>`}</label>`;
}

function inspect() {
  const edge = typeof selection === 'number';
  const isAgent = typeof selection === 'string' && agent(d,selection);
  panel.innerHTML = `<div class="panel-head row"><h2>${edge?'연결':isAgent?'에이전트':selection?'채널':'설계'} 속성</h2>
    <button id="hide" title="패널 닫기" aria-label="패널 닫기">${icon('x')}</button></div>
    ${selection !== null ? `<div class="tabs">
      <button id="edit" aria-selected="${tab === 'edit'}">기본 설정</button>
      <button id="access" aria-selected="${tab === 'access'}">${isAgent?'권한 및 경로':'경로 분석'}</button>
    </div>` : ''}
    <div class="panel-body"></div>`;
  $('#hide').onclick = () => showPanel(false);
  const box = $('.panel-body');
  if (selection === null) {
    box.innerHTML = '<p>에이전트나 채널을 추가하고 설정을 편집하세요.</p>';
    return;
  }
  $('#edit').onclick = () => { tab='edit'; inspect(); };
  $('#access').onclick = () => { tab='access'; inspect(); };
  const n = edge ? d.connections[selection] : item(selection);
  const identity = edge
    ? `<div class="identity row"><i class="badge blue">${icon('edge')}</i><div><strong>${esc(label(n.source))} → ${esc(label(n.target))}</strong><small>${n.source} → ${n.target}</small></div></div>`
    : `<div class="identity row">${badge(selection)}<div><strong>${esc(label(selection))}</strong><small>${selection}</small></div></div>`;
  box.innerHTML = identity;
  if (tab === 'access') {
    analyze(box,edge ? n.source : selection);
    return;
  }
  const keys = edge ? ['input','output'] : isAgent ? ['name','role','input','output','model'] : ['name','account'];
  if (edge && !agent(d,n.target)) keys.push('recipient');
  const links = d.connections.map(({source,target},i) => {
    if (source !== selection && target !== selection) return '';
    return `<button class="entry" data-link="${i}">${esc(label(source))} → ${esc(label(target))}</button>`;
  }).join('');
  box.insertAdjacentHTML('beforeend',`
    ${keys.map(field).join('')}
    ${edge ? '' : `<div class="row">${field('x')}${field('y')}</div><h3>연결</h3>${links}`}
    <button class="outline" id="link">${icon(edge?'edge':'plus')}${edge?'연결 변경':'연결 추가'}</button>
    <button class="danger" id="delete">${icon('trash')}${edge?'연결':isAgent?'에이전트':'채널'} 삭제</button>`);
  if (!edge) keys.push('x','y');
  keys.forEach(key => bindField($('#'+key),n,key));
  box.querySelectorAll('[data-link]').forEach(el => el.onclick = () => choose(Number(el.dataset.link)));
  $('#link').onclick = () => edge ? edgeDialog(n.source,n.target,selection) : edgeDialog(selection);
  $('#delete').onclick = removeSelected;
}

async function analyze(box,id) {
  box.insertAdjacentHTML('beforeend','<p>분석 중…</p>');
  try {
    const report = await request('/api/designs/analyze',d);
    if (!box.isConnected) return;
    box.lastElementChild.remove();
    if (agent(d,id)) {
      const permissions = Object.entries(report.resource_access[id]).map(([key,access]) =>
        `<div class="permission" data-resource="${key}" data-mode="${access.mode}">
          <strong>${esc(d.resources[key].name)}</strong><span>${mode[access.mode]}</span>
          <small>${key} · ${esc(access.source)}</small></div>`).join('');
      const groups = Object.values(d.groups).filter(g=>g.agents.includes(id)).map(g=>esc(g.name));
      box.insertAdjacentHTML('beforeend',`<h3>소속 그룹</h3><p>${groups.join(', ') || '없음'}</p>
        <h3>리소스 권한</h3>${permissions || '<p>등록된 리소스가 없습니다.</p>'}
        <p>설계에 따라 계산한 권한입니다. 실제 파일에는 접근하지 않습니다.</p>`);
    }
    const paths = agent(d,id) ? report.agent_reachability[id].map(label)
      : Object.values(report.channel_paths[id]).map(path=>path.map(label).join(' → '));
    box.insertAdjacentHTML('beforeend',`<h3>${esc(label(id))}에서 도달 가능</h3>
      ${paths.map(p=>`<p>${esc(p)}</p>`).join('') || '<p>도달 가능한 에이전트가 없습니다.</p>'}`);
  } catch (error) {
    if (box.isConnected) box.lastElementChild.textContent = error.message;
  }
}

function removeSelected() {
  if (selection === null) return;
  const index = selection;
  const edge = typeof index === 'number';
  if (!confirm(edge ? '연결을 삭제할까요?' : label(index)+' 및 관련 연결을 삭제할까요?')) return;
  change(() => {
    if (edge) d.connections.splice(index,1);
    else removeNode(d,index);
    selection = Object.keys(nodes(d))[0] ?? null;
  });
}

function choices(id, keys=Object.keys(nodes(d))) {
  return keys.map(k=>`<option value="${k}" ${k===id?'selected':''}>${esc(label(k))} (${k})</option>`).join('');
}
function endpoints(source,target) {
  return `<label>출발<select id="source">${choices(source)}</select></label>
    <label>도착<select id="target">${choices(target)}</select></label>`;
}
function nodeDialog(person) {
  const name = person?'에이전트':'채널';
  dialog(name+' 추가',`<form>
    <label>ID<input required id="node-id" maxlength="48" placeholder="${person?'operator':'telegram'}" autocomplete="off"></label>
    <p>영문 소문자 또는 숫자로 시작하고 하이픈${person?'과 밑줄':''}을 사용할 수 있습니다.</p>
    <label>이름<input id="node-name" placeholder="비워 두면 ID 사용"></label>
    <button id="create" class="primary">추가</button></form>`);
  $('form').onsubmit = e => {
    e.preventDefault();
    const id = $('#node-id').value.trim();
    if (!(person ? /^[a-z0-9][a-z0-9_-]{0,47}$/ : /^[a-z0-9][a-z0-9-]{0,47}$/).test(id))
      return message('ID 형식을 확인하세요.',true);
    if (Object.hasOwn(nodes(d),id) || Object.hasOwn(d.groups,id)) return message('이미 사용 중인 ID입니다.',true);
    const all = Object.values(nodes(d));
    const n = {name:$('#node-name').value.trim() || id,x:125,y:170};
    while (all.some(p=>Math.abs(p.x-n.x)<width+24 && Math.abs(p.y-n.y)<height+24)) {
      n.x += 250;
      if (n.x>625) { n.x = 125; n.y += 190; }
    }
    change(() => {
      if (person) d.agents[id] = {...n,role:'',input:'',output:'',skills:{},model:''};
      else d.channels[id] = {...n,account:''};
      selection = id;
    });
    close();
    hand(false);
    showPanel(true);
    fit();
  };
}
$('#first').onclick = $('#add-agent').onclick = () => nodeDialog(true);
$('#add-channel').onclick = () => nodeDialog(false);
function edgeDialog(source,target,index = -1) {
  const ids = Object.keys(nodes(d));
  if (ids.length < 2) return message('연결할 노드를 두 개 이상 추가하세요.',true);
  source ??= ids[0];
  target ??= ids.find(id=>!route(d,source,id)) || ids.find(id=>id!==source);
  const title = index < 0 ? '연결 추가' : '연결 변경';
  dialog(title,endpoints(source,target)+`<button class="primary" id="create">${title}</button>`);
  $('#create').onclick = () => {
    source = $('#source').value;
    target = $('#target').value;
    const error = route(d,source,target,index);
    if (error) return message(error,true);
    close();
    showPanel(true);
    change(() => {
      if (index < 0) {
        selection = d.connections.length;
        d.connections.push({source,target,input:'',output:''});
      } else {
        const edge = d.connections[index];
        Object.assign(edge,{source,target});
        if (agent(d,target)) delete edge.recipient;
      }
    });
  };
}
$('#add-edge').onclick = () => edgeDialog(typeof selection === 'string' ? selection : null);

$('#compare').onclick = () => action(async () => {
  const before = JSON.parse(baseline);
  const diff = await request('/api/designs/compare',{before,after:d});
  const rows = [];
  if (before.name !== d.name) rows.push('프로젝트 이름 변경');
  for (const [key,v] of Object.entries(diff.structure)) {
    v.added.forEach(id=>rows.push(types[key]+' 추가 · '+id));
    v.removed.forEach(id=>rows.push(types[key]+' 삭제 · '+id));
    v.modified.forEach(m=>rows.push(m.id+' · '+(fields[m.field] || m.field)+' 변경'));
  }
  const original = nodes(before);
  for (const [id,n] of Object.entries(nodes(d))) {
    if (Object.hasOwn(original,id) && (n.x!==original[id].x || n.y!==original[id].y))
      rows.push(id+' · 위치 변경');
  }
  for (const [key,title] of Object.entries({connections_added:'연결 추가',connections_removed:'연결 삭제',
    connection_data_changed:'연결 데이터 변경',newly_reachable:'도달 가능',no_longer_reachable:'도달 불가'})) {
    diff[key].forEach(e=>rows.push(title+' · '+e.source+' → '+e.target));
  }
  diff.resource_access_changed.forEach(r=>rows.push(r.agent+' · '+r.resource+' · '+mode[r.before.mode]+' → '+mode[r.after.mode]));
  dialog(project?'저장본과 비교 · v'+project.version:'처음 연 설계와 비교',
    rows.map(r=>`<p>${esc(r)}</p>`).join('') || '<p>변경된 항목이 없습니다.</p>');
});

function runDialog(path=suggestedPath(d), input='') {
  if (!Object.keys(d.agents).length) return message('에이전트를 먼저 추가하세요.',true);
  dialog('가상 실행',`<p>지정한 순서로 위임 가능 여부를 확인합니다. 실제 모델이나 채널을 호출하지 않습니다.</p>
    <h3>실행 경로</h3><div id="path"></div>
    <button class="outline" id="add-step">${icon('plus')}단계 추가</button>
    <label>가상 입력<textarea id="run-input" rows="3" placeholder="작업 내용를 입력하세요"></textarea></label>
    <button id="execute" class="primary">${icon('play')}${dirty || !project?'저장 후 ':''}실행</button>`);
  $('#run-input').value = input;
  function steps() {
    $('#path').innerHTML = path.map((id,i)=>`<div class="row step"><span>${i+1}</span>
      <select class="run-step" aria-label="${i+1}단계">${choices(id,i?Object.keys(d.agents):undefined)}</select>
      <button class="remove-step" aria-label="${i+1}단계 삭제" ${path.length===1?'disabled':''}>${icon('x')}</button></div>`).join('');
    document.querySelectorAll('.run-step').forEach((el,i)=>el.onchange=()=>path[i]=el.value);
    document.querySelectorAll('.remove-step').forEach((el,i)=>el.onclick=()=>{ path.splice(i,1); steps(); });
  }
  steps();
  $('#add-step').onclick = () => {
    path.push(d.connections.find(e=>e.source===path.at(-1) && agent(d,e.target))?.target || Object.keys(d.agents)[0]);
    steps();
  };
  $('#execute').onclick = () => action(async () => {
    const input = $('#run-input').value;
    if (!project || dirty) await save();
    result(await request(projects+'/'+project.id+'/runs',{version:project.version,path,input}));
  });
}
$('#run').onclick = () => runDialog();
function result(run) {
  dialog('가상 실행 결과',`<div id="result" data-status="${run.status}">
    <b>${status[run.status]} · v${run.version}</b>
    <p>${esc(run.path.join(' → '))}</p>
    ${run.error?`<p class="fail">${esc(run.error)}</p>`:''}
    <h3>가상 입력</h3><pre>${esc(run.input)}</pre>
    ${run.steps.map((s,i)=>`<article><strong>${i+1}. ${esc(s.agent)}</strong>
      <h4>입력</h4><pre>${esc(s.input)}</pre><h4>결과</h4><pre>${esc(s.output)}</pre></article>`).join('')}
    <button id="rerun" class="outline">현재 설계에서 다시 실행</button>
    </div>`);
  $('#rerun').onclick = () => {
    const current = nodes(d);
    if (!run.path.every(id=>Object.hasOwn(current,id) && agent(d,id)===agent(run.design,id)))
      return message('현재 설계에서 실행 경로의 노드가 삭제되었거나 종류가 변경되었습니다.',true);
    runDialog([...run.path],run.input);
  };
}
$('#history').onclick = () => action(async () => {
  const runs = project ? (await request(projects+'/'+project.id+'/runs')).runs : [];
  dialog('가상 실행 기록',runs.map(r=>`<button class="entry" data-run="${esc(r.id)}"><b>${status[r.status]}</b>
    ${esc(r.path.join(' → '))}<small>v${r.version}</small></button>`).join('') || '<p>이 프로젝트에 실행 기록이 없습니다.</p>');
  body.querySelectorAll('[data-run]').forEach(el=>el.onclick=()=>action(async()=>result(await request('/api/runs/'+el.dataset.run))));
});
$('#help').onclick = () => dialog('사용 안내',`<h3>캔버스</h3><p>노드를 끌어 이동하거나 속성의 X, Y를 편집하세요. 오른쪽 연결점을 클릭하거나 다른 노드로 끌어 연결합니다. 화살표를 선택하면 연결의 입출력을 편집할 수 있습니다.</p>
  <p>빈 공간을 끌어 화면을 이동하고 휠로 확대합니다. 미니맵을 클릭하면 해당 위치로 이동합니다.</p>
  <h3>단축키</h3><p>V 선택 · H 이동 · F 화면에 맞추기 · Delete 삭제</p><p>Ctrl + S 저장 · Ctrl + Z 실행 취소 · Ctrl + Shift + Z 다시 실행</p>
  <h3>프로젝트</h3><p>프로젝트 메뉴에서 JSON을 가져오면 새 저장본이 만들어집니다. 상단 다운로드 버튼으로 현재 편집본을 받으세요.</p>`);
document.onkeydown = e => {
  if (modal.open || busy || !d || e.isComposing || drag) return;
  const key = e.key.toLowerCase();
  if ((e.metaKey || e.ctrlKey) && ['s','z','y'].includes(key)) {
    e.preventDefault();
    if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    $(key==='s'?'#save':key==='y'||e.shiftKey?'#redo':'#undo').click();
  } else if (!e.target.matches('input,textarea,select') && !e.ctrlKey && !e.metaKey && !e.altKey) {
    const id = {v:'#select',h:'#pan',f:'#fit',delete:'#delete'}[key];
    if (id) $(id)?.click();
  }
};
action(async () => {
  const id = location.hash.slice(1);
  let loadError;
  if (id) {
    try {
      if (!/^[0-9a-f]{32}$/.test(id)) throw new Error('프로젝트 주소가 올바르지 않습니다.');
      const p = await request(projects+'/'+encodeURIComponent(id));
      load(p.design,p);
      return;
    } catch (e) { loadError = e.message; }
  }
  load(await request('/examples/task-review.json'));
  if (loadError) message(loadError+' 업무 리뷰 예제를 열었습니다.',true);
});


$('#manage').onclick = () => manageDesign({
  d, selection, esc, dialog, action, request, mode,
  apply(next) { change(() => { d = next; }); close(); message('변경을 적용했습니다. 프로젝트를 저장하세요.'); }
});
