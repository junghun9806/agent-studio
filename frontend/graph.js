import { t } from './i18n.js';
export const width = 194, height = 124;
export const clamp = v => Math.min(100000, Math.max(0, v));
export const nodes = d => ({...d.agents, ...d.channels});
export const agent = (d,id) => Object.hasOwn(d.agents,id);

// Preserve source order and leave the saved design untouched.
export function sidebarTree(d) {
  const ids = Object.keys(d.groups);
  const children = new Map(ids.map(id => [id, []]));
  const members = new Set();
  for (const id of ids) {
    const parent = d.groups[id].parent;
    if (parent !== id && Object.hasOwn(d.groups,parent)) children.get(parent).push(id);
  }
  const seen = new Set();
  function visit(id) {
    if (seen.has(id)) return null;
    seen.add(id);
    const direct = [...new Set([...(d.groups[id].agents || []), ...(d.groups[id].membership_only || [])])]
      .filter(member => agent(d,member));
    direct.forEach(member => members.add(member));
    return {id, members:direct, children:children.get(id).map(visit).filter(Boolean)};
  }
  const roots = ids.filter(id => !Object.hasOwn(d.groups,d.groups[id].parent) || d.groups[id].parent === id)
    .map(visit);
  for (const id of ids) if (!seen.has(id)) roots.push(visit(id));
  return {roots, ungrouped:Object.keys(d.agents).filter(id => !members.has(id))};
}

// Follow parent IDs without modifying the design. Only the repeated suffix is a cycle.
export function groupDiagnostics(d) {
  const ids = Object.keys(d.groups);
  const completed = new Set(), found = [];
  const order = new Map(ids.map((id, index) => [id, index]));
  for (const start of ids) {
    const path = [], positions = new Map();
    let id = start;
    while (Object.hasOwn(d.groups, id) && !completed.has(id) && !positions.has(id)) {
      positions.set(id, path.length);
      path.push(id);
      const parent = d.groups[id].parent;
      if (parent != null && parent !== '' && !Object.hasOwn(d.groups, parent))
        found.push({kind:'missing-parent', groupId:id, parentId:parent});
      id = parent;
    }
    if (positions.has(id)) {
      const groupIds = path.slice(positions.get(id)).sort((a,b) => order.get(a)-order.get(b));
      found.push({kind:'cycle', groupIds});
    }
    path.forEach(group => completed.add(group));
  }
  return found.sort((a,b) => order.get(a.kind === 'cycle' ? a.groupIds[0] : a.groupId) -
    order.get(b.kind === 'cycle' ? b.groupIds[0] : b.groupId));
}

// One occurrence per group path, even when an agent belongs to several teams.
export function searchOccurrences(d, query) {
  const term = query.trim().toLocaleLowerCase();
  if (!term) return [];
  const all = [];
  function visit(node, path) {
    const groups = [...path, node.id];
    for (const id of node.members) all.push({id, groups});
    node.children.forEach(child => visit(child, groups));
  }
  const tree = sidebarTree(d);
  tree.roots.forEach(root => visit(root, []));
  tree.ungrouped.forEach(id => all.push({id, groups:[]}));
  const named = all.map(({id, groups}) => ({
    id, groups, key:JSON.stringify([groups,id]),
    path:[...groups.map(group => d.groups[group].name || group),
      ...(groups.length ? [] : [t("Ungrouped")]), d.agents[id].name || id].join(' / ')
  }));
  const counts = new Map();
  for (const occurrence of named) counts.set(occurrence.path,(counts.get(occurrence.path) || 0) + 1);
  return named.filter(({id}) => (d.agents[id].name || id).toLocaleLowerCase().includes(term) || id.toLocaleLowerCase().includes(term))
    .map(occurrence => ({...occurrence, display:occurrence.path +
      (counts.get(occurrence.path) > 1 ? ` (${occurrence.key})` : '')}));
}

export function route(d, source, target, index = -1) {
  const other = d.connections.filter((_,i) => i !== index);
  if (source === target) return t("Choose a different node.");
  if (!agent(d,target) && (!agent(d,source) || target === 'webchat'))
    return t("Channels cannot connect to each other or send to WebChat.");
  if (other.some(e => e.source === source && e.target === target))
    return t("Connection already exists.");
  if (!agent(d,source) && other.some(e => e.source === source))
    return t("Each channel can have only one receiving agent.");
  return '';
}

export function removeNode(d,id) {
  delete d.agents[id];
  delete d.channels[id];
  for (const group of Object.values(d.groups)) {
    if (group.entry_agent === id) delete group.entry_agent;
    for (const key of ['agents','membership_only']) {
      if (group[key]) group[key] = group[key].filter(a => a !== id);
    }
  }
  d.connections = d.connections.filter(e => e.source !== id && e.target !== id);
}

// Canvas ownership is by root order, not by label or nested group coordinates.
// The projection is ephemeral: folding never alters agents, groups or connections.
export function departmentProjection(d, folded = new Set(), positions = nodes(d)) {
  const roots = sidebarTree(d).roots, owner = new Map(), departments = {};
  const members = node => [...node.members,...node.children.flatMap(members)];
  for (const root of roots) {
    const ids = [...new Set(members(root))];
    ids.forEach(id => { if (!owner.has(id)) owner.set(id,root.id); });
    departments[root.id] = {ids, owned:[], references:[]};
  }
  const visible = {...positions};
  let spare = Math.max(250,...Object.values(positions).map(p => p.x + width/2)) + 180;
  for (const root of roots) {
    const group = departments[root.id];
    group.owned = group.ids.filter(id => owner.get(id) === root.id);
    group.references = group.ids.filter(id => owner.get(id) !== root.id);
    const cards = group.owned.map(id => positions[id]).filter(Boolean);
    const left = cards.length ? Math.min(...cards.map(p => p.x-width/2))-20 : spare;
    const right = cards.length ? Math.max(...cards.map(p => p.x+width/2))+20 : spare+width+40;
    const top = cards.length ? Math.min(...cards.map(p => p.y-height/2))-64 : 120;
    const bottom = cards.length ? Math.max(...cards.map(p => p.y+height/2))+20 : top+height+84;
    if (!cards.length) spare = right+40;
    group.rect = {x:(left+right)/2,y:(top+bottom)/2,w:right-left,h:bottom-top};
    group.header = {x:left+Math.min((right-left)/2,width/2+10),y:top+23,w:Math.min(right-left,width+20),h:42};
    if (folded.has(root.id)) group.owned.forEach(id => delete visible[id]);
  }
  const endpoint = id => owner.has(id) && folded.has(owner.get(id))
    ? departments[owner.get(id)].header : positions[id];
  return {owner,departments,visible,endpoint};
}

// The first direct membership in tree order owns the card. Folding a second
// membership never hides it. Only the outermost folded ancestor receives edges.
export function canvasProjection(d, folded = new Set(), positions = nodes(d)) {
  const p = departmentProjection(d,folded,positions);
  const memberships = new Map(), owners = new Map(), endpoints = new Map();
  // Reserve controls for every group, even when folded, so opening a team
  // never shifts its neighbours. Place children first, then grow parents up.
  const occupied = Object.values(positions).map(({x,y}) => ({x,y,w:width,h:height}));
  function placeHeader(group, children) {
    const {rect,header,references} = group;
    const band = {...header,h:header.h + (references.length ? 34 : 0)};
    const bottom = rect.y+rect.h/2;
    let top = rect.y-rect.h/2;
    for (const child of children) {
      const r = p.departments[child.id].rect;
      top = Math.min(top,r.y-r.h/2-band.h-6);
    }
    // Visit obstacles from bottom to top. After moving above one, the
    // header cannot intersect any previously visited obstacle.
    const obstacles = occupied.filter(r => Math.abs(r.x-band.x) < (r.w+band.w)/2+4)
      .sort((a,b) => (b.y-b.h/2)-(a.y-a.h/2));
    for (const r of obstacles) {
      if (top < r.y+r.h/2+4 && top+band.h+4 > r.y-r.h/2)
        top = r.y-r.h/2-4-band.h;
    }
    occupied.push({...band,y:top+band.h/2});
    header.y = top+header.h/2;
    // A reference-only team has a link instead of a local agent card.
    rect.h = !group.owned.length && group.references.length && !children.length
      ? band.h : bottom-top;
    rect.y = top+rect.h/2;
  }
  function visit(node, ancestors) {
    const path = [...ancestors,node.id];
    for (const id of node.members) {
      if (!memberships.has(id)) {
        memberships.set(id,[]);
        owners.set(id,path);
      }
      memberships.get(id).push(node.id);
    }
    const ids = [...new Set([...node.members,...node.children.flatMap(child => visit(child,path))])];
    const parent = ancestors.at(-1);
    if (parent !== undefined) {
      const owned = ids.filter(id => owners.get(id).includes(node.id));
      const references = ids.filter(id => !owners.get(id).includes(node.id));
      const cards = owned.map(id => positions[id]).filter(Boolean);
      const base = p.departments[ancestors[0]].rect;
      const left = cards.length ? Math.min(...cards.map(c => c.x-width/2))-12 : base.x-base.w/2+8;
      const right = cards.length ? Math.max(...cards.map(c => c.x+width/2))+12 : left+width+24;
      const top = cards.length ? Math.min(...cards.map(c => c.y-height/2))-42 : base.y-base.h/2+46;
      const bottom = cards.length ? Math.max(...cards.map(c => c.y+height/2))+12 : top+height+64;
      const rect = {x:(left+right)/2,y:(top+bottom)/2,w:right-left,h:bottom-top};
      const header = {x:left+Math.min((right-left)/2,width/2+10),y:top+21,w:Math.min(right-left,width+20),h:42};
      p.departments[node.id] = {ids,owned,references,rect,header,parent};
    }
    const group = p.departments[node.id];
    const members = new Set(ids);
    group.internal = [];
    d.connections.forEach(({source,target},i) => {
      if (members.has(source) && members.has(target)) group.internal.push(i);
    });
    return ids;
  }
  function layout(node) {
    // Reserve sibling card areas before positioning reference-only controls.
    const children = node.children.slice().sort((a,b) =>
      Number(!!p.departments[b.id].owned.length)-Number(!!p.departments[a.id].owned.length));
    children.forEach(layout);
    placeHeader(p.departments[node.id],children);
  }
  const {roots} = sidebarTree(d);
  roots.forEach(root => visit(root,[]));
  roots.forEach(layout);
  for (const [id,path] of owners) {
    const group = path.find(key => folded.has(key));
    if (group !== undefined) {
      delete p.visible[id];
      endpoints.set(id,p.departments[group].header);
    }
  }
  const endpoint = id => endpoints.get(id) ?? positions[id];
  const links = [];
  for (const [id,groups] of memberships) {
    if (groups.length < 2 || !p.visible[id]) continue;
    for (const group of groups) {
      let parent = group;
      while (parent !== undefined && !folded.has(parent)) parent = p.departments[parent].parent;
      if (parent === undefined) links.push({group,id});
    }
  }
  const routes = [], bySource = new Map();
  d.connections.forEach(({source,target},i) => {
    const a = endpoint(source), b = endpoint(target);
    // Missing endpoints remain individually inspectable in the detailed list.
    if (!a || !b) {
      routes.push({a,b,internal:false,indices:[i]});
      return;
    }
    if (!bySource.has(a)) bySource.set(a,new Map());
    const targets = bySource.get(a);
    if (!targets.has(b)) {
      const bundle = {a,b,internal:a === b,indices:[]};
      targets.set(b,bundle);
      routes.push(bundle);
    }
    targets.get(b).indices.push(i);
  });
  return {...p,memberships,owners,links,endpoint,routes};
}

export function bounds(items) {
  const entries = Object.values(items);
  if (!entries.length) entries.push({x: 250, y: 170});
  let x = Infinity, y = Infinity, right = -Infinity, bottom = -Infinity;
  for (const p of entries) {
    const w = p.w ?? width, h = p.h ?? height;
    x = Math.min(x, p.x - w/2);
    y = Math.min(y, p.y - h/2);
    right = Math.max(right, p.x + w/2);
    bottom = Math.max(bottom, p.y + h/2);
  }
  return {x,y,w:right-x,h:bottom-y};
}

export function camera(items,w,h) {
  const b = bounds(items);
  const z = Math.min(1.34, Math.max(0.001, (w-72)/b.w), Math.max(0.001, (h-180)/b.h));
  return {z, x:w/2 - (b.x + b.w/2)*z, y:h/2 - (b.y + b.h/2)*z};
}

// Fit a projected boundary inside an explicit unobstructed canvas rectangle.
export function focusCamera(items, rect) {
  const b = bounds(items);
  const w = rect.right - rect.left, h = rect.bottom - rect.top;
  if (w <= 0 || h <= 0) return null;
  const z = Math.min(1.34, w / b.w, h / b.h);
  return {z, x:(rect.left + rect.right)/2 - (b.x + b.w/2)*z,
    y:(rect.top + rect.bottom)/2 - (b.y + b.h/2)*z};
}

export const clampZoom = z => Math.max(.001,Math.min(3,z));

export function zoomAt(view,x,y,z) {
  return {x:x-(x-view.x)*z/view.z, y:y-(y-view.y)*z/view.z, z};
}

export function revealBounds(w,h) {
  const tall = h > 310;
  return {left:12, right:w-12, top:tall ? 80 : 8, bottom:tall ? h-130 : h-8};
}

// The rectangle is in canvas pixels; node positions and the saved design never change.
export function reveal(view, node, rect) {
  const w = rect.right - rect.left, h = rect.bottom - rect.top;
  if (!node || !view || !Number.isFinite(view.z) || view.z <= 0 || w <= 0 || h <= 0) return view;
  const nw = node.w ?? width, nh = node.h ?? height;
  const z = Math.min(view.z, w / nw, h / nh);
  if (z !== view.z) return {z, x:(rect.left + rect.right)/2 - node.x*z,
    y:(rect.top + rect.bottom)/2 - node.y*z};
  const left = view.x + (node.x - nw/2)*z, top = view.y + (node.y - nh/2)*z;
  const dx = left < rect.left ? rect.left - left : left + nw*z > rect.right ? rect.right - left - nw*z : 0;
  const dy = top < rect.top ? rect.top - top : top + nh*z > rect.bottom ? rect.bottom - top - nh*z : 0;
  return Math.abs(dx)>1e-9 || Math.abs(dy)>1e-9 ? {...view, x:view.x+dx, y:view.y+dy} : view;
}

export function edgePath(a,b,items) {
  const x = a.x + (a.w ?? width)/2 + 6, u = b.x - (b.w ?? width)/2 - 6;
  const obstructed = Object.values(items).some(p => p !== a && p !== b && p.x > x && p.x < u &&
    Math.abs(p.y-a.y-(b.y-a.y)*(p.x-x)/(u-x)) < (p.h ?? height)/2);
  if (u > x && !obstructed) {
    const mid = (x+u)/2;
    return `M${x},${a.y} C${mid},${a.y} ${mid},${b.y} ${u},${b.y}`;
  }
  const y = Math.abs(a.y-b.y)>height ? (a.y+b.y)/2 :
    (u>x ? Math.min(a.y,b.y)-104 : Math.max(a.y,b.y)+104);
  return `M${x},${a.y} C${x+32},${a.y} ${x+32},${y} ${x+8},${y}
    H${u-8} C${u-32},${y} ${u-32},${b.y} ${u},${b.y}`;
}

export function suggestedPath(d) {
  const first = Object.keys(d.channels)[0] ?? Object.keys(d.agents)[0];
  if (!first) return [];
  const path = [first];
  for (;;) {
    const next = d.connections.find(e => e.source === path.at(-1) && agent(d,e.target));
    if (!next || path.includes(next.target)) return path;
    path.push(next.target);
  }
}

// Project-local clipboard. Duplicate the induced subgraph without deployment access.
export function copyCards(d, ids) {
  const selected = new Set(ids);
  const cards = ids.map(id => {
    const person = agent(d,id);
    const card = structuredClone(person ? d.agents[id] : d.channels[id]);
    if (person) delete card.resource_access;
    else card.account = '';
    return {id, person, card};
  });
  const links = d.connections.filter(e=>selected.has(e.source) && selected.has(e.target))
    .map(({source,target,input,output})=>({source,target,input,output}));
  return {cards,links};
}

export function pasteCards(d, clip) {
  const taken = new Set([...Object.keys(nodes(d)),...Object.keys(d.groups)]);
  const ids = new Map();
  const existing = Object.values(nodes(d));
  const cards = clip.cards.map(({id,person,card})=>{
    let key;
    for (let n=1; ; n++) {
      const suffix = n===1 ? '-copy' : '-copy-'+n;
      key = id.slice(0,48-suffix.length)+suffix;
      if (!taken.has(key)) break;
    }
    taken.add(key);
    ids.set(id,key);
    const clone = structuredClone(card);
    clone.name = (clone.name || id)+' '+t('(copy)');
    return {key,person,clone};
  });
  // Translate the entire selection together, including near coordinate boundaries.
  let dx=0, dy=0;
  const free = (x,y) => cards.every(({clone:c})=>
    clamp(c.x+x)===c.x+x && clamp(c.y+y)===c.y+y &&
    !existing.some(p=>Math.abs(c.x+x-p.x)<width+12 && Math.abs(c.y+y-p.y)<height+12));
  for (let n=1; n<=Math.min(existing.length+1,64); n++) {
    const x=n*(width+24), y=n*(height+24);
    const offset = [[0,y],[x,0],[0,-y],[-x,0],[x,y],[-x,-y]].find(([a,b])=>free(a,b));
    if (offset) { [dx,dy]=offset; break; }
  }
  for (const {key,person,clone} of cards) {
    clone.x+=dx;
    clone.y+=dy;
    (person ? d.agents : d.channels)[key]=clone;
  }
  for (const link of clip.links) {
    d.connections.push({...link,source:ids.get(link.source),target:ids.get(link.target)});
  }
  return [...ids.values()];
}
