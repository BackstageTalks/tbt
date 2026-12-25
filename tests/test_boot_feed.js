// The feed is requested while the page still loads, used once, and never served again as new data.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('web/auth.js', 'utf8');
const tick = (ms = 0) => new Promise(r => setTimeout(r, ms));

function page({signedIn = true, readyState = 'loading', status = 200} = {}) {
  const calls = [], timers = [];
  const store = new Map(signedIn ? [['blinq_v4_session', JSON.stringify({provider: 'firebase', access_token: 'T', refresh_token: 'R', expires_at: 4102444800})], ['blinq_v4_session_epoch', 'e']] : []);
  const storage = {getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k)};
  const window = {addEventListener() {}};
  const context = {window, console, URL, URLSearchParams, AbortController, Date, Math, JSON, Promise, clearTimeout, setInterval, clearInterval,
    setTimeout: (fn, ms) => { if (ms === 15000) { timers.push(fn); return 0; } return setTimeout(fn, ms); },
    document: {readyState, addEventListener() {}}, location: {search: '', origin: 'https://x', hash: ''}, localStorage: storage, sessionStorage: storage, navigator: {}, performance,
    fetch: async url => {
      calls.push(String(url));
      const body = String(url).includes('/feed') ? {n: calls.length, upcoming: [], results: [], account: {}, entitlements: {}} : {enabled: true, provider: 'firebase', project_id: 'p', server_ready: true};
      const code = String(url).includes('/feed') ? status : 200;
      return {ok: code < 400, status: code, headers: {get: () => ''}, json: async () => body, text: async () => JSON.stringify(body)};
    }};
  context.globalThis = context;
  vm.createContext(context); vm.runInContext(source, context);
  return {auth: window.BlinqAuth, feeds: () => calls.filter(x => x.includes('/feed')).length, timers};
}

(async () => {
  let p = page();
  const joined = p.auth.feed(); await joined; await tick(5);
  assert.equal(p.feeds(), 1, 'the app joins the running request');
  await p.auth.feed();
  assert.equal(p.feeds(), 2, 'a refresh after a joined start reads new data');

  p = page(); await tick(20);
  assert.equal(p.feeds(), 1);
  await p.auth.feed(); assert.equal(p.feeds(), 1, 'a finished request is taken over');
  await p.auth.feed(); assert.equal(p.feeds(), 2, 'only once');

  p = page(); await tick(20); p.timers.forEach(fn => fn());
  await p.auth.feed(); assert.equal(p.feeds(), 2, 'an unused start does not survive');

  p = page({signedIn: false}); await tick(20); assert.equal(p.feeds(), 0, 'no session, no request');
  p = page({readyState: 'complete'}); await tick(20); assert.equal(p.feeds(), 0, 'only during page load');

  p = page({status: 403}); await tick(20); const before = p.feeds();
  await assert.rejects(p.auth.feed()); assert.equal(p.feeds(), before + 1, 'after a failure the app asks itself');
  console.log('PASS boot feed');
})();
