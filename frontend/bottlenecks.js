// Job snapshots have second-resolution clocks. Within a second the append-only
// log establishes order. A Stop request can only advance to a terminal state.
export function acceptsJobUpdate(run,job) {
  if (run.status==='stopping') return ['stopped','failed'].includes(job.status);
  if (run.status!=='running') return false;
  if (job.status==='stopping' || job.status==='stopped') return true;
  if (Date.parse(job.updated_at)<Date.parse(run.updated_at) ||
      (run.logs ?? []).some((line,i)=>job.logs?.[i]!==line)) return false;
  return ['status','updated_at','round','running_agents','skipped','steps','logs','partial']
    .some(key=>JSON.stringify(run[key])!==JSON.stringify(job[key]));
}

function clock(value) {
  return typeof value==='string' && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)$/.test(value)
    ? Date.parse(value) : NaN;
}

function timings(run) {
  const events = new Map();
  // A resume creates a new log even when the round counter is retained.
  let current = !(run.round>1) || Boolean(run.resumed_from);
  let aborted = false;
  for (const line of run.logs ?? []) {
    if (typeof line!=='string') continue;
    const [time,agent,verb,extra] = line.split(' ');
    const round = line.match(/^\S+ (?:Starting review round (\d+)|(\d+)차 검토 시작) · /);
    if (round || /^\S+ (Roadmap escalation|로드맵 검토 확대) · /.test(line)) {
      events.clear();
      aborted = false;
      if (round) current = Number(round[1] ?? round[2])===run.round;
      continue;
    }
    if (!current || extra!=null || !run.path.includes(agent)) continue;
    // On failure the scheduler drains outstanding calls without dispatching
    // downstream work. Their later completions cannot establish a wait.
    if (aborted) continue;
    if (['started','시작'].includes(verb)) events.set(agent,{start:clock(time)});
    if (['completed','완료','failed','실패'].includes(verb)) {
      aborted = ['failed','실패'].includes(verb);
      if (aborted && ['stopping','stopped'].includes(run.status)) continue;
      events.set(agent,{start:events.get(agent)?.start,end:clock(time),failed:aborted});
    }
  }
  return {events,aborted};
}

export function bottlenecks(run) {
  const {events,aborted} = timings(run);
  const steps = new Map((run.steps ?? []).map(step=>[step.agent,step]));
  const running = run.status==='running';
  const rows = run.path.map((agent,index)=>{
    const parents = (run.mode ?? 'sequential')==='sequential' ? (index ? [run.path[index-1]] : []) :
      run.design.connections.filter(edge=>edge.target===agent && run.path.includes(edge.source)).map(edge=>edge.source);
    // A confirmed delegation makes the join wait for all possible parents
    // until each completes or is skipped (Workflow.advance).
    const selected = run.mode!=='delegate' || parents.some(id=>steps.get(id)?.next?.includes(agent));
    const required = selected ? parents.filter(id=>!run.skipped?.includes(id)) : [];
    const status = steps.get(agent)?.status;
    const failed = events.get(agent)?.failed || (status==='failed' && !['stopping','stopped'].includes(run.status));
    const state = run.skipped?.includes(agent) ? 'skipped' :
      failed || status==='blocked' ? 'blocked' : status==='failed' ? 'unknown' :
      steps.has(agent) ? 'done' : running && run.running_agents?.includes(agent) ? 'active' : 'unknown';
    return {agent,parents:required,state};
  });
  const byId = new Map(rows.map(row=>[row.agent,row]));
  const visited = new Set();
  function blocked(agent) {
    const row = byId.get(agent);
    if (!visited.has(agent) && row.state==='unknown') {
      visited.add(agent);
      if (row.parents.some(blocked)) row.state='blocked';
    }
    return row.state==='blocked';
  }
  let longest = null;
  for (const row of rows) {
    blocked(row.agent);
    if (row.state==='skipped') continue;
    row.pending = row.parents.filter(id=>!['done','skipped'].includes(byId.get(id).state));
    if (running && !aborted && row.state==='unknown' && row.pending.length) row.state='waiting';
    // A delegate decision arrives at completion, so parent runtime alone
    // cannot establish when the target became a consumer.
    if (run.mode==='delegate') continue;
    // Measure only the observed portion during which a required parent ran.
    // A dispatch gap can have other causes (e.g. concurrency or access limits).
    for (const id of row.parents) {
      const event = events.get(id);
      const end = !aborted && byId.get(id).state==='active' ? clock(run.updated_at) : event?.end;
      const seconds = (end-event?.start)/1000;
      if (seconds>=0 && (!longest || seconds>longest.seconds)) longest = {agent:row.agent,dependency:id,seconds};
    }
  }
  return {rows,longest};
}

export function renderBottlenecks(run,esc,language) {
  if (!run.live) return '';
  const tr = (en,ko)=>language==='ko' ? ko : en;
  const labels = {waiting:tr('Waiting','대기 중'),active:tr('Active','실행 중'),
    blocked:tr('Blocked','차단됨'),unknown:tr('Unconfirmed','미확인')};
  const {rows,longest} = bottlenecks(run);
  const summary = longest ? esc(longest.agent)+' ← '+esc(longest.dependency)+' · '+longest.seconds+tr(' s','초')
    : tr('Unknown duration','시간 미상');
  return `<section class="bottlenecks"><h3>${tr('Job bottlenecks','작업 병목')}</h3>
    <strong>${tr('Longest confirmed wait','가장 긴 확인된 대기 시간')} · ${summary}</strong>
    <small>${tr('Time a prerequisite ran through the last recorded update, current round only.',
      '현재 회차의 마지막 기록까지 선행 작업이 실행된 시간입니다.')}</small>
    ${rows.filter(row=>labels[row.state]).map(({agent,state,pending})=>
      `<div data-state="${state}">${labels[state]} · ${esc(agent)}${pending.length && ['blocked','waiting'].includes(state) ? ' ← '+esc(pending.join(', ')) : ''}</div>`).join('')}
    </section>`;
}
