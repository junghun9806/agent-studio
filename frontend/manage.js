import { t } from './i18n.js';
// Work on a draft. All changes pass the same validation as API submissions.
export function manageDesign({members, d, selection, esc, dialog, action, request, mode, apply}) {
  const $ = selector => document.querySelector('#body '+selector);
  const agents = Object.keys(d.agents);
  let who = agents.includes(selection) ? selection : agents[0];
  const tabs = {groups:t("Group"),resources:t("Resource"),skills:t("Skill")};
  const options = (items, value) => Object.entries(items).map(([id,label]) =>
    `<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');
  const names = items => Object.fromEntries(Object.entries(items).map(([id,item])=>[id,(item.name||id)+' · '+id]));
  const list = (kind, design=d) => kind==='skills' ? design.agents[who]?.skills || {} : design[kind];
  function home(kind='groups') {
    const items = list(kind);
    const blocked = kind==='skills' && !who || kind==='resources' && !Object.keys(d.groups).length;
    dialog(t("Manage"),`<div class="tabs manage-tabs">${Object.entries(tabs).map(([k,title])=>
      `<button data-section="${k}" aria-selected="${kind===k}">${title}</button>`).join('')}</div>
      ${kind==='skills' && who ? `<label>${t("Agent")}<select id="skill-agent">${options(names(d.agents),who)}</select></label>
      <p>${t("Skill documents are saved in the design. Deployment does not automatically install or run them.")}</p>`:''}
      ${Object.entries(items).map(([id,item])=>`<button class="entry" data-item="${esc(id)}">
        <strong>${esc(item.name || id)}</strong><small>${esc(kind==='groups'?item.agents.length+t(" members"):kind==='resources'?d.groups[item.owner].name:id)}</small></button>`).join('')}
      ${blocked?`<p>${kind==='skills'?t("Add an agent first."):t("Add a group first.")}</p>`:
        `<button id="new-item" class="primary">${kind==='groups'?t("Add group"):kind==='resources'?t("Add resource"):t("Add skill")}</button>`}`);
    for (const el of document.querySelectorAll('#body [data-section]')) el.onclick=()=>home(el.dataset.section);
    for (const el of document.querySelectorAll('#body [data-item]')) el.onclick=()=>edit(kind,el.dataset.item);
    if ($('#new-item')) $('#new-item').onclick=()=>edit(kind,'');
    if ($('#skill-agent')) $('#skill-agent').onchange=e=>{who=e.target.value; home(kind);};
  }

  function edit(kind,id) {
    const group=kind==='groups', resource=kind==='resources', skill=kind==='skills';
    const item=id?list(kind)[id]:group && members ? {agents:members,membership_only:members} : {};
    const groups=names(d.groups);
    const linked=skill && id && (d.agents[who].bundled_skills?.includes(id) || Object.hasOwn(d.agents[who].github_skills||{},id));
    const selectAgent=(key,values,value)=>`<label>${esc(d.agents[key].name || key)} · ${key}
      <select data-member="${key}">${options(values,value)}</select></label>`;
    const form=group?`
      <label>${t("Parent group")}<select id="parent">${options({'':t("None"),...Object.fromEntries(Object.entries(groups).filter(([k])=>k!==id))},item.parent)}</select></label>
      <label>${t("Inherit parent access")}<select id="inherit">${options({yes:t("Allow"),no:t("Blocked")},item.inherit_access===false?'no':'yes')}</select></label>
      <label>${t("Description")}<textarea id="description">${esc(item.description)}</textarea></label>
      <h3>${t("Direct members")}</h3>${agents.map(k=>selectAgent(k,{'':t("Not a member"),member:t("Membership and group access"),only:t("Membership only")},
        item.membership_only?.includes(k)?'only':item.agents?.includes(k)?'member':'')).join('')}`:
    resource?`
      <label>${t("Owner group")}<select id="owner">${options(groups,item.owner)}</select></label>
      <label>${t("Default owner access")}<select id="default-access">${options(mode,item.default_access||'none')}</select></label>
      <label>${t("Sharing")}<select id="share">${options({private:t("Private folder"),published:t("Published results")},item.type)}</select></label>
      <div id="readers"><h3>${t("Groups with read access")}</h3>${Object.entries(groups).map(([k,name])=>
        `<label class="reader"><input type="checkbox" data-reader="${k}" ${item.readers?.includes(k)?'checked':''}>${esc(name)}</label>`).join('')}</div>
      <label>${t("Linked folder path (optional)")}<input id="source-folder" value="${esc(item.source_folder)}"></label>
      <p>${t("Linking a real folder requires operator approval.")}</p>
      <h3>${t("Individual access")}</h3><p>${t("Nonmembers have no access. Shared groups can only read.")}</p>
      ${agents.map(k=>selectAgent(k,{'':t("Use group rules"),...mode},id?d.agents[k].resource_access?.[id]:'')).join('')}`:
    `<label>SKILL.md<textarea id="skill-text" rows="9" ${linked?'readonly':''}></textarea></label>
      ${linked?t("<p>Imported packages are read-only to preserve the original.</p>"):''}`;
    dialog(tabs[kind]+(id?t(" · Edit"):t(" · Add")),`<label>ID<input id="item-id" maxlength="48" value="${esc(id)}" ${id?'readonly':''}></label>
      ${skill?'':`<label>${t("Name")}<input id="item-name" value="${esc(item.name)}"></label>`}
      ${form}<div class="row manage-actions"><button id="back">${t("List")}</button>
      ${id?t("<button id=\"drop-item\" class=\"danger\">Delete</button>"):''}
      ${linked?'':t("<button id=\"apply-item\" class=\"primary\">Apply</button>")}</div>`);
    if(skill && id) $('#skill-text').value=item;
    if(resource) {
      const refresh=()=>{
        $('#readers').hidden=$('#share').value==='private';
        for(const el of document.querySelectorAll('#readers input')) el.disabled=el.dataset.reader===$('#owner').value;
      };
      $('#share').onchange=$('#owner').onchange=refresh;
      refresh();
    }
    $('#back').onclick=()=>home(kind);
    async function submit(remove) {
      const next=structuredClone(d), items=list(kind,next);
      const key=id || $('#item-id').value.trim();
      if(!/^[a-z0-9][a-z0-9-]{0,47}$/.test(key)) throw Error(t("Use up to 48 characters, beginning with a lowercase letter or digit. Hyphens are allowed."));
      if(!id && Object.hasOwn(items,key)) throw Error(t("ID already in use."));
      const name=skill?'':$('#item-name').value.trim();
      if(!remove && !skill && !name) throw Error(t("Enter a name."));
      const member=k=>$('[data-member="'+k+'"]').value;
      if(remove) {
        if(group && (Object.values(d.groups).some(g=>g.parent===key) ||
            Object.values(d.resources).some(r=>r.owner===key || r.readers.includes(key))))
          throw Error(t("Remove this group from subgroups, ownership and sharing settings first."));
        if(!confirm(key+t(" will be deleted. Continue?"))) return;
        delete items[key];
        if(resource) for(const a of Object.values(next.agents)) delete a.resource_access?.[key];
        if(skill) {
          const a=next.agents[who];
          if(a.bundled_skills) a.bundled_skills=a.bundled_skills.filter(k=>k!==key);
          delete a.github_skills?.[key];
        }
      } else if(group) {
        items[key]={x:60,y:60,...item,name,parent:$('#parent').value,inherit_access:$('#inherit').value==='yes',
          description:$('#description').value, agents:agents.filter(k=>member(k)),membership_only:agents.filter(k=>member(k)==='only')};
      } else if(resource) {
        const type=$('#share').value;
        items[key]={...item,name,type,owner:$('#owner').value,default_access:$('#default-access').value,
          source_folder:$('#source-folder').value.trim(), readers:type==='private'?[]:
          [...document.querySelectorAll('#readers input:checked:not(:disabled)')].map(el=>el.dataset.reader)};
        for(const k of agents) {
          const a=next.agents[k];
          if(member(k)) (a.resource_access??={})[key]=member(k);
          else delete a.resource_access?.[key];
        }
      } else items[key]=$('#skill-text').value;
      const report=await request('/api/designs/analyze',next);
      if(resource && !remove && agents.some(k=>member(k) && member(k)!==report.resource_access[k][key].mode))
        throw Error(t("Permissions exceed membership or sharing limits. Check group rules."));
      apply(next);
    }
    if($('#apply-item')) $('#apply-item').onclick=()=>action(()=>submit(false));
    if(id) $('#drop-item').onclick=()=>action(()=>submit(true));
  }
  if (members) edit('groups',''); else home();
}
