# Studio 스킬 검색과 관리

[English](skill-catalog.md) · [로드맵 개발](roadmap-development_ko.md)

이름을 잊었을 때는 증상으로 검색합니다. 저장소 루트에서 아래 명령을 실행하면 배포별 SQLite 색인과 [OpenClaw Workshop](https://docs.openclaw.ai/tools/skill-workshop)의 현재 파일을 대조해 목록을 만듭니다. 모델 호출은 없습니다.

```sh
python3 -m scripts.skill_catalog
python3 -m scripts.skill_catalog "SVG 클릭 오류"
python3 -m scripts.skill_catalog --role developer --status draft
python3 -m scripts.skill_catalog --status unused
python3 -m scripts.skill_catalog --status idle
python3 -m scripts.skill_catalog > data/skill-catalog.md
```

Markdown 파일은 출력 시점의 사본입니다. 최신 상태는 명령을 다시 실행해 확인합니다. 각 행에는 역할, 상태, 이름, 사용 조건, 검색어, Studio 본문 조회 횟수, 미사용 일수와 버전이 표시됩니다. 현재 배포에서 Studio가 등록한 버전만 집계합니다. 새 배포에는 별도 목록이 생깁니다. 외부에서 등록한 스킬은 OpenClaw에서 확인합니다.

## 작업 경험을 다시 사용하는 과정

1. Planner, Architect, QA, Developer는 각자 최종 답변 안에 선택적으로 `skill_proposal` 하나를 넣습니다. 이름(`name`), 언제 쓰는지(`trigger`), 검색어(`tags`), 검증 절차를 포함한 설명(`steps`)으로 구성합니다. 한영 검색어를 함께 쓰면 두 언어로 찾을 수 있습니다. 비밀 정보, 실행 명령, 원문 코드는 제외합니다. 개발 과제의 승인과 스킬 승인은 별개입니다.
2. 자동 승인·병합·동기화가 끝나면 Studio가 배포와 커밋을 대조하고 역할별 Workshop 초안 디렉터리에 설명만 담은 파일을 만듭니다. OpenClaw 2026.12.15의 저장 구조를 사용합니다. 에이전트 도구 권한과 OpenClaw 백그라운드 학습 설정은 그대로 유지합니다.
3. 출처와 내용을 읽고 기존 스킬과의 중복이나 위험한 지시가 없는지 확인합니다. 불필요한 초안은 Workshop 화면에서 폐기합니다. 적용하려면 Gateway가 실행 중이고 작업이 없을 때 운영자 터미널에서 아래 REVISION을 목록에 표시된 12자리 버전으로 바꿉니다.

```sh
python3 -m scripts.skill_catalog --role developer --show REVISION
python3 -m scripts.skill_catalog --role developer --apply REVISION
```

4. Studio가 작업 시작 시 해당 역할의 활성 스킬을 검색해 관련 요약을 최대 3개 전달합니다. 에이전트는 `skill_search`로 추가 검색하고 `skill_read`로 본문을 조회합니다. Reviewer, QC, Maintainer에는 Studio 추천을 전달하지 않습니다. OpenClaw 자체가 표시하는 메타데이터는 별개입니다.
5. 보관과 복원은 Workshop 이력을 사용합니다. 파일이 사라지거나 내용이 달라지면 Studio에서 비활성으로 분류합니다. 조회 횟수는 Studio에서 본문을 연 횟수로, 효과를 보장하지 않습니다. 조회 0회 또는 30일 미사용 항목은 보관 전에 다시 검토합니다. OpenClaw의 사용량과 보관 정책은 별도로 적용됩니다.

## 검색과 중복 처리

대소문자를 구분하지 않고 같은 단어를 찾습니다. 이름 5점, 사용 조건·태그 3점, 절차 1점으로 가중치를 둡니다. 자동 번역이나 의미 검색은 지원하지 않습니다. 동일 버전과 이미 대기 중인 이름의 초안은 추가하지 않습니다. 활성 스킬과 이름이 같으면 갱신 후보로 등록합니다. 다른 이름이더라도 절차가 같거나 이름·사용 조건·검색어의 단어 집합이 자카드 유사도 65% 이상이면 통합 후보로 표시하고 중복 등록을 막습니다. 역할당 초안 상한은 50개입니다.

읽기 전용 MCP 도구 `openclaw_workshop_search`와 HTTP `POST /api/openclaw/workshop/search`가 같은 JSON 입력을 받습니다. 시작 위치 0부터 `next_offset`을 따라 조회합니다. 검색 결과에는 메타데이터만 포함됩니다.

```json
{"role":"developer","query":"SVG 클릭 오류","offset":0}
```
