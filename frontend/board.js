import { t } from './i18n.js';

export async function teamBoard({project, d, dirty, request, dialog, esc, action, message}) {
  if (!project || dirty) return message(t("Save changes before opening the board."),true);
  const url = '/api/projects/'+project.id+'/board/'+project.version;
  const agents = ['@operator', ...Object.keys(d.agents)];
  const labels = {announce:t('Announcement'),note:t('Note'),task:t('Subtask'),assign:t('Assign'),
    claim:t('Claim'),release:t('Release task'),landed:t('Completed')};
  const events = [], tasks = new Map();
  let cursor = 0, jobs = [], actor = agents[0], draft = '', kind = 'note';
  let posted = false;
  const options = (items,value,label) => items.map(k =>
    `<option value="${esc(k)}" ${k===value?'selected':''}>${esc(label(k))}</option>`).join('');
  const name = a => a==='@operator'?t('Operator'):d.agents[a]?.name+' · '+a;
  async function refresh() {
    let page;
    do {
      page = await request(url+'/'+cursor);
      cursor = page.cursor;
      jobs = page.jobs;
      for (const e of page.events) {
        events.push(e);
        if (e.kind==='task') tasks.set(e.seq,{...e});
        if (e.task) Object.assign(tasks.get(e.task),{owner:e.owner,closed:e.kind==='landed'});
      }
    } while(page.more);
    posted = false;
    render();
  }
  function render() {
    const button = (k,id) => `<button type="button" data-op="${k}" data-task="${id}">${labels[k]}</button>`;
    const open = [...tasks.values()].filter(x=>!x.closed);
    dialog(t('Team board')+' · v'+project.version,`
      <div id="team-board">
        <div class="row"><label>${t('Posting as')}<select id="board-author">${options(agents,actor,name)}</select></label>
          <button id="board-refresh">${t('Refresh')}</button></div>
        ${posted ? `<p role="status">${t('Posted. Refresh to see the latest activity.')}</p>` : ''}
        <form id="board-form"><textarea required id="board-draft" aria-label="${t('Message')}"
          placeholder="${t('Message or completion evidence')}">${esc(draft)}</textarea>
          <div class="row"><select id="board-kind" aria-label="${t('Post type')}">${options(['note','announce','task'],kind,k=>labels[k])}</select>
          <button class="primary">${t('Post')}</button></div></form>
        <h3>${t('Open tasks')} · ${open.length}</h3>
        ${open.map(x=>`<article><b>#${x.seq} · ${esc(x.owner?name(x.owner):t('Unassigned'))}</b>
          <p>${esc(x.body)}</p><div class="row">${!x.owner?button('claim',x.seq)+
          `<select aria-label="${t('Assignee')}" id="assignee-${x.seq}">${options(agents,actor,name)}</select>`+button('assign',x.seq):
          x.owner===actor?button('release',x.seq)+button('landed',x.seq):''}</div></article>`).join('')}
        <h3>${t('Activity')}</h3>
        ${events.slice().reverse().map(e=>`<article><b>${labels[e.kind]} #${e.task||e.seq}</b> · ${esc(name(e.actor))}
          ${e.kind==='assign'?' → '+esc(name(e.owner)):''}<small> · ${esc(e.created)} UTC</small><p>${esc(e.body)}</p></article>`).join('')}
        ${jobs.length?`<h3>OpenClaw</h3>${jobs.map(j=>`<p>${esc(j.id.slice(0,10))} · ${esc(j.status)} ${esc(j.active.join(', '))}</p>`).join('')}`:''}
      </div>`);
    const board = document.querySelector('#team-board');
    board.querySelector('#board-author').onchange=e=>{actor=e.target.value;render();};
    board.querySelector('#board-kind').onchange=e=>{kind=e.target.value;};
    board.querySelector('#board-draft').oninput=e=>{draft=e.target.value;};
    board.querySelector('#board-refresh').onclick=()=>action(refresh);
    function post(op,task=0) {
      action(async()=>{
        const target = op==='assign'?board.querySelector('#assignee-'+task).value:'';
        const body = !task || op==='landed'?draft:'';
        if (!body.trim() && op==='landed') return message(t('Enter completion evidence in the message box.'),true);
        if (posted) {
          posted = false;
          board.querySelector('[role="status"]')?.remove();
        }
        try { await request(url,{actor,kind:op,target,task,body}); }
        catch(e) {
          if(e.status!==409) throw e;
          await refresh();
          return message(e.message,true);
        }
        if(body && draft===body) {
          draft='';
          board.querySelector('#board-draft').value='';
        }
        try { await refresh(); }
        catch(e) {
          posted = true;
          render();
          throw e;
        }
      });
    }
    board.querySelector('form').onsubmit=e=>{e.preventDefault();post(kind);};
    board.querySelectorAll('[data-op]').forEach(b=>b.onclick=()=>post(b.dataset.op,Number(b.dataset.task)));
  }
  await refresh();
}
