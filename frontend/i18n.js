import ko from './ko.js';

const storageKey = 'agent-studio-language';
function preferredLanguage() {
  if (typeof window === 'undefined') return 'en';
  const query = new URLSearchParams(window.location.search).get('lang');
  if (query === 'ko' || query === 'en') return query;
  return window.localStorage.getItem(storageKey) === 'ko' ? 'ko' : 'en';
}
export const language = preferredLanguage();
export function t(english) {
  return language === 'ko' && Object.hasOwn(ko,english) ? ko[english] : english;
}

// Translate the static shell before any user-provided design is rendered.
export function setupLanguage(discard) {
  document.documentElement.lang = language;
  const button = document.getElementById('language');
  if (language === 'ko') {
    const walker = document.createTreeWalker(document.body, 4);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const text = node.data.trim();
      if (text) node.data = node.data.replace(text,t(text));
    }
    for (const attr of ['title','aria-label','placeholder']) {
      for (const el of document.querySelectorAll('['+attr+']')) el.setAttribute(attr,t(el.getAttribute(attr)));
    }
    button.textContent = 'English';
    button.lang = 'en';
  }
  const url = new URL(window.location.href);
  if (url.searchParams.has('lang')) window.localStorage.setItem(storageKey,language);
  button.onclick = () => {
    if (!discard()) return;
    window.localStorage.setItem(storageKey,language === 'ko' ? 'en' : 'ko');
    if (window.location.search) window.location.replace(window.location.pathname + window.location.hash);
    else window.location.reload();
  };
}
