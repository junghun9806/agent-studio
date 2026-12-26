// Resolve against the complete replay prefix before applying any visual filters.
// A repeated agent, matching skill name or neighboring handoff is never a link.
function resolve(event, index) {
  if (event.type !== 'evidence') return {state:'context'};
  const {ref, agent, skill, seq} = event;
  if (!Number.isSafeInteger(ref) || ref < 1 || ref >= seq || !index.has(ref))
    return {state:'missing'};
  const step = index.get(ref);
  if (!step || step.type !== 'step' || (step.agent && agent && step.agent !== agent)
    || (step.skill && skill && step.skill !== skill)
    || (step.round != null && event.round != null && step.round !== event.round))
    return {state:'ambiguous'};
  if (!agent || !step.agent || !skill || event.basis !== 'observed' || step.basis !== 'observed'
    || (event.status && event.status !== 'confirmed')) return {state:'missing'};
  return {state:'linked', step};
}

const pageSize = 36;
const preferences = new WeakMap();

export function lineage(root, ctx) {
  const {tr, esc, projection, selected, group, zoom, record} = ctx;
  const index = new Map();
  for (const event of projection.events)
    index.set(event.seq, index.has(event.seq) ? null : event);
  const visible = new Set(projection.visible);
  const rows = [];
  let linked = 0, unresolved = 0;
  for (const event of projection.events) {
    if (!Number.isSafeInteger(event.seq) || event.seq < 1) continue;
    if (!['step','handoff','plan','evidence'].includes(event.type)) continue;
    const ids = [event.agent, event.source, event.target].filter(Boolean);
    if (group && !ids.some(id => visible.has(id))) continue;
    if (selected && !ids.includes(selected)) continue;
    const result = resolve(event, index);
    if (result.state === 'linked') linked++;
    else if (event.type === 'evidence') unresolved++;
    rows.push({event, ...result});
  }
  rows.reverse();
  const scope = JSON.stringify([record.kind, record.id, group, selected]);
  let prefs = preferences.get(root);
  if (prefs?.scope !== scope) {
    prefs = {scope, filter:'all', page:0};
    preferences.set(root, prefs);
  }
  const filters = [
    ['all', tr('All','전체'), rows.length],
    ['linked', tr('Linked evidence','연결된 근거'), linked],
    ['unresolved', tr('Unresolved evidence','미확인 근거'), unresolved]
  ];
  const titles = {
    step:tr('Step','단계'), handoff:tr('Handoff','인계'),
    plan:tr('Plan','계획'), evidence:tr('Skill evidence','스킬 근거')
  };
  const bases = {
    observed:tr('Observed','관측'), simulated:tr('Simulated','가상 실행'), planned:tr('Planned','예정')
  };

  function agent(id, event, role) {
    if (!id) return tr('Unknown agent','에이전트 정보 없음');
    return `<button type="button" data-lineage-agent="${esc(id)}" data-ex-key="agent-${event.seq}-${role}"
      aria-pressed="${id === selected}">${esc(id)}</button>`;
  }

  function row({event:e, state, step}) {
    const actors = e.source || e.target
      ? `${agent(e.source,e,'from')} → ${agent(e.target,e,'to')}` : agent(e.agent,e,'actor');
    let note = '';
    if (step) note = `<button type="button" data-lineage-ref="${step.seq}" data-ex-key="ref-${e.seq}">
      ↳ ${tr('Referenced step','참조 단계')} #${step.seq}</button>`;
    else if (state === 'missing') note = tr('Insufficient evidence','근거 부족');
    else if (state === 'ambiguous') note = tr('Ambiguous reference','참조 불명확');
    else if (zoom < .8) note = '';
    else if (e.type === 'plan') note = tr('Plan only','계획 기록');
    else if (e.type === 'handoff') note = tr('Route only','경로 기록');
    const detail = zoom >= 1.3 ? [
      e.round != null && `${tr('Round','회차')} ${esc(String(e.round))}`,
      e.tokens != null && `${esc(String(e.tokens))} ${tr('tokens','토큰')}`,
      e.duration_ms != null && `${esc(String(e.duration_ms))} ms`
    ].filter(Boolean).join(' · ') : '';
    return `<li data-lineage-state="${state}">
      <button type="button" data-lineage-seq="${e.seq}" aria-current="${e.seq === ctx.cursor ? 'step' : 'false'}"
        aria-label="${tr('Seek to event','이벤트로 이동')} #${e.seq}">#${e.seq}</button>
      <div class="ex-lineage-info">
        <span>${titles[e.type]} · ${bases[e.basis]}</span>
        <div>${actors}${e.skill ? `<strong>${esc(e.skill)}</strong>` : ''}</div>
        ${detail ? `<small>${detail}</small>` : ''}
      </div>
      <span class="ex-lineage-note">${note}</span>
    </li>`;
  }

  function draw() {
    const filtered = prefs.filter === 'all' ? rows : rows.filter(({state}) =>
      prefs.filter === 'linked' ? state === 'linked' : state === 'ambiguous' || state === 'missing');
    const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
    prefs.page = Math.min(prefs.page, pages - 1);
    const start = prefs.page * pageSize;
    root.innerHTML = `<section class="ex-lineage ${zoom < .8 ? 'ex-lineage-compact' : ''}">
      <h2>${tr('Evidence trail','근거 추적')}</h2>
      <p>${tr('Only explicit skill references link to steps. Routes and plans cannot establish which content was used.',
        '스킬 근거가 명시적으로 참조한 단계만 연결합니다. 인계 경로와 계획만으로 사용한 내용을 알 수 없습니다.')}</p>
      <div class="ex-lineage-tools">
        ${filters.map(([key,label,count]) => `<button type="button" data-lineage-filter="${key}"
          aria-pressed="${prefs.filter === key}">${label} <b>${count}</b></button>`).join('')}
        ${selected ? `<button type="button" data-lineage-clear>${esc(selected)} · ${tr('Clear filter','필터 해제')} ×</button>` : ''}
      </div>
      ${linked + unresolved ? '' : `<p>${tr('No skill evidence recorded in this selection. Usage is unknown.',
        '현재 범위에 기록된 스킬 근거가 없어 사용 여부를 알 수 없습니다.')}</p>`}
      ${filtered.length ? `<ol data-ex-scroll>${filtered.slice(start,start + pageSize).map(row).join('')}</ol>`
        : `<p>${tr('No matching events at this replay position.','이 재생 위치에 해당하는 이벤트가 없습니다.')}</p>`}
      ${pages > 1 ? `<div class="ex-lineage-tools">
        <button type="button" data-lineage-page="-1" ${!start ? 'disabled' : ''}>${tr('Newer','더 최근 기록')}</button>
        <span aria-live="polite">${prefs.page + 1} / ${pages}</span>
        <button type="button" data-lineage-page="1" ${prefs.page + 1 === pages ? 'disabled' : ''}>${tr('Older','더 이전 기록')}</button>
      </div>` : ''}
    </section>`;
    root.querySelector('.ex-lineage').addEventListener('click', event => {
      const button = event.target.closest('button');
      if (!button) return;
      const d = button.dataset;
      if (d.lineageAgent) return ctx.select(d.lineageAgent === selected ? null : d.lineageAgent);
      if ('lineageClear' in d) return ctx.select(null);
      if (d.lineageRef || d.lineageSeq) {
        prefs.filter = 'all';
        prefs.page = 0;
        const seq = Number(d.lineageRef || d.lineageSeq);
        ctx.seek(seq);
        // A seek to the current cursor can skip the shell's normal redraw.
        if (root.contains(button)) draw();
        // Explicit navigation takes precedence over preserved replay scroll.
        root.scrollTop = 0;
        const list = root.querySelector('[data-ex-scroll]');
        if (list) list.scrollTop = 0;
        const destination = root.querySelector(`[data-lineage-seq="${seq}"]`);
        destination?.focus();
        destination?.scrollIntoView?.({block:'nearest'});
        return;
      }
      if (d.lineageFilter) {
        prefs.filter = d.lineageFilter;
        prefs.page = 0;
      } else if (d.lineagePage) prefs.page += Number(d.lineagePage);
      else return;
      draw();
      root.querySelector(d.lineageFilter ? '[data-lineage-filter][aria-pressed=true]' : '[data-lineage-seq]')?.focus();
    });
  }
  draw();
}
