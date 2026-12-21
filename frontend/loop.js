// Review controls share a policy format with HTTP and MCP.
const ids = text => text.split(',').map(v=>v.trim()).filter(Boolean);
const labels = {passed:'통과',pause_condition:'일시정지 조건 충족',condition_unmet:'추가 조건 미충족',
  repeated_objection:'같은 이의 반복',no_progress:'개선 정체',round_limit:'회차 한도',token_limit:'토큰 한도',
  time_limit:'시간 한도',author_required:'사용자 판단 필요',invalid_report:'판정 형식 오류',
  missing_repair_plan:'수정 계획 필요',usage_unavailable:'사용량 누락',retry:'재검토'};
export const reasonLabel = code => labels[code] || code;
export const options = `
  <label>공통 목표<textarea rows="2" maxlength="1500" id="oc-objective" placeholder="모든 참여자가 지켜야 할 목적과 범위"></textarea></label>
  <label>공유 자료<textarea rows="2" maxlength="6000" id="oc-context" placeholder="근거, 제약, 용어 정의"></textarea></label>
  <label class="oc-check"><input id="oc-share" type="checkbox">최근 3회 점수와 남은 쟁점 ID를 참여자에게 공유</label>
  <details><summary>담당자와 종료 조건</summary>
    <label>수정 담당 ID<input id="oc-targets" placeholder="비우면 필수 검토자와 최종 평가자를 제외한 전체"></label>
    <label>필수 검토자 ID<input id="oc-reviewers" placeholder="최종 평가자와 직접 연결된 ID를 쉼표로 구분"></label>
    <div class="row"><label>같은 이의 반복 횟수<input id="oc-repeat" type="number" min="0" max="50" value="2"></label>
    <label>개선 없는 회차 수<input id="oc-stall" type="number" min="0" max="50" value="2"></label></div>
    <small>0은 해당 정지 조건을 해제합니다. 필수 검토자는 모두 동의해야 합니다.</small>
    <label>추가 통과 조건 · JSON<textarea id="oc-success" rows="3" placeholder='{"field":"check.tests","op":"eq","value":true}'></textarea></label>
    <label>일시정지 조건 · JSON<textarea id="oc-pause" rows="2" placeholder='{"field":"issues","op":"gte","value":5}'></textarea></label>
    <div class="row"><button class="outline" id="oc-all">AND 예시</button><button class="outline" id="oc-any">OR 예시</button></div>
    <small>예시는 추가 통과 조건에 입력됩니다. check 항목은 평가자가 근거를 보고 판정합니다.</small>
  </details>
  <div class="row oc-profile"><button id="oc-load-loop" class="outline">설정 불러오기</button>
    <button id="oc-save-loop" class="outline">설정 저장</button></div>
  <small>목표와 공유 자료는 프로젝트에 저장됩니다. 실제 실행 시 모델에 전달됩니다.</small>
  <details><summary>판정 미리보기 · 모델 호출 없음</summary>
    <label>가상 평가 점수<input id="oc-test-score" type="number" min="0" max="100" value="95"></label>
    <label>미해결 쟁점 수<input id="oc-test-issues" type="number" min="0" max="100" value="0"></label>
    <label class="oc-check"><input type="checkbox" id="oc-test-pass" checked>필수 검토자와 추가 검사 모두 통과</label>
    <button id="oc-preview" class="outline">조건 검사</button>
    <output id="oc-preview-result" role="status"></output>
  </details>`;

export function bindPolicy({$,request,revision,selection,restore,perform,report,api}) {
  const url='/api/projects/'+revision.project_id+'/loop';
  let rev=0;
  const value = id => $('#oc-'+id).value.trim();
  function collect() {
    const fields=value('thresholds').split(',').map(pair=>pair.split('=').map(v=>v.trim()));
    if (fields.some(p=>p.length!==2 || !p[0] || !/^\d+$/.test(p[1]) || +p[1]<1 || +p[1]>100)
        || new Set(fields.map(p=>p[0])).size!==fields.length) throw Error('항목별 기준을 확인하세요. 예시 accuracy=95, clarity=85');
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
    if (!el.value || confirm('기존 추가 통과 조건을 예시로 교체할까요?'))
      el.value=JSON.stringify({[op]:['tests','evidence'].map(name=>({field:'check.'+name,op:'eq',value:true}))});
  };
  $('#oc-load-loop').onclick=()=>perform('설정 확인 중',()=>request(url),profile=>{
    if (!profile.config) { report('아직 저장된 검토 설정이 없습니다.'); return; }
    if (profile.version!==revision.version && !confirm('이전 설계의 검토 설정입니다. 연결을 확인한 뒤 다시 저장하세요. 불러올까요?')) return;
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
    report('저장한 검토 설정을 불러왔습니다.');
  });
  $('#oc-save-loop').onclick=()=>perform('검토 설정 저장 중',()=>request(url,
    {...revision,revision:rev,path:selection(),loop:collect()},'PUT'),p=>{
    rev=p.revision;
    report('현재 프로젝트에 검토 설정을 저장했습니다.');
  });
  $('#oc-preview').onclick=()=>perform('조건 확인 중',()=>{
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
    if (!Number.isInteger(score)||score<0||score>100) throw Error('가상 평가 점수는 0–100입니다.');
    if (!Number.isInteger(count)||count<0||count>100) throw Error('쟁점 수는 0–100입니다.');
    const reviewers=loop.reviewers||[];
    const targets=loop.targets||selection().filter(id=>!reviewers.includes(id));
    const issues=Array.from({length:count},(_,i)=>'item-'+i);
    const scores=Object.fromEntries(Object.keys(loop.thresholds).map(k=>[k,+value('test-score')]));
    const sample={decision:count?'revise':'author_review',scores,checks,critical_errors:0,
      issues,targets:count?targets.slice(0,1):[],feedback:count?'수정 예시':''};
    return api('preview',{...revision,loop,path:selection(),round:1,report:sample,
      votes:Object.fromEntries(reviewers.map(id=>[id,pass?'pass':'revise']))});
  },p=>{ $('#oc-preview-result').textContent='1차 예상 결과 · '+reasonLabel(p.result.reason)+' · 평가자 '+p.judge; });
  return collect;
}

export function reviewActions({$,job,url,api,perform,showJob,esc,canContinue,confirmCall}) {
  const panel=$('#oc-action');
  if (!job.loop || job.status!=='succeeded') return;
  if (job.approved) { panel.textContent='승인 완료 · '+job.approved; return; }
  if (job.continued_by) { panel.textContent='이어진 작업 · '+job.continued_by; return; }
  const budget=['time_limit','token_limit'].includes(job.stop_reason);
  const c=job.loop;
  panel.innerHTML=(job.stop_reason==='passed'?'<button class="primary" id="oc-approve">결과 승인</button>':'')+
    (job.missing_usage?'<p>누적 사용량을 확인할 수 없습니다.</p>':`
    <details><summary>${budget?'예산 연장 후 재개':'수정 요청 및 재검토'}</summary>
      <p>사용 시간 ${Math.ceil(job.elapsed||0)}초 · 누적 한도를 입력하세요.</p>
      <div class="row"><label>총 회차<input id="oc-more-rounds" type="number" max="50" value="${c.max_rounds}"></label>
      <label>총 시간(초)<input id="oc-more-time" type="number" max="86400" value="${c.max_seconds}"></label>
      <label>총 토큰<input id="oc-more-tokens" type="number" max="10000000" value="${c.max_tokens}"></label></div>
      ${budget?'':`<label>수정 담당 ID<input id="oc-fix" placeholder="${esc((c.targets||[]).join(', '))}"></label>
      <label>수정 요청<textarea id="oc-note" maxlength="3000"></textarea></label>`}
      <button class="outline" id="oc-continue" ${canContinue?'':'disabled'}>사용량 이어서 실행</button>
    </details>`);
  if ($('#oc-approve')) $('#oc-approve').onclick=()=>{
    if (confirm('현재 검토 결과를 승인할까요? 외부로 전송하지 않습니다.'))
      perform('승인 기록 중',()=>api(url+'/approve',{}),showJob);
  };
  if ($('#oc-continue')) $('#oc-continue').onclick=()=>{
    const limits={max_rounds:+$('#oc-more-rounds').value,max_seconds:+$('#oc-more-time').value,
      max_tokens:+$('#oc-more-tokens').value};
    const data={limits,note:$('#oc-note')?.value||'',targets:ids($('#oc-fix')?.value||'')};
    if (confirmCall(job.path,'누적 사용량을 유지하고',job.mode,limits))
      perform('검토 재개 중',()=>api(url+'/continue',data),showJob);
  };
}
