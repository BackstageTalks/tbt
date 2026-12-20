'use strict';

const fs = require('fs');
const vm = require('vm');
const assert = require('assert');

function storage() {
  const values = new Map();
  return {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key),
  };
}

function response(status, payload) {
  return {ok: status >= 200 && status < 300, status, json: async () => payload};
}

(async () => {
  const calls = [];
  const context = {
    console,
    localStorage: storage(),
    sessionStorage: storage(),
    location: {origin: 'https://blinq.test', pathname: '/follow-the-data/', hash: ''},
    history: {replaceState() {}},
    URLSearchParams,
    AbortSignal: {timeout: () => undefined},
    Math,
    Date,
    setTimeout,
    clearTimeout,
    AbortController,
    fetch: async (url, options = {}) => {
      calls.push({url: String(url), options});
      if (url === '/api/v1/auth/config') {
        return response(200, {
          enabled: true,
          provider: 'firebase',
          project_id: 'blinq-182',
          auth_domain: 'blinq-182.firebaseapp.com',
        });
      }
      if (String(url).includes('identitytoolkit.googleapis.com/v1/accounts:signInWithPassword')) {
        return response(200, {idToken: 'firebase-id-token', refreshToken: 'firebase-refresh', expiresIn: '3600'});
      }
      if (String(url).includes('identitytoolkit.googleapis.com/v1/accounts:lookup')) {
        return response(200, {users: [{email: 'member@example.com', emailVerified: true}]});
      }
      if (String(url).startsWith('/api/v1/feed?')) {
        assert.strictEqual(options.headers['X-Blinq-Access-Token'], 'firebase-id-token');
        assert(String(url).includes('blinq_feed_view=bootstrap'));
        assert(String(url).includes('blinq_feed_gzip=1'));
        return response(200, {
          account: {id: 'u1'},entitlements: {results:true},upcoming:[],results:[]
        });
      }
      throw new Error(`Unexpected fetch: ${url}`);
    },
  };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('web/auth.js', 'utf8'), context, {filename: 'web/auth.js'});

  await context.BlinqAuth.init();
  await context.BlinqAuth.signIn('member@example.com', 'password123');
  await context.BlinqAuth.feed();

  assert(calls.some(call => call.url.includes('accounts:signInWithPassword')));
  assert(calls.some(call => call.url.includes('accounts:lookup')));
  const order = calls.map(call => call.url);
  const feedCalls = order.filter(url => url.startsWith('/api/v1/feed?'));
  assert.strictEqual(feedCalls.length, 1, 'sign-in and the workspace must share one feed request');
  assert(order.findIndex(url => url.startsWith('/api/v1/feed?')) >
    order.findIndex(url => url.includes('accounts:signInWithPassword')), 'no feed before identity');
  await context.BlinqAuth.feed();
  assert.strictEqual(calls.filter(call => call.url.startsWith('/api/v1/feed?')).length, 2, 'a later refresh must be fresh');
  assert(!calls.some(call => call.url.includes('supabase.co')));
  const stored = JSON.parse(context.localStorage.getItem('blinq_v4_session'));
  assert.strictEqual(stored.provider, 'firebase');
  assert.strictEqual(stored.access_token, 'firebase-id-token');
  console.log('firebase web sign-in/feed flow: PASS');
})().catch(error => {
  console.error(error);
  process.exit(1);
});
