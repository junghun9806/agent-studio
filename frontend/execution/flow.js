// Opposite directions use opposite sides of the stack. Keep arrows horizontal
// at the card boundary even when the diagram stretches on a wide screen.
function route(from, to, pitch, basis) {
  const side = from <= to ? 1 : -1;
  const port = 200 + 100 * side;
  const offset = {observed: 0, simulated: 7, planned: -7}[basis];
  const start = (from + .5) * pitch + 11 + offset;
  const end = (to + .5) * pitch - 11 + offset;
  const span = Math.abs(to - from);
  const bend = port + side * (span ? 115 - 83 / span : 50);
  const tip = port + 9 * side;
  return {
    path: `M${port} ${start} C${bend} ${start} ${bend} ${end} ${tip} ${end}`,
    arrow: `M${port} ${end} l${side * 10} -5 v10 Z`
  };
}

export function flow(root, {projection, cursor, selected, select, drill, seek, tr, esc, zoom}) {
  const {nodes, edges, agents, events} = projection;
  if (!nodes.length) {
    root.innerHTML = `<p class="ex-flow-empty">${tr('No participants at this event.', '이 이벤트에는 참여자가 없습니다.')}</p>`;
    return;
  }
  const basis = {
    simulated: tr('Simulated', '시뮬레이션'),
    observed: tr('Observed', '관측'),
    planned: tr('Planned', '계획')
  };
  const detail = zoom >= 1.3;
  const pitch = detail ? 112 : zoom < .8 ? 78 : 90;
  const height = pitch * nodes.length;
  const index = new Map(nodes.map((n, i) => [n.id, i]));
  const members = new Map(agents.map(a => [a.id, a]));
  const sizes = new Map(projection.groups.map(g => [g.id, g.agents.length]));
  const steps = new Map();
  for (const e of events) {
    if (e.type === 'step' && e.basis !== 'planned') steps.set(e.agent, (steps.get(e.agent) || 0) + 1);
  }
  const chosen = nodes.find(n => n.agents.includes(selected))?.id;
  const current = events.at(-1);
  const active = new Set();
  const links = edges.map(e => {
    const from = index.get(e.source), to = index.get(e.target);
    if (e.seq === cursor) {
      active.add(e.source);
      active.add(e.target);
    }
    const related = chosen === e.source || chosen === e.target;
    const rank = e.seq === cursor ? 2 : related ? 1 : 0;
    const label = `${esc(nodes[from].label)} → ${esc(nodes[to].label)}`;
    const {path, arrow} = route(from, to, pitch, e.basis);
    const dim = chosen && !rank ? ' ex-flow-dim' : '';
    return {
      seq: e.seq, rank,
      line: `<g data-basis="${e.basis}" data-flow-link="${e.seq}" class="${dim}">
        <path class="ex-flow-line" d="${path}" stroke-width="${rank ? 3 : 2}"/>
        ${rank === 2 ? `<path class="ex-flow-pulse" d="${path}" pathLength="100"/>` : ''}
        <path d="${arrow}" fill="currentColor"/>
      </g>`,
      row: `<button type="button" data-flow-edge="${e.seq}" data-basis="${e.basis}" aria-current="${rank === 2}"
        aria-label="${label}, ${basis[e.basis]} ×${e.count}, ${tr('Jump to event', '이벤트로 이동')} #${e.seq}">
        <span>${label}</span><small>${basis[e.basis]} · ×${e.count}</small><b>#${e.seq}</b>
      </button>`
    };
  });
  const cards = nodes.map((node, i) => {
    const group = node.kind === 'group';
    const external = node.kind === 'external';
    const member = members.get(node.label);
    const kind = group ? tr('Group', '그룹') : external ? tr('External', '외부')
      : member?.temporary ? tr('Temporary', '임시') : tr('Agent', '에이전트');
    const count = group ? ` · ${sizes.get(node.label)} ›` : '';
    const extra = member?.groups.join(' · ') || tr('Ungrouped', '그룹 없음');
    const tag = external ? 'div' : 'button';
    const action = external ? '' : group ? `type="button" aria-label="${tr('Open group', '그룹 열기')} ${esc(node.label)}"`
      : `type="button" aria-pressed="${chosen === node.id}"`;
    const here = active.has(node.id) || node.agents.includes(current?.agent);
    return `<${tag} class="ex-flow-card" ${action} data-flow-node="${esc(node.id)}" data-kind="${node.kind}"
      data-active="${here}" style="top:${i * pitch + 10}px;height:${pitch - 20}px">
      <small>${kind}${count}${here ? ' · #' + cursor : ''}</small>
      <strong title="${esc(node.label)}">${esc(node.label)}</strong>
      ${detail && member && !external ? `<small title="${esc(extra)}">${tr('Steps', '단계')} ${steps.get(node.label) || 0} · ${esc(extra)}</small>` : ''}
    </${tag}>`;
  });
  root.innerHTML = `<div class="ex-flow">
    <div class="ex-flow-map" data-flow-scroll="map" tabindex="0" role="region" aria-label="${tr('Participants', '참여자')}">
      <div class="ex-flow-stack" style="height:${height}px">
        <svg aria-hidden="true" viewBox="0 0 400 ${height}" preserveAspectRatio="none">
          ${links.sort((a,b) => a.rank - b.rank).map(l => l.line).join('')}
        </svg>${cards.join('')}
      </div>
    </div>
    <div class="ex-flow-list"><strong>${tr('Handoffs', '인계')}</strong>
      <small>${links.length ? tr('Select a route to jump to its latest event.', '경로를 선택하면 마지막 이벤트로 이동합니다.')
        : tr('No handoffs yet.', '아직 인계가 없습니다.')}</small>
      <div data-flow-scroll="routes">${links.sort((a,b) => b.seq - a.seq).map(l => l.row).join('')}</div>
    </div>
  </div>`;
  for (const button of root.querySelectorAll('button[data-flow-node]')) {
    const node = nodes[index.get(button.dataset.flowNode)];
    button.onclick = () => {
      if (node.kind === 'group') drill(node.label);
      else select(selected === node.label ? null : node.label);
    };
  }
  for (const button of root.querySelectorAll('[data-flow-edge]')) {
    button.onclick = () => seek(Number(button.dataset.flowEdge));
  }
}
