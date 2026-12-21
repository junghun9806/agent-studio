#!/usr/bin/env python3
"""Preview a documentation review policy locally. Never call a model."""
import argparse
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from agent_tools import invoke
from backend.i18n import tr
from backend.service import Service


def demo(db):
    service=Service(db)
    def call(tool,**args):
        result=invoke(service,tool,args)
        if result.get('http_status',200)>=400:
            raise SystemExit(result['error'])
        return result
    design=call('get_example',name='parallel-review')['design']
    design['name']=tr("Technical documentation · reproducibility review", '기술 문서 · 재현성 검토')
    for key,name,role in [
        ('manager',tr("Writer", '문서 작성'),tr("Use only the supplied facts to write setup and verification steps. Incorporate review feedback.", '제공된 사실만 사용해 설치 절차와 검증 방법을 작성한다. 재검토 의견을 반영한다.')),
        ('methods',tr("Procedure reviewer", '절차 검토'),tr("Check prerequisites and step order. Identify tests that have not been run.", '환경 조건과 실행 순서를 점검한다. 직접 실행하지 않은 검사는 구분한다.')),
        ('evidence',tr("Evidence reviewer", '근거 검토'),tr("Match each requirement against the supplied evidence. Flag missing material.", '요구 사항 각각을 입력 근거와 대조하고 빠진 자료를 명시한다.')),
        ('editor',tr("Final judge", '최종 평가'),tr("Check the revision and both reviews against each criterion. Distinguish actual logs from alternative evidence.", '수정본과 두 검토 결과를 확인하고 기준별로 판정한다. 실제 로그와 검증 대체 근거를 구분한다.'))]:
        design['agents'][key].update(name=name,role=role,input=tr("Source material and feedback", '자료와 검토 의견'),output=tr("Return results and evidence in JSON.", 'JSON으로 결과와 근거를 제출한다.'))
    # The judge must see the artifact as well as both reviews.
    design['connections'].append(dict(source='manager',target='editor',input=tr("Draft", '초안'),output=tr("Revision", '수정본')))
    project=call('create_project',design=design)
    ref=dict(project_id=project['id'],version=project['version'])
    policy=dict(objective=tr("New users should be able to reproduce and verify the installation.", '새 사용자가 설치 결과를 재현하고 확인할 수 있어야 한다.'),
                context=tr("Never fabricate a successful run. Show commands as examples only.", '성공 기록을 꾸미지 않는다. 명령은 문서 예시로만 제시한다.'),
                share_progress=True,thresholds=dict(accuracy=95,clarity=85),
                targets=['manager'],reviewers=['methods','evidence'],
                max_rounds=8,max_tokens=120000,max_seconds=1200,
                success_when={'all':[dict(field='consensus',op='eq',value=True),
                                      {'any':[dict(field='check.logs',op='eq',value=True),
                                              dict(field='check.reference',op='eq',value=True)]}]},
                pause_when=dict(field='critical_errors',op='gte',value=2))
    cfg=call('save_loop_profile',**ref,revision=0,path=list(design['agents']),loop=policy)['config']
    for errors,pending,expected in [(0,True,'retry'),(2,True,'pause_condition'),(0,False,'passed')]:
        report=dict(decision='revise' if pending else 'author_review',critical_errors=errors,
                    scores=dict(accuracy=85 if pending else 98,clarity=92),
                    checks=dict(logs=False,reference=True),issues=['setup'] if pending else [],
                    targets=['manager'] if pending else [],feedback=tr("Clarify installation requirements", '설치 조건 보완') if pending else '')
        result=call('openclaw_preview',**ref,**cfg,round=1,report=report,
                    votes=dict(methods='pass',evidence='revise' if pending else 'pass'))['result']
        if result['reason']!=expected:
            raise SystemExit(str(result))
        print(tr("Preview", '가상 판정'),result['action'],result['reason'])
    return project['id']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save',action='store_true',help=tr("Save a new example project in the default Studio database", '기본 Studio DB에 새 예제 프로젝트 추가'))
    args=parser.parse_args()
    if args.save:
        print(tr("Saved project", '저장된 프로젝트'),demo(ROOT/'data/studio.sqlite3'))
    else:
        with TemporaryDirectory() as tmp:
            demo(Path(tmp)/'demo.db')
