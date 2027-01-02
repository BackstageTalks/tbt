'use strict';

self.addEventListener('push', event => {
  let data = {};
  try { data = event.data ? event.data.json() : {}; } catch { data = {}; }
  const title = String(data.title || 'BlinQ');
  const body = String(data.body ?? 'Nová BlinQ informácia.');
  const url = String(data.url || '/#predictions');
  const type = String(data.type || 'info');
  if (type === 'match_reminder' || type === 'match_reminder_test' || type === 'ace_added') {
    const expires = Date.parse(data.expires_at || '');
    if (!Number.isFinite(expires) || expires <= Date.now()) return;
  }
  const item = {title, body, url, type, tag: String(data.tag || `blinq-${type}`), expires_at: data.expires_at || ''};
  if (!onAndroid()) return event.waitUntil(showPush(item));
  // One at a time, so that two pushes in the same moment both end up in the bundle.
  pushQueue = pushQueue.catch(() => {}).then(() => showPush(item));
  event.waitUntil(pushQueue);
});

let pushQueue = Promise.resolve();
const BUNDLE_TAG = 'blinq-bundle';
const onAndroid = () => /\bAndroid\b/.test(self.navigator?.userAgent || '');

// Android swaps the icon of two or more notifications for generic squares, so there they become one.
async function showPush(item) {
  const options = {
    body: item.body,
    icon: '/assets/BlinQ-app-icon-192.webp?v=iq-round-1',
    // Android keeps only the shape of the badge: white on transparent, never a filled icon.
    badge: '/assets/blinq-badge-192.png?v=3',
    tag: item.tag,
    renotify: item.type === 'live_watch' || item.type === 'alert',
    data: {url: item.url, type: item.type, items: [item]},
  };
  let open = [];
  if (onAndroid()) {
    try { open = await self.registration.getNotifications(); } catch { open = []; }
  }
  const earlier = open.flatMap(old => old.data?.items ||
    [{title: old.title, body: old.body, url: old.data?.url, type: old.data?.type, tag: old.tag}])
    .filter(old => old.tag !== item.tag && !(Date.parse(old.expires_at || '') <= Date.now()));
  if (!earlier.length) {
    await self.registration.showNotification(item.title, options);
    open.filter(old => old.tag !== item.tag).forEach(old => old.close());
    return;
  }
  const items = [item, ...earlier];
  // A heading all of them share is said once; otherwise each line carries its own.
  const shared = items.every(row => row.title === item.title);
  await self.registration.showNotification(shared ? item.title : 'BlinQ', {
    ...options,
    body: items.slice(0, 6).map(row => shared ? row.body : [row.title, row.body].filter(Boolean).join(' ')).join('\n'),
    tag: BUNDLE_TAG,
    renotify: true,
    data: {url: items.every(row => row.url === item.url) ? item.url : '/#predictions', type: item.type, items},
  });
  open.filter(old => old.tag !== BUNDLE_TAG).forEach(old => old.close());
}

// Push payload URLs are not trusted navigation destinations.
function safeNotificationTarget(value) {
  const fallback = new URL('/#predictions', self.location.origin).href;
  try {
    const target = new URL(String(value || '/#predictions'), self.location.origin);
    if (target.origin !== self.location.origin ||
        (target.protocol !== 'https:' && target.protocol !== 'http:') ||
        target.username || target.password) return fallback;
    return target.href;
  } catch {
    return fallback;
  }
}

self.addEventListener('notificationclick', event => {
  event.notification.close();
  const target = safeNotificationTarget(event.notification?.data?.url);
  event.waitUntil((async () => {
    const windows = await clients.matchAll({type: 'window', includeUncontrolled: true});
    for (const client of windows) {
      if ('focus' in client) {
        try { await client.navigate(target); } catch {}
        return client.focus();
      }
    }
    return clients.openWindow ? clients.openWindow(target) : undefined;
  })());
});

const offlineCopy = {
  sk: ['Si offline', 'Skúsiť znova'],
  cz: ['Jsi offline', 'Zkusit znovu'],
  en: ['You’re offline', 'Try again'],
  de: ['Du bist offline', 'Erneut versuchen'],
  pl: ['Jesteś offline', 'Spróbuj ponownie'],
  hu: ['Nincs internetkapcsolat', 'Újrapróbálkozás']
};

self.addEventListener('fetch', event => {
  const request = event.request;
  if (request.mode !== 'navigate' || request.method !== 'GET' || request.destination !== 'document') return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin || /^\/api(?:\/|$)/.test(url.pathname)) return;

  // Preserve HTTP errors and redirects. Only a transport failure needs a fallback.
  event.respondWith(fetch(request).catch(() => {
    const lang = url.searchParams.get('lang')?.toLowerCase();
    const code = Object.hasOwn(offlineCopy, lang) ? lang : 'sk';
    const [title, retry] = offlineCopy[code];
    return new Response(`<!doctype html>
<html lang="${code === 'cz' ? 'cs' : code}"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>BlinQ · ${title}</title>
<style>
body{margin:0;display:grid;place-items:center;min-height:100vh;background:#031314;color:#eef8f4;font:16px system-ui;text-align:center}
main{padding:2rem;border:1px solid #185440;border-radius:16px;background:#051e1b}
strong{color:#5bf4b4}h1{font-size:1.5rem}
button{padding:.8rem 1.4rem;background:#5bf4b4;color:#031314;border:0;border-radius:10px;font:inherit;cursor:pointer}
</style>
<main><strong>BlinQ</strong><h1>${title}</h1><button onclick="location.reload()">${retry}</button></main></html>`,
      {status: 503, headers: {'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store'}});
  }));
});
