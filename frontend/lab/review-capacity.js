// Four simultaneous drafts. Each finished draft releases one independent review.
export function simulate(tokens, registrations, reserved) {
  if (!Number.isInteger(registrations) || registrations < 2) throw new RangeError("Need at least two registrations");
  const queue = [1, 2, 3, 4].map(id => ({ id, review: false, left: 3 }));
  const active = [], timeline = [];
  let starts = 0, completed = 0, wait = 0, used = 0;
  while (tokens > 0 && (active.length || (queue.length && used < registrations))) {
    while (queue.length && active.length < 2 && used < registrations) {
      // Keep one seat for reviews. Protect the last registration until a review starts.
      const reviewOnly = reserved && (active.some(job => !job.review)
        || (!starts && used === registrations - 1));
      const nextReview = queue.findIndex(job => job.review);
      const index = reserved && (reviewOnly || nextReview >= 0) ? nextReview : 0;
      if (index < 0) break;
      const [job] = queue.splice(index, 1);
      active.push(job);
      used++;
      if (job.review) starts++;
    }
    const names = jobs => jobs.map(job => (job.review ? 'R' : 'A') + job.id);
    timeline.push({ active: names(active), queued: names(queue), tokens });
    wait += queue.filter(job => !job.review).length;
    // Charge in admission order, even if only one worker can finish its tick.
    for (const job of [...active]) {
      if (!tokens) break;
      const charge = Math.min(tokens, 10);
      tokens -= charge;
      if (charge < 10 || --job.left) continue;
      active.splice(active.indexOf(job), 1);
      if (job.review) completed++;
      else queue.push({ id: job.id, review: true, left: 2 });
    }
  }
  return { starts, completed, wait, timeline, tokens, used };
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  root.innerHTML = `
    <p>${t('Four authors (A) queue together. Each draft takes 3 ticks and releases a review (R) lasting 2 ticks. Each worker spends 10 tokens per tick, in start order.',
      '작성자(A) 4명이 동시에 대기합니다. 초안 작성은 3틱, 완성 후 검토(R)는 2틱 걸립니다. 시작 순서대로 작업자마다 틱당 토큰 10개를 씁니다.')}</p>
    <p>${t('The shared run follows queue order. Reserving prioritizes reviews, keeps one of two seats for reviews and protects the last registration until the first review starts. No tokens are reserved.',
      '공유 시 대기 순서대로 배정합니다. 예약 시 검토를 우선하며 두 자리 중 하나는 검토 전용이며 첫 검토 시작까지 마지막 등록 기회를 보호합니다. 토큰은 공유합니다.')}</p>
    <div class="lab-row">
      <label>${t('Tokens', '토큰')} <select name="tokens">
        <option>40</option><option selected>100</option><option>200</option></select></label>
      <label>${t('Total registrations', '누적 등록 한도')} <select name="registrations">
        <option>4</option><option>8</option></select></label>
    </div>
    <div class="lab-grid" aria-live="polite"></div>
    <small>${t('Author wait sums all queued author ticks up to the stop, including authors who never start. Choose 40 tokens to see an unfinished review.',
      '작성자 대기는 시작하지 못한 작성자까지 포함해 정지 시점까지 대기한 틱을 합산합니다. 토큰 40개를 선택하면 검토 중단을 볼 수 있습니다.')}</small>`;
  function render() {
    const tokens = Number(root.querySelector('[name=tokens]').value);
    const limit = Number(root.querySelector('[name=registrations]').value);
    root.querySelector('.lab-grid').innerHTML = [false, true].map(reserved => {
      const r = simulate(tokens, limit, reserved);
      const exhausted = [];
      if (!r.tokens) exhausted.push(t('tokens', '토큰'));
      if (r.used === limit) exhausted.push(t('registrations', '등록 한도'));
      return `<section class="lab-card">
        <h4>${reserved ? t('Reserved', '검토 예약') : t('Shared', '공유')}</h4>
        <strong>${t('Reviews completed', '검토 완료')} ${r.completed}/4</strong>
        <p>${t('Started', '검토 시작')} ${r.starts}/4 · ${t('Author wait (ticks)', '작성자 대기(틱)')} ${r.wait}</p>
        ${r.starts > r.completed ? `<p>${t('Tokens ran out during review.', '검토 도중 토큰이 소진되었습니다.')}</p>` : ''}
        <p>${t('Exhausted', '소진')} · ${exhausted.join(', ') || t('none', '없음')}</p>
        <details><summary>${t('Start of each tick', '각 틱 시작 시점')}</summary>
        <ol>${r.timeline.map(row => `<li>${row.active.join(' + ')} · ${t('Queue', '대기')} ${row.queued.join(', ') || '—'} · ${row.tokens} ${t('tokens', '토큰')}</li>`).join('')}</ol>
        </details></section>`;
    }).join('');
  }
  root.querySelectorAll('select').forEach(input => input.addEventListener('change', render));
  render();
}
