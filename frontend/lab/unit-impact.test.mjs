import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { drafts, compare, mount } from './unit-impact.js';

const { JSDOM } = createRequire(import.meta.url)('jsdom');

test('ten pinned drafts give twenty independent route outcomes',()=>{
  const before = structuredClone(drafts);
  const results = drafts.map(d=>[['pt'],['px']].map(units=>compare(d,units).status));
  const A='affected', V='valid', U='unknown';
  assert.deepEqual(results,[
    [V,A],[V,A],[A,V],[A,A],[U,A],[A,A],[A,A],[A,A],[V,A],[V,A]
  ]);
  assert.equal(compare(drafts[4],['px']).equivalent,null);
  assert.equal(compare(drafts[3],['px','pt']).accepted,false);
  assert.equal(compare(drafts[5],['px','pt']).equivalent,false);
  assert.equal(compare(drafts[0],['px'],true).status,V);
  assert.deepEqual(drafts,before);
});

test('a correction affects only its route and expires on a new proposal',()=>{
  const {window} = new JSDOM('<main></main><aside>untouched</aside>');
  const panel = window.document.querySelector('main');
  mount(panel,false);
  const [layout,raster] = panel.querySelectorAll('section');
  const initial = layout.textContent;
  raster.querySelector('input').click();
  assert.equal(raster.dataset.status,'valid');
  assert.equal(layout.textContent,initial);
  const change = (select,value)=>{
    select.value = value;
    select.dispatchEvent(new window.Event('change'));
  };
  change(panel.querySelector('select'),4);
  assert.equal(layout.dataset.status,'unknown');
  assert.equal(raster.dataset.status,'affected');
  change(raster.querySelector('select'),2);
  assert.equal(raster.dataset.status,'unknown');
  assert.match(raster.textContent,/R2 v2/);
  assert.match(layout.textContent,/R1 v1/);
  mount(panel,true);
  assert.match(panel.textContent,/영향 있음/);
  assert.equal(window.document.querySelector('aside').textContent,'untouched');
});
