// Synthetic scroll geometry only. The browser suite measures actual clipping and focus.
import { strict as assert } from 'node:assert';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { setupNavigation } from '../frontend/navigation.js';

const { JSDOM } = createRequire(import.meta.url)('jsdom');
for (const lang of ['en', 'ko']) {
  const { window } = new JSDOM(readFileSync('frontend/index.html', 'utf8'), {
    url: 'https://editor.invalid/?lang=' + lang
  });
  globalThis.window = window;
  globalThis.document = window.document;
  const { setupLanguage } = await import('../frontend/i18n.js?lang=' + lang);
  setupLanguage(() => true);
  const tools = document.querySelector('nav');
  const [left, right] = document.querySelectorAll('[data-nav-scroll]');
  let resize;
  globalThis.ResizeObserver = class {
    constructor(callback) { resize = callback; }
    observe(element) { assert.equal(element, tools); }
  };
  Object.defineProperties(tools, {
    clientWidth: { value: 248, writable: true },
    scrollWidth: { value: 744 }
  });
  setupNavigation();
  for (const button of [left, right]) {
    assert.equal(button.getAttribute('aria-controls'), tools.id);
    assert.match(button.getAttribute('aria-label'), lang === 'ko' ? /[가-힣]/ : /Scroll/);
  }
  assert.deepEqual([...tools.querySelectorAll('button')].slice(-6).map(b => b.id),
    ['automation', 'compare', 'history', 'board', 'openclaw', 'help']);
  left.click();
  assert.equal(tools.scrollLeft, 0);
  right.focus();
  right.click();
  assert.equal(tools.scrollLeft, 248);
  right.click();
  right.click();
  assert.equal(tools.scrollLeft, 496);
  assert.equal(document.activeElement, right);
  left.click();
  assert.equal(tools.scrollLeft, 248);
  tools.scrollLeft = 0;
  tools.dispatchEvent(new window.Event('scroll'));
  assert.equal(left.getAttribute('aria-disabled'), 'true');
  tools.getBoundingClientRect = () => ({left:36,right:284});
  // Older jsdom passes an internal target without the element's geometry stub.
  tools.addEventListener('focusin', event => {
    const button = document.getElementById(event.target.getAttribute('id'));
    if (button !== event.target) event.target.getBoundingClientRect = button.getBoundingClientRect;
  },true);
  const help = document.querySelector('#help');
  help.getBoundingClientRect = () => ({left:240,right:302});
  help.focus();
  assert.equal(tools.scrollLeft,18);
  const projects = document.querySelector('#projects');
  projects.getBoundingClientRect = () => ({left:18,right:80});
  projects.focus();
  assert.equal(tools.scrollLeft,0);
  tools.clientWidth = 744;
  resize();
  assert.equal(right.getAttribute('aria-disabled'), 'true');
  window.close();
  console.log('PASS', lang, 'tool navigation controls');
}
