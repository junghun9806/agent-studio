import { language, t } from './i18n.js';

const tr = (en,ko) => language === 'ko' ? ko : en;
const list = ids => ids.join(', ') || t('None');
const local = () => tr('Undo applies to the design only. OpenClaw unregistration requires separate review.',
  '실행 취소는 설계에만 적용됩니다. OpenClaw 등록 해제는 별도 검토가 필요합니다.');

export function checkParent(groups,key,parent) {
  const path = [], seen = new Set();
  while (parent) {
    path.push(parent);
    if (parent === key || seen.has(parent))
      throw Error(tr('Blocked by the existing child → parent chain','기존 하위 → 상위 관계로 이동할 수 없습니다')+'\n'+path.join(' → '));
    if (!Object.hasOwn(groups,parent)) throw Error(t('Missing parent')+' · '+parent);
    seen.add(parent);
    parent = groups[parent].parent;
  }
}

// Keep visual membership separate from the lineage used to grant access.
// Both can come from several paths to the same ancestor.
function membership(groups,id) {
  const direct = [], teams = new Set(), access = new Set();
  for (const [key,group] of Object.entries(groups)) {
    if (!group.agents.includes(id)) continue;
    let allowed = !group.membership_only?.includes(id);
    direct.push(allowed ? key : key+' ('+t('Membership only')+')');
    const seen = new Set();
    for (let k=key; k && Object.hasOwn(groups,k) && !seen.has(k); k=groups[k].parent) {
      seen.add(k);
      teams.add(k);
      if (allowed) access.add(k);
      if (groups[k].inherit_access===false) allowed=false;
    }
  }
  return {direct:list(direct.sort()),teams:list([...teams].sort()),access};
}

export function moveMember(d,id,from,to,only=true) {
  const next = structuredClone(d);
  if (!Object.hasOwn(d.agents,id) || from===to || (from && !d.groups[from]?.agents.includes(id))
      || (to && (!Object.hasOwn(d.groups,to) || d.groups[to].agents.includes(id))))
    throw Error(tr('Choose a different group without this agent.','이 에이전트가 없는 다른 그룹을 선택하세요.'));
  if (from) {
    const source = next.groups[from];
    source.agents = source.agents.filter(k=>k!==id);
    if (source.entry_agent===id) delete source.entry_agent;
    if (source.membership_only) source.membership_only = source.membership_only.filter(k=>k!==id);
  }
  if (to) {
    next.groups[to].agents.push(id);
    if (only) (next.groups[to].membership_only ??= []).push(id);
  }
  return next;
}

export function membershipPreview(d,key,ids) {
  return [tr('Add membership only','소속만 추가')+' · '+d.groups[key].name+' ('+key+')',
    list(ids),tr('Existing memberships, routes and access stay unchanged.','기존 소속, 경로 및 권한이 유지됩니다.'),local()].join('\n');
}

export function removalPreview(d,ids) {
  const routes = d.connections.filter(e=>ids.includes(e.source)||ids.includes(e.target)).map(e=>e.source+' → '+e.target);
  const lines = [tr('Remove from design','설계에서 삭제')+' · '+list(ids),
    tr('Routes removed','삭제할 경로')+' · '+list(routes)];
  for (const [key,group] of Object.entries(d.groups)) {
    if (ids.includes(group.entry_agent))
      lines.push(tr('Team entry removed','팀 진입점 삭제')+' · '+key+' → '+group.entry_agent);
  }
  for (const id of ids) {
    if (!Object.hasOwn(d.agents,id)) continue;
    const {direct,access} = membership(d.groups,id);
    // Include even dormant overrides, which disappear with the agent.
    const resources = Object.keys(d.resources).filter(key=>{
      const r = d.resources[key];
      return access.has(r.owner) || r.readers.some(k=>access.has(k)) || Object.hasOwn(d.agents[id].resource_access||{},key);
    });
    lines.push(id+' · '+t('Group membership')+' · '+direct,
      tr('Resources in scope (including overrides)','관련 리소스 (개별 권한 포함)')+' · '+list(resources));
  }
  return [...lines,local()].join('\n');
}

export async function reviewGroups(d,next,request,confirmEdit) {
  const lines = [];
  for (const key of new Set([...Object.keys(d.groups),...Object.keys(next.groups)])) {
    const before=d.groups[key], after=next.groups[key];
    if (!after) lines.push(tr('Delete group','그룹 삭제')+' · '+key);
    if (before?.entry_agent && !after?.entry_agent)
      lines.push(tr('Team entry removed','팀 진입점 삭제')+' · '+key+' → '+before.entry_agent);
    if (before?.parent!==after?.parent)
      lines.push(key+' · '+t('Parent group')+' · '+(before ? before.parent || t('None') : '—')+' → '+(after ? after.parent || t('None') : '—'));
    if ((before?.inherit_access!==false)!==(after?.inherit_access!==false))
      lines.push(key+' · '+t('Inherit parent access')+' → '+t(after?.inherit_access===false?'Blocked':'Allow'));
  }
  for (const id of Object.keys(d.agents)) {
    const a=membership(d.groups,id), b=membership(next.groups,id);
    const diff=(label,left,right)=>{
      if (left!==right) lines.push(id+' · '+label+' · '+left+' → '+right);
    };
    diff(tr('Direct groups','직접 소속'),a.direct,b.direct);
    diff(tr('All teams','전체 소속'),a.teams,b.teams);
    diff(tr('Access groups','권한 그룹'),list([...a.access].sort()),list([...b.access].sort()));
  }
  const analyze = design => request('/api/designs/analyze',design);
  const after = await analyze(next);
  if (!lines.length) return true;
  const changes = [];
  if (Object.keys(d.resources).length) {
    const before = await analyze(d);
    for (const id of Object.keys(d.agents)) for (const key of Object.keys(d.resources)) {
      const a=before.resource_access[id][key], b=after.resource_access[id][key];
      if (a.mode!==b.mode || a.source!==b.source) {
        const source=a.source!==b.source ? ' · '+JSON.stringify(a.source)+' → '+JSON.stringify(b.source) : '';
        changes.push(id+' · '+key+' · '+a.mode+' → '+b.mode+source);
      }
    }
  }
  return confirmEdit([...lines,tr('Resource access changes','리소스 권한 변경'),...(changes.length ? changes : [t('None')]),
    tr('Agents and explicit routes stay in the design.','에이전트와 명시적 경로는 설계에 유지됩니다.'),local()].join('\n'));
}
