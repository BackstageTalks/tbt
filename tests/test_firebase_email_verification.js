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
  let verified = false;
  let verificationDeliveryFails = false;
  let profileStorageFails = false;
  const context = {
    console,
    localStorage: storage(),
    sessionStorage: storage(),
    location: {origin: 'https://blinq.test', pathname: '/', hash: ''},
    history: {replaceState() {}},
    URLSearchParams,
    AbortSignal: {timeout: () => undefined},
    Math,
    Date,
    fetch: async (url, options = {}) => {
      const target = String(url);
      let body = {};
      try { body = JSON.parse(options.body || '{}'); } catch {}
      calls.push({url: target, options, body});
      if (url === '/api/v1/auth/config') return response(200, {enabled:true,provider:'firebase',project_id:'blinq-182'});
      if (target.includes('accounts:signUp')) return response(200, {idToken:'signup-token',refreshToken:'signup-refresh',expiresIn:'3600'});
      if (target.includes('accounts:update')) return response(200, {idToken:'signup-token'});
      if (url === '/api/v1/auth/profile') return profileStorageFails
        ? response(503, {error:'profile_storage_unavailable'})
        : response(200, {telegram_nick:'@member_test'});
      if (url === '/api/v1/auth/email') {
        if (body.type === 'verify' && verificationDeliveryFails) {
          return response(503, {error:'email_delivery_unavailable'});
        }
        return response(200, {ok:true,accepted:true});
      }
      if (target.includes('accounts:signInWithPassword')) return response(200, {idToken:'login-token',refreshToken:'login-refresh',expiresIn:'3600'});
      if (target.includes('accounts:lookup')) return response(200, {users:[{email:'member@example.com',emailVerified:verified}]});
      throw new Error(`Unexpected fetch: ${target}`);
    },
  };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('web/auth.js', 'utf8'), context, {filename:'web/auth.js'});

  await context.BlinqAuth.init();
  const signup = await context.BlinqAuth.signUp('member@example.com', 'password123', '@member_test');
  assert.strictEqual(signup.verification_required, true);
  const profileSave = calls.find(call => call.url === '/api/v1/auth/profile');
  assert(profileSave, 'signup must save the Telegram nickname');
  assert.strictEqual(profileSave.body.telegram_nick, '@member_test');
  const verifyMail = calls.find(call => call.url === '/api/v1/auth/email' && call.body.type === 'verify');
  assert(verifyMail, 'signup must request a BlinQ-branded Firebase verification mail');
  assert.strictEqual(verifyMail.options.headers['X-Blinq-Access-Token'], 'signup-token');
  assert.strictEqual(context.localStorage.getItem('blinq_v4_session'), null, 'signup must not leave an active app session before verification');

  verificationDeliveryFails = true;
  const deliveryFailure = await context.BlinqAuth.signUp('mailfail@example.com', 'password123', '@member_test');
  assert.strictEqual(deliveryFailure.verification_required, true);
  assert.strictEqual(deliveryFailure.email_delivery_failed, true,
    'SMTP failure after Firebase signup must be returned as a recoverable delivery state');
  const recoverySession = JSON.parse(context.localStorage.getItem('blinq_v4_session'));
  assert.strictEqual(recoverySession.access_token, 'signup-token',
    'failed verification delivery must keep the unverified session so Resend can work');
  verificationDeliveryFails = false;

  profileStorageFails = true;
  const profileFailure = await context.BlinqAuth.signUp('member@example.com', 'password123', '@profile_pending');
  assert.strictEqual(profileFailure.verification_required, true);
  assert.strictEqual(profileFailure.profile_pending, true);
  assert.strictEqual(profileFailure.email_delivery_failed, false);
  assert.strictEqual(JSON.parse(context.localStorage.getItem('blinq_v4_session')).access_token, 'signup-token',
    'profile storage failure must keep the unverified identity for recovery');
  assert.strictEqual(JSON.parse(context.localStorage.getItem('blinq_v4_pending_registration_profile')).payload.telegram_nick,
    '@profile_pending');
  profileStorageFails = false;
  await context.BlinqAuth.resendVerification();
  assert.strictEqual(context.localStorage.getItem('blinq_v4_pending_registration_profile'), null,
    'Resend must recover the current account\'s pending profile after storage recovers');

  let verificationError = null;
  try {
    await context.BlinqAuth.signIn('member@example.com','password123');
  } catch (error) {
    verificationError = error;
  }
  assert(verificationError, 'unverified sign-in must produce an explicit error');
  assert.strictEqual(verificationError.code, 'EMAIL_NOT_VERIFIED');
  let preVerifySession = JSON.parse(context.localStorage.getItem('blinq_v4_session'));
  assert.strictEqual(preVerifySession.access_token, 'login-token', 'Firebase session must be kept so resend can work');

  await context.BlinqAuth.resendVerification();
  assert(calls.filter(call => call.url === '/api/v1/auth/email' && call.body.type === 'verify').length >= 2,
    'resend must request another BlinQ verification message');

  // Recovery metadata belongs to its original email, never whichever account
  // later happens to press Resend on this shared browser.
  const foreignProfile = JSON.stringify({email:'other@example.com',payload:{telegram_nick:'@other_person'},created_at:1});
  context.localStorage.setItem('blinq_v4_pending_registration_profile', foreignProfile);
  const beforeForeignResend = calls.filter(call => call.url === '/api/v1/auth/profile').length;
  await context.BlinqAuth.resendVerification();
  assert.strictEqual(calls.filter(call => call.url === '/api/v1/auth/profile').length, beforeForeignResend,
    'resend cannot write another email identity\'s pending profile');
  assert.strictEqual(context.localStorage.getItem('blinq_v4_pending_registration_profile'), foreignProfile,
    'unrelated pending metadata must remain available for its actual owner');

  const ownProfile = JSON.stringify({email:'member@example.com',payload:{telegram_nick:'@member_pending'},created_at:2});
  context.localStorage.setItem('blinq_v4_pending_registration_profile', ownProfile);
  await context.BlinqAuth.resendVerification();
  const ownProfileCall = calls.filter(call => call.url === '/api/v1/auth/profile').at(-1);
  assert.strictEqual(ownProfileCall.body.telegram_nick, '@member_pending');
  assert.strictEqual(ownProfileCall.options.headers['X-Blinq-Access-Token'], 'login-token');
  assert.strictEqual(context.localStorage.getItem('blinq_v4_pending_registration_profile'), null,
    'matching recovered profile is removed only after its own successful write');

  verified = true;
  await context.BlinqAuth.signIn('member@example.com','password123');
  const stored = JSON.parse(context.localStorage.getItem('blinq_v4_session'));
  assert.strictEqual(stored.access_token, 'login-token');
  console.log('firebase email verification flow: PASS');
})().catch(error => { console.error(error); process.exit(1); });
