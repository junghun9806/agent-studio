# Agent Studio 로드맵

[English](ROADMAP.md) · **한국어**

프로젝트 관리자는 여러 에이전트가 속한 조직을 설계하고, 부서 사이에서 업무가 이동하는 과정과 결과의 근거를 확인할 수 있어야 합니다. 어느 단계에서든 다음 세 질문에 답하는 것이 목표입니다.

- 이 팀에 누가 속해 있는가?
- 어디서 업무를 받아 어디로 넘기는가?
- 직전 실행에서 어떤 일이 있었는가?

**통합 상태**  체크한 항목은 개발 브랜치에 구현했습니다. 로컬 예제와 격리 브라우저로 검증하며 실제 OpenClaw 배포는 별도 확인이 필요합니다.

5절의 [워크플로 실험](team-walkthrough_Ko.md#워크플로-실험실)은 로컬 회귀 검사를 마쳤습니다. 제안한 10인 사용자 실험은 아직 진행하지 않았습니다.

## 0. 아키텍처와 모듈 경계

- [x] backend/source_map.py에 백엔드 파이썬 경로와 소스 문자열의 매핑을 받아 항상 같은 결과를 내는 읽기 전용 의존 관계 보고 기능을 추가합니다. AST로 내부 절대·상대 임포트를 분석해 직접 의존 관계와 순환을 표시하고 별칭, 누락 모듈, 순환을 테스트합니다. 분석 대상 코드를 임포트하거나 실행하지 않습니다. describe()와 기존 과제 입력은 유지합니다. — [backend/source_map.py](../backend/source_map.py) · [backend/test_source_map.py](../backend/test_source_map.py)
- [x] Runtime.work의 게시판 연결과 최근 기록 조회를 backend/board.py의 함수 하나로 분리합니다. 활성화 설정, 역할과 프로젝트 버전 격리, 민감 정보 가림, 기존 워커 동작을 유지합니다. 활성화·비활성화·제외 역할을 테스트합니다. — [backend/board.py](../backend/board.py) · [backend/test_board.py](../backend/test_board.py)
- [x] frontend/app.js의 캔버스 노출 영역과 확대 배율 제한 계산을 frontend/graph.js의 순수 함수로 분리합니다. DOM과 이벤트 처리는 편집기에 유지합니다. 좌표와 저장된 프로젝트를 변경하지 않고 좁은 화면, 세로로 긴 화면, 확대 한도와 기존 탐색 동작을 테스트합니다. — [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)

**완료 조건** 각 단계를 별도 회귀 테스트와 독립 검토, 격리 테스트로 검증합니다. 공개 API, 과제 번호, 권한과 수정안 이력을 유지하고 단계별로 되돌릴 수 있게 합니다.

후속 기획에서는 의존 관계 보고서를 활용해 모듈 담당자를 정하고 책임별로 테스트를 분리합니다. 병렬 개발에 앞서 수정 범위가 겹치지 않도록 정하고, 파일 이동 전에 새 경로를 과제 범위와 테스트 검색 대상에 등록합니다. 기존 캔버스 과제는 자체 검토를 통과할 때까지 미완료로 유지합니다.

**작업에 따른 개발팀 구성**

- [x] backend/improvement.py에 일관된 위험도 판정 규칙을 구현합니다. 시스템이 확인한 과제 범위와 수정 대상 경로를 사용하며 모델의 자체 등급은 신뢰하지 않습니다. 국소적인 문구·스타일 변경으로 확인된 경우에만 Level 1, 일반 기능에는 Level 2를 허용합니다. 범위 불명, 권한·인증·저장소·실행·라우팅·배포 변경에는 Level 3을 적용합니다. 혼합 범위와 오해를 부르는 과제명을 테스트합니다. — [backend/improvement.py](../backend/improvement.py) · [backend/test_improvement.py](../backend/test_improvement.py)
- [x] 판정 결과에 따른 팀 구성 미리보기를 만듭니다. 등급과 근거, 참여 역할, 별도의 게시 조건을 표시합니다. Level 1은 개발자와 자동 테스트, Level 2는 기획자 → 개발자 → 검토자, Level 3은 기존 7개 역할로 검증합니다. 실제 실행과 배포는 유지합니다. — [backend/improvement.py](../backend/improvement.py) · [backend/test_improvement.py](../backend/test_improvement.py)
- [x] 명시적으로 켰을 때 로드맵 수정안 작성에 미리 본 역할 구성을 적용합니다. 배포된 팀은 유지하고 기본값은 7개 역할로 둡니다. 모든 등급을 모의 워커로 테스트하며 실제 최종 응답과 격리 테스트를 요구합니다. 게시 전에는 동일한 수정안에 대한 독립 검토자·QC·최종 평가자의 검증을 유지합니다. 누락된 표결이나 완료 기록을 임의로 생성하지 않습니다. — [backend/improvement.py](../backend/improvement.py) · [backend/runtime.py](../backend/runtime.py) · [backend/test_roadmap.py](../backend/test_roadmap.py) · [backend/test_workflow.py](../backend/test_workflow.py) · [backend/workflow.py](../backend/workflow.py)
- [x] 개발자가 사유와 함께 설계·테스트·기획 지원을 요청할 수 있게 합니다. 검사 실패나 위험 증가 시 제어기가 등급을 높이고 변경안을 받아들이기 전 위험을 재평가합니다. 수정안, 세션과 누적 예산을 유지합니다. 승격 중 중단, 중복 요청과 권한 변경 거부를 검증합니다. 최종 검토는 독립적으로 유지합니다. — [backend/escalation.py](../backend/escalation.py) · [backend/test_escalation.py](../backend/test_escalation.py)
- [x] 수정 요청 시 기획자가 미해결 항목별 ID, 재현 조건, 최소 수정 범위와 관찰 가능한 통과 기준을 담은 계획을 작성하게 합니다. 직전 수정안과 해결된 검사를 유지합니다. 범위를 넓히려면 새 근거가 필요합니다. 부분 해결과 회귀 사례를 테스트하고 수정안을 독립적으로 재검토합니다. — [backend/repair.py](../backend/repair.py) · [backend/test_repair.py](../backend/test_repair.py)
- [x] 기록된 이벤트로 최초·최고 등급, 승격 사유, 실제 참여 역할, 토큰, 시간, 재시도와 평가 결과를 보고합니다. 누락과 0을 구분합니다. 유사 과제의 성과와 비용을 비교한 뒤 정책 변경을 제안합니다. 재개한 작업에서 중복 집계가 없는지 검증하고 제안은 자동 적용하지 않습니다. — [backend/team_report.py](../backend/team_report.py) · [backend/test_team_report.py](../backend/test_team_report.py)

**완료 조건** 각 과제는 격리 회귀 테스트와 독립 검토를 통과해야 합니다. 팀 정책을 바꾸는 이 과제들은 Level 3으로 진행합니다. 수정안 작성 인원이 줄어도 게시 조건, 역할 권한, 중지, 예산과 복구 규칙은 유지합니다. 기존 작업과의 호환성을 보존하고 모의 실행 후 명시적으로 활성화합니다.

## 현재 기능

아래 표는 현재 구현의 진입점입니다. 각 완료 항목에서 구현 파일이나 회귀 테스트를 확인할 수 있습니다.

| 영역 | 현재 기능 | 관련 자료 |
|---|---|---|
| 프로젝트 접근 | 웹 편집기, CLI, MCP에서 프로젝트와 실행 기록 공유 | [사용 안내](../README_Ko.md) |
| 조직 | 상위 그룹, 직접 소속 구성원, 권한 상속, 소속만 유지하는 옵션 | [설계 관리](../frontend/manage.js) |
| 지침과 스킬 | 배포 시 에이전트 지침을 `AGENTS.md`에 기록하고 해당 업무에 필요한 `SKILL.md`를 읽도록 안내합니다. | [배포 코드](../backend/deployment.py) |
| 캔버스 | 에이전트와 채널을 노드로 표시하고 ID로 연결 | [그래프 모델](../frontend/graph.js), [화면 표시](../frontend/app.js) |
| 실행 | 가상 실행과 OpenClaw 실행에서 업무 이동 확인 | [실행 제어](../backend/workflow.py), [OpenClaw 화면](../frontend/openclaw.js) |

## 설계 원칙

그룹은 소속을 나타냅니다. 연결은 업무 전달을 뜻하고, 접근 규칙은 사용할 수 있는 리소스를 결정합니다. 부서를 펼치거나 접더라도 이 세 가지는 바뀌지 않아야 합니다.

모든 화면에서 같은 프로젝트 설계를 사용합니다. 여러 그룹에 속한 에이전트는 어느 위치에서 열어도 동일한 ID를 가리킵니다. 요약에서 중복 집계를 피하고 미소속 에이전트도 표시합니다. 시각적으로 묶는 그룹에는 조정 담당자나 추가 모델 호출이 필요하지 않습니다.

## 설계 방향 제안 — 업무 처리 방식 선택

현재 에이전트가 직접 처리하는 방식부터 검토합니다. 팀에 업무를 추가할 때 다음 세 가지 선택지를 제공합니다. 사용자가 기존 위임 경로를 직접 수정할 때까지 해당 경로를 유지합니다.

| 선택 | 적합한 상황 | 예시 |
| --- | --- | --- |
| `AGENTS.md`의 상시 지침 | 여러 업무에 공통으로 적용하는 짧은 규칙이 있습니다. | 결과 분석가는 측정값마다 출처와 단위를 기록합니다. |
| `SKILL.md`의 재사용 스킬 | 반복 작업에 절차, 예시 또는 양식이 필요하고 현재 에이전트가 필요한 맥락과 권한을 갖고 있습니다. | 결과 분석가가 차트 스킬로 측정값을 시각화하고 축 이름을 표시합니다. |
| 다른 에이전트에 위임 | 독립적 판단, 맥락 분리, 별도 권한 또는 병렬 조사가 필요합니다. | 검토자가 발행 전에 측정값과 원본 자료를 독립적으로 대조합니다. |

에이전트 상세 화면에서 지침과 스킬을 확인하고 캔버스에서는 스킬을 에이전트 배지로 표시할 수 있습니다. 연결선은 실제 업무 전달에만 사용합니다. 한 에이전트가 모든 절차를 수행해도 부서 단위로 공통 절차를 정리할 수 있습니다.

### 첫 구현 범위

- [x] 업무 편집기에서 현재 에이전트를 기본 담당자로 설정합니다. 상시 지침, 사용 가능한 스킬 설명, 명시된 위임 경로와 배포 시 변경될 파일을 미리 보여줍니다. — [frontend/routing.js](../frontend/routing.js) · [frontend/routing.test.mjs](../frontend/routing.test.mjs)
- [x] 팀에서 스킬을 버전별로 참조해 공유하고 에이전트에 명시적으로 할당합니다. 선택 시에만 절차 본문을 불러옵니다. 미리보기에서 지침 충돌을 표시하고 스킬을 할당해도 기존 도구와 리소스 권한을 유지합니다. — [backend/skills.py](../backend/skills.py) · [backend/test_skills.py](../backend/test_skills.py)
- [x] 가상 실행에서 예정된 처리 방식과 이유를 보여줍니다. 실행 이력에서 스킬 사용 계획과 실제 사용을 구분하고 실행 환경이 근거를 제공하지 않으면 확인 불가로 표시합니다. — [backend/simulation.py](../backend/simulation.py) · [backend/test_skill_evidence.py](../backend/test_skill_evidence.py)
- [x] 동일한 입력으로 직접 차트 스킬을 사용한 경우와 차트 담당 에이전트에 위임한 경우를 비교합니다. 값, 단위, 출처를 확인하고 수집 가능한 경과 시간, 모델 호출 수, 토큰 사용량을 기록합니다. 독립 검토는 별도로 테스트합니다. — [backend/chart.py](../backend/chart.py) · [backend/test_chart.py](../backend/test_chart.py)

**완료 기준** — 결과 분석가가 에이전트를 추가 등록하지 않고 차트를 만들 수 있고, 명시적으로 요청한 독립 검토는 검토자에게 전달됩니다. 사용자는 두 경로를 확인하고 품질과 비용을 비교한 뒤 기본값을 바꿀 수 있습니다.

### 실행 중 에이전트 자동 등록과 제거

권한을 받은 에이전트가 업무 변화에 따라 팀원을 추가하거나 제거할 수 있습니다. 프로젝트 소유자는 이 기능을 켜고 팀 구성을 관리할 에이전트, 변경 가능한 역할, 다음 실행까지 변경을 유지할지를 지정합니다. 허용된 범위에서는 매번 승인을 요청하지 않고 에이전트의 판단을 자동으로 반영합니다.

- [x] **역할 선택** — 작업 단계가 바뀔 때 직접 수행, 할당된 스킬 사용, 기존 팀원 위임을 비교합니다. 독립적인 판단이나 병렬 처리가 필요하고 기존 팀으로 충족할 수 없으면 이유를 기록하고 허용된 역할 템플릿으로 임시 에이전트를 등록합니다. 같은 역할을 수행할 수 있는 에이전트가 이미 활동 중인지 먼저 확인합니다. — [backend/dynamic.py](../backend/dynamic.py) · [backend/test_dynamic.py](../backend/test_dynamic.py)
- [x] **생성 한도 관리** — 하위 에이전트 전체에 동시 활동 수, 누적 등록 수, 위임 깊이, 토큰과 실행 시간 한도를 공통으로 적용합니다. 에이전트가 스스로 권한을 확대하거나 한도를 바꾸거나 팀 관리 권한을 부여할 수 없게 합니다. 요청이 차단되면 이유를 표시하고 기존 경로를 제시하거나 일시 중지합니다. — [backend/budgets.py](../backend/budgets.py) · [backend/test_budgets.py](../backend/test_budgets.py)
- [x] **안전한 제거** — 역할이 끝나거나 중복되면 신규 배정을 중지하고 남은 작업을 완료하거나 인계한 뒤 결과를 보존합니다. 활동 중인 팀에서 해당 에이전트를 제거하고 해당 작업 전용으로 등록한 OpenClaw 에이전트를 등록 해제합니다. 공유 등록 정보, 소유자가 지정한 위임 경로와 필수 독립 검토를 유지합니다. 필수 경로가 끊기는 경우 제거를 차단합니다. — [backend/registry.py](../backend/registry.py) · [backend/test_registry.py](../backend/test_registry.py)
- [x] **정식 팀원 관리** — 임시 에이전트는 실행 종료 시 만료됩니다. 영구 변경을 허용한 경우 소유자가 정한 반복 수요, 품질, 비용, 비활동 기간 기준에 따라 여러 실행에 걸쳐 대상 에이전트를 자동으로 정식 팀원으로 승격하거나 팀에서 제외합니다. 팀 설계에 버전을 부여하고 복원할 수 있도록 이력을 보존합니다. — [backend/membership.py](../backend/membership.py) · [integration/test_team_journey.py](../integration/test_team_journey.py)
- [x] **변경 확인과 복원** — 가상 실행에서 결정을 미리 보여줍니다. 캔버스, 실행 이력, API와 MCP에서 판단 주체, 사유, 대상 ID, 변경 전후 구성, 예산 영향과 실제 반영 상태를 확인할 수 있게 합니다. 소유자가 자동화를 일시 중지하고 이전 버전을 복원할 수 있게 합니다. OpenClaw 작업 결과가 불확실하면 재시도 전에 실제 상태를 대조합니다. — [frontend/automation.js](../frontend/automation.js) · [backend/adaptive_api.py](../backend/adaptive_api.py) · [integration/test_adaptive_mcp.py](../integration/test_adaptive_mcp.py)

**완료 기준** — 개발자가 반복 검사는 스킬로 수행하고 독립 평가가 필요하면 임시 검토자를 자동 등록한 뒤 보고서 저장 후 제거합니다. 영구 변경을 허용한 반복 실행에서는 자동 승격과 팀 제외를 검증합니다. 동시 요청, 예산 소진, 보호 대상 역할, 등록 도중 중단과 복원을 테스트하고 에이전트 중복이나 작업 유실이 없는지 확인합니다.

## 예시 프로젝트

단계별 검증에 사용할 예시입니다. 결과 분석가는 분석팀과 구조팀 모두에 속합니다. 문서 작성자는 소속 그룹 없이 프로젝트에 직접 참여합니다.

```text
연구 프로젝트
├── 연구 부서
│   ├── 실험팀
│   │   └── 실험 설계자
│   └── 분석팀
│       └── 결과 분석가
├── 시각화 부서
│   ├── 구조팀
│   │   └── 결과 분석가 (동일한 에이전트)
│   └── 일러스트팀
│       └── 아이콘
│           └── 아이콘 디자이너
└── 미소속
    └── 문서 작성자
```

실험 설계자에서 결과 분석가, 아이콘 디자이너를 거쳐 문서 작성자로 이어지는 작업을 추적합니다. 서로 다른 에이전트는 네 명입니다. 어느 부서를 접어도 같은 작업을 추적할 수 있어야 합니다.

## 1. 중첩 팀 탐색

- [x] 기존 상위 그룹과 소속 정보를 이용해 사이드바에 하위 그룹, 직접 소속 구성원, 미소속 항목을 표시합니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 검색 결과까지 경로를 펼치고 이름이 중복되면 전체 경로를 보여줍니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 조직도에서 에이전트를 선택하면 캔버스에서 해당 노드를 보여줍니다. 캔버스에서 선택하면 모든 소속 위치를 강조합니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 상위 그룹 누락과 순환을 알리면서 관련 그룹을 계속 표시하고 무한 반복을 막습니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 깊은 계층, 중복 소속, 빈 그룹, 그룹이 없는 프로젝트를 포함한 예제와 테스트를 만듭니다. — [agent-designer/examples/ko/nested-teams.json](../agent-designer/examples/ko/nested-teams.json) · [agent-designer/examples/nested-teams.json](../agent-designer/examples/nested-teams.json) · [frontend/app.js](../frontend/app.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/ko.js](../frontend/ko.js) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)

**완료 기준** — 아이콘 디자이너를 찾고, 어느 팀에서든 결과 분석가를 선택한 뒤 전체 화면으로 복귀할 수 있습니다. 저장된 설계가 바뀌거나 에이전트가 중복 생성되지 않습니다.

## 2. 계층별 캔버스 탐색

- [x] 최상위 부서를 접고 펼칠 수 있게 표시합니다. 팀을 펼칠 때 주변 노드 위치를 유지합니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 클릭으로 선택하고, 펼치기 버튼으로 열고, 팀 제목을 두 번 눌러 집중합니다. 키보드 조작도 지원합니다. — [frontend/app.js](../frontend/app.js) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 선택한 팀을 캔버스에 맞추고 현재 경로를 표시합니다. 복귀할 때 이전 확대율, 위치, 선택을 복원합니다. — [frontend/app.js](../frontend/app.js) · [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs) · [frontend/index.html](../frontend/index.html) · [frontend/ko.js](../frontend/ko.js) · [frontend/style.css](../frontend/style.css) · [integration/navigation.test.mjs](../integration/navigation.test.mjs)
- [x] 화면상 출발점, 도착점과 방향이 같은 연결을 묶고 실제 양 끝점을 확인할 수 있게 합니다. 그룹 내부 연결도 보존합니다. — [frontend/canvasRoutes.js](../frontend/canvasRoutes.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)
- [x] 여러 상위 그룹을 동시에 볼 때 중복 소속을 표시하는 방식을 정의합니다. 노드를 복제하기 전에 하나의 노드에 각 소속을 연결하는 방식을 시험합니다. — [frontend/graph.js](../frontend/graph.js) · [frontend/graph.test.mjs](../frontend/graph.test.mjs)

**완료 기준** — 전체 화면과 집중 화면에서 같은 작업을 추적할 수 있습니다. 상세 경로에는 원래 연결이 각각 한 번만 나타나며 그룹을 접어도 경로 데이터가 유지됩니다.

## 3. 안전한 조직 편집

- [x] 에이전트 이동과 상위 팀 변경 전에 소속과 상속 권한의 변화를 미리 보여줍니다. — [backend/organization.py](../backend/organization.py) · [backend/test_organization.py](../backend/test_organization.py)
- [x] 자신이 속한 하위 그룹으로 이동하는 작업을 막고 어떤 관계가 원인인지 알립니다. — [frontend/organization.js](../frontend/organization.js) · [frontend/organization.test.mjs](../frontend/organization.test.mjs)
- [x] 소속 해제, 설계에서 에이전트 삭제, OpenClaw 등록 해제를 구분합니다. 확인 전에 영향을 받는 경로와 리소스를 표시합니다. — [frontend/manage.js](../frontend/manage.js) · [integration/adaptive.test.mjs](../integration/adaptive.test.mjs)
- [x] 로컬 편집은 실행 취소를 지원하고, 외부 작업은 별도 검토하고 기록합니다. — [frontend/app.js](../frontend/app.js) · [integration/editor.mjs](../integration/editor.mjs)

**완료 기준** — 팀을 이동해도 기존 ID와 명시한 연결을 유지합니다. 권한 변경을 보여주고 Gateway에 접속하지 않고도 로컬 변경을 취소할 수 있습니다.

## 4. 팀 간 업무 추적

- [x] 팀별 수신 담당자, 허용 입력과 예상 출력을 선택적으로 설정하고 실제 수신 에이전트 ID를 미리 확인합니다. — [backend/handoffs.py](../backend/handoffs.py) · [backend/test_handoffs.py](../backend/test_handoffs.py)
- [x] 조직도에서 실행 상태를 표시합니다. 팀을 열면 개별 위임과 실패, 재시도 내역을 확인할 수 있습니다. — [frontend/handoffs.js](../frontend/handoffs.js) · [frontend/handoffs.test.mjs](../frontend/handoffs.test.mjs)
- [x] 실제 실행 전에 가상 실행의 이벤트 순서를 펼친 그래프와 대조합니다. — [backend/simulation.py](../backend/simulation.py) · [backend/test_simulation.py](../backend/test_simulation.py)

**완료 기준** — 전체 화면에서 실패한 전달 지점을 찾고 재실행 없이 원래 요청과 결과를 확인할 수 있습니다.

## 5. TODO · 팀 업무 설계와 진단

[워크숍 결과와 투표 기록](product-workshop/README_Ko.md). 앞의 네 항목은 투표 순위에 따릅니다. 검토 누락 진단부터 시작하고 각 실험은 실제 배포와 분리합니다.

- [x] P-C · 검토 누락을 진단합니다. 근거 검토가 필요한 조건과 위임 누락, 검토 결과 누락, 단위 유실이 처음 발생한 지점을 표시합니다. 세 오류와 정상 생략, 기록 부족을 검사하고 마지막 경우는 판단 불가로 표시합니다. — [frontend/lab/missing-review.js](../frontend/lab/missing-review.js) · [frontend/lab/missing-review.test.mjs](../frontend/lab/missing-review.test.mjs)
- [x] P-B · 두 번의 인계에 걸쳐 정보를 추적합니다. 실행·단계·표본 ID로 발신자의 출력과 수신자의 입력을 대조합니다. 미전달, 빈 내용, 단위 변경, 정상적인 값 변경을 구분하고 마지막으로 확인된 값을 표시합니다. — [frontend/lab/fact-trace.js](../frontend/lab/fact-trace.js) · [frontend/lab/fact-trace.test.mjs](../frontend/lab/fact-trace.test.mjs)
- [x] P-E · 변경의 영향을 미리 확인합니다. 허용 단위가 다른 두 팀에 같은 단위 변환을 적용해 영향받는 경로를 표시합니다. 유효한 변환은 유지하고 환산 기준이 없으면 판단을 보류합니다. — [frontend/lab/unit-impact.js](../frontend/lab/unit-impact.js) · [frontend/lab/unit-impact.test.mjs](../frontend/lab/unit-impact.test.mjs)
- [x] P-A · 산출물 예시에서 팀을 설계합니다. 필수 주장, 출처 버전, 검토자를 지정해 조직도 초안을 만듭니다. 저장 전에 의견 일치와 불일치, 오래된 근거, 검토자 누락을 가상 실행합니다. — [frontend/lab/team-design.js](../frontend/lab/team-design.js) · [frontend/lab/team-design.test.mjs](../frontend/lab/team-design.test.mjs)

**추가 제안**  운영 상태 파악, 오류 재현, 예산 관리를 위해 선정했습니다.

- [x] 조직도에 병목을 표시합니다. 작업 기록을 바탕으로 실행·대기·차단 상태를 갱신하고 확인된 최장 대기 시간과 원인을 표시합니다. 시간 미상과 0초를 구분하고 중지 후 늦게 도착한 갱신은 무시합니다. — [frontend/bottlenecks.js](../frontend/bottlenecks.js) · [frontend/bottlenecks.test.mjs](../frontend/bottlenecks.test.mjs)
- [x] C2 · 고정 응답으로 병렬 작업의 완료 순서를 재현합니다. 작은 예제의 가능한 모든 순서에서 후속 작업의 시작 조건과 편집자 입력 원문을 비교합니다. 차이가 발생한 두 경우를 회귀 검사로 보존합니다. — [frontend/lab/completion-orders.js](../frontend/lab/completion-orders.js) · [frontend/lab/completion-orders.test.mjs](../frontend/lab/completion-orders.test.mjs)
- [x] C3 · 중단된 검토 이력을 최소화합니다. 중단 사유와 미해결 지적 ID가 같은 더 짧은 이력을 재생합니다. ID 하나를 바꾼 대조 사례로 검증하고 원본을 유지합니다. — [frontend/lab/review-history.js](../frontend/lab/review-history.js) · [frontend/lab/review-history.test.mjs](../frontend/lab/review-history.test.mjs)
- [x] E3 · 같은 한도로 검토자 실행 여력을 예약하는 경우와 예약하지 않는 경우를 가상 비교합니다. 완료한 검토 수, 작성자 대기 시간, 예산 소진을 측정하고 검토 도중 토큰이 소진되는 사례도 포함합니다. — [frontend/lab/review-capacity.js](../frontend/lab/review-capacity.js) · [frontend/lab/review-capacity.test.mjs](../frontend/lab/review-capacity.test.mjs)

**완료 기준** 각 실험은 모의 데이터로 재현할 수 있고 원본과 권한을 보존하며 실제 모델을 호출하지 않습니다. 첫 번째 실험은 별도 사용자 10명 중 8명 이상이 2분 안에 정확히 진단하고 기존 화면보다 성공자가 2명 이상 늘어나는 것을 목표로 합니다.

## 후속 제안

| 영역 | 방향 |
|---|---|
| 메모리와 보고 | 개인 작업 메모와 공유 기록을 분리하고 버전과 색인을 관리합니다. 문서 작성자는 권한이 있는 변경을 알림으로 수집하고 빠진 항목을 주기적으로 확인합니다. |
| 팀 재사용 | 하위 조직을 템플릿으로 저장합니다. 복사할 설정, 내부 연결과 메모를 미리 보여주고 인증 정보와 실제 등록 정보는 제외합니다. |
| 배포 | 설계와 Gateway 상태를 비교하고 변경할 필드를 미리 보여줍니다. 변경 없는 작업을 건너뛰며 결과가 불확실하면 재시도 전에 현재 상태를 확인합니다. |
| Telegram | 필요한 경우 프로젝트별 전용 봇을 연결합니다. 적용 전 수신 담당자와 영향을 받는 경로를 보여줍니다. |

## 로드맵 관리

한 번에 한 단계를 진행합니다. 완료된 작업에 체크하고 구현이나 테스트 링크를 첨부합니다. 미결 사항은 관련 항목 옆에 기록하고 단계가 출시되면 기준 버전을 갱신합니다. 인증 정보, 비공개 프로젝트 데이터와 실제 실행 로그는 문서에 넣지 않습니다.

## [개발 팀 개선](self-improvement_ko.md)

### 지속적 개선

- [x] 2단계 검증 목록에 cycle_owner와 zoom_drag를 추가하고 기존 검사를 유지하면서 회귀 검사 예시에도 두 항목을 추가합니다. — [backend/team_checks.json](../backend/team_checks.json) · [backend/test_team_checks.json](../backend/test_team_checks.json)
- [x] 3단계 검증 목록에 undo_membership과 clipboard_isolation을 추가하고 기존 검사를 유지하면서 회귀 검사 예시에도 두 항목을 추가합니다. — [backend/team_checks.json](../backend/team_checks.json) · [backend/test_team_checks.json](../backend/test_team_checks.json)
