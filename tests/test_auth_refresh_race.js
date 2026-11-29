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
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => payload,
  };
}

function makeContext(localStorage, fetchImpl) {
  const context = {
    console,
    localStorage,
    sessionStorage: storage(),
    location: {origin: 'https://blinq.test', pathname: '/follow-the-data/', hash: ''},
    history: {replaceState() {}},
    URLSearchParams,
    AbortSignal: {timeout: () => undefined},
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
  let resolveRefresh;
  const sharedLocalStorage = storage();

  const commonFetch = async (url) => {
    if (url === '/api/v1/auth/config') {
      return response(200, {
        enabled: true,
        provider: 'firebase',
        project_id: 'blinq-182',
        auth_domain: 'blinq-182.firebaseapp.com',
      });
    }
    throw new Error(`Unexpected fetch: ${url}`);
  };

  const tabA = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('securetoken.googleapis.com/v1/token')) {
      return new Promise(resolve => { resolveRefresh = resolve; });
    }
    return commonFetch(url);
  });
  const tabB = makeContext(sharedLocalStorage, commonFetch);

  await tabA.BlinqAuth.init();
  await tabB.BlinqAuth.init();
  sharedLocalStorage.setItem('blinq_v4_session', JSON.stringify({
    provider: 'firebase',
    access_token: 'old-access',
    refresh_token: 'old-refresh',
    expires_at: 1,
  }));

  const pendingRestore = tabA.BlinqAuth.restore();
  await Promise.resolve();
  assert.strictEqual(typeof resolveRefresh, 'function');

  // Logout in a different tab must invalidate the already-running refresh in A.
  await tabB.BlinqAuth.signOut();
  resolveRefresh(response(200, {
    id_token: 'refreshed-access',
    refresh_token: 'refreshed-refresh',
    expires_in: '3600',
  }));

  assert.strictEqual(await pendingRestore, null);
  assert.strictEqual(sharedLocalStorage.getItem('blinq_v4_session'), null);
  console.log('auth cross-tab refresh/logout race: PASS');

  // A delayed sign-in must obey the same logout boundary as token refresh.
  let resolveSignIn;
  let lookupCalls = 0;
  const signingIn = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signInWithPassword')) {
      return new Promise(resolve => { resolveSignIn = resolve; });
    }
    if (String(url).includes('accounts:lookup')) {
      lookupCalls += 1;
      return response(200, {users: [{emailVerified: true}]});
    }
    return commonFetch(url);
  });
  await signingIn.BlinqAuth.init();
  const pendingSignIn = signingIn.BlinqAuth.signIn('member@example.com', 'password123');
  await Promise.resolve();
  await Promise.resolve();
  assert.strictEqual(typeof resolveSignIn, 'function');
  await tabB.BlinqAuth.signOut();
  resolveSignIn(response(200, {idToken:'late-login',refreshToken:'late-refresh',expiresIn:'3600'}));
  await assert.rejects(pendingSignIn, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(sharedLocalStorage.getItem('blinq_v4_session'), null,
    'a completed sign-in must not resurrect the session after another tab logged out');
  assert.strictEqual(lookupCalls, 0, 'a cancelled identity must not start verification side effects');

  // An older sign-in cannot overwrite a newer login in another tab.
  const otherLogin = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signInWithPassword'))
      return response(200, {idToken:'new-account',refreshToken:'new-refresh',expiresIn:'3600'});
    if (String(url).includes('accounts:lookup')) return response(200, {users:[{emailVerified:true}]});
    return commonFetch(url);
  });
  await otherLogin.BlinqAuth.init();
  const supersededSignIn = signingIn.BlinqAuth.signIn('old@example.com', 'password123');
  await Promise.resolve();
  await Promise.resolve();
  const newest = await otherLogin.BlinqAuth.signIn('new@example.com', 'password123');
  assert.strictEqual(newest.access_token, 'new-account');
  resolveSignIn(response(200, {idToken:'old-account',refreshToken:'old-refresh',expiresIn:'3600'}));
  await assert.rejects(supersededSignIn, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(JSON.parse(sharedLocalStorage.getItem('blinq_v4_session')).access_token, 'new-account');

  // Switching accounts during verification must not report the newer session
  // as the result of the old sign-in or continue syncing its pending profile.
  let resolveLookup;
  const verifyingLogin = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signInWithPassword'))
      return response(200, {idToken:'verifying-account',refreshToken:'verify-refresh',expiresIn:'3600'});
    if (String(url).includes('accounts:lookup')) return new Promise(resolve => { resolveLookup = resolve; });
    return commonFetch(url);
  });
  await verifyingLogin.BlinqAuth.init();
  const pendingVerification = verifyingLogin.BlinqAuth.signIn('old@example.com', 'password123');
  for (let step = 0; step < 10 && !resolveLookup; step += 1) await Promise.resolve();
  assert.strictEqual(typeof resolveLookup, 'function');
  await otherLogin.BlinqAuth.signIn('new@example.com', 'password123');
  resolveLookup(response(200, {users:[{emailVerified:true}]}));
  await assert.rejects(pendingVerification, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(JSON.parse(sharedLocalStorage.getItem('blinq_v4_session')).access_token, 'new-account');

  // A logout while the initial config probe is pending also cancels login;
  // the identity boundary starts when the action is requested, not at fetch.
  let resolveConfig;
  let lateFirebaseCalls = 0;
  const coldLogin = makeContext(sharedLocalStorage, async (url) => {
    if (url === '/api/v1/auth/config') return new Promise(resolve => { resolveConfig = resolve; });
    if (String(url).includes('accounts:signInWithPassword')) {
      lateFirebaseCalls += 1;
      return response(200, {idToken:'cold-login',refreshToken:'cold-refresh',expiresIn:'3600'});
    }
    if (String(url).includes('accounts:lookup')) return response(200, {users:[{emailVerified:true}]});
    throw new Error('Unexpected fetch: ' + url);
  });
  const pendingColdLogin = coldLogin.BlinqAuth.signIn('old@example.com', 'password123');
  await Promise.resolve();
  assert.strictEqual(typeof resolveConfig, 'function');
  await tabB.BlinqAuth.signOut();
  resolveConfig(response(200, {enabled:true,provider:'firebase',project_id:'blinq-182'}));
  await assert.rejects(pendingColdLogin, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(lateFirebaseCalls, 0, 'cancelled login must not continue after config becomes available');
  assert.strictEqual(sharedLocalStorage.getItem('blinq_v4_session'), null);
  console.log('auth cross-tab sign-in/logout/account-switch races: PASS');

  // A signup response may create an account remotely, but must never replace
  // the newer local identity selected while that response was pending.
  let resolveSignup;
  let signupFollowups = 0;
  const registering = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signUp')) return new Promise(resolve => { resolveSignup = resolve; });
    if (url === '/api/v1/auth/profile' || url === '/api/v1/auth/email') {
      signupFollowups += 1;
      return response(200, {ok:true});
    }
    return commonFetch(url);
  });
  await registering.BlinqAuth.init();
  const pendingSignup = registering.BlinqAuth.signUp('signup@example.com', 'password123', '@old_signup');
  await Promise.resolve();
  await Promise.resolve();
  assert.strictEqual(typeof resolveSignup, 'function');
  await otherLogin.BlinqAuth.signIn('new@example.com', 'password123');
  resolveSignup(response(200, {idToken:'signup-token',refreshToken:'signup-refresh',expiresIn:'3600'}));
  await assert.rejects(pendingSignup, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(JSON.parse(sharedLocalStorage.getItem('blinq_v4_session')).access_token, 'new-account');
  assert.strictEqual(signupFollowups, 0, 'superseded signup must not write profiles or send email');

  // Successful email delivery must clear only its own unverified session.
  let resolveSignupEmail;
  const mailingSignup = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signUp'))
      return response(200, {idToken:'mailing-signup',refreshToken:'mailing-refresh',expiresIn:'3600'});
    if (url === '/api/v1/auth/email') return new Promise(resolve => { resolveSignupEmail = resolve; });
    return commonFetch(url);
  });
  await mailingSignup.BlinqAuth.init();
  const pendingSignupEmail = mailingSignup.BlinqAuth.signUp('mailing@example.com', 'password123', '');
  for (let step = 0; step < 15 && !resolveSignupEmail; step += 1) await Promise.resolve();
  assert.strictEqual(typeof resolveSignupEmail, 'function');
  await otherLogin.BlinqAuth.signIn('new@example.com', 'password123');
  resolveSignupEmail(response(200, {ok:true}));
  await assert.rejects(pendingSignupEmail, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(JSON.parse(sharedLocalStorage.getItem('blinq_v4_session')).access_token, 'new-account',
    'late signup email cleanup must not sign out a newer account');

  // Logout during profile persistence prevents later email side effects, and
  // completion of that older write cannot remove a newer recovery profile.
  let resolveSignupProfile;
  let profileSignupEmails = 0;
  const profiledSignup = makeContext(sharedLocalStorage, async (url) => {
    if (String(url).includes('accounts:signUp'))
      return response(200, {idToken:'profile-signup',refreshToken:'profile-refresh',expiresIn:'3600'});
    if (url === '/api/v1/auth/profile') return new Promise(resolve => { resolveSignupProfile = resolve; });
    if (url === '/api/v1/auth/email') { profileSignupEmails += 1; return response(200, {ok:true}); }
    return commonFetch(url);
  });
  await profiledSignup.BlinqAuth.init();
  const pendingSignupProfile = profiledSignup.BlinqAuth.signUp('profile@example.com', 'password123', '@old_profile');
  for (let step = 0; step < 15 && !resolveSignupProfile; step += 1) await Promise.resolve();
  assert.strictEqual(typeof resolveSignupProfile, 'function');
  await tabB.BlinqAuth.signOut();
  const newerProfile = JSON.stringify({email:'profile@example.com',payload:{telegram_nick:'@new_profile'},created_at:12345});
  sharedLocalStorage.setItem('blinq_v4_pending_registration_profile', newerProfile);
  resolveSignupProfile(response(200, {ok:true}));
  await assert.rejects(pendingSignupProfile, error => error.code === 'AUTH_SESSION_CHANGED');
  assert.strictEqual(sharedLocalStorage.getItem('blinq_v4_session'), null);
  assert.strictEqual(sharedLocalStorage.getItem('blinq_v4_pending_registration_profile'), newerProfile);
  assert.strictEqual(profileSignupEmails, 0);
  console.log('auth cross-tab signup identity/profile/email races: PASS');
})().catch(error => {
  console.error(error);
  process.exit(1);
});
