// Each draft starts with the same pinned Design measurement.
const source = Object.freeze({value:1280, unit:'px'});
export const drafts = Object.freeze([
  [640,'pt',2], [320,'pt',4], [1280,'px',null], [640,'',2],
  [640,'pt',null], [639,'pt',2], [1280,'',null], [640,'px',2],
  [1024,'pt',1.25], [1280,'pt',1]
].map(([value,unit,scale],i)=>Object.freeze({id:'D'+(i+1), value,unit,scale})));

export function compare(draft, units, restore=false) {
  const {value,unit} = restore ? source : draft;
  const accepted = Boolean(unit) && units.includes(unit);
  const factor = unit === 'px' ? 1 : unit === 'pt' ? draft.scale : null;
  const equivalent = factor > 0 ? value * factor === source.value : null;
  const status = !accepted || equivalent === false ? 'affected'
    : equivalent === null ? 'unknown' : 'valid';
  return {value,unit,accepted,equivalent,status};
}

export function mount(root,ko) {
  const t = (en,kr)=>ko ? kr : en;
  const measure = ({value,unit})=>value+' '+(unit || t('(unit missing)','(단위 누락)'));
  const scale = d=>d.scale ? d.scale+' px/pt' : t('scale unknown','배율 미상');
  const choices = [['pt'],['px'],['pt','px']];
  const statusText = {
    affected:t('Affected','영향 있음'), unknown:t('Unknown','판단 보류'), valid:t('Valid','유효')
  };
  const routes = [t('Layout','편집'),t('Raster export','이미지 내보내기')];
  root.innerHTML = `
    <p>${t('Pinned source','고정 원본')} · ${t('Design','디자인')} S1 · ${measure(source)}</p>
    <label>${t('Proposed delivery','전달 제안')}
      <select>${drafts.map((d,i)=>`<option value="${i}">${d.id} · ${measure(d)} · ${scale(d)}</option>`).join('')}</select>
    </label>
    <div class="lab-grid">${routes.map((name,i)=>`
      <section class="lab-card">
        <h4>${t('Design','디자인')} → ${name}</h4>
        <label>${t('Accepted units','허용 단위')}
          <select>${choices.map((units,j)=>`<option value="${j}" ${i===j?'selected':''}>${units.join(' / ')}</option>`).join('')}</select>
        </label>
        <p class="lab-result" aria-live="polite"></p>
        <label><input type="checkbox"> ${t('Restore original pixels on this route','이 경로만 원본 픽셀로 복원')}</label>
      </section>`).join('')}</div>
    <p>${t('Both routes update immediately. This rehearsal grants no permissions or release approval.',
      '두 경로의 결과가 즉시 갱신됩니다. 이 연습은 권한이나 배포 승인을 부여하지 않습니다.')}</p>`;
  const proposal = root.querySelector('select');
  const branches = [...root.querySelectorAll('section')].map(card=>({
    card, agreement:card.querySelector('select'), revision:1, restore:card.querySelector('input')
  }));
  function replay() {
    const draft = drafts[proposal.value];
    branches.forEach(({card,agreement,revision,restore},i)=>{
      const r = compare(draft,choices[agreement.value],restore.checked);
      const check = r.equivalent === null ? t('equivalence unknown','동등성 미확인')
        : r.equivalent ? t('same size','크기 일치') : t('size changed','크기 변경');
      const unit = r.accepted ? t('unit accepted','허용 단위') : t('unit rejected','단위 불허');
      card.dataset.status = r.status;
      card.querySelector('.lab-result').innerHTML = `
        <strong>${r.status==='affected'?'⚠ ':''}${statusText[r.status]} · ${measure(r)}</strong><br>
        ${unit} · ${check}<br>
        <small>S1 → ${draft.id} · R${i+1} v${revision} · ${scale(draft)}</small>`;
    });
  }
  proposal.onchange = ()=>{
    branches.forEach(b=>{ b.restore.checked = false; });
    replay();
  };
  branches.forEach(b=>{
    b.agreement.onchange = ()=>{ b.revision++; replay(); };
    b.restore.onchange = replay;
  });
  replay();
}
