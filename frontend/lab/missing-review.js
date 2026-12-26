// An empty list records an omission. An absent list means the log is incomplete.
const width = { source: 'Iris §2', value: 1280, unit: 'px' };
const other = { ...width, source: 'Vega §4' };
const review = { source: width.source, recipient: 'editor', measured: true };
const passing = { ...review, delegates: ['style', 'evidence'], input: [width], output: [width] };
const cases = [
  { ...review, delegates: ['style'] },
  { ...passing, output: [other] },
  { ...passing, output: [{ ...width, unit: '' }, other] },
  { ...review, measured: false, delegates: ['style'] },
  { ...review, delegates: passing.delegates, input: [width] }
];

const pinned = rows => rows.find(row => row?.source === width.source);
export function diagnose(trace) {
  if (trace?.source !== width.source || trace.recipient !== 'editor' ||
      typeof trace.measured !== 'boolean' || !Array.isArray(trace.delegates)) return 'unknown';
  if (!trace.delegates.includes('evidence')) return trace.measured ? 'delegate' : 'optional';
  if (!Array.isArray(trace.input) || !Array.isArray(trace.output) ||
      trace.output.some(row => !row?.source)) return 'unknown';
  const input = pinned(trace.input);
  if (input?.value !== width.value || input.unit !== width.unit) return 'unknown';
  const output = pinned(trace.output);
  if (!output) return 'finding';
  if (output.value !== input.value || output.unit == null) return 'unknown';
  return output.unit === input.unit ? 'pass' : 'unit';
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  const names = {
    delegate: t('Assign the evidence reviewer', '근거 검토자에게 위임'),
    finding: t('Include the Iris finding', 'Iris 검토 결과 포함'),
    unit: t('Keep the px unit', 'px 단위 유지'),
    optional: t('Allow the optional skip', '선택 검토 생략 허용'),
    unknown: t('Recover missing records', '누락된 기록 복구')
  };
  const results = {
    delegate: t('Manager skipped a required review.', '관리자가 필수 검토를 생략했습니다.'),
    finding: t('Reviewer omitted Iris. Vega is a different display.', '검토자가 Iris를 누락했습니다. Vega는 다른 화면입니다.'),
    unit: t('Reviewer dropped the Iris unit.', '검토자가 Iris 단위를 누락했습니다.'),
    optional: t('Valid skip. The brief has no measurement.', '정상 생략입니다. 요약문에 측정값이 없습니다.'),
    unknown: t('Inconclusive. The reviewer output record is missing.', '판단 불가. 검토자 출력 기록이 없습니다.'),
    pass: t('Required review passed.', '필수 검토를 통과했습니다.')
  };
  function card(trace, title, reveal) {
    const result = diagnose(trace);
    const assigned = trace.delegates.includes('evidence');
    const facts = rows => rows?.map(f => f.source + ' · ' + f.value + ' ' + f.unit).join(' / ') ??
      t('No record', '기록 없음');
    const line = (label, value, highlight) => {
      const tag = reveal && highlight ? 'mark' : 'span';
      return `<p><${tag}>${label} · ${value}</${tag}></p>`;
    };
    return `<section class="lab-card"><strong>${title}</strong>
      ${line(t('Brief', '요약문'), trace.measured ? 'Iris · 1280 px' : t('Iris color', 'Iris 색상'))}
      ${line(t('Evidence review', '근거 검토'), trace.measured ? t('Required', '필수') : t('Optional', '선택'))}
      ${line(t('Assigned reviews', '배정된 검토'), assigned ? t('Style + Evidence', '문체 + 근거') : t('Style only', '문체만'), result === 'delegate')}
      ${assigned ? line(t('Evidence input', '근거 검토 입력'), facts(trace.input)) +
        line(t('Evidence → Editor', '근거 검토 → 편집자'), facts(trace.output), result !== 'pass') : ''}
      ${reveal ? `<strong>${results[result]}</strong>` : ''}</section>`;
  }
  root.innerHTML = `<p>${t('Editor requires evidence for briefs containing measurements. Pin the display and passage, then predict the first action needed.',
    '편집자는 측정값이 있는 요약문에 근거 검토를 요구합니다. 화면과 원문 위치를 고정하고 첫 조치를 예측하세요.')}</p>
    <div class="lab-row"><label><input type="checkbox"> ${t('Pin width', '너비 고정')} · Iris §2 · 1280 px</label>
    <label>${t('Trace', '기록')} <select>${cases.map((_, i) => `<option>${i+1}</option>`).join('')}</select></label></div>
    <div class="lab-grid"></div>
    <form class="lab-row"><label>${t('Prediction', '예측')} <select required><option value="">${t('Choose…', '선택…')}</option>
    ${Object.entries(names).map(([key, label]) => `<option value="${key}">${label}</option>`).join('')}</select></label>
    <button type="submit">${t('Compare traces', '기록 비교')}</button></form>
    <p class="lab-result" role="status"></p>`;
  const pin = root.querySelector('input');
  const [choice, prediction] = root.querySelectorAll('select');
  const grid = root.querySelector('.lab-grid');
  const form = root.querySelector('form');
  const status = root.querySelector('.lab-result');
  function render(reveal) {
    const trace = cases[choice.selectedIndex];
    const result = diagnose(trace);
    if (!reveal) prediction.value = '';
    prediction.disabled = form.querySelector('button').disabled = !pin.checked;
    grid.innerHTML = pin.checked ? card(trace, t('Recorded trace', '기록된 경로'), reveal) : '';
    status.textContent = '';
    if (!reveal) return;
    grid.innerHTML += card(trace.measured ? passing : trace, t('Passing example', '통과 예시'), true);
    status.textContent = (prediction.value === result ? t('Correct', '정답') : t('Expected action', '권장 조치')) +
      ' · ' + names[result];
  }
  pin.onchange = choice.onchange = () => render(false);
  prediction.onchange = () => {
    const next = prediction.value;
    render(false);
    prediction.value = next;
  };
  form.onsubmit = event => { event.preventDefault(); if (pin.checked && prediction.value) render(true); };
  render(false);
}
