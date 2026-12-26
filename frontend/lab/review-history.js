// Synthetic repair rounds with constant critical errors and no round cap.
export function historySample(flat = false) {
  return [
    [10, 'R1', 'R2'], [7, 'R3', 'R4'], [4, 'R5', 'R6'],
    [flat ? 4 : 2, 'R5', 'R7']
  ].map(([gap, ...issues], i) => ({ round: i + 1, gap, issues }));
}

// backend/loop.py retry branch with repeat_limit=2 and stall_rounds=1.
export function replay(rounds) {
  const seen = new Set();
  let previous;
  for (const row of rounds) {
    const issues = [...row.issues].sort();
    const repeated = issues.filter(id => seen.has(id));
    const stalled = previous && row.gap >= previous.gap && issues.length >= previous.issues.length;
    const reason = repeated.length ? 'repeated_objection' : stalled ? 'no_progress' : 'retry';
    if (reason !== 'retry' || row === rounds.at(-1)) return { reason, issues, repeated };
    issues.forEach(id => seen.add(id));
    previous = row;
  }
}

export function minimize(rounds) {
  const target = replay(rounds);
  let result = structuredClone(rounds);
  // A repeat needs just one earlier witness in this fixture.
  for (let i = result.length - 2; i >= 0; i--) {
    const candidate = result.filter((_, index) => index !== i);
    const { reason, issues } = replay(candidate);
    if (reason === target.reason && JSON.stringify(issues) === JSON.stringify(target.issues)) {
      result = candidate;
    }
  }
  return result;
}

export function changeOne(rounds) {
  const control = structuredClone(rounds);
  const [repeat] = replay(rounds).repeated;
  const last = control.at(-1).issues;
  last[last.indexOf(repeat)] = 'R8';
  return control;
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  const labels = {
    repeated_objection: t('Pause · repeated objection', '일시 중지 · 같은 지적 반복'),
    no_progress: t('Pause · no progress', '일시 중지 · 진전 없음'),
    retry: t('Continue review', '검토 계속')
  };
  function card(title, rows) {
    const { reason, issues, repeated } = replay(rows);
    return `<section class="lab-card"><h4>${title} (${rows.length})</h4>
      ${rows.map(row => `<p>#${row.round} · ${t('Gap', '목표와의 차이')} ${row.gap} ·
        ${row.issues.map(id => repeated.includes(id) ? `<mark>${id}</mark>` : id).join(', ')}</p>`).join('')}
      <strong>${labels[reason]}</strong><p>${t('Unresolved', '미해결')} · ${issues.join(', ')}</p></section>`;
  }

  root.innerHTML = `<p>${t('A second occurrence of any issue pauses review first. Otherwise, review pauses if neither the score gap nor the issue count falls from the previous round.',
    '같은 지적이 두 번째 나오면 우선 검토를 멈춥니다. 그 외에는 직전 회차보다 목표 점수와의 차이와 지적 수가 모두 줄지 않으면 멈춥니다.')}</p>
    <div class="lab-row"><label><input type="checkbox"> ${t('Keep the final gap unchanged', '마지막 회차의 점수 차이 유지')}</label>
    <button type="button">${t('Minimize this history', '검토 이력 최소화')}</button></div>
    <div class="lab-grid" aria-live="polite"></div>`;
  const flat = root.querySelector('input');
  const grid = root.querySelector('.lab-grid');
  let comparing = false;
  function render() {
    const original = historySample(flat.checked);
    grid.innerHTML = card(t('Original rounds', '원본 회차'), original);
    if (comparing) {
      const reduced = minimize(original);
      grid.insertAdjacentHTML('beforeend', card(t('Minimal replay', '최소 재현'), reduced)
        + card(t('Control · final R5 → R8', '대조군 · 마지막 R5 → R8'), changeOne(reduced)));
    }
  }
  root.querySelector('button').onclick = () => { comparing = true; render(); };
  flat.onchange = render;
  render();
}
