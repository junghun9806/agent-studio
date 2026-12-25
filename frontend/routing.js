import { language } from './i18n.js';

const tr = (en,ko) => language === 'ko' ? ko : en;
const direct = tr('Current agent','현재 에이전트');
const skill = tr('Assigned skill','할당된 스킬');
const handoff = tr('Handoff','작업 위임');
const compare = tr('Compare chart routes','차트 작업 경로 비교');
const version = v => v ? ' @ '+v : '';

function routeLabel(route) {
  if (route.kind === 'skill') return skill+' · '+route.skill+version(route.version);
  if (route.kind === 'handoff') return handoff+' → '+route.target;
  return direct;
}

export function routingHistory(run,esc) {
  return run.steps.map(({agent,plan,route=plan}) => route ? `<article class="route-log">
    <strong>${tr('Plan','계획')} · ${esc(agent)}</strong>
    <div>${esc(routeLabel(route))}</div><small>${esc(route.reason)}</small>
    ${route.kind === 'skill' ? `<p>${tr('Skill use','스킬 사용 여부')} · ${route.use === 'confirmed'
      ? tr('Confirmed','확인됨') : tr('Unknown','알 수 없음')}</p>` : ''}
    </article>` : '').join('');
}

export function chartComparison({input,runs},esc) {
  const metrics = [[tr('Elapsed','소요 시간'),'elapsed_ms'],[tr('Model calls','모델 호출'),'model_calls'],[tr('Tokens','토큰'),'tokens']];
  const checks = [[tr('Values','수치'),'values'],[tr('Units','단위'),'units'],[tr('Source','출처'),'source']];
  return `<section class="route-editor">
    <p>${tr('Local scripted example with identical input. Independent review is a separate test. Your design stays unchanged.',
      '동일한 입력으로 로컬 예제를 실행합니다. 독립 검토는 별도로 테스트하며 설계는 변경되지 않습니다.')}</p>
    <strong>${esc(input.source)}</strong>
    <p>${input.labels.map((label,i)=>esc(label)+' · '+esc(input.values[i])+' '+esc(input.unit)).join(' / ')}</p>
    ${runs.map(run=>`<article>
      <strong>${run.choice === 'skill' ? skill : handoff}</strong>
      <small>${esc(run.agents.join(' → '))}</small>
      <img alt="${esc(run.agents.join(' → '))}" src="data:image/svg+xml;charset=utf-8,${encodeURIComponent(run.svg)}">
      <div class="route-checks">${checks.map(([name,key])=>`<span class="${run.checks[key] ? '' : 'fail'}">
        ${name} · ${run.checks[key] ? tr('Pass','통과') : tr('Fail','실패')}</span>`).join('')}</div>
      <p>${metrics.map(([name,key])=>name+' '+(run[key]==null ? '—' : esc(run[key])+(key==='elapsed_ms'?' ms':''))).join(' · ')}</p>
    </article>`).join('')}</section>`;
}

function routes(d,id) {
  const agent = d.agents[id];
  return [
    {kind:'direct'},
    ...Object.keys(agent.skills || {}).map(skill=>({kind:'skill',skill})),
    ...Object.entries(agent.skill_refs || {}).map(([skill,version])=>({kind:'skill',skill,version})),
    ...d.connections.filter(c=>c.source===id && Object.hasOwn(d.agents,c.target))
      .map(({target})=>({kind:'handoff',target}))
  ];
}

function picker(options,selected,esc,approved) {
  return options.map((r,i)=>{
    const blocked = approved && r.kind==='skill' && !approved.includes(r.skill);
    const match = selected?.kind===r.kind && selected.skill===r.skill && selected.target===r.target;
    return `<option value="${i}" ${blocked?'disabled':match?'selected':''}>${esc(routeLabel(r))}
      ${blocked?tr('(approval required)','(승인 필요)'):''}</option>`;
  }).join('');
}

function choice({kind,skill,target}) {
  if (kind==='skill') return {kind,skill};
  if (kind==='handoff') return {kind,target};
  return {kind};
}

export function mountPlan({box,path,d,initialRoute,esc,installedSkills}) {
  let current, selected = initialRoute;
  return {
    refresh() {
      const resolved = path.map(node=>d.groups?.[node]?.entry_agent || node);
      const id = resolved.find(node=>Object.hasOwn(d.agents,node));
      if (!id) { box.replaceChildren(); selected = null; return; }
      const next = resolved[resolved.indexOf(id)+1];
      const installed = installedSkills?.[id];
      const approved = installedSkills === undefined ? null : Array.isArray(installed) ? installed : [];
      const options = routes(d,id).filter(r=>r.kind!=='handoff' || r.target===next);
      if ((current && current!==id) || (selected?.kind==='handoff' && selected.target!==next)) selected = null;
      current = id;
      selected ??= options.find(r=>r.kind==='handoff') || options[0];
      box.innerHTML = `<label>${tr('Task plan','작업 계획')} · ${esc(id)}
        <select id="run-route">${picker(options,selected,esc,approved)}</select></label>
        ${next ? `<small>${tr('All steps above stay on the path.','위 경로의 모든 단계를 유지합니다.')}</small>` : ''}`;
      const select = box.querySelector('select');
      select.onchange = () => { selected = options[select.value]; };
      select.onchange();
    },
    payload() {
      return selected ? {agent:current,route:choice(selected)} : {};
    }
  };
}

export function assignReference(d,id,key,v,content) {
  if (!/^[a-z0-9][a-z0-9-]{0,47}$/.test(key) || !/^[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}$/.test(v))
    throw Error(tr('Check the skill ID and version.','스킬 ID와 버전을 확인하세요.'));
  const next = structuredClone(d);
  const agent = next.agents[id];
  if (Object.hasOwn(agent.skills,key))
    throw Error(tr('A local skill already uses this ID.','로컬 스킬이 이 ID를 사용합니다.'));
  const library = next.skill_library ??= {};
  if (!Object.hasOwn(library,key)) library[key] = {};
  if (content !== undefined) {
    if (!content.trim()) throw Error(tr('Enter a procedure.','절차를 입력하세요.'));
    if (Object.hasOwn(library[key],v))
      throw Error(tr('This version exists. Choose a new version.','이미 존재하는 버전입니다. 새 버전을 선택하세요.'));
    library[key][v] = content;
  }
  if (!Object.hasOwn(library[key],v)) throw Error(tr('Missing version.','버전이 없습니다.'));
  (agent.skill_refs ??= {})[key] = v;
  return next;
}

function previewHTML(report,esc) {
  const section = (title,items) => `<h4>${title}</h4><pre>${items.length ? esc(items.join('\n')) : '—'}</pre>`;
  return `<article>
    <strong>${esc(routeLabel(report))}</strong>
    <p>${esc(report.reason)}</p>
    ${report.conflicts.length ? `<div role="alert" class="fail">${section(tr('Rule conflicts','규칙 충돌'),report.conflicts)}</div>` : ''}
    ${section(tr('Standing rules','상시 규칙'),report.rules)}
    ${section(tr('Available skills','사용 가능한 스킬'),report.available.map(s=>s.id+version(s.version)+' · '+s.description))}
    ${report.procedure ? section('SKILL.md',[report.procedure]) : ''}
    ${section(tr('Explicit handoffs','명시적 위임'),report.handoffs)}
    ${report.skill_approved === false ? `<p role="alert">${tr('The selected agent needs operator approval to use this skill.',
      '선택한 에이전트가 이 스킬을 사용하려면 운영자 승인이 필요합니다.')}</p>` : ''}
    ${section(tr('Deployment files for the whole design','전체 설계의 기본 배포 파일'),report.required_files ?? report.files)}
    ${report.approved_files?.length ? section(tr('Approved skill files','승인된 스킬 파일'),report.approved_files) : ''}
    ${report.pending_files?.length ? section(tr('Skipped until approved','승인 전까지 제외되는 파일'),report.pending_files) : ''}
  </article>`;
}

export function mountRouting(ctx) {
  const {kind,box,id,d,dialog,action,request,esc} = ctx;
  if (kind!=='agent') return;
  box.insertAdjacentHTML('beforeend',`<section class="route-editor">
    <h3>${tr('Task routing','작업 경로')}</h3>
    <small>${tr('The role above is the standing instruction in AGENTS.md.','위 역할은 AGENTS.md의 상시 지침입니다.')}</small>
    <div class="route-checks">${routes(d,id).filter(r=>r.kind==='skill')
      .map(r=>`<span>${esc(r.skill+version(r.version))}</span>`).join('')}</div>
    <button class="outline" id="edit-route">${tr('Edit task and skills','작업 및 스킬 편집')}</button>
    <button id="compare-chart">${compare}</button></section>`);
  box.querySelector('#edit-route').onclick = () => editTask(ctx);
  box.querySelector('#compare-chart').onclick = () => action(async()=>{
    dialog(compare,chartComparison(await request('/api/chart/compare',{}),esc));
  });
}

function askDiscard(editor,question,discard) {
  const prompt = editor.parentElement.querySelector('#task-discard');
  const keep = prompt.querySelector('#task-keep');
  if (!prompt.hidden) return keep.click();
  const previous = editor.contains(document.activeElement) ? document.activeElement : editor.querySelector('#task-choice');
  prompt.querySelector('#task-question').textContent = question;
  editor.hidden = true;
  prompt.hidden = false;
  keep.onclick = ()=>{
    prompt.hidden = true;
    editor.hidden = false;
    previous.focus();
  };
  prompt.querySelector('#task-drop').onclick = ()=>{
    keep.click();
    discard();
  };
  keep.focus();
}

export function bindRoutingClose(modal,button,close,isBusy) {
  function requestClose(event) {
    if (isBusy()) return event.preventDefault();
    const editor = modal.querySelector('#task-editor[data-dirty]');
    if (!editor) {
      if (event.type==='click') close();
      return;
    }
    event.preventDefault();
    askDiscard(editor,tr('Discard unapplied routing edits?','적용하지 않은 작업 경로 수정을 버릴까요?'),close);
  }
  button.onclick = modal.oncancel = requestClose;
}

function editTask({id,d,dialog,action,request,esc,apply,simulate}) {
  let draft = structuredClone(d);
  dialog(tr('Task routing','작업 경로')+' · '+id,`<section class="route-editor" id="task-editor">
    <label>${tr('Standing instruction','상시 지침')} · AGENTS.md<textarea rows="3" id="task-rule"></textarea></label>
    <label>${tr('Handle this task with','작업 처리 방식')}<select id="task-choice"></select></label>
    <small>${tr('Use an existing connection for independent review.','독립 검토에는 기존 연결을 사용하세요.')}</small>
    <details id="task-library"><summary>${tr('Assign a versioned skill','버전별 스킬 할당')}</summary>
      <p>${tr('References leave tool and resource access unchanged. Edit a procedure by creating a new version.',
        '도구 및 리소스 접근 권한은 유지됩니다. 절차를 수정하려면 새 버전을 만드세요.')}</p>
      <label>${tr('Shared library','공유 라이브러리')}<select id="task-ref"></select></label>
      <div class="route-actions">
        <button class="outline" id="assign-ref">${tr('Assign','할당')}</button>
        <button class="outline" id="copy-ref">${tr('Edit as new version','새 버전으로 편집')}</button>
      </div>
      <label>${tr('Skill ID','스킬 ID')}<input id="task-key" placeholder="chart"></label>
      <label>${tr('Version','버전')}<input id="task-version" placeholder="1.0"></label>
      <label>SKILL.md<textarea id="task-content" rows="5" placeholder="---&#10;description: …&#10;---&#10;…"></textarea></label>
      <button id="create-ref" class="outline">${tr('Create and assign','만들고 할당')}</button>
    </details>
    <button id="remove-ref" hidden>${tr('Unassign selected reference','선택한 참조 할당 해제')}</button>
    <div class="route-actions"><button class="outline" id="task-preview">${tr('Preview','미리보기')}</button>
      <button id="task-apply" class="primary" disabled>${tr('Apply edits','수정 적용')}</button>
      <button id="task-simulate" class="primary" disabled>${tr('Simulate','시뮬레이션')}</button></div>
    <div id="task-report" aria-live="polite"></div></section>
    <section id="task-discard" class="route-editor" hidden role="alertdialog" aria-labelledby="task-question">
      <strong id="task-question"></strong>
      <div class="route-actions">
        <button class="outline" id="task-keep">${tr('Keep editing','계속 편집')}</button>
        <button id="task-drop">${tr('Discard','버리기')}</button>
      </div>
    </section>`);
  const root = document.querySelector('#task-editor');
  const get = key=>root.querySelector('#'+key);
  const select = get('task-choice'), rule = get('task-rule'), ref = get('task-ref');
  const confirm = get('task-apply'), run = get('task-simulate'), report = get('task-report');
  let options, refs, dirty = false, revision = 0;
  const selected = ()=>options[select.value];
  // Uncreated skill edits need protection but do not change the previewed design.
  const fields = [get('task-key'),get('task-version'),get('task-content')];
  const values = ()=>fields.map(field=>field.value);
  let baseline = values();
  const pending = ()=>fields.some((field,i)=>field.value!==baseline[i]);
  const markDirty = ()=>root.toggleAttribute('data-dirty',dirty || pending());
  for (const field of fields) field.oninput = markDirty;
  function guardSkill(question,proceed) {
    if (pending()) askDiscard(root,question,proceed);
    else proceed();
  }
  function invalidate() {
    revision++;
    markDirty();
    report.replaceChildren();
    confirm.disabled = run.disabled = true;
    get('remove-ref').hidden = selected().kind!=='skill' || !Object.hasOwn(draft.agents[id].skill_refs || {},selected().skill);
  }
  function refresh(route) {
    options = routes(draft,id);
    select.innerHTML = picker(options,route,esc);
    refs = Object.entries(draft.skill_library || {}).flatMap(([key,versions])=>Object.keys(versions).map(v=>[key,v]));
    ref.innerHTML = refs.map(([key,v],i)=>`<option value="${i}">${esc(key+version(v))}</option>`).join('');
    ref.disabled = get('assign-ref').disabled = get('copy-ref').disabled = !refs.length;
    invalidate();
  }
  rule.value = draft.agents[id].role;
  rule.oninput = ()=>{ draft.agents[id].role = rule.value; dirty = true; invalidate(); };
  select.onchange = invalidate;
  refresh();
  function assign(key,v,content) {
    draft = assignReference(draft,id,key,v,content);
    if (content!==undefined) baseline = values();
    dirty = true;
    refresh({kind:'skill',skill:key});
    get('task-library').open = false;
  }
  get('assign-ref').onclick = ()=>action(()=>assign(...refs[ref.value]));
  get('create-ref').onclick = ()=>action(()=>assign(get('task-key').value.trim(),get('task-version').value.trim(),get('task-content').value));
  get('copy-ref').onclick = ()=>guardSkill(tr('Discard the unfinished skill and copy this version?',
    '작성 중인 스킬을 버리고 이 버전을 복사할까요?'),()=>{
    const [key,v] = refs[ref.value];
    get('task-key').value = key;
    get('task-version').value = '';
    get('task-content').value = draft.skill_library[key][v];
    baseline = values();
    markDirty();
    get('task-version').focus();
  });
  get('remove-ref').onclick = ()=>{
    delete draft.agents[id].skill_refs[selected().skill];
    dirty = true;
    refresh();
  };
  get('task-preview').onclick = ()=>action(async()=>{
    invalidate();
    const before = revision;
    const result = await request('/api/skills/preview',{design:draft,agent:id,route:choice(selected())});
    if (before!==revision || !root.isConnected) return;
    report.innerHTML = previewHTML(result,esc);
    confirm.disabled = !dirty;
    run.disabled = false;
    run.textContent = dirty ? tr('Apply and simulate','적용 후 시뮬레이션') : tr('Simulate','시뮬레이션');
  });
  confirm.onclick = ()=>guardSkill(tr('Discard the unfinished skill and apply the previewed edits?',
    '작성 중인 스킬을 버리고 미리 본 수정 사항을 적용할까요?'),()=>apply(draft));
  run.onclick = ()=>guardSkill(tr('Discard the unfinished skill and simulate the previewed design?',
    '작성 중인 스킬을 버리고 미리 본 설계로 시뮬레이션할까요?'),()=>{
    const route = choice(selected());
    if (dirty) apply(draft);
    simulate(route.kind==='handoff' ? [id,route.target] : [id],route);
  });
}
