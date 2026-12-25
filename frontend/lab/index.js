import { mount as review } from './missing-review.js';
import { mount as trace } from './fact-trace.js';
import { mount as impact } from './unit-impact.js';
import { mount as draft } from './team-design.js';
import { mount as orders } from './completion-orders.js';
import { mount as history } from './review-history.js';
import { mount as reserve } from './review-capacity.js';

const exercises = [
  [review, 'Diagnose a missing review', '누락된 검토 진단'],
  [trace, 'Trace a measurement across handoffs', '인계 과정에서 측정값 추적'],
  [impact, 'Check a unit conversion on two routes', '두 경로에서 단위 변환 확인'],
  [draft, 'Design a review team from a claim', '주장에 맞는 검토 팀 설계'],
  [orders, 'Compare completion orders', '완료 순서 비교'],
  [history, 'Minimize a stalled review history', '정체된 검토 이력 최소화'],
  [reserve, 'Test reserved reviewer capacity', '검토자 용량 예약 실험']
];

export function openLab(dialog, ko) {
  const t = (en,kr) => ko ? kr : en;
  dialog(t('Workflow lab','워크플로 실험실'), `<div id="workflow-lab">
    <label>${t('Offline exercise','오프라인 실험')}
      <select>${exercises.map(([,en,kr])=>`<option>${t(en,kr)}</option>`).join('')}</select>
    </label>
    <small>${t('Synthetic examples only. Choices last until you close the lab. Your design and jobs stay unchanged.',
      '가상 예시만 사용합니다. 선택한 내용은 실험실을 닫을 때까지 유지되며 설계와 작업은 변경되지 않습니다.')}</small>
    <div id="lab-panel"></div>
    <p class="lab-guide">${t('For recorded bottlenecks, open OpenClaw → Jobs, select a job for this saved team and choose Show on organization.',
      '기록된 병목을 확인하려면 OpenClaw → 작업 기록에서 저장된 현재 팀의 작업을 선택하고 조직도에 표시를 누르세요.')}</p>
  </div>`);
  const selector = document.querySelector('#workflow-lab select');
  const panel = document.getElementById('lab-panel');
  const views = new Map();
  function show() {
    const [mount] = exercises[selector.selectedIndex];
    if (!views.has(mount)) {
      const view = document.createElement('div');
      mount(view,ko);
      views.set(mount,view);
    }
    panel.replaceChildren(views.get(mount));
  }
  selector.onchange = show;
  show();
}
