import { openLab } from './lab/index.js';
import { openExecution, traceOption } from './execution/shell.js';
import { setupNavigation } from './navigation.js';
import { drawRoutes } from './canvasRoutes.js';
import { removalPreview, membershipPreview } from './organization.js';
import { mountOverlay, showRun, decorateTeams, clearRun, addTeamSteps } from './handoffs.js';
import { bindRoutingClose, mountRouting, routingHistory, mountPlan } from './routing.js';
import { policyDialog, teamHistory, teamCanvas } from './automation.js';
import { teamBoard } from './board.js';
import { t, language, setupLanguage } from './i18n.js';
import { manageDesign } from './manage.js';
import { icon } from './icons.js';
import { openClaw } from './openclaw.js';
import { copyCards, pasteCards, agent, bounds, camera, clampZoom, focusCamera, clamp, canvasProjection, groupDiagnostics, height, nodes, removeNode, reveal, revealBounds, route, searchOccurrences, sidebarTree, suggestedPath, width, zoomAt } from './graph.js';

const $ = s => document.querySelector(s);
setupLanguage(discard);
const routesTitle = language === 'ko' ? '연결 경로' : 'Routes';
$('#routes').textContent = routesTitle;
$('#automation').textContent = language === 'ko' ? '자동화' : 'Automation';
setupNavigation();
const canvas = $('#canvas'), panel = $('aside'), modal = $('dialog'), body = $('#body');
const esc = s => String(s ?? '').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
const projects = '/api/projects';
const examples = {'task-review':t("Task review"),'experiment-analysis':t("Experiment analysis"),'parallel-review':t("Parallel review"),'nested-teams':t("Nested teams"),
  'research-handoffs':language === 'ko' ? '연구팀 업무 인계' : 'Research handoffs',
  'chart-comparison':language === 'ko' ? '차트 비교' : 'Chart comparison'};
const item = id => agent(d,id) ? d.agents[id] : d.channels[id];
const label = id => item(id)?.name || id;
const types = {agents:t("Agent"), channels:t("Channel"), groups:t("Group"), resources:t("Resource")};
const mode = {read:t("Read only"),write:t("Read and write"),none:t("No access")};
const status = {succeeded:t("Succeeded"),blocked:t("Blocked"),failed:t("Failed")};
const fields = {name:t("Name"),role:t("Role"),input:t("Input"),output:t("Expected output"),model:t("Model"),account:t("Account"),recipient:t("Recipient"),inherit_access:t("Inherit parent access"),x:'X',y:'Y'};
let d, baseline, project, selection, view, drag, tab, pending, busy = false, dirty = false;
let undo = [], redo = [], clipboard;
let multi = new Set();
const isSelected = id => selection===id || multi.has(id);
const selectedIds = () => multi.size ? [...multi] : typeof selection==='string' ? [selection] : [];
const isGroupSelection = () => selection?.kind === 'group';
function chooseMany(ids) {
  const unique = [...new Set(ids)];
  choose(unique.length===1 ? unique[0] : null,false,unique.length>1 ? unique : []);
}
function clickNode(e,id) {
  if (canvas.classList.contains('pan')) return;
  if (!(e.shiftKey || e.ctrlKey || e.metaKey)) return choose(id);
  const ids = new Set(selectedIds());
  if (ids.has(id)) ids.delete(id); else ids.add(id);
  chooseMany(ids);
}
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
function dialog(title, content, description) {
  if (description) modal.setAttribute('aria-describedby',description);
  else modal.removeAttribute('aria-describedby');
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
bindRoutingClose(modal,$('#close'),close,()=>busy);
// Keep the launch secret out of HTTP URLs, project files, and project hashes.
if (location.hash.startsWith('#access=')) {
  window.sessionStorage.setItem('studioAccess', location.hash.slice(8));
  history.replaceState(null,'',location.pathname);
}
async function request(url, payload, method = 'POST') {
  const access = url.startsWith('/api/') && window.sessionStorage.getItem('studioAccess');
  const headers = access ? {Authorization:'Bearer '+access} : {};
  headers["X-Studio-Language"] = language;
  const res = await fetch(url,payload === undefined ? {headers} : {
    method, headers:{...headers,'Content-Type':'application/json'},
    body:typeof payload === 'string' ? payload : JSON.stringify(payload)
  });
  const data = await res.json();
  if (!res.ok) throw Object.assign(new Error(data.error || res.statusText),{status:res.status});
  return data;
}
async function action(fn, recover) {
  if (busy) return;
  busy = true;
  document.body.classList.add('waiting');
  try { await fn(); }
  catch (e) {
    if (e.status === 409) conflict(e.message,recover);
    else message(e.message,true);
  } finally {
    busy = false;
    document.body.classList.remove('waiting');
  }
}

function updateStatus() {
  dirty = JSON.stringify(d) !== baseline;
  $('#status').className = dirty ? 'dirty' : '';
  const state = dirty ? t("Unsaved") : project ? t("Saved · v")+project.version : t("New design");
  if ($('#status').textContent !== state) $('#status').innerHTML = (!dirty && project ? icon('check') : '') + state;
  $('#undo').disabled = !undo.length;
  $('#redo').disabled = !redo.length;
  $('#project-name').style.width = Math.max(70, Math.min(320, 22 + Array.from(d.name).reduce((n,c) => n+(c.charCodeAt(0)>127 ? 16 : 8.7),0)))+'px';
  document.title = (dirty ? '* ' : '')+(d.name || t("New design"))+' · Agent Studio';
}
function remember() {
  undo.push({design:JSON.stringify(d),selection,multi:[...multi]});
  if (undo.length > 60) undo.shift();
  redo = [];
}
function change(fn) {
  remember();
  fn();
  if (selection!==null) multi.clear();
  tab = 'edit';
  render();
}
function restore(from,to) {
  if (!from.length) return;
  to.push({design:JSON.stringify(d),selection,multi:[...multi]});
  const state = from.pop();
  d = JSON.parse(state.design);
  selection = state.selection;
  multi = new Set(state.multi);
  tab = 'edit';
  render();
}
$('#undo').onclick = () => restore(undo,redo);
$('#redo').onclick = () => restore(redo,undo);
function setProject(record) {
  project = record && {id:record.id,version:record.version};
  teamCanvas(project,esc,()=>$('#automation').click());
  history.replaceState(null,'',location.pathname + (project ? '#'+encodeURIComponent(project.id) : ''));
}
function load(design,record) {
  // A project switch invalidates view-only frames before the panel can resize.
  focusedGroupId = null;
  focusFrames = [];
  showPanel(!mobile.matches);
  close();
  clearRun();
  setProject(record);
  d = design;
  baseline = JSON.stringify(d);
  undo = [];
  redo = [];
  clipboard = null;
  multi.clear();
  collapsedGroups.clear();
  canvasCollapsedDepartments.clear();
  $('#focus-overview').hidden = true;
  renderFocusTrail();
  $('#tree-search').value = '';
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
  return !dirty || confirm(t("Discard unsaved changes and continue?"));
}
function library() {
  action(async () => {
    const list = (await request(projects)).projects;
    dialog(t("Open project"),`
      <div class="row"><button class="outline" id="new">${icon('plus')}${t("New project")}</button>
      <button class="outline" id="import">${icon('upload')}${t("Import JSON")}</button></div>
      <h3>${t("Examples")}</h3>
      ${Object.entries(examples).map(([key,name])=>`<button class="entry" data-example="${esc(key)}">${icon('grid')}${esc(name)}</button>`).join('')}
      <h3>${t("Saved projects")}</h3>
      ${list.map(p=>`<button class="entry" data-project="${esc(p.id)}">${icon('folder')}${esc(p.name || t("Untitled"))}<small>v${p.version} · ${esc(p.id.slice(0,8))}</small></button>`).join('') || t("<p>No saved projects.</p>")}`);
    $('#new').onclick = () => {
      if (discard()) {
        load({name:t("New project"),agents:{},channels:{},connections:[],resources:{},groups:{}});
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
    message(t("Imported as a new project."));
  });
};
async function save() {
  // Inputs update the design synchronously. Start a fresh undo group without blurring.
  pending = null;
  const p = project ? await request(projects+'/'+project.id,{version:project.version,design:d},'PUT') :
    await request(projects,d);
  setProject(p);
  baseline = JSON.stringify(p.design);
  updateStatus();
  message(t("Project saved."));
}
$('#save').onmousedown = e => {
  if (e.button === 0 && document.activeElement?.matches('aside textarea,aside input,#project-name')) e.preventDefault();
};
$('#save').onclick = () => action(save);
function runtimeDialog(model,jobId) {
  openClaw({
    d, project, dirty, model, request, dialog, esc, discard, load, choices,
    close, jobId, reopen:id=>runtimeDialog(undefined,id),
    render() {
      // Refresh only organization surfaces. Reopening an agent's access tab
      // would request a new design analysis and replace its controls.
      drawNodes();
      renderNavigation();
      if (isGroupSelection()) inspect();
    },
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
function assignmentDiff(latest) {
  const rows = [];
  for (const id of new Set([...Object.keys(d.agents), ...Object.keys(latest.agents)])) {
    const local = d.agents[id]?.skill_refs || {};
    const saved = latest.agents[id]?.skill_refs || {};
    for (const key of new Set([...Object.keys(local), ...Object.keys(saved)])) {
      const left = Object.hasOwn(local,key) ? local[key] : null;
      const right = Object.hasOwn(saved,key) ? saved[key] : null;
      if (left !== right) rows.push(`<article><strong>${esc(id)} · ${esc(key)}</strong>
        <div>${t("Local version")} · ${esc(left ?? t("Unassigned"))}</div>
        <div>${t("Saved version")} · ${esc(right ?? t("Unassigned"))}</div></article>`);
    }
  }
  return rows.join('') || t("No skill version changes.");
}
function conflict(detail, recover) {
  dialog(t("Saved version changed"),`<p id="conflict">${esc(detail)}</p>
    <p id="conflict-warning">${t("Your edits are still here. Opening the latest version discards them.")}</p>
    <div class="row recovery-actions">
      <button class="primary" id="keep-editing">${t("Keep editing")}</button>
      ${recover ? `<button class="outline" id="return-simulation">${t("Return to simulation")}</button>` : ''}
      <button class="outline" id="copy">${t("Download JSON copy")}</button>
      ${project ? `<button class="outline" id="compare-skills">${t("Compare skill assignments")}</button>
        <button class="outline" id="reload">${t("Discard my edits and open latest version")}</button>` : ''}
    </div><div id="skill-diff" role="status"></div>`,'conflict conflict-warning');
  $('#keep-editing').onclick = close;
  if (recover) $('#return-simulation').onclick = recover;
  $('#copy').onclick = download;
  if (!project) return;
  $('#reload').onclick = () => {
    if (confirm(t("Discard my edits and open latest version?"))) openProject(project.id);
    else $('#keep-editing').focus();
  };
  $('#compare-skills').onclick = () => action(async () => {
    const latest = await request(projects+'/'+encodeURIComponent(project.id));
    $('#error').hidden = true;
    $('#skill-diff').innerHTML = assignmentDiff(latest.design);
  });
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
const canvasCollapsedDepartments = new Set();
let focusedGroupId = null, focusFrames = [];
$('#focus-overview').textContent = t('Back to overview');
function renderFocusTrail() {
  const trail = $('#focus-trail');
  trail.hidden = !focusedGroupId;
  trail.setAttribute('aria-label',t('Focus breadcrumb'));
  trail.replaceChildren();
  if (!focusedGroupId) return;
  const entries = [...focusFrames.map((frame,index) => ({id:frame.id,index})),
    {id:focusedGroupId,index:-1}];
  for (const {id,index} of entries) {
    if (id && !d.groups[id]) continue;
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.focusLevel = String(index);
    button.textContent = id ? d.groups[id].name || id : t('Project overview');
    if (index < 0) button.setAttribute('aria-current','location');
    else button.onclick = () => returnToFocus(index);
    trail.append(button);
  }
}
new window.MutationObserver(() => { if (focusedGroupId) renderFocusTrail(); })
  .observe($('#nodes'),{childList:true});
document.addEventListener('input', e => {
  if (focusedGroupId && e.target?.id === 'name') renderFocusTrail();
});
canvas.addEventListener('pointerdown',e => {
  if (e.target.closest('#focus-trail')) e.stopImmediatePropagation();
},true);
function returnToFocus(index) {
  const frame = focusFrames[index];
  if (!frame || (frame.id && !projection().departments[frame.id])) return;
  focusFrames = focusFrames.slice(0,index);
  focusedGroupId = frame.id;
  $('#focus-overview').hidden = !focusedGroupId;
  treeRevealId = null;
  canvasSize = canvasDimensions();
  choose(frame.selection,false,frame.multi);
  view = {...frame.view};
  transform();
  renderFocusTrail();
  const control = frame.control;
  const button = [...document.querySelectorAll('[data-canvas-group], [data-canvas-focus]')]
    .find(el => el.dataset[control?.role] === control?.id);
  (button || $('#tree-items [data-nav-overview]'))?.focus({preventScroll:true});
}
function exitGroupFocus(restore = false) {
  if (!focusedGroupId) return;
  if (restore) returnToFocus(0);
  focusedGroupId = null;
  focusFrames = [];
  $('#focus-overview').hidden = true;
  renderFocusTrail();
}
// Fit inside the largest free rectangle between controls and any visible panel overlap.
function focusArea() {
  const {w,h} = canvasDimensions(), inset = 8;
  if (w <= inset*2 || h <= inset*2) return null;
  const origin = canvas.getBoundingClientRect();
  const obstacles = ['#tools','#toggle','#counts','#focus-overview','#focus-trail','#zoom','#minimap','aside']
    .map(selector => $(selector)).filter(el => el && !el.hidden &&
      (el.checkVisibility ? el.checkVisibility({checkVisibilityCSS:true}) : el.style.display !== 'none')).map(el => {
      const r = el.getBoundingClientRect();
      return {left:r.left-origin.left-inset,right:r.right-origin.left+inset,
        top:r.top-origin.top-inset,bottom:r.bottom-origin.top+inset};
    }).filter(r => r.right > r.left+inset*2 && r.bottom > r.top+inset*2 &&
      r.right > inset && r.left < w-inset && r.bottom > inset && r.top < h-inset);
  const xs = [...new Set([inset,w-inset,...obstacles.flatMap(r => [Math.max(inset,Math.min(w-inset,r.left)),Math.max(inset,Math.min(w-inset,r.right))])])].sort((a,b) => a-b);
  const ys = [...new Set([inset,h-inset,...obstacles.flatMap(r => [Math.max(inset,Math.min(h-inset,r.top)),Math.max(inset,Math.min(h-inset,r.bottom))])])].sort((a,b) => a-b);
  let best = null, area = 0;
  for (let a=0; a<xs.length; a++) for (let b=a+1; b<xs.length; b++)
    for (let c=0; c<ys.length; c++) for (let e=c+1; e<ys.length; e++) {
      const rect = {left:xs[a],right:xs[b],top:ys[c],bottom:ys[e]};
      const size = (rect.right-rect.left)*(rect.bottom-rect.top);
      if (size <= area || obstacles.some(r => rect.left < r.right && rect.right > r.left &&
          rect.top < r.bottom && rect.bottom > r.top)) continue;
      best = rect; area = size;
    }
  return best;
}
function refitFocused() {
  if (!focusedGroupId) return;
  const group = projection().departments[focusedGroupId];
  if (!group) { exitGroupFocus(); return; }
  const folded = canvasCollapsedDepartments.has(focusedGroupId);
  const items = {group:folded ? group.header : group.rect};
  if (!folded) for (const ref of group.references) {
    const node = nodes(d)[ref];
    if (node) items[ref] = node;
  }
  const rect = focusArea();
  view = (rect && focusCamera(items,rect)) || view;
  transform();
}
function focusGroup(id, role = 'canvasFocus') {
  const group = projection().departments[id];
  if (!group || focusedGroupId === id) return;
  focusFrames.push({id:focusedGroupId,view:{...view},
    selection:isGroupSelection() ? {...selection} : selection,
    multi:[...multi],control:{id,role}});
  focusedGroupId = id;
  treeRevealId = null;
  canvasSize = canvasDimensions();
  $('#focus-overview').hidden = false;
  renderFocusTrail();
  refitFocused();
}
$('#focus-overview').onclick = () => exitGroupFocus(true);
const projection = positions => canvasProjection(d,canvasCollapsedDepartments,positions);
const displayed = (p = projection()) => ({...p.visible,...Object.fromEntries(Object.entries(p.departments)
  .map(([id,g]) => ['department:'+id,canvasCollapsedDepartments.has(id) ? g.header : g.rect]))});
function drawNodes() {
  const p = projection(), entries = Object.entries(p.visible);
  const focusedNode = document.activeElement?.closest?.('.node')?.closest('[data-node]')?.dataset.node;
  const focused = document.activeElement?.closest?.('[data-canvas-group], [data-canvas-disclosure], [data-canvas-focus]');
  const focusRole = focused && ['canvasGroup','canvasDisclosure','canvasFocus'].find(role => role in focused.dataset);
  const focusId = focusRole && focused.dataset[focusRole];
  $('#empty').hidden = !!Object.keys(nodes(d)).length;
  $('#counts').innerHTML = `${icon('bot')}${t("Agent")} ${Object.keys(d.agents).length} <b>·</b> ${t("Channel")} ${Object.keys(d.channels).length} <b>·</b> ${t("Link")} ${d.connections.length}`;
  const shown = ([,g]) => {
    for (let parent = g.parent; parent; parent = p.departments[parent]?.parent)
      if (canvasCollapsedDepartments.has(parent)) return false;
    return true;
  };
  $('#nodes').innerHTML = Object.entries(p.departments).filter(shown).map(([id,g]) => {
    const folded = canvasCollapsedDepartments.has(id), r = folded ? g.header : g.rect;
    return `<div class="department ${folded ? 'folded' : ''} ${isGroupSelection() && selection.id === id ? 'selected' : ''}" ${g.parent ? 'data-team' : 'data-department'}="${esc(id)}" style="left:${r.x}px;top:${r.y}px;width:${r.w}px;height:${r.h}px">
      <div class="department-actions"><button type="button" data-canvas-group="${esc(id)}" aria-pressed="${isGroupSelection() && selection.id === id}" aria-label="${esc(t('Select department'))}: ${esc(d.groups[id].name || id)}">${esc(d.groups[id].name || id)}</button>
      <button type="button" data-canvas-disclosure="${esc(id)}" aria-expanded="${!folded}" aria-label="${esc(t(folded ? 'Expand department' : 'Collapse department'))}: ${esc(d.groups[id].name || id)}">${folded ? '▸' : '▾'}</button>
      <button type="button" data-canvas-focus="${esc(id)}" aria-label="${esc(t('Focus department'))}: ${esc(d.groups[id].name || id)}">${esc(t('Focus'))}</button></div>
      ${folded ? '' : `<div class="department-references">${g.references.map(ref => `<button type="button" data-canvas-ref="${esc(ref)}">${esc(label(ref))}</button>`).join('')}</div>`}</div>`;
  }).join('') + entries.map(([id,n],i) => `
    <div class="card" data-node="${esc(id)}">
      <button class="node" aria-label="${esc(label(id))}" aria-pressed="${isSelected(id)}">
        <span class="row">${badge(id)}<small>${agent(d,id) ? 'AGENT' : 'CHANNEL'} ${String(i+1).padStart(2,'0')}</small></span>
        <strong>${esc(label(id))}</strong>
        <span class="description">${esc((agent(d,id) ? n.role : n.account) || id)}</span>
      </button>
      <span class="port left"></span>
      <button class="port right" title="${t("Add link")}" aria-label="${esc(label(id))}${t(" · Add connection")}"></button>
    </div>`).join('');
  document.querySelectorAll('[data-node]').forEach(element => {
    const id = element.dataset.node;
    position(element,item(id));
    element.querySelector('.node').onclick = e => clickNode(e,id);
    element.querySelector('.right').onclick = () => edgeDialog(id);
    if (id === focusedNode) element.querySelector('.node').focus({preventScroll:true});
  });
  document.querySelectorAll('[data-canvas-group]').forEach(button => {
    button.onclick = () => choose({kind:'group',id:button.dataset.canvasGroup});
    button.ondblclick = () => focusGroup(button.dataset.canvasGroup,'canvasGroup');
  });
  document.querySelectorAll('[data-canvas-disclosure]').forEach(button => {
    button.onclick = () => {
      const id = button.dataset.canvasDisclosure;
      if (canvasCollapsedDepartments.has(id)) canvasCollapsedDepartments.delete(id);
      else canvasCollapsedDepartments.add(id);
      drawNodes();
    };
  });
  document.querySelectorAll('[data-canvas-focus]').forEach(button => {
    button.onclick = () => focusGroup(button.dataset.canvasFocus);
  });
  document.querySelectorAll('[data-canvas-ref]').forEach(button => {
    button.onclick = () => activateTreeAgent(button.dataset.canvasRef);
  });
  decorateTeams({d,choose});
  if (focusRole) [...document.querySelectorAll('[data-canvas-group], [data-canvas-disclosure], [data-canvas-focus]')]
    .find(el => el.dataset[focusRole] === focusId)?.focus();
  drawEdges();
}
function position(element,n) {
  element.style.left = n.x+'px';
  element.style.top = n.y+'px';
}
function drawEdges(all = nodes(d)) {
  const p = projection(all), visible = displayed(p);
  drawRoutes({d,p,visible,selection,choose,esc,inspect:inspectRoutes,activateTreeAgent});
  minimap();
}
function inspectRoutes(indices) {
  dialog(routesTitle,indices.map(index => {
    const {source,target} = d.connections[index];
    return `<button class="entry" data-route-index="${index}">
      <strong>${index+1}. ${esc(label(source))} → ${esc(label(target))}</strong>
      <small>${esc(source)} → ${esc(target)}</small></button>`;
  }).join('') || (language === 'ko' ? '연결이 없습니다.' : 'No connections.'));
  for (const button of body.querySelectorAll('[data-route-index]')) {
    button.onclick = () => { close(); choose(Number(button.dataset.routeIndex)); };
  }
}
$('#routes').onclick = () => inspectRoutes(d.connections.map((_,i) => i));
function minimap() {
  if (!view) return;
  const all = displayed(), b = bounds(all);
  const {x,y,z} = view;
  const mini = $('#minimap');
  mini.setAttribute('viewBox',`${b.x-90} ${b.y-180} ${b.w+180} ${b.h+360}`);
  mini.innerHTML = `<rect class="frame" x="${-x/z}" y="${-y/z}" width="${canvas.clientWidth/z}" height="${canvas.clientHeight/z}"/>` +
    Object.entries(all).map(([id,n])=>`<rect x="${n.x-(n.w ?? width)/2}" y="${n.y-(n.h ?? height)/2}" width="${n.w ?? width}" height="${n.h ?? height}" rx="16" fill="${isSelected(id)?'#598bfb':'#b0c0db'}"/>`).join('');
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
let treeRevealId = null, canvasSize;
function fit() {
  exitGroupFocus();
  treeRevealId = null;
  canvasSize = {w:canvas.clientWidth,h:canvas.clientHeight};
  view = camera(displayed(),canvasSize.w,canvasSize.h);
  transform();
}
function revealAgent(id) {
  const rect = revealBounds(canvas.clientWidth,canvas.clientHeight);
  view = reveal(view,d.agents[id],rect);
  transform();
}
function activateTreeAgent(id) {
  exitGroupFocus();
  const folded = canvasCollapsedDepartments.size;
  for (const owner of projection().owners.get(id) || []) canvasCollapsedDepartments.delete(owner);
  if (folded !== canvasCollapsedDepartments.size) drawNodes();
  choose(id);
  treeRevealId = id;
  // On narrow screens the inspector overlays the canvas rather than resizing it.
  if (mobile.matches) showPanel(false);
  revealAgent(id);
}
function zoom(z,x=canvas.clientWidth/2,y=canvas.clientHeight/2) {
  view = zoomAt(view,x,y,clampZoom(z));
  transform();
}
$('#fit').onclick = fit;
$('#out').onclick = () => zoom(view.z/1.2);
$('#in').onclick = () => zoom(view.z*1.2);
$('#percent').onclick = () => zoom(1);
canvas.onwheel = e => {
  e.preventDefault();
  if (drag) return;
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
// Keep pointer previews separate from the saved coordinates and undo history.
function groupAt(e) {
  return document.elementFromPoint(e.clientX,e.clientY)?.closest('#tree-items [data-nav-group]');
}
function addMembers(ids, key) {
  const group = d.groups[key];
  const added = ids.filter(id => agent(d,id) && !group.agents.includes(id));
  if (!added.length) return message(t("No new agents to add."));
  collapsedGroups.delete(key);
  change(() => {
    group.agents.push(...added);
    (group.membership_only ??= []).push(...added);
  });
  message(t("Added without changing access")+': '+group.name+' ('+added.length+')');
}
function rectangle(e) {
  const left = Math.min(drag.x,e.clientX), top = Math.min(drag.y,e.clientY);
  const right = Math.max(drag.x,e.clientX), bottom = Math.max(drag.y,e.clientY);
  const rect = canvas.getBoundingClientRect();
  Object.assign(drag.box.style,{left:left-rect.left+'px',top:top-rect.top+'px',
    width:right-left+'px',height:bottom-top+'px'});
  const hits = new Set(drag.keep);
  for (const card of canvas.querySelectorAll('.card')) {
    const b = card.getBoundingClientRect();
    if (b.left<right && b.right>left && b.top<bottom && b.bottom>top) hits.add(card.dataset.node);
    card.querySelector('.node').setAttribute('aria-pressed',String(hits.has(card.dataset.node)));
  }
  return hits;
}
function finishGesture() {
  $('#drop-preview').hidden = true;
  drag = null;
  $('#ghost')?.remove();
  $('#marquee')?.remove();
  $('.drop-target')?.classList.remove('drop-target');
  canvas.classList.remove('moving-cards');
}
function cancelGesture() {
  if (!drag) return;
  const {pan,start} = drag;
  finishGesture();
  if (pan) { view = start; transform(); }
  else drawNodes();
}
canvas.onpointerdown = e => {
  if (drag || e.button !== 0 || e.target.closest('.toolbar,#toggle,#minimap,#empty,[data-edge],[data-membership],.department')) return;
  const card = e.target.closest('.card');
  const id = card?.dataset.node;
  const pan = canvas.classList.contains('pan');
  const link = !pan && !!e.target.closest('.right');
  drag = {id,link,pan,x:e.clientX,y:e.clientY,pointer:e.pointerId,
    keep:e.shiftKey ? selectedIds() : [],start:pan ? {...view} : id ? {...item(id)} : null};
  // Capture immediately so even a fast first move into the sidebar reaches the canvas.
  (card ? e.target.closest('button') || card : canvas).setPointerCapture(e.pointerId);
};
canvas.onpointermove = e => {
  if (!drag || drag.pointer!==e.pointerId) return;
  const {id,link,pan,x,y,start} = drag;
  const dx = e.clientX-x, dy = e.clientY-y;
  if (!drag.moved && Math.hypot(dx,dy)<4) return;
  if (!drag.moved) {
    drag.moved = true;
    canvas.setPointerCapture(e.pointerId);
    if (!pan && !id) {
      drag.box = document.createElement('div');
      drag.box.id = 'marquee';
      canvas.append(drag.box);
    } else if (!pan && !link) {
      if (!isSelected(id)) choose(id,false);
      drag.ids = selectedIds();
      drag.cards = [...canvas.querySelectorAll('.card')].filter(c=>isSelected(c.dataset.node));
      canvas.classList.add('moving-cards');
    }
  }
  if (pan) {
    view.x = start.x+dx;
    view.y = start.y+dy;
    transform();
  } else if (!id) {
    drag.hits = rectangle(e);
  } else if (link) {
    const rect = canvas.getBoundingClientRect();
    $('#ghost')?.remove();
    $('#edges').insertAdjacentHTML('beforeend',`<path id="ghost" d="M${start.x+width/2},${start.y} L${(e.clientX-rect.left-view.x)/view.z},${(e.clientY-rect.top-view.y)/view.z}"/>`);
  } else {
    const group = drag.ids.some(k=>agent(d,k)) && groupAt(e);
    $('.drop-target')?.classList.remove('drop-target');
    const preview = $('#drop-preview');
    preview.hidden = true;
    if (group) {
      group.classList.add('drop-target');
      const key = group.dataset.navGroup;
      const added = drag.ids.filter(k=>agent(d,k) && !d.groups[key].agents.includes(k));
      preview.textContent = added.length ? membershipPreview(d,key,added) : t("No new agents to add.");
      preview.hidden = false;
    }
    const all = nodes(d);
    const delta = (axis,pixels) => drag.ids.reduce((v,k) => {
      const start = all[k][axis];
      return clamp(start+v)-start;
    },Math.round(pixels/view.z));
    const mx = delta('x',dx), my = delta('y',dy);
    drag.positions = {};
    for (const card of drag.cards) {
      const key = card.dataset.node, n = all[key];
      const point = {x:n.x+mx,y:n.y+my};
      all[key] = drag.positions[key] = point;
      position(card,point);
    }
    drawEdges(all);
  }
};
canvas.onpointerup = e => {
  if (!drag || drag.pointer!==e.pointerId) return;
  if (drag.moved) canvas.onpointermove(e);
  const {id,link,moved,pan,ids,positions,hits} = drag;
  finishGesture();
  if (pan) return;
  if (!id) return chooseMany(hits || []);
  if (!moved) return;
  if (link) {
    const target = document.elementFromPoint(e.clientX,e.clientY)?.closest('.card')?.dataset.node;
    if (target) edgeDialog(id,target);
    return;
  }
  const group = groupAt(e);
  if (group || !canvas.contains(document.elementFromPoint(e.clientX,e.clientY))) {
    drawNodes();
    if (group) addMembers(ids,group.dataset.navGroup);
    return;
  }
  if (ids.some(k=>item(k).x!==positions[k].x || item(k).y!==positions[k].y)) {
    change(()=>ids.forEach(k=>Object.assign(item(k),positions[k])));
  }
};
canvas.onpointercancel = e => {
  if (drag?.pointer === e.pointerId) cancelGesture();
};
canvas.onlostpointercapture = e => {
  if (drag?.pointer===e.pointerId && !canvas.hasPointerCapture(e.pointerId)) cancelGesture();
};
window.addEventListener('blur',cancelGesture);
let panelFootprint;
function canvasDimensions() {
  const rect = canvas.getBoundingClientRect();
  return {w:rect.width || canvas.clientWidth,h:rect.height || canvas.clientHeight};
}
function panelGeometry() {
  if (panel.hidden) return 'hidden';
  const r = panel.getBoundingClientRect(), c = canvas.getBoundingClientRect();
  return [r.left-c.left,r.top-c.top,r.right-c.left,r.bottom-c.top].join(',');
}
function resizeGeometry() {
  if (!d || !view) return;
  const {w,h} = canvasDimensions(), footprint = panelGeometry();
  const resized = canvasSize?.w !== w || canvasSize?.h !== h;
  if (!resized && panelFootprint === footprint) return;
  if (resized && canvasSize && !focusedGroupId)
    view = {...view, x:view.x + (w-canvasSize.w)/2, y:view.y + (h-canvasSize.h)/2};
  canvasSize = {w,h};
  panelFootprint = footprint;
  if (focusedGroupId) refitFocused();
  else if (treeRevealId && agent(d,treeRevealId)) revealAgent(treeRevealId);
  else transform();
}
const resizeCanvas = new ResizeObserver(resizeGeometry);
resizeCanvas.observe(canvas);
resizeCanvas.observe(panel);
window.addEventListener('resize',resizeGeometry);

const mobile = window.matchMedia?.('(max-width: 800px)') ?? {matches:false};
function showPanel(visible) {
  const before = panelGeometry();
  panel.hidden = !visible;
  panel.classList.toggle("collapsed",!visible);
  $('#toggle').setAttribute('aria-expanded',String(visible));
  const after = panelGeometry();
  if (d && focusedGroupId && before !== after) {
    panelFootprint = after;
    refitFocused();
  }
}
mobile.addEventListener?.('change',()=>showPanel(!mobile.matches));
$('#toggle').onclick = () => showPanel(panel.hidden);

const collapsedGroups = new Set();
function renderSearch() {
  const box = $('#tree-results');
  const query = $('#tree-search').value;
  box.hidden = !query.trim();
  if (box.hidden) { box.replaceChildren(); return; }
  const matches = searchOccurrences(d,query);
  box.innerHTML = matches.length ? matches.map(({id, groups, key, display}) =>
    `<button type="button" data-result="${esc(key)}">${esc(display)}</button>`).join('') :
    `<p>${t("No matching agents.")}</p>`;
  box.querySelectorAll('[data-result]').forEach(button => {
    button.onclick = () => {
      const [groups,id] = JSON.parse(button.dataset.result);
      groups.forEach(group => collapsedGroups.delete(group));
      $('#tree').querySelector('details').open = true;
      $('#tree-search').value = '';
      renderNavigation();
      activateTreeAgent(id);
      [...$('#tree-items').querySelectorAll('[data-nav-agent]')]
        .find(entry => entry.dataset.navOccurrence === button.dataset.result)?.focus();
    };
  });
}
$('#tree-search').addEventListener('input',renderSearch);
function syncNavigationSelection() {
  $('#tree-items [data-nav-overview]')?.setAttribute('aria-current',String(selection === null && !multi.size));
  document.querySelectorAll('#tree-items [data-nav-agent]').forEach(button => {
    button.setAttribute('aria-current',String(isSelected(button.dataset.navAgent)));
  });
}
function renderNavigation() {
  const container = $('#tree-items');
  const focused = document.activeElement?.closest?.('#tree-items [data-nav-agent], #tree-items [data-nav-group], #tree-items [data-nav-overview]');
  const focusKind = focused?.hasAttribute('data-nav-agent') ? 'navAgent'
    : focused?.hasAttribute('data-nav-group') ? 'navGroup'
    : focused?.hasAttribute('data-nav-overview') ? 'navOverview' : null;
  const focusId = focusKind && focused.dataset[focusKind];
  const focusOccurrence = focused?.dataset.navOccurrence;
  const entry = (id, groups) => `<li><button type="button" data-nav-agent="${esc(id)}" data-nav-occurrence="${esc(JSON.stringify([groups,id]))}">${esc(label(id))}</button></li>`;
  function group(node, path = []) {
    const groups = [...path,node.id];
    const expanded = !collapsedGroups.has(node.id);
    return `<li><button type="button" data-nav-group="${esc(node.id)}" aria-expanded="${expanded}">${esc(d.groups[node.id].name || node.id)}</button>
      <ul ${expanded ? '' : 'hidden'}>${node.children.map(child => group(child,groups)).join('')}${node.members.map(id => entry(id,groups)).join('')}</ul></li>`;
  }
  const tree = sidebarTree(d);
  $('#tree').setAttribute('aria-label',t("Project navigation"));
  $('#tree summary').textContent = t("Project navigation");
  container.innerHTML = `<button type="button" data-nav-overview>${t("Project overview")}</button>
    <ul>${tree.roots.map(root => group(root)).join('')}</ul>
    <h3>${t("Ungrouped")}</h3><ul>${tree.ungrouped.map(id => entry(id,[])).join('')}</ul>`;
  const diagnostics = groupDiagnostics(d), issues = $('#tree-diagnostics');
  issues.hidden = !diagnostics.length;
  issues.setAttribute('aria-label',t('Group issues'));
  issues.innerHTML = diagnostics.length ? `<strong>${t('Group issues')}</strong><ul>${diagnostics.map(issue => {
    const named = id => `${esc(d.groups[id].name || id)} (${esc(id)})`;
    return `<li>${issue.kind === 'missing-parent'
      ? `${named(issue.groupId)}: ${t('Missing parent')} (${esc(issue.parentId)})`
      : `${t('Group cycle')}: ${issue.groupIds.map(named).join(', ')}`}</li>`;
  }).join('')}</ul>` : '';
  container.querySelector('[data-nav-overview]').onclick = () => { exitGroupFocus(true); choose(null); };
  container.querySelectorAll('[data-nav-agent]').forEach(button => {
    button.onclick = () => activateTreeAgent(button.dataset.navAgent);
  });
  container.querySelectorAll('[data-nav-group]').forEach(button => {
    button.onclick = () => {
      const id = button.dataset.navGroup;
      if (collapsedGroups.has(id)) collapsedGroups.delete(id);
      else collapsedGroups.add(id);
      renderNavigation();
    };
  });
  decorateTeams({d,choose});
  $('#tree-search-label').textContent = t("Find agent");
  syncNavigationSelection();
  renderSearch();
  if (focusKind) [...container.querySelectorAll('[data-nav-agent], [data-nav-group], [data-nav-overview]')]
    .find(button => focusOccurrence ? button.dataset.navOccurrence === focusOccurrence : button.dataset[focusKind] === focusId)?.focus();
}
function render() {
  if (focusedGroupId && !projection().departments[focusedGroupId]) exitGroupFocus();
  bindField($('#project-name'),d,'name');
  drawNodes();
  renderNavigation();
  inspect();
  updateStatus();
}

function choose(id, show = true, ids = []) {
  multi = new Set(ids);
  treeRevealId = null;
  selection = id;
  tab = 'edit';
  syncNavigationSelection();
  document.querySelectorAll('[data-canvas-group]').forEach(button => {
    const selected = isGroupSelection() && selection.id === button.dataset.canvasGroup;
    button.setAttribute('aria-pressed',String(selected));
    button.closest('.department').classList.toggle('selected',selected);
  });
  document.querySelectorAll('.node').forEach(button => {
    button.setAttribute('aria-pressed',String(isSelected(button.closest('.card').dataset.node)));
  });
  document.querySelectorAll('[data-edge]').forEach(edge => {
    edge.setAttribute('aria-pressed',String(typeof id === 'number' && edge.dataset.indices.split(',').includes(String(id))));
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
      if (key === 'name') {
        $('.identity strong').textContent = label(selection);
        // Update labels in place: replacing the sidebar or editor loses input focus.
        const agentId = Object.keys(d.agents).find(id => d.agents[id] === object);
        const groupId = Object.keys(d.groups).find(id => d.groups[id] === object);
        if (agentId !== undefined || groupId !== undefined) {
          const attribute = agentId !== undefined ? 'navAgent' : 'navGroup';
          const id = agentId ?? groupId;
          document.querySelectorAll('#tree-items [data-nav-agent], #tree-items [data-nav-group]').forEach(button => {
            if (button.dataset[attribute] === id) button.textContent = value || id;
          });
          renderSearch();
        }
      }
    }
    updateStatus();
  };
  control.onblur = () => {
    pending = null;
    if (numeric && !control.validity.valid) {
      control.value = object[key];
      message(t("Enter coordinates between 0 and 100000."),true);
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

function applyDesign(next) {
  change(() => {
    d = next;
    if (isGroupSelection() && !Object.hasOwn(d.groups,selection.id)) selection = null;
  });
  close();
  message(t("Changes applied. Save the project."));
}
function editorContext() {
  return {d,request,dialog,action,esc,message,apply:applyDesign,close,result};
}
function inspect() {
  const edge = typeof selection === 'number';
  const group = isGroupSelection();
  const isAgent = typeof selection === 'string' && agent(d,selection);
  panel.innerHTML = `<div class="panel-head row"><h2>${group?t('Group'):edge?t("Link"):isAgent?t("Agent"):selection?t("Channel"):t("Design")} ${t("Properties")}</h2>
    <button id="hide" title="${t("Close panel")}" aria-label="${t("Close panel")}">${icon('x')}</button></div>
    ${selection !== null && !group ? `<div class="tabs">
      <button id="edit" aria-selected="${tab === 'edit'}">${t("Settings")}</button>
      <button id="access" aria-selected="${tab === 'access'}">${isAgent?t("Access & paths"):t("Path analysis")}</button>
    </div>` : ''}
    <div class="panel-body"></div>`;
  $('#hide').onclick = () => showPanel(false);
  const box = $('.panel-body');
  if (group) {
    const entry = d.groups[selection.id];
    box.innerHTML = entry ? `<div class="identity"><strong>${esc(entry.name || selection.id)}</strong></div><p>${esc(t('Department overview'))}</p><p>${esc(entry.description || '')}</p>` : '';
    if (entry) {
      const id = selection.id;
      const indices = projection().departments[id]?.internal || [];
      box.insertAdjacentHTML('beforeend',`<button class="outline" id="team-routes">${language === 'ko' ? '팀 내부 연결' : 'Internal routes'} · ${indices.length}</button>`);
      $('#team-routes').onclick = () => inspectRoutes(indices);
      mountOverlay({...editorContext(),box,id,kind:'group'});
    }
    return;
  }
  if (multi.size) {
    const agents = selectedIds().filter(id=>agent(d,id));
    box.innerHTML = `<h3>${t("Selected cards")} · ${multi.size}</h3>
      <ul>${selectedIds().map(id=>`<li>${esc(label(id))}</li>`).join('')}</ul>
      ${agents.length ? `<p>${t("Drop agents on a group name to add membership only. Channels stay outside groups.")}</p>
      <button id="group-selection" class="outline">${t("Create group from selection")}</button>` : ''}`;
    if (agents.length) $('#group-selection').onclick = () => manage(agents);
    return;
  }
  if (selection === null) {
    box.innerHTML = t("<p>Add an agent or channel to edit its settings.</p>");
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
    ${edge ? '' : `<div class="row">${field('x')}${field('y')}</div><h3>${t("Link")}</h3>${links}`}
    <button class="outline" id="link">${icon(edge?'edge':'plus')}${edge?t("Edit connection"):t("Add link")}</button>
    <button class="danger" id="delete">${icon('trash')}${edge?t("Delete link"):isAgent?t("Delete agent"):t("Delete channel")}</button>`);
  if (!edge) keys.push('x','y');
  keys.forEach(key => bindField($('#'+key),n,key));
  box.querySelectorAll('[data-link]').forEach(el => el.onclick = () => choose(Number(el.dataset.link)));
  $('#link').onclick = () => edge ? edgeDialog(n.source,n.target,selection) : edgeDialog(selection);
  $('#delete').onclick = () => removeSelected();
  if (isAgent) {
    const groups = projection().memberships.get(selection) || [];
    if (groups.length) {
      box.insertAdjacentHTML('beforeend',`<h3>${t('Group')}</h3><div id="memberships"></div>`);
      for (const id of groups) {
        const button = document.createElement('button');
        button.className = 'outline';
        button.textContent = d.groups[id].name || id;
        button.onclick = () => choose({kind:'group',id});
        $('#memberships').append(button);
      }
    }
    mountRouting({...editorContext(),box,id:selection,kind:'agent',simulate:(path,route)=>runDialog(path,'',route)});
  }
}

async function analyze(box,id) {
  box.insertAdjacentHTML('beforeend',t("<p>Analyzing…</p>"));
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
      box.insertAdjacentHTML('beforeend',`<h3>${t("Group membership")}</h3><p>${groups.join(', ') || t("None")}</p>
        <h3>${t("Resource access")}</h3>${permissions || t("<p>No resources defined.</p>")}
        <p>${t("Calculated from this design. No files are accessed.")}</p>`);
    }
    const paths = agent(d,id) ? report.agent_reachability[id].map(label)
      : Object.values(report.channel_paths[id]).map(path=>path.map(label).join(' → '));
    box.insertAdjacentHTML('beforeend',`<h3>${esc(label(id))}${t(" · Reachable agents")}</h3>
      ${paths.map(p=>`<p>${esc(p)}</p>`).join('') || t("<p>No reachable agents.</p>")}`);
  } catch (error) {
    if (box.isConnected) box.lastElementChild.textContent = error.message;
  }
}

function setCards(ids) {
  selection = ids.length===1 ? ids[0] : null;
  multi = new Set(ids.length>1 ? ids : []);
  treeRevealId = null;
}
function removeSelected(cut=false) {
  const ids = selectedIds();
  const edge = typeof selection === 'number';
  if (!edge && !ids.length) return;
  if (!cut) {
    const prompt = edge ? t("Delete this connection?") : ids.length===1
      ? label(ids[0])+t(" and its connections will be deleted. Continue?")
      : t("Delete selected cards and their connections?")+' ('+ids.length+')';
    if (!confirm(edge ? prompt : prompt+'\n'+removalPreview(d,ids))) return;
  }
  change(()=>{
    if (edge) d.connections.splice(selection,1);
    else for (const id of ids) removeNode(d,id);
    setCards([]);
  });
}
function copySelection(cut=false) {
  const ids = selectedIds();
  if (!ids.length) return;
  const impact = cut ? removalPreview(d,ids) : null;
  clipboard = copyCards(d,ids);
  if (cut) {
    const before = JSON.stringify(d);
    removeSelected(true);
    // Only an unchanged project can recover the exact external links and permissions.
    clipboard.cut = {before,after:JSON.stringify(d),ids};
  }
  message((cut ? t("Cards cut") : t("Cards copied"))+' · '+ids.length+(impact ? '\n'+impact : ''));
}
function pasteSelection(clip=clipboard) {
  if (!clip) return message(t("Copy cards in this project first."));
  const restoreCut = clip.cut && JSON.stringify(d)===clip.cut.after;
  change(()=>{
    if (restoreCut) {
      d = JSON.parse(clip.cut.before);
      setCards(clip.cut.ids);
    } else setCards(pasteCards(d,clip));
  });
  delete clip.cut;
  hand(false);
  const rect=canvas.getBoundingClientRect();
  if ([...canvas.querySelectorAll('.node[aria-pressed=true]')].some(el=>{
    const b=el.getBoundingClientRect();
    return b.left<rect.left || b.right>rect.right || b.top<rect.top || b.bottom>rect.bottom;
  })) fit();
  message(restoreCut ? t("Cut cards restored.") : t("Copied cards have no group access, account or recipient."));
}
function duplicateSelection() {
  const ids = selectedIds();
  if (ids.length) pasteSelection(copyCards(d,ids));
}
function nudge(ids,dx,dy) {
  const move = (axis,delta) => ids.reduce((shift,id)=>{
    const v = item(id)[axis];
    return clamp(v+shift)-v;
  },delta);
  dx=move('x',dx);
  dy=move('y',dy);
  if (!dx && !dy) return;
  change(()=>{
    for (const id of ids) {
      item(id).x+=dx;
      item(id).y+=dy;
    }
  });
}

function choices(id, keys=Object.keys(nodes(d))) {
  return keys.map(k=>`<option value="${k}" ${k===id?'selected':''}>${esc(label(k))} (${k})</option>`).join('');
}
function endpoints(source,target) {
  return `<label>${t("From")}<select id="source">${choices(source)}</select></label>
    <label>${t("To")}<select id="target">${choices(target)}</select></label>`;
}
function nodeDialog(person) {
  dialog(person?t("Add agent"):t("Add channel"),`<form>
    <label>ID<input required id="node-id" maxlength="48" placeholder="${person?'operator':'telegram'}" autocomplete="off"></label>
    <p>${person?t("Agent IDs start with a lowercase letter or digit. Hyphens and underscores are allowed."):t("Channel IDs start with a lowercase letter or digit. Hyphens are allowed.")}</p>
    <label>${t("Name")}<input id="node-name" placeholder="${t("Leave blank to use ID")}"></label>
    <button id="create" class="primary">${t("Add")}</button></form>`);
  $('form').onsubmit = e => {
    e.preventDefault();
    const id = $('#node-id').value.trim();
    if (!(person ? /^[a-z0-9][a-z0-9_-]{0,47}$/ : /^[a-z0-9][a-z0-9-]{0,47}$/).test(id))
      return message(t("Check the ID format."),true);
    if (Object.hasOwn(nodes(d),id) || Object.hasOwn(d.groups,id)) return message(t("ID already in use."),true);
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
  if (ids.length < 2) return message(t("Add at least two nodes to connect them."),true);
  source ??= ids[0];
  target ??= ids.find(id=>!route(d,source,id)) || ids.find(id=>id!==source);
  const title = index < 0 ? t("Add link") : t("Edit connection");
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
  if (before.name !== d.name) rows.push(t("Project renamed"));
  for (const [key,v] of Object.entries(diff.structure)) {
    v.added.forEach(id=>rows.push(types[key]+t(" added · ")+id));
    v.removed.forEach(id=>rows.push(types[key]+t(" removed · ")+id));
    v.modified.forEach(m=>rows.push(m.id+' · '+(fields[m.field] || m.field)+t(" changed")));
  }
  const original = nodes(before);
  for (const [id,n] of Object.entries(nodes(d))) {
    if (Object.hasOwn(original,id) && (n.x!==original[id].x || n.y!==original[id].y))
      rows.push(id+t(" · Position changed"));
  }
  for (const [key,title] of Object.entries({connections_added:t("Add link"),connections_removed:t("Connection removed"),
    connection_data_changed:t("Connection data changed"),newly_reachable:t("Reachable"),no_longer_reachable:t("Unreachable")})) {
    diff[key].forEach(e=>rows.push(title+' · '+e.source+' → '+e.target));
  }
  diff.resource_access_changed.forEach(r=>rows.push(r.agent+' · '+r.resource+' · '+mode[r.before.mode]+' → '+mode[r.after.mode]));
  dialog(project?t("Compare with saved version · v")+project.version:t("Compare with initial design"),
    rows.map(r=>`<p>${esc(r)}</p>`).join('') || t("<p>No changes.</p>"));
});

function runDialog(path=suggestedPath(d), input='', initialRoute, retryOf) {
  if (!Object.keys(d.agents).length) return message(t("Add an agent first."),true);
  dialog(t("Simulate"),`<p>${t("Check delegation in the selected order. No model calls or messages.")}</p>
    <h3>${t("Run path")}</h3><div id="path"></div>
    <button class="outline" id="add-step">${icon('plus')}${t("Add step")}</button>
    <div id="route-plan"></div>
    <label>${t("Sample input")}<textarea id="run-input" rows="3" placeholder="${t("Describe the task")}"></textarea></label>
      ${traceOption('run-trace',false)}
    <button id="execute" class="primary">${icon('play')}${dirty || !project?t("Save and "):''}${t("Run")}</button>`);
  $('#run-input').value = input;
  const plan = mountPlan({box:$('#route-plan'),path,d,initialRoute,esc});
  function steps() {
    $('#path').innerHTML = path.map((id,i)=>`<div class="row step"><span>${i+1}</span>
      <select class="run-step" aria-label="${t("Step")} ${i+1}">${choices(id,i?Object.keys(d.agents):undefined)}</select>
      <button class="remove-step" aria-label="${t("Remove step")} ${i+1}" ${path.length===1?'disabled':''}>${icon('x')}</button></div>`).join('');
    document.querySelectorAll('.run-step').forEach((el,i)=>el.onchange=()=>{ path[i]=el.value; plan.refresh(); });
    document.querySelectorAll('.remove-step').forEach((el,i)=>el.onclick=()=>{ path.splice(i,1); steps(); });
    addTeamSteps({d,path,steps,esc});
    plan.refresh();
  }
  steps();
  $('#add-step').onclick = () => {
    const source = d.groups[path.at(-1)]?.entry_agent || path.at(-1);
    path.push(d.connections.find(e=>e.source===source && agent(d,e.target))?.target || Object.keys(d.agents)[0]);
    steps();
  };
  $('#execute').onclick = () => {
    const input = $('#run-input').value;
    const routing = plan.payload();
    const submittedPath = [...path];
    if ($('#run-trace').checked) routing.trace_claims = true;
    action(async () => {
      if (!project || dirty) await save();
      result(await request(projects+'/'+project.id+'/runs',{
        version:project.version,path:submittedPath,input,...routing,...(retryOf ? {retry_of:retryOf} : {})
      }));
    }, () => runDialog(submittedPath,input,routing.route,retryOf));
  };
}
$('#run').onclick = () => runDialog();
function result(run) {
  dialog(t("Simulation result"),`<div id="result" data-status="${run.status}">
    <div class="row"><b>${status[run.status]} · v${run.version}</b>
      <button class="outline" id="run-execution">${t("Execution views")}</button></div>
    <p>${esc(run.path.join(' → '))}</p>
    ${run.error?`<p class="fail">${esc(run.error)}</p>`:''}
    <h3>${t("Sample input")}</h3><pre>${esc(run.input)}</pre>
    ${run.steps.map((s,i)=>`<article><strong>${i+1}. ${esc(s.agent)}</strong>
      <h4>${t("Input")}</h4><pre>${esc(s.input)}</pre><h4>${t("Output")}</h4><pre>${esc(s.output)}</pre></article>`).join('')}
    ${routingHistory(run,esc)}${teamHistory(run,esc)}
    <button id="rerun" class="outline">${t("Run again on current design")}</button>
    </div>`);
  showRun({run,d,esc,render,close,choose,request,action,result});
  $('#run-execution').onclick = () => openExecution('simulation',run.id,request);
  $('#rerun').onclick = () => {
    const current = nodes(d);
    if (!run.path.every(id => run.design.groups[id]?.entry_agent
      ? agent(d,d.groups[id]?.entry_agent)
      : Object.hasOwn(current,id) && agent(d,id)===agent(run.design,id)))
      return message(t("A node in this path was removed or changed type."),true);
    runDialog([...run.path],run.input,run.route ?? run.steps[0]?.plan,run.id);
  };
}
$('#history').onclick = () => action(async () => {
  const runs = project ? (await request(projects+'/'+project.id+'/runs')).runs : [];
  dialog(t("Simulation history"),runs.map((r,i)=>`<div class="row">
    <button class="entry" id="history-run-${i}" data-run="${esc(r.id)}"><b>${status[r.status]}</b>
      ${esc(r.path.join(' → '))}<small>v${r.version}</small></button>
    <span><button class="outline" data-execution-run="${esc(r.id)}" aria-describedby="history-run-${i}">${t("Execution views")}</button></span>
    </div>`).join('') || t("<p>No runs for this project.</p>"));
  body.querySelectorAll('[data-execution-run]').forEach(el=>el.onclick=()=>openExecution('simulation',el.dataset.executionRun,request));
  if (project) {
    body.insertAdjacentHTML('beforeend',`<button class="outline" id="automation-history">${language === 'ko' ? '자동화 기록' : 'Automation history'}</button>`);
    $('#automation-history').onclick = () => $('#automation').click();
  }
  body.querySelectorAll('[data-run]').forEach(el=>el.onclick=()=>action(async()=>result(await request('/api/runs/'+el.dataset.run))));
});
$('#help').onclick = () => dialog(t("Guide"),`<h3>${t("Canvas")}</h3><p>${t("Drag a node or edit its X and Y coordinates. Click its right port or drag it to another node to connect them. Select an arrow to edit its input and output.")}</p>
  <p>${t("Drag empty space to select cards. Shift-click to toggle a card. Use the hand to pan. Drop agents on a group name to add membership only.")}</p>
  <h3>${t("Shortcuts")}</h3><p>${t("On Mac, use ⌘ instead of Ctrl.")}</p>
  <p>${t("Right-click a card or open Edit cards. Card copies stay in this project until reload.")}</p>
  <p>${t("Ctrl+C / X / V Copy, cut, paste · Ctrl+D Duplicate · Ctrl+A Select all · Ctrl+G Create group")}</p>
  <p>${t("F2 Rename · Arrows Move · Shift + arrows Move by 10 · Esc Cancel or deselect")}</p><p>${t("V Select · H Pan · F Fit · Delete Remove")}</p><p>${t("Ctrl + S Save · Ctrl + Z Undo · Ctrl + Shift + Z Redo")}</p>
  <h3>${t("Projects")}</h3><p>${t("Import JSON from Projects to create a new copy. Use the download button to export your current edits.")}</p>`);
function renameCard() {
  choose(selection);
  $('#name').select();
}

// Shared by the keyboard, toolbar and context menu.
function cardCommands() {
  const ids = selectedIds();
  const members = ids.filter(id=>agent(d,id));
  return [
    ['c','Copy','Ctrl+C',ids.length,()=>copySelection()],
    ['x','Cut','Ctrl+X',ids.length,()=>copySelection(true)],
    ['v','Paste','Ctrl+V',clipboard,()=>pasteSelection()],
    ['d','Duplicate','Ctrl+D',ids.length,duplicateSelection],
    ['f2','Rename','F2',ids.length===1,renameCard],
    ['g','Create group from selection','Ctrl+G',members.length,()=>manage(members)],
    ['a','Select all','Ctrl+A',Object.keys(nodes(d)).length,()=>chooseMany(Object.keys(nodes(d)))],
    ['delete','Delete','Del',ids.length || typeof selection==='number',()=>removeSelected()]
  ];
}
const editMenu = $('#card-menu');
function hideEditMenu() {
  editMenu.hidden=true;
  $('#card-edit').setAttribute('aria-expanded','false');
}
function openEditMenu(x,y) {
  const commands = cardCommands();
  editMenu.innerHTML = commands.map(([key,title,shortcut,enabled])=>
    `<button data-command="${key}" ${enabled?'':'disabled'}>${t(title)}<kbd>${shortcut}</kbd></button>`).join('');
  const cut = editMenu.querySelector('[data-command="x"]');
  if (!cut.disabled) {
    cut.title = removalPreview(d,selectedIds());
    cut.setAttribute('aria-description',cut.title);
  }
  editMenu.querySelectorAll('button').forEach((button,i)=>{
    button.onclick=()=>{
      hideEditMenu();
      $('#card-edit').focus({preventScroll:true});
      commands[i][4]();
    };
  });
  editMenu.hidden=false;
  $('#card-edit').setAttribute('aria-expanded','true');
  editMenu.style.left=Math.max(4,Math.min(x,window.innerWidth-editMenu.offsetWidth-6))+'px';
  editMenu.style.top=Math.max(4,Math.min(y,window.innerHeight-editMenu.offsetHeight-6))+'px';
  editMenu.querySelector('button:enabled')?.focus({preventScroll:true});
}
$('#card-edit').onclick=()=>{
  if (!editMenu.hidden) return hideEditMenu();
  const rect=$('#card-edit').getBoundingClientRect();
  openEditMenu(rect.left,rect.bottom+6);
};
canvas.oncontextmenu=e=>{
  if (e.target.closest('.toolbar,#toggle,#minimap') || drag) return;
  e.preventDefault();
  const id=e.target.closest('.card')?.dataset.node;
  const edge=e.target.closest('[data-edge]');
  if (id && !isSelected(id)) choose(id,false);
  if (edge?.dataset.indices.includes(',')) return inspectRoutes(edge.dataset.indices.split(',').map(Number));
  if (edge) choose(Number(edge.dataset.edge),false);
  openEditMenu(e.clientX,e.clientY);
};
document.addEventListener('pointerdown',e=>{
  if (!editMenu.hidden && !e.target.closest('#card-menu,#card-edit')) hideEditMenu();
});
editMenu.onfocusout=e=>{
  if (!editMenu.contains(e.relatedTarget) && e.relatedTarget!==$('#card-edit')) hideEditMenu();
};
window.addEventListener('blur',hideEditMenu);
document.onkeydown = e => {
  if (e.key==='Escape' && drag) return cancelGesture();
  if (modal.open || !d || e.isComposing || drag || e.defaultPrevented || e.altKey) return;
  const mod = e.ctrlKey || e.metaKey;
  const key = (/^Key[A-Z]$/.test(e.code) && !/^[a-z]$/i.test(e.key) ? e.code.slice(3) : e.key).toLowerCase();
  if (busy) {
    if (mod && key==='s' && !e.shiftKey) e.preventDefault();
    return;
  }
  if (!editMenu.hidden) {
    if (key==='escape') {
      hideEditMenu();
      $('#card-edit').focus();
      return;
    }
    if (key==='arrowdown' || key==='arrowup') {
      e.preventDefault();
      const items=[...editMenu.querySelectorAll('button:enabled')];
      const next=items.indexOf(document.activeElement)+(key==='arrowdown'?1:-1);
      items[(next+items.length)%items.length]?.focus();
      return;
    }
    if (key==='enter' || key===' ' || key==='tab') return;
    hideEditMenu();
  }
  if (mod && key==='s' && !e.shiftKey) {
    e.preventDefault();
    if (!e.repeat) $('#save').click();
    return;
  }
  if (e.target.matches?.('input,textarea,select') || e.target.isContentEditable) {
    if (e.key==='Enter' && e.target.matches('aside input,#project-name')) {
      e.preventDefault();
      e.target.blur();
    }
    return;
  }
  if (!mod && key==='?') {
    e.preventDefault();
    return $('#help').click();
  }
  if (key==='escape') return chooseMany([]);
  const ids = selectedIds();
  if (mod) {
    if (e.shiftKey && key!=='z') return;
    if (['c','x'].includes(key) && window.getSelection()?.toString()) return;
    if (key==='z' || key==='y') {
      e.preventDefault();
      $(key==='y'||e.shiftKey?'#redo':'#undo').click();
      return;
    }
    const command=cardCommands().find(([k])=>k===key && k.length===1);
    if (command && (command[3] || key==='v' || key==='a')) {
      e.preventDefault();
      if (!e.repeat) command[4]();
    }
    return;
  }
  if (key==='delete' || key==='backspace') {
    e.preventDefault();
    if (!e.repeat) removeSelected();
    return;
  }
  if (key==='f2' && ids.length===1) {
    e.preventDefault();
    renameCard();
    return;
  }
  const directions = {arrowup:[0,-1],arrowdown:[0,1],arrowleft:[-1,0],arrowright:[1,0]};
  if (ids.length && Object.hasOwn(directions,key)) {
    e.preventDefault();
    nudge(ids,...directions[key].map(x=>x*(e.shiftKey?10:1)));
    return;
  }
  const id = {v:'#select',h:'#pan',f:'#fit'}[key];
  if (id) $(id)?.click();
};
action(async () => {
  const id = location.hash.slice(1);
  let loadError;
  if (id) {
    try {
      if (!/^[0-9a-f]{32}$/.test(id)) throw new Error(t("Invalid project URL."));
      const p = await request(projects+'/'+encodeURIComponent(id));
      load(p.design,p);
      return;
    } catch (e) { loadError = e.message; }
  }
  load(await request('/examples/task-review.json'));
  if (loadError) message(loadError+t(" Opened the task review example."),true);
});


$('#manage').onclick = () => manage();
function manage(members) {
  return manageDesign({
    members, d, project, dirty, selection, esc, dialog, action, request, mode,
    apply:applyDesign
  });
}
$('#lab').onclick = () => openLab(dialog,language === 'ko');
$('#board').onclick = () => action(()=>teamBoard({project,d,dirty,request,dialog,esc,action,message}));
$('#automation').onclick = () => action(() => policyDialog({d,project,dirty,request,dialog,action,esc,message,close,result}));
