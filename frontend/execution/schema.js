// Execution schema v1. GET /api/execution/{simulation|job}/{id}[/{afterSeq}]
// {schema:1,kind,id,version,team_version,status,team,events:[...]}  team={agents:[id,...],
// groups:[{id,parent:null|string,agents:[id,...]}]}   unknown historical team=null.
// Event {seq (1-based),type: 'step'|'handoff'|'join'|'leave'|'status'|'plan'|'evidence',
// basis:'simulated'|'observed'|'planned', optional agent,source,target,group,status,
// tokens,duration_ms,round,ref (earlier seq, only explicit evidence),skill}.
// Missing metrics unknown. All identities strings. source -> target. join/leave agent + optional group.
// projection.js project(record,cursor,{group=null,zoom=1}={}) returns
// {events (prefix),agents:[{id,groups:[directIds],temporary:boolean}],groups:[{id,parent,agents:[all descendant IDs incl direct]}],
// nodes:[{id (unique prefixed key),kind:'group'|'agent'|'external',label (raw id),agents:[ids]}],
// edges:[{source,target (node keys),basis,count,seq (last)}], visible:[agent ids within scope], breadcrumbs:[group IDs]}.
// zoom < .8 aggregate immediate child groups, >=.8 agents, >=1.3 detail.
// flow.js timeline.js lineage.js heatmap.js each export named lowercase function (root,ctx) rendering into empty DOM.
// ctx={record,cursor,group,zoom,projection,selected (agent id or null),select(id),seek(seq),drill(groupIdOrNull),
// metric,setMetric(name),tr(en,ko),esc(string)}. metric defaults 'events'. Views share state via shell.js.
// shell.js exports openExecution(kind,id,request) opens independent modal. replay.js exports
// createReplay(onChange) => {merge(record),seek(seq),play(),pause(),step(delta),live(),speed(number),destroy(),
// getters record,cursor,playing,following,rate}. onChange() sync after changes. shell owns polling.
// Each view uses matching CSS filename, scoped .ex-* classes. Shell CSS shell.css.
// Backend execution/store.py init(db), append(db,kind,id,version,status,team,events), read(db,kind,id,after=0)
// returns dict or None. store owns strict allowlist validation via execution/schema.py clean_team(team),
// clean_event(event), clean_status(status); append auto assigns seq, strips unknowns, dedupes via event 'key'
// stable internal identifier (never exposed). execution/capture.py simulation(db,run), job(db,job,design=None)
// translate raw into append calls. execution/history.py history(db,kind,id,after=0) reads via store,
// handles old records via capture.simulation_data(run), job_data(job,design=None) -> (team,events) sanitized by schema.
export const schemaVersion = 1;
