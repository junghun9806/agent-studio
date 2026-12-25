const replies = Object.freeze({ A: 'A · 12 ms', B: 'B · ±2 ms' });
const reviewers = Object.keys(replies);

export function compareOrders(mode = 'both') {
  const runs = [reviewers, [...reviewers].reverse()].map(order => {
    const received = new Set();
    let input;
    const ready = order.map(id => {
      received.add(id);
      const canStart = mode === 'early' || received.size === reviewers.length;
      // Freeze the brief at first dispatch. Late replies cannot change it.
      if (canStart && input === undefined) {
        const sequence = mode === 'arrival' ? [...received] : reviewers;
        input = sequence.filter(key => received.has(key)).map(key => replies[key]).join('\n');
      }
      return canStart;
    });
    return { order: [...order], ready, input, bytes: Array.from(new TextEncoder().encode(input)) };
  });
  const [a, b] = runs;
  return {
    replies, mode, runs,
    sameReady: a.ready.every((value, i) => value === b.ready[i]),
    sameBytes: a.bytes.length === b.bytes.length && a.bytes.every((value, i) => value === b.bytes[i])
  };
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  root.innerHTML = `
    <p>${t('Two reviewers start together. Replay both finish orders with fixed replies.',
      '검토자 두 명이 동시에 시작합니다. 고정된 답변으로 두 가지 완료 순서를 재현합니다.')}</p>
    <div class="lab-row"><code>${replies.A}</code><code>${replies.B}</code></div>
    <label>${t('Editor dispatch', '편집자에게 전달하는 방식')}
      <select>
        <option value="both">${t('Wait for both · A then B', '둘 다 대기 · A, B 순서')}</option>
        <option value="early">${t('Send the first reply immediately', '첫 답변을 즉시 전달')}</option>
        <option value="arrival">${t('Wait for both · arrival order', '둘 다 대기 · 도착 순서')}</option>
      </select>
    </label>
    <div aria-live="polite"></div>`;
  const select = root.querySelector('select');
  const output = root.querySelector('[aria-live]');
  const verdict = same => same ? t('identical', '일치') : t('different', '불일치');
  function render() {
    const result = compareOrders(select.value);
    output.innerHTML = `
      <p class="lab-result">${t('Readiness', '준비 상태')} ${verdict(result.sameReady)} ·
        ${t('Input bytes', '입력 바이트')} ${verdict(result.sameBytes)}</p>
      <div class="lab-grid">${result.runs.map(run => `
        <div class="lab-card">
          <strong>${run.order.join(' → ')}</strong>
          <p>${run.order.map((id, i) => id + ' ' + (run.ready[i] ? t('ready', '준비됨') : t('waiting', '대기'))).join(' → ')}</p>
          ${t('Input at dispatch', '전달 시점 입력')} · ${run.bytes.length} B
          <pre>${run.input}</pre>
          <details><summary>UTF-8 (hex)</summary>
            <code>${run.bytes.map(b => b.toString(16).padStart(2, '0')).join(' ')}</code>
          </details>
        </div>`).join('')}</div>`;
    if (!result.sameReady || !result.sameBytes) {
      const link = root.ownerDocument.createElement('a');
      link.download = 'parallel-' + result.mode + '.json';
      link.href = 'data:application/json;charset=utf-8,' + encodeURIComponent(JSON.stringify(result, null, 2));
      link.textContent = t('Save divergent pair (JSON)', '차이가 발생한 두 사례 저장 (JSON)');
      output.append(link);
    }
  }
  select.onchange = render;
  render();
}
