import {claimView} from './claim-views.js';
// The shell detaches the panel contents on every seek and live update.
// Reattach the same editor so unsaved values survive replay and tab changes.
const panels = new WeakMap();

export function claims(root, ctx) {
  const {record, request, tr, esc} = ctx;
  const url = '/api/claims/' + record.kind + '/' + encodeURIComponent(record.id);
  const cached = panels.get(root);
  if (cached?.url === url) {
    root.replaceChildren(cached.panel);
    cached.update(ctx);
    return;
  }

  const panel = root.ownerDocument.createElement('section');
  panel.className = 'ex-claims';
  root.replaceChildren(panel);
  const $ = selector => panel.querySelector(selector);
  let items = [], selected = ctx.claimId, busy = false;
  const state = {expanded:new Map()};
  let mode = ctx.claimId ? 'document' : 'overview';
  const modes = {overview:tr('Overview','개요'),river:tr('Evidence flow','근거 흐름'),
    document:tr('Document','문서'),hierarchy:tr('Hierarchy','계층 구조')};
  const kinds = {claim:tr('Claim','주장'), source:tr('Source','출처'),
    calculation:tr('Calculation','계산'), inference:tr('Inference','추론')};
  const relations = {supports:tr('Supports','뒷받침함'), contradicts:tr('Contradicts','반박함'),
    derived:tr('Used to derive','도출에 사용됨')};
  const inverse = {supports:tr('Supported by this item','이 항목이 뒷받침함'),
    contradicts:tr('Challenged by this item','이 항목이 반박함'), derived:tr('Derived from this item','이 항목에서 도출됨')};
  const options = entries => Object.entries(entries).map(([id,label]) =>
    `<option value="${id}">${label}</option>`).join('');
  const summary = item => `#${items.indexOf(item) + 1} · ${kinds[item.kind]} · ${esc(item.text.slice(0,100))}${item.text.length > 100 ? '…' : ''}`;
  panels.set(root, {url,panel,update(next) {
    ctx = next;
    const seq = $('[name=seq]');
    if (seq) seq.max = next.record.events.length;
    const seek = $('[data-claim-seek]');
    if (seek) seek.setAttribute('aria-current',String(Number(seek.dataset.claimSeek) === next.cursor));
  }});

  function tree(start, impact) {
    const nodes = new Map(items.map(item => [item.id,item]));
    const edges = new Map(items.map(item => [item.id,[]]));
    for (const item of items) {
      for (const ref of item.refs || []) {
        if (impact) edges.get(ref.id)?.push({id:item.id, relation:ref.relation});
        else edges.get(item.id).push(ref);
      }
    }
    // Shared inputs appear under every parent, but expand only once.
    const seen = new Set([start.id]);
    function branch(id, depth) {
      const children = edges.get(id);
      if (!children?.length) return '';
      return '<ul>' + children.map(ref => {
        const item = nodes.get(ref.id);
        const label = (impact ? inverse : relations)[ref.relation];
        if (!item) return `<li class="ex-claim-gap">${tr('Missing reference','참조 누락')} · ${esc(ref.id)}</li>`;
        const expand = !seen.has(item.id) && depth < 5;
        if (expand) seen.add(item.id);
        const more = !expand && edges.get(item.id).length ? tr(' · Select for more',' · 선택하여 더 보기') : '';
        return `<li><button data-claim-node="${esc(item.id)}" data-relation="${ref.relation}">
          <b>${label}${more}</b>${summary(item)}</button>${expand ? branch(item.id,depth+1) : ''}</li>`;
      }).join('') + '</ul>';
    }
    return branch(start.id,0);
  }

  function show(id) {
    const item = items.find(i => i.id === id);
    if (!item) return;
    selected = id;
    $('[data-claim-select]').value = id;
    // Follow only supporting links. A counterexample alone is not proof.
    const nodes = new Map(items.map(i => [i.id,i]));
    const visited = new Set();
    function reachesSource(node) {
      if (!node || visited.has(node.id)) return false;
      visited.add(node.id);
      return node.kind === 'source' || node.refs?.some(r =>
        r.relation !== 'contradicts' && reachesSource(nodes.get(r.id)));
    }
    const supported = reachesSource(item);
    $('[data-claim-detail]').innerHTML = `
      <div class="ex-claim-current">
        <small>${kinds[item.kind]} · ${item.origin === 'agent' ? esc(item.agent) : tr('Manual','직접 입력')}</small><strong>${esc(item.text)}</strong>
        ${item.locator ? `<small>${esc(item.locator)}</small>` : ''}
        ${item.seq ? `<button data-claim-seek="${item.seq}" aria-current="${ctx.cursor === item.seq}">${tr('Go to event','이벤트로 이동')} #${item.seq}</button>` : ''}
        ${supported ? '' : `<p class="ex-claim-gap">${tr('No supporting evidence leads to a source.','출처까지 이어지는 뒷받침 근거가 없습니다.')}</p>`}
      </div>
      <div class="ex-claim-columns">
        <section data-claim-tree="evidence"><h3>${tr('Evidence and objections','근거와 반론')}</h3>
          ${tree(item,false) || tr('No references','참조 없음')}</section>
        <section data-claim-tree="impact"><h3>${tr('Downstream impact','영향을 받는 항목')}</h3>
          ${tree(item,true) || tr('No other item cites this.','이 항목을 인용한 항목이 없습니다.')}</section>
      </div>`;
    const detail = $('[data-claim-detail]');
    const explore = $('[data-explore]');
    const layout = $('[data-layout]');
    layout.dataset.layout = mode;
    for (const button of panel.querySelectorAll('[data-mode]')) {
      button.setAttribute('aria-pressed',String(mode===button.dataset.mode));
    }
    explore.replaceChildren();
    if (mode !== 'overview') {
      claimView(explore,{items,selected,mode,state,show,summary,linkStatements,record:ctx.record,
        request,tr,esc,kinds,relations});
    }
    detail.scrollTop = 0;
    const seek = $('[data-claim-seek]');
    if (seek) seek.onclick = () => ctx.seek(item.seq);
  }

  function render(data) {
    if (!data.enabled) {
      panel.textContent = tr('Claims are off for this run. Enable them before starting a new run.',
        '이 실행에서는 주장 기록이 꺼져 있습니다. 새 실행을 시작하기 전에 켜세요.');
      return;
    }
    items = data.claims;
    panel.innerHTML = `
      <small>${tr('Reported entries for the entire run. Accuracy has not been verified.',
        '전체 실행에 대해 기록된 내용입니다. 정확성은 검증되지 않았습니다.')}</small>
      <div class="ex-claim-row">
        ${items.length ? `<select data-claim-select aria-label="${tr('Statement','진술')}">
          ${items.map(i => `<option value="${esc(i.id)}">${summary(i)}</option>`).join('')}</select>` :
          `<span>${tr('No entries yet. Start with a source.','기록이 없습니다. 출처부터 추가하세요.')}</span>`}
        <button class="primary" data-claim-add ${items.length >= 200 ? 'disabled' : ''}>${tr('Add entry','항목 추가')}</button>
        <button data-claim-refresh>${tr('Refresh','새로고침')}</button>
      </div>
      <div data-claim-editor></div>
      ${items.length ? `<div class="cv-tabs" role="group" aria-label="${tr('Claim view','주장 보기')}">
        ${Object.entries(modes).map(([key,label])=>`<button data-mode="${key}">${label}</button>`).join('')}</div>` : ''}
      <div data-layout><div data-explore></div><div data-claim-detail></div></div>`;
    for (const tab of panel.querySelectorAll('[data-mode]')) tab.onclick = () => {
      mode = tab.dataset.mode;
      show(selected);
    };
    $('[data-claim-add]').onclick = edit;
    $('[data-claim-refresh]').onclick = load;
    if (!items.length) return;
    $('[data-claim-select]').onchange = e => show(e.target.value);
    $('[data-claim-detail]').onclick = e => {
      const button = e.target.closest('[data-claim-node]');
      if (!button) return;
      show(button.dataset.claimNode);
      $('[data-claim-select]').focus();
    };
    show(items.find(i => i.id === selected)?.id ?? items.find(i => i.kind === 'claim')?.id ?? items[0].id);
  }

  function edit() {
    $('[data-claim-add]').disabled = $('[data-claim-refresh]').disabled = true;
    $('[data-claim-editor]').innerHTML = `<form><fieldset>
      <div class="ex-claim-columns">
        <label>${tr('Type','유형')}<select name="kind" data-claim-kind>${options(kinds)}</select></label>
        <label>${tr('Event number (optional)','이벤트 번호 (선택)')}<input name="seq" data-claim-seq type="number" min="1" max="${ctx.record.events.length}"></label>
      </div>
      <label>${tr('Statement','진술')}<textarea data-claim-text name="text" required maxlength="2000" rows="2"></textarea></label>
      <label>${tr('Location (optional)','위치 (선택)')}<input data-claim-locator name="locator" maxlength="512" placeholder="file.csv · B12"></label>
      ${items.length ? `<h3>${tr('How does each entry relate to the new statement? Choose up to 16.',
        '각 항목은 새 진술과 어떤 관계인가요? 최대 16개까지 선택하세요.')}</h3>
        <div class="ex-claim-refs">${items.map(i => `<label><span>${summary(i)}</span>
          <select data-claim-ref="${esc(i.id)}"><option value="">${tr('Unlinked','연결 안 함')}</option>${options(relations)}</select></label>`).join('')}</div>` : ''}
      <p role="alert" class="ex-claim-gap"></p>
      <div class="ex-claim-row"><button class="primary" data-claim-save>${tr('Save','저장')}</button>
        <button type="button" data-claim-cancel>${tr('Cancel','취소')}</button></div>
      </fieldset></form>`;
    const form = $('form');
    if (!items.length) form.elements.kind.value = 'source';
    form.elements.text.focus();
    $('[data-claim-cancel]').onclick = () => {
      form.remove();
      $('[data-claim-add]').disabled = $('[data-claim-refresh]').disabled = false;
      $('[data-claim-add]').focus();
    };
    form.onsubmit = async e => {
      e.preventDefault();
      if (busy) return;
      const {text,kind,locator,seq} = form.elements;
      const refs = Array.from(form.querySelectorAll('[data-claim-ref]')).filter(el => el.value)
        .map(el => ({id:el.dataset.claimRef, relation:el.value}));
      const error = $('[role=alert]');
      if (!text.value.trim()) {
        error.textContent = tr('Enter a statement.','진술을 입력하세요.');
        return;
      }
      if (refs.length > 16) {
        error.textContent = tr('Select at most 16 references.','참조는 최대 16개까지 선택하세요.');
        return;
      }
      const body = {id:'c-' + Date.now().toString(36) + '-' + Math.random().toString(36).slice(2),
        text:text.value.trim(), kind:kind.value, refs};
      if (locator.value.trim()) body.locator = locator.value.trim();
      if (seq.value) body.seq = seq.valueAsNumber;
      busy = $('fieldset').disabled = true;
      error.textContent = '';
      try {
        const data = await request(url,body);
        selected = body.id;
        render(data);
        $('[data-claim-select]')?.focus();
      } catch {
        error.textContent = tr('Could not save. Check the entry and retry.','저장하지 못했습니다. 입력 내용을 확인하고 다시 시도하세요.');
        form.querySelector('fieldset').disabled = false;
      } finally { busy = false; }
    };
  }

  async function load() {
    state.job = null;
    state.expanded.clear();
    panel.textContent = tr('Loading claims…','주장 불러오는 중…');
    try { render(await request(url)); }
    catch {
      panel.innerHTML = `<p>${tr('Could not load claims.','주장을 불러오지 못했습니다.')}</p><button>${tr('Retry','다시 시도')}</button>`;
      $('button').onclick = load;
    }
  }
  return load();
}

// Link only an unambiguous, verbatim statement in its own author's output.
export function linkStatements(pre, items, agent, open) {
  const text = pre.textContent;
  const ranges = [];
  for (const item of items) {
    if (item.kind !== 'claim' || (agent !== null && (item.origin !== 'agent' || item.agent !== agent))) continue;
    const start = text.indexOf(item.text);
    if (start < 0 || start !== text.lastIndexOf(item.text)) continue;
    ranges.push({start,end:start + item.text.length,item});
  }
  let offset = 0;
  const parts = [];
  for (const range of ranges.sort((a,b) => a.start-b.start)) {
    const {start,end,item} = range;
    if (ranges.some(other => other !== range && other.start < end && other.end > start)) continue;
    const button = pre.ownerDocument.createElement('button');
    button.className = 'ex-statement';
    button.dataset.statement = item.id;
    button.textContent = item.text;
    button.onclick = () => open(item.id);
    parts.push(text.slice(offset,start),button);
    offset = end;
  }
  if (parts.length) pre.replaceChildren(...parts,text.slice(offset));
}
