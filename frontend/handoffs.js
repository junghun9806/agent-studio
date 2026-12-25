import {language, t} from './i18n.js';

const tr = (en, ko) => language === 'ko' ? ko : en;
const title = tr('Team handoffs','팀 인계');
const states = {
  blocked:t('Blocked'), failed:t('Failed'), succeeded:t('Succeeded'),
  skipped:tr('Not attempted','시도하지 않음')
};

// The overlay belongs to the selected historical snapshot. Never store it on
// the editable design or recompute old membership from today's hierarchy.
let active;
export function clearRun() { active = null; }

export function traceRun(run) {
  const {groups, channels} = run.design;
  const path = run.handoff_preview?.path ?? run.path;
  const first = Object.hasOwn(channels,path[0]) ? 1 : 0;
  const preflight = !run.live && run.status === 'failed' && !run.steps.length;
  const rows = path.slice(first).map((target,i) => {
    const source = path[i+first-1], step = run.steps[i];
    const failed = !preflight && i === run.steps.length && ['blocked','failed'].includes(run.status);
    return {
      number:i+1, source, target,
      status:step ? (target === step.agent ? 'succeeded' : 'failed') : failed ? run.status : 'skipped',
      request:step?.input ?? (failed || step ? run.steps[i-1]?.output ?? run.input : undefined),
      inferred:run.live && step?.input == null,
      result:step?.output ?? (failed ? run.error : undefined),
      actual:step?.agent
    };
  });
  const teams = new Map();
  for (const row of rows) {
    const seen = new Set();
    for (const [key,group] of Object.entries(groups)) {
      if (!group.agents.includes(row.target) && !group.agents.includes(row.source)) continue;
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
  return ['failed','blocked','succeeded','skipped'].find(state => rows.some(row => row.status === state));
}

function detail(rows,esc) {
  return rows.map(row => `<details class="handoff-detail" data-state="${row.status}">
    <summary>${row.number}. ${row.source ? esc(row.source)+' → ' : ''}${esc(row.target)} · ${states[row.status]}</summary>
    ${row.actual && row.actual !== row.target ? `<p>${tr('Recorded agent','기록된 에이전트')} · ${esc(row.actual)}</p>` : ''}
    ${row.request != null ? `<h4>${row.inferred ? tr('Handoff data (full prompt unavailable)','인계 데이터 (전체 프롬프트 없음)') : t('Input')}</h4><pre>${esc(row.request)}</pre>` : ''}
    ${row.result != null ? `<h4>${t('Output')}</h4><pre>${esc(row.result)}</pre>` : ''}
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

export function showLiveOverlay({job,d,close,render,reopen}) {
  if ((job.mode || 'sequential') !== 'sequential' || job.loop || !['failed','succeeded'].includes(job.status)) return;
  const run = {...job, design:structuredClone(d), live:true, retry_of:job.resumed_from};
  active = {...traceRun(run),render,reopen,result:() => reopen(job.id)};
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
  bar.append(open,hide);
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
