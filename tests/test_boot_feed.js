// The feed is requested while the page still loads, used once, and never served again as new data.
const fs = require('node:fs'), vm = require('node:vm'), assert = require('node:assert/strict');
const source = fs.readFileSync('web/auth.js', 'utf8');
const tick = (ms = 0) => new Promise(r => setTimeout(r, ms));

function page({signedIn = true, readyState = 'loading', status = 200, expires = 4102444800, hold = false, onData} = {}) {
  const calls = [], timers = [], held = [];
  // The feed answers for the account whose token asked, like the server does.
  const signIn = (token, mark) => { store.set('blinq_v4_session', JSON.stringify({provider: 'firebase', access_token: token, refresh_token: 'R', expires_at: 4102444800})); store.set('blinq_v4_session_epoch', mark); };
  const signOut = () => { store.delete('blinq_v4_session'); store.set('blinq_v4_session_epoch', 'out'); };
  const store = new Map(signedIn ? [['blinq_v4_session', JSON.stringify({provider: 'firebase', access_token: 'T', refresh_token: 'R', expires_at: expires})], ['blinq_v4_session_epoch', 'e']] : []);
  const storage = {getItem: k => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: k => store.delete(k)};
  const window = {addEventListener() {}};
  const context = {window, console, URL, URLSearchParams, AbortController, Date, Math, JSON, Promise, clearTimeout, setInterval, clearInterval,
    setTimeout: (fn, ms) => { if (ms === 15000) { timers.push(fn); return 0; } return setTimeout(fn, ms); },
    document: {readyState, addEventListener() {}}, location: {search: '', origin: 'https://x', hash: ''}, localStorage: storage, sessionStorage: storage, navigator: {}, performance,
    fetch: async (url, options = {}) => {
      calls.push(String(url));
      const token = options.headers?.['X-Blinq-Access-Token'];
      if (String(url).includes('securetoken')) return {ok: true, status: 200, headers: {get: () => ''}, json: async () => ({access_token: 'NEW', id_token: 'NEW', refresh_token: 'R2', expires_in: '3600', user_id: 'u'}), text: async () => ''};
      if (String(url).includes('/feed') && hold) await new Promise(r => held.push(r));
      const body = String(url).includes('/feed') ? {n: calls.length, upcoming: [], results: [], account: {id: token}, entitlements: {}} : {enabled: true, provider: 'firebase', project_id: 'p', server_ready: true};
      const code = String(url).includes('/feed') ? status : 200;
      return {ok: code < 400, status: code, headers: {get: () => ''}, json: async () => { onData?.(api); return body; }, text: async () => JSON.stringify(body)};
    }};
  context.globalThis = context;
  vm.createContext(context); vm.runInContext(source, context);
  const api = {auth: window.BlinqAuth, signIn, signOut, release: () => held.splice(0).forEach(r => r()), feeds: () => calls.filter(x => x.includes('/feed')).length, timers};
  return api;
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
  // Another account signs in, or the member signs out, while the early request runs: its data is never handed over.
  p = page({hold: true}); await tick(20); assert.equal(p.feeds(), 1);
  p.signIn('B', 'b'); p.release(); await tick(20);
  let next = p.auth.feed(); await tick(5); p.release();
  assert.equal((await next).account.id, 'B'); assert.equal(p.feeds(), 2, 'account switch reads its own data');

  p = page({hold: true}); await tick(20); p.signOut(); p.release(); await tick(20);
  await assert.rejects(p.auth.feed());
  p.signIn('C', 'c'); next = p.auth.feed(); await tick(5); p.release();
  assert.equal((await next).account.id, 'C');

  // The switch lands at the very end of the request, in every microtask between its last check and the hand-over.
  for (let steps = 0; steps < 14; steps++) {
    let switched = false;
    p = page({onData: async api => { if (switched) return; switched = true; for (let i = 0; i < steps; i++) await null; api.signIn('B', 'b'); }});
    await tick(20);
    assert.equal((await p.auth.feed()).account.id, 'B', `switch after ${steps} steps`);
  }
  // A switch after the request was stored.
  p = page(); await tick(20); p.signIn('B', 'b');
  assert.equal((await p.auth.feed()).account.id, 'B');

  // An expired session is refreshed first and the finished request belongs to the new token.
  p = page({expires: 1}); await tick(30);
  assert.equal(p.feeds(), 1); assert.equal((await p.auth.feed()).account.id, 'NEW'); assert.equal(p.feeds(), 1, 'refreshed start is used');
  console.log('PASS boot feed');
})();
