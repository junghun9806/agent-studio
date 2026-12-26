import { acceptsJobUpdate, renderBottlenecks } from './bottlenecks.js';
import {language, t} from './i18n.js';

const tr = (en, ko) => language === 'ko' ? ko : en;
const title = tr('Team handoffs','팀 인계');
const states = {
  blocked:t('Blocked'), failed:t('Failed'), succeeded:t('Succeeded'),
  skipped:tr('Not attempted','시도하지 않음'), unknown:tr('No record','기록 없음'),
  recorded:tr('Output recorded','출력 기록됨'), final:tr('Final','최종 응답'),
  running:t('Running'), stopping:t('Stopping'), stopped:t('Stopped'),
  partial:tr('Partial output','부분 출력'), working:tr('Working','작업 중')
};

// The overlay belongs to the selected historical snapshot. Never store it on
// the editable design or recompute old membership from today's hierarchy.
let active;
export function clearRun() { active = null; }

export function canShowLiveOverlay(job) {
  return ['parallel','delegate','sequential'].includes(job.mode ?? 'sequential') &&
    ['running','stopping','stopped','failed','succeeded','blocked'].includes(job.status) &&
    Array.isArray(job.path) && job.path.length > 0;
}

// Live paths select agents. Only sequential jobs use path order as an edge.
// Each archived round has its own steps, without the current scheduler state.
function liveRows(run) {
  const {path,design,mode='sequential'} = run;
  const rounds = run.loop ? run.rounds ?? [] : [];
  const parents = new Map(path.map(target => [target,new Set()]));
  for (const {source,target} of design.connections) {
    if (parents.has(source)) parents.get(target)?.add(source);
  }
  const rows = [];
  for (const [index,steps] of [...rounds,run.steps ?? []].entries()) {
    const current = index === rounds.length;
    const round = run.loop ? (current ? run.round ?? index+1 : index+1) : undefined;
    const records = new Map(steps.map(step => [step.agent,step]));
    for (const [i,target] of path.entries()) {
      const step = records.get(target);
      const partial = current && Object.hasOwn(run.partial ?? {},target) ? run.partial[target] : undefined;
      const status = Object.hasOwn(states,step?.status) ? step.status
        : step?.output != null ? 'recorded'
        : current && run.skipped?.includes(target) ? 'skipped'
        : current && run.status === 'running' && run.running_agents?.includes(target) ? 'running'
        : partial != null ? 'partial' : 'unknown';
      const sources = [...parents.get(target)].filter(source => {
        const parent = records.get(source);
        if (!parent || status === 'skipped') return false;
        if (mode === 'sequential' && source !== path[i-1]) return false;
        return mode !== 'delegate' || (Array.isArray(parent.next) && parent.next.includes(target));
      });
      const upstream = sources.filter(source => records.get(source).output != null)
        .map(source => ({source,output:records.get(source).output}));
      rows.push({number:rows.length+1,round,target,status,sources,upstream,
        request:step?.input, result:step?.output, error:step?.error, partial,
        jobInput:i===0 ? run.input : undefined});
    }
  }
  return rows;
}

function simulationRows(run) {
  const {channels} = run.design;
  const path = run.handoff_preview?.path ?? run.path;
  const first = Object.hasOwn(channels,path[0]) ? 1 : 0;
  const preflight = run.status === 'failed' && !run.steps.length;
  return path.slice(first).map((target,i) => {
    const source = path[i+first-1], step = run.steps[i];
    const failed = !preflight && i === run.steps.length && ['blocked','failed'].includes(run.status);
    return {
      number:i+1, source, target,
      status:step ? (target === step.agent ? 'succeeded' : 'failed') : failed ? run.status : 'skipped',
      request:step?.input ?? (failed || step ? run.steps[i-1]?.output ?? run.input : undefined),
      result:step?.output ?? (failed ? run.error : undefined),
      actual:step?.agent
    };
  });
}

export function traceRun(run) {
  const {groups} = run.design;
  const rows = run.live ? liveRows(run) : simulationRows(run);
  const teams = new Map();
  for (const row of rows) {
    const seen = new Set();
    for (const [key,group] of Object.entries(groups)) {
      if (!group.agents.includes(row.target) && !(row.sources ?? [row.source]).some(source => group.agents.includes(source))) continue;
      let id = key;
      while (Object.hasOwn(groups,id) && !seen.has(id)) {
        seen.add(id);
        if (!teams.has(id)) teams.set(id,[]);
        teams.get(id).push(row);
        id = groups[id].parent;
      }
    }
  }
  return {run,rows,teams};
}

function summary(rows) {
  const latest = rows.at(-1).round;
  return ['failed','blocked','stopping','running','working','partial','stopped','unknown','recorded','final','succeeded','skipped']
    .find(state => rows.some(row => row.round === latest && row.status === state));
}

function detail(rows,esc) {
  return rows.map(row => `<details class="handoff-detail" data-state="${row.status}">
    <summary>${row.round != null ? tr('Round','회차')+' '+esc(row.round)+' · ' : row.number+'. '}
      ${row.sources ? esc(row.target) : (row.source ? esc(row.source)+' → ' : '')+esc(row.target)} · ${states[row.status]}</summary>
    ${(row.sources || []).map(source => `<div class="handoff-edge">${tr('Graph','그래프')} · ${esc(source)} → ${esc(row.target)}</div>`).join('')}
    ${row.jobInput != null ? `<h4>${t('Live input')}</h4><pre>${esc(row.jobInput)}</pre>` : ''}
    ${(row.upstream || []).map(({source,output}) => `<h4>${tr('Upstream output','이전 단계 출력')} · ${esc(source)}</h4><pre>${esc(output)}</pre>`).join('')}
    ${row.actual && row.actual !== row.target ? `<p>${tr('Recorded agent','기록된 에이전트')} · ${esc(row.actual)}</p>` : ''}
    ${row.request != null ? `<h4>${t('Input')}</h4><pre>${esc(row.request)}</pre>` : ''}
    ${row.result != null ? `<h4>${t('Output')}</h4><pre>${esc(row.result)}</pre>` : ''}
    ${row.partial != null ? `<h4>${states.partial}</h4><pre>${esc(row.partial)}</pre>` : ''}
    ${row.error != null ? `<h4>${tr('Error','오류')}</h4><pre>${esc(row.error)}</pre>` : ''}
  </details>`).join('');
}

function retryLink(box,run,{action,request,result}) {
  if (!run.retry_of) return;
  const link = document.createElement('button');
  link.type = 'button';
  link.className = 'outline';
  link.textContent = tr('Open previous attempt','이전 시도 열기')+' · '+run.retry_of.slice(0,8);
  link.onclick = run.live ? () => active.reopen(run.retry_of) : () => action(async () => result(await request('/api/runs/'+encodeURIComponent(run.retry_of))));
  box.append(link);
}

function liveTrace(job,design) {
  return traceRun({...job,design,live:true,retry_of:job.resumed_from});
}

export function refreshLiveOverlay(job) {
  const run = active?.run;
  if (!run?.live || run.id !== job.id || run.project_id !== job.project_id ||
      run.version !== job.version || !canShowLiveOverlay(job) || !acceptsJobUpdate(run,job)) return;
  active = {...active,...liveTrace(job,run.design)};
  // Redrawing the handoff details also remounts the team's unapplied form.
  const draft = [...document.querySelectorAll('#team-entry, #team-input, #handoff-team-output')]
    .map(field => [field.id,field.value]);
  active.render();
  for (const [id,value] of draft) {
    const field = document.getElementById(id);
    if (field) field.value = value;
  }
}

export function showLiveOverlay({job,d,close,render,reopen,readJob,esc}) {
  if (!canShowLiveOverlay(job)) return;
  active = {...liveTrace(job,structuredClone(d)),render,reopen,readJob,esc,result:() => reopen(job.id)};
  close();
  render();
}

export function showRun(ctx) {
  const {run,esc,close,render} = ctx;
  const trace = traceRun(run);
  const preview = run.handoff_preview;
  const comparison = preview?.matches == null ? tr('No comparison recorded','비교 기록 없음')
    : preview.matches ? tr('Sequence matches','순서 일치') : tr('Sequence mismatch','순서 불일치');
  const box = document.createElement('section');
  box.className = 'handoff-preview';
  box.innerHTML = `<h3>${tr('Expanded graph and simulation','펼친 그래프 및 시뮬레이션')}</h3>
    <p>${tr('Graph','그래프')} · ${esc((preview?.path ?? run.path).join(' → '))}</p>
    <p>${tr('Agent events','에이전트 이벤트')} · ${esc(run.steps.map(step => step.agent).join(' → ')) || '—'}</p>
    <strong>${comparison}</strong>
    ${(preview?.handoffs || []).map(edge => `<p>${esc(edge.source)} → ${esc(edge.target)} · ${esc(edge.input)} → ${esc(edge.output)}</p>`).join('')}
    ${preview?.error ? `<p class="fail">${esc(preview.error)}</p>` : ''}
    ${detail(trace.rows,esc)}
    <button type="button" class="outline" id="show-handoffs">${tr('Show on organization','조직도에 표시')}</button>`;
  retryLink(box,run,ctx);
  document.querySelector('#rerun').before(box);
  box.querySelector('#show-handoffs').onclick = () => {
    active = {...trace,render,result:ctx.result};
    close();
    render();
  };
}

export function decorateTeams({d,choose}) {
  if (!active) return;
  const {teams,run,render,result} = active;
  for (const el of document.querySelectorAll('[data-canvas-group],[data-nav-group]')) {
    const id = el.dataset.canvasGroup ?? el.dataset.navGroup;
    const rows = teams.get(id);
    if (!rows) continue;
    const state = summary(rows);
    el.dataset.handoff = state;
    el.title = title+' · '+states[state]+' · v'+run.version;
    if (el.dataset.navGroup && !el.parentElement.querySelector(':scope > .handoff-status')) {
      const badge = document.createElement('button');
      badge.type = 'button';
      badge.className = 'handoff-status';
      badge.dataset.state = state;
      badge.textContent = states[state]+' · '+rows.length;
      badge.setAttribute('aria-label',el.textContent+' · '+badge.textContent);
      badge.onclick = () => choose({kind:'group',id});
      el.after(badge);
    }
  }
  const nav = document.querySelector('#tree-items');
  if (!nav || nav.querySelector('.handoff-bar')) return;
  const bar = document.createElement('div');
  bar.className = 'handoff-bar';
  const open = document.createElement('button'), hide = document.createElement('button');
  open.textContent = (run.live ? t('Job') : t('Simulation result'))+' · v'+run.version+' · '+states[run.status];
  open.onclick = () => result(run);
  hide.textContent = tr('Hide status','상태 숨기기');
  hide.onclick = () => { clearRun(); render(); };
  bar.append(open);
  if (run.live && active.esc) {
    bar.insertAdjacentHTML('beforeend',renderBottlenecks(run,active.esc,language));
    const snapshot = active;
    if (snapshot.readJob && ['running','stopping'].includes(run.status)) {
      const refresh = document.createElement('button');
      refresh.className = 'refresh-job';
      refresh.textContent = tr('Refresh job snapshot','작업 기록 새로고침');
      refresh.onclick = async () => {
        refresh.disabled = true;
        try {
          const job = await snapshot.readJob();
          // A Stop response, a new snapshot or hiding the overlay invalidates this read.
          if (active === snapshot) refreshLiveOverlay(job);
        } catch {
          refresh.textContent = tr('Refresh failed · Retry','새로고침 실패 · 다시 시도');
        } finally {
          refresh.disabled = false;
        }
      };
      bar.append(refresh);
    }
  }
  bar.append(hide);
  nav.prepend(bar);
}

function validEntry(d,group) {
  return group.agents.includes(group.entry_agent) && Object.hasOwn(d.agents,group.entry_agent);
}

export function mountOverlay(ctx) {
  const {box,id,d,esc,apply} = ctx;
  const group = d.groups[id];
  if (!group) return;
  const section = document.createElement('section');
  section.className = 'handoff-preview';
  const rows = active?.teams.get(id);
  if (rows) {
    section.innerHTML = `<h3>${title} · v${esc(active.run.version)}</h3>${detail(rows,esc)}`;
    retryLink(section,active.run,ctx);
  }
  section.insertAdjacentHTML('beforeend',`<h3>${tr('Team entry','팀 진입점')}</h3>
    <label>${tr('Entry agent','진입 에이전트')}<select id="team-entry">
    <option value="">${t('None')}</option>
    ${group.agents.map(key => `<option value="${esc(key)}">${esc(d.agents[key]?.name)} (${esc(key)})</option>`).join('')}
    </select></label>
    <label>${tr('Accepted input','허용 입력')}<textarea id="team-input" rows="2"></textarea></label>
    <label>${t('Expected output')}<textarea id="handoff-team-output" rows="2"></textarea></label>
    <button type="button" class="outline">${tr('Apply team entry','팀 진입점 적용')}</button>`);
  const fields = {
    entry_agent:section.querySelector('#team-entry'),
    accepted_input:section.querySelector('#team-input'),
    expected_output:section.querySelector('#handoff-team-output')
  };
  for (const [key,field] of Object.entries(fields)) field.value = group[key] ?? '';
  section.querySelector(':scope > button:last-child').onclick = () => {
    const next = structuredClone(d);
    for (const [key,field] of Object.entries(fields)) {
      if (field.value) next.groups[id][key] = field.value;
      else delete next.groups[id][key];
    }
    apply(next);
  };
  box.append(section);
}

export function addTeamSteps({d,path,esc}) {
  const entries = Object.entries(d.groups).filter(([,group]) => validEntry(d,group));
  if (!entries.length) return;
  const preview = document.createElement('p');
  preview.className = 'handoff-preview';
  document.querySelector('#path').append(preview);
  const update = () => {
    const resolved = path.map(key=>d.groups[key]?.entry_agent || key);
    const missing = resolved.slice(1).findIndex((target,i) =>
      !d.connections.some(edge => edge.source === resolved[i] && edge.target === target));
    preview.textContent = tr('Resolved path','실제 경로')+' · '+resolved.join(' → ');
    if (missing >= 0) preview.textContent += ' · '+tr('Missing connection','연결 없음')+' '+resolved[missing]+' → '+resolved[missing+1];
  };
  document.querySelectorAll('.run-step').forEach((select,i) => {
    select.insertAdjacentHTML('beforeend',`<optgroup label="${title}">${entries.map(([key,g]) =>
      `<option value="${esc(key)}">${esc(g.name || key)} → ${esc(g.entry_agent)} · ${esc(g.accepted_input || '—')} → ${esc(g.expected_output || '—')}</option>`).join('')}</optgroup>`);
    if (path[i]) select.value = path[i];
    const change = select.onchange;
    select.onchange = event => {
      path[i] = select.value;
      change?.call(select,event);
      update();
    };
  });
  update();
}
