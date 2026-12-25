import {language, t} from '../i18n.js';
import {icon} from '../icons.js';
import {createReplay} from './replay.js';
import {project, membershipHistory} from './projection.js';
import {flow} from './flow.js';
import {timeline} from './timeline.js';
import {lineage} from './lineage.js';
import {claims} from './claims.js';
import {heatmap} from './heatmap.js';

const tr = (en, ko) => language === 'ko' ? ko : en;
const entities = {'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'};
const esc = value => String(value).replace(/[&<>"']/g, c => entities[c]);
const views = {
  flow: [flow, tr('Live Flow','실시간 흐름')],
  timeline: [timeline, tr('Timeline','타임라인')],
  lineage: [lineage, tr('Lineage','계보')],
  claims: [claims, tr('Claims','주장 근거')],
  heatmap: [heatmap, tr('Heatmap','히트맵')],
};
const states = {running:'Running', stopping:'Stopping', stopped:'Stopped', succeeded:'Succeeded',
  failed:'Failed', blocked:'Blocked', queued:tr('Queued','대기 중')};
const active = status => ['running','stopping','queued','pending'].includes(status);
const all = tr('All groups','전체 그룹');

// A past lane remains selectable after a departure. Keep it in scope only
// where the agent was a member at the time of the departure.
function selectable(record, projection, group) {
  const leaves = projection.events.filter(e => e.type === 'leave');
  if (!leaves.length) return projection.visible;
  const agents = new Set(projection.visible);
  const history = membershipHistory(record, projection.events);
  const parents = new Map(projection.groups.map(g => [g.id,g.parent]));
  function inScope(id) {
    for (let i = 0; id && i < parents.size; i++, id = parents.get(id)) {
      if (id === group) return true;
    }
    return false;
  }
  for (const event of leaves) {
    const ids = history.get(event.seq)?.get(event.agent);
    if (ids && (!group || ids.some(inScope))) agents.add(event.agent);
  }
  return [...agents];
}

function choices(select, ids, placeholder, value) {
  if (select.options.length !== ids.length + 1 ||
      ids.some((id,i) => select.options[i+1].value !== id)) {
    select.replaceChildren(new window.Option(placeholder,''), ...ids.map(id => new window.Option(id,id)));
  }
  select.value = value ?? '';
}

// The views replace their DOM on seek. Keep keyboard focus on the same
// event or agent when it still exists, even if rows have moved.
function draw(panel, view, ctx, reset) {
  const scroller = '[data-ex-scroll],[data-flow-scroll]';
  const scroll = reset ? [] : [panel,...panel.querySelectorAll(scroller)].map(el => [el.scrollLeft,el.scrollTop]);
  const focus = document.activeElement;
  const restore = focus !== panel && panel.contains(focus);
  const keys = restore ? Object.entries(focus.dataset) : [];
  panel.replaceChildren();
  view(panel,ctx);
  [panel,...panel.querySelectorAll(scroller)].forEach((el,i) => {
    if (scroll[i]) [el.scrollLeft,el.scrollTop] = scroll[i];
    else if (reset && el === panel) el.scrollLeft = el.scrollTop = 0;
  });
  if (restore) {
    const target = keys.length && Array.from(panel.querySelectorAll('button,select,input,[tabindex]'))
      .find(el => keys.every(([k,v]) => el.dataset[k] === v));
    (target || panel).focus({preventScroll:true});
  }
}

export function openExecution(kind, id, request, claimId = null) {
  const dialog = document.createElement('dialog');
  dialog.id = 'ex-shell';
  dialog.setAttribute('aria-labelledby','ex-title');
  const $ = key => dialog.querySelector('#ex-' + key);
  const close = t('Close');
  dialog.innerHTML = `
    <div class="ex-head">
      ${icon('history')}<h2 id="ex-title">${tr('Execution history','실행 기록')}</h2>
      <span id="ex-meta"></span>
      <button id="ex-close" aria-label="${close}" title="${close}" autofocus>${icon('x')}</button>
    </div>
    <div id="ex-message" role="status"><span>${tr('Loading history…','기록 불러오는 중…')}</span>
      <button id="ex-retry" hidden>${tr('Retry','다시 시도')}</button>
    </div>
    <div id="ex-workspace" hidden>
      <div class="ex-tabs" role="group" aria-label="${tr('View','보기')}">
        ${Object.entries(views).map(([key,[,name]]) =>
          `<button data-ex-view="${key}" aria-controls="ex-panel">${name}</button>`).join('')}
      </div>
      <div class="ex-options">
        <select id="ex-group" aria-label="${tr('Group','그룹')}"></select>
        <select id="ex-agent" aria-label="${tr('Selected agent','선택한 에이전트')}"></select>
        <select id="ex-zoom" aria-label="${tr('Zoom level','확대 수준')}">
          <option value=".65">${tr('Groups','그룹')}</option>
          <option value="1" selected>${tr('Agents','에이전트')}</option>
          <option value="1.4">${tr('Detail','상세')}</option>
        </select>
      </div>
      <div id="ex-path" role="navigation" aria-label="${tr('Group path','그룹 경로')}"></div>
      <div id="ex-panel" role="region" tabindex="0"></div>
      <div class="ex-replay">
        <div class="ex-track">
          <span id="ex-count"></span>
          <input id="ex-cursor" type="range" min="0" step="1" aria-label="${tr('Event','이벤트')}">
        </div>
        <div class="ex-transport">
          <button id="ex-prev" aria-label="${tr('Previous event','이전 이벤트')}" title="${tr('Previous event','이전 이벤트')} (←)">❮</button>
          <button id="ex-play" class="primary"></button>
          <button id="ex-next" aria-label="${tr('Next event','다음 이벤트')}" title="${tr('Next event','다음 이벤트')} (→)">❯</button>
          <select id="ex-speed" aria-label="${tr('Playback speed','재생 속도')}">
            ${[0.5,1,2,4].map(rate => `<option value="${rate}">${rate}×</option>`).join('')}
          </select>
          <button id="ex-live"></button>
          <small>${tr('Replay only. Does not run agents.','기록만 재생하며 에이전트를 실행하지 않습니다.')}</small>
        </div>
      </div>
    </div>`;

  let view = claimId ? 'claims' : 'flow', group = null, selected = null, zoom = 1, metric = 'events';
  let timer, previous;
  const replay = createReplay(render);
  const tabs = [...dialog.querySelectorAll('[data-ex-view]')];
  const select = value => { selected = value; render(); };
  const drill = value => { group = value; render(); };
  const setMetric = value => { metric = value; render(); };

  function render() {
    const {record,cursor,following,playing,rate} = replay;
    if (!record || !dialog.open) return;
    const total = record.events.length;
    $('workspace').hidden = false;
    $('meta').textContent = [kind === 'job' ? 'OpenClaw' : tr('Simulation','시뮬레이션'),
      record.team_version == null ? '' : 'v'+record.team_version, t(states[record.status] || record.status),
      record.team ? '' : tr('Team snapshot unavailable','팀 기록 없음')].filter(Boolean).join(' · ');
    $('count').textContent = `${tr('Event','이벤트')} ${cursor} / ${total}`;
    $('cursor').max = total;
    $('cursor').value = cursor;
    $('speed').value = rate;
    $('prev').disabled = cursor === 0;
    $('next').disabled = cursor === total;
    $('play').disabled = !total;
    $('play').textContent = playing ? tr('Pause','일시 정지') : tr('Play','재생');
    $('live').textContent = active(record.status) ? tr('Live','실시간') : tr('Latest','최신');
    $('live').setAttribute('aria-pressed',following);
    if (previous && previous.record === record && previous.cursor === cursor &&
        previous.group === group && previous.view === view && previous.zoom === zoom &&
        previous.selected === selected && previous.metric === metric) return;

    const projection = project(record,cursor,{group,zoom});
    group = projection.breadcrumbs.at(-1) ?? null;
    const agents = selectable(record,projection,group);
    if (!agents.includes(selected)) selected = null;
    choices($('agent'),agents,tr('All agents','전체 에이전트'),selected);
    choices($('group'),projection.groups.map(g => g.id),all,group);
    if (!previous || previous.group !== group) {
      $('path').hidden = !group;
      $('path').replaceChildren();
      [null,...projection.breadcrumbs].forEach((id,i) => {
        const button = document.createElement('button');
        button.textContent = id ?? all;
        button.onclick = () => { drill(id); $('group').focus(); };
        if (i) $('path').append('›');
        $('path').append(button);
      });
    }
    for (const tab of tabs) tab.setAttribute('aria-pressed',tab.dataset.exView === view);
    $('panel').setAttribute('aria-label',views[view][1]);
    for (const control of [$('agent'),$('group'),$('zoom')]) control.disabled = view === 'claims';
    $('path').hidden = !group || view === 'claims';
    const reset = previous?.view !== view || previous?.group !== group;
    previous = {view,record,cursor,group,zoom,selected,metric};
    draw($('panel'),views[view][0],{...previous,request,claimId,projection,select,seek:replay.seek,drill,setMetric,tr,esc},reset);
  }

  async function refresh() {
    $('retry').hidden = true;
    const after = replay.record?.events.length;
    let data;
    try {
      data = await request('/api/execution/'+kind+'/'+encodeURIComponent(id)+(after ? '/'+after : ''));
    } catch {
      if (!dialog.open) return;
      $('message').hidden = false;
      $('message').firstElementChild.textContent = tr('Could not load history.','기록을 불러올 수 없습니다.');
      $('retry').hidden = false;
      return;
    }
    if (!dialog.open) return;
    $('message').hidden = true;
    replay.merge(data);
    if (active(replay.record.status)) timer = setTimeout(refresh,2000);
  }

  $('retry').onclick = refresh;
  $('close').onclick = () => dialog.close();
  $('prev').onclick = () => replay.step(-1);
  $('next').onclick = () => replay.step(1);
  $('play').onclick = () => replay.playing ? replay.pause() : replay.play();
  $('live').onclick = replay.live;
  $('speed').onchange = e => replay.speed(Number(e.target.value));
  $('cursor').oninput = e => replay.seek(e.target.valueAsNumber);
  $('agent').onchange = e => select(e.target.value || null);
  $('group').onchange = e => drill(e.target.value || null);
  $('zoom').onchange = e => { zoom = Number(e.target.value); render(); };
  for (const tab of tabs) tab.onclick = () => { view = tab.dataset.exView;
    if (view === 'claims') replay.pause();
    render(); };
  dialog.onkeydown = e => {
    e.stopPropagation();
    if (!replay.record || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey ||
        e.target.closest('input,select,textarea')) return;
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      replay.step(e.key === 'ArrowLeft' ? -1 : 1);
    } else if (e.key === ' ' && !e.target.closest('button')) {
      if (!e.repeat) $('play').click();
    } else return;
    e.preventDefault();
  };
  dialog.onclose = () => {
    clearTimeout(timer);
    replay.destroy();
    dialog.remove();
  };
  document.body.append(dialog);
  dialog.showModal();
  refresh();
}

export function traceOption(id, live=false) {
  const detail = live
    ? tr('Plain runs can request evidence from agents. Structured workflows use manual entries.','일반 실행에서 에이전트에게 근거를 요청합니다. 구조화된 작업은 직접 기록하세요.')
    : tr('Add evidence manually after simulation.', '시뮬레이션 후 근거를 직접 추가하세요.');
  return `<label class="oc-check"><input type="checkbox" id="${id}">
    ${tr('Trace claims','주장 근거 추적')}</label>
    <small>${detail} ${tr('Saves statements and source references locally. Omit secrets.',
      '주장과 출처를 로컬에 저장합니다. 민감한 내용은 제외하세요.')}</small>`;
}
