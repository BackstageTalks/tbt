(() => {
  'use strict';

  // Firebase web configuration is intentionally public client configuration.
  // Server credentials never enter the web bundle.
  const FIREBASE_WEB = Object.freeze({
    apiKey: 'AIzaSyDMH_CDVsJL_nu369r-s3kQDYpGrSfzevE',
    authDomain: 'blinq-182.firebaseapp.com',
    projectId: 'blinq-182',
  });

  const AUTH_RUNTIME = '736-r61';
  const AUTH_CONFIG_URL = '/api/v1/auth/config';
  const AUTH_CONFIG_ATTEMPTS = 1;
  const TRANSIENT_AUTH_STATUSES = new Set([0, 408, 425, 429, 500, 502, 503, 504]);

  const KEY = 'blinq_v4_session';
  const EPOCH_KEY = 'blinq_v4_session_epoch';
  const LEGACY_KEYS = ['blinq_v3_session', 'blinq_v3_session_epoch'];
  const PENDING_PROFILE_KEY = 'blinq_v4_pending_registration_profile';
  let config = null;
  let initPromise = null;
  let refreshing = null;
  let pendingFeed = null;
  let lastFeedDiagnostic = null;

  // A session change is a hard security boundary for shared in-flight requests.
  function invalidatePendingFeed() {
    if (pendingFeed?.controller) pendingFeed.controller.abort();
    pendingFeed = null;
    lastFeedDiagnostic = null;
  }
  function feedDiagnostics() { return lastFeedDiagnostic; }

  function epoch() { return localStorage.getItem(EPOCH_KEY) || ''; }
  function mutateEpoch() {
    const value = `${Date.now()}:${Math.random().toString(36).slice(2)}`;
    localStorage.setItem(EPOCH_KEY, value);
    return value;
  }
  function session() {
    try { return JSON.parse(localStorage.getItem(KEY) || 'null'); }
    catch { return null; }
  }
  function clear() {
    invalidatePendingFeed();
    mutateEpoch();
    localStorage.removeItem(KEY);
    sessionStorage.removeItem(KEY);
  }
  function clearLegacy() { LEGACY_KEYS.forEach(key => localStorage.removeItem(key)); }
  function sessionStorageKeys() { return [KEY, EPOCH_KEY]; }
  function sessionEpochKey() { return EPOCH_KEY; }

  function normalizeSession(value, provider = config?.provider || 'firebase') {
    const s = value?.session || value || {};
    const access = s.access_token || s.idToken || s.id_token || '';
    const refresh = s.refresh_token || s.refreshToken || '';
    const expiresIn = Number(s.expires_in || s.expiresIn || 3600);
    if (!access) return null;
    return {
      provider,
      access_token: access,
      refresh_token: refresh,
      expires_at: Number(s.expires_at) || Math.floor(Date.now() / 1000) + expiresIn,
    };
  }
  function save(value, expectedEpoch = null, provider = config?.provider || 'firebase') {
    if (expectedEpoch !== null && epoch() !== expectedEpoch) return null;
    const normalized = normalizeSession(value, provider);
    if (!normalized) return null;
    if (expectedEpoch !== null && epoch() !== expectedEpoch) return null;
    const serialized = JSON.stringify(normalized);
    localStorage.setItem(KEY, serialized);
    if (expectedEpoch !== null && epoch() !== expectedEpoch) {
      if (localStorage.getItem(KEY) === serialized) localStorage.removeItem(KEY);
      return null;
    }
    return normalized;
  }
  function replaceSession(value, provider = config?.provider || 'firebase') {
    invalidatePendingFeed();
    const nextEpoch = mutateEpoch();
    return save(value, nextEpoch, provider);
  }
  function requireSessionEpoch(expectedEpoch) {
    if (epoch() !== expectedEpoch) {
      throw Object.assign(new Error('Your session changed. Please sign in again.'), {
        code: 'AUTH_SESSION_CHANGED',
      });
    }
  }

  function errorMessage(data, status) {
    let raw = data?.error_description || data?.msg || data?.message || data?.error || `HTTP ${status}`;
    if (raw && typeof raw === 'object') raw = raw.message || raw.status || JSON.stringify(raw);
    raw = String(raw || `HTTP ${status}`);
    const code = raw.split(' : ')[0].trim().toUpperCase();
    const friendly = {
      INVALID_LOGIN_CREDENTIALS: 'Incorrect email or password.',
      EMAIL_NOT_FOUND: 'Incorrect email or password.',
      INVALID_PASSWORD: 'Incorrect email or password.',
      EMAIL_EXISTS: 'An account with this email already exists.',
      WEAK_PASSWORD: 'Choose a stronger password with at least eight characters.',
      INVALID_EMAIL: 'Enter a valid email address.',
      TOO_MANY_ATTEMPTS_TRY_LATER: 'Too many attempts. Try again later.',
      USER_DISABLED: 'This account has been disabled.',
      EMAIL_NOT_VERIFIED: 'Verify your email before opening the BlinQ workspace.',
      TOKEN_EXPIRED: 'Your session expired. Sign in again.',
      INVALID_ID_TOKEN: 'Your session is no longer valid. Sign in again.',
      ADMIN_STORAGE_UNAVAILABLE: 'Persistent service storage is temporarily unavailable.',
      LIVE_RADAR_STORAGE_UNAVAILABLE: 'LIVE alert storage is temporarily unavailable.',
      UI_CONFIG_STORAGE_UNAVAILABLE: 'Content storage is temporarily unavailable.',
      EMAIL_DELIVERY_UNAVAILABLE: 'Your account was created, but the verification email could not be sent. Please try sending it again.',
      AUTH_EMAIL_THROTTLE_UNAVAILABLE: 'Your account was created, but verification email delivery is temporarily unavailable.',
    };
    return friendly[code] || raw.replaceAll('_', ' ').toLowerCase().replace(/^./, c => c.toUpperCase());
  }

  function wait(ms) { return new Promise(resolve => setTimeout(resolve, ms)); }
  function safeTimeout(ms) {
    return typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function'
      ? AbortSignal.timeout(ms)
      : undefined;
  }
  function codeOf(error) { return String(error?.code || '').trim().toLowerCase(); }
  function isTransientAuthError(error) {
    return TRANSIENT_AUTH_STATUSES.has(Number(error?.status || 0));
  }
  function isPermanentAuthConfigError(error) {
    return new Set([
      'auth_disabled',
      'firebase_not_configured',
      'firebase_server_config_invalid',
      'firebase_project_mismatch',
    ]).has(codeOf(error));
  }

  async function json(url, options = {}) {
    const {timeoutMs = 20000, ...fetchOptions} = options;
    const headers = {Accept: 'application/json', ...(fetchOptions.headers || {})};
    if (fetchOptions.body && !Object.keys(headers).some(key => key.toLowerCase() === 'content-type')) {
      headers['Content-Type'] = 'application/json';
    }
    let response;
    // Some older mobile browsers lack AbortSignal.timeout; preserve the
    // deadline using AbortController without changing server auth semantics.
    const nativeTimeout = fetchOptions.signal || safeTimeout(timeoutMs);
    const controller = !nativeTimeout && typeof AbortController !== 'undefined' ? new AbortController() : null;
    const timer = controller && timeoutMs > 0 ? setTimeout(() => controller.abort(), timeoutMs) : null;
    try {
      response = await fetch(url, {
        ...fetchOptions,
        headers,
        cache: 'no-store',
        signal: nativeTimeout || controller?.signal,
      });
      let data;
      try {
        data = await response.json();
      } catch (cause) {
        if (cause?.name === 'TimeoutError' || cause?.name === 'AbortError'
            || nativeTimeout?.aborted || controller?.signal.aborted) throw cause;
        if (response.ok) {
          throw Object.assign(new Error('The service returned an unreadable response. Please try again.'), {
            status: response.status, code: 'AUTH_DECODE_ERROR', cause,
          });
        }
        // Gateway error pages may be HTML. Keep their HTTP status so callers
        // still distinguish throttling/server failure from invalid credentials.
        data = {};
      }
      if (!response.ok) {
        const error = new Error(errorMessage(data, response.status));
        error.status = response.status;
        error.code = typeof data?.error === 'object' ? data.error.message : data?.error;
        if(url==='/api/v1/auth/profile'&&response.status===409&&error.code==='navigation_preference_conflict'){
          error.navigationConflict={account_id:data.account_id,navigation_preferences:data.navigation_preferences};
        }
        throw error;
      }
      return data;
    } catch (cause) {
      if (typeof cause?.status === 'number') throw cause;
      const timeout = cause?.name === 'TimeoutError' || cause?.name === 'AbortError'
        || nativeTimeout?.aborted || controller?.signal.aborted;
      const error = new Error(timeout ? 'Authentication request timed out.' : 'Network request failed.');
      error.status = 0;
      error.code = timeout ? 'AUTH_TIMEOUT' : 'AUTH_NETWORK_ERROR';
      error.cause = cause;
      throw error;
    } finally {
      // Headers can arrive well before the body. The mobile fallback deadline
      // must cover both fetch and JSON decoding, just like AbortSignal.timeout.
      if (timer !== null) clearTimeout(timer);
    }
  }

  function pendingRegistrationProfile() {
    try {
      const value=JSON.parse(localStorage.getItem(PENDING_PROFILE_KEY)||'null');
      if(!value||typeof value!=='object'||!value.email||!value.payload)return null;
      return value;
    } catch { return null; }
  }
  function savePendingRegistrationProfile(email,payload) {
    const normalized=String(email||'').trim().toLowerCase();
    if(!normalized||!payload||typeof payload!=='object'||!Object.keys(payload).length){
      localStorage.removeItem(PENDING_PROFILE_KEY);
      return;
    }
    localStorage.setItem(PENDING_PROFILE_KEY,JSON.stringify({email:normalized,payload,created_at:Date.now()}));
  }
  function clearPendingRegistrationProfile(email='',expected=null) {
    const pending=pendingRegistrationProfile();
    if(expected&&JSON.stringify(pending)!==JSON.stringify(expected))return;
    const normalized=String(email||'').trim().toLowerCase();
    if(!pending||!normalized||pending.email===normalized)localStorage.removeItem(PENDING_PROFILE_KEY);
  }
  async function syncPendingRegistrationProfile(accessToken,email='',expectedEpoch=epoch()) {
    requireSessionEpoch(expectedEpoch);
    const pending=pendingRegistrationProfile();
    if(!pending)return true;
    const normalized=String(email||'').trim().toLowerCase();
    if(!normalized||pending.email!==normalized)return true;
    await json('/api/v1/auth/profile',{
      method:'PUT',
      headers:{'X-Blinq-Access-Token':accessToken},
      body:JSON.stringify(pending.payload||{}),
      timeoutMs:12000,
    });
    requireSessionEpoch(expectedEpoch);
    clearPendingRegistrationProfile(pending.email,pending);
    return true;
  }

  function provider() {
    if (!config?.enabled) {
      const error = new Error('Authentication is temporarily unavailable.');
      error.code = 'AUTH_DISABLED';
      throw error;
    }
    const value = String(config.provider || '').toLowerCase();
    if (value !== 'firebase') {
      const error = new Error('Firebase authentication is not configured.');
      error.code = 'FIREBASE_NOT_CONFIGURED';
      throw error;
    }
    return value;
  }
  function firebaseEndpoint(action) {
    return `https://identitytoolkit.googleapis.com/v1/accounts:${action}?key=${encodeURIComponent(FIREBASE_WEB.apiKey)}`;
  }
  function firebaseRefreshEndpoint() {
    return `https://securetoken.googleapis.com/v1/token?key=${encodeURIComponent(FIREBASE_WEB.apiKey)}`;
  }

  async function restoreFirebase(s, refreshEpoch) {
    const data = await json(firebaseRefreshEndpoint(), {
      method: 'POST',
      headers: {'Content-Type': 'application/x-www-form-urlencoded'},
      body: new URLSearchParams({grant_type: 'refresh_token', refresh_token: s.refresh_token}).toString(),
    });
    return save(data, refreshEpoch, 'firebase');
  }

  async function restore() {
    // Cross-tab logout/account switch must also abort the former in-flight GET.
    // The UI's storage event path calls restore() when another tab changes epoch.
    if (pendingFeed && (pendingFeed.epoch !== epoch()
        || pendingFeed.token !== session()?.access_token)) invalidatePendingFeed();
    const s = session();
    if (!s) return null;
    if (s.expires_at > Date.now() / 1000 + 60) return s;
    if (!s.refresh_token) { clear(); return null; }
    if (!refreshing) {
      const refreshEpoch = epoch();
      refreshing = restoreFirebase(s, refreshEpoch)
        .catch(error => {
          if ([400, 401, 403].includes(error.status)) {
            if (epoch() === refreshEpoch) clear();
            return null;
          }
          throw error;
        })
        .finally(() => { refreshing = null; });
    }
    return refreshing;
  }

  function validateAuthConfig(value) {
    if (!value || value.enabled !== true) {
      const error = new Error('Authentication is temporarily unavailable.');
      error.code = String(value?.error || 'AUTH_DISABLED').toUpperCase();
      throw error;
    }
    if (String(value.provider || '').toLowerCase() !== 'firebase') {
      const error = new Error('Firebase authentication is not configured.');
      error.code = 'FIREBASE_NOT_CONFIGURED';
      throw error;
    }
    if (value.project_id && value.project_id !== FIREBASE_WEB.projectId) {
      const error = new Error('Firebase project configuration mismatch.');
      error.code = 'FIREBASE_PROJECT_MISMATCH';
      throw error;
    }
    if (value.server_ready === false) {
      const error = new Error('Authentication server configuration is invalid.');
      error.status = 503;
      error.code = String(value.error || 'FIREBASE_SERVER_CONFIG_INVALID').toUpperCase();
      throw error;
    }
    return value;
  }

  function degradedClientConfig() {
    return {
      enabled: true,
      provider: 'firebase',
      release: '7.3.6',
      project_id: FIREBASE_WEB.projectId,
      auth_domain: FIREBASE_WEB.authDomain,
      server_ready: null,
      degraded: true,
      config_unavailable: true,
    };
  }

  async function loadAuthConfig() {
    let lastError = null;
    for (let attempt = 0; attempt < AUTH_CONFIG_ATTEMPTS; attempt += 1) {
      try {
        // Do not serialize retries of an optional Azure probe on every login.
        // Fall back after one short check; protected API routes still enforce auth.
        return validateAuthConfig(await json(AUTH_CONFIG_URL, {timeoutMs: 2500}));
      } catch (error) {
        lastError = error;
        if (isPermanentAuthConfigError(error) || !isTransientAuthError(error)) throw error;
        if (attempt + 1 < AUTH_CONFIG_ATTEMPTS) await wait(250 * (attempt + 1));
      }
    }
    // Firebase web configuration is public and embedded in this bundle. A short
    // Azure Functions cold start must not disable the login form. Protected API
    // calls remain authoritative and will still reject unusable sessions.
    console.warn('[BlinQ auth] auth config endpoint unavailable; continuing with trusted Firebase client configuration.', lastError);
    return degradedClientConfig();
  }

  async function performInit() {
    clearLegacy();
    config = await loadAuthConfig();
    provider();
    if(config.pwa_stats_enabled===true) startPwaObservation();
    return {...config, recovery: false, runtime: AUTH_RUNTIME};
  }

  async function init(options = {}) {
    const force = options?.force === true;
    if (config && !force) return {...config, recovery: false, runtime: AUTH_RUNTIME};
    if (initPromise && !force) return initPromise;
    const pending = performInit();
    initPromise = pending;
    try { return await pending; }
    finally { if (initPromise === pending) initPromise = null; }
  }

  async function ensureReady() {
    if (!config?.enabled) await init();
    provider();
    return config;
  }

  function status() {
    return config ? {...config, runtime: AUTH_RUNTIME} : {enabled: false, provider: 'unknown', runtime: AUTH_RUNTIME};
  }

  async function firebaseEmailVerified(idToken) {
    const lookup = await json(firebaseEndpoint('lookup'), {
      method: 'POST',
      body: JSON.stringify({idToken}),
    });
    return lookup?.users?.[0]?.emailVerified === true;
  }

  // One-shot hand-over of the request started during sign-in, settled or not.
  let signInFeed = null;
  let feedJoined = false;
  async function signInFirebase(email, password, signInEpoch) {
    const data = await json(firebaseEndpoint('signInWithPassword'), {
      method: 'POST',
      body: JSON.stringify({email, password, returnSecureToken: true}),
    });
    // Persist the Firebase session before every downstream side effect. This is
    // the durable recovery anchor if profile storage or verification SMTP fails.
    // A response from an older login must never undo a logout or overwrite the
    // account selected by a newer login in another tab.
    requireSessionEpoch(signInEpoch);
    if (!save(data, signInEpoch, 'firebase')) {
      requireSessionEpoch(signInEpoch);
      throw Object.assign(new Error('Authentication response is invalid. Please try again.'), {
        code: 'AUTH_SCHEMA_ERROR',
      });
    }
    // The API enforces email verification itself, so the workspace can load while
    // the browser confirms it. A new registration waits: its profile must be
    // stored before the first feed.
    const earlyFeed = pendingRegistrationProfile() ? null : feed();
    earlyFeed?.catch(() => {});
    const verified = await firebaseEmailVerified(data.idToken);
    requireSessionEpoch(signInEpoch);
    if (!verified) {
      const error = new Error('Verify your email before opening the BlinQ workspace.');
      error.code = 'EMAIL_NOT_VERIFIED';
      error.status = 403;
      throw error;
    }
    try {
      await syncPendingRegistrationProfile(data.idToken,email,signInEpoch);
    } catch (cause) {
      requireSessionEpoch(signInEpoch);
      const error=new Error('Your account exists, but profile setup is temporarily unavailable. Please try signing in again.');
      error.code='PROFILE_SETUP_PENDING';
      error.status=503;
      error.cause=cause;
      throw error;
    }
    requireSessionEpoch(signInEpoch);
    if (earlyFeed) signInFeed = {epoch: signInEpoch, token: data.idToken, promise: earlyFeed};
    return session();
  }
  async function signIn(email, password) {
    // Start the identity boundary before even the optional config probe. A
    // failed sign-in must not leave an unrelated prior account available for
    // resend/profile actions; a later logout must cancel this whole attempt.
    clear();
    const signInEpoch = epoch();
    await ensureReady();
    requireSessionEpoch(signInEpoch);
    return signInFirebase(String(email || '').trim().toLowerCase(), password, signInEpoch);
  }

  async function signUpFirebase(email, password, telegramNick, legalConsent = {}, signUpEpoch) {
    const normalizedEmail=String(email||'').trim().toLowerCase();
    const data = await json(firebaseEndpoint('signUp'), {
      method: 'POST',
      body: JSON.stringify({email: normalizedEmail, password, returnSecureToken: true}),
    });
    // The Firebase account is already durable at this point, so persist the new
    // identity immediately. No later profile/SMTP failure may make the client
    // forget which account it just created. An intervening logout or newer
    // login still takes precedence over this older registration response.
    requireSessionEpoch(signUpEpoch);
    if (!save(data, signUpEpoch, 'firebase')) {
      requireSessionEpoch(signUpEpoch);
      throw Object.assign(new Error('Authentication response is invalid. Please try again.'), {
        code: 'AUTH_SCHEMA_ERROR',
      });
    }

    const nick = String(telegramNick || '').trim();
    const legalVersion = String(legalConsent?.version || '').trim();
    const legalLocale = String(legalConsent?.locale || 'sk').trim().toLowerCase();
    const profilePayload = {};
    if (nick) profilePayload.telegram_nick = nick;
    if (legalVersion) {
      profilePayload.legal_consent_version = legalVersion;
      profilePayload.legal_consent_locale = ['sk','cz','en'].includes(legalLocale) ? legalLocale : 'sk';
    }
    if (Object.keys(profilePayload).length) savePendingRegistrationProfile(normalizedEmail,profilePayload);

    let profileSynced=true;
    if (Object.keys(profilePayload).length) {
      try { await syncPendingRegistrationProfile(data.idToken,normalizedEmail,signUpEpoch); }
      catch { requireSessionEpoch(signUpEpoch); profileSynced=false; }
    }
    requireSessionEpoch(signUpEpoch);

    // Firebase has already created the identity at this point. Verification
    // delivery is therefore a recoverable post-create step: SMTP failure must
    // never make the UI claim that account creation itself failed or encourage
    // the user to create the same Firebase identity again.
    let emailDeliveryError=null;
    try {
      await json('/api/v1/auth/email', {
        method: 'POST',
        headers: {'X-Blinq-Access-Token': data.idToken},
        body: JSON.stringify({type: 'verify', email: normalizedEmail}),
      });
    } catch (error) {
      emailDeliveryError=error;
    }
    // Keep the unverified Firebase session when either profile sync or mail
    // delivery needs recovery. The protected feed still rejects unverified
    // identities, while Resend can reuse this session without another signup.
    requireSessionEpoch(signUpEpoch);
    if(profileSynced&&!emailDeliveryError) clear();
    return {
      verification_required: true,
      email: normalizedEmail,
      profile_pending: !profileSynced,
      email_delivery_failed: Boolean(emailDeliveryError),
      email_delivery_error: String(emailDeliveryError?.code||''),
    };
  }

  async function signUp(email, password, telegramNick, legalConsent = {}) {
    clear();
    const signUpEpoch = epoch();
    await ensureReady();
    requireSessionEpoch(signUpEpoch);
    return signUpFirebase(String(email || '').trim().toLowerCase(), password, telegramNick, legalConsent, signUpEpoch);
  }

  async function resendVerification() {
    const resendEpoch = epoch();
    await ensureReady();
    const s = await restore();
    requireSessionEpoch(resendEpoch);
    if (!s) throw new Error('Sign in once more, then resend the verification email.');
    try {
      if (pendingRegistrationProfile()) {
        // Pending metadata may belong to a different account on a shared
        // browser. Resolve ownership from the current Firebase identity.
        const lookup = await json(firebaseEndpoint('lookup'), {
          method: 'POST', body: JSON.stringify({idToken:s.access_token}),
        });
        requireSessionEpoch(resendEpoch);
        await syncPendingRegistrationProfile(s.access_token,lookup?.users?.[0]?.email||'',resendEpoch);
      }
    } catch { requireSessionEpoch(resendEpoch); }
    await json('/api/v1/auth/email', {
      method: 'POST',
      headers: {'X-Blinq-Access-Token': s.access_token},
      body: JSON.stringify({type: 'verify'}),
    });
    requireSessionEpoch(resendEpoch);
    return true;
  }

  async function resetFirebase(email) {
    return json('/api/v1/auth/email', {
      method: 'POST',
      body: JSON.stringify({type: 'reset', email}),
    });
  }
  async function reset(email) {
    await ensureReady();
    return resetFirebase(String(email || '').trim().toLowerCase());
  }

  async function updateFirebase(fields) {
    const s = await restore();
    if (!s) throw new Error('Sign in again.');
    if (fields?.password) {
      const data = await json(firebaseEndpoint('update'), {
        method: 'POST',
        body: JSON.stringify({idToken: s.access_token, password: fields.password, returnSecureToken: true}),
      });
      data.refreshToken = data.refreshToken || s.refresh_token;
      return replaceSession(data, 'firebase');
    }
    if (fields?.data && typeof fields.data === 'object') {
      return json('/api/v1/auth/profile', {
        method: 'PUT',
        headers: {'X-Blinq-Access-Token': s.access_token},
        body: JSON.stringify(fields.data),
      });
    }
    return null;
  }
  async function update(fields) {
    await ensureReady();
    return updateFirebase(fields);
  }

  async function updateNavigationPreferences(preferences) {
    // Capture the session before restore: a click from the old UI must not
    // accidentally save into a newly signed-in account after an await.
    const expectedEpoch=epoch();
    const s=await restore();
    const token=s?.access_token;
    const current=()=>Boolean(token)&&epoch()===expectedEpoch&&session()?.access_token===token;
    const stale=()=>Object.assign(new Error('Session changed during profile request.'),{code:'PROFILE_SESSION_CHANGED'});
    if(!current())throw stale();
    try{
      const data=await json('/api/v1/auth/profile',{method:'PUT',headers:{'X-Blinq-Access-Token':token},
        body:JSON.stringify({navigation_preferences:preferences})});
      if(!current())throw stale();
      return data;
    }catch(error){if(!current())throw stale();throw error;}
  }

  async function forceRefreshFirebaseSession() {
    const s = session();
    if (!s?.refresh_token) return s;
    const refreshEpoch = epoch();
    return restoreFirebase(s, refreshEpoch);
  }

  async function reactivateFree() {
    await ensureReady();
    const data = await apiWithSession('/api/v1/account/reactivate-free', {method: 'POST'});
    await forceRefreshFirebaseSession();
    return data;
  }

  async function signOut() {
    clear();
  }

  async function apiWithSession(url, options = {}) {
    const s = await restore();
    if (!s) throw new Error('Sign in again.');
    return json(url, {
      ...options,
      headers: {'X-Blinq-Access-Token': s.access_token, ...(options.headers || {})},
    });
  }
  async function feed() {
    const s = await restore();
    if (!s?.access_token) throw new Error('Sign in again.');
    const sessionEpoch = epoch();
    const accessToken = s.access_token;
    const isCurrent = () => epoch() === sessionEpoch && session()?.access_token === accessToken;
    if (!isCurrent()) throw Object.assign(new Error('Session changed during feed request.'), {code:'FEED_SESSION_CHANGED'});

    const early = signInFeed;
    signInFeed = null;
    if (early?.epoch === sessionEpoch && early.token === accessToken) return early.promise;
    if (pendingFeed && pendingFeed.epoch === sessionEpoch && pendingFeed.token === accessToken) {
      feedJoined = true;
      return pendingFeed.promise;
    }
    if (pendingFeed) invalidatePendingFeed();

    // Compatibility: ordinary API clients continue using /api/v1/feed.
    let traced = false;
    try { traced = new URLSearchParams(location.search).get('blinq_boot_trace') === '1'; } catch {}
    const url = traced ? '/api/v1/feed?blinq_feed_trace=1' : '/api/v1/feed';
    let useGzip = true;
    try { useGzip = new URLSearchParams(location.search).get('blinq_feed_gzip') !== '0'; } catch {}
    const requestUrl = url + (url.includes('?') ? '&' : '?') + 'blinq_feed_view=bootstrap';
    const gzipUrl = requestUrl + '&blinq_feed_gzip=1';
    const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
    const startedAt = Date.now();
    const deadline = startedAt + 16000; // One total budget, not 20s per attempt.
    const diagnostic = {attempts:[], fallback:'none', totalMs:0};
    let deadlineExpired = false;
    const timer = controller && typeof setTimeout === 'function'
      ? setTimeout(() => { deadlineExpired = true; controller.abort(); }, 16000) : null;
    const staleError = () => Object.assign(new Error('Session changed during feed request.'), {code:'FEED_SESSION_CHANGED'});
    const verifySession = () => {
      if (!isCurrent()) throw staleError();
      if (deadlineExpired || Date.now() >= deadline) {
        throw Object.assign(new Error('Feed request deadline exceeded.'), {status:0,code:'AUTH_TIMEOUT'});
      }
    };

    async function attempt(kind) {
      verifySession();
      if (Date.now() >= deadline) throw Object.assign(new Error('Feed request deadline exceeded.'), {code:'AUTH_TIMEOUT',status:0});
      const record = {kind, durationMs:0, status:0, outcome:'pending', timingHeader:false,
        serverTiming:[], contentEncoding:'absent'};
      const began = Date.now();
      diagnostic.attempts.push(record);
      let response = null;
      try {
        response = await fetch(kind === 'gzip' ? gzipUrl : requestUrl, {
          headers: {Accept:'application/json', 'X-Blinq-Access-Token':accessToken,
            ...(kind === 'gzip' ? {'X-Blinq-Feed-Encoding':'gzip'} : {})},
          cache:'no-store',
          signal:controller?.signal,
        });
        record.status = Number(response.status)||0;
        const timing = response.headers?.get?.('Server-Timing') || '';
        record.timingHeader = Boolean(timing);
        record.serverTiming = timing.split(',').map(part => {
          const match = part.trim().match(/^(blinq_json|blinq_gzip);dur=(\d+(?:\.\d+)?)$/);
          return match ? [match[1], Math.round(Number(match[2]))] : null;
        }).filter(Boolean);
        const encoding = String(response.headers?.get?.('Content-Encoding')||'').toLowerCase();
        record.contentEncoding = encoding.includes('gzip') ? 'gzip' : encoding ? 'other' : 'absent';
        let data;
        try { data = await response.json(); }
        catch (cause) {
          if (deadlineExpired || cause?.name === 'AbortError' || cause?.name === 'TimeoutError')
            throw Object.assign(new Error('Feed request timed out.'), {status:0,code:'AUTH_TIMEOUT'});
          if (!response.ok) data = {};
          else throw Object.assign(new Error('Feed response could not be decoded.'), {status:response.status,code:'FEED_DECODE_ERROR'});
        }
        if (!response.ok) {
          throw Object.assign(new Error(errorMessage(data, response.status)), {
            status:response.status, code:typeof data?.error === 'string' ? data.error : 'FEED_HTTP_ERROR',
          });
        }
        if (!data || !Array.isArray(data.upcoming) || !Array.isArray(data.results)
            || !data.account || !data.entitlements) {
          throw Object.assign(new Error('Feed response has an invalid structure.'), {
            status:200, code:'FEED_SCHEMA_ERROR',
          });
        }
        verifySession();
        record.outcome = 'ok';
        return data;
      } catch (cause) {
        if (!isCurrent()) cause = staleError();
        else if (deadlineExpired || (controller?.signal?.aborted)) {
          cause = Object.assign(new Error('Feed request deadline exceeded.'), {status:0,code:'AUTH_TIMEOUT'});
        } else if (!cause?.code && !response) {
          const timedOut = cause?.name === 'AbortError' || cause?.name === 'TimeoutError';
          cause = Object.assign(new Error(timedOut ? 'Feed request timed out.' : 'Network request failed.'), {
            status:0, code:timedOut ? 'AUTH_TIMEOUT' : 'AUTH_NETWORK_ERROR',
          });
        }
        const safeCodes = new Set(['AUTH_TIMEOUT','AUTH_NETWORK_ERROR','FEED_DECODE_ERROR',
          'FEED_SCHEMA_ERROR','FEED_SESSION_CHANGED','FEED_HTTP_ERROR']);
        const outcomeCode = String(cause?.code||'').toUpperCase();
        record.outcome = safeCodes.has(outcomeCode)
          ? outcomeCode : 'HTTP_'+String(record.status || 'ERROR');
        throw cause;
      } finally {
        record.durationMs = Math.max(0, Date.now()-began);
      }
    }

    const operation = (async () => {
      try {
        const kind = useGzip ? 'gzip' : 'plain';
        try { return await attempt(kind); }
        catch (error) {
          verifySession();
          const code = codeOf(error), status = Number(error?.status)||0;
          if (kind === 'gzip' && ['feed_decode_error','feed_schema_error'].includes(code)) {
            diagnostic.fallback = code;
            return await attempt('plain'); // Decode fallback: exactly one plain attempt.
          }
          const transient = [408,425,429,500,502,503,504].includes(status)
            || (status === 0 && ['auth_timeout','auth_network_error'].includes(code));
          if (!transient || deadlineExpired || Date.now()+250 >= deadline) throw error;
          diagnostic.fallback = 'transient_retry';
          await wait(250);
          verifySession();
          return await attempt(kind); // Server/network retry: same encoding, at most twice.
        }
      } finally {
        if (timer !== null) clearTimeout(timer);
        diagnostic.totalMs = Math.max(0,Date.now()-startedAt);
        if (traced && isCurrent()) lastFeedDiagnostic = diagnostic;
      }
    })();
    pendingFeed = {epoch:sessionEpoch,token:accessToken,controller,promise:operation};
    try { return await operation; }
    finally {
      if (pendingFeed?.promise === operation) pendingFeed = null;
    }
  }
  async function resultsPage(page = 0, limit = 250, snapshot = '', windowDays = 0, scopeDay = '') {
    const s = await restore();
    if (!s?.access_token) throw new Error('Sign in again.');
    const sessionEpoch = epoch(), token = s.access_token;
    const params = new URLSearchParams({page:String(page),limit:String(limit)});
    if (snapshot) params.set('snapshot',snapshot);
    if (Number.isInteger(windowDays) && windowDays >= 1 && windowDays <= 30) {
      params.set('window_days',String(windowDays));
      if (scopeDay) params.set('scope_day',scopeDay);
    }
    const result = await json('/api/v1/results?'+params.toString(), {
      timeoutMs:limit>500?25000:16000, headers:{'X-Blinq-Access-Token':token},
    });
    // Never return another account's ledger after a concurrent logout/login.
    if (epoch() !== sessionEpoch || session()?.access_token !== token) {
      throw Object.assign(new Error('Session changed during Results request.'), {code:'FEED_SESSION_CHANGED'});
    }
    if (!Array.isArray(result?.results) || !Number.isSafeInteger(result.total)
        || !result.snapshot) {
      throw Object.assign(new Error('Invalid Results page.'), {code:'RESULTS_SCHEMA_ERROR'});
    }
    return result;
  }
  async function matchIntelligence(player1Id, player2Id, surface = '', customId = '', eventId = '') {
    const params = new URLSearchParams({
      player1_id: String(player1Id || ''),
      player2_id: String(player2Id || ''),
      surface: String(surface || ''),
      custom_id: String(customId || ''),
      event_id: String(eventId || ''),
    });
    return apiWithSession(`/api/v1/match-intelligence?${params.toString()}`);
  }
  async function comparatorPlayers(query, tour = 'atp', context) {
    const params = new URLSearchParams({
      q: String(query || '').slice(0, 80),
      tour: String(tour || 'atp').toLowerCase(),
    });
    if (context === 'bracket') params.set('context', 'bracket');
    return apiWithSession(`/api/v1/comparator/players?${params.toString()}`);
  }
  async function comparatorCompare(payload, context) {
    const suffix = context === 'bracket' ? '?context=bracket' : '';
    return apiWithSession('/api/v1/comparator/compare' + suffix, {
      method: 'POST',
      body: JSON.stringify(payload || {}),
    });
  }
  async function projectGroups() {
    return apiWithSession('/api/v1/project-groups');
  }
  async function joinProjectGroup(groupId) {
    return apiWithSession('/api/v1/project-groups/'+encodeURIComponent(groupId)+'/join', {method:'POST'});
  }
  async function leaveProjectGroup(groupId) {
    return apiWithSession('/api/v1/project-groups/'+encodeURIComponent(groupId)+'/join', {method:'DELETE'});
  }
  async function insights() {
    return apiWithSession('/api/v1/insights');
  }
  async function tournamentBrackets() { return apiWithSession('/api/v1/brackets'); }
  async function adminTournamentBrackets() { return apiWithSession('/api/v1/admin/brackets'); }
  async function ttResults() { return apiWithSession('/api/v1/tt-board?results=1'); }
  async function ttBoard() { return apiWithSession('/api/v1/tt-board'); }
  async function handballResults() { return apiWithSession('/api/v1/handball-board?results=1'); }
  async function handballBoard() { return apiWithSession('/api/v1/handball-board'); }
  async function liveRadar() { return apiWithSession('/api/v1/live-radar'); }
  async function adminLiveRadar(force = false, publish = false) {
    return apiWithSession(`/api/v1/admin/live-radar${force?'?force=1':''}`, {method: publish ? 'POST' : 'GET'});
  }
  async function adminResultTestExclusions(sport='') {
    return apiWithSession('/api/v1/admin/results-test-exclusions'+(sport?'?sport='+sport:''));
  }
  async function adminSetResultTestExclusions(ids, excluded, sport='') {
    return apiWithSession('/api/v1/admin/results-test-exclusions'+(sport?'?sport='+sport:''), {
      method:'POST', body:JSON.stringify({ids,excluded}),
    });
  }
  async function adminHistoryRetention(kind, retentionHours) {
    if (kind === undefined) return apiWithSession('/api/v1/admin/history-retention');
    return apiWithSession('/api/v1/admin/history-retention', {
      method: 'PUT', body: JSON.stringify({kind, retention_hours: retentionHours}),
    });
  }
  async function adminCleanupHistory(kind, mode) {
    return apiWithSession('/api/v1/admin/history-retention', {
      method: 'POST',
      body: JSON.stringify({kind, mode, confirmation: 'DELETE HISTORY ' + kind.toUpperCase() + ' ' + mode.toUpperCase()}),
    });
  }
  async function adminLiveResults() {
    return apiWithSession('/api/v1/admin/live-radar/results');
  }
  async function adminDeleteLiveResult(resultId) {
    return apiWithSession(
      `/api/v1/admin/live-radar/results/${encodeURIComponent(resultId)}`,
      {method: 'DELETE'}
    );
  }
  async function markInsightRead(insightId) {
    return apiWithSession(`/api/v1/insights/${encodeURIComponent(insightId)}/read`, {method: 'POST'});
  }
  async function adminProjectGroups() {
    return apiWithSession('/api/v1/admin/project-groups');
  }
  async function adminCreateProjectGroup(payload) {
    return apiWithSession('/api/v1/admin/project-groups', {method:'POST', body:JSON.stringify(payload||{})});
  }
  async function adminUpdateProjectGroup(groupId, payload) {
    return apiWithSession('/api/v1/admin/project-groups/'+encodeURIComponent(groupId), {method:'PUT', body:JSON.stringify(payload||{})});
  }
  async function adminDeleteProjectGroup(groupId) {
    return apiWithSession('/api/v1/admin/project-groups/'+encodeURIComponent(groupId), {method:'DELETE'});
  }
  async function adminAddProjectMember(groupId, userId) {
    return apiWithSession('/api/v1/admin/project-groups/'+encodeURIComponent(groupId)+'/members/'+encodeURIComponent(userId), {method:'PUT'});
  }
  async function adminRemoveProjectMember(groupId, userId) {
    return apiWithSession('/api/v1/admin/project-groups/'+encodeURIComponent(groupId)+'/members/'+encodeURIComponent(userId), {method:'DELETE'});
  }
  async function adminSetProjectMemberPayment(groupId, userId, status) {
    return apiWithSession('/api/v1/admin/project-groups/'+encodeURIComponent(groupId)+'/members/'+encodeURIComponent(userId)+'/payment', {method:'PUT', body:JSON.stringify({status})});
  }
  async function adminInsights() {
    return apiWithSession('/api/v1/admin/insights');
  }
  async function adminCreateInsight(payload) {
    return apiWithSession('/api/v1/admin/insights', {method: 'POST', body: JSON.stringify(payload || {})});
  }
  async function adminUpdateInsight(insightId, payload) {
    return apiWithSession(`/api/v1/admin/insights/${encodeURIComponent(insightId)}`, {method: 'PUT', body: JSON.stringify(payload || {})});
  }
  async function adminDeleteInsight(insightId) {
    return apiWithSession(`/api/v1/admin/insights/${encodeURIComponent(insightId)}`, {method: 'DELETE'});
  }
  async function adminInfoResults() {
    return apiWithSession('/api/v1/admin/info-results');
  }
  async function adminSettleInfoResult(insightId, outcome) {
    return apiWithSession(
      `/api/v1/admin/insights/${encodeURIComponent(insightId)}/result`,
      {method: 'POST', body: JSON.stringify({outcome})}
    );
  }
  async function adminDeleteInfoResult(resultId) {
    return apiWithSession(
      `/api/v1/admin/info-results/${encodeURIComponent(resultId)}`,
      {method: 'DELETE'}
    );
  }
  async function adminDiagnostics() {
    return apiWithSession('/api/v1/admin/diagnostics');
  }
  async function adminQuotas(signal, id, body, save) {
    return apiWithSession('/api/v1/admin/api-quotas'+
      (id ? '/'+encodeURIComponent(id)+'/reset-config' : ''), {
        signal, cache:'no-store', ...(id ? {method:save?'PUT':'POST',body:JSON.stringify(body)} : {})
      });
  }
  async function adminApiCollection(payload) {
    return apiWithSession('/api/v1/admin/api-collection', payload ? {
      method: 'POST', body: JSON.stringify(payload),
    } : undefined);
  }
  async function adminModelCalibration() {
    return apiWithSession('/api/v1/admin/model-calibration');
  }
  async function adminModelLab(payload) {
    return apiWithSession('/api/v1/admin/model-lab', payload ? {
      method: 'POST', body: JSON.stringify(payload),
    } : undefined);
  }
  async function adminPickDiagnostics() {
    const s = await restore();
    if (!s?.access_token) throw new Error('Sign in again.');
    const requestedEpoch = epoch();
    const data = await json('/api/v1/admin/pick-diagnostics', {
      cache:'no-store', headers:{'X-Blinq-Access-Token':s.access_token},
    });
    requireSessionEpoch(requestedEpoch);
    return data;
  }
  async function adminOfferFlags(updates) {
    return apiWithSession('/api/v1/admin/offer-flags', updates ? {
      method: 'POST', body: JSON.stringify({ updates }),
    } : undefined);
  }
  async function adminOfferShadow() {
    return apiWithSession('/api/v1/admin/offer-shadow');
  }
  async function adminModelTraining(payload) {
    return apiWithSession('/api/v1/admin/model-training', payload ? {
      method: 'POST', body: JSON.stringify(payload),
    } : undefined);
  }
  async function adminUsers(page = 1, perPage = 100) {
    return apiWithSession(`/api/v1/admin/users?page=${encodeURIComponent(page)}&per_page=${encodeURIComponent(perPage)}`);
  }
  async function adminAccountAudit(limit = 500) {
    return apiWithSession(`/api/v1/admin/account-activity?limit=${encodeURIComponent(limit)}`);
  }
  async function adminAccountTelemetry() {
    return apiWithSession('/api/v1/admin/account-telemetry');
  }
  async function adminPwaUsage() {
    return apiWithSession('/api/v1/admin/pwa-usage');
  }
  async function adminSetTelemetryRetention(days) {
    return apiWithSession('/api/v1/admin/account-telemetry/retention', {
      method:'PUT', body:JSON.stringify({retention_days: days}),
    });
  }
  async function adminClearTelemetry() {
    return apiWithSession('/api/v1/admin/account-telemetry/clear', {
      method:'POST', body:JSON.stringify({confirm:'DELETE_TELEMETRY'}),
    });
  }
  async function adminSetAccountActivityRetention(days) {
    return apiWithSession('/api/v1/admin/account-activity/retention', {
      method: 'PUT', body: JSON.stringify({retention_days: days}),
    });
  }
  async function adminClearAccountActivity() {
    return apiWithSession('/api/v1/admin/account-activity/clear', {
      method: 'POST', body: JSON.stringify({confirm:'DELETE_ACTIVITY_LOG'}),
    });
  }
  async function adminConfirmTelegramCleanup(targetId, eventId) {
    return apiWithSession('/api/v1/admin/account-activity/tg-confirm', {
      method: 'POST', body: JSON.stringify({target_id:targetId,event_id:eventId}),
    });
  }
  async function adminInfoResultRetention(days) {
    return apiWithSession('/api/v1/admin/info-results/manage', days === undefined ? undefined : {
      method: 'PUT', body: JSON.stringify({retention_days: days})
    });
  }
  async function adminDeleteAllInfoResults() {
    return apiWithSession('/api/v1/admin/info-results/manage', {
      method: 'DELETE', body: JSON.stringify({confirmation: 'DELETE ALL INFO RESULTS'})
    });
  }
  async function adminUpdateAccess(userId, payload) {
    return apiWithSession(`/api/v1/admin/users/${encodeURIComponent(userId)}/access`, {
      method: 'PUT', body: JSON.stringify(payload || {}),
    });
  }
  async function adminUpdateMetadata(userId, payload) {
    return apiWithSession(`/api/v1/admin/users/${encodeURIComponent(userId)}/metadata`, {
      method: 'PUT', body: JSON.stringify(payload || {}),
    });
  }
  async function adminUpdateUserProfile(userId, payload) {
    return apiWithSession(`/api/v1/admin/users/${encodeURIComponent(userId)}/profile`, {
      method: 'PUT', body: JSON.stringify(payload || {}),
    });
  }
  async function adminDeleteUser(userId) {
    return apiWithSession(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {method: 'DELETE'});
  }
  async function runtimeUiConfig() { return json('/api/v1/ui-config'); }
  async function contentNews() { return json('/api/v1/content/news',{timeoutMs:5000}); }
  async function bannerEvent(payload, keepalive = false) {
    return json('/api/v1/banner-events', {method: 'POST', keepalive, body: JSON.stringify(payload || {})});
  }
  async function adminSaveUiConfig(payload, expectedRevision = '') {
    const revision=String(expectedRevision||'');
    return apiWithSession('/api/v1/admin/ui-config', {
      method: 'PUT',
      headers: revision ? {'X-BlinQ-UI-Revision': revision} : {},
      body: JSON.stringify(payload || {}),
    });
  }
  async function adminUiSnapshots() {
    return apiWithSession('/api/v1/admin/ui-config/snapshots');
  }
  async function adminUiSnapshot(snapshotId) {
    return apiWithSession('/api/v1/admin/ui-config/snapshots/'+encodeURIComponent(String(snapshotId||'')));
  }
  async function pushConfig() {
    return apiWithSession('/api/v1/push/config');
  }
  async function pushPreferences(endpoint) {
    return apiWithSession('/api/v1/push/preferences', {method:'POST', body:JSON.stringify({endpoint})});
  }
  async function pushSubscribe(subscription, options={}) {
    return apiWithSession('/api/v1/push/subscription', {method:'POST', body:JSON.stringify({subscription,...options})});
  }
  async function pushUnsubscribe(endpoint, channel) {
    return apiWithSession('/api/v1/push/subscription', {method:'DELETE', body:JSON.stringify({endpoint:String(endpoint||''),channel})});
  }
  async function pushReminderTest(endpoint) {
    return apiWithSession('/api/v1/push/match-reminder-test', {method:'POST', body:JSON.stringify({endpoint})});
  }
  async function adminUploadMedia(file, scope = 'banner') {
    const s = await restore();
    if (!s) throw new Error('Sign in again.');
    if (!(file instanceof Blob)) throw new Error('Choose an image first.');
    const headers = {
      Accept: 'application/json',
      'X-Blinq-Access-Token': s.access_token,
      'Content-Type': file.type || 'application/octet-stream',
      'X-Blinq-Filename': encodeURIComponent(file.name || 'banner-image').slice(0, 480),
      ...(scope === 'insight' ? {'X-Blinq-Media-Scope': 'insight'} : {}),
    };
    const timeoutSignal = safeTimeout(45000);
    const response = await fetch('/api/v1/admin/media', {method: 'POST', headers, body: file, cache: 'no-store', signal: timeoutSignal});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      const error = new Error(errorMessage(data, response.status));
      error.status = response.status;
      throw error;
    }
    return data;
  }

  async function adminUploadInsightMedia(file) {
    return adminUploadMedia(file, 'insight');
  }
  async function insightMedia(mediaId) {
    if (!/^insight-[A-Za-z0-9._-]{6,175}$/.test(String(mediaId || ''))) throw new Error('Invalid screenshot ID');
    const s = await restore();
    if (!s) throw new Error('Sign in again.');
    const response = await fetch('/api/v1/insights/media/' + encodeURIComponent(mediaId), {
      headers: {'X-Blinq-Access-Token': s.access_token, Accept: 'image/*'},
      cache: 'no-store', signal: safeTimeout(45000),
    });
    if (!response.ok) throw new Error(response.status === 403 ? 'K obrázku nemáš prístup.' : 'Obrázok sa nepodarilo načítať.');
    return response.blob();
  }

  // One observation for each genuine browser reload (not SPA routing or token renewal).
  // The sessionStorage marker also prevents duplicate sends during app reinitialization.
  function startReloadObservation() {
    try {
      const nav = performance.getEntriesByType('navigation')[0];
      if (nav?.type !== 'reload') return;
      const key = 'blinq-reload-observed:' + performance.timeOrigin;
      if (sessionStorage.getItem(key)) return;
      sessionStorage.setItem(key, '1');
      const eventId = crypto.randomUUID();
      let attempts = 0;
      const poll = setInterval(() => {
        if (++attempts > 30) { clearInterval(poll); return; }
        if (!session()) return;
        clearInterval(poll);
        apiWithSession('/api/v1/telemetry/page-reload', {
          method: 'POST', body: JSON.stringify({event_id: eventId})
        }).catch(() => {});
      }, 1000);
    } catch (_) { /* Optional telemetry must never interrupt site use. */ }
  }
  if (typeof window !== 'undefined' && typeof document !== 'undefined') {
    if (document.readyState === 'complete') startReloadObservation();
    else window.addEventListener('load', startReloadObservation, {once: true});
  }

  // Optional foreground-only telemetry. No browser fingerprint or account ID in storage/payload.
  const PWA_INSTANCE_KEY = 'blinq_pwa_instance_v1';
  const PWA_CONSENT_KEY = 'blinq_cookie_consent_v1';
  let pwaObservationStarted = false, pwaBusy = false, pwaLastAttempt = 0;
  function pwaPlatform() {
    const ua = navigator.userAgent || '', platform = navigator.userAgentData?.platform || navigator.platform || '';
    if (/Android/i.test(ua+' '+platform)) return 'android';
    if (/iPhone|iPad|iPod/i.test(ua+' '+platform) || (/Mac/i.test(platform) && navigator.maxTouchPoints > 1)) return 'ios';
    return /Windows|Win32|Mac|Linux|Chrome OS|CrOS/i.test(platform+' '+ua) ? 'desktop' : 'other';
  }
  async function observePwa() {
    if(pwaBusy)return;
    let acquired=false;
    try {
      if (config?.pwa_stats_enabled !== true || document.visibilityState !== 'visible' ||
          navigator.onLine === false || !session()?.access_token) return;
      if (localStorage.getItem(PWA_CONSENT_KEY) !== 'analytics') return;
      if (!(window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true)) return;
      const now = Date.now();
      if (now - pwaLastAttempt < 120000) return;
      let instance = localStorage.getItem(PWA_INSTANCE_KEY);
      if (!/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(instance || '')) {
        instance = crypto.randomUUID();
        localStorage.setItem(PWA_INSTANCE_KEY, instance);
      }
      pwaBusy = true; acquired=true; pwaLastAttempt = now;
      const asked = epoch(), active = await restore();
      // Recheck after asynchronous token restore; never send after logout, opt-out or backgrounding.
      if (epoch() !== asked || !active?.access_token || document.visibilityState !== 'visible' ||
          navigator.onLine === false || localStorage.getItem(PWA_CONSENT_KEY) !== 'analytics' ||
          !(window.matchMedia('(display-mode: standalone)').matches || navigator.standalone === true)) return;
      await json('/api/v1/telemetry/pwa-usage', {
        method:'POST', cache:'no-store', timeoutMs:3000,
        headers:{'X-Blinq-Access-Token':active.access_token},
        body: JSON.stringify({instance,platform:pwaPlatform(),consent:true})
      });
    } catch (_) { /* Optional, never block login or feed. */ }
    finally { if(acquired)pwaBusy = false; }
  }
  function startPwaObservation() {
    if (pwaObservationStarted || typeof document==='undefined' || config?.pwa_stats_enabled!==true) return;
    try {
      if (!(window.matchMedia('(display-mode: standalone)').matches || navigator.standalone===true)) return;
    } catch { return; }
    pwaObservationStarted = true;
    const run = () => {
      // Only installed, foreground app; wait beyond the critical startup path.
      setTimeout(observePwa, 4500);
      setInterval(observePwa, 30000);
      document.addEventListener('visibilitychange', () => {
        if (document.visibilityState === 'visible') setTimeout(observePwa, 1000);
      });
    };
    if (document.readyState==='complete') run();
    else window.addEventListener('load',run,{once:true});
  }

  window.BlinqAuth = {
    ttBoard, ttResults, handballBoard, handballResults,
    init, ensureReady, status, restore, signIn, signUp, resendVerification, reset, update, updateNavigationPreferences, reactivateFree, signOut, feed, feedDiagnostics, resultsPage, matchIntelligence, tournamentBrackets, adminTournamentBrackets,
    projectGroups, joinProjectGroup, leaveProjectGroup, insights, liveRadar, adminLiveRadar, adminLiveResults, adminDeleteLiveResult, adminHistoryRetention, adminCleanupHistory, markInsightRead,
    adminProjectGroups, adminCreateProjectGroup, adminUpdateProjectGroup, adminDeleteProjectGroup, adminAddProjectMember, adminRemoveProjectMember, adminSetProjectMemberPayment,
    adminInsights, adminCreateInsight, adminUpdateInsight, adminDeleteInsight, adminInfoResults, adminSettleInfoResult, adminDeleteInfoResult, adminInfoResultRetention, adminDeleteAllInfoResults,
    adminResultTestExclusions, adminSetResultTestExclusions,
    adminDiagnostics, adminApiCollection,
    adminQuotas, adminModelCalibration, adminModelLab, adminModelTraining, adminPickDiagnostics, adminOfferFlags, adminOfferShadow, adminUsers, adminAccountAudit, adminAccountTelemetry, adminPwaUsage, adminSetTelemetryRetention, adminClearTelemetry, adminSetAccountActivityRetention, adminClearAccountActivity, adminConfirmTelegramCleanup, adminUpdateAccess, adminUpdateMetadata, adminUpdateUserProfile, adminDeleteUser,
    runtimeUiConfig, contentNews, comparatorPlayers, comparatorCompare,
    bannerEvent, adminSaveUiConfig, adminUiSnapshots, adminUiSnapshot, pushConfig, pushPreferences, pushSubscribe, pushUnsubscribe, pushReminderTest, adminUploadMedia, adminUploadInsightMedia, insightMedia, clear,
    sessionStorageKeys, sessionEpochKey,
  };

  // A returning member: refresh the session, check the service and request the feed now. This file runs before the
  // stylesheets and app.js. The app joins the running request, or takes over one that finished before it asked.
  if (typeof document !== 'undefined' && document.readyState === 'loading' && session()) {
    init().catch(() => {});
    restore().then(start => {
      if (!start?.access_token) return;
      // The finished request belongs to the session that asked for it, never to whoever is signed in when it ends.
      const asked = {epoch: epoch(), token: start.access_token}, promise = feed();
      return promise.then(() => {
        if (feedJoined || signInFeed || epoch() !== asked.epoch || session()?.access_token !== asked.token) return;
        const ready = signInFeed = {...asked, promise};
        // Only the start may use it; a later refresh must read new data.
        setTimeout(() => { if (signInFeed === ready) signInFeed = null; }, 15000);
      });
    }).catch(() => {});
  }
})();
