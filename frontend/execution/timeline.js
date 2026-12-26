import {membershipHistory} from './projection.js';

const views = new WeakMap();
const windowSize = 40;
const koreanStatus = {
  running:'실행 중', stopping:'중지 중', stopped:'중지됨', failed:'실패', succeeded:'성공',
  blocked:'차단', skipped:'생략', completed:'완료', working:'작업 중', final:'최종',
  direct:'직접 실행', skill:'스킬', handoff:'인계', confirmed:'확인됨', unknown:'알 수 없음',
  reuse:'재사용', register:'등록', remove:'제거', promote:'승격', retire:'퇴역'
};

// Keep one copy of each sequence per ancestor, even for internal transfers
// and agents shared by siblings. Preserve the old lane after a member leaves.
function lanes(record, projection, events, scope) {
  const groups = new Map();
  function group(id, parent) {
    groups.set(id, {id, parent, children:[], members:new Map(), events:new Set()});
  }
  group(null, null);
  for (const {id, parent} of projection.groups) group(id, parent);
  for (const g of groups.values()) {
    if (g.id !== null) groups.get(g.parent)?.children.push(g);
  }
  function mark(g, event) {
    while (g && !g.events.has(event)) {
      g.events.add(event);
      g = g.id === null ? null : groups.get(g.parent);
    }
  }
  function participant(agent, ids, event) {
    for (const id of ids.length ? ids : [null]) {
      const g = groups.get(id) ?? groups.get(null);
      if (!g.members.has(agent)) g.members.set(agent, new Set());
      if (event) {
        g.members.get(agent).add(event);
        mark(g, event);
      }
    }
  }
  for (const a of projection.agents) participant(a.id, a.groups);
  const history = membershipHistory(record, projection.events);
  for (const event of events) {
    for (const [agent, ids] of history.get(event.seq) ?? []) participant(agent, ids, event);
    mark(groups.get(event.group) ?? groups.get(null), event);
  }
  return groups.get(scope) ?? groups.get(null);
}

export function timeline(root, ctx) {
  const {record, projection, cursor, group, zoom, selected, tr, esc} = ctx;
  const compact = zoom < .8, detail = zoom >= 1.3;
  let state = views.get(root);
  if (!state || state.id !== record.id || state.kind !== record.kind || state.compact !== compact) {
    state = {id:record.id, kind:record.kind, compact, expanded:new Map()};
    views.set(root, state);
  }
  if (state.cursor !== cursor || state.scope !== group) {
    state.end = null;
    state.x = null;
    state.cursor = cursor;
    state.scope = group;
  }
  const total = projection.events.length;
  const end = state.end && state.end < total ? state.end : total;
  if (end === total) state.end = null;
  const start = Math.max(0, end - windowSize);
  const events = projection.events.slice(start, end);
  const top = lanes(record, projection, events, group);
  const types = {
    step:tr('Step','단계'), handoff:tr('Handoff','인계'), join:tr('Join','참여'),
    leave:tr('Leave','이탈'), status:tr('Status','상태'), plan:tr('Plan','계획'), evidence:tr('Evidence','근거')
  };
  const bases = {observed:tr('Observed','관측'), simulated:tr('Simulated','시뮬레이션'), planned:tr('Planned','예정')};
  const signs = {step:'●', handoff:'→', join:'+', leave:'−', status:'◆', plan:'◇', evidence:'↗'};
  const columns = new Map(events.map((e, index) => [e.seq, index + 2]));
  function chip(e, key) {
    const route = [e.source, e.target].filter(Boolean).join(' → ') || e.agent;
    const status = e.status && tr(e.status, koreanStatus[e.status] ?? koreanStatus.unknown);
    const info = [route, e.group, status, e.skill, e.ref && '#' + e.ref,
      e.tokens != null && e.tokens + tr(' tokens',' 토큰'), e.duration_ms != null && e.duration_ms + ' ms',
      e.round != null && tr('Round ','라운드 ') + e.round].filter(Boolean).join(' · ');
    const title = esc(['#' + e.seq, types[e.type], bases[e.basis], info].filter(Boolean).join(' · '));
    return `<button class="ex-tl-chip" style="grid-column:${columns.get(e.seq)}" data-basis="${esc(e.basis)}"
      data-ex-seq="${e.seq}" data-ex-key="${key}:${e.seq}" title="${title}" aria-label="${title}"
      ${cursor === e.seq ? 'aria-current="step"' : ''}><span>${signs[e.type]}${compact ? '' : ' ' + types[e.type]}</span>
      ${detail && info ? '<span>' + esc(info) + '</span>' : ''}</button>`;
  }
  const rows = [];
  function row(label, set, depth, key, attrs, icon, kind) {
    rows.push(`<div class="ex-tl-row ex-tl-${kind}">
      <button class="ex-tl-name" style="--depth:${Math.min(depth, 5)}" data-ex-key="${key}" ${attrs}
        title="${esc(label)}">${icon}<span>${esc(label)}</span><b>${set.size}</b></button>
      ${Array.from(set, e => chip(e, key)).join('')}</div>`);
  }
  const pending = [[top, 0]], seen = new Set();
  while (pending.length) {
    const [g, depth] = pending.pop();
    if (seen.has(g)) continue;
    seen.add(g);
    const id = esc(g.id ?? '');
    const open = state.expanded.get(g.id ?? '') ?? (depth === 0 || !compact);
    row(g.id ?? tr('All events','모든 이벤트'), g.events, depth, 'g:' + id,
      `data-ex-toggle="${id}" aria-expanded="${open}"`, open ? '▾' : '▸', 'group');
    if (!open) continue;
    for (const [agent, set] of g.members) {
      row(agent, set, depth + 1, 'a:' + id + ':' + esc(agent),
        `data-ex-agent="${esc(agent)}" aria-pressed="${agent === selected}"`, '•', 'agent');
    }
    for (let i = g.children.length - 1; i >= 0; i--) pending.push([g.children[i], depth + 1]);
  }
  root.innerHTML = `<section class="ex-timeline" aria-label="${tr('Timeline','타임라인')}">
    <div class="ex-tl-tools">
      ${Object.entries(bases).map(([basis,label]) => `<span data-basis="${basis}">${label}</span>`).join('')}
      ${total > windowSize ? `<div>
        <button data-page="back" ${!start ? 'disabled' : ''}>${tr('Earlier','이전')}</button>
        ${start + 1}–${end} / ${total}
        <button data-page="next" ${end === total ? 'disabled' : ''}>${tr('Later','다음')}</button></div>` : ''}
    </div>
    ${!total ? `<p>${tr('No events up to this point.','이 시점까지 이벤트가 없습니다.')}</p>` : ''}
    <div class="ex-tl-scroll" tabindex="0" style="--unit:${compact ? 40 : detail ? 180 : 92}px;--cols:${Math.max(1,events.length)}">
      <div class="ex-tl-row ex-tl-axis"><span>${tr('Event order','이벤트 순서')}</span>
        ${events.map(e => `<span ${e.seq === cursor ? 'aria-current="step"' : ''}>#${e.seq}</span>`).join('')}</div>
      ${rows.join('')}
    </div></section>`;
  const view = root.querySelector('.ex-timeline');
  const scroll = view.querySelector('.ex-tl-scroll');
  scroll.scrollTop = state.y ?? 0;
  scroll.scrollLeft = state.x ?? Math.max(0, scroll.scrollWidth - scroll.clientWidth);
  // Keep the latest column visible on resize only while following the end.
  // A user browsing older columns retains their horizontal position.
  if (typeof ResizeObserver !== 'undefined') {
    const observer = new ResizeObserver(() => {
      if (!scroll.isConnected) return observer.disconnect();
      if (state.x == null) scroll.scrollLeft = scroll.scrollWidth - scroll.clientWidth;
    });
    observer.observe(scroll);
  }
  scroll.onscroll = () => {
    if (!root.contains(scroll)) return;
    state.y = scroll.scrollTop;
    state.x = scroll.scrollLeft + scroll.clientWidth >= scroll.scrollWidth - 1 ? null : scroll.scrollLeft;
  };
  view.onclick = event => {
    const button = event.target.closest('button');
    if (!button) return;
    const {exToggle, exAgent, exSeq, page} = button.dataset;
    if (exAgent != null) return ctx.select(exAgent);
    if (exSeq != null) return ctx.seek(Number(exSeq));
    if (exToggle != null) state.expanded.set(exToggle, button.getAttribute('aria-expanded') !== 'true');
    else if (page) state.end = page === 'back' ? start : end + windowSize;
    else return;
    // Detached scroll containers report zero in Chromium.
    const {scrollLeft, scrollTop} = scroll;
    timeline(root, ctx);
    const next = root.querySelector('.ex-tl-scroll');
    next.scrollTop = scrollTop;
    if (!page) next.scrollLeft = scrollLeft;
    const focus = page ? root.querySelector('[data-page="' + page + '"]:enabled') ?? root.querySelector('[data-page]:enabled')
      : Array.from(root.querySelectorAll('[data-ex-toggle]')).find(b => b.dataset.exToggle === exToggle);
    focus?.focus({preventScroll:true});
  };
  scroll.onkeydown = event => {
    const button = event.target.closest('button');
    if (!button || !['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const row = button.parentElement;
    const destination = {ArrowLeft:button.previousElementSibling, ArrowRight:button.nextElementSibling,
      ArrowDown:row.nextElementSibling?.firstElementChild, ArrowUp:row.previousElementSibling?.querySelector('button')};
    destination[event.key]?.focus();
  };
}
