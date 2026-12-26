// All passages and routes belong to the synthetic Parallel Review example.
export function rehearse({ reviewers, revision }, scenario, restored = false) {
  const replies = reviewers.map(role => !restored && scenario === 'missing' && role === 'evidence'
    ? { role, skipped: true }
    : {
    role,
    cited: scenario === 'stale' && role === 'evidence' ? 'r1' : 'r2',
    supports: !(scenario === 'split' && role === 'evidence')
  });
  const issues = [];
  if (replies.length < 2) issues.push('incomplete');
  if (replies.some(r => r.skipped)) issues.push('missing');
  if (replies.some(r => !r.skipped && r.cited !== revision)) issues.push('stale');
  if (new Set(replies.filter(r => !r.skipped).map(r => r.supports)).size > 1) issues.push('split');
  return { replies, issues };
}

export function mount(root, ko) {
  const t = (en, kr) => ko ? kr : en;
  const roles = { setup: t('Installer', '설치 검토자'), evidence: t('Evidence reviewer', '근거 검토자') };
  const labels = {
    incomplete: t('Both roles are required for this claim.', '이 주장에는 두 검토자가 모두 필요합니다.'),
    missing: t('Missing review. Restore the skipped delegation.', '검토 누락. 건너뛴 위임을 복구하세요.'),
    stale: t('Citation differs from the pin. Recheck the instructions.', '인용본과 고정본이 다릅니다. 지침을 다시 확인하세요.'),
    split: t('Reviewers disagree. Resolve the key requirement.', '의견 불일치. 키가 필요한지 확인하세요.')
  };
  const claim = t('Installable from these instructions', '이 지침대로 설치할 수 있음');
  const cases = ['missing', 'stale', 'split', 'agree'];
  const manager = t('Manager', '관리자');
  const editor = t('Editor', '편집자');
  root.innerHTML = `<div class="lab-card">
    <strong>${t('Parallel Review · Sample release report', '병렬 검토 · 예시 출시 보고서')}</strong>
    <p><label><input type="checkbox" checked data-claim> ${t('Required claim', '필수 주장')} — “${claim}”</label></p>
    <div class="lab-row"><label>${t('Pin instructions', '지침 고정')}
      <select data-pin><option value="r2">r2 · ${t('Current · supply a key, then install', '현재 · 키 입력 후 설치')}</option>
      <option value="r1">r1 · ${t('Archived · install without a key', '이전 · 키 없이 설치')}</option></select></label>
      ${Object.entries(roles).map(([role, name]) => `<label><input type="checkbox" data-role="${role}" checked> ${name}</label>`).join('')}
    </div></div>
    <div data-preview></div>
    <p>${t('Record your judgment for each report. Saving keeps a draft in this panel only and grants no release authority.', '각 보고서에 대한 판단을 기록하세요. 초안은 이 패널에만 보관되며 출시 권한을 부여하지 않습니다.')}</p>
    <button type="button" data-save disabled>${t('Save practice draft', '연습 초안 저장')}</button>
    <div class="lab-result" role="status"></div>`;
  const find = s => root.querySelector(s);
  const preview = find('[data-preview]');
  const save = find('[data-save]');
  const judgments = () => [...preview.querySelectorAll('select')].map(s => s.value);
  function update() {
    const values = judgments();
    save.disabled = values.length !== cases.length || values.includes('');
  }
  function draw() {
    const reviewers = [...root.querySelectorAll('[data-role]:checked')].map(el => el.dataset.role);
    const revision = find('[data-pin]').value;
    save.disabled = true;
    if (!find('[data-claim]').checked) {
      preview.textContent = t('Mark a required claim to preview the team.', '필수 주장을 선택하면 팀을 미리 볼 수 있습니다.');
      return;
    }
    const routes = reviewers.map(role => `<div>${manager} → ${roles[role]} → ${editor}</div>`).join('');
    preview.innerHTML = `<h4>${t('Draft routes', '초안 경로')} · ${claim} · ${revision}</h4>${routes}`;
    if (reviewers.length < 2) {
      preview.insertAdjacentHTML('beforeend', `<p>${labels.incomplete}</p>`);
      return;
    }
    if (revision === 'r1') {
      preview.insertAdjacentHTML('beforeend', `<p>${t('Every report cites r2, so the archived r1 pin flags all four. Return to r2 to compare the four distinct cases.', '모든 보고서가 r2를 인용하므로 이전 버전 r1을 고정하면 네 건 모두 인용 불일치로 표시됩니다. 네 사례를 구분하려면 r2로 돌아가세요.')}</p>`);
    }
    function passages(scenario, restored = false) {
      const { replies, issues } = rehearse({ reviewers, revision }, scenario, restored);
      return `${replies.map(r => r.skipped
          ? `<p>${manager} ↛ ${roles[r.role]} · ${t('No assignment', '배정 없음')}</p>`
          : `<p>${roles[r.role]} · ${r.cited} — ${!r.supports ? t('Key unavailable. Install blocked.', '키가 없어 설치 불가합니다.')
            : r.cited === 'r1' ? t('No key needed.', '키가 필요 없습니다.')
            : r.role === 'setup' ? t('Installed with the supplied key.', '제공된 키로 설치했습니다.') : t('The key is included.', '키가 포함되어 있습니다.')}</p>`).join('')}
        <p class="lab-result">${issues.length ? issues.map(id => labels[id]).join(' ') : t('Both reviews agree.', '두 검토 의견이 일치합니다.')}</p>`;
    }
    preview.insertAdjacentHTML('beforeend', `<div class="lab-grid">${cases.map((scenario, i) => {
      return `<div class="lab-card"><strong>${t('Report', '보고서')} ${i+1}</strong>
        ${passages(scenario)}
        <label>${t('Does the original claim reflect both reviews?', '원래 주장이 두 검토 의견을 모두 반영하나요?')}
          <select><option value="">${t('Choose', '선택')}</option>${[t('Yes','예'),t('No','아니요'),t('Unresolved','미해결')].map(v => `<option>${v}</option>`).join('')}</select></label>
        ${scenario === 'missing' ? `<button type="button" data-restore>${t('Restore delegation and replay', '위임 복구 후 재실행')}</button>
          <div data-replay aria-live="polite"></div>` : ''}</div>`;
    }).join('')}</div>`);
    const restore = find('[data-restore]');
    restore.onclick = () => {
      find('[data-replay]').innerHTML = `<strong>${t('Replay', '재실행')} · ${manager} → ${roles.evidence} → ${editor}</strong>
        ${passages('missing', true)}`;
      restore.disabled = true;
    };
  }
  find('.lab-card').onchange = draw;
  preview.onchange = update;
  save.onclick = () => {
    find('[role=status]').textContent = [
      t('Saved practice draft', '저장된 연습 초안'), claim, find('[data-pin]').value,
      Object.values(roles).join(' + '), ...judgments().map((v,i) => `#${i+1} ${v}`)
    ].join(' · ');
  };
  draw();
}
