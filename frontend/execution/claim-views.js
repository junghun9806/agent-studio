import {membershipHistory} from './projection.js';

// The API only accepts references to earlier records. Ranks follow actual
// dependencies, including objections and multiple calculations in series.
export function graph(items, selected) {
  const ranks = new Map(), links = [];
  for (const item of items) {
    let depth = 0;
    for (const ref of item.refs) {
      if (!ranks.has(ref.id)) continue;
      links.push({from:ref.id,to:item.id,relation:ref.relation});
      depth = Math.max(depth, ranks.get(ref.id)+1);
    }
    ranks.set(item.id, depth);
  }
  const before = new Set([selected]), after = new Set([selected]);
  for (const edge of links) if (after.has(edge.from)) after.add(edge.to);
  for (const edge of [...links].reverse()) if (before.has(edge.to)) before.add(edge.from);
  return {ranks,links,before,after};
}

const colors = {derived:'#5175ef',supports:'#05977e',contradicts:'#d24660'};
function river(root,{items,selected,tr,esc,kinds,relations,state,show}) {
  const {ranks,links,before,after} = graph(items,selected);
  const related = id => (!state.impact && before.has(id)) || after.has(id);
  const columns = [];
  for (const item of items) {
    if ((state.focus || state.impact) && !related(item.id)) continue;
    (columns[ranks.get(item.id)] ??= []).push(item);
  }
  const layers = columns.filter(Boolean);
  const width = layers.length*258-34, height = Math.max(...layers.map(c=>c.length))*104+36;
  const positions = new Map();
  const cards = layers.map((column,i)=>column.map((item,j)=>{
    const x = 20+i*258, y = 18+(height-36)/column.length*(j+.5);
    positions.set(item.id,{x,y});
    return `<button class="cv-card" data-pick="${esc(item.id)}" data-kind="${item.kind}"
      aria-pressed="${selected===item.id}" style="left:${x}px;top:${y-41}px" title="${esc(item.text)}"
      data-dim="${!related(item.id)}"><small>#${items.indexOf(item)+1} · ${kinds[item.kind]}</small>
      <span>${esc(item.text)}</span></button>`;
  }).join('')).join('');
  const incoming = new Map();
  for (const link of links) {
    if (positions.has(link.from) && positions.has(link.to)) {
      if (!incoming.has(link.to)) incoming.set(link.to,[]);
      incoming.get(link.to).push(link.from);
    }
  }
  const paths = links.map(({from,to,relation})=>{
    const a = positions.get(from), target = positions.get(to);
    if (!a || !target) return '';
    const on = before.has(to) || after.has(from);
    if (state.focus && !on) return '';
    const inputs = incoming.get(to);
    const offset = (inputs.indexOf(from)-(inputs.length-1)/2)*Math.min(22,64/inputs.length);
    const b = {x:target.x,y:target.y+offset};
    const x = a.x+184, end = b.x-7;
    const lane = a.y > height/2 ? height-9 : 9;
    const d = b.x-a.x > 258
      ? `M${x} ${a.y} C${x+42} ${a.y} ${x+15} ${lane} ${x+55} ${lane} H${end-55} C${end-15} ${lane} ${end-42} ${b.y} ${end} ${b.y}`
      : `M${x} ${a.y} C${x+38} ${a.y} ${end-38} ${b.y} ${end} ${b.y}`;
    return `<g data-dim="${!on}" data-cv-edge="${relation}" stroke="${colors[relation]}" fill="none">
      <title>#${items.findIndex(n=>n.id===from)+1} · ${relations[relation]} → #${items.findIndex(n=>n.id===to)+1}</title>
      <path d="${d}" stroke-width="10" opacity=".15"/>
      <path d="${d}" stroke-width="2.5" class="cv-stream" stroke-dasharray="${relation==='contradicts'?'3 5':'12 4'}"/>
      <path d="M${end-2} ${b.y-5} l7 5 -7 5" stroke-width="2.5"/></g>`;
  }).join('');
  root.innerHTML = `<div class="cv-tools">${Object.entries(colors).map(([key,color])=>
    `<span style="--cv-color:${color}">${relations[key]}</span>`).join('')}
    <button data-route aria-pressed="${!!state.focus}">${tr('Selected paths only','선택 경로만')}</button>
    <button data-impact aria-pressed="${!!state.impact}">${tr('Downstream','후속 영향')} · ${after.size-1}</button>
    <button data-scale="-1" aria-label="${tr('Zoom out','축소')}">−</button><button data-scale="0">100%</button>
    <button data-scale="1" aria-label="${tr('Zoom in','확대')}">+</button></div>
    <div class="cv-viewport" tabindex="0"><div class="cv-map" style="width:${width}px;height:${height}px">
      <svg width="${width}" height="${height}" aria-hidden="true">${paths}</svg>${cards}</div></div>`;
  const viewport = root.querySelector('.cv-viewport'), map = viewport.firstChild;
  function scale(delta) {
    if (delta !== undefined) state.scale = delta ? Math.max(50,Math.min(150,state.scale+delta*10)) : 100;
    map.style.zoom = state.scale+'%';
    root.querySelector('[data-scale="0"]').textContent = state.scale+'%';
    const pos = positions.get(selected);
    viewport.scrollLeft = (pos.x+92)*state.scale/100-viewport.clientWidth/2;
    viewport.scrollTop = pos.y*state.scale/100-viewport.clientHeight/2;
  }
  scale(state.scale ? undefined : 0);
  for (const button of root.querySelectorAll('[data-scale]')) button.onclick = () => scale(+button.dataset.scale);
  root.querySelector('[data-route]').onclick = () => {state.focus = !state.focus; state.impact = false; show(selected);};
  root.querySelector('[data-impact]').onclick = () => {state.impact = !state.impact; state.focus = false; show(selected);};
  let drag;
  viewport.onpointerdown = e => {
    if (e.pointerType !== 'mouse' || e.button || e.target.closest('button')) return;
    viewport.setPointerCapture(e.pointerId);
    drag = [e.clientX+viewport.scrollLeft,e.clientY+viewport.scrollTop];
  };
  viewport.onpointermove = e => {
    if (drag) { viewport.scrollLeft = drag[0]-e.clientX; viewport.scrollTop = drag[1]-e.clientY; }
  };
  viewport.onlostpointercapture = () => {drag=null;};
}

function hierarchy(root,{items,selected,tr,esc,record,summary,state}) {
  const membership = membershipHistory(record,record.events);
  const groups = new Map((record.team?.groups ?? []).map(g=>[g.id,g]));
  const top = {children:new Map(),rows:[]};
  function branch(parent,key,label) {
    if (!parent.children.has(key)) parent.children.set(key,{label,children:new Map(),rows:[]});
    return parent.children.get(key);
  }
  function path(id) {
    const result = [];
    while (groups.has(id) && !result.includes(id)) {
      result.unshift(id);
      id = groups.get(id).parent;
    }
    return result;
  }
  for (const item of items) {
    let node = top;
    if (item.agent) {
      const ids = membership.get(item.seq)?.get(item.agent) ??
        [...groups.values()].filter(group=>group.agents.includes(item.agent)).map(g=>g.id);
      if (ids.length > 1) {
        const label = ids.map(id=>path(id).join(' / ')).join(' + ');
        node = branch(node,'shared:'+label,tr('Shared','공동 소속')+' · '+label);
      } else for (const id of path(ids[0])) node = branch(node,'group:'+id,id);
      node = branch(node,'agent:'+item.agent,item.agent);
    } else {
      node = branch(node,'manual',tr('Manual entries','직접 입력'));
      if (item.locator) node = branch(node,'file:'+item.locator,item.locator);
    }
    node.rows.push(item);
  }
  const {before,after} = graph(items,selected);
  let index = 0;
  function draw(node,depth=0) {
    let count = node.rows.length, active = node.rows.some(i=>i.id===selected);
    const children = [...node.children.values()].map(child=>{
      const sub = draw(child,depth+1);
      count += sub.count;
      active ||= sub.active;
      return sub.html;
    }).join('');
    const rows = node.rows.map(i=>{
      const tag = i.id===selected ? tr('Selected','선택됨') : before.has(i.id) ? tr('Upstream','근거·반론')
        : after.has(i.id) ? tr('Downstream','후속') : '';
      return `<button data-pick="${esc(i.id)}" aria-pressed="${i.id===selected}" data-dim="${!tag}">
        <small>${tag}</small>${summary(i)}</button>`;
    }).join('');
    const key = index++;
    return {active,count,html: depth ? `<details data-branch="${key}" ${active || (state.expanded.get(key) ?? depth===1) ? 'open':''}>
      <summary>${esc(node.label)} <small>${count}</small></summary>${children}${rows}</details>` : children+rows};
  }
  root.innerHTML = `<div class="cv-tools"><strong>${tr('Team and author','팀과 작성자')}</strong>
    <button data-expand>${tr('Expand all','모두 펼치기')}</button><button data-collapse>${tr('Collapse all','모두 접기')}</button></div>
    <div class="cv-tree">${draw(top).html}</div>`;
  const tree = root.querySelector('.cv-tree');
  const current = tree.querySelector('[aria-pressed=true]');
  if (current) tree.scrollTop = current.getBoundingClientRect().top-tree.getBoundingClientRect().top-130;
  const branches = root.querySelectorAll('details');
  for (const el of branches) el.ontoggle = () => state.expanded.set(+el.dataset.branch,el.open);
  root.querySelector('[data-expand]').onclick = () => branches.forEach(el=>el.open=true);
  root.querySelector('[data-collapse]').onclick = () => branches.forEach(el=>el.open=false);
}

function documentView(root,{items,selected,record,tr,esc,show,state,linkStatements,summary,request}) {
  const local = state.document;
  const entries = items.filter(i=>i.kind==='claim');
  root.innerHTML = `<div class="cv-tools">
    <strong>${tr('Document','문서')}</strong>
    <button data-paste>${tr('Paste text','본문 붙여넣기')}</button>
    ${local ? `<button data-clear>${tr('Clear text','본문 지우기')}</button>` : ''}
    </div><div data-local></div><div class="cv-paper"></div>`;
  const paper = root.querySelector('.cv-paper');
  const edit = root.querySelector('[data-local]');
  root.querySelector('[data-paste]').onclick = () => {
    edit.innerHTML = `<label>${tr('Local only. Cleared when this viewer closes.','브라우저에서만 사용하며 실행 보기 창을 닫으면 사라집니다.')}
      <textarea maxlength="500000" rows="5"></textarea></label>
      <button class="primary" data-apply>${tr('Match statements','주장 연결')}</button>
      <button data-cancel>${tr('Cancel','취소')}</button>`;
    const input = edit.querySelector('textarea');
    input.value = local || '';
    input.focus();
    edit.querySelector('[data-cancel]').onclick = () => edit.replaceChildren();
    edit.querySelector('[data-apply]').onclick = () => {
      state.document = input.value.trim();
      show(selected);
    };
  };
  const clear = root.querySelector('[data-clear]');
  if (clear) clear.onclick = () => {state.document=''; show(selected);};
  function display(steps) {
    const linked = new Set();
    paper.replaceChildren();
    for (const {agent,output} of steps) {
      const title = paper.ownerDocument.createElement('h3');
      title.textContent = agent || tr('Pasted text','붙여넣은 본문');
      const pre = paper.ownerDocument.createElement('div');
      pre.className = 'cv-prose';
      pre.textContent = output;
      linkStatements(pre,entries,agent,show);
      for (const button of pre.querySelectorAll('button')) {
        linked.add(button.dataset.statement);
        button.setAttribute('aria-current',String(button.dataset.statement===selected));
      }
      paper.append(title,pre);
    }
    const rest = entries.filter(i=>!linked.has(i.id));
    if (steps.length) paper.insertAdjacentHTML('afterbegin',`<small>${tr('Unique matches','고유 일치')} · ${linked.size} / ${entries.length}</small>`);
    if (rest.length || !steps.length) {
      paper.insertAdjacentHTML('beforeend',`<h3>${steps.length ? tr('No unique match','고유 일치 없음') : tr('Recorded statements','기록된 진술')}</h3>
        ${(steps.length ? rest : items).map(i=>`<button data-pick="${esc(i.id)}" aria-pressed="${i.id===selected}">${summary(i)}</button>`).join('')}`);
    }
    const current = paper.querySelector('[aria-current=true],[aria-pressed=true]');
    if (current) paper.scrollTop = current.getBoundingClientRect().top-paper.getBoundingClientRect().top-100;
  }
  if (local) display([{agent:null,output:local}]);
  else if (record.kind==='job') {
    paper.textContent = tr('Loading outputs…','출력 불러오는 중…');
    state.job ??= request('/api/openclaw/jobs/'+encodeURIComponent(record.id));
    state.job.then(job=>display(job.steps || [])).catch(()=>{
      state.job = null;
      display([]);
      paper.insertAdjacentHTML('afterbegin',`<small>${tr('Output unavailable','출력을 불러오지 못했습니다.')}</small>`);
    });
  } else display([]);
}

export function claimView(root,ctx) {
  const {mode,show} = ctx;
  ({river,hierarchy,document:documentView})[mode](root,ctx);
  root.onclick = e => {
    const pick = e.target.closest('[data-pick]');
    if (pick) {
      show(pick.dataset.pick);
      const current = root.querySelector('[data-pick][aria-pressed=true]');
      current?.focus({preventScroll:true});
    }
  };
}
