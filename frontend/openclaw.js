import { options as loopOptions, bindPolicy, reviewActions, reasonLabel } from './loop.js';
import { icon } from './icons.js';
import { agent, suggestedPath } from './graph.js';

const modes = {sequential:'순차 실행', parallel:'병렬 실행', delegate:'선택 위임'};
const states = {running:'실행 중', stopping:'중지 중', stopped:'중지됨', succeeded:'성공', failed:'실패'};
function jobState(job) {
  if (job.status!=='succeeded') return states[job.status];
  return ({approved:'승인 완료',author_review:'승인 대기',needs_author:'판단 대기'})[job.outcome] || states[job.status];
}
const tabs = {setup:'설정 및 배포', run:'실제 실행', jobs:'작업 기록'};
const controls = {start:'시작', stop:'중지', restart:'재시작'};
const tokens = {input:'입력',output:'출력',total:'합계',cacheRead:'캐시 읽기',cacheWrite:'캐시 쓰기'};

export function openClaw({d, project, dirty, model, request, dialog, esc, discard, load, choices, assignModel, saveProject}) {
  if (!d) return;
  const saved = !!project && !dirty;
  const revision = {project_id:project?.id, version:project?.version};
  const agents = Object.keys(d.agents);
  const path = suggestedPath(d).filter(id => agent(d,id)).slice(0,32);
  if (!path.length && agents.length) path.push(agents[0]);
  const api = (endpoint, data) => request('/api/openclaw/'+endpoint, data);
  let status, input = '', timer, generation = 0;

  dialog('OpenClaw', `<fieldset id="oc">
    <div class="tabs">${Object.entries(tabs).map(([key,name]) =>
      `<button id="oc-${key}" data-page="${key}">${name}</button>`).join('')}</div>
    <div id="oc-content"></div>
  </fieldset><p id="oc-message" role="status" hidden></p>`);
  const root = document.querySelector('#oc');
  const $ = s => root.querySelector(s);
  const content = $('#oc-content'), message = root.nextElementSibling;
  const visible = () => root.isConnected && root.closest('dialog').open;
  const current = deployment => saved && deployment?.project_id === project.id && deployment.version === project.version;
  const ready = () => status?.enabled && status.installed;
  const canRun = () => ready() && current(status.deployment) && status.gateway.healthy && status.authenticated !== false;
  const disabled = ok => ok ? '' : 'disabled';

  // A late poll must never overwrite a stop response, a different tab, or a reopened editor.
  function cancelPoll() {
    generation++;
    window.clearTimeout(timer);
  }
  function report(text, error = false) {
    message.textContent = text;
    message.className = error ? 'fail' : '';
    message.hidden = !text;
  }
  function poll(ms, fetchUpdate, apply) {
    const key = generation;
    timer = window.setTimeout(async () => {
      if (!visible() || key !== generation) return;
      try {
        const result = await fetchUpdate();
        if (visible() && key === generation) apply(result);
      } catch (error) {
        if (visible() && key === generation) report(error.message+' · 탭을 다시 눌러 새로고침하세요.', true);
      }
    },ms);
  }
  async function perform(text, fetchData, apply) {
    if (root.disabled) return;
    cancelPoll();
    root.disabled = true;
    report(text);
    try {
      const data = await fetchData();
      if (visible()) {
        report('');
        apply(data);
      }
    } catch (error) {
      if (visible()) {
        report(error.message, true);
        if ($('#oc-health')) monitor();
      }
    } finally {
      root.disabled = false;
    }
  }
  function page(key) {
    cancelPoll();
    report('');
    root.querySelectorAll('[data-page]').forEach(b => b.setAttribute('aria-selected',String(b.dataset.page === key)));
    root.parentElement.scrollTop = 0;
    content.replaceChildren();
    delete content.dataset.status;
    if (key === 'jobs') return perform('기록을 불러오는 중…', () => api('jobs'), history);
    perform('상태를 확인하는 중…', () => api('status'), data => {
      status = data;
      if (key === 'setup') setup();
      else run();
    });
  }
  root.querySelectorAll('[data-page]').forEach(b => b.onclick = () => page(b.dataset.page));

  function setup() {
    model ??= status.model || '';
    content.innerHTML = `
      <div class="row"><strong>연결 상태</strong><button id="oc-refresh">새로고침</button></div>
      <div id="oc-health"></div>
      <div id="oc-help"></div>
      <div class="row oc-controls">${Object.entries(controls).map(([key,name]) =>
        `<button class="outline" data-gateway="${key}">${name}</button>`).join('')}</div>
      <details><summary>Gateway 로그</summary><pre class="oc-log" id="oc-logs"></pre></details>
      <h3>배포할 프로젝트</h3>
      <div class="row"><strong>${esc(d.name)} · ${saved?'v'+esc(project.version):'저장 필요'}</strong>
        ${saved?'':'<button class="outline" id="oc-save">프로젝트 저장</button>'}</div>
      <p id="oc-deployed"></p><div id="oc-installed"></div>
      <div id="oc-warnings" class="fail"></div>
      <label>기본 모델<input id="oc-model" placeholder="provider/model" autocomplete="off"></label>
      <div class="row oc-options"><button id="oc-models">모델 조회</button><button id="oc-skills">스킬 조회</button>
        <button class="primary" id="oc-deploy">${icon('upload')}배포</button></div>
      <div id="oc-catalog"></div>
      <details><summary>OpenClaw 설정 가져오기</summary>
        <p>서버의 <code>STUDIO_OPENCLAW_IMPORT</code>에 지정한 JSON 파일의 절대 경로를 사용합니다. 경로가 없으면 현재 배포에서 새 초안을 만듭니다.</p>
        <button id="oc-import" class="outline">${icon('download')}초안으로 가져오기</button>
      </details>`;
    $('#oc-refresh').onclick = () => page('setup');
    if (!saved) $('#oc-save').onclick = () => saveProject(model);
    $('#oc-model').value = model;
    $('#oc-model').oninput = e => { model = e.target.value; updateDeploy(); };
    $('#oc-import').onclick = () => {
      if (discard()) perform('설정을 가져오는 중…', () => api('import',{}), design => load(design));
    };
    for (const key of ['models','skills']) {
      $('#oc-'+key).onclick = () => perform('목록을 불러오는 중…', () => api(key), data => {
        if (key === 'models') showModels(data.models);
        else $('#oc-catalog').innerHTML = `<h4>스킬 · ${data.skills.length}</h4>` +
          (data.skills.map(name => `<p>${esc(name)}</p>`).join('') || '<p>조회된 항목이 없습니다.</p>');
        monitor();
      });
    }
    $('#oc-deploy').onclick = () => {
      if (!confirm(`${d.name} v${project.version}을(를) ${model.trim()} 모델로 배포할까요? 기존 배포가 있으면 교체합니다.`)) return;
      perform('설정을 검증하고 배포하는 중…', () => api('deploy',{...revision,model:model.trim()}), data => {
        status = data;
        model = status.model || model.trim();
        setup();
        report('배포했습니다. Gateway를 시작한 후 실제 실행 탭을 여세요.');
      });
    };
    root.querySelectorAll('[data-gateway]').forEach(b => b.onclick = () => {
      const action = b.dataset.gateway;
      if (action !== 'start' && !confirm(`현재 배포의 Gateway를 ${controls[action]}할까요?`)) return;
      perform('Gateway '+controls[action]+' 중…', () => api('gateway',{action}), updateHealth);
    });
    updateHealth(status);
  }
  function showModels(list) {
    const provider = name => name.split('/')[0];
    const providers = [...new Set(list.map(provider))].sort();
    $('#oc-catalog').innerHTML = `
      <label>적용 대상<select id="oc-target"><option value="">배포 기본 모델</option>${choices('',agents)}</select></label>
      <p id="oc-assignment"></p>
      <button id="oc-inherit" class="outline" hidden>기본 모델 사용</button>
      <label>공급자<select id="oc-provider"><option value="">전체</option>
        ${providers.map(p => `<option>${esc(p)}</option>`).join('')}</select></label>
      <div id="oc-model-list"></div>`;
    const target = $('#oc-target');
    target.onchange = () => {
      $('#oc-inherit').hidden = !target.value;
      $('#oc-assignment').textContent = target.value ?
        '현재 모델 · '+(d.agents[target.value].model || '기본 모델')+' · 변경 후 설계를 저장하고 다시 배포하세요.' :
        '개별 모델이 지정되지 않은 에이전트에 적용합니다.';
    };
    target.onchange();
    $('#oc-inherit').onclick = () => assignModel(target.value,'',model);
    const filter = $('#oc-provider');
    filter.onchange = () => {
      $('#oc-model-list').innerHTML = list.map((name,i) =>
        !filter.value || filter.value === provider(name) ? `<button class="entry" data-model="${i}">${esc(name)}</button>` : ''
      ).join('') || '<p>조회된 항목이 없습니다.</p>';
      root.querySelectorAll('[data-model]').forEach(b => b.onclick = () => {
        const value = list[b.dataset.model];
        if (target.value) return assignModel(target.value,value,model);
        $('#oc-model').value = model = value;
        $('#oc-catalog').replaceChildren();
        updateDeploy();
      });
    };
    filter.onchange();
  }
  function monitor() {
    if (ready()) poll(5000, () => api('status'), updateHealth);
  }
  function updateDeploy() {
    $('#oc-deploy').disabled = !(saved && agents.length && ready() && !status.gateway.running && model.trim());
  }
  function updateHealth(data) {
    status = data;
    const {enabled,installed,version,authenticated,gateway:g,deployment:dep,logs} = data;
    const health = g.healthy ? '정상' : g.running ? '연결 대기' : '중지됨';
    $('#oc-health').innerHTML = `
      <div>CLI<strong>${installed ? esc(version || '설치됨') : '미설치'}</strong></div>
      <div>${dep?.auth_scope === 'user' ? '사용자 ChatGPT 인증' : '모델 인증'}<strong>${authenticated == null?'미확인':authenticated?'설정 감지':'필요'}</strong></div>
      <div>Gateway${g.port?' · '+esc(g.port):''}<strong>${health}</strong></div>`;
    const tips = [];
    if (!installed) tips.push('서버 터미널에서 <code>scripts/install-openclaw.sh</code>를 실행하세요.');
    if (!enabled) tips.push('실제 실행이 꺼져 있습니다. <code>STUDIO_OPENCLAW_ENABLED=1 python3 studio.py serve</code>로 서버를 시작하세요.');
    if (dep?.auth_method === 'siwc' && authenticated !== true) {
      tips.push('사용자 계정으로 한 번 로그인하면 다른 에이전트와 재배포에도 적용됩니다. 서버 터미널에서 <code>./scripts/openclaw-operator.sh login-chatgpt</code>를 실행하세요.');
    } else if (authenticated !== true && dep) {
      const provider = data.model.split('/')[0];
      const method = provider === 'openai' ? ' --method siwc' : '';
      tips.push('배포한 에이전트의 인증을 서버 터미널에서 진행하세요. <code>scripts/openclaw-operator.sh models auth login --provider '+esc(provider)+method+' --agent '+esc(dep.agents[0])+'</code>');
    }
    if (authenticated !== true) tips.push('이 화면에 API 키를 입력하지 마세요.');
    $('#oc-help').innerHTML = tips.map(text => `<p>${text}</p>`).join('');
    $('[data-gateway=start]').disabled = !(ready() && dep && !g.running);
    $('[data-gateway=stop]').disabled = !enabled || !g.running;
    $('[data-gateway=restart]').disabled = !(ready() && g.running);
    $('#oc-deployed').textContent = dep ?
      `현재 배포 · ${dep.project_id===project?.id?'이 프로젝트':dep.project_id.slice(0,8)} v${dep.version} · ${data.model} · 에이전트 ${dep.agents.length}개` :
      '아직 배포된 프로젝트가 없습니다.';
    if (dep) $('#oc-deployed').textContent += dep.sandbox ? ' · Docker 샌드박스 설정됨' : ' · 샌드박스 미설정';
    const skills = Object.entries(dep?.installed_skills || {}).filter(([,ids]) => ids.length);
    $('#oc-installed').innerHTML = dep?.installed_skills ?
      '<strong>승인 후 설치된 스킬</strong>' + (skills.map(([id,ids]) =>
        `<p>${esc(id)} · ${esc(ids.join(', '))}</p>`).join('') || ' · 없음') : '';
    $('#oc-warnings').textContent = (dep?.warnings || []).join(' ');
    if (dep && (dep.inbound || dep.outbound)) {
      $('#oc-deployed').textContent += ` · 채널 수신 경로 ${dep.inbound || 0}개 · 발신 승인 ${dep.approved_outbound || 0}/${dep.outbound || 0}개 (자동 발송 안 함)`;
    }
    if (g.running) $('#oc-deployed').textContent += ' 다시 배포하려면 작업과 Gateway를 중지하세요.';
    if (!agents.length) $('#oc-deployed').textContent += ' 에이전트를 추가하세요.';
    showLogs(logs);
    updateDeploy();
    monitor();
  }
  function showLogs(lines) {
    const log = $('#oc-logs');
    const atEnd = log.scrollHeight - log.scrollTop <= log.clientHeight + 8;
    const text = lines.join('\n') || '로그가 없습니다.';
    if (text !== log.textContent) log.textContent = text;
    if (atEnd) log.scrollTop = log.scrollHeight;
  }

  function confirmCall(ids, action = '실제로', mode = 'sequential', loop) {
    if (loop) action += ` 최대 ${loop.max_rounds}회 검토로 (최대 ${loop.max_seconds}초 · 보고된 ${loop.max_tokens}토큰 기준)`;
    const calls = ids.map(id => id+' · '+(d.agents[id].model || status.model));
    return confirm(`${d.name} v${project.version} · ${modes[mode]}\n${calls.join('\n')}\n\n입력과 단계별 응답이 모델 제공자에게 전송되며 비용이 발생할 수 있습니다. ${action} 실행할까요?`);
  }
  function run() {
    if (!saved || !path.length) {
      const reason = !saved ? '현재 설계를 먼저 저장하세요.' : '에이전트를 먼저 추가하세요.';
      content.innerHTML = `<p>${reason}</p><button class="outline">설정 및 배포 열기</button>`;
      content.querySelector('button').onclick = () => page('setup');
      return;
    }
    const roots = agents.filter(id => !d.connections.some(e => agent(d,e.source) && e.target === id));
    const first = roots.includes(path[0]) ? path[0] : roots[0] || path[0];
    content.innerHTML = `
      <h3>${esc(d.name)} · v${esc(project.version)} · ${esc(status.model)}</h3>
      ${canRun()?'':'<p>검토 설정과 미리보기만 사용할 수 있습니다. 실제 실행은 배포 및 Gateway 연결이 필요합니다.</p>'}
      <label>실행 방식<select id="oc-mode">${Object.entries(modes).map(([key,title]) =>
        `<option value="${key}">${title}</option>`).join('')}</select></label>
      <p id="oc-guide"></p>
      <div id="oc-graph" hidden>
        <label>시작 에이전트<select id="oc-start">${choices(first,agents)}</select></label>
        <p>실행할 분기를 선택하세요. 합류 지점에서는 앞선 결과를 모아 한 번 실행합니다.</p>
        <div id="oc-branches"></div>
        <p id="oc-validation" class="fail" role="status"></p>
      </div>
      <div id="oc-loop-options" hidden>
        <label class="oc-check"><input type="checkbox" id="oc-loop">품질 기준에 따라 반복 검토</label>
        <div id="oc-bounds" hidden>
          <p>마지막 평가자가 한 명이어야 합니다. 기준 미달 시 지정된 수정 담당자와 그 이후 단계만 다시 실행합니다. 이미 요청한 호출은 토큰 한도를 넘을 수 있습니다.</p>
          <div class="row">
            <label>최대 회차<input id="oc-rounds" type="number" min="1" max="50" value="5"></label>
            <label>제한 시간(분)<input id="oc-minutes" type="number" min="1" max="1440" value="120"></label>
            <label>보고 토큰 한도<input id="oc-tokens" type="number" min="1" max="10000000" value="1000000"></label>
          </div>
          <label>항목별 최저 점수 (1–100)<input id="oc-thresholds" value="quality=90"></label>
          <small>여러 항목은 쉼표로 구분합니다. 예시 accuracy=95, clarity=85</small>
          ${loopOptions}
        </div>
      </div>
      <div id="oc-path"></div>
      <button class="outline" id="oc-add">${icon('plus')}단계 추가</button>
      <label>실제 입력<textarea id="oc-input" rows="4" maxlength="32000" placeholder="작업 내용를 입력하세요"></textarea></label>
      <label class="oc-check"><input type="checkbox" id="oc-stream" ${disabled(status.deployment?.streaming)}>
        실시간 응답 보기${status.deployment?.streaming ? '' : ' · 사용하려면 다시 배포하세요'}</label>
      <p>채널에 자동 발송하지 않습니다. 모델 제공자에게 데이터가 전송되며 비용이 발생할 수 있습니다. 입력과 응답은 작업 기록에 저장됩니다.</p>
      <button class="primary" id="oc-execute" ${disabled(input.trim())}>${icon('play')}실제 실행</button>`;
    const next = prefix => prefix.length ? d.connections.filter(e => e.source === prefix.at(-1) &&
      agent(d,e.target) && !prefix.includes(e.target)).map(e => e.target) : agents;
    function steps() {
      $('#oc-path').innerHTML = path.map((id,i) => `<div class="row step"><span>${i+1}</span>
        <select aria-label="${i+1}단계">${choices(id,next(path.slice(0,i)))}</select>
        <button aria-label="${i+1}단계부터 삭제" ${disabled(i)}>${icon('x')}</button></div>`).join('');
      root.querySelectorAll('.step').forEach((el,i) => {
        el.querySelector('select').onchange = e => { path.splice(i,path.length,e.target.value); steps(); };
        el.querySelector('button').onclick = () => { path.splice(i); steps(); };
      });
      $('#oc-add').disabled = !next(path).length || path.length >= 32;
    }
    steps();
    $('#oc-add').onclick = () => { path.push(next(path)[0]); steps(); };
    const mode = $('#oc-mode'), start = $('#oc-start');
    const excluded = new Set();
    let selected = path;
    const validate = () => {
      $('#oc-execute').disabled = !canRun() || !input.trim() || !!$('#oc-validation').textContent;
    };
    function branches() {
      $('#oc-loop-options').hidden = mode.value !== 'parallel';
      const sequential = mode.value === 'sequential';
      $('#oc-path').hidden = $('#oc-add').hidden = !sequential;
      $('#oc-graph').hidden = sequential;
      $('#oc-guide').textContent = {
        sequential:'선택한 에이전트의 응답이 다음 단계의 입력이 됩니다.',
        parallel:'연결된 분기를 모두 실행합니다. 독립적인 작업은 동시에 진행합니다.',
        delegate:'각 에이전트가 응답에 따라 다음 대상을 선택합니다. 대상을 선택하지 않으면 해당 분기가 종료됩니다.'
      }[mode.value];
      $('#oc-validation').textContent = '';
      selected = path;
      if (!sequential) {
        // Keep excluded choices visible at the boundary of the reachable subgraph.
        const seen = new Set([start.value]);
        selected = [start.value];
        for (const id of selected) {
          for (const child of next([id])) {
            if (seen.has(child)) continue;
            seen.add(child);
            if (!excluded.has(child)) selected.push(child);
          }
        }
        const edges = d.connections.filter(e => selected.includes(e.source) && seen.has(e.target));
        $('#oc-branches').innerHTML = [...seen].map(id => {
          const parents = edges.filter(e => e.target === id).map(e => e.source);
          return `<label class="oc-check"><input type="checkbox" value="${esc(id)}"
            ${selected.includes(id)?'checked':''} ${disabled(id!==start.value)}>
            ${esc(id)} · ${esc(d.agents[id].model || status.model)}
            <small>${parents.length?'← '+esc(parents.join(', ')):'시작'}</small></label>`;
        }).join('');
        const remaining = new Set(selected);
        while (remaining.size) {
          const source = [...remaining].find(id => !edges.some(e => e.target===id && remaining.has(e.source)));
          if (!source) {
            $('#oc-validation').textContent = '순환 연결이 있습니다. 분기를 해제하거나 설계를 수정하세요.';
            break;
          }
          remaining.delete(source);
        }
        if (selected.length > 32) $('#oc-validation').textContent = '최대 32개까지 선택하세요.';
      }
      validate();
    }
    $('#oc-branches').onchange = ({target}) => {
      if (target.checked) excluded.delete(target.value);
      else excluded.add(target.value);
      branches();
    };
    $('#oc-loop').onchange = () => { $('#oc-bounds').hidden = !$('#oc-loop').checked; };
    mode.onchange = branches;
    start.onchange = () => { excluded.clear(); branches(); };
    branches();
    $('#oc-input').value = input;
    $('#oc-input').oninput = e => { input = e.target.value; validate(); };
    const collectPolicy=bindPolicy({$,request,revision,selection:()=>selected,perform,report,api,
      restore:ids=>{
        if (!ids.every(id=>agents.includes(id))) throw Error('설계에서 삭제된 담당자가 있습니다.');
        start.value=ids[0];
        excluded.clear();
        agents.filter(a=>!ids.includes(a)).forEach(a=>excluded.add(a));
        branches();
        if (ids.length!==selected.length || ids.some(a=>!selected.includes(a))) throw Error('저장한 연결을 확인하세요.');
      }});
    $('#oc-execute').onclick = () => {
      const data = {...revision,path:selected,input,mode:mode.value,stream:$('#oc-stream').checked};
      if (data.mode==='parallel' && $('#oc-loop').checked) {
        try { data.loop=collectPolicy(); }
        catch (error) { report(error.message,true); return; }
      }
      if (confirmCall(selected,'실제로',data.mode,data.loop)) perform('작업을 시작하는 중…', () => api('run',data), showJob);
    };
  }
  function route(job) {
    const mode = job.mode || 'sequential';
    return esc(modes[mode]+' · '+job.path.join(mode==='sequential'?' → ':', ')+(job.stream?' · 실시간':''));
  }
  function history({jobs}) {
    content.innerHTML = `<h3>전체 프로젝트 · 최근 ${jobs.length}건</h3>` + (jobs.map(job =>
      `<button class="entry" data-job="${esc(job.id)}" data-status="${esc(job.status)}">
        <b>${esc(jobState(job))}</b>${route(job)}
        <small>${job.project_id===project?.id?'현재 프로젝트':esc(job.project_id.slice(0,8))} · v${esc(job.version)}<br>${esc(job.id.slice(0,8))}</small>
      </button>`).join('') || '<p>실제 실행 기록이 없습니다.</p>');
    root.querySelectorAll('[data-job]').forEach(b => b.onclick = () =>
      perform('작업을 불러오는 중…', () => api('jobs/'+encodeURIComponent(b.dataset.job)), showJob));
  }
  function showJob(job) {
    root.parentElement.scrollTop = 0;
    content.innerHTML = `
      <div class="row"><button id="oc-back">‹ 작업 목록</button><b role="status" id="oc-state"></b>
        <button class="primary" id="oc-resume" hidden>이어서 실행</button>
        <button class="outline" id="oc-control"></button></div>
      <small>작업 ${esc(job.id)} · v${esc(job.version)}</small>
      ${job.resumed_from ? `<p>이전 작업 ${esc(job.resumed_from)}에서 이어서 실행</p>` : ''}
      <p>${route(job)}</p>
      <div id="oc-error" class="fail"></div>
      <pre class="oc-log" id="oc-logs" aria-label="작업 로그"></pre>
      <details><summary>실제 입력</summary><pre>${esc(job.input)}</pre></details>
      <div id="oc-review"></div><div id="oc-action"></div><div id="oc-progress"></div><div id="oc-partial"></div><div id="oc-results"></div>`;
    $('#oc-back').onclick = () => page('jobs');
    updateJob(job);
  }
  function updateJob(job) {
    const active = job.status === 'running' || job.status === 'stopping';
    const url = 'jobs/'+encodeURIComponent(job.id);
    const control = $('#oc-control');
    content.dataset.status = job.status;
    const skipped = job.skipped || [];
    $('#oc-state').textContent = `${jobState(job)} · 완료 ${job.steps.length}/${job.path.length - skipped.length}`;
    if (job.loop) {
      const review = $('#oc-review');
      if (review.dataset.round !== String(job.round)) {
        $('#oc-results').replaceChildren();
        review.dataset.round = String(job.round);
      }
      const summary = [job.round+'/'+job.loop.max_rounds+'차 검토',job.tokens_used+' 토큰',
        job.outcome==='author_review'?'사용자 승인 대기':job.outcome==='needs_author'?'검토 대기':'',reasonLabel(job.stop_reason)].filter(Boolean);
      review.innerHTML = '<p>'+esc(summary.join(' · '))+'</p>'+(job.reviews||[]).map((r,i)=>
        `<details><summary>${esc(r.round)}차 · ${esc(reasonLabel(r.reason))}</summary><pre>${esc(JSON.stringify(r,null,2))}</pre></details>`).join('');
    }
    if (job.loop && !active) {
      $('#oc-review').insertAdjacentHTML('beforeend',
        '<details><summary>공통 목표와 검토 설정</summary><pre>'+esc(JSON.stringify({loop:job.loop,notes:job.notes},null,2))+'</pre></details>'+
        (job.rounds||[]).map((steps,i)=>`<details><summary>${i+1}차 산출물</summary>${steps.map(s=>`<b>${esc(s.agent)}</b><pre>${esc(s.output)}</pre>`).join('')}</details>`).join(''));
      reviewActions({$,job,url,api,perform,showJob,esc,confirmCall,
        canContinue:current(job)&&canRun()&&job.deployment===status.deployment?.generation});
    }
    $('#oc-progress').textContent = [
      job.running_agents?.length && '실행 중 · '+job.running_agents.join(', '),
      skipped.length && '생략 · '+skipped.join(', ')
    ].filter(Boolean).join(' / ');
    $('#oc-partial').innerHTML = Object.entries(job.partial || {}).map(([id,text]) =>
      `<article><strong>${esc(id)} · 부분 응답</strong><pre>${esc(text)}</pre></article>`).join('');
    $('#oc-error').textContent = job.error || '';
    control.textContent = active ? '작업 중지' : '처음부터 다시 실행';
    control.disabled = active ? job.status === 'stopping' : !current(job) || !canRun() || (job.deployment && job.deployment !== status.deployment.generation);
    const resume = $('#oc-resume');
    resume.hidden = !['failed','stopped'].includes(job.status);
    resume.disabled = control.disabled;
    resume.onclick = () => {
      const remaining = job.path.filter(id => !job.steps.some(step => step.agent === id) && !skipped.includes(id));
      if (confirmCall(job.loop?job.path:remaining,'완료한 단계를 재사용하고 이어서',job.mode,job.loop))
        perform('이어서 실행하는 중…', () => api(url+'/resume',{}), showJob);
    };
    if (!active && control.disabled) report('원래 배포와 Gateway가 필요합니다. 배포가 바뀌었다면 실제 실행 탭에서 새 작업을 시작하세요.');
    control.onclick = () => {
      if (active) perform('중지를 요청하는 중…', () => api(url+'/stop',{}), updateJob);
      else if (confirmCall(job.path,'같은 입력으로 처음부터 다시',job.mode,job.loop)) perform('다시 시작하는 중…', () => api(url+'/restart',{}), showJob);
    };
    showLogs(job.logs);
    const results = $('#oc-results');
    for (let i=results.childElementCount; i<job.steps.length; i++) {
      const step = job.steps[i];
      const usage = Object.entries(step.usage || {}).map(([key,n]) => (tokens[key] || key)+' '+n).join(' · ');
      results.insertAdjacentHTML('beforeend',`<article><strong>${i+1}. ${esc(step.agent)}</strong>
        <pre>${esc(step.output)}</pre>
        ${Array.isArray(step.next)?`<p>위임 대상 · ${esc(step.next.join(', ') || '없음 (종료)')}</p>`:''}
        <small>토큰 사용량 · ${esc(usage || '미제공')}</small></article>`);
    }
    if (active) poll(job.stream ? 600 : 1500, () => api(url), updateJob);
  }
  page('setup');
}
