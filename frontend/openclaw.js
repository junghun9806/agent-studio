import { linkStatements } from './execution/claims.js';
import { teamHistory } from './automation.js';
import { openExecution, traceOption } from './execution/shell.js';
import { mountPlan, routingHistory } from './routing.js';
import { canShowLiveOverlay, refreshLiveOverlay, showLiveOverlay } from './handoffs.js';
import { language, t } from './i18n.js';
import { maxTokens, options as loopOptions, bindPolicy, reviewActions, reasonLabel } from './loop.js';
import { icon } from './icons.js';
import { agent, suggestedPath } from './graph.js';

const tr = (en,ko) => language === 'ko' ? ko : en;
const modes = {sequential:t("Sequential"), parallel:t("Parallel"), delegate:t("Selective delegation")};
const states = {running:t("Running"), stopping:t("Stopping"), stopped:t("Stopped"), succeeded:t("Succeeded"), failed:t("Failed")};
function jobState(job) {
  if (job.status!=='succeeded') return states[job.status];
  return ({approved:t("Approved"),author_review:t("Awaiting approval"),needs_author:t("Decision needed")})[job.outcome] || states[job.status];
}
const tabs = {setup:t("Setup & deployment"), run:t("Live run"), jobs:t("Jobs")};
const controls = {start:t("Start"), stop:t("Stop"), restart:t("Restart")};
const tokens = {input:t("Input"),output:t("Output"),total:t("Total"),cacheRead:t("Cache read"),cacheWrite:t("Cache write")};

export function openClaw({d, project, dirty, model, request, dialog, esc, discard, load, choices, assignModel, saveProject, close, render, reopen, jobId}) {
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
        if (visible() && key === generation) report(error.message+t(" · Click the tab again to refresh."), true);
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
    if (key === 'jobs') return perform(t("Loading jobs…"), () => api('jobs'), history);
    perform(t("Checking status…"), () => api('status'), data => {
      status = data;
      if (key === 'setup') setup();
      else run();
    });
  }
  root.querySelectorAll('[data-page]').forEach(b => b.onclick = () => page(b.dataset.page));

  function setup() {
    model ??= status.model || '';
    content.innerHTML = `
      <div class="row"><strong>${t("Connection status")}</strong><button id="oc-refresh">${t("Refresh")}</button></div>
      <div id="oc-health"></div>
      <div id="oc-help"></div>
      <div class="row oc-controls">${Object.entries(controls).map(([key,name]) =>
        `<button class="outline" data-gateway="${key}">${name}</button>`).join('')}</div>
      <details><summary>${t("Gateway logs")}</summary><pre class="oc-log" id="oc-logs"></pre></details>
      <h3>${t("Project to deploy")}</h3>
      <div class="row"><strong>${esc(d.name)} · ${saved?'v'+esc(project.version):t("Save required")}</strong>
        ${saved?'':t("<button class=\"outline\" id=\"oc-save\">Save project</button>")}</div>
      <p id="oc-deployed"></p><div id="oc-installed"></div>
      <div id="oc-warnings" class="fail"></div>
      <label>${t("Default model")}<input id="oc-model" placeholder="provider/model" autocomplete="off"></label>
      <div class="row oc-options"><button id="oc-models">${t("List models")}</button><button id="oc-skills">${t("List skills")}</button>
        <button class="primary" id="oc-deploy">${icon('upload')}${t("Deploy")}</button></div>
      <div id="oc-catalog"></div>
      <details><summary>${t("Import OpenClaw settings")}</summary>
        <p>${t("Use")} <code>STUDIO_OPENCLAW_IMPORT</code>${t("on the server to specify an absolute JSON path. Leave it unset to draft from the current deployment.")}</p>
        <button id="oc-import" class="outline">${icon('download')}${t("Import as draft")}</button>
      </details>`;
    $('#oc-refresh').onclick = () => page('setup');
    if (!saved) $('#oc-save').onclick = () => saveProject(model);
    $('#oc-model').value = model;
    $('#oc-model').oninput = e => { model = e.target.value; updateDeploy(); };
    $('#oc-import').onclick = () => {
      if (discard()) perform(t("Importing settings…"), () => api('import',{}), design => load(design));
    };
    for (const key of ['models','skills']) {
      $('#oc-'+key).onclick = () => perform(t("Loading list…"), () => api(key), data => {
        if (key === 'models') showModels(data.models);
        else $('#oc-catalog').innerHTML = `<h4>${t("Skills ·")} ${data.skills.length}</h4>` +
          (data.skills.map(name => `<p>${esc(name)}</p>`).join('') || t("<p>No entries found.</p>"));
        monitor();
      });
    }
    $('#oc-deploy').onclick = () => {
      const removed = (status.deployment?.agents || []).filter(id=>!agents.includes(id));
      const impact = removed.length ? '\n'+tr('Registrations removed from the active deployment','활성 배포에서 등록 해제될 에이전트')+' · '+removed.join(', ') : '';
      if (!confirm(`${d.name} v${project.version} ${t("using")} ${model.trim()} ${t("as the model? This replaces any existing deployment.")}${impact}`)) return;
      perform(t("Validating and deploying…"), () => api('deploy',{...revision,model:model.trim()}), data => {
        status = data;
        model = status.model || model.trim();
        setup();
        report(t("Deployed. Start the Gateway and open Live run."));
      });
    };
    root.querySelectorAll('[data-gateway]').forEach(b => b.onclick = () => {
      const action = b.dataset.gateway;
      if (action !== 'start' && !confirm(`${t("Gateway action for this deployment")} ${controls[action]}${t("?")}`)) return;
      perform('Gateway '+controls[action]+t(" in progress…"), () => api('gateway',{action}), updateHealth);
    });
    updateHealth(status);
  }
  function showModels(list) {
    const provider = name => name.split('/')[0];
    const providers = [...new Set(list.map(provider))].sort();
    $('#oc-catalog').innerHTML = `
      <label>${t("Apply to")}<select id="oc-target"><option value="">${t("Deployment default")}</option>${choices('',agents)}</select></label>
      <p id="oc-assignment"></p>
      <button id="oc-inherit" class="outline" hidden>${t("Use default model")}</button>
      <label>${t("Provider")}<select id="oc-provider"><option value="">${t("All")}</option>
        ${providers.map(p => `<option>${esc(p)}</option>`).join('')}</select></label>
      <div id="oc-model-list"></div>`;
    const target = $('#oc-target');
    target.onchange = () => {
      $('#oc-inherit').hidden = !target.value;
      $('#oc-assignment').textContent = target.value ?
        t("Current model · ")+(d.agents[target.value].model || t("Default model"))+t(" · Save the design and redeploy after changes.") :
        t("Applies to agents without a model override.");
    };
    target.onchange();
    $('#oc-inherit').onclick = () => assignModel(target.value,'',model);
    const filter = $('#oc-provider');
    filter.onchange = () => {
      $('#oc-model-list').innerHTML = list.map((name,i) =>
        !filter.value || filter.value === provider(name) ? `<button class="entry" data-model="${i}">${esc(name)}</button>` : ''
      ).join('') || t("<p>No entries found.</p>");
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
    const health = g.healthy ? t("Healthy") : g.running ? t("Waiting for connection") : t("Stopped");
    $('#oc-health').innerHTML = `
      <div>CLI<strong>${installed ? esc(version || t("Installed")) : t("Not installed")}</strong></div>
      <div>${dep?.auth_scope === 'user' ? t("User ChatGPT sign-in") : t("Model authentication")}<strong>${authenticated == null?t("Unknown"):authenticated?t("Detected"):t("Required")}</strong></div>
      <div>Gateway${g.port?' · '+esc(g.port):''}<strong>${health}</strong></div>`;
    const tips = [];
    if (!installed) tips.push(t("Run <code>scripts/install-openclaw.sh</code> in the server terminal."));
    if (!enabled) tips.push(t("Live runs are disabled. Start the server with <code>STUDIO_OPENCLAW_ENABLED=1 python3 studio.py serve</code>."));
    if (dep?.auth_method === 'siwc' && authenticated !== true) {
      tips.push(t("Sign in once per user across agents and deployments. Run <code>./scripts/openclaw-operator.sh login-chatgpt</code> in the server terminal."));
    } else if (authenticated !== true && dep) {
      const provider = data.model.split('/')[0];
      const method = provider === 'openai' ? ' --method siwc' : '';
      tips.push(t("Authenticate the deployed agent in the server terminal. <code>scripts/openclaw-operator.sh models auth login --provider ")+esc(provider)+method+' --agent '+esc(dep.agents[0])+'</code>');
    }
    if (authenticated !== true) tips.push(t("Never enter API keys here."));
    $('#oc-help').innerHTML = tips.map(text => `<p>${text}</p>`).join('');
    $('[data-gateway=start]').disabled = !(ready() && dep && !g.running);
    $('[data-gateway=stop]').disabled = !enabled || !g.running;
    $('[data-gateway=restart]').disabled = !(ready() && g.running);
    $('#oc-deployed').textContent = dep ?
      `${t("Active deployment ·")} ${dep.project_id===project?.id?t("This project"):dep.project_id.slice(0,8)} v${dep.version} · ${data.model} ${t("· Agents")} ${dep.agents.length}` :
      t("No project deployed yet.");
    if (dep) $('#oc-deployed').textContent += dep.sandbox ? t(" · Docker sandbox configured") : t(" · No sandbox configured");
    const skills = Object.entries(dep?.installed_skills || {}).filter(([,ids]) => ids.length);
    $('#oc-installed').innerHTML = dep?.installed_skills ?
      t("<strong>Approved skills installed</strong>") + (skills.map(([id,ids]) =>
        `<p>${esc(id)} · ${esc(ids.join(', '))}</p>`).join('') || t(" · None")) : '';
    $('#oc-warnings').textContent = (dep?.warnings || []).join(' ');
    if (dep && (dep.inbound || dep.outbound)) {
      $('#oc-deployed').textContent += ` ${t("· Inbound routes")} ${dep.inbound || 0}${t(" · Outbound approvals")} ${dep.approved_outbound || 0}/${dep.outbound || 0}${t(" (no automatic delivery)")}`;
    }
    if (g.running) $('#oc-deployed').textContent += t(" Stop jobs and the Gateway before redeploying.");
    if (!agents.length) $('#oc-deployed').textContent += t(" Add an agent.");
    showLogs(logs);
    updateDeploy();
    monitor();
  }
  function showLogs(lines) {
    const log = $('#oc-logs');
    const atEnd = log.scrollHeight - log.scrollTop <= log.clientHeight + 8;
    const text = lines.join('\n') || t("No logs.");
    if (text !== log.textContent) log.textContent = text;
    if (atEnd) log.scrollTop = log.scrollHeight;
  }

  function confirmCall(ids, action = t("Start a live run"), mode = 'sequential', loop) {
    if (loop) action += ` ${t("for up to")} ${loop.max_rounds} ${t("rounds (up to")} ${loop.max_seconds} ${t("seconds ·")} ${loop.max_tokens} ${t("reported tokens)")}`;
    const calls = ids.map(id => id+' · '+(d.agents[id].model || status.model));
    return confirm(`${d.name} v${project.version} · ${modes[mode]}\n${calls.join('\n')}${t("\n\nInputs and step responses are sent to the model provider and may incur charges.")} ${action} ${t("Proceed?")}`);
  }
  function run() {
    if (!saved || !path.length) {
      const reason = !saved ? t("Save your design first.") : t("Add an agent first.");
      content.innerHTML = `<p>${reason}</p><button class="outline">${t("Open setup")}</button>`;
      content.querySelector('button').onclick = () => page('setup');
      return;
    }
    const roots = agents.filter(id => !d.connections.some(e => agent(d,e.source) && e.target === id));
    const first = roots.includes(path[0]) ? path[0] : roots[0] || path[0];
    content.innerHTML = `
      <h3>${esc(d.name)} · v${esc(project.version)} · ${esc(status.model)}</h3>
      ${canRun()?'':t("<p>Review settings and previews are available. Live runs require a deployment and Gateway connection.</p>")}
      <label>${t("Execution mode")}<select id="oc-mode">${Object.entries(modes).map(([key,title]) =>
        `<option value="${key}">${title}</option>`).join('')}</select></label>
      <p id="oc-guide"></p>
      <div id="oc-graph" hidden>
        <label>${t("Starting agent")}<select id="oc-start">${choices(first,agents)}</select></label>
        <p>${t("Select branches. A join collects incoming results and runs once.")}</p>
        <div id="oc-branches"></div>
        <p id="oc-validation" class="fail" role="status"></p>
      </div>
      <div id="oc-loop-options" hidden>
        <label class="oc-check"><input type="checkbox" id="oc-loop">${t("Repeat review until criteria are met")}</label>
        <div id="oc-bounds" hidden>
          <p>${t("Choose one final judge. Only revision targets and their downstream steps rerun. Calls in flight may exceed the token limit.")}</p>
          <div class="row">
            <label>${t("Max rounds")}<input id="oc-rounds" type="number" min="1" max="50" value="5"></label>
            <label>${t("Time limit (minutes)")}<input id="oc-minutes" type="number" min="1" max="1440" value="120"></label>
            <label>${t("Reported token limit")}<input id="oc-tokens" type="number" min="1" max="${maxTokens}" value="1000000"></label>
          </div>
          <label>${t("Minimum scores (1–100)")}<input id="oc-thresholds" value="quality=90"></label>
          <small>${t("Separate metrics with commas. Example accuracy=95, clarity=85")}</small>
          ${loopOptions}
        </div>
      </div>
      <div id="oc-path"></div>
      <button class="outline" id="oc-add">${icon('plus')}${t("Add step")}</button>
      <div id="oc-plan"></div>
      <small>${tr('If enabled, team automation can add paid calls. It is off during repeat review.',
        '팀 자동 관리가 활성화되면 추가 유료 호출이 발생할 수 있습니다. 반복 검토 중에는 자동 관리가 꺼집니다.')}</small>
      ${Object.values(d.groups).some(g => g.entry_agent) ? `<p>${tr(
        'Team handoffs are simulated before live execution. A mismatch blocks the job.',
        '실행 전에 팀 인계 경로를 시뮬레이션합니다. 순서가 다르면 실행이 차단됩니다.')}</p>` : ''}
      <label>${t("Live input")}<textarea id="oc-input" rows="4" placeholder="${t("Describe the task")}"></textarea></label>
      ${traceOption('oc-trace',true)}
      <label class="oc-check"><input type="checkbox" id="oc-stream" ${disabled(status.deployment?.streaming)}>
        ${t("Stream responses")}${status.deployment?.streaming ? '' : t(" · Redeploy to enable")}</label>
      <p>${t("No automatic channel delivery. Data is sent to the model provider and may incur charges. Jobs retain inputs and responses.")}</p>
      <button class="primary" id="oc-execute" ${disabled(input.trim())}>${icon('play')}${t("Live run")}</button>`;
    const next = prefix => prefix.length ? d.connections.filter(e => e.source === prefix.at(-1) &&
      agent(d,e.target) && !prefix.includes(e.target)).map(e => e.target) : agents;
    const mode = $('#oc-mode'), start = $('#oc-start');
    const planPath = [];
    const plan = mountPlan({box:$('#oc-plan'),path:planPath,d,esc,initialRoute:{kind:'direct'},
      installedSkills:current(status.deployment) ? status.deployment.installed_skills || {} : {}});
    function refreshPlan() {
      // Only a fixed sequence has an unambiguous next recipient.
      planPath.splice(0,planPath.length,...(mode.value==='sequential' ? path : [start.value]));
      plan.refresh();
    }
    function steps() {
      $('#oc-path').innerHTML = path.map((id,i) => `<div class="row step"><span>${i+1}</span>
        <select aria-label="${t("Step")} ${i+1}">${choices(id,next(path.slice(0,i)))}</select>
        <button aria-label="${t("Remove from step")} ${i+1}" ${disabled(i)}>${icon('x')}</button></div>`).join('');
      root.querySelectorAll('.step').forEach((el,i) => {
        el.querySelector('select').onchange = e => { path.splice(i,path.length,e.target.value); steps(); };
        el.querySelector('button').onclick = () => { path.splice(i); steps(); };
      });
      refreshPlan();
      $('#oc-add').disabled = !next(path).length || path.length >= 32;
    }
    steps();
    $('#oc-add').onclick = () => { path.push(next(path)[0]); steps(); };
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
        sequential:t("Each response becomes the next step’s input."),
        parallel:t("Run all connected branches. Independent tasks can run concurrently."),
        delegate:t("Agents select recipients based on results. Selecting none ends the branch.")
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
            <small>${parents.length?'← '+esc(parents.join(', ')):t("Start")}</small></label>`;
        }).join('');
        const remaining = new Set(selected);
        while (remaining.size) {
          const source = [...remaining].find(id => !edges.some(e => e.target===id && remaining.has(e.source)));
          if (!source) {
            $('#oc-validation').textContent = t("Cycle detected. Deselect a branch or edit the design.");
            break;
          }
          remaining.delete(source);
        }
        if (selected.length > 32) $('#oc-validation').textContent = t("Select up to 32 agents.");
      }
      refreshPlan();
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
        if (!ids.every(id=>agents.includes(id))) throw Error(t("One or more assigned agents were removed from the design."));
        start.value=ids[0];
        excluded.clear();
        agents.filter(a=>!ids.includes(a)).forEach(a=>excluded.add(a));
        branches();
        if (ids.length!==selected.length || ids.some(a=>!selected.includes(a))) throw Error(t("Check saved connections."));
      }});
    $('#oc-execute').onclick = () => {
      const data = {...revision,path:selected,input,mode:mode.value,stream:$('#oc-stream').checked};
      if ($('#oc-trace').checked) data.trace_claims = true;
      if (data.mode==='parallel' && $('#oc-loop').checked) {
        try { data.loop=collectPolicy(); }
        catch (error) { report(error.message,true); return; }
      }
      const choice = plan.payload().route;
      let action = t("Start a live run");
      if (choice && choice.kind !== 'direct') {
        data.route = choice;
        action += ' · '+$('#oc-plan select').selectedOptions[0].textContent;
      }
      if (confirmCall(selected,action,data.mode,data.loop)) perform(t("Starting job…"), () => api('run',data), showJob);
    };
  }
  function route(job) {
    const mode = job.mode || 'sequential';
    const label = job.round_label ? job.round_label+' · ' : '';
    const skill = job.route?.kind==='skill' ? ' · '+tr('Skill','스킬')+' '+job.route.skill : '';
    const team = job.team_events?.length ? ' · '+tr('Team events','팀 이벤트')+' '+job.team_events.length : '';
    return esc(label+modes[mode]+' · '+job.path.join(mode==='sequential'?' → ':', ')+(job.stream?t(" · Live"):'')+skill+team);
  }
  function history({jobs}) {
    content.innerHTML = `<h3>${t("All projects · Last")} ${jobs.length}${t(" jobs")}</h3>` + (jobs.map(job =>
      `<button class="entry" data-job="${esc(job.id)}" data-status="${esc(job.status)}">
        <b>${esc(jobState(job))}</b>${route(job)}
        <small>${job.project_id===project?.id?t("Current project"):esc(job.project_id.slice(0,8))} · v${esc(job.version)}<br>${esc(job.id.slice(0,8))}</small>
      </button>`).join('') || t("<p>No live jobs yet.</p>"));
    root.querySelectorAll('[data-job]').forEach(b => b.onclick = () =>
      perform(t("Loading job…"), () => api('jobs/'+encodeURIComponent(b.dataset.job)), showJob));
  }
  function showJob(job) {
    root.parentElement.scrollTop = 0;
    content.innerHTML = `
      <div class="row"><button id="oc-back">${t("‹ Jobs")}</button><b role="status" id="oc-state"></b>
        <button class="primary" id="oc-resume" hidden>${t("Resume")}</button>
        <button class="outline" id="oc-control"></button></div>
      <small>${t("Job")} ${esc(job.id)} · v${esc(job.version)}</small>
      ${job.resumed_from ? `<p>${t("Previous job")} ${esc(job.resumed_from)}${t(" · Continued")}</p>` : ''}
      <p>${route(job)}</p>
      <button class="outline" id="oc-execution">${t("Execution views")}</button>
      <button class="outline" id="oc-overlay" hidden>${tr('Show on organization','조직도에 표시')}</button>
      <div id="oc-plan-history"></div><div id="oc-team-history"></div>
      <div id="oc-error" class="fail"></div>
      <pre class="oc-log" id="oc-logs" aria-label="${t("Job log")}"></pre>
      <details><summary>${t("Live input")}</summary><pre>${esc(job.input)}</pre></details>
      <div id="oc-review"></div><div id="oc-action"></div><div id="oc-progress"></div><div id="oc-partial"></div><div id="oc-results"></div>`;
    $('#oc-back').onclick = () => page('jobs');
    $('#oc-execution').onclick = () => openExecution('job',job.id,request);
    updateJob(job);
  }
  function updateJob(job) {
    const active = job.status === 'running' || job.status === 'stopping';
    const url = 'jobs/'+encodeURIComponent(job.id);
    const control = $('#oc-control');
    content.dataset.status = job.status;
    const overlay = $('#oc-overlay');
    overlay.hidden = !(current(job) && Object.keys(d.groups).length && canShowLiveOverlay(job));
    // Stop must also retire a matching historical overlay after local edits.
    refreshLiveOverlay(job);
    overlay.onclick = overlay.hidden ? null : () => showLiveOverlay({job,d,close,render,reopen,esc,readJob:()=>api(url)});
    const planned = job.route && !job.steps.some(step => step.route)
      ? [{agent:job.route.agent,route:job.route}] : job.steps;
    $('#oc-plan-history').innerHTML = routingHistory({steps:planned},esc);
    const team = $('#oc-team-history');
    const snapshot = JSON.stringify([job.team_events,job.team_budget,job.team_outputs]);
    if (snapshot !== team.snapshot) {
      team.snapshot = snapshot;
      const expanded = new Set([...team.querySelectorAll('details[open]')].map(el=>el.querySelector('summary').textContent));
      team.innerHTML = teamHistory(job,esc) +
        (job.team_budget ? `<details><summary>${tr('Shared budget','공유 예산')}</summary><pre>${esc(JSON.stringify(job.team_budget,null,2))}</pre></details>` : '') +
        (job.team_outputs || []).map(step => `<details><summary>${esc(step.agent)} · ${t("Output")}</summary>
          ${step.quality_metric === 'quote_coverage' ? `<p>${tr('Quote coverage','인용 근거 비율')} · ${step.quality == null ? '—' : esc(step.quality)+'%'}</p>` : ''}
          <pre>${esc(step.output)}</pre><small>${t("Token usage ·")} ${esc(JSON.stringify(step.usage || {}))}</small></details>`).join('');
      team.querySelectorAll('details').forEach(el=>{el.open=expanded.has(el.querySelector('summary').textContent);});
    }
    const skipped = job.skipped || [];
    $('#oc-state').textContent = `${jobState(job)} ${t("· Completed")} ${job.steps.length}/${job.path.length - skipped.length}`;
    if (job.loop) {
      const review = $('#oc-review');
      if (review.dataset.round !== String(job.round)) {
        $('#oc-results').replaceChildren();
        review.dataset.round = String(job.round);
      }
      const budget = job.roadmap_budget;
      const task = budget?.max_tasks ? t("Task ")+budget.task_number+'/'+budget.max_tasks : '';
      const summary = [task,job.round+'/'+job.loop.max_rounds+t(" review round"),job.tokens_used+t(" tokens"),
        job.outcome==='author_review'?t("Awaiting user approval"):job.outcome==='needs_author'?t("Awaiting review"):'',reasonLabel(job.stop_reason)].filter(Boolean);
      review.innerHTML = '<p>'+esc(summary.join(' · '))+'</p>'+(job.reviews||[]).map((r,i)=>
        `<details><summary>${esc(r.round)}${t(" ·")} ${esc(reasonLabel(r.reason))}</summary><pre>${esc(JSON.stringify(r,null,2))}</pre></details>`).join('');
    }
    if (job.loop && !active) {
      $('#oc-review').insertAdjacentHTML('beforeend',
        t("<details><summary>Shared goal and review settings</summary><pre>")+esc(JSON.stringify({loop:job.loop,notes:job.notes},null,2))+'</pre></details>'+
        (job.rounds||[]).map((steps,i)=>`<details><summary>${i+1}${t(" · Round output")}</summary>${steps.map(s=>`<b>${esc(s.agent)}</b><pre>${esc(s.output)}</pre>`).join('')}</details>`).join(''));
      reviewActions({$,job,url,api,perform,showJob,esc,confirmCall,
        canContinue:current(job)&&canRun()&&job.deployment===status.deployment?.generation});
    }
    $('#oc-progress').textContent = [
      job.running_agents?.length && t("Running · ")+job.running_agents.join(', '),
      skipped.length && t("Skipped · ")+skipped.join(', ')
    ].filter(Boolean).join(' / ');
    $('#oc-partial').innerHTML = Object.entries(job.partial || {}).map(([id,text]) =>
      `<article><strong>${esc(id)} ${t("· Partial response")}</strong><pre>${esc(text)}</pre></article>`).join('');
    $('#oc-error').textContent = job.error || '';
    control.textContent = active ? t("Stop job") : t("Restart from scratch");
    control.disabled = active ? job.status === 'stopping' : !current(job) || !canRun() || (job.deployment && job.deployment !== status.deployment.generation);
    const resume = $('#oc-resume');
    resume.hidden = !['failed','stopped'].includes(job.status);
    resume.disabled = control.disabled || !!job.team_pending?.length;
    if (!resume.hidden && job.team_pending?.length) {
      $('#oc-error').textContent += ' '+tr('Usage uncertain. Reconcile team registrations before starting a new job.',
        '사용량이 불확실합니다. 새 작업을 시작하기 전에 팀 등록 상태를 확인하세요.')+' '+job.team_pending.join(', ');
    }
    resume.onclick = () => {
      const remaining = job.path.filter(id => !job.steps.some(step => step.agent === id) && !skipped.includes(id));
      if (confirmCall(job.loop?job.path:remaining,t("Reuse completed steps and resume"),job.mode,job.loop))
        perform(t("Resuming…"), () => api(url+'/resume',{}), showJob);
    };
    if (!active && control.disabled) report(t("The original deployment and Gateway are required. If the deployment changed, start a new job in Live run."));
    control.onclick = () => {
      if (active) perform(t("Requesting stop…"), () => api(url+'/stop',{}), updateJob);
      else if (confirmCall(job.path,t("Restart with the same input"),job.mode,job.loop)) perform(t("Restarting…"), () => api(url+'/restart',{}), showJob);
    };
    showLogs(job.logs);
    const results = $('#oc-results');
    for (let i=results.childElementCount; i<job.steps.length; i++) {
      const step = job.steps[i];
      const usage = Object.entries(step.usage || {}).map(([key,n]) => (tokens[key] || key)+' '+n).join(' · ');
      results.insertAdjacentHTML('beforeend',`<article><strong>${i+1}. ${esc(step.agent)}</strong>
        <pre>${esc(step.output)}</pre>
        ${Array.isArray(step.next)?`<p>${t("Delegated to ·")} ${esc(step.next.join(', ') || t("None (end)"))}</p>`:''}
        <small>${t("Token usage ·")} ${esc(usage || t("Unavailable"))}</small></article>`);
    }
    if (!active && job.trace_claims) {
      request('/api/claims/job/'+encodeURIComponent(job.id)).then(({claims}) => {
        if (!results.isConnected) return;
        results.querySelectorAll('article > pre').forEach((pre,i) => {
          linkStatements(pre,claims,job.steps[i].agent,id => openExecution('job',job.id,request,id));
        });
      }).catch(() => {}); // The full viewer provides retry if this optional preview fails.
    }
    if (active) poll(job.stream ? 600 : 1500, () => api(url), updateJob);
  }
  if (jobId) {
    perform(t("Loading job…"), async () => {
      status = await api('status');
      return api('jobs/'+encodeURIComponent(jobId));
    },showJob);
  } else page('setup');
}
