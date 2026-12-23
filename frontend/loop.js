import { t } from './i18n.js';
export const maxTokens = 30_000_000;
// Review controls share a policy format with HTTP and MCP.
const ids = text => text.split(',').map(v=>v.trim()).filter(Boolean);
const labels = {passed:t("Passed"),pause_condition:t("Pause condition met"),condition_unmet:t("Additional condition unmet"),
  repeated_objection:t("Repeated issue"),no_progress:t("No progress"),round_limit:t("Round limit"),token_limit:t("Token limit"),
  time_limit:t("Time limit"),author_required:t("Human decision needed"),invalid_report:t("Invalid evaluation"),
  missing_repair_plan:t("Revision plan needed"),usage_unavailable:t("Usage unavailable"),retry:t("Review again")};
export const reasonLabel = code => labels[code] || code;
export const options = `
  <label>${t("Shared goal")}<textarea rows="2" maxlength="1500" id="oc-objective" placeholder="${t("Goal and scope for all participants")}"></textarea></label>
  <label>${t("Shared context")}<textarea rows="2" maxlength="6000" id="oc-context" placeholder="${t("Evidence, constraints and definitions")}"></textarea></label>
  <label class="oc-check"><input id="oc-share" type="checkbox">${t("Share the last three scores and open issue IDs")}</label>
  <details><summary>${t("Assignments and stop conditions")}</summary>
    <label>${t("Revision target IDs")}<input id="oc-targets" placeholder="${t("Default to all except required reviewers and judge")}"></label>
    <label>${t("Required reviewer IDs")}<input id="oc-reviewers" placeholder="${t("Comma-separated IDs linked directly to the judge")}"></label>
    <div class="row"><label>${t("Repeated issue limit")}<input id="oc-repeat" type="number" min="0" max="50" value="2"></label>
    <label>${t("Rounds without progress")}<input id="oc-stall" type="number" min="0" max="50" value="2"></label></div>
    <small>${t("Set a limit to 0 to disable it. All required reviewers must agree.")}</small>
    <label>${t("Extra pass condition · JSON")}<textarea id="oc-success" rows="3" placeholder='{"field":"check.tests","op":"eq","value":true}'></textarea></label>
    <label>${t("Pause condition · JSON")}<textarea id="oc-pause" rows="2" placeholder='{"field":"issues","op":"gte","value":5}'></textarea></label>
    <div class="row"><button class="outline" id="oc-all">${t("AND example")}</button><button class="outline" id="oc-any">${t("OR example")}</button></div>
    <small>${t("Examples replace the extra pass condition. The judge evaluates each check against the evidence.")}</small>
  </details>
  <div class="row oc-profile"><button id="oc-load-loop" class="outline">${t("Load settings")}</button>
    <button id="oc-save-loop" class="outline">${t("Save settings")}</button></div>
  <small>${t("Goals and context are saved with the project and sent to models during live runs.")}</small>
  <details><summary>${t("Preview decision · No model calls")}</summary>
    <label>${t("Sample score")}<input id="oc-test-score" type="number" min="0" max="100" value="95"></label>
    <label>${t("Open issues")}<input id="oc-test-issues" type="number" min="0" max="100" value="0"></label>
    <label class="oc-check"><input type="checkbox" id="oc-test-pass" checked>${t("All required reviewers and extra checks pass")}</label>
    <button id="oc-preview" class="outline">${t("Test conditions")}</button>
    <output id="oc-preview-result" role="status"></output>
  </details>`;

export function bindPolicy({$,request,revision,selection,restore,perform,report,api}) {
  const url='/api/projects/'+revision.project_id+'/loop';
  let rev=0;
  const value = id => $('#oc-'+id).value.trim();
  function collect() {
    const fields=value('thresholds').split(',').map(pair=>pair.split('=').map(v=>v.trim()));
    if (fields.some(p=>p.length!==2 || !p[0] || !/^\d+$/.test(p[1]) || +p[1]<1 || +p[1]>100)
        || new Set(fields.map(p=>p[0])).size!==fields.length) throw Error(t("Check the thresholds. Example accuracy=95, clarity=85"));
    const cfg={max_rounds:+value('rounds'),max_seconds:+value('minutes')*60,max_tokens:+value('tokens'),
      thresholds:Object.fromEntries(fields.map(([k,v])=>[k,+v]))};
    if ($('#oc-share').checked) cfg.share_progress=true;
    for (const k of ['objective','context']) if (value(k)) cfg[k]=value(k);
    for (const k of ['targets','reviewers']) if (value(k)) cfg[k]=ids(value(k));
    for (const [k,name] of [['repeat','repeat_limit'],['stall','stall_rounds']])
      if (+value(k)!==2) cfg[name]=+value(k);
    for (const k of ['success','pause']) if (value(k)) cfg[k+'_when']=JSON.parse(value(k));
    return cfg;
  }
  for (const op of ['all','any']) $('#oc-'+op).onclick=()=>{
    const el=$('#oc-success');
    if (!el.value || confirm(t("Replace the current pass condition with this example?")))
      el.value=JSON.stringify({[op]:['tests','evidence'].map(name=>({field:'check.'+name,op:'eq',value:true}))});
  };
  $('#oc-load-loop').onclick=()=>perform(t("Checking settings"),()=>request(url),profile=>{
    if (!profile.config) { report(t("No review settings saved yet.")); return; }
    if (profile.version!==revision.version && !confirm(t("These settings belong to an older design. Check connections and save again. Load them?"))) return;
    const {path,loop:c}=profile.config;
    restore(path);
    rev=profile.revision;
    $('#oc-share').checked=!!c.share_progress;
    const values={rounds:c.max_rounds,minutes:c.max_seconds/60,tokens:c.max_tokens,
      thresholds:Object.entries(c.thresholds).map(([k,v])=>k+'='+v).join(', '),
      targets:c.targets.join(', '),reviewers:c.reviewers.join(', '),repeat:c.repeat_limit??2,
      stall:c.stall_rounds??2,objective:c.objective,context:c.context,
      success:JSON.stringify(c.success_when),pause:JSON.stringify(c.pause_when)};
    for (const [k,v] of Object.entries(values)) $('#oc-'+k).value=v??'';
    report(t("Review settings loaded."));
  });
  $('#oc-save-loop').onclick=()=>perform(t("Saving settings"),()=>request(url,
    {...revision,revision:rev,path:selection(),loop:collect()},'PUT'),p=>{
    rev=p.revision;
    report(t("Review settings saved for this project."));
  });
  $('#oc-preview').onclick=()=>perform(t("Checking conditions"),()=>{
    const loop=collect(), pass=$('#oc-test-pass').checked;
    const checks=Object.create(null);
    function scan(node) {
      if (typeof node?.field==='string' && node.field.startsWith('check.')) checks[node.field.slice(6)]=pass;
      const parts=node?.all??node?.any;
      if (Array.isArray(parts)) parts.forEach(scan);
    }
    scan(loop.success_when); scan(loop.pause_when);
    const count=+value('test-issues');
    const score=+value('test-score');
    if (!Number.isInteger(score)||score<0||score>100) throw Error(t("Score must be 0–100."));
    if (!Number.isInteger(count)||count<0||count>100) throw Error(t("Issue count must be 0–100."));
    const reviewers=loop.reviewers||[];
    const targets=loop.targets||selection().filter(id=>!reviewers.includes(id));
    const issues=Array.from({length:count},(_,i)=>'item-'+i);
    const scores=Object.fromEntries(Object.keys(loop.thresholds).map(k=>[k,+value('test-score')]));
    const sample={decision:count?'revise':'author_review',scores,checks,critical_errors:0,
      issues,targets:count?targets.slice(0,1):[],feedback:count?t("Sample correction"):''};
    return api('preview',{...revision,loop,path:selection(),round:1,report:sample,
      votes:Object.fromEntries(reviewers.map(id=>[id,pass?'pass':'revise']))});
  },p=>{ $('#oc-preview-result').textContent=t("Round 1 preview · ")+reasonLabel(p.result.reason)+t(" · Judge ")+p.judge; });
  return collect;
}

export function reviewActions({$,job,url,api,perform,showJob,esc,canContinue,confirmCall}) {
  const panel=$('#oc-action');
  if (!job.loop || job.status!=='succeeded') return;
  if (job.approved) { panel.textContent=t("Approved · ")+job.approved; return; }
  if (job.continued_by) { panel.textContent=t("Continuation · ")+job.continued_by; return; }
  const budget=['time_limit','token_limit'].includes(job.stop_reason);
  const c=job.loop;
  panel.innerHTML=(job.stop_reason==='passed'?t("<button class=\"primary\" id=\"oc-approve\">Approve result</button>"):'')+
    (job.missing_usage?t("<p>Cumulative usage unavailable.</p>"):`
    <details><summary>${budget?t("Extend budget and resume"):t("Request changes and review")}</summary>
      <p>${t("Elapsed time")} ${Math.ceil(job.elapsed||0)} ${t("seconds · Enter cumulative limits.")}</p>
      <div class="row"><label>${t("Total rounds")}<input id="oc-more-rounds" type="number" max="50" value="${c.max_rounds}"></label>
      <label>${t("Total seconds")}<input id="oc-more-time" type="number" max="86400" value="${c.max_seconds}"></label>
      <label>${t("Total tokens")}<input id="oc-more-tokens" type="number" max="${maxTokens}" value="${c.max_tokens}"></label></div>
      ${budget?'':`<label>${t("Revision target IDs")}<input id="oc-fix" placeholder="${esc((c.targets||[]).join(', '))}"></label>
      <label>${t("Request changes")}<textarea id="oc-note" maxlength="3000"></textarea></label>`}
      <button class="outline" id="oc-continue" ${canContinue?'':'disabled'}>${t("Continue with usage")}</button>
    </details>`);
  if ($('#oc-approve')) $('#oc-approve').onclick=()=>{
    if (confirm(t("Approve this review? Nothing will be sent externally.")))
      perform(t("Recording approval"),()=>api(url+'/approve',{}),showJob);
  };
  if ($('#oc-continue')) $('#oc-continue').onclick=()=>{
    const limits={max_rounds:+$('#oc-more-rounds').value,max_seconds:+$('#oc-more-time').value,
      max_tokens:+$('#oc-more-tokens').value};
    const data={limits,note:$('#oc-note')?.value||'',targets:ids($('#oc-fix')?.value||'')};
    if (confirmCall(job.path,t("Keep cumulative usage and"),job.mode,limits))
      perform(t("Resuming review"),()=>api(url+'/continue',data),showJob);
  };
}
