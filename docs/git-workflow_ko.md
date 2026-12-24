# Git 관리 계획과 사용법

[English](git-workflow.md) · [개발팀 실행 안내](improvement_ko.md)

## 구현 계획

1. 새 개발 작업에 기준 커밋을 기록하고 작업 ID로 검토 결과와 승인을 연결합니다.
2. 검토를 통과한 파일 하나를 임시 Git 인덱스에 적용해 경로와 해시를 확인합니다. 편집 중인 파일과 스테이징 영역은 유지합니다.
3. 임시 복사본에서 테스트를 통과하면 브랜치와 커밋을 만듭니다. 재시도 시 기존 커밋을 재사용합니다.
4. 사용자가 게시를 요청하면 원격 주소와 기준 커밋을 확인하고 후보 브랜치 하나를 올려 PR을 만듭니다.
5. Studio 작업 승인과 커밋 ID 확인을 거쳐 병합합니다. 로컬 main은 빨리 감기 방식으로만 갱신합니다.
6. 임시 저장소에서 정상 경로, 검사 실패, 변경 감지, 재시도를 검증합니다.

## 사용법

로컬 main에서 새 개발 작업을 시작하고 끝까지 같은 언어 설정을 사용하세요. 기준 커밋이 없는 과거 작업은 기존 `--export`로 내보낼 수 있습니다. Git 관리에는 기준 커밋이 있고 두 검토자 모두 통과시킨 작업이 필요합니다. Git 명령 자체는 모델을 호출하지 않습니다.

Linux에서 Git, Python 3, 사용자와 네트워크 네임스페이스를 지원하는 Bubblewrap(`bwrap`)이 필요합니다. JavaScript 검사에는 Node.js 20.10 이상을 사용하세요. 게시하려면 GitHub CLI(`gh`)와 Git에 각각 인증해야 합니다. `origin`의 가져오기와 푸시 주소가 같은 GitHub 저장소를 가리키고 로컬과 원격 main이 작업 기준 커밋과 일치해야 합니다.

```sh
JOB=replace_with_passing_job_id
python3 scripts/improve.py --git prepare "$JOB"
python3 scripts/improve.py --git status "$JOB"
```

출력의 `tests_log` 파일과 `git show <커밋ID>`로 변경 내용을 확인하세요. 후보 검사는 임시 파일 시스템에서 외부 네트워크와 작업 폴더의 인증 정보를 분리한 뒤 최대 10분 동안 실행됩니다. 격리나 검사에 실패하면 중단됩니다. 브라우저 검사 등 건너뛴 항목을 확인하세요. 환경 문제는 해결 후 prepare를 다시 실행할 수 있습니다. 수정안이나 기준 커밋이 바뀌면 새 작업을 시작하세요.

추가된 줄의 패턴 검사만으로는 모든 민감 정보를 찾을 수 없습니다. 전체 변경 내용을 직접 확인한 뒤 다음 명령으로 브랜치와 PR을 공개하세요. PR 본문에는 프롬프트, 로그, 작업 ID를 포함하지 않습니다.

```sh
python3 scripts/improve.py --git pr "$JOB"
```

GitHub 검사 결과를 검토하고 Studio **작업 기록**에서 승인하세요. status에 나온 검토한 커밋 ID 전체를 복사합니다. GitHub는 병합 시 후보 커밋을 확인하며 기준 커밋은 요청 직전에 검사합니다. GitHub 브랜치 보호에서 필수 검사와 최신 main 반영을 요구하도록 설정하는 것이 좋습니다.

```sh
SHA=replace_with_reviewed_commit_id
python3 scripts/improve.py --git merge "$JOB" --confirm "$SHA"
python3 scripts/improve.py --git sync "$JOB"
python3 scripts/improve.py --next-from "$JOB"
```

sync는 로컬 main이 깨끗하고 병합 커밋의 파일 트리가 검사 결과와 일치해야 진행됩니다. 동기화가 끝날 때까지 `data/git-cycles/`의 로컬 기록을 유지하세요. 마지막 명령은 다음 과제를 미리 보여줍니다. 다음 유료 작업은 별도로 실행해야 합니다.

## 브랜치 정리

GitHub 저장소 설정에서 병합 후 원본 브랜치 자동 삭제를 켤 수 있습니다. Studio가 병합본을 동기화하면 승인된 커밋을 그대로 가리키고 어떤 작업 폴더에서도 사용하지 않는 해당 작업의 로컬 `studio/*` 브랜치를 정리합니다. 같은 커밋의 원격 추적 참조는 원격 브랜치가 사라졌을 때만 지웁니다. GitHub에서 삭제가 늦어지면 다음 정리용 fetch까지 참조가 남을 수 있습니다. 수정안 복구용 `development/*` 이력은 로컬에 보존합니다. 동기화 기록에서 정리 완료(`retired`), 보존(`preserved`), 보류(`deferred`)를 확인할 수 있습니다.
