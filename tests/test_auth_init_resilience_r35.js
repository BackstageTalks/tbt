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
function createContext(fetchImpl) {
  const context = {
    console,
    localStorage: storage(),
    sessionStorage: storage(),
    location: {origin: 'https://blinq.test', pathname: '/', hash: ''},
    history: {replaceState() {}},
    URLSearchParams,
    AbortSignal: {timeout: () => undefined},
    setTimeout: fn => { fn(); return 1; },
    Math,
    Date,
    fetch: fetchImpl,
  };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('web/auth.js', 'utf8'), context, {filename: 'web/auth.js'});
  return context;
}

(async () => {
  // 1) A transient auth-config 5xx degrades after one bounded probe; signIn is self-initializing.
  {
    let configCalls = 0;
    let firebaseCalls = 0;
    const context = createContext(async (url) => {
      const target = String(url);
      if (url === '/api/v1/auth/config') {
        configCalls += 1;
        if (configCalls === 1) return response(503, {error: 'temporary_backend_startup'});
        return response(200, {enabled: true, provider: 'firebase', project_id: 'blinq-182', server_ready: true});
      }
      if (target.includes('accounts:signInWithPassword')) {
        firebaseCalls += 1;
        return response(200, {idToken: 'token-a', refreshToken: 'refresh-a', expiresIn: '3600'});
      }
      if (target.includes('accounts:lookup')) return response(200, {users: [{emailVerified: true}]});
      throw new Error(`Unexpected fetch: ${target}`);
    });
    await context.BlinqAuth.signIn('member@example.com', 'password123');
    assert.strictEqual(configCalls, 1, 'transient config failure must not create a second boot delay');
    assert.strictEqual(firebaseCalls, 1, 'sign-in must continue after one bounded probe');
    assert.strictEqual(context.BlinqAuth.status().degraded, true);
  }

  // 2) If Azure Functions/config is temporarily unreachable, Firebase client
  // sign-in remains available from the trusted compile-time public config.
  {
    let configCalls = 0;
    let firebaseCalls = 0;
    const context = createContext(async (url) => {
      const target = String(url);
      if (url === '/api/v1/auth/config') {
        configCalls += 1;
        throw new Error('network down');
      }
      if (target.includes('accounts:signInWithPassword')) {
        firebaseCalls += 1;
        return response(200, {idToken: 'token-b', refreshToken: 'refresh-b', expiresIn: '3600'});
      }
      if (target.includes('accounts:lookup')) return response(200, {users: [{emailVerified: true}]});
      throw new Error(`Unexpected fetch: ${target}`);
    });
    await context.BlinqAuth.signIn('member@example.com', 'password123');
    assert.strictEqual(configCalls, 1, 'unreachable config endpoint must fall back after one bounded probe');
    assert.strictEqual(firebaseCalls, 1, 'Firebase client login must not be disabled by Azure cold start');
    assert.strictEqual(context.BlinqAuth.status().degraded, true);
    assert.strictEqual(context.BlinqAuth.status().enabled, true);
  }

  // 3) Permanent Firebase server misconfiguration must fail closed and must not
  // fall back to client-only readiness.
  {
    let firebaseCalls = 0;
    const context = createContext(async (url) => {
      const target = String(url);
      if (url === '/api/v1/auth/config') {
        return response(503, {enabled: false, provider: 'firebase', server_ready: false, error: 'firebase_server_config_invalid'});
      }
      if (target.includes('identitytoolkit.googleapis.com')) firebaseCalls += 1;
      throw new Error(`Unexpected fetch: ${target}`);
    });
    let error = null;
    try { await context.BlinqAuth.signIn('member@example.com', 'password123'); }
    catch (exc) { error = exc; }
    assert(error, 'permanent server configuration error must reject sign-in');
    assert.strictEqual(String(error.code).toLowerCase(), 'firebase_server_config_invalid');
    assert.strictEqual(firebaseCalls, 0, 'permanent server configuration error must fail before Firebase client login');
  }

  // 4) A transient authenticated feed timeout is retried once, retaining the
  // Firebase session and its authorization header.
  {
    let feedCalls = 0;
    const context = createContext(async (url, options = {}) => {
      const target = String(url);
      if (url === '/api/v1/auth/config')
        return response(200, {enabled: true, provider: 'firebase', project_id: 'blinq-182', server_ready: true});
      if (target.includes('accounts:signInWithPassword'))
        return response(200, {idToken: 'token-feed', refreshToken: 'refresh-feed', expiresIn: '3600'});
      if (target.includes('accounts:lookup'))
        return response(200, {users: [{emailVerified: true}]});
      if (String(url).includes('/api/v1/feed?') && String(url).includes('blinq_feed_gzip=1')) {
        feedCalls += 1;
        assert.strictEqual(options.headers['X-Blinq-Access-Token'], 'token-feed');
        if (feedCalls === 1) {
          const error = new Error('gateway timed out');
          error.name = 'TimeoutError';
          throw error;
        }
        return response(200, {account: {id: 'member-id'}, entitlements: {results: true}, upcoming: [], results: []});
      }
      throw new Error('Unexpected fetch: ' + target);
    });
    await context.BlinqAuth.signIn('member@example.com', 'password123');
    const data = await context.BlinqAuth.feed();
    assert.strictEqual(data.account.id, 'member-id');
    assert.strictEqual(feedCalls, 2, 'a transient feed timeout must get one bounded retry');
    assert(await context.BlinqAuth.restore(), 'transient failure must preserve session');
  }

  // 5) Authorization errors must fail closed without retrying the protected API.
  {
    let feedCalls = 0;
    const context = createContext(async (url) => {
      const target = String(url);
      if (url === '/api/v1/auth/config')
        return response(200, {enabled: true, provider: 'firebase', project_id: 'blinq-182', server_ready: true});
      if (target.includes('accounts:signInWithPassword'))
        return response(200, {idToken: 'token-rejected', refreshToken: 'refresh-rejected', expiresIn: '3600'});
      if (target.includes('accounts:lookup'))
        return response(200, {users: [{emailVerified: true}]});
      if (String(url).includes('/api/v1/feed?') && String(url).includes('blinq_feed_gzip=1')) { feedCalls += 1; return response(401, {error: 'unauthorized'}); }
      throw new Error('Unexpected fetch: ' + target);
    });
    await context.BlinqAuth.signIn('member@example.com', 'password123');
    await assert.rejects(context.BlinqAuth.feed(), error => error.status === 401);
    assert.strictEqual(feedCalls, 1, '401 must not be retried');
  }

  // 6) Mobile browsers without AbortSignal.timeout still abort slow config
  // requests. The fallback must keep the existing Firebase/server policy.
  {
    let attemptedWithSignal = false;
    const context = createContext(async (url, options) => {
      assert.strictEqual(url, '/api/v1/auth/config');
      attemptedWithSignal = Boolean(options.signal?.aborted);
      const error = new Error('aborted');
      error.name = 'AbortError';
      throw error;
    });
    context.AbortController = class {
      constructor() { this.signal = {aborted: false}; }
      abort() { this.signal.aborted = true; }
    };
    context.clearTimeout = () => {};
    const cfg = await context.BlinqAuth.init();
    assert.strictEqual(attemptedWithSignal, true, 'fallback must abort on deadline');
    assert.strictEqual(cfg.degraded, true, 'only transient config outage may degrade');
  }

  // 7) A successful HTTP status with an invalid response body is not a
  // successful recovery-email request. Never show success from a decoded {}.
  {
    const context = createContext(async (url) => {
      if (url === '/api/v1/auth/config')
        return response(200, {enabled:true,provider:'firebase',project_id:'blinq-182'});
      assert.strictEqual(url, '/api/v1/auth/email');
      return {ok:true,status:200,json:async()=>{throw new SyntaxError('Invalid JSON');}};
    });
    await context.BlinqAuth.init();
    await assert.rejects(context.BlinqAuth.reset('member@example.com'),
      error => error.code === 'AUTH_DECODE_ERROR' && error.status === 200);
  }

  // 8) Older mobile browsers need the abort timer until the response body
  // finishes, not just until response headers arrive.
  {
    const timers = new Map();
    let nextTimer = 0, bodyDeadlineActive = false;
    const context = createContext(async (url, options) => {
      if (url === '/api/v1/auth/config')
        return response(200, {enabled:true,provider:'firebase',project_id:'blinq-182'});
      assert.strictEqual(url, '/api/v1/auth/email');
      return {ok:true,status:200,json:async()=>{
        bodyDeadlineActive = timers.size === 1;
        for (const callback of timers.values()) callback();
        const error = new Error('body interrupted');
        error.name = options.signal.aborted ? 'AbortError' : 'SyntaxError';
        throw error;
      }};
    });
    context.AbortController = AbortController;
    context.setTimeout = callback => { const id = ++nextTimer; timers.set(id, callback); return id; };
    context.clearTimeout = id => timers.delete(id);
    await context.BlinqAuth.init();
    await assert.rejects(context.BlinqAuth.reset('member@example.com'),
      error => error.code === 'AUTH_TIMEOUT' && error.status === 0);
    assert.strictEqual(bodyDeadlineActive, true, 'response parsing must remain inside the mobile deadline');
    assert.strictEqual(timers.size, 0, 'the deadline timer must be released after failure');
  }

  // 9) Malformed HTTP error bodies must keep their real status, including 429.
  {
    const context = createContext(async (url) => {
      if (url === '/api/v1/auth/config')
        return response(200, {enabled:true,provider:'firebase',project_id:'blinq-182'});
      return {ok:false,status:429,json:async()=>{throw new SyntaxError('HTML error page');}};
    });
    await context.BlinqAuth.init();
    await assert.rejects(context.BlinqAuth.reset('member@example.com'), error => error.status === 429);
  }

  console.log('auth init resilience r35: PASS');
})().catch(error => {
  console.error(error);
  process.exit(1);
});
