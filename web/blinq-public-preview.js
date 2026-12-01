'use strict';

(async () => {
  const get = id => document.getElementById(id);
  const auth = get('authDialog');
  const dialog = get('publicPreviewDialog');
  const openButton = get('publicPreviewOpen');
  if (!auth || !dialog?.showModal || !openButton) return;

  // Default is null. Do not fetch a catalog or expose any CTA until an archive
  // example and its two anonymous/public receipts have been approved.
  const textFields = {match: 140, selection: 150, explanation: 360};
  function instant(value) {
    if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/.test(value)) return NaN;
    const time = Date.parse(value);
    return Number.isFinite(time) && new Date(time).toISOString() === value.replace('Z', '.000Z') ? time : NaN;
  }
  function publicReceipt(value) {
    if (typeof value !== 'string' || value.length > 240) return null;
    const url = new URL(value);
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash
        || url.port || !url.hostname.includes('.') || !url.pathname.match(/\/[^/]/)) return null;
    if (url.hostname === 't.me' && !/^\/(?:s\/)?[A-Za-z][A-Za-z0-9_]{3,}\/\d+$/.test(url.pathname)) return null;
    if (url.hostname === 'github.com' && !/^\/BackstageTalks\/tbt\//i.test(url.pathname)) return null;
    return url.href;
  }
  let sample, publication, settlement;
  try {
    sample = JSON.parse(get('publicPreviewFixture').textContent);
    if (!sample || sample.schema !== 1 || sample.visibility !== 'reviewed-public-history'
        || !['won', 'lost', 'void'].includes(sample.result)
        || Object.entries(textFields).some(([key, max]) =>
          typeof sample[key] !== 'string' || !sample[key].trim() || sample[key].length > max)) return;
    const times = ['issuedAt', 'scheduledAt', 'settledAt'].map(key => instant(sample[key]));
    if (!(times[0] < times[1] && times[1] <= times[2] && times[2] < Date.now() - 48 * 3600000)) return;
    publication = publicReceipt(sample.publicationUrl);
    settlement = publicReceipt(sample.settlementUrl);
    if (!publication || !settlement || publication === settlement) return;
  } catch {
    return;
  }

  let catalog;
  try {
    const response = await fetch('/locales/public-result-preview.json?v=1');
    if (!response.ok) return;
    catalog = await response.json();
  } catch {
    return;
  }
  const time = get('publicPreviewDate');
  time.dateTime = sample.scheduledAt;
  get('publicPreviewMatch').textContent = sample.match;
  get('publicPreviewSelection').textContent = sample.selection;
  get('publicPreviewExplanation').textContent = sample.explanation;
  get('publicPreviewPublication').href = publication;
  get('publicPreviewSettlement').href = settlement;
  function localize() {
    const lang = document.documentElement.lang.split('-')[0];
    const locale = Object.hasOwn(catalog, lang) ? lang : 'sk';
    const copy = catalog[locale];
    const nodes = [openButton, ...dialog.querySelectorAll('[data-preview-copy]')];
    if (!copy || !copy[sample.result] || nodes.some(node => !copy[node.dataset.previewCopy])) {
      openButton.hidden = true;
      return;
    }
    for (const node of nodes) node.textContent = copy[node.dataset.previewCopy];
    time.textContent = new Intl.DateTimeFormat(locale, {dateStyle: 'long', timeZone: 'Europe/Bratislava'})
      .format(new Date(time.dateTime));
    get('publicPreviewResult').textContent = copy[sample.result];
    openButton.hidden = false;
  }
  openButton.addEventListener('click', () => {
    if (auth.open && auth.dataset.mode === 'login' && !dialog.open) dialog.showModal();
  });
  auth.addEventListener('close', () => {
    if (dialog.open) dialog.close();
  });
  dialog.addEventListener('close', () => {
    if (auth.open && auth.dataset.mode === 'login') openButton.focus();
  });
  let onBackdrop = false;
  function outsideCard(event) {
    const rect = dialog.getBoundingClientRect();
    return event.target === dialog && (event.clientX < rect.left || event.clientX > rect.right
      || event.clientY < rect.top || event.clientY > rect.bottom);
  }
  dialog.addEventListener('pointerdown', event => { onBackdrop = outsideCard(event); });
  dialog.addEventListener('click', event => {
    if (onBackdrop && outsideCard(event)) dialog.close();
    onBackdrop = false;
  });
  localize();
  new MutationObserver(localize).observe(document.documentElement, {attributeFilter: ['lang']});
})();
