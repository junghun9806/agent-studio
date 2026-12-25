"""Append-only team events. The browser and MCP clients share one trusted operator."""
from contextlib import closing
import json
import os
from .git_cycle import PRIVATE
from .designer import parse
from .i18n import tr

SCHEMA = """
CREATE TABLE IF NOT EXISTS board_events(
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    project TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    version INTEGER NOT NULL, kind TEXT NOT NULL, actor TEXT NOT NULL,
    task INTEGER, owner TEXT, body TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS board_feed ON board_events(project,version,seq);
CREATE INDEX IF NOT EXISTS board_task ON board_events(project,version,task,seq);
"""
KINDS = ('announce','note','task','assign','claim','release','landed')
_WORKER_ROLES = ('planner', 'developer')


def handle(db, project, version, cursor, method, body):
    if method == 'POST':
        db.execute('BEGIN IMMEDIATE')
    else:
        db.execute('BEGIN')
    row = db.execute('SELECT version,design FROM projects WHERE id=?',(project,)).fetchone()
    if not row or not 1 <= version <= row['version']:
        return 404, {'error':tr('Unknown project version.', '프로젝트 버전을 찾을 수 없습니다.')}
    scope = (project,version)
    if method == 'GET':
        rows = db.execute('''SELECT seq,kind,actor,task,owner,body,created FROM board_events
            WHERE project=? AND version=? AND seq>? ORDER BY seq LIMIT 101''',(*scope,cursor)).fetchall()
        jobs = db.execute("""SELECT id,status,json_extract(record,'$.running_agents') AS active,
            json_extract(record,'$.updated_at') AS updated FROM openclaw_jobs
            WHERE json_extract(record,'$.project_id')=? AND json_extract(record,'$.version')=?
            ORDER BY rowid DESC LIMIT 10""",scope).fetchall()
        return 200,dict(events=[dict(x) for x in rows[:100]],more=len(rows)>100,
                        cursor=rows[99]['seq'] if len(rows)>100 else rows[-1]['seq'] if rows else cursor,
                        jobs=[dict(id=j['id'],status=j['status'],active=json.loads(j['active'] or '[]'),
                                   updated=j['updated']) for j in jobs])
    if version != row['version']:
        return 409,{'error':tr('Board is archived. Open the latest version.', '보관된 게시판입니다. 최신 버전을 여세요.')}
    data=parse(body)
    actors=set(json.loads(row['design'])['agents']) | {'@operator'}
    if set(data)!={'kind','actor','target','task','body'} or not all(
            isinstance(data[k],str) for k in ('kind','actor','target','body')) or type(data['task'])!=int:
        raise ValueError(tr('Invalid board event.', '게시판 입력 오류입니다.'))
    kind,actor,target,task,text=(data[k] for k in ('kind','actor','target','task','body'))
    linked=kind in ('assign','claim','release','landed')
    if (kind not in KINDS or actor not in actors or
        (target not in actors if kind=='assign' else target!='') or
        (not 0<task<2**63 if linked else task!=0) or
        (kind in ('announce','note','task','landed') and not text.strip())):
        raise ValueError(tr('Check author, task, assignee and message.', '작성자, 작업 번호, 담당자와 내용을 확인하세요.'))
    owner=None
    if linked:
        last=db.execute("""SELECT kind,owner FROM board_events WHERE project=? AND version=?
            AND (task=? OR (seq=? AND kind='task')) ORDER BY seq DESC LIMIT 1""",(*scope,task,task)).fetchone()
        if not last or last['kind']=='landed' or (
                last['owner'] is not None if kind in ('assign','claim') else actor!=last['owner']):
            return 409,{'error':tr('Task unavailable or owner changed. Refresh the board.',
                                  '작업 상태 또는 담당자가 변경됐습니다. 게시판을 새로고침하세요.')}
        owner=target if kind=='assign' else None if kind=='release' else actor
    seq=db.execute('INSERT INTO board_events(project,version,kind,actor,task,owner,body) VALUES(?,?,?,?,?,?,?)',
                   (*scope,kind,actor,task or None,owner,text)).lastrowid
    return 201,dict(seq=seq,task=task or (seq if kind=='task' else None),owner=owner)


def recent(service, job, folder):
    """Small, version-scoped context. Older entries remain available by cursor."""
    from .openclaw_cli import redact
    with closing(service._connect()) as db:
        rows = db.execute("""SELECT seq,kind,actor,task,body FROM board_events
            WHERE project=? AND version=? ORDER BY seq DESC LIMIT 8""",
            (job['project_id'],job['version'])).fetchall()
    return [dict(row,body=PRIVATE.sub('[redacted]',redact(row['body'],folder))[:900])
            for row in reversed(rows)]


def worker_board(db_path, job, agent, folder, spec):
    """Return a bound channel and recent events for opted-in roadmap workers."""
    if not spec or agent not in _WORKER_ROLES or os.getenv('STUDIO_TEAM_BOARD') != '1':
        return None, None
    from .service import Service
    service = Service(db_path)
    return channel(service, job, agent, folder), recent(service, job, folder)


def channel(service, job, agent, folder):
    """Bind identity and version at the worker, outside model-controlled JSON."""
    from .openclaw_cli import redact
    if agent not in _WORKER_ROLES:
        return None
    url=f"/api/projects/{job['project_id']}/board/{job['version']}"

    def exchange(obj):
        if obj['action']=='board_read':
            cursor=obj.get('cursor',0)
            if type(cursor)!=int or not 0<=cursor<10**18:
                raise ValueError('Invalid board cursor.')
            status,result=service.request('GET',url+'/'+str(cursor))
            if status==200:
                result.pop('jobs',None)
                for event in result['events']:
                    event['body']=PRIVATE.sub('[redacted]',redact(event['body'],folder))
        elif obj['action']=='board_post':
            if set(obj)-{'status','action','task','target','kind','body'} or not isinstance(obj.get('body',''),str):
                raise ValueError('Unexpected board fields.')
            event=dict(actor=agent,kind=obj.get('kind'),task=obj.get('task',0),
                       target=obj.get('target',''),body=PRIVATE.sub('[redacted]',redact(obj.get('body',''),folder)))
            status,result=service.request('POST',url,json.dumps(event).encode())
        else:
            raise ValueError('Unknown board action.')
        if status>=400:
            raise ValueError(result['error'])
        return result
    return exchange
