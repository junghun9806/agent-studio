export function rehearsal(run) {
  const sample = 'S7';
  const records = [];
  function hop(hop, output, input, status = 'delivered') {
    const key = {run, sample, hop};
    records.push({...key, side:'output', width:output}, {...key, side:'delivery', status});
    if (input !== undefined) records.push({...key, side:'input', width:input});
  }
  const original = {value:960, unit:'px'};
  const reviewed = run === 3 ? {value:10, unit:'in'} : original;
  const revision = run === 2 ? null : run === 3 ? reviewed : {value:1200, unit:'px'};
  hop(1, original, reviewed);
  hop(2, revision, [1,5].includes(run) ? undefined : revision, run === 1 ? 'failed' : 'delivered');
  return {run, sample, records};
}

export function traceWidth({run, sample, records}) {
  const pairs = [1,2].map(hop => {
    const matches = side => records.filter(r => r.run === run && r.sample === sample && r.hop === hop && r.side === side);
    const outputs = matches('output'), inputs = matches('input'), deliveries = matches('delivery');
    const recorded = deliveries.length === 1 ? deliveries[0].status : undefined;
    const status = recorded === 'failed' && inputs.length ? undefined : recorded;
    return {hop, status, inputCount:inputs.length, outputCount:outputs.length,
      output:outputs.length === 1 ? outputs[0].width : undefined,
      input:inputs.length === 1 ? inputs[0].width : undefined};
  });
  let last;
  const result = (hop, cause) => ({pairs, hop, cause, last});
  function check(width) {
    if (width === null) return 'empty';
    if (!Number.isFinite(width?.value) || !width.unit) return 'unknown';
    if (width.unit !== 'px') return 'unit';
    last = width.value;
  }
  for (const {hop, output, input, status} of pairs) {
    const senderIssue = check(output);
    if (senderIssue) return result(hop, senderIssue);
    if (status === 'failed') return result(hop, 'failed');
    if (status !== 'delivered') return result(hop, 'unknown');
    const recipientIssue = check(input);
    if (recipientIssue) return result(hop, recipientIssue);
  }
  return result(0, 'valid');
}

export function deliveryLabel(status, ko) {
  if (status === 'delivered') return ko ? '전송 완료' : 'Delivered';
  if (status === 'failed') return ko ? '전송 실패' : 'Delivery failed';
  return ko ? '전송 여부 불명' : 'Delivery unknown';
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  const routes = [t('Neither','없음'), t('Research → Review','조사 → 검토'), t('Review → Chart','검토 → 차트')];
  const causes = {
    failed:deliveryLabel('failed',ko), empty:t('Empty width','너비 값 비어 있음'),
    unit:t('Unit changed','단위 변경'), valid:t('Valid new width','유효한 새 너비'), unknown:t('Unknown cause','원인 불명')
  };
  const options = entries => Object.entries(entries).map(([key,label]) => `<option value="${key}">${label}</option>`).join('');
  root.innerHTML = `<p>${t('The chart requires width in px for sample S7. The number may change. Open the width record and trace it back from the chart.',
    '차트는 표본 S7의 너비를 px 단위로 받습니다. 수치는 바뀌어도 됩니다. 너비 기록을 열고 차트부터 거슬러 올라가세요.')}</p>
    <label>${t('Run','실행')} <select data-run>${options({1:'R1',2:'R2',3:'R3',4:'R4',5:'R5'})}</select></label>
    <details open><summary></summary><div class="lab-grid"></div></details>
    <div class="lab-row">
      <label>${t('First problem','첫 문제 구간')} <select data-hop>${options(routes)}</select></label>
      <label>${t('Diagnosis','진단')} <select data-cause>${options(causes)}</select></label>
      <button type="button">${t('Check diagnosis','진단 확인')}</button>
    </div><p class="lab-result" aria-live="polite"></p>`;
  const get = selector => root.querySelector(selector);
  const run = get('[data-run]'), hop = get('[data-hop]'), cause = get('[data-cause]');
  const feedback = get('.lab-result');
  const format = (width, count) => count > 1 ? t('Multiple records','기록 여러 개') :
    width === undefined ? t('No record','기록 없음') :
    width === null ? t('Empty','비어 있음') : `${width.value} ${width.unit}`;
  function render() {
    const trace = traceWidth(rehearsal(Number(run.value)));
    const chart = trace.pairs[1];
    get('summary').textContent = `S7 · ${t('Chart width','차트 너비')} · ${format(chart.input,chart.inputCount)}`;
    get('.lab-grid').innerHTML = trace.pairs.map(pair => `<div class="lab-card">
      <strong>${pair.hop}. ${routes[pair.hop]}</strong>
      <p>${t('Output','출력')} · ${format(pair.output,pair.outputCount)}</p>
      <p>${deliveryLabel(pair.status,ko)}</p>
      <p>${t('Input','입력')} · ${format(pair.input,pair.inputCount)}</p></div>`).join('');
    feedback.textContent = '';
    hop.value = '0';
    cause.value = 'valid';
    get('button').onclick = () => {
      const correct = Number(hop.value) === trace.hop && cause.value === trace.cause;
      feedback.textContent = [correct ? t('Correct','정답') : t('Check again','다시 확인하세요'),
        routes[trace.hop], causes[trace.cause], t('Last confirmed width','마지막으로 확인된 너비') + ' ' +
          (trace.last === undefined ? t('Unknown','알 수 없음') : `${trace.last} px`)].join(' · ');
    };
  }
  hop.onchange = cause.onchange = () => { feedback.textContent = ''; };
  run.onchange = render;
  render();
}
