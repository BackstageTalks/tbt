(() => {
  'use strict';
  const supported = ['de', 'pl', 'hu'];
  const params = new URLSearchParams(location.search);
  let lang = params.get('lang');
  try {
    if (['sk', 'cz', 'en', ...supported].includes(lang)) localStorage.setItem('blinq_public_language', lang);
    if (!lang && location.pathname !== '/' && !location.pathname.endsWith('/index.html')) lang = localStorage.getItem('blinq_public_language');
    if (!lang && location.pathname.startsWith('/auth/action')) lang = localStorage.getItem('blinq_public_language');
  } catch {}
  if (!supported.includes(lang)) return;
  document.documentElement.lang = lang;
  const skip = 'script,style,textarea,input,[contenteditable="true"],[translate="no"],.reference-wordmark,.admin-route,.admin-canvas,.admin-inspector,.admin-toolbar,.admin-tabbar';
  const attrs = ['aria-label', 'placeholder', 'title', 'alt'];
  const counted = {
    de: ['Prognosen', 'veröffentlicht', 'ausgewertet'],
    pl: ['prognoz', 'opublikowanych', 'rozliczonych'],
    hu: ['előrejelzés', 'közzétéve', 'kiértékelve']
  };
  // Use the same deploy key as the stamping script's static asset URLs.
  // The catalogs are fetched at runtime and aren't referenced in the HTML.
  const deployment = document.querySelector('meta[name="blinq-deployment-sha"]')?.content || '';
  const deployQuery = /^[0-9a-f]{40}$/.test(deployment) ? '?deploy=' + deployment.slice(0, 12) : '';
  fetch('/locales/' + lang + '.json' + deployQuery).then(response => {
    if (!response.ok) throw new Error('Language catalog unavailable');
    return response.json();
  }).then(catalog => {
    function translate(raw) {
      const key = raw.trim();
      if (!key) return raw;
      let value = Object.hasOwn(catalog, key) ? catalog[key] : null;
      if (!value) {
        const match = /^(\d+) (picks|published|settled)$/.exec(key);
        if (match) value = match[1] + ' ' + counted[lang][['picks','published','settled'].indexOf(match[2])];
      }
      return value ? raw.replace(key, () => value) : raw;
    }
    window.blinqPublicText = translate;
    if (location.pathname.startsWith('/auth/action')) {
      const duplicate = document.getElementById('copyEn');
      if (duplicate) duplicate.hidden = true;
      const home = document.getElementById('home');
      if (home) home.href = '/?lang=' + lang;
    }
    function visit(node) {
      const el = node.nodeType === Node.TEXT_NODE ? node.parentElement : node;
      if (!el || el.nodeType !== Node.ELEMENT_NODE || el.closest(skip)) return;
      if (node.nodeType === Node.TEXT_NODE) {
        const value = translate(node.data);
        if (value !== node.data) {
          if (el.tagName === 'OPTION' && !el.hasAttribute('value')) el.value = el.value;
          node.data = value;
        }
        return;
      }
      for (const attr of attrs) {
        const raw = el.getAttribute(attr);
        if (raw) {
          const value = translate(raw);
          if (value !== raw) el.setAttribute(attr, value);
        }
      }
      for (const child of el.childNodes) visit(child);
    }
    const observer = new MutationObserver(records => {
      observer.disconnect();
      try {
        for (const record of records) {
          if (record.type === 'childList') record.addedNodes.forEach(visit);
          else visit(record.target);
        }
      } finally { observe(); }
    });
    function observe() {
      observer.observe(document.documentElement, {subtree:true, childList:true, characterData:true, attributes:true, attributeFilter:attrs});
    }
    visit(document.documentElement);
    observe();
  }).catch(error => console.warn('BlinQ translation:', error.message));
})();
