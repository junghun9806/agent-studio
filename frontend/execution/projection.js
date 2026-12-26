// Rebuild from the execution snapshot on every seek. No current design state is used.
function membership(team, events, history) {
  const members = new Map();
  const groups = new Map();
  function include(id, temporary = false) {
    if (!members.has(id)) members.set(id, {id, groups:new Set(), temporary});
    return members.get(id);
  }
  for (const id of team?.agents ?? []) include(id);
  for (const {id, parent, agents} of team?.groups ?? []) {
    groups.set(id, {id, parent:parent ?? null, agents:new Set()});
    for (const agent of agents) include(agent).groups.add(id);
  }
  for (const group of groups.values()) {
    if (!groups.has(group.parent)) group.parent = null;
  }

  function remember(event) {
    if (!history) return;
    const participants = new Map();
    for (const id of [event.agent, event.source, event.target]) {
      if (members.has(id)) participants.set(id, [...members.get(id).groups]);
    }
    history.set(event.seq, participants);
  }
  for (const event of events) {
    const {type, agent, group, status, basis} = event;
    if (type === 'leave') remember(event);
    if (type === 'join' && agent && basis !== 'planned') {
      const member = include(agent, true);
      if (status === 'promote') member.temporary = false;
      if (groups.has(group)) member.groups.add(group);
    } else if (type === 'status' && status === 'promote' && basis !== 'planned' && members.has(agent)) {
      members.get(agent).temporary = false;
    } else if (type === 'leave' && agent && basis !== 'planned') {
      if (group) members.get(agent)?.groups.delete(group);
      else members.delete(agent);
    } else if (!team && (type === 'step' || type === 'handoff') && basis !== 'planned') {
      // Legacy records can establish participation without establishing any group.
      for (const id of [agent, event.source, event.target]) if (id) include(id);
    }
    if (type !== 'leave') remember(event);
  }
  return {members, groups};
}

// Timeline participants by sequence, with direct memberships at that event.
// Departures are attributed to the groups they just left.
export function membershipHistory(record, events) {
  const history = new Map();
  membership(record.team, events, history);
  return history;
}

function organization(team, events) {
  const {members, groups} = membership(team, events);
  // Multiple paths to one ancestor count once. Stop at an already visited
  // ancestor, including on malformed historical parent cycles.
  for (const member of members.values()) {
    member.groups = [...member.groups];
    for (let id of member.groups) {
      while (groups.has(id) && !groups.get(id).agents.has(member.id)) {
        const group = groups.get(id);
        group.agents.add(member.id);
        id = group.parent;
      }
    }
  }
  for (const group of groups.values()) group.agents = [...group.agents];
  return {agents:[...members.values()], groups};
}

// Traffic follows the displayed roster at the cursor. A group drill therefore
// includes prior handoffs of its current members, even before a transfer.
function diagram(events, visible, children) {
  const nodes = [], owners = new Map(), edges = new Map();
  function node(kind, label, agents) {
    const id = kind + ':' + label;
    nodes.push({id, kind, label, agents});
    for (const agent of agents) owners.set(agent, id);
  }

  // Keep agents shared by sibling groups separate so their traffic and
  // metrics are never assigned arbitrarily or counted twice.
  const assigned = new Map();
  for (const child of children) {
    for (const id of child.agents) assigned.set(id, assigned.has(id) ? null : child.id);
  }
  for (const child of children) {
    node('group', child.id, child.agents.filter(id => assigned.get(id) === child.id));
  }
  for (const id of visible) if (!owners.has(id)) node('agent', id, [id]);

  const inside = new Set(visible);
  for (const event of events) {
    const {type, source, target, basis, seq} = event;
    if ((type !== 'handoff' && type !== 'plan') || !source || !target) continue;
    if (!inside.has(source) && !inside.has(target)) continue;
    for (const id of [source, target]) if (!owners.has(id)) node('external', id, [id]);
    const from = owners.get(source), to = owners.get(target);
    const key = JSON.stringify([from, to, basis]);
    const count = (edges.get(key)?.count ?? 0) + 1;
    edges.set(key, {source:from, target:to, basis, count, seq});
  }
  return {nodes, edges:[...edges.values()]};
}

export function project(record, cursor, {group = null, zoom = 1} = {}) {
  const events = [];
  for (const event of record.events) {
    if (event.seq > cursor) break;
    events.push(event);
  }
  const {agents, groups} = organization(record.team, events);
  if (!groups.has(group)) group = null;
  const path = new Set();
  for (let id = group; groups.has(id) && !path.has(id); id = groups.get(id).parent) path.add(id);
  const visible = groups.get(group)?.agents ?? agents.map(agent => agent.id);
  const list = [...groups.values()];
  const children = zoom < .8 ? list.filter(g => g.parent === group && !path.has(g.id)) : [];
  return {events, agents, groups:list, visible, breadcrumbs:[...path].reverse(),
    ...diagram(events, visible, children)};
}
