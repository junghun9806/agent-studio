// NODE_PATH=/usr/share/nodejs node --experimental-default-type=module integration/qa-keyboard.mjs
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { runLocales } from './locales.mjs';

await runLocales(import.meta.url, exerciseEditor);

async function exerciseEditor(lang) {
  const { JSDOM } = createRequire(import.meta.url)('jsdom');
  const { window } = new JSDOM(readFileSync('frontend/index.html', 'utf8'), {
    url: 'https://editor.invalid/?lang=' + lang
  });
  for (const name of ['window','document','location','history','Event','HTMLElement',
    'HTMLInputElement','HTMLTextAreaElement','HTMLSelectElement']) globalThis[name] = window[name];
  const $ = selector => document.querySelector(selector);
  const all = selector => [...document.querySelectorAll(selector)];
  const modal = $('dialog');
  modal.showModal = () => { modal.open = true; };
  modal.close = () => { modal.open = false; };
  window.innerWidth = 390;
  window.matchMedia = query => ({ matches: query === '(max-width: 800px)' });
  Object.defineProperties($('#canvas'), {clientWidth:{value:390}, clientHeight:{value:560}});
  globalThis.ResizeObserver = class { observe() {} };
  globalThis.fetch = async url => {
    assert.equal(url, '/examples/task-review.json');
    return new Response(readFileSync('agent-designer' + url));
  };
  const errors = [];
  window.addEventListener('error', e => errors.push(e.message));
  await import('../frontend/app.js');
  await new Promise(resolve => setImmediate(resolve));
  assert.equal(document.documentElement.lang, lang);
  assert.equal(all('[data-node]').length, 3, $('#error').textContent);

  function check(id, fn) {
    try {
      fn();
      console.log('PASS', lang, id);
    } catch (error) {
      process.exitCode = 1;
      console.error('FAIL', lang, id, error.message);
    }
  }
  function focus(selector) {
    const el = $(selector);
    el.focus();
    assert.ok(document.activeElement === el, 'Cannot focus ' + selector);
    return el;
  }
  // jsdom lacks native button keyboard activation. Click stands in for that
  // default action only. SVG and document shortcuts receive real keydown events.
  function activate(selector) { focus(selector).click(); }
  function press(key, options = {}) {
    const e = new window.KeyboardEvent('keydown', {key, bubbles:true, cancelable:true, ...options});
    document.activeElement.dispatchEvent(e);
    return e.defaultPrevented;
  }
  const card = '[data-node="search-planner"]';
  const node = card + ' .node';
  check('KB00 first shortcut without clicking', () => {
    assert.equal(document.activeElement.tagName,'BODY');
    press(lang === 'ko' ? 'ㅗ' : 'h',{code:'KeyH'});
    assert.equal($('#pan').ariaPressed,'true');
    press('v');
    assert.equal($('#select').ariaPressed,'true');
  });
  check('KB01 initial controls', () => {
    assert.ok($('aside').hidden);
    assert.equal($('#toggle').getAttribute('aria-expanded'), 'false');
    for (const button of all('#tools button, #zoom button, #toggle, #open, #download, .port.right, #close')) {
      assert.ok(button.tabIndex >= 0);
      const label = button.getAttribute('aria-label') || button.title;
      assert.ok(label, button.outerHTML);
      if (lang === 'ko') assert.match(label, /[가-힣]/, button.outerHTML);
    }
    assert.equal(new Set(all('.port.right').map(el => el.getAttribute('aria-label'))).size, 3);
    activate('#toggle');
    assert.equal($('#toggle').getAttribute('aria-expanded'), 'true');
    assert.ok(!$('aside').hidden);
    activate('#toggle');
    assert.ok($('aside').hidden);
  });
  check('KB02 zoom and modes', () => {
    const fit = $('#percent').textContent;
    activate('#percent');
    assert.equal($('#percent').textContent, '100%');
    activate('#out');
    assert.ok(parseInt($('#percent').textContent) < 100);
    activate('#in');
    assert.equal($('#percent').textContent, '100%');
    press('f');
    assert.equal($('#percent').textContent, fit);
    press(lang === 'ko' ? 'ㅗ' : 'h', {code:'KeyH'});
    assert.ok($('#canvas').classList.contains('pan'));
    press('v');
    assert.ok(!$('#canvas').classList.contains('pan'));
  });
  check('KB03 typing, IME and help', () => {
    const field = focus('#project-name');
    for (const key of ['?', 'h', 'Delete', 'ArrowLeft']) assert.ok(!press(key));
    assert.ok(!press('z', {ctrlKey:true}));
    assert.ok(!press('Enter', {isComposing:true}));
    assert.ok(document.activeElement === field);
    assert.ok(!modal.open);
    focus('#select');
    press('ㅗ', {code:'KeyH', isComposing:true});
    assert.ok(!$('#canvas').classList.contains('pan'));
    assert.ok(press('?', {shiftKey:true}));
    assert.ok(modal.open);
    assert.equal($('#title').textContent, lang === 'ko' ? '사용 안내' : 'Guide');
    focus('#close');
    press('h');
    assert.ok(!$('#canvas').classList.contains('pan'));
    activate('#close');
    assert.ok(!modal.open);
  });
  check('KB04 connection ports and links', () => {
    activate('[data-node="evidence-reviewer"] .port.right');
    assert.ok(modal.open);
    assert.ok(document.activeElement === $('#source'));
    assert.equal($('#source').value, 'evidence-reviewer');
    activate('#close');
    for (const [i,key] of ['Enter',' '].entries()) {
      const edge = focus('[data-edge="' + i + '"]');
      assert.equal(edge.getAttribute('role'), 'button');
      assert.ok(press(key));
      assert.equal(edge.getAttribute('aria-pressed'), 'true');
      assert.ok(!$('aside').hidden);
    }
  });
  check('KB05 menu navigation and Escape', () => {
    activate(node);
    activate('#card-edit');
    assert.equal($('#card-edit').getAttribute('aria-expanded'), 'true');
    const items = all('#card-menu button:enabled');
    assert.ok(document.activeElement === items[0]);
    assert.ok(press('ArrowUp'));
    assert.ok(document.activeElement === items.at(-1));
    assert.ok(press('ArrowDown'));
    assert.ok(document.activeElement === items[0]);
    assert.ok($('#card-menu [data-command="v"]').disabled);
    assert.ok(press('ArrowDown'));
    assert.ok(press('ArrowDown'));
    assert.equal(document.activeElement.dataset.command, 'd');
    press('Escape');
    assert.ok($('#card-menu').hidden);
    assert.ok(document.activeElement === $('#card-edit'));
    assert.equal($(node).getAttribute('aria-pressed'), 'true');
  });
  check('KB06 Copy focus', () => {
    activate(node);
    activate('#card-edit');
    activate('#card-menu [data-command="c"]');
    assert.ok($('#card-menu').hidden);
    assert.ok(!$('#notice').hidden);
    assert.ok(document.activeElement === $('#card-edit') || document.activeElement === $(node),
      'Copy left focus on ' + document.activeElement.outerHTML.slice(0, 90));
  });
  check('KB07 arrow movement focus', () => {
    activate(node);
    const x = parseFloat($(card).style.left);
    assert.ok(press('ArrowRight', {shiftKey:true}));
    assert.equal(parseFloat($(card).style.left), x + 10);
    assert.ok(document.activeElement === $(node), 'Moved card lost focus to ' + document.activeElement.tagName);
  });
  check('KB08 undo and redo', () => {
    focus(node);
    const x = parseFloat($(card).style.left);
    assert.ok(press('ArrowLeft'));
    assert.equal(parseFloat($(card).style.left), x - 1);
    assert.ok(press('z', {ctrlKey:true}));
    assert.equal(parseFloat($(card).style.left), x);
    assert.ok(press('Z', {metaKey:true, shiftKey:true}));
    assert.equal(parseFloat($(card).style.left), x - 1);
  });
  assert.deepEqual(errors, []);
  assert.ok($('#error').hidden, $('#error').textContent);
  window.close();
}
