import {membershipHistory} from './projection.js';

// Resolve each descendant to the direct child of this scope. Membership in
// several such branches puts the event on a separate agent tile.
function branches(groups, scope) {
  const children = new Map();
  for (const {id,parent} of groups) {
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(id);
  }
  const result = new Map([[scope, null]]);
  for (const [parent, branch] of result) {
    for (const id of children.get(parent) ?? []) {
      if (!result.has(id)) result.set(id, branch ?? id);
    }
  }
  return result;
}

export function heatTiles({nodes, events, groups, breadcrumbs}, metric, record) {
  const measured = metric === 'tokens' || metric === 'duration_ms';
  const scope = breadcrumbs.at(-1) ?? null;
  const branch = branches(groups, scope);
  const history = membershipHistory(record, events);
  const tiles = new Map();
  const completed = new Set();
  function add(node) {
    const tile = {node, value:measured ? null : 0, missing:0, steps:0, sent:0};
    tiles.set(node.id, tile);
    return tile;
  }
  for (const node of nodes) if (node.kind !== 'external') add(node);
  for (const event of events) {
    if (event.basis === 'planned' || event.type === 'plan') continue;
    const sent = event.type === 'handoff';
    const agent = sent ? event.source : event.agent;
    const repeat = event.type === "step" && completed.has(agent);
    if (event.type === "step") completed.add(agent);
    const memberships = history.get(event.seq).get(agent);
    if (!memberships || (scope && !memberships.some(id => branch.has(id)))) continue;
    const paths = new Set(memberships.map(id => branch.get(id)).filter(Boolean));
    const child = paths.size === 1 && tiles.get('group:' + paths.values().next().value);
    const id = 'agent:' + agent;
    const tile = child || tiles.get(id) || add({kind:'agent', id, label:agent, historical:true});
    if (tile.node.historical) tile.at = event.type === 'leave' ? event.seq - 1 : event.seq;
    if (sent) tile.sent++;
    if (event.type === 'step') tile.steps++;
    if (measured) {
      if (event.type !== 'step') continue;
      if (Number.isFinite(event[metric])) tile.value = (tile.value ?? 0) + event[metric];
      else tile.missing++;
    } else if ((metric === 'repeats' && repeat) || metric === 'events' || (metric === 'steps' && event.type === 'step') ||
               (metric === 'handoffs' && sent)) tile.value++;
  }
  return [...tiles.values()];
}

export function heatmap(root, ctx) {
  const {tr, esc, projection, zoom, selected} = ctx;
  const labels = {
    events:tr('Events', '이벤트'), steps:tr('Steps', '단계'),
    repeats:tr('Repeat steps per agent', '에이전트별 반복 완료 단계'),
    handoffs:tr('Handoffs sent', '보낸 인계'), tokens:tr('Tokens', '토큰'),
    duration_ms:tr('Step time (ms)', '단계 소요 시간(ms)')
  };
  const metric = Object.hasOwn(labels, ctx.metric) ? ctx.metric : 'events';
  const tiles = heatTiles(projection, metric, ctx.record);
  const max = tiles.reduce((high, t) => Math.max(high, t.value ?? 0), 0);
  const partial = tiles.some(t => t.missing && t.value !== null);
  const unknown = tr('Unknown', '알 수 없음');
  const format = new Intl.NumberFormat(tr('en', 'ko')).format;
  const detail = zoom >= 1.3;
  const cells = tiles.map(({node, value, missing, steps, sent, at}, i) => {
    const group = node.kind === 'group';
    const level = value === null ? 'unknown' : value ? Math.ceil(value / max * 5) : 0;
    const amount = value === null ? unknown : (missing ? '≥ ' : '') + format(value);
    const caption = group ? tr('Group', '그룹') : node.historical ? tr('Go to #', '이동 #') + at : tr('Agent', '에이전트');
    const extra = labels.steps + ' ' + format(steps) + ' · ' + labels.handoffs + ' ' + format(sent);
    return `<button type="button" class="ex-heat-cell ex-heat-level-${level}" data-ex-heat="${esc(node.id)}"
      value="${i}" ${group ? '' : 'aria-pressed="' + (selected === node.label) + '"'}
      title="${esc(node.label)} · ${labels[metric]} ${amount} · ${extra}">
      <span>${caption}${group ? ' ↗' : ''}</span><b>${esc(node.label)}</b>
      <strong>${amount}</strong>${detail ? '<span>' + extra + '</span>' : ''}
    </button>`;
  });
  root.innerHTML = `<section class="ex-heat ${detail ? 'ex-heat-detail' : ''}">
    <div class="ex-heat-bar">
      <label>${tr('Metric','지표')}<select data-ex-metric>
        ${Object.entries(labels).map(([key, label]) =>
          `<option value="${key}" ${metric === key ? 'selected' : ''}>${label}</option>`).join('')}
      </select></label>
      ${max ? `<span>0 <i aria-hidden="true"></i> ${format(max)}</span>` : ''}
    </div>
    <p>${tr('Membership at each event. Plans excluded. Handoffs count once for the sender.', '이벤트 당시 소속 기준입니다. 계획은 제외하며 인계는 보낸 쪽에 한 번만 집계합니다.')}
      ${zoom < .8 ? tr('Shared agents appear separately.', '여러 그룹에 속한 에이전트는 별도로 표시합니다.') : ''}
      ${partial ? tr('≥ indicates a subtotal from reported steps.', '≥는 보고된 단계의 부분 합계입니다.') : ''}</p>
    <div class="ex-heat-grid">${cells.join('') || tr('No agents in this scope.', '이 범위에 에이전트가 없습니다.')}</div>
  </section>`;
  root.querySelector('[data-ex-metric]').onchange = e => ctx.setMetric(e.target.value);
  const grid = root.querySelector('.ex-heat-grid');
  grid.onclick = e => {
    const button = e.target.closest('[data-ex-heat]');
    if (!button) return;
    const {node, at} = tiles[button.value];
    if (node.historical) ctx.seek(at);
    if (node.kind === 'group') ctx.drill(node.label);
    else ctx.select(node.label);
  };
  grid.onkeydown = e => {
    if (!e.key.startsWith('Arrow') || e.altKey || e.ctrlKey || e.metaKey) return;
    const cols = getComputedStyle(grid).gridTemplateColumns.split(' ').length;
    const delta = {ArrowRight:1, ArrowLeft:-1, ArrowUp:-cols, ArrowDown:cols}[e.key];
    const next = grid.children[Number(e.target.value) + delta];
    e.preventDefault();
    e.stopPropagation();
    next?.focus();
  };
}
