import { language } from './i18n.js';

const l = (en, ko) => language === 'ko' ? ko : en;
const title = l('Team automation', '팀 자동 관리');

function detail(event, esc) {
  const value = v => esc(typeof v === 'object' && v !== null ? JSON.stringify(v) : v ?? '—');
  const members = ids => Array.isArray(ids) ? (ids.map(value).join(', ') || '∅') : '—';
  const budget = event.budget;
  const usage = budget?.limits ? Object.entries(limits).map(([key,[label]])=>
    `${label} ${value(budget[key])} / ${value(budget.limits[key])}`).join('<br>') +
    (budget.missing_usage ? '<br>'+l('Incomplete token usage','일부 토큰 사용량 누락') : '') : value(budget);
  const rows = [
    [l('Decision maker','결정자'), value(event.actor)],
    [l('Role','역할'), value(event.role)],
    [l('Affected agent','대상 에이전트'), value(event.agent)],
    [l('Reason','이유'), value(event.reason)],
    ...(event.requested_reason ? [[l('Manager’s reason','관리자 요청 사유'), value(event.requested_reason)]] : []),
    ...(event.plan ? [[l('Planned skill','계획된 스킬'),value(event.plan.skill)+' @ '+value(event.plan.version)]] : []),
    [l('Before','변경 전'), members(event.before)],
    [l('After','변경 후'), members(event.after)],
    [l('Budget impact','예산 영향'), usage],
    [l('Runtime state','실행 상태'), value(event.runtime)]
  ];
  return `<details class="team-event"><summary>${value(event.action)} · ${value(event.agent || event.role)} · ${value(event.runtime)}</summary>
    <dl>${rows.map(([name,content])=>`<dt>${name}</dt><dd>${content}</dd>`).join('')}</dl></details>`;
}

// A canvas snapshot belongs to one loaded version and is discarded on project switch.
let snapshot;
export function teamCanvas(project, esc, open) {
  document.getElementById('team-snapshot')?.remove();
  snapshot = project && {project,esc,open};
}
function showSnapshot(project, events, heading) {
  if (!snapshot || snapshot.project.id !== project?.id || snapshot.project.version !== project.version) return;
  const {esc,open} = snapshot;
  document.getElementById('team-snapshot')?.remove();
  if (!events?.length) return;
  const box = document.createElement('div');
  box.id = 'team-snapshot';
  box.className = 'toolbar';
  box.innerHTML = `<details><summary>${heading} · ${events.length} · ${esc(events.at(-1).action)}</summary>
    ${events.map(event=>detail(event,esc)).join('')}<button>${title}</button></details>`;
  box.querySelector('button').onclick = open;
  box.onwheel = e => e.stopPropagation();
  document.getElementById('canvas').append(box);
}

export function teamHistory(run, esc) {
  const events = run.team_events || run.events || run.decisions;
  if (!events?.length) return '';
  const heading = run.team_events ? title : l('Team simulation','팀 시뮬레이션');
  showSnapshot({id:run.project_id,version:run.version}, events, heading);
  return `<h3>${heading}</h3>` + events.map(event=>detail(event,esc)).join('');
}

const limits = {
  concurrent:[l('Concurrent agents','동시 에이전트 수'),1,4],
  registrations:[l('Total registrations','총 등록 수'),1,32],
  depth:[l('Delegation depth','위임 깊이'),1,32],
  tokens:[l('Tokens','토큰'),1,35000000],
  seconds:[l('Seconds','시간(초)'),1,86400]
};
const criteria = {
  demand:[l('Runs with demand','수요가 있는 실행 수'),2,1000],
  quality:[l('Minimum quote coverage (%)','최소 인용 근거 비율(%)'),0,100],
  cost:[l('Max tokens per role per run','실행당 역할별 최대 토큰'),1,100000000],
  inactivity:[l('Idle runs before retirement','제거 전 미사용 실행 수'),1,1000]
};
const roles = ['reviewer','assistant'];
const needs = {
  routine:l('Routine check','일상 점검'),
  independent:l('Independent review','독립 검토'),
  parallel:l('Parallel work','병렬 작업'),
  finished:l('Work finished','작업 완료')
};

export async function policyDialog({d,project,dirty,request,dialog,action,esc,message,result}) {
  if (!project) return message(l('Save the project to manage its team.','팀을 관리하려면 프로젝트를 저장하세요.'),true);
  const url = '/api/projects/'+encodeURIComponent(project.id)+'/membership';
  const saved = dirty ? (await request('/api/projects/'+encodeURIComponent(project.id))).design : d;
  const ids = Object.keys(saved.agents);
  const check = (name,value,label,on) => `<label><input type="checkbox" name="${name}" value="${esc(value)}" ${on?'checked':''}>${esc(label)}</label>`;
  const options = list => list.map(id=>`<option value="${esc(id)}">${esc(id)}</option>`).join('');
  const group = html => `<div class="team-grid">${html}</div>`;
  const projectChanged = l('The project changed. Reopen it before editing team permissions.',
    '프로젝트가 변경되었습니다. 팀 권한을 수정하려면 프로젝트를 다시 여세요.');
  function show(initial) {
    if (initial.project_version !== project.version) return message(projectChanged,true);
    let {version,policy:p} = initial;
    const fields = (name,spec) => group(Object.entries(spec).map(([key,[label,min,max]]) =>
      `<label>${label}<input required type="number" name="${key}" min="${min}" max="${max}" value="${esc(p[name][key])}"></label>`).join(''));
    const numbers = spec => Object.fromEntries(Object.keys(spec).map(key=>[key,form.elements[key].valueAsNumber]));
    const selected = name => Array.from(form.querySelectorAll(`[name="${name}"]:checked`),el=>el.value);
    const roster = map => Object.entries(map).map(([id,role])=>esc(id)+' · '+esc(role)).join(', ') || '∅';
    dialog(title,`<div id="team-policy">
      ${dirty?`<p>${l('Controls use the saved design.','저장된 설계를 기준으로 관리합니다.')}</p>`:''}
      <div class="row"><strong id="team-status" role="status" aria-atomic="true"></strong>
      <button class="outline" id="team-pause"></button>
      <button class="outline" id="team-refresh" hidden>${l('Refresh status','상태 새로고침')}</button>
      <button id="team-reconcile" class="outline">${l('Clean up interrupted OpenClaw registrations','중단된 OpenClaw 등록 정리')}</button></div>
      <p id="team-draft" role="status"></p>
      <p id="team-authorization" hidden>${l('Simulation only. Save again from the private live URL to authorize live changes.',
        '시뮬레이션 전용입니다. 실제 변경을 허용하려면 비공개 실행 URL에서 다시 저장하세요.')}</p>
      <p role="status" id="team-states"></p>
      <div id="team-members"></div>
      <form id="team-settings">
        ${check('enabled','1',l('Enable automatic team changes','자동 팀 변경 허용'),p.enabled)}
        <h3>${l('Agents allowed to manage the team','팀 관리 권한을 부여할 에이전트')}</h3>
        ${group(ids.map(id=>check('managers',id,id,p.managers.includes(id))).join(''))}
        <h3>${l('Allowed roles','허용할 역할')}</h3>
        ${group(roles.map(id=>check('roles',id,id,p.roles.includes(id))).join(''))}
        <h3>${l('Shared run limits','실행별 공유 한도')}</h3>${fields('limits',limits)}
        <h3>${l('Across runs','실행 간 유지')}</h3>
        ${check('persistent','1',l('Allow automatic promotion and retirement','자동 승격 및 제거 허용'),p.persistent)}
        <p>${l('Quality measures the share of findings that quote the submitted work exactly. It does not verify correctness.',
        '품질은 제출한 작업 내용을 정확히 인용한 지적 사항의 비율입니다. 사실 여부는 별도로 확인하세요.')}</p>
        ${fields('criteria',criteria)}
        <div class="row"><button class="primary">${l('Save policy','정책 저장')}</button></div>
      </form>
      <h3>${l('Simulate with saved policy','저장된 정책으로 시뮬레이션')}</h3>
      <p>${l('Simulate one task or add steps to simulate the listed sequence. This preview makes no live changes.',
        '하나의 작업을 시뮬레이션하거나 단계를 추가해 목록 순서대로 시뮬레이션하세요. 실제 변경은 없습니다.')}</p>
      <form id="team-preview">${group(`
        <label>${l('Decision maker','결정자')}<select name="actor" required>${options(ids)}</select></label>
        <label>${l('Role','역할')}<select name="role">${options(roles)}</select></label>
        <label>${l('Task','작업')}<select name="need">${Object.entries(needs).map(([id,name])=>`<option value="${id}">${name}</option>`).join('')}</select></label>
        <label>${l('Assigned skill','할당된 스킬')}<select name="skill"></select></label>`)}
        <div class="row"><button type="button" id="team-add" class="outline">${l('Add step','단계 추가')}</button>
        <button class="primary">${l('Simulate','시뮬레이션')}</button></div>
        <ol></ol><div id="team-output" role="status"></div>
        <details><summary>${l('Record a simulation in run history','실행 기록에 시뮬레이션 저장')}</summary>
          <label>${l('Run path (comma-separated IDs, defaults to decision makers)','실행 경로(쉼표로 ID 구분, 기본값은 결정자 목록)')}
            <input name="path"></label>
          <label>${l('Sample input','예시 입력')}<textarea name="sample"></textarea></label>
          <button type="button" id="team-record" class="outline">${l('Simulate on path and record','경로에서 시뮬레이션 후 저장')}</button>
        </details>
      </form></div>`);
    const root = document.getElementById('team-policy');
    const form = root.querySelector('#team-settings');
    const output = root.querySelector('#team-output');
    // Membership versions are independent of design versions. A stale update
    // must never open the editor's design overwrite dialog.
    const perform = fn => action(async()=>{
      try { await fn(); }
      catch(error) {
        if (error.status === 409) {
          refresh.hidden = false;
          if (output.hasChildNodes()) {
            output.replaceChildren();
            showSnapshot(project,[]);
          }
        }
        message(error.message,true);
      }
    });
    const put = policy => perform(async()=> show(await request(url,{version,policy},'PUT')));
    form.onsubmit = e => {
      e.preventDefault();
      put({...p,enabled:form.elements.enabled.checked,persistent:form.elements.persistent.checked,
        managers:selected('managers'),roles:selected('roles'),limits:numbers(limits),criteria:numbers(criteria)});
    };
    const pause = root.querySelector('#team-pause');
    const refresh = root.querySelector('#team-refresh');
    const status = root.querySelector('#team-status');
    const inputs = [...form.querySelectorAll('input')];
    const changed = input => input.type === 'checkbox'
      ? input.checked !== input.defaultChecked : input.value !== input.defaultValue;
    function markDraft() {
      root.querySelector('#team-draft').textContent = inputs.some(changed)
        ? l('Unsaved policy changes','저장하지 않은 정책 변경 사항') : '';
    }
    form.oninput = markDraft;
    // Keep the form and preview mounted. On refresh only untouched fields
    // follow the server, so saving a draft won't revert unrelated edits.
    function updatePolicy(next) {
      version = next.version;
      p = next.policy;
      for (const input of inputs) {
        const edited = changed(input);
        const key = input.name;
        if (input.type === 'checkbox') {
          input.defaultChecked = Array.isArray(p[key]) ? p[key].includes(input.value) : p[key];
          if (!edited) input.checked = input.defaultChecked;
        } else {
          input.defaultValue = p.limits[key] ?? p.criteria[key];
          if (!edited) input.value = input.defaultValue;
        }
      }
      markDraft();
      status.textContent = `v${version} · ${p.paused?l('Paused','일시 중지됨'):p.enabled?l('Enabled','사용 중'):l('Off','꺼짐')}`;
      pause.textContent = p.paused ? l('Resume','재개') : l('Pause','일시 중지');
      refresh.hidden = true;
      root.querySelector('#team-authorization').hidden = !p.enabled || p.paused || next.live_authorized;
      output.replaceChildren();
      const revisions = [...next.history].sort((a,b)=>b.version-a.version);
      showSnapshot(project,revisions.find(r=>r.decisions?.length)?.decisions,title);
      root.querySelector('#team-members').innerHTML = `
      <p>${l('Persistent members','유지 중인 구성원')} · ${roster(next.members)}</p>
      <details id="team-log"><summary>${l('Team history and restoration','팀 기록 및 복원')}</summary>
        ${revisions.map(r=>`<article><strong>v${esc(r.version)} · ${esc(r.reason)}</strong>
          <p>${roster(r.members)}</p>${(r.decisions||[]).map(event=>detail(event,esc)).join('')}
          ${r.version<version?`<button class="outline" data-restore-team="${esc(r.version)}">${l('Restore membership','구성원 복원')} · v${esc(r.version)}</button>`:''}</article>`).join('')}
      </details>`;
      root.querySelectorAll('[data-restore-team]').forEach(button=>button.onclick=()=>{
        const target = Number(button.dataset.restoreTeam);
        if (confirm(l('Restore membership? Save the policy again to authorize live changes.','구성원을 복원하시겠습니까? 실제 변경을 허용하려면 정책을 다시 저장하세요.')))
          perform(async()=> show(await request(url+'/restore',{version,target})));
      });
    }
    updatePolicy(initial);
    function changePause(readOnly) {
      if (pause.disabled) return;
      perform(async()=>{
        pause.disabled = refresh.disabled = true;
        status.textContent = readOnly ? l('Refreshing…','새로고침 중…')
          : p.paused ? l('Resuming…','재개 중…') : l('Pausing…','일시 중지 중…');
        try {
          const next = readOnly ? await request(url)
            : await request(url,{version,policy:{...p,paused:!p.paused}},'PUT');
          if (next.project_version !== project.version) throw new Error(projectChanged);
          updatePolicy(next);
          const alert = document.getElementById('error');
          if (alert) alert.hidden = true;
        } catch (error) {
          status.textContent = p.paused ? l('Resume unconfirmed','재개 여부를 확인하지 못했습니다.')
            : l('Pause unconfirmed','일시 중지 여부를 확인하지 못했습니다.');
          refresh.hidden = false;
          markDraft();
          throw error;
        } finally {
          pause.disabled = refresh.disabled = false;
          (refresh.hidden ? pause : refresh).focus();
        }
      });
    }
    pause.onclick = ()=>changePause(false);
    refresh.onclick = ()=>changePause(true);
    root.querySelector('#team-reconcile').onclick = ()=>perform(async()=>{
      const {states} = await request(url+'/reconcile',{});
      root.querySelector('#team-states').textContent = Object.entries(states).map(([id,state])=>id+' · '+state).join(', ') || l('No tracked registrations','관리 중인 등록 없음');
    });
    const preview = root.querySelector('#team-preview');
    const {actor,need,role,skill} = preview.elements;
    const manager = ids.find(id=>p.managers.includes(id));
    if (manager) actor.value = manager;
    actor.onchange = ()=>{
      const agent = saved.agents[actor.value];
      skill.innerHTML = options(['',...Object.keys(agent?.skills||{}),...Object.keys(agent?.skill_refs||{})]);
    };
    need.onchange = ()=>{skill.disabled = need.value !== 'routine';};
    actor.onchange();
    const steps = [];
    const step = ()=>({actor:actor.value,role:role.value,need:need.value,
      ...(need.value==='routine' && skill.value ? {skill:skill.value} : {})});
    root.querySelector('#team-add').onclick = ()=>{
      if (!preview.reportValidity()) return;
      const item = step();
      steps.push(item);
      const li = document.createElement('li');
      li.textContent = [item.actor,needs[item.need],item.role,item.skill].filter(Boolean).join(' · ');
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.textContent = l('Remove','삭제');
      remove.onclick = ()=>{ steps.splice(steps.indexOf(item),1); li.remove(); };
      li.append(remove);
      preview.querySelector('ol').append(li);
    };
    const sequence = ()=>steps.length ? steps : [step()];
    root.querySelector('#team-record').onclick = ()=>perform(async()=>{
      if (!preview.reportValidity()) return;
      const decisions = sequence();
      const path = preview.elements.path.value.trim();
      result(await request('/api/projects/'+encodeURIComponent(project.id)+'/runs',{
        version:project.version, team_version:version, input:preview.elements.sample.value, decisions,
        path:path ? path.split(',').map(id=>id.trim()) : [...new Set(decisions.map(item=>item.actor))]
      }));
    });
    preview.onsubmit = e=>{
      e.preventDefault();
      perform(async()=>{
        const {decisions} = await request(url+'/simulate',{version,requests:sequence()});
        output.innerHTML = teamHistory({project_id:project.id,version:project.version,decisions},esc);
      });
    };
  }
  show(await request(url));
}
