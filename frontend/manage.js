// Work on a draft. All changes pass the same validation as API submissions.
export function manageDesign({d, selection, esc, dialog, action, request, mode, apply}) {
  const $ = selector => document.querySelector('#body '+selector);
  const agents = Object.keys(d.agents);
  let who = agents.includes(selection) ? selection : agents[0];
  const tabs = {groups:'그룹',resources:'리소스',skills:'스킬'};
  const options = (items, value) => Object.entries(items).map(([id,label]) =>
    `<option value="${esc(id)}" ${id===value?'selected':''}>${esc(label)}</option>`).join('');
  const names = items => Object.fromEntries(Object.entries(items).map(([id,item])=>[id,(item.name||id)+' · '+id]));
  const list = (kind, design=d) => kind==='skills' ? design.agents[who]?.skills || {} : design[kind];
  function home(kind='groups') {
    const items = list(kind);
    const blocked = kind==='skills' && !who || kind==='resources' && !Object.keys(d.groups).length;
    dialog('설계 관리',`<div class="tabs manage-tabs">${Object.entries(tabs).map(([k,title])=>
      `<button data-section="${k}" aria-selected="${kind===k}">${title}</button>`).join('')}</div>
      ${kind==='skills' && who ? `<label>에이전트<select id="skill-agent">${options(names(d.agents),who)}</select></label>
      <p>스킬 문서는 설계에 저장됩니다. 배포 시 자동으로 설치하거나 실행하지 않습니다.</p>`:''}
      ${Object.entries(items).map(([id,item])=>`<button class="entry" data-item="${esc(id)}">
        <strong>${esc(item.name || id)}</strong><small>${esc(kind==='groups'?item.agents.length+'명':kind==='resources'?d.groups[item.owner].name:id)}</small></button>`).join('')}
      ${blocked?`<p>먼저 ${kind==='skills'?'에이전트':'그룹'}를 추가하세요.</p>`:
        `<button id="new-item" class="primary">${tabs[kind]} 추가</button>`}`);
    for (const el of document.querySelectorAll('#body [data-section]')) el.onclick=()=>home(el.dataset.section);
    for (const el of document.querySelectorAll('#body [data-item]')) el.onclick=()=>edit(kind,el.dataset.item);
    if ($('#new-item')) $('#new-item').onclick=()=>edit(kind,'');
    if ($('#skill-agent')) $('#skill-agent').onchange=e=>{who=e.target.value; home(kind);};
  }

  function edit(kind,id) {
    const group=kind==='groups', resource=kind==='resources', skill=kind==='skills';
    const item=id?list(kind)[id]:{};
    const groups=names(d.groups);
    const linked=skill && id && (d.agents[who].bundled_skills?.includes(id) || Object.hasOwn(d.agents[who].github_skills||{},id));
    const selectAgent=(key,values,value)=>`<label>${esc(d.agents[key].name || key)} · ${key}
      <select data-member="${key}">${options(values,value)}</select></label>`;
    const form=group?`
      <label>상위 그룹<select id="parent">${options({'':'없음',...Object.fromEntries(Object.entries(groups).filter(([k])=>k!==id))},item.parent)}</select></label>
      <label>상위 권한 상속<select id="inherit">${options({yes:'허용',no:'차단'},item.inherit_access===false?'no':'yes')}</select></label>
      <label>설명<textarea id="description">${esc(item.description)}</textarea></label>
      <h3>직접 소속</h3>${agents.map(k=>selectAgent(k,{'':'미소속',member:'소속 및 그룹 권한',only:'소속만 유지'},
        item.membership_only?.includes(k)?'only':item.agents?.includes(k)?'member':'')).join('')}`:
    resource?`
      <label>소유 그룹<select id="owner">${options(groups,item.owner)}</select></label>
      <label>소유 그룹 기본 권한<select id="default-access">${options(mode,item.default_access||'none')}</select></label>
      <label>공유 범위<select id="share">${options({private:'내부 폴더',published:'결과 공유'},item.type)}</select></label>
      <div id="readers"><h3>읽기 허용 그룹</h3>${Object.entries(groups).map(([k,name])=>
        `<label class="reader"><input type="checkbox" data-reader="${k}" ${item.readers?.includes(k)?'checked':''}>${esc(name)}</label>`).join('')}</div>
      <label>연결 폴더 경로 (선택)<input id="source-folder" value="${esc(item.source_folder)}"></label>
      <p>실제 폴더 연결에는 운영자 승인이 필요합니다.</p>
      <h3>개별 권한</h3><p>비소속 에이전트는 접근할 수 없으며 공유 그룹의 권한은 읽기로 제한됩니다.</p>
      ${agents.map(k=>selectAgent(k,{'':'그룹 규칙 사용',...mode},id?d.agents[k].resource_access?.[id]:'')).join('')}`:
    `<label>SKILL.md<textarea id="skill-text" rows="9" ${linked?'readonly':''}></textarea></label>
      ${linked?'<p>가져온 패키지는 원본을 보존하기 위해 읽기 전용입니다.</p>':''}`;
    dialog(tabs[kind]+(id?' 편집':' 추가'),`<label>ID<input id="item-id" maxlength="48" value="${esc(id)}" ${id?'readonly':''}></label>
      ${skill?'':`<label>이름<input id="item-name" value="${esc(item.name)}"></label>`}
      ${form}<div class="row manage-actions"><button id="back">목록</button>
      ${id?'<button id="drop-item" class="danger">삭제</button>':''}
      ${linked?'':'<button id="apply-item" class="primary">적용</button>'}</div>`);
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
      if(!/^[a-z0-9][a-z0-9-]{0,47}$/.test(key)) throw Error('ID는 영문 소문자나 숫자로 시작하고 하이픈을 포함해 48자까지 가능합니다.');
      if(!id && Object.hasOwn(items,key)) throw Error('이미 사용 중인 ID입니다.');
      const name=skill?'':$('#item-name').value.trim();
      if(!remove && !skill && !name) throw Error('이름을 입력하세요.');
      const member=k=>$('[data-member="'+k+'"]').value;
      if(remove) {
        if(group && (Object.values(d.groups).some(g=>g.parent===key) ||
            Object.values(d.resources).some(r=>r.owner===key || r.readers.includes(key))))
          throw Error('하위 그룹, 리소스 소유 및 공유 설정에서 이 그룹을 먼저 해제하세요.');
        if(!confirm(key+' 항목을 삭제할까요?')) return;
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
        throw Error('소속이나 공유 범위를 벗어난 권한이 있습니다. 그룹 규칙을 확인하세요.');
      apply(next);
    }
    if($('#apply-item')) $('#apply-item').onclick=()=>action(()=>submit(false));
    if(id) $('#drop-item').onclick=()=>action(()=>submit(true));
  }
  home();
}
