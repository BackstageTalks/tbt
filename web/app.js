/* BlinQ visual revision: green-login-loader-20260924; public-green-backdrop-20260924 */
(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const state = { adminGuideOpen:false,adminLayoutView:'access',adminInsightsView:'messages',adminInfoResultsExpanded:false,adminInfoRetentionDays:0,adminHistoryRetention:null,adminHistoryRetentionLoading:false,adminHistoryRetentionError:'', feed: {upcoming:[],results:[],performance:{},history:{},model:null}, ui:null, uiSource:null, route:'predictions', page:0, showAll:false, authMode:'login', authEnabled:true, draftLoaded:false, selectedElement:'HERO_BANNER_1', adminPlan:'rookie', adminTab:'accounts', adminUsers:null, adminActivity:null, adminTelemetry:null, adminTelemetryLoading:false, adminTelemetryError:'', adminTelemetryExpanded:false, adminActivityLoading:false, adminActivityError:'', adminActivityExpanded:true, adminActivityView:'tg', adminActivitySearch:'', adminActivityActionBusy:false, adminUsersLoading:false, adminUsersError:'', adminDiagnostics:null, adminDiagnosticsLoading:false, adminCalibration:null, adminCalibrationLoading:false, adminCalibrationError:'', adminSelectedUser:null, adminUsersWarning:'', adminUserFilters:{q:'',plan:'all',status:'all',sort:'email',loginDate:''}, previewPlan:null, newsPool:[], bannerObserver:null, bannerTimers:new WeakMap(), runtimeConfigLoaded:false, uiStorageAvailable:null, uiRuntimeNotice:'', adminUiSnapshots:null, adminUiSnapshotsLoading:false, adminUiSnapshotsError:'', adminPreRestorePreview:null, resultsFilters:{category:'all',tour:'',surface:'',window:'today',dateFrom:'',dateTo:'',bettingDay:true}, resultsPage:0, resultsPageSize:50, marketPage:{top_daily:0,value:0,doubles:0,ace:0,sg:0}, dashboardVisibility:null, demoFeedBackup:null, demoMode:false, heroIndex:0, heroTimer:null, heroPaused:false, adminPreviewIndex:0, adminPreviewPaused:false, adminPreviewPinnedId:null, adminPreviewTimer:null, dailyHubTab:'daily', dailyHubExpanded:false, dashboardSearch:'', dailyHubTournament:'', dailyHubSelected:{daily:'',prime:'',top:'',value:'',ace:'',double_faults:'',games:'',sets:'',doubles:'',board:''}, insights:[], insightsUnread:0, insightsLoading:false, insightsStorageUnavailable:false, insightDrawerOpen:false, insightFilter:'all', insightChannel:'info', liveRadarTab:'comeback', adminInsights:null, adminInsightsLoading:false, adminInsightsError:'', adminInfoResults:null, adminInfoResultsLoading:false, adminInfoResultsError:'', adminLiveResults:null, adminLiveResultsLoading:false, adminLiveResultsError:'', adminInsightEditingId:'', adminLiveRadarStatus:null, adminLiveRadarLoading:false, userLiveRadarStatus:null, userLiveRadarLoading:false, liveRadarHeartbeat:null, privateUpdatesLastPoll:0, privateUpdatesBusy:false, presentationConfig:null, siteContent:null, pushConfig:null, pushBusy:false, projectGroups:[], projectGroupsLoading:false, projectGroupsError:'', activeProjectGroupId:'', adminProjectGroups:null, adminProjectGroupsLoading:false, adminProjectGroupsError:'', adminProjectGroupId:'' };
  const pageSize = () => innerWidth >= 1700 ? 6 : innerWidth >= 1450 ? 5 : innerWidth >= 1200 ? 4 : innerWidth >= 900 ? 3 : 1;
  const dashboardCardsPerPanel = () => 1; // v6.5.16: dashboard is a lightweight one-pick preview; See more opens 3–5 picks.
  const escapeHtml = value => String(value ?? '').replace(/[&<>'"]/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[ch]));
  const pct = value => `${(Number(value || 0) * (Number(value || 0) <= 1 ? 100 : 1)).toFixed(1)}%`;
  const number = (value, digits=3) => Number.isFinite(Number(value)) ? Number(value).toFixed(digits) : '—';
  // AUD-12: an invalid stored date must render '—', never throw RangeError.
  const validDate = value => value && Number.isFinite(new Date(value).getTime());
  const fmtTime = value => validDate(value) ? new Intl.DateTimeFormat(localeTag,{hour:'2-digit',minute:'2-digit',timeZone:'Europe/Bratislava'}).format(new Date(value)) : publicText('TBA');
  const fmtResultDate = value => validDate(value) ? new Intl.DateTimeFormat(localeTag,{day:'2-digit',month:'2-digit',year:'2-digit',timeZone:'Europe/Bratislava'}).format(new Date(value)).replace(/\s/g,'') : '—';
  const fmtDate = value => validDate(value) ? new Intl.DateTimeFormat(localeTag,{day:'2-digit',month:'short',year:'numeric',timeZone:'Europe/Bratislava'}).format(new Date(value)) : '—';
  const fmtCompactDate = value => {
    if(!value)return '—';
    const d=new Date(value);if(Number.isNaN(d.getTime()))return '—';
    const parts=new Intl.DateTimeFormat('en-GB',{day:'2-digit',month:'2-digit',year:'2-digit',timeZone:'Europe/Bratislava'}).formatToParts(d);
    const get=type=>parts.find(part=>part.type===type)?.value||'';
    return `${get('day')}.${get('month')}.${get('year')}`;
  };
  function timeDateHtml(value,wrapperClass='hub-time-stack'){
    return `<span class="${escapeHtml(wrapperClass)}"><strong>${escapeHtml(fmtTime(value))}</strong><small>${escapeHtml(fmtCompactDate(value))}</small></span>`;
  }
  const fmtToday = () => new Intl.DateTimeFormat(localeTag,{weekday:'short',day:'2-digit',month:'short',year:'numeric'}).format(new Date());
  const fmtClock = () => new Intl.DateTimeFormat(localeTag,{hour:'2-digit',minute:'2-digit',hour12:false}).format(new Date());
  const initials = name => String(name || 'B').trim().split(/\s+/).slice(0,2).map(x=>x[0]||'').join('').toUpperCase();
  const countryAlpha3To2 = {ALB:'AL',ARG:'AR',AUS:'AU',AUT:'AT',BEL:'BE',BGR:'BG',BIH:'BA',BLR:'BY',BRA:'BR',CAN:'CA',CHE:'CH',CHL:'CL',CHN:'CN',COL:'CO',CRO:'HR',CZE:'CZ',DEU:'DE',DEN:'DK',DOM:'DO',ECU:'EC',EGY:'EG',ESP:'ES',EST:'EE',FIN:'FI',FRA:'FR',GBR:'GB',GEO:'GE',GRC:'GR',HKG:'HK',HUN:'HU',IDN:'ID',IND:'IN',IRL:'IE',IRN:'IR',ISR:'IL',ITA:'IT',JPN:'JP',KAZ:'KZ',KOR:'KR',LBN:'LB',LTU:'LT',LUX:'LU',LVA:'LV',MAR:'MA',MDA:'MD',MEX:'MX',MKD:'MK',MNE:'ME',NLD:'NL',NOR:'NO',NZL:'NZ',PER:'PE',PHL:'PH',POL:'PL',PRT:'PT',ROU:'RO',RUS:'RU',SAU:'SA',SRB:'RS',SVK:'SK',SVN:'SI',SWE:'SE',THA:'TH',TUN:'TN',TUR:'TR',TPE:'TW',TWN:'TW',UKR:'UA',URY:'UY',USA:'US',UZB:'UZ',VEN:'VE',ZAF:'ZA'};
  const normalizeCountryCode = code => { const value=String(code||'').trim().toUpperCase(); if(/^[A-Z]{2}$/.test(value))return value; if(/^[A-Z]{3}$/.test(value)&&countryAlpha3To2[value])return countryAlpha3To2[value]; return ''; };
  const flagEmoji = code => { const value=normalizeCountryCode(code); if(!value)return ''; return [...value].map(ch=>String.fromCodePoint(127397+ch.charCodeAt(0))).join(''); };
  const flagAssetUrl = code => { const value=normalizeCountryCode(code); return value?`/assets/flags/${value.toLowerCase()}.png`:''; };
  function flagIconHtml(code, compact=false){
    const value=normalizeCountryCode(code);if(!value)return '';
    const src=flagAssetUrl(value),cls=compact?' country-flag hub-flag is-compact':' country-flag hub-flag';
    return `<span class="${cls.trim()}" title="${escapeHtml(value)}" aria-label="${escapeHtml(value)}"><img data-flag-image src="${escapeHtml(src)}" alt="" loading="lazy" referrerpolicy="no-referrer"><span class="country-flag-fallback" hidden>${escapeHtml(value)}</span></span>`;
  }
  function playerMetaHtml(rank,country,tour=''){
    const rankValue=Number(rank),rankText=Number.isFinite(rankValue)&&rankValue>0?`#${Math.trunc(rankValue)}`:'—';
    const tourText=String(tour||'').trim().toUpperCase();
    return `${flagIconHtml(country,true)}<span class="player-rank-number">${escapeHtml(rankText)}</span>${tourText?`<span class="player-rank-tour">${escapeHtml(tourText)}</span>`:''}`;
  }
  const safePhotoUrl = value => { const url=String(value||'').trim(); if(/^\/assets\/[A-Za-z0-9_.\/-]+(?:\?[A-Za-z0-9_=&.%-]+)?$/.test(url)&&!url.split('?')[0].split('/').includes('..'))return url; if(/^\/api\/v1\/(?:tournament-logo|player-image)\/[0-9]{1,12}$/.test(url))return url; if(/^\/api\/v1\/media\/[A-Za-z0-9._-]+(?:\?[A-Za-z0-9_=&.%-]+)?$/.test(url))return url; if(/^https:\/\//i.test(url)){try{const parsed=new URL(url);if(parsed.protocol==='https:'&&parsed.host&&!parsed.username&&!parsed.password)return parsed.href;}catch{}} return ''; };
  const safeUiAsset = value => { const url=String(value||'').trim(); if(!/^\/assets\/[A-Za-z0-9_.\/-]+$/.test(url)||url.split('/').includes('..'))return ''; return url; };
  const webPatch = () => String(document.querySelector('meta[name="blinq-web-patch"]')?.content||'736').trim();
  const versionedPlayerAsset = value => { const url=String(value||'').trim(); return /^\/assets\/(?:players\/|missing_foto_)/.test(url)?`${url}${url.includes('?')?'&':'?'}p=${encodeURIComponent(webPatch())}&photo-pairs=1`:url; };
  const avatarAssetSrc = value => { const url=safeUiAsset(value); return url ? `${url}?v=v6544` : ''; };
  function playerFallbackUrl(tour,gender=''){
    const key=String(tour||'').trim().toLowerCase();
    const g=String(gender||'').trim().toLowerCase();
    const map=state.ui?.assets?.player_fallback||{};
    const women=safeUiAsset(map.wta)||'/assets/missing_foto_w.webp';
    const men=safeUiAsset(map.atp)||'/assets/missing_foto_m.webp';
    const womenEvent=/(^|\s)w(?:15|25|35|50|75|100)(?:\s|$)|\bwta\b|\bwomen\b|\bwoman\b|\bfemale\b/i.test(key);
    if(g.startsWith('f')||g.startsWith('w')||womenEvent)return women;
    return men;
  }
  function playerPhotoSource(row,player,side=''){
    const key=String(side||'').trim();
    const presentation=player?.presentation&&typeof player.presentation==='object'?player.presentation:{};
    const candidates=[
      player?.photo_url,player?.image_url,player?.photo,player?.headshot_url,player?.avatar_url,
      player?.image,presentation?.photo_url,presentation?.image_url,presentation?.photo,presentation?.image,
      presentation?.headshot_url,presentation?.avatar_url,presentation?.cached_photo_url,
      key&&row?.[`${key}_photo_url`],key&&row?.[`${key}_image_url`],key&&row?.[`${key}_photo`],key&&row?.[`${key}_image`],key&&row?.[`${key}_headshot_url`],key&&row?.[`${key}_avatar_url`]
    ];
    for(const candidate of candidates){const safe=safePhotoUrl(candidate);if(safe)return safe;}
    return '';
  }
  function playerAvatarParts(photo,name,tour,gender=''){
    const safeBase=safePhotoUrl(photo);
    const fallbackBase=playerFallbackUrl(tour,gender);
    const actual=safeBase&&safeBase!==fallbackBase?versionedPlayerAsset(safeBase):'';
    const fallback=versionedPlayerAsset(fallbackBase);
    const initial=initials(name);
    const fallbackClass=fallbackBase.includes('missing_foto_w.webp')?'player-fallback-wta':'player-fallback-atp';
    return {actual,fallback,initial,fallbackClass};
  }
  function playerAvatarInnerHtml(parts){
    return `<span class="player-avatar-initials" aria-hidden="true">${escapeHtml(parts.initial)}</span>${parts.fallback?`<img class="player-avatar-fallback" data-player-fallback src="${escapeHtml(parts.fallback)}" alt="" loading="eager" decoding="async">`:''}${parts.actual?`<img class="player-avatar-photo" data-player-photo src="${escapeHtml(parts.actual)}" alt="" loading="lazy" decoding="async">`:''}`;
  }
  function playerAvatarHtml(photo,name,tour,gender='',wrapperClass='player-avatar'){
    const parts=playerAvatarParts(photo,name,tour,gender);
    const hasImage=Boolean(parts.fallback||parts.actual);
    return `<span class="${escapeHtml(wrapperClass)} layered-player-avatar ${parts.fallbackClass}${hasImage?' has-photo':''}">${playerAvatarInnerHtml(parts)}</span>`;
  }
  // Doubles teams are not individual players. Never use a team ID as an
  // individual portrait, and show both real member photos when available.
  function isDoublesRow(row){
    if(String(row?.prediction_family||'').toLowerCase()==='doubles')return true;
    if(/doubles/i.test(String(row?.market_type||row?.category||'')))return true;
    if([row?.player1,row?.player2].some(p=>Array.isArray(p?.members)&&p.members.length>=2))return true;
    return [row?.player1?.name,row?.player2?.name].every(n=>/\s[\/&]\s/.test(String(n||'')));
  }
  function doublesMembers(player){
    const members=Array.isArray(player?.members)?player.members.filter(m=>m&&typeof m==='object').slice(0,2):[];
    if(members.length===2)return members;
    const names=String(player?.name||'').split(/\s+[\/&]\s+/).map(n=>n.trim()).filter(Boolean);
    return names.length===2?names.map(name=>({name})):members;
  }
  function sideAvatarHtml(row,player,side,wrapperClass='hub-avatar'){
    const name=String(player?.name||'');
    if(!isDoublesRow(row)){
      const fallbackContext=[row?.tour,row?.tournament,row?.competition,row?.league].filter(Boolean).join(' ');
      return playerAvatarHtml(playerPhotoSource(row,player,side),name,fallbackContext,player?.gender||player?.sex||'',wrapperClass);
    }
    const members=doublesMembers(player);
    const personHtml=members.length===2?members.map(member=>{
      const photo=playerPhotoSource(null,member,'');
      const memberName=String(member.name||'');
      return '<span class="doubles-member-slot">'+
        (photo?playerAvatarHtml(photo,memberName,row?.tour,member?.gender||member?.sex||'','doubles-member-avatar')
              :'<span class="doubles-member-initials">'+escapeHtml(initials(memberName))+'</span>')+
        '</span>';
    }).join(''):'<span class="doubles-team-glyph" aria-hidden="true">2</span>';
    return '<span class="'+escapeHtml(wrapperClass)+' doubles-pair-avatar" role="img" aria-label="'+escapeHtml(name)+'">'+personHtml+'</span>';
  }
  function applyPlayerAvatarHost(host,photo,name,tour,gender=''){
    if(!host)return;
    const parts=playerAvatarParts(photo,name,tour,gender);
    host.classList.remove('has-photo','player-fallback-wta','player-fallback-atp','using-fallback','using-initials');
    host.classList.add('layered-player-avatar',parts.fallbackClass);
    if(parts.fallback||parts.actual)host.classList.add('has-photo');
    host.innerHTML=playerAvatarInnerHtml(parts);
  }
  function handleAssetImageError(event){
    const img=event?.target;
    if(!(img instanceof HTMLImageElement))return;
    if(img.matches('[data-flag-image]')){
      img.hidden=true;
      const fallback=img.nextElementSibling;
      if(fallback)fallback.hidden=false;
      return;
    }
    if(img.matches('[data-tournament-logo]')){
      const host=img.parentElement;
      if(host)host.classList.add('logo-failed');
      img.remove();
      return;
    }
    if(img.matches('[data-player-photo]')){
      img.hidden=true;
      const host=img.parentElement;
      if(host)host.classList.add('using-fallback');
      return;
    }
    if(img.matches('[data-player-fallback]')){
      const host=img.parentElement;
      // An Admin-configured fallback can point to an old or missing asset.
      // Retry the shipped local ATP/WTA fallback once before showing initials.
      const localFallback=host?.classList.contains('player-fallback-wta')
        ?'/assets/missing_foto_w.webp':'/assets/missing_foto_m.webp';
      // Even the shipped fallback can fail once due to a transient/cached 404.
      // Give it one versioned re-fetch before exposing the initials layer.
      if(img.dataset.localFallbackRetry!=='1'){
        img.dataset.localFallbackRetry='1';
        img.hidden=false;
        img.src=versionedPlayerAsset(localFallback)+'&retry=1';
        return;
      }
      img.hidden=true;
      if(host){
        host.classList.remove('has-photo','using-fallback');
        host.classList.add('using-initials');
      }
    }
  }
  function handleAssetImageLoad(event){
    const img=event?.target;
    if(!(img instanceof HTMLImageElement)||!img.matches('[data-player-fallback]'))return;
    const host=img.parentElement;
    img.hidden=false;
    if(host){
      host.classList.remove('using-initials');
      host.classList.add('has-photo');
    }
  }
  document.addEventListener('error',handleAssetImageError,true);
  document.addEventListener('load',handleAssetImageLoad,true);
  // Layered avatar contract: real photo -> local ATP/WTA fallback -> initials.
  // The fallback stays mounted underneath the real photo, so a cached/late 404
  // can never leave the avatar blank or require a second asynchronous src swap.
  function accountAvatarUrl(account){
    const admin=Boolean(account?.is_admin||String(account?.role||'').toLowerCase()==='admin');
    const configuredPlan=String(state.ui?.assets?.admin_avatar_plan||'goat').trim().toLowerCase();
    const plan=admin?configuredPlan:String(account?.plan||'').trim().toLowerCase();
    const variant=String(account?.avatar_variant||'').trim().toLowerCase();
    const entry=state.ui?.assets?.account_avatars?.[plan];
    if(!entry||typeof entry!=='object')return '';
    if(entry.default)return avatarAssetSrc(entry.default);
    return ['m','w'].includes(variant)?avatarAssetSrc(entry[variant]):avatarAssetSrc(entry.m||entry.w);
  }
  function accountAvatarFallback(account){
    return account?.is_admin||String(account?.role||'').toLowerCase()==='admin'?'♛':initials(account?.name||account?.email||'B');
  }
  function setAccountAvatar(host,account){
    if(!host)return;
    const fallback=accountAvatarFallback(account);
    const src=accountAvatarUrl(account);
    host.textContent=fallback;host.classList.remove('has-photo');
    if(!src)return;
    const img=document.createElement('img');img.src=src;img.alt='';img.loading='eager';
    img.addEventListener('error',()=>{host.classList.remove('has-photo');host.textContent=fallback},{once:true});
    host.textContent='';host.classList.add('has-photo');host.appendChild(img);
  }
  const playerMetaLabel = (rank,country) => [normalizeCountryCode(country),Number.isFinite(Number(rank))&&Number(rank)>0?`#${Math.trunc(Number(rank))}`:''].filter(Boolean).join(' ');
  const confidenceBand = p => p >= .80 ? 'very-high' : p >= .70 ? 'high' : p >= .60 ? 'medium' : 'low';
  const confidenceLabel = band => publicText(band==='very-high'?'VERY HIGH':String(band||'MODEL').toUpperCase());
  function remainingLabel(value){
    if(!value)return '';
    const ms=new Date(value).getTime()-Date.now();if(!Number.isFinite(ms)||ms<=0)return publicText('ending');
    const hours=Math.ceil(ms/3600000),days=Math.floor(hours/24),rest=hours%24;
    return publicText(days?`${days}d ${rest}h`:`${hours}h`);
  }

  async function getJSON(url,{timeoutMs=4000}={}) {
    const controller=typeof AbortController!=='undefined'?new AbortController():null;
    let timer=null;
    if(controller&&Number(timeoutMs)>0)timer=setTimeout(()=>controller.abort(),Math.max(250,Number(timeoutMs)||4000));
    try{
      const response=await fetch(url,{headers:{Accept:'application/json'},cache:'no-store',signal:controller?.signal});
      const data=await response.json().catch(()=>({}));
      if(!response.ok)throw new Error(data.error||`HTTP ${response.status}`);
      return data;
    }catch(error){
      if(error?.name==='AbortError'){const timeout=new Error(`Request timed out: ${url}`);timeout.code='UI_REQUEST_TIMEOUT';throw timeout;}
      throw error;
    }finally{if(timer)clearTimeout(timer);}
  }

  const clone = value => JSON.parse(JSON.stringify(value));
  function mergeConfig(base, override){
    if(Array.isArray(override)) return clone(override);
    if(!override || typeof override!=='object') return override===undefined?clone(base):override;
    const out=(base && typeof base==='object' && !Array.isArray(base))?clone(base):{};
    Object.entries(override).forEach(([key,value])=>{
      if(value && typeof value==='object' && !Array.isArray(value)) out[key]=mergeConfig(out[key],value);
      else out[key]=clone(value);
    });
    return out;
  }
  const accessStates = ['active','locked','blurred','hidden'];
  const membershipHierarchy = ['rookie','pro','elite','legend','goat'];
  const accessContexts = ['expired',...membershipHierarchy];
  const requestedLocale = String(new URLSearchParams(location.search).get('lang')||'').toLowerCase();
  // v6.5.13: the public site is Slovak-first. Czech and English are optional public mutations.
  // Internal identifiers, API payloads and Admin remain English.
  const locale = ['sk','cz','en'].includes(requestedLocale) ? requestedLocale : 'sk';
  const localeTag = ({sk:'sk-SK',cz:'cs-CZ',en:'en-GB'})[locale] || 'sk-SK';
  document.documentElement.lang = locale==='cz' ? 'cs' : locale;
  const PUBLIC_TRANSLATIONS = {
    // English also translates legacy Slovak release/CMS strings. This keeps old
    // published runtime content readable while new public copy uses English as
    // the neutral source language for SK/CZ translation.
    en: {
      'Preskočiť na obsah':'Skip to content','BlinQ potrebuje JavaScript.':'BlinQ requires JavaScript.','Dostupné od ELITE':'Available from ELITE','Upgrade pre plný prístup.':'Upgrade for full access.',
      'Načítavam BlinQ Intelligence':'Loading BlinQ Intelligence','Načítavam model · dáta · dnešné predikcie':'Loading model · data · today’s predictions','Hlavná navigácia':'Main navigation','Rýchla navigácia':'Quick navigation',
      'Predikcie':'Predictions','Účet':'Account','Člen':'Member','Aktívne':'Active','Admin centrum':'Admin center','Otvoriť menu účtu':'Open account menu','Odhlásiť sa':'Sign out','Ukončiť reláciu':'End this session','TENISOVÁ ANALYTIKA':'TENNIS INTELLIGENCE','Prehľad':'Dashboard','BlinQ prehľad':'BlinQ overview',
      'Dnešné predikcie':'Today’s predictions','Dnešný výber':'Today’s selection','TOP · VALUE · jeden board':'TOP · VALUE · one board','Zobraziť celú ponuku':'Show full offer','V tejto kategórii zatiaľ nie sú dostupné predikcie.':'No predictions are available in this category yet.',
      'BlinQ Telegram skupiny':'BlinQ Telegram groups','Telegram skupiny':'Telegram groups','Oficiálne BlinQ kanály pre komunitu, VIP obsah a prevádzkové informácie.':'Official BlinQ channels for the community, VIP content and service updates.',
      'Novinky, diskusia a oznámenia z BlinQ.':'News, discussion and BlinQ announcements.','Extra info picky a prémiové upozornenia pre ELITE a vyššie úrovne.':'Extra info picks and premium alerts for ELITE and higher tiers.','Otvoriť Telegram':'Open Telegram','Otvoriť VIP skupinu':'Open VIP group','KOMUNITA':'COMMUNITY',
      'Doplň odkaz v Admin → Telegram':'Add the link in Admin → Telegram','Vyžaduje ELITE':'Requires ELITE','Všetky systémy funkčné':'All systems operational','Aktualizácia modelu: —':'Model update: —','JAZYK':'LANGUAGE','Zavrieť':'Close','Zavrieť BlinQ Insights':'Close BlinQ Insights',
      'Prihlás sa do svojho analytického priestoru':'Sign in to your analytics workspace','Súhlasím s':'I agree to','a beriem na vedomie':'and acknowledge','Telegram prezývka':'Telegram nickname','Zadaj svoj e-mail':'Enter your email','Heslo':'Password','Zadaj svoje heslo':'Enter your password','Zobraziť':'Show','Súhlasím s':'I agree to','Podmienkami používania':'Terms of Use','a beriem na vedomie':'and acknowledge','Ochranu súkromia':'Privacy Policy',
      'Prihlásiť sa':'Sign in','Vytvoriť účet':'Create account','Zabudnuté heslo':'Forgot password','Poslať overovací e-mail znova':'Resend verification email','Súkromie a cookies':'Privacy and cookies','Viac o cookies':'More about cookies','Iba nevyhnutné':'Essential only','Povoliť analytiku':'Allow analytics',
      'Zavrieť účet':'Close account','Analýza zápasu':'Match analysis','Zavrieť detail':'Close detail','Naša predikcia':'Our prediction','Detail →':'Details →','TOP a VALUE predikcie v jednom rýchlom dátovom boarde.':'TOP and VALUE predictions in one fast data board.',
      'ČAS':'TIME','TURNAJ':'TOURNAMENT','ZÁPAS':'MATCH','PREDIKCIA':'PREDICTION','KURZ':'ODDS','PROJEKCIA':'PROJECTION','ISTOTA':'CONFIDENCE'
    },
    sk: {
      'Skip to content':'Preskočiť na obsah','Close navigation':'Zavrieť navigáciu','Open navigation':'Otvoriť navigáciu',
      'Main navigation':'Hlavná navigácia','Quick navigation':'Rýchla navigácia','Language versions':'Jazykové verzie',
      'Dashboard':'Prehľad','Prime Predictions':'ACCA','Comebacks':'ACCA','ACCA':'ACCA','TOP Predictions':'TOP','Value Predictions':'Value','Doubles':'Štvorhra','Ace Predictions':'Esá','S/G Predictions':'Sety / hry','Results':'Výsledky',
      'Plans':'Plány','Upgrade':'Upgrade','Level':'Úroveň','Remaining':'Zostáva','Account':'Účet','Account & membership':'Účet a členstvo','Profile, access and plans':'Profil, prístup a plány','Sign out':'Odhlásiť sa','End this session':'Ukončiť túto reláciu',
      'Sign in to your analytics workspace':'Prihlás sa do svojho analytického priestoru','Get access':'Získaj prístup','Restore your access':'Obnov svoj prístup','Set a new password':'Nastav nové heslo',
      'Welcome back.':'Vitaj späť.','Sign in to your tennis intelligence workspace.':'Prihlás sa do svojho tenisového analytického priestoru.','Create your BlinQ account.':'Vytvor si účet BlinQ.','Create an account to access your BlinQ workspace.':'Vytvor si účet a získaj prístup do BlinQ.','Restore access.':'Obnov prístup.','We will send a password recovery link to your email.':'Na e-mail ti pošleme odkaz na obnovenie hesla.','Set a new password.':'Nastav nové heslo.','Choose a password with at least eight characters.':'Zvoľ heslo s minimálne ôsmimi znakmi.',
      'Display name':'Zobrazované meno','Email':'E-mail','Password':'Heslo','Enter your email':'Zadaj svoj e-mail','Enter your password':'Zadaj svoje heslo','Show':'Zobraziť','Hide':'Skryť','Show password':'Zobraziť heslo','Hide password':'Skryť heslo','Sign in':'Prihlásiť sa','Create account':'Vytvoriť účet','Back to sign in':'Späť na prihlásenie','Forgot password':'Zabudnuté heslo','Resend verification email':'Poslať overovací e-mail znova','Send recovery link':'Poslať odkaz na obnovu','Save password':'Uložiť heslo','Working…':'Pracujem…','Authentication is temporarily unavailable.':'Prihlasovanie je dočasne nedostupné.',
      'Verification email sent. Open the link in your inbox, then sign in.':'Overovací e-mail bol odoslaný. Otvor odkaz v správe a potom sa prihlás.','Your email is not verified yet. Open the verification link or resend the email.':'Tvoj e-mail ešte nie je overený. Otvor overovací odkaz alebo si pošli e-mail znova.','Verify your email before opening BlinQ. You can resend the verification email below.':'Pred otvorením BlinQ over svoj e-mail. Overovací e-mail si môžeš poslať znova nižšie.','Sending verification email…':'Odosielam overovací e-mail…','Verification email sent again. Check your inbox and spam folder.':'Overovací e-mail bol odoslaný znova. Skontroluj doručenú poštu aj spam.','If the account exists, check your email for the recovery link.':'Ak účet existuje, skontroluj e-mail s odkazom na obnovu.',
      'Your account':'Tvoj účet','YOUR ACCOUNT':'TVOJ ÚČET','CURRENT ACCESS':'AKTUÁLNY PRÍSTUP','Email verified':'E-mail overený','Email not verified':'E-mail nie je overený','Legacy admin · verify email':'Legacy admin · over e-mail','Telegram nick':'Telegram prezývka','Avatar style':'Typ avatara','Default':'Predvolený','Male':'Muž','Female':'Žena','Save profile':'Uložiť profil','Reset password':'Obnoviť heslo','Saving…':'Ukladám…','Profile updated.':'Profil bol uložený.','Sending recovery email…':'Odosielam e-mail na obnovu…','Password reset email sent.':'E-mail na obnovu hesla bol odoslaný.','BLINQ MEMBERSHIP':'BLINQ ČLENSTVO','Available plans':'Dostupné plány','Choose the access level that fits your workflow. Plans without an active checkout stay visible but cannot be purchased online yet.':'Vyber si úroveň prístupu. Plány bez aktívnej platby zostávajú viditeľné, ale zatiaľ ich nemožno kúpiť online.','Current plan':'Aktuálny plán','CURRENT PLAN':'AKTUÁLNY PLÁN','INVITE ONLY':'LEN NA POZVÁNKU','Invite only':'Len na pozvánku','Request invite':'Požiadať o pozvánku','Open plan':'Otvoriť plán','Lifetime access':'Doživotný prístup','Active':'Aktívne','No active access':'Bez aktívneho prístupu','Rookie Trial':'Rookie','Lifetime':'Doživotne','Active membership':'Aktívne členstvo','Expired':'Platnosť skončila','Access':'Prístup','Validity':'Platnosť','Member since':'Člen od','Security':'Zabezpečenie','Verified email':'Overený e-mail','Legacy admin access':'Legacy admin prístup','Verification required':'Vyžaduje sa overenie',
      'LIVE · Connecting…':'LIVE · Pripájam…','Auto-refresh on':'Automatické obnovenie zapnuté','Refresh':'Obnoviť','Live · updated':'Live · aktualizované','picks':'predikcií','published':'publikovaných','settled':'vyhodnotených','See more':'Zobraziť viac','See more →':'Zobraziť viac →','Loading ACCA…':'Načítavam ACCA…','All Tours':'Všetky okruhy','All Tournaments':'Všetky turnaje','All Surfaces':'Všetky povrchy','All Confidence':'Všetky úrovne istoty',
      'Unlock this pick':'Odomkni túto predikciu','Upgrade to unlock →':'Upgrade pre odomknutie →','Model signal':'Signál modelu','Overall performance':'Celková výkonnosť','Surface strength':'Sila na povrchu','Recent form':'Aktuálna forma','Head to head':'Vzájomné zápasy','Current market snapshot':'Aktuálny stav trhu','Odds':'Kurz','Model edge':'Výhoda modelu','Model signals':'Signály modelu','supports pick':'podporuje predikciu','counter-signal':'protisignál','No secondary signals are available.':'Nie sú dostupné žiadne sekundárne signály.','History':'História','Surface':'Povrch','Data depth':'Hĺbka dát',
      'Category':'Kategória','All published':'Všetky publikované','Tour':'Okruh','Period':'Obdobie','All time':'Celé obdobie','24 hours':'24 hodín','7 days':'7 dní','30 days':'30 dní','90 days':'90 dní','Date':'Dátum','Match':'Zápas','Pick':'Predikcia','Probability':'Pravdepodobnosť','Result':'Výsledok','Units':'Jednotky','WON':'VÝHRA','LOST':'PREHRA','VOID':'VOID','Record':'Bilancia','Hit rate':'Úspešnosť','ROI':'ROI','Vyhodnotené predikcie':'Vyhodnotené predikcie','Observed results':'Pozorované výsledky','Lower is better':'Nižšie je lepšie','Probability quality':'Kvalita pravdepodobnosti',
      'TENNIS INTELLIGENCE':'TENISOVÁ ANALYTIKA','MATCH WINNER':'VÍŤAZ ZÁPASU','CONFIDENCE FIRST':'ISTOTA NA PRVOM MIESTE','VALUE EDGE':'VALUE VÝHODA','SETTLED PREDICTIONS':'VYHODNOTENÉ PREDIKCIE','BLINQ MEMBERS':'BLINQ ČLENSTVO','LEARN':'INFO','How BlinQ Works':'Ako funguje BlinQ','Methodology':'Metodika','Model & Data':'Model a dáta','Responsible Use':'Zodpovedné používanie',
      'ACCA rule':'Pravidlo ACCA','TOP Predictions rule':'Pravidlo TOP predikcií','Value rule':'Pravidlo Value','Doubles model':'Model štvorhry','Aces / Double Faults':'Esá / dvojchyby','Sets / Games':'Sety / hry','Prediction without odds.':'Predikcia bez kurzu.','No published data are available for this section yet.':'Pre túto sekciu zatiaľ nie sú dostupné publikované dáta.','No ACCA predictions available yet. This board updates automatically when new predictions qualify.':'Tipy ACCA zatiaľ nie sú dostupné. Prehľad sa automaticky aktualizuje, keď sa kvalifikujú nové predikcie.','No TOP predictions available yet. New qualifying predictions appear automatically.':'TOP predikcie zatiaľ nie sú dostupné. Nové kvalifikované predikcie sa zobrazia automaticky.','No Value predictions available yet. We are waiting for qualifying opportunities.':'Value predikcie zatiaľ nie sú dostupné. Čakáme na kvalifikované príležitosti.','No Doubles predictions have been published yet.':'Predikcie pre štvorhru zatiaľ neboli publikované.','No Ace predictions available yet. New predictions appear automatically.':'Predikcie pre esá zatiaľ nie sú dostupné. Nové predikcie sa zobrazia automaticky.','No Sets / Games predictions available yet. New predictions appear automatically.':'Predikcie pre sety / hry zatiaľ nie sú dostupné. Nové predikcie sa zobrazia automaticky.','No settled published predictions match these filters yet.':'Týmto filtrom zatiaľ nezodpovedajú žiadne vyhodnotené publikované predikcie.','No upcoming tournament coverage is currently published.':'Momentálne nie je publikované pokrytie nadchádzajúcich turnajov.','No upcoming players are currently published.':'Momentálne nie sú publikovaní žiadni nadchádzajúci hráči.',
      'BlinQ Prediction':'BlinQ predikcia','Prime predictions':'ACCA','ACCA predictions':'ACCA','TOP predictions':'TOP','Value predictions':'Value','Štvorhra':'Štvorhra','Esá':'Esá','Sety / hry':'Sety / hry','Výsledky':'Výsledky',
      'LANGUAGE':'JAZYK','Live model':'Live model','Production feed':'Produkčný feed','This data is provided for informational and analytical purposes only. Powered by BackstageTalks Statistical Engine.':'Tieto dáta slúžia iba na informačné a analytické účely. Powered by BackstageTalks Statistical Engine.',
      'More published predictions':'Viac publikovaných predikcií','Full card details':'Kompletné detaily karty','See all access':'Prístup ku všetkým predikciám','View membership options →':'Zobraziť možnosti členstva →','UNLOCK MORE WITH BLINQ':'ODOMKNI VIAC S BLINQ',
      'Tennis insights for a smarter tomorrow.':'Tenisové dáta pre lepšie rozhodnutia.','COMMUNITY':'KOMUNITA','Join our Telegram Community':'Pridaj sa do Telegram komunity','News · Predictions · Discussions':'Novinky · Predikcie · Diskusie','JOIN':'PRIDAŤ SA','Premium Predictions':'Prémiové predikcie','Higher value. Better decisions.':'Vyššia hodnota. Lepšie rozhodnutia.','OPEN':'OTVORIŤ','RESULTS & STATS':'VÝSLEDKY A ŠTATISTIKY','Track performance':'Sleduj výkonnosť','Transparent. Verified.':'Transparentné. Overené.','VIEW':'ZOBRAZIŤ','Data. Analysis.':'Dáta. Analýza.','Better Decisions.':'Lepšie rozhodnutia.','Advanced tennis intelligence for informed players.':'Pokročilá tenisová analytika pre informované rozhodnutia.','Join the BlinQ':'Pridaj sa do BlinQ','Telegram Community':'Telegram komunity','Track performance.':'Sleduj výkonnosť.','Stay informed.':'Maj prehľad.','Transparent model results and published statistics.':'Transparentné výsledky modelu a publikované štatistiky.','SEE RESULTS':'VÝSLEDKY','BLINQ NEWS':'BLINQ NOVINKY','Updates & releases':'Novinky a aktualizácie','Product news and new features.':'Novinky produktu a nové funkcie.','BLINQ PARTNER':'BLINQ PARTNER','Your campaign.':'Tvoja kampaň.','Your message.':'Tvoja správa.','Assign a campaign, image, link and schedule in Admin.':'V Adminovi nastav kampaň, obrázok, odkaz a časovanie.',
      'Incorrect email or password.':'Nesprávny e-mail alebo heslo.','An account with this email already exists.':'Účet s týmto e-mailom už existuje.','Choose a stronger password with at least eight characters.':'Zvoľ silnejšie heslo s minimálne ôsmimi znakmi.','Enter a valid email address.':'Zadaj platnú e-mailovú adresu.','Too many attempts. Try again later.':'Príliš veľa pokusov. Skús to neskôr.','This account has been disabled.':'Tento účet bol deaktivovaný.','Verify your email before opening the BlinQ workspace.':'Pred otvorením BlinQ over svoj e-mail.','Your session expired. Sign in again.':'Tvoja relácia vypršala. Prihlás sa znova.','Your session is no longer valid. Sign in again.':'Tvoja relácia už nie je platná. Prihlás sa znova.',
      '✓ Email verified':'✓ E-mail overený','! Email not verified':'! E-mail nie je overený','! Legacy admin · verify email':'! Legacy admin · over e-mail','← Dashboard':'← Prehľad','Loading current model predictions…':'Načítavam aktuálne predikcie modelu…','Data could not be refreshed. Please try again.':'Dáta sa nepodarilo obnoviť. Skús to znova.','Published data is older than 12 hours. Check prediction creation times before evaluating them.':'Publikované dáta sú staršie ako 12 hodín. Pred vyhodnotením skontroluj čas vytvorenia predikcií.','Managed manually':'Spravované manuálne','Production feed':'Produkčný feed','Production':'Produkcia','Member':'Člen','BlinQ User':'Používateľ BlinQ',
      'ACCA Prediction':'ACCA','Value Prediction':'Value predikcia','Ace / DF Prediction':'Predikcia es / dvojchýb','Set / Game Prediction':'Predikcia setu / hry','TOP Prediction':'TOP predikcia','Sets Prediction':'Predikcia setov','Games Prediction':'Predikcia hier','Ace / DF Prediction detail':'Predikcia es / dvojchýb','Prediction':'Predikcia','Prediction only · no odds':'Predikcia bez kurzu','Baseline':'Základ','Gap':'Rozdiel','Score':'Skóre','Opponent prediction':'Predikcia súpera','Data':'Dáta','games':'hier','proj.':'proj.','MODEL':'MODEL','VERY HIGH':'VEĽMI VYSOKÁ','HIGH':'VYSOKÁ','MEDIUM':'STREDNÁ','LOW':'NÍZKA','PREDICTION':'PREDIKCIA',
      'No published predictions are available in this section yet.':'V tejto sekcii zatiaľ nie sú dostupné publikované predikcie.','Data not connected':'Dáta nie sú pripojené','No demo or fabricated predictions are shown.':'Nezobrazujú sa žiadne demo ani vymyslené predikcie.',
      'Entry access to the BlinQ workspace.':'Základný prístup do BlinQ.','Start with BlinQ':'Začni s BlinQ','Core predictions':'Hlavné predikcie','Core predictions + expanded daily board.':'Hlavné predikcie a rozšírený denný prehľad.','Advanced analytics':'Pokročilá analytika','Expanded analytical access for users who follow more matches and context.':'Rozšírený analytický prístup pre používateľov, ktorí sledujú viac zápasov a kontextu.','Maximum public access':'Najvyšší verejný prístup','The highest publicly available BlinQ tier.':'Najvyššia verejne dostupná úroveň BlinQ.','Private all-access':'Súkromný plný prístup','Lifetime access · All BlinQ features. Private top-tier access for selected members.':'Doživotný prístup · Všetky funkcie BlinQ. Súkromná najvyššia úroveň pre vybraných členov.','Choose Rookie':'Vybrať Rookie','Upgrade to PRO':'Prejsť na PRO','Choose Elite':'Vybrať Elite','Choose Legend':'Vybrať Legend',
      'Tournament':'Turnaj','Market':'Trh','Prediction pick':'Predikcia','Pred.':'Pred.','Opponent prediction':'Predikcia súpera','Overall sample':'Celková vzorka','Surface sample':'Vzorka na povrchu','Avg Odds':'Priem. kurz','Sample':'Vzorka','Accuracy':'Presnosť','Log loss':'Log loss','Brier score':'Brier skóre','Published and scored':'Publikované a vyhodnotené','filtered settled sample':'filtrovaná vyhodnotená vzorka','no issued odds':'bez publikovaných kurzov','flat 1u on issued odds':'výpočet pri 1u na publikovaných kurzoch','profit · flat 1u stake':'zisk · výpočet pri 1u','settled published rows':'vyhodnotené publikované záznamy','Production artifact':'Produkčný artefakt','Chronological holdout':'Chronologický holdout','Evaluation report':'Vyhodnocovací report','Negative is better':'Záporné je lepšie','Data window':'Dátové obdobie','Model':'Model',
      'TBA':'Bude určené','ending':'končí'
    },
    cz: {
      'Preskočiť na obsah':'Přeskočit na obsah','BlinQ potrebuje JavaScript.':'BlinQ potřebuje JavaScript.','Dostupné od ELITE':'Dostupné od ELITE','Upgrade pre plný prístup.':'Upgrade pro plný přístup.',
      'Načítavam BlinQ Intelligence':'Načítám BlinQ Intelligence','Načítavam model · dáta · dnešné predikcie':'Načítám model · data · dnešní predikce','Hlavná navigácia':'Hlavní navigace','Rýchla navigácia':'Rychlá navigace',
      'Predikcie':'Predikce','Účet':'Účet','Člen':'Člen','Aktívne':'Aktivní','Admin centrum':'Admin centrum','Otvoriť menu účtu':'Otevřít menu účtu','Odhlásiť sa':'Odhlásit se','Ukončiť reláciu':'Ukončit relaci','TENISOVÁ ANALYTIKA':'TENISOVÁ ANALYTIKA','Prehľad':'Přehled','BlinQ prehľad':'BlinQ přehled',
      'Dnešné predikcie':'Dnešní predikce','Dnešný výber':'Dnešní výběr','TOP · VALUE · jeden board':'TOP · VALUE · jeden board','Zobraziť celú ponuku':'Zobrazit celou nabídku','V tejto kategórii zatiaľ nie sú dostupné predikcie.':'V této kategorii zatím nejsou dostupné predikce.',
      'BlinQ Telegram skupiny':'BlinQ Telegram skupiny','Telegram skupiny':'Telegram skupiny','Oficiálne BlinQ kanály pre komunitu, VIP obsah a prevádzkové informácie.':'Oficiální BlinQ kanály pro komunitu, VIP obsah a provozní informace.',
      'Novinky, diskusia a oznámenia z BlinQ.':'Novinky, diskuse a oznámení z BlinQ.','Extra info picky a prémiové upozornenia pre ELITE a vyššie úrovne.':'Extra info tipy a prémiová upozornění pro ELITE a vyšší úrovně.','Otvoriť Telegram':'Otevřít Telegram','Otvoriť VIP skupinu':'Otevřít VIP skupinu','KOMUNITA':'KOMUNITA',
      'Doplň odkaz v Admin → Telegram':'Doplň odkaz v Admin → Telegram','Všetky systémy funkčné':'Všechny systémy funkční','Aktualizácia modelu: —':'Aktualizace modelu: —','JAZYK':'JAZYK','Zavrieť':'Zavřít','Zavrieť BlinQ Insights':'Zavřít BlinQ Insights',
      'Prihlás sa do svojho analytického priestoru':'Přihlas se do svého analytického prostoru','Súhlasím s':'Souhlasím s','a beriem na vedomie':'a beru na vědomí','Telegram prezývka':'Telegram přezdívka','Zadaj svoj e-mail':'Zadej svůj e-mail','Heslo':'Heslo','Zadaj svoje heslo':'Zadej své heslo','Zobraziť':'Zobrazit','Podmienkami používania':'Podmínkami používání','Ochranu súkromia':'Ochranu soukromí',
      'Prihlásiť sa':'Přihlásit se','Vytvoriť účet':'Vytvořit účet','Zabudnuté heslo':'Zapomenuté heslo','Poslať overovací e-mail znova':'Poslat ověřovací e-mail znovu','Súkromie a cookies':'Soukromí a cookies','Viac o cookies':'Více o cookies','Iba nevyhnutné':'Pouze nezbytné','Povoliť analytiku':'Povolit analytiku',
      'Zavrieť účet':'Zavřít účet','Analýza zápasu':'Analýza zápasu','Zavrieť detail':'Zavřít detail','Naša predikcia':'Naše predikce','Detail →':'Detail →','TOP a VALUE predikcie v jednom rýchlom dátovom boarde.':'TOP a VALUE predikce v jednom rychlém datovém přehledu.',
      'Skip to content':'Přeskočit na obsah','Dashboard':'Přehled','Prime Predictions':'ACCA','Comebacks':'ACCA','ACCA':'ACCA','TOP Predictions':'TOP','Value Predictions':'Value','Doubles':'Čtyřhra','Ace Predictions':'Esa','S/G Predictions':'Sety / hry','Results':'Výsledky','Plans':'Plány','Level':'Úroveň','Remaining':'Zbývá','Account':'Účet','Account & membership':'Účet a členství','Profile, access and plans':'Profil, přístup a plány','Sign out':'Odhlásit se','End this session':'Ukončit tuto relaci',
      'Sign in to your analytics workspace':'Přihlas se do svého analytického prostoru','Get access':'Získej přístup','Restore your access':'Obnov svůj přístup','Set a new password':'Nastav nové heslo',
      'Welcome back.':'Vítej zpět.','Sign in to your tennis intelligence workspace.':'Přihlas se do svého tenisového analytického prostoru.','Create your BlinQ account.':'Vytvoř si účet BlinQ.','Create an account to access your BlinQ workspace.':'Vytvoř si účet a získej přístup do BlinQ.','Restore access.':'Obnov přístup.','We will send a password recovery link to your email.':'Na e-mail ti pošleme odkaz pro obnovu hesla.','Set a new password.':'Nastav nové heslo.','Choose a password with at least eight characters.':'Zvol heslo s minimálně osmi znaky.','Email':'E-mail','Password':'Heslo','Enter your email':'Zadej svůj e-mail','Enter your password':'Zadej své heslo','Show':'Zobrazit','Hide':'Skrýt','Show password':'Zobrazit heslo','Hide password':'Skrýt heslo','Sign in':'Přihlásit se','Create account':'Vytvořit účet','Back to sign in':'Zpět na přihlášení','Forgot password':'Zapomenuté heslo','Resend verification email':'Poslat ověřovací e-mail znovu','Send recovery link':'Poslat odkaz pro obnovu','Save password':'Uložit heslo',
      'Your account':'Tvůj účet','YOUR ACCOUNT':'TVŮJ ÚČET','CURRENT ACCESS':'AKTUÁLNÍ PŘÍSTUP','Email verified':'E-mail ověřen','Email not verified':'E-mail není ověřen','Telegram nick':'Telegram přezdívka','Avatar style':'Typ avatara','Default':'Výchozí','Male':'Muž','Female':'Žena','Save profile':'Uložit profil','Reset password':'Obnovit heslo','BLINQ MEMBERSHIP':'BLINQ ČLENSTVÍ','Available plans':'Dostupné plány','Current plan':'Aktuální plán','CURRENT PLAN':'AKTUÁLNÍ PLÁN','INVITE ONLY':'JEN NA POZVÁNKU','Invite only':'Jen na pozvánku','Request invite':'Požádat o pozvánku','Lifetime access':'Doživotní přístup','Active':'Aktivní','No active access':'Bez aktivního přístupu','Rookie Trial':'Rookie','Lifetime':'Doživotně','Active membership':'Aktivní členství','Expired':'Platnost skončila','Access':'Přístup','Validity':'Platnost','Member since':'Člen od','Security':'Zabezpečení','Verified email':'Ověřený e-mail','Verification required':'Vyžaduje se ověření',
      'Refresh':'Obnovit','Auto-refresh on':'Automatické obnovení zapnuto','picks':'predikcí','published':'publikovaných','settled':'vyhodnocených','See more':'Zobrazit více','See more →':'Zobrazit více →','All Tours':'Všechny okruhy','All Tournaments':'Všechny turnaje','All Surfaces':'Všechny povrchy','All Confidence':'Všechny úrovně jistoty','Unlock this pick':'Odemkni tuto predikci','Upgrade to unlock →':'Upgrade pro odemknutí →','Odds':'Kurz','Model edge':'Výhoda modelu','Category':'Kategorie','All published':'Všechny publikované','Tour':'Okruh','Surface':'Povrch','Period':'Období','All time':'Celé období','24 hours':'24 hodin','7 days':'7 dní','30 days':'30 dní','90 days':'90 dní','Date':'Datum','Match':'Zápas','Pick':'Predikce','Probability':'Pravděpodobnost','Result':'Výsledek','Units':'Jednotky','WON':'VÝHRA','LOST':'PROHRA','VOID':'VOID','Record':'Bilance','Hit rate':'Úspěšnost','Vyhodnotené predikcie':'Vyhodnocené predikce','TENNIS INTELLIGENCE':'TENISOVÁ ANALYTIKA','MATCH WINNER':'VÍTĚZ ZÁPASU','CONFIDENCE FIRST':'JISTOTA NA PRVNÍM MÍSTĚ','VALUE EDGE':'VALUE VÝHODA','SETTLED PICKS':'VYHODNOCENÉ PREDIKCE','BLINQ MEMBERS':'BLINQ ČLENSTVÍ','LEARN':'INFO','How BlinQ Works':'Jak funguje BlinQ','Methodology':'Metodika','Model & Data':'Model a data','Responsible Use':'Zodpovědné používání','BlinQ Prediction':'BlinQ predikce','LANGUAGE':'JAZYK',
      'Tennis insights for a smarter tomorrow.':'Tenisová data pro lepší rozhodování.','COMMUNITY':'KOMUNITA','Join our Telegram Community':'Přidej se do Telegram komunity','News · Predictions · Discussions':'Novinky · Predikce · Diskuse','JOIN':'PŘIDAT SE','Premium Predictions':'Prémiové predikce','Higher value. Better decisions.':'Vyšší hodnota. Lepší rozhodnutí.','OPEN':'OTEVŘÍT','RESULTS & STATS':'VÝSLEDKY A STATISTIKY','Track performance':'Sleduj výkonnost','Transparent. Verified.':'Transparentní. Ověřené.','VIEW':'ZOBRAZIT','Data. Analysis.':'Data. Analýza.','Better Decisions.':'Lepší rozhodnutí.','Advanced tennis intelligence for informed players.':'Pokročilá tenisová analytika pro informovaná rozhodnutí.','Join the BlinQ':'Přidej se do BlinQ','Telegram Community':'Telegram komunity','Track performance.':'Sleduj výkonnost.','Stay informed.':'Měj přehled.','Transparent model results and published statistics.':'Transparentní výsledky modelu a publikované statistiky.','SEE RESULTS':'VÝSLEDKY','✓ Email verified':'✓ E-mail ověřen','! Email not verified':'! E-mail není ověřen','← Dashboard':'← Přehled','Loading current model predictions…':'Načítám aktuální predikce modelu…','Data could not be refreshed. Please try again.':'Data se nepodařilo obnovit. Zkus to znovu.','Published data is older than 12 hours. Check prediction creation times before evaluating them.':'Publikovaná data jsou starší než 12 hodin. Před vyhodnocením zkontroluj čas vytvoření predikcí.','ACCA Prediction':'ACCA','Value Prediction':'Value predikce','Ace / DF Prediction':'Esa / dvojchyby','Set / Game Prediction':'Predikce setu / hry','TOP Prediction':'TOP predikce','Prediction only · no odds':'Predikce bez kurzu','VERY HIGH':'VELMI VYSOKÁ','HIGH':'VYSOKÁ','MEDIUM':'STŘEDNÍ','LOW':'NÍZKÁ','PROJECTION':'PREDIKCE','No published predictions are available in this section yet.':'V této sekci zatím nejsou dostupné publikované predikce.','Data not connected':'Data nejsou připojena','No demo or fabricated predictions are shown.':'Nezobrazují se žádné demo ani vymyšlené predikce.',
      'Entry access to the BlinQ workspace.':'Základní přístup do BlinQ.','Start with BlinQ':'Začni s BlinQ','Core predictions':'Hlavní predikce','Core predictions + expanded daily board.':'Hlavní predikce a rozšířený denní přehled.','Advanced analytics':'Pokročilá analytika','Maximum public access':'Nejvyšší veřejný přístup','The highest publicly available BlinQ tier.':'Nejvyšší veřejně dostupná úroveň BlinQ.','Private all-access':'Soukromý plný přístup','Lifetime access · All BlinQ features. Private top-tier access for selected members.':'Doživotní přístup · Všechny funkce BlinQ. Soukromá nejvyšší úroveň pro vybrané členy.','Tournament':'Turnaj','Market':'Trh','Projection pick':'Predikce','Opponent prediction':'Predikce soupeře','Overall sample':'Celkový vzorek','Surface sample':'Vzorek na povrchu','Avg Odds':'Prům. kurz','Sample':'Vzorek','Accuracy':'Přesnost','Brier score':'Brier skóre','Published and scored':'Publikované a vyhodnocené','Data window':'Datové období',
      'TBA':'Bude určeno','ending':'končí'
    }
  };
  function publicText(value){
    let raw=String(value??'');
    // Correct only known legacy Slovak public copy, without mutating
    // admin-published source content or changing other languages.
    if(locale==='sk')raw=raw
      .replace('Každý zápas ma príbeh','Každý zápas má príbeh')
      .replace('Staň as súčasťou','Staň sa súčasťou')
      .replace('s dennym FREE','s denným FREE');
    const dict=PUBLIC_TRANSLATIONS[locale]||{};
    if(Object.prototype.hasOwnProperty.call(dict,raw))return dict[raw];
    let m=raw.match(/^(\d+) picks$/);if(m)return `${m[1]} ${locale==='cz'?'predikcí':'predikcií'}`;
    m=raw.match(/^(\d+) published$/);if(m)return `${m[1]} ${locale==='cz'?'publikovaných':'publikovaných'}`;
    m=raw.match(/^(\d+) settled$/);if(m)return `${m[1]} ${locale==='cz'?'vyhodnocených':'vyhodnotených'}`;
    m=raw.match(/^Showing (\d+) of (\d+) published predictions?\.$/);if(m)return locale==='cz'?`Zobrazeno ${m[1]} z ${m[2]} publikovaných predikcí.`:`Zobrazených ${m[1]} z ${m[2]} publikovaných predikcií.`;
    m=raw.match(/^Available with (.+)\.$/);if(m)return locale==='cz'?`Dostupné s ${m[1]}.`:`Dostupné s ${m[1]}.`;
    m=raw.match(/^(\d+)d (\d+)h$/);if(m)return `${m[1]} d ${m[2]} h`;
    m=raw.match(/^(\d+)h$/);if(m)return `${m[1]} h`;
    return raw;
  }
  const lcopy=(en,sk,cz=sk)=>locale==='sk'?sk:locale==='cz'?cz:en;
  function uiCopy(path,fallback=''){
    const keys=String(path||'').split('.').filter(Boolean);
    const read=source=>{let node=source;for(const key of keys){if(!node||typeof node!=='object')return undefined;node=node[key];}return node;};
    let node=read(state.siteContent?.ui_copy);if(node===undefined)node=read(state.ui?.ui_copy);
    if(node&&typeof node==='object'&&!Array.isArray(node)){const localized=node[locale]??node.sk??node.en;return localized==null?String(fallback??''):String(localized);}
    return node==null?String(fallback??''):String(node);
  }
  function uiCopyTemplate(path,fallback='',values={}){
    let text=uiCopy(path,fallback);for(const [key,value] of Object.entries(values||{}))text=text.replaceAll(`{${key}}`,String(value));return text;
  }
  function applyEditableUiCopy(){
    const eyebrow=$('bootEyebrow'),bootStatus=$('bootStatus');
    if(eyebrow)eyebrow.textContent=uiCopy('loading.eyebrow','BLINQ INTELLIGENCE');
    if(bootStatus)bootStatus.textContent=uiCopy('loading.status',lcopy('Loading model · data · today’s predictions','Načítavam model · dáta · dnešné predikcie','Načítám model · data · dnešní predikce'));
  }
  function translatePublicDom(root=document){
    if(!root)return;
    const shouldSkip=node=>{const el=node?.parentElement;return Boolean(el?.closest?.('.admin-route,.admin-canvas,.admin-inspector,.admin-toolbar,.admin-tabbar,.admin-accounts-grid,.admin-plan-grid,.reference-wordmark'))};
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);const nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);
    nodes.forEach(node=>{if(shouldSkip(node))return;const raw=node.nodeValue||'';const core=raw.trim();if(!core)return;const translated=publicText(core);if(translated!==core)node.nodeValue=raw.replace(core,translated);});
    root.querySelectorAll?.('[placeholder],[aria-label],[title]').forEach(el=>{if(el.closest?.('.admin-route,.admin-canvas,.admin-inspector,.admin-toolbar,.admin-tabbar'))return;['placeholder','aria-label','title'].forEach(attr=>{if(!el.hasAttribute(attr))return;const raw=el.getAttribute(attr);const translated=publicText(raw);if(translated!==raw)el.setAttribute(attr,translated);});});
  }
  const dashboardPickSectionKeys=['prime','top_daily','value','doubles','ace','sg'];
  const dashboardSectionKeys=[...dashboardPickSectionKeys,'results'];
  const dashboardSectionFallback={
    prime:{label:'ACCA',panel_id:'predictionsPanel',sidebar_element:'SIDEBAR_PRIME',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:2,preview_limit:5},
    top_daily:{label:'TOP Predictions',panel_id:'topDailyPanel',sidebar_element:'SIDEBAR_TOP_DAILY',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:3,preview_limit:5},
    value:{label:'Value Predictions',panel_id:'valuePanel',sidebar_element:'SIDEBAR_VALUE',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:4,preview_limit:5},
    doubles:{label:'Doubles',panel_id:'doublesPanel',sidebar_element:'SIDEBAR_DOUBLES',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:5,preview_limit:5},
    ace:{label:'Ace Predictions',panel_id:'acePanel',sidebar_element:'SIDEBAR_ACE',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:6,preview_limit:5},
    sg:{label:'S/G Predictions',panel_id:'sgPanel',sidebar_element:'SIDEBAR_SG',sidebar_enabled:true,dashboard_enabled:true,dashboard_order:7,preview_limit:5},
    results:{label:'Results',panel_id:'resultsPreviewPanel',sidebar_element:'SIDEBAR_RESULTS',sidebar_enabled:true,dashboard_enabled:false,dashboard_order:8,preview_limit:5},
  };
  const isAdminAccount = () => Boolean(state.feed?.account?.is_admin || String(state.feed?.account?.role||'').toLowerCase() === 'admin');
  const draftKey = () => state.ui?.admin?.draft_storage_key || state.uiSource?.admin?.draft_storage_key || 'blinq_admin_ui_config_v1';
  const elements = () => state.ui?.elements || {};
  const elementList = (kind=null, zone=null) => Object.entries(elements())
    .map(([id,value])=>({id,...(value||{})}))
    .filter(item=>(!kind||item.kind===kind)&&(!zone||item.zone===zone))
    .sort((a,b)=>Number(a.order||0)-Number(b.order||0));

  const BANNER_GREYS=[['Predvolené',''],['Čierna','#000000'],['Antracit','#303030'],['Tmavosivá','#555555'],['Sivá','#808080'],['Svetlosivá','#b5b5b5'],['Takmer biela','#e4e4e4'],['Biela','#ffffff']];
  function bannerColorOptions(current){
    const value=String(current||'').trim().toLowerCase();
    const palette=BANNER_GREYS.map(([label,hex])=>hex);
    const legacy=value&&!palette.includes(value)&&/^#[0-9a-f]{6}$/i.test(value)
      ?`<option value="${escapeHtml(value)}" selected>Pôvodná farba (${escapeHtml(value)})</option>`:'';
    return legacy+BANNER_GREYS.map(([label,hex])=>`<option value="${hex}"${value===hex?' selected':''}>${label}${hex?' · '+hex:''}</option>`).join('');
  }
  function bannerCreativeStyle(c={}){
    const n=(v,min,max,fallback)=>{const x=Number(v);return Number.isFinite(x)&&v!==''?Math.max(min,Math.min(max,x)):fallback;};
    const fit=(value)=>String(value||'').toLowerCase()==='contain'?'contain':'cover';
    const vars=[
      `--creative-headline-size:${n(c.desktop_headline_size??c.headline_size,12,72,36)}px`,
      `--creative-text-size:${n(c.desktop_text_size??c.text_size,9,28,14)}px`,
      `--creative-eyebrow-size:${n(c.desktop_eyebrow_size??c.eyebrow_size,7,18,10)}px`,
      `--creative-mobile-headline-size:${n(c.mobile_headline_size??c.desktop_headline_size??c.headline_size,12,72,30)}px`,
      `--creative-mobile-text-size:${n(c.mobile_text_size??c.desktop_text_size??c.text_size,9,28,12)}px`,
      `--creative-mobile-eyebrow-size:${n(c.mobile_eyebrow_size??c.desktop_eyebrow_size??c.eyebrow_size,7,18,9)}px`,
      `--hero-social-x:${n(c.desktop_social_x,0,100,3)}%`,
      `--hero-social-y:${n(c.desktop_social_y,0,100,76)}%`,
      `--hero-social-mobile-x:${n(c.mobile_social_x,0,100,4)}%`,
      `--hero-social-mobile-y:${n(c.mobile_social_y,0,100,76)}%`,
      `--hero-social-size:${n(c.desktop_social_size,7,22,11)}px`,
      `--hero-social-mobile-size:${n(c.mobile_social_size,7,22,10)}px`,
      `--hero-social-direction:${String(c.desktop_social_layout||'row')==='column'?'column':'row'}`,
      `--hero-social-wrap:${String(c.desktop_social_layout||'row')==='column'?'nowrap':'wrap'}`,
      `--hero-social-mobile-direction:${String(c.mobile_social_layout||'row')==='column'?'column':'row'}`,
      `--hero-social-mobile-wrap:${String(c.mobile_social_layout||'row')==='column'?'nowrap':'wrap'}`,
      `--hero-shadow-desktop-opacity:${n(c.desktop_shadow_strength,0,10,10)/10}`,
      `--hero-shadow-mobile-opacity:${n(c.mobile_shadow_strength,0,10,10)/10}`,
      `--creative-delay:${n(c.animation_delay_ms,0,5000,80)}ms`,
      `--hero-img-fit:${fit(c.desktop_image_fit??c.image_fit)}`,
      `--hero-img-mobile-fit:${fit(c.mobile_image_fit??c.image_fit)}`,
      `--hero-img-zoom:${n(c.desktop_image_zoom,100,200,100)/100}`,
      `--hero-img-mobile-zoom:${n(c.mobile_image_zoom,100,200,100)/100}`,
      `--hero-img-x:${n(c.desktop_image_x,0,100,50)}%`,
      `--hero-img-y:${n(c.desktop_image_y,0,100,50)}%`,
      `--hero-img-mobile-x:${n(c.mobile_image_x,0,100,50)}%`,
      `--hero-img-mobile-y:${n(c.mobile_image_y,0,100,50)}%`,
      `--hero-copy-x:${n(c.desktop_text_x,0,100,3)}%`,
      `--hero-copy-y:${n(c.desktop_text_y,0,100,50)}%`,
      `--hero-copy-width:${n(c.desktop_text_width,18,96,42)}%`,
      `--hero-copy-mobile-x:${n(c.mobile_text_x,0,100,4)}%`,
      `--hero-copy-mobile-y:${n(c.mobile_text_y,0,100,50)}%`,
      `--hero-copy-mobile-width:${n(c.mobile_text_width,22,96,70)}%`
    ];
    for(const field of ['headline','text','eyebrow']){
      const color=String(c[`${field}_color`]||'').trim();
      if(/^#[0-9a-f]{6}$/i.test(color))vars.push(`--creative-${field}-color:${color}`);
    }
    if(c.overlay)vars.push(`--creative-overlay:${String(c.overlay)}`);
    return `style="${escapeHtml(vars.join(';'))}"`;
  }
  function bannerCreativeClasses(c={}){
    const mode=String(c.mode||c.creative_mode||'native').toLowerCase()==='ads'?'ads':'native';
    const pos=String(c.text_position||'left-center').replace(/[^a-z0-9_-]/gi,'');
    const effect=String(c.effect||'fade-up').replace(/[^a-z0-9_-]/gi,'');
    return ` creative-${mode} creative-pos-${pos} creative-effect-${effect}`;
  }
  function bannerLineHtml(value){
    return escapeHtml(String(value||'')).replace(/\r?\n/g,'<br>');
  }
  function bannerSocialLabel(network){
    return ({telegram:'Telegram',youtube:'YouTube',instagram:'Instagram',facebook:'Facebook',x:'X / Twitter',tiktok:'TikTok'})[network]||network;
  }
  function bannerSocialIcon(network){
    const icons={
      telegram:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21.7 3.4 18.5 19c-.24 1.1-.88 1.38-1.79.86l-4.87-3.59-2.35 2.26c-.26.26-.48.48-.98.48l.35-4.96 9.02-8.15c.39-.35-.09-.55-.61-.2L6.1 12.72l-4.8-1.5c-1.04-.33-1.06-1.04.22-1.54L20.3 2.45c.87-.32 1.63.2 1.4.95Z"/></svg>',
      youtube:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.2 3.6-6.2 3.6Z"/></svg>',
      instagram:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7.2 2h9.6A5.2 5.2 0 0 1 22 7.2v9.6a5.2 5.2 0 0 1-5.2 5.2H7.2A5.2 5.2 0 0 1 2 16.8V7.2A5.2 5.2 0 0 1 7.2 2Zm0 1.9a3.3 3.3 0 0 0-3.3 3.3v9.6a3.3 3.3 0 0 0 3.3 3.3h9.6a3.3 3.3 0 0 0 3.3-3.3V7.2a3.3 3.3 0 0 0-3.3-3.3H7.2Zm10.1 1.4a1.2 1.2 0 1 1 0 2.4 1.2 1.2 0 0 1 0-2.4ZM12 6.9A5.1 5.1 0 1 1 12 17a5.1 5.1 0 0 1 0-10.2Zm0 1.9a3.2 3.2 0 1 0 0 6.4 3.2 3.2 0 0 0 0-6.4Z"/></svg>',
      facebook:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M13.7 22v-9h3l.5-3.5h-3.5V7.3c0-1 .3-1.7 1.8-1.7h1.9V2.5c-.3 0-1.5-.1-2.8-.1-2.8 0-4.7 1.7-4.7 4.8v2.7H6.8V13h3.1v9h3.8Z"/></svg>',
      x:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M18.9 2H22l-6.8 7.8L23.2 22H17l-4.9-6.4L6.5 22H3.4l7.2-8.2L.8 2H7.1l4.4 5.8L18.9 2Zm-1.1 17.8h1.7L6.2 4H4.4l13.4 15.8Z"/></svg>',
      tiktok:'<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M16.7 2c.4 2.2 1.7 3.6 3.9 4.1v3.1a8.4 8.4 0 0 1-3.9-1.1v6.3a7 7 0 1 1-6-6.9v3.2a3.8 3.8 0 1 0 2.8 3.7V2h3.2Z"/></svg>'
    };
    return icons[network]||'';
  }
  function heroSocialLinksHtml(content={},preview=false,standalone=false){
    const links=['telegram','youtube','instagram','facebook','x','tiktok'].map(network=>{
      const legacy=content[`social_${network}`];
      const href=safeExternalUrl(content[`social_${network}_link`]||legacy);
      if(!href)return '';
      const networkLabel=bannerSocialLabel(network);
      const text=String(content[`social_${network}_text`]||networkLabel).trim()||networkLabel;
      return `<a class="hero-social-link social-${network}" href="${escapeHtml(href)}" target="_blank" rel="noopener" aria-label="${escapeHtml(networkLabel)}" title="${escapeHtml(href)}" ${preview?'tabindex="-1"':''}>${bannerSocialIcon(network)}<span>${escapeHtml(text)}</span></a>`;
    }).filter(Boolean).join('');
    return links?`<div class="hero-social-links${standalone?' hero-social-standalone':''}" aria-label="Sociálne siete">${links}</div>`:'';
  }
  function fetchEditablePresentationConfig(){
    return Promise.all([getJSON('/config/membership-tiers.json',{timeoutMs:3000}),getJSON('/config/banners.json',{timeoutMs:3000}),getJSON('/config/site-theme.json',{timeoutMs:3000}),getJSON('/config/site-content.json',{timeoutMs:3000})]);
  }
  async function loadEditablePresentationConfig(presentationReady=null){
    try{
      const [tiers,banners,theme,siteContent]=await (presentationReady||fetchEditablePresentationConfig());
      state.presentationConfig={tiers,banners,theme,siteContent}; state.siteContent=siteContent;
      Object.entries(tiers?.tiers||{}).forEach(([id,data])=>{if(!state.ui?.plans?.[id])return;const p=state.ui.plans[id];['label','eyebrow','card_title','description','short_description','cta_label','invite_only'].forEach(k=>{if(data[k]!==undefined)p[k]=data[k];});if(Array.isArray(data.features))p.features=data.features.map(value=>String(value||'').trim()).filter(Boolean);if(data.short_description!==undefined)p.note=String(data.short_description||data.description||'').trim();const u=safeExternalUrl(data.url||'');if(u)p.url=u;else if(data.url==='')p.url='';});
      const hero=banners?.main_banner||{};if(state.ui){const liveHero=state.ui.hero_banner||{};state.ui.hero_banner={...liveHero,rotation_seconds:liveHero.rotation_seconds??hero.rotation_seconds??6,auto_rotate:liveHero.auto_rotate??hero.auto_rotate??true,show_dots:liveHero.show_dots??hero.show_dots??true,pause_on_hover:liveHero.pause_on_hover??hero.pause_on_hover??true,slot_count:liveHero.slot_count??(Array.isArray(hero.slides)?Math.min(5,hero.slides.filter(x=>x?.enabled!==false).length):1)};}
      (hero.slides||[]).slice(0,5).forEach((row,i)=>{const item=state.ui?.elements?.[`HERO_BANNER_${i+1}`];if(item){item.content={...row,...(item.content||{})};}});
      const bg=theme?.background||{};const style=document.documentElement.style;style.setProperty('--blinq-page-bg',`url("${String(bg.image||bg.fallback||'')}")`);style.setProperty('--blinq-page-bg-fallback',`url("${String(bg.fallback||'')}")`);style.setProperty('--blinq-page-bg-position',String(bg.position||'center top'));style.setProperty('--blinq-page-bg-size',String(bg.size||'cover'));style.setProperty('--blinq-page-bg-opacity',String(bg.enabled===false?0:(Number(bg.opacity)||0.2)));style.setProperty('--blinq-page-bg-overlay',String(bg.overlay||'linear-gradient(rgba(0,9,13,.8),rgba(0,9,13,.95))'));if(theme?.login?.background_image)style.setProperty('--blinq-login-bg',`url("${String(theme.login.background_image)}")`);if(theme?.login?.card_width)style.setProperty('--blinq-login-width',`${Number(theme.login.card_width)}px`);if(theme?.login?.logo_width)style.setProperty('--blinq-login-logo-width',`${Number(theme.login.logo_width)}px`);
    }catch{}
  }
  function applyManagedPageBackground(){
    const hero=state.ui?.elements?.HERO_BANNER_1?.content||{};
    const theme=state.presentationConfig?.theme?.background||{};
    const configured=String(hero.site_background_url||theme.image||theme.fallback||'').trim();
    // Upgrade only the former built-in dashboard asset; respect custom admin uploads.
    const bg=configured==='/assets/blinq_background.webp'?'/assets/blinq_page_background.webp':configured;
    if(hero.site_background_url==='/assets/blinq_background.webp')hero.site_background_url=bg;
    const fallback=String(theme.fallback||bg||'/assets/blinq_page_background.webp').trim();
    const style=document.documentElement.style;
    if(bg)style.setProperty('--blinq-page-bg',`url("${bg.replaceAll('\"','')}")`);
    if(fallback)style.setProperty('--blinq-page-bg-fallback',`url("${fallback.replaceAll('\"','')}")`);
    // The court background is a separate admin-published setting for phones only.
    const mobileBg=safePhotoUrl(hero.site_mobile_background_url)||'/assets/blinq_mobile_court.webp';
    style.setProperty('--blinq-mobile-court-bg',`url("${mobileBg.replaceAll('"','%22').replaceAll('\\','%5C')}")`);
  }

  const VERIFIED_RUNTIME_UI_KEY='blinq_last_verified_runtime_ui_v1';
  async function loadUiConfig(deferInitialRender=false) {
    // Start optional CMS fetches alongside UI/runtime requests. Apply them only
    // after the authoritative runtime configuration has been merged.
    const presentationReady=fetchEditablePresentationConfig().catch(()=>null);
    let runtimeConfigSnapshot=null;
    const fallbackUi={schema:2,navigation:{learn:[]},plans:{},elements:{},admin:{draft_storage_key:'blinq_admin_ui_config_v1'}};
    // Fetch independent release/runtime resources concurrently. A single slow
    // optional endpoint must not serialize several timeout windows and hold an
    // authenticated user behind presentation configuration.
    const [uiResult,telegramResult,runtimeResult,linksResult]=await Promise.allSettled([
      getJSON('/ui-config.json?v=7360&p=61&dashboard-setting=1&acca-stats=1',{timeoutMs:3000}),
      getJSON('/config/telegram-groups.json?v=7360&p=61',{timeoutMs:3000}),
      getJSON('/api/v1/ui-config',{timeoutMs:9000}).catch(()=>getJSON('/api/v1/ui-config',{timeoutMs:9000})),
      getJSON('/membership-links.json',{timeoutMs:3000})
    ]);
    state.uiSource=uiResult.status==='fulfilled'&&uiResult.value&&typeof uiResult.value==='object'?uiResult.value:fallbackUi;
    const telegramConfig=telegramResult.status==='fulfilled'?telegramResult.value:null;
    if(telegramConfig&&typeof telegramConfig==='object')state.uiSource.telegram_groups=telegramConfig;
    state.ui=clone(state.uiSource);

    const runtime=runtimeResult.status==='fulfilled'?runtimeResult.value:null;
    state.uiPublishedRevision=String(runtime?.config_revision||'');
    // "configured" also describes the server's release fallback. Only an
    // explicitly confirmed Azure row is a published admin configuration.
    const storageAvailable=runtime?.storage_available===true;
    const liveRuntime=storageAvailable&&runtime?.runtime_configured===true
      &&runtime?.config?.schema===2?runtime.config:null;
    state.uiStorageAvailable=storageAvailable;
    state.runtimeConfigLoaded=Boolean(liveRuntime);
    // Keep issued membership terms pinned to the last actually published
    // Azure configuration, never an unpublished Admin draft or release fallback.
    state.membershipPublishedPlans=liveRuntime?.plans?clone(liveRuntime.plans):null;
    state.uiRuntimeNotice=storageAvailable?'':(runtimeResult.status==='rejected'
      ?'Nepodarilo sa overiť publikovanú konfiguráciu.'
      :'Úložisko publikovanej konfigurácie nie je dostupné.');
    let trustedRuntime=liveRuntime;
    if(liveRuntime){
      // Public presentation settings only. A verified local snapshot is used
      // during transient storage/API outages, never treated as a fresh publish.
      try{localStorage.setItem(VERIFIED_RUNTIME_UI_KEY,JSON.stringify(liveRuntime));}catch{}
    }else if(!storageAvailable){
      try{
        const last=JSON.parse(localStorage.getItem(VERIFIED_RUNTIME_UI_KEY)||'null');
        if(last?.schema===2&&last?.elements&&last?.hero_banner)trustedRuntime=last;
      }catch{}
    }
    if(trustedRuntime){
      runtimeConfigSnapshot=trustedRuntime;
      state.ui=mergeConfig(state.uiSource,trustedRuntime);
      if(String(trustedRuntime.ui_revision||'')!==String(state.uiSource.ui_revision||'')){
        // Merge the new release schema around the already-published settings.
        // User-managed order, hero images/links and rotation must survive an application update.
        state.ui.ui_revision=state.uiSource.ui_revision;
        state.ui.dashboard=mergeConfig(state.uiSource.dashboard||{},trustedRuntime.dashboard||{});
        if(['6.7.0','6.7.3','6.7.4','6.7.5','6.7.6','6.7.7'].includes(String(state.uiSource.ui_revision||''))){
          const primeTab=state.ui.dashboard?.daily_hub?.tabs?.prime;if(primeTab)primeTab.enabled=false;
          const primeSection=state.ui.dashboard?.sections?.prime;if(primeSection){primeSection.dashboard_enabled=false;primeSection.sidebar_enabled=false;}
        }
        state.ui.dashboard.user_switches=false;
        state.ui.dashboard.show_disabled_strip=false;
        state.ui.hero_banner=mergeConfig(state.uiSource.hero_banner||{enabled:true,slot_count:1,rotation_seconds:10,auto_rotate:true,show_dots:true,pause_on_hover:true},trustedRuntime.hero_banner||{});
        // Admin-published hero text and assets remain authoritative across releases.
      }
    }

    const rawLinks=linksResult.status==='fulfilled'?linksResult.value:null;
    const catalog=rawLinks?.plans&&typeof rawLinks.plans==='object'?rawLinks.plans:rawLinks;
    const aliases={pro_plus:'elite',premium_telegram:'legend'};
    const fields=['enabled','label','eyebrow','description','note','card_title','cta_label','invite_only','show_price','order'];
    Object.entries(catalog||{}).forEach(([rawId,row])=>{
      const id=aliases[String(rawId||'').toLowerCase()]||String(rawId||'').toLowerCase();
      if(!state.ui?.plans?.[id])return;
      const plan=state.ui.plans[id];
      const data=(typeof row==='string')?{url:row}:((row&&typeof row==='object')?row:{});
      const url=safeExternalUrl(data.payment_url||data.url||data.link);if(url)plan.url=url;
      const invite=safeExternalUrl(data.invite_url||data.telegram_url);if(invite)plan.invite_url=invite;
      fields.forEach(key=>{if(data[key]!==undefined)plan[key]=data[key];});
      if(data.title!==undefined)plan.card_title=data.title;if(data.button_text!==undefined)plan.cta_label=data.button_text;
    });
    await loadEditablePresentationConfig(presentationReady);
    // Static membership JSON files are release fallbacks only. Admin-published plan
    // settings are authoritative and must survive reloads without editing JSON.
    if(runtimeConfigSnapshot?.plans&&typeof runtimeConfigSnapshot.plans==='object')state.ui.plans=mergeConfig(state.ui.plans||{},runtimeConfigSnapshot.plans);
    // r24 product invariant: ROOKIE is always the permanent free base tier.
    // Older published configs may still contain the former 30-day/trial values;
    // normalize them client-side before the next Admin publish.
    state.ui.plans=state.ui.plans||{};
    state.ui.plans.trial={...(state.ui.plans.trial||{}),enabled:false,trial_hours:0,duration_days:null,inherits:'rookie'};
    state.ui.plans.rookie={...(state.ui.plans.rookie||{}),enabled:true,duration_days:null,unlimited:true,lifetime:false};
    // LEGEND grants are at least 180 days. A stale published 30-day
    // plan duration must never silently shorten newly granted access.
    const legendPlan=state.ui.plans.legend||{},legendDays=Number(legendPlan.duration_days);
    state.ui.plans.legend={...legendPlan,unlimited:false,lifetime:false,duration_days:Number.isFinite(legendDays)?Math.max(180,Math.trunc(legendDays)):180};
    const goatPlan=state.ui.plans.goat||{},goatDays=Number(goatPlan.duration_days);
    state.ui.plans.goat={...goatPlan,lifetime:false,unlimited:false,duration_days:Number.isFinite(goatDays)&&goatDays>0?Math.trunc(goatDays):Math.max(1,Number(state.uiSource?.plans?.goat?.duration_days)||365)};
    state.ui.account_inactivity=mergeConfig({enabled:true,inactive_days:30,warning_days:7,notify_admin:true,notify_user:true,auto_expire_rookie:true},state.ui.account_inactivity||{});
    // r27: restore PRIME as the public ACCA category. Older published
    // runtime configs stored it as globally disabled; migrate that state once.
    const loadedPatch=String(state.ui?.ui_patch||'');
    const loadedPatchNumber=Number((loadedPatch.match(/r(\d+)$/)||[])[1]||0);
    if(loadedPatchNumber<27){const primeTab=state.ui?.dashboard?.daily_hub?.tabs?.prime;if(primeTab)primeTab.enabled=true;}
    if(loadedPatchNumber<33){
      const rookiePrime=state.ui?.dashboard?.daily_hub?.tabs?.prime?.plans?.rookie;
      if(rookiePrime)rookiePrime.selection_mode='stable_random';
    }
    applyAccessContractV1(state.ui);
    // Presentation-only migration for already-published admin UI settings.
    // Keep internal prime keys and the separate Comeback LIVE Radar unchanged.
    const renameAccaLabel=obj=>{
      if(!obj||typeof obj!=='object')return;
      if(typeof obj.label==='string')obj.label=obj.label.replace(/Comebacks|COMEBACKS/g,'ACCA');
      if(obj.content&&typeof obj.content.label==='string')obj.content.label=obj.content.label.replace(/Comebacks|COMEBACKS/g,'ACCA');
    };
    renameAccaLabel(state.ui?.dashboard?.sections?.prime);
    renameAccaLabel(state.ui?.dashboard?.daily_hub?.tabs?.prime);
    Object.values(state.ui?.elements||{}).forEach(renameAccaLabel);
    state.ui.ui_patch='736-r61';
    applyV6514AdminCleanup();
    state.telegramPublishedOriginal=clone(state.ui.telegram_groups||{});
    state.dashboardVisibility=null;
    // During boot, the authenticated feed will render the workspace once.
    // Avoid the first expensive render of hidden, feed-less dashboard panels.
    if(!deferInitialRender)renderAllUiContent();
  }

  function applyAccessContractV1(target=state.ui){
    if(!target||typeof target!=='object')return;
    const revision=Number(target.access_contract_revision||0);
    if(revision>=1)return;
    const results=target.elements?.SIDEBAR_RESULTS?.access;
    if(results&&typeof results==='object')Object.assign(results,{trial:'locked',expired:'locked',rookie:'locked',pro:'locked',elite:'locked',legend:'active',goat:'active'});
    const tabs=target.dashboard?.daily_hub?.tabs||{};
    const normalize=(tab,plan,visible,{selection='first',display='active',blur=true,seeAll=false}={})=>{
      const rule=tabs?.[tab]?.plans?.[plan];if(!rule)return;
      Object.assign(rule,{visible_rows:visible,blur_remaining:blur,tab_enabled:display!=='hidden',see_all:seeAll,selection_mode:selection,display_state:display,row_overrides:{}});
    };
    ['daily','prime','value'].forEach(tab=>normalize(tab,'rookie',1,{selection:'stable_random'}));
    ['ace','double_faults','doubles','games','sets'].forEach(tab=>normalize(tab,'rookie',0));
    normalize('see_all','rookie',0,{display:'blurred'});
    ['daily','prime','value'].forEach(tab=>normalize(tab,'pro',3));
    ['ace','double_faults','doubles','games','sets'].forEach(tab=>normalize(tab,'pro',0));
    normalize('see_all','pro',0,{display:'blurred'});
    ['elite','legend','goat'].forEach(plan=>['daily','prime','value','ace','double_faults','doubles','games','sets','see_all'].forEach(tab=>normalize(tab,plan,'ALL',{blur:false,seeAll:true})));
    target.notifications=target.notifications||{};
    target.notifications.live_min_level='elite';
    target.notifications.default_min_level='elite';
    target.notifications.default_levels=['elite','legend','goat'];
    target.access_contract_revision=1;
  }

  function applyV6514AdminCleanup(){
    if(!state.ui)return;
    applyAccessContractV1(state.ui);
    state.ui.rss={enabled:false,refresh_minutes:60,max_age_hours:48,max_items:0,sources:[]};
    state.ui.ad_fallbacks=state.ui.ad_fallbacks||{};
    state.ui.ad_fallbacks.rss_enabled=false;
    state.ui.ad_fallbacks.priority=(state.ui.ad_fallbacks.priority||['active_advertisement','blinq_internal']).filter(x=>x!=='rss_news');
    // Fresh asset paths make old browser-cached avatar artwork impossible to reuse.
    const clean=state.uiSource?.assets?.account_avatars;
    if(clean)state.ui.assets={...(state.ui.assets||{}),account_avatars:clone(clean)};
    Object.values(state.ui.plans||{}).forEach(plan=>{if(plan&&typeof plan==='object')delete plan.marketing_avatar;});
    // 6.6.8: add the consolidated Daily Hub tabs even when an older runtime
    // config is still published. Existing plan rules remain untouched.
    const sourceTabs=state.uiSource?.dashboard?.daily_hub?.tabs||{},liveHub=state.ui.dashboard?.daily_hub;
    if(liveHub){liveHub.tabs=liveHub.tabs||{};['prime','top','doubles','double_faults','sets'].forEach(tab=>{if(!liveHub.tabs[tab]&&sourceTabs[tab])liveHub.tabs[tab]=clone(sourceTabs[tab]);});}
    const sourceSections=state.uiSource?.dashboard?.sections||{},liveSections=state.ui.dashboard?.sections;
    state.ui.elements=state.ui.elements||{};
    state.ui.market_rules=state.ui.market_rules||{};
    delete state.ui.market_rules.top200;
    if(liveHub?.tabs)delete liveHub.tabs.top200;
    if(liveSections)delete liveSections.top200;
    if(Array.isArray(state.ui.dashboard?.section_order))state.ui.dashboard.section_order=state.ui.dashboard.section_order.filter(key=>key!=='top200');
    if(Array.isArray(liveHub?.tab_order))liveHub.tab_order=liveHub.tab_order.filter(key=>key!=='top200');
    if(liveHub?.default_tab==='top200')liveHub.default_tab='daily';
    delete state.ui.elements.SIDEBAR_TOP200;delete state.ui.elements.TOP200_PANEL;
    if(state.ui.market_rules.match_winner_assignment?.priority)state.ui.market_rules.match_winner_assignment.priority=state.ui.market_rules.match_winner_assignment.priority.filter(key=>key!=='top200');

    // r24 membership invariant: ROOKIE is the always-on free tier. Run this
    // cleanup here as well so an older local Admin draft cannot reintroduce the
    // former 30-day/trial behaviour after loadAdminDraft().
    state.ui.plans=state.ui.plans||{};
    state.ui.plans.trial={...(state.ui.plans.trial||{}),enabled:false,trial_hours:0,duration_days:null,inherits:'rookie'};
    state.ui.plans.rookie={...(state.ui.plans.rookie||{}),enabled:true,duration_days:null,unlimited:true,lifetime:false};
    // LEGEND grants are at least 180 days. A stale published 30-day
    // plan duration must never silently shorten newly granted access.
    const legendPlan=state.ui.plans.legend||{},legendDays=Number(legendPlan.duration_days);
    state.ui.plans.legend={...legendPlan,unlimited:false,lifetime:false,duration_days:Number.isFinite(legendDays)?Math.max(180,Math.trunc(legendDays)):180};
    const goatPlan=state.ui.plans.goat||{},goatDays=Number(goatPlan.duration_days);
    state.ui.plans.goat={...goatPlan,lifetime:false,unlimited:false,duration_days:Number.isFinite(goatDays)&&goatDays>0?Math.trunc(goatDays):Math.max(1,Number(state.uiSource?.plans?.goat?.duration_days)||365)};
    state.ui.account_inactivity=mergeConfig({enabled:true,inactive_days:30,warning_days:7,notify_admin:true,notify_user:true,auto_expire_rookie:true},state.ui.account_inactivity||{});

    // r23 visual cleanup: purge retired header/content promo systems from both
    // repository defaults and previously published runtime configurations.
    delete state.ui.content_rows; delete state.ui.header_cta; delete state.ui.creative_specs;
    if(state.ui.dashboard){delete state.ui.dashboard.show_header_feature_strip;delete state.ui.dashboard.snapshot_cards;}
    delete state.ui.elements?.PREDICTION_TOOLBAR; delete state.ui.elements?.SIDEBAR_PREDICTIONS;
    Object.entries(state.ui.elements||{}).forEach(([id,item])=>{
      if(['header_slot','large_banner'].includes(String(item?.kind||''))){delete state.ui.elements[id];return;}
      if(item?.kind==='hero_banner'){delete item.access;delete item.click_access;}
    });
  }

  function loadAdminDraft(){
    if(!isAdminAccount() || state.draftLoaded)return;
    // The old auto-import silently overrode a published Azure configuration
    // with a possibly days-old browser draft every time an admin signed in.
    // Never mutate the live presentation on boot; recovery is explicit below.
    state.draftLoaded=true;
  }
  function restoreAdminDraft(){
    try{
      const saved=JSON.parse(localStorage.getItem(draftKey())||'null');
      if(saved?.schema!==2||!saved?.elements||!saved?.plans){
        showStatus('V tomto prehliadači nie je uložený koncept.');return;
      }
      if(String(saved.ui_revision||'')!==String(state.uiSource?.ui_revision||'')){
        showStatus('Koncept je z inej verzie BlinQ. Exportuj ho pred obnovou.');return;
      }
      // Explicit preview only: no backend write until a separate Publish click.
      state.ui=mergeConfig(state.ui,saved);
      applyV6514AdminCleanup();
      renderAllUiContent();rerenderAdmin();
      showStatus('Uložený koncept bol načítaný iba do editora; živý web sa nezmenil.');
    }catch{showStatus('Uložený koncept sa nepodarilo načítať.');}
  }

  function dashboardSectionConfig(key){
    const base=dashboardSectionFallback[key]||{};
    const configured=state.ui?.dashboard?.sections?.[key]||{};
    return {...base,...configured,plans:{...(configured.plans||{})}};
  }
  function dashboardPlanKey(){const p=accountPlan();return p==='admin'?'goat':p;}
  function dashboardPlanEntitlement(key,plan=dashboardPlanKey()){
    if(accountPlan()==='admin'&&!state.previewPlan)return {visible_picks:'ALL',blur_remaining:false,see_all:true};
    // Production authorization is server-owned. Never let public/runtime UI config
    // widen the data access granted by /api/v1/feed. Admin preview intentionally
    // keeps using the local matrix because it is only a visual simulation.
    if(!state.previewPlan){
      const server=state.feed?.entitlements?.sections?.[key];
      if(server&&typeof server==='object')return {...server};
    }
    const section=dashboardSectionConfig(key);const normalized=plan==='trial'?'rookie':plan;
    return section.plans?.[plan]||section.plans?.[normalized]||section.plans?.rookie||{visible_picks:'ALL',blur_remaining:false,see_all:true};
  }
  function sectionPlanOrder(key,plan=dashboardPlanKey()){
    const cfg=dashboardSectionConfig(key),normalized=plan==='trial'?'rookie':plan,ent=cfg.plans?.[plan]||cfg.plans?.[normalized]||{};
    const raw=Number(ent.order);return Number.isFinite(raw)&&raw>0?raw:Number(cfg.dashboard_order||99);
  }
  function orderedDashboardKeys(plan=dashboardPlanKey()){
    return [...dashboardPickSectionKeys].sort((a,b)=>sectionPlanOrder(a,plan)-sectionPlanOrder(b,plan)||Number(dashboardSectionConfig(a).dashboard_order||99)-Number(dashboardSectionConfig(b).dashboard_order||99));
  }
  function dashboardPreviewLimit(key,total){
    const raw=dashboardSectionConfig(key).preview_limit;
    if(String(raw).toUpperCase()==='ALL')return total;
    return Math.max(1,Math.min(total,Number(raw)||5));
  }
  function firstUnlockPlan(key,index=0,forSeeAll=false){
    const section=dashboardSectionConfig(key);const plans=membershipHierarchy
      .filter(id=>state.ui?.plans?.[id]?.enabled!==false)
      .sort((a,b)=>Number(state.ui?.plans?.[a]?.order||99)-Number(state.ui?.plans?.[b]?.order||99));
    for(const plan of plans){const ent=section.plans?.[plan]||{};if(forSeeAll){if(ent.see_all)return plan;continue;}const raw=ent.visible_picks;if(String(raw).toUpperCase()==='ALL'||Number(raw)>index)return plan;}
    return 'goat';
  }
  function publicPlanLabel(plan, fallback=''){
    const id=String(plan||'').trim().toLowerCase();
    if(id==='rookie')return 'FREE';
    const raw=String(fallback||state.ui?.plans?.[id]?.card_title||state.ui?.plans?.[id]?.label||id.toUpperCase());
    return raw.replace(/^BlinQ\s+/i,'')||id.toUpperCase();
  }
  function upgradePlanLabel(plan){if(String(plan||'').toLowerCase()==='rookie')return 'FREE';return state.ui?.plans?.[plan]?.label||String(plan||'PRO').toUpperCase();}
  function dashboardSectionKeyForSidebarElement(elementId){return dashboardSectionKeys.find(key=>dashboardSectionConfig(key).sidebar_element===elementId)||'';}
  function sectionSeeAllNode(key){if(key==='prime')return $('primeSeeAllCard');return document.querySelector(`[data-route="${key}"][class~="section-see-all-card"]`);}
  function dashboardVisibilityDefaults(){
    const out={};dashboardPickSectionKeys.forEach(key=>{out[key]=dashboardSectionConfig(key).dashboard_enabled!==false;});return out;
  }
  function dashboardVisibilityState(){
    if(state.dashboardVisibility)return state.dashboardVisibility;
    const defaults=dashboardVisibilityDefaults();
    if(state.ui?.dashboard?.user_switches===true){
      try{
        const saved=JSON.parse(localStorage.getItem('blinq_dashboard_sections_v2')||'null');
        if(saved&&typeof saved==='object')dashboardPickSectionKeys.forEach(key=>{if(typeof saved[key]==='boolean')defaults[key]=saved[key];});
      }catch{}
    }
    const max=Math.max(1,Number(state.ui?.dashboard?.visible_slots)||4);
    let enabled=dashboardPickSectionKeys.filter(key=>defaults[key]);
    if(enabled.length>max){const keep=new Set(enabled.slice(0,max));dashboardPickSectionKeys.forEach(key=>{defaults[key]=keep.has(key);});}
    state.dashboardVisibility=defaults;return defaults;
  }
  function saveDashboardVisibility(){
    try{localStorage.setItem('blinq_dashboard_sections_v2',JSON.stringify(dashboardVisibilityState()));}catch{}
  }
  function toggleDashboardSection(key){
    if(state.ui?.dashboard?.user_switches!==true)return;
    if(!dashboardPickSectionKeys.includes(key))return;
    const prefs=dashboardVisibilityState(),max=Math.max(1,Number(state.ui?.dashboard?.visible_slots)||4),wasOn=Boolean(prefs[key]);
    prefs[key]=!wasOn;
    if(wasOn){
      const start=dashboardPickSectionKeys.indexOf(key)+1;
      const next=[...dashboardPickSectionKeys.slice(start),...dashboardPickSectionKeys.slice(0,start)].find(candidate=>candidate!==key&&!prefs[candidate]&&dashboardSectionConfig(candidate).sidebar_enabled!==false);
      if(next&&dashboardPickSectionKeys.filter(candidate=>prefs[candidate]).length<max)prefs[next]=true;
    }else{
      const enabled=dashboardPickSectionKeys.filter(candidate=>prefs[candidate]);
      if(enabled.length>max){
        const replacement=[...enabled].reverse().find(candidate=>candidate!==key);
        if(replacement)prefs[replacement]=false;
      }
    }
    saveDashboardVisibility();
    state.page=0;Object.keys(state.marketPage||{}).forEach(k=>{state.marketPage[k]=0;});
    renderPredictions();renderMarketSections();renderDashboardComposition();
  }
  function renderDashboardSectionToggles(){
    const host=$('dashboardSectionToggles'),status=$('dashboardSectionsStatus'),switcher=$('dashboardSectionSwitcher'),disabled=$('dashboardDisabledSections');if(!host)return;
    const userSwitches=state.ui?.dashboard?.user_switches===true;
    if(switcher)switcher.hidden=!userSwitches;
    if(!userSwitches){host.innerHTML='';if(disabled){disabled.hidden=true;disabled.innerHTML='';}return;}
    const prefs=dashboardVisibilityState();
    host.innerHTML=dashboardPickSectionKeys.map(key=>{const cfg=dashboardSectionConfig(key),on=Boolean(prefs[key]);return `<button type="button" class="dashboard-section-toggle${on?' is-on':''}" data-dashboard-toggle="${escapeHtml(key)}" aria-pressed="${on?'true':'false'}"><span class="switch-dot" aria-hidden="true"><i></i></span><span><strong>${escapeHtml(cfg.label||key)}</strong><small>${on?'ON':'OFF'}</small></span></button>`;}).join('');
    const active=dashboardPickSectionKeys.filter(key=>prefs[key]);
    if(status)status.textContent=`${Math.min(active.length,Number(state.ui?.dashboard?.visible_slots)||4)} of ${dashboardPickSectionKeys.length} sections shown`;
    if(disabled){
      const hidden=dashboardPickSectionKeys.filter(key=>!prefs[key]);
      disabled.hidden=!hidden.length||state.ui?.dashboard?.show_disabled_strip===false;
      disabled.innerHTML=hidden.map(key=>`<button type="button" data-dashboard-toggle="${escapeHtml(key)}"><span>${escapeHtml(dashboardSectionConfig(key).label||key)}</span><small>OFF · enable to show</small></button>`).join('');
    }
  }
  function renderDashboardComposition(){
    const view=$('predictionsView');if(!view)return;
    if($('overviewTitle'))$('overviewTitle').textContent=lcopy('Tennis. A clearer perspective.','Tenis pod drobnohľadom.','Tenis pod drobnohledem.');
    if($('overviewDescription'))$('overviewDescription').textContent=lcopy('Tennis predictions backed by model data.','Tenisové predikcie podložené modelovými dátami.','Tenisové predikce podložené modelovými daty.');
    const prefs=dashboardVisibilityState(),max=Math.max(1,Number(state.ui?.dashboard?.visible_slots)||4);
    const orderedKeys=orderedDashboardKeys();const configured=orderedKeys.filter(key=>{const cfg=dashboardSectionConfig(key);return prefs[key]&&cfg.sidebar_enabled!==false&&elementAccess(cfg.sidebar_element)!=='hidden';}).slice(0,max);
    const countFor=key=>marketRows(key).length;
    let active=[...configured];
    if(state.ui?.dashboard?.auto_replace_empty_sections!==false){
      const replacements=orderedKeys.filter(key=>{const cfg=dashboardSectionConfig(key);return !active.includes(key)&&cfg.sidebar_enabled!==false&&elementAccess(cfg.sidebar_element)!=='hidden'&&countFor(key)>0;});
      active=active.map(key=>countFor(key)>0?key:(replacements.shift()||key));
    }
    // 6.5.50: the homepage is intentionally a single Daily Intelligence surface.
    // Keep legacy panel nodes only as compatibility hooks for old route/render code; never expose them on Overview.
    dashboardPickSectionKeys.forEach(key=>{
      const cfg=dashboardSectionConfig(key),panel=$(cfg.panel_id);if(!panel)return;
      panel.hidden=true; panel.setAttribute('aria-hidden','true');
    });
    {const cfg=dashboardSectionConfig('results'),panel=$(cfg.panel_id);if(panel)panel.hidden=true;}
    dashboardSectionKeys.forEach(key=>{
      const see=sectionSeeAllNode(key),ent=dashboardPlanEntitlement(key);if(!see)return;
      see.hidden=false;see.classList.toggle('section-see-all-locked',!ent.see_all);see.dataset.dashboardSection=key;
      const b=see.querySelector('b');
      if(ent.see_all){see.dataset.route=key;see.href=`#${key}`;delete see.dataset.upgradePlan;if(b)b.textContent='See more →';}
      else{delete see.dataset.route;see.href='#';see.dataset.upgradePlan=firstUnlockPlan(key,0,true);if(b)b.textContent=`${lcopy('Available with','Dostupné s','Dostupné s')} ${upgradePlanLabel(see.dataset.upgradePlan).replace(/^BlinQ\s+/i,'')} →`;}
    });
    renderDashboardSectionToggles();
  }
  
  function lockedPickCard(key,index){
    const plan=firstUnlockPlan(key,index,false),label=upgradePlanLabel(plan),section=dashboardSectionConfig(key);
    return `<article class="prediction-card dashboard-locked-card access-locked" data-upgrade-plan="${escapeHtml(plan)}" data-upgrade-section="${escapeHtml(section.label||key)}"><div class="locked-ghost"><span></span><i>VS</i><span></span></div><div class="locked-pick-copy"><b aria-hidden="true">⌑</b><strong>Uzamknutý pick</strong><small>Dostupné od ${escapeHtml(label.replace(/^BlinQ\s+/i,''))}</small><button type="button" class="btn btn-primary" data-upgrade-plan="${escapeHtml(plan)}" data-upgrade-section="${escapeHtml(section.label||key)}" data-upgrade-explicit="1">Upgrade →</button></div></article>`;
  }
  function translateSignalLabel(label){
    const raw=String(label||'Model signal');
    const legacy={'Celková výkonnosť':'Overall performance','Sila na povrchu':'Surface strength','Aktuálna forma':'Recent form','Vzájomné zápasy':'Head to head','Výkonnosť':'Performance','Forma':'Recent form'};
    const canonical=legacy[raw]||raw; return publicText(canonical);
  }

  function renderNavigation(){
    const referenceNav=document.querySelector('.reference-navigation');
    const predictionRoutes=new Set(['predictions','prime','top_daily','value','doubles','ace','sg']);
    const modelRoutes=new Set(['model_data','methodology','how_blinq_works']);
    const referenceRoute=predictionRoutes.has(state.route)?'predictions':['results','bracket','compare'].includes(state.route)?state.route:modelRoutes.has(state.route)?'model_data':state.route==='account'?'account':'';
    const resultsLocked=!resultsAccessAllowed();
    const resultsMismatch=resultsServerAccessMismatch();
    const resultsPlan=resultsLocked&&!resultsMismatch?firstResultsUnlockPlan():'';
    const decorateResultsAccess=node=>{
      if(!node)return;
      node.classList.toggle('access-nav-locked',resultsLocked);
      if(resultsLocked){
        if(resultsMismatch){
          // Do not upsell an already entitled member when API and presentation
          // settings disagree (for example during an admin-storage outage).
          delete node.dataset.upgradePlan;
          delete node.dataset.upgradeSection;
          delete node.dataset.upgradeExplicit;
          node.setAttribute('aria-label',lcopy('Results temporarily unavailable','Výsledky sú dočasne nedostupné','Výsledky jsou dočasně nedostupné'));
        }else{
          node.dataset.upgradePlan=resultsPlan;
          node.dataset.upgradeSection=lcopy('Results','Výsledky','Výsledky');
          node.dataset.upgradeExplicit='1';
          node.setAttribute('aria-label',`${lcopy('Results','Výsledky','Výsledky')} · ${accessHintDetails(resultsPlan,'').title}`);
        }
      }else{
        delete node.dataset.upgradePlan;
        delete node.dataset.upgradeSection;
        delete node.dataset.upgradeExplicit;
        node.setAttribute('aria-label',lcopy('Results','Výsledky','Výsledky'));
      }
    };
    const comparatorLocked=!comparatorPlanAllowed();
    const comparatorPlan=comparatorLocked?firstComparatorUnlockPlan():'';
    const decorateComparatorAccess=node=>{
      if(!node)return;
      node.classList.toggle('comparator-nav-locked',comparatorLocked);
      if(comparatorLocked){
        node.dataset.upgradePlan=comparatorPlan;
        node.dataset.upgradeSection=lcopy('Match Comparator','Porovnávač','Porovnávač');
        node.setAttribute('aria-label',`${lcopy('Match Comparator','Porovnávač','Porovnávač')} · ${accessHintDetails(comparatorPlan,'').title}`);
      }else{
        delete node.dataset.upgradePlan;
        delete node.dataset.upgradeSection;
        node.setAttribute('aria-label',lcopy('Match Comparator','Porovnávač','Porovnávač'));
      }
      // Prevent the generic tooltip from overlapping the access hint.
      if(node.classList.contains('nav-icon-compare')){
        if(comparatorLocked)node.removeAttribute('data-nav-tooltip');
        else node.dataset.navTooltip=lcopy('Match Comparator','Porovnávač','Porovnávač');
      }
    };
    const syncRouteIcons=host=>{
      if(!host)return;
      host.querySelectorAll('[data-route]').forEach(node=>{
        const active=Boolean(referenceRoute)&&node.dataset.route===referenceRoute;
        node.classList.toggle('active',active);
        if(active)node.setAttribute('aria-current','page');else node.removeAttribute('aria-current');
      });
      decorateResultsAccess(host.querySelector('[data-route="results"]'));
      decorateComparatorAccess(host.querySelector('[data-route="compare"]'));
    };
    if(referenceNav){
      syncRouteIcons(referenceNav);
    }
    document.querySelectorAll('.mobile-icon-nav').forEach(syncRouteIcons);
    document.querySelectorAll('#mobileTabs [data-route="results"]').forEach(decorateResultsAccess);
    document.querySelectorAll('#mobileTabs [data-route="compare"]').forEach(decorateComparatorAccess);
    const profileAdmin=$('profileAdminLink');if(profileAdmin)profileAdmin.hidden=!isAdminAccount();
  }

  function safeLink(value, fallback='#predictions'){
    const text=String(value||'').trim();
    if(!text||/[\\\x00-\x1f\x7f]/.test(text))return fallback;
    if(text.startsWith('#')&&!text.startsWith('##'))return text;
    if(text.startsWith('/')&&!text.startsWith('//'))return text;
    return safeExternalUrl(text)||fallback;
  }
  function isExternalLink(value){ return /^https:\/\//i.test(String(value||'')); }
  function safeExternalUrl(value){
    const text=String(value||'').trim();
    if(!text||/[\\\x00-\x1f\x7f]/.test(text))return '';
    const authority=/^https:\/\/([^/?#]+)/i.exec(text)?.[1];
    if(!authority||authority.includes('@'))return '';
    try{const parsed=new URL(text);return parsed.protocol==='https:'&&parsed.host&&!parsed.username&&!parsed.password?parsed.href:'';}catch{return '';}
  }
  function shortModelVersion(value){
    const text=String(value||'').trim();
    if(!text)return '';
    const match=text.match(/^(v?\d+(?:[._-]\d+){0,3})/i);
    return (match?.[1]||text.split(/[+\s]/)[0]||text).slice(0,18);
  }
  function contentActive(content){
    if(content?.enabled===false)return false;
    const now=Date.now();
    const from=content?.active_from?Date.parse(content.active_from):NaN;
    const until=content?.active_until?Date.parse(content.active_until):NaN;
    if(Number.isFinite(from)&&now<from)return false;
    if(Number.isFinite(until)&&now>until)return false;
    return true;
  }
  function internalFallbackContent(){
    return clone(state.ui?.ad_fallbacks?.internal||{eyebrow:'BLINQ',headline:'BlinQ Tennis Intelligence',text:'No active advertisement or RSS item is available right now.',button_text:'Open dashboard',link:'#predictions',route:'predictions',theme:'blue'});
  }
  function fallbackContent(item,index=0){
    const original=item?.content||{};
    const preference=String(original.ad_hidden_fallback||'auto').toLowerCase();
    const news=state.newsPool||[];
    const images=state.ui?.ad_fallbacks?.fallback_images||[];
    const useNews=(preference==='rss'||preference==='auto')&&news.length;
    if(useNews){
      const article=index < news.length ? news[index] : null;
      if(article){
      return {type:'rss',enabled:true,eyebrow:article.source||'TENNIS NEWS',headline:article.title||'Tennis news',text:article.published_at?`Published ${fmtDate(article.published_at)}`:'Latest tennis coverage',button_text:'Read article →',link:article.url,route:'',theme:'blue',sponsored:false,campaign_id:`rss:${String(article.source||'news').toLowerCase().replace(/[^a-z0-9]+/g,'-').slice(0,50)}`,advertiser_id:'rss',span:original.span||1,image_url:''};
      }
    }
    const useImage=preference==='image'&&images.length;
    if(useImage){
      const src=String(images[index%images.length]||'');
      return {...internalFallbackContent(),type:'image',image_url:src,campaign_id:`fallback-image-${index+1}`,advertiser_id:'blinq',span:original.span||1};
    }
    return {...internalFallbackContent(),type:'internal',campaign_id:'blinq-neutral-fallback',advertiser_id:'blinq',span:original.span||1};
  }
  function resolvedBannerContent(item,index=0){
    const content=item?.content||{};
    const ad=content.type==='advertisement'||content.sponsored===true;
    if(!contentActive(content))return fallbackContent({...item,content},index);
    if(content.type==='rss')return fallbackContent({...item,content:{...content,ad_hidden_fallback:'rss'}},index);
    return content;
  }
  function marketingAvatarUrl(planId){
    const id=String(planId||'').toLowerCase();
    const entry=state.ui?.assets?.account_avatars?.[id]||{};
    // v6.5.16: membership artwork is image-only. Plan labels are rendered beside
    // the avatar and never baked/overlaid into the circular artwork.
    return avatarAssetSrc(entry.marketing||entry.default||entry.w||entry.m||'');
  }

  function bannerAttrs(item,content){
    const slot=String(item.id||'');
    const campaign=String(content?.campaign_id||slot);
    const advertiser=String(content?.advertiser_id||'unassigned');
    return `data-banner-slot="${escapeHtml(slot)}" data-campaign-id="${escapeHtml(campaign)}" data-advertiser-id="${escapeHtml(advertiser)}"`;
  }
  function heroConfig(){
    return state.ui?.hero_banner||{};
  }
  function heroItems(){
    const cfg=heroConfig();
    const requested=Math.max(0,Math.min(5,Number(cfg.slot_count??1)||0));
    if(cfg.enabled===false||!requested)return [];
    return elementList('hero_banner','hero').slice(0,requested).filter(item=>item?.content?.enabled!==false);
  }
  function heroImageHtml(content,index=0){
    const desktop=safeLink(content?.image_url,'');
    const mobile=safeLink(content?.mobile_image_url,'');
    if(!desktop||desktop.startsWith('#'))return '';
    const fit=['cover','contain'].includes(String(content?.image_fit||'cover'))?String(content.image_fit||'cover'):'cover';
    const position=['center','left','right','top','bottom'].includes(String(content?.image_position||'center'))?String(content.image_position||'center'):'center';
    const first=Number(index)===0;
    const img=`<img class="hero-slide-image fit-${escapeHtml(fit)} pos-${escapeHtml(position)}" src="${escapeHtml(desktop)}" alt="" loading="${first?'eager':'lazy'}" decoding="async"${first?' fetchpriority="high"':''}>`;
    return mobile&&!mobile.startsWith('#')?`<picture class="hero-slide-picture"><source media="(max-width: 900px)" srcset="${escapeHtml(mobile)}">${img}</picture>`:img;
  }
  function heroSlideHtml(item,index){
    const rawContent=resolvedBannerContent(item,index),c={...rawContent,eyebrow:publicText(rawContent.eyebrow||''),headline:publicText(rawContent.headline||''),accent_text:publicText(rawContent.accent_text||''),text:publicText(rawContent.text||''),button_text:publicText(rawContent.button_text||'')},route=c.route||'',rawLink=String(c.link||'').trim(),href=rawLink?safeLink(rawLink,route?`#${route}`:'#predictions'):'',external=isExternalLink(href);
    const theme=String(c.theme||'violet').replace(/[^a-z0-9_-]/gi,'');
    const showCopy=c.show_copy!==false;
    const sponsored=c.sponsored?'<span class="sponsored-label hero-sponsored">SPONSORED</span>':'';
    const image=heroImageHtml(c,index);
    const art=image?'':`<div class="dashboard-hero-ball" aria-hidden="true"><i></i><b></b></div>`;
    const title=String(c.headline||'').trim();
    const titleHtml=title?`<h2><strong>${bannerLineHtml(title)}</strong></h2>`:'';
    const heroEyebrow=Object.prototype.hasOwnProperty.call(c,'eyebrow')?String(c.eyebrow||'').trim():'BLINQ';
    const subtitle=String(c.text||'').trim();
    const social=heroSocialLinksHtml(c,false,true);
    const copy=showCopy?`<div class="dashboard-hero-copy">${heroEyebrow?`<small>${bannerLineHtml(heroEyebrow)}</small>`:''}${titleHtml}${subtitle?`<p>${bannerLineHtml(subtitle)}</p>`:''}${c.button_text?`<b class="hero-slide-cta">${bannerLineHtml(c.button_text)} →</b>`:''}</div>`:'';
    const hit=href?`<a class="hero-slide-hitarea" href="${escapeHtml(href)}" ${external?'target="_blank" rel="noopener"':''} ${route&&!external?`data-route="${escapeHtml(route)}"`:''} aria-label="${escapeHtml(c.button_text||c.headline||'Otvoriť banner')}"></a>`:'';
    return `<div class="dashboard-hero hero-slide theme-${escapeHtml(theme)}${bannerCreativeClasses(c)}${index===state.heroIndex?' is-active':''}${showCopy?'':' hero-image-only'}" ${bannerCreativeStyle(c)} data-hero-index="${index}" data-ui-element="${escapeHtml(item.id)}" ${bannerAttrs(item,c)} aria-hidden="${index===state.heroIndex?'false':'true'}">${hit}${sponsored}${image}${copy}${social}${art}</div>`;
  }
  function clearHeroRotation(){
    if(state.heroTimer){clearInterval(state.heroTimer);state.heroTimer=null;}
  }
  // Keep editor-chosen copy placement unless it would clip the public mobile banner.
  // A fixed 128px hero and per-banner mobile Y values can otherwise cut off text.
  function fitMobileHeroCopy(slide){
    const copy=slide?.querySelector('.dashboard-hero-copy');
    if(!copy)return;
    // Re-evaluate from the published editor position after a resize or slide change.
    copy.style.removeProperty('top');
    if(!window.matchMedia('(max-width: 900px)').matches)return;
    const frame=slide.getBoundingClientRect(),block=copy.getBoundingClientRect();
    const inset=8;
    if(!frame.height||!block.height||block.height>frame.height-inset*2)return;
    let shift=0;
    if(block.top<frame.top+inset)shift=frame.top+inset-block.top;
    if(block.bottom+shift>frame.bottom-inset)shift+=frame.bottom-inset-(block.bottom+shift);
    if(Math.abs(shift)<0.5)return;
    const currentTop=parseFloat(getComputedStyle(copy).top);
    if(Number.isFinite(currentTop)){
      copy.style.setProperty('top',`${Math.round((currentTop+shift)*10)/10}px`,'important');
    }
  }
  function setHeroSlide(index,restart=false){
    const host=$('dashboardHero'),slides=[...(host?.querySelectorAll('.hero-slide')||[])];
    if(!slides.length)return;
    state.heroIndex=((Number(index)||0)%slides.length+slides.length)%slides.length;
    slides.forEach((slide,i)=>{const active=i===state.heroIndex;slide.classList.toggle('is-active',active);slide.setAttribute('aria-hidden',active?'false':'true');slide.tabIndex=active?0:-1;});
    [...host.querySelectorAll('[data-hero-dot]')].forEach((dot,i)=>{const active=i===state.heroIndex;dot.classList.toggle('is-active',active);dot.setAttribute('aria-current',active?'true':'false');});
    requestAnimationFrame(()=>fitMobileHeroCopy(slides[state.heroIndex]));
    if(restart)startHeroRotation();
  }
  function startHeroRotation(){
    clearHeroRotation();
    const cfg=heroConfig(),slides=heroItems();
    if(cfg.auto_rotate===false||slides.length<2||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const seconds=Math.max(3,Math.min(300,Number(cfg.rotation_seconds)||10));
    state.heroTimer=setInterval(()=>{if(state.heroPaused||document.hidden||state.route!=='predictions')return;setHeroSlide(state.heroIndex+1,false);},seconds*1000);
  }
  function renderHeroBanner(){
    const host=$('dashboardHero');if(!host)return;
    clearHeroRotation();
    const cfg=heroConfig(),items=heroItems();
    if(!items.length){host.hidden=true;host.innerHTML='';return;}
    host.hidden=false;
    state.heroIndex=Math.max(0,Math.min(state.heroIndex,items.length-1));
    host.innerHTML=items.map((item,index)=>heroSlideHtml(item,index)).join('')+(cfg.show_dots!==false&&items.length>1?`<div class="hero-dots" aria-label="Hlavný banner slides">${items.map((_,index)=>`<button type="button" data-hero-dot="${index}" class="${index===state.heroIndex?'is-active':''}" aria-label="Show banner ${index+1}" aria-current="${index===state.heroIndex?'true':'false'}"></button>`).join('')}</div>`:'');
    host.onmouseenter=()=>{if(cfg.pause_on_hover!==false)state.heroPaused=true;};
    host.onmouseleave=()=>{state.heroPaused=false;};
    host.querySelectorAll('[data-hero-dot]').forEach(dot=>dot.addEventListener('click',event=>{event.preventDefault();event.stopPropagation();setHeroSlide(Number(dot.dataset.heroDot)||0,true);}));
    setHeroSlide(state.heroIndex,false);
    if(!state.heroCopyFitResizeBound){
      state.heroCopyFitResizeBound=true;
      window.addEventListener('resize',()=>{
        requestAnimationFrame(()=>fitMobileHeroCopy($('dashboardHero')?.querySelector('.hero-slide.is-active')));
      });
    }
    installBannerTracking(host);
    startHeroRotation();
  }


  function visitorId(){
    const key='blinq_banner_visitor_v1'; let value=localStorage.getItem(key);
    if(!value){const secure=(window.crypto&&typeof window.crypto.randomUUID==='function')?window.crypto.randomUUID():'';value=secure||`${Date.now()}-${Math.random().toString(36).slice(2)}`;localStorage.setItem(key,value);} return value;
  }
  function trackBanner(node,eventType){
    if(!node?.dataset?.bannerSlot||!analyticsConsentAllowed())return;
    const payload={event_type:eventType,slot_id:node.dataset.bannerSlot,campaign_id:node.dataset.campaignId||node.dataset.bannerSlot,advertiser_id:node.dataset.advertiserId||'unassigned',client_id:visitorId()};
    BlinqAuth.bannerEvent(payload,eventType==='click').catch(()=>{});
  }
  function installBannerTracking(root=document){
    const nodes=[...root.querySelectorAll?.('[data-banner-slot]')||[]]; if(!nodes.length)return;
    if(!('IntersectionObserver' in window))return;
    if(!state.bannerObserver){
      const threshold=Math.max(.1,Math.min(1,Number(state.ui?.analytics?.impression_threshold)||.5));
      state.bannerObserver=new IntersectionObserver(entries=>entries.forEach(entry=>{
        const node=entry.target;
        if(entry.intersectionRatio>=threshold&&!node.dataset.impressionTracked){
          if(state.bannerTimers.get(node))return;
          const timer=setTimeout(()=>{if(node.isConnected&&!node.dataset.impressionTracked){node.dataset.impressionTracked='1';trackBanner(node,'impression');}state.bannerTimers.delete(node);},Math.max(250,Number(state.ui?.analytics?.impression_ms)||1000));
          state.bannerTimers.set(node,timer);
        }else if(entry.intersectionRatio<threshold){const timer=state.bannerTimers.get(node);if(timer){clearTimeout(timer);state.bannerTimers.delete(node);}}
      }),{threshold:[threshold]});
    }
    nodes.forEach(node=>state.bannerObserver.observe(node));
  }
  async function loadNewsPool(){
    const rssSlots=elementList('hero_banner','hero').some(item=>item.content?.type==='rss');
    const adSlots=elementList('hero_banner','hero').some(item=>item.content?.type==='advertisement'||item.content?.sponsored===true);
    const needed=Boolean(state.ui?.ad_fallbacks?.rss_enabled!==false&&(rssSlots||adSlots));
    if(!needed){state.newsPool=[];return;}
    try{const data=await BlinqAuth.contentNews();state.newsPool=Array.isArray(data?.items)?data.items:[];}catch{state.newsPool=[];}
  }
  function accountPlan(){
    if(state.previewPlan && isAdminAccount()) return state.previewPlan;
    const account=state.feed?.account||{};
    if(account.is_admin||String(account.role||'').toLowerCase()==='admin')return 'admin';
    const status=String(account.status||'expired').toLowerCase();
    if(status==='trial')return 'rookie';
    if(!['active','lifetime'].includes(status))return 'expired';
    return String(account.plan||'expired').toLowerCase();
  }
  function configuredElementAccess(id, plan=accountPlan()){
    if(plan==='admin' && !state.previewPlan) return 'active';
    const value=String(elements()?.[id]?.access?.[plan]||'active').toLowerCase();
    return accessStates.includes(value)?value:'active';
  }
  function resultsServerAccessMismatch(plan=accountPlan()){
    return !state.previewPlan && plan!=='admin'
      && state.feed?.entitlements?.results===false
      && configuredElementAccess('SIDEBAR_RESULTS',plan)==='active';
  }
  function elementAccess(id, plan=accountPlan()){
    if(plan==='admin' && !state.previewPlan) return 'active';
    // A published UI configuration can change independently of this frontend.
    // For Results, the authenticated server entitlement is authoritative.
    if(id==='SIDEBAR_RESULTS' && !state.previewPlan && plan===accountPlan()){
      const allowed=state.feed?.entitlements?.results;
      if(typeof allowed==='boolean')return allowed?'active':'locked';
    }
    return configuredElementAccess(id,plan);
  }
  function accessLabel(plan=accountPlan()){
    return state.ui?.plans?.[plan]?.label || String(plan||'').toUpperCase();
  }
  function applyAccessStates(root=document){
    root.querySelectorAll?.('[data-ui-element]').forEach(node=>{
      const id=node.dataset.uiElement; const mode=elementAccess(id);
      node.classList.remove('ui-state-active','ui-state-locked','ui-state-blurred','ui-state-hidden','access-locked');
      node.classList.add(`ui-state-${mode}`); node.dataset.uiState=mode;
      node.setAttribute('aria-disabled',mode==='active'?'false':'true');
      if(mode!=='active'){
        node.classList.add('access-locked');
        if(id==='SIDEBAR_RESULTS'&&resultsServerAccessMismatch()){
          delete node.dataset.upgradePlan;
          delete node.dataset.upgradeSection;
          delete node.dataset.upgradeExplicit;
          delete node.dataset.accessAutoLock;
          node.dataset.uiStateLabel=lcopy('Temporarily unavailable','Dočasne nedostupné','Dočasně nedostupné');
        }else{
          if(!node.dataset.upgradePlan){
            const sectionKey=dashboardSectionKeyForSidebarElement(id)||'top_daily';
            node.dataset.upgradePlan=id==='SIDEBAR_RESULTS'?firstResultsUnlockPlan():firstUnlockPlan(sectionKey,0,true);
            node.dataset.upgradeSection=node.textContent?.trim().slice(0,70)||dashboardSectionConfig(sectionKey).label||'BlinQ';
            node.dataset.accessAutoLock='1';
          }
          const required=String(upgradePlanLabel(node.dataset.upgradePlan||'pro')||node.dataset.upgradePlan||'PRO').replace(/^BlinQ\s+/i,'').toUpperCase();
          node.dataset.uiStateLabel=uiCopyTemplate('access.requires',lcopy(`Requires ${required}`,`Vyžaduje ${required}`,`Vyžaduje ${required}`),{plan:required});
        }
      }else{node.dataset.uiStateLabel='';if(node.dataset.accessAutoLock==='1'){delete node.dataset.upgradePlan;delete node.dataset.upgradeSection;delete node.dataset.accessAutoLock;}}
    });
  }
  function refreshTopPlanCta(){
    const button=$('topUpgradeButton'),label=$('topUpgradeLabel');if(!button||!label)return;
    const plan=accountPlan();
    if(plan==='goat'){button.hidden=true;return;}
    const current=membershipHierarchy.indexOf(plan);
    const next=current>=0&&current<membershipHierarchy.length-1?membershipHierarchy[current+1]:'pro';
    button.hidden=false;button.dataset.upgradePlan=next;button.dataset.upgradeSection='BlinQ Membership';
    label.textContent=lcopy('Upgrade','Upgrade','Upgrade');
  }
  function updateLanguageLinks(){
    document.querySelectorAll('#footerLanguages [data-lang],#authLanguages [data-lang]').forEach(link=>{const lang=link.dataset.lang||'sk';link.href=link.closest('#authLanguages')?`?lang=${encodeURIComponent(lang)}`:`?lang=${encodeURIComponent(lang)}#${encodeURIComponent(state.route||'predictions')}`;link.classList.toggle('active',lang===locale);});
  }
  const cookieConsentKey='blinq_cookie_consent_v1';
  function cookieConsentValue(){try{return localStorage.getItem(cookieConsentKey)||'';}catch{return '';}}
  function analyticsConsentAllowed(){return cookieConsentValue()==='analytics';}
  function saveCookieConsent(value){try{localStorage.setItem(cookieConsentKey,value);}catch{}renderCookieConsent(false);}
  function renderCookieConsent(force=false){
    const host=$('cookieConsent');if(!host)return;
    if(state.route==='admin'){host.hidden=true;return;}
    const copy=state.siteContent?.cookie_banner?.[contentLocale?.()||locale]||state.siteContent?.cookie_banner?.sk||{};
    const saved=cookieConsentValue();
    host.hidden=Boolean(saved)&&!force;
    if($('cookieConsentTitle'))$('cookieConsentTitle').textContent=copy.title||'Súkromie a cookies';
    if($('cookieConsentText'))$('cookieConsentText').textContent=copy.text||'';
    if($('cookieEssentialOnly'))$('cookieEssentialOnly').textContent=copy.essential||'Iba nevyhnutné';
    if($('cookieAcceptAnalytics'))$('cookieAcceptAnalytics').textContent=copy.accept||'Povoliť analytiku';
  }
  function showPublicContentDialog(route){
    const dialog=$('publicContentDialog'),host=$('publicContentDialogContent');if(!dialog||!host)return;
    host.innerHTML=renderSiteContentPage(route)||'<section class="content-page"><p>Obsah nie je dostupný.</p></section>';
    
    if(!dialog.open)dialog.showModal();
  }
  function telegramPlanAllowed(minPlan){
    const required=String(minPlan||'rookie').toLowerCase(),current=accountPlan();
    if(current==='admin')return true;
    const ci=membershipHierarchy.indexOf(current),ri=membershipHierarchy.indexOf(required);
    return ci>=0&&ri>=0&&ci>=ri;
  }
  function renderTelegramGroupsPanel(){
    const host=$('telegramGroupsPanel');if(!host)return;
    const cfg=state.ui?.telegram_groups||{},groups=Array.isArray(cfg.groups)?cfg.groups.filter(row=>row&&row.enabled!==false):[];
    if(cfg.enabled===false||!groups.length){host.hidden=true;host.innerHTML='';return;}
    const cards=groups.map((group,index)=>{
      const minPlan=membershipHierarchy.includes(String(group.min_plan||'rookie').toLowerCase())?String(group.min_plan).toLowerCase():'rookie';
      const allowed=telegramPlanAllowed(minPlan),url=safeExternalUrl(group.url||'');
      const title=publicText(String(group.title||`Telegram ${index+1}`)),description=publicText(String(group.description||'')),cta=publicText(String(group.cta||'Otvoriť Telegram'));
      const accessBadge=minPlan==='rookie'?'ROOKIE':String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
      const defaultBadge=minPlan==='rookie'?'KOMUNITA':accessBadge;
      const badge=publicText(Object.prototype.hasOwnProperty.call(group,'badge')?String(group.badge||'').trim():defaultBadge);
      const action=allowed?(url?`<a class="tg-group-cta" href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(cta)} <span>↗</span></a>`:`<span class="tg-group-cta is-disabled">${escapeHtml(publicText('Doplň odkaz v Admin → Telegram'))}</span>`):`<button class="tg-group-cta is-locked" type="button" data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(title)}">${escapeHtml(lcopy(`Requires ${accessBadge}`,`Vyžaduje ${accessBadge}`,`Vyžaduje ${accessBadge}`))} <span>→</span></button>`;
      return `<article class="tg-group-card${allowed?'':' is-locked'}"><div class="tg-group-icon" aria-hidden="true"><svg viewBox="0 0 24 24"><path d="M20.6 4.1 3.9 10.5c-1.14.46-1.13 1.1-.2 1.39l4.28 1.34 1.64 5.05c.2.56.1.78.69.78.46 0 .66-.21.92-.46l2.08-2.03 4.33 3.2c.8.44 1.37.21 1.57-.74l2.84-13.39c.29-1.17-.45-1.7-1.45-1.54Z"></path></svg></div><div class="tg-group-copy">${badge?`<small>${escapeHtml(badge)}</small>`:''}<strong>${escapeHtml(title)}</strong><p>${escapeHtml(description)}</p></div>${action}</article>`;
    }).join('');
    const panelEyebrow=publicText(Object.prototype.hasOwnProperty.call(cfg,'eyebrow')?String(cfg.eyebrow||'').trim():'BLINQ COMMUNITY');
    host.hidden=false;host.classList.add('tg-compact');host.innerHTML=`<div class="tg-panel-head"><div>${panelEyebrow?`<small>${escapeHtml(panelEyebrow)}</small>`:''}<h2>${escapeHtml(publicText(String(cfg.title||'Telegram skupiny')))}</h2><p>${escapeHtml(publicText(String(cfg.description||'')))}</p></div></div><div class="tg-group-grid">${cards}</div>`;
  }
  function renderAllUiContent(){ applyEditableUiCopy(); if(state.bannerObserver){state.bannerObserver.disconnect();state.bannerObserver=null;}state.bannerTimers=new WeakMap();renderNavigation(); wireDashboardSearch(); applyManagedPageBackground(); renderHeroBanner(); renderMarketSections(false); renderDashboardResultsPreview(); renderDashboardComposition(); renderDashboardKpis(); renderTelegramGroupsPanel(); refreshTopPlanCta(); updateLanguageLinks(); applyAccessStates(); renderInsightBell(); renderProjectGroupBar(); renderSystemFooterStatus(); translatePublicDom(document.body); }

  function auth(mode='login'){
    feedGeneration++;
    $('appShell').hidden=true;
    state.authMode=mode; $('authMessage').textContent=''; if($('resendVerification'))$('resendVerification').hidden=true;
    $('authDialog').dataset.mode=mode;
    $('nameLabel').hidden=mode!=='signup'; $('emailLabel').hidden=mode==='recovery'; $('passwordLabel').hidden=mode==='reset'; if($('authLegalConsentLabel'))$('authLegalConsentLabel').hidden=mode!=='signup'; if(mode!=='signup'&&$('authLegalConsent'))$('authLegalConsent').checked=false;
    $('authEmail').required=mode!=='recovery'; $('authPassword').required=mode!=='reset'; $('authName').required=mode==='signup';
    // Never apply the new-account password policy to sign-in. Older Firebase
    // accounts may legitimately have a 6- or 7-character password; a static
    // minlength=8 made the browser block the submit event before our handler
    // could call Firebase, which looked like a broken login button.
    $('authPassword').minLength=(mode==='signup'||mode==='recovery')?8:0;
    $('authPassword').autocomplete=mode==='login'?'current-password':'new-password';
    const authFallback={login:'Sign in to your analytics workspace',signup:'Get access',reset:'Restore your access',recovery:'Set a new password'}[mode];
    const authCopyKey={login:'auth.login_title',signup:'auth.signup_title',reset:'auth.reset_title',recovery:'auth.recovery_title'}[mode];
    if(mode==='login'){
      $('authTitle').textContent=uiCopy('auth.login_title',lcopy('Sign in to BlinQ','Prihlásenie do BlinQ','Přihlášení do BlinQ'));
      $('authSubtitle').textContent=uiCopy('auth.login_subtitle',publicText(authFallback));$('authSubtitle').hidden=false;
    }else{
      $('authTitle').textContent=uiCopy(authCopyKey,publicText(authFallback));
      $('authSubtitle').textContent='';$('authSubtitle').hidden=true;
    }
    $('authSubmit').textContent=publicText({login:'Sign in',signup:'Create account',reset:'Send recovery link',recovery:'Save password'}[mode]);
    $('switchSignup').textContent=publicText(mode==='login'?'Create account':'Back to sign in'); $('switchReset').hidden=mode!=='login';
    $('authSubmit').disabled=!state.authEnabled;
    if(!state.authEnabled)$('authMessage').textContent=publicText('Authentication is temporarily unavailable.');else $('authMessage').textContent='';
    $('appShell').hidden=true; translatePublicDom(document.body);
    if(!$('authDialog').open) $('authDialog').showModal();
  }

  async function handleAuthSubmit(event){
    event.preventDefault();
    const button=$('authSubmit'),message=$('authMessage'),passwordInput=$('authPassword'),emailInput=$('authEmail');
    const email=emailInput.value.trim().toLowerCase(), password=passwordInput.value;
    emailInput.value=email;
    if(!email && state.authMode!=='recovery'){message.textContent=publicText('Enter your email address.');emailInput.focus();return;}
    if(state.authMode!=='recovery'&&!emailInput.checkValidity()){message.textContent=publicText('Enter a valid email address.');emailInput.focus();return;}
    const domain=email.split('@')[1]||'';
    const domainFix={
      'gmail.con':'gmail.com','gmail.comr':'gmail.com','gmail.co':'gmail.com',
      'gmai.com':'gmail.com','gmial.com':'gmail.com','outlook.con':'outlook.com'
    }[domain];
    if(state.authMode!=='recovery'&&domainFix){message.textContent=`Skontroluj e-mail: doména ${domain} vyzerá ako preklep. Myslel si ${domainFix}?`;emailInput.focus();return;}
    if(['login','signup','recovery'].includes(state.authMode)&&!password){message.textContent=publicText('Enter your password.');passwordInput.focus();return;}
    if(['signup','recovery'].includes(state.authMode)&&password.length<8){message.textContent=publicText('Choose a password with at least eight characters.');passwordInput.focus();return;}
    if(state.authMode==='signup'){const nick=$('authName').value.trim();if(!/^@?[A-Za-z0-9_]{5,32}$/.test(nick)){message.textContent='Telegram nickname musí mať 5–32 znakov: písmená, čísla alebo _.';$('authName').focus();return;}if(!$('authLegalConsent')?.checked){message.textContent='Pre vytvorenie účtu potvrď Podmienky používania a Ochranu súkromia.';$('authLegalConsent')?.focus();return;}}
    button.disabled=true; button.dataset.busy='1'; message.textContent=publicText('Working…');
    try{
      const authStatus=await BlinqAuth.ensureReady();
      state.authEnabled=Boolean(authStatus?.enabled);
      if(state.authMode==='reset'){ await BlinqAuth.reset(email); $('authMessage').textContent=publicText('If the account exists, check your email for the recovery link.'); return; }
      if(state.authMode==='recovery') await BlinqAuth.update({password});
      else if(state.authMode==='signup'){
        const result=await BlinqAuth.signUp(email,password,$('authName').value.trim(),{version:String(state.siteContent?.updated_at||'2026-09-16'),locale:contentLocale()});
        if(result?.verification_required){
          auth('login');$('authEmail').value=email;$('authPassword').value='';
          if(result.email_delivery_failed){
            $('authMessage').textContent=lcopy(
              'Your account was created, but the verification email could not be sent. Use “Send verification email again”.',
              'Účet bol vytvorený, ale overovací e-mail sa nepodarilo odoslať. Použi „Poslať overovací e-mail znova“.',
              'Účet byl vytvořen, ale ověřovací e-mail se nepodařilo odeslat. Použij „Poslat ověřovací e-mail znovu“.'
            );
            if($('resendVerification'))$('resendVerification').hidden=false;
          }else{
            $('authMessage').textContent=publicText('Verification email sent. Open the link in your inbox, then sign in.');
          }
          return;
        }
      } else await BlinqAuth.signIn(email,password);
      // Keep the modal visible while the workspace is being authorized. The
      // feed loader closes it only after a successful authenticated response.
      // This avoids the old close/reopen flash and guarantees that API errors
      // stay visible to the user instead of looking like a dead login button.
      $('authPassword').value='';
      await loadFeed();
    } catch(error){
      const code=String(error.code||'').toLowerCase();
      const verification=code==='email_not_verified';
      const suspended=code==='account_suspended';
      $('authMessage').textContent=verification
        ?publicText('Your email is not verified yet. Open the verification link or resend the email.')
        :suspended
          ?publicText('This BlinQ account is suspended. Contact us via the official BlinQ Telegram channel if you believe this is a mistake.')
          :publicText(error.message||'Sign-in failed. Please try again.');
      if($('resendVerification'))$('resendVerification').hidden=!verification;
      if(!$('authDialog').open)$('authDialog').showModal();
    }
    finally{ button.dataset.busy='0'; button.disabled=!state.authEnabled; }
  }

  function normalize(row){
    const player1=row?.player1||{},player2=row?.player2||{};
    const rawP1=player1?.probability,rawP2=player2?.probability;
    const p1=rawP1==null||rawP1===''?null:Number(rawP1),p2=rawP2==null||rawP2===''?null:Number(rawP2);
    const p1Known=Number.isFinite(p1),p2Known=Number.isFinite(p2);
    const inferredWinner=p1Known&&p2Known?(p1>=p2?player1?.id:player2?.id):'';
    const winnerId=String(row?.winner_id || inferredWinner || '');
    const winner=winnerId===String(player1?.id)?player1:winnerId===String(player2?.id)?player2:null;
    const probability=p1Known&&p2Known?Math.max(p1,p2):p1Known?p1:p2Known?p2:null;
    const betting=row?.betting&&typeof row.betting==='object'?row.betting:{};
    return {id:row?.event_id||row?.id,date:row?.scheduled_at,tour:String(row?.tour||'').toUpperCase(),tournament:row?.tournament||'Tournament',surface:row?.surface||'unknown',round:row?.round||'',p1:player1?.name||'Player 1',p2:player2?.name||'Player 2',p1Id:player1?.id,p2Id:player2?.id,p1Prob:p1,p2Prob:p2,p1Rank:player1?.rank??null,p2Rank:player2?.rank??null,p1PrevRank:player1?.previous_rank??null,p2PrevRank:player2?.previous_rank??null,p1BestRank:player1?.best_rank??null,p2BestRank:player2?.best_rank??null,p1RankingPoints:player1?.ranking_points??null,p2RankingPoints:player2?.ranking_points??null,p1Country:player1?.country_code||'',p2Country:player2?.country_code||'',p1Photo:playerPhotoSource(row,player1,'player1'),p2Photo:playerPhotoSource(row,player2,'player2'),pick:winner?.name||'—',pickId:winnerId,probability,confidence:Number.isFinite(probability)?confidenceBand(probability):'unknown',signals:Array.isArray(row?.signals)?row.signals:[],quality:row?.quality&&typeof row.quality==='object'?row.quality:{},dataDepth:Number(row?.data_depth),odds:firstFinite(betting.odds,row?.odds),edge:firstFinite(betting.edge,row?.edge),expectedValue:firstFinite(betting.expected_value,row?.expected_value),bettingDay:betting.betting_day||'',model:row?.model_version||state.feed?.model?.version||'',raw:row};
  }

  function populateSelect(id,values,label){ const select=$(id),selected=select.value; select.innerHTML=`<option value="">${label}</option>`; [...values].filter(Boolean).sort().forEach(value=>{const opt=document.createElement('option');opt.value=value;opt.textContent=String(value).replaceAll('_',' ');select.appendChild(opt)}); if([...select.options].some(o=>o.value===selected)) select.value=selected; }
  function populateFilters(){ const rows=(state.feed.upcoming||[]).map(normalize); populateSelect('tournamentFilter',new Set(rows.map(x=>x.tournament)),publicText('All Tournaments')); populateSelect('surfaceFilter',new Set(rows.map(x=>x.surface)),publicText('All Surfaces')); }
  function rankedPredictions(){
    return shortOddsDisplayRows(marketRows('prime')).map(normalize).map((m,index)=>({...m,accessIndex:index}));
  }
  function filtered(){ const rows=rankedPredictions(),tour=$('tourFilter')?.value||'',tournament=$('tournamentFilter')?.value||'',surface=$('surfaceFilter')?.value||'',confidence=$('confidenceFilter')?.value||'',q=($('searchInput')?.value||'').trim().toLowerCase(); return rows.filter(m=>{ if(tour&&m.tour!==tour)return false;if(tournament&&m.tournament!==tournament)return false;if(surface&&m.surface!==surface)return false;if(confidence&&m.confidence!==confidence)return false;if(q&&!`${m.p1} ${m.p2} ${m.tournament}`.toLowerCase().includes(q))return false;return true; }); }

  function authenticLiveProjection(row){
    // An upcoming projection is a bet only if a corresponding bookmaker
    // market was actually priced and frozen before publication. Historical
    // result illustrations and confidence-derived estimates are NOT quotes.
    const odds=row?.odds==null?NaN:Number(row.odds);
    return row?.price_status==='priced_projection'
      &&Number.isFinite(odds)&&odds>=1.50
      &&Number.isInteger(Number(row?.provider_id))&&Number(row.provider_id)>0
      &&Boolean(row?.captured_at);
  }
  function authenticLocalAceProjection(row){
    // Local Aces remain projection_only with no external quote; never admit
    // missing-data cards, legacy dates, other markets or fabricated API prices.
    if(String(row?.market||'').toLowerCase()!=='aces'
      ||row?.price_status!=='projection_only'||row?.odds!=null
      ||row?.projection_model!=='ace-count-projection-v4')return false;
    const selected=String(row?.selection_id||'');
    if(!row?.event_id||!selected||![String(row?.player1?.id||''),String(row?.player2?.id||'')].includes(selected))return false;
    const scheduled=Date.parse(String(row?.scheduled_at||''));
    const projection=Number(row?.projection),opponent=Number(row?.opponent_projection);
    const confidence=Number(row?.projection_confidence);
    return Number.isFinite(scheduled)&&scheduled>=Date.parse('2026-11-01T05:00:00Z')
      &&Number.isFinite(projection)&&projection>=0
      &&Number.isFinite(opponent)&&opponent>=0
      &&Number.isFinite(confidence)&&confidence>=.60&&confidence<=1
      &&Number.isFinite(stableAceDisplayOdds(row));
  }
  function authenticAceWinnerProjection(row){
    // Independent pre-match two-player projection, not a bookmaker quote.
    if(String(row?.market||'').toLowerCase()!=='most_aces'
      ||row?.price_contract!=='player_superiority'
      ||row?.price_status!=='projection_only'||row?.odds!=null
      ||row?.projection_model!=='ace-count-projection-v4')return false;
    const selected=String(row?.selection_id||''),ids=[String(row?.player1?.id||''),String(row?.player2?.id||'')];
    const projection=Number(row?.projection),opponent=Number(row?.opponent_projection),confidence=Number(row?.projection_confidence);
    return Boolean(row?.event_id&&selected&&ids.includes(selected))
      &&Number.isFinite(Date.parse(String(row?.scheduled_at||'')))
      &&Number.isFinite(projection)&&Number.isFinite(opponent)&&projection>opponent
      &&Number.isFinite(confidence)&&confidence>=.60&&confidence<=.93;
  }
  function authenticMarketSectionRow(row,key){
    // Issued BlinQ statistical Most Aces prices have no provider ID. They
    // still belong in VIAC ES after strict frozen-contract validation.
    return authenticLiveProjection(row)||(key==='ace'&&(
      authenticLocalAceProjection(row)||authenticAceWinnerProjection(row)
      ||(String(row?.market||'').toLowerCase()==='most_aces'
        &&Number.isFinite(verifiedFrozenMostAcesLocalOdds(row)))));
  }
  function marketRows(key){
    // TOP200 has been retired. Old feed data must not recreate active picks.
    if(key==='top200')return [];
    const candidates={prime:['prime_picks','prime'],top_daily:['top_daily_picks','daily_picks','top_daily'],value:['value_picks','value'],doubles:['doubles_picks','doubles'],ace:['ace_picks','aces','ace_markets'],sg:['sg_picks','sets_games','set_game_picks']}[key]||[];
    for(const field of candidates){const value=state.feed?.[field];if(Array.isArray(value))return ['ace','sg'].includes(key)?value.filter(row=>authenticMarketSectionRow(row,key)):value;}
    const markets=state.feed?.markets;if(markets&&Array.isArray(markets[key]))return ['ace','sg'].includes(key)?markets[key].filter(row=>authenticMarketSectionRow(row,key)):markets[key];
    return [];
  }
  function marketProbability(row){
    // A player-superiority prediction is distinct from the match winner model.
    // The existing match-winner probability must never be reused as its confidence.
    if(String(row?.market||'').toLowerCase()==='most_aces'){
      const confidence=row?.projection_confidence;
      const value=confidence==null?NaN:Number(confidence);
      return Number.isFinite(value)&&value>=0&&value<=1?value:null;
    }
    const raw=row?.blinq_probability??row?.probability??row?.win_probability??row?.model_probability??row?.confidence_probability;
    const value=raw==null?NaN:Number(raw);return Number.isFinite(value)?(value>1?value/100:value):null;
  }
  function surfaceSampleLabel(row){const q=row?.quality||{},s1=Number(q?.player1?.surface_matches),s2=Number(q?.player2?.surface_matches);return Number.isFinite(s1)&&Number.isFinite(s2)?`${Math.min(s1,s2)}+`:'—';}
  function dataDepthMetric(row,historyOnly=true){
    if(!historyOnly){const depth=Number(row?.data_depth);return Number.isFinite(depth)?`${Math.round(Math.max(0,Math.min(1,depth))*100)}%`:'—';}
    // Count-only depth is not actual serve/return coverage.
    const q=row?.quality||{},a=q?.player1?.matches,b=q?.player2?.matches;
    const valid=v=>v!=null&&Number.isFinite(Number(v))&&Number(v)>=0;
    return valid(a)&&valid(b)?`${Math.trunc(Number(a))} / ${Math.trunc(Number(b))}`:'—';
  }
  function explicitTournamentCountry(row){
    const raw=row?.tournament_country_code||row?.tournament_country||row?.venue_country_code||row?.venue_country||row?.competition_country_code||row?.competition_country||row?.location?.country_code||row?.location?.country||'';
    return normalizeCountryCode(raw);
  }
  function motivationContext(row,side){
    const player=row?.['player'+side]||{};
    const presentation=player?.presentation&&typeof player.presentation==='object'?player.presentation:{};
    const context=presentation?.context&&typeof presentation.context==='object'?presentation.context:{};
    const round=String(row?.round||row?.round_name||'').toLowerCase();
    const level=String(row?.tournament_level||row?.level||row?.competition||row?.category_name||row?.category||row?.tour||'').toLowerCase();
    const playerCountry=normalizeCountryCode(player?.country_code||player?.country_code2||player?.country_code3||player?.country?.alpha2||player?.country?.alpha3||'');
    const tournamentCountry=explicitTournamentCountry(row);
    const recent=recentFormData(player,'recent_form');
    const surface=recentFormData(player,'surface_form');
    const currentRank=Number(player?.rank??player?.ranking??player?.current_rank);
    const previousRank=Number(player?.previous_rank??player?.previousRank);
    const rest=Number(context?.rest_days),load3=Number(context?.matches_3d),load7=Number(context?.matches_7d),travel=Number(context?.travel_km),altitude=Number(context?.altitude_change_m);
    const overallElo=Number(context?.overall_elo),surfaceElo=Number(context?.surface_elo);
    const signals=[];
    let motivation=0;
    if(/qualification final|qualifying final|final qualification/.test(round)){motivation+=2;signals.push({key:'stakes',label:lcopy('Stakes','Dôležitosť','Důležitost'),value:lcopy('High','Vysoká','Vysoká'),tone:'positive',note:lcopy('Qualification final','Finále kvalifikácie','Finále kvalifikace')});}
    else if(/final/.test(round)&&!/semi/.test(round)){motivation+=2;signals.push({key:'stakes',label:lcopy('Stakes','Dôležitosť','Důležitost'),value:lcopy('High','Vysoká','Vysoká'),tone:'positive',note:lcopy('Final','Finále','Finále')});}
    else if(/semi|quarter|qf\b/.test(round)){motivation+=1;signals.push({key:'stakes',label:lcopy('Stakes','Dôležitosť','Důležitost'),value:lcopy('Elevated','Zvýšená','Zvýšená'),tone:'positive',note:lcopy('Late round','Pokročilé kolo','Pokročilé kolo')});}
    else signals.push({key:'stakes',label:lcopy('Stakes','Dôležitosť','Důležitost'),value:lcopy('Normal','Bežná','Běžná'),tone:'neutral',note:''});
    if(/grand slam|masters|1000/.test(level)){motivation+=1;signals.push({key:'tier',label:lcopy('Event tier','Úroveň','Úroveň'),value:lcopy('Premium','Top turnaj','Top turnaj'),tone:'positive',note:''});}
    if(playerCountry&&tournamentCountry&&playerCountry===tournamentCountry){motivation+=1;signals.push({key:'home',label:lcopy('Home factor','Domáce prostredie','Domácí prostředí'),value:lcopy('Yes','Áno','Ano'),tone:'positive',note:''});}
    if(Number.isFinite(rest)){
      const tone=rest<1?'negative':rest<2?'warning':rest>28?'warning':'positive';
      const value=rest<1?lcopy('< 1 day','< 1 deň','< 1 den'):rest>28?lcopy('Long layoff','Dlhšia pauza','Delší pauza'):`${rest.toFixed(rest<10?1:0)} d`;
      signals.push({key:'rest',label:lcopy('Rest','Oddych','Odpočinek'),value,tone,note:''});
    }
    if(Number.isFinite(load3)||Number.isFinite(load7)){
      const l3=Number.isFinite(load3)?load3:0,l7=Number.isFinite(load7)?load7:0;
      const tone=l3>=3||l7>=5?'negative':l3>=2||l7>=4?'warning':'positive';
      signals.push({key:'load',label:lcopy('Workload','Zaťaženie','Zátěž'),value:`${l3}/3d · ${l7}/7d`,tone,note:''});
    }
    if(Number.isFinite(travel)) signals.push({key:'travel',label:lcopy('Travel','Presun','Přesun'),value:travel<50?lcopy('Local','Lokálny','Lokální'):`${Math.round(travel)} km`,tone:travel>5000?'negative':travel>2500?'warning':'neutral',note:''});
    if(Number.isFinite(altitude)) signals.push({key:'altitude',label:lcopy('Altitude shift','Zmena výšky','Změna výšky'),value:`${Math.round(altitude)} m`,tone:altitude>1500?'warning':'neutral',note:''});
    if(recent.winPct!=null) signals.push({key:'form',label:lcopy('Momentum','Momentum','Momentum'),value:`${Math.round(recent.winPct*100)}%`,tone:recent.winPct>=.65?'positive':recent.winPct<=.4?'negative':'neutral',note:lcopy('recent form','posledná forma','poslední forma')});
    if(surface.winPct!=null) signals.push({key:'surface',label:lcopy('Surface form','Forma na povrchu','Forma na povrchu'),value:`${Math.round(surface.winPct*100)}%`,tone:surface.winPct>=.65?'positive':surface.winPct<=.4?'negative':'neutral',note:''});
    if(Number.isFinite(overallElo)&&Number.isFinite(surfaceElo)){const delta=surfaceElo-overallElo;signals.push({key:'fit',label:lcopy('Surface Elo difference','Rozdiel Elo na povrchu','Rozdíl Elo na povrchu'),value:`${delta>=0?'+':''}${Math.round(delta)}`,tone:delta>35?'positive':delta<-35?'warning':'neutral',note:''});}
    const known=signals.filter(item=>item.key!=='stakes').length;
    return {motivation,label:motivation>=3?lcopy('High','Vysoká','Vysoká'):motivation>=1?lcopy('Elevated','Zvýšená','Zvýšená'):lcopy('Neutral','Neutrálna','Neutrální'),signals,known};
  }
  // Purely informational market trend: never changes BlinQ probability, pick or TOP order.
  // Only verified, timestamped odds for the same bookmaker/event are plotted.
  function renderMatchMarketTrend(row){
    const label=(en,sk,cz)=>escapeHtml(lcopy(en,sk,cz));
    const noData=label('Verified odds history is not available for this match.','Overená história kurzov pre tento zápas nie je dostupná.','Ověřená historie kurzů pro tento zápas není dostupná.');
    const betting=row?.betting&&typeof row.betting==='object'?row.betting:{};
    const winnerMarket=row?.match_winner_market&&typeof row.match_winner_market==='object'?row.match_winner_market:{};
    const market=row?.market_movement||betting.market_movement||row?.marq||betting.marq||{};
    const src=market&&typeof market==='object'?market:{};
    const raw=[src.history,src.points,src.odds_history,betting.odds_history,row?.odds_history,row?.market_odds_history].find(Array.isArray);
    const preferredBook=String(src.bookmaker||winnerMarket.bookmaker||betting.odds_bookmaker||row?.odds_bookmaker||betting.bookmaker||'').trim();
    const providerSource=String(src.provider||src.source||winnerMarket.source||betting.odds_source||row?.odds_source||'').trim();
    const source=preferredBook||providerSource;
    const exact=src.exact_event_id_used===true||src.marq_exact_event_id_used===true||row?.marq_exact_event_id_used===true||src.verified===true||betting.odds_history_verified===true;
    const selected=String(row?.winner_id||row?.pick_id||'');
    const side=selected&&selected===String(row?.player1?.id)?1:selected&&selected===String(row?.player2?.id)?2:0;
    const number=value=>{if(value==null||value==='')return null;const n=Number(value);return Number.isFinite(n)&&n>1&&n<1000?n:null;};
    const eventId=String(row?.event_id||row?.id||'');
    const points=[];
    if(exact&&Array.isArray(raw)&&side){
      for(const item of raw){
        if(!item||typeof item!=='object')continue;
        const rawEvent=item.event_id??item.eventId;
        if(rawEvent!=null&&String(rawEvent)!==eventId)continue;
        const book=String(item.bookmaker||item.provider||preferredBook||providerSource||'').trim();
        if(preferredBook&&book&&preferredBook.toLowerCase()!==book.toLowerCase())continue;
        const timestamp=Date.parse(item.captured_at||item.timestamp||item.sourceAddTime||item.time||'');
        const pick=number(item.pick_odds??item.selected_odds??(side===1?item.odds1??item.od1:item.odds2??item.od2));
        const opponent=number(item.opponent_odds??(side===1?item.odds2??item.od2:item.odds1??item.od1));
        if(Number.isFinite(timestamp)&&pick!=null&&opponent!=null)points.push({timestamp,pick,opponent,book});
      }
    }

    // A freshly published fallback quote is useful immediately even before a
    // second CLV observation exists. Keep it separate from history unless the
    // bookmaker identity matches, so different books are never stitched into
    // a synthetic movement series.
    const providerId=Number(winnerMarket.provider_id??betting.provider_id??row?.provider_id);
    const currentTimestamp=Date.parse(winnerMarket.captured_at||betting.captured_at||row?.captured_at||'');
    const currentP1=number(winnerMarket.player1_odds);
    const currentP2=number(winnerMarket.player2_odds);
    const currentPick=side===1?currentP1:side===2?currentP2:null;
    const currentOpponent=side===1?currentP2:side===2?currentP1:null;
    const currentBook=String(winnerMarket.bookmaker||betting.odds_bookmaker||row?.odds_bookmaker||preferredBook||providerSource||'').trim();
    const currentQuote=Number.isInteger(providerId)&&providerId>0&&Number.isFinite(currentTimestamp)&&currentPick!=null&&currentOpponent!=null
      ?{timestamp:currentTimestamp,pick:currentPick,opponent:currentOpponent,book:currentBook}
      :null;
    if(currentQuote&&(!points.length||!currentBook||points.some(p=>!p.book||p.book.toLowerCase()===currentBook.toLowerCase()))){
      if(!points.some(p=>p.timestamp===currentQuote.timestamp&&Math.abs(p.pick-currentQuote.pick)<.0001&&Math.abs(p.opponent-currentQuote.opponent)<.0001))points.push(currentQuote);
    }

    points.sort((a,b)=>a.timestamp-b.timestamp);
    const book=preferredBook||points[0]?.book||currentBook||'';
    const series=points.filter((p,i)=>{
      if(book&&p.book&&p.book.toLowerCase()!==book.toLowerCase())return false;
      const previous=i?points[i-1]:null;
      return !previous||p.timestamp!==previous.timestamp||p.book!==previous.book;
    });
    const pickName=String(row?.winner_id)===String(row?.player1?.id)?row?.player1?.name:row?.player2?.name;
    const opponentName=String(row?.winner_id)===String(row?.player1?.id)?row?.player2?.name:row?.player1?.name;
    const heading='<div class="market-trend-heading"><div><small>MARKET INTELLIGENCE</small><h3>'+label('Market trend','Trend trhu','Trend trhu')+'</h3></div></div>';
    const caveat='<p class="market-trend-note">'+label('Information only · market movement does not change the BlinQ prediction. CLV is final only after market close.','Iba informatívne · pohyb trhu nemení predikciu BlinQ. Finálne CLV poznáme až po uzavretí trhu.','Pouze informativně · pohyb trhu nemění predikci BlinQ. Finální CLV známe až po uzavření trhu.')+'</p>';
    if(series.length<2){
      // Prefer the verified current source while a distinct CLV source has
      // fewer than two observations. Never relabel a PropLine price as API Pro.
      const quote=currentQuote||series[0];
      if(!quote)return '<section class="market-trend-panel">'+heading+'<div class="market-trend-empty">'+noData+'</div>'+caveat+'</section>';
      const when=new Date(quote.timestamp).toLocaleString(contentLocale()==='en'?'en-GB':contentLocale()==='cs'?'cs-CZ':'sk-SK',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
      const sourceText=escapeHtml(quote.book||source||label('verified source','overený zdroj','ověřený zdroj'));
      return '<section class="market-trend-panel">'+heading+'<div class="market-trend-summary"><span class="market-trend-status neutral">'+label('Verified current quote','Overený aktuálny kurz','Ověřený aktuální kurz')+'</span><span>'+label('Pick odds','Kurz picku','Kurz tipu')+': <strong>'+quote.pick.toFixed(2)+'</strong></span><span>'+label('Opponent','Súper','Soupeř')+': <strong>'+quote.opponent.toFixed(2)+'</strong></span></div><div class="market-trend-source">'+sourceText+' · '+escapeHtml(when)+'</div><div class="market-trend-empty">'+label('A second verified snapshot is needed to draw the CLV trend.','Na vykreslenie CLV trendu potrebujeme druhý overený snapshot.','Pro vykreslení CLV trendu potřebujeme druhý ověřený snapshot.')+'</div>'+caveat+'</section>';
    }
    const first=series[0],last=series[series.length-1];
    const pctMove=(last.pick/first.pick-1)*100;
    const kickoff=Date.parse(row?.scheduled_at||'');
    const nearClose=Number.isFinite(kickoff)&&last.timestamp<kickoff&&
      kickoff-last.timestamp<=90*60*1000&&last.timestamp>first.timestamp;
    const clvProxy=nearClose?(first.pick/last.pick-1)*100:null;
    const direction=pctMove>3?'against':pctMove< -3?'toward':'neutral';
    const status=direction==='against'?label('Market moving against pick','Trh ide proti picku','Trh jde proti tipu'):direction==='toward'?label('Market supporting pick','Trh podporuje pick','Trh podporuje tip'):label('No significant movement','Bez výrazného pohybu','Bez výrazného pohybu');
    const all=series.flatMap(p=>[p.pick,p.opponent]),min=Math.min(...all),max=Math.max(...all),pad=Math.max(.08,(max-min)*.16),lo=Math.max(1.01,min-pad),hi=max+pad;
    const x=p=>32+(p.timestamp-first.timestamp)/Math.max(1,last.timestamp-first.timestamp)*666;
    const y=v=>160-(v-lo)/(hi-lo)*126;
    const path=key=>series.map((p,i)=>(i?'L':'M')+x(p).toFixed(1)+' '+y(p[key]).toFixed(1)).join(' ');
    const date=ts=>new Date(ts).toLocaleString(contentLocale()==='en'?'en-GB':contentLocale()==='cs'?'cs-CZ':'sk-SK',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
    const chart='<svg class="market-trend-chart" role="img" aria-label="'+label('Verified bookmaker odds over time','Overený vývoj kurzov v čase','Ověřený vývoj kurzů v čase')+'" viewBox="0 0 730 194" preserveAspectRatio="xMidYMid meet"><path d="M32 18V160H698" fill="none" stroke="#416158" stroke-width="1"/><path d="'+path('pick')+'" fill="none" stroke="#7cf2bc" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/><path d="'+path('opponent')+'" fill="none" stroke="#f8b16f" stroke-width="3" stroke-linejoin="round" stroke-linecap="round"/><circle cx="'+x(last).toFixed(1)+'" cy="'+y(last.pick).toFixed(1)+'" r="4" fill="#7cf2bc"/><circle cx="'+x(last).toFixed(1)+'" cy="'+y(last.opponent).toFixed(1)+'" r="4" fill="#f8b16f"/><text x="32" y="182" fill="#91aea4" font-size="12">'+escapeHtml(date(first.timestamp))+'</text><text x="698" y="182" text-anchor="end" fill="#91aea4" font-size="12">'+escapeHtml(date(last.timestamp))+'</text></svg>';
    const odds=v=>v.toFixed(2);
    const clvHtml=clvProxy==null?'':'<div class="market-trend-source"><strong>'+label('Observed CLV proxy','Pozorované CLV (proxy)','Pozorované CLV (proxy)')+': '+(clvProxy>=0?'+':'')+clvProxy.toFixed(1)+'%</strong> · '+label('Last observed quote ≤90 min before start, not official close or placed-bet CLV.','Posledné meranie do 90 min pred štartom; nejde o oficiálny closing kurz ani CLV podanej stávky.','Poslední měření do 90 min před startem; nejde o oficiální closing kurz ani CLV podané sázky.')+'</div>';
    const separateQuote=currentQuote&&currentBook&&book&&currentBook.toLowerCase()!==book.toLowerCase()
      ?'<div class="market-trend-source">'+label('Other verified source (not mixed into CLV)','Iný overený zdroj (nezmiešaný do CLV)','Jiný ověřený zdroj (nezamíchaný do CLV)')+': '+escapeHtml(currentBook)+' · '+label('Pick odds','Kurz picku','Kurz tipu')+' '+odds(currentQuote.pick)+'</div>'
      :'';
    return '<section class="market-trend-panel">'+heading+'<div class="market-trend-summary"><span class="market-trend-status '+direction+'">'+status+'</span><span>'+label('Pick odds','Kurz picku','Kurz tipu')+': <strong>'+odds(first.pick)+' → '+odds(last.pick)+'</strong></span><span class="market-trend-change '+direction+'">'+(pctMove>0?'+':'')+pctMove.toFixed(1)+'%</span></div><div class="market-trend-legend"><span><i class="pick"></i>'+escapeHtml(pickName||'Pick')+'</span><span><i class="opponent"></i>'+escapeHtml(opponentName||'Opponent')+'</span></div>'+chart+'<div class="market-trend-source">'+escapeHtml(src.provider==='propline'?'PropLine · '+book:book||source||'')+' · '+series.length+' '+label('observations','meraní','měření')+'</div>'+clvHtml+separateQuote+caveat+'</section>';
  }
  function renderMotivationPanel(row){
    const match=normalize(row),m1=motivationContext(row,1),m2=motivationContext(row,2);
    const card=(name,m)=>`<article class="motivation-card context-card"><header><div><small>${escapeHtml(lcopy('PRE-MATCH CONTEXT','PREDZÁPASOVÝ KONTEXT','PŘEDZÁPASOVÝ KONTEXT'))}</small><strong>${escapeHtml(name)}</strong></div><b class="motivation-score ${m.motivation>=1?'is-positive':''}">${escapeHtml(m.label)}</b></header><div class="context-signal-grid">${m.signals.slice(0,8).map(item=>`<span class="context-signal tone-${escapeHtml(item.tone||'neutral')}"><small>${escapeHtml(item.label)}</small><strong>${escapeHtml(item.value)}</strong>${item.note?`<em>${escapeHtml(item.note)}</em>`:''}</span>`).join('')}</div></article>`;
    return `<section class="rail-motivation rail-context"><div class="rail-section-title"><div><h3>${escapeHtml(lcopy('Motivation & readiness','Motivácia & pripravenosť','Motivace & připravenost'))}</h3></div></div><div class="motivation-grid">${card(match.p1,m1)}${card(match.p2,m2)}</div><p class="motivation-note">${escapeHtml(lcopy('Motivation reflects observable stakes and home context. Rest, workload, travel, altitude and form are shown separately; no psychological state is inferred.','Motivácia vychádza iba z pozorovateľnej dôležitosti zápasu a domáceho prostredia. Oddych, zaťaženie, presun, výška a forma sú zobrazené samostatne; psychický stav neodhadujeme.','Motivace vychází pouze z pozorovatelné důležitosti zápasu a domácího prostředí. Odpočinek, zátěž, přesun, výška a forma jsou zobrazeny samostatně; psychický stav neodhadujeme.'))}</p></section>`;
  }
  function dashboardDailyRows(){
    const rows=dailyHubRows('daily');
    return Array.isArray(rows)?rows:[];
  }
  // Four globally admin-managed KPI slots. Legacy three-card Azure configs
  // retain their original selections and receive a new fourth default.
  const dashboardKpiDefaults=[
    {metric:'today_picks',period:'today'},
    {metric:'model_success',period:'auto'},
    {metric:'avg_odds',period:'today'},
    {metric:'results_roi',period:'30'}
  ];
  const dashboardKpiPeriodChoices=['3','7','14','30','180','365'];
  const dashboardKpiAllowed={
    today_picks:['today'],
    model_success:['auto',...dashboardKpiPeriodChoices],
    avg_odds:['today','auto',...dashboardKpiPeriodChoices],
    winner_avg_odds:['auto',...dashboardKpiPeriodChoices],
    auto_success:['auto'],
    auto_avg_odds:['auto'],
    auto_roi:['auto'],
    auto_yield_units:['auto'],
    roi:['auto',...dashboardKpiPeriodChoices],
    yield_units:['auto',...dashboardKpiPeriodChoices],
    winner_roi:['auto',...dashboardKpiPeriodChoices],
    winner_yield_units:['auto',...dashboardKpiPeriodChoices],
    results_roi:['auto',...dashboardKpiPeriodChoices,'all'],
    results_yield_units:['auto',...dashboardKpiPeriodChoices,'all'],
    results_success:['auto',...dashboardKpiPeriodChoices,'all'],
    results_top_success:['auto',...dashboardKpiPeriodChoices,'all'],
    results_avg_odds:['auto',...dashboardKpiPeriodChoices,'all']
  };
  function dashboardKpiSettings(){
    const values=state.ui?.dashboard?.kpi_cards;
    return dashboardKpiDefaults.map((original,index)=>{
      const row=Array.isArray(values)?values[index]:null;
      const metric=String(row?.metric||'');
      const period=String(row?.period||'');
      return dashboardKpiAllowed[metric]?.includes(period)?{metric,period}:{...original};
    });
  }
  function dashboardKpiCaptionSettings(){
    const dashboard=state.ui?.dashboard||{};
    const saved=dashboard.kpi_period_visibility;
    if(Array.isArray(saved)&&saved.length===dashboardKpiDefaults.length
      &&saved.every(value=>typeof value==='boolean'))return [...saved];
    // Legacy setting applied to ROI cards globally; preserve it until saved
    // into four independent checkboxes in the new admin editor.
    return dashboardKpiSettings().map((card,index)=>
      dashboard.show_roi_period!==false&&(index===3||['roi','winner_roi','results_roi','auto_roi'].includes(card.metric)));
  }
  function renderDashboardKpis(){
    const host=$('dashboardKpis');if(!host)return;
    const dashboard=state.ui?.dashboard||{};
    const visibleSettings=dashboard.fourth_card_enabled===false
      ?dashboardKpiSettings().slice(0,3):dashboardKpiSettings();
    host.dataset.kpiCount=String(visibleSettings.length);
    const captionSettings=dashboardKpiCaptionSettings();
    const rows=dashboardDailyRows();
    // A published bet may occur in both TOP / ACCA and again in SEE ALL.
    // Read the server's unique total from all eight actual markets, never
    // count SEE ALL as a ninth category and never use only visible TOP rows.
    const personalTotal=state.feed?.entitlements?.member_daily_pick_count;
    const suppliedTotal=Number(!isAdminAccount()&&personalTotal!=null
      ?personalTotal:state.feed?.entitlements?.daily_pick_count);
    const totalToday=Number.isSafeInteger(suppliedTotal)&&suppliedTotal>=0
      ?suppliedTotal
      :Math.max(dailyHubRows('see_all').length,
        ['daily','prime','value','ace','double_faults','doubles','games','sets']
          .reduce((sum,tab)=>sum+Math.max(0,Number(dailyHubEntitlement(tab)?.total)||0),0));
    const odds=rows.map(r=>Number(r?.odds??r?.betting?.odds)).filter(v=>Number.isFinite(v)&&v>1);
    const perf=state.feed?.performance||{};
    const dashboardBest=state.feed?.dashboard_model_success||{};
    const performanceWindows=state.feed?.performance_windows||{};
    const performanceSummary=state.feed?.performance_window_summary||{};
    const bestDays=Number(performanceSummary?.best_days);
    const bestWindow=Number.isFinite(bestDays)?performanceWindows?.[String(bestDays)]||{}:{};
    const bestModel=bestWindow?.model||{};
    const accuracy=Number(dashboardBest?.accuracy??bestModel?.accuracy??perf?.accuracy);
    const avgOdds=odds.length?odds.reduce((a,b)=>a+b,0)/odds.length:null;
    const icons={
      board:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="#35efa0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M5 20V11M10 20V6M15 20v-8M20 20V3"/></svg>',
      target:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="#35efa0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="3"/><path d="M17 7l3-3M17 4h3v3"/></svg>',
      chart:'<svg viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="#35efa0" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M4 18l5-5 4 3 7-9"/><path d="M15 7h5v5"/></svg>'
    };
    // The server releases only the four admin-selected historical scalars,
    // not the private rolling windows of accounts with limited Results access.
    // TODAY is always derived from this user's current authorized feed.
    const served=state.feed?.dashboard_kpi_cards;
    const cards=visibleSettings.map((config,index)=>{
      const {metric,period}=config;
      const snapshot=Array.isArray(served)?served[index]:null;
      const matching=snapshot?.metric===metric&&String(snapshot?.period||'')===period;
      const historical=matching&&typeof snapshot.value==='number'&&Number.isFinite(snapshot.value)?snapshot.value:null;
      let icon=icons.chart,label='',value='—';
      if(metric==='today_picks'){
        icon=icons.board;
        label=lcopy('TODAY PREDICTIONS','DNEŠNÉ PREDIKCIE','DNEŠNÍ PREDIKCE');
        value=String(totalToday);
      }else if(['model_success','auto_success'].includes(metric)){
        icon=icons.target;
        label=metric==='auto_success'
          ?lcopy('HIT RATE','ÚSPEŠNOSŤ','ÚSPĚŠNOST')
          :lcopy('MODEL SUCCESS','MODELOVÁ ÚSPEŠNOSŤ','ÚSPĚŠNOST MODELU');
        const legacy=metric==='model_success'&&period==='auto'&&!Array.isArray(served)&&Number.isFinite(accuracy)?accuracy:null;
        const result=historical??legacy;
        value=result==null?'—':pct(result);
      }else if(metric==='results_success'||metric==='results_top_success'){
        icon=icons.target;
        // The source is chosen in Admin, not advertised as an extra subtitle
        // or a renamed public banner. Only the underlying calculation changes.
        label=lcopy('HIT RATE','ÚSPEŠNOSŤ','ÚSPĚŠNOST');
        value=historical==null?'—':pct(historical);
      }else if(['results_avg_odds','winner_avg_odds','auto_avg_odds'].includes(metric)){
        label=lcopy('AVERAGE ODDS','PRIEMERNÝ KURZ','PRŮMĚRNÝ KURZ');
        value=historical==null?'—':historical.toFixed(2);
      }else if(metric==='avg_odds'){
        label=lcopy('AVERAGE ODDS','PRIEMERNÝ KURZ','PRŮMĚRNÝ KURZ');
        const result=period==='today'?avgOdds:historical;
        value=result==null?'—':result.toFixed(2);
      }else if(['roi','winner_roi','results_roi','auto_roi'].includes(metric)){
        label='ROI';
        value=historical==null?'—':`${(historical*100).toFixed(1)}%`;
      }else if(['yield_units','winner_yield_units','results_yield_units','auto_yield_units'].includes(metric)){
        label='YIELD';
        value=historical==null?'—':`${historical>0?'+':''}${historical.toFixed(2)}u`;
      }
      const effectivePeriod=period==='auto'?(matching?String(snapshot?.selected_period||''):''):period;
      const note=captionSettings[index]
        ?effectivePeriod==='today'
          ?lcopy('Today','Dnes','Dnes')
          :effectivePeriod==='all'
            ?lcopy('All available history','Celé dostupné obdobie','Celé dostupné období')
            :dashboardKpiPeriodChoices.includes(effectivePeriod)
              ?lcopy('Last '+effectivePeriod+' days','Za '+effectivePeriod+(String(effectivePeriod)==='3'?' dni':' dní'),'Za '+effectivePeriod+(String(effectivePeriod)==='3'?' dny':' dní'))
              :lcopy('Period unavailable','Obdobie nie je dostupné','Období není dostupné')
        :'';
      return [icon,label,value,note,''];
    });
    host.innerHTML=cards.map(([icon,label,value,note,trend])=>`<article class="dashboard-kpi"><span>${icon}</span><div><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}${trend?`<em class="kpi-trend">↗ ${escapeHtml(trend)}</em>`:''}</strong>${note?`<p>${escapeHtml(note)}</p>`:''}</div></article>`).join('');
  }
  function findRowByEventId(id){
    const target=String(id||'');
    for(const tab of ['daily','prime','top','value','ace','double_faults','games','sets','doubles']){
      const row=(dailyHubRows(tab)||[]).find(item=>eventKey(item)===target);
      if(row)return {row,tab};
    }
    return null;
  }

  function notificationAudienceConfig(){
    const cfg=state.ui?.notifications||{};
    const rawLive=String(cfg.live_min_level||cfg.default_min_level||'elite').toLowerCase();
    const rawInfo=String(cfg.info_min_level||'rookie').toLowerCase();
    const liveMin=membershipHierarchy.includes(rawLive)?rawLive:'elite';
    const infoMin=membershipHierarchy.includes(rawInfo)?rawInfo:'rookie';
    const editable=Array.isArray(cfg.editable_levels)?cfg.editable_levels.filter(level=>membershipHierarchy.includes(String(level))):[...membershipHierarchy];
    const infoDefault=Array.isArray(cfg.info_default_levels)?cfg.info_default_levels.filter(level=>membershipHierarchy.includes(String(level))):membershipLevelsFrom(infoMin);
    return {enabled:cfg.enabled!==false,one_way:cfg.one_way!==false,live_min_level:liveMin,info_min_level:infoMin,default_min_level:liveMin,default_levels:Array.isArray(cfg.default_levels)?cfg.default_levels:membershipLevelsFrom(liveMin),info_default_levels:infoDefault.length?infoDefault:membershipLevelsFrom(infoMin),editable_levels:editable.length?editable:[...membershipHierarchy]};
  }
  function membershipLevelsFrom(minPlan='rookie'){
    const normalized=membershipHierarchy.includes(String(minPlan||'').toLowerCase())?String(minPlan).toLowerCase():'rookie';
    const index=Math.max(0,membershipHierarchy.indexOf(normalized));return membershipHierarchy.slice(index);
  }
  function liveHistoryAccessRule(kind){
    const liveLevels=membershipLevelsFrom(notificationAudienceConfig().live_min_level);
    const raw=state.ui?.notifications?.live_history?.[kind];
    const levels=Array.isArray(raw?.levels)
      ?raw.levels.map(level=>String(level||'').toLowerCase()).filter((level,index,list)=>liveLevels.includes(level)&&list.indexOf(level)===index)
      :[...liveLevels];
    const parsed=Number(raw?.hours);
    const hours=[0,24,48,72].includes(parsed)?parsed:72;
    return {levels,hours};
  }
  function membershipAtLeast(plan,minPlan='rookie'){
    if(String(plan||'').toLowerCase()==='admin')return true;
    const current=membershipHierarchy.indexOf(String(plan||'').toLowerCase()),required=membershipHierarchy.indexOf(String(minPlan||'').toLowerCase());
    return current>=0&&required>=0&&current>=required;
  }
  function matchDetailAccessConfig(){
    const base={plans:{trial:true,expired:false,rookie:true,pro:true,elite:true,legend:true,goat:true},sections:{overview:'rookie',statistics:'pro',radar:'elite',history:'legend'}};
    const cfg=state.ui?.dashboard?.match_detail||{};
    return mergeConfig(base,cfg);
  }
  function comparatorAccessConfig(){
    const base={plans:{trial:false,expired:false,rookie:false,pro:false,elite:false,legend:true,goat:true}};
    const cfg=state.ui?.dashboard?.comparator||{};
    return mergeConfig(base,cfg);
  }
  // Owner 27.11: separate per-level switch for Analysis inside the bracket.
  // Older configs without it fall back to the Comparator rules.
  function bracketAnalysisAccessConfig(){
    const current=state.ui?.dashboard?.bracket_analysis?.plans;
    const fallback=comparatorAccessConfig().plans||{};
    const source=current&&typeof current==='object'?current:fallback;
    return {plans:Object.fromEntries(membershipHierarchy.map(id=>[id,current?source?.[id]===true:source?.[id]!==false]))};
  }
  function bracketAnalysisAllowed(plan=accountPlan()){
    if(String(plan||'').toLowerCase()==='admin')return true;
    const normalized=String(plan||'').toLowerCase()==='trial'?'rookie':String(plan||'').toLowerCase();
    return bracketAnalysisAccessConfig().plans?.[normalized]===true;
  }
  function comparatorPlanAllowed(plan=accountPlan()){
    if(String(plan||'').toLowerCase()==='admin')return true;
    const normalized=String(plan||'').toLowerCase()==='trial'?'rookie':String(plan||'').toLowerCase();
    return comparatorAccessConfig().plans?.[normalized]!==false;
  }
  function firstComparatorUnlockPlan(plan=accountPlan()){
    const current=String(plan||'').toLowerCase()==='trial'?'rookie':String(plan||'').toLowerCase();
    const start=Math.max(0,membershipHierarchy.indexOf(current));
    const plans=comparatorAccessConfig().plans||{};
    for(let i=start;i<membershipHierarchy.length;i++){if(plans[membershipHierarchy[i]]!==false)return membershipHierarchy[i];}
    for(const id of membershipHierarchy){if(plans[id]!==false)return id;}
    return 'goat';
  }
  function matchDetailPlanAllowed(plan=accountPlan()){
    if(String(plan||'').toLowerCase()==='admin')return true;
    const normalized=String(plan||'').toLowerCase()==='trial'?'rookie':String(plan||'').toLowerCase();
    const plans=matchDetailAccessConfig().plans||{};
    return plans[normalized]!==false;
  }
  function firstMatchDetailUnlockPlan(plan=accountPlan()){
    const current=String(plan||'').toLowerCase()==='trial'?'rookie':String(plan||'').toLowerCase();
    const start=Math.max(0,membershipHierarchy.indexOf(current));
    const plans=matchDetailAccessConfig().plans||{};
    for(let i=start;i<membershipHierarchy.length;i++){if(plans[membershipHierarchy[i]]!==false)return membershipHierarchy[i];}
    for(const id of membershipHierarchy){if(plans[id]!==false)return id;}
    return 'goat';
  }
  function matchDetailSectionMinimum(section){
    const raw=String(matchDetailAccessConfig()?.sections?.[section]||'rookie').toLowerCase();
    return membershipHierarchy.includes(raw)?raw:'rookie';
  }
  function matchDetailSectionAllowed(section,plan=accountPlan()){
    return matchDetailPlanAllowed(plan)&&membershipAtLeast(plan,matchDetailSectionMinimum(section));
  }
  function matchDetailLockHtml(section,label){
    const minPlan=matchDetailSectionMinimum(section);
    const required=String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
    return `<div class="match-detail-lock-card" data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(label)}"><span class="match-detail-lock-icon" aria-hidden="true">🔒</span><div><small>${escapeHtml(lcopy('LOCKED SECTION','UZAMKNUTÁ SEKCIA','UZAMČENÁ SEKCE'))}</small><strong>${escapeHtml(label)}</strong><p>${escapeHtml(lcopy(`Available from ${required}`,`Dostupné od: ${required}`,`Dostupné od: ${required}`))}</p></div></div>`;
  }
  function hubMatchDetailButtonHtml(){
    if(matchDetailPlanAllowed())return `<button class="hub-detail" type="button" data-hub-detail aria-label="Detail"><span>${escapeHtml(lcopy('Detail','Detail','Detail'))}</span></button>`;
    const minPlan=firstMatchDetailUnlockPlan();
    const required=String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
    return `<button class="hub-detail is-locked" type="button" data-detail-locked data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(lcopy('Match detail','Detail zápasu','Detail zápasu'))}" aria-label="${escapeHtml(lcopy(`Match detail available from ${required}`,`Detail zápasu dostupný od ${required}`,`Detail zápasu dostupný od ${required}`))}" title="${escapeHtml(lcopy(`Available from ${required}`,`Dostupné od ${required}`,`Dostupné od ${required}`))}"><span>${escapeHtml(lcopy('Detail','Detail','Detail'))}</span><i aria-hidden="true"><svg viewBox="0 0 20 20"><rect x="4" y="8" width="12" height="9" rx="2"/><path d="M6.5 8V5a3.5 3.5 0 0 1 7 0v3"/></svg></i></button>`;
  }
  function renderSystemFooterStatus(){
    const host=$('footerSystemStatus'),update=$('footerFeedUpdate'),label=$('footerHealthLabel');
    if(!host||!update||!label)return;
    // One match updater timestamp powers both the visible "Aktualizácia"
    // time and the existing 30-minute ONLINE / DELAY health indicator.
    const matchAt=state.feed?.match_status_updated_at||'';
    const updateCopy=Number.isFinite(Date.parse(matchAt))
      ?lcopy(`Update ${fmtTime(matchAt)}`,`Aktualizácia ${fmtTime(matchAt)}`,`Aktualizace ${fmtTime(matchAt)}`)
      :lcopy('Update —','Aktualizácia —','Aktualizace —');
    if(update.textContent!==updateCopy)update.textContent=updateCopy;
    const matchMs=Date.parse(matchAt),ageMs=Date.now()-matchMs;
    const valid=Number.isFinite(matchMs)&&ageMs>=0;
    const healthy=valid&&ageMs<=30*60*1000;
    const delayed=valid&&!healthy;
    const version=shortModelVersion(state.feed?.model?.version||state.feed?.model_version||'');
    const status=healthy?'ONLINE':delayed?'DELAY':lcopy('UNKNOWN','NEZNÁMY STAV','NEZNÁMÝ STAV');
    const statusCopy=`BlinQ${version?' '+version:''} ${status}`;
    if(label.textContent!==statusCopy)label.textContent=statusCopy;
    host.classList.toggle('is-stale',!healthy);
    host.classList.toggle('is-delayed',delayed);
  }
  function insightTypeLabel(type){return ({info:'Info',insight:'Premium Info',alert:'LIVE · COMEBACK',live_watch:'LIVE · WATCH',set2:'LIVE · 2. SET',vip:'Premium Info'})[String(type||'').toLowerCase()]||'Insight';}
  function insightAudienceText(levels){
    const list=[...new Set((Array.isArray(levels)?levels:[]).map(v=>String(v).toLowerCase()).filter(v=>membershipHierarchy.includes(v)))].sort((a,b)=>membershipHierarchy.indexOf(a)-membershipHierarchy.indexOf(b));
    for(const level of membershipHierarchy){const suffix=membershipLevelsFrom(level);if(list.length===suffix.length&&suffix.every((v,i)=>list[i]===v)){const label=publicPlanLabel(level,state.ui?.plans?.[level]?.label||level).toUpperCase();return level==='goat'?label:`${label}+`;}}
    return list.map(v=>publicPlanLabel(v,state.ui?.plans?.[v]?.label||v).toUpperCase()).join(' · ')||'—';
  }
  function isLiveInsight(item){return ['alert','live_watch','set2'].includes(String(item?.type||'').toLowerCase());}
  function liveRadarSet2Stats(radar={}){
    const rows=Array.isArray(radar?.candidates)?radar.candidates:(Array.isArray(radar?.candidate_items)?radar.candidate_items:[]);
    const priced=Number.isFinite(Number(radar?.set2_priced))?Number(radar.set2_priced):rows.filter(row=>Number(row?.second_set_odds)>1).length;
    const candidates=Number.isFinite(Number(radar?.set2_candidates))?Number(radar.set2_candidates):rows.length;
    let eligible=Number(radar?.set2_eligible);
    if(!Number.isFinite(eligible)){
      const th=radar?.set2_push_thresholds||{},minSamples=Math.max(1,Number(th.min_samples)||10),minEdge=Math.max(0,Number(th.min_edge)||0),minEv=Math.max(0,Number(th.min_ev)||0),qualities=new Set(Array.isArray(th.accepted_quality)?th.accepted_quality.map(x=>String(x).toLowerCase()):['medium','high']);
      eligible=rows.filter(row=>qualities.has(String(row?.second_set_quality||'').toLowerCase())&&Number(row?.second_set_samples)>=minSamples&&Number(row?.second_set_odds)>1&&Number(row?.second_set_edge)>minEdge&&Number(row?.second_set_ev)>minEv).length;
    }
    return {candidates,priced,eligible:Math.max(0,eligible)};
  }
  function projectGroupColor(value){
    const color=String(value||'blue').toLowerCase();
    return ['blue','orange','purple','green','teal','pink','gray'].includes(color)?color:'blue';
  }
  function joinedProjectGroups(){
    return (Array.isArray(state.feed?.account?.project_groups)?state.feed.account.project_groups:[]).filter(item=>item&&item.joined!==false&&item.active!==false);
  }
  function insightMatchesCurrentChannel(item){
    if(state.insightChannel==='live')return isLiveInsight(item);
    if(state.insightChannel==='project'){
      return !isLiveInsight(item)
        &&String(item?.audience_mode||'levels')==='groups'
        &&Array.isArray(item?.group_ids)
        &&item.group_ids.map(String).includes(String(state.activeProjectGroupId||''));
    }
    return !isLiveInsight(item)&&String(item?.audience_mode||'levels')!=='groups';
  }
  function renderProjectGroupBar(){
    const host=$('projectGroupBar');if(!host)return;
    const groups=joinedProjectGroups();
    host.hidden=!groups.length;
    if(!groups.length){host.innerHTML='';return;}
    host.innerHTML=groups.map(group=>{
      const unread=state.insights.filter(item=>!item.read&&!isLiveInsight(item)&&String(item?.audience_mode||'levels')==='groups'&&Array.isArray(item?.group_ids)&&item.group_ids.map(String).includes(String(group.id))).length;
      return `<button type="button" class="project-group-chip is-${escapeHtml(projectGroupColor(group.color))}${String(state.activeProjectGroupId)===String(group.id)&&state.insightDrawerOpen&&state.insightChannel==='project'?' is-active':''}" data-project-group-open="${escapeHtml(group.id)}"><span aria-hidden="true">◆</span><strong>${escapeHtml(group.name||'Projekt')}</strong>${unread?`<b>${Math.min(99,unread)}</b>`:''}</button>`;
    }).join('');
  }
  function formatProjectMoney(cents,currency='EUR'){
    const value=Math.max(0,Number(cents)||0)/100;
    try{return new Intl.NumberFormat(localeTag,{style:'currency',currency:String(currency||'EUR')}).format(value);}
    catch{return value.toFixed(2)+' '+String(currency||'EUR');}
  }
  async function loadProjectGroups(force=false){
    if(state.projectGroupsLoading||(!force&&state.projectGroups.length))return;
    state.projectGroupsLoading=true;state.projectGroupsError='';renderProjectGroupsDialog();
    try{
      const data=await BlinqAuth.projectGroups();
      state.projectGroups=Array.isArray(data?.items)?data.items:[];
    }catch(error){
      state.projectGroupsError=error?.message||'Projektové skupiny sa nepodarilo načítať.';
    }finally{
      state.projectGroupsLoading=false;renderProjectGroupsDialog();
    }
  }
  function projectEntryLabel(group){
    const mode=String(group?.effective_entry_mode||group?.entry_mode||'open');
    if(mode==='locked')return 'UZAVRETÁ';
    if(mode==='request')return 'NA ŽIADOSŤ';
    return 'OTVORENÁ';
  }
  function projectLockLabel(group){
    const reason=String(group?.lock_reason||'');
    if(reason==='full')return '🔒 Skupina je plná';
    if(reason==='deadline')return '🔒 Vstup je ukončený';
    if(reason==='inactive')return '🔒 Projekt nie je aktívny';
    return '🔒 Vstup je uzavretý';
  }
  function renderProjectGroupsDialog(){
    const list=$('projectGroupsDialogList'),status=$('projectGroupsDialogStatus');if(!list||!status)return;
    if(state.projectGroupsLoading){status.textContent='Načítavam projektové skupiny…';list.innerHTML='';return;}
    if(state.projectGroupsError){status.textContent=state.projectGroupsError;list.innerHTML='';return;}
    const groups=Array.isArray(state.projectGroups)?state.projectGroups:[];
    status.textContent=groups.length?`${groups.filter(g=>g.joined).length} moje · ${groups.length} projektov`:'Momentálne nie sú vytvorené žiadne projekty.';
    list.innerHTML=groups.map(group=>{
      const joined=Boolean(group.joined),requested=String(group.request_status||'')==='requested';
      const contribution=Number(group.contribution_cents)>0?`${formatProjectMoney(group.contribution_cents,group.currency)} / osoba`:'Bez spoločného príspevku';
      const deadline=group.join_deadline?`<span>Vstup do ${escapeHtml(fmtDate(group.join_deadline))} · ${escapeHtml(fmtTime(group.join_deadline))}</span>`:'';
      let action='';
      if(joined)action=`<button type="button" class="btn btn-ghost" data-project-group-open="${escapeHtml(group.id)}">Otvoriť INFO</button><button type="button" class="btn btn-ghost danger" data-project-leave="${escapeHtml(group.id)}">Odísť</button>`;
      else if(group.locked)action=`<button type="button" class="btn btn-ghost project-locked-button" disabled>${escapeHtml(projectLockLabel(group))}</button>`;
      else if(requested)action=`<button type="button" class="btn btn-ghost" disabled>Žiadosť odoslaná</button><button type="button" class="btn btn-ghost danger" data-project-leave="${escapeHtml(group.id)}">Zrušiť žiadosť</button>`;
      else if(group.can_request)action=`<button type="button" class="btn btn-primary" data-project-join="${escapeHtml(group.id)}">Chcem sa pridať</button>`;
      else if(group.can_join)action=`<button type="button" class="btn btn-primary" data-project-join="${escapeHtml(group.id)}">Pridať sa</button>`;
      else action=`<button type="button" class="btn btn-ghost project-locked-button" disabled>🔒 Vstup je uzavretý</button>`;
      return `<article class="project-directory-card is-${escapeHtml(projectGroupColor(group.color))}${group.locked&&!joined?' is-locked':''}"><header><div><small>PROJEKT · ${escapeHtml(projectEntryLabel(group))}</small><strong>${escapeHtml(group.name||'Projekt')}</strong></div><span>${Number(group.member_count)||0}/${Number(group.capacity)||0}</span></header><p>${escapeHtml(group.description||'')}</p><div class="project-directory-meta"><span>${escapeHtml(contribution)}</span>${Number(group.total_cost_cents)>0?`<span>${escapeHtml(formatProjectMoney(group.total_cost_cents,group.currency))} spolu</span>`:''}${deadline}</div><footer>${action}</footer></article>`;
    }).join('');
  }
  function openProjectGroupsDialog(){
    closeProfileMenu();
    const dialog=$('projectGroupsDialog');if(!dialog)return;
    if(!dialog.open)dialog.showModal();
    loadProjectGroups(true);
  }
  function openProjectGroupMessages(groupId){
    const group=joinedProjectGroups().find(item=>String(item.id)===String(groupId));
    if(!group){openProjectGroupsDialog();return;}
    state.activeProjectGroupId=String(group.id);
    setInsightDrawer(true,'project');
    renderProjectGroupBar();
  }

  function renderInsightBell(){
    const bell=$('insightBell'),badge=$('insightUnread'),shortcut=$('insightShortcut'),shortcutLabel=$('insightShortcutLabel'),shortcutCount=$('insightShortcutCount');if(!bell||!badge)return;
    const plan=accountPlan(),notificationCfg=notificationAudienceConfig(),liveMin=notificationCfg.live_min_level;
    const eligible=notificationCfg.enabled&&['rookie','pro','elite','legend','goat','admin'].includes(plan);
    const infoEligible=eligible;
    const liveEligible=eligible&&membershipAtLeast(plan,liveMin);
    const liveAccessLabel=String(upgradePlanLabel(liveMin)||liveMin).replace(/^BlinQ\s+/i,'').toUpperCase();
    bell.hidden=!eligible;
    bell.classList.remove('is-access-locked');
    delete bell.dataset.upgradePlan;delete bell.dataset.upgradeSection;bell.setAttribute('aria-label','BlinQ Info');
    const radar=state.userLiveRadarStatus||{},watching=liveEligible&&Number(radar.candidates)>0,confirmed=liveEligible&&Number(radar.signals)>0;
    if(shortcut){
      shortcut.hidden=!eligible;
      shortcut.classList.toggle('is-live-enabled',liveEligible);
      shortcut.classList.toggle('is-live-watching',watching&&!confirmed);
      shortcut.classList.toggle('is-live-confirmed',confirmed);
      shortcut.classList.toggle('is-access-locked',eligible&&!liveEligible);
      if(eligible&&!liveEligible){shortcut.dataset.upgradePlan=liveMin;shortcut.dataset.upgradeSection='Comeback LIVE';shortcut.setAttribute('aria-label',`Comeback LIVE · dostupné od ${liveAccessLabel}`);shortcut.title=lcopy(`Available from ${liveAccessLabel}`,`Dostupné od ${liveAccessLabel}`,`Dostupné od ${liveAccessLabel}`);}
      else{delete shortcut.dataset.upgradePlan;delete shortcut.dataset.upgradeSection;shortcut.setAttribute('aria-label','Comeback LIVE Radar');shortcut.removeAttribute('title');}
      shortcut.setAttribute('aria-expanded',state.insightDrawerOpen&&state.insightChannel==='live'?'true':'false');
    }
    // Badge means unread LIVE notifications, not the total radar candidates/signals.
    // Radar activity remains visible through its existing WATCH/CONFIRMED state.
    if(shortcutCount){
      const n=liveEligible?state.insights.filter(item=>!item.read&&isLiveInsight(item)).length:0;
      shortcutCount.textContent=n>99?'99+':String(n);
      shortcutCount.hidden=!n;
      if(liveEligible&&shortcut)shortcut.setAttribute('aria-label','Comeback LIVE Radar'+(n?`, ${n} neprečítaných upozornení`:''));
    }
    if(shortcutLabel){shortcutLabel.textContent=liveEligible?(confirmed?'CONFIRMED':watching?'WATCH':'RADAR'):'RADAR';shortcutLabel.hidden=false;}
    const infoUnread=state.insights.filter(item=>!item.read&&!isLiveInsight(item)&&String(item?.audience_mode||'levels')!=='groups').length;
    badge.textContent=infoUnread>99?'99+':String(infoUnread);badge.hidden=!infoUnread||!infoEligible;
    bell.classList.toggle('has-unread',infoUnread>0);bell.setAttribute('aria-expanded',state.insightDrawerOpen&&state.insightChannel==='info'?'true':'false');
  }
  function insightTypeIcon(type){
    return ({info:'i',insight:'✦',alert:'!',live_watch:'◉',set2:'②',vip:'◆'})[String(type||'').toLowerCase()]||'✦';
  }
  function renderInsightDrawer(){
    const drawer=$('insightDrawer'),list=$('insightDrawerList'),status=$('insightDrawerStatus'),toolbar=$('insightDrawerToolbar');if(!drawer||!list||!status)return;
    const channel=state.insightChannel==='live'?'live':state.insightChannel==='project'?'project':'info';
    const filter=state.insightFilter||'all';
    const liveTab=['set2','results'].includes(state.liveRadarTab)?state.liveRadarTab:'comeback';
    // INFO messages are not subject to the LIVE-only subtab filter. The old
    // "channel !== 'live' || ... ? false : ..." ternary accidentally removed
    // every INFO item, even when the header badge correctly counted it.
    const channelRows=state.insights
      .filter(item=>insightMatchesCurrentChannel(item))
      .filter(item=>channel!=='live'
        ?true
        :liveTab==='results'
          ?false
          :liveTab==='set2'
            ?String(item?.type||'').toLowerCase()==='set2'
            :String(item?.type||'').toLowerCase()!=='set2');
    const rows=channelRows.filter(item=>filter==='unread'?!item.read:filter==='pinned'?Boolean(item.pinned):true);
    const channelUnread=channelRows.filter(item=>!item.read).length;
    const title=$('insightDrawerTitle'),eyebrow=$('insightDrawerEyebrow');
    const activeProject=joinedProjectGroups().find(group=>String(group.id)===String(state.activeProjectGroupId));
    if(title)title.textContent=channel==='live'?'LIVE Radar':channel==='project'?(activeProject?.name||'Projekt'):'BlinQ Info';
    // INFO already has the "BlinQ Info" title; avoid the duplicate green eyebrow.
    // Keep the separate LIVE label when opening the LIVE Radar drawer.
    if(eyebrow){eyebrow.hidden=channel==='info';eyebrow.textContent=channel==='live'?'BLINQ LIVE':channel==='project'?'PROJEKTOVÁ SKUPINA':'';}
    drawer.dataset.channel=channel;
    if(state.insightsLoading) status.innerHTML=`<span class="insight-status-dot is-loading"></span><strong>${escapeHtml(lcopy('Loading private feed…','Načítavam súkromný feed…','Načítám soukromý feed…'))}</strong>`;
    else if(state.insightsStorageUnavailable) status.innerHTML=`<span class="insight-status-dot is-offline"></span><strong>${escapeHtml(lcopy('Private feed is temporarily unavailable.','Súkromný feed je dočasne nedostupný.','Soukromý feed je dočasně nedostupný.'))}</strong>`;
    else status.innerHTML=`<span class="insight-status-dot"></span><strong>${channelUnread} ${escapeHtml(lcopy('unread','neprečítaných','nepřečtených'))}</strong><span>${channelRows.length} ${escapeHtml(channel==='live'?lcopy('live updates','LIVE správ','LIVE zpráv'):lcopy('messages','správ','zpráv'))}</span>`;
    if(toolbar){
      const tabs=channel==='live'?[['all',lcopy('All','Všetky','Všechny')],['unread',lcopy('Unread','Neprečítané','Nepřečtené')]]:[['all',lcopy('All','Všetky','Všechny')],['unread',lcopy('Unread','Neprečítané','Nepřečtené')],['pinned',lcopy('Pinned','Pripnuté','Připnuté')]];
      toolbar.innerHTML=`<div class="insight-filter-tabs">${tabs.map(([id,label])=>`<button type="button" data-insight-filter="${id}" class="${filter===id?'is-active':''}">${escapeHtml(label)}${id==='unread'&&channelUnread?` <b>${channelUnread}</b>`:''}</button>`).join('')}</div>${channelUnread?`<button class="insight-read-all" type="button" data-insight-read-all>${escapeHtml(lcopy('Mark all read','Prečítať všetko','Přečíst vše'))}</button>`:''}`;
    }
    const plan=accountPlan();
    const liveEligible=membershipAtLeast(plan,notificationAudienceConfig().live_min_level);
    const radar=state.userLiveRadarStatus||{};
    const candidateNames=Array.isArray(radar.candidate_items)?radar.candidate_items.map(x=>x?.favorite).filter(Boolean).slice(0,2):[];
    const radarMode=Number(radar.signals)>0?'is-confirmed':Number(radar.candidates)>0?'is-watching':'';
    const radarStrip=channel==='live'&&liveEligible?`<div class="insight-live-strip ${radar.error?'is-error':radar.ok?'is-ok':''} ${radarMode}"><span class="insight-live-dot"></span><div><strong>Comeback LIVE Radar</strong><small>${escapeHtml(state.userLiveRadarLoading?lcopy('Checking live matches…','Kontrolujem live zápasy…','Kontroluji live zápasy…'):radar.error?lcopy('LIVE status is temporarily unavailable.','LIVE stav je dočasne nedostupný.','LIVE stav je dočasně nedostupný.'):radar.scanned_at?`${Number(radar.live_events)||0} live · ${Number(radar.candidates)||0} WATCH · ${Number(radar.signals)||0} potvrdené${candidateNames.length?' · '+candidateNames.join(', '):''}`:lcopy('Automatic monitoring is active.','Automatické sledovanie je aktívne.','Automatické sledování je aktivní.'))}</small></div></div>`:'';
    const set2Stats=liveRadarSet2Stats(radar);
    const radarCandidateCards=channel==='live'&&liveEligible&&Array.isArray(radar.candidate_items)?radar.candidate_items.slice(0,3).map(item=>{
      const stage=String(item?.stage||'watch'),p=Number(item?.second_set_probability),odds=Number(item?.second_set_odds),edge=Number(item?.second_set_edge),ev=Number(item?.second_set_ev),samples=Number(item?.second_set_samples);
      const quality=String(item?.second_set_quality||'').toUpperCase();
      const status=stage==='second_set_won'||stage==='break_lead'?lcopy('COMEBACK CONFIRMED','COMEBACK POTVRDENÝ','COMEBACK POTVRZENÝ'):lcopy('COMEBACK WATCH','COMEBACK WATCH','COMEBACK WATCH');
      if(state.liveRadarTab==='set2'){
        const set2=[];if(Number.isFinite(p))set2.push(`${lcopy('P(win set 2)','P(výhra 2. setu)','P(výhra 2. setu)')} ${pct(p)}`);if(Number.isFinite(odds))set2.push(`${lcopy('live odds','live kurz','live kurz')} ${odds.toFixed(2)}`);
        const depth=[quality,Number.isFinite(samples)&&samples>0?`${Math.trunc(samples)} samples`:null].filter(Boolean).join(' · ');
        return `<article class="live-radar-candidate is-set2"><header><div><small>${escapeHtml(lcopy('SET 2 MODEL · independent support signal','MODEL 2. SETU · samostatný podporný signál','MODEL 2. SETU · samostatný podporný signál'))}</small><strong>${escapeHtml(String(item?.favorite||'—'))} <span>vs</span> ${escapeHtml(String(item?.opponent||'—'))}</strong></div><b>${escapeHtml(String(item?.second_set||'—'))}</b></header><div class="live-radar-status-grid"><span class="set2-model"><small>${escapeHtml(lcopy('Prediction','Predikcia','Predikce'))}</small><strong>${escapeHtml(set2.length?set2.join(' · '):lcopy('Prediction only — no live market','Len predikcia — bez live marketu','Pouze predikce — bez live marketu'))}</strong></span><span><small>DATA DEPTH</small><strong>${escapeHtml(depth||'—')}</strong></span></div></article>`;
      }
      return `<article class="live-radar-candidate"><header><div><small>${escapeHtml(status)}</small><strong>${escapeHtml(String(item?.favorite||'—'))} <span>vs</span> ${escapeHtml(String(item?.opponent||'—'))}</strong></div><b>${escapeHtml(String(item?.second_set||'—'))}</b></header><div class="live-radar-status-grid"><span><small>${escapeHtml(lcopy('Comeback status','Comeback stav','Comeback stav'))}</small><strong>${escapeHtml(String(item?.first_set||'—'))} → ${escapeHtml(String(item?.second_set||'—'))}</strong></span><span><small>${escapeHtml(lcopy('Signal','Signál','Signál'))}</small><strong>${escapeHtml(stage==='second_set_won'?lcopy('Won set 2','Vyhral 2. set','Vyhrál 2. set'):stage==='break_lead'?lcopy('Break lead in set 2','Break náskok v 2. sete','Break náskok ve 2. setu'):lcopy('Watching after lost set 1','Sledujeme po prehratom 1. sete','Sledujeme po prohraném 1. setu'))}</strong></span></div></article>`;
    }).join(''):'';
    const radarResults=Array.isArray(radar.results)?radar.results:[];
    const radarResultCards=channel==='live'&&liveEligible&&liveTab==='results'?radarResults.map(item=>{
      const kind=String(item?.kind||'')==='set2'?'2. SET':'COMEBACK';
      const outcome=String(item?.outcome||'').toLowerCase();
      const outcomeLabel=outcome==='win'?lcopy('WIN','VÝHRA','VÝHRA'):outcome==='loss'?lcopy('LOSS','PREHRA','PREHRA'):resultVoidLabel(item?.reason);
      const title=String(item?.title||'').replace(/^Comeback LIVE\s*·\s*/i,'').replace(/^2\. set LIVE\s*·\s*/i,'')||'—';
      const when=item?.settled_at?fmtDate(item.settled_at)+' · '+fmtTime(item.settled_at):'';
      return `<article class="live-radar-candidate is-result is-${escapeHtml(outcome)}"><header><div><small>${escapeHtml(kind)} · ${escapeHtml(outcomeLabel)}</small><strong>${escapeHtml(title)}</strong></div><b>${escapeHtml(outcomeLabel)}</b></header>${when?`<div class="live-radar-result-time">${escapeHtml(when)}</div>`:''}</article>`;
    }).join(''):'';
    const radarTabs=channel==='live'&&liveEligible?`<div class="live-radar-tabs"><button type="button" data-live-radar-tab="comeback" class="${liveTab==='comeback'?'is-active':''}">Comeback</button><button type="button" data-live-radar-tab="set2" class="${liveTab==='set2'?'is-active':''}">2. set</button><button type="button" data-live-radar-tab="results" class="${liveTab==='results'?'is-active':''}">${escapeHtml(lcopy('Results','Výsledky','Výsledky'))}</button></div>`:'';
    const set2Strip=channel==='live'&&liveEligible&&liveTab==='set2'?`<div class="insight-live-strip set2-summary ${set2Stats.eligible>0?'is-confirmed':set2Stats.priced>0?'is-watching':''}"><span class="insight-live-dot"></span><div><strong>${escapeHtml(lcopy('Set 2 model','Model 2. setu','Model 2. setu'))}</strong><small>${escapeHtml(`${set2Stats.candidates} ${lcopy('candidates','kandidátov','kandidátů')} · ${set2Stats.priced} ${lcopy('with live price','s LIVE kurzom','s LIVE kurzem')} · ${set2Stats.eligible} ${lcopy('value signals','value signálov','value signálů')}`)}</small></div></div>`:'';
    const radarPanel=radarTabs+(liveTab==='results'?radarResultCards:liveTab==='set2'?set2Strip+radarCandidateCards:radarStrip+radarCandidateCards);
    if(state.insightsLoading){list.innerHTML=radarPanel+'<div class="insight-feed-empty insight-feed-loading"><span></span><strong>Načítavam…</strong></div>';return;}
    if(channel==='live'&&liveTab==='results'){
      if(radarResults.length){list.innerHTML=radarPanel;return;}
      list.innerHTML=radarTabs+`<div class="insight-feed-empty"><i>✓</i><strong>${escapeHtml(lcopy('No evaluated LIVE signals yet.','Zatiaľ nie sú vyhodnotené žiadne LIVE signály.','Zatím nejsou vyhodnocené žádné LIVE signály.'))}</strong><p>${escapeHtml(lcopy('Only confirmed comeback signals and confirmed Set-2 signals appear here after settlement.','Sem sa po dohraní zapíšu iba potvrdené comeback signály a potvrdené signály 2. setu.','Sem se po dohrání zapíšou pouze potvrzené comeback signály a potvrzené signály 2. setu.'))}</p></div>`;return;
    }
    if(state.insightsStorageUnavailable){
      const liveCopy=uiCopy('private_feed.history_unavailable',lcopy('Alert history is temporarily unavailable. LIVE radar continues to work.','História upozornení je dočasne nedostupná. LIVE radar ďalej funguje.','Historie upozornění je dočasně nedostupná. LIVE radar dále funguje.'));
      const infoCopy=uiCopy('private_feed.info_unavailable',lcopy('Premium Info needs persistent storage. Messages will return automatically when storage is restored.','Premium Info potrebuje trvalé úložisko. Po obnovení sa správy zobrazia automaticky.','Premium Info potřebuje trvalé úložiště. Po obnovení se zprávy zobrazí automaticky.'));
      if(channel==='live'){list.innerHTML=radarPanel+`<div class="insight-storage-note"><i>i</i><span>${escapeHtml(liveCopy)}</span></div>`;}
      else{list.innerHTML=`<div class="insight-feed-empty insight-feed-offline"><i>!</i><strong>${escapeHtml(uiCopy('private_feed.info_title_offline',lcopy('Premium Info temporarily unavailable','Premium Info je dočasne nedostupné','Premium Info je dočasně nedostupné')))}</strong><p>${escapeHtml(infoCopy)}</p></div>`;}
      return;
    }
    if(!rows.length){const set2Empty=channel==='live'&&state.liveRadarTab==='set2';const msg=filter==='unread'?lcopy('You have read everything.','Všetko máš prečítané.','Všechno máš přečtené.'):filter==='pinned'?lcopy('No pinned messages yet.','Zatiaľ nemáš pripnuté správy.','Zatím nemáš připnuté zprávy.'):set2Empty?lcopy('No eligible set-2 candidate is active right now.','Momentálne nie je aktívny žiadny kvalifikovaný kandidát pre 2. set.','Momentálně není aktivní žádný kvalifikovaný kandidát pro 2. set.'):channel==='live'?lcopy('No LIVE signal is active right now.','Momentálne nie je aktívny žiadny LIVE signál.','Momentálně není aktivní žádný LIVE signál.'):channel==='project'?lcopy('No project messages yet.','V tejto projektovej skupine zatiaľ nie sú žiadne správy.','V této projektové skupině zatím nejsou žádné zprávy.'):lcopy('No messages for your membership yet.','Pre tvoju úroveň zatiaľ nie sú žiadne správy.','Pro tvoji úroveň zatím nejsou žádné zprávy.');const emptyDetail=set2Empty?lcopy('The set-2 radar waits for an eligible ACCA candidate after a lost first set; a real live set-2 price is shown when the provider offers it.','Radar 2. setu čaká na kvalifikovaného ACCA kandidáta po prehratom 1. sete; reálny LIVE kurz na 2. set zobrazí, keď ho provider ponúkne.','Radar 2. setu čeká na kvalifikovaného ACCA kandidáta po prohraném 1. setu; reálný LIVE kurz na 2. set zobrazí, když ho provider nabídne.'):channel==='live'?lcopy('WATCH candidates and confirmed comeback signals will appear here.','WATCH kandidáti a potvrdené comeback signály sa zobrazia tu.','WATCH kandidáti a potvrzené comeback signály se zobrazí zde.'):lcopy('Important BlinQ updates and private member notes will appear here.','Dôležité BlinQ informácie a súkromné správy pre členov sa zobrazia tu.','Důležité BlinQ informace a soukromé zprávy pro členy se zobrazí zde.');list.innerHTML=radarPanel+`<div class="insight-feed-empty"><i>✦</i><strong>${escapeHtml(msg)}</strong><p>${escapeHtml(emptyDetail)}</p></div>`;return;}
    list.innerHTML=radarPanel+rows.map(item=>{const link=safeLink(item.link,'');return `<article class="insight-feed-item ${item.read?'is-read':'is-unread'} priority-${escapeHtml(item.priority||'normal')}" data-insight-id="${escapeHtml(item.id)}"><div class="insight-feed-icon ${isLiveInsight(item)?'':'is-blinq-info'} type-${escapeHtml(item.type||'insight')}">${isLiveInsight(item)?escapeHtml(insightTypeIcon(item.type)):'<img class="insight-feed-brand" src="/assets/blinq_favi.png" alt="" loading="lazy" decoding="async">'}</div><div class="insight-feed-content"><header><div><span>${escapeHtml(insightTypeLabel(item.type))}</span>${item.pinned?'<b>PRIPNUTÉ</b>':''}${!item.read?'<em>NEW</em>':''}</div><time>${escapeHtml(item.created_at?fmtDate(item.created_at)+' · '+fmtTime(item.created_at):'')}</time></header>${item.title?`<h3>${escapeHtml(item.title)}</h3>`:''}${item.body?`<p>${escapeHtml(item.body)}</p>`:''}${window.BlinqInsightMedia.gallery(item.media_ids)}<footer><small>${escapeHtml(insightAudienceText(item.levels))}</small>${item.match_id?`<button type="button" data-insight-match="${escapeHtml(item.match_id)}">${escapeHtml(item.link_label||lcopy('Open match','Otvoriť zápas','Otevřít zápas'))}<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m7 5 5 5-5 5"></path></svg></button>`:link?`<a href="${escapeHtml(link)}" ${isExternalLink(link)?'target="_blank" rel="noopener"':''}>${escapeHtml(item.link_label||lcopy('Open','Otvoriť','Otevřít'))}<svg viewBox="0 0 20 20" aria-hidden="true"><path d="m7 5 5 5-5 5"></path></svg></a>`:''}</footer></div></article>`;}).join('');
    window.BlinqInsightMedia.loadImages(list);
  }
  async function loadInsights(force=false){
    const generation=feedGeneration;
    const plan=accountPlan();
    if(!['rookie','pro','elite','legend','goat','admin'].includes(plan)){state.insights=[];state.insightsUnread=0;state.insightsStorageUnavailable=false;renderInsightBell();return;}
    if(state.insightsLoading||(!force&&state.insights.length))return;
    const previousUnread=Math.max(0,Number(state.insightsUnread)||0);state.insightsLoading=true;renderInsightDrawer();
    try{
      const data=await BlinqAuth.insights();
      if(generation!==feedGeneration)return;
      state.insights=Array.isArray(data?.items)?data.items:[];state.insightsUnread=Number(data?.unread)||0;state.insightsStorageUnavailable=Boolean(data?.storage_unavailable);state.liveRadarHeartbeat=data?.live_radar_status&&typeof data.live_radar_status==='object'?data.live_radar_status:state.liveRadarHeartbeat;if(force&&state.insightsUnread>previousUnread){const newest=state.insights.find(item=>!item.read);showStatus(newest?`${insightTypeLabel(newest.type)} · ${newest.title}`:'Nová BlinQ správa');}
    }catch{
      if(generation!==feedGeneration)return;
      state.insights=[];state.insightsUnread=0;state.insightsStorageUnavailable=true;
    }finally{
      if(generation===feedGeneration){state.insightsLoading=false;renderInsightBell();renderProjectGroupBar();renderInsightDrawer();renderSystemFooterStatus();}
    }
  }
  async function refreshPrivateUpdates(force=false){
    const generation=feedGeneration;
    if(state.privateUpdatesBusy||document.hidden||$('appShell')?.hidden)return;const plan=accountPlan();if(!['rookie','pro','elite','legend','goat','admin'].includes(plan))return;const now=Date.now();if(!force&&now-Number(state.privateUpdatesLastPoll||0)<25000)return;state.privateUpdatesBusy=true;state.privateUpdatesLastPoll=now;
    try{await loadInsights(true);if(generation!==feedGeneration)return;if(membershipAtLeast(plan,notificationAudienceConfig().live_min_level))await loadUserLiveRadarStatus(false);}
    finally{if(generation===feedGeneration)state.privateUpdatesBusy=false;}
  }
  async function loadUserLiveRadarStatus(force=false){
    const generation=feedGeneration;
    const plan=accountPlan();if(!membershipAtLeast(plan,notificationAudienceConfig().live_min_level)||state.userLiveRadarLoading)return;
    const scanned=Date.parse(state.userLiveRadarStatus?.scanned_at||'');
    if(!force&&Number.isFinite(scanned)&&Date.now()-scanned<55000)return;
    state.userLiveRadarLoading=true;renderInsightDrawer();
    try{const data=await BlinqAuth.liveRadar();if(generation!==feedGeneration)return;state.userLiveRadarStatus={...data,ok:true};if(state.userLiveRadarStatus?.scanned_at)state.liveRadarHeartbeat={...(state.liveRadarHeartbeat||{}),scanned_at:state.userLiveRadarStatus.scanned_at,fresh:true};}
    catch(error){if(generation!==feedGeneration)return;state.userLiveRadarStatus={error:error.message||'live_unavailable'};}
    finally{if(generation===feedGeneration){state.userLiveRadarLoading=false;renderInsightBell();renderInsightDrawer();renderSystemFooterStatus();}}
  }
  function setInsightDrawer(open,channel=null){
    const drawer=$('insightDrawer'),backdrop=$('insightBackdrop');if(!drawer||!backdrop)return;
    if(channel&&channel!==state.insightChannel){state.insightChannel=['live','project'].includes(channel)?channel:'info';state.insightFilter='all';}
    state.insightDrawerOpen=Boolean(open);drawer.hidden=!state.insightDrawerOpen;backdrop.hidden=!state.insightDrawerOpen;document.body.classList.toggle('insight-open',state.insightDrawerOpen);
    renderInsightBell();renderProjectGroupBar();renderInsightDrawer();
    if(state.insightDrawerOpen){loadInsights(true);if(state.insightChannel==='live')loadUserLiveRadarStatus(true);}
  }
  function toggleInsightChannel(channel){
    const same=state.insightDrawerOpen&&state.insightChannel===channel;setInsightDrawer(!same,channel);
  }
  async function markInsightRead(id){
    const generation=feedGeneration;
    const item=state.insights.find(row=>String(row.id)===String(id));if(!item||item.read)return;
    item.read=true;state.insightsUnread=Math.max(0,state.insightsUnread-1);renderInsightBell();renderInsightDrawer();
    try{await BlinqAuth.markInsightRead(id);}
    catch{if(generation!==feedGeneration)return;item.read=false;state.insightsUnread+=1;renderInsightBell();renderInsightDrawer();}
  }
  function publicFormLabel(row,pickId=''){
    const signals=Array.isArray(row?.signals)?row.signals:[];let support=0,counter=0,seen=0;const target=String(pickId||row?.betting?.selection_id||row?.selection_id||'');
    for(const signal of signals){const label=String(signal?.label||signal?.name||signal?.type||'').toLowerCase();if(!/(recent|form|momentum)/.test(label))continue;seen++;const favours=String(signal?.player_id??signal?.favours_player_id??'');if(target&&favours){if(favours===target)support++;else counter++;}}
    if(!seen)return '—';if(support>counter)return lcopy('Strong','Silná','Silná');if(counter>support)return lcopy('Mixed','Zmiešaná','Smíšená');return lcopy('Stable','Stabilná','Stabilní');
  }
  function closeMarketLabel(row){
    const market=row?.match_winner_market||{},o1=Number(market?.player1_odds),o2=Number(market?.player2_odds);if(!Number.isFinite(o1)||!Number.isFinite(o2)||o1<=1||o2<=1)return '—';const diff=Math.abs(o1-o2)/((o1+o2)/2);return diff<=.15?lcopy('Balanced','Vyrovnaný','Vyrovnaný'):`${Math.round(diff*100)}%`;
  }
  function apiMarketLine(row){
    const candidates=[row?.line,row?.market_line,row?.betting_line,row?.bookmaker_line,row?.over_under_line,row?.total_line,row?.threshold,row?.betting?.line,row?.betting?.market_line,row?.market?.line];
    for(const candidate of candidates){const value=Number(candidate);if(Number.isFinite(value)&&value>=0)return value;}
    return null;
  }
  function aceMarketName(row){
    const raw=String(row?.market||row?.market_type||'').toLowerCase();
    return raw.includes('double')||raw.includes('fault')?lcopy('Double Faults','Dvojchyby','Dvojchyby'):raw.includes('most_aces')?lcopy('Most Aces','Viac es','Více es'):'Aces';
  }
  function aceProjectionScopeLabel(row){
    const scope=String(row?.projection_scope||'player').toLowerCase();
    return scope==='total'?lcopy('MATCH TOTAL','SPOLU ZÁPAS','CELKEM ZÁPAS'):lcopy('PLAYER','HRÁČ','HRÁČ');
  }
  function aceProjectionTypeLabel(row){
    return `${aceProjectionScopeLabel(row)} · ${aceMarketName(row).toUpperCase()}`;
  }
  function aceLineSide(row){
    const raw=String(row?.ou_side||row?.side||row?.prediction_side||row?.betting?.side||row?.selection_side||'').trim().toLowerCase();
    if(raw==='over'||raw==='o')return 'Over';
    if(raw==='under'||raw==='u')return 'Under';
    return '';
  }
  function aceHasApiLine(row){return Number.isFinite(apiMarketLine(row));}
  function projectionDirectionLabel(row){
    const raw=String(row?.ou_side||row?.side||row?.prediction_side||row?.betting?.side||row?.selection_side||row?.projection_direction||'').trim().toLowerCase();
    if(['over','o','high','higher','above'].includes(raw))return 'Over';
    if(['under','u','low','lower','below'].includes(raw))return 'Under';
    const line=apiMarketLine(row),projection=Number(row?.projection);
    if(Number.isFinite(line)&&Number.isFinite(projection)&&projection!==line)return projection>line?'Over':'Under';
    return '';
  }
  function selectionLineFromText(row){
    const text=String(row?.selection||row?.pick||'');
    const match=text.match(/(?:over|under|nad|pod|o|u)\s*([0-9]+(?:[.,][0-9]+)?)/i);
    if(!match)return null;const value=Number(match[1].replace(',','.'));return Number.isFinite(value)?value:null;
  }
  function projectionReferenceLine(row,sourceTab=''){
    const direct=apiMarketLine(row);if(Number.isFinite(direct))return direct;
    const parsed=selectionLineFromText(row);if(Number.isFinite(parsed))return parsed;
    if(sourceTab==='games'){const ref=Number(row?.reference_projection??row?.baseline_projection);if(Number.isFinite(ref))return ref;}
    return null;
  }
  function setsTotalProjectionValue(row){
    const projection=Number(row?.projection),unit=String(row?.projection_unit||'').trim().toLowerCase();
    if(Number.isFinite(projection)&&unit==='sets')return projection;
    // Legacy SG v3 stored direction confidence (0–1) in `projection`. For BO3
    // results/picks, convert that confidence into an expected TOTAL set count so
    // old rows do not render as nonsensical "0.9 Sets".
    if(Number.isFinite(projection)&&unit==='probability'&&projection>=0&&projection<=1){
      const selection=String(row?.selection||row?.pick||'').trim().toLowerCase();
      const line=selectionLineFromText(row),bestOf=Number(row?.best_of)||(Number.isFinite(line)&&Math.abs(line-2.5)<0.01?3:Number.isFinite(line)&&Math.abs(line-3.5)<0.01?5:NaN);
      const over=/\bover\b/.test(selection),under=/\bunder\b/.test(selection);
      if(bestOf===3&&(over||under)){
        const longProbability=over?projection:1-projection;
        return Math.max(2,Math.min(3,2+longProbability));
      }
    }
    return null;
  }
  function projectionPickText(row,sourceTab=''){
    const market=sourceTab||String(row?.market||row?.projection_metric||'').toLowerCase();
    if(market==='sets')return String(row?.selection||row?.pick||'—');
    if(market==='ace_winner'||market==='most_aces')return String(row?.projection_subject||row?.selection||row?.pick||'—')+' · '+lcopy('More aces','Viac es','Více es')+(row?.ace_winner_source==='issued_aces_signal_only'?' · '+lcopy('ESÁ signal','Signál ESÁ','Signál ESA'):'');
    if(market==='games'){
      const side=projectionDirectionLabel(row),line=projectionReferenceLine(row,'games');
      if(side&&Number.isFinite(line))return `${side} ${line.toFixed(1)} Games`;
      return String(row?.selection||row?.pick||'—').replace(/^High\s+Total\s+Games$/i,'Over total games').replace(/^Low\s+Total\s+Games$/i,'Under total games');
    }
    if(market==='ace'||market==='ace_winner'||market==='most_aces'||market==='double_faults'||market==='aces'){
      const subject=String(row?.projection_subject||modelPickName(row)||'').trim();
      const side=projectionDirectionLabel(row),line=projectionReferenceLine(row,market);
      const unit=market==='double_faults'||String(row?.market||'').toLowerCase()==='double_faults'?lcopy('Double Faults','Dvojchyby','Dvojchyby'):lcopy('Aces','Aces','Aces');
      const localLine=row?.ui_local_ace_ou_line==null?NaN:Number(row.ui_local_ace_ou_line);
      if(String(row?.market||'').toLowerCase()==='aces'&&Number.isFinite(localLine))
        return `${subject?subject+' · ':''}Over ${localLine.toFixed(1)} Aces`;
      if(side&&Number.isFinite(line))return `${subject?subject+' · ':''}${side} ${line.toFixed(1)} ${unit}`;
      if(Number.isFinite(line))return `${subject?subject+' · ':''}${line.toFixed(1)} ${unit}`;
      return subject||String(row?.selection||row?.pick||'—');
    }
    return modelPickName(row);
  }


  const DAILY_HUB_TABS=['daily','prime','value','ace','ace_winner','double_faults','doubles','games','sets','see_all'];
  function orderedDailyHubTabs(){
    const saved=state.ui?.dashboard?.daily_hub?.tab_order;
    const order=Array.isArray(saved)?saved.filter((id,i)=>DAILY_HUB_TABS.includes(id)&&saved.indexOf(id)===i):[];
    // Old published tab orders have no VIAC ES. Insert after ESÁ once;
    // thereafter respect the operator's chosen ordering in Admin.
    if(order.includes('ace')&&!order.includes('ace_winner'))order.splice(order.indexOf('ace')+1,0,'ace_winner');
    return [...order,...DAILY_HUB_TABS.filter(id=>!order.includes(id))];
  }
  // Results filters follow the configurable home tab order, including admin changes.
  const RESULT_CATEGORY_BY_TAB={daily:'top_daily',prime:'prime',value:'value',ace:'ace',ace_winner:'ace_winner',double_faults:'double_faults',sets:'sets',doubles:'doubles',games:'games'};
  function orderedResultCategories(){
    return ['all',...orderedDailyHubTabs().map(tab=>RESULT_CATEGORY_BY_TAB[tab]).filter(Boolean)];
  }
  function availableResultCategories(){
    const order=orderedResultCategories();
    if(isAdminAccount()&&!state.previewPlan)return order;
    // Admin tier preview uses its configured draft rules; real members use only
    // the server-authorized categories returned in their personal feed.
    if(isAdminAccount()&&state.previewPlan){
      const hub=dailyHubConfig();
      return ['all',...orderedDailyHubTabs().filter(tab=>{
        const cfg=hub.tabs?.[tab]||{},rule=dailyHubRuleForPlan(tab);
        const display=String(rule.display_state||((rule.tab_enabled===false)?'hidden':'active')).toLowerCase();
        const visible=rule.visible_rows??0,overrides=rule.row_overrides||{};
        return cfg.enabled!==false&&rule.tab_enabled!==false&&display==='active'
          &&(String(visible).toUpperCase()==='ALL'||Number(visible)>0
            ||Object.values(overrides).some(value=>String(value).toLowerCase()==='active'));
      }).map(tab=>RESULT_CATEGORY_BY_TAB[tab]).filter(Boolean)];
    }
    const allowed=new Set(Array.isArray(state.feed?.entitlements?.result_categories)
      ?state.feed.entitlements.result_categories:[]);
    return order.filter(value=>value==='all'||allowed.has(value));
  }
  function normalizedResultsCategory(value){
    const allowed=new Set(availableResultCategories().filter(value=>value!=='all'));
    const selected=[...new Set(String(value||'all').split(',').filter(value=>allowed.has(value)))];
    return selected.length?selected.join(','):'all';
  }
  function authorizedResultPublication(publication){
    if(isAdminAccount()&&!state.previewPlan)return true;
    const market=String(publication?.market||'').trim().toLowerCase();
    const category=market==='aces'?'ace':market==='most_aces'?'ace_winner':['double_faults','sets','games'].includes(market)?market:String(publication?.section||'').trim().toLowerCase();
    return availableResultCategories().includes(category);
  }
  function moveDailyHubTab(source,target){
    const order=orderedDailyHubTabs(),from=order.indexOf(source),to=order.indexOf(target);
    if(from<0||to<0||from===to)return false;
    order.splice(from,1);order.splice(to,0,source);
    state.ui.dashboard.daily_hub.tab_order=order;
    return true;
  }
  function dailyHubConfig(){
    const cfg=state.ui?.dashboard?.daily_hub||{enabled:true,default_tab:'daily',preview_rows:10,expand_rows:20,tabs:{}};
    const tabs={...(cfg.tabs||{})};delete tabs.top200;
    if(!tabs.ace_winner&&tabs.ace){tabs.ace_winner=clone(tabs.ace);tabs.ace_winner.exclude_from_stats=false;}
    return {...cfg,default_tab:cfg.default_tab==='top200'?'daily':cfg.default_tab,tabs};
  }
  function previewStableRandomSlots(tab,total,count){
    const pool=Math.min(Math.max(0,total),10),wanted=Math.min(Math.max(0,count),pool);
    const dateKey=bratislavaBettingDayKey(Date.now(),6); // AUD-03: wall-clock 06:00, DST-safe
    const seed=`${state.previewPlan||accountPlan()}|${dateKey}|${tab}`;
    const hash=text=>{let h=2166136261;for(let i=0;i<text.length;i++){h^=text.charCodeAt(i);h=Math.imul(h,16777619);}return h>>>0;};
    return new Set(Array.from({length:pool},(_,i)=>[hash(`${seed}|${i}`),i]).sort((a,b)=>a[0]-b[0]).slice(0,wanted).map(item=>item[1]));
  }
  function previewDailyHubEntitlement(tab){
    const plan=accountPlan(),cfg=dailyHubConfig(),tabCfg=cfg?.tabs?.[tab]||{};
    const normalized=plan==='trial'?'rookie':plan;
    const rule=tabCfg?.plans?.[plan]||tabCfg?.plans?.[normalized]||tabCfg?.plans?.rookie||{};
    const rows=dailyHubRows(tab),total=rows.length;
    const display=String(rule.display_state||((rule.tab_enabled===false)?'hidden':'active')).toLowerCase();
    const enabled=tabCfg.enabled!==false&&rule.tab_enabled!==false&&display!=='hidden';
    let visible=rule.visible_rows??'ALL';
    if(display==='blurred')visible=0;
    const all=String(visible).toUpperCase()==='ALL';
    const visibleCount=all?total:Math.max(0,Math.min(total,Number(visible)||0));
    const blur=display==='blurred'||rule.blur_remaining!==false;
    const overrides=rule.row_overrides&&typeof rule.row_overrides==='object'?rule.row_overrides:{};
    const randomSlots=String(rule.selection_mode||'first')==='stable_random'&&!all?previewStableRandomSlots(tab,total,visibleCount):null;
    const slot_states=rows.map((_,i)=>{const pos=String(i+1);let state=all||(randomSlots?randomSlots.has(i):i<visibleCount)?'active':(blur?'blurred':'hidden');const override=String(overrides[pos]||'').toLowerCase();if(['active','blurred','hidden'].includes(override))state=override;return state;});
    const returned=slot_states.filter(v=>v==='active').length;
    return {visible_picks:visible,blur_remaining:blur,enabled,see_all:Boolean(rule.see_all),total,returned,locked_count:Math.max(0,total-returned),selection_mode:String(rule.selection_mode||'first'),display_state:display,slot_states,row_overrides:overrides};
  }
  function dailyHubRuleForPlan(tab,plan=accountPlan()){
    const cfg=dailyHubConfig()?.tabs?.[tab]||{},normalized=plan==='trial'?'rookie':plan;
    return cfg?.plans?.[plan]||cfg?.plans?.[normalized]||cfg?.plans?.rookie||{};
  }
  function firstDailyHubUnlockPlan(tab,index=0,forSeeAll=false){
    const cfg=dailyHubConfig()?.tabs?.[tab]||{};
    const plans=membershipHierarchy.filter(id=>state.ui?.plans?.[id]?.enabled!==false);
    // A blurred random slot must never tell an active FREE user to buy FREE.
    // The next unlock tier must be strictly above the actual membership.
    const currentIndex=membershipHierarchy.indexOf(accountPlan());
    for(const plan of plans){
      if(currentIndex>=0&&membershipHierarchy.indexOf(plan)<=currentIndex)continue;
      const rule=cfg?.plans?.[plan]||{};const display=String(rule.display_state||((rule.tab_enabled===false)?'hidden':'active')).toLowerCase();
      if(cfg.enabled===false||rule.tab_enabled===false||display==='hidden'||display==='blurred')continue;
      // SEE ALL itself is governed by its own panel access. For normal tabs,
      // an expand/"celá ponuka" request additionally requires see_all=true.
      if(forSeeAll){if(tab==='see_all'||rule.see_all===true)return plan;continue;}
      const override=String(rule?.row_overrides?.[String(index+1)]||'').toLowerCase();
      if(override==='active')return plan;
      if(override==='blurred'||override==='hidden')continue;
      const raw=rule.visible_rows??'ALL';if(String(raw).toUpperCase()==='ALL'||Number(raw)>index)return plan;
    }
    return 'goat';
  }
  function dailyHubHasAllocatedRows(ent){
    const visible=String(ent?.visible_picks??'').toUpperCase();
    return visible==='ALL'||Number(visible)>0
      ||Object.values(ent?.row_overrides||{}).some(value=>String(value).toLowerCase()==='active')
      ||(Array.isArray(ent?.slot_states)&&ent.slot_states.includes('active'));
  }
  function dailyHubIncludedButUnavailable(tab,ent,sourceCount){
    if(!ent||ent.enabled===false||String(ent.display_state||'active').toLowerCase()!=='active')return false;
    if(!membershipHierarchy.includes(accountPlan()))return false;
    return dailyHubHasAllocatedRows(ent)&&(Number(ent.returned||0)===0||sourceCount===0);
  }
  function dailyHubAccessLocked(tab,ent,sourceCount){
    if(!ent||ent.enabled===false||String(ent.display_state||'active').toLowerCase()==='hidden'
      ||Number(ent.returned||0)>0||dailyHubIncludedButUnavailable(tab,ent,sourceCount))return false;
    const display=String(ent.display_state||'active').toLowerCase();
    // A zero-row, BLUR-remaining rule is a paid access boundary regardless
    // of whether this category happened to get any provider picks today.
    // A category with >0 allocated rows but no picks is availability, not paywall.
    const raw=String(ent.visible_picks??'').toUpperCase();
    const zeroAllocation=raw!==''&&raw!=='ALL'&&Number(raw)===0
      &&ent.blur_remaining!==false&&!dailyHubHasAllocatedRows(ent);
    // ELITE keeps the ordered, redacted positions visible as locked teasers.
    // The server never sends pick details for those positions.
    const eliteHasRestrictedPositions=accountPlan()==='elite'
      &&(ent.slot_states||[]).some((state,index)=>state==='hidden'
        &&String(ent.row_overrides?.[String(index+1)]||'').toLowerCase()!=='hidden');
    return zeroAllocation||eliteHasRestrictedPositions
      ||(ent.blur_remaining!==false&&Number(ent.locked_count||0)>0)||display==='blurred'
      ||(Array.isArray(ent.slot_states)&&ent.slot_states.includes('blurred'));
  }
  function dailyHubEntitlement(tab){
    // ADMIN is unrestricted outside explicit Admin preview mode. Ignore any
    // stale membership slot states that may have been cached before login.
    if(accountPlan()==='admin'&&!state.previewPlan){
      if(tab==='see_all'){
        const daily=state.feed?.entitlements?.sections?.daily||{};
        const value=state.feed?.entitlements?.sections?.value||{};
        const total=Math.max(0,Number(daily.total)||dailyHubRows('daily').length)+Math.max(0,Number(value.total)||dailyHubRows('value').length);
        return {visible_picks:'ALL',blur_remaining:false,enabled:true,see_all:true,total,returned:total,locked_count:0,slot_states:[]};
      }
      const key=tab==='calendar'?'daily':tab==='daily'?'daily':tab==='ace'?'ace':tab==='double_faults'?'double_faults':tab==='games'?'games':tab==='sets'?'sets':tab;
      const server=state.feed?.entitlements?.sections?.[key]||{};
      const rows=dailyHubRows(tab);
      const total=Math.max(Number(server.total)||0,rows.length);
      return {...server,visible_picks:'ALL',blur_remaining:false,enabled:server.enabled!==false,see_all:true,total,returned:rows.length,locked_count:0,slot_states:[]};
    }
    if(tab==='see_all')return previewDailyHubEntitlement(tab);
    if(state.previewPlan&&isAdminAccount())return previewDailyHubEntitlement(tab);
    const key=tab==='calendar'?'daily':tab==='daily'?'daily':tab==='ace'?'ace':tab==='double_faults'?'double_faults':tab==='games'?'games':tab==='sets'?'sets':tab;
    return state.feed?.entitlements?.sections?.[key]||{visible_picks:'ALL',blur_remaining:false,enabled:true,total:0,returned:0};
  }
  function dailyPickIdentity(row){
    return `${row?.event_id||row?.id||row?.match_id||''}::${String(row?.market||row?.projection_metric||row?.betting?.market||'match_winner').toLowerCase()}::${row?.pick||row?.selection||row?.prediction||row?.selection_id||row?.betting?.selection_id||''}`;
  }
  function offerSurfaceEligible(row){return String(row?.surface||row?.court_surface||'').trim().toLowerCase()!=='unknown'&&Boolean(String(row?.surface||row?.court_surface||'').trim());}
  function modelPickName(row){ const p1=row?.player1||{},p2=row?.player2||{};const winner=String(row?.winner_id||row?.pick_id||row?.selection_id||'');return row?.pick||row?.selection||row?.prediction||(winner&&String(p1?.id)===winner?p1?.name:winner&&String(p2?.id)===winner?p2?.name:'—')||'—'; }
  function leanSeeAllRows(){
    const rows=[],seen=new Set();
    const add=row=>{const id=dailyPickIdentity(row);if(!row||!id||seen.has(id))return;seen.add(id);rows.push(row);};
    (marketRows('prime')||[]).filter(offerSurfaceEligible).forEach(row=>add({...row,_hub_source:'prime'}));
    (marketRows('value')||[]).filter(offerSurfaceEligible).forEach(row=>add({...row,_hub_source:'value'}));
    (Array.isArray(state.feed?.daily_picks)?state.feed.daily_picks:[]).filter(offerSurfaceEligible).forEach(row=>add({...row,_hub_source:'daily'}));
    (marketRows('ace')||[]).filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='aces').forEach(row=>add({...row,_hub_source:'ace'}));
    (marketRows('ace')||[]).filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='most_aces').forEach(row=>add({...row,_hub_source:'ace_winner'}));
    (marketRows('ace')||[]).filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='double_faults').forEach(row=>add({...row,_hub_source:'double_faults'}));
    (marketRows('doubles')||[]).filter(offerSurfaceEligible).forEach(row=>add({...row,_hub_source:'doubles'}));
    (marketRows('sg')||[]).filter(offerSurfaceEligible).forEach(row=>{const market=String(row?.market||'').toLowerCase();if(market==='games'||market==='sets')add({...row,_hub_source:market});});
    return rows.sort((a,b)=>(marketProbability(b)||0)-(marketProbability(a)||0));
  }
  function shortOddsDisplayRows(rows){
    const source=(Array.isArray(rows)?rows:[]).filter(offerSurfaceEligible);
    const probability=row=>marketProbability(row)??-1;
    const odds=row=>{const value=Number(row?.odds??row?.betting?.odds);return Number.isFinite(value)?value:0;};
    // ACCA has two jobs: surface attractive pre-match picks and keep the
    // full favourite pool available to Comeback Radar. Re-rank display only.
    // First five favour >=80% candidates with playable prices; the remaining
    // five (and everything below them) retain probability-first ordering.
    const displayScore=row=>{
      const p=probability(row),price=odds(row);
      if(p<0.80||price<1.14)return -Infinity;
      const priceBonus=price>=1.20&&price<=1.30?0.030:price>=1.31?0.025:0.015;
      return p+priceBonus;
    };
    const promoted=source.filter(row=>displayScore(row)>-Infinity)
      .sort((a,b)=>displayScore(b)-displayScore(a)||probability(b)-probability(a)||odds(b)-odds(a))
      .slice(0,5);
    const promotedRows=new Set(promoted);
    const remainder=source.filter(row=>!promotedRows.has(row))
      .sort((a,b)=>probability(b)-probability(a)||odds(b)-odds(a));
    return [...promoted,...remainder];
  }

  function dailyHubRows(tab){
    if(tab==='daily'){
      // `daily_picks` is already server-authorized; never re-merge legacy arrays client-side.
      // Do not re-merge the legacy prime/top arrays here or a low tier could receive extra rows.
      return (Array.isArray(state.feed?.daily_picks)?state.feed.daily_picks:[]).filter(offerSurfaceEligible);
    }
    if(tab==='prime')return shortOddsDisplayRows(marketRows('prime'));
    if(tab==='value')return marketRows('value').filter(offerSurfaceEligible);
    if(tab==='ace')return marketRows('ace').filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='aces');
    if(tab==='ace_winner')return marketRows('ace').filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='most_aces');
    if(tab==='double_faults')return marketRows('ace').filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()==='double_faults');
    if(tab==='doubles')return marketRows('doubles').filter(offerSurfaceEligible);
    if(tab==='games'||tab==='sets')return marketRows('sg').filter(row=>offerSurfaceEligible(row)&&String(row?.market||'').toLowerCase()===tab);
    if(tab==='see_all')return leanSeeAllRows();
    return [];
  }

  function dashboardFilteredRows(rows){
    const source=Array.isArray(rows)?rows:[];
    const query=String(state.dashboardSearch||'').trim().toLocaleLowerCase();
    const selectedTournament=String(state.dailyHubTournament||'').trim();
    // A tournament selection can survive a tab switch. Only apply it when the
    // selected tournament exists in the current source; otherwise the next
    // render would appear empty until the select control resets itself.
    const tournamentActive=selectedTournament&&source.some(row=>String(row?.tournament||row?.competition||'').trim()===selectedTournament);
    if(!query&&!tournamentActive)return source;
    return source.filter(row=>{
      if(tournamentActive&&String(row?.tournament||row?.competition||'').trim()!==selectedTournament)return false;
      if(!query)return true;
      const p1=row?.player1||{},p2=row?.player2||{};
      const searchable=[
        p1.name,row?.player1_name,p2.name,row?.player2_name,
        row?.tournament,row?.competition,row?.tour,row?.surface,
        p1.country_code,p1.country_code2,p1.country_code3,p1.country?.name,
        p2.country_code,p2.country_code2,p2.country_code3,p2.country?.name,
        row?.tournament_country_code,row?.country_code,row?.venue_country_code,
        row?.country,row?.venue_country
      ].filter(value=>value!==undefined&&value!==null).join(' ').toLocaleLowerCase();
      return searchable.includes(query);
    });
  }
  function dailyHubTabLabel(tab){
    return {daily:'TOP',prime:'ACCA',value:'VALUE',ace:lcopy('ACES','ESÁ','ESA'),ace_winner:lcopy('MORE ACES','VIAC ES','VÍCE ES'),double_faults:lcopy('DOUBLE FAULTS','DVOJCHYBY','DVOJCHYBY'),doubles:lcopy('DOUBLES','ŠTVORHRA','ČTYŘHRA'),games:lcopy('GAMES','GAMY','GEMY'),sets:lcopy('SETS','SETY','SETY'),see_all:lcopy('SEE ALL','VŠETKY','VŠECHNY')}[tab]||String(tab||'').toUpperCase();
  }
  function dailyHubIsComingSoon(tab){return false;}
  function dailyHubColumns(tab){
    if(dailyHubIsComingSoon(tab))return [''];
    const time=lcopy('TIME','ČAS','ČAS'),tournament=lcopy('TOURNAMENT','TURNAJ','TURNAJ'),match=lcopy('MATCH','ZÁPAS','ZÁPAS'),prediction=lcopy('PREDICTION','PREDIKCIA','PREDIKCE'),odds=lcopy('ODDS','KURZ','KURZ'),projection=lcopy('PROJECTION','PROJEKCIA','PROJEKCE'),confidence=lcopy('CONFIDENCE','ISTOTA','JISTOTA');
    if(tab==='see_all')return ['#',time,tournament,match,prediction,odds,lcopy('MODEL','MODEL','MODEL'),''];
    if(tab==='value')return ['#',time,tournament,match,prediction,odds,'BLINQ %',''];
    if(tab==='ace'||tab==='ace_winner'||tab==='double_faults')return ['#',time,tournament,match,prediction,odds,projection,confidence];
    if(tab==='doubles')return ['#',time,tournament,match,prediction,odds,'BLINQ %',''];
    if(tab==='games'||tab==='sets')return ['#',time,tournament,match,prediction,odds,projection,confidence];
    return ['#',time,tournament,match,prediction,odds,'BLINQ %',''];
  }
  function dailyHubColumnKeys(tab){
    if(tab==='value')return ['rank','time','tournament','match','pick','number','confidence','action'];
    if(tab==='ace'||tab==='ace_winner'||tab==='double_faults'||tab==='games'||tab==='sets')return ['rank','time','tournament','match','pick','number','number','confidence'];
    if(tab==='doubles')return ['rank','time','tournament','match','pick','number','confidence','action'];
    return ['rank','time','tournament','match','pick','number','confidence','action'];
  }
  function hubConfidenceHtml(value,row=null){
    const n=Number(value);if(!Number.isFinite(n))return `<span class="hub-confidence is-empty"><strong>—</strong></span>`;
    const normalized=n<=1?n:n/100,p=Math.max(0,Math.min(100,normalized*100));
    return `<span class="hub-confidence"><strong>${escapeHtml(pct(n))}</strong><i aria-hidden="true"><b style="width:${p.toFixed(1)}%"></b></i></span>`;
  }
  function hubPredictionHtml(sourceTab,text,subLabel=''){
    const label=subLabel||({daily:'TOP',prime:'ACCA',value:'VALUE',ace:'ACES',ace_winner:'VIAC ES',double_faults:'DVOJCHYBY',doubles:'DOUBLES',games:'GAMES',sets:'SETS'}[sourceTab]||String(sourceTab||'').toUpperCase());
    return `<span class="hub-pick-stack"><small>${escapeHtml(label)}</small><strong title="${escapeHtml(text)}">${escapeHtml(text)}</strong></span>`;
  }
  function aceLeaderHintHtml(row,player,name){
    // Visual-only projected Aces leader, never a bet winner or the O/U side.
    // Issued flat Aces rows can carry projection_metric without a market field.
    const market=String(row?.market||row?.projection_metric||'').trim().toLowerCase();
    if(market!=='aces'&&market!=='most_aces')return '';
    const normalize=value=>String(value||'').normalize('NFKD')
      .replace(/[\u0300-\u036f]/g,'').replace(/[^a-zA-Z0-9]+/g,' ').trim().toLowerCase();
    const expected=normalize(row?.aces_superiority_hint||row?.projection_subject||'');
    const expectedId=String(row?.aces_superiority_player_id||row?.projection_subject_id||'').trim();
    const actual=normalize(name||player?.name||'');
    const identity=String(player?.id||'').trim();
    if(!((expected&&actual&&expected===actual)||(expectedId&&identity&&expectedId===identity)
         ||(expected&&identity&&expected===normalize(identity))))return '';
    return '<svg class="ace-leader-ball" viewBox="0 0 32 32" aria-hidden="true" focusable="false"><circle cx="16" cy="16" r="12"></circle><path d="M13 4.5c.1 6 2.4 8.1 6.4 9.1 5.2 1.4 7 4.1 7.4 8.3M4.5 13.7c6-.1 8 2.6 9.1 6.4 1.4 5.2 4.1 7 8.3 7.4"></path></svg>';
  }
  function aceSettledLeaderBallHtml(publication,player,name,otherPlayer){
    // Separate read-only grading of the issued 'most Aces' insight from the
    // published player's Over/Under line, W/L, odds and financial settlement.
    const market=String(publication?.market||publication?.projection_metric||'').toLowerCase();
    if(market!=='aces'&&market!=='most_aces')return '';
    // Independent Most Aces must reflect verified settlement, not merely a
    // pre-match marker (a losing or tied forecast must not get a result ball).
    if(market==='most_aces'&&!publication?.issued_at)return '';
    const result=publication?.result;
    if(!result||typeof result!=='object')return '';
    const status=String(result.status||'').trim().toLowerCase();
    const reason=String(result.reason||'').trim().toLowerCase();
    // A retired match can still leave an irrevocably decided player Aces O/U.
    // That issued bet may be a legitimate hit even though match-winner is void.
    // Require the verified native result; then compare paired Aces below.
    const decidedRetiredAces=market==='aces'
      &&reason==='retired_after_ou_decided'
      &&result.retirement_line_decided===true
      &&result.runtime_source==='match_status_snapshot'
      &&result.void!==true
      &&['hit','miss'].includes(status)
      &&typeof result.correct==='boolean';
    if((['retired','ret','walkover','walk over','w/o','abandoned','cancelled','canceled','postponed','interrupted','suspended'].includes(status)
      ||reason.startsWith('retired')
      ||['ret','walkover','walk over','w/o','abandoned','cancelled','canceled','postponed','interrupted','suspended'].includes(reason))
      &&!decidedRetiredAces)return '';
    // Number(null) is zero in JS; missing or fractional source counts must not
    // turn an unevaluated prediction into a claimed successful prediction.
    const count=value=>{
      if(value===null||value===undefined||value===''||typeof value==='boolean')return NaN;
      const n=Number(value);
      return Number.isInteger(n)&&n>=0?n:NaN;
    };
    const actual=count(result.actual_count),opponent=count(result.opponent_actual_count);
    if(!Number.isFinite(actual)||!Number.isFinite(opponent)||actual<=opponent)return '';
    if(market==='most_aces'&&(result.correct!==true||status==='void'))return '';
    const predictedId=String(publication.selection_id||'').trim();
    const playerId=String(player?.id||'').trim();
    const opponentId=String(otherPlayer?.id||'').trim();
    if(!predictedId)return '';
    // Read the original publication rather than a mutable match-level hint.
    const issuedSubject=String(publication?.issued_snapshot?.projection?.projection_subject
      ||publication?.projection_subject||publication?.aces_superiority_hint||'').trim();
    // Original Telegram Aces O/U records freeze the predicted name inside
    // "selection": "Aidan Mayo Over 4.5 Aces", not "projection_subject".
    // Recover it only from the exact immutable direction/line/market contract.
    const frozenSelection=String(publication?.selection||'').trim();
    const ou=frozenSelection.match(/^(.+?)\s+(over|under)\s+(\d+(?:[.,]\d+)?)\s+aces$/i);
    const frozenTotalName=market==='aces'
      &&String(publication?.price_contract||'').toLowerCase()==='player_total_ou'
      &&ou&&ou[2].toLowerCase()===String(publication?.ou_side||'').toLowerCase()
      &&publication?.market_line!=null
      &&Number(ou[3].replace(',','.'))===Number(publication.market_line)
      ?ou[1].trim():'';
    const normalize=value=>String(value||'').normalize('NFKD')
      .replace(/\p{M}/gu,'').replace(/[^a-zA-Z0-9]+/g,' ').trim().toLowerCase();
    if(issuedSubject&&frozenTotalName&&normalize(issuedSubject)!==normalize(frozenTotalName))return '';
    const selectedName=issuedSubject||frozenTotalName||(market==='most_aces'?frozenSelection:'');
    const subject=normalize(selectedName),displayedName=normalize(name||player?.name);
    const otherName=normalize(otherPlayer?.name);
    // An explicit opponent ID or contradictory issued name is never rescued
    // by a later match result or by a similar-looking name.
    if(predictedId===opponentId&&opponentId)return '';
    if(subject&&(!displayedName||subject!==displayedName))return '';
    const idMatch=Boolean(playerId&&predictedId===playerId);
    // Older archived Results can show players under a different provider-ID
    // namespace (or omit display IDs). Recover only when the frozen original
    // subject names exactly one of the two displayed players.
    const frozenNameMatch=Boolean(otherPlayer&&subject&&displayedName
      &&subject===displayedName&&subject!==otherName);
    if(!idMatch&&!frozenNameMatch)return '';
    // Suppress stale auxiliary hint IDs: selection identity and the original
    // projected subject were already validated independently above.
    return aceLeaderHintHtml({...publication,aces_superiority_hint:selectedName||name,
      aces_superiority_player_id:'',projection_subject_id:''},player,name);
  }
  function hubNumberHtml(value,label=''){
    return `<span class="hub-number-stack"><strong>${escapeHtml(value)}</strong>${label?`<small>${escapeHtml(label)}</small>`:''}</span>`;
  }
  function hubSeeAllProjectionHtml(value,label,confidence,row){
    const n=Number(confidence),confidenceText=Number.isFinite(n)?pct(n):'—';
    return `<span class="hub-seeall-model"><span class="hub-number-stack"><strong>${escapeHtml(value)}</strong><small>${escapeHtml(label)}</small></span><span class="hub-seeall-confidence"><strong>${escapeHtml(confidenceText)}</strong></span></span>`;
  }
  function clampValue(value,min=0,max=100){ const n=Number(value); if(!Number.isFinite(n)) return min; return Math.max(min,Math.min(max,n)); }
  function firstFinite(...values){
    for(const value of values){
      if(value===null||value===undefined||value===''||typeof value==='boolean') continue;
      const n=Number(value);
      if(Number.isFinite(n)) return n;
    }
    return null;
  }
  function eventKey(row){ return String(row?.event_id||row?.id||''); }
  function candidatePathValues(obj,path){
    if(!obj||!path) return [];
    const parts=String(path).split('.');
    let list=[obj];
    for(const part of parts){
      const next=[];
      for(const item of list){
        if(!item||typeof item!=='object') continue;
        if(Array.isArray(item)){
          for(const entry of item){ if(entry&&typeof entry==='object'&&part in entry) next.push(entry[part]); }
        }else if(part in item) next.push(item[part]);
      }
      list=next;
      if(!list.length) break;
    }
    return list;
  }
  function readFirstValue(obj,paths=[]){
    for(const key of paths){
      for(const value of candidatePathValues(obj,key)){
        if(value!==undefined&&value!==null&&value!=='') return value;
      }
    }
    return null;
  }
  function tournamentDisplayMeta(row){
    const rawName=String(row?.tournament||row?.competition_name||row?.competition||row?.tour||'Turnaj').trim();
    const explicitCity=String(row?.venue_city||row?.tournament_city||row?.location?.city||'').trim();
    const explicitCountryName=String(row?.venue_country||row?.tournament_country||row?.location?.country||row?.country_name||'').trim();
    const countryCode=explicitTournamentCountry(row);
    // Location is rendered only when the API/provider exposes it explicitly.
    // Never infer a venue from the tournament title or a draw/group suffix.
    const location=[explicitCity,explicitCountryName].filter(Boolean).filter((v,i,a)=>a.indexOf(v)===i).join(', ');
    return {name:rawName||'Turnaj',location,countryCode};
  }
  function tournamentIdentityHtml(row,compact=false){
    const meta=tournamentDisplayMeta(row);
    const location=meta.location?`<small class="tournament-location">${flagIconHtml(meta.countryCode,true)}<span>${escapeHtml(meta.location)}</span></small>`:'';
    return `<span class="tournament-identity${compact?' is-compact':''}">${tournamentVisual(row)}<span class="tournament-identity-copy"><strong title="${escapeHtml(meta.name)}">${escapeHtml(meta.name)}</strong>${location}</span></span>`;
  }

  function tournamentFallbackBadge(row){
    const tour=String(row?.tour||row?.category||'').trim().toUpperCase();
    const competition=String(row?.competition||row?.tournament_level||row?.level||row?.category_name||'').trim().toUpperCase();
    const tournament=String(row?.tournament||row?.competition_name||'').trim().toUpperCase();
    const raw=`${tour} ${competition} ${tournament}`.replace(/\s+/g,' ').trim();
    let family='TENNIS',asset='/assets/tournament-fallbacks/tennis.svg';
    if(/US OPEN/.test(raw)){family='US OPEN';asset='/assets/tournament-fallbacks/us-open.svg';}
    else if(/WIMBLEDON/.test(raw)){family='WIMBLEDON';asset='/assets/tournament-fallbacks/wimbledon.svg';}
    else if(/ROLAND GARROS|FRENCH OPEN/.test(raw)){family='ROLAND GARROS';asset='/assets/tournament-fallbacks/roland-garros.svg';}
    else if(/AUSTRALIAN OPEN/.test(raw)){family='AUSTRALIAN OPEN';asset='/assets/tournament-fallbacks/australian-open.svg';}
    else if(/GRAND SLAM|\bSLAM\b/.test(raw)){family='GRAND SLAM';asset='/assets/tournament-fallbacks/grand-slam.svg';}
    else if(/DAVIS CUP|BILLIE JEAN KING|FED CUP|UNITED CUP|LAVER CUP|HOPMAN CUP/.test(raw)){family='TEAM CUP';asset='/assets/tournament-fallbacks/team-cup.svg';}
    else if(/OLYMPIC|OLYMPIJSK|OLYMPIÁD/.test(raw)){family='TEAM EVENT';asset='/assets/tournament-fallbacks/team-event.svg';}
    else if(/\bUTR\b|UNIVERSAL TENNIS/.test(raw)){family='UTR';asset='/assets/tournament-fallbacks/utr.svg';}
    else if(/CHALLENGER|\bCH\b/.test(raw)){family='CHALLENGER';asset='/assets/tournament-fallbacks/challenger.svg';}
    else if(/MASTERS\s*1000|ATP\s*1000/.test(raw)){family='ATP';asset='/assets/tournament-fallbacks/masters-1000.svg';}
    else if(/ATP\s*500/.test(raw)){family='ATP';asset='/assets/tournament-fallbacks/atp-500.svg';}
    else if(/ATP\s*250/.test(raw)){family='ATP';asset='/assets/tournament-fallbacks/atp-250.svg';}
    else if(/WTA\s*1000/.test(raw)){family='WTA';asset='/assets/tournament-fallbacks/wta-1000.svg';}
    else if(/WTA\s*500/.test(raw)){family='WTA';asset='/assets/tournament-fallbacks/wta-500.svg';}
    else if(/WTA\s*250/.test(raw)){family='WTA';asset='/assets/tournament-fallbacks/wta-250.svg';}
    else if(/WTA\s*125/.test(raw)){family='WTA';asset='/assets/tournament-fallbacks/wta-125.svg';}
    else if(tour.includes('ITF')||/\bITF\b|\b[MW](?:15|25|35|50|75|100)\b/.test(raw)){family='ITF';asset='/assets/tournament-fallbacks/itf.svg';}
    else if(tour.includes('WTA')){family='WTA';asset='/assets/tournament-fallbacks/wta.svg';}
    else if(tour.includes('ATP')){family='ATP';asset='/assets/tournament-fallbacks/atp.svg';}
    return {top:family,asset};
  }
  function tournamentFallbackHtml(row){
    const badge=tournamentFallbackBadge(row);
    return '<span class="hub-logo-code single"><img class="hub-type-logo" src="'+escapeHtml(badge.asset)+'" alt="'+escapeHtml(badge.top)+'" loading="lazy"></span>';
  }
  function tournamentVisual(row){
    const tournamentId=String(row?.tournament_logo_id||row?.tournament_id||row?.tournamentId||row?.unique_tournament_id||row?.uniqueTournament?.id||'').trim();
    const explicit=safePhotoUrl(row?.tournament_logo_url||row?.competition_logo_url||row?.competition_logo||row?.tournament_logo||'');
    const logo=explicit; // r40: cached release asset only; never spend provider quota from a public render
    const fallback=tournamentFallbackHtml(row);
    if(logo) return '<span class="hub-tournament-logo has-image"><img data-tournament-logo src="'+escapeHtml(logo)+'" alt="" loading="lazy"><span class="hub-logo-fallback">'+fallback+'</span></span>';
    return '<span class="hub-tournament-logo hub-tournament-badge logo-failed">'+fallback+'</span>';
  }
  function smallAvatar(photo,name,tour,gender=''){
    return playerAvatarHtml(photo,name,tour,gender,'hub-avatar');
  }
  function dailyHubTournament(row){
    const display=tournamentDisplayMeta(row);
    const country=display.countryCode||row?.tournament_country_code||row?.country_code||row?.venue_country_code||'';
    const tour=String(row?.tour||'').trim().toUpperCase();
    const round=String(row?.round||row?.round_name||'').trim();
    const surface=surfaceShortName(row?.surface||'');
    const meta=[tour,round,surface&&surface!=='Surface'?surface:''].filter(Boolean);
    const location=display.location?`<span class="hub-tournament-location">${flagIconHtml(country,true)}${escapeHtml(display.location)}</span>`:'';
    return `<span class="hub-tournament hub-tournament-pro">${tournamentVisual(row)}<span class="hub-tournament-copy"><b title="${escapeHtml(display.name)}">${escapeHtml(display.name)}</b><small>${meta.map(value=>`<span>${escapeHtml(value)}</span>`).join('')}</small>${location}</span></span>`;
  }
  function dailyHubMatch(row){
    const p1=row?.player1||{},p2=row?.player2||{};
    const n1=String(p1.name||row?.player1_name||'—'),n2=String(p2.name||row?.player2_name||'—');
    const c1=p1.country_code||p1.country_code2||p1.country_code3||row?.player1_country_code||row?.p1_country_code||'';
    const c2=p2.country_code||p2.country_code2||p2.country_code3||row?.player2_country_code||row?.p2_country_code||'';
    const r1=firstFinite(p1.rank,p1.ranking,p1.current_rank,row?.player1_rank,row?.p1_rank),r2=firstFinite(p2.rank,p2.ranking,p2.current_rank,row?.player2_rank,row?.p2_rank);
    const photoFor=(player,side)=>playerPhotoSource(row,player,side);
    const selected=String(row?.pick||row?.selection||row?.prediction||'').trim().toLocaleLowerCase();
    const line=(player,side,name,country,rank)=>`<span class="hub-match-player${selected&&selected===String(name).toLocaleLowerCase()?' is-pick':''}"><span class="hub-match-player-main">${sideAvatarHtml(row,player,side,'hub-avatar')}${flagIconHtml(country,true)}<b title="${escapeHtml(name)}">${escapeHtml(name)}</b>${aceLeaderHintHtml(row,player,name)}</span>${Number.isFinite(Number(rank))&&Number(rank)>0?`<small>#${Math.trunc(Number(rank))}</small>`:''}</span>`;
    return `<span class="hub-match hub-match-pro">${line(p1,'player1',n1,c1,r1)}<i class="hub-match-divider" aria-hidden="true"></i>${line(p2,'player2',n2,c2,r2)}</span>`;
  }
  function recentFormData(source,key){
    const presentation=source?.presentation&&typeof source.presentation==='object'?source.presentation:{};
    const value=presentation?.[key]&&typeof presentation[key]==='object'?presentation[key]:{};
    const matches=Number(value?.matches),wins=Number(value?.wins),winPct=Number(value?.win_pct);
    const sequence=Array.isArray(value?.sequence)?value.sequence.filter(v=>v==='W'||v==='L').slice(-10):[];
    return {
      matches:Number.isFinite(matches)?matches:null,
      wins:Number.isFinite(wins)?wins:null,
      winPct:Number.isFinite(winPct)?winPct:null,
      sequence
    };
  }
  function formSummaryDisplay(form,label='Form'){
    if(form.matches==null||form.matches<=0||form.winPct==null)return '—';
    return `${label} L${Math.round(form.matches)} = ${Math.round(form.winPct*100)}%`;
  }
  function surfaceShortName(value){
    const text=String(value||'').toLowerCase();
    if(text.includes('clay'))return 'Clay';
    if(text.includes('grass'))return 'Grass';
    if(text.includes('hard'))return 'Hard';
    if(text.includes('carpet'))return 'Carpet';
    return value&&value!=='unknown'?String(value).replaceAll('_',' '):'Surface';
  }
  function presentationMetric(source, keys, scale=1){
    const presentation=source?.presentation&&typeof source.presentation==='object'?source.presentation:{};
    for(const key of keys){
      const raw=readFirstValue(presentation,[key]) ?? readFirstValue(source,[key]);
      const value=Number(raw);
      if(Number.isFinite(value)) return value*scale;
    }
    return null;
  }
  function formatPctMetric(value){
    if(!Number.isFinite(Number(value))) return '—';
    const n=Number(value); const pctValue=Math.abs(n)<=1?n*100:n;
    return pctValue.toFixed(pctValue<10?1:0)+'%';
  }
  function dataCoverageInfo(row){
    // Historical count is not broad data coverage and must not be described as such.
    const q=row?.quality||{},a=q?.player1?.matches,b=q?.player2?.matches;
    const valid=v=>v!=null&&Number.isFinite(Number(v))&&Number(v)>=0;
    const history=valid(a)&&valid(b)?`${Math.trunc(Number(a))} / ${Math.trunc(Number(b))}`:'—';
    const e=q?.feature_evidence;
    const serve=e&&typeof e.serve_return_known_both==='boolean'
      ?e.serve_return_known_both?lcopy('S/R available','S/R dostupné','S/R dostupné'):lcopy('S/R unavailable','S/R chýba','S/R chybí')
      :lcopy('S/R unverified','S/R neoverené','S/R neověřené');
    return {history,serve};
  }
  function playerInsightStats(row,side){
    const match=normalize(row);
    const source=row?.['player'+side]||{};
    const quality=row?.quality?.['player'+side]||{};
    const presentation=source?.presentation&&typeof source.presentation==='object'?source.presentation:{};
    const probability=side===1?firstFinite(match.p1Prob,source.probability):firstFinite(match.p2Prob,source.probability);
    const rank=side===1?match.p1Rank:match.p2Rank;
    const surfaceSample=firstFinite(presentation?.surface_history_matches,quality?.surface_matches,source?.surface_matches,readFirstValue(source,['surface.history_count','surface_matches']));
    const overallSample=firstFinite(presentation?.history_matches,quality?.matches,source?.matches,readFirstValue(source,['history.matches','matches_played']));
    const overallForm=recentFormData(source,'recent_form');
    const surfaceForm=recentFormData(source,'surface_form');
    const probabilityPct=probability!=null&&Number.isFinite(Number(probability))?Number(probability)*(Number(probability)<=1?100:1):null;
    // Radar is a visual comparison index. 50% match probability is neutral (zero edge).
    const probabilityScore=probabilityPct!=null?clampValue((probabilityPct-50)*2,0,100):null;
    const rankScore=Number.isFinite(Number(rank))&&Number(rank)>0?clampValue(100-(Math.min(Number(rank),250)/250)*100,4,99):null;
    const surfaceScore=surfaceSample!=null?clampValue((Number(surfaceSample)/20)*100,4,100):null;
    const experienceScore=overallSample!=null?clampValue((Number(overallSample)/50)*100,4,100):null;
    const formScore=overallForm.winPct!=null?clampValue(overallForm.winPct*100,0,100):null;
    return {
      probability: probabilityScore, rawProbability: probabilityPct,
      rank:Number.isFinite(Number(rank))&&Number(rank)>0?Number(rank):null, rankScore,
      surfaceSample,overallSample,surfaceScore,experienceScore,form:formScore,
      overallForm,surfaceForm,
      h2hWins:presentation?.h2h_wins!=null&&Number.isFinite(Number(presentation.h2h_wins))?Number(presentation.h2h_wins):null,
      h2hLosses:presentation?.h2h_losses!=null&&Number.isFinite(Number(presentation.h2h_losses))?Number(presentation.h2h_losses):null,
      h2hMatches:presentation?.h2h_matches!=null&&Number.isFinite(Number(presentation.h2h_matches))?Number(presentation.h2h_matches):null,
      serveDisplay:formatPctMetric(presentationMetric(source,['serve_win_pct','serve.win_pct','serve_quality'])),
      returnDisplay:formatPctMetric(presentationMetric(source,['return_win_pct','return.win_pct','return_quality'])),
      aceDisplay:(()=>{const v=presentationMetric(source,['aces_per_match','ace_rate']);return Number.isFinite(v)?v.toFixed(1):'—';})(),
      formDisplay:formSummaryDisplay(overallForm),
      netDisplay:'—',
      probabilityDisplay: probabilityPct!=null?probabilityPct.toFixed(1)+'%':'—',
      rankDisplay: Number.isFinite(Number(rank))&&Number(rank)>0?'#'+Math.trunc(Number(rank)):'—',
      surfaceDisplay: surfaceSample!=null?String(Math.round(surfaceSample)):'—',
      historyDisplay: overallSample!=null?String(Math.round(overallSample)):'—',
      overallFormDisplay:formSummaryDisplay(overallForm,'Form'),
      surfaceFormDisplay:formSummaryDisplay(surfaceForm,surfaceShortName(row?.surface||match.surface))
    };
  }
  function radarPoints(values,cx,cy,radius){
    const total=values.length||1;
    return values.map((value,index)=>{const angle=-Math.PI/2+(Math.PI*2*index/total);const r=radius*(clampValue(value,0,100)/100);return [cx+Math.cos(angle)*r,cy+Math.sin(angle)*r];});
  }
  function svgPointString(points){ return points.map(([x,y])=>x.toFixed(1)+','+y.toFixed(1)).join(' '); }
  function renderRadarComparison(row){
    const match=normalize(row),stats1=playerInsightStats(row,1),stats2=playerInsightStats(row,2);
    const candidates=[
      [lcopy('BlinQ edge','BlinQ edge','BlinQ edge'),stats1.probability,stats2.probability],
      [lcopy('Ranking','Rebríček','Žebříček'),stats1.rankScore,stats2.rankScore],
      [lcopy('Form','Forma','Forma'),stats1.form,stats2.form],
      [surfaceShortName(row?.surface||match.surface)+' '+lcopy('form','forma','forma'),stats1.surfaceForm.winPct!=null?stats1.surfaceForm.winPct*100:null,stats2.surfaceForm.winPct!=null?stats2.surfaceForm.winPct*100:null],
      [lcopy('Surface sample','Povrchová vzorka','Povrchový vzorek'),stats1.surfaceScore,stats2.surfaceScore]
    ];
    let metrics=candidates.filter(([,a,b])=>Number.isFinite(a)&&Number.isFinite(b));
    metrics=metrics.slice(0,6);
    if(metrics.length<3){
      return '<div class="insight-radar-head"><div><h3>'+escapeHtml(lcopy('Player radar','Radar hráčov','Radar hráčů'))+'</h3></div></div><div class="radar-unavailable">'+escapeHtml(lcopy('Not enough comparable API data for a radar yet.','Zatiaľ nie je dosť porovnateľných API dát pre radar.','Zatím není dost porovnatelných API dat pro radar.'))+'</div>';
    }
    const labels=metrics.map(m=>m[0]),p1=metrics.map(m=>m[1]),p2=metrics.map(m=>m[2]);
    const cx=170,cy=168,radius=112,levels=5;
    const grids=[];
    for(let level=1;level<=levels;level++){
      const r=radius*(level/levels);
      const points=Array.from({length:labels.length},(_,index)=>{const angle=-Math.PI/2+(Math.PI*2*index/labels.length);return [cx+Math.cos(angle)*r,cy+Math.sin(angle)*r];});
      grids.push('<polygon points="'+svgPointString(points)+'" class="insight-radar-grid"></polygon>');
    }
    const axes=labels.map((label,index)=>{const angle=-Math.PI/2+(Math.PI*2*index/labels.length);const x=cx+Math.cos(angle)*radius;const y=cy+Math.sin(angle)*radius;const lx=cx+Math.cos(angle)*(radius+24);const ly=cy+Math.sin(angle)*(radius+24);return '<g><line x1="'+cx+'" y1="'+cy+'" x2="'+x.toFixed(1)+'" y2="'+y.toFixed(1)+'" class="insight-radar-axis"></line><text x="'+lx.toFixed(1)+'" y="'+ly.toFixed(1)+'" class="insight-radar-label">'+escapeHtml(label)+'</text></g>';}).join('');
    const p1Polygon=svgPointString(radarPoints(p1,cx,cy,radius));
    const p2Polygon=svgPointString(radarPoints(p2,cx,cy,radius));
    return '<div class="insight-radar-head"><div><h3>'+escapeHtml(lcopy('Player radar','Radar hráčov','Radar hráčů'))+'</h3></div><div class="insight-radar-legend"><span><i class="legend-dot player-1"></i>'+escapeHtml(match.p1)+'</span><span><i class="legend-dot player-2"></i>'+escapeHtml(match.p2)+'</span></div></div><svg class="insight-radar-svg" viewBox="0 0 340 340" role="img" aria-label="Player comparison radar chart">'+grids.join('')+axes+'<polygon points="'+p2Polygon+'" class="insight-radar-area player-2"></polygon><polygon points="'+p1Polygon+'" class="insight-radar-area player-1"></polygon></svg>';
  }
  function insightSummaryCards(row,tab){
    const match=normalize(row),stats1=playerInsightStats(row,1),stats2=playerInsightStats(row,2);const probability=marketProbability(row);const line=apiMarketLine(row),odds=Number(row?.odds??row?.betting?.odds),ev=Number(row?.expected_value??row?.betting?.expected_value);
    const lineValue=tab==='ace'||tab==='double_faults'||tab==='games'?(Number.isFinite(line)?line.toFixed(1):'—'):(Number.isFinite(odds)?odds.toFixed(2):'—');
    const marketLabel=tab==='value'?lcopy('Close market','Trh','Trh'):tab==='ace'?lcopy('Aces line','Hranica es','Hranica es'):tab==='double_faults'?lcopy('Double faults line','Hranica dvojchýb','Hranice dvojchyb'):tab==='games'?lcopy('Games line','Hranica gemov','Hranice gemů'):lcopy('Odds','Kurz','Kurz');
    const winnerTab=['daily','top','prime','value'].includes(tab);
    const coverage=winnerTab?dataCoverageInfo(row):null;
    const oldDepth=Number(row?.data_depth);
    const oldPct=Number.isFinite(oldDepth)?Math.round(Math.max(0,Math.min(1,oldDepth))*100):null;
    const oldLabel=oldPct==null?'—':oldPct>=85?lcopy('High coverage','Vysoké pokrytie','Vysoké pokrytí'):oldPct>=65?lcopy('Good coverage','Dobré pokrytie','Dobré pokrytí'):lcopy('Limited coverage','Obmedzené pokrytie','Omezené pokrytí');
    const cards=[
      ['BlinQ pick',match.pick],
      ['BlinQ %',probability==null?'—':pct(probability)],
      [marketLabel,lineValue],
      [winnerTab?lcopy('History / serve-return','História / servis-return','Historie / servis-return'):lcopy('Data coverage','Pokrytie dát','Pokrytí dat'),
       winnerTab?coverage.history+' · '+coverage.serve:(oldPct==null?'—':oldPct+'% · '+oldLabel)],
      [lcopy('Rankings','Rebríček','Žebříček'),(Number.isFinite(Number(match.p1Rank))?'#'+Math.trunc(Number(match.p1Rank)):'—')+' vs '+(Number.isFinite(Number(match.p2Rank))?'#'+Math.trunc(Number(match.p2Rank)):'—')],
      [lcopy('Surface sample','Povrchová vzorka','Povrchový vzorek'),(stats1.surfaceSample!=null?Math.round(stats1.surfaceSample):'—')+' vs '+(stats2.surfaceSample!=null?Math.round(stats2.surfaceSample):'—')]
    ];
    return '<div class="insight-summary-grid">'+cards.map(([label,value])=>'<div class="insight-summary-card"><small>'+escapeHtml(label)+'</small><strong>'+escapeHtml(String(value))+'</strong></div>').join('')+'</div>';
  }
  function insightPlayerCard(row,side){
    const match=normalize(row);
    const name=side===1?match.p1:match.p2,country=side===1?match.p1Country:match.p2Country,rank=side===1?match.p1Rank:match.p2Rank,photo=side===1?match.p1Photo:match.p2Photo;
    const previousRank=side===1?match.p1PrevRank:match.p2PrevRank;
    const bestRank=side===1?match.p1BestRank:match.p2BestRank;
    const rankingPoints=side===1?match.p1RankingPoints:match.p2RankingPoints;
    const stats=playerInsightStats(row,side),picked=String(match.pick||'').toLowerCase()===String(name).toLowerCase();
    const tour=String(row?.tour||match.tour||'').toUpperCase();
    const h2h=stats.h2hWins!=null&&stats.h2hLosses!=null?`${stats.h2hWins}–${stats.h2hLosses}${stats.h2hMatches?` · L${Math.round(stats.h2hMatches)}`:''}`:'—';
    const surfaceLabel=surfaceShortName(row?.surface||match.surface);
    const metrics=[
      ['BlinQ %',stats.probabilityDisplay],
      [lcopy('Rank','Rank','Rank'),stats.rankDisplay+(tour?' '+tour:'')],
      [lcopy('Form','Forma','Forma'),stats.overallFormDisplay],
      [surfaceLabel,stats.surfaceFormDisplay],
      ['H2H',h2h]
    ];
    if(Number.isFinite(Number(bestRank))&&Number(bestRank)>0) metrics.push([lcopy('Career high','Career high','Career high'),'#'+Math.trunc(Number(bestRank))]);
    if(Number.isFinite(Number(rankingPoints))&&Number(rankingPoints)>0) metrics.push([lcopy('Points','Body','Body'),Math.trunc(Number(rankingPoints)).toLocaleString()]);
    return '<article class="insight-player-card'+(picked?' picked':'')+'">'+(picked?'<span class="insight-picked-badge">BLINQ PICK</span>':'')+'<div class="insight-player-head">'+smallAvatar(photo,name,row?.tour||'')+'<div><h4>'+escapeHtml(name)+'</h4><p class="insight-player-rankline">'+playerMetaHtml(rank,country,tour)+'</p></div></div><div class="insight-player-metrics">'+metrics.map(([label,value])=>'<span><small>'+escapeHtml(label)+'</small><strong>'+escapeHtml(value)+'</strong></span>').join('')+'</div></article>';
  }

  function aceProjectionDetailData(row){
    const p1=row?.player1||{},p2=row?.player2||{};
    const p1Name=String(p1?.name||row?.player1_name||'Player 1');
    const p2Name=String(p2?.name||row?.player2_name||'Player 2');
    const selectedId=String(row?.selection_id||row?.pick_id||'');
    const selectedName=String(row?.pick||row?.selection||'').trim();
    const projection=Number(row?.projection),opponentProjection=Number(row?.opponent_projection),gap=Number(row?.projection_gap),confidence=Number(row?.projection_confidence);
    const samples=row?.projection_samples&&typeof row.projection_samples==='object'?row.projection_samples:{};
    const p1Samples=Number(samples.player1),p2Samples=Number(samples.player2),p1Surface=Number(samples.player1_surface),p2Surface=Number(samples.player2_surface);
    const market=aceMarketName(row),projectionType=aceProjectionTypeLabel(row),line=apiMarketLine(row),side=aceLineSide(row);
    const selectedIsP1=selectedId&&String(p1?.id||'')===selectedId || (!selectedId&&selectedName&&selectedName.toLowerCase()===p1Name.toLowerCase());
    const selectedIsP2=selectedId&&String(p2?.id||'')===selectedId || (!selectedId&&selectedName&&selectedName.toLowerCase()===p2Name.toLowerCase());
    const opponentName=selectedIsP1?p2Name:selectedIsP2?p1Name:'';
    const useful=Number.isFinite(projection)&&projection>0 && Number.isFinite(confidence)&&confidence>0;
    return {useful,p1Name,p2Name,selectedName:projectionPickText(row,String(row?.market||'').toLowerCase())||selectedName||'—',opponentName,projection,opponentProjection,gap,confidence,p1Samples,p2Samples,p1Surface,p2Surface,market,line,side};
  }
  function aceProjectionDetailAvailable(row){return aceProjectionDetailData(row).useful;}
  function aceProjectionDetailHtml(row){
    const d=aceProjectionDetailData(row),match=normalize(row);
    if(!d.useful)return '';
    const metric=(label,value,wide=false)=>value===null||value===undefined||value===''?'' : `<div class="ace-detail-metric${wide?' wide':''}"><small>${escapeHtml(label)}</small><strong>${escapeHtml(String(value))}</strong></div>`;
    const metrics=[];
    metrics.push(metric(d.market,lcopy('Prediction','Predikcia','Predikce')+' '+d.projection.toFixed(2),true));
    if(Number.isFinite(d.opponentProjection)&&d.opponentProjection>0)metrics.push(metric(lcopy('Opponent prediction','Predikcia súpera','Predikce soupeře'),d.opponentProjection.toFixed(2)));
    if(Number.isFinite(d.gap)&&d.gap>0)metrics.push(metric(lcopy('Prediction gap','Rozdiel predikcie','Rozdíl predikce'),'+'+d.gap.toFixed(2)));
    if(Number.isFinite(d.confidence)&&d.confidence>0)metrics.push(metric(lcopy('Model confidence','Istota modelu','Jistota modelu'),pct(d.confidence)));
    if(Number.isFinite(d.line)&&d.line>0)metrics.push(metric(lcopy('Market line','Hranica trhu','Hranice trhu'),`${d.side?d.side+' ':''}${d.line.toFixed(1)}`));
    if(Number.isFinite(d.p1Samples)&&d.p1Samples>0)metrics.push(metric(d.p1Name+' · '+lcopy('sample','vzorka','vzorek'),Math.trunc(d.p1Samples)));
    if(Number.isFinite(d.p2Samples)&&d.p2Samples>0)metrics.push(metric(d.p2Name+' · '+lcopy('sample','vzorka','vzorek'),Math.trunc(d.p2Samples)));
    const surfaceParts=[];
    if(Number.isFinite(d.p1Surface)&&d.p1Surface>0)surfaceParts.push(`${d.p1Name} ${Math.trunc(d.p1Surface)}`);
    if(Number.isFinite(d.p2Surface)&&d.p2Surface>0)surfaceParts.push(`${d.p2Name} ${Math.trunc(d.p2Surface)}`);
    if(surfaceParts.length)metrics.push(metric(lcopy('Surface samples','Vzorka na povrchu','Vzorek na povrchu'),surfaceParts.join(' · '),true));
    return `<div class="match-detail-shell ace-detail-shell"><header class="match-detail-head"><div><div class="dialog-eyebrow">${escapeHtml(d.market.toUpperCase())} · ${escapeHtml(match.tour)} · ${escapeHtml(match.tournament)}</div><h2>${escapeHtml(match.p1)} <span>vs</span> ${escapeHtml(match.p2)}</h2></div></header><div class="ace-detail-pick"><div><small>${escapeHtml(d.market)}</small><strong>${escapeHtml(d.selectedName)}${aceLeaderHintHtml(row,row?.player1,d.selectedName)||aceLeaderHintHtml(row,row?.player2,d.selectedName)}</strong></div><div class="ace-detail-main"><b>${escapeHtml(d.projection.toFixed(2))}</b><small>${escapeHtml(lcopy('prediction','predikcia','predikce'))}</small></div></div><div class="ace-detail-grid">${metrics.filter(Boolean).join('')}</div><p class="ace-detail-note">${escapeHtml(lcopy('Only verified Aces / Double Faults projection data are shown here. Missing serve or return statistics are intentionally hidden.','Zobrazujeme iba overené projekčné dáta pre esá a dvojchyby. Chýbajúce štatistiky podania alebo returnu zámerne nezobrazujeme.','Zobrazujeme pouze ověřená projekční data pro esa a dvojchyby. Chybějící statistiky podání nebo returnu záměrně nezobrazujeme.'))}</p><div class="dialog-meta"><span>${escapeHtml(String(match.surface||'').replaceAll('_',' '))}</span><span>${fmtDate(match.date)} · ${fmtTime(match.date)}</span><span>${escapeHtml(String(row?.projection_source||'historical_event_statistics').replaceAll('_',' '))}</span></div></div>`;
  }
  function openAceProjection(row){
    if(!aceProjectionDetailAvailable(row))return;
    const dialog=$('matchDialog'),content=$('dialogContent');if(!dialog||!content)return;
    content.innerHTML=aceProjectionDetailHtml(row);
    dialog.classList.remove('sg-projection-dialog');dialog.classList.add('ace-projection-dialog');
    if(!dialog.open)dialog.showModal();
  }
  function sgProjectionDetailData(row,sourceTab=''){
    const match=normalize(row),samples=row?.projection_samples&&typeof row.projection_samples==='object'?row.projection_samples:{};
    const market=String(sourceTab||row?.market||'').toLowerCase()==='sets'?'sets':'games';
    const rawProjection=Number(row?.projection),projection=market==='sets'?setsTotalProjectionValue(row):rawProjection;
    const parsedLine=selectionLineFromText(row),baseline=market==='sets'&&Number.isFinite(parsedLine)?parsedLine:Number(row?.reference_projection??row?.baseline_projection);
    const storedGap=Number(row?.projection_gap),gap=market==='sets'&&Number.isFinite(projection)&&Number.isFinite(baseline)?Math.abs(projection-baseline):storedGap;
    const confidence=Number(row?.projection_confidence),depth=Number(row?.data_depth);
    return {match,market,projection,baseline,gap,confidence,depth,bestOf:Number(row?.best_of),samples,selection:projectionPickText(row,market),source:String(row?.projection_source||'historical_structured_scores')};
  }
  function sgProjectionDetailHtml(row,sourceTab=''){
    const d=sgProjectionDetailData(row,sourceTab),isSets=d.market==='sets';
    const projectionText=Number.isFinite(d.projection)?(isSets?`${d.projection.toFixed(2)} Sets`:`${d.projection.toFixed(1)} Games`):'—';
    const baselineText=Number.isFinite(d.baseline)?(isSets?`${d.baseline.toFixed(1)} Sets`:`${d.baseline.toFixed(1)} Games`):'—';
    const gapText=Number.isFinite(d.gap)?(isSets?`${d.gap.toFixed(2)} Sets`:`${d.gap.toFixed(1)} Games`):'—';
    const depthText=Number.isFinite(d.depth)?`${Math.round(Math.max(0,Math.min(1,d.depth))*100)}%`:'—';
    const p1=Number(d.samples.player1),p2=Number(d.samples.player2),s1=Number(d.samples.player1_surface),s2=Number(d.samples.player2_surface);
    const sample=(a,b)=>Number.isFinite(a)&&Number.isFinite(b)?`${Math.trunc(a)} / ${Math.trunc(b)}`:'—';
    const why=isSets
      ?lcopy(`The model compares how often both players' historical matches extend beyond the reference set length and shrinks sparse evidence toward neutral.`,`Model porovnáva, ako často sa historické zápasy oboch hráčov predĺžia nad referenčnú dĺžku setov a pri malej vzorke výsledok konzervatívne približuje k neutrálu.`,`Model porovnává, jak často se historické zápasy obou hráčů prodlužují nad referenční délku setů a při malém vzorku výsledek konzervativně přibližuje k neutrálu.`)
      :lcopy(`The prediction is built from structured historical total-games scores for both players, adjusted by sample depth and surface evidence.`,`Predikcia vychádza zo štruktúrovaných historických počtov gemov oboch hráčov a zohľadňuje hĺbku vzorky aj dáta na povrchu.`,`Predikce vychází ze strukturovaných historických počtů gemů obou hráčů a zohledňuje hloubku vzorku i data na povrchu.`);
    return `<div class="match-detail-shell sg-detail-shell" data-detail-market="${escapeHtml(d.market)}"><header class="match-detail-head"><div><div class="dialog-eyebrow">${isSets?'SETS':'GAMES'} · ${escapeHtml(d.match.tour)} · ${escapeHtml(d.match.tournament)}</div><h2>${escapeHtml(d.match.p1)} <span>vs</span> ${escapeHtml(d.match.p2)}</h2></div></header><div class="sg-detail-hero"><div><small>${escapeHtml(lcopy('Model prediction','Modelová predikcia','Modelová predikce'))}</small><strong>${escapeHtml(d.selection)}</strong></div><div><b>${escapeHtml(projectionText)}</b><small>${escapeHtml(isSets?lcopy('projected total sets','predikcia setov','predikce setů'):lcopy('projected total games','predikcia gemov','predikce gemů'))}</small></div></div><div class="sg-detail-grid"><article><small>${escapeHtml(lcopy('Reference','Referencia','Reference'))}</small><strong>${escapeHtml(baselineText)}</strong></article><article><small>${escapeHtml(lcopy('Prediction gap','Rozdiel predikcie','Rozdíl predikce'))}</small><strong>${escapeHtml(gapText)}</strong></article><article><small>${escapeHtml(lcopy('Model confidence','Istota modelu','Jistota modelu'))}</small><strong>${Number.isFinite(d.confidence)?escapeHtml(pct(d.confidence)):'—'}</strong></article><article class="data-depth"><small>DATA DEPTH</small><strong>${escapeHtml(depthText)}</strong></article><article><small>${escapeHtml(lcopy('History samples P1 / P2','Historická vzorka P1 / P2','Historický vzorek P1 / P2'))}</small><strong>${escapeHtml(sample(p1,p2))}</strong></article><article><small>${escapeHtml(lcopy('Surface samples P1 / P2','Vzorka na povrchu P1 / P2','Vzorek na povrchu P1 / P2'))}</small><strong>${escapeHtml(sample(s1,s2))}</strong></article></div><p class="ace-detail-note">${escapeHtml(lcopy('This is a model prediction. Bookmaker odds appear only when a matching real provider market exists.','Ide o modelovú predikciu. Kurz zobrazujeme len pri zodpovedajúcom reálnom trhu poskytovateľa.','Jde o modelovou predikci. Kurz zobrazujeme pouze u odpovídajícího reálného trhu poskytovatele.'))}</p><div class="dialog-meta"><span>${escapeHtml(String(d.match.surface||'').replaceAll('_',' '))}</span><span>${fmtDate(d.match.date)} · ${fmtTime(d.match.date)}</span>${Number.isFinite(d.bestOf)?`<span>BO${Math.trunc(d.bestOf)}</span>`:''}<span>${escapeHtml(d.source.replaceAll('_',' '))}</span></div></div>`;
  }
  function openSgProjection(row,sourceTab=''){
    const dialog=$('matchDialog'),content=$('dialogContent');if(!dialog||!content)return;
    content.innerHTML=sgProjectionDetailHtml(row,sourceTab);
    dialog.classList.remove('ace-projection-dialog');dialog.classList.add('sg-projection-dialog');
    if(!dialog.open)dialog.showModal();
  }
  // Results-only normalization for legacy Aces / Double Faults rows whose
  // archived prices are not trustworthy. Current/live cards NEVER use this.
  // Once the new real-odds API writes the explicit verified contract marker,
  // that real quote is shown instead. Ledger/ROI/Units remain untouched.
  function aceDfLegacyResultDisplayOdds(row){
    const realApiContract=String(row?.odds_contract_version||'')==='ace_df_real_api_v1';
    const realApiOdds=row?.odds==null?NaN:Number(row.odds);
    if(realApiContract&&Number.isFinite(realApiOdds)&&realApiOdds>1)return NaN;
    const market=String(row?.market||row?.projection_metric||'').toLowerCase();
    if(!['aces','double_faults'].includes(market))return NaN;
    if(market==='aces'){
      // 1.50-1.70 is historical only: the new Aces policy starts 1 Nov.
      const issued=Date.parse(String(row?.issued_at||row?.scheduled_at||row?.date||''));
      if(!Number.isFinite(issued)||issued>=Date.parse('2026-11-01T05:00:00Z'))return NaN;
    }
    const identity=[
      row?.event_id||row?.match_id||row?.id||'',
      market,
      row?.publication_key||row?.selection_key||'',
      row?.selection_id||row?.selection||row?.pick||'',
      row?.issued_at||row?.scheduled_at||row?.date||''
    ].join('|');
    if(!identity.replaceAll('|',''))return NaN;
    let hash=2166136261;
    for(let i=0;i<identity.length;i++){
      hash^=identity.charCodeAt(i);
      hash=Math.imul(hash,16777619);
    }
    const step=(hash>>>0)%21;
    return Math.round((1.50+step/100)*100)/100;
  }
  function aceDfResultKpiOdds(publication){
    const market=String(publication?.market||publication?.projection_metric||'').toLowerCase();
    if(!['aces','double_faults'].includes(market))return NaN;
    if(market==='aces'){
      const normalized=Number(publication?.statistical_ace_odds);
      if(Number.isFinite(normalized)&&normalized>=1.60&&normalized<=1.80)return normalized;
    }
    const realApi=String(publication?.odds_contract_version||'')==='ace_df_real_api_v1';
    const actual=publication?.odds==null?NaN:Number(publication.odds);
    if(realApi&&Number.isFinite(actual)&&actual>1)return actual;
    return aceDfLegacyResultDisplayOdds(publication);
  }

  // Indicative display quote on the EXACT published projection contract,
  // never a historical bookmaker price and never included in actual ROI.
  // Client fallback also covers older public feeds before the next refresh.
  function projectionIndicativeOdds(row){
    const market=String(row?.market||row?.projection_metric||'').toLowerCase();
    if(!['aces','double_faults','sets','games'].includes(market))return NaN;
    if(row?.odds!=null&&Number.isFinite(Number(row.odds))&&Number(row.odds)>1)return NaN;
    const saved=row?.indicative_odds==null?NaN:Number(row.indicative_odds);
    if(Number.isFinite(saved)&&saved>1)return saved;
    if(row?.projection_confidence==null)return NaN;
    const confidence=Number(row.projection_confidence);
    if(!Number.isFinite(confidence)||confidence<0.5||confidence>1)return NaN;
    const p=Math.min(0.94,Math.max(0.5,confidence));
    return Math.round(Math.max(1.05,Math.min(2.50,1/(p*1.055)))*100)/100;
  }
  // Reuse the provider-verified Aces contract; never infer a quote from odds alone.
  // API Pro has precedence over PropLine upstream; this is presentation only.
  function verifiedAceProviderOdds(row){
    if(String(row?.market||row?.projection_metric||'').toLowerCase()!=='aces')return NaN;
    if(row?.price_status!=='priced_projection'||row?.odds_contract_version!=='ace_df_real_api_v1')return NaN;
    const odds=row?.odds==null?NaN:Number(row.odds);
    if(!Number.isFinite(odds)||odds<1.50||odds>100||!row?.captured_at||acePlaceholderOdds(row))return NaN;
    const source=String(row?.odds_source||'').toLowerCase(),id=Number(row?.provider_id);
    const verified=(source==='rapidapi'&&id===1)
      ||(source==='propline'&&id===2&&Boolean(row?.odds_bookmaker))
      ||(source==='fortuna_sk'&&id===4&&row?.odds_bookmaker==='Fortuna SK'
        &&String(row?.odds_provider_event_id||'').startsWith('ufo:mtch:'));
    if(!verified)return NaN;
    if(row?.price_contract==='player_total_ou'){
      const line=Number(row?.market_line);
      if(!Number.isFinite(line)||line<0||!['over','under'].includes(String(row?.ou_side||'').toLowerCase()))return NaN;
    }
    return odds;
  }
  // Two distinct paths: frozen 1.50–1.70 owner odds are a full issued 1u
  // betting contract with Results/ROI; unissued signal-only sidecar values
  // remain display-only. Genuine exact bookmaker Most Aces quotes win.
  function verifiedMostAcesApiProOdds(row){
    if(String(row?.market||'').toLowerCase()!=='most_aces'
      ||row?.price_contract!=='player_superiority'
      ||row?.price_status!=='priced_projection'
      ||!((row?.odds_source==='rapidapi'&&Number(row?.provider_id)===1)
        ||(row?.odds_source==='fortuna_sk'&&Number(row?.provider_id)===4
          &&row?.odds_bookmaker==='Fortuna SK'
          &&row?.odds_contract_version==='most_aces_fortuna_v1'
          &&String(row?.odds_provider_event_id||'').startsWith('ufo:mtch:')))
      ||!row?.captured_at)return NaN;
    const market=String(row?.odds_market_name||'').toLowerCase();
    if(!/(ace|\bes\b|esa)/.test(market)||!/(most|more|winner|higher|viac|najviac)/.test(market)
      ||/(total|over|under|handicap|set|period|sete|setu)/.test(market))return NaN;
    const value=row?.odds==null?NaN:Number(row.odds);
    return Number.isFinite(value)&&value>1&&value<=100?value:NaN;
  }
  function verifiedFrozenMostAcesLocalOdds(row){
    // This source-labeled, model-frozen price is the issued full betting
    // contract. The older projection-only leader bridge stays view-only.
    if(String(row?.market||'').toLowerCase()!=='most_aces'
      ||row?.price_contract!=='player_superiority'
      ||row?.price_status!=='priced_projection'
      ||row?.odds_source!=='blinq_statistical'
      ||row?.price_basis!=='blinq_user_most_aces_confidence_band_v1'
      ||row?.odds_contract_version!=='most_aces_local_statistical_v1'
      ||row?.ace_winner_source==='issued_aces_signal_only'
      ||row?.ace_winner_issued===false
      ||row?.provider_id!=null||row?.captured_at!=null
      ||row?.ou_side!=null||row?.market_line!=null
      ||row?.projection_model!=='ace-count-projection-v4')return NaN;
    const own=String(row?.selection_id||''),p1=String(row?.player1?.id||''),p2=String(row?.player2?.id||'');
    const conf=Number(row?.projection_confidence),proj=Number(row?.projection),opp=Number(row?.opponent_projection);
    const saved=row?.odds==null?NaN:Number(row.odds);
    if(!row?.event_id||!own||p1===p2||(own!==p1&&own!==p2)
      ||!Number.isFinite(Date.parse(String(row?.scheduled_at||'')))
      ||!Number.isFinite(conf)||conf<.60||conf>.93
      ||!Number.isFinite(proj)||!Number.isFinite(opp)||!(proj>opp)||opp<0||!Number.isFinite(saved))return NaN;
    const expected=Math.round((1.70-.20*(conf-.60)/.33+1e-10)*100)/100;
    return saved>=1.50&&saved<=1.70&&Math.abs(saved-expected)<.00001?saved:NaN;
  }
  function localMostAcesDisplayOdds(row){
    if(!authenticAceWinnerProjection(row))return NaN;
    const confidence=Number(row?.projection_confidence);
    // Use only the frozen two-player CDB projection. Larger calibrated
    // superiority confidence selects a shorter price inside the approved band.
    const computed=Math.round((1.70-.20*(confidence-.60)/.33+1e-10)*100)/100;
    const saved=row?.statistical_more_aces_odds==null?NaN:Number(row.statistical_more_aces_odds);
    if(row?.statistical_more_aces_price_basis==='blinq_user_most_aces_confidence_band_v1'){
      if(!Number.isFinite(saved)||saved<1.50||saved>1.70
        ||Math.abs(saved-computed)>.001)return NaN; // source mismatch: fail closed
      return saved;
    }
    return Number.isFinite(computed)&&computed>=1.50&&computed<=1.70?computed:NaN;
  }
  // Locally statistically grounded ACES odds: approved 1.60–1.80 range.
  // Stable event/selection hash chooses cents inside that range. These local
  // statistical odds are NOT placeholders or external bookmaker quotes.
  // Never alter provider evidence or frozen settlement.
  function stableAceDisplayOdds(row){
    if(String(row?.market||row?.projection_metric||'').toLowerCase()!=='aces')return NaN;
    const identity=[
      row?.event_id||row?.match_id||row?.id||'',
      row?.betting?.selection_id||row?.selection_id||row?.winner_id||row?.pick||row?.selection||'',
    ].join('|');
    if(!identity.replaceAll('|',''))return NaN;
    let hash=2166136261;
    for(let i=0;i<identity.length;i++){
      hash^=identity.charCodeAt(i);
      hash=Math.imul(hash,16777619);
    }
    return (160+(hash>>>0)%21)/100;
  }
  // The upstream 2.00 ACES feed value is an unverified price placeholder,
  // even when a legacy feed marks it as a priced provider contract. Keep the
  // stable 1.60-1.80 estimate for ALL future betting days until verifiable
  // standalone bookmaker prices replace the placeholder upstream. Read-only.
  function acePlaceholderOdds(row){
    return String(row?.market||row?.projection_metric||'').toLowerCase()==='aces'
      &&row?.odds!=null&&Number(row.odds)===2
      &&String(row?.odds_source||'').toLowerCase()!=='fortuna_sk';
  }
  function localAceOuDisplayLine(row){
    // Same model-based half-ace OVER threshold as approved Telegram fallback.
    // The returned line is view-only, never a provider quote or archive write.
    if(!row||row.market!=='aces'||row.projection_model!=='ace-count-projection-v4')return NaN;
    const id=String(row.selection_id||''),p1=String(row.player1?.id||''),p2=String(row.player2?.id||'');
    const scheduled=Date.parse(String(row.scheduled_at||''));
    const projection=row.projection==null?NaN:Number(row.projection);
    const opponent=row.opponent_projection==null?NaN:Number(row.opponent_projection);
    const confidence=row.projection_confidence==null?NaN:Number(row.projection_confidence);
    if(!row.event_id||!id||(id!==p1&&id!==p2)||!Number.isFinite(scheduled)
      ||scheduled<Date.parse('2026-11-01T05:00:00Z')
      ||!Number.isFinite(projection)||projection<1||!Number.isFinite(opponent)||opponent<0
      ||!Number.isFinite(confidence)||confidence<.60||confidence>1)return NaN;
    const line=Math.max(.5,Math.floor(projection-1.5-1e-9)+.5);
    if(projection<=line||projection-line<=1.0)return NaN;
    if(row.local_ou_line_basis==='model_projection_half_ace_v1')return NaN;
    if(row.local_ou_line_basis==='model_projection_min_gt_1_ace_v2'
      &&(row.ou_side!=='over'||Number(row.market_line)!==line))return NaN;
    return line;
  }
  function normalizeFeedAceOdds(feed){
    // Verified provider price first, then existing BlinQ 1.60-1.80 price
    // on the model-derived player O/U line. Raw odds and Results are untouched.
    for(const row of feed?.ace_picks||[]){
      if(!row||row.market!=='aces')continue;
      delete row.ui_local_ace_ou_line;
      if(row.price_contract==='player_total_ou'&&Number.isFinite(verifiedAceProviderOdds(row))){
        delete row.statistical_ace_odds;
        continue;
      }
      const line=localAceOuDisplayLine(row),value=stableAceDisplayOdds(row);
      if(Number.isFinite(line)&&Number.isFinite(value)){
        row.ui_local_ace_ou_line=line;
        row.statistical_ace_odds=value;
      }else{
        delete row.statistical_ace_odds;
      }
    }
    for(const result of feed?.results||[]){
      for(const publication of result?.market_publications||[]){
        if(!publication||publication.market!=='aces')continue;
        if(Number.isFinite(verifiedAceProviderOdds(publication))){delete publication.statistical_ace_odds;continue;}
        // Apply to this betting day onward; issued historical results remain immutable.
        const issued=Date.parse(String(publication?.issued_at||result?.scheduled_at||result?.date||''));
        if(!Number.isFinite(issued)||issued<Date.parse('2026-11-01T05:00:00Z'))continue;
        const value=stableAceDisplayOdds({
          ...publication,
          event_id:result?.event_id||result?.match_id||result?.id,
          scheduled_at:result?.scheduled_at||result?.date,
        });
        if(Number.isFinite(value))publication.statistical_ace_odds=value;
      }
    }
    return feed;
  }
  function localAceOuModelBand(row){
    // Display-only envelope around BlinQ's own count estimate. These ARE NOT
    // offered bookmaker lines and must never become an issued betting contract.
    if(String(row?.market||'').toLowerCase()!=='aces'
      ||row?.projection_model!=='ace-count-projection-v4'
      ||row?.price_status!=='projection_only'||row?.odds!=null
      ||!authenticLocalAceProjection(row))return null;
    const mean=Number(row?.projection);
    if(!Number.isFinite(mean)||mean<0)return null;
    // Nearest half-ace thresholds with a STRICTLY greater than 1 ace cushion.
    const over=Math.floor(mean-1.5-1e-9)+0.5;
    const under=Math.ceil(mean+0.5+1e-9)+0.5;
    const options=[];
    if(over>=0.5&&mean-over>1.0)options.push('O '+over.toFixed(1));
    if(under>mean+1.0)options.push('U '+under.toFixed(1));
    return options.length?options.join(' / '):null;
  }
  function projectionOddsHtml(row){
    const odds=[row?.odds,row?.betting?.odds].map(value=>firstFinite(value)).find(value=>Number.isFinite(value)&&value>1);
    const realOddsText=Number.isFinite(odds)&&odds>1?odds.toFixed(2):'—';
    // An exact provider O/U wins; otherwise show the local BlinQ O/U price.
    if(String(row?.market||'').toLowerCase()==='most_aces'){
      const api=verifiedMostAcesApiProOdds(row);
      if(Number.isFinite(api))return hubNumberHtml(api.toFixed(2));
      const frozen=verifiedFrozenMostAcesLocalOdds(row);
      if(Number.isFinite(frozen))return hubNumberHtml(frozen.toFixed(2));
      const local=localMostAcesDisplayOdds(row);
      if(Number.isFinite(local))return hubNumberHtml(local.toFixed(2));
      return hubNumberHtml('—',lcopy('No Most Aces odds','Bez kurzu Viac es','Bez kurzu Více es'));
    }
    if(String(row?.market||'').toLowerCase()==='aces'){
      if(row?.price_contract==='player_total_ou'&&Number.isFinite(verifiedAceProviderOdds(row)))
        return hubNumberHtml(Number(row.odds).toFixed(2));
      const local=row?.statistical_ace_odds==null?NaN:Number(row.statistical_ace_odds);
      const line=row?.ui_local_ace_ou_line==null?NaN:Number(row.ui_local_ace_ou_line);
      if(Number.isFinite(line)&&Number.isFinite(local)&&local>=1.60&&local<=1.80)
        return hubNumberHtml(local.toFixed(2));
      const modelBand=localAceOuModelBand(row);
      if(modelBand)
        return hubNumberHtml(modelBand,lcopy('MODEL RANGE · No O/U price','MODELOVÉ PÁSMO · Bez O/U kurzu','MODELOVÉ PÁSMO · Bez O/U kurzu'));
      return hubNumberHtml('—',lcopy('No O/U price','Bez O/U kurzu','Bez O/U kurzu'));
    }
    if(authenticLiveProjection(row))return hubNumberHtml(realOddsText,lcopy('odds','kurz','kurz'));
    // DF/GAMES/SETS stay provider-only.
    const reason=lcopy('Market odds unavailable','Trhový kurz nie je dostupný','Tržní kurz není dostupný');
    return `<span title="${escapeHtml(reason)}">${hubNumberHtml('N/A',reason)}</span>`;
  }
  function dailyHubRow(row,tab,active=false,index=0){
    const sourceTab=tab==='see_all'?String(row?._hub_source||''):tab;
    const scheduled=row?.scheduled_at||row?.date;
    const tournament=dailyHubTournament(row),key=escapeHtml(eventKey(row));
    const startsAt=Date.parse(String(scheduled||''));
    // Passing the old scheduled time is NOT evidence of a real kickoff.
    // The server only marks started after a fresh, identity-verified provider
    // observation. A delayed match is never marked STARTED from the clock.
    const started=row?.runtime_match_started===true;
    const uncertain=Number.isFinite(startsAt)&&startsAt<=Date.now()&&!started;
    const classes=[active?'hub-row-active':'',started?'hub-row-started':''].filter(Boolean).join(' ');
    const rowClass=classes?` class="${classes}"`:'';
    const timeHtml=started
      ?`<span class="hub-time-stack"><strong>${escapeHtml(fmtTime(scheduled))}</strong><small>${escapeHtml(fmtCompactDate(scheduled))}</small><em class="hub-offer-status is-started">${escapeHtml(lcopy('STARTED','ZAČATÉ','ZAHÁJENO'))}</em></span>`
      :uncertain
      ?`<span class="hub-time-stack"><strong>${escapeHtml(fmtTime(scheduled))}</strong><small>${escapeHtml(fmtCompactDate(scheduled))}</small><em class="hub-offer-status">${escapeHtml(lcopy('TIME UNCONFIRMED','ČAS SA OVERUJE','ČAS SE OVĚŘUJE'))}</em></span>`
      :timeDateHtml(scheduled);
    // The mobile tournament metadata mirrors the provider-verified status.
    // The desktop time cell keeps its existing status; no clock-derived STARTED state.
    const mobileStatus=started
      ?`<span class="hub-mobile-started is-started">${escapeHtml(lcopy('STARTED','ZAČATÉ','ZAHÁJENO'))}</span>`
      :uncertain?`<span class="hub-mobile-started is-uncertain">${escapeHtml(lcopy('CHECKING TIME','OVERUJE SA','OVĚŘUJE SE'))}</span>`:'';
    const mobileTournament=mobileStatus?tournament.replace('</small>',mobileStatus+'</small>'):tournament;
    const leading=`<td class="hub-rank">${index+1}</td><td class="hub-time">${timeHtml}</td><td class="hub-tournament-cell">${mobileTournament}</td><td class="hub-match-cell">${dailyHubMatch(row)}</td>`;
    if(sourceTab==='games'||sourceTab==='sets'){
      const confidence=Number(row?.projection_confidence),rawProjection=Number(row?.projection),projection=sourceTab==='sets'?setsTotalProjectionValue(row):rawProjection,pick=projectionPickText(row,sourceTab);
      const projectionText=Number.isFinite(projection)?(sourceTab==='sets'?projection.toFixed(2):projection.toFixed(1)):'—';
      const projectionUnit=sourceTab==='sets'?lcopy('predicted sets','predikcia setov','predikce setů'):lcopy('predicted games','predikcia gemov','predikce gemů');
      const oddsHtml=projectionOddsHtml(row);
      if(tab==='see_all'){
        return `<tr${rowClass} data-hub-event="${key}" data-hub-market="${escapeHtml(sourceTab)}">${leading}<td class="hub-pick">${hubPredictionHtml(sourceTab,pick,lcopy('Model prediction','Modelová predikcia','Modelová predikce'))}</td><td class="hub-odds hub-number-cell">${oddsHtml}</td><td class="hub-seeall-model-cell">${hubSeeAllProjectionHtml(projectionText,projectionUnit,confidence,row)}</td><td class="hub-action-cell hub-optional-action"><button class="hub-detail hub-projection-detail" type="button" data-sg-projection aria-label="${escapeHtml(lcopy('Projection details','Detail predikcie','Detail predikce'))}">${escapeHtml(lcopy('Detail','Detail','Detail'))}</button></td></tr>`;
      }
      return `<tr${rowClass} data-hub-event="${key}" data-hub-market="${escapeHtml(sourceTab)}">${leading}<td class="hub-pick">${hubPredictionHtml(sourceTab,pick,lcopy('Model prediction','Modelová predikcia','Modelová predikce'))}</td><td class="hub-odds hub-number-cell">${oddsHtml}</td><td class="hub-odds hub-number-cell">${hubNumberHtml(projectionText,projectionUnit)}</td><td class="hub-confidence-cell">${hubConfidenceHtml(confidence,row)}</td><td class="hub-action-cell hub-mobile-only"><button class="hub-detail hub-projection-detail" type="button" data-sg-projection aria-label="${escapeHtml(lcopy('Projection details','Detail predikcie','Detail predikce'))}">${escapeHtml(lcopy('Detail','Detail','Detail'))}</button></td></tr>`;
    }
    if(sourceTab==='ace'||sourceTab==='ace_winner'||sourceTab==='double_faults'){
      const confidence=Number(row?.projection_confidence),projection=Number(row?.projection),pick=projectionPickText(row,sourceTab),market=aceMarketName(row);
      const action=aceProjectionDetailAvailable(row)?`<button class="hub-detail hub-projection-detail" type="button" data-ace-projection aria-label="${escapeHtml(lcopy('Aces prediction','Predikcia es','Predikce es'))}">${escapeHtml(lcopy('Detail','Detail','Detail'))}</button>`:'';
      const oddsHtml=projectionOddsHtml(row),projectionText=Number.isFinite(projection)?projection.toFixed(2):'—',projectionUnit=lcopy('projection','projekcia','projekce');
      if(tab==='see_all'){
        return `<tr${rowClass} data-hub-event="${key}" data-hub-market="${escapeHtml(sourceTab)}">${leading}<td class="hub-pick">${hubPredictionHtml(sourceTab,pick,market||(sourceTab==='double_faults'?'DVOJCHYBY':'ACES'))}</td><td class="hub-odds hub-number-cell">${oddsHtml}</td><td class="hub-seeall-model-cell">${hubSeeAllProjectionHtml(projectionText,projectionUnit,confidence,row)}</td><td class="hub-action-cell hub-optional-action">${action}</td></tr>`;
      }
      return `<tr${rowClass} data-hub-event="${key}" data-hub-market="${escapeHtml(sourceTab)}">${leading}<td class="hub-pick">${hubPredictionHtml(sourceTab,pick,market||(sourceTab==='double_faults'?'DVOJCHYBY':'ACES'))}</td><td class="hub-odds hub-number-cell">${oddsHtml}</td><td class="hub-odds hub-number-cell">${hubNumberHtml(projectionText,projectionUnit)}</td><td class="hub-confidence-cell">${hubConfidenceHtml(confidence,row)}</td><td class="hub-action-cell hub-mobile-only">${action}</td></tr>`;
    }
    const probability=marketProbability(row),odds=Number(row?.odds??row?.betting?.odds),pick=modelPickName(row);
    const base=`${leading}<td class="hub-pick">${hubPredictionHtml(sourceTab,pick)}</td><td class="hub-odds hub-number-cell">${hubNumberHtml(Number.isFinite(odds)?odds.toFixed(2):'—',lcopy('odds','kurz','kurz'))}</td><td class="hub-confidence-cell">${hubConfidenceHtml(probability,row)}</td>`;
    if(tab==='value'){
      return `<tr${rowClass} data-hub-event="${key}">${base}<td class="hub-action-cell">${hubMatchDetailButtonHtml()}</td></tr>`;
    }
    return `<tr${rowClass} data-hub-event="${key}">${base}<td class="hub-action-cell">${hubMatchDetailButtonHtml()}</td></tr>`;
  }

  function dailyHubLockedRow(tab,index,requiredPlan='pro'){
    const colspan=Math.max(1,dailyHubColumns(tab).length),required=String(upgradePlanLabel(requiredPlan)||requiredPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
    if(tab==='see_all')return `<tr class="hub-row-locked hub-row-seeall access-locked" data-upgrade-plan="${escapeHtml(requiredPlan)}" data-upgrade-section="SEE ALL"><td colspan="${colspan}"><span>◆</span><div><em>${escapeHtml(uiCopyTemplate('access.requires',`Vyžaduje ${required}`,{plan:required}))}</em><b>SEE ALL</b><small>Rozšírený kvalifikovaný výber podľa nastavenej úrovne prístupu.</small></div></td></tr>`;
    return `<tr class="hub-row-locked access-locked" data-upgrade-plan="${escapeHtml(requiredPlan)}" data-upgrade-section="${escapeHtml(dailyHubTabLabel(tab))}"><td colspan="${colspan}"><span class="hub-locked-rank" aria-label="Pozícia ${index+1}">${index+1}.</span><span aria-hidden="true">🔒</span><div><em>${escapeHtml(uiCopyTemplate('access.requires',`Vyžaduje ${required}`,{plan:required}))}</em><b>${escapeHtml(uiCopy('access.locked_row',lcopy('Next pick is locked','Ďalší pick je zamknutý','Další tip je zamčený')))}</b><small>${escapeHtml(uiCopy('access.locked_row_body',lcopy('A higher tier unlocks more rows and prediction detail.','Vyššia úroveň odomkne ďalšie riadky a detail predikcie.','Vyšší úroveň odemkne další řádky a detail predikce.')))}</small></div></td></tr>`;
  }
  function renderDailyHub(){
    const host=$('dailyHub'); if(!host)return; wireDailyHub();
    const cfg=dailyHubConfig(); host.hidden=cfg.enabled===false; if(host.hidden)return;
    const tabs=orderedDailyHubTabs();
    if(!tabs.includes(state.dailyHubTab))state.dailyHubTab='daily';
    const plan=accountPlan();
    const visibleTabs=tabs.filter(tab=>dailyHubEntitlement(tab).enabled!==false);
    if(!visibleTabs.includes(state.dailyHubTab))state.dailyHubTab=visibleTabs[0]||'daily';
    $('dailyHubTabs').innerHTML=visibleTabs.map(tab=>{
      const ent=dailyHubEntitlement(tab),coming=dailyHubIsComingSoon(tab);
      let count='';
      if(coming)count='<em>COMING SOON</em>';
      else {const total=Number(ent.total);const rows=dailyHubRows(tab);const n=plan==='elite'&&!state.previewPlan?rows.length:(Number.isFinite(total)?total:rows.length);count=n?`<b>${n}</b>`:'';}
      const locked=!coming&&dailyHubAccessLocked(tab,ent,dailyHubRows(tab).length);
      if(tab==='see_all'&&plan==='elite'&&locked)count='';
      const requiredPlan=locked?firstDailyHubUnlockPlan(tab,0,tab==='see_all'):'';
      const requiredLabel=requiredPlan?String(upgradePlanLabel(requiredPlan)||requiredPlan).replace(/^BlinQ\s+/i,'').toUpperCase():'';
      const accessAttrs=locked?` data-upgrade-plan="${escapeHtml(requiredPlan)}" data-upgrade-section="${escapeHtml(dailyHubTabLabel(tab))}" title="${escapeHtml(lcopy(`Available from ${requiredLabel}`,`Dostupné od ${requiredLabel}`,`Dostupné od ${requiredLabel}`))}"`:'';
      return `<button type="button" role="tab" aria-selected="${tab===state.dailyHubTab?'true':'false'}" class="daily-hub-tab${tab===state.dailyHubTab?' active':''}${coming?' is-coming':''}${locked?' is-locked':''}" data-daily-hub-tab="${tab}"${accessAttrs}><span class="daily-hub-tab-copy"><span>${escapeHtml(dailyHubTabLabel(tab))}</span></span>${locked?'<i class="hub-tab-lock" aria-hidden="true"><svg viewBox="0 0 20 20"><rect x="4" y="8" width="12" height="9" rx="2"/><path d="M6.5 8V5a3.5 3.5 0 0 1 7 0v3"/></svg></i>':''}${count}</button>`;
    }).join('');
    const tab=state.dailyHubTab; host.dataset.tab=tab; host.dataset.plan=plan;
    const empty=$('dailyHubEmpty'),head=$('dailyHubHead'),body=$('dailyHubBody'),expand=$('dailyHubExpand');
    const tournamentSelect=$('dailyHubTournamentFilter');
    if(dailyHubIsComingSoon(tab)){
      head.innerHTML=''; body.innerHTML='';
      if(empty){empty.hidden=false;empty.innerHTML=`<div class="coming-soon-board"><span>${escapeHtml(dailyHubTabLabel(tab))}</span><strong>COMING SOON</strong><p>Modul je pripravený v rozhraní. Dáta zapojíme po validácii modelu.</p></div>`;}
      if(expand)expand.hidden=true;if(tournamentSelect)tournamentSelect.parentElement.hidden=true;
      return;
    }
    if(tournamentSelect)tournamentSelect.parentElement.hidden=false;
    const sourceRows=dailyHubRows(tab),rows=dashboardFilteredRows(sourceRows),ent=dailyHubEntitlement(tab);
    // An old selected SEE ALL tab must never bypass the new ELITE paywall.
    // ELITE uses a special row-rendering branch below, so enforce the lock
    // before either that branch or its match-intelligence detail can render.
    if(tab==='see_all'&&String(ent.display_state||'').toLowerCase()==='blurred'){
      head.innerHTML='';
      body.innerHTML=dailyHubLockedRow('see_all',0,firstDailyHubUnlockPlan('see_all',0,true));
      if(empty){empty.hidden=true;empty.textContent='';}
      if(expand)expand.hidden=true;
      if(tournamentSelect)tournamentSelect.parentElement.hidden=true;
      const insight=$('dailyHubInsightBoard');if(insight)insight.hidden=true;
      return;
    }
    const includedButUnavailable=dailyHubIncludedButUnavailable(tab,ent,sourceRows.length);
    const preview=Math.max(1,Number(cfg.preview_rows)||10);
    // ELITE tab badges count only authorized rows, but preview/expansion must
    // span their original server positions (a pick may be at slot #62).
    const allCount=plan==='elite'&&!state.previewPlan
      ?Math.max(rows.length,Array.isArray(ent.slot_states)?ent.slot_states.length:0)
      :Math.max(Number(ent.total)||0,rows.length);
    const canExpand=(ent.see_all===true||plan==='elite')&&allCount>preview;
    let limit=(state.dailyHubExpanded&&canExpand)?allCount:preview;
    // Stable-random FREE rows stay at their ORIGINAL server slot (e.g. #8).
    // Only one authorized row is returned, but its slot may be anywhere in
    // the first ten. Never truncate the rendering window to rows.length=1.
    const slotCount=Array.isArray(ent.slot_states)?ent.slot_states.length:0;
    limit=Math.min(limit,Math.max(rows.length,Number(ent.returned)||0,slotCount));
    const columnKeys=dailyHubColumnKeys(tab);
    head.innerHTML=`<tr>${dailyHubColumns(tab).map((c,i)=>`<th class="hub-head-${escapeHtml(columnKeys[i]||'generic')}">${escapeHtml(c)}</th>`).join('')}</tr>`;
    const out=[];
    {
      const slotStates=Array.isArray(ent.slot_states)?ent.slot_states:[];let dataIndex=0;
      if(slotStates.length&&!includedButUnavailable){
        // Server-authorized rows carry their original source slot. Search,
        // surface and tournament filters must never compact slot 7 into slot 2.
        const bySlot=new Map(),unmapped=[];
        rows.forEach(row=>{
          const raw=Number(row?._access_slot);
          if(Number.isInteger(raw)&&raw>=0&&!bySlot.has(raw))bySlot.set(raw,row);
          else unmapped.push(row);
        });
        slotStates.slice(0,limit).forEach((slotState,slotIndex)=>{
          // ELITE shows its full ordered offer, but without restricted data.
          // Respect an explicit Admin HIDE override; other unavailable slots
          // render as redacted locks even if old Admin config disabled blur.
          const explicitlyHidden=String(ent.row_overrides?.[String(slotIndex+1)]||'').toLowerCase()==='hidden';
          const eliteTeaser=plan==='elite'&&!explicitlyHidden&&slotState==='hidden';
          if(slotState==='hidden'&&!eliteTeaser)return;
          if(slotState==='blurred'||eliteTeaser){
            out.push(dailyHubLockedRow(tab,slotIndex,firstDailyHubUnlockPlan(tab,slotIndex,false)));
          }else{
            const row=bySlot.get(slotIndex)??unmapped[dataIndex++];
            if(row)out.push(dailyHubRow(row,tab,false,slotIndex));
          }
        });
      }else if(!includedButUnavailable)for(let i=0;i<limit;i++){if(i<rows.length)out.push(dailyHubRow(rows[i],tab,false,i));}
      const nextIndex=Math.max(slotStates.length,rows.length);
      if(!out.length&&dailyHubAccessLocked(tab,ent,sourceRows.length)){
        out.push(dailyHubLockedRow(tab,0,firstDailyHubUnlockPlan(tab,0,false)));
      }else if(out.length&&(Number(ent.total)||0)>nextIndex&&ent.blur_remaining!==false){
        out.push(dailyHubLockedRow(tab,nextIndex,firstDailyHubUnlockPlan(tab,nextIndex,false)));
      }
    }
    body.innerHTML=out.join('');
    // r28: semantic cell labels let the same server-rendered table become a
    // compact card layout on phones without duplicating business logic.
    const mobileLabels=dailyHubColumns(tab);
    body.querySelectorAll('tr:not(.hub-row-locked)').forEach(row=>{
      [...row.children].forEach((cell,i)=>{cell.dataset.label=mobileLabels[i]||'';});
    });
    if(empty){
      const zeroUnlocked=ent.enabled!==false&&String(ent.display_state||'active').toLowerCase()==='active'&&!dailyHubHasAllocatedRows(ent);
      empty.hidden=Boolean(out.length);
      empty.textContent=includedButUnavailable
        ?lcopy('Your included pick is temporarily unavailable in the current offer.','Tvoj zahrnutý tip momentálne nie je dostupný v aktuálnej ponuke.','Tvůj zahrnutý tip momentálně není dostupný v aktuální nabídce.')
        :zeroUnlocked
          ?lcopy('No predictions are unlocked for your level in this category.','Pre tvoj level nie sú v tejto kategórii odomknuté predikcie.','Pro tvůj level nejsou v této kategorii odemčené predikce.')
          :lcopy('No open predictions in this category right now. New predictions are published daily around 06:20.','V tejto kategórii teraz nie sú otvorené predikcie. Nové predikcie zverejňujeme denne okolo 06:20.','V této kategorii teď nejsou otevřené predikce. Nové predikce zveřejňujeme denně kolem 06:20.');
    }
    const first=rows[0]||sourceRows[0];const raw=first?.scheduled_at||first?.date||first?.start_time||first?.start_at||'';const d=raw?new Date(raw):new Date();const dateText=Number.isNaN(d.getTime())?lcopy('Today','Dnes','Dnes'):new Intl.DateTimeFormat(locale==='en'?'en-GB':locale==='cz'?'cs-CZ':'sk-SK',{weekday:'short',day:'numeric',month:'numeric'}).format(d);
    if($('dailyHubMetaDate'))$('dailyHubMetaDate').textContent=dateText;if($('dailyHubToolbarDate'))$('dailyHubToolbarDate').textContent=dateText;
    if(tournamentSelect){
      const options=[...new Set(sourceRows.map(row=>String(row?.tournament||row?.competition||'').trim()).filter(Boolean))].sort((a,b)=>a.localeCompare(b));const current=String(state.dailyHubTournament||'');
      tournamentSelect.innerHTML=`<option value="">${escapeHtml(lcopy('All tournaments','Všetky turnaje','Všechny turnaje'))}</option>`+options.map(name=>`<option value="${escapeHtml(name)}"${name===current?' selected':''}>${escapeHtml(name)}</option>`).join('');if(current&&!options.includes(current)){state.dailyHubTournament='';tournamentSelect.value='';}
    }
    if(expand){const hasMore=allCount>preview;expand.hidden=!hasMore;expand.dataset.locked=ent.see_all===true||plan==='elite'?'0':'1';expand.setAttribute('aria-expanded',state.dailyHubExpanded?'true':'false');expand.title=state.dailyHubExpanded?lcopy('Show first 10','Zobraziť prvých 10','Zobrazit prvních 10'):lcopy('Show all rows','Zobraziť všetky riadky','Zobrazit všechny řádky');}
  }


  function marketPreviewCard(row,key,index=0,locked=false,compact=false){
    if(locked)return lockedPickCard(key,index);
    const p1=row?.player1||{},p2=row?.player2||{};const probability=marketProbability(row);let pick=row?.pick||row?.selection||row?.prediction||'—';const aceLocal=row?.ui_local_ace_ou_line!=null&&Number.isFinite(Number(row.ui_local_ace_ou_line))?Number(row?.statistical_ace_odds):NaN;const odds=key==='ace'&&row?.market==='aces'?(Number.isFinite(verifiedAceProviderOdds(row))&&row?.price_contract==='player_total_ou'?Number(row.odds):aceLocal):row?.market==='most_aces'?(Number.isFinite(verifiedMostAcesApiProOdds(row))?verifiedMostAcesApiProOdds(row):Number.isFinite(verifiedFrozenMostAcesLocalOdds(row))?verifiedFrozenMostAcesLocalOdds(row):localMostAcesDisplayOdds(row)):Number(row?.odds);
    const projection=Number(row?.projection),opponentProjection=Number(row?.opponent_projection),projectionGap=Number(row?.projection_gap),projectionConfidence=Number(row?.projection_confidence);const samples=row?.projection_samples||{};const projectionOnly=(row?.price_status==='projection_only'||(key==='ace'&&row?.market==='aces'&&row?.ui_local_ace_ou_line!=null))&&Number.isFinite(projection);
    let badge='',mainValue='—',confidenceClass='low',pickLabel=publicText(key==='prime'?'ACCA Prediction':key==='value'?'Value Prediction':key==='ace'?'Ace / DF Prediction':key==='sg'?'Set / Game Prediction':'TOP Prediction'),note='',metrics=[];
    if(projectionOnly){
      const projectionMarket=String(row?.market||row?.projection_metric||'').toLowerCase();
      const projectionTab=projectionMarket==='aces'?'ace':projectionMarket==='most_aces'?'ace_winner':projectionMarket;
      if(['ace','ace_winner','double_faults','games','sets'].includes(projectionTab))pick=projectionPickText(row,projectionTab);
      const marketLabel=row?.market_type||String(row?.market||'Prediction').replaceAll('_',' ');const sampleText=Number.isFinite(Number(samples.player1))&&Number.isFinite(Number(samples.player2))?`${publicText('Data')} ${samples.player1}/${samples.player2}`:'';const unit=String(row?.projection_unit||'count');const reference=Number(row?.reference_projection??row?.baseline_projection);
      if(key==='sg'&&projectionTab==='sets'){
        const totalSets=setsTotalProjectionValue(row),line=selectionLineFromText(row),setGap=Number.isFinite(totalSets)&&Number.isFinite(line)?Math.abs(totalSets-line):NaN;
        mainValue=Number.isFinite(totalSets)?`${totalSets.toFixed(2)}<small> Sets</small>`:'—';
        metrics=[[lcopy('Line','Hranica','Hranice'),Number.isFinite(line)?`${line.toFixed(1)} Sets`:'—'],[lcopy('Gap','Rozdiel','Rozdíl'),Number.isFinite(setGap)?`${setGap.toFixed(2)} Sets`:'—'],[lcopy('Confidence','Istota','Jistota'),Number.isFinite(projectionConfidence)?pct(projectionConfidence):'—']];pickLabel=lcopy('Sets prediction','Predikcia setov','Predikce setů');
      }
      else if(key==='sg'&&unit==='games'){mainValue=`${projection.toFixed(1)}<small> Games</small>`;metrics=[[lcopy('Baseline','Základ','Základ'),Number.isFinite(reference)?reference.toFixed(1):'—'],[lcopy('Gap','Rozdiel','Rozdíl'),Number.isFinite(projectionGap)?`${projectionGap.toFixed(1)}`:'—'],[lcopy('Confidence','Istota','Jistota'),Number.isFinite(projectionConfidence)?pct(projectionConfidence):'—']];pickLabel=lcopy('Games prediction','Predikcia hier','Predikce her');}
      else{
        const localLine=row?.ui_local_ace_ou_line==null?NaN:Number(row.ui_local_ace_ou_line);
        const line=Number.isFinite(localLine)?localLine:apiMarketLine(row),side=Number.isFinite(localLine)?'Over':aceLineSide(row),marketName=aceMarketName(row);
        const unit=marketName;
        mainValue=`${projection.toFixed(1)}<small>${escapeHtml(unit)}</small>`;
        metrics=[[lcopy('Line','Hranica','Hranice'),Number.isFinite(line)?`${side?side+' ':''}${line.toFixed(1)}`:'—'],[lcopy('Opponent','Súper','Soupeř'),Number.isFinite(opponentProjection)?opponentProjection.toFixed(1):'—'],[lcopy('Difference','Rozdiel','Rozdíl'),Number.isFinite(projectionGap)?`${projectionGap>=0?'+':''}${projectionGap.toFixed(1)}`:'—'],[lcopy('Data','Dáta','Data'),Number.isFinite(projectionConfidence)?`${Math.round(projectionConfidence*100)}/100`:'—']];
        if(key==='ace'&&['aces','most_aces'].includes(String(row?.market||''))&&Number.isFinite(odds))
          metrics.push([lcopy('Odds','Kurz','Kurz'),odds.toFixed(2)]);
        pickLabel=lcopy('Prediction','Predikcia','Predikce');
      }
      badge=lcopy('PREDICTION','PREDIKCIA','PREDIKCE');confidenceClass=Number.isFinite(projectionConfidence)?confidenceBand(projectionConfidence):'medium';note=[marketLabel,sampleText].filter(Boolean).join(' · ');
    }else{
      const selectionId=String(row?.betting?.selection_id||row?.selection_id||'');
      if(key==='prime'||key==='top_daily'){metrics=[[publicText('Odds'),Number.isFinite(odds)?odds.toFixed(2):'—'],[lcopy('History','História','Historie'),dataDepthMetric(row)],[publicText('Surface'),surfaceSampleLabel(row)],[lcopy('Form','Forma','Forma'),publicFormLabel(row,selectionId)]];}
      else if(key==='value'){metrics=[[publicText('Odds'),Number.isFinite(odds)?odds.toFixed(2):'—'],[lcopy('History','História','Historie'),dataDepthMetric(row)],[lcopy('Market','Trh','Trh'),closeMarketLabel(row)],[publicText('Surface'),surfaceSampleLabel(row)]];}
      else{metrics=[[publicText('Odds'),Number.isFinite(odds)?odds.toFixed(2):'—'],[lcopy('Data','Dáta','Data'),dataDepthMetric(row,false)],[publicText('Surface'),surfaceSampleLabel(row)]];}
      badge=probability==null?publicText('MODEL'):confidenceLabel(confidenceBand(probability));mainValue=probability==null?'—':pct(probability);confidenceClass=probability==null?'low':confidenceBand(probability);
    }
    const p1Photo=playerPhotoSource(row,p1,'player1'),p2Photo=playerPhotoSource(row,p2,'player2');const avatar=(player,side)=>sideAvatarHtml(row,player,side,'player-avatar');const p1Name=p1.name||row?.player1_name||'Player 1',p2Name=p2.name||row?.player2_name||'Player 2';
    const metricHtml=metrics.map(([label,value])=>{const raw=String(value??'');const tone=raw.trim().startsWith('+')?' metric-positive':raw.trim().startsWith('-')?' metric-negative':'';return `<span class="card-metric${tone}"><small>${escapeHtml(label)}</small><strong>${escapeHtml(raw)}</strong></span>`}).join('');
    const footer=`<div class="card-metrics-bar match-kpi-bar">${metricHtml}</div><div class="card-link-row"><button class="card-more-link" type="button" data-route="${escapeHtml(key)}">${escapeHtml(publicText('See more →'))}</button></div>`;
    const optionalNote=note&&!compact?`<div class="market-card-note">${escapeHtml(note)}</div>`:'';
    const tournamentMeta=tournamentDisplayMeta(row);
    return `<article class="prediction-card featured market-card match-card-v3${projectionOnly?' projection-card':''}${compact?' dashboard-preview-card':''}"><div class="card-meta match-card-meta"><span class="tour match-card-tournament">${tournamentVisual(row)}<span class="match-card-tournament-copy"><b>${escapeHtml(tournamentMeta.name)}</b>${tournamentMeta.location?`<small>${escapeHtml(tournamentMeta.location)}</small>`:''}</span></span><span class="time">${timeDateHtml(row?.scheduled_at||row?.date,'card-time-stack')}</span><span class="surface">${escapeHtml(String(row?.surface||key).replaceAll('_',' ').toUpperCase())}</span></div><div class="players-row match-players-row"><div class="player">${avatar(p1,'player1')}<strong class="player-name">${escapeHtml(p1Name)}${aceLeaderHintHtml(row,p1,p1Name)}</strong><small class="player-rank">${playerMetaHtml(p1.rank,p1.country_code,row?.tour)}</small></div><div class="vs match-vs">VS</div><div class="player">${avatar(p2,'player2')}<strong class="player-name">${escapeHtml(p2Name)}${aceLeaderHintHtml(row,p2,p2Name)}</strong><small class="player-rank">${playerMetaHtml(p2.rank,p2.country_code,row?.tour)}</small></div></div><div class="pick-row match-pick-row"><div class="pick-copy"><small>${escapeHtml(pickLabel)}</small><strong class="pick-name">${escapeHtml(pick)}</strong></div><div class="pick-score"><div class="probability">${mainValue}</div><span class="confidence ${confidenceClass}">${escapeHtml(badge)}</span></div></div>${optionalNote}${footer}</article>`;
  }

  function renderMarketSection(key,hostId,emptyText){
    const host=$(hostId);if(!host)return;
    const sourceRows=marketRows(key),rows=key==='ace'?sourceRows.filter(aceHasApiLine):sourceRows,ent=dashboardPlanEntitlement(key);
    const serverTotal=Number(ent?.total);
    const total=accountPlan()==='elite'&&!state.previewPlan?rows.length:key==='ace'?rows.length:(Number.isFinite(serverTotal)?Math.max(rows.length,serverTotal):rows.length);
    const previewMax=dashboardPreviewLimit(key,total||1),previewCount=Math.min(total,previewMax);
    const perPage=dashboardCardsPerPanel(),pageCount=Math.max(1,Math.ceil(previewCount/perPage));
    state.marketPage[key]=Math.min(Number(state.marketPage[key]||0),pageCount-1);
    const start=state.marketPage[key]*perPage,end=Math.min(previewCount,start+perPage),unlocked=rows.length;
    const cards=[];
    for(let absoluteIndex=start;absoluteIndex<end;absoluteIndex++){
      if(absoluteIndex<rows.length)cards.push(marketPreviewCard(rows[absoluteIndex],key,absoluteIndex,false,true));
      else cards.push(lockedPickCard(key,absoluteIndex));
    }
    host.innerHTML=cards.length?cards.join(''):`<div class="state-card market-empty">${escapeHtml(emptyText)}</div>`;
    host.style.setProperty('--visible-cards',String(Math.max(1,cards.length)));
    window.BlinqUI.pager(host,state.marketPage[key],pageCount);
    const count=$(key==='top_daily'?'topDailyCount':`${key}Count`);if(count)count.textContent=locale==='en'?`${rows.length} ${rows.length===1?'prediction':'predictions'}`:`${rows.length} ${locale==='cz'?'predikcí':'predikcií'}`;
    const seeCount=$(key==='top_daily'?'topDailySeeAllCardCount':`${key}SeeAllCardCount`);if(seeCount)seeCount.textContent=publicText(`${rows.length} published`);
    const shell=host.closest('.market-carousel-shell');if(shell){const prev=shell.querySelector('[data-market-prev]'),next=shell.querySelector('[data-market-next]');if(prev){prev.hidden=pageCount<=1;prev.disabled=state.marketPage[key]<=0;}if(next){next.hidden=pageCount<=1;next.disabled=state.marketPage[key]>=pageCount-1;}}
  }
  function renderMarketSections(translateAfter=true){renderMarketSection('top_daily','topDailyGrid',publicText('No TOP predictions available yet. New qualifying predictions appear automatically.'));renderMarketSection('value','valueGrid',publicText('No Value predictions available yet. We are waiting for qualifying opportunities.'));renderMarketSection('doubles','doublesGrid',publicText('No Doubles predictions have been published yet.'));renderMarketSection('ace','aceGrid',lcopy('No Aces / Double Faults predictions with an API market line are available yet.','Zatiaľ nie sú dostupné predikcie pre esá / dvojchyby s hranicou z API.','Zatím nejsou dostupné predikce pro esa / dvojchyby s hranicí z API.'));renderMarketSection('sg','sgGrid',publicText('No Sets / Games predictions available yet. New predictions appear automatically.'));if(translateAfter)translatePublicDom(document.body);}

  function signalMeta(signal,m){ const id=String(signal?.player_id ?? signal?.favours_player_id ?? ''); const favours=id===String(m.pickId); const label=translateSignalLabel(signal?.label||signal?.factor||'Model signal'); return {label,favours}; }
  function setPlayerIdentity(box,name,rank,country,photo,tour){
    const avatar=box.querySelector('.player-avatar');
    applyPlayerAvatarHost(avatar,photo,name,tour);
    box.querySelector('.player-name').textContent=name;box.querySelector('.player-rank').innerHTML=playerMetaHtml(rank,country,tour);
  }
  function dataDepthLabel(m){const q=m.quality||{},a=q.player1||{},b=q.player2||{};const values=[a.matches,b.matches,a.surface_matches,b.surface_matches].map(Number);if(values.every(Number.isFinite))return `${publicText('History')} ${values[0]} / ${values[1]} · ${publicText('Surface')} ${values[2]} / ${values[3]}`;if(Number.isFinite(m.dataDepth))return `${publicText('Data depth')} ${Math.round(m.dataDepth*100)}%`;return '';}
  function renderCard(m, slotIndex=0){
    const template=$('predictionTemplate').content.cloneNode(true),card=template.querySelector('.prediction-card');
    card.dataset.id=m.id;card.dataset.uiElement=slotIndex<8?`TOP_PICK_${slotIndex+1}`:'TOP_PICK_MORE';card.classList.add('featured','dashboard-preview-card');
    card.querySelector('.tour').textContent=`${m.tour} ${m.tournament}${m.round?` · ${m.round}`:''}`;card.querySelector('.time').innerHTML=timeDateHtml(m.date,'card-time-stack');card.querySelector('.surface').textContent=String(m.surface).replaceAll('_',' ').toUpperCase();
    setPlayerIdentity(card.querySelector('.player-a'),m.p1,m.p1Rank,m.p1Country,m.p1Photo,m.tour);setPlayerIdentity(card.querySelector('.player-b'),m.p2,m.p2Rank,m.p2Country,m.p2Photo,m.tour);
    const depth=card.querySelector('.data-depth-row');if(depth){const label=dataDepthLabel(m);depth.textContent=label;depth.hidden=!label;}
    card.querySelector('.pick-name').textContent=m.pick;card.querySelector('.probability').textContent=pct(m.probability);
    const conf=card.querySelector('.confidence');conf.textContent=confidenceLabel(m.confidence);conf.classList.add(m.confidence);
    const bettingRow=card.querySelector('.betting-row');if(bettingRow){bettingRow.hidden=false;const oddsNode=card.querySelector('.betting-odds'),dataNode=card.querySelector('.betting-data'),surfaceNode=card.querySelector('.betting-surface'),formNode=card.querySelector('.betting-form');if(oddsNode)oddsNode.innerHTML=`<small>${escapeHtml(publicText('Odds'))}</small><strong>${Number.isFinite(m.odds)&&m.odds>1?m.odds.toFixed(2):'—'}</strong>`;if(dataNode)dataNode.innerHTML=`<small>${escapeHtml(lcopy('History','História','Historie'))}</small><strong>${escapeHtml(dataDepthMetric(m.raw||m))}</strong>`;if(surfaceNode)surfaceNode.innerHTML=`<small>${escapeHtml(publicText('Surface'))}</small><strong>${escapeHtml(surfaceSampleLabel(m.raw||m))}</strong>`;if(formNode)formNode.innerHTML=`<small>${escapeHtml(lcopy('Form','Forma','Forma'))}</small><strong>${escapeHtml(publicFormLabel(m.raw||m,m.pickId))}</strong>`;}
    // Dashboard is intentionally a lightweight preview. Full section pages contain 3–5 picks.
    const signals=card.querySelector('.signals');if(signals){signals.hidden=true;signals.innerHTML='';}
    const analysis=card.querySelector('.analysis-link');if(analysis){analysis.hidden=false;analysis.dataset.route='prime';analysis.textContent=publicText('See more →');analysis.onclick=null;}
    return template;
  }


  function renderDots(pageCount){ const host=$('carouselDots'); if(!host)return; host.innerHTML=''; if(pageCount<=1)return; for(let i=0;i<pageCount;i++){const b=document.createElement('button');b.type='button';b.className=i===state.page?'active':'';b.setAttribute('aria-label',`Show ACCA page ${i+1}`);b.onclick=()=>{state.page=i;renderPredictions()};host.appendChild(b)} }
  function renderPredictions(){
    const allRows=rankedPredictions(),ent=dashboardPlanEntitlement('prime'),serverTotal=Number(ent?.total),total=accountPlan()==='elite'&&!state.previewPlan?allRows.length:Number.isFinite(serverTotal)?Math.max(allRows.length,serverTotal):allRows.length,limit=dashboardPreviewLimit('prime',total||1),previewCount=Math.min(total,limit),grid=$('predictionGrid'),size=dashboardCardsPerPanel();if(!grid)return;
    $('matchCount').textContent=total;const primeSeeCount=$('primeSeeAllCardCount');if(primeSeeCount)primeSeeCount.textContent=publicText(`${total} published`);
    const pageCount=Math.max(1,Math.ceil(previewCount/size));state.page=Math.min(state.page,pageCount-1);const start=state.page*size,end=Math.min(previewCount,start+size);
    grid.classList.remove('show-all');grid.innerHTML='';
    if(!previewCount)grid.innerHTML='<div class="state-card">No ACCA predictions available yet. This board updates automatically when new predictions qualify.</div>';
    else for(let absoluteIndex=start;absoluteIndex<end;absoluteIndex++){const m=allRows[absoluteIndex];if(m)grid.appendChild(renderCard(m,Number.isInteger(m.accessIndex)?m.accessIndex:absoluteIndex));else grid.insertAdjacentHTML('beforeend',lockedPickCard('prime',absoluteIndex));}
    grid.style.setProperty('--visible-cards',String(Math.max(1,end-start)));window.BlinqUI.pager(grid,state.page,pageCount);
    $('prevPick').hidden=pageCount<=1;$('nextPick').hidden=pageCount<=1;$('prevPick').disabled=state.page<=0;$('nextPick').disabled=state.page>=pageCount-1;renderDots(pageCount);renderDashboardComposition();applyAccessStates(grid);translatePublicDom(grid);
  }

  function winnerWhyBlinqHtml(){ return ''; }

  function renderMatchStatsPanel(row){
    const match=normalize(row),s1=playerInsightStats(row,1),s2=playerInsightStats(row,2);
    const h2h1=s1.h2hWins!=null&&s1.h2hLosses!=null?`${s1.h2hWins}–${s1.h2hLosses}`:'—';
    const h2h2=s2.h2hWins!=null&&s2.h2hLosses!=null?`${s2.h2hWins}–${s2.h2hLosses}`:'—';
    const rows=[
      [lcopy('BlinQ probability','BlinQ pravdepodobnosť','BlinQ pravděpodobnost'),s1.probabilityDisplay,s2.probabilityDisplay],
      [lcopy('Ranking','Rebríček','Žebříček'),s1.rankDisplay,s2.rankDisplay],
      [lcopy('Recent form','Aktuálna forma','Aktuální forma'),s1.overallFormDisplay,s2.overallFormDisplay],
      [surfaceShortName(row?.surface||match.surface)+' '+lcopy('form','forma','forma'),s1.surfaceFormDisplay,s2.surfaceFormDisplay],
      [lcopy('Surface matches','Zápasy na povrchu','Zápasy na povrchu'),s1.surfaceDisplay,s2.surfaceDisplay],
      [lcopy('History sample','Historická vzorka','Historický vzorek'),s1.historyDisplay,s2.historyDisplay],
      ['H2H',h2h1,h2h2],
      [lcopy('1st serve points','Body po 1. podaní','Body po 1. podání'),s1.serveDisplay,s2.serveDisplay],
      [lcopy('Return points','Body na returne','Body na returnu'),s1.returnDisplay,s2.returnDisplay]
    ];
    const missingDisplay=value=>{const text=String(value??'').trim();if(!text||text==='—')return true;const numeric=Number(text.replace('%','').replace(',','.'));return Number.isFinite(numeric)&&numeric===0;};
    const visibleRows=rows.filter(([,a,b])=>!(missingDisplay(a)&&missingDisplay(b)));
    return `<div class="match-stat-table winner-stat-table"><div class="match-stat-head"><span>${escapeHtml(lcopy('Winner factor','Faktor víťaza','Faktor vítěze'))}</span><strong>${escapeHtml(match.p1)}</strong><b>${escapeHtml(match.p2)}</b></div>${visibleRows.map(([label,a,b])=>`<div class="match-stat-row"><span>${escapeHtml(label)}</span><strong>${escapeHtml(String(a))}</strong><b>${escapeHtml(String(b))}</b></div>`).join('')}</div>`;
  }
  function renderMatchHistoryPanel(row){
    const match=normalize(row),s1=playerInsightStats(row,1),s2=playerInsightStats(row,2);
    const cards=(side,name,stats)=>`<article class="match-history-card"><div class="match-history-title"><span>${side}</span><strong>${escapeHtml(name)}</strong></div><div class="match-history-grid"><span><small>${escapeHtml(lcopy('Ranking','Rebríček','Žebříček'))}</small><b>${escapeHtml(stats.rankDisplay)}</b></span><span><small>${escapeHtml(lcopy('Surface matches','Zápasy na povrchu','Zápasy na povrchu'))}</small><b>${escapeHtml(stats.surfaceDisplay)}</b></span><span><small>${escapeHtml(lcopy('History sample','História','Historie'))}</small><b>${escapeHtml(stats.historyDisplay)}</b></span><span><small>BlinQ %</small><b>${escapeHtml(stats.probabilityDisplay)}</b></span></div></article>`;
    const validCount=value=>value!=null&&Number.isInteger(value)&&value>=0;
    const hasH2h=validCount(s1.h2hWins)&&validCount(s1.h2hLosses);
    const h2h=`<section class="match-h2h-summary"><h3>${escapeHtml(lcopy('Head to head','Vzájomné zápasy','Vzájemné zápasy'))}</h3><div class="match-h2h-score"><span>${escapeHtml(match.p1)}</span><strong>${hasH2h?`${s1.h2hWins} : ${s1.h2hLosses}`:'—'}</strong><span>${escapeHtml(match.p2)}</span></div><p>${escapeHtml(hasH2h?lcopy('Available head-to-head record.','Dostupná bilancia vzájomných zápasov.','Dostupná bilance vzájemných zápasů.'):lcopy('Head-to-head data is unavailable.','Údaje o vzájomných zápasoch nie sú dostupné.','Údaje o vzájemných zápasech nejsou dostupné.'))}</p></section>`;
    return `${h2h}<div class="match-history-wrap">${cards('P1',match.p1,s1)}${cards('P2',match.p2,s2)}</div><p class="match-detail-note">${escapeHtml(lcopy('Historical sample counts available matches; individual match results are not available in this view.','Historická vzorka označuje počet dostupných zápasov. Jednotlivé výsledky zápasov v tomto prehľade zatiaľ nie sú dostupné.','Historický vzorek označuje počet dostupných zápasů. Jednotlivé výsledky zápasů v tomto přehledu zatím nejsou dostupné.'))}</p>`;
  }
  function mergeLiveMatchIntelligence(row,payload){
    if(!row||!payload||typeof payload!=='object')return row;
    [1,2].forEach(side=>{
      const source=payload['player'+side];
      if(!source||typeof source!=='object')return;
      const player=row['player'+side]||(row['player'+side]={});
      if(source.rank!=null&&Number(source.rank)>0)player.rank=Number(source.rank);
      if(source.previous_rank!=null&&Number(source.previous_rank)>0)player.previous_rank=Number(source.previous_rank);
      if(source.best_rank!=null&&Number(source.best_rank)>0)player.best_rank=Number(source.best_rank);
      if(source.ranking_points!=null&&Number(source.ranking_points)>0)player.ranking_points=Number(source.ranking_points);
      if(source.country_code)player.country_code=String(source.country_code).toUpperCase();
      if(source.presentation&&typeof source.presentation==='object')player.presentation={...(player.presentation||{}),...source.presentation};
    });
    row.__liveIntelligenceLoaded=true;
    row.__liveIntelligenceSource=payload.source||'tennisapi';
    return row;
  }
  function requestLiveMatchIntelligence(row,tab){
    if(!row||row.__liveIntelligenceLoaded||typeof BlinqAuth?.matchIntelligence!=='function')return;
    const p1=String(row?.player1?.id||''),p2=String(row?.player2?.id||'');
    if(!/^\d{1,12}$/.test(p1)||!/^\d{1,12}$/.test(p2))return;
    row.__liveIntelligenceLoading=true;
    BlinqAuth.matchIntelligence(p1,p2,row?.surface||'',row?.custom_id||row?.customId||'',row?.event_id||row?.id||'').then(payload=>{
      mergeLiveMatchIntelligence(row,payload);
      row.__liveIntelligenceLoading=false;
      const dialog=$('matchDialog');
      if(dialog?.open)openMatch(normalize(row),tab,row,true);
    }).catch(()=>{
      row.__liveIntelligenceLoading=false;
      row.__liveIntelligenceFailed=true;
      const note=$('matchIntelligenceStatus');
      if(note)note.textContent=lcopy('Extra live analytics are temporarily unavailable.','Doplnkové analytické dáta sú dočasne nedostupné.','Doplňková analytická data jsou dočasně nedostupná.');
    });
  }
  function matchDetailHtml(m,tab='daily',rowOverride=null){
    const row=rowOverride||m?.raw||m;
    const match=rowOverride?normalize(rowOverride):m;
    const signalRows=Array.isArray(match.signals)&&match.signals.length?match.signals.map(s=>{const meta=signalMeta(s,match);const favoursId=String(s?.player_id??s?.favours_player_id??'');const favours=favoursId===String(match.p1Id)?match.p1:favoursId===String(match.p2Id)?match.p2:'—';return `<div class="dialog-signal"><span>${escapeHtml(meta.label)}</span><strong>${escapeHtml(favours)}</strong><small>${escapeHtml(meta.favours?lcopy('Supports prediction','Podporuje predikciu','Podporuje predikci'):lcopy('Counter-signal','Protisignál','Protisignál'))}</small></div>`;}).join(''):'<p class="signal-empty">No secondary signals are available.</p>';
    const labels={
      overview:lcopy('Overview','Prehľad','Přehled'),
      statistics:lcopy('Form & surface','Forma & povrch','Forma & povrch'),
      radar:lcopy('Winner model','Model víťaza','Model vítěze'),
      history:lcopy('History / H2H','História / H2H','Historie / H2H')
    };
    const overview=`<div class="match-detail-overview">${winnerWhyBlinqHtml(row,tab)}<div class="dialog-duel-grid">${insightPlayerCard(row,1)}${insightPlayerCard(row,2)}</div><div class="match-overview-context">${renderMotivationPanel(row)}${renderMatchMarketTrend(row)}</div></div>`;
    const statistics=matchDetailSectionAllowed('statistics')?`<div class="match-detail-statistics">${renderMatchStatsPanel(row)}</div>`:matchDetailLockHtml('statistics',labels.statistics);
    const radar=matchDetailSectionAllowed('radar')?`<div class="match-detail-radar"><div class="dialog-section dialog-radar-wrap">${renderRadarComparison(row)}<p class="match-detail-note">${escapeHtml(lcopy('Radar axes use a comparison scale of 0–100, not win probabilities.','Osi radaru používajú porovnávaciu škálu 0–100. Nejde o pravdepodobnosti výhry.','Osy radaru používají srovnávací škálu 0–100. Nejde o pravděpodobnosti výhry.'))}</p></div><div class="dialog-section match-model-signals"><h3>${escapeHtml(lcopy('Winner model signals','Signály modelu víťaza','Signály modelu vítěze'))}</h3>${signalRows}</div></div>`:matchDetailLockHtml('radar',labels.radar);
    const history=matchDetailSectionAllowed('history')?`<div class="match-detail-history">${renderMatchHistoryPanel(row)}</div>`:matchDetailLockHtml('history',labels.history);
    const tabButton=(id,label)=>{
      const locked=id!=='overview'&&!matchDetailSectionAllowed(id);
      const minPlan=locked?matchDetailSectionMinimum(id):'';
      const required=locked?String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase():'';
      return `<button type="button" aria-pressed="${id==='overview'}" class="${id==='overview'?'active ':''}${locked?'is-locked':''}" data-match-tab="${escapeHtml(id)}"${locked?` data-match-locked="1" data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(label)}"`:''}><span>${locked?'🔒 ':''}${escapeHtml(label)}</span>${locked?`<small>${escapeHtml(required)}</small>`:''}</button>`;
    };
    return `<div class="match-detail-shell"><header class="match-detail-head"><div><div class="dialog-eyebrow">${escapeHtml(match.tour)} · ${escapeHtml(match.tournament)}</div><h2>${escapeHtml(match.p1)} <span>vs</span> ${escapeHtml(match.p2)}</h2></div><button class="match-popout-button" type="button" data-match-popout><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 16 16 8M10 8h6v6"/></svg>${escapeHtml(lcopy('Open in new window','Otvoriť v novom okne','Otevřít v novém okně'))}</button></header><div class="dialog-pick match-detail-pick"><div><small>${escapeHtml(lcopy('BlinQ prediction','Predikcia BlinQ','Predikce BlinQ'))}</small><strong>${escapeHtml(match.pick)}</strong></div><div class="dialog-prob">${marketProbability(row)==null?'—':pct(marketProbability(row))}<small>${escapeHtml(lcopy('win probability','šanca na výhru','šance na výhru'))}</small></div></div><nav class="match-detail-tabs" aria-label="${escapeHtml(lcopy('Match analysis sections','Sekcie analýzy zápasu','Sekce analýzy zápasu'))}">${tabButton('overview',labels.overview)}${tabButton('statistics',labels.statistics)}${tabButton('radar',labels.radar)}${tabButton('history',labels.history)}</nav><section class="match-detail-panel active" data-match-panel="overview">${overview}</section><section class="match-detail-panel" data-match-panel="statistics" hidden>${statistics}</section><section class="match-detail-panel" data-match-panel="radar" hidden>${radar}</section><section class="match-detail-panel" data-match-panel="history" hidden>${history}</section>${row?.__liveIntelligenceLoading?`<div id="matchIntelligenceStatus" class="match-intelligence-status is-loading">${escapeHtml(lcopy('Loading live player analytics…','Načítavam analytické dáta hráčov…','Načítám analytická data hráčů…'))}</div>`:row?.__liveIntelligenceFailed?`<div id="matchIntelligenceStatus" class="match-intelligence-status is-error">${escapeHtml(lcopy('Extra live analytics are temporarily unavailable.','Doplnkové analytické dáta sú dočasne nedostupné.','Doplňková analytická data jsou dočasně nedostupná.'))}</div>`:''}</div>`;
  }
  function openMatchPopout(){
    const source=$('dialogContent');if(!source)return;
    // A real same-origin document is essential: CSS links written into an
    // about:blank popup did not trigger stylesheet requests in Chromium.
    // Keep private match content in memory, never in URL or storage.
    const markup=source.innerHTML;
    const w=window.open('/match-popout.html','blinq_match_detail','popup=yes,width=980,height=900,resizable=yes,scrollbars=yes');
    if(!w){showStatus(lcopy('Popup was blocked by the browser.','Prehliadač zablokoval nové okno.','Prohlížeč zablokoval nové okno.'));return;}
    let populated=false;
    const populate=()=>{
      if(populated||w.closed)return;
      try{
        if(w.location.origin!==location.origin)return;
        const host=w.document.querySelector('.match-popout-shell');
        if(!host)return;
        host.innerHTML=markup;
        host.querySelectorAll('[data-match-popout]').forEach(node=>node.remove());
        w.document.documentElement.lang=locale==='cz'?'cs':locale;
        w.document.title='BlinQ · '+lcopy('Match detail','Detail zápasu','Detail zápasu');
        populated=true;
        w.focus();
      }catch{
        // The new window can still be navigating; never modify other origins.
      }
    };
    w.addEventListener('load',populate,{once:true});
    populate();
  }
  function openMatch(m,tab='daily',rowOverride=null,skipLiveHydration=false){
    if(!matchDetailPlanAllowed()){const required=firstMatchDetailUnlockPlan();showUpgradePrompt(required,lcopy('Match detail','Detail zápasu','Detail zápasu'),true);return;}
    const row=rowOverride||m?.raw||m;
    const shouldHydrate=!skipLiveHydration&&!row?.__liveIntelligenceLoaded&&!row?.__liveIntelligenceLoading;
    if(shouldHydrate)row.__liveIntelligenceLoading=true;
    const preservedTab=skipLiveHydration?$('matchDialog')?.querySelector('[data-match-tab].active')?.dataset.matchTab:null;
    $('dialogContent').innerHTML=matchDetailHtml(m,tab,rowOverride);
    const dialog=$('matchDialog');
    dialog.classList.remove('ace-projection-dialog','sg-projection-dialog');
    dialog.querySelectorAll('[data-match-tab]').forEach(button=>button.addEventListener('click',()=>{
      const id=button.dataset.matchTab;
      dialog.querySelectorAll('[data-match-tab]').forEach(node=>{node.classList.toggle('active',node===button);node.setAttribute('aria-pressed',node===button?'true':'false');});
      dialog.querySelectorAll('[data-match-panel]').forEach(panel=>{const active=panel.dataset.matchPanel===id;panel.hidden=!active;panel.classList.toggle('active',active);});
    }));
    if(preservedTab)Array.from(dialog.querySelectorAll('[data-match-tab]')).find(button=>button.dataset.matchTab===preservedTab)?.click();
    dialog.querySelector('[data-match-popout]')?.addEventListener('click',openMatchPopout);
    if(!dialog.open)dialog.showModal();
    if(shouldHydrate)requestLiveMatchIntelligence(row,tab);
  }


  const routeMetaEn={
    predictions:['TENNIS INTELLIGENCE','Dashboard','Daily predictions, model signals and current BlinQ intelligence.'],prime:['ACCA','ACCA','Short-priced favourite selections with strong model probability and data quality.'],top_daily:['CONFIDENCE FIRST','TOP','Strongest daily predictions ranked by model probability and data quality.'],value:['VALUE','Value','Predictions selected for stronger model value with probability, price and data-quality context.'],doubles:['DOUBLES','Doubles','Separate doubles model and team-pair intelligence.'],ace:['ACES + DOUBLE FAULTS','Aces','Top Aces and Double Faults market selections.'],sg:['SETS + GAMES','Sets / Games','Top Sets and Games market selections.'],results:['SETTLED PREDICTIONS','Results','Settled predictions, hit rate, ROI, units and related performance statistics.'],compare:['MATCH COMPARATOR','Compare players','Choose two players, surface and maximum sets. BlinQ compares their current model profile.'],account:['BLINQ MEMBERS','Account','Profile, security, membership and access.'],admin:['BLINQ CONTROL','Admin centrum','Správa modelu, publikovania, prístupov, účtov a obsahu BlinQ.'],how_blinq_works:['LEARN','How BlinQ Works','How the BlinQ workflow turns point-in-time tennis data into probabilities.'],methodology:['LEARN','Methodology','The principles used to keep predictions point-in-time and auditable.'],model_data:['LEARN','Model & Data','What the published feed exposes about data and model state.'],faq:['LEARN','FAQ','Common questions about probabilities, results and model output.'],responsible_use:['LEARN','Responsible Use','Use probabilities as information, never as guarantees.'],terms:['LEGAL','Terms of Use','Rules for using the BlinQ service.'],privacy:['LEGAL','Privacy','How BlinQ works with account and service data.'],cookies:['LEGAL','Cookies','Browser storage, essential functionality and analytics preferences.']
  };
  const routeMetaSk={
    predictions:['TENISOVÁ ANALYTIKA','Prehľad','Denné predikcie, kľúčové modelové signály a aktuálna BlinQ analytika.'],prime:['ACCA','ACCA','Predikcie favoritov s nižším kurzom a silnou modelovou pravdepodobnosťou.'],top_daily:['NAJSILNEJŠIE SIGNÁLY','TOP','Najsilnejšie denné predikcie zoradené podľa pravdepodobnosti modelu a kvality dát.'],value:['MODEL VALUE','Value','Predikcie so zvýšenou modelovou hodnotou a priaznivým pomerom rizika a ceny.'],doubles:['ŠTVORHRA','Štvorhra','Samostatný model štvorhry a inteligencia dvojíc/tímov.'],ace:['ESÁ + DVOJCHYBY','Esá','Najlepšie predikcie pre esá a dvojchyby.'],sg:['SETY + HRY','Sety / hry','Najlepšie predikcie pre sety a počet hier.'],results:['VYHODNOTENÉ PREDIKCIE','Výsledky','Vyhodnotené predikcie, úspešnosť, ROI, jednotky a súvisiace štatistiky výkonu.'],compare:['POROVNÁVAČ','Porovnať hráčov','Vyber dvoch hráčov, povrch a maximálny počet setov. BlinQ porovná ich aktuálny modelový profil.'],account:['BLINQ ČLENSTVO','Účet','Profil, zabezpečenie, členstvo a prístup.'],how_blinq_works:['INFO','Ako funguje BlinQ','Ako BlinQ mení point-in-time tenisové dáta na pravdepodobnosti.'],methodology:['INFO','Metodika','Princípy, ktoré udržujú predikcie point-in-time a auditovateľné.'],model_data:['INFO','Model a dáta','Čo publikovaný feed ukazuje o dátach a stave modelu.'],faq:['INFO','FAQ','Najčastejšie otázky o pravdepodobnostiach, výsledkoch a výstupe modelu.'],responsible_use:['INFO','Zodpovedné používanie','Pravdepodobnosti používaj ako informáciu, nikdy nie ako záruku.'],terms:['LEGAL','Podmienky používania','Pravidlá používania služby BlinQ.'],privacy:['LEGAL','Ochrana súkromia','Ako BlinQ pracuje s údajmi používateľov.'],cookies:['LEGAL','Cookies','Nevyhnutné úložisko, preferencie a analytika.']
  };
  const routeMetaCz={
    predictions:['TENISOVÁ ANALYTIKA','Přehled','Denní predikce, klíčové modelové signály a aktuální BlinQ analytika.'],prime:['ACCA','ACCA','Predikce favoritů s nižším kurzem a silnou modelovou pravděpodobností.'],top_daily:['NEJSILNĚJŠÍ SIGNÁLY','TOP','Nejsilnější denní predikce seřazené podle pravděpodobnosti modelu a kvality dat.'],value:['MODEL VALUE','Value','Predikce se zvýšenou modelovou hodnotou a příznivým poměrem rizika a ceny.'],doubles:['ČTYŘHRA','Čtyřhra','Samostatný model čtyřhry a inteligence dvojic/týmů.'],ace:['ESA + DVOJCHYBY','Esa','Nejlepší predikce pro esa a dvojchyby.'],sg:['SETY + HRY','Sety / hry','Nejlepší predikce pro sety a počet her.'],results:['VYHODNOCENÉ PREDIKCE','Výsledky','Vyhodnocené predikce, úspěšnost, ROI, jednotky a související statistiky výkonu.'],compare:['POROVNÁVAČ','Porovnat hráče','Vyber dva hráče, povrch a maximální počet setů. BlinQ porovná jejich aktuální modelový profil.'],account:['BLINQ ČLENSTVÍ','Účet','Profil, zabezpečení, členství a přístup.'],how_blinq_works:['INFO','Jak funguje BlinQ','Jak BlinQ mění point-in-time tenisová data na pravděpodobnosti.'],methodology:['INFO','Metodika','Principy, které udržují predikce point-in-time a auditovatelné.'],model_data:['INFO','Model a data','Co publikovaný feed ukazuje o datech a stavu modelu.'],faq:['INFO','FAQ','Nejčastější otázky o pravděpodobnostech, výsledcích a výstupu modelu.'],responsible_use:['INFO','Zodpovědné používání','Pravděpodobnosti používej jako informaci, nikdy ne jako záruku.'],terms:['LEGAL','Podmínky používání','Pravidla používání služby BlinQ.'],privacy:['LEGAL','Ochrana soukromí','Jak BlinQ pracuje s údaji uživatelů.'],cookies:['LEGAL','Cookies','Nezbytné úložiště, preference a analytika.']
  };
  const routeMeta=locale==='sk'?{...routeMetaEn,...routeMetaSk}:locale==='cz'?{...routeMetaEn,...routeMetaCz}:routeMetaEn;
  routeMeta.bracket=['',lcopy('Tournament draw','Pavúk turnaja','Pavouk turnaje'),''];
  document.querySelector('.reference-navigation [data-route="results"]')?.insertAdjacentHTML('afterend',`
    <a href="#bracket" data-route="bracket" class="nav-icon-link nav-icon-bracket" data-nav-tooltip="${routeMeta.bracket[1]}" aria-label="${routeMeta.bracket[1]}">
      <svg class="nav-icon-svg" viewBox="0 0 32 32" aria-hidden="true" focusable="false">
        <path d="M12 5h8v3a4 4 0 0 1-8 0V5Zm0 1.5H9v1a3.5 3.5 0 0 0 3.5 3.5M20 6.5h3v1a3.5 3.5 0 0 1-3.5 3.5M16 12v5m-7 5v-5h14v5M5 27v-5h8v5m6 0v-5h8v5"></path>
      </svg>
    </a>`);


  function wireDashboardSearch(){
    const input=$('dashboardSearch');if(!input||input.dataset.wired==='1')return;input.dataset.wired='1';
    input.addEventListener('input',()=>{state.dashboardSearch=input.value||'';state.dailyHubExpanded=false;renderDailyHub();});
    input.addEventListener('keydown',event=>{if(event.key==='Escape'){input.value='';state.dashboardSearch='';renderDailyHub();input.blur();}});
  }

  function wireDailyHub(){
    const hub=$('dailyHub');
    if(!hub) return;
    // Assign handlers to the current host node rather than relying on a one-time
    // addEventListener guard. Some runtime redraws can replace/re-hydrate the host
    // while preserving data attributes, leaving a visually live panel without its
    // old listener. Reassigning the properties is idempotent and keeps every redraw clickable.
    hub.dataset.wired='1';
    hub.onchange=event=>{
      if(event.target?.id==='dailyHubTournamentFilter'){state.dailyHubTournament=event.target.value||'';state.dailyHubExpanded=false;renderDailyHub();return;}
    };
    hub.onclick=event=>{
      const target=event.target instanceof Element?event.target:null;
      if(!target)return;
      const tab=target.closest('[data-daily-hub-tab]');
      if(tab){
        // ELITE can inspect ordered locked placeholders. Opening a locked
        // category never grants its predictions; clicking a lock upsells.
        if(tab.dataset.upgradePlan&&accountPlan()!=='elite'){
          showAccessHint(tab,tab.dataset.upgradePlan,tab.dataset.upgradeSection||'SEE ALL',true);return;
        }
        state.dailyHubTab=tab.dataset.dailyHubTab;state.dailyHubExpanded=false;renderDailyHub();return;
      }
      const lockedRow=target.closest('tr.hub-row-locked[data-upgrade-plan]');
      if(lockedRow){
        showAccessHint(lockedRow,lockedRow.dataset.upgradePlan,lockedRow.dataset.upgradeSection||'SEE ALL',true);return;
      }
      const detailLock=target.closest('[data-detail-locked]');
      if(detailLock){showAccessHint(detailLock,detailLock.dataset.upgradePlan||firstMatchDetailUnlockPlan(),detailLock.dataset.upgradeSection||lcopy('Match detail','Detail zápasu','Detail zápasu'),true);return;}
      if(target.closest('#dailyHubExpand')){ const ent=dailyHubEntitlement(state.dailyHubTab); if(ent.see_all!==true&&accountPlan()!=='elite'){ const expand=target.closest('#dailyHubExpand');const plan=state.dailyHubTab==='board'?'legend':firstDailyHubUnlockPlan(state.dailyHubTab,0,true);const label=state.dailyHubTab==='board'?'BlinQ Board':lcopy('Full daily offer','Celá denná ponuka','Celá denní nabídka');showAccessHint(expand,plan,label,true); return; } state.dailyHubExpanded=!state.dailyHubExpanded; renderDailyHub(); return; }
      const row=target.closest('tr[data-hub-event]');
      if(row){
        const key=String(row.dataset.hubEvent||'');
        let current=dailyHubRows(state.dailyHubTab).find(r=>eventKey(r)===key);
        if(!current){const found=findRowByEventId(key);current=found?.row||null;}
        if(!current){
          const pools=[state.feed?.upcoming,state.feed?.daily_picks,state.feed?.board_upcoming,state.feed?.board_results];
          current=pools.flatMap(items=>Array.isArray(items)?items:[]).find(r=>eventKey(r)===key)||null;
        }
        if(current){
          const sourceTab=state.dailyHubTab==='see_all'?String(current?._hub_source||''):state.dailyHubTab;
          if(sourceTab==='ace'||sourceTab==='ace_winner'||sourceTab==='double_faults'){
            if(aceProjectionDetailAvailable(current))openAceProjection(current);
            return;
          }
          if(sourceTab==='games'||sourceTab==='sets'){
            openSgProjection(current,sourceTab);
            return;
          }
          openMatch(normalize(current),sourceTab||state.dailyHubTab,current);
        }
      }
    };
  }

  function setRoute(route,push=true){ if(route==='top200')route='predictions'; if(!routeMeta[route]) route='predictions'; if(route==='results'&&!resultsAccessAllowed()){const source=document.querySelector('.reference-navigation [data-route="results"]')||document.querySelector('#mobileTabs [data-route="results"]')||document.body;const plan=firstResultsUnlockPlan();showAccessHint(source,plan,lcopy('Results','Výsledky','Výsledky'),true);if(location.hash==='#results')history.replaceState(null,'','#predictions');route='predictions';} if(route==='admin'&&!isAdminAccount()) route='predictions'; document.body.classList.toggle('blinq-home',route==='predictions'); document.body.classList.toggle('blinq-admin',route==='admin'); document.body.classList.toggle('blinq-route',route!=='predictions'&&route!=='admin'); document.body.classList.toggle('blinq-compare',route==='compare'); const section=dashboardSectionKeys.includes(route)?dashboardSectionConfig(route):null; if(section&&route!=='predictions'&&route!=='results'&&elementAccess(section.sidebar_element)!=='active'&&state.route!=='admin'){const source=document.querySelector(`[data-route="${CSS.escape(route)}"]`)||document.body;showAccessHint(source,firstUnlockPlan(route,0,true),section.label||route,true);route='predictions';} if(route==='admin') state.previewPlan=null; const routeChanged=state.route!==route;state.route=route;renderCookieConsent(false);if(routeChanged)state.page=0;const meta=routeMeta[route]; const overview=route==='predictions'; const routeHeading=$('routeHeading'); if(routeHeading) routeHeading.hidden=overview; const pageEyebrow=$('pageEyebrow'),pageSubtitle=$('pageSubtitle'); if(pageEyebrow){pageEyebrow.textContent=meta[0];pageEyebrow.hidden=route==='results'||route==='compare';} $('pageTitle').textContent=meta[1]; if(pageSubtitle){pageSubtitle.textContent=meta[2];pageSubtitle.hidden=route==='results'||route==='compare';} const topbar=document.querySelector('.dashboard-topbar'); if(topbar) topbar.classList.toggle('overview-mode',overview); $('predictionsView').hidden=!overview; $('routePanel').hidden=overview; const prepared=state._feedShellJustRendered===true;state._feedShellJustRendered=false; if(!prepared)renderNavigation(); if(overview){renderPredictions();if(!prepared)renderMarketSections();renderDailyHub();if(!prepared)renderDashboardResultsPreview();applyAccessStates();} else renderRoute(route); if(push&&location.hash!==`#${route}`) history.pushState(null,'',`#${route}`); window.BlinqUI.routeChanged(route,push); updateLanguageLinks(); document.title=`${meta[1]} · BlinQ`; if(route!=='admin')translatePublicDom(document.body); }

  function metricCards(items){ return `<div class="metric-cards">${items.map(([label,value,note])=>`<div class="metric-card"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong><span>${escapeHtml(note||'')}</span></div>`).join('')}</div>`; }
  function issuedMarketPublications(row){
    return (Array.isArray(row?.market_publications)?row.market_publications:[]).filter(p=>{
      const runtimeSettled=p?.result?.runtime_source==='match_status_snapshot';
      return p&&p.result&&!p.excluded_reason&&(Boolean(p.issued_at)||runtimeSettled);
    });
  }
  const publicResultSections=new Set(['top_daily','prime','value','doubles','ace','ace_winner','double_faults','sets','games']);
  const publicResultMarkets=new Set(['aces','most_aces','double_faults']);
  function isPublicResultPublication(publication){
    if(!publication||typeof publication!=='object')return false;
    const section=String(publication.section||'').trim().toLowerCase();
    const market=String(publication.market||'').trim().toLowerCase();
    return publicResultSections.has(section)||publicResultMarkets.has(market);
  }
  function publicResultPublications(row){
    return issuedMarketPublications(row).filter(isPublicResultPublication);
  }
  function isProjectionPublication(publication){return ['aces','most_aces','double_faults','sets','games'].includes(String(publication?.market||publication?.projection_metric||'').toLowerCase())||['projection_only','priced_projection'].includes(String(publication?.price_status||'').toLowerCase());}
  function publicationMatchesResultCategory(publication,category='all'){
    if(String(category).includes(','))return String(category).split(',').some(c=>publicationMatchesResultCategory(publication,c));
    if(category==='all')return true;
    if(category==='sg')return ['sets','games'].includes(String(publication?.section||''));
    if(category==='winners')return String(publication?.market||'match_winner').toLowerCase()==='match_winner'&&String(publication?.section||'').toLowerCase()!=='doubles';
    if(category==='ace')return String(publication?.market||'')==='aces';
    if(category==='ace_winner')return String(publication?.market||'')==='most_aces';
    if(category==='double_faults')return String(publication?.market||'')==='double_faults';
    return String(publication?.section||'')===category;
  }
  function normalizeResultPlayerName(value){
    return String(value||'').normalize('NFKD').replace(/[\u0300-\u036f]/g,'').replace(/[^a-zA-Z0-9]+/g,' ').trim().toLowerCase();
  }
  function resultPickIdentity(publication,row){
    const p1=row?.player1||{},p2=row?.player2||{};
    const p1Id=String(p1?.id||''),p2Id=String(p2?.id||'');
    const ids=[publication?.selection_id,publication?.pick_id,publication?.winner_id].map(v=>String(v||'')).filter(Boolean);
    let sideById='';
    for(const id of ids){if(p1Id&&id===p1Id){sideById='p1';break;}if(p2Id&&id===p2Id){sideById='p2';break;}}
    const text=String(publication?.selection||publication?.pick||publication?.prediction||'').trim();
    const nt=normalizeResultPlayerName(text),n1=normalizeResultPlayerName(p1?.name),n2=normalizeResultPlayerName(p2?.name);
    const sideByText=nt&&n1&&nt===n1?'p1':nt&&n2&&nt===n2?'p2':'';
    const side=sideById||sideByText||'';
    const conflict=Boolean(sideById&&sideByText&&sideById!==sideByText);
    const name=side==='p1'?String(p1?.name||text||'—'):side==='p2'?String(p2?.name||text||'—'):(text||'—');
    return {side,name,conflict,selectionId:ids[0]||'',rawText:text};
  }
  function projectionResultTypeLabel(publication){
    const metric=String(publication?.projection_metric||publication?.market||'').toLowerCase();
    return ({
      aces:lcopy('ACES','ESÁ','ESA'),
      most_aces:lcopy('MOST ACES','VIAC ES','VÍCE ES'),
      double_faults:lcopy('DOUBLE FAULTS','DVOJCHYBY','DVOJCHYBY'),
      sets:lcopy('SETS','SETY','SETY'),
      games:lcopy('GAMES','GAMY','GEMY'),
    })[metric]||String(metric||'PROJECTION').replaceAll('_',' ').toUpperCase();
  }
  function projectionResultSelectionText(publication,fallback='—'){
    const metric=String(publication?.projection_metric||publication?.market||'').toLowerCase();
    const selection=String(publication?.selection||fallback||'—').trim();
    if(metric==='most_aces')return `${selection} · ${lcopy('Most aces','Viac es','Více es')}`;
    const unit=projectionResultUnitLabel(publication);
    const localized=selection.replace(/Double Faults/gi,lcopy('Double Faults','dvojchyby','dvojchyby')).replace(/Aces/gi,lcopy('Aces','esá','esa')).replace(/Games/gi,lcopy('Games','gamy','gemy')).replace(/Sets/gi,lcopy('Sets','sety','sety'));
    // An archived explicit contract wins over direction inferred from a projection.
    // Only remove identical repeated suffixes, never a different line or side.
    const parts=localized.split(/\s*[·|]\s*/);
    const unique=parts.filter((part,i)=>!parts.slice(0,i).some(previous=>previous.trim().toLowerCase()===part.trim().toLowerCase()));
    const cleaned=unique.join(' · ').replace(/(\b(?:Over|Under)\s+\d+(?:[.,]\d+)?\s+[^·]+?)\s*·\s*\1$/i,'$1');
    const explicit=cleaned.match(/\b(Over|Under)\s+\d+(?:[.,]\d+)?\s+.+$/i);
    if(explicit)return cleaned.endsWith(' · '+explicit[0])&&cleaned.slice(0,-explicit[0].length-3).toLowerCase().endsWith(explicit[0].toLowerCase())?cleaned.slice(0,-explicit[0].length-3):cleaned;
    const rawLine=metric==='games'?publication?.reference_projection:publication?.market_line??publication?.line??publication?.threshold;
    const line=rawLine==null?NaN:Number(rawLine);
    const direction=String(publication?.projection_direction||'').toLowerCase();
    const projected=publication?.projection==null?NaN:Number(publication.projection);
    const side=['over','high'].includes(direction)?'Over':['under','low'].includes(direction)?'Under':Number.isFinite(projected)&&Number.isFinite(line)?(projected>=line?'Over':'Under'):'';
    if(side&&Number.isFinite(line)&&['aces','double_faults','games'].includes(metric)){
      const player=['aces','double_faults'].includes(metric)&&selection!=='—'?selection+' · ':'';
      return `${player}${side} ${line.toFixed(1)} ${unit}`;
    }
    return cleaned;
  }
  function projectionResultUnitLabel(publication){
    const metric=String(publication?.projection_metric||publication?.market||'').toLowerCase();
    return ({aces:lcopy('aces','esá','esa'),most_aces:lcopy('aces','esá','esa'),double_faults:lcopy('double faults','dvojchyby','dvojchyby'),sets:lcopy('sets','sety','sety'),games:lcopy('games','gamy','gemy')})[metric]||'';
  }
  function projectionResultNumber(value,publication,digits=1){
    const numberValue=value==null?NaN:Number(value);if(!Number.isFinite(numberValue))return '—';
    const unit=projectionResultUnitLabel(publication);const rendered=numberValue.toFixed(Number.isInteger(numberValue)?0:digits);
    return unit?`${rendered} ${unit}`:rendered;
  }
  function projectionResultProjectionText(publication){
    const metric=String(publication?.projection_metric||publication?.market||'').toLowerCase();
    if(metric==='sets'){
      const totalSets=setsTotalProjectionValue(publication);
      if(Number.isFinite(totalSets))return `${totalSets.toFixed(2)} ${projectionResultUnitLabel(publication)}`;
    }
    return projectionResultNumber(publication?.projection,publication,1);
  }
  function projectionResultActualText(publication){
    const result=publication?.result||{};
    // Number(null) === 0: unknown source counts must never render as real zeroes.
    const number=value=>value===null||value===undefined||value===''||typeof value==='boolean'?NaN:Number(value);
    const actual=number(result?.actual_count),opponent=number(result?.opponent_actual_count);
    if(!Number.isFinite(actual))return '—';
    const metric=String(publication?.projection_metric||publication?.market||'').toLowerCase();
    const primary=projectionResultNumber(actual,publication,1);
    if(['aces','most_aces','double_faults'].includes(metric)){
      return `${primary} · ${lcopy('opponent','súper','soupeř')} ${Number.isFinite(opponent)?projectionResultNumber(opponent,publication,1):'—'}`;
    }
    return primary;
  }
  function resultCategoryLabel(value){if(String(value).includes(',')){
    const order=orderedResultCategories();
    return String(value).split(',').sort((a,b)=>{
      const aIndex=order.indexOf(a),bIndex=order.indexOf(b);
      return (aIndex<0?order.length:aIndex)-(bIndex<0?order.length:bIndex);
    }).map(resultCategoryLabel).join(', ');
  }
  const en=({all:'All published',prime:'ACCA',top_daily:'TOP',value:'Value',doubles:'Doubles',ace:'Aces',aces:'Aces',ace_winner:'More Aces',double_faults:'Double Faults',sg:'Sets & Games',sets:'Sets',games:'Games',model:'Model'})[value]||String(value||'').replaceAll('_',' ');if(locale==='sk')return ({'All published':'Všetky publikované','TOP':'TOP','Doubles':'Štvorhra','Aces':'Esá','More Aces':'Viac es','Double Faults':'Dvojchyby','Sets & Games':'Sety a gamy','Sets':'Sety','Games':'Gamy','Model':'Model'})[en]||en;if(locale==='cz')return ({'All published':'Všechny publikované','TOP':'TOP','Doubles':'Čtyřhra','Aces':'Esa','More Aces':'Více es','Double Faults':'Dvojchyby','Sets & Games':'Sety a gamy','Sets':'Sety','Games':'Gamy','Model':'Model'})[en]||en;return en;}
  function publicationOutcome(publication){
    const result=publication?.result||{};
    const raw=String(result?.status||result?.outcome||result?.settlement||result?.result||'').trim().toLowerCase();
    const reason=String(result?.reason||result?.void_reason||result?.settlement_reason||'').trim();
    const isVoid=result?.void===true||result?.is_void===true||['void','push','cancelled','canceled','postponed','walkover','walk over','w/o','retired','ret','abandoned','interrupted','suspended','no_action'].includes(raw);
    if(isVoid)return {kind:'void',reason:reason||raw||'void'};
    if(result?.correct===true)return {kind:'win',reason:''};
    if(result?.correct===false)return {kind:'loss',reason:''};
    return {kind:'pending',reason:''};
  }
  function resultVoidLabel(reason=''){
    const value=String(reason||'').trim().toLowerCase();
    if(value==='aces_equal')return lcopy('TIE','REMÍZA','REMÍZA');
    if(value.includes('retir')||value.includes('incomplete')||value==='ret')return lcopy('RETIREMENT','SKREČ','SKREČ');
    // W/O, cancellations and other non-played results have one public label.
    // Only a verified in-progress retirement stays separate as SKREČ.
    return 'VOID';
  }
  function dateOnlyAddDays(value,days){
    const match=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value||'').trim());
    if(!match)return '';
    const d=new Date(Date.UTC(Number(match[1]),Number(match[2])-1,Number(match[3])+Number(days||0)));
    return `${d.getUTCFullYear()}-${String(d.getUTCMonth()+1).padStart(2,'0')}-${String(d.getUTCDate()).padStart(2,'0')}`;
  }
  // The Results filters call these repeatedly while scanning the same ledger.
  // Keep formatters stable; both use the original Bratislava timezone/options.
  const bratislavaBoundaryFormatter=new Intl.DateTimeFormat('en-GB',{
    timeZone:'Europe/Bratislava',year:'numeric',month:'2-digit',day:'2-digit',
    hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'
  });
  const bratislavaBettingDayFormatter=new Intl.DateTimeFormat('en-GB',{
    timeZone:'Europe/Bratislava',year:'numeric',month:'2-digit',day:'2-digit',
    hour:'2-digit',hourCycle:'h23'
  });
  function bratislavaBoundaryTimestamp(value,hour=6){
    const match=/^(\d{4})-(\d{2})-(\d{2})$/.exec(String(value||'').trim());
    if(!match)return NaN;
    const target=Date.UTC(Number(match[1]),Number(match[2])-1,Number(match[3]),Number(hour)||0,0,0,0);
    const formatter=bratislavaBoundaryFormatter;
    let guess=target;
    for(let pass=0;pass<3;pass++){
      const parts=Object.fromEntries(formatter.formatToParts(new Date(guess)).filter(p=>p.type!=='literal').map(p=>[p.type,p.value]));
      const represented=Date.UTC(Number(parts.year),Number(parts.month)-1,Number(parts.day),Number(parts.hour),Number(parts.minute),Number(parts.second));
      const delta=represented-target;
      if(Math.abs(delta)<1000)break;
      guess-=delta;
    }
    return guess;
  }
  function bratislavaBettingDayKey(value=Date.now(),hour=6){
    const date=value instanceof Date?value:new Date(value);
    if(Number.isNaN(date.getTime()))return '';
    const formatter=bratislavaBettingDayFormatter;
    const parts=Object.fromEntries(formatter.formatToParts(date).filter(p=>p.type!=='literal').map(p=>[p.type,p.value]));
    let key=`${parts.year}-${parts.month}-${parts.day}`;
    if(Number(parts.hour)<Number(hour||0))key=dateOnlyAddDays(key,-1);
    return key;
  }
  function resultPublicationBettingDay(row,publication){
    const explicit=String(
      publication?.betting_day
      ||publication?.issued_snapshot?.betting_day
      ||row?.betting_day
      ||row?.betting?.betting_day
      ||''
    ).trim();
    if(/^\d{4}-\d{2}-\d{2}$/.test(explicit))return explicit;
    return bratislavaBettingDayKey(row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0,6);
  }
  function resultBetIdentity(row,publication,defaultMarket='match_winner'){
    const betting=row?.betting&&typeof row.betting==='object'?row.betting:{};
    const event=String(row?.event_id||row?.id||row?.match_id||'').trim();
    let market=String(
      publication?.market||publication?.projection_metric||betting?.market||row?.market||defaultMarket||''
    ).trim().toLowerCase();
    if(['top200','top','prime','value','daily'].includes(market))market='match_winner';
    // Cohort membership is about the *issued player and market*, never the
    // archive's optional parser-specific projection_scope/metric metadata.
    // The frozen O/U contract is still graded and deduplicated separately.
    const selection=String(
      publication?.selection_id||betting?.selection_id||row?.selection_id
      ||publication?.pick_id||row?.pick_id
      ||publication?.winner_id||row?.winner_id
      ||publication?.selection||row?.pick||row?.selection||''
    ).trim().toLowerCase();
    return event&&market&&selection?[event,market,selection].join('::'):'';
  }
  function currentBettingDayPublishedKeys(now=Date.now()){
    const currentDay=bratislavaBettingDayKey(now,6),keys=new Set();
    const sources=[
      ['daily_picks','match_winner'],
      ['top_daily_picks','match_winner'],['prime_picks','match_winner'],
      ['value_picks','match_winner'],['doubles_picks','match_winner'],
      ['ace_picks','aces'],['sg_picks','']
    ];
    sources.forEach(([feedKey,defaultMarket])=>{
      const rows=Array.isArray(state.feed?.[feedKey])?state.feed[feedKey]:[];
      rows.forEach(row=>{
        const scheduled=row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0;
        if(bratislavaBettingDayKey(scheduled,6)!==currentDay)return;
        const pubs=(Array.isArray(row?.market_publications)?row.market_publications:[])
          .filter(p=>p&&typeof p==='object'&&String(p.publication_status||'published')==='published');
        const contracts=pubs.length?pubs:[row];
        contracts.forEach(p=>{
          const key=resultBetIdentity(row,p,defaultMarket);
          if(key)keys.add(key);
        });
      });
    });
    return keys;
  }
  function resultPublicationMatchesWindow(row,publication,filters,now=Date.now(),todayKeys=null,recentBounds=null){
    const window=String(filters?.window||'all');
    if(window==='today'&&filters?.bettingDay===false){
      const scheduled=row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0;
      return bratislavaBettingDayKey(scheduled,0)===bratislavaBettingDayKey(now,0);
    }
    if(window==='today'){
      const scheduled=row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0;
      if(bratislavaBettingDayKey(scheduled,6)!==bratislavaBettingDayKey(now,6))return false;
      // Admin Results is the entire verified published ledger for this betting day.
      // A later refresh may replace the daily offer, so comparing old settled
      // results against only the CURRENT offer silently drops historical picks.
      // Other plans retain the existing current-offer entitlement cohort gate.
      if(isAdminAccount()){
        // Both the scheduled match and its immutable issuance betting day
        // must belong to Today; a stale/corrupt older issuance is not today's pick.
        return resultPublicationBettingDay(row,publication)===bratislavaBettingDayKey(now,6);
      }
      const key=resultBetIdentity(row,publication,'match_winner');
      const cohort=todayKeys||currentBettingDayPublishedKeys(now);
      return !!key&&cohort.has(key);
    }
    const ts=new Date(row?.scheduled_at||row?.date||0).getTime();
    if(window==='custom'){
      const from=String(filters?.dateFrom||'').trim(),to=String(filters?.dateTo||'').trim();
      const bettingDay=filters?.bettingDay!==false;
      const fromTs=from?(bettingDay?bratislavaBoundaryTimestamp(from,6):bratislavaBoundaryTimestamp(from,0)):null;
      const toTsExclusive=to?(bettingDay?bratislavaBoundaryTimestamp(dateOnlyAddDays(to,1),6):bratislavaBoundaryTimestamp(dateOnlyAddDays(to,1),0)):null;
      if(fromTs!==null&&(!Number.isFinite(ts)||ts<fromTs))return false;
      if(toTsExclusive!==null&&(!Number.isFinite(ts)||ts>=toTsExclusive))return false;
      return true;
    }
    const windowDays=Number(window);
    if(Number.isFinite(windowDays)&&windowDays>0&&filters?.bettingDay!==false){
      const day=recentBounds?null:bratislavaBettingDayKey(now,6);
      const from=recentBounds?recentBounds[0]:bratislavaBoundaryTimestamp(dateOnlyAddDays(day,1-Math.ceil(windowDays)),6);
      const until=recentBounds?recentBounds[1]:bratislavaBoundaryTimestamp(dateOnlyAddDays(day,1),6);
      return Number.isFinite(ts)&&ts>=from&&ts<until;
    }
    return !(Number.isFinite(windowDays)&&windowDays>0)
      ||(Number.isFinite(ts)&&ts>=now-windowDays*86400000);
  }
  function filteredResults(filtersOverride=null){
    const filters=filtersOverride||state.resultsFilters||{},now=Date.now();
    // A single Results render shares this exact filter pass between summary
    // and table. Other callers/scopes use their original authorization path.
    if(typeof resultsRenderFilteredRows!=='undefined'&&Array.isArray(resultsRenderFilteredRows)
       &&filters===state.resultsFilters)return resultsRenderFilteredRows;
    const category=normalizedResultsCategory(filters.category||'all');
    const todayKeys=String(filters?.window||'all')==='today'?currentBettingDayPublishedKeys(now):null;
    // Resolve the identical 06:00-to-06:00 range once per filter pass,
    // not once per result/publication (especially the default 30 days).
    const windowDays=Number(filters?.window);
    const recentBounds=Number.isFinite(windowDays)&&windowDays>0&&filters?.bettingDay!==false
      ?(()=>{const day=bratislavaBettingDayKey(now,6);
        return [bratislavaBoundaryTimestamp(dateOnlyAddDays(day,1-Math.ceil(windowDays)),6),
          bratislavaBoundaryTimestamp(dateOnlyAddDays(day,1),6)];})()
      :null;
    return (state.feed.results||[]).filter(row=>{
      if(filters.tour&&String(row?.tour||'').toUpperCase()!==filters.tour)return false;
      // "All surfaces" really means all settled published rows. Unknown/missing
      // surface metadata must never hide a valid historical result.
      if(filters.surface){const raw=String(row?.surface||'').toLowerCase();const mapped=raw==='indoor_hard'?'hard':raw;if(mapped!==filters.surface)return false;}
      const pubs=publicResultPublications(row)
        .filter(authorizedResultPublication)
        .filter(p=>resultPublicationMatchesWindow(row,p,filters,now,todayKeys,recentBounds))
        .filter(p=>publicationOutcome(p).kind!=='pending');
      if(!pubs.length)return false;
      return category==='all'||pubs.some(p=>publicationMatchesResultCategory(p,category));
    });
  }
  function resultsHistoryHours(){
    const raw=state.feed?.entitlements?.results_history_hours;
    if(raw===null||raw===undefined||raw==='ALL')return null;
    const n=Number(raw);if(Number.isFinite(n)&&n>0)return n;
    const plan=accountPlan();return plan==='rookie'?24:plan==='pro'?48:null;
  }
  function resultsAccessAllowed(plan=accountPlan()){
    if(String(plan||'').toLowerCase()==='admin')return true;
    return elementAccess('SIDEBAR_RESULTS',plan)==='active';
  }
  function firstResultsUnlockPlan(){
    for(const id of membershipHierarchy){if(state.ui?.plans?.[id]?.enabled!==false&&elementAccess('SIDEBAR_RESULTS',id)==='active')return id;}
    return 'goat';
  }
  function resultsLockedCard(){
    if(resultsServerAccessMismatch())return `<div class="results-access-lock" role="status"><span aria-hidden="true">ℹ</span><div><strong>${escapeHtml(lcopy('Results temporarily unavailable','Výsledky sú dočasne nedostupné','Výsledky jsou dočasně nedostupné'))}</strong><p>${escapeHtml(lcopy('Access could not be verified. Try refreshing the page.','Prístup sa momentálne nepodarilo overiť. Skús obnoviť stránku.','Přístup nyní nelze ověřit. Zkus obnovit stránku.'))}</p></div></div>`;
    const minPlan=firstResultsUnlockPlan();
    const required=String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
    return `<div class="results-access-lock" data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(lcopy('Results','Výsledky','Výsledky'))}"><span aria-hidden="true">🔒</span><div><small>${escapeHtml(lcopy('LOCKED SECTION','UZAMKNUTÁ SEKCIA','UZAMČENÁ SEKCE'))}</small><strong>${escapeHtml(lcopy('Results','Výsledky','Výsledky'))}</strong><p>${escapeHtml(lcopy(`Available from ${required}`,`Dostupné od: ${required}`,`Dostupné od: ${required}`))}</p></div></div>`;
  }
  function shortRangeDate(value){const parts=String(value||'').split('-');return parts.length===3?`${Number(parts[2])}. ${Number(parts[1])}. ${parts[0].slice(-2)}`:'—';}
  function resultsMobileScopeLabel(filters,periodLabel=''){
    const member=({rookie:'FREE',pro:'PRO',elite:'ELITE',legend:'LEGEND',goat:'GOAT'})[String(filters?.membership||'')]||'';
    const category=filters?.category==='all'?'':resultCategoryLabel(filters?.category||'all');
    return [member,category,periodLabel].filter(Boolean).join(' · ')
      ||resultCategoryLabel(filters?.category||'all');
  }
  function renderResultsFilters(){
    const rows=state.feed.results||[],filters=state.resultsFilters||{},hours=resultsHistoryHours();
    filters.category=normalizedResultsCategory(filters.category||'all');
    const resultCategories=availableResultCategories();
    const tours=[...new Set(rows.map(r=>String(r?.tour||'').toUpperCase()).filter(Boolean))].sort();
    const surfaces=[...new Set(rows.map(r=>{const v=String(r?.surface||'').toLowerCase();return v==='indoor_hard'?'hard':v;}).filter(v=>v&&v!=='unknown'))].sort();
    const option=(value,label,selected)=>`<option value="${escapeHtml(value)}"${value===selected?' selected':''}>${escapeHtml(label)}</option>`;
    const fixedDays=hours?hours/24:null;
    const fixedLabel=hours?(hours===24?lcopy('Last 24 hours','Posledných 24 hodín','Posledních 24 hodin'):hours===48?lcopy('Last 48 hours','Posledných 48 hodín','Posledních 48 hodin'):lcopy(`Last ${fixedDays} days`,`Posledných ${fixedDays} dní`,`Posledních ${fixedDays} dní`)):'';
    const todayOption=['today',lcopy('Today','Dnes','Dnes')];
    const periodOptions=hours
      ?[todayOption,[String(fixedDays),fixedLabel]]
      :[todayOption,['all',publicText('All time')],['1',publicText('24 hours')],['2',lcopy('48 hours','48 hodín','48 hodin')],['3',lcopy('3 days','3 dni','3 dny')],['7',publicText('7 days')],['10',lcopy('10 days','10 dní','10 dní')],['14',lcopy('14 days','14 dní','14 dní')],['30',publicText('30 days')],['90',publicText('90 days')],['365',lcopy('365 days','365 dní','365 dní')],['custom',lcopy('Custom range','Vlastné obdobie','Vlastní období')]];
    if(!periodOptions.some(([value])=>value===String(state.resultsFilters.window||''))){
      state.resultsFilters.window=hours?String(fixedDays):'30';
      state.resultsFilters.dateFrom='';
      state.resultsFilters.dateTo='';
    }
    // The collapsed mobile control must identify the *actual result scope*.
    // "All published" is only a market category; it is not the ALL-membership tier.
    const periodLabel=periodOptions.find(([value])=>value===String(filters.window||'all'))?.[1]||'';
    const mobileFilterLabel=resultsMobileScopeLabel(filters,periodLabel);
    return `<section class="results-filter-shell">
      <button class="results-mobile-filter-toggle" type="button" data-results-filter-toggle aria-expanded="false">
        <span class="results-mobile-filter-title"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 5h16l-6.2 7.1v5.7l-3.6 1.7v-7.4z"></path></svg><strong>${escapeHtml(lcopy('Filters','Filtre','Filtry'))}</strong></span>
        <span class="results-mobile-filter-current">${escapeHtml(mobileFilterLabel)}<i aria-hidden="true"></i></span>
      </button>
      <div class="results-filter-bar results-filter-bar-v683">
      <div class="results-filter-field"><span>${escapeHtml(publicText('Category'))}</span><span class="select-shell"><select id="resultsCategory" class="results-category-compat">${resultCategories.map(v=>option(v,resultCategoryLabel(v),filters.category||'all')).join('')}</select><details class="results-category-picker"><summary>${escapeHtml(resultCategoryLabel(filters.category||'all'))}</summary><div class="results-category-options">${resultCategories.map(v=>`<label><input type="checkbox" data-result-category="${v}" ${String(filters.category||'all').split(',').includes(v)?'checked':''}><span>${escapeHtml(resultCategoryLabel(v))}</span></label>`).join('')}</div></details></span></div>
      <label class="results-filter-field"><span>${escapeHtml(publicText('Tour'))}</span><span class="select-shell"><select id="resultsTour">${option('',publicText('All Tours'),filters.tour||'')}${tours.map(v=>option(v,v,filters.tour||'')).join('')}</select><i aria-hidden="true"></i></span></label>
      <label class="results-filter-field"><span>${escapeHtml(publicText('Surface'))}</span><span class="select-shell"><select id="resultsSurface">${option('',publicText('All Surfaces'),filters.surface||'')}${surfaces.map(v=>option(v,v.replaceAll('_',' '),filters.surface||'')).join('')}</select><i aria-hidden="true"></i></span></label>
      <label class="results-filter-field"><span>${escapeHtml(publicText('Period'))}</span><span class="select-shell"><select id="resultsWindow">${periodOptions.map(([v,l])=>option(v,l,filters.window||periodOptions[0][0])).join('')}</select><i aria-hidden="true"></i></span></label>
      ${hours?'':`<div class="results-filter-field results-range-field"><span>Od – do</span><button id="resultsDateRange" type="button" aria-haspopup="dialog">${filters.dateFrom?escapeHtml(shortRangeDate(filters.dateFrom)+' – '+shortRangeDate(filters.dateTo||filters.dateFrom)):'Vybrať obdobie'} <span aria-hidden="true">▦</span></button><input id="resultsDateFrom" type="hidden" value="${escapeHtml(filters.dateFrom||'')}"><input id="resultsDateTo" type="hidden" value="${escapeHtml(filters.dateTo||'')}"></div><label class="results-betting-day-toggle" title="${escapeHtml(lcopy('Selected dates run from 06:00 to 06:00 Europe/Bratislava','Vybrané dátumy sa počítajú od 06:00 do 06:00 Europe/Bratislava','Vybraná data se počítají od 06:00 do 06:00 Europe/Bratislava'))}"><input id="resultsBettingDay" type="checkbox" ${filters.bettingDay!==false?'checked':''}><span><strong>Betting day</strong><small>06:00–06:00</small></span></label>`}
      ${isAdminAccount()?`<fieldset class="results-member-levels"><legend>Výkon podľa členstva</legend>${[['','Všetky'],['rookie','FREE'],['pro','PRO'],['elite','ELITE'],['legend','LEGEND'],['goat','GOAT']].map(([value,label])=>`<label><input type="radio" name="resultsMembership" value="${value}" ${String(filters.membership||'')===value?'checked':''}>${label}</label>`).join('')}</fieldset>`:''}
      </div>
    </section>`;
  }
  function canonicalResultPublicationKey(row,publication,index=0){
    // Old ledgers may contain the same public bet under more than one lifecycle
    // key (for example before/after betting-day identity was introduced). Results
    // are a semantic view: one event + market/projection + selection = one row.
    const eventId=String(row?.event_id||row?.id||row?.match_id||'').trim();
    const market=String(publication?.market||'match_winner').trim().toLowerCase();
    const scope=String(publication?.projection_scope||'').trim().toLowerCase();
    const metric=String(publication?.projection_metric||'').trim().toLowerCase();
    const selection=String(publication?.selection_id||publication?.selection||'').trim().toLowerCase();
    // Player total O/U lines are distinct immutable wagers even for the same
    // player and event. Do not collapse Over 4.5 with Under 5.5.
    const totalContract=String(publication?.price_contract||'').toLowerCase()==='player_total_ou'
      ?'::'+String(publication?.ou_side||'').toLowerCase()+'::'+String(publication?.market_line??'')
      :'';
    if(eventId&&selection)return `${eventId}::${market}::${scope}::${metric}::${selection}${totalContract}`;
    const p1=String(row?.player1?.id||row?.player1?.name||'').trim().toLowerCase();
    const p2=String(row?.player2?.id||row?.player2?.name||'').trim().toLowerCase();
    const players=[p1,p2].filter(Boolean).sort().join('::');
    const scheduled=String(row?.scheduled_at||'').trim();
    if((scheduled||players)&&selection)return `${scheduled}::${players}::${market}::${scope}::${metric}::${selection}${totalContract}`;
    return String(publication?.selection_key||publication?.publication_key||`${scheduled}::${players}::${publication?.section||''}::${selection||index}`);
  }
  function effectiveMemberResultRule(plan,tab){
    const server=state.feed?.member_result_rules?.[plan]?.[tab];
    if(!server)return null;
    // Admin cohort comparisons must never exceed either the server's
    // entitlement snapshot or the currently loaded Admin display rule.
    // This closes the discrepancy between a changed Admin UI and stale
    // server totals without widening public access or editing the ledger.
    const cfg=state.ui?.dashboard?.daily_hub?.tabs?.[tab];
    const local=cfg?.plans?.[plan];
    if(!cfg||!local)return server;
    const display=String(local.display_state||'active').toLowerCase();
    if(cfg.enabled===false||local.tab_enabled===false||display!=='active')
      return {...server,enabled:false,display_state:'hidden',visible_picks:0};
    const serverCount=String(server.visible_picks).toUpperCase()==='ALL'?Infinity:Math.max(0,Number(server.visible_picks)||0);
    const localCount=String(local.visible_rows??'ALL').toUpperCase()==='ALL'?Infinity:Math.max(0,Number(local.visible_rows)||0);
    // A locally disabled zero-row market must not be revived by stale
    // server-side active row overrides from an older Admin snapshot.
    if(localCount===0&&!Object.values(local.row_overrides||{}).some(v=>String(v).toLowerCase()==='active'))
      return {...server,enabled:false,display_state:'hidden',visible_picks:0};
    const cap=Math.min(serverCount,localCount);
    const overrides={...(server.row_overrides||{})};
    for(const [slot,value] of Object.entries(local.row_overrides||{})){
      if(['hidden','blurred'].includes(String(value).toLowerCase()))overrides[slot]=String(value).toLowerCase();
    }
    return {...server,visible_picks:Number.isFinite(cap)?cap:'ALL',row_overrides:overrides};
  }
  function memberResultCohort(plan,bettingDayFilter=''){
    // Select from the full daily pool before settlement, time and category filters.
    // Current membership rules model historical access; they are not user allocations.
    if(!isAdminAccount()||!plan)return null;
    const rules=state.feed?.member_result_rules?.[plan];
    if(!rules)return new Map();
    const groups=new Map(),seen=new Set();
    const add=(row,p)=>{
      const market=String(p.market||'').toLowerCase();
      const section=({aces:'ace',most_aces:'ace_winner',double_faults:'double_faults',sets:'sets',games:'games'})[market]||p.section;
      const tab=section==='top_daily'?'daily':section;
      const day=resultPublicationBettingDay(row,p),key=resultBetIdentity(row,p,section==='ace'?'aces':section==='double_faults'?'double_faults':'match_winner');
      if(!day||!key||!rules[tab])return;
      if(bettingDayFilter&&(day!==bettingDayFilter||bratislavaBettingDayKey(row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0,6)!==bettingDayFilter))return;
      const identity=day+'|'+tab+'|'+key;if(seen.has(identity))return;seen.add(identity);
      const group=day+'|'+tab;if(!groups.has(group))groups.set(group,[]);
      groups.get(group).push({key,p,tab,day});
    };
    // The issued daily pool defines the tier's 1st/2nd/... positions, not
    // the arrival order of completed Results in the archive. Seed it FIRST.
    // Settled rows only fill missing historical identities after the offer.
    [['daily_picks','top_daily'],['top_daily_picks','top_daily'],['prime_picks','prime'],['value_picks','value'],['doubles_picks','doubles'],['ace_picks','ace'],['sg_picks','sg']].forEach(([feedKey,section])=>{
      (state.feed[feedKey]||[]).forEach((row,rowIndex)=>{
        const publications=Array.isArray(row?.market_publications)?row.market_publications:[];
        const pubs=publications.filter(p=>p&&typeof p==='object'
          &&String(p.publication_status||'published')==='published'
          &&Boolean(p.issued_at));
        if(pubs.length){pubs.forEach(p=>add(row,{...p,offer_position:p.offer_position||row.offer_position||rowIndex+1}));return;}
        // An offer row (or projection) without a confirmed pre-match issuance
        // is not a published pick. It must not inflate the ELITE denominator.
        // Older flat issued rows are supported only with explicit issuance.
        if(publications.length)return;
        // VIAC ES display-only leader bridges inherit the ESÁ issued timestamp
        // but were never independently issued. A genuine issued publication
        // above always takes precedence over stale row-level display hints.
        if(row?.ace_winner_issued===false||String(row?.price_status||'').toLowerCase()==='projection_only')return;
        const issuedAt=row?.issued_at||row?.published_at||row?.betting?.issued_at;
        if(!issuedAt||String(row?.publication_status||'published')!=='published')return;
        const market=row.market||(section==='ace'?'aces':section==='sg'?'':'match_winner');
        add(row,{...row,section:market==='most_aces'?'ace_winner':market==='double_faults'?'double_faults':market==='sets'?'sets':market==='games'?'games':section,
          selection_id:row.betting?.selection_id||row.selection_id||row.pick_id,
          market,offer_position:row.offer_position||rowIndex+1,
          issued_at:issuedAt});
      });
    });
    (state.feed.results||[]).forEach(row=>publicResultPublications(row).forEach(p=>add(row,p)));
    // Keep the unique wager key for the sample denominator, but retain
    // the granting category. A TOP grant must never unlock an otherwise
    // hidden ACCA publication sharing the same event/market/selection.
    const allowed=new Map();
    const hash=text=>{let h=2166136261;for(const ch of text){h^=ch.charCodeAt(0);h=Math.imul(h,16777619);}return h>>>0;};
    for(const pool of groups.values()){
      const rule=effectiveMemberResultRule(plan,pool[0].tab);
      if(!rule.enabled||rule.display_state!=='active')continue;
      pool.sort((a,b)=>(Date.parse(a.p.issued_at)||Infinity)-(Date.parse(b.p.issued_at)||Infinity)||(Number(a.p.offer_position)||Infinity)-(Number(b.p.offer_position)||Infinity)||a.key.localeCompare(b.key));
      const all=String(rule.visible_picks).toUpperCase()==='ALL';
      const limit=all?pool.length:Math.max(0,Number(rule.visible_picks)||0);
      const sample=rule.selection_mode==='stable_random'&&!all?new Set(pool.slice(0,10).map(x=>[hash(plan+'|'+x.day+'|'+x.tab+'|'+x.key),x.key]).sort((a,b)=>a[0]-b[0]||a[1].localeCompare(b[1])).slice(0,limit).map(x=>x[1])):null;
      pool.forEach((item,i)=>{
        const override=rule.row_overrides?.[String(i+1)];
        if(override==='active'||(!['hidden','blurred'].includes(override)&&(all||(sample?sample.has(item.key):i<limit)))){
          if(!allowed.has(item.key))allowed.set(item.key,new Set());
          allowed.get(item.key).add(item.tab);
        }
      });
    }
    return allowed;
  }
  const STATS_MARKET_TABS={daily:'top_daily',prime:'prime',value:'value',ace:'ace',ace_winner:'ace_winner',
    double_faults:'double_faults',doubles:'doubles',games:'games',sets:'sets'};
  function statsExcludedSections(){
    const tabs=state.ui?.dashboard?.daily_hub?.tabs||{};
    return new Set(Object.entries(STATS_MARKET_TABS).filter(([tab])=>{
      const cfg=tabs[tab];
      return cfg?.enabled===false||cfg?.exclude_from_stats===true;
    }).map(([,section])=>section));
  }
  function resultPublicationStatsSection(p){
    const section=String(p?.section||'').trim().toLowerCase();
    const market=String(p?.market||'').trim().toLowerCase();
    return section||({aces:'ace',most_aces:'ace_winner',double_faults:'double_faults',sets:'sets',games:'games'}[market]||'');
  }
  function statsHaveExcludedMarkets(){return statsExcludedSections().size>0;}
  function settledPublishedEntries(rows,category='all',filters=null,statsOnly=false){
    // The internal Admin KPI "winners" cohort is not a user-selectable Results
    // category. Do not normalize it to "all", which mixes projection results
    // into winner ROI. Member-facing filters remain strictly allowlisted.
    if(!(isAdminAccount()&&!state.previewPlan&&!filters&&category==='winners'))
      category=normalizedResultsCategory(category);
    const specific=String(category).includes(',')||['prime','top_daily','value','doubles','ace','ace_winner','double_faults','sets','games','winners'].includes(category);
    const unique=new Map();
    const cohort=memberResultCohort(filters?.membership);
    const now=Date.now();
    const todayKeys=String(filters?.window||'all')==='today'?currentBettingDayPublishedKeys(now):null;
    const excluded=statsOnly?statsExcludedSections():null;
    (rows||[]).forEach(row=>{
      const pubs=publicResultPublications(row)
        .filter(authorizedResultPublication)
        .filter(p=>!filters||resultPublicationMatchesWindow(row,p,filters,now,todayKeys))
        .filter(p=>!specific&&category!=='sg'?true:publicationMatchesResultCategory(p,category))
        // Exclude opted-out categories only for STATS, before deduplication;
        // the immutable Results table continues to show every publication.
        .filter(p=>!excluded||!excluded.has(resultPublicationStatsSection(p)))
        .filter(p=>category!=='winners'||String(row?.prediction_family||'').toLowerCase()!=='doubles')
        .filter(p=>publicationOutcome(p).kind!=='pending');
      pubs.forEach((publication,index)=>{
        const key=canonicalResultPublicationKey(row,publication,index);
        const market=String(publication.market||'').toLowerCase();
        const categoryTag=({aces:'ace',most_aces:'ace_winner',double_faults:'double_faults',sets:'sets',games:'games'})[market]
          ||String(publication.section||'');
        // Admin membership comparisons use an additional, historical daily
        // cohort. When the published tier explicitly grants ALL rows with no
        // overrides, that cohort must not hide already-settled publications
        // whose legacy offer identity is incomplete. The Results feed itself
        // has already passed the server's publication/access checks.
        const tab=categoryTag==='top_daily'?'daily':categoryTag;
        const rule=cohort?effectiveMemberResultRule(filters.membership,tab):null;
        const allVisible=rule?.enabled===true
          &&rule.display_state==='active'
          &&String(rule.visible_picks).toUpperCase()==='ALL'
          &&Object.keys(rule.row_overrides||{}).length===0;
        if(cohort){
          // The current Admin category rule is authoritative, even for ALL.
          // Disabled/hidden/blurred markets must never borrow another tab's
          // membership identity or enter Results, ROI, or the settled sample.
          if(rule?.enabled!==true||rule.display_state!=='active')return;
          const key=resultBetIdentity(row,publication);
          if(!allVisible&&!cohort.get(key)?.has(tab))return;
        }
        const current=unique.get(key);
        if(!current){
          unique.set(key,{row,publication,categories:categoryTag?[categoryTag]:[]});
        }else{
          if(categoryTag&&!current.categories.includes(categoryTag))current.categories.push(categoryTag);
          if(new Date(publication.issued_at)<new Date(current.publication.issued_at)){
            current.row=row;
            current.publication=publication;
          }
        }
      });
    });
    return [...unique.values()].sort((a,b)=>new Date(b.row?.scheduled_at||0)-new Date(a.row?.scheduled_at||0));
  }
  function approvedLocalAceResultOdds(publication){
    // Equal flat-1u Results/ROI treatment for frozen BlinQ local Aces O/U.
    // The original source/Telegram price and settlement are never rewritten.
    if(String(publication?.market||'').toLowerCase()!=='aces'
      ||String(publication?.price_contract||'').toLowerCase()!=='player_total_ou'
      ||!['over','under'].includes(String(publication?.ou_side||'').toLowerCase())
      ||publication?.market_line==null||!Number.isFinite(Number(publication.market_line))
      ||Number(publication.market_line)<0||!publication?.selection_id
      ||!['priced_projection','projection_only'].includes(String(publication?.price_status||'').toLowerCase())
      ||Number.isFinite(verifiedAceProviderOdds(publication)))return NaN;
    const issued=Date.parse(String(publication?.issued_at||''));
    if(!Number.isFinite(issued)||issued<Date.parse('2026-11-01T05:00:00Z'))return NaN;
    const frozen=publication?.odds==null?NaN:Number(publication.odds);
    if(publication?.price_basis==='local_aces_statistical_v1'
      &&Number.isFinite(frozen)&&frozen>=1.60&&frozen<=1.80)return frozen;
    if(publication?.price_basis&&publication.price_basis!=='local_aces_statistical_v1')return NaN;
    const local=publication?.statistical_ace_odds==null?NaN:Number(publication.statistical_ace_odds);
    return Number.isFinite(local)&&local>=1.60&&local<=1.80?local:NaN;
  }
  function resultVisibleOdds(publication){
    const actual=publication?.odds==null?NaN:Number(publication.odds);
    const normalized=String(publication?.market||'').toLowerCase()==='aces'?Number(publication?.statistical_ace_odds):NaN;
    if(Number.isFinite(normalized)&&normalized>=1.60&&normalized<=1.80)return normalized;
    if(Number.isFinite(actual)&&actual>1)return actual;
    const synthetic=publication?.historical_display_placeholder_odds==null?NaN:Number(publication.historical_display_placeholder_odds);
    const legacyAces=String(publication?.market||'').toLowerCase()==='aces';
    const issued=Date.parse(String(publication?.issued_at||publication?.scheduled_at||publication?.date||''));
    const historicalEligible=!legacyAces||(Number.isFinite(issued)&&issued<Date.parse('2026-11-01T05:00:00Z'));
    if(historicalEligible&&publication?.historical_display_placeholder_source==='synthetic_illustrative_not_bookmaker'
      &&Number.isFinite(synthetic)&&synthetic>=1.50&&synthetic<=1.70)return synthetic;
    return projectionIndicativeOdds(publication);
  }
  function resultVisibleUnits(publication,outcome,odds){
    if(outcome.kind==='void')return 0;
    const localAceOdds=approvedLocalAceResultOdds(publication);
    if(Number.isFinite(localAceOdds)&&localAceOdds>=1.60&&localAceOdds<=1.80
      &&['win','loss'].includes(outcome.kind))
      return outcome.kind==='win'?localAceOdds-1:-1;
    const stake=publication?.result?.staked_units==null?NaN:Number(publication.result.staked_units);
    const profit=publication?.result?.profit_units==null?NaN:Number(publication.result.profit_units);
    if(Number.isFinite(stake)&&stake>0&&Number.isFinite(profit))return profit;
    if(Number.isFinite(odds)&&odds>1&&['win','loss'].includes(outcome.kind))
      return outcome.kind==='win'?odds-1:-1;
    return NaN;
  }
  function localResultMetrics(rows,category,filters=null){
    const entries=settledPublishedEntries(rows,category,filters);
    // Preserve the full Results sample, and recompute STATS before deduplication
    // when any market is globally OFF or independently excluded from STATS.
    const metricEntries=statsHaveExcludedMarkets()?settledPublishedEntries(rows,category,filters,true):entries;
    const graded=metricEntries.filter(({publication})=>['win','loss'].includes(publicationOutcome(publication).kind));
    const wins=graded.filter(({publication})=>publicationOutcome(publication).kind==='win').length;
    const voids=metricEntries.filter(({publication})=>publicationOutcome(publication).kind==='void').length;
    const aceDfCategory=!filters?.membership&&(category==='ace'||category==='double_faults');
    let stake=0,profit=0,oddsTotal=0,oddsSample=0,unitSample=0,roiOddsSum=0,roiOddCount=0,ledgerDiscrepancies=0;
    for(const {publication} of graded){
      const localAceQuote=approvedLocalAceResultOdds(publication);
      if(Number.isFinite(localAceQuote)){
        // Treat frozen BlinQ Aces quotes as ordinary 1u Results stakes in
        // every membership/category/date filter, not just the Aces-only tab.
        const gain=publicationOutcome(publication).kind==='win'?localAceQuote-1:-1;
        profit+=gain;stake+=1;unitSample++;oddsTotal+=localAceQuote;
        oddsSample++;roiOddsSum+=localAceQuote;roiOddCount++;
        continue;
      }
      // ACES/DF Results use the same normalized-or-real quote shown in the table.
      // This is a 1u display performance calculation and does not rewrite ledger settlement.
      if(aceDfCategory){
        const displayOdds=aceDfResultKpiOdds(publication);
        if(!Number.isFinite(displayOdds)||displayOdds<=1)continue;
        const outcome=publicationOutcome(publication);
        const units=outcome.kind==='win'?displayOdds-1:-1;
        oddsTotal+=displayOdds;
        oddsSample++;
        stake+=1;
        profit+=units;
        unitSample++;
        roiOddsSum+=displayOdds;
        roiOddCount++;
        continue;
      }

      // Filtered Results compare every settled quoted pick on the same 1u basis.
      // profit_units is already the displayed unit result; legacy staked_units can
      // carry a different scale (for example 100) and must not dilute filter ROI.
      const rawOdds=publication?.odds==null?NaN:Number(publication.odds);
      const actualOdds=rawOdds;
      const status=String(publication?.price_status||'').trim().toLowerCase();
      const market=String(publication?.market||'').trim().toLowerCase();
      // Match backend Results ledger: Most Aces is also a priced_projection
      // market. A legacy/non-frozen 'priced' row must never enter its ROI.
      const projectionMarket=['aces','most_aces','double_faults','sets','games'].includes(market);
      const priced=projectionMarket?status==='priced_projection':['','priced','priced_projection'].includes(status);
      if(!priced||!Number.isFinite(actualOdds)||actualOdds<=1)continue;
      oddsTotal+=actualOdds;
      oddsSample++;
      if(!filters?.membership&&String(publication?.section||'').toLowerCase()==='prime')continue;
      const realStake=publication?.result?.staked_units==null?NaN:Number(publication.result.staked_units);
      const realProfit=publication?.result?.profit_units==null?NaN:Number(publication.result.profit_units);
      if(!Number.isFinite(realStake)||realStake<=0||!Number.isFinite(realProfit))continue;
      stake+=1;
      profit+=realProfit;
      unitSample++;
      roiOddsSum+=actualOdds;
      roiOddCount++;
      const expected=publicationOutcome(publication).kind==='win'
        ?(actualOdds-1)*realStake:-realStake;
      if(Math.abs(realProfit-expected)>.01)ledgerDiscrepancies++;
    }
    const sample=graded.length;
    const draws=metricEntries.filter(({publication})=>String(publication?.market||'')==='most_aces'&&publicationOutcome(publication).reason==='aces_equal').length;
    return {
      wins,losses:Math.max(0,sample-wins),voids,draws,sample,
      hit:sample?wins/sample:null,avgOdds:oddsSample?oddsTotal/oddsSample:null,
      roi:stake?profit/stake:null,profit,stake,oddsSample,unitSample,
      roiAvgOdds:roiOddCount?roiOddsSum/roiOddCount:null,ledgerDiscrepancies,
      aceDfNormalizedKpis:aceDfCategory,
    };
  }
  function resultLiveMaxOddsHtml(publication,publishedOdds,outcome){
    if(outcome?.kind!=='win')return '';
    const result=publication?.result&&typeof publication.result==='object'?publication.result:{};
    if(String(result.first_set_outcome||'').trim().toLowerCase()!=='loss')return '';
    const peak=Number(result.max_live_odds);
    const base=Number(publishedOdds);
    if(!Number.isFinite(peak)||peak<=1||!Number.isFinite(base)||base<=1||peak<=base+0.005)return '';
    return `<small class="result-live-max">MAX ${peak.toFixed(2)}</small>`;
  }

  // Admin-only monthly report. Calculations are read-only and based on the
  // settled, authorized, deduplicated publication ledger (not display quotes).
  const MONTHLY_SECTIONS=[
    ['top_daily','TOP'],['prime','ACCA'],['value','VALUE'],
    ['doubles','Štvorhra'],['ace','Esá'],['ace_winner','Viac es'],['double_faults','Dvojchyby'],
    ['sets','Sety'],['games','Gamy']
  ];

  const MONTHLY_LEVELS=[
    ['all','Všetky'],['rookie','FREE'],['pro','PRO'],
    ['elite','ELITE'],['legend','LEGEND'],['goat','GOAT']
  ];
  function monthlyPerformanceState(){
    if(!state.monthlyPerformance){
      const today=bratislavaBettingDayKey(Date.now(),6);
      state.monthlyPerformance={from:today.slice(0,7)+'-01',to:today,level:'all',view:'overview',fullscreen:false,sections:MONTHLY_SECTIONS.map(([key])=>key),
        tour:'',surface:'',minOdds:'',maxOdds:'',outcomes:['win','loss','void']};
    }
    return state.monthlyPerformance;
  }
  function monthlyMonthEnd(month,today=bratislavaBettingDayKey(Date.now(),0)){
    if(!/^\d{4}-(0[1-9]|1[0-2])$/.test(String(month)))return 0;
    const [year,numberMonth]=month.split('-').map(Number);
    const total=new Date(Date.UTC(year,numberMonth,0)).getUTCDate();
    const current=String(today||'').slice(0,7);
    return month>current?0:month===current?Math.min(total,Number(String(today).slice(8,10))||0):total;
  }
  function monthlySelectedDay(month,day,today=bratislavaBettingDayKey(Date.now(),6)){
    const match=String(day||'').match(/^(\d{4}-\d{2})-(\d{2})$/);
    const last=monthlyMonthEnd(month,today);
    return match&&match[1]===month&&Number(match[2])>=1&&Number(match[2])<=last?String(day):'';
  }
  // Date filters operate on the existing 06:00–06:00 Bratislava betting days.
  function monthlyValidDate(value){
    if(!/^\d{4}-(0[1-9]|1[0-2])-([0-2]\d|3[01])$/.test(String(value||'')))return false;
    const date=new Date(value+'T00:00:00Z');
    return Number.isFinite(date.getTime())&&date.toISOString().slice(0,10)===value;
  }
  function monthlyReportPeriod(selection=monthlyPerformanceState(),today=bratislavaBettingDayKey(Date.now(),6)){
    // Older month/day state is still accepted by historical browser fixtures.
    const month=/^\d{4}-(0[1-9]|1[0-2])$/.test(selection.month)?selection.month:today.slice(0,7);
    const end=monthlyMonthEnd(month,today),legacyDay=monthlySelectedDay(month,selection.day,today);
    const from=selection.from??(legacyDay||month+'-01');
    const to=selection.to??(legacyDay||(end?month+'-'+String(end).padStart(2,'0'):month+'-01'));
    const valid=monthlyValidDate(from)&&monthlyValidDate(to)&&from<=to&&to<=today;
    return {from,to,valid,legacyFuture:selection.from==null&&month>today.slice(0,7)};
  }
  function monthlyRangeDays(from,to){
    const start=Date.parse(from+'T00:00:00Z'),end=Date.parse(to+'T00:00:00Z');
    if(!Number.isFinite(start)||!Number.isFinite(end)||start>end)return [];
    const dates=[];
    for(let t=start;t<=end;t+=86400000)dates.push(new Date(t).toISOString().slice(0,10));
    return dates;
  }
  function monthlyRecordDay(row){
    return bratislavaBettingDayKey(row?.scheduled_at||row?.date||row?.start_time||row?.start_at||0,6);
  }
  function monthlyMetricRows(membership=''){
    const selection=monthlyPerformanceState(),today=bratislavaBettingDayKey(Date.now(),6);
    const period=monthlyReportPeriod(selection,today);
    if(!period.valid)return [];
    const categories=MONTHLY_SECTIONS.map(([key])=>key).filter(key=>selection.sections.includes(key));
    if(!categories.length)return [];
    const resultCategory=categories.length===MONTHLY_SECTIONS.length?'all':categories.join(',');
    const filters={category:resultCategory,window:'custom',dateFrom:period.from,
      dateTo:period.to,bettingDay:true,
      tour:selection.tour,surface:selection.surface,membership};
    // Identical category, authorization, stats-exclusion and deduplication path
    // to the Results table/KPI; selecting a market happens BEFORE deduplication.
    const entries=settledPublishedEntries(filteredResults(filters),resultCategory,filters,statsHaveExcludedMarkets());
    const selected=new Set(categories);
    const allowedOutcomes=new Set(selection.outcomes);
    const min=selection.minOdds===''?null:Number(selection.minOdds);
    const max=selection.maxOdds===''?null:Number(selection.maxOdds);
    return entries.filter(({row,publication,categories})=>{
      // Use exactly the same current-day issuance gate as Results → Dnes.
      // In particular, a 00:00–05:59 match belongs to the prior betting day.
      if(monthlyRecordDay(row)===today&&
         !resultPublicationMatchesWindow(row,publication,{window:'today',bettingDay:true}))return false;
      if(!categories.some(c=>selected.has(c)))return false;
      const outcome=publicationOutcome(publication).kind;
      if(!allowedOutcomes.has(outcome))return false;
      const odds=publication.odds==null?NaN:Number(publication.odds);
      if(min!==null&&(!Number.isFinite(odds)||odds<min))return false;
      if(max!==null&&(!Number.isFinite(odds)||odds>max))return false;
      return true;
    });
  }
  function monthlyFinancialRecord(publication,membership='',category='all'){
    const outcome=publicationOutcome(publication).kind;
    const local=approvedLocalAceResultOdds(publication);
    if(Number.isFinite(local)&&['win','loss'].includes(outcome))
      return {profit:outcome==='win'?local-1:-1,stake:1,priced:true,odds:local};
    if(outcome==='void')return {profit:0,stake:0,priced:false};
    if(!['win','loss'].includes(outcome))return null;
    // The Aces/DF-only Results view uses its approved local quote, not a
    // generic projection placeholder. Keep its standalone cohort identical.
    if(!membership&&['ace','double_faults'].includes(category)){
      const displayOdds=aceDfResultKpiOdds(publication);
      return Number.isFinite(displayOdds)&&displayOdds>1
        ?{profit:outcome==='win'?displayOdds-1:-1,stake:1,priced:true,odds:displayOdds}:null;
    }
    const odds=publication.odds==null?NaN:Number(publication.odds);
    const status=String(publication.price_status||'').toLowerCase();
    const projection=['aces','double_faults','sets','games'].includes(String(publication.market||'').toLowerCase());
    if(!(projection?status==='priced_projection':['','priced','priced_projection'].includes(status))
      ||!Number.isFinite(odds)||odds<=1)return null;
    const stake=publication.result?.staked_units==null?NaN:Number(publication.result.staked_units);
    const profit=publication.result?.profit_units==null?NaN:Number(publication.result.profit_units);
    if(!Number.isFinite(stake)||stake<=0||!Number.isFinite(profit))return null;
    // profit_units is already the canonical 1u gain in Results, even when
    // a legacy raw staked_units field is larger than one. No second division.
    if(!membership&&String(publication.section||'').toLowerCase()==='prime')return null;
    return {profit,stake:1,priced:true,odds};
  }

  function monthlyMetricSummary(entries,membership='',category='all'){
    const all=entries.map(item=>({...item,outcome:publicationOutcome(item.publication).kind,
      financial:monthlyFinancialRecord(item.publication,membership,category)}));
    const wins=all.filter(x=>x.outcome==='win').length;
    const losses=all.filter(x=>x.outcome==='loss').length;
    const voids=all.filter(x=>x.outcome==='void').length;
    const priced=all.filter(x=>x.financial?.priced);
    const excluded=all.filter(x=>['win','loss'].includes(x.outcome)&&!x.financial?.priced).length;
    const profit=priced.reduce((sum,x)=>sum+x.financial.profit,0);
    const n=priced.length;
    // Match Results' quoted-odds sample independently of ROI staking eligibility.
    const quoteOdds=all.map(x=>{
      if(!['win','loss'].includes(x.outcome))return NaN;
      const local=approvedLocalAceResultOdds(x.publication);
      if(Number.isFinite(local))return local;
      if(!membership&&['ace','double_faults'].includes(category))return aceDfResultKpiOdds(x.publication);
      const p=x.publication,odds=p.odds==null?NaN:Number(p.odds);
      const status=String(p.price_status||'').trim().toLowerCase();
      const projection=['aces','double_faults','sets','games'].includes(String(p.market||'').toLowerCase());
      return (projection?status==='priced_projection':['','priced','priced_projection'].includes(status))
        &&Number.isFinite(odds)&&odds>1?odds:NaN;
    }).filter(value=>Number.isFinite(value)&&value>1);
    const avg=quoteOdds.length?quoteOdds.reduce((sum,odds)=>sum+odds,0)/quoteOdds.length:null;
    const daily=new Map();
    priced.forEach(item=>{
      const day=monthlyRecordDay(item.row);
      daily.set(day,(daily.get(day)||0)+item.financial.profit);
    });
    return {all,wins,losses,voids,priced,excluded,profit,n,
      roi:n?profit/n*100:null,avg,daily};
  }
  function renderMonthlyPerformance(){
    const s=monthlyPerformanceState(),today=bratislavaBettingDayKey(Date.now(),6);
    const period=monthlyReportPeriod(s,today),{from,to}=period;
    const daysWithResults=period.valid?monthlyRangeDays(from,to):[];
    const days=daysWithResults.length,singleDay=days===1;
    const spansMonths=from.slice(0,7)!==to.slice(0,7);
    const spansYears=from.slice(0,4)!==to.slice(0,4);
    const dayLabel=date=>Number(date.slice(-2))+'.'+
      (spansMonths?' '+Number(date.slice(5,7))+'.'+(spansYears?' '+date.slice(0,4):''):'');
    const rangeLabel=from===to?from:from+' – '+to;
    const currentLevel=MONTHLY_LEVELS.some(([id])=>id===s.level)?s.level:'all';
    const fmt=(value,d=2)=>Number(value).toLocaleString('sk-SK',
      {minimumFractionDigits:d,maximumFractionDigits:d});
    const signed=value=>(value>0?'+':'')+fmt(value);
    // Reconcile 2-decimal daily displays to the rounded cumulative total.
    // Never round the underlying settlement, ROI or chart input.
    const roundUnits=value=>Math.sign(value)*Math.round((Math.abs(value)+1e-9)*100)/100;
    const option=(value,label,current)=>'<option value="'+escapeHtml(value)+'"'+
      (value===current?' selected':'')+'>'+escapeHtml(label)+'</option>';
    const tours=[...new Set((state.feed.results||[]).map(r=>String(r.tour||'').toUpperCase()).filter(Boolean))].sort();
    const surfaces=[...new Set((state.feed.results||[]).map(r=>String(r.surface||'').toLowerCase()
      .replace('indoor_hard','hard')).filter(Boolean))].sort();
    // Cohorts express current access rules projected onto historical publications,
    // not distinct member wagers. They overlap and must never be added together.
    const selectedSections=MONTHLY_SECTIONS.map(([key])=>key).filter(key=>s.sections.includes(key));
    const resultCategory=selectedSections.length===MONTHLY_SECTIONS.length?'all':selectedSections.join(',');
    const levelData=MONTHLY_LEVELS.map(([id,label])=>({
      id,label,available:id==='all'||Boolean(state.feed?.member_result_rules?.[id])
    })).map(level=>({
      ...level,metrics:level.available?monthlyMetricSummary(monthlyMetricRows(level.id==='all'?'':level.id),level.id==='all'?'':level.id,resultCategory):null
    }));
    const active=levelData.find(item=>item.id===currentLevel)||levelData[0];
    const m=active.metrics;
    // Live self-check against the Results KPI for the exact same betting day,
    // membership, section and surface. Mismatches stay visible to Admin.
    const auditEnabled=Boolean(m)&&period.valid&&from<=today&&to>=today&&selectedSections.length>0
      &&s.minOdds===''&&s.maxOdds===''&&s.outcomes.length===3;
    const auditFilters=auditEnabled?{
      category:resultCategory,window:'today',bettingDay:true,
      tour:s.tour,surface:s.surface,membership:currentLevel==='all'?'':currentLevel
    }:null;
    const auditResults=auditFilters
      ?localResultMetrics(filteredResults(auditFilters),resultCategory,auditFilters):null;
    const auditRows=auditResults?m.all.filter(item=>monthlyRecordDay(item.row)===today):[];
    const auditWin=auditRows.filter(item=>item.outcome==='win').length;
    const auditLoss=auditRows.filter(item=>item.outcome==='loss').length;
    const auditVoid=auditRows.filter(item=>item.outcome==='void').length;
    const auditProfit=m?.daily.get(today)||0;
    const auditMatched=!auditResults||(auditWin===auditResults.wins&&auditLoss===auditResults.losses
      &&auditVoid===auditResults.voids&&Math.abs(auditProfit-auditResults.profit)<.005);
    const auditText=auditResults?(auditMatched?'Overené: ':'Rozdiel vo výpočte: ')
      +'Report '+auditWin+'/'+auditLoss+'/'+auditVoid+' · '+(auditProfit>=0?'+':'')+auditProfit.toFixed(2)+' u'
      +' | Výsledky '+auditResults.wins+'/'+auditResults.losses+'/'+auditResults.voids
      +' · '+(auditResults.profit>=0?'+':'')+auditResults.profit.toFixed(2)+' u':'';
    const reportMode=s.view==='report'&&active.id!=='all'&&active.available;
    const fullscreen=reportMode&&s.fullscreen===true;
    const showAdvanced=s.filtersExpanded===true||(s.filtersExpanded==null&&!reportMode);
    let running=0;
    const values=daysWithResults.map(date=>{
      running+=m?.daily.get(date)||0;
      return running;
    });
    const low=Math.min(0,...values),high=Math.max(0,...values);
    const span=Math.max(1,high-low),chartY=v=>163-(v-low)/span*137;
    const zero=chartY(0).toFixed(1);
    const positions=values.map((v,index)=>[
      daysWithResults.length===1?380:48+(index/(daysWithResults.length-1))*682,chartY(v)
    ]);
    const path=positions.map(([x,y],index)=>(index?'L':'M')+x.toFixed(1)+' '+y.toFixed(1)).join(' ');
    const lastPoint=positions[positions.length-1];
    const area=positions.length&&!singleDay?path+' L'+lastPoint[0].toFixed(1)+' '+zero+' L48 '+zero+' Z':'';
    const gridLines=Array.from({length:5},(_,index)=>{
      const value=low+span*index/4,y=chartY(value).toFixed(1);
      return '<line x1="48" y1="'+y+'" x2="730" y2="'+y+'" class="monthly-chart-grid"/>'+
        '<text x="36" y="'+(Number(y)+3).toFixed(1)+'" text-anchor="end" class="monthly-axis-label">'+
        escapeHtml(fmt(value,1))+'</text>';
    }).join('');
    const middleDay=days>4?Math.ceil(days/2):0;
    const chart=m&&m.n&&days
      ?'<svg viewBox="0 0 760 194" role="img" aria-label="'+(singleDay?'Profit za deň '+escapeHtml(from):'Kumulatívny profit od '+escapeHtml(from)+' do '+escapeHtml(to))+'">'+
        '<defs><linearGradient id="monthlyProfitArea" x1="0" y1="0" x2="0" y2="1">'+
        '<stop offset="0%" stop-color="#2df2ad" stop-opacity=".26"/>'+
        '<stop offset="100%" stop-color="#2df2ad" stop-opacity=".012"/></linearGradient>'+
        '<linearGradient id="monthlyLossArea" x1="0" y1="0" x2="0" y2="1">'+
        '<stop offset="0%" stop-color="#f5a24c" stop-opacity=".05"/>'+
        '<stop offset="100%" stop-color="#f5a24c" stop-opacity=".27"/></linearGradient>'+
        '<clipPath id="monthlyAboveZero"><rect x="0" y="0" width="760" height="'+zero+'"/></clipPath>'+
        '<clipPath id="monthlyBelowZero"><rect x="0" y="'+zero+'" width="760" height="'+(194-Number(zero)).toFixed(1)+'"/></clipPath></defs>'+
        gridLines+'<line x1="48" x2="730" y1="'+zero+'" y2="'+zero+'" class="monthly-zero-line"/>'+
        '<path d="'+area+'" class="monthly-profit-area" clip-path="url(#monthlyAboveZero)"/>'+
        '<path d="'+area+'" class="monthly-loss-area" clip-path="url(#monthlyBelowZero)"/>'+
        '<path d="'+path+'" class="monthly-profit-line" clip-path="url(#monthlyAboveZero)"/>'+
        '<path d="'+path+'" class="monthly-loss-line" clip-path="url(#monthlyBelowZero)"/>'+
        '<circle cx="'+lastPoint[0].toFixed(1)+'" cy="'+lastPoint[1].toFixed(1)+'" r="4.5" class="'+
        (values[values.length-1]<0?'monthly-last-point monthly-negative-point':'monthly-last-point')+'"/>'+
        '<text x="'+(singleDay?'380':'48')+'" y="189"'+(singleDay?' text-anchor="middle"':'')+' class="monthly-axis-label">'+escapeHtml(dayLabel(from))+'</text>'+
        (middleDay?'<text x="'+(48+(middleDay-1)/(days-1)*682).toFixed(1)+'" y="189" text-anchor="middle" class="monthly-axis-label">'+escapeHtml(dayLabel(daysWithResults[middleDay-1]))+'</text>':'')+
        (!singleDay&&days>1?'<text x="730" y="189" text-anchor="end" class="monthly-axis-label">'+escapeHtml(dayLabel(to))+'</text>':'')+'</svg>'
      :'<div class="monthly-chart-empty">'+(days?'Pre tento výber nie sú dostupné vyúčtované jednotky.':period.legacyFuture?'Zvolený mesiac ešte nezačal.':'Zvolené obdobie nie je platné.')+'</div>';
    const categories=MONTHLY_SECTIONS.map(([key,label])=>
      '<label><input type="checkbox" data-monthly-section="'+key+'"'+(s.sections.includes(key)?' checked':'')+
      '><span>'+escapeHtml(label)+'</span></label>').join('');
    const outcomes=[['win','WIN'],['loss','LOSS'],['void','VOID']].map(([key,label])=>
      '<label><input type="checkbox" data-monthly-outcome="'+key+'"'+(s.outcomes.includes(key)?' checked':'')+
      '><span>'+label+'</span></label>').join('');
    const selectedClass=level=>level.id===currentLevel?' is-active':'';
    const moneyClass=value=>value>0.000001?' monthly-plus':value<-.000001?' monthly-minus':'';
    const metricValue=(value,unit='',digits=2)=>
      value==null?'—':signed(value)+(unit?' '+unit:'');
    const cards=[
      ['Profit',m&&m.n?metricValue(m.profit,'u'):'—',m?.profit],
      ['ROI',m?.roi==null?'—':metricValue(m.roi,'%',2),m?.roi],
      ['Úspešnosť',m&&(m.wins+m.losses)?fmt(m.wins/(m.wins+m.losses)*100,1)+' %':'—',null],
      ['Priemerný kurz',m?.avg==null?'—':fmt(m.avg),null],
      ['WIN / LOSS / VOID',m?m.wins+' / '+m.losses+' / '+m.voids:'—',null],
      ['Započítané do ROI',m?m.n+' / '+m.all.length:'—',null]
    ].map(([label,value,pnl])=>
      '<div class="monthly-stat"><small>'+escapeHtml(label)+'</small><strong class="'+
      (Number.isFinite(pnl)?moneyClass(pnl):'')+'">'+escapeHtml(value)+'</strong></div>').join('');
    const levelRows=levelData.map(level=>{
      const v=level.metrics;
      return '<tr class="'+(level.id===currentLevel?'is-selected':'')+'">'+
        '<th scope="row"><button type="button" data-monthly-level="'+level.id+'" aria-pressed="'+
        (level.id===currentLevel?'true':'false')+'">'+escapeHtml(level.label)+'</button></th>'+
        '<td>'+(v?v.all.length:'—')+'</td><td>'+(v?v.wins:'—')+'</td>'+
        '<td>'+(v?v.losses:'—')+'</td><td>'+(v?v.voids:'—')+'</td>'+
        '<td>'+(v?v.n:'—')+'</td>'+
        '<td class="monthly-unit'+(v?moneyClass(v.profit):'')+'">'+
        (v&&v.n?escapeHtml(signed(v.profit))+' u':'—')+'</td>'+
        '<td>'+(v?.roi==null?'—':escapeHtml(signed(v.roi))+' %')+'</td></tr>';
    }).join('');
    const displayDailyByLevel=new Map(levelData.map(level=>{
      if(!level.metrics)return [level.id,null];
      let exact=0,previous=0;
      const display=new Map();
      daysWithResults.forEach(day=>{
        const delta=level.metrics.daily.get(day);
        if(delta==null)return;
        exact+=delta;
        const rounded=roundUnits(exact);
        display.set(day,roundUnits(rounded-previous));
        previous=rounded;
      });
      return [level.id,display];
    }));
    const dayRows=daysWithResults.map((day,index)=>{
      const cells=levelData.map(level=>{
        const d=displayDailyByLevel.get(level.id);
        if(!d)return '<td class="monthly-cell-na" aria-label="Pravidlá levelu nedostupné">—</td>';
        if(!d.has(day))return '<td class="monthly-cell-empty" aria-label="Bez vyúčtovaných tipov">·</td>';
        const value=d.get(day);
        return '<td class="monthly-unit'+moneyClass(value)+'">'+escapeHtml(signed(value))+' u</td>';
      }).join('');
      return '<tr><th scope="row">'+escapeHtml(dayLabel(day))+'</th>'+cells+'</tr>';
    }).join('');
    // A screenshot-ready focused report contains only the selected membership
    // cohort. The comparison matrix remains available in overview mode.
    const dailyOutcomes=new Map();
    (m?.all||[]).forEach(item=>{
      const day=monthlyRecordDay(item.row);
      if(!dailyOutcomes.has(day))dailyOutcomes.set(day,{win:0,loss:0,void:0});
      const counts=dailyOutcomes.get(day);
      if(Object.prototype.hasOwnProperty.call(counts,item.outcome))counts[item.outcome]++;
    });
    let dailyRunning=0;
    // Accumulate chronologically, then show the most recent day first.
    const focusedRows=daysWithResults.map((date,index)=>{
      const settled=dailyOutcomes.get(date)||{win:0,loss:0,void:0};
      const dayProfit=m?.daily.get(date);
      dailyRunning+=dayProfit||0;
      const dayDisplay=displayDailyByLevel.get(active.id)?.get(date);
      return '<tr><th scope="row">'+escapeHtml(dayLabel(date))+'</th>'+
        '<td>'+settled.win+' / '+settled.loss+' / '+settled.void+'</td>'+
        '<td class="monthly-unit'+(dayDisplay==null?' monthly-cell-empty':moneyClass(dayDisplay))+'">'+
        (dayDisplay==null?'·':escapeHtml(signed(dayDisplay))+' u')+'</td>'+
        '<td class="monthly-unit'+moneyClass(dailyRunning)+'">'+escapeHtml(signed(roundUnits(dailyRunning)))+' u</td></tr>';
    }).reverse().join('');
    const periodText=singleDay?(Number(from.slice(-2))+'. deň · 06:00–06:00'):
      days?(from.slice(8)==='01'&&!spansMonths?'1. – '+Number(to.slice(-2))+'. deň · 06:00–06:00':
        rangeLabel+' · 06:00–06:00'):'bez dát';
    const viewButton=(view,label)=>'<button type="button" data-monthly-view="'+view+'" aria-pressed="'+
      (reportMode===(view==='report')?'true':'false')+'" class="'+
      (reportMode===(view==='report')?'is-active':'')+'">'+label+'</button>';
    const levelSwitcher='<div class="monthly-level-switch" role="group" aria-label="Výber levelu">'+levelData.map(level=>
      '<button type="button" data-monthly-level="'+level.id+'" class="'+selectedClass(level)+'" aria-pressed="'+
      (level.id===currentLevel?'true':'false')+'"'+(level.available?'':' disabled aria-description="Pravidlá levelu nie sú dostupné"')+
      '>'+escapeHtml(level.label)+'</button>').join('')+'</div>';
    const comparison='<section class="monthly-table-card"><div class="monthly-card-heading"><h3>Prehľad levelov</h3><span>Jednotky (u)</span></div>'+
      '<div class="monthly-table-scroll"><table class="monthly-grid-table"><thead><tr><th>Level</th><th>Tipy</th><th>WIN</th><th>LOSS</th><th>VOID</th><th>ROI vzorka</th><th>Profit</th><th>ROI</th></tr></thead>'+
      '<tbody>'+levelRows+'</tbody></table></div></section>'+
      '<section class="monthly-table-card"><div class="monthly-card-heading"><h3>Denná mriežka · profit (u)</h3><span>'+escapeHtml(rangeLabel)+' · '+daysWithResults.length+' dní</span></div>'+
      '<div class="monthly-table-scroll"><table class="monthly-grid-table monthly-daily-table"><thead><tr><th>Deň</th>'+
      levelData.map(level=>'<th>'+escapeHtml(level.label)+'</th>').join('')+'</tr></thead>'+
      '<tbody>'+(days?dayRows:'<tr><td colspan="7" class="monthly-chart-empty">Zvolené obdobie nie je platné.</td></tr>')+
      '</tbody></table></div></section>';
    const focused='<section class="monthly-table-card monthly-focused-card"><div class="monthly-card-heading">'+
      '<h3>Denný report · '+escapeHtml(active.label)+'</h3></div>'+
      '<div class="monthly-table-scroll" role="region" aria-label="Denný report – posúvateľná tabuľka" tabindex="0"><table class="monthly-grid-table monthly-focused-table">'+
      '<thead><tr><th>Deň</th><th>WIN / LOSS / VOID</th><th>Profit</th><th>Spolu</th></tr></thead>'+
      '<tbody>'+(days?focusedRows:'<tr><td colspan="4" class="monthly-chart-empty">Zvolené obdobie nie je platné.</td></tr>')+
      '</tbody></table></div></section>';
    return '<section class="monthly-performance'+(reportMode?' is-report-mode':'')+
      (fullscreen?' is-monthly-fullscreen':'')+'" aria-label="Mesačná výkonnosť" tabindex="-1">'+
      '<header class="monthly-header"><div class="monthly-brand-head">'+
      '<span class="monthly-brand-icon" aria-hidden="true"><i></i><i></i><i></i></span>'+
      '<div><small class="monthly-eyebrow">BlinQ · ADMIN / ANALYTIKA</small>'+
      '<h2>Mesačný výkon</h2><p>'+escapeHtml(rangeLabel)+(reportMode?' · report '+escapeHtml(active.label):' · porovnanie levelov')+'</p></div></div>'+
      '<div class="monthly-header-actions">'+
      '<label class="monthly-date-field">Od dátumu <input type="date" id="monthlyDateFrom" aria-label="Dátum od" value="'+
      escapeHtml(from)+'" max="'+escapeHtml(today)+'"></label>'+
      '<label class="monthly-date-field">Do dátumu <input type="date" id="monthlyDateTo" aria-label="Dátum do" value="'+
      escapeHtml(to)+'" max="'+escapeHtml(today)+'"></label>'+
      (reportMode?'<button type="button" class="monthly-screen-button" data-monthly-fullscreen aria-pressed="'+
        (fullscreen?'true':'false')+'">'+(fullscreen?'Zavrieť fullscreen':'Režim screenshotu')+'</button>':'')+
      '</div></header>'+
      '<div class="monthly-mode-bar"><div class="monthly-view-switch" role="group" aria-label="Režim reportu">'+
      viewButton('overview','Prehľad všetkých levelov')+
      viewButton('report','Report pre vybraný level')+'</div>'+
      '<p>'+(reportMode?'Vybraný level · pripravené na screenshot':'Vyber level pre samostatný report')+'</p></div>'+
      levelSwitcher+
      '<div class="monthly-controls">'+
      '<label>Okruh <select id="monthlyTour">'+option('','ATP + WTA',s.tour)+tours.map(v=>option(v,v,s.tour)).join('')+'</select></label>'+
      '<label>Povrch <select id="monthlySurface">'+option('','Všetky',s.surface)+surfaces.map(v=>option(v,v,s.surface)).join('')+'</select></label>'+
      '<label>Kurz od <input type="number" id="monthlyMinOdds" min="1.01" step="0.01" placeholder="Bez limitu" value="'+escapeHtml(s.minOdds)+'"></label>'+
      '<label>Kurz do <input type="number" id="monthlyMaxOdds" min="1.01" step="0.01" placeholder="Bez limitu" value="'+escapeHtml(s.maxOdds)+'"></label></div>'+
      '<details class="monthly-advanced-filters"'+(showAdvanced?' open':'')+'><summary>Ďalšie filtre · kategórie a výsledky</summary>'+
      '<div class="monthly-filter-groups"><fieldset><legend>Kategórie vstupujúce do výpočtu</legend><div class="monthly-checks">'+categories+'</div></fieldset>'+
      '<fieldset><legend>Výsledky</legend><div class="monthly-checks">'+outcomes+'</div></fieldset></div></details>'+
      '<div class="monthly-selected-head"><div><small>'+escapeHtml(rangeLabel)+' · '+escapeHtml(periodText)+'</small>'+
      '<h3>'+(reportMode?'Report – ':'Kumulatívny výkon – ')+escapeHtml(active.label)+'</h3></div>'+
      (reportMode?'':'<span>Overené vyhodnotenia · 1 u / tip</span>')+'</div>'+
      '<div class="monthly-stats">'+cards+'</div>'+
      '<section class="monthly-chart-card"><div class="monthly-card-heading"><h3>'+(singleDay?'Denný profit':'Kumulatívny profit')+' · '+escapeHtml(active.label)+'</h3>'+
      '<span>1 u / tip · '+escapeHtml(periodText)+'</span></div>'+chart+'</section>'+
      (reportMode?focused:'<div class="monthly-tables-pair">'+comparison+'</div>')+
      (auditResults?'<p class="monthly-parity-note'+(auditMatched?'':' is-mismatch')+'" role="status" aria-live="polite">'+escapeHtml(auditText)+'</p>':'')+
      (reportMode?'':'<p class="monthly-report-note" role="status">Vzorka '+(m?m.all.length:0)+' unikátnych vyhodnotených tipov'+
      (m?'; '+m.excluded+' bez overeného kurzu alebo vyúčtovania nezahrnutých do ROI':'')+
      '. Profit je normalizovaný na vklad 1 u, VOID sa do ROI nezapočítava. '+
      'FREE až GOAT sú prekrývajúce sa skupiny podľa pravidiel dostupnosti tipov, nie samostatné stávky používateľov. '+
      'Denné uzávierky sú 06:00–06:00 Europe/Bratislava, rovnako ako vo Výsledkoch. '+
      'Údaje sú len na čítanie; produkčné výsledky a lokálne kurzy sa nemenia.</p>')+'</section>';
  }

  function emptyResultsExplanation(rows,category,filters){
    if(state.feed?.results_archive_unavailable)
      return lcopy('The settled Results archive is temporarily unavailable; an empty record cannot be verified.',
        'Archív vyhodnotených výsledkov je dočasne nedostupný. Nulovú bilanciu teraz nemožno overiť.',
        'Archiv vyhodnocených výsledků je dočasně nedostupný. Nulovou bilanci nyní nelze ověřit.');
    const plan=String(filters?.membership||'').toLowerCase();
    if(isAdminAccount()&&plan){
      const rule=state.feed?.member_result_rules?.[plan];
      if(!rule)return lcopy('Membership rules are missing; the zero result is not a verified record.',
        'Pravidlá zvoleného členstva chýbajú. Bilancia 0–0 nie je overený výsledok.',
        'Pravidla vybraného členství chybí. Bilance 0–0 není ověřený výsledek.');
      const other=settledPublishedEntries(rows,category,{...filters,membership:''}).length;
      if(other)return lcopy(`${other} settled published picks match the date/category, but none is assigned to ${plan.toUpperCase()} by the current rules.`,
        `${other} vyhodnotených publikovaných tipov zodpovedá dátumu/kategórii, ale aktuálne pravidlá nepriraďujú žiadny do ${plan.toUpperCase()}.`,
        `${other} vyhodnocených publikovaných tipů odpovídá datu/kategorii, ale aktuální pravidla nepřiřazují žádný do ${plan.toUpperCase()}.`);
    }
    if(String(filters?.window||'')==='today')return lcopy(
      'No published picks have settled in the current 06:00–06:00 betting day. Choose All time to inspect history.',
      'Pre zvolené filtre nie sú dostupné vyhodnotené predikcie. V dnešnom betting day (06:00–06:00) zatiaľ nie sú vyhodnotené publikované tipy. Históriu zobrazí Celé obdobie.',
      'V dnešním betting day (06:00–06:00) zatím nejsou vyhodnocené publikované tipy. Historii zobrazí Celé období.');
    return lcopy('No settled published predictions match these filters.',
      'Pre zvolené filtre nie sú dostupné vyhodnotené predikcie.',
      'Pro vybrané filtry nejsou dostupné vyhodnocené publikované tipy.');
  }

  function renderResults(){
    if(state.feed?.results_exclusions_unavailable)return '<div class="state-card" role="alert">Vyhodnotené výsledky sú dočasne nedostupné – prebieha ochranné overenie administrátorských vylúčení. Predikcie zostávajú dostupné.</div>';
    const filters=state.resultsFilters||{},rows=filteredResults(filters),category=filters.category||'all',entries=settledPublishedEntries(rows,category,filters);
    if(!entries.length){state.resultsPage=0;return `<div class="state-card" role="status">${escapeHtml(emptyResultsExplanation(rows,category,filters))}</div>`;}
    const allowedSizes=[50,100],pageSize=allowedSizes.includes(Number(state.resultsPageSize))?Number(state.resultsPageSize):50;
    state.resultsPageSize=pageSize;
    const pages=Math.max(1,Math.ceil(entries.length/pageSize));
    state.resultsPage=Math.max(0,Math.min(Number(state.resultsPage)||0,pages-1));
    const startIndex=state.resultsPage*pageSize,endIndex=Math.min(entries.length,startIndex+pageSize);
    const body=entries.slice(startIndex,endIndex).map(({row:r,publication,categories:publishedCategories=[]})=>{
      const p1=r.player1||{},p2=r.player2||{},outcome=publicationOutcome(publication),projection=isProjectionPublication(publication);
      const pickIdentity=resultPickIdentity(publication,r);
      const pickName=projection?(publication?.selection||pickIdentity.name||'—'):pickIdentity.name;
      const probability=publication?.model_probability==null?NaN:Number(publication?.model_probability);
      const odds=publication?.odds==null?NaN:Number(publication?.odds),rawUnits=publication?.result?.profit_units==null?NaN:Number(publication?.result?.profit_units);
      const units=outcome.kind==='void'?0:rawUnits;
      const projectionMarket=String(publication?.market||publication?.projection_metric||'').toLowerCase();
      const tag=projection?({aces:'ace',most_aces:'ace_winner',double_faults:'double_faults',sets:'sets',games:'games'}[projectionMarket]||String(publication?.section||'projection')):String(publication?.section||'');
      // A TOP and Value publication can describe the same settled bet.
      // Preserve one bet / one KPI unit, but show every selected category
      // instead of making a multi-selection look like TOP-only results.
      const visibleTags=String(category).includes(',')&&publishedCategories.length
        ?[...publishedCategories].sort((a,b)=>['top_daily','prime','value','doubles','ace','ace_winner','double_faults','sets','games'].indexOf(a)-['top_daily','prime','value','doubles','ace','ace_winner','double_faults','sets','games'].indexOf(b))
        :[tag];
      const tags=visibleTags.map(value=>{
        const metric=({ace:'aces',ace_winner:'most_aces',double_faults:'double_faults',sets:'sets',games:'games'})[value];
        const label=metric?projectionResultTypeLabel({projection_metric:metric}):resultCategoryLabel(value||'all');
        return `<span class="result-tag ${escapeHtml(value)}">${escapeHtml(label)}</span>`;
      }).join('');
      const voidLabel=resultVoidLabel(outcome.reason);
      const resultHtml=outcome.kind==='win'
        ?`<b class="correct">✓ ${escapeHtml(lcopy('WIN','VÝHRA','VÝHRA'))}</b>`
        :outcome.kind==='loss'
          ?`<b class="wrong">× ${escapeHtml(lcopy('LOSS','PREHRA','PREHRA'))}</b>`
          :`<b class="${voidLabel==='SKREČ'?'retired':'void'}">○ ${escapeHtml(voidLabel)}</b>`;
      const p1Name=p1.name||'Player 1',p2Name=p2.name||'Player 2';
      const p1Photo=playerPhotoSource(r,p1,'player1');
      const p2Photo=playerPhotoSource(r,p2,'player2');
      const marketName=String(publication?.market||'').toLowerCase();
      const selectable=!projection&&(marketName==='match_winner'||!marketName);
      const p1Selected=selectable&&pickIdentity.side==='p1';
      const p2Selected=selectable&&pickIdentity.side==='p2';
      const p1Class=p1Selected?' is-pick':p2Selected?' is-opponent':'';
      const p2Class=p2Selected?' is-pick':p1Selected?' is-opponent':'';
      const tipBadge='<i class="results-pick-mark" aria-label="Predikovaný hráč">TIP</i>';
      const match=`<div class="results-match-player${p1Class}">${sideAvatarHtml(r,p1,'player1','hub-avatar')}${flagIconHtml(p1.country_code||p1.country_code2||p1.country_code3,true)}<strong>${escapeHtml(p1Name)}</strong>${aceSettledLeaderBallHtml(publication,p1,p1Name,p2)}${p1Selected?tipBadge:''}</div><div class="results-match-sub"><span class="results-vs">vs</span><span class="results-opponent${p2Class}">${sideAvatarHtml(r,p2,'player2','hub-avatar')}${flagIconHtml(p2.country_code||p2.country_code2||p2.country_code3,true)}<strong>${escapeHtml(p2Name)}</strong>${aceSettledLeaderBallHtml(publication,p2,p2Name,p1)}${p2Selected?tipBadge:''}</span></div>`;
      const tournamentCell=tournamentIdentityHtml(r);
      if(projection){
        const displayPick=projectionResultSelectionText(publication,pickName),projectionText=projectionResultProjectionText(publication),actualText=projectionResultActualText(publication);
        const projectionOdds=publication?.odds==null?NaN:Number(publication?.odds),projectionUnits=publication?.result?.profit_units==null?NaN:Number(publication?.result?.profit_units);
        const estimatedProjectionOdds=Number.isFinite(projectionOdds)&&projectionOdds>1?NaN:projectionIndicativeOdds(publication);
        const realProjectionOddsText=Number.isFinite(projectionOdds)&&projectionOdds>1?projectionOdds.toFixed(2):'—';
        // Historic backfills are deliberately NON-QUOTE illustrations. Never
        // mistake the unrelated 1.50–1.70 filler for model EV or bookmaker odds.
        const placeholderRaw=publication?.historical_display_placeholder_odds;
        const placeholderOdds=placeholderRaw==null?NaN:Number(placeholderRaw);
        const legacyAces=String(publication?.market||'').toLowerCase()==='aces';
        const issued=Date.parse(String(publication?.issued_at||r?.scheduled_at||r?.date||''));
        const historicalEligible=projectionMarket!=='most_aces'&&(!legacyAces||(Number.isFinite(issued)&&issued<Date.parse('2026-11-01T05:00:00Z')));
        const illustrativeOnly=historicalEligible&&publication?.historical_display_placeholder_source==='synthetic_illustrative_not_bookmaker'
          &&Number.isFinite(placeholderOdds)&&placeholderOdds>=1.50&&placeholderOdds<=1.70;
        const normalizedAceOdds=String(publication?.market||'').toLowerCase()==='aces'
          ?aceDfResultKpiOdds(publication):NaN;
        const temporaryAceDfOdds=aceDfLegacyResultDisplayOdds(publication);
        const approvedLocalQuote=approvedLocalAceResultOdds(publication);
        const displayedProjectionOdds=Number.isFinite(approvedLocalQuote)?approvedLocalQuote.toFixed(2):
          Number.isFinite(normalizedAceOdds)?normalizedAceOdds.toFixed(2):
          Number.isFinite(temporaryAceDfOdds)?temporaryAceDfOdds.toFixed(2):
          realProjectionOddsText!=='—'?realProjectionOddsText:
          illustrativeOnly?placeholderOdds.toFixed(2):
          Number.isFinite(estimatedProjectionOdds)?estimatedProjectionOdds.toFixed(2):'—';
        // Historical display-only prices can fill the visible Units cell,
        // but never become a settled stake, ledger profit, or genuine ROI.
        const aceDfKpiOdds=Number.isFinite(approvedLocalQuote)?approvedLocalQuote:aceDfResultKpiOdds(publication);
        const displayUnits=Number.isFinite(aceDfKpiOdds)
          ?(outcome.kind==='void'?0:outcome.kind==='win'?aceDfKpiOdds-1:outcome.kind==='loss'?-1:NaN)
          :resultVisibleUnits(publication,outcome,resultVisibleOdds(publication));
        const unitsText=Number.isFinite(displayUnits)?
          `${displayUnits>0?'+':''}${displayUnits.toFixed(2)}u`:'—';
        const outcomeDetail=actualText&&actualText!=='—'?`<span class="results-actual">${escapeHtml(actualText)}</span>`:'';
        return `<tr class="results-card-row result-${escapeHtml(outcome.kind)} is-projection"><td class="result-date">${escapeHtml(fmtResultDate(r.scheduled_at))}<small>${escapeHtml(fmtTime(r.scheduled_at))}</small></td><td class="result-category">${tags}</td><td class="result-tournament">${tournamentCell}</td><td class="result-match">${match}</td><td class="result-prediction"><strong>${escapeHtml(displayPick)}</strong></td><td class="result-confidence result-projection"><span class="result-projection-value">${escapeHtml(projectionText)}</span><small class="result-projection-label">${escapeHtml(lcopy('Prediction','Predikcia','Predikce'))}</small></td><td class="result-odds${Number.isFinite(approvedLocalQuote)||Number.isFinite(verifiedAceProviderOdds(publication))||(String(publication?.odds_contract_version||'')==='ace_df_real_api_v1'&&Number.isFinite(projectionOdds)&&projectionOdds>1)?' is-quoted':''}">${escapeHtml(displayedProjectionOdds)}</td><td class="result-status"><span class="results-outcome-stack">${resultHtml}${outcomeDetail}</span></td><td class="result-units"><span class="results-units-depth"><b class="${Number.isFinite(displayUnits)&&displayUnits>0?'correct':Number.isFinite(displayUnits)&&displayUnits<0?'wrong':'void'}">${escapeHtml(unitsText)}</b></span></td></tr>`;
      }
      return `<tr class="results-card-row result-${escapeHtml(outcome.kind)}"><td class="result-date">${escapeHtml(fmtResultDate(r.scheduled_at))}<small>${escapeHtml(fmtTime(r.scheduled_at))}</small></td><td class="result-category">${tags}</td><td class="result-tournament">${tournamentCell}</td><td class="result-match">${match}</td><td class="result-prediction"><strong>${escapeHtml(pickName)}</strong></td><td class="result-confidence">${Number.isFinite(probability)?pct(probability):'—'}</td><td class="result-odds${Number.isFinite(odds)&&odds>1?' is-quoted':''}">${Number.isFinite(odds)?odds.toFixed(2):'—'}${resultLiveMaxOddsHtml(publication,odds,outcome)}</td><td class="result-status">${resultHtml}</td><td class="result-units ${outcome.kind==='void'?'void':!Number.isFinite(units)?'unit-excluded':units>=0?'correct':'wrong'}">${outcome.kind==='void'?'0.00u':Number.isFinite(units)?`${units>0?'+':''}${units.toFixed(2)}u`:'—'}</td></tr>`;
    }).join('');
    const pager=`<div class="results-pagination"><div class="results-pagination-meta"><strong>${startIndex+1}–${endIndex}</strong><span>z ${entries.length}</span></div><label><span>Riadkov</span><select id="resultsPageSize">${allowedSizes.map(size=>`<option value="${size}"${size===pageSize?' selected':''}>${size}</option>`).join('')}</select></label><div class="results-pagination-nav"><button type="button" id="resultsPrevPage" ${state.resultsPage<=0?'disabled':''}>←</button><span>Strana <strong>${state.resultsPage+1}</strong> / ${pages}</span><button type="button" id="resultsNextPage" ${state.resultsPage>=pages-1?'disabled':''}>→</button></div></div>`;
    const head=`<tr><th>Dátum</th><th>Kategória</th><th>Turnaj</th><th>Zápas</th><th>Predikcia</th><th data-mobile-label="BlinQ %">Model / BlinQ %<small class="results-model-heading">${escapeHtml(lcopy('or projection','alebo predikcia','nebo predikce'))}</small></th><th>Kurz</th><th>Výsledok</th><th>Jednotky</th></tr>`;
    return `<div class="admin-table-wrap results-table-wrap"><table class="admin-analytics-table results-table"><thead>${head}</thead><tbody>${body}</tbody></table></div>${pager}`;
  }


  function openResultsRange(onApply){
    $('resultsRangeDialog')?.remove();
    const dialog=document.createElement('dialog');
    dialog.id='resultsRangeDialog';dialog.setAttribute('aria-label','Vybrať obdobie výsledkov');
    let from=state.resultsFilters.dateFrom||'',to=state.resultsFilters.dateTo||'';
    let month=(from||bratislavaBettingDayKey(Date.now(),0)).slice(0,7);
    const pretty=shortRangeDate;
    function draw(){
      const [y,m]=month.split('-').map(Number),first=new Date(Date.UTC(y,m-1,1)),count=new Date(Date.UTC(y,m,0)).getUTCDate(),offset=(first.getUTCDay()+6)%7;
      const title=new Intl.DateTimeFormat('sk-SK',{month:'long',year:'numeric',timeZone:'UTC'}).format(first);
      const today=bratislavaBettingDayKey(Date.now(),0);
      const days=Array.from({length:offset},()=>'<span></span>').join('')+Array.from({length:count},(_,i)=>{
        const value=month+'-'+String(i+1).padStart(2,'0');
        return `<button type="button" data-range-day="${value}" aria-label="${pretty(value)}${value===today?' · Dnes':''}" ${value===today?'aria-current="date"':''} aria-pressed="${value===from||value===to}" class="${value===today?'range-today ':''}${value===from||value===to?'range-edge':from&&to&&value>from&&value<to?'range-inside':''}">${i+1}</button>`;
      }).join('');
      dialog.innerHTML=`<header><strong>Vybrať obdobie</strong><button type="button" data-range-close aria-label="Zavrieť kalendár">×</button></header><div class="range-month"><button type="button" data-month="-1" aria-label="Predchádzajúci mesiac">‹</button><strong>${title}</strong><button type="button" data-month="1" aria-label="Nasledujúci mesiac">›</button></div><p role="status">Od: <b>${pretty(from)}</b> · Do: <b>${pretty(to)}</b></p><small>${!from?'Vyber začiatok obdobia':!to?'Vyber koniec obdobia':'Obdobie je pripravené'}</small><div class="range-grid">${['Po','Ut','St','Št','Pi','So','Ne'].map(d=>'<span>'+d+'</span>').join('')}${days}</div><footer><button type="button" data-range-clear>Celé obdobie</button><button type="button" class="btn btn-primary" data-range-apply ${from?'':'disabled'}>Použiť obdobie</button></footer>`;
      dialog.querySelector('[data-range-close]').onclick=()=>dialog.close();
      dialog.querySelectorAll('[data-month]').forEach(button=>button.onclick=()=>{const next=new Date(Date.UTC(y,m-1+Number(button.dataset.month),1));month=next.toISOString().slice(0,7);draw();dialog.querySelector('[data-month="'+button.dataset.month+'"]')?.focus();});
      dialog.querySelectorAll('[data-range-day]').forEach(button=>button.onclick=()=>{const value=button.dataset.rangeDay;if(!from||to||value<from){from=value;to='';}else to=value;draw();dialog.querySelector('[data-range-day="'+value+'"]')?.focus();});
      dialog.querySelector('[data-range-apply]').onclick=()=>{state.resultsFilters.dateFrom=from;state.resultsFilters.dateTo=to||from;state.resultsFilters.window='custom';dialog.close();onApply();$('resultsDateRange')?.focus();};
      dialog.querySelector('[data-range-clear]').onclick=()=>{state.resultsFilters.dateFrom='';state.resultsFilters.dateTo='';state.resultsFilters.window='all';dialog.close();onApply();$('resultsDateRange')?.focus();};
    }
    dialog.addEventListener('close',()=>dialog.remove());
    document.body.append(dialog);draw();dialog.showModal();
  }

  let resultsCategoryDismissBound=false;
  function ensureResultsCategoryDismissHandlers(){
    if(resultsCategoryDismissBound)return;
    resultsCategoryDismissBound=true;
    document.addEventListener('pointerdown',event=>{
      const picker=document.querySelector('.results-category-picker[open]');
      if(picker&&!picker.contains(event.target))picker.open=false;
    },true);
    document.addEventListener('keydown',event=>{
      if(event.key!=='Escape')return;
      const picker=document.querySelector('.results-category-picker[open]');
      if(!picker)return;
      picker.open=false;
      const summary=picker.querySelector('summary');
      if(summary instanceof HTMLElement)summary.focus({preventScroll:true});
      event.preventDefault();
      event.stopPropagation();
    });
  }

  function wireResultsFilters(){
    ensureResultsCategoryDismissHandlers();
    const rerender=()=>{
      const expanded=document.querySelector('.results-filter-shell')?.classList.contains('is-open');
      state.resultsPage=0;
      renderRoute('results');
      if(expanded){
        const shell=document.querySelector('.results-filter-shell');
        shell?.classList.add('is-open');
        shell?.querySelector('[data-results-filter-toggle]')?.setAttribute('aria-expanded','true');
      }
    };
    // Update only the Results data after a checkbox change. Replacing the
    // entire route destroys the active <details> / checkbox during a desktop
    // click, making further selections unreliable (especially touch desktop).
    const refreshCategoryResults=()=>{
      const host=$('routePanel');
      const metrics=host?.querySelector('.route-card-clean > .metric-cards');
      const listing=host?.querySelector('.results-section-head');
      if(!metrics||!listing){rerender();return;}
      state.resultsPage=0;
      metrics.outerHTML=resultsSummary();
      listing.innerHTML=renderResults();
      const picker=host.querySelector('.results-category-picker');
      if(picker){
        const selected=new Set(String(state.resultsFilters.category||'all').split(','));
        const summary=picker.querySelector('summary');
        if(summary)summary.textContent=resultCategoryLabel(state.resultsFilters.category||'all');
        picker.querySelectorAll('[data-result-category]').forEach(box=>{
          box.checked=selected.has(box.dataset.resultCategory);
        });
        picker.open=true;
      }
      const mobileCurrent=host.querySelector('.results-mobile-filter-current');
      if(mobileCurrent&&mobileCurrent.firstChild?.nodeType===Node.TEXT_NODE){
        const period=$('resultsWindow')?.selectedOptions?.[0]?.textContent||'';
        mobileCurrent.firstChild.nodeValue=resultsMobileScopeLabel(state.resultsFilters||{},period);
      }
      // The pagination controls are replaced with the listing, so bind again.
      wireResultsFilters();
    };
    const mobileFilterToggle=document.querySelector('[data-results-filter-toggle]');
    if(mobileFilterToggle)mobileFilterToggle.onclick=()=>{
      const shell=mobileFilterToggle.closest('.results-filter-shell');
      const open=Boolean(shell?.classList.toggle('is-open'));
      mobileFilterToggle.setAttribute('aria-expanded',open?'true':'false');
    };
    document.querySelectorAll('[data-result-category]').forEach(el=>el.onchange=()=>{
      // The visible checked boxes are the source of truth for a multi-select.
      // Reusing the previous serialized category value can silently drop
      // checked categories if state and the open picker become out of sync.
      const picker=el.closest('.results-category-picker');
      const checked=[...(picker?.querySelectorAll('input[data-result-category]:checked')||[])]
        .map(box=>box.dataset.resultCategory).filter(Boolean);
      if(el.dataset.resultCategory==='all'&&el.checked){
        state.resultsFilters.category='all';
      }else{
        const chosen=new Set(checked.filter(value=>value!=='all'));
        state.resultsFilters.category=chosen.size?[...chosen].join(','):'all';
      }
      state.resultsFilters.category=normalizedResultsCategory(state.resultsFilters.category);
      refreshCategoryResults();
    });
    [['resultsCategory','category'],['resultsTour','tour'],['resultsSurface','surface']].forEach(([id,key])=>{const el=$(id);if(el)el.onchange=()=>{state.resultsFilters[key]=el.value;rerender();};});
    document.querySelectorAll('input[name=resultsMembership]').forEach(el=>el.onchange=()=>{state.resultsFilters.membership=el.value;rerender();});
    const period=$('resultsWindow');if(period)period.onchange=()=>{state.resultsFilters.window=period.value||'all';if(state.resultsFilters.window!=='custom'){state.resultsFilters.dateFrom='';state.resultsFilters.dateTo='';}rerender();if(state.resultsFilters.window==='custom')openResultsRange(rerender);};
    const range=$('resultsDateRange');if(range)range.onclick=()=>openResultsRange(rerender);
    const from=$('resultsDateFrom'),to=$('resultsDateTo'),bettingDay=$('resultsBettingDay');
    if(from)from.onchange=()=>{state.resultsFilters.dateFrom=from.value||'';if(state.resultsFilters.dateTo&&state.resultsFilters.dateFrom>state.resultsFilters.dateTo)state.resultsFilters.dateTo=state.resultsFilters.dateFrom;state.resultsFilters.window='custom';rerender();};
    if(to)to.onchange=()=>{state.resultsFilters.dateTo=to.value||'';if(state.resultsFilters.dateFrom&&state.resultsFilters.dateTo<state.resultsFilters.dateFrom)state.resultsFilters.dateFrom=state.resultsFilters.dateTo;state.resultsFilters.window='custom';rerender();};
    if(bettingDay)bettingDay.onchange=()=>{state.resultsFilters.bettingDay=Boolean(bettingDay.checked);rerender();};
    const clear=$('resultsDateClear');if(clear)clear.onclick=()=>{state.resultsFilters.dateFrom='';state.resultsFilters.dateTo='';state.resultsFilters.window='all';rerender();};
    const monthly=monthlyPerformanceState();
    const updateMonthly=(field,value)=>{monthly[field]=value;renderRoute('results');};
    const updateMonthlyDate=(field,value)=>{
      const today=bratislavaBettingDayKey(Date.now(),6);
      if(!monthlyValidDate(value)||value>today){renderRoute('results');return;}
      const current=monthlyReportPeriod(monthly,today);
      monthly.from=current.valid?current.from:value;
      monthly.to=current.valid?current.to:value;
      monthly[field]=value;
      if(monthly.from>monthly.to)monthly[field==='from'?'to':'from']=value;
      renderRoute('results');
    };
    [['monthlyDateFrom','from'],['monthlyDateTo','to']].forEach(([id,field])=>{
      const el=$(id);if(el)el.onchange=()=>updateMonthlyDate(field,el.value);
    });
    [['monthlyTour','tour'],['monthlySurface','surface'],
      ['monthlyMinOdds','minOdds'],['monthlyMaxOdds','maxOdds']].forEach(([id,field])=>{
      const el=$(id);if(el)el.onchange=()=>updateMonthly(field,el.value);
    });
    document.querySelectorAll('[data-monthly-section]').forEach(el=>el.onchange=()=>{
      const next=new Set(monthly.sections);
      if(el.checked)next.add(el.dataset.monthlySection);else next.delete(el.dataset.monthlySection);
      updateMonthly('sections',MONTHLY_SECTIONS.map(([key])=>key).filter(key=>next.has(key)));
    });
    document.querySelectorAll('[data-monthly-outcome]').forEach(el=>el.onchange=()=>{
      const next=new Set(monthly.outcomes);
      if(el.checked)next.add(el.dataset.monthlyOutcome);else next.delete(el.dataset.monthlyOutcome);
      updateMonthly('outcomes',['win','loss','void'].filter(key=>next.has(key)));
    });
    const size=$('resultsPageSize');if(size)size.onchange=()=>{state.resultsPageSize=[50,100].includes(Number(size.value))?Number(size.value):50;state.resultsPage=0;renderRoute('results');};
    const prev=$('resultsPrevPage'),next=$('resultsNextPage');
    if(prev)prev.onclick=()=>{if(state.resultsPage>0){state.resultsPage-=1;renderRoute('results');window.scrollTo({top:0,behavior:'smooth'});}};
    if(next)next.onclick=()=>{state.resultsPage+=1;renderRoute('results');window.scrollTo({top:0,behavior:'smooth'});};
  }

  // Only FREE/ROOKIE is unlimited; legacy paid-tier flags cannot bypass expiry.
  function planIsUnlimited(planId){return planId==='rookie';}
  function planDurationDays(planId){
    if(planIsUnlimited(planId))return null;
    // The loaded, Admin-published runtime config is authoritative. Never
    // silently grant 30 days when this value is absent or invalid.
    const days=state.membershipPublishedPlans?.[planId]?.duration_days;
    return Number.isInteger(days)&&days>0&&days<=3650&&(planId!=='legend'||days>=180)?days:null;
  }
  function planDefaultExpiry(planId,from=new Date()){
    const days=planDurationDays(planId);
    return days===null?null:new Date(from.getTime()+days*86400000);
  }
  function planTermLabel(planId){
    if(planIsUnlimited(planId))return 'Bez časového obmedzenia';
    const days=planDurationDays(planId);
    return days===null?'Platnosť nie je nastavená':`${days} dní`;
  }
  function adminLevelChips(selected,attr='admin-plan-chip',includeExpired=true){
    const ids=includeExpired?accessContexts:membershipHierarchy;
    return `<div class="admin-level-chips">${ids.map(id=>`<button type="button" class="admin-level-chip${id===selected?' active':''}${id==='goat'?' top-tier':''}" data-${attr}="${escapeHtml(id)}"><span>${escapeHtml(state.ui?.plans?.[id]?.label||id.toUpperCase())}</span>${id==='goat'?'<small>TOP</small>':''}</button>`).join('')}</div>`;
  }
  function adminSubnav(kind,selected,items){
    return `<nav class="admin-subnav" aria-label="Pohľady ${kind==='layout'?'Zobrazenie':'INFO a LIVE'}">
      ${items.map(([id,label,detail])=>
        `<button type="button" data-admin-subtab="${kind}:${id}" aria-pressed="${id===selected?'true':'false'}"
        class="${id===selected?'is-active':''}"${kind==='layout'&&id==='daily'&&!membershipHierarchy.includes(state.adminPlan)?' disabled':''}>
          <strong>${escapeHtml(label)}</strong><small>${escapeHtml(detail)}</small>
        </button>`).join('')}
    </nav>`;
  }
  function adminSubpanelHidden(kind,id,selected){
    return selected===id?'':' hidden';
  }
  function adminGuideHtml(){
    const groups=[
      ['Účty & prístupy',[
        ['accounts','Účty','Úprava účtu a aktivita · samostatné uloženie'],
        ['levels','Členstvá','Plány, expirácie a politika neaktivity · Publikovať'],
        ['layout','Zobrazenie','Prístupy, denné riadky a poradie · Publikovať']]],
      ['Obsah & komunita',[
        ['insights','INFO & LIVE','Správy, publikum a história · samostatné operácie'],
        ['projects','Projektové skupiny','Členovia, žiadosti a skupinové INFO · samostatné operácie'],
        ['telegram','Telegram skupiny','Odkazy a pravidlá vstupu · Publikovať'],
        ['banners','Bannery','Obrázky, texty a pozadie · Publikovať']]],
      ['Výsledky & systém',[
        ['dashboard','Dashboard · KPI','Tri hlavné ukazovatele · Publikovať'],
        ['testresults','Testovacie tipy','Manuálne vylúčenia · uložiť po potvrdení'],
        ['calibration','Model Lab','Tréning, shadow a kalibrácia · riadené operácie'],
        ['system','Systém','Diagnostika a prevádzkový stav · len čítanie']]]];
    return `<section class="admin-guide-map" aria-label="Mapa administrácie">
      <div class="admin-guide-map-head"><strong>Kde čo nastavím</strong><p>Vyber sekciu podľa úlohy. Publikovať mení UI konfiguráciu; samostatné Uložiť/Publikovať v INFO, účtoch či histórii volá ich vlastné API.</p></div>
      <div class="admin-guide-map-grid">${groups.map(([heading,entries])=>
        `<div class="admin-guide-map-group"><h3>${escapeHtml(heading)}</h3>
          ${entries.map(([id,label,detail])=>
            `<button type="button" data-admin-guide-tab="${id}"><b>${escapeHtml(label)}</b><small>${escapeHtml(detail)}</small></button>`).join('')}
        </div>`).join('')}</div>
      </section>`;
  }
  // Admin diagnostics only: never silently alter published tier entitlements.
  // SHOW controls panel visibility, while visible_rows controls actual access.
  function adminDailyHubAccessAudit(){
    const hub=dailyHubConfig(),levels=['rookie','pro','elite','legend','goat'],issues=[];
    const stateOf=rule=>rule?.tab_enabled===false?'hidden':String(rule?.display_state||'active').toLowerCase();
    const unlocked=rule=>{
      if(!rule||rule.tab_enabled===false||stateOf(rule)!=='active')return 0;
      const raw=String(rule.visible_rows??0).toUpperCase();
      const base=raw==='ALL'?10:Math.min(10,Math.max(0,Number(rule.visible_rows)||0));
      const overrides=rule.row_overrides||{};
      let count=0;
      for(let i=1;i<=10;i++){
        const mode=String(overrides[String(i)]||'').toLowerCase();
        if(mode==='active'||(i<=base&&mode!=='blurred'&&mode!=='hidden'))count++;
      }
      return raw==='ALL'&&count===10?11:count;
    };
    orderedDailyHubTabs().forEach(tab=>{
      const cfg=hub.tabs?.[tab]||{};
      if(cfg.enabled===false)return;
      let bestLower=null;
      levels.forEach(plan=>{
        const rule=cfg.plans?.[plan]||{},state=stateOf(rule),count=unlocked(rule);
        // ELITE has an intentionally empty VIAC ES offer. Zero unlocked bets
        // is the product rule, not a broken Admin configuration.
        const deliberateNoMoreAces=tab==='ace_winner'&&plan==='elite'
          &&String(rule.visible_rows??'').toUpperCase()==='0'
          &&!Object.values(rule.row_overrides||{}).some(v=>String(v).toLowerCase()==='active');
        if(state==='active'&&count===0&&rule.blur_remaining===false&&!deliberateNoMoreAces){
          issues.push({tab,plan,kind:'empty',text:`${accessLabel(plan)} / ${dailyHubTabLabel(tab)}: panel ZOBRAZIŤ, ale 0 odomknutých riadkov bez zámku.`});
        }
        if(rule.see_all===true&&state!=='active'){
          issues.push({tab,plan,kind:'contradiction',text:`${accessLabel(plan)} / ${dailyHubTabLabel(tab)}: Celá ponuka je zapnutá, no panel je ${state==='blurred'?'ZAMKNUTÝ':'SKRYTÝ'}.`});
        }
        // A deliberate ZAMKNÚŤ/SKRYŤ is not an accidental loss of active picks.
        if(state==='active'&&bestLower&&count<bestLower.count){
          issues.push({tab,plan,kind:'hierarchy',text:`${accessLabel(plan)} / ${dailyHubTabLabel(tab)}: ${count===11?'VŠETKY':count} riadkov, menej než ${accessLabel(bestLower.plan)} (${bestLower.count===11?'VŠETKY':bestLower.count}).`});
        }
        if(!bestLower||count>bestLower.count)bestLower={plan,count};
      });
    });
    return issues;
  }
  function adminDailyHubAccessAuditHtml(){
    const issues=adminDailyHubAccessAudit();
    if(!issues.length)return '<p class="admin-daily-access-ok">Kontrola nastavení: bez prázdnych aktívnych panelov a rozporov medzi levelmi.</p>';
    return `<details class="admin-daily-access-audit" open><summary>Prístupy na kontrolu (${issues.length})</summary><p>Publikované aj rozpracované pravidlá môžu vytvárať prázdne panely či nižšie práva vo vyššom leveli. Táto kontrola nič automaticky nemení.</p><ul>${issues.map(issue=>`<li data-admin-access-issue="${issue.kind}" data-admin-access-tab="${escapeHtml(issue.tab)}" data-admin-access-plan="${escapeHtml(issue.plan)}">${escapeHtml(issue.text)}</li>`).join('')}</ul></details>`;
  }

  function renderAdminLayout(){
    const levelLabel=accessLabel(state.adminPlan);
    const hub=dailyHubConfig();
    const emptyPanelKeys=new Set(adminDailyHubAccessAudit().filter(issue=>issue.kind==='empty').map(issue=>`${issue.plan}:${issue.tab}`));
    const tabOrderControls=orderedDailyHubTabs().map((id,index,order)=>`<div class="admin-tab-sort-item" draggable="true" data-admin-hub-order-item="${id}"><span class="admin-tab-sort-grip" aria-hidden="true">⠿</span><strong>${index+1}. ${escapeHtml(dailyHubTabLabel(id))}</strong><span class="admin-tab-sort-actions"><button type="button" data-admin-hub-order-step="-1" data-admin-hub-order-id="${id}" aria-label="Posunúť ${escapeHtml(dailyHubTabLabel(id))} vyššie" ${index===0?'disabled':''}>↑</button><button type="button" data-admin-hub-order-step="1" data-admin-hub-order-id="${id}" aria-label="Posunúť ${escapeHtml(dailyHubTabLabel(id))} nižšie" ${index===order.length-1?'disabled':''}>↓</button></span></div>`).join('');
    const rows=orderedDailyHubTabs().map(tab=>{
      const tc=hub.tabs?.[tab]||{},rule=tc.plans?.[state.adminPlan]||{},globalOn=tc.enabled!==false;
      const visible=String(rule.visible_rows??0).toUpperCase(),display=String(rule.display_state||((rule.tab_enabled!==false)?'active':'hidden'));
      const selection=String(rule.selection_mode||'first'),overrides=rule.row_overrides&&typeof rule.row_overrides==='object'?rule.row_overrides:{};
      const statsSource=Object.hasOwn(STATS_MARKET_TABS,tab);
      const statsOff=tc.exclude_from_stats===true||!globalOn;
      const marketName=dailyHubTabLabel(tab);
      const showZeroRowsWarning=emptyPanelKeys.has(`${state.adminPlan}:${tab}`);
      const statsToggle=statsSource
        ?`<label class="admin-market-stats-toggle"><input type="checkbox" data-admin-market-exclude-stats="${tab}" ${statsOff?'checked':''} ${!globalOn?'disabled':''}><span><strong>Vylúčiť ${escapeHtml(marketName)} zo STATS</strong><small>Globálne vypnutie kategórie ju automaticky vyradí zo STATS. Toto nastavenie ju môže vyradiť aj keď zostane na webe. Platí pre všetky levely, bez mazania historických výsledkov.</small></span></label>`
        :'';
      const rowOverrides=[1,2,3,4,5,6,7,8,9,10].map(position=>{const mode=String(overrides[position]||'active');return `<label><span>${position}</span><select data-admin-hub-row-state="${position}" data-admin-hub-tab="${tab}"><option value="active"${mode==='active'?' selected':''}>SHOW</option><option value="blurred"${mode==='blurred'?' selected':''}>BLUR</option><option value="hidden"${mode==='hidden'?' selected':''}>HIDE</option></select></label>`;}).join('');
      return `<div class="admin-daily-matrix-row${globalOn?'':' is-global-off'}${display==='hidden'?' is-level-off':''}" data-admin-hub-tab-card="${tab}">
        <div class="admin-daily-category"><strong>${escapeHtml(marketName)}</strong><small>${!statsSource?(globalOn?'Súhrnný pohľad · bez vlastného STATS zdroja':'Globálne vypnuté'):(globalOn?(tc.exclude_from_stats===true?'Web zapnutý · STATS vypnuté':'Web + STATS zapnuté'):'Web + STATS vypnuté')}</small>${showZeroRowsWarning?'<small class="admin-daily-zero-warning">0 efektívne odomknutých riadkov · skontroluj ručné pravidlá</small>':''}</div>
        <label class="admin-switch-compact"><input type="checkbox" data-admin-hub-global-field="enabled" data-admin-hub-tab="${tab}" ${globalOn?'checked':''}><span>${tab==='prime'?'ACCA aktívna':'Na webe'}</span></label>
        <label class="admin-daily-row-count"><span>Prístup pre ${escapeHtml(levelLabel)}</span><select data-admin-hub-field="display_state" data-admin-hub-tab="${tab}" ${!globalOn?'disabled':''}><option value="active"${display==='active'?' selected':''}>ZOBRAZIŤ</option><option value="blurred"${display==='blurred'?' selected':''}>ZAMKNÚŤ</option><option value="hidden"${display==='hidden'?' selected':''}>SKRYŤ</option></select></label>
        <label class="admin-daily-row-count"><span>Odomknuté riadky</span><select data-admin-hub-field="visible_rows" data-admin-hub-tab="${tab}" ${!globalOn||display!=='active'?'disabled':''}>${[0,1,2,3,4,5,6,7,8,9,10,'ALL'].map(v=>`<option value="${v}"${visible===String(v).toUpperCase()?' selected':''}>${String(v).toUpperCase()==='ALL'?'VŠETKY':v}</option>`).join('')}</select></label><label class="admin-daily-row-count"><span>Výber</span><select data-admin-hub-field="selection_mode" data-admin-hub-tab="${tab}" ${!globalOn||display!=='active'?'disabled':''}><option value="first"${selection==='first'?' selected':''}>PRVÉ</option><option value="stable_random"${selection==='stable_random'?' selected':''}>NÁHODNÉ / DEŇ</option></select></label><label class="admin-switch-compact"><input type="checkbox" data-admin-hub-field="blur_remaining" data-admin-hub-tab="${tab}" ${rule.blur_remaining!==false?'checked':''} ${!globalOn||display==='hidden'?'disabled':''}><span>Zamknúť zvyšok</span></label><label class="admin-switch-compact"><input type="checkbox" data-admin-hub-field="see_all" data-admin-hub-tab="${tab}" ${rule.see_all===true?'checked':''} ${!globalOn||display!=='active'?'disabled':''}><span>Celá ponuka</span></label><details class="admin-row-overrides admin-row-advanced"><summary><span>Pokročilé nastavenia</span><small>Ručné pravidlá pre jednotlivé pozície</small></summary><div class="admin-row-advanced-body"><strong>Riadky 1–10 · SHOW / BLUR / HIDE</strong><div>${rowOverrides}</div><small>BLUR a HIDE neposielajú citlivý obsah do prehliadača. Pri NÁHODNÉ / DEŇ zostáva výber stabilný celý deň pre konkrétny účet.</small>${statsToggle}</div></details>
      </div>`;
    }).join('');
    const activeView=['access','daily','order'].includes(state.adminLayoutView)?state.adminLayoutView:'access';
    const view=(!membershipHierarchy.includes(state.adminPlan)&&activeView==='daily')?'access':activeView;
    return `<section class="admin-ux-section admin-daily-settings-v687">
      <div class="admin-admin-guide">
        <div><span>1</span><strong>Vyber úroveň účtu</strong><small>Prístupy a denná ponuka patria zvolenému levelu; poradie je globálne</small></div>
        <div><span>2</span><strong>Nastav dennú ponuku</strong><small>Urči, ktoré karty vidí a koľko riadkov má odomknutých</small></div>
        <div><span>3</span><strong>Publikuj zmeny</strong><small>Až tlačidlo Publikovať prenesie konfiguráciu na live web</small></div>
      </div>
      <div class="admin-level-focus-card">
        <div><small>UPRAVUJEŠ PRÍSTUP PRE</small><strong>${escapeHtml(levelLabel)}</strong><span>Všetky nastavenia viditeľnosti a prístupu pre tento level upravíš na jednom mieste. Zmeny sa prejavia až po publikovaní.</span></div>
        ${adminLevelChips(state.adminPlan,'admin-plan-chip',true)}
      </div>
      ${adminSubnav('layout',view,[['access','Prístupy a limity','Výsledky · detail · história'],['daily','Denná ponuka','SHOW / BLUR / HIDE · riadky'],['order','Poradie kategórií','Spoločné pre všetky levely']])}
      <div class="admin-subpanel" data-admin-subpanel="layout:access"${adminSubpanelHidden('layout','access',view)}>
        ${renderAdminDisplayAccess(state.adminPlan)}
      </div>
      <div class="admin-subpanel" data-admin-subpanel="layout:daily"${adminSubpanelHidden('layout','daily',view)}>
      <div class="admin-daily-preset-bar"><div><strong>Rýchle nastavenie pre ${escapeHtml(levelLabel)}</strong><span>Voliteľné. Prepíše iba pravidlá dennej ponuky pre tento level, nie globálne zapnutie kategórií.</span></div><div><button type="button" data-admin-daily-preset="full">Plný prístup</button><button type="button" data-admin-daily-preset="preview3">3 riadky</button><button type="button" data-admin-daily-preset="rookie2">2 náhodné + blur</button><button type="button" data-admin-daily-preset="blurred">Rozmazať panely</button><button type="button" data-admin-daily-preset="hidden">Skryť všetko</button></div></div></div>
      <div class="admin-subpanel" data-admin-subpanel="layout:order"${adminSubpanelHidden('layout','order',view)}>
      <section class="admin-tab-sort-shell" aria-label="Poradie záložiek Dnešné predikcie"><header><div><small>PORADIE NA WEBE</small><h3>Poradie kategórií Dnešných predikcií</h3><p>Potiahni kategóriu alebo použi šípky. Poradie bude rovnaké pre všetky levely po kliknutí na Publikovať.</p></div><button type="button" class="btn btn-ghost" data-admin-hub-order-reset>Predvolené poradie</button></header><div class="admin-tab-sort-grid">${tabOrderControls}</div></section>
      </div>
      <div class="admin-subpanel" data-admin-subpanel="layout:daily"${adminSubpanelHidden('layout','daily',view)}>
      <div class="admin-daily-matrix-card">
        <header><div><small>DENNÁ PONUKA</small><h3>Čo uvidí ${escapeHtml(levelLabel)}</h3><p>Domovská stránka drží maximálne 10 pozícií. „VŠETKY“ odomkne všetky aktuálne riadky. „Celá ponuka“ dovolí otvoriť rozšírený zoznam.</p></div><button class="btn btn-ghost" type="button" data-admin-action="preview">Náhľad ako ${escapeHtml(levelLabel)}</button></header>
        ${adminDailyHubAccessAuditHtml()}
        <div class="admin-daily-matrix-head"><span>Kategória</span><span>Globálne</span><span>Panel</span><span>Riadky</span><span>Výber</span><span>Zvyšok</span><span>Celá ponuka</span></div>
        <div class="admin-daily-matrix">${rows}</div>
        <div class="admin-admin-legend"><span><i class="is-global"></i><b>SHOW</b> = plný obsah</span><span><i class="is-level"></i><b>BLUR</b> = viditeľný premium teaser bez citlivých dát v HTML</span><span><i class="is-lock"></i><b>HIDE</b> = prvok sa pre level nezobrazí</span></div>
      </div></div>
    </section>`;
  }

  function activeAdminBanners(){
    const count=Math.max(1,Math.min(5,Number(state.ui?.hero_banner?.slot_count)||1));
    return Array.from({length:count},(_,i)=>({
      id:`HERO_BANNER_${i+1}`,
      item:elements()?.[`HERO_BANNER_${i+1}`]||{content:{}}
    }));
  }
  function adminPreviewEntry(entries=activeAdminBanners()){
    const pinned=String(state.adminPreviewPinnedId||'');
    if(/^HERO_BANNER_[1-5]$/.test(pinned)&&elements()?.[pinned])
      return {id:pinned,item:elements()[pinned]};
    return entries[state.adminPreviewIndex]||entries[0];
  }
  function adminPreviewStatus(entries,entry){
    if(state.adminPreviewPinnedId){
      const slot=String(entry?.id||'').split('_').pop();
      const active=entries.some(x=>x.id===entry?.id);
      return 'Banner '+slot+' · náhľad úprav'+(active?'':' (mimo rotácie)');
    }
    return 'Banner '+(state.adminPreviewIndex+1)+' / '+entries.length+' · '+(state.adminPreviewPaused?'pozastavené':'živý náhľad');
  }
  function adminHeroPreviewCard(entry,mode){
    const c=entry.item?.content||{};
    const desktop=safePhotoUrl(c.image_url||'')||'/assets/hero-reference-exact-v680.webp';
    const mobile=safePhotoUrl(c.mobile_image_url||'')||desktop;
    const img=mode==='mobile'?mobile:desktop;
    const eyebrow=Object.prototype.hasOwnProperty.call(c,'eyebrow')?String(c.eyebrow||'').trim():'BLINQ';
    const headline=String(c.headline||'').trim();
    const subtitle=String(c.text||'').trim();
    const social=heroSocialLinksHtml(c,true,true);
    const copy=c.show_copy===false?'':`<div class="admin-hero-preview-copy">${eyebrow?`<small>${bannerLineHtml(eyebrow)}</small>`:''}${headline?`<strong>${bannerLineHtml(headline)}</strong>`:''}${subtitle?`<p>${bannerLineHtml(subtitle)}</p>`:''}${c.button_text?`<b>${bannerLineHtml(c.button_text)} →</b>`:''}</div>`;
    const clampSize=(value,min,max,fallback)=>value!=null&&Number.isFinite(Number(value))?Math.max(min,Math.min(max,Number(value))):fallback;
    const previewWidth=mode==='mobile'?370:1396;
    const desktopHeadline=clampSize(c.desktop_headline_size??c.headline_size,12,72,36);
    const mobileHeadline=clampSize(c.mobile_headline_size??c.desktop_headline_size??c.headline_size,12,72,30);
    const desktopText=clampSize(c.desktop_text_size??c.text_size,9,32,14);
    const mobileText=clampSize(c.mobile_text_size??c.desktop_text_size??c.text_size,9,32,12);
    const desktopEyebrow=clampSize(c.desktop_eyebrow_size??c.eyebrow_size,7,18,10);
    const mobileEyebrow=clampSize(c.mobile_eyebrow_size??c.desktop_eyebrow_size??c.eyebrow_size,7,18,9);
    const previewHeadline=mode==='mobile'?mobileHeadline:desktopHeadline;
    const previewText=mode==='mobile'?mobileText:desktopText;
    const previewEyebrow=mode==='mobile'?mobileEyebrow:desktopEyebrow;
    const previewStyle=bannerCreativeStyle(c).replace(/"$/,`;--preview-headline-ratio:${100*previewHeadline/previewWidth};--preview-text-ratio:${100*previewText/previewWidth};--preview-eyebrow-ratio:${100*previewEyebrow/previewWidth};--preview-gap-ratio:${700/previewWidth}"`);
    return `<div class="lean-admin-preview ${mode}${bannerCreativeClasses(c)} is-active" ${previewStyle} data-preview-slot="${escapeHtml(entry.id)}"><img src="${escapeHtml(img)}" alt="" loading="lazy">${copy}${social}</div>`;
  }
  function syncAdminHeroPreview(){
    const stage=document.querySelector('#adminHeroLivePreview');
    if(!stage||state.route!=='admin'||state.adminTab!=='banners')return;
    const entries=activeAdminBanners();
    state.adminPreviewIndex=((state.adminPreviewIndex%entries.length)+entries.length)%entries.length;
    const entry=adminPreviewEntry(entries);
    for(const mode of ['desktop','mobile']){
      const host=stage.querySelector(`[data-admin-preview-card="${mode}"]`);
      if(host)host.innerHTML=adminHeroPreviewCard(entry,mode);
    }
    const status=stage.querySelector('[data-admin-preview-status]');
    if(status)status.textContent=adminPreviewStatus(entries,entry);
    const pause=stage.querySelector('[data-admin-preview-pause]');
    if(pause){pause.textContent=state.adminPreviewPaused?'Spustiť':'Pozastaviť';pause.setAttribute('aria-pressed',String(state.adminPreviewPaused));}
    stage.querySelectorAll('[data-admin-preview-dot]').forEach(dot=>{
      const active=!state.adminPreviewPinnedId&&Number(dot.dataset.adminPreviewDot)===state.adminPreviewIndex;
      dot.classList.toggle('is-active',active);
      dot.setAttribute('aria-current',String(active));
    });
  }
  function stageAdminHeroPreviewReplay(){
    const stage=document.querySelector('#adminHeroLivePreview');
    if(!stage)return;
    stage.querySelectorAll('.lean-admin-preview.is-active').forEach(card=>{
      card.classList.remove('is-active');
      void card.offsetWidth;
      card.classList.add('is-active');
    });
  }
  function startAdminHeroPreview(){
    if(state.adminPreviewTimer){clearInterval(state.adminPreviewTimer);state.adminPreviewTimer=null;}
    if(state.route!=='admin'||state.adminTab!=='banners'||state.ui?.hero_banner?.auto_rotate===false)return;
    const entries=activeAdminBanners();
    if(entries.length<2||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
    const seconds=Math.max(3,Math.min(10,Number(state.ui?.hero_banner?.rotation_seconds)||6));
    state.adminPreviewTimer=setInterval(()=>{
      if(document.hidden||state.adminPreviewPaused||state.route!=='admin'||state.adminTab!=='banners')return;
      state.adminPreviewIndex=(state.adminPreviewIndex+1)%activeAdminBanners().length;
      syncAdminHeroPreview();
    },seconds*1000);
  }
  function renderAdminBanners(){
    const heroIds=[1,2,3,4,5].map(i=>`HERO_BANNER_${i}`);
    if(!heroIds.includes(state.selectedElement))state.selectedElement='HERO_BANNER_1';
    const selectedId=state.selectedElement;
    const item=elements()?.[selectedId]||elements()?.HERO_BANNER_1||{};
    const c=item.content=item.content||{};
    const globalHero=state.ui.hero_banner=state.ui.hero_banner||{};
    const activeCount=Math.max(1,Math.min(5,Number(globalHero.slot_count)||1));
    const rotation=Math.max(3,Math.min(10,Number(globalHero.rotation_seconds)||6));
    const entries=activeAdminBanners();
    state.adminPreviewIndex=Math.max(0,Math.min(state.adminPreviewIndex,entries.length-1));
    const previewEntry=adminPreviewEntry(entries);
    const hero1=elements()?.HERO_BANNER_1?.content||{};
    const bg=safePhotoUrl(hero1.site_background_url||'')||String(state.presentationConfig?.theme?.background?.image||'/assets/blinq_page_background.webp');
    const mobileBg=safePhotoUrl(hero1.site_mobile_background_url)||'/assets/blinq_mobile_court.webp';
    const effects=['fade-up','fade-down','fade','slide-up','slide-down','zoom-in','zoom-out','blur-in','diagonal-wipe','vertical-wipe','curtain-open','mosaic-grid','parallax','ken-burns','reveal-left','reveal-right','flip-in','tilt-in','focus-pulse','soft-glitch'];
    const tabs=heroIds.map((id,index)=>{
      const slot=elements()?.[id]||{},content=slot.content||{},active=index<activeCount,selected=id===selectedId,ready=Boolean(String(content.image_url||'').trim());
      return `<button type="button" class="admin-hero-tab${selected?' is-selected':''}${active?' is-live':''}${ready?' is-ready':''}" data-admin-element="${id}" aria-pressed="${selected}"><span>0${index+1}</span><strong>Banner ${index+1}</strong><small>${active?'AKTÍVNY':ready?'PRIPRAVENÝ':'NEAKTÍVNY'}</small></button>`;
    }).join('');
    const countOptions=[1,2,3,4,5].map(n=>`<option value="${n}"${n===activeCount?' selected':''}>${n}</option>`).join('');
    const delayOptions=[3,4,5,6,7,8,9,10].map(n=>`<option value="${n}"${n===rotation?' selected':''}>${n} s</option>`).join('');
    const sizes=(values,current,fallback)=>values.map(n=>`<option value="${n}"${n===(Number(current)||fallback)?' selected':''}>${n} px</option>`).join('');
    return `<section class="admin-ux-section lean-admin-banners admin-hero-manager" data-simple-banner="${escapeHtml(selectedId)}">
      <div class="admin-ux-heading"><div><small>BANNERY</small><h2>Horný banner · Hero bannery</h2><p>Tu upravuješ horný promo banner, jeho obrázok, text a rotáciu. Pozadie celej stránky (1920 × 1080 px / 1080 × 1920 px) sa nastavuje samostatne nižšie.</p></div></div>
      <div class="admin-hero-carousel-controls">
        <label><span>Počet aktívnych bannerov</span><select data-admin-hero-count>${countOptions}</select><small>Zvolený počet z piatich pozícií.</small></label>
        <label><span>Interval automatickej zmeny</span><select data-admin-hero-seconds>${delayOptions}</select><small>3 až 10 sekúnd, rovnako ako na webe.</small></label>
        <div class="admin-hero-rotation-status"><i></i><div><strong>${activeCount>1?'Živá rotácia':'Jeden banner'}</strong><small>${activeCount>1?'Náhľad sa prepína, editačný formulár zostáva na vybranom bannere.':'Pridaj druhý aktívny banner pre rotáciu.'}</small></div></div>
      </div>
      <div class="admin-hero-tabs" role="group" aria-label="Vybrať banner na úpravu">${tabs}</div>
      <section class="admin-hero-preview-stage" id="adminHeroLivePreview" aria-label="Živý náhľad carouselu">
        <div class="admin-hero-preview-toolbar"><div><small>ŽIVÝ NÁHĽAD</small><strong data-admin-preview-status>${escapeHtml(adminPreviewStatus(entries,previewEntry))}</strong></div><div class="admin-hero-preview-actions"><button type="button" data-admin-preview-step="-1" aria-label="Predchádzajúci banner">‹</button><button type="button" data-admin-preview-pause aria-pressed="${state.adminPreviewPaused}">${state.adminPreviewPaused?'Spustiť':'Pozastaviť'}</button><button type="button" data-admin-preview-step="1" aria-label="Nasledujúci banner">›</button></div></div>
        <div class="lean-admin-preview-grid"><div><span>PC · zobrazenie pri šírke 1440 px</span><div data-admin-preview-card="desktop">${adminHeroPreviewCard(previewEntry,'desktop')}</div></div><div><span>Mobil · zobrazenie pri šírke 390 px</span><div data-admin-preview-card="mobile">${adminHeroPreviewCard(previewEntry,'mobile')}</div></div></div>
        <div class="admin-hero-preview-dots" aria-label="Pozícia náhľadu">${entries.map((_,i)=>`<button type="button" data-admin-preview-dot="${i}" class="${i===state.adminPreviewIndex?'is-active':''}" aria-current="${i===state.adminPreviewIndex}" aria-label="Zobraziť banner ${i+1}"></button>`).join('')}</div>
      </section>
      <div class="admin-form-section admin-banner-image-editor admin-banner-workbench"><div class="admin-form-section-title"><strong>Banner štúdio · Banner ${escapeHtml(selectedId.split('_').pop())}</strong><span>Upravuj PC a mobil pohodlne vedľa seba. Polohy X/Y sa prejavujú okamžite v živom náhľade nad týmto panelom.</span></div><div class="admin-form-grid">
        <div class="admin-banner-media-urls span-2">
        <label class="admin-banner-media-url">Desktop hero · plocha 1396×203 px pri šírke 1440 px · export 2792×406 px (≈6,88 : 1)<input data-simple-banner-field="image_url" value="${escapeHtml(c.image_url||'')}" placeholder="/assets/hero.webp"></label>
        <label class="admin-banner-media-url">Mobilný hero · náhľad 370×128 px · export 1110×384 px (≈2,89 : 1)<input data-simple-banner-field="mobile_image_url" value="${escapeHtml(c.mobile_image_url||'')}" placeholder="/assets/hero-mobile.webp"></label>
        </div>
        <div class="admin-banner-layout-grid span-2">
          <section class="admin-banner-device-panel admin-banner-device-desktop" aria-label="Nastavenia PC bannera">
            <header class="admin-banner-device-heading"><span class="admin-banner-device-icon" aria-hidden="true">▣</span><div><strong>Desktop</strong><small>Obrázok, text a sociálne odkazy</small></div><span class="admin-banner-device-tag">PC · 1440 px</span></header>
          <fieldset><legend>Desktop · poloha obrázka</legend><label>Vyplnenie<select data-simple-banner-field="desktop_image_fit"><option value="cover"${String(c.desktop_image_fit??c.image_fit??'cover')!=='contain'?' selected':''}>Cover · vyplniť a orezať</option><option value="contain"${String(c.desktop_image_fit??c.image_fit??'cover')==='contain'?' selected':''}>Contain · celý obrázok</option></select></label><label>Priblíženie %<input type="number" min="100" max="200" step="5" data-simple-banner-field="desktop_image_zoom" value="${c.desktop_image_zoom==null?100:Math.max(100,Math.min(200,Number(c.desktop_image_zoom)||100))}"></label><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_image_x" value="${Number.isFinite(Number(c.desktop_image_x))?Number(c.desktop_image_x):50}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_image_y" value="${Number.isFinite(Number(c.desktop_image_y))?Number(c.desktop_image_y):50}"></label></fieldset>
          <fieldset><legend>Desktop · text</legend><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_text_x" value="${Number.isFinite(Number(c.desktop_text_x))?Number(c.desktop_text_x):3}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_text_y" value="${Number.isFinite(Number(c.desktop_text_y))?Number(c.desktop_text_y):50}"></label><label>Šírka %<input type="number" min="18" max="96" step="1" data-simple-banner-field="desktop_text_width" value="${Number.isFinite(Number(c.desktop_text_width))?Number(c.desktop_text_width):42}"></label></fieldset>
          <fieldset><legend>Desktop · sociálne tlačidlá</legend><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_social_x" value="${Number.isFinite(Number(c.desktop_social_x))?Number(c.desktop_social_x):3}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="desktop_social_y" value="${Number.isFinite(Number(c.desktop_social_y))?Number(c.desktop_social_y):76}"></label><label>Písmo px<input type="number" min="7" max="22" step="1" data-simple-banner-field="desktop_social_size" value="${Number.isFinite(Number(c.desktop_social_size))?Number(c.desktop_social_size):11}"></label><label>Rozloženie<select data-simple-banner-field="desktop_social_layout"><option value="row"${String(c.desktop_social_layout||'row')==='row'?' selected':''}>Vedľa seba</option><option value="column"${String(c.desktop_social_layout||'row')==='column'?' selected':''}>Pod sebou</option></select></label></fieldset>
          <fieldset><legend>Desktop · ľavý tieň</legend><label>Intenzita (0 = vypnutý)<input type="number" min="0" max="10" step="1" data-simple-banner-field="desktop_shadow_strength" value="${c.desktop_shadow_strength==null?10:Math.max(0,Math.min(10,Number(c.desktop_shadow_strength)||0))}"></label></fieldset>
          </section>
          <section class="admin-banner-device-panel admin-banner-device-mobile" aria-label="Nastavenia mobilného bannera">
            <header class="admin-banner-device-heading"><span class="admin-banner-device-icon" aria-hidden="true">▯</span><div><strong>Mobil</strong><small>Vlastné polohy a veľkosti</small></div><span class="admin-banner-device-tag">390 px</span></header>
          <fieldset><legend>Mobil · poloha obrázka</legend><label>Vyplnenie<select data-simple-banner-field="mobile_image_fit"><option value="cover"${String(c.mobile_image_fit??c.image_fit??'cover')!=='contain'?' selected':''}>Cover · vyplniť a orezať</option><option value="contain"${String(c.mobile_image_fit??c.image_fit??'cover')==='contain'?' selected':''}>Contain · celý obrázok</option></select></label><label>Priblíženie %<input type="number" min="100" max="200" step="5" data-simple-banner-field="mobile_image_zoom" value="${c.mobile_image_zoom==null?100:Math.max(100,Math.min(200,Number(c.mobile_image_zoom)||100))}"></label><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_image_x" value="${Number.isFinite(Number(c.mobile_image_x))?Number(c.mobile_image_x):50}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_image_y" value="${Number.isFinite(Number(c.mobile_image_y))?Number(c.mobile_image_y):50}"></label></fieldset>
          <fieldset><legend>Mobil · text</legend><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_text_x" value="${Number.isFinite(Number(c.mobile_text_x))?Number(c.mobile_text_x):4}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_text_y" value="${Number.isFinite(Number(c.mobile_text_y))?Number(c.mobile_text_y):50}"></label><label>Šírka %<input type="number" min="22" max="96" step="1" data-simple-banner-field="mobile_text_width" value="${Number.isFinite(Number(c.mobile_text_width))?Number(c.mobile_text_width):70}"></label></fieldset>
          <fieldset><legend>Mobil · sociálne tlačidlá</legend><label>X %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_social_x" value="${Number.isFinite(Number(c.mobile_social_x))?Number(c.mobile_social_x):4}"></label><label>Y %<input type="number" min="0" max="100" step="1" data-simple-banner-field="mobile_social_y" value="${Number.isFinite(Number(c.mobile_social_y))?Number(c.mobile_social_y):76}"></label><label>Písmo px<input type="number" min="7" max="22" step="1" data-simple-banner-field="mobile_social_size" value="${Number.isFinite(Number(c.mobile_social_size))?Number(c.mobile_social_size):10}"></label><label>Rozloženie<select data-simple-banner-field="mobile_social_layout"><option value="row"${String(c.mobile_social_layout||'row')==='row'?' selected':''}>Vedľa seba</option><option value="column"${String(c.mobile_social_layout||'row')==='column'?' selected':''}>Pod sebou</option></select></label></fieldset>
          <fieldset><legend>Mobil · ľavý tieň</legend><label>Intenzita (0 = vypnutý)<input type="number" min="0" max="10" step="1" data-simple-banner-field="mobile_shadow_strength" value="${c.mobile_shadow_strength==null?10:Math.max(0,Math.min(10,Number(c.mobile_shadow_strength)||0))}"></label></fieldset>
          </section>
        </div>
        <p class="admin-banner-layout-help span-2">Rozmery sú určené podľa aktuálneho bannerového okna, nie podľa pôvodného obrázka. PC náhľad simuluje plochu 1396×203 px pri šírke stránky 1440 px (pomer ≈6,88 : 1); export 2792×406 px je verzia s dvojnásobným rozlíšením. Mobilný náhľad simuluje 370×128 px (pomer ≈2,89 : 1); export 1110×384 px je trojnásobný. Na mobiloch je výška bannera 128 px, šírka sa mení podľa zariadenia (napríklad pri šírke 360 px môže byť plocha 360×128 px), preto sa mení aj orez. Režim Cover vyplní okno s možným orezom, Contain ukáže celý obrázok s prípadnými okrajmi. Priblíženie nad 100 % vytvorí výrez a umožní viditeľný posun X/Y aj pri obrázku s rovnakým pomerom strán ako banner; dôležitý motív nechaj v bezpečnej časti. Text vložený priamo do obrázka sa môže orezať tiež — na nadpisy použi samostatné polia bannera. Polohy X/Y určujú vodorovné a zvislé umiestnenie v %; šírka textu riadi zalomenie. Výsledok over v PC aj mobilnom náhľade a na živej stránke.</p>
        <label class="admin-toggle-line admin-banner-copy-toggle span-2"><input type="checkbox" data-simple-banner-field="show_copy" ${c.show_copy!==false?'checked':''}><span>Zobraziť text nad obrázkom</span></label>
      </div></div>
      <div class="admin-hero-selected-head"><div><small>UPRAVUJEŠ</small><strong>${escapeHtml(item.label||selectedId)}</strong></div><span>${Number(selectedId.split('_').pop())<=activeCount?'V rotácii':'Neaktívny banner'}</span></div>
      <div class="admin-form-section admin-banner-copy-editor"><div class="admin-form-section-title"><strong>Text bannera</strong><span>Prázdne pole zostane skryté. Pôvodný skrytý doplnkový nadpis sa nepoužíva.</span></div><div class="admin-form-grid">
        <label>Popiska <small>(prázdne = skryť)</small><input data-simple-banner-field="eyebrow" value="${escapeHtml(c.eyebrow||'')}"></label>
        <label>Animácia<select data-simple-banner-field="effect">${effects.map(v=>`<option value="${v}"${v===(c.effect||'fade-up')?' selected':''}>${v}</option>`).join('')}</select></label>
        <label class="span-2">Nadpis <small>(Enter = ručné zalomenie)</small><textarea rows="2" data-simple-banner-field="headline">${escapeHtml(c.headline||'')}</textarea></label>
        <label class="span-2">Podnadpis<textarea rows="3" data-simple-banner-field="text">${escapeHtml(c.text||'')}</textarea></label>
        <label>Text tlačidla<input data-simple-banner-field="button_text" value="${escapeHtml(c.button_text||'')}"></label>
        <label>Odkaz bannera<input data-simple-banner-field="link" value="${escapeHtml(c.link||'')}" placeholder="https://..."></label>
        <div class="admin-banner-social-editor span-2">
          <div class="admin-form-section-title"><strong>Sociálne odkazy</strong><span>Ikona + aktívny modrý hyperlink. Prázdny link sa nezobrazí.</span></div>
          <div class="admin-banner-social-grid">
            ${['telegram','youtube','instagram','facebook','x','tiktok'].map(network=>`<div class="admin-banner-social-row"><strong>${bannerSocialLabel(network)}</strong><label><span>Text</span><input data-simple-banner-field="social_${network}_text" value="${escapeHtml(c[`social_${network}_text`]||bannerSocialLabel(network))}" placeholder="${bannerSocialLabel(network)}"></label><label><span>Link</span><input data-simple-banner-field="social_${network}_link" value="${escapeHtml(c[`social_${network}_link`]||c[`social_${network}`]||'')}" placeholder="https://..."></label></div>`).join('')}
          </div>
        </div>
      </div></div>
      <div class="admin-form-section admin-banner-typography"><div class="admin-form-section-title"><strong>Veľkosť a farba textu</strong><span>Desktop a mobil sa nastavujú samostatne; farby zostávajú spoločné.</span></div><div class="admin-banner-type-grid">
        <label><span>Desktop · nadpis</span><select data-simple-banner-field="desktop_headline_size">${sizes([12,14,16,18,20,24,28,32,36,40,44,48,56,64,72],c.desktop_headline_size??c.headline_size,36)}</select></label>
        <label><span>Mobil · nadpis</span><select data-simple-banner-field="mobile_headline_size">${sizes([12,14,16,18,20,24,28,32,36,40,44,48,56,64,72],c.mobile_headline_size??c.desktop_headline_size??c.headline_size,30)}</select></label>
        <label><span>Desktop · podnadpis</span><select data-simple-banner-field="desktop_text_size">${sizes([9,10,11,12,14,16,18,20,24,28],c.desktop_text_size??c.text_size,14)}</select></label>
        <label><span>Mobil · podnadpis</span><select data-simple-banner-field="mobile_text_size">${sizes([9,10,11,12,14,16,18,20,24,28],c.mobile_text_size??c.desktop_text_size??c.text_size,12)}</select></label>
        <label><span>Desktop · popiska</span><select data-simple-banner-field="desktop_eyebrow_size">${sizes([7,8,9,10,11,12,14,16,18],c.desktop_eyebrow_size??c.eyebrow_size,10)}</select></label>
        <label><span>Mobil · popiska</span><select data-simple-banner-field="mobile_eyebrow_size">${sizes([7,8,9,10,11,12,14,16,18],c.mobile_eyebrow_size??c.desktop_eyebrow_size??c.eyebrow_size,9)}</select></label>
        <label><span>Nadpis · farba</span><select data-simple-banner-field="headline_color">${bannerColorOptions(c.headline_color)}</select></label>
        <label><span>Podnadpis · farba</span><select data-simple-banner-field="text_color">${bannerColorOptions(c.text_color)}</select></label>
        <label><span>Popiska · farba</span><select data-simple-banner-field="eyebrow_color">${bannerColorOptions(c.eyebrow_color)}</select></label>
      </div></div>
      <div class="admin-form-section admin-page-background-editor" data-simple-banner="HERO_BANNER_1"><div class="admin-form-section-title"><strong>Pozadie hlavnej stránky · desktop a mobil</strong><span>Toto je pozadie celej stránky, nie obrázok horného hero bannera. Pre oba režimy môžeš nahrať samostatný obrázok alebo zadať URL. Skontroluj náhľad a klikni na Publikovať.</span></div><div class="admin-background-size-guide" aria-label="Odporúčané rozmery pozadia"><div class="admin-background-size-item"><strong>Desktop pozadie</strong><b>1920 × 1080 px</b><small>Odporúčané rozlíšenie · horizontálne (16 : 9)</small></div><div class="admin-background-size-item"><strong>Mobilné pozadie</strong><b>1080 × 1920 px</b><small>Odporúčané rozlíšenie · vertikálne (9 : 16) · používa sa pri šírke do 600 px vrátane</small></div></div><p class="admin-background-size-note">Pri šírke 601 px a viac sa používa desktopové pozadie. Zobrazenie používa režim cover, takže podľa obrazovky môže dôjsť k orezu okrajov. Nejde o rozmery horného bannera.</p><div class="admin-form-grid">
        <label class="span-2">Desktop pozadie · odporúčané 1920 × 1080 px<input data-simple-banner-field="site_background_url" value="${escapeHtml(hero1.site_background_url||bg)}" placeholder="/assets/blinq_page_background.webp"></label>
        <label class="span-2">Mobilné pozadie · odporúčané 1080 × 1920 px (do šírky 600 px)<input data-simple-banner-field="site_mobile_background_url" value="${escapeHtml(hero1.site_mobile_background_url||mobileBg)}" placeholder="/assets/blinq_mobile_court.webp"></label>
        <div class="admin-page-background-previews span-2"><figure><img src="${escapeHtml(safePhotoUrl(bg)||'/assets/blinq_page_background.webp')}" alt="Náhľad desktopového pozadia" loading="lazy"><figcaption>Desktop · náhľad 16 : 9</figcaption></figure><figure><img src="${escapeHtml(mobileBg)}" alt="Náhľad mobilného pozadia" loading="lazy"><figcaption>Mobil · náhľad 9 : 16 (do 600 px)</figcaption></figure></div>
      </div></div>
      <div class="admin-banner-save-note"><span></span><strong>Zmeny sú zatiaľ iba v koncepte.</strong><small>Po kontrole klikni na Publikovať v lište dole.</small></div>
    </section>`;
  }
  function userDateValue(value){ if(!value)return ''; const d=new Date(value); if(Number.isNaN(d.getTime()))return ''; const pad=n=>String(n).padStart(2,'0'); return `${d.getFullYear()}-${pad(d.getMonth()+1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`; }
  function adminTelegramIcon(){
    return `<svg class="admin-tg-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M21.5 3.3 18.3 19c-.24 1.11-.88 1.38-1.79.86l-4.87-3.59-2.35 2.26c-.26.26-.48.48-.98.48l.35-4.96 9.02-8.15c.39-.35-.09-.55-.61-.2L5.92 12.72l-4.8-1.5c-1.04-.33-1.06-1.04.22-1.54L20.1 2.45c.87-.32 1.63.2 1.4.85Z"/></svg>`;
  }
  function adminTgEligible(user){
    if(typeof user?.tg_private_eligible==='boolean')return user.tg_private_eligible;
    return ['active','lifetime'].includes(String(user?.status||'').toLowerCase())&&['elite','legend','goat'].includes(String(user?.plan||'').toLowerCase());
  }
  function adminTgAction(user){
    const explicit=String(user?.tg_private_action||'').toLowerCase();
    if(['add','remove','ok','none'].includes(explicit))return explicit;
    const eligible=adminTgEligible(user),member=Boolean(user?.tg_private_member);
    return eligible&&!member?'add':!eligible&&member?'remove':eligible&&member?'ok':'none';
  }
  function adminUserFilterState(){
    const defaults={q:'',plan:'all',status:'all',sort:'email',loginDate:''};
    state.adminUserFilters={...defaults,...(state.adminUserFilters||{})};
    return state.adminUserFilters;
  }
  function adminUserDateMs(value){const ms=value?new Date(value).getTime():NaN;return Number.isFinite(ms)?ms:null;}
  function adminLoginDay(value){
    const ms=adminUserDateMs(value);
    if(ms===null)return '';
    const parts=new Intl.DateTimeFormat('en-GB',{timeZone:'Europe/Bratislava',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date(ms));
    const part=key=>parts.find(p=>p.type===key)?.value||'';
    return `${part('year')}-${part('month')}-${part('day')}`;
  }
  function adminLoginMatches(value,period,now=Date.now()){
    if(!period)return true;
    const day=adminLoginDay(value),today=adminLoginDay(now);
    if(period==='never')return !day;
    if(!day)return false;
    if(period==='today')return day===today;
    if(period==='yesterday')return day===dateOnlyAddDays(today,-1);
    const days=Number(period);
    return Number.isFinite(days)&&days>0&&day>=dateOnlyAddDays(today,1-days)&&day<=today;
  }
  function adminLastLoginLabel(value){
    const ms=adminUserDateMs(value);
    return ms===null?'Bez záznamu':new Intl.DateTimeFormat('sk-SK',{timeZone:'Europe/Bratislava',day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(ms));
  }
  function adminUserMatchesFilters(user){
    const f=adminUserFilterState(),status=String(user?.status||'').toLowerCase(),plan=String(user?.plan||'').toLowerCase(),nick=String(user?.telegram_nick||''),search=`${user?.email||''} ${nick} ${user?.id||''}`.toLowerCase(),q=String(f.q||'').trim().toLowerCase();
    if(q&&!search.includes(q))return false;
    if(f.plan!=='all'&&plan!==f.plan)return false;
    if(f.status!=='all'&&status!==f.status)return false;
    if(!adminLoginMatches(user?.last_sign_in_at,f.loginDate))return false;
    if(!adminLoginMatches(user?.created_at,f.createdDate))return false;
    return true;
  }
  function adminSortedUsers(users){
    const list=[...(users||[])],sort=adminUserFilterState().sort;
    const text=(u,k)=>String(u?.[k]||'').toLowerCase();
    list.sort((a,b)=>{
      if(sort==='telegram')return text(a,'telegram_nick').localeCompare(text(b,'telegram_nick'))||text(a,'email').localeCompare(text(b,'email'));
      if(sort==='level')return membershipHierarchy.indexOf(String(b?.plan||''))-membershipHierarchy.indexOf(String(a?.plan||''))||text(a,'email').localeCompare(text(b,'email'));
      if(sort==='expiry'){const av=adminUserDateMs(a?.expires_at)??Number.MAX_SAFE_INTEGER,bv=adminUserDateMs(b?.expires_at)??Number.MAX_SAFE_INTEGER;return av-bv;}
      if(sort==='created')return (adminUserDateMs(b?.created_at)||0)-(adminUserDateMs(a?.created_at)||0);
      if(sort==='last-login')return (adminUserDateMs(b?.last_sign_in_at)||0)-(adminUserDateMs(a?.last_sign_in_at)||0);
      return text(a,'email').localeCompare(text(b,'email'));
    });
    return list;
  }
  function adminFilteredUsers(){return adminSortedUsers(Array.isArray(state.adminUsers)?state.adminUsers:[]).filter(adminUserMatchesFilters);}
  function adminApplyUserFilters(){
    const visible=new Set(adminFilteredUsers().map(u=>String(u.id)));
    const list=$('routePanel')?.querySelector('.admin-simple-user-list');
    list?.querySelectorAll('.admin-simple-user-row[data-admin-user]').forEach(row=>{
      row.hidden=!visible.has(String(row.dataset.adminUser));
    });
    const count=$('adminFilteredCount');if(count)count.textContent=String(visible.size);
    const empty=$('adminUserFilterEmpty');if(empty)empty.hidden=visible.size!==0;
  }

  function renderAdminUserEditor(user){
    if(!user)return `<div class="admin-user-empty admin-user-empty-v687"><strong>Vyber používateľa</strong><span>Klikni na účet vľavo. Potom môžeš upraviť e-mail, Telegram nickname, level a platnosť alebo mu poslať obnovu hesla.</span></div>`;
    const self=String(user.id)===String(state.feed?.account?.id),isAdmin=String(user.role||'').toLowerCase()==='admin'||String(user.plan||'').toLowerCase()==='admin',selectedPlan=!isAdmin&&user.plan&&!['expired','admin'].includes(user.plan)?String(user.plan):'',status=String(user.status||'expired').toLowerCase();
    const enabledPlans=membershipHierarchy.filter(id=>state.ui?.plans?.[id]?.enabled!==false);
    const planButtons=enabledPlans.map(id=>{const active=id===selectedPlan;return `<button type="button" class="admin-simple-plan${active?' active':''}${id==='goat'?' top-tier':''}" data-admin-user-plan="${escapeHtml(id)}"><b>${escapeHtml(String(state.ui?.plans?.[id]?.label||id.toUpperCase()).replace(/^BlinQ\s+/i,''))}</b><small>${escapeHtml(planTermLabel(id))}</small></button>`;}).join('');
    const currentExpiry=status==='lifetime'?'Doživotne':selectedPlan==='rookie'?'Bez časového obmedzenia':user.expires_at?`${fmtDate(user.expires_at)} · ${fmtTime(user.expires_at)}`:'Bez platnosti';
    return `<form id="adminUserForm" class="admin-user-editor admin-user-editor-simple">
      <div class="admin-user-simple-head"><div><small>UPRAVIŤ ÚČET</small><h3>${escapeHtml(user.telegram_nick||user.email||'Používateľ')}</h3><p>${escapeHtml(user.email||'')}</p></div><span class="admin-current-access">${escapeHtml(user.plan_label||user.plan||'Bez plánu')} · ${escapeHtml(status)}</span></div>
      <section class="admin-simple-card"><header><div><span>01</span><div><strong>Údaje</strong><small>E-mail a Telegram</small></div></div></header><div class="admin-simple-fields">
        <label>E-mail<input id="adminUserEmail" type="email" required maxlength="254" value="${escapeHtml(user.email||'')}"></label>
        <label><span class="admin-field-label-with-icon">${adminTelegramIcon()} Telegram nickname</span><input id="adminUserTelegram" maxlength="33" value="${escapeHtml(user.telegram_nick||'')}" placeholder="@nickname"></label>
      </div><div class="admin-user-meta-line"><span>E-mail ${user.email_verified?'overený':'neoverený'}</span><span>Vytvorený ${escapeHtml(fmtDate(user.created_at))}</span><span>Posledné prihlásenie ${escapeHtml(fmtDate(user.last_sign_in_at))}</span></div>
      <div class="admin-password-reset-row"><div><strong>Obnova hesla</strong><small>Pošle sa e-mail s linkom</small></div><button class="btn btn-ghost" type="button" data-admin-action="reset-user-password">Poslať link na obnovu hesla</button></div></section>
      ${isAdmin?`<section class="admin-simple-card admin-admin-account-note"><header><div><span>02</span><div><strong>Admin účet</strong><small>Tento interný účet zostáva ADMIN a nepoužíva členský level ani expiráciu</small></div></div></header></section>`:`<section class="admin-simple-card"><header><div><span>02</span><div><strong>Level</strong><small>Prístup a platnosť</small></div></div><b>Teraz: ${escapeHtml(currentExpiry)}</b></header>
        <input id="adminUserPlan" type="hidden" value="${escapeHtml(selectedPlan)}"><div class="admin-simple-plans">${planButtons}</div>
        <div class="admin-simple-expiry"><label>Platnosť do<input id="adminUserExpires" type="datetime-local" value="${escapeHtml(userDateValue(user.expires_at))}" ${selectedPlan==='rookie'?'disabled':''}></label><div class="admin-term-actions"><button type="button" data-admin-action="apply-default-term">Použiť predvolenú dĺžku</button><button type="button" data-admin-action="extend-default-term">Predĺžiť o predvolenú dĺžku</button></div></div>
        <div class="admin-expiry-shortcuts admin-expiry-shortcuts-simple"><span>Rýchlo pridať</span><button type="button" data-admin-expiry-days="30">+30 dní</button><button type="button" data-admin-expiry-days="90">+90 dní</button><button type="button" data-admin-expiry-days="180">+180 dní</button><button type="button" data-admin-expiry-days="365">+365 dní</button></div>
      </section>`}
      <div class="admin-user-savebar admin-user-savebar-simple"><p id="adminUserMessage" class="form-message"></p><button class="btn btn-primary" type="submit">Uložiť účet</button></div>
      ${self?'':`<details class="admin-danger-zone"><summary>Nebezpečná zóna</summary><div><div><strong>Zmazať účet</strong><small>Natrvalo odstráni Firebase účet a jeho profilové údaje</small></div><button type="button" data-admin-action="delete-user">Zmazať účet</button></div></details>`}
    </form>`;
  }
function adminActivityRows(){
    return Array.isArray(state.adminActivity?.items)?state.adminActivity.items:[];
  }
  function adminActivityUser(row){
    return (state.adminUsers||[]).find(user=>String(user.id)===String(row?.target_id))||null;
  }
  function adminActivityIsPaid(plan){
    return ['pro','elite','legend','goat'].includes(String(plan||'').toLowerCase());
  }
  function adminActivityLabel(row){
    const act=String(row.action||'');
    if(act==='paid_membership_downgraded')return 'Platený → ROOKIE';
    if(act==='account_access_changed')return 'Zmena prístupu';
    if(act==='telegram_cleanup_confirmed')return 'Telegram vybavený';
    if(act==='account_email_delivery'){
      const subject=String(row.after?.subject||'');
      if(/7 dní|7 days/i.test(subject))return 'E-mail · 7 dní';
      if(/3 dni|3 dní|3 days/i.test(subject))return 'E-mail · 3 dni';
      if(/inactive|neaktív|free účet/i.test(subject))return 'E-mail · neaktivita';
      if(/password|hesla/i.test(subject))return 'E-mail · heslo';
      if(/overenie|verify/i.test(subject))return 'E-mail · overenie';
      return 'E-mail · oznámenie';
    }
    return 'Udalosť účtu';
  }
  function adminActivityType(row){
    if(row.action==='paid_membership_downgraded')return 'tg';
    if(row.action==='account_email_delivery')return String(row.outcome)==='failed'?'failed':'email';
    return 'change';
  }
  function adminActivityBucket(row){
    if(row.action==='paid_membership_downgraded'&&row.outcome==='success')return 'rookie';
    if(row.action==='account_email_delivery'&&['sent','failed','pending'].includes(row.outcome))return row.outcome;
    return 'other';
  }
  function adminActivityVisibleRows(){
    const search=String(state.adminActivitySearch||'').toLowerCase().trim();
    const view=String(state.adminActivityView||'tg');
    return adminActivityRows().filter(row=>{
      if(view==='tg'||adminActivityBucket(row)!==view)return false;
      const user=adminActivityUser(row);
      const hay=[user?.email,user?.telegram_nick,row.after?.email,row.after?.subject,
        row.after?.telegram_nick,row.target_id,adminActivityLabel(row)].join(' ').toLowerCase();
      return !search||hay.includes(search);
    });
  }
  function renderAdminActivityEventRows(){
    const profileMap=new Map((state.adminUsers||[]).map(user=>[String(user.id),user]));
    const rows=adminActivityVisibleRows().map(row=>{
      const user=profileMap.get(String(row.target_id)),kind=adminActivityType(row),email=row.after?.email||user?.email||'—';
      const nick=user?.telegram_nick||row.after?.telegram_nick||'';
      const details=row.action==='account_email_delivery'
        ?String(row.after?.subject||'')
        :row.action==='paid_membership_downgraded'
          ?`${String(row.after?.from_plan||'').toUpperCase()} → ROOKIE · platnosť ${adminLastLoginLabel(row.after?.expired_at)}`
          :`${String(row.before?.from_plan||'').toUpperCase()} → ${String(row.after?.to_plan||'').toUpperCase()}`;
      const delivered=row.action==='account_email_delivery';
      const label=delivered?(row.outcome==='pending'?'Naplánované':row.outcome==='sent'?'SMTP prijaté':row.outcome==='failed'?'Chyba':'Neznámy stav'):'Zaznamenané';
      const statusClass=delivered&&row.outcome==='failed'?'is-error':(delivered&&row.outcome==='pending')||kind==='tg'?'is-attention':'is-ok';
      const errorType=String(row.after?.error_type||'');
      return `<div class="admin-activity-event" data-admin-activity-row>
        <span class="admin-activity-when">${escapeHtml(adminLastLoginLabel(row.occurred_at))}</span>
        <span><strong>${escapeHtml(nick||email)}</strong>${nick?`<small>${escapeHtml(email)}</small>`:''}</span>
        <span><b>${escapeHtml(adminActivityLabel(row))}</b><small>${escapeHtml(details)}${errorType?' · '+escapeHtml(errorType):''}</small></span>
        <span class="admin-activity-status ${statusClass}">${escapeHtml(label)}</span>
      </div>`;
    }).join('');
    return rows||'<div class="admin-activity-empty">Zatiaľ nie sú zaznamenané udalosti pre tento pohľad.</div>';
  }
  function renderAdminAccountActivity(){
    const activity=state.adminActivity,events=adminActivityRows(),users=state.adminUsers||[];
    const profileMap=new Map(users.map(u=>[String(u.id),u]));
    const expiry=events.filter(row=>row.action==='paid_membership_downgraded'&&row.outcome==='success');
    // Telegram work queue is durable even after an operator clears or ages out
    // the event feed. Never infer completion from missing history rows.
    const pending=(Array.isArray(activity?.tg_pending)?activity.tg_pending:[]).map(item=>({
      id:item.event_id, target_id:item.target_id, occurred_at:item.occurred_at,
      after:{email:item.email,telegram_nick:item.telegram_nick,from_plan:item.from_plan,expired_at:item.expired_at}
    })).filter(row=>{
      const user=profileMap.get(String(row.target_id));
      return !(user&&adminActivityIsPaid(user.plan)&&String(user.status||'').toLowerCase()==='active');
    });
    const sent=events.filter(row=>row.action==='account_email_delivery'&&row.outcome==='sent').length;
    const failed=events.filter(row=>row.action==='account_email_delivery'&&row.outcome==='failed').length;
    const scheduled=events.filter(row=>row.action==='account_email_delivery'&&row.outcome==='pending').length;
    const retention=Number(activity?.settings?.retention_days||90);
    const options=[7,14,30,60,90,180,365].map(days=>`<option value="${days}"${retention===days?' selected':''}>${days} dní</option>`).join('');
    const view=['tg','rookie','sent','failed','pending','other'].includes(state.adminActivityView)?state.adminActivityView:'tg';
    const other=events.filter(row=>adminActivityBucket(row)==='other').length;
    const card=(key,label,count,attention=false)=>`<button type="button" class="admin-activity-stat${attention?' is-attention':''}${view===key?' is-selected':''}" data-admin-activity-view="${key}" aria-pressed="${view===key}" aria-controls="adminActivityCurrentView"><span>${label}</span><strong>${count}</strong></button>`;
    const cards=`<div class="admin-activity-stats" role="group" aria-label="Filtrovať aktivitu účtov">
      ${card('tg','Na kontrolu v Telegrame',pending.length,true)}
      ${card('rookie','Prechody na ROOKIE',expiry.length)}
      ${card('sent','E-maily · SMTP prijaté',sent)}
      ${card('failed','Chyby odoslania',failed)}
      ${card('pending','E-maily · naplánované',scheduled)}
    </div>`;
    const cleanupRows=pending.map(row=>{
      const user=profileMap.get(String(row.target_id)),email=row.after?.email||user?.email||'—',nickname=user?.telegram_nick||row.after?.telegram_nick||'—';
      const isRestored=adminActivityIsPaid(user?.plan)&&String(user?.status||'').toLowerCase()==='active';
      return `<div class="admin-tg-cleanup-item">
        <span class="admin-tg-cleanup-user"><strong>${escapeHtml(nickname)}</strong><small>${escapeHtml(email)}</small></span>
        <span><small>Skončený level</small><b>${escapeHtml(String(row.after?.from_plan||'').toUpperCase())} → ROOKIE</b></span>
        <span><small>Expirácia</small><b>${escapeHtml(adminLastLoginLabel(row.after?.expired_at||row.occurred_at))}</b></span>
        ${isRestored?'<span class="admin-activity-muted">Platený prístup obnovený</span>':`<button class="btn btn-ghost" type="button" data-admin-action="tg-cleanup-confirm" data-activity-id="${escapeHtml(row.id)}" data-activity-user="${escapeHtml(row.target_id)}">Potvrdiť TG kontrolu</button>`}
      </div>`;
    }).join('');
    const rows=renderAdminActivityEventRows();
    const viewNames={"tg":["Na kontrolu v Telegrame","Skončené platené členstvo → ROOKIE. Over, či účet patrí do platenej TG skupiny. Ak áno, odstráň ho pred potvrdením kontroly."],"rookie":["Prechody na ROOKIE","História úspešných prechodov z platených členstiev na ROOKIE."],"sent":["E-maily · SMTP prijaté","E-maily, ktoré SMTP server prijal. Prijatie neznamená doručenie do schránky."],"failed":["Chyby odoslania","Zaznamenané odmietnutia alebo jednoznačné chyby pri odosielaní e-mailov."],"pending":["E-maily · naplánované","Zaznamenané odoslania čakajúce na potvrdený výsledok. Nemusia byť ešte doručené."],"other":["Ostatné udalosti","Ostatné zaznamenané zmeny prístupu a potvrdenia Telegramu."]};
    const [viewTitle,viewDescription]=viewNames[view]||viewNames.tg;
    return `<section class="admin-activity-panel" aria-label="Aktivita a upozornenia účtov">
      <div class="admin-activity-header"><div><small>ADMIN / ACCOUNT ACTIVITY</small><h3>Aktivita účtov a upozornenia</h3><p>Vyber kategóriu. Zobrazuje sa vždy iba jeden pohľad.</p></div>
        <div class="admin-activity-head-actions"><button type="button" class="btn btn-ghost" data-admin-action="refresh-activity">Obnoviť log</button><button type="button" class="btn btn-ghost" data-admin-action="toggle-activity" aria-expanded="${state.adminActivityExpanded!==false}">${state.adminActivityExpanded===false?'Rozbaliť':'Zbaliť'} <span>${state.adminActivityExpanded===false?'+':'−'}</span></button></div>
      </div>
      ${state.adminActivityExpanded===false?'':`<div class="admin-activity-body">
        ${cards}
        ${state.adminActivityLoading&&!activity?'<div class="admin-activity-notice">Načítavam udalosti…</div>':''}
        ${state.adminActivityError?`<div class="admin-activity-notice is-error" role="alert">${escapeHtml(state.adminActivityError)}</div>`:''}
        <div class="admin-activity-view-switch"><button type="button" class="admin-activity-other${view==='other'?' is-selected':''}" data-admin-activity-view="other" aria-pressed="${view==='other'}" aria-controls="adminActivityCurrentView">Ostatné udalosti <strong>${other}</strong></button></div>
        <section class="admin-activity-current" id="adminActivityCurrentView" aria-label="${viewTitle}">
          ${view==='tg'?`<section class="admin-tg-cleanup" aria-label="Odstránenie z Telegramu">
            <header><div><h4>Na kontrolu v Telegrame <span>${pending.length}</span></h4><p>${viewDescription}</p></div></header>
            ${cleanupRows||'<div class="admin-activity-empty">Žiadna nevybavená kontrola v Telegrame.</div>'}
          </section>`:`<section class="admin-activity-history" aria-label="${viewTitle}">
            <div class="admin-activity-log-head"><div><h4>${viewTitle}</h4><p>${viewDescription}</p></div></div>
            <div class="admin-activity-filters"><input id="adminActivitySearch" type="search" placeholder="Hľadať e-mail, Telegram alebo predmet…" value="${escapeHtml(state.adminActivitySearch||'')}" aria-label="Vyhľadať v zvolenej kategórii"></div>
            <div class="admin-activity-events" aria-live="polite">${rows}</div>
          </section>`}
        </section>
        <details class="admin-activity-management">
          <summary>Správa a uchovávanie operačného logu</summary>
          <div class="admin-activity-management-body">
            <p>Údržba sa vzťahuje na celý operačný log vo všetkých kategóriách, nie iba na zvolený pohľad. Nevybavená Telegram fronta sa mazaním logu nemaže.</p>
            <div class="admin-activity-options"><label>Uchovávať <select id="adminActivityRetention">${options}</select></label><button class="btn btn-ghost admin-activity-delete" type="button" data-admin-action="clear-activity">Zmazať celý log</button></div>
            <p class="admin-activity-foot">„SMTP prijaté“ znamená prijatie poštovým serverom, nie doručenie. Mazanie operačného logu nemaže účty ani bezpečnostný audit.</p>
          </div>
        </details>
      </div>`}
    </section>`;
  }
  async function loadAdminTelemetry(force=false){
    const generation=feedGeneration;
    if(state.adminTelemetryLoading||(!force&&state.adminTelemetry))return;
    state.adminTelemetryLoading=true;
    try{
      const result=await BlinqAuth.adminAccountTelemetry();
      if(generation!==feedGeneration)return;
      state.adminTelemetry=result;state.adminTelemetryError='';
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminTelemetryError=error.message||'Štatistiky návštevnosti sa nepodarilo načítať.';
    }finally{
      if(generation===feedGeneration){state.adminTelemetryLoading=false;rerenderAdmin();}
    }
  }
  async function loadAdminAccountActivity(force=false){
    const generation=feedGeneration;
    if(state.adminActivityLoading||(!force&&state.adminActivity))return;
    state.adminActivityLoading=true;
    if(!state.adminActivity)rerenderAdmin();
    try{
      const result=await BlinqAuth.adminAccountAudit(500);
      if(generation!==feedGeneration)return;
      state.adminActivity=result;
      state.adminActivityError='';
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminActivityError=error.status===503?'Operačný log nie je dostupný – skontroluj Azure/Firestore úložisko.':(error.message||'Udalosti sa nepodarilo načítať.');
    }finally{
      if(generation===feedGeneration){state.adminActivityLoading=false;rerenderAdmin();}
    }
  }

  function renderAdminAccounts(){
    const users=Array.isArray(state.adminUsers)?state.adminUsers:[],f=adminUserFilterState(),sorted=adminSortedUsers(users),filtered=adminFilteredUsers();
    const loginStats=[['Dnes','login_count_today'],['Posledných 7 dní','login_count_7d'],['Posledných 30 dní','login_count_30d']].map(([label,key])=>[label,users.every(u=>Number.isInteger(u[key]))?users.reduce((n,u)=>n+u[key],0):'—']);
    const reloadStats=[['Dnes','reload_count_today'],['Posledných 7 dní','reload_count_7d'],['Posledných 30 dní','reload_count_30d']].map(([label,key])=>[label,users.length&&users.every(u=>Number.isInteger(u[key]))?users.reduce((n,u)=>n+u[key],0):'—']);
    const countActive=users.filter(u=>['active','lifetime'].includes(String(u.status||'').toLowerCase())).length,countSuspended=users.filter(u=>String(u.status||'').toLowerCase()==='suspended').length;
    if(state.adminUsersError&&!state.adminUsersLoading&&!users.length)return `<section class="admin-ux-section"><div class="admin-ux-heading"><div><small>POUŽÍVATELIA</small><h2>Správa účtov</h2><p>Jednoduchá správa používateľov BlinQ</p></div></div><div class="admin-accounts-unavailable"><span class="admin-accounts-unavailable-icon">!</span><div><strong>Účty sa nenačítali — nejde o nulový počet účtov.</strong><p>${escapeHtml(state.adminUsersError)}</p></div><button class="btn btn-ghost" type="button" data-admin-action="diagnostics">Diagnostika</button></div></section>`;
    const rows=state.adminUsersLoading?'<div class="state-card">Načítavam účty…</div>':sorted.length?sorted.map(user=>{const identity=user.telegram_nick||user.email||'Používateľ',initial=String(identity).replace(/^@/,'').trim().charAt(0).toUpperCase()||'U';return `<button type="button" class="admin-simple-user-row${state.adminSelectedUser?.id===user.id?' selected':''}" data-admin-user="${escapeHtml(user.id)}"><span class="admin-simple-user-identity"><i class="admin-simple-avatar">${escapeHtml(initial)}</i><span class="admin-simple-user-main"><b>${escapeHtml(identity)}</b><small>${escapeHtml(user.telegram_nick?user.email||'—':'Bez Telegram nicku')}</small></span></span><span class="admin-simple-level is-${escapeHtml(String(user.plan||'expired'))}">${escapeHtml(String(user.plan_label||user.plan||'—').replace(/^BlinQ\s+/i,''))}</span><span class="admin-simple-expire">${escapeHtml(user.plan==='rookie'&&user.status==='active'?'Bez limitu':user.status==='lifetime'?'Doživotne':fmtDate(user.expires_at))}</span><span class="admin-simple-state is-${escapeHtml(String(user.status||'expired').toLowerCase())}">${escapeHtml(user.status||'—')}</span><span class="admin-account-login"><small>Posledné prihlásenie</small>${escapeHtml(adminLastLoginLabel(user.last_sign_in_at))}<small>${Number.isInteger(user.login_count)?user.login_count+' zaznamenaných prihlásení':''}</small></span><span class="admin-account-created"><small>Vznik účtu</small>${escapeHtml(adminLastLoginLabel(user.created_at))}</span><span class="admin-simple-edit">›</span></button>`;}).join(''):'<div class="admin-user-empty">Nie sú načítané žiadne účty</div>';
    const levelOptions=['all',...membershipHierarchy,'admin'].map(v=>`<option value="${v}"${f.plan===v?' selected':''}>${v==='all'?'Všetky levely':v.toUpperCase()}</option>`).join('');
    const statusOptions=['all','active','expired','lifetime','suspended'].map(v=>`<option value="${v}"${f.status===v?' selected':''}>${v==='all'?'Všetky stavy':v.toUpperCase()}</option>`).join('');
    return `<section class="admin-ux-section admin-accounts-simple"><div class="admin-ux-heading"><div><small>POUŽÍVATELIA</small><h2>Správa účtov</h2><p>Nájdi účet, uprav prístup a ulož.</p></div><button class="btn btn-ghost icon-text-btn" type="button" data-admin-action="refresh-users"><svg viewBox="0 0 20 20" aria-hidden="true"><path d="M15.5 6.2A6 6 0 1 0 16 12"></path><path d="M15.5 2.8v3.8h-3.8"></path></svg><span>Obnoviť</span></button></div>
      ${state.adminUsersWarning?`<div class="admin-note admin-note-warning"><strong>Profilové úložisko je v náhradnom režime</strong><span>Levely fungujú cez Firebase. Niektoré profilové zmeny môžu čakať na dostupné úložisko.</span></div>`:''}
      <div class="admin-simple-stats"><span><b>${users.length}</b> účtov</span><span><b>${countActive}</b> aktívnych</span>${countSuspended?`<span><b>${countSuspended}</b> pozastavených</span>`:''}</div>${renderAdminAccountActivity()}
      <div class="admin-simple-toolbar"><label class="search-box"><span class="admin-search-icon" aria-hidden="true"><svg viewBox="0 0 20 20"><circle cx="8.5" cy="8.5" r="5"></circle><path d="m12.2 12.2 4 4"></path></svg></span><input id="adminUserSearch" type="search" value="${escapeHtml(f.q)}" placeholder="Hľadať e-mail, Telegram alebo UID"></label><label>Level<select id="adminUserLevelFilter">${levelOptions}</select></label><label>Stav<select id="adminUserStatusFilter">${statusOptions}</select></label><label class="admin-login-date">Posledné prihlásenie<select id="adminUserLoginDate" aria-label="Filter posledného prihlásenia">${[['','Všetky'],['today','Dnes'],['yesterday','Včera'],['3','Posledné 3 dni'],['7','Posledných 7 dní'],['30','Posledných 30 dní'],['never','Bez záznamu']].map(([value,label])=>`<option value="${value}"${f.loginDate===value?' selected':''}>${label}</option>`).join('')}</select></label><label>Vznik účtu<select id="adminUserCreatedDate">${[['','Všetky'],['today','Dnes'],['yesterday','Včera'],['3','Posledné 3 dni'],['7','Posledných 7 dní'],['30','Posledných 30 dní']].map(([value,label])=>`<option value="${value}"${(f.createdDate||'')===value?' selected':''}>${label}</option>`).join('')}</select></label><label>Zoradiť<select id="adminUserSort"><option value="email"${f.sort==='email'?' selected':''}>E-mail</option><option value="telegram"${f.sort==='telegram'?' selected':''}>Telegram</option><option value="level"${f.sort==='level'?' selected':''}>Level</option><option value="expiry"${f.sort==='expiry'?' selected':''}>Najbližšia expirácia</option><option value="last-login"${f.sort==='last-login'?' selected':''}>Posledné prihlásenie</option><option value="created"${f.sort==='created'?' selected':''}>Najnovšie účty</option></select></label><span>Zobrazených <b id="adminFilteredCount">${filtered.length}</b></span></div>
      <div class="admin-accounts-split admin-accounts-split-v22${state.adminSelectedUser?' has-selection':' no-selection'}"><div class="admin-simple-user-table"><div class="admin-simple-user-head"><span>Používateľ</span><span>Level</span><span>Platnosť</span><span>Stav</span><span>Posledné prihlásenie</span><span>Vznik účtu</span><span></span></div><div class="admin-simple-user-list">${rows}${!state.adminUsersLoading&&users.length?`<div id="adminUserFilterEmpty" class="admin-filter-empty"${filtered.length?" hidden":""} role="status">Žiadne účty nezodpovedajú zvoleným filtrom.</div>`:""}</div></div><div class="admin-simple-user-editor-wrap">${renderAdminUserEditor(state.adminSelectedUser)}</div></div>
      <details class="admin-legacy-metrics"${state.adminTelemetryExpanded?' open':''}><summary data-admin-toggle="telemetry">Štatistiky návštevnosti · prihlásenia a obnovenia stránky <span>${state.adminTelemetryExpanded?'Zbaliť −':'Rozbaliť +'}</span></summary><div class="admin-legacy-metrics-inner">
        <div class="admin-telemetry-controls"><label>Uchovávať štatistiku <select id="adminTelemetryRetention"${!state.adminTelemetry?.settings?' disabled':''}>${[7,14,30,60,90,180,365].map(days=>`<option value="${days}"${Number(state.adminTelemetry?.settings?.retention_days||90)===days?' selected':''}>${days} dní</option>`).join('')}</select></label><button type="button" class="btn btn-ghost admin-activity-delete" data-admin-action="clear-telemetry">Zmazať históriu návštevnosti</button></div>
        ${state.adminTelemetryError?`<p class="admin-activity-notice is-error">${escapeHtml(state.adminTelemetryError)}</p>`:''}
        ${state.adminTelemetry?.settings?.retention_days<30?'<p class="admin-activity-foot">Pozor: 30-dňové počítadlá budú počítať iba dostupné údaje podľa nastavenej kratšej retencie.</p>':''}
<section class="admin-login-metrics" aria-label="Počet prihlásení"><h3>Počet prihlásení</h3><div class="admin-login-metrics-cards">${loginStats.map(([label,value])=>`<article><span>${escapeHtml(label)}</span><strong>${value}</strong></article>`).join('')}</div><p class="admin-login-metrics-note">Zaznamenávanie od 4. 10. 2026. Obnovenie stránky sa nepočíta ako nové prihlásenie. Súhrny platia pre načítané účty.</p></section><section class="admin-login-metrics admin-reload-metrics" aria-label="Počet obnovení stránky"><h3>Počet obnovení stránky</h3><div class="admin-login-metrics-cards">${reloadStats.map(([label,value])=>`<article><span>${escapeHtml(label)}</span><strong>${value}</strong></article>`).join('')}</div></section>
        </div></details>
    </section>`;
  }
  function buildDemoMatch(i,section='prime'){
    const names=[['Maya Jensen','Elena Moretti'],['Sofia Marin','Lea Novak'],['Clara Voss','Nina Petrov'],['Emma Lind','Sara Costa'],['Julia Weber','Anna Horak'],['Lina Rossi','Eva Klein'],['Marta Silva','Klara Novak'],['Alice Morel','Daria Ivanova']];
    const [a,b]=names[i%names.length],prob=Math.max(.56,.91-i*.025-(section==='value'?.12:section==='top_daily'?.06:0)),odds=section==='value'?1.82+i*.07:section==='top_daily'?1.42+i*.06:1.24+i*.04;
    const id=`demo-${section}-${i+1}`,tour=i%2?'wta':'atp';
    return {event_id:id,scheduled_at:new Date(Date.now()+(i+2)*3600000).toISOString(),tour,tournament:i%2?'BlinQ Open':'BlinQ Masters',surface:i%3===0?'clay':i%3===1?'hard':'grass',round:'R16',player1:{id:`${id}-a`,name:a,rank:18+i*3,country_code:i%2?'SK':'CZ',probability:prob,photo_url:''},player2:{id:`${id}-b`,name:b,rank:31+i*4,country_code:i%2?'IT':'ES',probability:1-prob,photo_url:''},winner_id:`${id}-a`,pick:a,selection:a,probability:prob,odds,edge:section==='value'?.065:.035,expected_value:section==='value'?.11:.045,data_depth:.88,quality:{player1:{matches:34+i,surface_matches:9+i},player2:{matches:28+i,surface_matches:7+i}},betting:{odds,edge:section==='value'?.065:.035,expected_value:section==='value'?.11:.045,betting_day:new Date().toISOString().slice(0,10)},signals:[{label:'Recent form',player_id:`${id}-a`},{label:'Surface strength',player_id:`${id}-a`},{label:'Return form',player_id:`${id}-a`}],model_version:'demo-preview'};
  }
  function buildDemoProjection(i){
    const row=buildDemoMatch(i,'ace');return {...row,pick:row.player1.name,selection:row.player1.name,price_status:'projection_only',market_type:i%2?'Aces':'Double Faults',projection:6.2+i*.35,opponent_projection:4.1+i*.22,projection_gap:2.1+i*.13,projection_confidence:.82-i*.025,projection_samples:{player1:14+i,player2:12+i},projection_unit:'count'};
  }
  function enableDemoBoardPreview(){
    if(!state.demoFeedBackup)state.demoFeedBackup=clone(state.feed||{});
    const base=clone(state.feed||{});base.generated_at=new Date().toISOString();base.model={...(base.model||{}),version:'DEMO PREVIEW'};base.prime_picks=[0,1,2,3,4].map(i=>buildDemoMatch(i,'prime'));base.top_daily_picks=[0,1,2,3,4,5].map(i=>buildDemoMatch(i,'top_daily'));base.value_picks=[0,1,2,3,4].map(i=>buildDemoMatch(i,'value'));base.ace_picks=[0,1,2,3,4].map(buildDemoProjection);base.doubles_picks=[];base.sg_picks=[];state.feed=base;state.demoMode=true;state.dashboardVisibility=null;state.page=0;Object.keys(state.marketPage||{}).forEach(k=>state.marketPage[k]=0);populateFilters();renderAllUiContent();setRoute('predictions');showStatus('Demo preview only — sample picks are in browser memory and are never published.');
  }

  async function loadAdminInsights(force=false){
    const generation=feedGeneration;
    if(state.adminInsightsLoading||(!force&&Array.isArray(state.adminInsights)))return;
    state.adminInsightsLoading=true;state.adminInsightsError='';rerenderAdmin();
    try{const data=await BlinqAuth.adminInsights();if(generation!==feedGeneration)return;state.adminInsights=Array.isArray(data?.items)?data.items:[];}
    catch(error){if(generation!==feedGeneration)return;state.adminInsights=[];state.adminInsightsError=error.status===503?'INFO/LIVE história nemá trvalé úložisko. Nastav BLINQ_STORAGE_CONNECTION_STRING na existujúci Azure Storage účet (alebo zapni Firestore).':error.message;}
    finally{if(generation===feedGeneration){state.adminInsightsLoading=false;rerenderAdmin();}}
  }
  async function loadAdminHistoryRetention(force=false){
    if(state.adminHistoryRetentionLoading||(!force&&state.adminHistoryRetention))return;
    state.adminHistoryRetentionLoading=true;state.adminHistoryRetentionError='';
    try{
      const data=await BlinqAuth.adminHistoryRetention();
      if(!data?.settings||!['info','comeback','set2'].every(kind=>Number.isInteger(data.settings[kind])))throw new Error('Nastavenie histórie sa nepodarilo overiť.');
      state.adminHistoryRetention=data.settings;
    }catch(error){
      state.adminHistoryRetentionError=error.message||'Správa histórie nie je dostupná.';
    }finally{state.adminHistoryRetentionLoading=false;rerenderAdmin();}
  }
  async function loadAdminInfoResults(force=false){
    const generation=feedGeneration;
    if(state.adminInfoResultsLoading||(!force&&Array.isArray(state.adminInfoResults)))return;
    state.adminInfoResultsLoading=true;state.adminInfoResultsError='';rerenderAdmin();
    try{
      const data=await BlinqAuth.adminInfoResults();
      if(generation!==feedGeneration)return;
      state.adminInfoResults=Array.isArray(data?.items)?data.items:[];
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminInfoResults=null;
      state.adminInfoResultsError=error.status===503
        ?'Úložisko INFO výsledkov momentálne nie je dostupné.'
        :(error.message||'INFO výsledky sa nepodarilo načítať.');
    }finally{
      if(generation===feedGeneration){
        state.adminInfoResultsLoading=false;rerenderAdmin();
      }
    }
  }
  async function loadAdminLiveResults(force=false){
    const generation=feedGeneration;
    if(state.adminLiveResultsLoading||(!force&&Array.isArray(state.adminLiveResults)))return;
    state.adminLiveResultsLoading=true;state.adminLiveResultsError='';rerenderAdmin();
    try{
      const data=await BlinqAuth.adminLiveResults();
      if(generation!==feedGeneration)return;
      state.adminLiveResults=Array.isArray(data?.items)?data.items:[];
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminLiveResults=null;
      state.adminLiveResultsError=error.status===503
        ?'Úložisko LIVE výsledkov momentálne nie je dostupné. Záznamy sa nemažú.'
        :(error.message||'LIVE výsledky sa nepodarilo načítať.');
    }finally{
      if(generation===feedGeneration){
        state.adminLiveResultsLoading=false;rerenderAdmin();
      }
    }
  }
  function adminInsightDraft(){
    const editing=(state.adminInsights||[]).find(row=>String(row.id)===String(state.adminInsightEditingId));
    if(editing)return editing;
    const cfg=notificationAudienceConfig();
    return {title:'',body:'',type:'vip',priority:'normal',levels:[...cfg.info_default_levels],link:'',link_label:'',match_id:'',active:true,pinned:false,active_from:'',active_until:adminInsightEndOfDayIso()};
  }
  function adminInsightEndOfDayIso(value=''){
    const raw=String(value||'').trim(),date=raw?new Date(raw):new Date();
    if(!Number.isFinite(date.getTime()))return '';
    date.setHours(23,59,0,0);
    return date.toISOString();
  }
  function adminDatetimeValue(value){
    const date=new Date(String(value||''));
    if(!Number.isFinite(date.getTime()))return '';
    const pad=n=>String(n).padStart(2,'0');
    return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
  }
  function adminAudiencePresetLevels(preset){
    if(preset==='all'||preset==='rookie+')return [...membershipHierarchy];
    if(preset==='live-default')return membershipLevelsFrom(notificationAudienceConfig().live_min_level);
    if(preset==='goat')return ['goat'];
    const min=String(preset||'').replace('+','').toLowerCase();return membershipHierarchy.includes(min)?membershipLevelsFrom(min):[];
  }
  function syncAdminInsightDefaultExpiry(form){
    if(!form)return;
    const type=form.querySelector('#adminInsightType'),from=form.querySelector('#adminInsightFrom'),until=form.querySelector('#adminInsightUntil');
    if(!type||!until||until.dataset.infoAuto!=='1')return;
    const info=String(type.value||'vip')==='vip';
    if(!info){until.value='';return;}
    until.value=adminDatetimeValue(adminInsightEndOfDayIso(from?.value||''));
  }
  function syncAdminInsightAudienceForType(form,reset=false){
    if(!form)return;
    const live=String(form.querySelector('#adminInsightType')?.value||'vip')==='alert';
    const cfg=notificationAudienceConfig(),
      liveLevels=new Set(membershipLevelsFrom(cfg.live_min_level)),
      infoLevels=new Set(cfg.editable_levels||membershipHierarchy),
      permitted=live?liveLevels:infoLevels;
    const nodes=[...form.querySelectorAll('input[name="insight_level"]')];
    nodes.forEach(node=>{node.disabled=!permitted.has(node.value);if(node.disabled)node.checked=false;});
    if(reset){
      const defaults=live?[...liveLevels]:cfg.info_default_levels.filter(level=>infoLevels.has(level));
      const wanted=new Set(defaults.length?defaults:[...permitted]);
      nodes.forEach(node=>{node.checked=wanted.has(node.value)&&!node.disabled;});
    }
    const hint=form.querySelector('[data-insight-audience-hint]');
    if(hint){
      const minLabel=String(upgradePlanLabel(cfg.live_min_level)||cfg.live_min_level).replace(/^BlinQ\s+/i,'').toUpperCase();
      hint.textContent=live
        ?`LIVE rešpektuje globálne minimum ${minLabel}. Pre konkrétnu správu môžeš publikum iba zúžiť.`
        :'INFO publikum sa riadi presne levelmi zvolenými pri tejto správe.';
    }
  }
  function adminInsightTitleParts(raw){
    // Only leading exact presets are parsed. Legacy arbitrary headings remain editable.
    const parts=String(raw||'').split(' · '),presets=[];
    while(parts.length&&['Premium','FREE'].includes(parts[0])&&!presets.includes(parts[0])){
      presets.push(parts.shift());
    }
    return {presets,custom:parts.join(' · ')};
  }
  function adminInsightComposeTitle(block){
    const presets=['Premium','FREE'].filter(value=>
      [...block.querySelectorAll('[data-insight-title-preset]')].some(node=>node.value===value&&node.checked));
    const custom=String(block.querySelector('[data-insight-custom-title]')?.value||'').trim();
    return [...presets,...(custom?[custom]:[])].join(' · ');
  }
  function syncAdminInsightTitle(block){
    if(!block)return;
    const title=adminInsightComposeTitle(block),input=block.querySelector('[data-insight-title]');
    if(input)input.value=title;
    const preview=block.querySelector('[data-insight-title-preview]'),count=block.querySelector('[data-insight-title-count]');
    if(preview)preview.textContent=title||'Bez nadpisu';
    if(count){count.textContent=title.length+'/140';count.classList.toggle('is-over-limit',title.length>140);}
    const custom=block.querySelector('[data-insight-custom-title]');
    if(custom)custom.setCustomValidity(title.length>140?'Nadpis môže mať najviac 140 znakov.':'');
    const selected=block.querySelector('[data-insight-title-selected]');
    if(selected)selected.textContent=['Premium','FREE'].filter(value=>
      [...block.querySelectorAll('[data-insight-title-preset]')].some(node=>node.value===value&&node.checked)).join(' + ')||'Vybrať';
  }
  function adminInsightMessageHtml(index,value={}){
    const n=Number(index)||0,title=adminInsightTitleParts(value.title||'');
    const checked=value=>title.presets.includes(value)?'checked':'';
    return `<div class="admin-insight-message-card" data-insight-message data-insight-media-ids='${escapeHtml(JSON.stringify(Array.isArray(value.media_ids)?value.media_ids:[]))}'>
      <div class="admin-insight-message-head"><div><small>SPRÁVA <b data-insight-message-number>${n+1}</b></small><span>Stačí nadpis, text alebo screenshot. Prázdnu správu nie je možné odoslať.</span></div><button type="button" class="admin-insight-message-remove" data-admin-action="insight-message-remove" aria-label="Odstrániť správu">×</button></div>
      <div class="admin-insight-title-editor">
        <div class="admin-insight-title-label">Nadpis <span>(voliteľné)</span></div>
        <details class="admin-insight-title-dropdown" data-insight-title-dropdown>
          <summary>Vybrať nadpis <span data-insight-title-selected>${escapeHtml(title.presets.join(' + ')||'Vybrať')}</span></summary>
          <div class="admin-insight-title-options" role="group" aria-label="Predvoľby nadpisu">
            <label><input type="checkbox" data-insight-title-preset value="Premium" ${checked('Premium')}> Premium</label>
            <label><input type="checkbox" data-insight-title-preset value="FREE" ${checked('FREE')}> FREE</label>
          </div>
        </details>
        <label class="admin-insight-title-custom">Vlastný text <span>(voliteľné)</span><input data-insight-custom-title maxlength="140" value="${escapeHtml(title.custom)}" placeholder="Napr. dnešný zápas, výsledok…"></label>
        <input type="hidden" data-insight-title value="${escapeHtml(value.title||'')}">
        <div class="admin-insight-title-preview" role="status">Výsledný nadpis: <strong data-insight-title-preview>${escapeHtml(value.title||'Bez nadpisu')}</strong><small data-insight-title-count>0/140</small></div>
      </div>
      <label>Správa <span>(voliteľné)</span><textarea data-insight-body maxlength="4000" rows="5">${escapeHtml(value.body||'')}</textarea></label>
      <label>Event ID / zápas <span>(voliteľné)</span><input data-insight-match-id value="${escapeHtml(value.match_id||'')}"></label>
      ${window.BlinqInsightMedia.markup(value)}
    </div>`;
  }
  function syncAdminInsightBatchComposer(form){
    if(!form)return;
    const blocks=[...form.querySelectorAll('[data-insight-message]')];
    blocks.forEach((block,index)=>{
      syncAdminInsightTitle(block);
      const number=block.querySelector('[data-insight-message-number]');if(number)number.textContent=String(index+1);
      const remove=block.querySelector('[data-admin-action="insight-message-remove"]');if(remove)remove.hidden=blocks.length<=1||form.dataset.editing==='1';
    });
    const add=form.querySelector('[data-admin-action="insight-message-add"]');if(add)add.disabled=blocks.length>=5||form.dataset.editing==='1';
    const count=form.querySelector('[data-insight-message-count]');if(count)count.textContent=`${blocks.length}/5`;
    const submit=form.querySelector('#adminInsightSubmit');
    if(submit)submit.textContent=form.dataset.editing==='1'?'Uložiť':blocks.length===1?'Publikovať':'Publikovať '+blocks.length+' správy';
  }
  async function loadAdminProjectGroups(force=false){
    const generation=feedGeneration;
    if(state.adminProjectGroupsLoading||(!force&&Array.isArray(state.adminProjectGroups)))return;
    state.adminProjectGroupsLoading=true;state.adminProjectGroupsError='';rerenderAdmin();
    try{
      const data=await BlinqAuth.adminProjectGroups();
      if(generation!==feedGeneration)return;
      state.adminProjectGroups=Array.isArray(data?.items)?data.items:[];
      if(state.adminProjectGroupId&&!state.adminProjectGroups.some(group=>String(group.id)===String(state.adminProjectGroupId)))state.adminProjectGroupId='';
      if(!state.adminProjectGroupId&&state.adminProjectGroups.length)state.adminProjectGroupId=String(state.adminProjectGroups[0].id);
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminProjectGroups=[];
      state.adminProjectGroupsError=error?.message||'Projektové skupiny sa nepodarilo načítať.';
    }finally{
      if(generation===feedGeneration){state.adminProjectGroupsLoading=false;rerenderAdmin();}
    }
  }
  function adminProjectUserLabel(user){
    return String(user?.telegram_nick||user?.email||user?.id||'Používateľ');
  }
  function renderAdminProjectGroups(){
    const groups=Array.isArray(state.adminProjectGroups)?state.adminProjectGroups:[];
    if(!state.adminProjectGroupId&&groups.length)state.adminProjectGroupId=String(groups[0].id);
    const selected=groups.find(group=>String(group.id)===String(state.adminProjectGroupId))||null;
    const users=Array.isArray(state.adminUsers)?state.adminUsers:[];
    const insights=Array.isArray(state.adminInsights)?state.adminInsights:[];
    const results=Array.isArray(state.adminInfoResults)?state.adminInfoResults:[];
    const projectMessages=selected?insights.filter(row=>String(row.audience_mode||'levels')==='groups'&&Array.isArray(row.group_ids)&&row.group_ids.map(String).includes(String(selected.id))):[];
    const projectResults=selected?results.filter(row=>String(row.audience_mode||'levels')==='groups'&&Array.isArray(row.group_ids)&&row.group_ids.map(String).includes(String(selected.id))):[];
    const resultBySource=new Map(projectResults.map(row=>[String(row.source_id||''),row]));
    const outcomeText=value=>({win:'WIN',loss:'LOSS',void:'VOID'})[String(value||'').toLowerCase()]||'';
    const list=groups.map(group=>{
      const requests=Number(group.request_count)||0;
      return `<button type="button" class="admin-project-list-row${String(group.id)===String(state.adminProjectGroupId)?' is-active':''}" data-admin-action="project-select" data-project-id="${escapeHtml(group.id)}"><i class="is-${escapeHtml(projectGroupColor(group.color))}"></i><span><strong>${escapeHtml(group.name||'Projekt')}</strong><small>${Number(group.member_count)||0}/${Number(group.capacity)||0} členov · ${escapeHtml(projectEntryLabel(group))}${requests?` · ${requests} žiadostí`:''}</small></span><b>›</b></button>`;
    }).join('');
    const occupiedIds=new Set([...(selected?.members||[]),...(selected?.requests||[])].map(row=>String(row.user_id||'')));
    const availableUsers=users.filter(user=>!occupiedIds.has(String(user.id)));
    const userOptions=availableUsers.map(user=>`<option value="${escapeHtml(user.id)}">${escapeHtml(adminProjectUserLabel(user))} · ${escapeHtml(String(user.plan||'').toUpperCase())}</option>`).join('');
    const memberRows=(selected?.members||[]).map(member=>{
      const user=users.find(row=>String(row.id)===String(member.user_id));
      const status=String(member.payment_status||'pending');
      return `<div class="admin-project-member-row"><span><strong>${escapeHtml(adminProjectUserLabel(user)||member.user_id)}</strong><small>${escapeHtml(String(user?.plan||'').toUpperCase()||'—')} · od ${escapeHtml(member.joined_at?fmtDate(member.joined_at):'—')}</small></span><select data-project-payment-user="${escapeHtml(member.user_id)}"><option value="pending"${status==='pending'?' selected':''}>Platba čaká</option><option value="paid"${status==='paid'?' selected':''}>Zaplatené</option><option value="waived"${status==='waived'?' selected':''}>Bez platby</option></select><button type="button" class="btn btn-ghost danger" data-admin-action="project-member-remove" data-project-user="${escapeHtml(member.user_id)}">×</button></div>`;
    }).join('');
    const requestRows=(selected?.requests||[]).map(request=>{
      const user=users.find(row=>String(row.id)===String(request.user_id));
      return `<div class="admin-project-request-row"><span><strong>${escapeHtml(adminProjectUserLabel(user)||request.user_id)}</strong><small>${escapeHtml(String(user?.plan||'').toUpperCase()||'—')} · žiadosť ${escapeHtml(request.requested_at?fmtDate(request.requested_at)+' '+fmtTime(request.requested_at):'—')}</small></span><div><button type="button" class="btn btn-primary" data-admin-action="project-request-approve" data-project-user="${escapeHtml(request.user_id)}">Schváliť</button><button type="button" class="btn btn-ghost danger" data-admin-action="project-request-reject" data-project-user="${escapeHtml(request.user_id)}">Zamietnuť</button></div></div>`;
    }).join('');
    const messageRows=projectMessages.map(row=>{
      const result=resultBySource.get(String(row.id||'')),outcome=String(result?.outcome||'').toLowerCase();
      return `<article class="admin-project-info-row"><div><small>INFO · ${escapeHtml(row.created_at?fmtDate(row.created_at)+' '+fmtTime(row.created_at):'')}${outcome?' · '+outcomeText(outcome):''}</small><strong>${escapeHtml(row.title||'')}</strong><p>${escapeHtml(row.body||'')}</p><span>${Number(row.read_count)||0} prečítaní</span></div><div class="admin-project-info-actions">${['win','loss','void'].map(value=>`<button type="button" class="admin-outcome-btn outcome-${value}${outcome===value?' is-selected':''}" data-admin-action="info-result-set" data-insight-id="${escapeHtml(row.id)}" data-info-outcome="${value}">${value.toUpperCase()}</button>`).join('')}<button type="button" class="btn btn-ghost danger" data-admin-action="insight-delete" data-insight-id="${escapeHtml(row.id)}">Zmazať</button></div></article>`;
    }).join('');
    const history=projectResults.map(row=>`<article class="admin-project-result-row outcome-${escapeHtml(row.outcome||'')}"><span>${escapeHtml(row.settled_at?fmtDate(row.settled_at)+' '+fmtTime(row.settled_at):'')}</span><strong>${escapeHtml(row.title||row.source_id||'INFO')}</strong><b>${escapeHtml(outcomeText(row.outcome))}</b></article>`).join('');
    const colors=['blue','orange','purple','green','teal','pink','gray'].map(color=>`<option value="${color}"${projectGroupColor(selected?.color)===color?' selected':''}>${color.toUpperCase()}</option>`).join('');
    const entryModes=[['open','OTVORENÁ · okamžitý vstup'],['request','NA ŽIADOSŤ · schvaľujem'],['locked','UZAVRETÁ · lock']].map(([value,label])=>`<option value="${value}"${String(selected?.entry_mode||'open')===value?' selected':''}>${label}</option>`).join('');
    const contribution=selected&&Number(selected.contribution_cents)>0?formatProjectMoney(selected.contribution_cents,selected.currency):'0 €';
    const lockState=selected?.locked?`<span class="admin-project-lock-state">${escapeHtml(projectLockLabel(selected))}</span>`:`<span class="admin-project-open-state">${escapeHtml(projectEntryLabel(selected))}</span>`;
    const workspace=!selected?`<div class="admin-project-empty"><strong>Vytvor prvú projektovú skupinu</strong><span>Po kliknutí na + Nová skupina sa automaticky vytvorí kompletná štruktúra: členovia, INFO správy aj vyhodnotenia.</span></div>`:`
      <div class="admin-project-workspace">
        <section class="admin-project-info-composer">
          <div class="admin-subsection-heading"><div><strong>${escapeHtml(selected.name)}</strong><span>Projektový INFO kanál · ${lockState}</span></div></div>
          <form id="adminProjectMessageForm">
            <label>Nadpis<input id="adminProjectMessageTitle" maxlength="140" required placeholder="Napr. Dnešný projektový tip"></label>
            <label>Správa<textarea id="adminProjectMessageBody" maxlength="4000" rows="5" required placeholder="Napíš správu pre členov tejto skupiny…"></textarea></label>
            <label>Event ID / zápas <span>(voliteľné)</span><input id="adminProjectMessageMatch" maxlength="96"></label>
            <div class="admin-insight-actions"><button class="btn btn-primary" type="submit">Poslať do skupiny</button><span id="adminProjectMessageStatus"></span></div>
          </form>
        </section>
        <section class="admin-project-published">
          <div class="admin-subsection-heading"><div><strong>Publikované</strong><span>${projectMessages.length} správ</span></div></div>
          ${messageRows||'<div class="admin-note">Zatiaľ žiadne projektové INFO správy.</div>'}
        </section>
        <section class="admin-project-results">
          <div class="admin-subsection-heading"><div><strong>Vyhodnotenia</strong><span>${projectResults.length} výsledkov</span></div></div>
          <p class="admin-live-delete-help">WIN / LOSS / VOID sa ukladá samostatne. História zostáva zachovaná aj keď pôvodná INFO správa expiruje alebo ju neskôr zmažeš.</p>
          ${history||'<div class="admin-note">Zatiaľ nič vyhodnotené.</div>'}
        </section>
        <details class="admin-project-settings" ${(selected.requests||[]).length?'open':''}>
          <summary>Nastavenie skupiny · vstup · členovia · príspevok</summary>
          <form id="adminProjectGroupForm">
            <div class="admin-form-grid"><label>Názov<input id="adminProjectName" maxlength="80" required value="${escapeHtml(selected.name||'')}"></label><label>Farba<select id="adminProjectColor">${colors}</select></label><label>Kapacita<input id="adminProjectCapacity" type="number" min="1" max="500" value="${Number(selected.capacity)||10}"></label><label>Spolu €<input id="adminProjectTotalCost" type="number" min="0" step="0.01" value="${(Number(selected.total_cost_cents)||0)/100}"></label></div>
            <div class="admin-form-grid admin-project-entry-grid"><label>Režim vstupu<select id="adminProjectEntryMode">${entryModes}</select></label><label>Prijímanie do <span>(voliteľné)</span><input id="adminProjectJoinDeadline" type="datetime-local" value="${escapeHtml(adminDatetimeValue(selected.join_deadline))}"></label></div>
            <p class="admin-live-delete-help">Pri naplnení kapacity alebo po termíne sa používateľom automaticky zobrazí LOCK. Existujúci členovia zostávajú v projekte.</p>
            <label>Popis<textarea id="adminProjectDescription" maxlength="1200" rows="3">${escapeHtml(selected.description||'')}</textarea></label>
            <label>Poznámka k platbe<textarea id="adminProjectPaymentNote" maxlength="1200" rows="2">${escapeHtml(selected.payment_note||'')}</textarea></label>
            <div class="admin-project-cost-summary"><span>Obsadenosť <b>${Number(selected.member_count)||0}/${Number(selected.capacity)||0}</b></span><span>Príspevok pri plnej skupine <b>${escapeHtml(contribution)} / osoba</b></span><span>Vstup <b>${escapeHtml(projectEntryLabel(selected))}</b></span></div>
            <div class="admin-insight-flags"><label><input id="adminProjectActive" type="checkbox" ${selected.active!==false?'checked':''}> Aktívna skupina</label></div>
            <div class="admin-insight-actions"><button class="btn btn-primary" type="submit">Uložiť skupinu</button><button type="button" class="btn btn-ghost danger" data-admin-action="project-delete">Zmazať skupinu</button><span id="adminProjectFormStatus"></span></div>
          </form>
          <div class="admin-project-requests">
            <div class="admin-subsection-heading"><div><strong>Žiadosti o vstup</strong><span>${(selected.requests||[]).length} čaká</span></div></div>
            <div>${requestRows||'<div class="admin-note">Žiadne čakajúce žiadosti.</div>'}</div>
          </div>
          <div class="admin-project-members">
            <div class="admin-subsection-heading"><div><strong>Členovia</strong><span>${(selected.members||[]).length} ľudí</span></div></div>
            <div class="admin-project-add-member"><select id="adminProjectMemberSelect"><option value="">Vyber používateľa…</option>${userOptions}</select><button type="button" class="btn btn-ghost" data-admin-action="project-member-add" ${availableUsers.length?'':'disabled'}>+ Pridať</button></div>
            <div>${memberRows||'<div class="admin-note">Skupina zatiaľ nemá členov.</div>'}</div>
          </div>
        </details>
      </div>`;
    return `<section class="admin-ux-section admin-projects"><div class="admin-ux-heading"><div><small>PROJEKTOVÉ SKUPINY</small><h2>Skupiny nezávislé od levelu</h2><p>OTVORENÁ = okamžitý vstup · NA ŽIADOSŤ = schvaľuješ · UZAVRETÁ = používateľ vidí lock. Kapacita a deadline locknú vstup automaticky.</p></div><button class="btn btn-primary" type="button" data-admin-action="project-create">+ Nová skupina</button></div>
      ${state.adminProjectGroupsError?`<div class="admin-runtime-note is-error">${escapeHtml(state.adminProjectGroupsError)}</div>`:''}
      <div class="admin-project-layout"><aside class="admin-project-list">${state.adminProjectGroupsLoading?'<div class="admin-note">Načítavam…</div>':list||'<div class="admin-note">Žiadne skupiny.</div>'}</aside>${workspace}</div>
    </section>`;
  }

  function renderAdminInsights(){
    const item=adminInsightDraft(),levels=Array.isArray(item.levels)?item.levels:[];const list=Array.isArray(state.adminInsights)?state.adminInsights:[];
    const notificationCfg=notificationAudienceConfig(),
      liveMin=notificationCfg.live_min_level,
      infoMin=notificationCfg.info_min_level,
      liveLevels=membershipLevelsFrom(liveMin),
      infoLevels=[...membershipHierarchy],
      liveLabel=String(upgradePlanLabel(liveMin)||liveMin).replace(/^BlinQ\s+/i,'').toUpperCase(),
      infoLabel=String(upgradePlanLabel(infoMin)||infoMin).replace(/^BlinQ\s+/i,'').toUpperCase();
    const itemIsLive=String(item.type||'vip')==='alert';
    const allowed=new Set(notificationCfg.editable_levels||membershipHierarchy);
    const allLevels=membershipHierarchy.filter(level=>allowed.has(level));
    const selectedLevels=new Set(levels.length?levels:(itemIsLive?liveLevels:notificationCfg.info_default_levels));
    const levelChecks=allLevels.map(level=>{const disabled=itemIsLive?!liveLevels.includes(level):!infoLevels.includes(level);return `<label class="admin-insight-level${disabled?' is-disabled':''}"><input type="checkbox" name="insight_level" value="${level}" ${selectedLevels.has(level)&&!disabled?'checked':''} ${disabled?'disabled':''}><span>${escapeHtml(String(state.ui?.plans?.[level]?.label||level).replace(/^BlinQ\s+/i,''))}</span></label>`;}).join('');
    const comebackHistory=liveHistoryAccessRule('comeback'),set2History=liveHistoryAccessRule('set2');
    const historyLevelChecks=(kind,rule)=>liveLevels.map(level=>`<label class="admin-insight-level"><input type="checkbox" data-live-history-level="${kind}" value="${level}" ${rule.levels.includes(level)?'checked':''}><span>${escapeHtml(String(state.ui?.plans?.[level]?.label||level).replace(/^BlinQ\s+/i,''))}</span></label>`).join('');
    const historyHoursOptions=selected=>[[0,'0 h · skryť'],[24,'24 h'],[48,'48 h'],[72,'72 h']].map(([hours,label])=>`<option value="${hours}"${selected===hours?' selected':''}>${label}</option>`).join('');
    const liveHistoryAccess=`<div class="admin-notification-access-grid">
      <div class="admin-live-access-rule"><div><small>HISTÓRIA COMEBACK</small><strong>Kto vidí vyhodnotené Comeback výsledky</strong><span>LIVE signály ostávajú bez zmeny. Toto riadi iba kartu Výsledky po vyhodnotení.</span></div>
        <fieldset class="admin-insight-audience"><legend>Levely</legend><div>${historyLevelChecks('comeback',comebackHistory)}</div></fieldset>
        <label><span>Dostupná história</span><select id="adminLiveHistoryComebackHours">${historyHoursOptions(comebackHistory.hours)}</select></label></div>
      <div class="admin-live-access-rule"><div><small>HISTÓRIA 2. SET</small><strong>Kto vidí vyhodnotené výsledky 2. setu</strong><span>0 h znamená, že používateľská história je skrytá; Admin ju stále vidí.</span></div>
        <fieldset class="admin-insight-audience"><legend>Levely</legend><div>${historyLevelChecks('set2',set2History)}</div></fieldset>
        <label><span>Dostupná história</span><select id="adminLiveHistorySet2Hours">${historyHoursOptions(set2History.hours)}</select></label></div>
      <div class="admin-insight-actions"><button class="btn btn-primary" type="button" data-admin-action="save-live-history-access">Uložiť históriu LIVE</button></div>
    </div>`;
    const liveTypes=new Set(['alert','live_watch','set2']);
    const infoEntries=list.filter(row=>!liveTypes.has(String(row.type||'').toLowerCase())&&String(row.audience_mode||'levels')!=='groups');
    const liveEntries=list.filter(row=>liveTypes.has(String(row.type||'').toLowerCase()));
    const infoResults=(Array.isArray(state.adminInfoResults)?state.adminInfoResults:[]).filter(row=>String(row.audience_mode||'levels')!=='groups');
    const infoResultBySource=new Map(infoResults.map(row=>[String(row.source_id||''),row]));
    const outcomeText=value=>({win:'WIN',loss:'LOSS',void:'VOID'})[String(value||'').toLowerCase()]||'';
    const insightRow=(row,allowEdit=true)=>{
      const isLive=liveTypes.has(String(row.type||'').toLowerCase());
      const result=!isLive?infoResultBySource.get(String(row.id||'')):null;
      const outcome=String(result?.outcome||'').toLowerCase();
      const evaluation=!isLive?`<div class="admin-info-outcome-actions" role="group" aria-label="Vyhodnotenie INFO betu">
        ${['win','loss','void'].map(value=>`<button type="button" class="admin-outcome-btn outcome-${value}${outcome===value?' is-selected':''}" data-admin-action="info-result-set" data-insight-id="${escapeHtml(row.id)}" data-info-outcome="${value}">${value.toUpperCase()}</button>`).join('')}
      </div>`:'';
      return `<article class="admin-insight-row ${row.active===false?'is-inactive':''} priority-${escapeHtml(row.priority||'normal')}">
        <div><span>${escapeHtml(insightTypeLabel(row.type))}${row.pinned?' · PIN':''}${outcome?' · '+outcomeText(outcome):''}</span>
          <strong>${escapeHtml(row.title||row.body||((row.media_ids||[]).length?'📷 Screenshot':'BlinQ Info'))}</strong>${row.title&&row.body?`<p>${escapeHtml(row.body)}</p>`:''}
          <small>${escapeHtml(insightAudienceText(row.levels))} · ${escapeHtml(row.created_at?fmtDate(row.created_at)+' '+fmtTime(row.created_at):'')} · ${Number(row.read_count)||0} prečítaní</small>
        </div>
        <div class="admin-insight-row-actions">${evaluation}
          ${allowEdit? `<button type="button" class="btn btn-ghost" data-admin-action="insight-edit" data-insight-id="${escapeHtml(row.id)}">Upraviť</button>`:''}
          <button type="button" class="btn btn-ghost danger" data-admin-action="insight-delete" data-insight-id="${escapeHtml(row.id)}">Zmazať</button>
        </div>
      </article>`;
    };
    const rows=infoEntries.map(row=>insightRow(row)).join('');
    const liveRows=liveEntries.map(row=>insightRow(row,!String(row.id||'').startsWith('live-'))).join('');
    const resultCard=row=>`<article class="admin-insight-row admin-info-result-row outcome-${escapeHtml(row.outcome||'')}" data-admin-info-result="${escapeHtml(row.id)}">
      <div><span>INFO · ${escapeHtml(outcomeText(row.outcome))}</span><strong>${escapeHtml(row.title||row.source_id)}</strong><p>${escapeHtml(row.body||'')}</p><small>${row.match_id?`Event ${escapeHtml(row.match_id)} · `:''}${escapeHtml(row.settled_at?fmtDate(row.settled_at)+' '+fmtTime(row.settled_at):'')}</small></div>
      <div class="admin-insight-row-actions"><button type="button" class="btn btn-ghost danger" data-admin-action="info-result-delete" data-info-result-id="${escapeHtml(row.id)}">Zmazať výsledok</button></div>
    </article>`;
    const resultColumn=(outcome,label)=>{
      const group=infoResults.filter(row=>row.outcome===outcome);
      return `<div><h3>${label} (${group.length})</h3>${group.map(resultCard).join('')||'<div class="admin-note">Žiadne výsledky.</div>'}</div>`;
    };
    const historyOptions=[[0,'Bez automatického mazania'],[24,'24 hodín'],[48,'48 hodín'],[72,'72 hodín'],[168,'7 dní'],[336,'14 dní'],[720,'30 dní']];
    const historyPanels=[['info','INFO správy a vyhodnotenia'],['comeback','Comeback · LIVE správy a výsledky'],['set2','2. set · LIVE správy a výsledky']].map(([kind,label])=>{
      const hours=Number(state.adminHistoryRetention?.[kind]||0);
      return `<div class="admin-history-scope" data-history-kind="${kind}"><div><strong>${escapeHtml(label)}</strong><small>Maže len záznamy tejto kategórie. Projektové INFO skupiny zostávajú nedotknuté.</small></div>
        <label>Doba uchovávania <select data-history-hours="${kind}" ${state.adminHistoryRetentionLoading||!state.adminHistoryRetention?'disabled':''}>${historyOptions.map(([value,text])=>`<option value="${value}"${value===hours?' selected':''}>${text}</option>`).join('')}</select></label>
        <div class="admin-history-actions">
          <button type="button" class="btn btn-ghost" data-admin-action="history-retention-save" data-history-kind="${kind}" ${!state.adminHistoryRetention?'disabled':''}>Uložiť lehotu</button>
          <button type="button" class="btn btn-ghost" data-admin-action="history-delete-older" data-history-kind="${kind}" ${!state.adminHistoryRetention?'disabled':''}>Vymazať staršie ako 24 h</button>
          <button type="button" class="btn btn-ghost danger" data-admin-action="history-delete-all" data-history-kind="${kind}" ${!state.adminHistoryRetention?'disabled':''}>Vymazať všetko</button>
        </div></div>`;
    }).join('');
    const historyManagement=`<section class="admin-history-management" aria-label="Správa uchovávania INFO a LIVE histórie"><div class="admin-subsection-heading"><div><strong>Uchovávanie a čistenie histórie</strong><span>INFO · Comeback · 2. set</span></div></div><p class="admin-live-delete-help">Doba uchovávania reálne maže správy aj vyhodnotenia. Čistenie spúšťa existujúci externý LIVE worker najviac raz za 6 hodín. Nastavenie viditeľnosti LIVE histórie pre členov je samostatné. Manuálne mazanie začne okamžite a nemožno ho vrátiť.</p>
      ${state.adminHistoryRetentionError?`<div class="admin-runtime-note is-error">${escapeHtml(state.adminHistoryRetentionError)}</div>`:''}
      ${state.adminHistoryRetentionLoading?'<div class="admin-note">Načítavam pravidlá uchovávania…</div>':historyPanels}
    </section>`;
    const infoManagement=`<section class="admin-info-management" aria-label="Vyhodnotenie INFO betov">
      <p class="admin-live-delete-help">Správy aj výsledky INFO spravuje samostatný pohľad <strong>História & mazanie</strong>. Tu môžeš skontrolovať a samostatne vymazať jednotlivé vyhodnotenia.</p>
      <details class="admin-info-results-collapsible" ${state.adminInfoResultsExpanded?'open':''}><summary>Vyhodnotené INFO bety · ${infoResults.length} výsledkov <span>Rozbaliť / zbaliť</span></summary>
      <div class="admin-subsection-heading"><div><strong>Vyhodnotené INFO bety</strong><span>${state.adminInfoResultsLoading?'Načítavam…':infoResults.length+' výsledkov'}</span></div></div>
      <p class="admin-live-delete-help">Pri publikovanej INFO správe klikni WIN, LOSS alebo VOID. Výsledok sa uloží samostatne a zostane v histórii aj po zmazaní alebo expirácii pôvodnej správy.</p>
      ${state.adminInfoResultsError?`<div class="admin-runtime-note is-error">${escapeHtml(state.adminInfoResultsError)}</div>`:''}
      ${state.adminInfoResultsLoading?'<div class="admin-note">Načítavam INFO výsledky…</div>':
        state.adminInfoResults===null?'<div class="admin-note">INFO výsledky zatiaľ nie sú načítané.</div>':
        `<div class="admin-info-results-columns">${resultColumn('win','WIN')}${resultColumn('loss','LOSS')}${resultColumn('void','VOID')}</div>`}
      </details>
    </section>`;
    const results=Array.isArray(state.adminLiveResults)?state.adminLiveResults:[];
    const liveResults=(kind)=>results.filter(row=>row.kind===kind).map(row=>`
      <article class="admin-insight-row admin-live-result-row" data-admin-live-result="${escapeHtml(row.id)}">
        <div><span>${kind==='set2'?'2. SET':'COMEBACK'} · ${escapeHtml(String(row.outcome||'').toUpperCase())}</span>
          <strong>${escapeHtml(row.title||row.event_id)}</strong>
          <small>Event ${escapeHtml(row.event_id)} · ${escapeHtml(row.settled_at?fmtDate(row.settled_at)+' '+fmtTime(row.settled_at):'')}</small>
        </div>
        <div class="admin-insight-row-actions">
          <button type="button" class="btn btn-ghost danger" data-admin-action="live-result-delete" data-live-result-id="${escapeHtml(row.id)}">Zmazať výsledok</button>
        </div>
      </article>`).join('');
    const liveManagement=`<section class="admin-live-management" aria-label="Správa LIVE histórie">
      <div class="admin-subsection-heading"><div><strong>LIVE zápisy · Comeback a 2. set</strong><span>${state.adminInsightsLoading?'Načítavam…':liveEntries.length+' správ'}</span></div></div>
      <p class="admin-live-delete-help">Zmaže upozornenie z LIVE panela. Automaticky vytvorený zápis sa po vymazaní už neobnoví ďalším scanom.</p>
      ${state.adminInsightsLoading?'<div class="admin-note">Načítavam LIVE zápisy…</div>':liveRows||'<div class="admin-note">Žiadne LIVE zápisy.</div>'}
      <div class="admin-subsection-heading"><div><strong>Viditeľnosť histórie pre členov · bez mazania</strong><span>0 / 24 / 48 / 72 h</span></div></div>
      ${liveHistoryAccess}
      <div class="admin-subsection-heading"><div><strong>Vyhodnotené LIVE výsledky</strong><span>${state.adminLiveResultsLoading?'Načítavam…':results.length+' výsledkov'}</span></div></div>
      <p class="admin-live-delete-help">Výsledky Comeback a 2. setu sa mažú samostatne od správ. Vymazané výsledky sa pri opakovanom vyhodnocovaní neobnovia.</p>
      ${state.adminLiveResultsError?`<div class="admin-runtime-note is-error">${escapeHtml(state.adminLiveResultsError)}</div>`:''}
      ${state.adminLiveResultsLoading?'<div class="admin-note">Načítavam výsledky…</div>':
        state.adminLiveResults===null?'<div class="admin-note">LIVE výsledky zatiaľ nie sú načítané.</div>':
        `<div class="admin-live-results-columns">
          <div><h3>Comeback (${results.filter(row=>row.kind==='comeback').length})</h3>
            ${liveResults('comeback')||'<div class="admin-note">Žiadne výsledky Comeback.</div>'}</div>
          <div><h3>2. set (${results.filter(row=>row.kind==='set2').length})</h3>
            ${liveResults('set2')||'<div class="admin-note">Žiadne výsledky 2. setu.</div>'}</div>
        </div>`}
    </section>`;
    const radar=state.adminLiveRadarStatus||{},radarTone=radar.error?' is-error':radar.ok?' is-ok':'',adminSet2=liveRadarSet2Stats(radar);
    const primeEligible=Number(radar.prime_eligible??radar.eligible_prime_pool)||0,primeTotal=Number(radar.prime_total??radar.prime_pool)||0;
    const radarText=state.adminLiveRadarLoading?'Kontrolujem live zápasy…':radar.error?String(radar.error):radar.scanned_at?`Posledný scan ${fmtTime(radar.scanned_at)} · PRIME ${primeEligible}/${primeTotal} · live ${Number(radar.live_events)||0} · párované ${Number(radar.matched_eligible_live)||0}/${primeEligible} · kandidáti ${Array.isArray(radar.candidates)?radar.candidates.length:Number(radar.candidates)||0} · signály ${Array.isArray(radar.signals)?radar.signals.length:Number(radar.signals)||0} · 2. set LIVE kurz ${adminSet2.priced} · value ${adminSet2.eligible}${radar.provider_skipped_reason?' · provider preskočený: bez vhodného PRIME':''} · nové ${Number(radar.new_alerts??radar.created)||0}`:'Automatický radar beží na serveri. Tu ho vieš kedykoľvek otestovať ručne.';
    const liveOptions=membershipHierarchy.map(level=>`<option value="${level}"${level===liveMin?' selected':''}>${escapeHtml(String(state.ui?.plans?.[level]?.label||level).replace(/^BlinQ\s+/i,'').toUpperCase())}+</option>`).join('');
    const infoOptions=membershipHierarchy.map(level=>`<option value="${level}"${level===infoMin?' selected':''}>${escapeHtml(String(state.ui?.plans?.[level]?.label||level).replace(/^BlinQ\s+/i,'').toUpperCase())}+</option>`).join('');
    const audiencePresets=[['all','VŠETCI'],['pro+','PRO+'],['elite+','ELITE+'],['legend+','LEGEND+'],['goat','GOAT']].map(([value,label])=>`<button type="button" class="btn btn-ghost" data-admin-action="insight-audience-preset" data-audience-preset="${value}">${label}</button>`).join('');
    const composerMessages=adminInsightMessageHtml(0,{title:item.title||'',body:item.body||'',match_id:item.match_id||'',media_ids:item.media_ids||[]});
    const addMessage=item.id?'':`<div class="admin-insight-batch-add"><button type="button" class="btn btn-ghost" data-admin-action="insight-message-add">+ Pridať ďalšiu správu</button><span data-insight-message-count>1/5</span></div>`;
    const view=['messages','audience','results','retention'].includes(state.adminInsightsView)?state.adminInsightsView:'messages';
    return `<section class="admin-ux-section admin-insights-section">
      <div class="admin-ux-heading"><div><small>SPRÁVY & LIVE</small><h2>Info & Comeback LIVE</h2><p>LIVE má globálne minimum prístupu. INFO má publikum pri každej správe samostatne.</p></div><button type="button" class="btn btn-ghost" data-admin-action="insight-new">Nová správa</button></div>
      ${state.adminInsightsError?`<div class="admin-runtime-note is-error"><strong>Feed nie je dostupný</strong><span>${escapeHtml(state.adminInsightsError)}</span></div>`:''}
      ${adminSubnav('insights',view,[['messages','Správy','Napísať · publikované INFO'],['audience','Publikum & radar','Prístup · LIVE scan'],['results','Vyhodnotenia','INFO & LIVE výsledky'],['retention','História & mazanie','Trvalé vymazanie údajov']])}
      <div class="admin-subpanel" data-admin-subpanel="insights:audience"${adminSubpanelHidden('insights','audience',view)}>
      <div class="admin-notification-access-grid"><div class="admin-live-access-rule"><div><small>PREDVOLENÉ INFO PUBLIKUM</small><strong>Predvolené INFO od ${escapeHtml(infoLabel)}</strong><span>Toto nastaví predvolený rozsah pri novej INFO správe. Konkrétne publikum môžeš potom vybrať ručne vrátane FREE.</span></div><label><span>Predvolene od levelu</span><select id="adminInfoMinLevel">${infoOptions}</select></label><button class="btn btn-primary" type="button" data-admin-action="save-info-access">Uložiť INFO predvoľbu</button></div><div class="admin-live-access-rule"><div><small>PRÍSTUP K LIVE</small><strong>Comeback LIVE od ${escapeHtml(liveLabel)}</strong><span>Automatický radar, ručné LIVE správy aj zámok v headeri používajú toto pravidlo. ADMIN má vždy plný prístup.</span></div><label><span>Minimálny level</span><select id="adminLiveMinLevel">${liveOptions}</select></label><button class="btn btn-primary" type="button" data-admin-action="save-live-access">Uložiť LIVE pravidlo</button></div></div>
      <div class="admin-live-radar-card${radarTone}"><div><small>COMEBACK LIVE RADAR</small><strong>PRIME pool → prehratý 1. set → potvrdený návrat</strong><span>${escapeHtml(radarText)}</span></div><button type="button" class="btn btn-ghost" data-admin-action="live-radar-scan" ${state.adminLiveRadarLoading?'disabled':''}>${state.adminLiveRadarLoading?'Skenujem…':'Scan LIVE teraz'}</button></div>
      </div>
      <div class="admin-subpanel" data-admin-subpanel="insights:messages"${adminSubpanelHidden('insights','messages',view)}>
      <div class="admin-insights-grid"><form id="adminInsightForm" class="admin-insight-composer" data-editing="${item.id?'1':'0'}"><div class="admin-insight-composer-head"><div><small>${item.id?'UPRAVIŤ':'NOVÁ SPRÁVA'}</small><h3>${item.id?escapeHtml(item.title):'Napíš naraz až 5 INFO / LIVE správ'}</h3></div><span>${escapeHtml(insightAudienceText([...selectedLevels]))}</span></div>
        <div class="admin-insight-message-list">${composerMessages}</div>${addMessage}
        <div class="admin-insight-shared-title"><div><small>SPOLOČNÉ NASTAVENIA</small><strong>Platia pre všetky správy v tejto dávke</strong></div></div>
        <div class="admin-form-grid"><label>Typ<select id="adminInsightType"><option value="vip"${String(item.type||'vip')==='vip'?' selected':''}>INFO</option><option value="alert"${item.type==='alert'?' selected':''}>LIVE</option></select></label><label>Priorita<select id="adminInsightPriority"><option value="normal"${item.priority==='normal'?' selected':''}>Normal</option><option value="important"${item.priority==='important'?' selected':''}>Important</option><option value="critical"${item.priority==='critical'?' selected':''}>Critical</option></select></label></div>
        <fieldset class="admin-insight-audience"><legend>Publikum</legend><div>${levelChecks}</div><div class="admin-insight-audience-presets">${audiencePresets}<button type="button" class="btn btn-ghost" data-admin-action="insight-audience-preset" data-audience-preset="live-default">LIVE PRAVIDLO</button></div><small data-insight-audience-hint>${itemIsLive?`LIVE rešpektuje globálne minimum ${escapeHtml(liveLabel)}. Pre konkrétnu správu môžeš publikum iba zúžiť.`:`INFO publikum určuješ pri každej správe samostatne. Predvolený rozsah začína od ${escapeHtml(infoLabel)}, ale pri správe môžeš vybrať aj FREE.`}</small></fieldset>
        <div class="admin-form-grid"><label>Text odkazu<input id="adminInsightLinkLabel" maxlength="80" value="${escapeHtml(item.link_label||'')}"></label><label>Odkaz <span>(voliteľné)</span><input id="adminInsightLink" value="${escapeHtml(item.link||'')}"></label><label>Aktívne od<input id="adminInsightFrom" type="datetime-local" value="${escapeHtml(adminDatetimeValue(item.active_from))}"></label><label>Aktívne do<input id="adminInsightUntil" type="datetime-local" data-info-auto="${item.id?'0':'1'}" value="${escapeHtml(adminDatetimeValue(item.active_until))}"></label></div>
        <div class="admin-insight-flags"><label><input id="adminInsightActive" type="checkbox" ${item.active!==false?'checked':''}> Aktívna</label><label><input id="adminInsightPinned" type="checkbox" ${item.pinned?'checked':''}> Pripnúť hore</label></div>
        <div class="admin-insight-actions"><button id="adminInsightSubmit" class="btn btn-primary" type="submit">${item.id?'Uložiť':'Publikovať'}</button>${item.id?'<button class="btn btn-ghost" type="button" data-admin-action="insight-new">Zrušiť</button>':''}<span id="adminInsightMessage"></span></div>
      </form>
      <div class="admin-insight-list"><div class="admin-subsection-heading"><div><strong>Publikované</strong><span>${state.adminInsightsLoading?'Načítavam…':`${infoEntries.length} správ`}</span></div></div>${state.adminInsightsLoading?'<div class="admin-note"><strong>Načítavam…</strong></div>':rows||'<div class="admin-note"><strong>Zatiaľ žiadne INFO správy.</strong></div>'}</div></div>
      </div>
      <div class="admin-subpanel" data-admin-subpanel="insights:results"${adminSubpanelHidden('insights','results',view)}>
        ${infoManagement}${liveManagement}
      </div>
      <div class="admin-subpanel admin-subpanel-danger" data-admin-subpanel="insights:retention"${adminSubpanelHidden('insights','retention',view)}>
        ${historyManagement}
      </div>
    </section>`;
  }
  // Admin-only health triage. A missing diagnostics response is never shown as
  // eleven broken services; warnings are separate from actual service outages.
  function adminSystemHealthView(d, cards){
    const criticalNames=new Set(['API / AUTH','ADMIN STORAGE','INFO STORAGE','LIVE DATA','DATA PROVIDER']);
    const issues=cards.filter(item=>!item[1]).sort((a,b)=>Number(criticalNames.has(b[0]))-Number(criticalNames.has(a[0])));
    const healthy=cards.filter(item=>item[1]);
    const criticalCount=issues.filter(item=>criticalNames.has(item[0])).length;
    const status=criticalCount?'error':issues.length?'warning':'ok';
    const checked=Number(d.checked_at);
    const checkedText=Number.isFinite(checked)&&checked>0
      ? new Date(checked*1000).toLocaleString('sk-SK',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'})
      : 'Čas poslednej kontroly nie je dostupný';
    const guidance={
      'API / AUTH':'Skontroluj Firebase Admin konfiguráciu a dostupnosť používateľských účtov.',
      'ADMIN STORAGE':'Over pripojenie a dostupnosť spoločného Azure úložiska pre admin, INFO a LIVE históriu.',
      'INFO STORAGE':'INFO potrebuje funkčné trvalé úložisko. Skontroluj Admin Storage.',
      'PLAYER IMAGES':'Zobrazujú sa náhradné fotografie. Neovplyvňuje to výpočet tipov.',
      'TOURNAMENT LOGOS':'Chýbajúce logá majú náhradný obrázok; predikcie fungujú ďalej.',
      'BETTING ODDS':'Niektorý publikovaný TOP / ACCA / Value / Doubles bet nemá reálny bookmaker kurz. Over posledný market refresh; diagnostika cenu nevymýšľa.',
      'LIVE DATA':'Over dátový feed a posledný úspešný deploy. Obnovenie diagnostiky nič nespúšťa.',
      'LIVE WORKER':d.live_worker&&d.live_worker.configured
        ? 'Token v Azure je nastavený. Over externý cron, zhodný GitHub Secret a posledný beh LIVE Radar.'
        : 'Nastav rovnaký BLINQ_LIVE_WORKER_TOKEN v Azure a GitHub Actions Secrets. Spúšťanie plánuje externý cron.',
      'MATCH STATUS':d.match_status_worker&&d.match_status_worker.configured
        ? 'Over externý 30-minútový cron, posledný heartbeat a prípadné provider/budget chyby.'
        : 'Match Status používa rovnaký BLINQ_LIVE_WORKER_TOKEN; bez neho sa bezpečne nespustí.',
      'ACCOUNT CHECK':d.account_inactivity&&d.account_inactivity.worker&&d.account_inactivity.worker.configured
        ? 'Over externý denný cron a posledný beh kontroly účtov.'
        : 'Nastav zhodný BLINQ_ACCOUNT_WORKER_TOKEN v Azure a GitHub Actions Secrets.',
      'EMAIL / SMTP':'Over SMTP konfiguráciu, BLINQ_ADMIN_EMAILS a administrátorského príjemcu upozornení.',
      'DATA PROVIDER':'Over produkčné nastavenie dátového poskytovateľa a dostupnosť API.',
      'ERRORS · 24H':'Pozri nižšie prevádzkový journal. Ak nie je dostupný, najskôr oprav úložisko.'
    };
    function card(item){
      const name=item[0],ok=item[1],detail=item[2],severity=ok?'ok':criticalNames.has(name)?'error':'warning';
      const note=ok?'':('<p class="admin-health-card-next">'+escapeHtml(guidance[name]||'Skontroluj posledný beh služby.')+'</p>');
      return '<article class="admin-system-card is-'+severity+'"><span aria-hidden="true"></span><small>'+escapeHtml(name)+'</small><strong>'+(ok?'OK':severity==='error'?'PROBLÉM':'SKONTROLOVAŤ')+'</strong><em>'+escapeHtml(detail)+'</em>'+note+'</article>';
    }
    const summary='<div class="admin-health-overview is-'+status+'" role="status"><div class="admin-health-overview-main">'
      +'<small>STAV SLUŽIEB · POSLEDNÁ KONTROLA '+escapeHtml(checkedText)+'</small>'
      +'<strong>'+(criticalCount?'Služby potrebujú zásah':issues.length?'Funguje s upozorneniami':'Všetky kontroly v poriadku')+'</strong>'
      +'<p>Diagnostika iba číta stav. Nespúšťa platený zber, LIVE sken ani odosielanie e-mailov.</p></div>'
      +'<div class="admin-health-counts"><span class="is-ok"><b>'+healthy.length+'</b> v poriadku</span>'
      +(issues.length?'<span class="is-warning"><b>'+issues.length+'</b> na kontrolu</span>':'')
      +(criticalCount?'<span class="is-error"><b>'+criticalCount+'</b> dôležité</span>':'')+'</div></div>';
    const attention=issues.length
      ? '<section class="admin-health-attention" aria-label="Služby vyžadujúce pozornosť"><div class="admin-health-group-head"><strong>Treba skontrolovať</strong><span>'+issues.length+' z '+cards.length+' kontrol</span></div><div class="admin-system-cards">'+issues.map(card).join('')+'</div></section>'
      : '';
    const good='<details class="admin-health-ok-details"'+(issues.length?'':' open')+'><summary><span>Fungujúce služby</span><b>'+healthy.length+' OK</b><span aria-hidden="true">⌄</span></summary><div class="admin-system-cards">'+healthy.map(card).join('')+'</div></details>';
    return {summary,sections:attention+good};
  }
  function renderHourlyCollection(report){
    const title='<strong>Kvalita zberu za 14 dní</strong>';
    if(!report?.available) return `<div class="admin-form-section">${title}<p>Prehľad je nedostupný.</p></div>`;
    if(!report.runs) return `<div class="admin-form-section">${title}<p>V okne nie sú uložené žiadne behy.</p></div>`;
    const count=value=>Number(value).toLocaleString('sk-SK',{maximumFractionDigits:1});
    const rate=value=>value==null?'—':count(value);
    const breakdown=values=>Object.entries(values||{}).map(([key,value])=>`${escapeHtml(key)} ${count(value)}`).join(' · ')||'—';
    const endpoints=Object.entries(report.endpoints||{}).map(([endpoint,results])=>`<tr><td>${escapeHtml(endpoint)}</td><td>${breakdown(results)}</td></tr>`).join('');
    const recent=(report.recent||[]).map(run=>`<li>${escapeHtml(new Date(run.ended_at).toLocaleString('sk-SK',{timeZone:'Europe/Bratislava'}))} · ${count(run.attempts)} pokusov${run.incomplete_runs?' · neúplná evidencia':''}</li>`).join('');
    return `<div class="admin-form-section">${title}<p>${count(report.runs)} behov · ${count(report.incomplete_runs)} s neúplnou evidenciou · ${count(report.attempts)} HTTP pokusov (${count(report.verified_attempts)} s overeným prínosom)</p>
    <p>Overené nové zápasy ${count(report.new_matches)} · unikátne doplnené zápasy ${rate(report.unique_enriched_matches)} · značky extras ${count(report.extras_markers)}</p>
    <p>Doplnené polia · ${breakdown(report.fields)}</p><p>Konflikty a zamietnutia · ${breakdown(report.conflicts)} · ${breakdown(report.rejections)}</p>
    <p>Na 1 000 verifikovaných pokusov · polia ${rate(report.fields_per_1000)} · polia z API ${rate(report.paid_fields_per_1000)} · značky extras ${rate(report.extras_markers_per_1000)}</p>
    <div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Endpoint</th><th>HTTP výsledky</th></tr></thead><tbody>${endpoints}</tbody></table></div>
    ${report.endpoint_yield?.length?`<details><summary>Výnos podľa endpointu a účelu</summary><div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Endpoint / účel</th><th>Význam</th><th>Volania</th><th>Prírastky</th><th>Na volanie / prah</th></tr></thead><tbody>${report.endpoint_yield.map(v=>`<tr><td>${escapeHtml(v.endpoint)} · ${escapeHtml(({serve:'Podanie/return',bp:'Brejkbaly',ace_df:'Esá/DF',extras:'Extras',identity:'Identita'})[v.purpose]||v.purpose)}</td><td>${escapeHtml(v.importance||'—')}</td><td>${count(v.calls)}</td><td>${count(v.units)}</td><td>${rate(v.yield)} / ${rate(v.target)}</td></tr>`).join('')}</tbody></table></div></details>`:''}
    ${Object.keys(report.cohorts||{}).length ? `<details><summary>Historické kohorty</summary><div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Kohorta</th><th>Kandidáti</th><th>Hodnoty/volanie</th><th>Stav</th><th>Obnoviť od (UTC)</th></tr></thead><tbody>${Object.entries(report.cohorts).map(([key,v])=>`<tr><td>${escapeHtml(key)}</td><td>${count(v.candidates)}</td><td>${rate(v.yield)}</td><td>${escapeHtml(v.candidates===0?'vyčerpaná':({productive:'pokračovanie',cooldown:'prestávka',pilot:'pilot',pilot_next_run:'nový pilot'}[v.status]||'čaká na pilot'))}</td><td>${escapeHtml(v.cooldown_until||'—')}</td></tr>`).join('')}</tbody></table></div></details>` : ''}
    <details><summary>Posledné behy</summary><ul>${recent}</ul></details></div>`;
  }
  function renderAdminApiCollection(){
    const ui=state.adminCollectionUi||{}, data=ui.data||{}, item=data.collection;
    const areas=data.areas||[];
    const area=areas.find(option=>option.id===ui.area)||areas[0];
    const statuses={queued:'Čaká na worker',waiting_for_budget:'Čaká na dostupnú kvótu',
      dispatching:'Čaká na potvrdenie z GitHubu',running:'Beh je evidovaný v GitHube',
      completed:'Workflow úspešne dokončený',failed:'Workflow skončil neúspešne',expired:'Požiadavka vypršala'};
    const run=Number.isSafeInteger(item?.run_id)&&item.run_id>0
      ? ` · <a href="https://github.com/BackstageTalks/tbt/actions/runs/${item.run_id}" target="_blank" rel="noopener noreferrer">Beh a správa o kvalite zberu</a>`:'';
    const max=Math.min(data.max_requests||0,data.remaining||0);
    const disabled=ui.busy||!data.can_start;
    return `<section class="admin-form-section" aria-labelledby="adminCollectionTitle">
      <div class="admin-form-section-title"><strong id="adminCollectionTitle">Kvalita zberu a ručný zber z API</strong>
        <button type="button" class="btn btn-ghost" data-admin-action="collection-refresh" ${ui.busy?'disabled':''}>Obnoviť stav zberu</button></div>
      ${area?`<form id="adminApiCollectionForm"><div class="admin-form-grid">
        <label>Oblasť dát<select name="area" ${disabled?'disabled':''}>${areas.map(option=>
          `<option value="${escapeHtml(option.id)}" ${option.id===area.id?'selected':''}>${escapeHtml(option.label)}</option>`).join('')}</select></label>
        <label>Maximálny počet požiadaviek<input name="cap" type="number" min="1" max="${max}" step="1" required
          value="${escapeHtml(ui.cap??Math.min(data.default_requests,max))}" ${disabled?'disabled':''}></label></div>
        <p class="admin-detail-help" data-collection-description>${escapeHtml(area.description)}</p>
        <p class="admin-detail-help">Posledných ${Number(data.lookback_days)} dní · dostupná kvóta pre históriu ${data.remaining==null?'nedostupná':Number(data.remaining)}.</p>
        <button class="btn btn-primary" type="submit" ${disabled?'disabled':''}>Spustiť ručný zber</button></form>`:''}
      <p role="status">${ui.busy?'Načítavam stav zberu…':item?
        escapeHtml(statuses[item.state]||'Stav nedostupný')+' · '+escapeHtml(areas.find(x=>x.id===item.area)?.label||'')+' · limit '+Number(item.max_requests)+run:''}</p>
      ${ui.error?`<p role="alert">${escapeHtml(ui.error)}</p>`:''}</section>`;
  }
  function renderAdminSystem(){
    if(!state.adminDiagnostics){
      return '<section class="admin-ux-section"><div class="admin-health-empty" role="status"><strong>'+(state.adminDiagnosticsLoading?'Načítavam diagnostiku…':'Diagnostika ešte nebola načítaná')+'</strong><p>Kontroly služieb zobrazíme až po odpovedi produkčného API.</p></div></section>';
    }
    if(state.adminDiagnostics.error){
      const error=state.adminDiagnostics;
      return '<section class="admin-ux-section"><div class="admin-health-empty is-error" role="alert"><strong>Diagnostiku sa nepodarilo načítať</strong><p>'+escapeHtml(error.error||'Neznáma chyba')+(error.status?' · HTTP '+escapeHtml(error.status):'')+'</p><button class="btn btn-primary" type="button" data-admin-action="diagnostics">Skúsiť znova</button></div></section>';
    }
    const d=state.adminDiagnostics||{},feed=d.feed||{},provider=d.provider||{},worker=d.live_worker||{},matchWorker=d.match_status_worker||{},accountHealth=d.account_inactivity||{},accountWorker=accountHealth.worker||{},smtp=accountHealth.smtp||{},accountPolicy=accountHealth.policy||{},ops=d.ops||{},counts=ops.counts||{};
    const storage=d.storage||{},storageServices=storage.services||{},services=d.services||{},assets=d.assets||{};
    const playerImages=assets.player_images||{},tournamentLogos=assets.tournament_logos||{},marketOdds=assets.market_odds||{};
    const requiredOdds=marketOdds.required||{},projectionOdds=marketOdds.projections||{};
    const budget=d.api_budget||{},budgetAvailable=budget.available===true;
    const fmtBudget=value=>Number(value||0).toLocaleString('sk-SK');
    const limits=budget.purpose_limits||{};
    const liveSpent=Number(budget.spent?.live||0),liveLeft=Number(budget.remaining?.live||0),liveLimit=Number(limits.live||0);
    const resetText=budget.next_reset_utc?new Date(budget.next_reset_utc).toLocaleString('sk-SK',{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):'—';
    const budgetPanel=budgetAvailable
      ? `<div class="admin-form-section" aria-label="Tennis RapidAPI rozpočet"><div class="admin-form-section-title"><strong>API ROZPOČET · PROVIDER DEŇ</strong><span>Spoločný fail-closed register do najbližšieho provider resetu. Nezahŕňa požiadavky mimo BlinQ.</span></div><div class="admin-system-details"><div><small>LIVE využité</small><strong>${fmtBudget(liveSpent)} / ${fmtBudget(liveLimit)}</strong></div><div><small>LIVE zostáva</small><strong>${fmtBudget(liveLeft)}</strong></div><div><small>Spolu rezervované</small><strong>${fmtBudget(budget.global_spent)} / ${fmtBudget(budget.global_limit)}</strong></div><div><small>Provider rezerva</small><strong>${fmtBudget(budget.reserved_provider_headroom)}</strong></div><div><small>Match / Refresh / História</small><strong>${fmtBudget(budget.spent?.match)} / ${fmtBudget(budget.spent?.refresh)} / ${fmtBudget(budget.spent?.history)}</strong></div><div><small>Reset</small><strong>${escapeHtml(resetText)}</strong></div></div></div>`
      : `<div class="admin-form-section" aria-label="Tennis RapidAPI rozpočet"><div class="admin-form-section-title"><strong>API ROZPOČET</strong><span>Údaje o spoločnej API kvóte nie sú dostupné. LIVE cron nezapínaj, kým sa nepotvrdí register.</span></div></div>`;
    const storageDetail=d.content_storage_ready?`${d.admin_storage||'storage'}${storage.azure_connection_source?' · '+storage.azure_connection_source:''}`:(storage.recommended_setting?`SET ${storage.recommended_setting}`:'unavailable');
    const mediaDetail=item=>`${Number(item.deployed_assets??item.provider_or_proxy_refs??0)}/${Number(item.total||0)} deployed · ${Number(item.fallback_needed||0)} fallback`;
    const oddsDetail=item=>`${Number(item.priced||0)}/${Number(item.total||0)} priced · ${Number(item.missing||0)} missing`;
    const cards=[
      ['API / AUTH',Boolean(d.accounts_ready),d.auth_provider||'—'],
      ['ADMIN STORAGE',Boolean(d.content_storage_ready),storageDetail],
      ['PLAYER IMAGES',Boolean(playerImages.ok),mediaDetail(playerImages)],
      ['BETTING ODDS',Boolean(requiredOdds.ok),oddsDetail(requiredOdds)],
      ['INFO STORAGE',Boolean(services.info_storage),services.info_storage?'ONLINE':'NEED STORAGE'],
      ['LIVE DATA',Boolean(services.live_data),services.live_data?'FRESH':(feed.ready?'STALE':'NO FEED')],
      ['LIVE WORKER',Boolean(worker.healthy),worker.healthy?`EXT · ${Math.max(0,Number(worker.age_seconds)||0)}s · 5m cadence`:(worker.configured?`STALE · ${Number.isFinite(Number(worker.age_seconds)) && worker.age_seconds!==null ? `${Math.floor(Number(worker.age_seconds)/60)}m since scan` : 'no heartbeat'}`:'TOKEN MISSING')],
      ['MATCH STATUS',Boolean(matchWorker.healthy),matchWorker.healthy?`EXT · ${Math.max(0,Number(matchWorker.age_seconds)||0)}s · 30m cadence`:(matchWorker.configured?'STALE':'TOKEN MISSING')],
      ['ACCOUNT CHECK',accountPolicy.enabled===false||Boolean(accountWorker.healthy),accountPolicy.enabled===false?'OFF':(accountWorker.healthy?`DAILY · ${Number(accountWorker.inactive||0)} inactive · ${Number(accountWorker.subscription_7||0)}/${Number(accountWorker.subscription_3||0)} expiry mail`:(accountWorker.configured?'STALE':'TOKEN MISSING'))],
      ['EMAIL / SMTP',accountPolicy.enabled===false||Boolean(smtp.configured),accountPolicy.enabled===false?'NOT NEEDED':(smtp.configured?(smtp.admin_recipient_configured?`READY · ${Number(smtp.admin_recipient_count||1)} admin`:'ADMIN EMAIL MISSING'):'NOT CONFIGURED')],
      ['ITF STAGING',d.itf_staging?.available===true&&d.itf_staging?.status!=='blocked',d.itf_staging?.available===true?`${d.itf_staging.status==='blocked'?'STOP ≥48h':d.itf_staging.status==='clear'?'CLEAR':'PENDING'} · ${Number(d.itf_staging.pending_assets)} balíkov · AUTO ${d.itf_staging.auto_enabled?'ON':'OFF'}`:'NEDOSTUPNÉ / STALE'],
      ['DATA PROVIDER',Boolean(provider.configured),provider.configured?'CONFIGURED':'MISSING KEY'],
      ['ERRORS · 24H',ops.available!==false&&Number(counts.error||0)===0,ops.available===false?'NEDOSTUPNÉ':String(counts.error||0)],
    ];
    const priceSections=item=>Object.entries(item?.sections||{}).map(([name,stats])=>`<div><small>${escapeHtml(name.replaceAll('_',' ').toUpperCase())}</small><strong>${escapeHtml(oddsDetail(stats))}</strong></div>`).join('');
    const pricePanel=`<div class="admin-form-section" aria-label="Coverage fotiek a kurzov"><div class="admin-form-section-title"><strong>PREZENTAČNÁ COVERAGE · FOTO & KURZY</strong><span>Počíta reálne deploynuté assety a reálne provider ceny. Samotné player ID sa už nevydáva za hotovú fotku; projekčné markety môžu zostať bez ceny, ak provider neponúka presný kontrakt.</span></div><div class="admin-system-details"><div><small>Fotky hráčov</small><strong>${escapeHtml(mediaDetail(playerImages))}</strong></div><div><small>Logá turnajov</small><strong>${escapeHtml(mediaDetail(tournamentLogos))}</strong></div><div><small>Povinné betting kurzy</small><strong>${escapeHtml(oddsDetail(requiredOdds))}</strong></div><div><small>Projekčné provider kurzy</small><strong>${escapeHtml(oddsDetail(projectionOdds))}</strong></div></div><div class="admin-system-details">${priceSections(requiredOdds)}${priceSections(projectionOdds)}</div></div>`;
    const healthView=adminSystemHealthView(d,cards);
    const events=(ops.items||[]).map(item=>`<tr><td><span class="ops-level is-${escapeHtml(item.level||'info')}">${escapeHtml(String(item.level||'info').toUpperCase())}</span></td><td>${escapeHtml(item.component||'app')}</td><td>${escapeHtml(item.message||'')}</td><td>${escapeHtml(fmtDate(item.occurred_at))} · ${escapeHtml(fmtTime(item.occurred_at))}</td></tr>`).join('');
    return `<section class="admin-ux-section"><div class="admin-ux-heading"><div><small>SYSTEM HEALTH</small><h2>Prevádzkový stav</h2><p>Diagnostika iba znovu načíta aktuálny stav API, úložiska, feedu, assetov, LIVE workeru a kontroly neaktívnych účtov. Nič neopravuje a nespúšťa data/enrichment run ani LIVE scan. Nespúšťa ani e-mailovú kontrolu účtov.</p></div><div class="admin-system-actions"><button class="btn btn-ghost" type="button" data-admin-action="copy-diagnostics">Kopírovať diagnostiku</button><button class="btn btn-primary" type="button" data-admin-action="diagnostics" ${state.adminDiagnosticsLoading?'disabled aria-busy="true"':''}>Obnoviť diagnostiku</button>${state.adminDiagnosticsLoading?'<span role="status" class="admin-refreshing">Obnovuje sa…</span>':''}</div></div>${healthView.summary}${healthView.sections}${pricePanel}${budgetPanel}${renderAdminApiCollection()}${renderHourlyCollection(d.hourly_collection_14d)}<div class="admin-system-details"><div><small>Posledný feed</small><strong>${escapeHtml(feed.generated_at?`${fmtDate(feed.generated_at)} · ${fmtTime(feed.generated_at)}`:'—')}</strong></div><div><small>Model</small><strong>${escapeHtml(feed.model_version||state.feed?.model?.version||'—')}</strong></div><div><small>Upcoming / Results</small><strong>${Number(feed.upcoming||0)} / ${Number(feed.results||0)}</strong></div><div><small>Úložisko</small><strong>${escapeHtml(storageDetail)}</strong></div><div><small>Kontrola</small><strong>${d.checked_at?new Date(Number(d.checked_at)*1000).toLocaleTimeString('sk-SK',{hour:'2-digit',minute:'2-digit'}):'—'}</strong></div></div><div class="admin-form-section"><div class="admin-form-section-title"><strong>Posledné udalosti</strong><span>Serverové chyby, ktoré zachytil BlinQ prevádzkový journal.</span></div><div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Level</th><th>Komponent</th><th>Správa</th><th>Čas</th></tr></thead><tbody>${events||(ops.available===false?'<tr><td colspan="4">Prevádzkový journal nie je dostupný. Nulový počet udalostí nie je overený.</td></tr>':'<tr><td colspan="4">Za posledných 24 hodín nie sú zaznamenané žiadne prevádzkové udalosti.</td></tr>')}</tbody></table></div></div></section>`;
  }
  function renderAdminDisplayAccess(id){
    const editable=membershipHierarchy.includes(id);
    const levelLabel=String(state.ui?.plans?.[id]?.label||id.toUpperCase()).replace(/^BlinQ\\s+/i,'');
    const resultsEnabled=String(elements()?.SIDEBAR_RESULTS?.access?.[id]||'active').toLowerCase()==='active';
    const detailCfg=matchDetailAccessConfig(),detailEnabled=detailCfg.plans?.[id]!==false;
    const comparatorEnabled=comparatorAccessConfig().plans?.[id]!==false;
    const bracketAnalysisEnabled=bracketAnalysisAccessConfig().plans?.[id]===true;
    const historyCfg=state.ui?.dashboard?.results_history_window||{};
    const historyValue=String(historyCfg[id]||(id==='rookie'?'24h':id==='pro'?'48h':'all')).toLowerCase();
    const historyChoices=[['24h','24H'],['48h','48H'],['3d','3D'],['7d','7D'],['14d','14D'],['30d','30D'],['all','ALL']];
    const notifications=notificationAudienceConfig();
    const infoDefault=notifications.info_default_levels.includes(id);
    const liveEffective=editable&&membershipAtLeast(id,notifications.live_min_level);
    const toggle=(key,title,hint,enabled)=>`<label class="admin-display-access-toggle">
      <input type="checkbox" data-admin-display-access="${key}" ${enabled?'checked':''} ${editable?'':'disabled'}>
      <span><strong>${title}</strong><small>${hint}</small></span>
    </label>`;
    const sectionSelect=(key,label)=>{
      const selected=matchDetailSectionMinimum(key);
      return `<label><span>${label}</span><select data-admin-detail-section="${key}">${membershipHierarchy.map(plan=>
        `<option value="${plan}"${selected===plan?' selected':''}>${escapeHtml(String(state.ui?.plans?.[plan]?.label||plan).replace(/^BlinQ\\s+/i,''))}</option>`
      ).join('')}</select></label>`;
    };
    return `<section class="admin-display-access-panel" aria-label="Prístupy a limity účtu">
      <header><div><small>PRÍSTUPY A LIMITY · JEDNO MIESTO</small><h3>Čo môže otvoriť ${escapeHtml(levelLabel)}</h3>
      <p>Porovnávač, výsledky, detail zápasu a história. Tieto prepínače sa už nenastavujú druhýkrát v Členstvách.</p></div></header>
      ${editable?'':'<div class="admin-runtime-note">EXPIRED je uzamknutý stav, nie aktívny členský level. Pravidlá zobrazenia sú tu len na čítanie.</div>'}
      <div class="admin-display-access-grid">
        ${toggle('comparator','Porovnávač','Porovnanie hráčov a prístup k API.',comparatorEnabled)}
        ${toggle('bracket_analysis','Analýza v pavúku','Analýza zápasu a kvalita dát v turnajovom pavúku.',bracketAnalysisEnabled)}
        ${toggle('results','Výsledky','Odomknutie sekcie a jej dát.',resultsEnabled)}
        ${toggle('detail','Detail zápasu','Otvorenie karty detailu zápasu.',detailEnabled)}
        <label class="admin-display-access-history"><span>História výsledkov</span>
          <select data-admin-display-history ${editable?'':'disabled'}>${historyChoices.map(([value,label])=>
            `<option value="${value}"${historyValue===value?' selected':''}>${label}</option>`
          ).join('')}</select>
          <small>Časový rozsah histórie pre ${escapeHtml(levelLabel)}.</small>
        </label>
      </div>
      <details class="admin-display-global-detail"><summary>Minimálny level sekcií detailu · platí globálne</summary>
        <p>Nezávisle od prístupu ku karte môžeš vyžadovať vyšší level pre jednotlivé sekcie.</p>
        <div class="admin-display-detail-grid">
          ${sectionSelect('statistics','Forma & povrch')}
          ${sectionSelect('radar','Model víťaza')}
          ${sectionSelect('history','História / H2H')}
        </div>
      </details>
      <div class="admin-display-notification-status">
        <div><small>INFO PREDVOLENÉ PUBLIKUM</small><strong>${infoDefault?'ÁNO':'NIE'}</strong></div>
        <div><small>LIVE RADAR</small><strong>${liveEffective?'ÁNO':'NIE'}</strong><span>Minimum ${escapeHtml(String(upgradePlanLabel(notifications.live_min_level)||notifications.live_min_level).replace(/^BlinQ\\s+/i,'').toUpperCase())}</span></div>
        <button type="button" data-admin-open-info-access>Spravovať publikum v INFO & LIVE</button>
      </div>
    </section>`;
  }

  function renderAdminLevels(){
    const plans=membershipHierarchy.map((id,index)=>{
      const p=state.ui.plans[id]=state.ui.plans[id]||{label:`BlinQ ${id.toUpperCase()}`,enabled:true,order:index+1};
      const mainUrl=String(p.url||'');
      const inviteUrl=String(p.invite_url||'');
      const features=Array.isArray(p.features)?p.features.join('\n'):upgradePlanFeatureList(id).join('\n');
      const unlimited=planIsUnlimited(id,p),duration=unlimited?'':(Number.isFinite(Number(p.duration_days))?String(Number(p.duration_days)):'');
      const external=safeExternalUrl(p.invite_only?(inviteUrl||mainUrl):mainUrl);
      const termMark=unlimited?'∞':String(Number(p.duration_days)||'—');
      const termTitle=unlimited?'FREE · bez časového obmedzenia':'Časovo obmedzený';
      const termHelp=unlimited?'ROOKIE nemá pevnú expiráciu. Voliteľná kontrola neaktivity je nižšie.':'Platnosť nastavuješ počtom dní nižšie.';
      return `<details class="admin-membership-card plan-${escapeHtml(id)}" data-admin-level-plan="${escapeHtml(id)}" ${id==='rookie'?'open':''}><summary><div>${planAvatarPairHtml(id,p)}<span>${planEyebrowHtml(p)}<strong>${escapeHtml(p.label||id.toUpperCase())}</strong><em>${p.enabled===false?'VYPNUTÝ':'AKTÍVNY'}</em></span></div><b>${external?'ODKAZ OK':'BEZ ODKAZU'}</b></summary><div class="admin-membership-card-body"><div class="admin-membership-switches"><label><input type="checkbox" data-admin-level-field="enabled" ${p.enabled!==false?'checked':''} ${id==='rookie'?'disabled':''}><span><strong>Level aktívny</strong><small>Zobrazí sa v členských kartách a upgrade ponuke.</small></span></label><label><input type="checkbox" data-admin-level-field="invite_only" ${p.invite_only?'checked':''}><span><strong>Len na pozvánku</strong><small>Použije pozvánkový odkaz namiesto bežného CTA.</small></span></label><label class="is-static"><span class="admin-membership-static-mark">${escapeHtml(termMark)}</span><span><strong>${escapeHtml(termTitle)}</strong><small>${escapeHtml(termHelp)}</small></span></label></div><div class="admin-membership-fields"><label><span>Názov levelu</span><input data-admin-level-field="label" value="${escapeHtml(p.label||'')}"></label><label><span>Názov karty</span><input data-admin-level-field="card_title" value="${escapeHtml(p.card_title||'')}"></label><label class="span-2"><span>Zelená popiska nad názvom <small>(prázdne = skryť)</small></span><input maxlength="40" data-admin-level-field="eyebrow" value="${escapeHtml(Object.prototype.hasOwnProperty.call(p,'eyebrow')?p.eyebrow:'')}"></label><label class="span-2"><span>Krátky popis</span><input data-admin-level-field="short_description" value="${escapeHtml(p.short_description||p.description||'')}"></label><label class="span-2"><span>Detailný popis</span><textarea rows="3" data-admin-level-field="description">${escapeHtml(p.description||'')}</textarea></label><label><span>Text tlačidla</span><input data-admin-level-field="cta_label" value="${escapeHtml(p.cta_label||'')}"></label><label><span>Úroveň v poradí</span><input value="${escapeHtml(String(index+1))} · ${escapeHtml(id.toUpperCase())}" disabled title="Poradie levelov je pevné: ROOKIE → PRO → ELITE → LEGEND → GOAT"></label><label class="span-2"><span>Hlavný odkaz / platba</span><div class="admin-membership-link-row"><input data-admin-level-field="url" value="${escapeHtml(mainUrl)}" placeholder="https://..."><span>${safeExternalUrl(mainUrl)?`<a href="${escapeHtml(safeExternalUrl(mainUrl))}" target="_blank" rel="noopener">Otestovať ↗</a>`:'<em>Nie je nastavený</em>'}</span></div></label><label class="span-2"><span>Pozvánkový odkaz <small>(iba ak je „Len na pozvánku“)</small></span><div class="admin-membership-link-row"><input data-admin-level-field="invite_url" value="${escapeHtml(inviteUrl)}" placeholder="https://..."><span>${safeExternalUrl(inviteUrl)?`<a href="${escapeHtml(safeExternalUrl(inviteUrl))}" target="_blank" rel="noopener">Otestovať ↗</a>`:'<em>Voliteľné</em>'}</span></div></label><label><span>Predvolená platnosť (dni)</span><input type="number" min="${id==='legend'?180:1}" max="3650" data-admin-level-field="duration_days" value="${escapeHtml(duration)}" ${unlimited?'disabled':''}></label><label><span>Interná poznámka</span><input data-admin-level-field="note" value="${escapeHtml(p.note||'')}"></label><label class="span-2"><span>Výhody na karte <small>(1 riadok = 1 bod)</small></span><textarea rows="5" data-admin-level-field="features">${escapeHtml(features)}</textarea></label></div><div class="admin-membership-visibility-link"><div><strong>Zobrazenie pre ${escapeHtml(String(p.label||id).replace(/^BlinQ\\s+/i,''))}</strong><span>Porovnávač, výsledky, detail, história a denné kategórie sa nastavujú iba v Zobrazenie.</span></div><button type="button" data-admin-open-level-display="${escapeHtml(id)}">Upraviť zobrazenie</button></div><div class="admin-membership-note"><strong>Publikovanie</strong><span>Zmeny sú súčasťou UI konfigurácie. Ulož ich tlačidlom <b>Publikovať</b> v lište dole.</span></div></div></details>`;
    }).join('');
    const inactivity=state.ui.account_inactivity=mergeConfig({enabled:true,inactive_days:30,warning_days:7,notify_admin:true,notify_user:true,auto_expire_rookie:true},state.ui.account_inactivity||{});
    if(inactivity.auto_expire_rookie)inactivity.notify_user=true;
    const inactivityPanel=`<div class="admin-form-section admin-inactivity-policy"><div class="admin-form-section-title"><strong>Kontrola neaktivity účtov</strong><span>ROOKIE zostáva bez pevnej platnosti. Po dlhšej neaktivite sa iba označí ako EXPIRED; Firebase účet sa automaticky nemaže ani nedeaktivuje.</span></div><div class="admin-membership-switches"><label><input type="checkbox" data-admin-inactivity-field="enabled" ${inactivity.enabled!==false?'checked':''}><span><strong>Kontrolovať aktivitu účtu</strong><small>Denný worker používa serverovú aktivitu aj posledné Firebase prihlásenie.</small></span></label><label><input type="checkbox" data-admin-inactivity-field="notify_admin" ${inactivity.notify_admin!==false?'checked':''}><span><strong>Poslať admin súhrn e-mailom</strong><small>Voliteľný prevádzkový súhrn pre administrátora.</small></span></label><label><input type="checkbox" data-admin-inactivity-field="notify_user" ${inactivity.notify_user?'checked':''} ${inactivity.auto_expire_rookie?'disabled':''}><span><strong>Upozorniť používateľa e-mailom</strong><small>${inactivity.auto_expire_rookie?'Povinné pred označením účtu ako EXPIRED.':'Predvolene zapnuté; upozornenie sa odošle pred hranicou neaktivity.'}</small></span></label></div><div class="admin-membership-fields"><label><span>Neaktívny po (dni)</span><input type="number" min="14" max="3650" data-admin-inactivity-field="inactive_days" value="${escapeHtml(String(inactivity.inactive_days||30))}"></label><label><span>Upozorniť vopred (dni)</span><input type="number" min="1" max="365" data-admin-inactivity-field="warning_days" value="${escapeHtml(String(inactivity.warning_days||7))}"></label><div class="span-2 admin-inactivity-danger"><span>Automatické označenie FREE ROOKIE ako EXPIRED</span><label class="admin-inline-check"><input type="checkbox" data-admin-inactivity-field="auto_expire_rookie" ${inactivity.auto_expire_rookie?'checked':''}> Po prekročení limitu označiť dlhodobo neaktívny ROOKIE účet ako EXPIRED</label><small>Bezpečnostné pravidlo: označenie EXPIRED môže nastať až po úspešne odoslanom e-maile používateľovi a po uplynutí celej lehoty „Upozorniť vopred“. Pri 7 dňoch teda nikdy skôr ako 7 dní po reálnom doručení upozornenia.</small></div></div><div class="admin-runtime-note"><strong>Worker potrebuje token a SMTP</strong><span>Rovnaký <code>BLINQ_ACCOUNT_WORKER_TOKEN</code> musí byť v Azure aj GitHub Secrets. SMTP zostáva iba v Azure Environment variables. Bez úspešne odoslaného používateľského upozornenia sa označenie EXPIRED nevykoná.</span></div></div>`;
    return `<section class="admin-ux-section admin-membership-manager"><div class="admin-ux-heading"><div><small>ČLENSTVÁ</small><h2>Levely a upgrade karty</h2><p>Spravuj názvy, popisy, odkazy, dostupnosť a predvolenú platnosť bez ručnej úpravy JSON.</p></div></div><div class="admin-runtime-note"><strong>Zobrazenie na jednom mieste</strong><span>V tejto sekcii upravuješ iba ponuku členstiev, ceny, odkazy a platnosť. Všetky prístupy, panely a limity podľa levelu nastavíš v <b>Zobrazenie</b>. Publikum notifikácií zostáva v <b>Info & LIVE</b>.</span></div><div class="admin-membership-list">${plans}</div>${inactivityPanel}</section>`;
  }

  function tgBotConfig(){
    if(!state.ui.telegram_bot||typeof state.ui.telegram_bot!=='object')
      state.ui.telegram_bot={enabled:false,sections:{top:true,value:true,aces:true},
        schedule:{enabled:false,time:'08:15',weekdays:[0,1,2,3,4,5,6]},layout:'combined',
        max_per_section:0,include_started:false,show_probability:true,show_odds:true,free_top_pick:true,results_enabled:false,
        footer:'ℹ️ Analytical preview only'};
    const c=state.ui.telegram_bot;
    if(typeof c.footer==='string'&&c.footer.includes('BackstageTalks Data Engine'))c.footer=c.footer.replace(/\n?🧠 by BackstageTalks Data Engine/g,'').trim()||'ℹ️ Analytical preview only';
    c.sections=c.sections||{top:true,value:true,aces:true};
    c.schedule=c.schedule||{enabled:false,time:'08:15',weekdays:[0,1,2,3,4,5,6]};
    return c;
  }
  function renderAdminTelegramBot(){
    const c=tgBotConfig(),s=c.schedule;
    const check=(name,value,text)=>`<label class="tg-bot-toggle"><input type="checkbox" data-tg-bot-field="${name}" ${value?'checked':''}><span>${text}</span></label>`;
    const days=['Po','Ut','St','Št','Pi','So','Ne'].map((name,index)=>`<label class="tg-bot-weekday"><input type="checkbox" data-tg-bot-day="${index}" ${(s.weekdays||[]).includes(index)?'checked':''}>${name}</label>`).join('');
    return `<section class="admin-ux-section tg-bot-admin">
      <div class="admin-ux-heading"><div><small>AUTOMATIZÁCIA</small><h2>Telegram · Bot publisher</h2><p>Posielanie potvrdenej dennej ponuky TOP / Value / Aces cez GitHub Secrets TGB a TGCH.</p></div></div>
      <div class="admin-runtime-note"><strong>Stav</strong><span>Nastavenia uložíš tlačidlom Publikovať. GitHub používa existujúci externý hodinový tick. Presné minúty vyžadujú externý 10-minútový dispatch; bez neho môže byť správa oneskorená.</span></div>
      <div class="tg-bot-layout">
        <div class="tg-bot-card"><h3>Čo posielať</h3>
          ${check('enabled',c.enabled===true,'Zapnúť Telegram publisher')}
          ${check('sections.top',c.sections.top===true,'🏆 TOP')}
          ${check('sections.value',c.sections.value===true,'💎 Value')}
          ${check('sections.aces',c.sections.aces===true,'🎯 Aces')}
          ${check('free_top_pick',c.free_top_pick!==false,'🆓 Jeden náhodný tip z TOP (FREE)')}
          <label>Počet tipov na kategóriu <select data-tg-bot-field="max_per_section"><option value="0" ${Number(c.max_per_section)===0?'selected':''}>Celá potvrdená ponuka (ALL)</option>${[3,5,7,10,20,50].map(n=>`<option value="${n}" ${Number(c.max_per_section)===n?'selected':''}>${n} tipov</option>`).join('')}</select></label>
        </div>
        <div class="tg-bot-card"><h3>Kedy posielať</h3>
          ${check('schedule.enabled',s.enabled===true,'Automatické denné odosielanie')}
          <label>Čas (Europe/Bratislava) <input type="time" data-tg-bot-field="schedule.time" value="${escapeHtml(s.time||'08:15')}"></label>
          <span class="tg-bot-caption">Dni odosielania</span><div class="tg-bot-days">${days}</div>
          ${check('include_started',c.include_started===true,'Zahrnúť aj začaté zápasy')}
        </div>
        <div class="tg-bot-card"><h3>Ako posielať</h3>
          <label>Formát správ <select data-tg-bot-field="layout"><option value="combined" ${c.layout!=='separate'?'selected':''}>Spoločná správa</option><option value="separate" ${c.layout==='separate'?'selected':''}>Každá kategória samostatne</option></select></label>
          ${check('show_probability',c.show_probability!==false,'Zobraziť pravdepodobnosť')}
          ${check('show_odds',c.show_odds!==false,'Zobraziť dostupné kurzy')}
          <div class="tg-bot-results-toggle">
            <h3>📊 Denné vyhodnotenie</h3>
            ${check('results_enabled',c.results_enabled===true,'Posielať vyhodnotenie predchádzajúceho betting day')}
            <small>Jeden spoločný denný report za predchádzajúci betting day: WIN / LOSS / VOID / PENDING, úspešnosť %, zisk v units, ROI a rozpad TOP / Value / Aces. Free sa vyhodnotí samostatne. Externý cron okolo 07:00 Europe/Bratislava; neuzavreté zápasy zostanú Pending. ROI len z overených kurzových tipov.</small>
          </div>
          <label>Poznámka v pätičke <textarea rows="2" maxlength="200" data-tg-bot-field="footer">${escapeHtml(c.footer||'ℹ️ Analytical preview only')}</textarea><small>Odkaz „by BlinQ Stat Engine“ sa pridáva automaticky do každej správy.</small></label>
        </div>
      </div>
      <details class="tg-bot-preview"><summary>Náhľad Telegram správy (TOP → Value → Aces)</summary><pre>BlinQ | Tennis Intelligence

📅 31.10.2026

1️⃣ Novak | 12:30 | 72.4% | 1.75
2️⃣ Kovac | 14:00 | 69.1% | 1.88
3️⃣ Sinner | 15:00 | 68.3% | 2.05 | EV +10.2%
4️⃣ Alcaraz | 16:00 | aces 8.2 | confidence 73.0% | —

ℹ️ Analytical preview only
by BlinQ Stat Engine</pre><small>Ilustračné tipy. BlinQ Stat Engine bude v Telegrame klikateľný odkaz na Follow the Data. FREE ide samostatne ako 🆓.</small></details>
      <details class="tg-bot-preview"><summary>Náhľad výsledkového reportu</summary><pre>BlinQ | Tennis Intelligence

📊 Results | 30.10.2026

1️⃣ ✅ Novak | 13:30 | 1.80 | +0.80u
2️⃣ ❌ Sinner | 14:15 | 2.05 | -1.00u
3️⃣ ➖ Kovac | 15:00 | 1.92 | +0.00u
4️⃣ ⏳ Alcaraz | 17:00 | — | Pending

📊 Denný súhrn
TOP · WIN 1 | LOSS 0 | VOID 1 | PENDING 0 | Win 100.0% | +0.80u | ROI +80.0%
VALUE · WIN 0 | LOSS 1 | VOID 0 | PENDING 0 | Win 0.0% | -1.00u | ROI -100.0%
ACES · WIN 0 | LOSS 0 | VOID 0 | PENDING 1 | Win — | +0.00u | ROI —
✅ WIN 1 | ❌ LOSS 1 | ➖ VOID 1 | ⏳ PENDING 1
🎯 Úspešnosť 50.0% | 💰 Zisk -0.20u | 📈 ROI -10.0%

ℹ️ Analytical preview only
by BlinQ Stat Engine</pre><small>Fiktívny náhľad. Pri dlhej ponuke sa riadky rozdelia do viacerých správ; konečný súhrn bude v poslednej správe. WIN % = WIN/(WIN + LOSS). ROI = zisk/počet reálne ocenených rozhodnutých tipov.</small></details>
      <div class="tg-bot-actions"><button class="btn btn-primary" type="button" data-admin-action="tg-bot-queue" ${state.uiStorageAvailable===true?'':'disabled'}>Zaradiť jednorazové odoslanie</button><small>Uloží nastavenia a požiadavku do 90-minútového okna. Doručenie potvrdí až GitHub Actions → BlinQ Telegram offer. Požiadavka sa neodošle dvakrát.</small></div>
    </section>`;
  }

  function renderAdminTelegram(){
    const cfg=state.ui.telegram_groups=state.ui.telegram_groups||{schema:1,enabled:true,eyebrow:'BLINQ COMMUNITY',title:'Telegram skupiny',description:'',groups:[]};
    cfg.groups=Array.isArray(cfg.groups)?cfg.groups:[];
    const optionHtml=current=>membershipHierarchy.map(id=>`<option value="${id}"${id===current?' selected':''}>${escapeHtml(String(state.ui?.plans?.[id]?.label||id).replace(/^BlinQ\s+/i,''))}</option>`).join('');
    const rows=cfg.groups.map((group,index)=>`<article class="admin-tg-card" data-tg-index="${index}"><div class="admin-tg-card-head"><div><small>SKUPINA ${index+1}</small><strong>${escapeHtml(group.title||'Telegram skupina')}</strong></div><button class="btn btn-ghost" type="button" data-admin-action="tg-remove" data-tg-index="${index}">Odstrániť</button></div><div class="admin-tg-grid"><label><span>Názov</span><input data-tg-group-field="title" value="${escapeHtml(group.title||'')}"></label><label><span>Min. level</span><select data-tg-group-field="min_plan">${optionHtml(String(group.min_plan||'rookie'))}</select></label><label><span>Popiska nad názvom <small>(prázdne = skryť)</small></span><input data-tg-group-field="badge" value="${escapeHtml(Object.prototype.hasOwnProperty.call(group,'badge')?group.badge:'')}"></label><label class="admin-tg-wide"><span>Popis</span><input data-tg-group-field="description" value="${escapeHtml(group.description||'')}"></label><label><span>Text tlačidla</span><input data-tg-group-field="cta" value="${escapeHtml(group.cta||'')}"></label><label><span>URL</span><input data-tg-group-field="url" value="${escapeHtml(group.url||'')}" placeholder="https://t.me/..."></label><label class="admin-tg-check"><input data-tg-group-field="enabled" type="checkbox" ${group.enabled!==false?'checked':''}> Zobraziť skupinu</label></div></article>`).join('');
    return `<section class="admin-ux-section"><div class="admin-ux-heading"><div><small>COMMUNITY</small><h2>Telegram skupiny</h2><p>Panel pod predikciami. Zmeny sa publikujú spolu s ostatnou UI konfiguráciou.</p></div><div class="admin-tg-actions"><button class="btn btn-ghost" type="button" data-admin-action="tg-add">+ Pridať skupinu</button></div></div><div class="admin-runtime-note"><strong>Bezpečnostná poznámka</strong><span>Pri súkromnej VIP skupine nevkladaj trvalý tajný invite link. Použi radšej verejný request/contact odkaz alebo bot link.</span></div><div class="admin-form-section admin-tg-panel-settings"><div class="admin-form-section-title"><strong>Panel</strong><span>Defaulty sú v <code>web/config/telegram-groups.json</code>. Admin zmeny sa ukladajú cez existujúce UI storage.</span></div><div class="admin-tg-grid"><label><span>Popiska nad nadpisom <small>(prázdne = skryť)</small></span><input data-tg-field="eyebrow" value="${escapeHtml(Object.prototype.hasOwnProperty.call(cfg,'eyebrow')?cfg.eyebrow:'')}"></label><label><span>Nadpis</span><input data-tg-field="title" value="${escapeHtml(cfg.title||'')}"></label><label class="admin-tg-wide"><span>Popis</span><input data-tg-field="description" value="${escapeHtml(cfg.description||'')}"></label><label class="admin-tg-check"><input data-tg-field="enabled" type="checkbox" ${cfg.enabled!==false?'checked':''}> Zobraziť panel na domovskej stránke</label></div></div><div class="admin-tg-list">${rows||'<div class="admin-note"><strong>Žiadna Telegram skupina</strong><span>Pridaj prvú skupinu tlačidlom hore.</span></div>'}</div></section>`;
  }

  // Admin-only draft preview. Full rolling windows are present only in the
  // authorized admin feed; ordinary accounts receive only four
  // admin-selected KPI scalars, not unrestricted results history.
  function adminKpiWindowMetric(card, period){
    const feed=state.feed||{}, windows=feed.performance_windows||{};
    const window=windows?.[period]||{}, betting=window.betting||{}, overall=betting.overall||{};
    const valueOf=v=>typeof v==='number'&&Number.isFinite(v)?v:null;
    if(feed.test_result_exclusions_active&&['avg_odds','roi','yield_units'].includes(card.metric)){
      // Admin preview must use the same test-filtered Results as the API
      // instead of the now-invalid historical betting summaries.
      const category=card.metric==='avg_odds'?'top_daily':'all';
      const cutoff=period==='all'?null:Date.now()-Number(period)*86400000;
      const rows=(Array.isArray(feed.results)?feed.results:[]).filter(row=>{
        if(cutoff===null)return true;
        const stamp=new Date(row?.scheduled_at||0).getTime();
        return Number.isFinite(stamp)&&stamp>=cutoff;
      });
      const m=localResultMetrics(rows,category);
      const field=card.metric==='avg_odds'?'avgOdds':card.metric==='roi'?'roi':'profit';
      const sample=card.metric==='avg_odds'?m.oddsSample:m.unitSample;
      return {value:sample>0?valueOf(m[field]):null,sample};
    }
    const results={
      results_success:['all','hit'],results_top_success:['top_daily','hit'],
      results_avg_odds:['all','avgOdds'],winner_avg_odds:['winners','avgOdds'],
      results_roi:['all','roi'],
      results_yield_units:['all','profit'],winner_roi:['winners','roi'],
      winner_yield_units:['winners','profit']
    };
    if(results[card.metric]){
      const [category,field]=results[card.metric];
      const cutoff=period==='all'?null:Date.now()-Number(period)*86400000;
      const rows=(Array.isArray(feed.results)?feed.results:[]).filter(row=>{
        if(cutoff===null)return true;
        const stamp=new Date(row?.scheduled_at||0).getTime();
        return Number.isFinite(stamp)&&stamp>=cutoff;
      });
      const m=localResultMetrics(rows,category);
      const sample=['roi','profit'].includes(field)?m.unitSample:field==='avgOdds'?m.oddsSample:m.sample;
      return {value:sample>0?valueOf(m[field]):null,sample};
    }
    if(card.metric==='model_success'){
      const m=window.model||{},n=Number(m.n)||0;
      return {value:n>0?valueOf(m.accuracy):null,sample:n};
    }
    if(card.metric==='avg_odds'){
      const top=betting?.sections?.top_daily||{},n=Number(top.n)||0;
      return {value:n>0?valueOf(top.avg_odds):null,sample:n};
    }
    if(['roi','yield_units'].includes(card.metric)){
      const n=Number(overall.n)||0,stake=valueOf(overall.staked_units)||0;
      const key=card.metric==='roi'?'roi':'profit_units';
      return {value:stake>0?valueOf(overall[key]):null,sample:n};
    }
    return {value:null,sample:0};
  }
  function adminKpiAutoBest(card){
    const periods=[...dashboardKpiPeriodChoices];
    if(card.metric.startsWith('results_'))periods.push('all');
    const candidates=periods.map(period=>({...adminKpiWindowMetric(card,period),period}))
      .filter(item=>item.value!==null&&item.sample>0);
    // Same tie breaks as backend: maximum value, then larger actual sample,
    // then longer available window (ALL comes last).
    candidates.sort((a,b)=>b.value-a.value||b.sample-a.sample||
      (b.period==='all'?9999:Number(b.period))-(a.period==='all'?9999:Number(a.period)));
    return candidates[0]||{value:null,period:null,sample:0};
  }
  // The four AUTO selector entries evaluate *both* independent calculation
  // sources. Time windows are checked per source; only actual populated
  // samples are eligible. Display source/window detail in Admin only.
  const dashboardAutoSources={
    auto_success:['model_success','results_success'],
    auto_avg_odds:['winner_avg_odds','results_avg_odds'],
    auto_roi:['winner_roi','results_roi'],
    auto_yield_units:['winner_yield_units','results_yield_units']
  };
  function adminKpiBestOfBoth(metric){
    const candidates=[];
    for(const source of dashboardAutoSources[metric]||[]){
      const periods=[...dashboardKpiPeriodChoices];
      if(source.startsWith('results_'))periods.push('all');
      for(const period of periods){
        const result=adminKpiWindowMetric({metric:source},period);
        if(result.value!==null&&result.sample>0)
          candidates.push({...result,source,period});
      }
    }
    candidates.sort((a,b)=>b.value-a.value||b.sample-a.sample||
      (b.period==='all'?9999:Number(b.period))-(a.period==='all'?9999:Number(a.period))||
      b.source.localeCompare(a.source));
    return candidates[0]||{value:null,source:null,period:null,sample:0};
  }
  function adminDashboardKpiPreview(card,index){
    const feed=state.feed||{},period=String(card.period||'');
    const valueOf=value=>typeof value==='number'&&Number.isFinite(value)?value:null;
    const published=Array.isArray(feed.dashboard_kpi_cards)?feed.dashboard_kpi_cards[index]:null;
    const samePublication=published?.metric===card.metric&&String(published?.period||'')===period;
    const publishedValue=samePublication?valueOf(published.value):null;
    let result=null,selectedPeriod=null,selectedSource=null,sample=0;
    if(card.metric==='today_picks'){
      if(!feed.entitlements&&!Array.isArray(feed.daily_picks)&&!feed.generated_at)
        return {text:'—',available:false};
      const supplied=Number(feed.entitlements?.daily_pick_count);
      const total=Number.isSafeInteger(supplied)&&supplied>=0?supplied:
        Math.max(dailyHubRows('see_all').length,
          ['daily','prime','value','ace','double_faults','doubles','games','sets']
            .reduce((sum,tab)=>sum+Math.max(0,Number(dailyHubEntitlement(tab)?.total)||0),0));
      return {text:String(total),available:true};
    }
    if(card.metric==='avg_odds'&&period==='today'){
      const odds=dashboardDailyRows().map(row=>Number(row?.odds??row?.betting?.odds))
        .filter(odd=>Number.isFinite(odd)&&odd>1);
      result=odds.length?odds.reduce((sum,odd)=>sum+odd,0)/odds.length:null;
    }else if(period==='auto'){
      const best=dashboardAutoSources[card.metric]
        ?adminKpiBestOfBoth(card.metric):adminKpiAutoBest(card);
      result=best.value;
      selectedPeriod=best.period;
      selectedSource=best.source||null;
      sample=best.sample;
      if(result===null&&samePublication&&publishedValue!==null){
        result=publishedValue;
        selectedPeriod=published.selected_period||null;
        selectedSource=published.selected_source||null;
        sample=published.sample||0;
      }
      if(card.metric==='model_success'&&result===null)
        result=publishedValue??valueOf(feed.dashboard_model_success?.accuracy);
    }else{
      const m=adminKpiWindowMetric(card,period);
      result=m.value??publishedValue;sample=m.sample;
    }
    if(result===null)return {text:'—',available:false};
    const sourceText=selectedSource?
      (selectedSource==='model_success'||selectedSource.startsWith('winner_')?'víťazi':'výsledky'):null;
    const isRoi=['roi','winner_roi','results_roi','auto_roi'].includes(card.metric);
    const effectivePeriod=period==='auto'?selectedPeriod:period;
    const meta=period==='auto'&&selectedPeriod
      ?`Vybrané: ${sourceText?sourceText+' · ':''}${selectedPeriod==='all'?'celé obdobie':selectedPeriod+' dní'} · vzorka ${sample}`
      :isRoi&&effectivePeriod
        ?`Obdobie ROI: ${effectivePeriod==='all'?'celé dostupné obdobie':effectivePeriod+' dní'}`
        :null;
    if(['model_success','results_success','results_top_success','auto_success'].includes(card.metric))
      return {text:pct(result),available:true,meta};
    if(['roi','winner_roi','results_roi','auto_roi'].includes(card.metric))
      return {text:`${(result*100).toFixed(1)}%`,available:true,meta};
    if(['yield_units','winner_yield_units','results_yield_units','auto_yield_units'].includes(card.metric))
      return {text:`${result>0?'+':''}${result.toFixed(2)}u`,available:true,meta};
    return {text:result.toFixed(2),available:true,meta};
  }

  function adminResultsRoiAudit(){
    // Uses the exact same filter, dedupe and ROI function as the visible
    // Results page. This diagnostic never changes the public Results layout.
    const filters=state.resultsFilters||{};
    const m=localResultMetrics(filteredResults(filters),filters.category||'all',filters);
    const signed=value=>`${value>=0?'+':''}${value.toFixed(2)}u`;
    const window=filters.window==='custom'
      ?`${filters.dateFrom||'…'} – ${filters.dateTo||'…'}`
      :filters.window==='today'?'Dnes · betting day 06:00–06:00':filters.window==='all'?'Celé obdobie':`${filters.window||'all'} dní`;
    const selection=[resultCategoryLabel(filters.category||'all'),window,
      filters.tour||'',filters.surface||''].filter(Boolean).join(' · ');
    const roi=m.roi==null?'—':pct(m.roi);
    const odds=m.roiAvgOdds==null?'—':m.roiAvgOdds.toFixed(2);
    const row=(title,value)=>`<div><span>${escapeHtml(title)}</span><strong>${escapeHtml(value)}</strong></div>`;
    return `<section class="admin-roi-audit" data-admin-roi-audit>
      <header><div><small>KONTROLA VÝPOČTU</small><h4>ROI podľa aktuálneho filtra Výsledkov</h4>
        <p>Najprv nastav filter na stránke Výsledky, potom otvor Dashboard setting. Toto je len administrátorská kontrola.</p>
        <small>${escapeHtml(selection)}</small></div></header>
      <div class="admin-roi-audit-grid">
        ${row('Výhry – prehry (všetky tipy)',`${m.wins} – ${m.losses}`)}
        ${row('Úspešnosť všetkých tipov',m.hit==null?'—':pct(m.hit))}
        ${row('Počet 1u vkladov v ROI',String(m.unitSample))}
        ${row('Priemerný kurz ROI vzorky',odds)}
        ${row('Súčet 1u vkladov',`${m.stake.toFixed(2)}u`)}
        ${row('Čistý zisk',signed(m.profit))}
        ${row('ROI = čistý zisk / vklady',roi)}
      </div>
      ${m.ledgerDiscrepancies
        ?`<p class="admin-roi-audit-alert">Pozor: ${m.ledgerDiscrepancies} záznamov má rozdiel medzi uloženým ziskom a očakávaným ziskom z reálneho kurzu. História sa automaticky nemení; treba overiť pôvodné vyhodnotenie.</p>`
        :'<p class="admin-roi-audit-ok">U vybraných reálnych vkladov nebol zistený nesúlad zisku a kurzu.</p>'}
    </section>`;
  }

  function renderAdminDashboardSettings(){
    // Exactly the requested four families x three sources. Today remains
    // available as the existing live card. Legacy IDs are accepted by API
    // for previously published configs but are not offered for new choices.
    const metrics=[
      ['today_picks','Dnešné predikcie'],
      ['model_success','Úspešnosť (víťazi)'],
      ['results_success','Úspešnosť (výsledky)'],
      ['auto_success','Úspešnosť (auto)'],
      ['winner_avg_odds','Priemerný kurz (víťazi)'],
      ['results_avg_odds','Priemerný kurz (výsledky)'],
      ['auto_avg_odds','Priemerný kurz (auto)'],
      ['winner_roi','ROI (víťazi)'],
      ['results_roi','ROI (výsledky)'],
      ['auto_roi','ROI (auto)'],
      ['winner_yield_units','Yield (víťazi)'],
      ['results_yield_units','Yield (výsledky)'],
      ['auto_yield_units','Yield (auto)']
    ];
    const legacyLabel={
      avg_odds:'Aktuálne predvolené nastavenie kurzu (do zmeny)',
      roi:'Doterajšie nastavenie ROI – vyber zdroj',
      yield_units:'Doterajšie nastavenie Yield – vyber zdroj',
      results_top_success:'Doterajšie nastavenie TOP úspešnosti – vyber zdroj'
    };
    // Legacy IDs stay programmatically selectable for old saved configs and
    // regression tests, but they are hidden from the new 12-choice menu.
    const legacyCompatibilityOptions={
      avg_odds:'Priemerný kurz (pôvodný TOP)',
      roi:'ROI – doterajšie nastavenie',
      yield_units:'Yield – doterajšie nastavenie',
      results_top_success:'Úspešnosť TOP – doterajšie nastavenie'
    };
    const periodNames={today:'Dnes – aktuálne',auto:'Automaticky – najvyššia hodnota',all:'Celé dostupné obdobie'};
    const fourthEnabled=state.ui?.dashboard?.fourth_card_enabled!==false;
    const captionSettings=dashboardKpiCaptionSettings();
    const slots=dashboardKpiSettings().map((card,index)=>{
      const legacy=legacyLabel[card.metric];
      const metricOptions=(legacy
        ?`<option value="${escapeHtml(card.metric)}" selected>${escapeHtml(legacy)}</option>`:'')
        +metrics.map(([id,label])=>`<option value="${id}"${card.metric===id?' selected':''}>${escapeHtml(label)}</option>`).join('')
        +Object.entries(legacyCompatibilityOptions)
          .filter(([id])=>id!==card.metric)
          .map(([id,label])=>`<option value="${id}" hidden>${escapeHtml(label)}</option>`).join('');
      const periods=dashboardKpiAllowed[card.metric]||['today'];
      const periodOptions=periods.map(id=>`<option value="${id}"${card.period===id?' selected':''}>${escapeHtml(periodNames[id]||id+' dní')}</option>`).join('');
      const preview=adminDashboardKpiPreview(card,index);
      return `<div class="admin-dashboard-slot${index===3&&!fourthEnabled?' is-hidden-public':''}">
        <strong>Karta ${index+1}${index===3&&!fourthEnabled?' · skrytá na stránke':''}</strong>
        <label><span>Ukazovateľ</span><select data-admin-kpi-index="${index}" data-admin-kpi-field="metric">${metricOptions}</select></label>
        <div class="admin-dashboard-period-field">
          <label><span>Obdobie</span><select data-admin-kpi-index="${index}" data-admin-kpi-field="period" ${periods.length===1?'disabled':''}>${periodOptions}</select></label>
          <label class="admin-kpi-period-toggle"><input type="checkbox" data-admin-kpi-period-index="${index}" ${captionSettings[index]?'checked':''}> Zobraziť obdobie pod kartou</label>
        </div>
        <div class="admin-dashboard-slot-preview" aria-live="polite">
          <span>Náhľad hodnoty</span>
          <strong data-admin-kpi-preview="${index}">${escapeHtml(preview.text)}</strong>
          ${preview.meta?`<small>${escapeHtml(preview.meta)}</small>`:preview.available?'':'<small>Zatiaľ bez údajov</small>'}
        </div>
      </div>`;
    }).join('');
    return `<section class="admin-ux-section admin-dashboard-setting">
      <div class="admin-detail-access-card admin-dashboard-setting-card">
        <header><div><small>DASHBOARD</small><h3>Dashboard setting</h3><p>Nastav obsah štyroch kariet a obdobia výpočtu. Pri každej karte sa samostatne rozhodneš, či zobrazíš aj obdobie pod hodnotou.</p></div></header>
        <div class="admin-dashboard-kpi-switches">
          <label class="admin-inline-check"><input type="checkbox" data-admin-kpi-toggle="fourth_card_enabled" ${fourthEnabled?'checked':''}> Zobraziť štvrtú kartu (PC aj mobil)</label>
        </div>
        <div class="admin-dashboard-slot-list">${slots}</div>
        ${adminResultsRoiAudit()}
        <small class="admin-detail-help">Štyri ukazovatele majú vždy oddelený výpočet pre víťazov dvojhry a všetky publikované Výsledky. Priemerný kurz víťazov zahŕňa skutočné kurzy vyhodnotených tipov na víťaza dvojhry. Automatické položky porovnajú obe tieto metódy v obdobiach 3, 7, 14, 30, 180 a 365 dní (pri Výsledkoch aj celé dostupné obdobie) a vyberú najvyššiu dostupnú hodnotu. V administrátorskom náhľade vidíš zdroj, obdobie a počet záznamov. Aj krátka vzorka môže mať najvyššiu hodnotu. ROI a Yield zahŕňajú iba reálne vyhodnotené vklady bez ACCA; vrátené SKREČ/VOID sú neutrálne. Pôvodné publikované nastavenia zostanú zachované, kým nezvolíš nové a neklikneš na Publikovať. </small>
      </div>
    </section>`;
  }


  function renderAdminUiHistory(){
    const items=Array.isArray(state.adminUiSnapshots)?state.adminUiSnapshots:null;
    const rows=items?.length?items.map(item=>
      '<div style="display:flex;gap:10px;justify-content:space-between;align-items:center;flex-wrap:wrap;margin:9px 0">'+
      '<span><strong>'+escapeHtml(item.previous_updated_at||item.saved_at||'Staršia verzia')+'</strong>'+
      '<small style="display:block">Predchádzajúca publikácia · '+escapeHtml(item.previous_updated_by||'admin')+'</small></span>'+
      '<button class="btn btn-ghost" type="button" data-admin-action="preview-ui-snapshot" data-ui-snapshot-id="'+escapeHtml(item.id)+'">Načítať vzhľad do náhľadu</button></div>'
    ).join(''):(items?'<p>Zatiaľ žiadne historické verzie. Začnú sa ukladať pred ďalším publikovaním.</p>':'<p>Staršie publikované verzie Azure konfigurácie, ak sú dostupné.</p>');
    return '<section class="admin-restore-panel" aria-label="História vzhľadu">'+
      '<div class="admin-restore-head"><strong>Obnova publikovaného vzhľadu</strong>'+
      '<div class="admin-restore-actions"><button class="btn btn-ghost" type="button" data-admin-action="load-ui-snapshots" '+(state.adminUiSnapshotsLoading?'disabled':'')+'>'+
      (state.adminUiSnapshotsLoading?'Načítavam…':'História konfigurácie')+'</button>'+'<button class="btn btn-ghost" type="button" data-admin-action="preview-local-ui-draft">Bannery zo starého konceptu</button>'+
      (state.adminPreRestorePreview?'<button class="btn btn-ghost" type="button" data-admin-action="undo-ui-preview">Vrátiť predchádzajúci náhľad</button>':'')+
      '</div></div><small class="admin-restore-help">Obnova je najprv iba v editore. Živú stránku zmení až samostatné Publikovať. Aktuálne prístupy a nové KPI zostanú zachované.</small>'+
      (state.adminUiSnapshotsError?'<div role="alert">'+escapeHtml(state.adminUiSnapshotsError)+'</div>':'')+
      rows+'</section>';
  }
  async function loadAdminUiHistory(){
    if(state.adminUiSnapshotsLoading)return;
    state.adminUiSnapshotsLoading=true;state.adminUiSnapshotsError='';rerenderAdmin();
    try{
      const result=await BlinqAuth.adminUiSnapshots();
      state.adminUiSnapshots=Array.isArray(result?.snapshots)?result.snapshots:[];
    }catch(error){state.adminUiSnapshotsError=error?.message||'História Azure nie je dostupná.';}
    finally{state.adminUiSnapshotsLoading=false;rerenderAdmin();}
  }

  function applyAdminPresentationSnapshot(saved){
    if(saved?.schema!==2||!saved?.elements||!saved?.hero_banner)throw new Error('Konfigurácia neobsahuje platné bannery.');
    const current=clone(state.ui),next=clone(state.ui);
    next.hero_banner=mergeConfig(next.hero_banner||{},saved.hero_banner);
    Object.entries(saved.elements).forEach(([id,old])=>{
      if(!old||old.kind!=='hero_banner'||next.elements?.[id]?.kind!=='hero_banner')return;
      if(old.content&&typeof old.content==='object')next.elements[id].content=mergeConfig(next.elements[id].content||{},old.content);
      if(old.kind==='hero_banner'&&old.watermark)next.elements[id].watermark=mergeConfig(next.elements[id].watermark||{},old.watermark);
    });
    if(Array.isArray(saved.navigation?.learn)){
      next.navigation=next.navigation||{};next.navigation.learn=clone(saved.navigation.learn);
    }
    const marketing=['label','eyebrow','description','short_description','card_title','cta_label','url','invite_url'];
    Object.entries(saved.plans||{}).forEach(([id,old])=>{
      const target=next.plans?.[id];if(!target||!old)return;
      marketing.forEach(k=>{if(Object.prototype.hasOwnProperty.call(old,k))target[k]=clone(old[k]);});
    });
    if(!state.adminPreRestorePreview)state.adminPreRestorePreview=current;
    state.ui=next;applyV6514AdminCleanup();renderAllUiContent();rerenderAdmin();
  }
  async function previewAdminUiSnapshot(snapshotId){
    if(!snapshotId||!window.confirm('Načítať uložený vzhľad do editora? Živý web ani dnešné oprávnenia sa nezmenia.'))return;
    try{
      const result=await BlinqAuth.adminUiSnapshot(snapshotId);
      applyAdminPresentationSnapshot(result?.config);
      showStatus('Historický vzhľad je v náhľade. Over bannery a odkazy; na zverejnenie slúži samostatné Publikovať.');
    }catch(error){showStatus(error?.message||'Historickú konfiguráciu sa nepodarilo načítať.');}
  }
  function previewLocalAdminUiDraft(){
    try{
      const saved=JSON.parse(localStorage.getItem(draftKey())||'null');
      if(!saved?.elements||!saved?.hero_banner){showStatus('Starší koncept s bannermi nie je v tomto prehliadači uložený.');return;}
      if(!window.confirm('Načítať iba bannery, popisy a odkazy zo staršieho konceptu? Oprávnenia, KPI a dnešné opravy zostanú zachované.'))return;
      applyAdminPresentationSnapshot(saved);
      showStatus('Bannery a marketingový obsah z lokálneho konceptu sú v náhľade. Skontroluj obrázky a odkazy pred publikovaním.');
    }catch(error){showStatus(error?.message||'Lokálny koncept sa nepodarilo načítať.');}
  }


  function renderAdminModelLab(){
    const d=state.adminModelLab, training=state.adminTraining;
    const busy=!!state.adminModelLabBusy||!!state.adminTrainingBusy;
    const safeLink=(url,label)=>/^https:\/\/github\.com\/BackstageTalks\/tbt\/actions\/runs\/[0-9]+$/.test(String(url||''))?
      '<a href="'+escapeHtml(url)+'" rel="noopener noreferrer" target="_blank">'+escapeHtml(label)+'</a>':escapeHtml(label);
    const operation=d?.operation, last=d?.last_operation;
    const trainRun=training?.runs?.[0], trainBusy=!!trainRun&&['queued','in_progress','waiting','pending','requested'].includes(trainRun.status);
    const canBuild=!busy&&d?.can_start===true&&training?.can_start===true&&!trainBusy;
    const canRefreshInputs=canBuild&&/^[0-9a-f]{64}$/.test(String(d?.feed_sha256||''));
    // A missing or stale snapshot must never present an inert primary button.
    // Server-side queue, champion and publication guards remain authoritative.
    const refreshBlockedReason=busy?'Iná operácia alebo načítavanie práve prebieha.':
      !d?'Stav Model Labu nie je načítaný.':
      !training?'Stav tréningovej fronty nie je načítaný.':
      d.can_start!==true?(d.reason||'Model Lab nepovoľuje novú operáciu.'):
      training.can_start!==true?(training.reason||'Tréningová fronta je obsadená.'):
      trainBusy?'Súbežný tréning stále prebieha.':
      !/^[0-9a-f]{64}$/.test(String(d.feed_sha256||''))?'Chýba overený SHA-256 posledného publikovaného feedu.':'';
    const preflight=d?.last_preflight;
    // A previous preflight cannot approve fitting against a different champion.
    const preflightMatchesChampion=/^[0-9a-f]{64}$/.test(String(d?.champion_sha256||''))&&
      preflight?.approval?.expected_champion_sha256===d.champion_sha256;
    const evidenceTime=Date.parse(preflight?.verified_at||'');
    const preflightFresh=preflightMatchesChampion&&preflight?.state==='WORKFLOW_VERIFIED'&&
      preflight?.run?.conclusion==='success'&&preflight?.run?.artifact_verified===true&&
      Number.isSafeInteger(preflight?.run?.preflight_report?.eligible_rows)&&
      preflight.run.preflight_report.eligible_rows>=500000&&
      Number.isFinite(evidenceTime)&&Date.now()-evidenceTime>=0&&
      Date.now()-evidenceTime<=24*60*60*1000;
    // The authoritative trainer independently freezes and verifies inputs again.
    // Preflight alone never authorizes deployment or claims a reusable binary.
    const canTrain=canBuild&&preflightFresh;
    // The simple Admin action always advances one VERIFIED stage at a time.
    // No client-side chaining of training after an unverified or failed preflight.
    const guidedNext=preflightFresh?'train_candidate':'prepare_inputs';
    const guidedEnabled=guidedNext==='train_candidate'?canTrain:canBuild;
    const promoted=d?.last_promotion?.state==='WORKFLOW_VERIFIED'&&
      d.last_promotion.approval?.source_sha256===d?.champion_sha256&&
      d.last_promotion.run?.conclusion==='success';
    const guidedActionText=guidedNext==='prepare_inputs'?(promoted?'1 · Pripraviť dáta pre ďalšieho kandidáta':'1 · Pripraviť dáta'):
      ['failure','timed_out','cancelled'].includes(trainRun?.conclusion)?
      '2 · Zopakovať chránený tréning':'2 · Spustiť tréning kandidáta';
    const guidedReason=guidedEnabled?'Ďalší krok je pripravený. Každú operáciu pred spustením potvrdíš.':
      busy?'Načítava sa alebo odosiela iná operácia.':
      !d?'Čaká sa na stav Model Labu.':
      !training?'Čaká sa na stav tréningovej fronty.':
      d.can_start!==true?(d.reason||'Model Lab je dočasne zablokovaný.'):
      training.can_start!==true?(training.reason||'Tréningová fronta nie je pripravená.'):
      trainBusy?'Tréning práve prebieha.':
      'Po dokončení synchronizácie bude možné pokračovať.';
    // A stored binary + SHA proves identity, NOT an independently evaluated fit.
    // The signed calibration snapshot validates the untouched holdout and
    // remote candidate readback. Match BOTH immutable tag and model digest.
    const offline=state.adminCalibration?.offline_candidate;
    const offlineVerified=offline?.status==='evaluated_not_deployed'&&
      offline?.evaluation_type==='untouched_offline_holdout'&&
      offline?.production_version===state.adminCalibration?.production_version&&
      Number.isSafeInteger(offline?.n)&&offline.n>=200&&
      ['accuracy','log_loss','brier_score','ece_10'].every(key=>
        Number.isFinite(offline?.candidate?.[key])&&Number.isFinite(offline?.champion?.[key]));
    const candidates=(d?.candidates||[]).filter(c=>c.sha256!==d?.active_sha256);
    const verifiedCandidates=offlineVerified?candidates.filter(c=>
      c.tag===offline.candidate_release_tag&&c.sha256===offline.candidate_sha256):[];
    const canActivate=canBuild&&verifiedCandidates.length>0;
    const options=verifiedCandidates.slice(0,30).map(c=>
      '<option value="'+escapeHtml(c.tag)+'">'+escapeHtml(c.tag)+'</option>').join('');
    const releaseCandidates=(d?.candidates||[]).filter(c=>/^blinq-candidate-frozen-[0-9]+-[0-9]+$/.test(c.tag)&&
      /^[0-9a-f]{64}$/.test(c.sha256)&&c.sha256!==d?.champion_sha256);
    // Research-only shadow reuses the existing immutable-release picker,
    // but does NOT mislabel an available binary as quality-approved.
    const researchCandidates=releaseCandidates.filter(c=>c.sha256!==d?.active_sha256);
    const canResearchShadow=canBuild&&researchCandidates.length>0;
    const researchOptions='<option value="">Vyber konkrétny nemenný release a over SHA</option>'+researchCandidates.slice(0,30).map(c=>
      '<option value="'+escapeHtml(c.tag)+'">'+escapeHtml(c.tag)+
      ' · SHA '+escapeHtml(c.sha256.slice(0,12))+'</option>').join('');
    const canPromote=canBuild&&releaseCandidates.length>0;
    const releaseOptions=releaseCandidates.slice(0,30).map(c=>'<option value="'+escapeHtml(c.tag)+'">'+escapeHtml(c.tag)+'</option>').join('');
    const stateLabels={EXPIRED_UNCLAIMED:'Príprava nebola odoslaná · požiadavka vypršala',EXPIRED_UNCLAIMED_CANCELLED:'Neodoslaná požiadavka zrušená',QUEUED:'Čaká na bezpečné spustenie',DISPATCH_UNCONFIRMED:'Spustenie nepotvrdené – nespúšťaj znova',RUNNING:'Prebieha',COMPLETED_PENDING_VERIFICATION:'Dokončené – čaká na kontrolu',WORKFLOW_VERIFIED:'Overené',NO_CHANGE_VERIFIED:'Overené · bez zmeny predikcií',FAILED_NEEDS_REVIEW:'Zlyhanie – vyžaduje kontrolu',VERIFICATION_FAILED:'Report sa nepodarilo overiť'};
    const fmtRun=record=>record?(' '+safeLink(record.html_url,'GitHub beh #'+record.id)+' · '+escapeHtml(String(record.conclusion||record.status||''))):'';
    const activeText=operation?('<strong>'+escapeHtml(stateLabels[operation.state]||operation.state)+'</strong> · '+escapeHtml(operation.action)+' · '+escapeHtml(operation.id)+fmtRun(operation.run)):'Bez rozpracovanej Model Factory operácie.';
    const lastText=last?('<strong>'+escapeHtml(stateLabels[last.state]||last.state)+'</strong> · '+escapeHtml(last.action||'')+fmtRun(last.run)):'Zatiaľ bez ukončenej operácie.';
    const trainingText=trainRun?(safeLink(trainRun.html_url,'Tréning #'+trainRun.id)+' · '+escapeHtml(String(trainRun.conclusion||trainRun.status||''))):'Bez dostupného tréningového behu.';
    const trainingStep=trainBusy&&Array.isArray(training?.active_steps)?
      training.active_steps.filter(step=>typeof step==='string').slice(0,2).join(' · '):'';
    const evidenceText=verifiedCandidates.length?
      'Nezávislý offline holdout overený · '+escapeHtml(String(offline.n))+' zápasov · model SHA sa zhoduje s release.':
      'Aktivácia zostáva zablokovaná, kým sa nezobrazí overený offline report s rovnakým release tagom a SHA.';
    const failed=operation&&last&&last.id===operation.id&&['FAILED_NEEDS_REVIEW','VERIFICATION_FAILED'].includes(last.state);
    const unsafeFailure=failed&&!['prepare_inputs','refresh_tests','audit_shadow'].includes(operation.action);
    const hint=state.adminTrainingMessage||state.adminModelLabMessage||
      (d?.can_start===false?d.reason:training?.reason)||d?.reason||'Načítavam aktuálny stav…';
    const latestCandidate=training?.candidates?.find(c=>c.complete===true)?.tag||'Zatiaľ bez dokončeného modelu';
    const productionVersion=String(state.adminCalibration?.production_version||'');
    const productionName=/^v7\.2\.1(?:-|$)/.test(productionVersion)?'BlinQ 7.2.1':productionVersion||'Čaká sa na overenie verzie';
    const productionDigest=/^[0-9a-f]{64}$/.test(String(d?.champion_sha256||''))
      ?String(d.champion_sha256):'';
    const calibrationStale=state.adminCalibration?.stale===true;
    const productionSummary='<div class="admin-model-production" role="status">'+
      '<div><small>PRODUKČNÝ CHAMPION · MODEL LAB</small><strong>'+escapeHtml(productionName)+'</strong>'+
      (productionVersion?'<span>Nemenné ID: '+escapeHtml(productionVersion)+'</span>':'<span>Overenie modelu čaká na synchronizáciu.</span>')+
      (productionDigest?'<span>Produkčný SHA-256: <code>'+escapeHtml(productionDigest)+'</code></span>':'')+'</div>'+
      '<div class="admin-model-production-side"><strong>'+escapeHtml(calibrationStale?'Údaje vyžadujú obnovenie':productionVersion?'Produkčná verzia načítaná':'Verzia sa načítava')+'</strong>'+
      '<span>Model Lab a kalibrácia používajú oddelené overované snapshoty.</span>'+
      (state.adminCalibration?.shadow_pair_state==='awaiting_new_pair'?'<span>Staré shadow výsledky zostávajú iba v histórii.</span>':'')+'</div></div>';
    const stepLabels=[
      ['Observe global CDB writer idle','Čakanie na voľné dáta'],
      ['Freeze ALL current source inputs','Zmrazenie dát a overenie obnovy zálohy'],
      ['Audit frozen training history','Kontrola identít a úniku budúcich informácií'],
      ['Fit separate candidate','Tréning kandidáta'],
      ['Independently persist champion-versus-candidate','Nezávislé porovnanie a uloženie modelu'],
      ['Apply extra offline gates','Kontrola kvality a shadow aktivácia']
    ];
    const readableStep=name=>stepLabels.find(([prefix])=>String(name).startsWith(prefix))?.[1]||String(name);
    const failedSteps=(training?.failed_steps||[]).map(readableStep);
    const timeline=(training?.steps||[]).length?'<ol class="model-factory-progress">'+stepLabels.map(([prefix,label])=>{
      const step=training.steps.find(s=>s.name.startsWith(prefix));
      const result=step?.conclusion==='success'?'Overené':step?.conclusion==='skipped'?'Preskočené':
        ['failure','timed_out','cancelled'].includes(step?.conclusion)?'Zastavené':
        step?.status==='in_progress'?'Prebieha':'Čaká';
      return '<li><span>'+escapeHtml(label)+'</span><strong>'+result+'</strong></li>';
    }).join('')+'</ol>':'';
    const shadowReasons={top_market_validation_required:'Chýba nezávislé overenie na predzápasových kurzoch.',
      insufficient_accuracy_gain_for_automatic_shadow:'Nárast úspešnosti neprekročil požadované 2 percentuálne body.',
      wta_segment_regression:'Výsledok WTA nesplnil podmienky kvality.',
      atp_segment_regression:'Výsledok ATP nesplnil podmienky kvality.',
      holdout_not_independently_eligible:'Testovacie obdobie nie je nezávislé.',
      unverified_champion_restore:'Obnova produkčného modelu nie je overená.',
      holdout_n_below_200:'Chýba dostatočný nezávislý offline holdout.',
      missing_holdout_fingerprint:'Nie je doložený nezávislý offline testovací súbor.'};
    const outcome=training?.shadow_outcome;
    const outcomeText=outcome?.state==='SHADOW_BLOCKED'?'<p role="status"><strong>Model uložený, shadow neaktivovaný.</strong></p><ul>'+outcome.reasons.map(r=>'<li>'+escapeHtml(shadowReasons[r]||r)+'</li>').join('')+'</ul>':
      outcome?.state==='SHADOW_ACTIVE'?'<p role="status"><strong>Shadow aktivácia tohto tréningu bola overená.</strong> '+escapeHtml(outcome.candidate_tag)+'</p>':
      training?.outcome_warning?'<p role="status">'+escapeHtml(training.outcome_warning)+'</p>':'';
    const stamp=training?.observed_at?new Date(training.observed_at).toLocaleString('sk-SK'): 'zatiaľ neoverené';
    const gate=state.adminCalibration?.shadow?.gate||{};
    const missingShadow=[['minimum_matches_met','Aspoň 200 vyhodnotených shadow zápasov'],['minimum_days_met','Aspoň 3 samostatné dni'],
      ['accuracy_not_worse','Úspešnosť nie horšia'],['log_loss_better','Lepší log loss'],['brier_better','Lepší Brier score'],['ece_not_worse','Kalibrácia ECE nie horšia']]
      .filter(([key])=>gate[key]!==true).map(([,label])=>'<li>'+label+'</li>').join('');
    const preflightText=preflightFresh?
      '<strong>Audit dát overený.</strong> '+safeLink(preflight.run?.html_url,'Report ATP/WTA · beh #'+preflight.run?.id)+
      ' · Finálne zmrazenie a zálohovanie vstupov prebehne v tréningu.':
      (promoted&&!preflightMatchesChampion?
        'Champion bol vymenený a overený. Pred ďalším tréningom priprav nový audit dát pre jeho SHA.':
        'Zatiaľ chýba čerstvý overený report ATP/WTA. Najprv spusti prípravu dát.');
    const tourSummary=tour=>{
      const item=preflight?.run?.preflight_report?.tours?.[tour];
      if(!preflightFresh||!item)return '';
      const n=value=>Number.isSafeInteger(value)&&value>=0?value.toLocaleString('sk-SK'):'—';
      const c=item.coverage_counts||{};
      return '<p><strong>'+tour.toUpperCase()+': '+n(item.eligible_matches)+' zápasov</strong> · rebríčky '+n(c.rank_pair)+
        ' · podanie '+n(c.serve)+' · return '+n(c.return)+' · break pointy '+n(c.break_points)+'</p>';
    };
    const shadowNow=state.adminCalibration?.candidate_active===true;
    const shadowText=shadowNow?
      'Podľa posledného uloženého reportu je shadow kandidát aktívny; výsledky sa overujú samostatne. Produkcia sa nemení.':
      'Po úspešnom tréningu, offline porovnaní a kontrolách sa kandidát automaticky aktivuje iba v shadow režime.';
    const guidedFeedback=state.adminTrainingMessage||state.adminModelLabMessage||guidedReason;
    const guidedTrainingState=trainBusy?'Prebieha':trainRun?.conclusion==='success'?'Workflow dokončený · vyhodnoť kvalitu':
      ['failure','timed_out','cancelled'].includes(trainRun?.conclusion)?'Zastavený · skontroluj príčinu':'Čaká na spustenie';
    const guidedShadowState=outcome?.state==='SHADOW_ACTIVE'?'Shadow overený':
      outcome?.state==='SHADOW_BLOCKED'?'Kandidát uložený · shadow zablokovaný':'Vyhodnotenie po tréningu';
    const guidedCard='<article class="admin-calibration-panel model-factory-guided" aria-label="Jednoduché spustenie tréningu">'+
      '<div class="model-factory-guided-heading"><div><small>JEDNODUCHÉ OVLÁDANIE</small><h3>Nový kandidát bez GitHub príkazov</h3>'+
      '<p>Najprv skontroluj dáta, potom natrénuj kandidáta. Bezpečné kontroly a porovnanie vykoná existujúci workflow. Produkčný champion sa nemení.</p></div>'+
      '<button type="button" class="btn btn-ghost" data-admin-action="calibration-refresh" '+(busy?'disabled':'')+'>Obnoviť stav</button></div>'+
      '<ol class="model-factory-guided-stages"><li><strong>1 · Dáta</strong><span>'+
        escapeHtml(preflightFresh?'Overené · platné 24 h':operation?.action==='prepare_inputs'?'Príprava sa spracúva':'Vyžaduje nový audit')+
      '</span></li><li><strong>2 · Tréning</strong><span>'+escapeHtml(guidedTrainingState)+
      '</span></li><li><strong>3 · Výsledok</strong><span>'+escapeHtml(guidedShadowState)+'</span></li></ol>'+
      '<div class="model-factory-guided-action">'+renderAdminTrainingProfile(busy)+
      '<button type="button" class="btn btn-primary" data-admin-action="model-factory-next" data-factory-next="'+guidedNext+'" '+
        (guidedEnabled?'':'disabled')+'>'+escapeHtml(guidedActionText)+'</button></div>'+
      '<p class="model-factory-guided-reason" role="status">'+escapeHtml(guidedFeedback)+'</p>'+
      (promoted?'<p role="status"><strong>Posledná výmena championa overená.</strong> Nový kandidát vyžaduje vlastný audit dát a nový chránený tréning; nič sa nespúšťa automaticky.</p>':'')+
      '<p><strong>Aktuálny tréning:</strong> '+trainingText+'</p>'+
      (trainingStep?'<p role="status"><strong>Práve prebieha:</strong> '+escapeHtml(readableStep(training.active_steps[0]))+'</p>':'')+
      (failedSteps.length?'<p role="alert"><strong>Zastavené:</strong> '+escapeHtml(failedSteps.join(' · '))+'</p>':'')+
      outcomeText+
      '<p class="model-factory-guided-foot">Po príprave dát sa hlavné tlačidlo zmení na spustenie tréningu. Worker požiadavku preberie spravidla do 30 minút; kartu môžeš zavrieť. Nový model sa sám nenasadí do produkcie.</p></article>';
    // Evidence is tied to the immutable candidate digest, not a selectable label.
    // This is decision support; release workflow retains the authoritative gates.
    const qualityComparable=offlineVerified&&releaseCandidates.some(c=>
      c.tag===offline.candidate_release_tag&&c.sha256===offline.candidate_sha256);
    const qualityRows=qualityComparable?[
      ['Accuracy','accuracy',true],['Brier','brier_score',false],
      ['Log-loss','log_loss',false],['ECE','ece_10',false]
    ].map(([name,key,higher])=>{
      const baseline=offline.champion[key],candidate=offline.candidate[key];
      const delta=candidate-baseline;
      const better=higher?delta>0:delta<0;
      return '<tr><th scope="row">'+name+'</th><td>'+baseline.toFixed(4)+
        '</td><td>'+candidate.toFixed(4)+'</td><td>'+
        (delta>0?'+':'')+delta.toFixed(4)+' · '+(delta===0?'Bez zmeny':better?'Lepšie':'Horšie')+
        '</td></tr>';
    }).join(''):'';
    const qualitySummary=qualityComparable?
      '<div role="status"><strong>Offline porovnanie, nie povolenie nasadenia</strong>'+
      '<p>Overený kandidát: '+escapeHtml(offline.candidate_release_tag)+
      ' · '+escapeHtml(String(offline.n))+' zápasov · SHA '+escapeHtml(offline.candidate_sha256)+'</p>'+
      '<table><thead><tr><th>Metrika</th><th>Champion</th><th>Kandidát</th><th>Rozdiel</th></tr></thead><tbody>'+
      qualityRows+'</tbody></table></div>':
      '<p role="status">Pre vybraného kandidáta zatiaľ nie je dostupné nezávislé offline porovnanie s overenou identitou tagu a SHA. Nasadenie vyžaduje ďalšie dôkazy.</p>';
    const prospectiveReady=missingShadow.length===0;
    const prospectiveSummary='<p role="status"><strong>Prospektívne shadow brány: '+
      (prospectiveReady?'Podľa načítaného reportu splnené':'Nesplnené alebo neoverené')+
      '</strong></p>'+(missingShadow.length?'<ul>'+missingShadow+'</ul>':'')+
      '<p>Výsledky z Admin snapshotu nenahrádzajú podpísaný same-event ledger a nezávislý produkčný read-back.</p>';
    const researchShadowCard='<article class="admin-calibration-panel model-factory-research-shadow" aria-label="Spustiť výskumný shadow">'+
      '<small>VÝSKUM · KANDIDÁT</small><h3>Výskumný shadow · bez produkčného nasadenia</h3>'+
      '<p>Vyber uložený nemenný model. Aktivácia meria budúce zápasy, <strong>nepotvrdzuje kvalitu kandidáta</strong> a nemení championa ani TOP tipy. Pre existujúci 7.2.2 nepotrebuje nový tréning.</p>'+
      '<label>Nemenný kandidát <select id="admin-model-lab-research-candidate" '+(canResearchShadow?'':'disabled')+'>'+researchOptions+'</select></label>'+
      '<button type="button" class="btn btn-ghost" data-admin-action="model-lab-research-shadow" '+(canResearchShadow?'':'disabled')+'>Spustiť výskumný shadow (prospective only)</button>'+
      '<p role="status">'+escapeHtml(canResearchShadow?
        'Po potvrdení sa uloží jednorazová požiadavka. Worker znovu overí SHA kandidáta, aktuálny shadow, zálohu a produkciu.':
        (d?.reason||'Aktivácia čaká na voľnú frontu a overené nemenné vydanie modelu.'))+'</p></article>';
    const championCard='<article class="admin-calibration-panel model-factory-champion" aria-label="Ručný výber championa">'+
      '<small>SAMOSTATNÉ SCHVÁLENIE</small><h3>Vybrať nového championa</h3>'+
      '<p>Najprv porovnaj kvalitu a prospektívne výsledky. Toto je <strong>výslovná výnimka kalibrácie</strong>, nie automatické GO. Bez kvalitných dôkazov kandidáta nenasadzuj.</p>'+
      '<label>Uložený kandidát <select id="admin-production-candidate" '+(canPromote?'':'disabled')+'>'+releaseOptions+'</select></label>'+qualitySummary+prospectiveSummary+
      '<button type="button" class="btn btn-primary" data-admin-action="model-factory-promote" '+(canPromote?'':'disabled')+'>Nasadiť s výnimkou kalibrácie</button>'+
      '<p role="status">Zadáš dôvod a presné potvrdenie RELEASE. Chránený workflow pred výmenou overí identitu modelu, rollback a globálny lock. Následne sa nezávisle kontroluje SHA championa.</p>'+
      '<p><strong>Posledný uložený model:</strong> '+escapeHtml(latestCandidate)+'</p></article>';
    return '<section class="admin-ux-section admin-model-lab" aria-label="BlinQ Model Factory">'+
      '<div class="admin-ux-heading"><div><small>MODEL FACTORY · 3 FÁZY</small><h2>Od dát po produkčný model</h2>'+
      '<p>Jeden postup: príprava dát → tréning a shadow → schválené produkčné nasadenie. Champion zostáva nedotknutý až do samostatne schváleného prepnutia.</p></div>'+
      '<button type="button" class="btn btn-ghost" data-admin-action="calibration-refresh" '+(busy?'disabled':'')+'>Obnoviť celý stav</button></div>'+
      productionSummary+guidedCard+researchShadowCard+championCard+
      '<details class="admin-model-factory-controls"'+(state.adminModelFactoryControlsOpen===true?' open':'')+'><summary>Podrobnosti, história a pokročilé ovládanie</summary>'+
      '<article class="admin-calibration-panel admin-model-input-refresh" aria-label="Obnova vstupov championa">'+
      '<small>CHAMPION · BEZ TRÉNINGU</small><h3>Aktualizácia nových dát</h3>'+
      '<p>Champion automaticky prepočítava formu, Elo, H2H a dostupné serve/return vstupy z novej CDB pri každom bežnom refreshe predikcií. Váhy a verzia modelu sa nemenia.</p>'+
      '<p><strong>Posledná publikovaná ponuka:</strong> '+escapeHtml(d?.feed_updated_at?fmtStamp(d.feed_updated_at):'neoverené')+'</p>'+
      '<button type="button" class="btn btn-primary" data-admin-action="model-lab-start" data-model-lab-operation="refresh_champion_inputs" '+(busy?'disabled':'')+'>Obnoviť vstupy a prepočítať ponuku</button>'+
      '<p class="admin-model-refresh-status" role="status">'+escapeHtml(canRefreshInputs?'Pripravené na bezpečný prepočet.':refreshBlockedReason+' Kliknutím znovu overíš stav; bez overenia sa prepočet nespustí.')+'</p>'+
      '<p>Manuálny refresh načíta aktuálnu CDB, znovu vypočíta predikcie a použije existujúci spoločný API rozpočet. Nevykoná tréning, import do CDB ani prepnutie modelu. Publikované tipy a história zostávajú chránené.</p></article>'+
      '<p role="status">'+escapeHtml(hint)+'</p>'+
      '<p class="model-factory-sync">Stav sa obnovuje každých 30 sekúnd počas otvorenia tejto karty. Posledná synchronizácia workerom: '+escapeHtml(stamp)+'. Požiadavku prevezme existujúci worker, bežne do 30 minút; kartu môžeš zavrieť.</p>'+
      '<div class="admin-calibration-grid model-factory-three-steps">'+
      '<article class="admin-calibration-panel"><small>FÁZA 1 · READ-ONLY</small><h3>1 · Pripraviť dáta</h3>'+
      '<p>Audit aktuálnej kanonickej CDB: ATP/WTA zápasy, historické obdobie, identity, chýbajúce rebríčky, serve/return a break points. Bez importu, API požiadaviek či kopírovania tréningových záloh.</p>'+
      '<button type="button" class="btn btn-primary" data-admin-action="model-lab-start" data-model-lab-operation="prepare_inputs" '+(canBuild?'':'disabled')+'>Pripraviť a skontrolovať dáta</button>'+
      '<p role="status">'+preflightText+'</p>'+tourSummary('atp')+tourSummary('wta')+'</article>'+
      '<article class="admin-calibration-panel"><small>FÁZA 2 · KANDIDÁT / SHADOW</small><h3>2 · Natrénovať a aktivovať kandidáta</h3>'+
      '<p>Chránený tréning zmrazí overené vstupy, otestuje modely ATP/WTA proti championovi a uloží kandidáta. Shadow sa aktivuje automaticky len pri splnení ďalších offline kvalitatívnych brán.</p>'+
      '<p><strong>Nový tréning 7.2.1 / 7.2.2: zápasy od 1. 1. 2024 (UTC).</strong> Staršia história slúži na výpočet predzápasových vstupov. Dni z obdobia 2024+ sa chronologicky rozdelia: 70 % učenie, 15 % kalibrácia a 15 % test. Skutočné obdobia a počty uvádza report tréningu; už použité testovacie zápasy nie sú novým nezávislým overením. Toto nastavenie nemení už aktívny model.</p>'+
      '<p>Profil presnosti používa existujúcu tréningovú implementáciu. Lepší výsledok musí potvrdiť nezávislý report; produkcia sa nemení.</p>'+
      '<button type="button" class="btn btn-primary" data-admin-action="training-start" '+(canTrain?'':'disabled')+'>'+(['failure','timed_out','cancelled'].includes(trainRun?.conclusion)?'Zopakovať tréning a kontroly':'Natrénovať a spustiť shadow')+'</button>'+
      (!canTrain?'<p role="status">'+escapeHtml(!preflightFresh?'Najprv dokonči prípravu dát v kroku 1.':d?.can_start===false?d.reason:training?.reason||'Čaká sa na overený stav.')+'</p>':'')+
      '<p><strong>Tréning:</strong> '+trainingText+'</p>'+
      (trainingStep?'<p role="status"><strong>Aktuálna fáza:</strong> '+escapeHtml(readableStep(training.active_steps[0]))+'</p>':'')+
      (failedSteps.length?'<p role="alert"><strong>Tréning sa zastavil:</strong> '+escapeHtml(failedSteps.join(' · '))+'. Po uvoľnení dátového zámku a overení prípravy môžeš spustiť nový pokus. Nedokončený beh sa nevydáva za uložený model.</p>':'')+
      timeline+outcomeText+
      '<p role="status">'+escapeHtml(shadowText)+'</p>'+
      '</article>'+
      '<article class="admin-calibration-panel"><small>FÁZA 3 · SCHVÁLENIE</small><h3>3 · Nasadiť do produkcie</h3>'+
      '<p>Manuálny release je možný aj bez splnenej kalibrácie a shadow podmienok. Ide o vedomú výnimku, nie potvrdenie kvality. Overenie modelu, aktuálneho championa a existujúcej zálohy na návrat zostáva povinné.</p>'+
      '<p>Výber championa a potvrdzovacie tlačidlo sú nad pokročilými operáciami, aby zostali vždy viditeľné.</p>'+
      '<p role="status">Pred odoslaním potvrdíš presný model a dôvod. Worker overí obnovu championa a výsledný zápis; pri chybe obnoví pôvodný model. Nové predikcie použijú model pri najbližšom výpočte, staré sa neprepisujú.</p>'+
      '<p><strong>Shadow podmienky na posúdenie:</strong></p>'+(missingShadow?'<ul>'+missingShadow+'</ul>':'<p>Základné shadow metriky splnené. Nasadenie ešte vyžaduje kontrolu TOP/VALUE, rollbacku a samostatné schválenie.</p>')+
      '<button type="button" class="btn btn-ghost" data-admin-action="model-lab-start" data-model-lab-operation="audit_shadow" '+(canBuild?'':'disabled')+'>Vyhodnotiť shadow výsledky</button>'+
      '<p><strong>Posledný uložený model:</strong> '+escapeHtml(latestCandidate)+'</p></article></div>'+
      '</details>'+
      '<div class="admin-calibration-bottom"><div><strong>Rozpracovaná operácia</strong><span>'+activeText+'</span></div><div><strong>Posledná kontrola</strong><span>'+lastText+'</span></div></div>'+
      (last?.note?'<p role="status">'+escapeHtml(last.note)+'</p>':'')+
      (operation?.state==='EXPIRED_UNCLAIMED'?'<p role="status">Požiadavku worker neprevzal v platnom čase. Zruš ju a zopakuj prípravu dát.</p><button type="button" class="btn btn-ghost" data-admin-action="model-lab-acknowledge" '+(busy?'disabled':'')+'>Zrušiť neodoslanú požiadavku</button>':'')+
      (failed&&!unsafeFailure?'<button type="button" class="btn btn-ghost" data-admin-action="model-lab-acknowledge" '+(busy?'disabled':'')+'>Potvrdiť zlyhanie read-only auditu</button>':'')+
      (unsafeFailure?'<p role="alert">Zápis sa mohol vykonať čiastočne. Pred ďalším krokom je nutná nezávislá ručná kontrola CDB/release.</p>':'')+
      '<details class="admin-model-factory-advanced"><summary>Pokročilé operácie a história</summary>'+
      '<p>Ručná shadow aktivácia slúži len ako kontrolovaná záložná cesta pre už overený nemenný model.</p>'+
      '<p role="status">'+evidenceText+'</p>'+
      '<label>Overený kandidát <select id="admin-model-lab-candidate" '+(canActivate?'':'disabled')+'>'+options+'</select></label>'+
      '<button type="button" class="btn btn-ghost" data-admin-action="model-lab-start" data-model-lab-operation="activate_shadow" '+(canActivate?'':'disabled')+'>Aktivovať iba shadow (manuálne)</button>'+
      '<p>Voliteľný Drive import a read-only audit sú oddelené úkony; nie sú podmienkou na nový tréning z aktuálnej CDB.</p>'+
      '<button type="button" class="btn btn-ghost" data-admin-action="model-lab-start" data-model-lab-operation="import_drive" '+(canBuild?'':'disabled')+'>Importovať 100 Drive súborov</button> '+
      '<button type="button" class="btn btn-ghost" data-admin-action="model-lab-start" data-model-lab-operation="refresh_tests" '+(canBuild?'':'disabled')+'>Synchronizovať výsledky</button>'+
      '<p>Úplný priebeh tréningu a uložené kandidáty možno overiť v GitHub Actions a súkromnom dátovom repozitári. Produkcia sa pri tréningu ani pri shadow aktivácii nepovyšuje.</p>'+
      '</details></section>';
  }
  function confirmAdminModelOperation(message, sourceTag=''){
    if(document.getElementById('adminModelConfirmDialog'))return Promise.resolve(null);
    return new Promise(resolve=>{
      const dialog=document.createElement('dialog');
      dialog.id='adminModelConfirmDialog';dialog.className='admin-model-confirm';
      dialog.setAttribute('aria-labelledby','adminModelConfirmTitle');
      dialog.innerHTML='<form><h2 id="adminModelConfirmTitle">'+(sourceTag?'Potvrdiť produkčný release':'Potvrdiť operáciu')+'</h2>'+
        '<p>'+escapeHtml(message)+'</p>'+(sourceTag?
        '<p><strong>'+escapeHtml(sourceTag)+'</strong></p><label>Dôvod výnimky kalibrácie<textarea name="reason" required minlength="10" maxlength="500" rows="3"></textarea></label>'+
        '<label>Napíš RELEASE '+escapeHtml(sourceTag)+'<input name="confirmation" required autocomplete="off" /></label>':'')+
        '<p class="admin-model-confirm-error" role="alert"></p><div class="admin-model-confirm-actions"><button type="button" class="btn btn-ghost" data-cancel>Zrušiť</button><button type="submit" class="btn btn-primary">'+
        (sourceTag?'Potvrdiť produkčný release':'Potvrdiť a pokračovať')+'</button></div></form>';
      const finish=value=>{dialog.close();dialog.remove();resolve(value);};
      dialog.addEventListener('cancel',event=>{event.preventDefault();finish(null);});
      dialog.querySelector('[data-cancel]').addEventListener('click',()=>finish(null));
      dialog.querySelector('form').addEventListener('submit',event=>{
        event.preventDefault();
        const reason=dialog.querySelector('[name="reason"]')?.value.trim()||'';
        const confirmation=dialog.querySelector('[name="confirmation"]')?.value||'';
        if(sourceTag&&(reason.length<10||reason.length>500||confirmation!=='RELEASE '+sourceTag)){
          dialog.querySelector('[role="alert"]').textContent='Zadaj dôvod (10–500 znakov) a presné potvrdenie RELEASE s názvom modelu.';return;
        }
        finish({reason,confirmation});
      });
      document.body.appendChild(dialog);dialog.showModal();
    });
  }
  async function loadAdminModelLab(startOperation='', acknowledge=false, releasePayload=null){
    if(state.adminModelLabBusy)return;
    state.adminFactoryRevision=(state.adminFactoryRevision||0)+1;
    const generation=feedGeneration;
    const tag=document.getElementById(releasePayload?.prospective_only===true?
      'admin-model-lab-research-candidate':'admin-model-lab-candidate')?.value||'';
    state.adminModelLabBusy=true;state.adminModelLabMessage=startOperation?'Odosielam požiadavku a overujem bezpečnostné podmienky…':'Načítavam aktuálny stav Model Labu…';rerenderAdmin();
    try{
      let payload;
      if(acknowledge)payload={action:'acknowledge_failed',id:state.adminModelLab?.operation?.id||''};
      else if(startOperation)payload={action:startOperation,...(startOperation==='activate_shadow'?{source_tag:tag}:{}),...(releasePayload||{})};
      const result=await BlinqAuth.adminModelLab(payload);
      if(generation!==feedGeneration)return;
      if(startOperation||acknowledge){
        state.adminModelLabMessage=result.message||result.state||'Požiadavka zaznamenaná.';
        // Read back the persisted operator request before leaving the busy
        // state. loadAdminCalibration() cannot re-enter this loader while busy.
        state.adminModelLab=await BlinqAuth.adminModelLab();
        if(generation!==feedGeneration)return;
        await loadAdminCalibration(true);
      }else state.adminModelLab=result;
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminModelLabMessage=error?.message||'Model Lab nie je dostupný.';
    }finally{
      if(generation===feedGeneration){state.adminModelLabBusy=false;rerenderAdmin();}
    }
  }
  function renderAdminTrainingProfile(disabled=false){
    const promotion=state.adminModelLab?.last_promotion;
    const champion=state.adminModelLab?.champion_sha256;
    const nextUnlocked=promotion?.state==='WORKFLOW_VERIFIED'&&
      promotion.approval?.source_sha256===champion&&
      promotion.run?.conclusion==='success';
    // Preserve P0: never default to 7.2.2 before the operator's verified switch.
    const selected=state.adminTrainingProfile||'top-7.2.1';
    const options=[['top-7.2.1','BlinQ 7.2.1 · aktuálna priorita',false],
      ['accuracy-7.2.2','BlinQ 7.2.2 · až po overenom championovi',!nextUnlocked],
      ['standard','Štandardný model (bez auto-shadow)',false]];
    return '<label>Profil kandidáta <select id="admin-training-profile" '+(disabled?'disabled':'')+'>'+options.map(([value,label,locked])=>
      '<option value="'+value+'" '+(value===selected?'selected':'')+(locked?' disabled':'')+'>'+label+'</option>').join('')+'</select></label>';
  }
  async function loadAdminTraining(start=false, selectedProfile=null){
    if(state.adminTrainingBusy)return;
    state.adminFactoryRevision=(state.adminFactoryRevision||0)+1;
    const generation=feedGeneration;
    const profile=selectedProfile||state.adminTrainingProfile||'top-7.2.1';
    state.adminTrainingBusy=true;state.adminTrainingMessage='';rerenderAdmin();
    try{
      const result=await BlinqAuth.adminModelTraining(start?{profile,auto_shadow:['top-7.2.1','accuracy-7.2.2'].includes(profile)}:undefined);
      if(generation!==feedGeneration)return;
      if(start){
        state.adminTrainingMessage=result.message||'Tréning bol uložený do ochrannej fronty.';
        // Render the server's durable queued request without requiring
        // another manual refresh while this loader is still busy.
        state.adminTraining=await BlinqAuth.adminModelTraining();
        if(generation!==feedGeneration)return;
      }
      else state.adminTraining=result;
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminTraining=null;state.adminTrainingMessage=error?.message||'Stav tréningu nie je dostupný.';
    }finally{
      if(generation===feedGeneration){state.adminTrainingBusy=false;rerenderAdmin();}
    }
  }
  function renderAdminCalibration(){
    const d=state.adminCalibration||{},shadow=d.shadow||{},unseen=d.unseen||{},gate=shadow.gate||{};
    const active=Boolean(d.candidate_active);
    const numberOrDash=value=>Number.isSafeInteger(value)&&value>=0?value.toLocaleString('sk-SK'):'—';
    const percent=value=>typeof value==='number'&&Number.isFinite(value)?(value*100).toFixed(1)+' %':'—';
    const score=(value,kind)=>typeof value!=='number'||!Number.isFinite(value)?'—':
      kind==='accuracy'||kind==='roc_auc'||kind==='ece_10'?percent(value):value.toFixed(4);
    const fmtStamp=value=>{if(!value)return '—';const t=new Date(value);return Number.isFinite(t.getTime())?t.toLocaleString('sk-SK',{dateStyle:'medium',timeStyle:'short'}):'—';};
    const branch=d.research_branch_url||'https://github.com/BackstageTalks/tbt/tree/research/model-calibration';
    const link='<a href="'+escapeHtml(branch)+'" target="_blank" rel="noopener noreferrer">GitHub: kalibračná vetva ↗</a>';
    const head=`<div class="admin-ux-heading"><div><small>MODEL LAB · READ ONLY</small><h2>Kalibrácia modelu</h2><p>Automaticky aktualizovaný stav produkčného modelu a nového kandidáta. Bez zásahu do nasadenia.</p></div><button class="btn btn-ghost" type="button" data-admin-action="calibration-refresh" ${state.adminCalibrationLoading?'disabled':''}>${state.adminCalibrationLoading?'Načítavam…':'↻ Obnoviť údaje'}</button></div>`;
    if(state.adminCalibrationError&&!state.adminCalibrationLoading)return `<section class="admin-ux-section admin-calibration">${head}<div class="admin-runtime-note is-error" role="alert"><strong>Kalibračné údaje ešte nie sú dostupné</strong><span>${escapeHtml(state.adminCalibrationError)}. Dáta sa dopĺňajú zo súkromného GitHub Actions monitora.</span></div><p class="admin-calibration-links">${link}</p></section>`;
    if(!state.adminCalibration)return `<section class="admin-ux-section admin-calibration">${head}<div class="admin-runtime-note"><strong>${state.adminCalibrationLoading?'Načítavam kalibračný snapshot…':'Dáta ešte neboli načítané'}</strong><span>Automatická synchronizácia prebieha nezávisle od predikčného modelu.</span></div><p class="admin-calibration-links">${link}</p></section>`;
    const progress=(title,count,target,remaining,hint)=>{
      const valid=Number.isSafeInteger(count)&&Number.isSafeInteger(target)&&target>0;
      const filled=valid?Math.max(0,Math.min(100,100*count/target)):0;
      return `<article class="admin-calibration-progress"><div class="admin-calibration-progress-head"><strong>${escapeHtml(title)}</strong><span>${numberOrDash(count)} / ${numberOrDash(target)}</span></div><div class="admin-calibration-track" role="progressbar" aria-label="${escapeHtml(title)}" aria-valuenow="${valid?Math.min(count,target):0}" aria-valuemin="0" aria-valuemax="${valid?target:1}"><div style="width:${filled.toFixed(2)}%"></div></div><p>${escapeHtml(hint)} · Chýba <strong>${numberOrDash(remaining)}</strong></p></article>`;
    };
    const card=(label,value,hint)=>`<article class="admin-calibration-card"><small>${escapeHtml(label)}</small><strong>${escapeHtml(value)}</strong><span>${escapeHtml(hint)}</span></article>`;
    const metrics=[['Úspešnosť','accuracy'],['Log loss','log_loss'],['Brier score','brier_score'],['ECE kalibrácia','ece_10'],['ROC AUC','roc_auc']];
    const rows=metrics.map(([label,key])=>{
      const old=shadow.production?.[key],next=shadow.candidate?.[key];
      const delta=typeof next==='number'&&typeof old==='number'?next-old:null;
      const better=delta!==null?(key==='accuracy'||key==='roc_auc'?delta>0:delta<0):false;
      const same=delta===0;
      const deltaText=delta===null?'—':(delta>0?'+':'')+(key==='accuracy'||key==='roc_auc'||key==='ece_10'?(delta*100).toFixed(2)+' pp':delta.toFixed(4));
      return `<tr><th scope="row">${escapeHtml(label)}</th><td>${escapeHtml(score(old,key))}</td><td>${escapeHtml(score(next,key))}</td><td class="${same?'':better?'is-better':'is-worse'}">${escapeHtml(deltaText)}</td></tr>`;
    }).join('');
    const decision=d.last_decision||{};
    const pairDecision=decision.same_pair===true;
    const shadowAwaitingPair=d.shadow_pair_state==='awaiting_new_pair';
    const shadowVersion=String(d.candidate_version||'');
    const shadow722=/^v7\.2\.2(?:-|$)/.test(shadowVersion);
    const pendingShadow=Number.isSafeInteger(shadow.pending)?shadow.pending:0;
    const settledShadow=Number.isSafeInteger(shadow.settled)?shadow.settled:0;
    const capturedShadow=Number.isSafeInteger(shadow.captured)?shadow.captured:0;
    const shadowReportAge=Date.now()-Date.parse(d.shadow_generated_at||'');
    const reportStale=!Number.isFinite(shadowReportAge)||shadowReportAge>8*60*60*1000;
    const anyStale=d.stale===true||reportStale;
    const status=shadowAwaitingPair?'Produkčný model aktivovaný · čaká sa na nový shadow pár':
      decision.status==='rejected'&&pairDecision?'Posledný kandidát zamietnutý':
      gate.ready_for_promotion_review&&active&&!anyStale?'Pripravený na odborné posúdenie':
      active&&anyStale?'Posledný známy stav: shadow testovanie':
      active&&pendingShadow&&!settledShadow?'Shadow aktívny · čaká na výsledky zápasov':
      active?'V shadow testovaní': 'Čakáme na nový kandidátsky model';
    const incomplete=!active||settledShadow<Number(shadow.minimum_for_review||200)||Number(shadow.settled_utc_days||0)<3;
    // Separate untouched holdout is *not* an issued pre-match Shadow cohort.
    // Never replace the historical shadow candidate or its published metrics.
    const offline=d.offline_candidate;
    const offlineRows=offline&&offline.evaluation_type==='untouched_offline_holdout'
      ?metrics.map(([label,key])=>{
          const old=offline.champion?.[key],next=offline.candidate?.[key];
          const delta=typeof next==='number'&&typeof old==='number'?next-old:null;
          const better=delta!==null?(key==='accuracy'||key==='roc_auc'?delta>0:delta<0):false;
          const t=delta===null?'—':(delta>0?'+':'')+(key==='accuracy'||key==='roc_auc'||key==='ece_10'?(delta*100).toFixed(2)+' pp':delta.toFixed(4));
          return `<tr><th scope="row">${escapeHtml(label)}</th><td>${escapeHtml(score(old,key))}</td><td>${escapeHtml(score(next,key))}</td><td class="${delta===0?'':better?'is-better':'is-worse'}">${escapeHtml(t)}</td></tr>`;
        }).join(''):'';
    // Friendly release name is permitted only for the independently verified
    // immutable artifact. A newer/different offline candidate must never
    // inherit the "7.1.1" label or change the active shadow card's name.
    const model711=Boolean(offline
      &&offline.evaluation_type==='untouched_offline_holdout'
      &&String(offline.run_id)==='38608660910'
      &&/^blinq-candidate-frozen-38608660910-[0-9]+$/.test(String(offline.candidate_release_tag||''))
      &&String(offline.candidate_version)==='v201-20261014T183415325901Z'
      &&String(offline.candidate_sha256)==='7ac60b0b671091a7f620cca80a7c558b417e20c9448f577878625447e565c141'
      &&String(offline.production_version||'')===String(d.production_version||''));
    const shadowModel711=model711&&String(d.candidate_version||'')===String(offline.candidate_version||'');
    const shadowCandidateName=shadowModel711?'BlinQ 7.1.1':shadow722?'BlinQ 7.2.2':shadowVersion||'—';
    const newCandidateTitle=model711?'BlinQ 7.1.1':'Nový kandidát na aktuálnej CDB';
    const productionVersion=String(d.production_version||'');
    const productionName=/^v7\.2\.1(?:-|$)/.test(productionVersion)?'BlinQ 7.2.1':productionVersion||'—';
    const productionHint=productionName!==productionVersion?'Nemenné ID: '+productionVersion:'Produkčná verzia';
    const offlinePanel=offline&&offlineRows?`<article class="admin-calibration-panel" aria-label="Nový kandidát na CDB – oddelený offline holdout">
      <h3>${escapeHtml(newCandidateTitle)} · offline holdout</h3>
      <p>Vyhodnotenie rovnakých ${numberOrDash(offline.n)} historických zápasov, ktoré neboli použité v rozhodovacom holdoute. Nie je to Shadow ani živá predikcia. Produkčný model zostáva nezmenený.</p>
      <div class="admin-calibration-grid">
        ${card('Champion',String(offline.production_version||'—'),'Aktuálny produkčný model')}
        ${card('Kandidát po pretrénovaní',model711?'BlinQ 7.1.1':String(offline.candidate_version||'—'),'Iba offline · nenasadený')}
        ${card('Vyhodnotené zápasy',numberOrDash(offline.n),'Rovnaká testovacia vzorka')}
      </div>
      <div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Metrika</th><th>Champion</th><th>Nový kandidát</th><th>Rozdiel</th></tr></thead><tbody>${offlineRows}</tbody></table></div>
      <p class="admin-calibration-foot">Nezávislé hodnotenie: ${escapeHtml(fmtStamp(offline.generated_at_utc))} · nenasadený model. Žiadne automatické povýšenie.</p>
      <details class="admin-calibration-audit"><summary>Technický pôvod a audit modelu</summary>
        <p>Identifikátor modelu: <code>${escapeHtml(String(offline.candidate_version||'—'))}</code></p>
        <p>Nemenný artefakt: <code>${escapeHtml(String(offline.candidate_release_tag||'—'))}</code></p>
        <p>Záloha tréningových vstupov: <code>${escapeHtml(String(offline.backup_tag||'—'))}</code></p>
        <p>GitHub tréning: <code>${escapeHtml(String(offline.run_id||'—'))}</code></p>
      </details>
    </article>`:active?`<article class="admin-calibration-panel admin-calibration-empty"><h3>${escapeHtml(shadowCandidateName)} · offline kvalita zatiaľ neoverená</h3><p>Kandidát ${escapeHtml(shadowVersion)} je v uloženom shadow páre, ale nemá dostupné nezávislé offline holdout porovnanie s aktuálnym championom. Tréning ani zachytené predzápasové snapshoty samy nepreukazujú zlepšenie modelu. Po vyhodnotení zápasov sa zobrazia výhradne skutočné výsledky tohto páru.</p></article>`:`<article class="admin-calibration-panel admin-calibration-empty"><h3>Ďalší model · čaká na vyhodnotenie</h3><p>Aktuálny champion je ${escapeHtml(productionName)}. Nový kandidát sa zobrazí až po nezávislom tréningu a overení holdoutu. Historické shadow porovnanie sa nezapočítava do nového páru.</p></article>`;
    return `<section class="admin-ux-section admin-calibration">${head}
      <div class="admin-calibration-status${anyStale?' is-stale':''}" role="status"><strong>${escapeHtml(status)}</strong><span>${d.stale?'Synchronizácia z GitHubu je staršia než 8 hodín. ':''}${reportStale?'Zdrojový shadow report je starší než 8 hodín alebo nemá čas. ':''}Uložené v Azure: ${escapeHtml(fmtStamp(d.updated_at))} · Shadow report: ${escapeHtml(fmtStamp(d.shadow_generated_at))}. Tlačidlo Obnoviť načíta uložený stav, nie nové výsledky z GitHubu.</span></div>
      ${(d.health_warnings||[]).length?'<p class="admin-calibration-foot" role="alert">Monitoring: '+(d.health_warnings||[]).map(w=>escapeHtml(({shadow_report_stale:'Shadow report je zastaraný',source_report_stale:'Synchronizácia je zastaraná',readiness_audit_stale:'Audit CDB je zastaraný',pending_shadow_requires_review:'Čakajúce shadow zápasy vyžadujú kontrolu'}[w]||w))).join(' · ')+'</p>':''}
      ${shadowAwaitingPair?'<p role="status" class="admin-calibration-foot">Produkčný model bol zmenený. Staré shadow metriky a počty predchádzajúceho páru sa nezapočítavajú do nového championa. Historický pár: '+escapeHtml(String(d.historical_shadow_pair?.production_version||'—'))+' / '+escapeHtml(String(d.historical_shadow_pair?.candidate_version||'—'))+'.</p>':''}
      <div class="admin-calibration-grid">
        ${card('Aktívny champion',productionName,productionHint)}
        ${card('Nový kandidát',shadowCandidateName,active?'Shadow · ID: '+shadowVersion:'Čaká na vytvorenie')}
        ${card('Vyhodnotené v shadow',numberOrDash(shadow.settled),'z '+numberOrDash(shadow.captured)+' zaznamenaných')}
        ${card('Čakajú na výsledok',numberOrDash(shadow.pending),'Predzápasové nemenné snapshoty')}
      </div>
      <div class="admin-calibration-progress-grid">
        ${progress('Shadow – zachytené predzápasové páry',shadow.captured,shadow.target_for_tracking,Number.isSafeInteger(shadow.target_for_tracking)?Math.max(0,shadow.target_for_tracking-capturedShadow):null,'Záznamy pred štartom; čakajúce ešte nie sú vyhodnotené')}
        ${progress('Shadow – minimum vyhodnotených zápasov',shadow.settled,shadow.minimum_for_review,shadow.remaining_to_review,'Výsledky rovnakého páru modelov z aspoň 3 samostatných dní')}
        ${progress('Nové nezávislé zápasy – ďalší tréning',unseen.eligible_rows,unseen.target_for_retrain,unseen.remaining_to_target,'Samostatný CDB audit; nepočíta sa ako shadow vyhodnotenie')}
      </div>
      <div class="admin-calibration-split">
        <article class="admin-calibration-panel"><h3>Nový model vs produkčný</h3>
          <p>Rovnaké zápasy, skutočné výsledky, zmrazené pravdepodobnosti pred štartom. Počet: ${numberOrDash(shadow.settled)} · dni: ${numberOrDash(shadow.settled_utc_days)}</p>
          ${shadowAwaitingPair?'<p class="admin-calibration-empty" role="status">Pre nový produkčný model zatiaľ neexistuje porovnateľná shadow vzorka. Staré metriky sú historické; nové budú dostupné po zachytení a vyhodnotení predzápasových predikcií.</p>':`<div class="admin-table-wrap"><table class="admin-analytics-table"><thead><tr><th>Metrika</th><th>Champion</th><th>Kandidát</th><th>Rozdiel</th></tr></thead><tbody>${rows}</tbody></table></div>`}
          <p class="admin-calibration-foot">${incomplete?'Na vyhodnotenie brány zatiaľ iba '+numberOrDash(settledShadow)+' uzavretých zápasov počas '+numberOrDash(shadow.settled_utc_days)+' dní; '+numberOrDash(pendingShadow)+' predzápasových snapshotov čaká na výsledok.':'Zelený rozdiel je lepší; pri log loss, Brier a ECE je lepšia nižšia hodnota.'} Žiadne automatické povýšenie modelu.</p>
          ${shadow.paired_uncertainty?.log_loss?.lower!=null?'<p class="admin-calibration-foot">Párový rozdiel log loss (7.2.2 − champion), orientačný 95 % interval: '+escapeHtml(Number(shadow.paired_uncertainty.log_loss.lower).toFixed(4))+' až '+escapeHtml(Number(shadow.paired_uncertainty.log_loss.upper).toFixed(4))+'. Interval používa tie isté zápasy; nie je samostatným kritériom povýšenia.</p>':''}
          ${Object.keys(shadow.tour_diagnostics||{}).length?'<p class="admin-calibration-foot">Podskupiny (výhradne skutočné shadow výsledky): '+['ATP','WTA'].filter(t=>shadow.tour_diagnostics?.[t]).map(t=>t+' '+numberOrDash(shadow.tour_diagnostics[t].n)).join(' · ')+'.</p>':''}
        </article>
        <article class="admin-calibration-panel"><h3>Brána kalibrácie</h3><div class="admin-calibration-gates">
          <p class="admin-calibration-foot"><strong>Rozhodovacie podmienky</strong> · iba na odborné posúdenie, bez automatického povýšenia.</p>
          ${[
            ['200 vyhodnotených zápasov',gate.minimum_matches_met,false],
            ['Aspoň 3 samostatné dni',gate.minimum_days_met,false],
            ['Lepší log loss',gate.log_loss_better,true],
            ['Úspešnosť: pokles najviac 1 pp',gate.accuracy_within_tolerance,true],
            ['Brier: zhoršenie najviac 0,003',gate.brier_within_tolerance,true],
          ].map(([label,pass,metric])=>{
            const assessed=metric&&gate.minimum_matches_met===true&&gate.minimum_days_met===true&&settledShadow>0;
            const verdict=pass?'Splnené':assessed?'Nesplnené':metric?'Čaká na vzorku':'Čaká na výsledky';
            return `<div><span>${escapeHtml(label)}</span><strong class="${pass?'is-good':assessed?'is-worse':'is-pending'}" title="${escapeHtml(verdict)}" aria-label="${escapeHtml(verdict)}">${pass?'✓':assessed?'✕':'Čaká'}</strong></div>`;
          }).join('')}
          <p class="admin-calibration-foot"><strong>Doplnkové diagnostiky (nie veto)</strong></p>
          ${[
            ['Úspešnosť bez poklesu',gate.accuracy_not_worse],
            ['Brier skutočne lepší',gate.brier_better],
            ['ECE nie horšia',gate.ece_not_worse],
          ].map(([label,pass])=>{
            const ready=settledShadow>0;
            const verdict=!ready?'Čaká':pass?'Áno':'Nie';
            return `<div><span>${escapeHtml(label)}</span><strong title="${escapeHtml(verdict)}" class="${!ready?'is-pending':pass?'is-good':'is-pending'}">${escapeHtml(verdict)}</strong></div>`;
          }).join('')}
        </div><p class="admin-calibration-foot">Audit nových zápasov: ${escapeHtml(fmtStamp(unseen.readiness_generated_at))}. ${unseen.available?'Cohort nezávislý od už spotrebovaných rozhodnutí.':'Pozor: audit nových zápasov zatiaľ nepatrí aktuálnemu championovi.'}</p></article>
      </div>
      ${offlinePanel}
      <div class="admin-calibration-bottom"><div><strong>Posledné rozhodnutie</strong><span>${escapeHtml(decision.status||'neznáme')} · ${escapeHtml(decision.candidate_version||'—')} · ${escapeHtml(fmtStamp(decision.decided_at))}${pairDecision?' · rovnaký modelový pár':' · historický kandidát'}</span></div><div class="admin-calibration-links">${link} · <a href="https://github.com/BackstageTalks/tbt-data/blob/main/audit/model-promotion-readiness-latest.json" target="_blank" rel="noopener noreferrer">Readiness audit ↗</a> · <a href="https://github.com/BackstageTalks/tbt-data/releases/tag/tbt-model-shadow-v1" target="_blank" rel="noopener noreferrer">Shadow report ↗</a></div></div>
      <p class="admin-calibration-foot">Kandidát sa automaticky identifikuje podľa presnej verzie nového artefaktu. Po schválenom nasadení sa ďalšie hodnotenie začne s novým párom champion/kandidát. História zostáva uložená na GitHube; tlačidlo Obnoviť iba načíta posledný privátny snapshot.</p>
    </section>`;
  }

  function adminTestFilter(){return state.adminTestFilter||(state.adminTestFilter={q:'',category:'all',status:'all',outcome:'all',oddsMin:'',oddsMax:'',from:'',to:''});}

  function adminTestOutcome(value){
    const key=String(value||'').trim().toLowerCase();
    if(['hit','win','won','correct','success','vyhra','výhra'].includes(key))return 'win';
    if(['miss','loss','lost','lose','incorrect','fail','prehra'].includes(key))return 'loss';
    if(['void','push','refund','retired','retirement','skrec','skreč','walkover','cancelled','canceled'].includes(key))return 'void';
    return 'other';
  }
  function adminTestOdds(value){
    if(value==null||String(value).trim()==='')return null;
    const amount=Number(String(value).trim().replace(',','.'));
    return Number.isFinite(amount)&&amount>0?amount:null;
  }
  function adminTestRows(){
    const f=adminTestFilter(),min=adminTestOdds(f.oddsMin),max=adminTestOdds(f.oddsMax);
    if(min!==null&&max!==null&&min>max)return [];
    const term=String(f.q||'').trim().toLowerCase();
    return (state.adminTestData?.items||[]).filter(r=>{
      if(f.status!=='all'&&(f.status==='excluded')!==!!r.excluded)return false;
      if(f.category!=='all'&&r.section!==f.category&&r.market!==f.category)return false;
      if(f.outcome&&f.outcome!=='all'&&adminTestOutcome(r.status)!==f.outcome)return false;
      if(f.from&&String(r.scheduled_at||'').slice(0,10)<f.from)return false;
      if(f.to&&String(r.scheduled_at||'').slice(0,10)>f.to)return false;
      if(min!==null||max!==null){
        const odds=adminTestOdds(r.odds);
        if(odds===null||(min!==null&&odds<min)||(max!==null&&odds>max))return false;
      }
      return !term||[r.player1,r.player2,r.event_id,r.selection,r.market,r.tour].some(v=>String(v||'').toLowerCase().includes(term));
    });
  }

  function renderAdminTestList(){
 const f=adminTestFilter(), data=state.adminTestData,selected=new Set(state.adminTestSelected||[]);
 const opts=(arr,v)=>arr.map(([a,b])=>'<option value="'+a+'"'+(a===v?' selected':'')+'>'+b+'</option>').join('');
 const intro='<header class="admin-test-head"><div><small>VÝSLEDKY · MANUÁLNA SPRÁVA</small><h3>Testovacie tipy</h3><p>Hromadné vylúčenie z verejných Výsledkov a ich KPI. Pôvodný ledger a CDB zostávajú zachované.</p></div><button type="button" class="btn btn-ghost" data-admin-test-action="refresh">↻ Obnoviť</button></header>';
 if(!data)return '<section class="admin-ux-section admin-test-results">'+intro+'<p>'+(state.adminTestError?escapeHtml(state.adminTestError):'Načítavam výsledky…')+'</p></section>';
 const rows=adminTestRows(),size=[50,100].includes(state.adminTestSize)?state.adminTestSize:50,pages=Math.max(1,Math.ceil(rows.length/size));
 state.adminTestPage=Math.max(0,Math.min(pages-1,Number(state.adminTestPage)||0));
 const start=state.adminTestPage*size,view=rows.slice(start,start+size);
 const oddsMin=adminTestOdds(f.oddsMin),oddsMax=adminTestOdds(f.oddsMax),invalidRange=oddsMin!==null&&oddsMax!==null&&oddsMin>oddsMax;
 const controls='<div class="admin-test-filters">'+
   '<div class="admin-test-filter-main">'+
     '<label>Hľadať<input data-admin-test-filter="q" value="'+escapeHtml(f.q)+'" placeholder="Hráč, ID, tip…"></label>'+
     '<label>Kategória<select data-admin-test-filter="category">'+opts([['all','Všetky'],['top_daily','TOP'],['prime','ACCA'],['value','Value'],['doubles','Štvorhra'],['aces','Esá'],['double_faults','Dvojchyby'],['sets','Sety'],['games','Gamy']],f.category)+'</select></label>'+
     '<label>Stav záznamu<select data-admin-test-filter="status">'+opts([['all','Všetky'],['active','Započítané'],['excluded','Vylúčené']],f.status)+'</select></label>'+
     '<label>Výsledok tipu<select data-admin-test-filter="outcome">'+opts([['all','Všetky'],['win','Výhra'],['loss','Prehra'],['void','Skreč / void'],['other','Ostatné / nevyhodnotené']],f.outcome||'all')+'</select></label>'+
   '</div><div class="admin-test-filter-extra">'+
     '<label>Kurz od<input type="number" inputmode="decimal" min="1" step="0.01" data-admin-test-filter="oddsMin" value="'+escapeHtml(f.oddsMin||'')+'" placeholder="napr. 1,50"></label>'+
     '<label>Kurz do<input type="number" inputmode="decimal" min="1" step="0.01" data-admin-test-filter="oddsMax" value="'+escapeHtml(f.oddsMax||'')+'" placeholder="napr. 3,00"></label>'+
     '<label>Dátum od<input data-admin-test-filter="from" type="date" value="'+escapeHtml(f.from)+'"></label>'+
     '<label>Dátum do<input data-admin-test-filter="to" type="date" value="'+escapeHtml(f.to)+'"></label>'+
   '</div><div class="admin-test-filter-footer"><span role="status">'+(invalidRange?'<span class="admin-test-filter-error">Kurz od nesmie byť vyšší ako kurz do.</span>':'Filtrované: <strong>'+rows.length+'</strong> z '+(data.items||[]).length+' tipov')+'</span>'+
     '<button type="button" class="btn btn-ghost" data-admin-test-action="reset-filters">Vymazať filtre</button></div></div>';
 const actions='<div class="admin-test-actions"><span><strong>'+selected.size+'</strong> označených · '+Number(data.excluded_total||0)+' vylúčených</span><button class="btn btn-ghost" data-admin-test-action="select-page">Označiť stranu</button><button class="btn btn-ghost" data-admin-test-action="select-all">Označiť filtrované ('+rows.length+')</button><button class="btn btn-ghost" data-admin-test-action="clear">Zrušiť výber</button><button class="btn btn-primary" data-admin-test-action="exclude" '+(!selected.size?'disabled':'')+'>Vylúčiť označené</button><button class="btn btn-ghost" data-admin-test-action="restore" '+(!selected.size?'disabled':'')+'>Obnoviť označené</button></div>';
 const outcomeLabels={win:'Výhra',loss:'Prehra',void:'Skreč / void',other:'Nevyhodnotené'};
 const body=view.map(r=>{
   const outcome=adminTestOutcome(r.status),odds=adminTestOdds(r.odds);
   return '<tr class="'+(r.excluded?'is-test-excluded':'')+'">'+
     '<td><input type="checkbox" data-admin-test-check="'+escapeHtml(r.id)+'" '+(selected.has(r.id)?'checked':'')+' aria-label="Vybrať tip '+escapeHtml(r.player1||'')+' – '+escapeHtml(r.player2||'')+'"></td>'+
     '<td class="admin-test-date">'+escapeHtml(String(r.scheduled_at||'').slice(0,16).replace('T',' '))+'</td>'+
     '<td class="admin-test-match"><strong>'+escapeHtml(r.player1||'—')+'</strong> <span>–</span> <strong>'+escapeHtml(r.player2||'—')+'</strong><small>'+escapeHtml(r.event_id||'')+'</small></td>'+
     '<td>'+escapeHtml(r.section||r.market||'—')+'</td><td class="admin-test-selection">'+escapeHtml(r.selection||'—')+'</td>'+
     '<td class="admin-test-odds">'+(odds===null?'—':escapeHtml(odds.toLocaleString('sk-SK',{minimumFractionDigits:2,maximumFractionDigits:2})))+'</td>'+
     '<td><span class="admin-test-outcome is-'+outcome+'">'+outcomeLabels[outcome]+'</span></td>'+
     '<td>'+(r.excluded?'<b class="admin-test-excluded-label">Vylúčené</b>':'<span class="admin-test-included-label">Započítané</span>')+'</td></tr>';
 }).join('')||'<tr><td class="admin-test-empty" colspan="8">Žiadne tipy nezodpovedajú zvoleným filtrom.</td></tr>';
 const pager='<div class="results-pagination admin-test-pager"><div class="results-pagination-meta"><strong>'+(rows.length?start+1:0)+'–'+Math.min(rows.length,start+size)+'</strong><span>z '+rows.length+'</span></div><label>Riadkov <select data-admin-test-size>'+opts([['50','50'],['100','100']],String(size))+'</select></label><div class="results-pagination-nav"><button type="button" data-admin-test-action="prev" '+(state.adminTestPage===0?'disabled':'')+'>←</button><label>Strana <input type="number" id="adminTestGoPage" min="1" max="'+pages+'" value="'+(state.adminTestPage+1)+'" inputmode="numeric" aria-label="Číslo strany"> / '+pages+'</label><button class="btn btn-ghost" data-admin-test-action="go">Prejsť</button><button type="button" data-admin-test-action="next" '+(state.adminTestPage>=pages-1?'disabled':'')+'>→</button></div></div>';
 return '<section class="admin-ux-section admin-test-results">'+intro+controls+actions+'<div class="admin-table-wrap admin-test-table-wrap" tabindex="0" role="region" aria-label="Tabuľka testovacích tipov"><table class="admin-analytics-table admin-test-table"><thead><tr><th scope="col"><span class="admin-test-visually-hidden">Výber</span></th><th scope="col">Dátum</th><th scope="col">Zápas</th><th scope="col">Kategória</th><th scope="col">Tip</th><th scope="col">Kurz</th><th scope="col">Výsledok</th><th scope="col">Stav</th></tr></thead><tbody>'+body+'</tbody></table></div>'+pager+'<p class="admin-detail-help">Výber zostáva zachovaný medzi stranami. Vylúčenia môžeš obnoviť. Modelové KPI vypočítané samostatne v historickom datasete sa tým spätne nezmenia.</p></section>';
}

  async function loadAdminTestList(force=false){
 if(state.adminTestLoading||(!force&&state.adminTestData))return;
 state.adminTestLoading=true;state.adminTestError='';rerenderAdmin();
 try{const data=await BlinqAuth.adminResultTestExclusions();state.adminTestData=data;const ids=new Set((data.items||[]).map(r=>r.id));state.adminTestSelected=(state.adminTestSelected||[]).filter(id=>ids.has(id));}
 catch(error){state.adminTestError=error.message||'Údaje nie sú dostupné.';state.adminTestData=null;}
 finally{state.adminTestLoading=false;rerenderAdmin();}
}

  async function adminTestAction(action){
 const selected=new Set(state.adminTestSelected||[]),rows=adminTestRows(),size=[50,100].includes(state.adminTestSize)?state.adminTestSize:50,pages=Math.max(1,Math.ceil(rows.length/size));
 if(action==='refresh'){await loadAdminTestList(true);return;}
 if(action==='reset-filters'){state.adminTestFilter={q:'',category:'all',status:'all',outcome:'all',oddsMin:'',oddsMax:'',from:'',to:''};state.adminTestPage=0;rerenderAdmin();return;}
 if(action==='prev'||action==='next'){state.adminTestPage=Math.max(0,Math.min(pages-1,(state.adminTestPage||0)+(action==='next'?1:-1)));rerenderAdmin();return;}
 if(action==='go'){const value=Number($('adminTestGoPage')?.value);if(!Number.isSafeInteger(value)){showStatus('Zadaj platné celé číslo strany.');return;}state.adminTestPage=Math.max(0,Math.min(pages-1,value-1));rerenderAdmin();return;}
 if(action==='select-page'||action==='select-all'){const items=action==='select-all'?rows:rows.slice((state.adminTestPage||0)*size,((state.adminTestPage||0)+1)*size);items.forEach(row=>selected.add(row.id));state.adminTestSelected=[...selected];rerenderAdmin();return;}
 if(action==='clear'){state.adminTestSelected=[];rerenderAdmin();return;}
 if(action==='exclude'||action==='restore'){
   const ids=[...selected],excluded=action==='exclude';
   if(!ids.length)return;
   if(!window.confirm((excluded?'Vylúčiť':'Obnoviť')+' '+ids.length+' označených tipov? Výsledky a ich KPI sa zmenia, zdrojový ledger a CDB zostanú zachované.'))return;
   let count=0;
   try{
     for(let offset=0;offset<ids.length;offset+=100){const batch=ids.slice(offset,offset+100);await BlinqAuth.adminSetResultTestExclusions(batch,excluded);count+=batch.length;}
     state.adminTestSelected=[];await loadAdminTestList(true);
     await loadFeed(false);showStatus((excluded?'Vylúčených':'Obnovených')+' '+count+' tipov.');
   }catch(error){await loadAdminTestList(true);showStatus('Uložených '+count+' / '+ids.length+'. '+(error.message||'Ukladanie bolo prerušené.'));}
 }
}
  const ADMIN_TAB_ORDER_KEY='blinq:admin-tab-order:v1';
  function orderedAdminTabs(ids){
    if(!Array.isArray(state.adminNavOrder)){
      try{state.adminNavOrder=JSON.parse(localStorage.getItem(ADMIN_TAB_ORDER_KEY)||'null');}catch{state.adminNavOrder=null;}
    }
    const saved=Array.isArray(state.adminNavOrder)?state.adminNavOrder.filter((id,i)=>ids.includes(id)&&state.adminNavOrder.indexOf(id)===i):[];
    return [...saved,...ids.filter(id=>!saved.includes(id))];
  }
  function moveAdminTab(source,target){
    const ids=['accounts','projects','levels','dashboard','testresults','dataexport','monthlyresults','layout','banners','telegram','tgbot','insights','calibration','system'];
    const ordered=orderedAdminTabs(ids),from=ordered.indexOf(source),to=ordered.indexOf(target);
    if(from<0||to<0||from===to)return false;
    ordered.splice(from,1);ordered.splice(to,0,source);
    state.adminNavOrder=ordered;
    try{localStorage.setItem(ADMIN_TAB_ORDER_KEY,JSON.stringify(ordered));}catch{}
    return true;
  }

  // Same deduped settled ledger as the Results table, before UI pagination.
  function adminCsvResultsEntries(){
    if(state.feed?.results_boot_partial)
      throw new Error('Úplný archív výsledkov sa ešte načítava. Export je zastavený.');
    if(state.feed?.results_archive_unavailable||state.feed?.results_exclusions_unavailable)
      throw new Error('Úplný archív výsledkov teraz nie je dostupný. Export je zastavený.');
    return settledPublishedEntries(state.feed?.results||[],'all',null).map(entry=>{
      const row=entry.row||{},p=entry.publication||{},outcome=publicationOutcome(p);
      const projection=isProjectionPublication(p),identity=resultPickIdentity(p,row);
      const rawOdds=p.odds==null?NaN:Number(p.odds);
      const pick=projection?projectionResultSelectionText(p,identity.name):identity.name;
      if(!projection){
        const rawUnits=p?.result?.profit_units==null?NaN:Number(p.result.profit_units);
        return {...entry,pick,outcome,displayPrediction:p?.model_probability==null?'':pct(Number(p.model_probability)),
          displayOdds:Number.isFinite(rawOdds)?rawOdds.toFixed(2):'',
          displayOddsType:Number.isFinite(rawOdds)&&rawOdds>1?'publikovany_kurz':'bez_kurzu',
          displayUnits:outcome.kind==='void'?0:Number.isFinite(rawUnits)?rawUnits:''};
      }
      // Keep the exported presentation fields aligned with the projection Results
      // table while retaining real vs illustrative/indicative price provenance.
      const local=approvedLocalAceResultOdds(p),normalized=aceDfResultKpiOdds(p);
      const temporary=aceDfLegacyResultDisplayOdds(p);
      const indicative=Number.isFinite(rawOdds)&&rawOdds>1?NaN:projectionIndicativeOdds(p);
      const placeholder=p.historical_display_placeholder_odds==null?NaN:Number(p.historical_display_placeholder_odds);
      const legacyAces=String(p.market||'').toLowerCase()==='aces';
      const issued=Date.parse(String(p.issued_at||row.scheduled_at||row.date||''));
      const historicEligible=!legacyAces||(Number.isFinite(issued)&&issued<Date.parse('2026-11-01T05:00:00Z'));
      const illustrative=historicEligible&&p.historical_display_placeholder_source==='synthetic_illustrative_not_bookmaker'
        &&Number.isFinite(placeholder)&&placeholder>=1.50&&placeholder<=1.70;
      let displayOdds='',displayOddsType='bez_kurzu';
      if(Number.isFinite(local)){displayOdds=local.toFixed(2);displayOddsType='schvaleny_lokalny_kurz';}
      else if(Number.isFinite(normalized)){displayOdds=normalized.toFixed(2);displayOddsType='statisticky_kurz';}
      else if(Number.isFinite(temporary)){displayOdds=temporary.toFixed(2);displayOddsType='docasny_zobrazovaci_kurz';}
      else if(Number.isFinite(rawOdds)&&rawOdds>1){displayOdds=rawOdds.toFixed(2);displayOddsType='publikovany_kurz';}
      else if(illustrative){displayOdds=placeholder.toFixed(2);displayOddsType='historicky_ilustracny_kurz';}
      else if(Number.isFinite(indicative)){displayOdds=indicative.toFixed(2);displayOddsType='indikativny_odhad';}
      const kpiOdds=Number.isFinite(local)?local:normalized;
      const units=Number.isFinite(kpiOdds)
        ?(outcome.kind==='void'?0:outcome.kind==='win'?kpiOdds-1:outcome.kind==='loss'?-1:NaN)
        :resultVisibleUnits(p,outcome,resultVisibleOdds(p));
      return {...entry,pick,outcome,displayPrediction:projectionResultProjectionText(p),
        displayOdds,displayOddsType,displayUnits:Number.isFinite(units)?units:''};
    });
  }
  function adminCsvPredictionInputs(){
    if(state.feed?.results_boot_partial)
      throw new Error('Úplný archív predikcií sa ešte načítava. Export je zastavený.');
    if(state.feed?.results_archive_unavailable||state.feed?.results_exclusions_unavailable)
      throw new Error('Historický archív nie je dostupný. Neúplný export je zastavený.');
    // Results pages contain the durable issued publication contracts, not only
    // today's cards. Recover historical pre-match fields even after settlement.
    const historical=(state.feed?.results||[]).flatMap(row=>
      publicResultPublications(row)
        .filter(p=>String(p.publication_status||'published').toLowerCase()==='published'
          &&p.ace_winner_issued!==false
          &&p.ace_winner_source!=='issued_aces_signal_only')
        .map(publication=>{
          const market=String(publication.market||'').toLowerCase();
          const category=({aces:'ace',most_aces:'ace_winner',double_faults:'double_faults',
            sets:'sets',games:'games'})[market]||String(publication.section||'');
          const identity=resultPickIdentity(publication,row);
          return {row,publication,category,
            pick:isProjectionPublication(publication)
              ?projectionResultSelectionText(publication,identity.name):identity.name};
        })
        .filter(item=>Object.values(RESULT_CATEGORY_BY_TAB).includes(item.category))
    );
    // Current verified serving offer fills the still-unsettled end of history.
    // Never change dashboard row filters or create another publication here.
    const current=['daily','prime','value','ace','ace_winner','double_faults','doubles','games','sets']
      .flatMap(tab=>dailyHubRows(tab).map(row=>({
        row,
        category:RESULT_CATEGORY_BY_TAB[tab],
        pick:['ace','ace_winner','double_faults','sets','games'].includes(tab)
          ?projectionPickText(row,tab):modelPickName(row),
      })));
    return window.BlinqAdminCsv.mergePredictionInputs(historical,current);
  }
  function renderAdminDataExport(){
    const archiveReady=!state.feed?.results_archive_unavailable&&!state.feed?.results_exclusions_unavailable
      &&!state.feed?.results_boot_partial;
    const resultsCount=archiveReady?adminCsvResultsEntries().length:0;
    const predictionCount=archiveReady?adminCsvPredictionInputs().length:0;
    return '<section class="admin-ux-section admin-data-export"><header class="admin-test-head"><div><small>DÁTA · LEN NA ČÍTANIE</small><h3>Export CSV</h3><p>Kompletné dostupné tabuľky bez stránkovania. CSV v UTF-8 s hlavičkami, kategóriami a zdrojovými údajmi tipov.</p></div></header>'+
      '<div class="admin-ux-section"><div class="admin-subsection-heading"><div><strong>Výsledky</strong><span>'+(archiveReady?resultsCount+' vyhodnotených tipov':'Archív nedostupný')+'</span></div></div>'+
      '<p>Celá dostupná história publikovaných tipov vrátane všetkých kategórií, trhov, výsledku, kurzu, jednotiek, projekcií a zdrojových polí. Bez obmedzenia na aktuálnu stránku alebo filtre.</p>'+
      '<button type="button" class="btn btn-primary" data-admin-export-csv="results" '+(archiveReady&&resultsCount?'':'disabled')+'>↓ Export výsledkov CSV</button>'+
      (archiveReady?'':'<p role="alert">Archív alebo politika vylúčení nie sú dostupné; neúplný CSV sa neexportuje.</p>')+'</div>'+
      '<div class="admin-ux-section"><div class="admin-subsection-heading"><div><strong>Predikcie</strong><span>'+predictionCount+' publikovaných riadkov</span></div></div>'+
      '<p>Celé dostupné obdobie publikovaných predikcií TOP, ACCA, Value, Esá, Viac es, Dvojchyby, Štvorhra, Sety a Gamy: historické vydané tipy z archívu výsledkov + aktuálna ponuka, bez filtrov dátumu a stránkovania. Nedochované publikácie sa nevymýšľajú.</p>'+
      '<button type="button" class="btn btn-primary" data-admin-export-csv="predictions" '+(archiveReady&&predictionCount?'':'disabled')+'>↓ Export predikcií CSV</button>'+
      (archiveReady?'':'<p role="alert">História alebo politika vylúčení nie sú dostupné; neúplný CSV sa neexportuje.</p>')+'</div>'+
      '<p class="admin-detail-help">Dáta pochádzajú z publikovaného admin feedu a overeného archívu. Bez nových provider API požiadaviek, CDB zápisov alebo zmeny modelu.</p></section>';
  }
  function adminDownloadCsv(kind){
    if(!isAdminAccount()||state.previewPlan||!['results','predictions'].includes(kind))return;
    if(state.feed?.results_boot_partial||state.feed?.results_archive_unavailable||state.feed?.results_exclusions_unavailable){
      showStatus('Úplný archív ešte nie je dostupný. Export je zastavený.');return;
    }
    if(!window.BlinqAdminCsv){showStatus('CSV export nie je načítaný. Obnov stránku.');return;}
    try{
      const data=kind==='results'
        ?window.BlinqAdminCsv.resultRows(adminCsvResultsEntries())
        :window.BlinqAdminCsv.predictionRows(adminCsvPredictionInputs());
      if(!data.length){showStatus('Nie sú dostupné žiadne záznamy na export.');return;}
      const saved=window.BlinqAdminCsv.download(kind,data);
      showStatus('CSV pripravené: '+saved.count+' riadkov · '+saved.filename);
    }catch(error){showStatus(error?.message||'Export CSV sa nepodaril.');}
  }

  function renderAdminMonthlyResults(){
    return '<section class="admin-ux-section">'+renderMonthlyPerformance()+'</section>';
  }

  function renderAdminOffer(){
    const d=state.adminOffer;
    if(!d&&!state.adminOfferLoading){state.adminOfferLoading=true;BlinqAuth.adminOfferFlags().then(r=>{state.adminOffer=r;state.adminOfferError='';}).catch(e=>{state.adminOfferError=e?.message||'Nepodarilo sa načítať Ponuku.';}).finally(()=>{state.adminOfferLoading=false;setTimeout(rerenderAdmin,0);});}
    if(state.adminOfferError)return '<section class="admin-ux-section"><p role="alert">'+escapeHtml(state.adminOfferError)+'</p><button class="btn" type="button" data-admin-action="offer-reload">Skúsiť znova</button></section>';
    if(!d)return '<section class="admin-ux-section"><p role="status">Načítava sa…</p></section>';
    const groups={};(d.items||[]).forEach(it=>{(groups[it.group]=groups[it.group]||[]).push(it);});
    const field=it=>{const id='offer-'+it.key;let input='';
      if(it.type==='bool')input='<input type="checkbox" id="'+id+'" data-offer-key="'+it.key+'" data-offer-type="bool" '+(it.value?'checked':'')+'>';
      else if(it.type==='number')input='<input type="number" id="'+id+'" data-offer-key="'+it.key+'" data-offer-type="number" min="'+it.min+'" max="'+it.max+'" step="'+it.step+'" value="'+escapeHtml(String(it.value))+'">';
      else{const cur=String(it.value||'').split(',');input='<span class="admin-offer-multi" data-offer-key="'+it.key+'" data-offer-type="multi">'+(it.options||[]).map(o=>'<label class="admin-offer-chip"><input type="checkbox" value="'+escapeHtml(o)+'" '+(cur.includes(o)?'checked':'')+'><span>'+escapeHtml(o)+'</span></label>').join('')+'</span>';}
      const meta=it.saved?('Uložené '+escapeHtml(fmtDate(it.updated_at)+' · '+fmtTime(it.updated_at))):'Neuložené · platí GitHub Variable';
      return '<div class="admin-form-row admin-offer-row admin-offer-type-'+it.type+'"><label for="'+id+'"><strong>'+escapeHtml(it.label)+'</strong><small class="admin-offer-help">'+escapeHtml(it.help||'')+'</small><small class="admin-offer-meta'+(it.saved?' is-saved':'')+'">'+meta+'</small></label><div class="admin-offer-control">'+input+'</div></div>';};
    const body=Object.keys(groups).map(g=>'<div class="admin-form-section"><div class="admin-form-section-title"><strong>'+escapeHtml(g)+'</strong></div>'+groups[g].map(field).join('')+'</div>').join('');
    return '<section class="admin-ux-section"><div class="admin-ux-heading"><div><small>PONUKA</small><h2>Pravidlá výberu predikcií</h2><p>Zmena platí od najbližšieho ranného/obnovovacieho behu. Neuložené položky sa riadia GitHub Variables.</p></div></div>'+body+'</section>';
  }
  function renderAdminShadow(){
    const d=state.adminShadow;
    if(!d&&!state.adminShadowLoading){state.adminShadowLoading=true;BlinqAuth.adminOfferShadow().then(r=>{state.adminShadow=r;state.adminShadowError='';}).catch(e=>{state.adminShadowError=e?.message||'Shadow testing sa nepodarilo načítať.';}).finally(()=>{state.adminShadowLoading=false;setTimeout(rerenderAdmin,0);});}
    if(state.adminShadowError)return '<section class="admin-ux-section"><p role="alert">'+escapeHtml(state.adminShadowError)+'</p><button class="btn" type="button" data-admin-action="shadow-reload">Skúsiť znova</button></section>';
    if(!d)return '<section class="admin-ux-section"><p role="status">Načítava sa…</p></section>';
    const pct=v=>v==null?'—':(v*100).toFixed(1).replace('.',',')+' %';
    const num=v=>v==null?'—':v.toFixed(2).replace('.',',');
    const rows=(d.rows||[]).map(r=>{const cls=r.roi==null?'':(r.roi>=0?' style="color:var(--success,#1a7f37)"':' style="color:var(--danger,#c62828)"');
      return '<tr><td>'+escapeHtml(r.label)+'</td><td>'+escapeHtml(r.category)+'</td><td>'+r.issued+'</td><td>'+r.settled+'</td><td>'+pct(r.hit_rate)+'</td><td>'+num(r.avg_odds)+'</td><td'+cls+'>'+pct(r.roi)+'</td><td'+cls+'>'+num(r.profit_units)+'</td></tr>';}).join('');
    const point=d.point_model;
    let pointSection='';
    if(point){
      const metricRows=(point.rows||[]).map(r=>'<tr><td>'+escapeHtml(r.level)+'</td><td>'+escapeHtml(r.market)+'</td><td>'+r.n+'</td><td>'+pct(r.ece)+'</td><td>'+r.brier.toFixed(3)+'</td></tr>').join('');
      pointSection='<section class="admin-ux-section"><h2>Bodový model</h2>'+(point.unavailable?'<p>Výsledky sa nepodarilo načítať.</p>':'<p>Za posledných 90 dní: '+point.count+' vyhodnotených zápasov. Prvý kontrolný bod: 300.</p><p>'+Object.entries(point.levels||{}).map(([level,n])=>escapeHtml(level)+': '+n).join(' · ')+'</p>'+(metricRows?'<div class="admin-table-wrap admin-shadow-scroll"><table class="admin-table"><thead><tr><th>Súťaž</th><th>Projekcia</th><th>Zápasy</th><th>ECE</th><th>Brier</th></tr></thead><tbody>'+metricRows+'</tbody></table></div>':''))+'</section>';
    }
    if(point?.sg_comparison){
      const body=point.sg_comparison.map(r=>'<tr><td>'+escapeHtml(r.market.toUpperCase())+'</td><td>'+escapeHtml(r.level)+'</td><td>'+(r.model==='point'?'Bodový model':'Záložka')+'</td><td>'+r.n+'</td><td>'+r.push+'</td><td>'+pct(r.hit)+'</td><td>'+(r.hit_ci?r.hit_ci.map(pct).join(' až '):'—')+'</td><td>'+pct(r.yield)+'</td><td>'+(r.ci?r.ci.map(pct).join(' až '):'—')+'</td><td>'+num(r.per_day)+'</td></tr>').join('');
      pointSection+='<section class="admin-ux-section"><h2>Gemy a sety s kurzami</h2><p>Vyhodnotené tipy za 90 dní pri vklade 1 jednotka.</p><div class="admin-table-wrap admin-shadow-scroll"><table class="admin-table"><thead><tr><th>Trh</th><th>Súťaž</th><th>Model</th><th>Tipy</th><th>Push</th><th>Úspešnosť</th><th>95 % interval úspešnosti</th><th>Yield</th><th>95 % interval yieldu</th><th>Tipy/deň</th></tr></thead><tbody>'+body+'</tbody></table></div></section>';
    }
    const table=rows?'<div class="admin-table-wrap admin-shadow-scroll" tabindex="0" role="region" aria-label="Shadow testing tabuľka"><table class="admin-table"><thead><tr><th>Test</th><th>Kategória</th><th>Vydané</th><th>Vyhodnotené</th><th>Úspešnosť</th><th>Ø kurz</th><th>ROI</th><th>Zisk (j.)</th></tr></thead><tbody>'+rows+'</tbody></table></div>':'<p role="status">Zatiaľ bez záznamov. Prvé virtuálne predikcie pribudnú pri najbližšom behu.</p>';
    return '<section class="admin-ux-section admin-shadow-section"><div class="admin-ux-heading"><div><small>SHADOW TESTING</small><h2>Nepublikované predikcie</h2><p>Virtuálne predikcie v kategóriách, ktoré Ponuka vylučuje. Nepublikujú sa, len sa vyhodnocujú, aby bolo vidno, kedy sa oplatí kategóriu zapnúť. Dni: '+(d.days||0)+' · mesiace: '+escapeHtml((d.months||[]).join(', ')||'—')+'.</p></div><div class="admin-system-actions"><button class="btn" type="button" data-admin-action="shadow-reload">Obnoviť</button></div></div>'+table+'<p class="admin-detail-help">Rovný vklad 1 jednotka. Zarátané len predikcie, ktoré naživo publikované neboli. Odporúčanie: kategóriu zapnúť až pri aspoň 200 vyhodnotených a kladnom ROI.</p></section>'+pointSection;
  }
  async function saveAdminOffer(){
    const updates={};
    document.querySelectorAll('[data-offer-key]').forEach(el=>{const k=el.dataset.offerKey,t=el.dataset.offerType;
      if(t==='bool')updates[k]=el.checked;
      else if(t==='number'){const v=Number(el.value);if(Number.isFinite(v))updates[k]=v;}
      else updates[k]=[...el.querySelectorAll('input:checked')].map(i=>i.value).join(',');});
    state.adminOfferSaving=true;rerenderAdmin();
    try{state.adminOffer=await BlinqAuth.adminOfferFlags(updates);showStatus('Ponuka uložená · platí od najbližšieho behu.');}
    catch(e){showStatus(e?.message||'Uloženie Ponuky zlyhalo.');}
    finally{state.adminOfferSaving=false;rerenderAdmin();}
  }
  function renderAdminRoute(){
    const tabs=[['accounts','Účty','Prístup · platnosť'],['projects','Projektové skupiny','Skupiny · INFO · výsledky'],['levels','Členstvá','Levely · odkazy'],['dashboard','Dashboard · KPI','3 karty · KPI'],['offer','Ponuka','Pravidlá výberu predikcií'],['shadow','Shadow testing','Nepublikované · vyhodnotenie'],['testresults','Testovacie tipy','Manuálne vylúčenia'],['dataexport','Export CSV','Výsledky · predikcie'],['monthlyresults','Mesačný výkon','ROI · profit · filtre'],['layout','Zobrazenie','Prístupy · panely · riadky'],['banners','Bannery','Hero · pozadie'],['telegram','Telegram skupiny','Skupiny · odkazy'],['tgbot','Telegram bot','Tipy · rozvrh'],['insights','INFO & LIVE','Správy · radar'],['calibration','Model Lab','Tréning · kalibrácia'],['system','Systém','Diagnostika']];
    const valid=tabs.map(row=>row[0]);if(!valid.includes(state.adminTab))state.adminTab='accounts';
    const renderers={accounts:renderAdminAccounts,projects:renderAdminProjectGroups,levels:renderAdminLevels,dashboard:renderAdminDashboardSettings,offer:renderAdminOffer,shadow:renderAdminShadow,testresults:renderAdminTestList,dataexport:renderAdminDataExport,monthlyresults:renderAdminMonthlyResults,layout:renderAdminLayout,banners:renderAdminBanners,telegram:renderAdminTelegram,tgbot:renderAdminTelegramBot,insights:renderAdminInsights,calibration:()=>renderAdminModelLab()+renderAdminCalibration(),system:renderAdminSystem};const panel=renderers[state.adminTab]();const uiHistoryPanel=state.adminTab==='banners'?renderAdminUiHistory():'';
    const info={accounts:['Účty','Používatelia, level a platnosť prístupu.'],projects:['Projektové skupiny','Samostatné skupiny bez ohľadu na level, ich INFO kanál a vyhodnotenia.'],levels:['Členstvá','Názvy, popisy, odkazy a dostupnosť levelov.'],dashboard:['Dashboard · KPI','Nastavenie troch hlavných metrík bez zmeny grafiky.'],offer:['Ponuka','Prepínače, ktoré menia výber publikovaných predikcií. Platí od najbližšieho behu.'],shadow:['Shadow testing','Nepublikované predikcie vylúčených kategórií a ich vyhodnotenie.'],testresults:['Testovacie tipy','Manuálne vylúčenie testovacích predikcií.'],dataexport:['Export CSV','Kompletné výsledky a publikované predikcie na stiahnutie.'],monthlyresults:['Mesačný výkon','Mesačné výsledky a nastaviteľné filtre výpočtu.'],layout:['Zobrazenie','Všetky prístupy levelov, história výsledkov, panely a denné riadky.'],banners:['Bannery','Hero carousel, texty, odkazy, mobilný podklad a pozadie.'],telegram:['Telegram skupiny','Skupiny, odkazy a minimálna úroveň prístupu.'],tgbot:['Telegram bot','TOP, Value, Esá · čas a formát odosielania.'],insights:['INFO & LIVE','Správy podľa levelu a Comeback radar.'],calibration:['Model Lab & kalibrácia','Riadený tréning, shadow a porovnanie s produkciou.'],system:['Systém','Úložisko, API, feed a prevádzková diagnostika.']}[state.adminTab];
    let contextual='';
    if(state.adminTab==='accounts')contextual='<div class="admin-account-direct-note"><span></span>Zmeny účtov ulož tlačidlom Uložiť · bez globálneho Publikovať</div>';
    else if(state.adminTab==='projects')contextual='<div class="admin-account-direct-note"><span></span>Projektové operácie majú vlastné uloženie · bez globálneho Publikovať</div>';
    else if(state.adminTab==='insights')contextual='<div class="admin-account-direct-note"><span></span>Správy, publikum a história: samostatné tlačidlá Uložiť / Publikovať</div>';
    else if(state.adminTab==='monthlyresults')contextual='<div class="admin-account-direct-note"><span></span>Interaktívny prehľad · bez zmien zdrojových údajov</div>';
    else if(state.adminTab==='dataexport')contextual='<div class="admin-account-direct-note"><span></span>Len na čítanie · bez publikovania alebo zmien dát</div>';
    else if(state.adminTab==='testresults')contextual='<div class="admin-account-direct-note"><span></span>Výber sa ukladá po potvrdení</div>';
    else if(state.adminTab==='calibration')contextual='<div class="admin-account-direct-note"><span></span>Model Lab · riadené operácie a súkromný audit bez automatickej produkčnej aktivácie</div>';
    else if(state.adminTab==='system')contextual='<div class="admin-account-direct-note"><span></span>Kontrola je len čítacia diagnostika</div>';
    else if(state.adminTab==='offer')contextual='<button class="btn btn-primary" type="button" data-admin-action="offer-save" '+(state.adminOfferSaving?'disabled aria-busy="true"':'')+'>Uložiť Ponuku</button>';
    else if(state.adminTab==='telegram')contextual='<button class="btn btn-primary" type="button" data-admin-action="tg-publish" '+(state.uiStorageAvailable===true?'':'disabled')+'>Uložiť a publikovať</button>';
    else contextual='<div class="admin-publish-hint"><span>Koncept</span><i></i><b>Live po publikovaní</b></div><button class="btn btn-ghost" type="button" data-admin-action="load-draft">Načítať koncept</button><button class="btn btn-ghost" type="button" data-admin-action="save-draft">Uložiť koncept</button><button class="btn btn-primary" type="button" data-admin-action="publish-config" '+(state.uiStorageAvailable===true?'':'disabled title="Publikovanie je pozastavené, kým sa neoverí Azure konfigurácia"')+'>Publikovať</button>';
    const publishingTab=!['accounts','projects','insights','monthlyresults','dataexport','testresults','calibration','system','offer','shadow'].includes(state.adminTab);
    const uiWarning=state.uiStorageAvailable===false&&publishingTab
      ?'<div class="admin-runtime-note is-error" role="alert"><strong>Publikovanie konfigurácie je pozastavené</strong><span>'+escapeHtml(state.uiRuntimeNotice||'Azure konfigurácia je nedostupná.')+' Zobrazené nastavenia môžu byť iba posledná overená kópia alebo predvolené hodnoty. Nemeň živé bannery ani odkazy, kým sa spojenie neobnoví.</span></div>'
      :'';
    const editable=Boolean(state.adminNavEditing),expanded=Boolean(state.adminNavExpanded||editable),tabById=Object.fromEntries(tabs.map(row=>[row[0],row]));
    const guideMap=state.adminGuideOpen?adminGuideHtml():'';
    const adminGroups=[['Prevádzka',['system','calibration']],['Ponuka a model',['offer','shadow','testresults','dashboard']],['Obsah',['layout','banners','telegram','tgbot','insights']],['Členovia',['accounts','levels','projects']],['Reporty',['monthlyresults','dataexport']]];
    const groupOf=id=>(adminGroups.find(g=>g[1].includes(id))||['Ostatné'])[0];
    const userOrder=orderedAdminTabs(valid);
    const groupedOrder=editable?userOrder:[...adminGroups.map(g=>g[0]),'Ostatné'].flatMap(g=>userOrder.filter(id=>groupOf(id)===g));
    const mobileSelect='<label class="admin-mobile-section"><span>Sekcia</span><select data-admin-tab-select aria-label="Sekcia adminu">'+[...adminGroups.map(g=>g[0]),'Ostatné'].map(g=>{const ids=groupedOrder.filter(id=>groupOf(id)===g);return ids.length?'<optgroup label="'+escapeHtml(g)+'">'+ids.map(id=>'<option value="'+id+'"'+(id===state.adminTab?' selected':'')+'>'+escapeHtml(tabById[id][1])+'</option>').join('')+'</optgroup>':'';}).join('')+'</select></label>';
    let lastGroup='';
    const nav=groupedOrder.map((id,index,order)=>{
      const group=editable?'':groupOf(id),groupHead=group&&group!==lastGroup?`<h6 class="admin-nav-groupname">${escapeHtml(group)}</h6>`:'';lastGroup=group||lastGroup;
      const [,label,hint]=tabById[id];
      return `${groupHead}<div class="admin-nav-entry${id===state.adminTab?' is-active':''}${editable?' is-reordering':''}" data-admin-order-item="${id}" draggable="${editable}"><button type="button" class="${state.adminTab===id?'active':''}" data-admin-tab="${id}" ${state.adminTab===id?'aria-current="page"':''}><span class="admin-nav-mark"></span><span><strong>${escapeHtml(label)}</strong><small>${escapeHtml(hint)}</small></span></button>${editable?`<div class="admin-nav-order-actions"><button type="button" data-admin-nav-step="-1" data-admin-nav-id="${id}" aria-label="Presunúť ${escapeHtml(label)} doľava alebo vyššie" ${index===0?'disabled':''}>↑</button><button type="button" data-admin-nav-step="1" data-admin-nav-id="${id}" aria-label="Presunúť ${escapeHtml(label)} doprava alebo nižšie" ${index===order.length-1?'disabled':''}>↓</button></div>`:''}</div>`;
    }).join('');
    return `<div class="admin-console admin-console-v685 admin-console-v687 lean-admin-console"><aside class="admin-side-nav"><div class="admin-side-brand"><span>BLINQ CONTROL</span><strong>Admin</strong><small>Účty · obsah · LIVE</small></div>${mobileSelect}<div class="admin-nav-toolbar"><strong>Sekcie</strong><button type="button" data-admin-guide-toggle aria-expanded="${state.adminGuideOpen?'true':'false'}">Kde čo nastavím</button><button type="button" data-admin-nav-expand aria-expanded="${expanded?'true':'false'}">${expanded?'Zbaliť sekcie':'Zobraziť sekcie'}</button><button type="button" data-admin-nav-edit aria-pressed="${editable?'true':'false'}">${editable?'✓ Dokončiť':'↕ Upraviť poradie'}</button>${editable?'<button type="button" data-admin-nav-reset>Predvolené poradie</button>':''}</div><nav class="admin-tabs admin-tabs-v685${expanded?' is-expanded':' is-collapsed'}" aria-label="Admin navigácia"><div class="admin-nav-group"><span>SPRÁVA</span>${nav}</div></nav><div class="admin-side-foot"><a href="#predictions" data-route="predictions"><svg viewBox="0 0 20 20"><path d="M4 10h12M9 5l-5 5 5 5"></path></svg><span>Späť na web</span></a></div></aside><section class="admin-workarea"><header class="admin-workarea-head admin-control-toolbar"><div><small>ADMIN / ${escapeHtml(info[0].toUpperCase())}</small><h2>${escapeHtml(info[0])}</h2><p>${escapeHtml(info[1])}</p></div><div class="admin-global-actions">${(publishingTab||state.adminTab==='offer')?'':contextual}</div></header><div class="admin-panel admin-panel-v685">${uiWarning}${guideMap}${uiHistoryPanel}${panel}</div>${(publishingTab||state.adminTab==='offer')?`<div class="admin-save-bar" role="region" aria-label="Uloženie zmien"><span class="admin-save-bar-note">${state.adminTab==='offer'?'Zmeny Ponuky platia od najbližšieho ranného alebo obnovovacieho behu.':'Zmeny v tejto sekcii sa prejavia na webe až po <b>Publikovať</b>.'}</span><div class="admin-save-bar-actions">${contextual}</div></div>`:''}</section></div>`;
  }


  function rerenderAdmin(){ if(state.route!=='admin')return; const host=$('routePanel');host.innerHTML=renderAdminRoute();wireAdmin(); }
  function saveDraft(){
    if(!state.ui){showStatus('Koncept nie je načítaný, nič sa neuložilo.');return false;}
    try{
      applyV6514AdminCleanup();
      localStorage.setItem(draftKey(),JSON.stringify(state.ui));
      showStatus('Admin koncept bol uložený iba v tomto prehliadači; živý web sa nezmenil.');
      return true;
    }catch{
      showStatus('Koncept sa nepodarilo uložiť do prehliadača. Zmeny sa nepublikovali.');
      return false;
    }
  }
  function normalizeTelegramGroupsForPublish(source){
    const config=clone(source||{});
    const fix=text=>String(text||'').replace('Staň as súčasťou','Staň sa súčasťou').replace('s dennym FREE','s denným FREE');
    for(const field of ['title','description','eyebrow'])if(typeof config[field]==='string')config[field]=fix(config[field]);
    if(Array.isArray(config.groups))config.groups.forEach(group=>{
      for(const field of ['title','description','badge','cta'])if(typeof group?.[field]==='string')group[field]=fix(group[field]);
    });
    return config;
  }
  async function publishTelegramConfig(){
    if(!state.ui?.telegram_groups||state.uiStorageAvailable!==true){
      showStatus('Telegram konfigurácia alebo Azure úložisko nie je dostupné.');return false;
    }
    showStatus('Overujem poslednú publikovanú verziu Telegram nastavení…');
    try{
      const status=await getJSON('/api/v1/ui-config?telegram_preflight='+Date.now(),{timeoutMs:5000});
      if(status?.storage_available!==true||!status?.runtime_configured||!status?.config
         || !/^[a-f0-9]{64}$/.test(String(status.config_revision||'')))
        throw new Error('Aktuálnu konfiguráciu nemožno bezpečne overiť.');
      const published=status.config.telegram_groups||{};
      if(JSON.stringify(published)!==JSON.stringify(state.telegramPublishedOriginal||{}))
        throw new Error('Telegram nastavenia sa medzičasom zmenili v inej relácii. Obnov stránku pred ďalším publikovaním.');
      const wanted=normalizeTelegramGroupsForPublish(state.ui.telegram_groups);
      // Fresh server state prevents Telegram edits overwriting other Admin areas.
      const payload=clone(status.config);payload.telegram_groups=wanted;
      const result=await BlinqAuth.adminSaveUiConfig(payload,status.config_revision);
      if(!result?.saved)throw new Error('Azure nepotvrdil uloženie.');
      let verified=null;
      for(let attempt=0;attempt<3;attempt++){
        const check=await getJSON('/api/v1/ui-config?telegram_readback='+Date.now()+'-'+attempt,{timeoutMs:5000});
        if(check?.storage_available===true&&check?.runtime_configured===true
           &&JSON.stringify(check.config?.telegram_groups||{})===JSON.stringify(wanted)){
          verified=check;break;
        }
        await new Promise(resolve=>setTimeout(resolve,300));
      }
      if(!verified){
        showStatus('Zápis bol prijatý, ale nezávislé načítanie Telegram textov sa nepotvrdilo. Pred ďalšími zmenami obnov stránku.');
        return false;
      }
      state.telegramPublishedOriginal=clone(wanted);
      state.ui.telegram_groups=clone(wanted);
      state.uiPublishedRevision=String(verified.config_revision||'');
      // Telegram-only publishing can incorporate concurrent membership edits.
      // Refresh the verified duration snapshot with the same Azure read-back.
      state.membershipPublishedPlans=verified.config?.plans?clone(verified.config.plans):null;
      try{localStorage.setItem(VERIFIED_RUNTIME_UI_KEY,JSON.stringify(verified.config));}catch{}
      renderTelegramGroupsPanel();rerenderAdmin();
      showStatus('Telegram skupiny publikované a nezávisle overené v Azure.');
      return true;
    }catch(error){
      showStatus(error?.message||'Publikovanie Telegram nastavení zlyhalo.');
      return false;
    }
  }
  async function publishUiConfig(){
    if(!state.ui)return false;
    if(state.uiStorageAvailable!==true){
      showStatus('Publikovanie zablokované: najprv obnov spojenie s Azure konfiguráciou.');
      return false;
    }
    showStatus('Overujem aktuálnu konfiguráciu…');
    try{
      const status=await getJSON('/api/v1/ui-config',{timeoutMs:3500});
      if(status?.storage_available!==true
          ||(state.runtimeConfigLoaded&&status?.runtime_configured!==true)
          || !/^[a-f0-9]{64}$/.test(String(status?.config_revision||''))){
        throw new Error('Aktuálnu publikovanú konfiguráciu nemožno bezpečne overiť. Zmeny sa neuložili.');
      }
      if(state.uiPublishedRevision&&state.uiPublishedRevision!==status.config_revision)
        throw new Error('Nastavenia sa medzičasom zmenili. Obnov stránku a zopakuj zmenu.');
      applyV6514AdminCleanup();
      const result=await BlinqAuth.adminSaveUiConfig(state.ui,status.config_revision);
      if(!result?.saved)throw new Error('Server nepotvrdil uloženie konfigurácie.');
      const verified=await getJSON('/api/v1/ui-config?readback='+Date.now(),{timeoutMs:5000});
      if(!verified?.runtime_configured||!/^[a-f0-9]{64}$/.test(String(verified?.config_revision||''))){
        showStatus('Zápis bol prijatý, ale nezávislý read-back neprešiel. Pred ďalším publikovaním obnov stránku.');
        return false;
      }
      state.uiPublishedRevision=String(verified.config_revision);
      state.membershipPublishedPlans=verified.config?.plans?clone(verified.config.plans):null;
      state.telegramPublishedOriginal=clone(verified.config?.telegram_groups||{});
      try{localStorage.removeItem(draftKey());}catch{}
      state.runtimeConfigLoaded=true;
      state.uiStorageAvailable=true;
      state.adminPreRestorePreview=null;state.adminUiSnapshots=null;
      try{localStorage.setItem(VERIFIED_RUNTIME_UI_KEY,JSON.stringify(state.ui));}catch{}
      state.uiSource=clone(state.ui);
      showStatus('Nastavenie bolo publikované na live web.');
      renderAllUiContent();
      rerenderAdmin();
      // ELITE Results/KPI membership rules are server-generated from the
      // published Admin config. Re-read them after EVERY successful publish,
      // not just dashboard/layout edits, so changing any category applies
      // without code changes or a manual page reload.
      await loadFeed(false).catch(()=>showStatus('Nastavenia uložené. Obnov stránku, ak sa nové pravidlá členstva ešte nenačítali.'));
      return true;
    }catch(error){
      const message=error?.status===503?'Admin storage nie je dostupný. Skontroluj Admin → Systém.':(error?.message||'Nastavenie sa nepodarilo publikovať.');
      showStatus(message);
      return false;
    }
  }
  function exportUiConfig(){ const blob=new Blob([JSON.stringify(state.ui,null,2)+'\n'],{type:'application/json'}); const url=URL.createObjectURL(blob); const a=document.createElement('a');a.href=url;a.download='ui-config.json';document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),0); }
  async function loadAdminCalibration(force=false){
    if(force||!state.adminTraining)loadAdminTraining();
    if(force||!state.adminModelLab)loadAdminModelLab();
    const generation=feedGeneration;
    if(state.adminCalibrationLoading||(!force&&state.adminCalibration))return;
    state.adminCalibrationLoading=true;state.adminCalibrationError='';rerenderAdmin();
    try{
      const data=await BlinqAuth.adminModelCalibration();
      if(generation!==feedGeneration)return;
      state.adminCalibration=data;
      if(force)showStatus('Načítaný uložený kalibračný stav z Azure. Zdrojový GitHub report sa aktualizuje samostatne.');
    }catch(error){
      if(generation!==feedGeneration)return;
      state.adminCalibrationError=error?.status===503?'Čaká sa na prvú automatickú synchronizáciu z GitHubu':(error?.message||'Kalibračné API nie je dostupné');
    }finally{
      if(generation===feedGeneration){state.adminCalibrationLoading=false;rerenderAdmin();}
    }
  }
  async function pollAdminModelFactory(){
    if(document.hidden||!navigator.onLine||state.route!=='admin'||state.adminTab!=='calibration'||!isAdminAccount()||
      state.adminFactoryPolling||state.adminCalibrationLoading||state.adminTrainingBusy||state.adminModelLabBusy)return;
    const generation=feedGeneration;
    state.adminFactoryPolling=true;
    const revision=state.adminFactoryRevision||0;
    try{
      const results=await Promise.allSettled([BlinqAuth.adminModelTraining(),BlinqAuth.adminModelLab(),BlinqAuth.adminModelCalibration()]);
      if(generation!==feedGeneration||revision!==(state.adminFactoryRevision||0)||state.route!=='admin'||state.adminTab!=='calibration'||
        state.adminTrainingBusy||state.adminModelLabBusy||state.adminCalibrationLoading)return;
      const fields=['adminTraining','adminModelLab','adminCalibration'];
      results.forEach((result,i)=>{
        // A failed read must not leave an apparently actionable old snapshot.
        state[fields[i]]=result.status==='fulfilled'?result.value:null;
      });
      if(results[0].status==='rejected')state.adminTrainingMessage='Stav tréningu sa nepodarilo obnoviť. Skúšam znova pri ďalšej kontrole.';
      else state.adminTrainingMessage='';
      if(results[1].status==='rejected')state.adminModelLabMessage='Stav operácie sa nepodarilo obnoviť.';
      else state.adminModelLabMessage='';
      state.adminCalibrationError=results[2].status==='rejected'?'Kalibračný snapshot sa nepodarilo obnoviť.':'';
      const details=document.querySelector('.admin-model-factory-advanced');
      const opened=!!details?.open;
      const selected=document.getElementById('admin-model-lab-candidate')?.value;
      const productionSelected=document.getElementById('admin-production-candidate')?.value;
      const workareaScroll=document.querySelector('.admin-workarea')?.scrollTop||0;
      // Avoid disrupting a keyboard user while they operate a control.
      if(document.activeElement?.matches('select,input,textarea'))return;
      rerenderAdmin();
      const restored=document.querySelector('.admin-model-factory-advanced');
      if(restored)restored.open=opened;
      const select=document.getElementById('admin-model-lab-candidate');
      if(select&&selected&&[...select.options].some(o=>o.value===selected))select.value=selected;
      const productionSelect=document.getElementById('admin-production-candidate');
      if(productionSelect&&productionSelected&&[...productionSelect.options].some(o=>o.value===productionSelected))
        productionSelect.value=productionSelected;
      const workarea=document.querySelector('.admin-workarea');
      if(workarea)workarea.scrollTop=workareaScroll;
    }finally{if(generation===feedGeneration)state.adminFactoryPolling=false;}
  }
  async function loadAdminApiCollection(payload){
    const ui=state.adminCollectionUi??={};
    if(ui.busy)return;
    ui.busy=true;ui.error='';
    if(payload&&ui.data)ui.data={...ui.data,can_start:false};
    rerenderAdmin();
    try{
      if(payload){
        const receipt=await BlinqAuth.adminApiCollection(payload);
        ui.data={...ui.data,collection:receipt.collection};
      }
      if(state.adminCollectionUi===ui)ui.data=await BlinqAuth.adminApiCollection();
    }catch(error){ui.error=error.message||'Stav zberu je nedostupný.';}
    finally{
      ui.busy=false;
      if(state.adminCollectionUi===ui)rerenderAdmin();
    }
  }
  async function loadAdminDiagnostics(force=false){
    if(force||!state.adminCollectionUi?.data)void loadAdminApiCollection();
    const generation=feedGeneration;
    if(state.adminDiagnosticsLoading||(!force&&state.adminDiagnostics))return;
    state.adminDiagnosticsLoading=true;rerenderAdmin();
    try{const data=await BlinqAuth.adminDiagnostics();if(generation!==feedGeneration)return;state.adminDiagnostics=data;showStatus('Diagnostika obnovená.');}
    catch(error){if(generation!==feedGeneration)return;state.adminDiagnostics={ok:false,error:error.message,status:error.status||0};}
    finally{if(generation===feedGeneration){state.adminDiagnosticsLoading=false;rerenderAdmin();}}
  }
  async function loadAdminUsers(force=false){
    const generation=feedGeneration;
    if(state.adminUsersLoading||(!force&&Array.isArray(state.adminUsers)))return;
    state.adminUsersLoading=true;rerenderAdmin();
    try{
      const all=[];const perPage=200;let page=1;
      let storageWarning='';
      while(page<=25){const data=await BlinqAuth.adminUsers(page,perPage);if(generation!==feedGeneration)return;const batch=Array.isArray(data?.users)?data.users:[];all.push(...batch);if(data?.storage_warning)storageWarning=data.storage_warning;if(batch.length<perPage)break;page+=1;}
      if(generation!==feedGeneration)return;
      state.adminUsersWarning=storageWarning?'Levely, platnosť a prístup fungujú cez Firebase. Doplnkové profilové údaje a audit čakajú na trvalé úložisko; nastav BLINQ_STORAGE_CONNECTION_STRING.':'';
      state.adminUsersError=all.length>=5000?'Zobrazených prvých 5000 účtov. Pre väčší zoznam treba serverové cursor filtrovanie.':'';state.adminUsers=all;
      if(state.adminSelectedUser)state.adminSelectedUser=state.adminUsers.find(x=>x.id===state.adminSelectedUser.id)||null;
    }catch(error){if(generation!==feedGeneration)return;state.adminUsers=[];state.adminUsersWarning='';state.adminUsersError=error.status===503?'Admin API pre účty nie je dostupné. Otvor Diagnostiku pre presný stav Firebase Admin konfigurácie.':error.message;}
    finally{if(generation===feedGeneration){state.adminUsersLoading=false;rerenderAdmin();adminApplyUserFilters();}}
  }

  function setSelectedElement(id){
    if(!elements()?.[id])return;
    state.selectedElement=id;
    if(/^HERO_BANNER_[1-5]$/.test(id)){
      // Editing must show the selected creative, including unpublished slots;
      // the independent live carousel resumes from its existing position.
      state.adminPreviewPinnedId=id;
      state.adminPreviewPaused=true;
    }
    rerenderAdmin();
  }
  function setAdminPlanDefaults(planId, force=false){
    const expiry=$('adminUserExpires');if(!expiry)return;
    const plan=state.ui?.plans?.[planId]||{};
    if(!planId){expiry.value='';expiry.disabled=false;return;}
    if(planIsUnlimited(planId,plan)){expiry.value='';expiry.disabled=true;return;}
    expiry.disabled=false;
    const current=expiry.value?new Date(expiry.value).getTime():0;
    if(force||!current||current<=Date.now()){
      const date=planDefaultExpiry(planId);expiry.value=userDateValue(date?.toISOString());
      if(!date)showStatus('Platnosť levelu nie je správne nastavená. Najprv publikuj platnú dĺžku v Admin → Členstvá.');
    }
  }
  function adminAddDaysToExpiry(days){
    const expiry=$('adminUserExpires');if(!expiry)return;
    const planId=String($('adminUserPlan')?.value||''),plan=state.ui?.plans?.[planId]||{};
    if(planIsUnlimited(planId,plan)){setAdminPlanDefaults(planId,true);showStatus('ROOKIE je bez časového obmedzenia.');return;}
    if(!Number.isInteger(days)||days<1||days>3650){showStatus('Predvolená platnosť nie je správne nastavená v Admin → Členstvá.');return;}
    const current=expiry.value?new Date(expiry.value).getTime():0,base=Math.max(Date.now(),Number.isFinite(current)?current:0);
    expiry.disabled=false;expiry.value=userDateValue(new Date(base+days*86400000).toISOString());
  }
  function adminDefaultPlanDays(){
    const planId=String($('adminUserPlan')?.value||'');return planDurationDays(planId);
  }
  function decorateAdminMediaUploads(host){
    if(!host)return;
    const selector=[
      'input[data-simple-banner-field="image_url"]',
      'input[data-simple-banner-field="mobile_image_url"]',
      'input[data-simple-banner-field="site_background_url"]',
      'input[data-simple-banner-field="site_mobile_background_url"]',
      'input[data-simple-banner-field$="_icon_url"]',
    ].join(',');
    host.querySelectorAll(selector).forEach(input=>{
      if(input.dataset.mediaUploadReady==='1')return;
      input.dataset.mediaUploadReady='1';
      const wrap=document.createElement('span');wrap.className='admin-media-upload';
      input.parentNode.insertBefore(wrap,input);wrap.appendChild(input);
      const button=document.createElement('button');button.type='button';button.className='admin-media-upload-button';button.textContent='Nahrať obrázok';
      const picker=document.createElement('input');picker.type='file';picker.accept='image/png,image/jpeg,image/webp,image/gif,image/avif';picker.hidden=true;
      wrap.appendChild(button);wrap.appendChild(picker);
      button.onclick=()=>picker.click();
      picker.onchange=async()=>{
        const file=picker.files?.[0];if(!file)return;
        button.disabled=true;button.textContent='Nahrávam…';
        try{
          const result=await BlinqAuth.adminUploadMedia(file);
          input.value=String(result?.url||'');
          input.dispatchEvent(new Event('change',{bubbles:true}));
          showStatus(`Obrázok bol nahraný · ${Math.max(1,Math.round(Number(result?.size||0)/1024))} kB`);
        }catch(error){showStatus(error.message||'Obrázok sa nepodarilo nahrať.');}
        finally{button.disabled=false;button.textContent='Nahrať obrázok';picker.value='';}
      };
    });
  }
  function decorateBannerNumberControls(host){
    // Large +/- targets supplement tiny native spinner arrows in banner layout controls.
    host.querySelectorAll('.admin-banner-layout-grid input[type="number"][data-simple-banner-field]').forEach(input=>{
      if(input.parentElement?.classList.contains('admin-banner-number-control'))return;
      const controls=document.createElement('div');
      controls.className='admin-banner-number-control';
      const button=(direction,label)=>{
        const el=document.createElement('button');
        el.type='button';
        el.className='admin-banner-step';
        el.dataset.bannerStep=String(direction);
        el.textContent=label;
        el.setAttribute('aria-label',direction<0?'Znížiť hodnotu o 1':'Zvýšiť hodnotu o 1');
        return el;
      };
      input.before(controls);
      controls.append(button(-1,'−'),input,button(1,'+'));
    });
  }
  function wireAdmin(){
    const collectionForm=document.getElementById('adminApiCollectionForm');
    collectionForm?.addEventListener('input',event=>{
      const ui=state.adminCollectionUi;
      if(event.target.name==='cap')ui.cap=event.target.value;
      if(event.target.name==='area'){
        ui.area=event.target.value;
        collectionForm.querySelector('[data-collection-description]').textContent=
          ui.data.areas.find(area=>area.id===ui.area)?.description||'';
      }
    });
    collectionForm?.addEventListener('submit',event=>{
      event.preventDefault();
      const area=collectionForm.elements.area.value;
      const cap=collectionForm.elements.cap.valueAsNumber;
      const label=state.adminCollectionUi.data.areas.find(option=>option.id===area)?.label;
      if(label&&window.confirm(`Spustiť zber „${label}“ s limitom ${cap} požiadaviek?`)){
        void loadAdminApiCollection({area,max_requests:cap});
      }
    });
    // Mobile: one section picker reuses the regular tab button handler.
    document.querySelector('[data-admin-tab-select]')?.addEventListener('change',event=>{
      const id=event.target.value;document.querySelector('.admin-side-nav [data-admin-tab="'+id+'"]')?.click();
    });
    if(state.adminTab==='monthlyresults'){
      const monthly=monthlyPerformanceState();
      const updateMonthly=(field,value)=>{monthly[field]=value;rerenderAdmin();};
      const updateMonthlyDate=(field,value)=>{
        const today=bratislavaBettingDayKey(Date.now(),6);
        if(!monthlyValidDate(value)||value>today){rerenderAdmin();return;}
        const current=monthlyReportPeriod(monthly,today);
        monthly.from=current.valid?current.from:value;
        monthly.to=current.valid?current.to:value;
        monthly[field]=value;
        if(monthly.from>monthly.to)monthly[field==='from'?'to':'from']=value;
        rerenderAdmin();
      };
      [['monthlyDateFrom','from'],['monthlyDateTo','to']].forEach(([id,field])=>{
        const el=$(id);if(el)el.onchange=()=>updateMonthlyDate(field,el.value);
      });
      document.querySelectorAll('[data-monthly-level]').forEach(el=>el.onclick=()=>{
        const level=el.dataset.monthlyLevel||'all';
        monthly.level=level;
        monthly.view=level==='all'?'overview':'report';
        if(level==='all')monthly.fullscreen=false;
        rerenderAdmin();
      });
      document.querySelectorAll('[data-monthly-view]').forEach(el=>el.onclick=()=>{
        const view=el.dataset.monthlyView==='report'?'report':'overview';
        if(view==='report'&&(!monthly.level||monthly.level==='all')){
          const available=MONTHLY_LEVELS.find(([id])=>id!=='all'&&state.feed?.member_result_rules?.[id]);
          if(!available){showStatus('Pravidlá členských levelov nie sú dostupné.');return;}
          monthly.level=available[0];
        }
        monthly.view=view;
        if(view!=='report')monthly.fullscreen=false;
        rerenderAdmin();
      });
      const screenButton=document.querySelector('[data-monthly-fullscreen]');
      if(screenButton)screenButton.onclick=()=>{
        monthly.fullscreen=!Boolean(monthly.fullscreen);
        rerenderAdmin();
        if(monthly.fullscreen)document.querySelector('.monthly-performance')?.focus();
      };
      const advancedFilters=document.querySelector('.monthly-advanced-filters');
      if(advancedFilters)advancedFilters.ontoggle=()=>{monthly.filtersExpanded=advancedFilters.open;};
      const monthlyPanel=document.querySelector('.monthly-performance');
      if(monthlyPanel)monthlyPanel.onkeydown=event=>{
        if(event.key==='Escape'&&monthly.fullscreen){
          monthly.fullscreen=false;rerenderAdmin();
        }
      };
      [['monthlyTour','tour'],['monthlySurface','surface'],
        ['monthlyMinOdds','minOdds'],['monthlyMaxOdds','maxOdds']].forEach(([id,field])=>{
        const el=$(id);if(el)el.onchange=()=>updateMonthly(field,el.value);
      });
      document.querySelectorAll('[data-monthly-section]').forEach(el=>el.onchange=()=>{
        const next=new Set(monthly.sections);
        if(el.checked)next.add(el.dataset.monthlySection);else next.delete(el.dataset.monthlySection);
        updateMonthly('sections',MONTHLY_SECTIONS.map(([key])=>key).filter(key=>next.has(key)));
      });
      document.querySelectorAll('[data-monthly-outcome]').forEach(el=>el.onchange=()=>{
        const next=new Set(monthly.outcomes);
        if(el.checked)next.add(el.dataset.monthlyOutcome);else next.delete(el.dataset.monthlyOutcome);
        updateMonthly('outcomes',['win','loss','void'].filter(key=>next.has(key)));
      });
    }

    const host=$('routePanel'); if(!host)return;
    window.BlinqInsightMedia.loadImages(host);
    decorateAdminMediaUploads(host);
    decorateBannerNumberControls(host);
    host.onclick=async event=>{
      const picture=event.target.closest('[data-insight-image-open]');
      if(picture){window.BlinqInsightMedia.open(picture);return;}
      const infoSummary=event.target.closest('.admin-info-results-collapsible > summary');
      if(infoSummary){state.adminInfoResultsExpanded=!infoSummary.parentElement.open;}
      const factorySummary=event.target.closest('.admin-model-factory-controls > summary');
      if(factorySummary){state.adminModelFactoryControlsOpen=!factorySummary.parentElement.open;}
      const guideToggle=event.target.closest('[data-admin-guide-toggle]');
      if(guideToggle){state.adminGuideOpen=!state.adminGuideOpen;rerenderAdmin();return;}
      const subtab=event.target.closest('[data-admin-subtab]');
      if(subtab){
        const pair=String(subtab.dataset.adminSubtab||'').split(':');
        if(pair.length!==2)return;
        const [kind,id]=pair,valid=kind==='layout'?['access','daily','order']:kind==='insights'?['messages','audience','results','retention']:[];
        if(!valid.includes(id)||subtab.disabled)return;
        if(kind==='layout')state.adminLayoutView=id;else state.adminInsightsView=id;
        host.querySelectorAll('[data-admin-subpanel]').forEach(panel=>{
          if(!String(panel.dataset.adminSubpanel||'').startsWith(kind+':'))return;
          panel.hidden=panel.dataset.adminSubpanel!==kind+':'+id;
        });
        host.querySelectorAll('[data-admin-subtab]').forEach(button=>{
          if(!String(button.dataset.adminSubtab||'').startsWith(kind+':'))return;
          const active=button.dataset.adminSubtab===kind+':'+id;
          button.classList.toggle('is-active',active);
          button.setAttribute('aria-pressed',String(active));
        });
        return;
      }
      const navExpand=event.target.closest('[data-admin-nav-expand]');
      if(navExpand){state.adminNavExpanded=!state.adminNavExpanded;rerenderAdmin();return;}
      const navEdit=event.target.closest('[data-admin-nav-edit]');
      if(navEdit){state.adminNavEditing=!state.adminNavEditing;rerenderAdmin();return;}
      const navReset=event.target.closest('[data-admin-nav-reset]');
      if(navReset){state.adminNavOrder=null;try{localStorage.removeItem(ADMIN_TAB_ORDER_KEY);}catch{}rerenderAdmin();showStatus('Predvolené poradie admin sekcií obnovené v tomto prehliadači.');return;}
      const navStep=event.target.closest('[data-admin-nav-step]');
      if(navStep){
        const order=orderedAdminTabs(['accounts','projects','levels','dashboard','testresults','layout','banners','telegram','tgbot','insights','calibration','system']);
        const from=order.indexOf(navStep.dataset.adminNavId),target=order[from+Number(navStep.dataset.adminNavStep)];
        if(target&&moveAdminTab(navStep.dataset.adminNavId,target))rerenderAdmin();
        return;
      }
      const hubReset=event.target.closest('[data-admin-hub-order-reset]');
      if(hubReset){state.ui.dashboard.daily_hub.tab_order=[...DAILY_HUB_TABS];renderAllUiContent();rerenderAdmin();showStatus('Predvolené poradie pripravené. Klikni Publikovať.');return;}
      const hubStep=event.target.closest('[data-admin-hub-order-step]');
      if(hubStep){
        const order=orderedDailyHubTabs(),source=hubStep.dataset.adminHubOrderId,from=order.indexOf(source),target=order[from+Number(hubStep.dataset.adminHubOrderStep)];
        if(target&&moveDailyHubTab(source,target)){renderAllUiContent();rerenderAdmin();}
        return;
      }
      const csvButton=event.target.closest('[data-admin-export-csv]');
      if(csvButton){adminDownloadCsv(csvButton.dataset.adminExportCsv);return;}
      const adminTestButton=event.target.closest('[data-admin-test-action]');
      if(adminTestButton){await adminTestAction(adminTestButton.dataset.adminTestAction);return;}
      const step=event.target.closest('[data-banner-step]');
      if(step){
        const input=step.parentElement?.querySelector('input[type="number"][data-simple-banner-field]');
        if(!input)return;
        const amount=Number(step.dataset.bannerStep)||0;
        const min=input.min===''?-Infinity:Number(input.min);
        const max=input.max===''?Infinity:Number(input.max);
        const current=Number(input.value)||0;
        const next=Math.max(min,Math.min(max,current+amount));
        if(next!==current){
          input.value=String(next);
          input.dispatchEvent(new Event('input',{bubbles:true}));
          input.dispatchEvent(new Event('change',{bubbles:true}));
        }
        return;
      }
      const tab=event.target.closest('[data-admin-tab],[data-admin-guide-tab]');if(tab){state.adminTab=tab.dataset.adminTab||tab.dataset.adminGuideTab;state.adminGuideOpen=false;if(!state.adminNavEditing)state.adminNavExpanded=false;rerenderAdmin();if(state.adminTab==='accounts'){loadAdminUsers();loadAdminAccountActivity();loadAdminTelemetry();}if(state.adminTab==='projects'){loadAdminProjectGroups();loadAdminUsers();loadAdminInsights();loadAdminInfoResults();}if(state.adminTab==='insights'){loadAdminInsights();loadAdminInfoResults();loadAdminLiveResults();loadAdminHistoryRetention();}if(state.adminTab==='system')loadAdminDiagnostics(true);if(state.adminTab==='calibration')loadAdminCalibration();if(state.adminTab==='testresults')loadAdminTestList();return;}
      const tgAction=event.target.closest('[data-admin-action="tg-add"],[data-admin-action="tg-remove"]');if(tgAction){const cfg=state.ui.telegram_groups=state.ui.telegram_groups||{schema:1,enabled:true,groups:[]};cfg.groups=Array.isArray(cfg.groups)?cfg.groups:[];if(tgAction.dataset.adminAction==='tg-add'){cfg.groups.push({id:`group_${Date.now()}`,enabled:true,badge:'KOMUNITA',title:'Telegram skupina',description:'',cta:'Otvoriť Telegram',url:'',min_plan:'rookie'});}else{const index=Number(tgAction.dataset.tgIndex);if(Number.isInteger(index)&&index>=0)cfg.groups.splice(index,1);}renderTelegramGroupsPanel();rerenderAdmin();return;}
      const openLevelDisplay=event.target.closest('[data-admin-open-level-display]');
      if(openLevelDisplay){
        const level=String(openLevelDisplay.dataset.adminOpenLevelDisplay||'').toLowerCase();
        if(!membershipHierarchy.includes(level))return;
        state.adminPlan=level;state.adminTab='layout';state.adminLayoutView='access';state.adminNavExpanded=false;
        rerenderAdmin();host.querySelector('.admin-display-access-panel')?.scrollIntoView({block:'nearest'});
        return;
      }
      if(event.target.closest('[data-admin-open-info-access]')){
        state.adminTab='insights';state.adminInsightsView='audience';state.adminNavExpanded=false;rerenderAdmin();
        loadAdminInsights();loadAdminInfoResults();loadAdminLiveResults();loadAdminHistoryRetention();
        return;
      }
      const planChip=event.target.closest('[data-admin-plan-chip]');if(planChip){state.adminPlan=planChip.dataset.adminPlanChip;rerenderAdmin();return;}
      const dailyPreset=event.target.closest('[data-admin-daily-preset]');if(dailyPreset){if(!membershipHierarchy.includes(state.adminPlan)){showStatus('Dennú ponuku môžeš nastavovať iba aktívnym levelom.');return;}const preset=dailyPreset.dataset.adminDailyPreset,hub=state.ui.dashboard.daily_hub=state.ui.dashboard.daily_hub||{enabled:true,default_tab:'daily',preview_rows:10,expand_rows:20,tabs:{}};hub.tabs=hub.tabs||{};['daily','prime','value','ace','double_faults','doubles','games','sets','see_all'].forEach(tab=>{const tc=hub.tabs[tab]=hub.tabs[tab]||{enabled:true,plans:{}};tc.plans=tc.plans||{};const rule=tc.plans[state.adminPlan]=tc.plans[state.adminPlan]||{};rule.tab_enabled=true;rule.row_overrides={};if(preset==='full'){rule.display_state='active';rule.visible_rows='ALL';rule.selection_mode='first';rule.blur_remaining=false;rule.see_all=true;}else if(preset==='preview3'){rule.display_state='active';rule.visible_rows=3;rule.selection_mode='first';rule.blur_remaining=true;rule.see_all=false;}else if(preset==='rookie2'){rule.display_state='active';rule.visible_rows=tab==='daily'?2:Math.min(1,Number(rule.visible_rows)||1);rule.selection_mode='stable_random';rule.blur_remaining=true;rule.see_all=false;}else if(preset==='blurred'){rule.display_state='blurred';rule.visible_rows=0;rule.blur_remaining=true;rule.see_all=false;}else if(preset==='hidden'){rule.display_state='hidden';rule.visible_rows=0;rule.blur_remaining=false;rule.see_all=false;}if(state.adminPlan==='rookie')tc.plans.trial=clone(rule);});renderAllUiContent();rerenderAdmin();showStatus(`Zobrazenie · ${accessLabel(state.adminPlan)} preset bol nastavený.`);return;}
      const previewStep=event.target.closest('[data-admin-preview-step]');
      if(previewStep){const n=activeAdminBanners().length;state.adminPreviewPinnedId=null;state.adminPreviewIndex=(state.adminPreviewIndex+Number(previewStep.dataset.adminPreviewStep)+n)%n;syncAdminHeroPreview();return;}
      const previewDot=event.target.closest('[data-admin-preview-dot]');
      if(previewDot){state.adminPreviewPinnedId=null;state.adminPreviewIndex=Number(previewDot.dataset.adminPreviewDot)||0;syncAdminHeroPreview();return;}
      const previewPause=event.target.closest('[data-admin-preview-pause]');
      if(previewPause){state.adminPreviewPaused=!state.adminPreviewPaused;if(!state.adminPreviewPaused)state.adminPreviewPinnedId=null;syncAdminHeroPreview();if(!state.adminPreviewPaused)requestAnimationFrame(()=>stageAdminHeroPreviewReplay());return;}
      const element=event.target.closest('[data-admin-element]');if(element){setSelectedElement(element.dataset.adminElement);return;}
      const userButton=event.target.closest('[data-admin-user]');if(userButton){state.adminSelectedUser=(state.adminUsers||[]).find(x=>String(x.id)===String(userButton.dataset.adminUser))||null;rerenderAdmin();return;}
      const quick=event.target.closest('[data-admin-user-plan]');if(quick){const input=$('adminUserPlan');if(input){const previous=input.value;input.value=quick.dataset.adminUserPlan;host.querySelectorAll('[data-admin-user-plan]').forEach(btn=>btn.classList.toggle('active',btn===quick));/* Never carry PRO/ELITE's shorter expiry into a newly selected LEGEND. */setAdminPlanDefaults(input.value,input.value!==previous);}return;}
      const expiryQuick=event.target.closest('[data-admin-expiry-days]');if(expiryQuick){adminAddDaysToExpiry(Number(expiryQuick.dataset.adminExpiryDays));return;}
      if(event.target.closest('[data-admin-toggle="telemetry"]')){state.adminTelemetryExpanded=!state.adminTelemetryExpanded;rerenderAdmin();return;}
      const activityViewButton=event.target.closest('[data-admin-activity-view]');
      if(activityViewButton){
        const next=String(activityViewButton.dataset.adminActivityView||'');
        if(!['tg','rookie','sent','failed','pending','other'].includes(next))return;
        state.adminActivityView=next;state.adminActivitySearch='';
        const panel=host.querySelector('.admin-activity-panel');
        if(panel)panel.outerHTML=renderAdminAccountActivity();else rerenderAdmin();
        host.querySelector('[data-admin-activity-view="'+next+'"]')?.focus({preventScroll:true});
        return;
      }
      const actionNode=event.target.closest('[data-admin-action]');const action=actionNode?.dataset.adminAction;if(!action)return;
      if(action==='toggle-activity'){state.adminActivityExpanded=state.adminActivityExpanded===false;rerenderAdmin();return;}
      if(action==='refresh-activity'){await loadAdminAccountActivity(true);return;}
      if(action==='tg-cleanup-confirm'){
        if(state.adminActivityActionBusy)return;
        const eventId=String(actionNode.dataset.activityId||''),targetId=String(actionNode.dataset.activityUser||'');
        if(!window.confirm('Pred potvrdením skontroluj príslušnú TG skupinu. Ak účet bol členom, najprv ho odstráň. Potvrdenie zmení iba internú evidenciu BlinQ.'))return;
        state.adminActivityActionBusy=true;actionNode.disabled=true;
        try{
          const result=await BlinqAuth.adminConfirmTelegramCleanup(targetId,eventId);
          state.adminUsers=(state.adminUsers||[]).map(user=>String(user.id)!==targetId?user:{...user,tg_cleanup_confirmed_event:result.event_id,tg_cleanup_confirmed_at:result.confirmed_at,tg_private_member:false});
          if(state.adminActivity&&Array.isArray(state.adminActivity.tg_pending)){
            state.adminActivity.tg_pending=state.adminActivity.tg_pending.filter(row=>
              String(row.target_id)!==targetId||String(row.event_id)!==eventId);
          }
          rerenderAdmin();
          showStatus('Ručné odstránenie z TG bolo označené ako vybavené.');
        }catch(error){actionNode.disabled=false;showStatus(error.message||'Potvrdenie TG odstránenia sa nepodarilo uložiť.');}
        finally{state.adminActivityActionBusy=false;}
        return;
      }
      if(action==='clear-telemetry'){
        if(state.adminActivityActionBusy)return;
        if(!window.confirm('ZMAZAŤ históriu prihlásení a obnovení stránky všetkých používateľov? Účty, platnosti, TG fronta a bezpečnostný audit zostanú zachované.'))return;
        state.adminActivityActionBusy=true;actionNode.disabled=true;
        try{
          const result=await BlinqAuth.adminClearTelemetry();
          await loadAdminUsers(true);
          showStatus(`Vymazaných ${result.deleted||0} záznamov návštevnosti.`);
        }catch(error){showStatus(error.message||'Históriu návštevnosti sa nepodarilo vymazať.');}
        finally{state.adminActivityActionBusy=false;}
        return;
      }
      if(action==='clear-activity'){
        if(state.adminActivityActionBusy)return;
        if(!window.confirm('ZMAZAŤ VŠETKY operačné udalosti účtov vrátane histórie e-mailov a prechodov na ROOKIE? Účty a bezpečnostný audit zostanú zachované.'))return;
        state.adminActivityActionBusy=true;actionNode.disabled=true;
        try{const result=await BlinqAuth.adminClearAccountActivity();state.adminActivity=null;await loadAdminAccountActivity(true);showStatus(`Vymazaných ${result.deleted||0} udalostí.`);}
        catch(error){showStatus(error.message||'Log sa nepodarilo vymazať.');}
        finally{state.adminActivityActionBusy=false;}
        return;
      }
      if(action==='project-create'){
        actionNode.disabled=true;
        try{
          const index=(state.adminProjectGroups||[]).length+1;
          const palette=['blue','orange','purple','green','teal','pink','gray'];
          const saved=await BlinqAuth.adminCreateProjectGroup({name:`Projekt ${index}`,description:'',color:palette[(index-1)%palette.length],capacity:10,total_cost_cents:0,currency:'EUR',payment_note:'',entry_mode:'open',join_deadline:'',active:true});
          state.adminProjectGroupId=String(saved.id||'');state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Nová projektová skupina bola vytvorená.');
        }catch(error){showStatus(error?.message||'Skupinu sa nepodarilo vytvoriť.');actionNode.disabled=false;}
        return;
      }
      if(action==='project-select'){state.adminProjectGroupId=String(actionNode.dataset.projectId||'');rerenderAdmin();return;}
      if(action==='project-delete'){
        const group=(state.adminProjectGroups||[]).find(row=>String(row.id)===String(state.adminProjectGroupId));if(!group)return;
        if(!window.confirm(`Zmazať projektovú skupinu „${group.name}“? Vyhodnotené INFO výsledky zostanú v histórii INFO, no skupina a členstvo sa odstránia.`))return;
        actionNode.disabled=true;
        try{await BlinqAuth.adminDeleteProjectGroup(group.id);state.adminProjectGroupId='';state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Projektová skupina bola zmazaná.');}
        catch(error){showStatus(error?.message||'Skupinu sa nepodarilo zmazať.');actionNode.disabled=false;}
        return;
      }
      if(action==='project-member-add'){
        const groupId=String(state.adminProjectGroupId||''),userId=String($('adminProjectMemberSelect')?.value||'');if(!groupId||!userId)return;
        actionNode.disabled=true;
        try{await BlinqAuth.adminAddProjectMember(groupId,userId);state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Používateľ bol pridaný do projektu.');}
        catch(error){showStatus(error?.message||'Používateľa sa nepodarilo pridať.');actionNode.disabled=false;}
        return;
      }
      if(action==='project-request-approve'){
        const groupId=String(state.adminProjectGroupId||''),userId=String(actionNode.dataset.projectUser||'');if(!groupId||!userId)return;
        actionNode.disabled=true;
        try{await BlinqAuth.adminAddProjectMember(groupId,userId);state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Žiadosť bola schválená a používateľ je členom projektu.');}
        catch(error){showStatus(error?.message||'Žiadosť sa nepodarilo schváliť.');actionNode.disabled=false;}
        return;
      }
      if(action==='project-request-reject'){
        const groupId=String(state.adminProjectGroupId||''),userId=String(actionNode.dataset.projectUser||'');if(!groupId||!userId)return;
        actionNode.disabled=true;
        try{await BlinqAuth.adminRemoveProjectMember(groupId,userId);state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Žiadosť bola zamietnutá.');}
        catch(error){showStatus(error?.message||'Žiadosť sa nepodarilo zamietnuť.');actionNode.disabled=false;}
        return;
      }
      if(action==='project-member-remove'){
        const groupId=String(state.adminProjectGroupId||''),userId=String(actionNode.dataset.projectUser||'');if(!groupId||!userId)return;
        actionNode.disabled=true;
        try{await BlinqAuth.adminRemoveProjectMember(groupId,userId);state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Používateľ bol odstránený z projektu.');}
        catch(error){showStatus(error?.message||'Používateľa sa nepodarilo odstrániť.');actionNode.disabled=false;}
        return;
      }
      if(action==='insight-image-remove'){
        window.BlinqInsightMedia.remove(actionNode);return;
      }
      if(action==='insight-message-add'){
        const form=$('adminInsightForm'),list=form?.querySelector('.admin-insight-message-list');if(!form||!list)return;
        const count=list.querySelectorAll('[data-insight-message]').length;if(count>=5)return;
        list.insertAdjacentHTML('beforeend',adminInsightMessageHtml(count));syncAdminInsightBatchComposer(form);
        list.lastElementChild?.querySelector('[data-insight-title]')?.focus();return;
      }
      if(action==='insight-message-remove'){
        const form=$('adminInsightForm'),block=actionNode.closest('[data-insight-message]');if(!form||!block)return;
        if(form.querySelectorAll('[data-insight-message]').length<=1)return;
        window.BlinqInsightMedia.dispose(block);block.remove();syncAdminInsightBatchComposer(form);return;
      }
      if(action==='info-result-set'){
        const id=String(actionNode.dataset.insightId||''),outcome=String(actionNode.dataset.infoOutcome||'').toLowerCase();
        if(!id||!['win','loss','void'].includes(outcome))return;
        actionNode.disabled=true;
        try{
          const saved=await BlinqAuth.adminSettleInfoResult(id,outcome);
          const rest=(state.adminInfoResults||[]).filter(row=>String(row.source_id)!==id);
          state.adminInfoResults=[saved,...rest];
          rerenderAdmin();showStatus(`INFO bet bol označený ako ${outcome.toUpperCase()}.`);
        }catch(error){showStatus(error.message||'INFO výsledok sa nepodarilo uložiť.');actionNode.disabled=false;}
        return;
      }
      if(action==='history-retention-save'){
        const kind=String(actionNode.dataset.historyKind||'');
        if(!['info','comeback','set2'].includes(kind))return;
        const hours=Number(host.querySelector('[data-history-hours="'+kind+'"]')?.value);
        if(![0,24,48,72,168,336,720].includes(hours))return;
        actionNode.disabled=true;
        try{
          const saved=await BlinqAuth.adminHistoryRetention(kind,hours);
          const checked=await BlinqAuth.adminHistoryRetention();
          if(saved?.retention_hours!==hours||checked?.settings?.[kind]!==hours)throw new Error('Nastavenie sa neuložilo alebo sa nedá overiť.');
          state.adminHistoryRetention=checked.settings;
          showStatus('Uchovávanie '+kind.toUpperCase()+' je uložené a overené. Automatické čistenie kontroluje externý LIVE worker (najviac raz za 6 hodín).');
          rerenderAdmin();
        }catch(error){showStatus(error.message||'Nepodarilo sa uložiť uchovávanie.');actionNode.disabled=false;}
        return;
      }
      if(action==='history-delete-all'||action==='history-delete-older'){
        const kind=String(actionNode.dataset.historyKind||'');
        if(!['info','comeback','set2'].includes(kind))return;
        const all=action==='history-delete-all',mode=all?'all':'older_than_24h';
        const label={info:'INFO',comeback:'Comeback',set2:'2. set'}[kind];
        const description=all?'všetky správy a výsledky':'správy a výsledky staršie ako 24 hodín';
        if(!window.confirm('Natrvalo vymazať '+description+' v kategórii '+label+'? Ostatné kategórie zostanú zachované.'))return;
        if(window.prompt('Potvrď zadaním VYMAZAŤ '+label.toUpperCase())!=='VYMAZAŤ '+label.toUpperCase())return;
        actionNode.disabled=true;
        try{
          const result=await BlinqAuth.adminCleanupHistory(kind,mode);
          if(!result||result.kind!==kind)throw new Error('Server nepotvrdil rozsah čistenia.');
          state.adminInsights=null;state.adminInfoResults=null;state.adminLiveResults=null;
          await Promise.all([loadAdminInsights(true),loadAdminInfoResults(true),loadAdminLiveResults(true)]);
          showStatus(label+': zmazaných '+result.deleted_messages+' správ a '+result.deleted_results+' výsledkov'+(result.failed?' · nezmazaných '+result.failed:'')+'.');
          rerenderAdmin();
        }catch(error){showStatus(error.message||'Čistenie histórie zlyhalo.');actionNode.disabled=false;}
        return;
      }
      if(action==='info-retention-save'){
        const days=Number($('adminInfoRetentionDays')?.value||0);
        try{const result=await BlinqAuth.adminInfoResultRetention(days);state.adminInfoRetentionDays=Number(result.retention_days)||0;showStatus('Lehota uchovávania INFO výsledkov uložená.');rerenderAdmin();}
        catch(error){showStatus(error.message||'Lehotu sa nepodarilo uložiť.');}return;
      }
      if(action==='info-results-delete-all'){
        if(!window.confirm('Naozaj zmazať VŠETKY vyhodnotené INFO výsledky? Ide o trvalý zásah do histórie INFO výsledkov.'))return;
        const typed=window.prompt('Pre potvrdenie napíš DELETE ALL');
        if(typed!=='DELETE ALL')return;
        try{const result=await BlinqAuth.adminDeleteAllInfoResults();state.adminInfoResults=null;await loadAdminInfoResults(true);showStatus('Zmazaných '+result.deleted+' INFO výsledkov'+(result.failed?' · '+result.failed+' chýb':'')+'.');}
        catch(error){showStatus(error.message||'Hromadné mazanie zlyhalo.');}return;
      }
      if(action==='info-result-delete'){
        const id=String(actionNode.dataset.infoResultId||'');if(!id)return;
        if(!window.confirm('Zmazať toto vyhodnotenie INFO betu? Pôvodná INFO správa zostane zachovaná.'))return;
        actionNode.disabled=true;
        try{
          const removed=await BlinqAuth.adminDeleteInfoResult(id);
          if(!removed?.deleted)throw new Error('INFO výsledok sa nenašiel alebo už bol zmazaný.');
          state.adminInfoResults=(state.adminInfoResults||[]).filter(row=>String(row.id)!==id);
          rerenderAdmin();showStatus('INFO výsledok bol odstránený.');
        }catch(error){showStatus(error.message||'INFO výsledok sa nepodarilo odstrániť.');actionNode.disabled=false;}
        return;
      }
      if(action==='insight-new'){state.adminInsightEditingId='';state.adminInsightsView='messages';rerenderAdmin();return;}
      if(action==='insight-edit'){state.adminInsightEditingId=String(actionNode.dataset.insightId||'');state.adminInsightsView='messages';rerenderAdmin();return;}
      if(action==='insight-delete'){
        const id=String(actionNode.dataset.insightId||'');
        if(!id)return;
        if(!window.confirm('Zmazať tento LIVE / INFO zápis? Automatické LIVE zápisy sa po odstránení už neobnovia. Výsledok zápasu sa tým nevymaže.'))return;
        actionNode.disabled=true;
        try{
          const removed=await BlinqAuth.adminDeleteInsight(id);
          if(!removed?.deleted)throw new Error('Zápis sa nenašiel alebo už bol zmazaný.');
          state.adminInsightEditingId='';
          state.adminInsights=(state.adminInsights||[]).filter(item=>String(item.id)!==id);
          state.insights=(state.insights||[]).filter(item=>String(item.id)!==id);
          renderInsightBell();renderInsightDrawer();rerenderAdmin();
          showStatus('Zápis bol odstránený.');
        }catch(error){showStatus(error.message||'Zápis sa nepodarilo odstrániť.');actionNode.disabled=false;}
        return;
      }
      if(action==='live-result-delete'){
        const id=String(actionNode.dataset.liveResultId||'');
        const found=(state.adminLiveResults||[]).find(row=>String(row.id)===id);
        if(!found||!['set2','comeback'].includes(found.kind))return;
        if(!window.confirm(`Zmazať výsledok ${found.kind==='set2'?'2. set':'Comeback'} – ${found.title||found.event_id}? Samotný LIVE zápis zostane zachovaný.`))return;
        actionNode.disabled=true;
        try{
          const removed=await BlinqAuth.adminDeleteLiveResult(id);
          if(!removed?.deleted)throw new Error('Výsledok sa nenašiel alebo už bol zmazaný.');
          state.adminLiveResults=state.adminLiveResults.filter(item=>String(item.id)!==id);
          if(Array.isArray(state.userLiveRadarStatus?.results))
            state.userLiveRadarStatus.results=state.userLiveRadarStatus.results.filter(item=>String(item.id)!==id);
          renderInsightDrawer();rerenderAdmin();
          showStatus('LIVE výsledok bol natrvalo odstránený.');
        }catch(error){showStatus(error.message||'Výsledok sa nepodarilo odstrániť.');actionNode.disabled=false;}
        return;
      }
      if(action==='insight-audience-preset'){const form=$('adminInsightForm');if(!form)return;const preset=String(actionNode.dataset.audiencePreset||'all'),wanted=new Set(adminAudiencePresetLevels(preset)),live=String($('adminInsightType')?.value||'vip')==='alert',cfg=notificationAudienceConfig(),allowed=new Set(live?membershipLevelsFrom(cfg.live_min_level):(cfg.editable_levels||membershipHierarchy));form.querySelectorAll('input[name="insight_level"]').forEach(node=>{node.checked=!node.disabled&&wanted.has(node.value)&&allowed.has(node.value);});return;}
      if(action==='save-info-access'){const value=String($('adminInfoMinLevel')?.value||'rookie').toLowerCase();state.ui.notifications=state.ui.notifications||{};state.ui.notifications.info_min_level=membershipHierarchy.includes(value)?value:'rookie';state.ui.notifications.info_default_levels=membershipLevelsFrom(state.ui.notifications.info_min_level);const saved=await publishUiConfig();if(saved!==false)showStatus(`Predvolené INFO publikum bolo nastavené od ${publicPlanLabel(state.ui.notifications.info_min_level,state.ui?.plans?.[state.ui.notifications.info_min_level]?.label||'')}.`);return;}
      if(action==='save-live-access'){const value=String($('adminLiveMinLevel')?.value||'elite').toLowerCase();state.ui.notifications=state.ui.notifications||{};state.ui.notifications.live_min_level=membershipHierarchy.includes(value)?value:'elite';state.ui.notifications.default_min_level=state.ui.notifications.live_min_level;state.ui.notifications.default_levels=membershipLevelsFrom(state.ui.notifications.live_min_level);const allowedHistory=new Set(state.ui.notifications.default_levels);const history=state.ui.notifications.live_history||{};for(const kind of ['comeback','set2']){if(Array.isArray(history?.[kind]?.levels))history[kind].levels=history[kind].levels.filter(level=>allowedHistory.has(level));}state.ui.notifications.live_history=history;const saved=await publishUiConfig();if(saved!==false)showStatus(`LIVE prístup bol nastavený od ${String(upgradePlanLabel(state.ui.notifications.live_min_level)||state.ui.notifications.live_min_level).replace(/^BlinQ\s+/i,'').toUpperCase()}.`);return;}
      if(action==='save-live-history-access'){
        const hours=value=>[0,24,48,72].includes(Number(value))?Number(value):72;
        const levels=kind=>[...host.querySelectorAll(`[data-live-history-level="${kind}"]:checked`)].map(node=>String(node.value||'').toLowerCase()).filter(level=>membershipHierarchy.includes(level));
        state.ui.notifications=state.ui.notifications||{};
        state.ui.notifications.live_history={
          comeback:{levels:levels('comeback'),hours:hours($('adminLiveHistoryComebackHours')?.value)},
          set2:{levels:levels('set2'),hours:hours($('adminLiveHistorySet2Hours')?.value)}
        };
        const saved=await publishUiConfig();
        if(saved!==false)showStatus('Prístup k LIVE histórii bol uložený.');
        return;
      }
      if(action==='live-radar-scan'){if(state.adminLiveRadarLoading)return;state.adminLiveRadarLoading=true;state.adminLiveRadarStatus=null;rerenderAdmin();try{const result=await BlinqAuth.adminLiveRadar(true,true);state.adminLiveRadarStatus={...result,ok:true,new_alerts:Number(result?.created)||0};state.adminInsights=null;await loadAdminInsights(true);await loadInsights(true);showStatus(`LIVE Radar: ${Number(result?.signals?.length??result?.signals)||0} signálov · ${Number(result?.created)||0} nových upozornení.`);}catch(error){state.adminLiveRadarStatus={error:error.message||'LIVE Radar sa nepodarilo spustiť.'};showStatus(state.adminLiveRadarStatus.error);}finally{state.adminLiveRadarLoading=false;rerenderAdmin();}return;}
      if(action==='calibration-refresh'){loadAdminCalibration(true);return;}
      if(action==='model-lab-refresh'){loadAdminModelLab();return;}
      if(action==='model-factory-promote'){
        const source_tag=document.getElementById('admin-production-candidate')?.value||'';
        if(!source_tag)return;
        const approval=await confirmAdminModelOperation('Tento krok zmení produkčný model. Kalibrácia a shadow podmienky sa môžu preskočiť; kontrola modelu a návratu zostáva povinná.',source_tag);
        if(!approval)return;
        loadAdminModelLab('promote_production',false,{source_tag,...approval,calibration_override:true});return;
      }
      if(action==='model-factory-next'){
        if(state.adminModelLabBusy||state.adminTrainingBusy)return;
        const next=String(actionNode.dataset.factoryNext||'');
        if(next==='prepare_inputs'){
          if(state.adminModelLab?.can_start!==true||state.adminTraining?.can_start!==true){
            showStatus('Prípravu dát zatiaľ blokuje ochranná fronta. Obnov stav.');return;
          }
          if(!await confirmAdminModelOperation('Pripraviť a nezávisle skontrolovať aktuálne ATP/WTA dáta v CDB? Tréning sa tým ešte nespustí.'))return;
          loadAdminModelLab('prepare_inputs');return;
        }
        if(next==='train_candidate'){
          if(state.adminModelLab?.can_start!==true||state.adminTraining?.can_start!==true){
            showStatus('Tréning zatiaľ blokuje ochranná fronta. Obnov stav.');return;
          }
          const profile=document.getElementById('admin-training-profile')?.value||state.adminTrainingProfile||'top-7.2.1';
          if(!['standard','top-7.2.1','accuracy-7.2.2'].includes(profile))return;
          if(!await confirmAdminModelOperation('Spustiť chránený tréning nového kandidáta? '+(profile==='standard'?'Model sa uloží bez auto-shadow.':'Shadow aktivácia sa vykoná iba po úspešných nezávislých kontrolách.')+' Produkčný champion zostane nezmenený.'))return;
          loadAdminTraining(true,profile);return;
        }
        return;
      }
      if(action==='model-lab-research-shadow'){
        const source_tag=document.getElementById('admin-model-lab-research-candidate')?.value||'';
        const lab=state.adminModelLab, training=state.adminTraining;
        const candidate=(lab?.candidates||[]).find(c=>c.tag===source_tag&&
          /^[0-9a-f]{64}$/.test(String(c.sha256||''))&&
          c.sha256!==lab.active_sha256&&c.sha256!==lab.champion_sha256);
        if(!candidate||lab?.can_start!==true||training?.can_start!==true||
           state.adminModelLabBusy||state.adminTrainingBusy){
          showStatus('Výskumný shadow nie je pripravený. Obnov stav a vyber platný nemenný model.');return;
        }
        if(!await confirmAdminModelOperation(
          'Spustiť výskumný prospective-only shadow kandidáta '+source_tag+
          '? Offline kvalita nie je týmto schválená. Požiadavka použije presné SHA a existujúci globálny lock; champion a verejné tipy zostávajú nezmenené.'))return;
        loadAdminModelLab('activate_shadow',false,{source_tag,prospective_only:true});return;
      }
      if(action==='model-lab-start'){
        const operation=String(actionNode.dataset.modelLabOperation||'');
        if(!['prepare_inputs','refresh_champion_inputs','import_drive','refresh_tests','audit_shadow','activate_shadow'].includes(operation))return;
        if(operation==='refresh_champion_inputs'){
          if(state.adminModelLabBusy||state.adminTrainingBusy){showStatus('Model Lab práve spracúva inú operáciu.');return;}
          const readyNow=()=>state.adminModelLab?.can_start===true&&state.adminTraining?.can_start===true&&
            !state.adminTraining?.runs?.some(run=>['queued','in_progress','waiting','pending','requested'].includes(run.status))&&
            /^[0-9a-f]{64}$/.test(String(state.adminModelLab?.feed_sha256||''));
          if(!readyNow()){
            state.adminModelLabMessage='Znovu overujem pripravenosť Model Labu a publikovaný feed…';
            rerenderAdmin();
            const results=await Promise.allSettled([BlinqAuth.adminModelLab(),BlinqAuth.adminModelTraining()]);
            if(results[0].status==='fulfilled')state.adminModelLab=results[0].value;
            if(results[1].status==='fulfilled')state.adminTraining=results[1].value;
            if(results.some(item=>item.status==='rejected')||!readyNow()){
              const reason=results.find(item=>item.status==='rejected')?.reason?.message||
                (!/^[0-9a-f]{64}$/.test(String(state.adminModelLab?.feed_sha256||''))?
                  'Chýba overený SHA-256 feedu. Skontroluj synchronizáciu workeru a API.':
                  state.adminModelLab?.can_start!==true?(state.adminModelLab?.reason||'Stav Model Labu nie je dostupný.'):
                  state.adminTraining?.can_start!==true?(state.adminTraining?.reason||'Tréningová fronta nie je dostupná.'):
                  'Prepočet blokuje aktívna operácia.');
              state.adminModelLabMessage='Prepočet nebol odoslaný: '+String(reason);
              rerenderAdmin();showStatus(state.adminModelLabMessage);return;
            }
            state.adminModelLabMessage='';rerenderAdmin();
          }
          if(!await confirmAdminModelOperation('Znova vypočítať dnešnú ponuku z aktuálnych dát CDB? Použije to dostupnú API kvótu a publikuje novú generáciu predikcií, ale nenatrénuje ani nevymení championa.'))return;
          loadAdminModelLab(operation);return;
        }
        if(operation==='prepare_inputs'&&!await confirmAdminModelOperation('Spustiť read-only kontrolu zdrojových ATP/WTA dát? Nevytvorí produkčný model ani CDB import.'))return;
        if(operation==='activate_shadow'&&!await confirmAdminModelOperation('Aktivovať vybraný model iba v shadow režime? Produkčný champion zostane nezmenený.'))return;
        if(operation==='import_drive'&&!await confirmAdminModelOperation('Spustiť jednu ohraničenú dávku existujúceho Drive importu do CDB?'))return;
        loadAdminModelLab(operation);return;
      }
      if(action==='model-lab-acknowledge'){
        if(!await confirmAdminModelOperation(state.adminModelLab?.operation?.state==='EXPIRED_UNCLAIMED'?'Zrušiť expirovanú read-only požiadavku, ktorú worker neprevzal? Potom môžeš spustiť novú prípravu dát.':'Potvrdiť ukončený neúspešný audit a uvoľniť jeho frontu? Potom ho môžeš spustiť znova. Tento krok nemení dáta ani model.'))return;
        loadAdminModelLab('',true);return;
      }
      if(action==='training-refresh'){loadAdminTraining();return;}
      if(action==='training-start'){
        const profile=document.getElementById('admin-training-profile')?.value||state.adminTrainingProfile||'top-7.2.1';
        const label=profile==='accuracy-7.2.2'?'7.2.2':profile==='top-7.2.1'?'7.2.1':'štandardný';
        if(!await confirmAdminModelOperation('Natrénovať kandidáta '+label+'? '+(profile==='standard'?'Model sa uloží bez aktivácie.':'Po úspešných nezávislých kontrolách sa aktivuje iba v shadow.')+' Produkčný champion sa nemení.'))return;
        loadAdminTraining(true,profile);return;
      }
      if(action==='offer-save'){saveAdminOffer();return;}
      if(action==='shadow-reload'){state.adminShadow=null;state.adminShadowError='';rerenderAdmin();return;}
      if(action==='offer-reload'){state.adminOffer=null;state.adminOfferError='';rerenderAdmin();return;}
      if(action==='collection-refresh'){void loadAdminApiCollection();return;}
      if(action==='diagnostics'){loadAdminDiagnostics(true);return;}
      if(action==='copy-diagnostics'){
        const d=state.adminDiagnostics||{};
        const safe={release:d.release||'',accounts_ready:Boolean(d.accounts_ready),content_storage_ready:Boolean(d.content_storage_ready),auth_provider:d.auth_provider||'',admin_storage:d.admin_storage||'unavailable',firebase_server_configured:Boolean(d.firebase_server_configured),firebase_admin_users:Boolean(d.firebase_admin_users),storage:{backend:d.storage?.backend||'unavailable',azure_configured:Boolean(d.storage?.azure_configured),azure_available:Boolean(d.storage?.azure_available),azure_connection_source:d.storage?.azure_connection_source||'',firestore_available:Boolean(d.storage?.firestore_available)},assets:d.assets||{},services:d.services||{},media_storage:{configured:Boolean(d.media_storage?.configured),available:Boolean(d.media_storage?.available),container:d.media_storage?.container||''},webpush:{enabled:Boolean(d.webpush?.enabled),keys_configured:Boolean(d.webpush?.keys_configured),storage_available:Boolean(d.webpush?.storage_available),subscriptions:d.webpush?.subscriptions??null},live_worker:{configured:Boolean(d.live_worker?.configured),healthy:Boolean(d.live_worker?.healthy),age_seconds:d.live_worker?.age_seconds??null,scanned_at:d.live_worker?.scanned_at||'',live_events:Number(d.live_worker?.live_events||0),candidates:Number(d.live_worker?.candidates||0),signals:Number(d.live_worker?.signals||0),new_alerts:Number(d.live_worker?.new_alerts||0),last_error:d.live_worker?.last_error||''},api_budget:d.api_budget?.available===true?{available:true,window:d.api_budget.window||'',global_spent:Number(d.api_budget.global_spent||0),global_limit:Number(d.api_budget.global_limit||0),global_remaining:Number(d.api_budget.global_remaining||0),spent:{live:Number(d.api_budget.spent?.live||0),match:Number(d.api_budget.spent?.match||0),refresh:Number(d.api_budget.spent?.refresh||0),history:Number(d.api_budget.spent?.history||0)},remaining:{live:Number(d.api_budget.remaining?.live||0),match:Number(d.api_budget.remaining?.match||0),refresh:Number(d.api_budget.remaining?.refresh||0),history:Number(d.api_budget.remaining?.history||0)}}:{available:false},problems:Array.isArray(d.problems)?d.problems:[]};
        const value=JSON.stringify(safe,null,2);
        try{if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(value);else{const ta=document.createElement('textarea');ta.value=value;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove();}showStatus('Bezpečná diagnostika bola skopírovaná. Môžeš ju poslať bez kľúčov a tokenov.');}catch{showStatus('Diagnostiku sa nepodarilo skopírovať.');}
        return;
      }
      if(action==='save-draft')saveDraft();
      else if(action==='load-ui-snapshots')await loadAdminUiHistory();
      else if(action==='preview-ui-snapshot')await previewAdminUiSnapshot(String(actionNode.dataset.uiSnapshotId||''));
      else if(action==='preview-local-ui-draft')previewLocalAdminUiDraft();
      else if(action==='undo-ui-preview'){
        if(state.adminPreRestorePreview){state.ui=clone(state.adminPreRestorePreview);state.adminPreRestorePreview=null;renderAllUiContent();rerenderAdmin();showStatus('Predchádzajúci náhľad bol obnovený.');}
      }
      else if(action==='load-draft')restoreAdminDraft();
      else if(action==='publish-config')await publishUiConfig();
      else if(action==='tg-publish')await publishTelegramConfig();
      else if(action==='tg-bot-queue'){
        const cfg=tgBotConfig();
        if(cfg.enabled!==true||!['top','value','aces'].some(k=>cfg.sections[k]===true)){showStatus('Zapni publisher a vyber kategóriu.');return;}
        if(!window.confirm('Uložiť konfiguráciu a zaradiť jednorazové Telegram odoslanie?'))return;
        const before=cfg.manual_request;
        cfg.manual_request={id:(window.crypto?.randomUUID?.()||('request'+Date.now()+Math.random().toString(36).slice(2))).replace(/-/g,''),created_at:new Date().toISOString()};
        const ok=await publishUiConfig();
        if(ok)showStatus('Požiadavka uložená; doručenie overíš v GitHub Actions.');
        else cfg.manual_request=before;
      }
      else if(action==='export')exportUiConfig();
      else if(action==='reset'){localStorage.removeItem(draftKey());state.ui=clone(state.uiSource);state.selectedElement='HERO_BANNER_1';renderAllUiContent();rerenderAdmin();showStatus('Reset to repository defaults. Publish if you want this reset live.');}
      else if(action==='preview-demo'){state.previewPlan=null;enableDemoBoardPreview();}
      else if(action==='preview'){state.previewPlan=state.adminPlan;renderAllUiContent();setRoute('predictions');showStatus(`Previewing page as ${accessLabel(state.previewPlan)}.`);}
      else if(action==='clear-preview'){state.previewPlan=null;renderAllUiContent();rerenderAdmin();showStatus('Admin preview disabled.');}
      else if(action==='reset-user-password'){const user=state.adminSelectedUser;if(!user)return;const savedEmail=String(user.email||'').trim(),editedEmail=String($('adminUserEmail')?.value||savedEmail).trim();if(!savedEmail){showStatus('Účet nemá uložený e-mail.');return;}if(editedEmail.toLowerCase()!==savedEmail.toLowerCase()){showStatus('Najprv ulož zmenený e-mail a potom pošli link na obnovu hesla.');return;}try{await BlinqAuth.reset(savedEmail);showStatus(`Požiadavka na obnovu hesla bola prijatá pre ${savedEmail}. Stav SMTP sa zobrazuje v logu.`);}catch(error){showStatus(error.message||'Obnovu hesla sa nepodarilo odoslať.');}}
      else if(action==='apply-default-term'){const plan=String($('adminUserPlan')?.value||'');if(!plan){showStatus('Najprv vyber level.');return;}setAdminPlanDefaults(plan,true);}
      else if(action==='extend-default-term'){const plan=String($('adminUserPlan')?.value||'');if(!plan){showStatus('Najprv vyber level.');return;}const cfg=state.ui?.plans?.[plan]||{};if(planIsUnlimited(plan,cfg)){setAdminPlanDefaults(plan,true);showStatus('ROOKIE je bez časového obmedzenia.');return;}adminAddDaysToExpiry(adminDefaultPlanDays());}
      else if(action==='delete-user'){const user=state.adminSelectedUser;if(!user)return;const confirmation=window.prompt(`Naozaj zmazať účet ${user.email||user.id}?\n\nPre potvrdenie napíš DELETE`);if(confirmation!=='DELETE')return;try{await BlinqAuth.adminDeleteUser(user.id);state.adminUsers=(state.adminUsers||[]).filter(row=>row.id!==user.id);state.adminSelectedUser=null;rerenderAdmin();adminApplyUserFilters();showStatus('Účet bol zmazaný.');}catch(error){showStatus(error.message||'Účet sa nepodarilo zmazať.');}}
      else if(action==='refresh-users'){await loadAdminUsers(true);await loadAdminAccountActivity(true);}
      else if(action==='login-today'||action==='clear-login-date'){const f=adminUserFilterState();f.loginDate=action==='login-today'?'today':'';const input=$('adminUserLoginDate');if(input)input.value=f.loginDate;adminApplyUserFilters();}
      else if(action==='reset-user-filters'){state.adminUserFilters={q:'',plan:'all',status:'all',sort:'email',loginDate:''};rerenderAdmin();adminApplyUserFilters();}
      else if(action==='copy-tg-nicks'){const nicks=adminFilteredUsers().map(u=>String(u.telegram_nick||'').trim()).filter(Boolean);const text=nicks.join('\n');if(!text){showStatus('V aktuálnom filtri nie sú žiadne Telegram nicky.');return;}try{if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(text);else{const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();document.execCommand('copy');ta.remove();}showStatus(`Skopírovaných ${nicks.length} Telegram nickov.`);}catch{showStatus('Telegram nicky sa nepodarilo skopírovať.');}}
    };
    host.onchange=async event=>{
      if(event.target?.id==='admin-training-profile'){state.adminTrainingProfile=event.target.value;return;}
      if(event.target?.matches('[data-insight-title-preset]')){
        syncAdminInsightTitle(event.target.closest('[data-insight-message]'));
        return;
      }
      if(event.target?.id==='adminTelemetryRetention'){
        const days=Number(event.target.value);
        if(!window.confirm(`Nastaviť uchovávanie prihlásení a obnovení na ${days} dní? Staršie údaje sa hneď odstránia.`)){rerenderAdmin();return;}
        event.target.disabled=true;
        try{
          const result=await BlinqAuth.adminSetTelemetryRetention(days);
          state.adminTelemetry={settings:result.settings};
          await loadAdminUsers(true);
          showStatus(`História návštevnosti: ${days} dní · vymazané ${result.deleted||0} starších záznamov.`);
        }catch(error){showStatus(error.message||'Nepodarilo sa nastaviť uchovávanie návštevnosti.');rerenderAdmin();}
        return;
      }
      if(event.target?.id==='adminActivityRetention'){
        const days=Number(event.target.value);
        if(!window.confirm(`Nastaviť uchovávanie na ${days} dní? Staršie udalosti sa odstránia z operačného logu.`)){rerenderAdmin();return;}
        event.target.disabled=true;
        try{const result=await BlinqAuth.adminSetAccountActivityRetention(days);state.adminActivity=null;await loadAdminAccountActivity(true);showStatus(`Uchovávanie: ${days} dní · odstránené ${result.deleted||0} starších udalostí.`);}
        catch(error){showStatus(error.message||'Nastavenie uchovávania sa nepodarilo uložiť.');rerenderAdmin();}
        return;
      }
      const t=event.target;
      if(t.dataset.tgBotDay!==undefined){
        const cfg=tgBotConfig(),days=new Set(cfg.schedule.weekdays||[]),n=Number(t.dataset.tgBotDay);
        if(t.checked)days.add(n);else days.delete(n);
        cfg.schedule.weekdays=[...days].sort((a,b)=>a-b);
        showStatus('Rozvrh je v koncepte. Klikni Publikovať.');return;
      }
      if(t.dataset.tgBotField){
        const cfg=tgBotConfig(),field=t.dataset.tgBotField;
        const value=t.type==='checkbox'?t.checked:(field==='max_per_section'?Number(t.value):t.value);
        if(field.startsWith('sections.'))cfg.sections[field.slice(9)]=value;
        else if(field.startsWith('schedule.'))cfg.schedule[field.slice(9)]=value;
        else cfg[field]=value;
        showStatus('Telegram nastavenie je v koncepte. Klikni Publikovať.');return;
      }
      if(t.dataset.adminTestCheck){const chosen=new Set(state.adminTestSelected||[]);if(t.checked)chosen.add(t.dataset.adminTestCheck);else chosen.delete(t.dataset.adminTestCheck);state.adminTestSelected=[...chosen];rerenderAdmin();return;}
      if(t.dataset.adminTestFilter){adminTestFilter()[t.dataset.adminTestFilter]=String(t.value||'');state.adminTestPage=0;rerenderAdmin();return;}
      if(t.hasAttribute('data-admin-test-size')){state.adminTestSize=[50,100].includes(Number(t.value))?Number(t.value):50;state.adminTestPage=0;rerenderAdmin();return;}
      if(t.dataset.tgField){const cfg=state.ui.telegram_groups=state.ui.telegram_groups||{schema:1,enabled:true,groups:[]};cfg[t.dataset.tgField]=t.type==='checkbox'?t.checked:t.value;renderTelegramGroupsPanel();return;}
      if(t.dataset.tgGroupField){const card=t.closest('[data-tg-index]'),index=Number(card?.dataset.tgIndex),cfg=state.ui.telegram_groups=state.ui.telegram_groups||{schema:1,enabled:true,groups:[]},group=Array.isArray(cfg.groups)?cfg.groups[index]:null;if(group){group[t.dataset.tgGroupField]=t.type==='checkbox'?t.checked:t.value;renderTelegramGroupsPanel();}return;}
      const uf=adminUserFilterState();
      if(t.id==='adminUserLevelFilter'){uf.plan=t.value;adminApplyUserFilters();return;}
      if(t.id==='adminUserStatusFilter'){uf.status=t.value;adminApplyUserFilters();return;}
      if(t.id==='adminUserCreatedDate'){uf.createdDate=t.value;adminApplyUserFilters();return;}
      if(t.id==='adminUserLoginDate'){uf.loginDate=t.value;adminApplyUserFilters();return;}
      if(t.id==='adminUserSort'){uf.sort=t.value;rerenderAdmin();adminApplyUserFilters();return;}
      if(t.id==='adminPlanSelect'){state.adminPlan=t.value;rerenderAdmin();return;}
      if(t.dataset.adminHeroCount!==undefined){const count=Math.max(1,Math.min(5,Number(t.value)||1));state.ui.hero_banner=state.ui.hero_banner||{};state.ui.hero_banner.enabled=true;state.ui.hero_banner.slot_count=count;state.ui.hero_banner.auto_rotate=count>1;state.ui.hero_banner.show_dots=count>1;state.ui.hero_banner.pause_on_hover=true;[1,2,3,4,5].forEach(i=>{const slot=elements()?.[`HERO_BANNER_${i}`];if(slot){slot.content=slot.content||{};slot.content.enabled=i<=count;}});state.heroIndex=0;state.adminPreviewIndex=0;renderAllUiContent();rerenderAdmin();return;}
      if(t.dataset.adminHeroSeconds!==undefined){state.ui.hero_banner=state.ui.hero_banner||{};state.ui.hero_banner.rotation_seconds=Math.max(3,Math.min(10,Number(t.value)||6));renderHeroBanner();rerenderAdmin();return;}
      if(t.dataset.adminHeroRotate!==undefined){state.ui.hero_banner=state.ui.hero_banner||{};state.ui.hero_banner.auto_rotate=t.checked;renderHeroBanner();rerenderAdmin();return;}
      if(t.dataset.adminHeroDots!==undefined){state.ui.hero_banner=state.ui.hero_banner||{};state.ui.hero_banner.show_dots=t.checked;renderHeroBanner();rerenderAdmin();return;}
      const simpleBanner=t.closest('[data-simple-banner]');
      if(simpleBanner&&t.dataset.simpleBannerField){const id=simpleBanner.dataset.simpleBanner,item=elements()?.[id];if(item){item.content=item.content||{};const field=t.dataset.simpleBannerField;item.content[field]=t.type==='checkbox'?t.checked:/_shadow_strength$/.test(field)?Math.max(0,Math.min(10,Number(t.value)||0)):/((?:_size|_x|_y|_width|_zoom))$/.test(field)?Number(t.value):t.value;state.adminPreviewPinnedId=id;state.adminPreviewPaused=true;renderAllUiContent();rerenderAdmin();}return;}
      if(t.dataset.adminKpiPeriodIndex!==undefined){
        const index=Number(t.dataset.adminKpiPeriodIndex);
        if(!Number.isInteger(index)||index<0||index>=dashboardKpiDefaults.length)return;
        state.ui.dashboard=state.ui.dashboard||{};
        const settings=dashboardKpiCaptionSettings();
        settings[index]=Boolean(t.checked);
        state.ui.dashboard.kpi_period_visibility=settings;
        renderDashboardKpis();
        rerenderAdmin();
        showStatus('Dashboard setting · text obdobia je v koncepte. Klikni Publikovať.');
        return;
      }
      if(t.dataset.adminKpiToggle){
        const field=t.dataset.adminKpiToggle;
        if(field!=='fourth_card_enabled')return;
        state.ui.dashboard=state.ui.dashboard||{};
        state.ui.dashboard[field]=Boolean(t.checked);
        renderDashboardKpis();
        rerenderAdmin();
        showStatus('Dashboard setting · prepínač je v koncepte. Potvrď tlačidlom Publikovať.');
        return;
      }
      if(t.dataset.adminKpiIndex!==undefined&&t.dataset.adminKpiField){
        const index=Number(t.dataset.adminKpiIndex),field=t.dataset.adminKpiField;
        if(!Number.isInteger(index)||index<0||index>=dashboardKpiDefaults.length)return;
        const cards=dashboardKpiSettings();
        const current=cards[index];
        if(field==='metric'&&dashboardKpiAllowed[t.value]){
          const metric=t.value,valid=dashboardKpiAllowed[metric];
          cards[index]={metric,period:valid.includes(current.period)?current.period:valid[0]};
        }else if(field==='period'&&dashboardKpiAllowed[current.metric]?.includes(t.value)){
          cards[index]={...current,period:t.value};
        }else return;
        state.ui.dashboard=state.ui.dashboard||{};
        state.ui.dashboard.kpi_cards=cards;
        rerenderAdmin();
        showStatus('Dashboard setting · zmena je v koncepte. Klikni Publikovať.');
        return;
      }
      if(t.dataset.dashboardGlobalField){state.ui.dashboard=state.ui.dashboard||{};let value=t.type==='checkbox'?t.checked:Number(t.value);state.ui.dashboard[t.dataset.dashboardGlobalField]=value;state.dashboardVisibility=null;renderAllUiContent();rerenderAdmin();return;}
      if(t.dataset.adminMarketExcludeStats!==undefined){
        const tab=String(t.dataset.adminMarketExcludeStats||'');
        if(!Object.hasOwn(STATS_MARKET_TABS,tab))return;
        const cfg=state.ui?.dashboard?.daily_hub?.tabs?.[tab];
        if(!cfg||cfg.enabled===false)return;
        cfg.exclude_from_stats=Boolean(t.checked);
        renderAllUiContent();rerenderAdmin();
        showStatus(`${dailyHubTabLabel(tab)} · ${t.checked?'vylúčené zo STATS':'zahrnuté do STATS'} · platí pre všetky levely po Publikovať.`);
        return;
      }
      if(t.dataset.adminHubGlobalField){
        const tab=t.dataset.adminHubTab;
        const hub=state.ui.dashboard.daily_hub=state.ui.dashboard.daily_hub||{enabled:true,default_tab:'daily',preview_rows:10,expand_rows:20,tabs:{}};
        const tc=hub.tabs[tab]=hub.tabs[tab]||{enabled:true,plans:{}};
        tc[t.dataset.adminHubGlobalField]=t.type==='checkbox'?t.checked:t.value;
        renderAllUiContent();rerenderAdmin();
        if(tab==='prime'){
          showStatus(tc.enabled===false
            ?'ACCA vypnutá: záložka aj prísun ACCA zápasov do STATS sú vypnuté. Klikni Publikovať.'
            :'ACCA zapnutá: STATS rešpektujú aj samostatný prepínač vylúčenia. Klikni Publikovať.');
        }else{
          showStatus(`${dailyHubTabLabel(tab)} · ${tc.enabled===false?'vypnuté':'zapnuté'} globálne.`);
        }
        return;
      }
      if(t.dataset.adminHubField){if(!membershipHierarchy.includes(state.adminPlan))return;const tab=t.dataset.adminHubTab,hub=state.ui.dashboard.daily_hub=state.ui.dashboard.daily_hub||{enabled:true,default_tab:'daily',preview_rows:10,expand_rows:20,tabs:{}};hub.tabs=hub.tabs||{};const tc=hub.tabs[tab]=hub.tabs[tab]||{enabled:true,plans:{}};tc.plans=tc.plans||{};const rule=tc.plans[state.adminPlan]=tc.plans[state.adminPlan]||{visible_rows:0,blur_remaining:true,tab_enabled:true,see_all:false,selection_mode:'first',display_state:'active',row_overrides:{}};let value=t.type==='checkbox'?t.checked:t.value;if(t.dataset.adminHubField==='visible_rows'&&String(value).toUpperCase()!=='ALL')value=Number(value);rule[t.dataset.adminHubField]=value;rule.tab_enabled=rule.display_state!=='hidden';if(['blurred','hidden'].includes(String(rule.display_state||'')))rule.see_all=false;if(state.adminPlan==='rookie')tc.plans.trial=clone(rule);renderAllUiContent();rerenderAdmin();return;}
      if(t.dataset.adminHubRowState){if(!membershipHierarchy.includes(state.adminPlan))return;const tab=t.dataset.adminHubTab,position=String(t.dataset.adminHubRowState),hub=state.ui.dashboard.daily_hub=state.ui.dashboard.daily_hub||{tabs:{}};hub.tabs=hub.tabs||{};const tc=hub.tabs[tab]=hub.tabs[tab]||{enabled:true,plans:{}};tc.plans=tc.plans||{};const rule=tc.plans[state.adminPlan]=tc.plans[state.adminPlan]||{};rule.row_overrides=rule.row_overrides&&typeof rule.row_overrides==='object'?rule.row_overrides:{};if(t.value==='active')delete rule.row_overrides[position];else rule.row_overrides[position]=t.value;if(state.adminPlan==='rookie')tc.plans.trial=clone(rule);renderAllUiContent();rerenderAdmin();return;}
      if(t.dataset.adminDisplayAccess!==undefined){
        const id=state.adminPlan,kind=String(t.dataset.adminDisplayAccess);
        if(!membershipHierarchy.includes(id)||!['comparator','results','detail','bracket_analysis'].includes(kind))return;
        if(kind==='results'){
          const item=elements()?.SIDEBAR_RESULTS;
          if(!item)return;
          item.access=item.access||{};item.access[id]=t.checked?'active':'locked';
          if(id==='rookie')item.access.trial=item.access[id];
        }else if(kind==='bracket_analysis'){
          const cfg=bracketAnalysisAccessConfig();
          cfg.plans[id]=Boolean(t.checked);
          state.ui.dashboard=state.ui.dashboard||{};
          state.ui.dashboard.bracket_analysis=cfg;
        }else{
          state.ui.dashboard=state.ui.dashboard||{};
          const cfg=state.ui.dashboard[kind==='comparator'?'comparator':'match_detail']
            =kind==='comparator'?comparatorAccessConfig():matchDetailAccessConfig();
          cfg.plans=cfg.plans||{};cfg.plans[id]=Boolean(t.checked);
          if(id==='rookie')cfg.plans.trial=Boolean(t.checked);
        }
        renderAllUiContent();rerenderAdmin();
        showStatus(`Zobrazenie · ${accessLabel(id)} · ${kind} ${t.checked?'zapnutý':'vypnutý'} · klikni Publikovať.`);
        return;
      }
      if(t.dataset.adminDisplayHistory!==undefined){
        const id=state.adminPlan,value=String(t.value||'all').toLowerCase();
        if(!membershipHierarchy.includes(id)||!['24h','48h','3d','7d','14d','30d','all'].includes(value))return;
        state.ui.dashboard=state.ui.dashboard||{};
        state.ui.dashboard.results_history_window=state.ui.dashboard.results_history_window||{};
        state.ui.dashboard.results_history_window[id]=value;
        if(id==='rookie')state.ui.dashboard.results_history_window.trial=value;
        rerenderAdmin();showStatus(`Zobrazenie · ${accessLabel(id)} · história ${value.toUpperCase()} · klikni Publikovať.`);
        return;
      }
      if(t.dataset.adminDetailSection){const section=String(t.dataset.adminDetailSection||'');const value=String(t.value||'rookie').toLowerCase();if(['statistics','radar','history'].includes(section)&&membershipHierarchy.includes(value)){state.ui.dashboard=state.ui.dashboard||{};const cfg=state.ui.dashboard.match_detail=matchDetailAccessConfig();cfg.sections=cfg.sections||{};cfg.sections[section]=value;showStatus(`Detail zápasu · ${section} od ${String(state.ui?.plans?.[value]?.label||value).replace(/^BlinQ\s+/i,'')} · klikni Publikovať.`);renderAllUiContent();rerenderAdmin();}return;}
      if(t.dataset.adminInactivityField){const cfg=state.ui.account_inactivity=state.ui.account_inactivity||{enabled:true,inactive_days:30,warning_days:7,notify_admin:true,notify_user:true,auto_expire_rookie:true};const field=t.dataset.adminInactivityField;let value=t.type==='checkbox'?t.checked:Number(t.value);if(field==='inactive_days')value=Math.max(14,Math.min(3650,Number(value)||30));if(field==='warning_days')value=Math.max(1,Math.min(Math.max(1,Number(cfg.inactive_days||30)-1),Number(value)||7));cfg[field]=value;if(field==='auto_expire_rookie'&&value===true){cfg.notify_user=true;rerenderAdmin();}if(field==='notify_user'&&cfg.auto_expire_rookie&&value===false){cfg.notify_user=true;rerenderAdmin();showStatus('E-mail používateľovi je pred označením EXPIRED povinný.');return;}showStatus('Kontrola neaktivity · zmena je v koncepte. Klikni Publikovať.');return;}
      if(t.dataset.adminLevelField){const card=t.closest('[data-admin-level-plan]'),id=String(card?.dataset.adminLevelPlan||'').toLowerCase();if(membershipHierarchy.includes(id)){const p=state.ui.plans[id]=state.ui.plans[id]||{};const field=t.dataset.adminLevelField;let value=t.type==='checkbox'?t.checked:t.value;if(id==='rookie'&&field==='enabled')value=true;if(id==='rookie'&&field==='duration_days')value=null;else if(field==='duration_days'){value=value===''?null:Math.max(id==='legend'?180:1,Math.min(3650,Number(value)||30));if(id==='goat'){p.lifetime=false;p.unlimited=false;}}else if(field==='features')value=String(value||'').split(/\r?\n/).map(x=>x.trim()).filter(Boolean);else if(field==='eyebrow')value=String(value||'').slice(0,40);p[field]=value;showStatus(`${String(p.label||id).replace(/^BlinQ\s+/i,'')} · zmena je v koncepte. Klikni Publikovať.`);}return;}
      if(t.dataset.adminAccess){const item=elements()?.[state.selectedElement];if(item){item.access=item.access||{};item.access[t.dataset.adminAccess]=t.value;if(t.dataset.adminAccess==='rookie')item.access.trial=t.value;rerenderAdmin();}return;}
    };
    // Live copy feedback without replacing the selected editor or interrupting typing.
    host.ondragstart=event=>{
      const target=event.target.closest('[data-admin-hub-order-item], [data-admin-order-item]');
      if(!target||!event.dataTransfer)return;
      if(target.matches('[data-admin-order-item]')&&!state.adminNavEditing){event.preventDefault();return;}
      event.dataTransfer.effectAllowed='move';
      event.dataTransfer.setData('text/plain',target.hasAttribute('data-admin-hub-order-item')?'hub:'+target.dataset.adminHubOrderItem:'nav:'+target.dataset.adminOrderItem);
    };
    host.ondragover=event=>{
      if(event.target.closest('[data-admin-hub-order-item],[data-admin-order-item]'))event.preventDefault();
    };
    host.ondrop=event=>{
      const target=event.target.closest('[data-admin-hub-order-item],[data-admin-order-item]');
      const payload=event.dataTransfer?.getData('text/plain')||'';
      if(!target)return;
      if(payload.startsWith('hub:')&&target.hasAttribute('data-admin-hub-order-item')){
        event.preventDefault();
        if(moveDailyHubTab(payload.slice(4),target.dataset.adminHubOrderItem)){renderAllUiContent();rerenderAdmin();}
      }else if(payload.startsWith('nav:')&&state.adminNavEditing&&target.hasAttribute('data-admin-order-item')){
        event.preventDefault();if(moveAdminTab(payload.slice(4),target.dataset.adminOrderItem))rerenderAdmin();
      }
    };
    host.onkeydown=event=>{if(event.target?.id==='adminTestGoPage'&&event.key==='Enter'){event.preventDefault();adminTestAction('go');}};
    host.oninput=event=>{
      const t=event.target,field=t?.dataset?.simpleBannerField;
      if(t?.matches('[data-insight-custom-title]')){
        syncAdminInsightTitle(t.closest('[data-insight-message]'));
        return;
      }
      if(t?.id==='adminActivitySearch'){
        state.adminActivitySearch=t.value;
        const events=host.querySelector('.admin-activity-events');
        if(events)events.innerHTML=renderAdminActivityEventRows();
        return;
      }
      // Preserve URL edits immediately in the admin draft, before blur.
      if(field==='site_mobile_background_url'){
        const wrap=t.closest('[data-simple-banner]'),item=elements()?.[wrap?.dataset?.simpleBanner];
        if(!item)return;
        item.content=item.content||{};
        item.content.site_mobile_background_url=String(t.value||'').trim();
        const image=wrap.querySelector('.admin-page-background-previews img[alt="Náhľad mobilného pozadia"]');
        if(image)image.src=safePhotoUrl(t.value)||'/assets/blinq_mobile_court.webp';
        return;
      }
      const liveFields=['eyebrow','headline','text','button_text','desktop_image_x','desktop_image_y','mobile_image_x','mobile_image_y','desktop_image_fit','mobile_image_fit','desktop_image_zoom','mobile_image_zoom','desktop_text_x','desktop_text_y','desktop_text_width','mobile_text_x','mobile_text_y','mobile_text_width','desktop_headline_size','mobile_headline_size','desktop_text_size','mobile_text_size','desktop_eyebrow_size','mobile_eyebrow_size','desktop_social_x','desktop_social_y','mobile_social_x','mobile_social_y','desktop_social_size','mobile_social_size','desktop_shadow_strength','mobile_shadow_strength'];
      if(!field||!liveFields.includes(field))return;
      const wrap=t.closest('[data-simple-banner]'),item=elements()?.[wrap?.dataset?.simpleBanner];
      if(!item)return;
      item.content=item.content||{};
      item.content[field]=/_shadow_strength$/.test(field)?Math.max(0,Math.min(10,Number(t.value)||0)):/((?:_x|_y|_width|_size|_zoom))$/.test(field)?Number(t.value):t.value;
      state.adminPreviewPinnedId=wrap.dataset.simpleBanner;
      state.adminPreviewPaused=true;
      syncAdminHeroPreview();
      renderHeroBanner();
    };
    startAdminHeroPreview();
    const search=$('adminUserSearch');if(search)search.oninput=()=>{adminUserFilterState().q=search.value;adminApplyUserFilters();};
    adminApplyUserFilters();
    const form=$('adminUserForm');if(form)form.onsubmit=async event=>{event.preventDefault();const user=state.adminSelectedUser;if(!user)return;const message=$('adminUserMessage');message.textContent='Ukladám…';try{
      const email=String($('adminUserEmail')?.value||'').trim(),telegram_nick=String($('adminUserTelegram')?.value||'').trim();if(!email)throw new Error('E-mail je povinný.');
      const existingAdmin=String(user.role||'').toLowerCase()==='admin'||String(user.plan||'').toLowerCase()==='admin',plan=String($('adminUserPlan')?.value||''),rawExpiry=String($('adminUserExpires')?.value||'');
      let role=existingAdmin?'admin':'user',status='expired',expires_at=null,accessPlan=existingAdmin?'':plan;
      if(existingAdmin){status='active';}
      else if(plan==='rookie'){status='active';expires_at=null;}
      else if(plan){if(!rawExpiry)throw new Error('Pre tento level nastav platnosť do.');expires_at=new Date(rawExpiry).toISOString();status=new Date(expires_at).getTime()>Date.now()?'active':'expired';}
      if(plan&&plan!=='rookie'){
        const published=await getJSON('/api/v1/ui-config',{timeoutMs:5000});
        if(published?.runtime_configured!==true||published?.storage_available!==true||
           published?.config_revision!==state.uiPublishedRevision||!state.membershipPublishedPlans?.[plan]){
          throw new Error('Členstvá sa medzičasom zmenili alebo Azure nie je dostupný. Obnov Admin pred uložením plateného levelu.');
        }
      }
      const restoreLegend=plan==='legend'&&status==='active'&&String(user.plan||'').toLowerCase()!=='legend'&&new Date(expires_at).getTime()-Date.now()<180*86400000-5*60000;
      if(restoreLegend&&!window.confirm('LEGEND má štandardne 180 dní. Nastavený dátum je kratší. Potvrď iba obnovu zostávajúcej platnosti podľa pôvodného pridelenia, nie nové 30-dňové členstvo.')){message.textContent='Obnova platnosti bola zrušená.';return;}
      let updated=await BlinqAuth.adminUpdateUserProfile(user.id,{email,telegram_nick});
      const accessPayload={role,plan:accessPlan,status,expires_at};
      if(restoreLegend)accessPayload.restore_legend_remaining_term=true;
      updated=await BlinqAuth.adminUpdateAccess(user.id,accessPayload);
      state.adminUsers=(state.adminUsers||[]).map(row=>row.id===updated.id?updated:row);state.adminSelectedUser=updated;message.textContent='Účet bol uložený.';setTimeout(()=>{rerenderAdmin();adminApplyUserFilters();},300);
    }catch(error){message.textContent=error.message||'Účet sa nepodarilo uložiť.';}};

    const projectForm=$('adminProjectGroupForm');
    if(projectForm){
      projectForm.onsubmit=async event=>{
        event.preventDefault();
        const group=(state.adminProjectGroups||[]).find(row=>String(row.id)===String(state.adminProjectGroupId)),message=$('adminProjectFormStatus');if(!group)return;
        if(message)message.textContent='Ukladám…';
        try{
          const totalEuros=Number($('adminProjectTotalCost')?.value||0);
          const payload={
            name:String($('adminProjectName')?.value||'').trim(),
            description:String($('adminProjectDescription')?.value||'').trim(),
            color:String($('adminProjectColor')?.value||'blue'),
            capacity:Number($('adminProjectCapacity')?.value||10),
            total_cost_cents:Math.max(0,Math.round((Number.isFinite(totalEuros)?totalEuros:0)*100)),
            currency:'EUR',
            payment_note:String($('adminProjectPaymentNote')?.value||'').trim(),
            entry_mode:String($('adminProjectEntryMode')?.value||'open'),
            join_deadline:$('adminProjectJoinDeadline')?.value?new Date($('adminProjectJoinDeadline').value).toISOString():'',
            active:Boolean($('adminProjectActive')?.checked)
          };
          await BlinqAuth.adminUpdateProjectGroup(group.id,payload);
          state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Projektová skupina bola uložená.');
        }catch(error){if(message)message.textContent=error?.message||'Skupinu sa nepodarilo uložiť.';}
      };
      host.querySelectorAll('[data-project-payment-user]').forEach(select=>{
        select.onchange=async()=>{
          const groupId=String(state.adminProjectGroupId||''),userId=String(select.dataset.projectPaymentUser||''),status=String(select.value||'pending');
          select.disabled=true;
          try{await BlinqAuth.adminSetProjectMemberPayment(groupId,userId,status);state.adminProjectGroups=null;await loadAdminProjectGroups(true);showStatus('Stav platby bol uložený.');}
          catch(error){showStatus(error?.message||'Stav platby sa nepodarilo uložiť.');select.disabled=false;}
        };
      });
    }
    const projectMessageForm=$('adminProjectMessageForm');
    if(projectMessageForm){
      projectMessageForm.onsubmit=async event=>{
        event.preventDefault();
        const group=(state.adminProjectGroups||[]).find(row=>String(row.id)===String(state.adminProjectGroupId)),status=$('adminProjectMessageStatus');if(!group)return;
        const title=String($('adminProjectMessageTitle')?.value||'').trim(),body=String($('adminProjectMessageBody')?.value||'').trim(),matchId=String($('adminProjectMessageMatch')?.value||'').trim();
        if(!title||!body){if(status)status.textContent='Doplň nadpis aj správu.';return;}
        if(status)status.textContent='Publikujem…';
        const cfg=notificationAudienceConfig(),levels=(cfg.info_default_levels||membershipHierarchy).filter(level=>membershipHierarchy.includes(level));
        try{
          await BlinqAuth.adminCreateInsight({title,body,match_id:matchId,type:'vip',priority:'normal',audience_mode:'groups',group_ids:[group.id],levels:levels.length?levels:['rookie'],active:true,pinned:false,active_from:'',active_until:adminInsightEndOfDayIso()});
          state.adminInsights=null;await loadAdminInsights(true);await loadInsights(true);
          if(status)status.textContent='Správa bola odoslaná.';projectMessageForm.reset();showStatus(`INFO správa bola odoslaná do skupiny ${group.name}.`);
        }catch(error){if(status)status.textContent=error?.message||'Správu sa nepodarilo odoslať.';}
      };
    }

    const insightForm=$('adminInsightForm');
    if(insightForm){
      const typeSelect=$('adminInsightType'),fromInput=$('adminInsightFrom'),untilInput=$('adminInsightUntil');
      if(typeSelect)typeSelect.onchange=()=>{syncAdminInsightAudienceForType(insightForm,true);syncAdminInsightDefaultExpiry(insightForm);};
      if(fromInput)fromInput.onchange=()=>syncAdminInsightDefaultExpiry(insightForm);
      if(untilInput)untilInput.oninput=()=>{untilInput.dataset.infoAuto='0';};
      syncAdminInsightAudienceForType(insightForm,false);
      syncAdminInsightBatchComposer(insightForm);
      window.BlinqInsightMedia.wire(insightForm);
      insightForm.onsubmit=async event=>{
        event.preventDefault();
        const message=$('adminInsightMessage'),submit=$('adminInsightSubmit');if(message)message.textContent=state.adminInsightEditingId?'Ukladám…':'Publikujem…';
        if(submit)submit.disabled=true;
        try{
          const levels=[...insightForm.querySelectorAll('input[name="insight_level"]:checked')].map(node=>node.value);
          if(!levels.length)throw new Error('Vyber aspoň jeden level.');
          const blocks=[...insightForm.querySelectorAll('[data-insight-message]')];
          if(!blocks.length||blocks.length>5)throw new Error('Naraz môžeš publikovať 1 až 5 správ.');
          const messages=blocks.map((block,index)=>({
            title:String(block.querySelector('[data-insight-title]')?.value||'').trim(),
            body:String(block.querySelector('[data-insight-body]')?.value||'').trim(),
            match_id:String(block.querySelector('[data-insight-match-id]')?.value||'').trim(),
            media_ids:window.BlinqInsightMedia.idsFor(block),
            index:index+1,
          }));
          const tooLong=messages.find(row=>row.title.length>140);
          if(tooLong)throw new Error(`Správa ${tooLong.index}: nadpis môže mať najviac 140 znakov.`);
          const invalid=messages.find(row=>!row.title&&!row.body&&!row.media_ids.length&&!(blocks[row.index-1]?._pendingScreenshots||[]).length);
          if(invalid)throw new Error(`Správa ${invalid.index}: pridaj nadpis, text alebo obrázok.`);
          for(const row of messages){
            const block=blocks[row.index-1];
            row.media_ids=await window.BlinqInsightMedia.upload(block,number=>{
              if(message)message.textContent='Nahrávam obrázok '+number+' v správe '+row.index+'…';
            });
          }
          const shared={
            type:$('adminInsightType').value,priority:$('adminInsightPriority').value,levels,
            link:$('adminInsightLink').value.trim(),link_label:$('adminInsightLinkLabel').value.trim(),
            active:Boolean($('adminInsightActive').checked),pinned:Boolean($('adminInsightPinned').checked),
            active_from:$('adminInsightFrom').value?new Date($('adminInsightFrom').value).toISOString():'',
            active_until:$('adminInsightUntil').value?new Date($('adminInsightUntil').value).toISOString():''
          };
          if(state.adminInsightEditingId){
            const row=messages[0];
            await BlinqAuth.adminUpdateInsight(state.adminInsightEditingId,{...shared,title:row.title,body:row.body,match_id:row.match_id,media_ids:row.media_ids});
            state.adminInsightEditingId='';
            state.adminInsights=null;await loadAdminInsights(true);await loadInsights(true);
            showStatus('BlinQ Insight bol uložený.');
          }else{
            const settled=await Promise.allSettled(messages.map(row=>BlinqAuth.adminCreateInsight({...shared,title:row.title,body:row.body,match_id:row.match_id,media_ids:row.media_ids})));
            const ok=settled.filter(row=>row.status==='fulfilled').length,failed=settled.filter(row=>row.status==='rejected');
            state.adminInsights=null;await loadAdminInsights(true);await loadInsights(true);
            if(failed.length){
              const reason=failed[0]?.reason?.message||'neznáma chyba';
              throw new Error(`Publikované ${ok}/${messages.length}. ${failed.length} správa/y zlyhali: ${reason}`);
            }
            showStatus(messages.length===1?'BlinQ Insight bol publikovaný.':`Publikovaných ${messages.length} samostatných správ naraz.`);
          }
        }catch(error){if(message)message.textContent=error.message||'Publikovanie zlyhalo.';}
        finally{if(submit)submit.disabled=false;}
      };
    }
  }
  function planAvatarHtml(id,p={}){
    const style=String(p.avatar||id||'').toLowerCase(),src=marketingAvatarUrl(style);
    const glyph={rookie:'○',pro:'◇',elite:'✦',goat:'♛',legend:'♛'}[style]||'◇';
    return `<span class="plan-card-avatar plan-${escapeHtml(style)}${src?' has-photo':''}" aria-label="${escapeHtml((p.label||id).toUpperCase())} avatar">${src?`<img src="${escapeHtml(src)}" alt="" loading="lazy">`:`<b aria-hidden="true">${glyph}</b>`}</span>`;
  }
  function planAvatarPairHtml(id,p={}){
    const style=String(p.avatar||id||'').toLowerCase();
    const entry=state.ui?.assets?.account_avatars?.[style]||{};
    const left=avatarAssetSrc(entry.w||entry.default||entry.marketing||'');
    const right=avatarAssetSrc(entry.m||entry.default||entry.marketing||'');
    const unique=[...new Set([left,right].filter(Boolean))];
    if(!unique.length) return planAvatarHtml(id,p);
    return `<span class="plan-avatar-pair plan-${escapeHtml(style)}" aria-hidden="true">${unique.map((src,idx)=>`<span class="plan-avatar-chip${idx===1?' is-back':''}"><img src="${escapeHtml(src)}" alt="" loading="lazy"></span>`).join('')}</span>`;
  }
  function planEyebrowHtml(plan={}){
    const value=Object.prototype.hasOwnProperty.call(plan,'eyebrow')?String(plan.eyebrow??'').trim():'';
    return value?`<small>${escapeHtml(value)}</small>`:'';
  }
  function renderPlanCardsForAccount(){
    const a=state.feed?.account||{},status=String(a.status||'expired').toLowerCase(),current=accountPlan();
    const plans=membershipHierarchy.map(id=>[id,state.ui?.plans?.[id]||{}]);
    return `<div class="account-plan-grid">${plans.map(([id,p])=>{const url=safeExternalUrl(p.url),active=status!=='expired'&&current===id,rookieUnavailable=id==='rookie'&&current!=='rookie'&&status!=='expired',disabled=p.enabled===false,unavailable=!active&&(rookieUnavailable||disabled),restricted=Boolean(p.invite_only||p.verified_only),title=publicPlanLabel(id,p.card_title||p.label||id.toUpperCase()),detail=String(p.description||'').trim();let action='';if(active)action='<span class="membership-current">AKTUÁLNY</span>';else if(unavailable)action=`<span class="membership-unavailable">${escapeHtml(lcopy('Unavailable','Nedostupné','Nedostupné'))}</span>`;else if(id==='rookie'&&status==='expired')action=`<button class="btn btn-primary membership-cta" type="button" data-reactivate-free>${escapeHtml(lcopy('Switch to FREE','Prejsť na FREE','Přejít na FREE'))} →</button>`;else if(restricted){const invite=safeExternalUrl(p.invite_url||p.url);action=invite?`<a class="btn btn-ghost membership-cta invite-only" href="${escapeHtml(invite)}" target="_blank" rel="noopener">${escapeHtml(p.cta_label||'Požiadať o prístup')} →</a>`:`<button class="btn btn-ghost membership-cta invite-only" type="button" data-goat-request>${escapeHtml(p.cta_label||'Požiadať o prístup')}</button>`;}else if(url)action=`<a class="btn btn-primary membership-cta" href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(p.cta_label||'Upgrade')} →</a>`;else action=`<button class="btn btn-primary membership-cta" type="button" data-plan-link-missing="${escapeHtml(id)}">${escapeHtml(p.cta_label||'Upgrade')} →</button>`;return `<article class="membership-card plan-${escapeHtml(id)}${active?' current-plan':''}${restricted?' restricted-plan':''}${unavailable?' is-unavailable-plan':''}"${unavailable?' aria-disabled="true"':''}>${planAvatarPairHtml(id,p)}<div class="membership-card-copy">${planEyebrowHtml(p)}<strong>${escapeHtml(title)}</strong>${detail?`<p>${escapeHtml(detail)}</p>`:''}</div>${restricted&&!unavailable?'<span class="membership-badge">INVITE ONLY</span>':''}${action}</article>`}).join('')}</div>`;
  }
  function renderAccountModal(){
    const a=state.feed?.account||{},status=String(a.status||'expired').toLowerCase(),plan=accountPlan(),planCfg=state.ui?.plans?.[plan]||{},planLabel=plan==='rookie'?publicPlanLabel('rookie'):(a.plan_label||planCfg.label||plan);
    const verified=a.email_verified===true;
    const expiry=status==='lifetime'?'Doživotne':a.expires_at?`${remainingLabel(a.expires_at)} zostáva`:(status==='active'?'Bez časového obmedzenia':'Bez aktívneho prístupu');
    const tg=String(a.telegram_nick||'').trim();
    const plans=membershipHierarchy.map(id=>{
      const p=state.ui.plans[id]||{},url=safeExternalUrl(p.url||''),invite=safeExternalUrl(p.invite_url||p.url||''),current=status!=='expired'&&id===plan,rookieUnavailable=id==='rookie'&&plan!=='rookie'&&status!=='expired',disabled=p.enabled===false,unavailable=!current&&(rookieUnavailable||disabled);
      const action=current
        ?'<span class="account-plan-current">AKTUÁLNY</span>'
        :(unavailable?`<span class="account-plan-unavailable">${escapeHtml(lcopy('Unavailable','Nedostupné','Nedostupné'))}</span>`:(id==='rookie'&&status==='expired'?`<button class="account-plan-upgrade account-plan-free" type="button" data-reactivate-free>${escapeHtml(lcopy('Switch to FREE','Prejsť na FREE','Přejít na FREE'))} →</button>`:(p.invite_only?(invite?`<a class="account-plan-upgrade" href="${escapeHtml(invite)}" target="_blank" rel="noopener">${escapeHtml(p.cta_label||'Upgrade')} →</a>`:`<button class="account-plan-upgrade" type="button" data-goat-request>${escapeHtml(p.cta_label||'Upgrade')} →</button>`):(url?`<a class="account-plan-upgrade" href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(p.cta_label||'Upgrade')} →</a>`:`<button class="account-plan-upgrade" type="button" data-plan-link-missing="${escapeHtml(id)}">${escapeHtml(p.cta_label||'Upgrade')} →</button>`))));
      const detail=String(p.description||'').trim();
      return `<article class="account-modal-plan plan-${escapeHtml(id)}${current?' is-current':''}${unavailable?' is-unavailable-plan':''}"${unavailable?' aria-disabled="true"':''}>${planAvatarPairHtml(id,p)}<div class="account-modal-plan-copy">${planEyebrowHtml(p)}<strong>${escapeHtml(publicPlanLabel(id,p.card_title||p.label||id.toUpperCase()))}</strong>${detail?`<span>${escapeHtml(detail)}</span>`:''}</div>${action}</article>`;
    }).join('');
    return `<div class="account-modal-head"><div><h2 id="accountDialogTitle">Tvoj BlinQ účet</h2><p>Spravuj profil, prístup a členskú úroveň na jednom mieste.</p></div></div>
      <div class="account-modal-security" aria-label="Zabezpečenie účtu"><button id="accountModalPassword" type="button" class="btn btn-ghost">Obnoviť heslo</button><button id="accountModalSignOut" type="button" class="btn btn-ghost account-signout-button">Odhlásiť sa</button></div>
      <form id="accountModalProfileForm" class="account-modal-main-card account-modal-main-card-v3">
        <div class="account-modal-access"><div class="account-modal-avatar" id="accountModalAvatar">${escapeHtml(accountAvatarFallback(a))}</div><div class="account-access-copy"><small>AKTUÁLNY PRÍSTUP</small><strong>${escapeHtml(planLabel)}</strong><span class="account-access-status"><i></i>${escapeHtml(status==='lifetime'?'Aktívny · doživotne':status==='active'?'Aktívny':expiry)}</span></div></div>
        <div class="account-profile-facts account-profile-facts-v3"><span class="account-email-fact"><small>Registrovaný e-mail</small><strong>${escapeHtml(a.email||'—')}</strong><b class="account-verified ${verified?'is-verified':'needs-verification'}">${verified?'✓ E-mail overený':'! E-mail neoverený'}</b></span><span><small>Telegram nick</small><strong>${escapeHtml(tg||'Nenastavený')}</strong></span><span><small>Úroveň</small><strong>${escapeHtml(planLabel)}</strong></span><span><small>Platnosť prístupu</small><strong>${escapeHtml(expiry)}</strong></span></div>
        <div class="account-profile-editor"><label class="account-inline-field account-inline-telegram"><span>${adminTelegramIcon()} Telegram nick</span><input id="accountModalTelegram" maxlength="33" value="${escapeHtml(tg)}" placeholder="@username"></label><div class="account-inline-field account-inline-avatar"><span>Avatar</span><div class="avatar-sex-toggle" role="group" aria-label="Avatar"><button type="button" data-avatar-variant="m" class="${a.avatar_variant==='w'?'':'is-active'}" aria-label="Mužský avatar" aria-pressed="${a.avatar_variant==='w'?'false':'true'}">♂</button><button type="button" data-avatar-variant="w" class="${a.avatar_variant==='w'?'is-active':''}" aria-label="Ženský avatar" aria-pressed="${a.avatar_variant==='w'?'true':'false'}">♀</button></div><input id="accountModalAvatarVariant" type="hidden" value="${a.avatar_variant==='w'?'w':'m'}"></div><button class="btn btn-primary account-profile-save" type="submit">Uložiť profil</button><p id="accountModalMessage" class="form-message account-inline-message"></p></div>
      </form>
      <div class="account-modal-plans"><div class="account-modal-section-title"><div><h3>Vyber si svoju úroveň</h3></div></div>${plans}</div>`;
  }
  async function reactivateFreeMembership(messageNode=null){
    const node=messageNode||$('accountModalMessage')||$('accountProfileMessage');
    if(node)node.textContent=lcopy('Switching to FREE…','Prepínam na FREE…','Přepínám na FREE…');
    try{
      await BlinqAuth.reactivateFree();
      if(node)node.textContent=lcopy('FREE access is active.','FREE prístup je aktívny.','FREE přístup je aktivní.');
      await loadFeed(false);
      return true;
    }catch(error){if(node)node.textContent=error.message;return false;}
  }
  function openAccountDialog(){
    const d=$('accountDialog'),host=$('accountDialogContent');if(!d||!host)return;host.innerHTML=renderAccountModal();setAccountAvatar($('accountModalAvatar'),state.feed?.account||{});
    const form=$('accountModalProfileForm');if(form)form.onsubmit=async e=>{e.preventDefault();const m=$('accountModalMessage');m.textContent='Ukladám…';try{await BlinqAuth.update({data:{telegram_nick:$('accountModalTelegram').value.trim(),blinq_avatar_variant:$('accountModalAvatarVariant').value}});m.textContent='Profil uložený.';await loadFeed(false);openAccountDialog();}catch(err){m.textContent=err.message;}};
    host.querySelectorAll('[data-avatar-variant]').forEach(button=>button.onclick=()=>{const value=button.dataset.avatarVariant||'m',input=$('accountModalAvatarVariant');if(input)input.value=value;host.querySelectorAll('[data-avatar-variant]').forEach(node=>{const active=node===button;node.classList.toggle('is-active',active);node.setAttribute('aria-pressed',active?'true':'false');});setAccountAvatar($('accountModalAvatar'),{...(state.feed?.account||{}),avatar_variant:value});});
    host.querySelectorAll('[data-plan-link-missing]').forEach(button=>button.onclick=()=>showStatus(`Doplň odkaz pre ${button.dataset.planLinkMissing?.toUpperCase()||'plán'} v Admin → Členstvá.`));
    host.querySelectorAll('[data-reactivate-free]').forEach(button=>button.onclick=async()=>{button.disabled=true;const ok=await reactivateFreeMembership($('accountModalMessage'));button.disabled=false;if(ok)openAccountDialog();});
    const reset=$('accountModalPassword');if(reset)reset.onclick=async()=>{try{await BlinqAuth.reset(state.feed?.account?.email||'');showStatus('E-mail na obnovu hesla bol odoslaný.');}catch(err){showStatus(err.message);}};
    const out=$('accountModalSignOut');if(out)out.onclick=()=>{d.close();signOutCurrentSession();};
    if(!d.open)d.showModal();
  }
  function renderAccountPage(){
    const a=state.feed?.account||{},status=String(a.status||'expired').toLowerCase(),plan=accountPlan(),planLabel=plan==='rookie'?publicPlanLabel('rookie'):(a.plan_label||state.ui?.plans?.[plan]?.label||plan);
    const pushEligible=Boolean(a.is_admin||String(a.role||'').toLowerCase()==='admin'||(membershipHierarchy.includes(plan)&&['trial','active','lifetime'].includes(status)));
    const expiry=status==='lifetime'?publicText('Lifetime access'):a.expires_at?`${remainingLabel(a.expires_at)} ${locale==='cz'?'zbývá':'zostáva'}`:(status==='active'?publicText('Active'):publicText('No active access'));
    const verified=a.email_verified===true;
    return `<section class="account-overview account-overview-v676">
      <article class="account-profile-card account-profile-card-v676"><div class="account-profile-head"><span class="avatar account-page-avatar" id="accountPageAvatar">${escapeHtml(accountAvatarFallback(a))}</span><div><span class="account-card-kicker">BLINQ ÚČET</span><h2>${escapeHtml(a.email||'BlinQ účet')}</h2><p>${escapeHtml(a.telegram_nick||'Telegram prezývka zatiaľ nie je nastavená')}</p></div><span class="account-verified ${verified?'is-verified':'needs-verification'}">${escapeHtml(publicText(verified?'✓ Email verified':'! Email not verified'))}</span></div>
      <form id="accountProfileForm" class="account-profile-form account-profile-form-v676"><label><span class="telegram-label">${adminTelegramIcon()} Telegram</span><input id="accountTelegramNick" maxlength="33" value="${escapeHtml(a.telegram_nick||'')}" placeholder="@username"></label><div class="account-page-avatar-choice"><span>Avatar</span><div class="avatar-sex-toggle" role="group" aria-label="Avatar"><button type="button" data-avatar-page-variant="m" class="${a.avatar_variant==='w'?'':'is-active'}" aria-label="Mužský avatar" aria-pressed="${a.avatar_variant==='w'?'false':'true'}">♂</button><button type="button" data-avatar-page-variant="w" class="${a.avatar_variant==='w'?'is-active':''}" aria-label="Ženský avatar" aria-pressed="${a.avatar_variant==='w'?'true':'false'}">♀</button></div><input id="accountAvatarVariant" type="hidden" value="${a.avatar_variant==='w'?'w':'m'}"></div><button class="btn btn-primary" type="submit">Uložiť profil</button><p class="form-message" id="accountProfileMessage"></p></form></article>
      <article class="account-access-card"><div class="account-access-top"><span class="account-card-kicker">AKTUÁLNY PRÍSTUP</span>${planAvatarHtml(plan,state.ui?.plans?.[plan]||{})}</div><h2>${escapeHtml(planLabel)}</h2><p class="account-access-status">${escapeHtml(status==='trial'?'Rookie Trial':status==='lifetime'?'Doživotný':status==='active'?'Aktívny':'Expirovaný')}</p><div class="account-facts"><span><small>Prístup</small><strong>${escapeHtml(expiry)}</strong></span><span><small>Člen od</small><strong>${escapeHtml(a.created_at?fmtDate(a.created_at):'—')}</strong></span><span><small>Zabezpečenie</small><strong>${verified?'E-mail overený':'Vyžaduje overenie'}</strong></span></div><div class="account-access-actions"><button class="btn btn-ghost" id="accountPasswordReset" type="button">Obnoviť heslo</button><button class="btn btn-ghost account-signout" id="accountSignOut" type="button">Odhlásiť sa</button></div></article>
      <article class="account-push-card${pushEligible?'':' is-locked'}"><div><span class="account-card-kicker">LIVE & INFO PUSH</span><h2>Okamžité upozornenia</h2><p>${pushEligible?'Dostaneš systémovú notifikáciu aj keď BlinQ práve nemáš otvorený.':'INFO push je dostupný pre aktívne členstvo; LIVE sa riadi nastaveným minimálnym levelom.'}</p></div><div class="account-push-actions"><button class="btn ${pushEligible?'btn-primary':'btn-ghost'}" id="accountPushToggle" type="button" ${pushEligible?'':'disabled'}>Skontrolovať push</button><span id="accountPushStatus">${pushEligible?'Kontrolujem stav…':'Dostupné pre aktívne členstvo'}</span></div></article>
    </section><section class="account-membership-page"><div class="account-membership-heading"><div><small>BLINQ ČLENSTVO</small><h2>Plány</h2></div></div>${renderPlanCardsForAccount()}</section>`;
  }
  function base64UrlToUint8Array(value){
    const padding='='.repeat((4-String(value||'').length%4)%4),base64=(String(value||'')+padding).replace(/-/g,'+').replace(/_/g,'/');
    const raw=atob(base64);return Uint8Array.from([...raw].map(ch=>ch.charCodeAt(0)));
  }
  async function localPushSubscription(){
    if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window))return null;
    const registration=await navigator.serviceWorker.getRegistration('/');
    return registration?registration.pushManager.getSubscription():null;
  }
  async function refreshPushControl(){
    const button=$('accountPushToggle'),status=$('accountPushStatus');if(!button||!status||button.disabled)return;
    if(!('serviceWorker' in navigator)||!('PushManager' in window)||!('Notification' in window)){button.disabled=true;button.textContent='Nepodporované';status.textContent='Tento prehliadač nepodporuje Web Push.';return;}
    try{
      const cfg=await BlinqAuth.pushConfig();state.pushConfig=cfg;
      if(!cfg?.eligible){button.disabled=true;button.textContent='NEDOSTUPNÉ';status.textContent='Vyžaduje aktívne členstvo.';return;}
      if(!cfg?.enabled){button.disabled=true;button.textContent='Čaká na nastavenie';status.textContent='Push server ešte nemá VAPID kľúče.';return;}
      const sub=await localPushSubscription();
      if(sub&&Notification.permission==='granted'){button.dataset.pushEnabled='1';button.textContent='Vypnúť upozornenia';button.classList.remove('btn-primary');button.classList.add('btn-ghost');status.textContent='Push upozornenia sú na tomto zariadení zapnuté.';}
      else{button.dataset.pushEnabled='0';button.textContent='Zapnúť upozornenia';button.classList.add('btn-primary');button.classList.remove('btn-ghost');status.textContent=Notification.permission==='denied'?'Notifikácie sú zablokované v nastavení prehliadača.':'Zapni LIVE a INFO notifikácie pre toto zariadenie.';}
    }catch(error){status.textContent=error.message||'Stav push notifikácií sa nepodarilo načítať.';}
  }
  async function toggleBrowserPush(){
    const button=$('accountPushToggle'),status=$('accountPushStatus');if(!button||state.pushBusy)return;state.pushBusy=true;button.disabled=true;
    try{
      const cfg=state.pushConfig||await BlinqAuth.pushConfig();
      if(!cfg?.enabled)throw new Error('Browser push ešte nie je nakonfigurovaný na serveri.');
      const registration=await navigator.serviceWorker.register('/blinq-sw.js',{scope:'/',updateViaCache:'none'});
      await navigator.serviceWorker.ready;
      let subscription=await registration.pushManager.getSubscription();
      if(button.dataset.pushEnabled==='1'&&subscription){
        await BlinqAuth.pushUnsubscribe(subscription.endpoint);await subscription.unsubscribe();subscription=null;
        status.textContent='Push upozornenia sú vypnuté.';
      }else{
        const permission=await Notification.requestPermission();
        if(permission!=='granted')throw new Error('Povolenie pre notifikácie nebolo udelené.');
        if(!subscription)subscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:base64UrlToUint8Array(cfg.public_key)});
        await BlinqAuth.pushSubscribe(subscription.toJSON());
        status.textContent='Push upozornenia sú zapnuté.';
      }
    }catch(error){status.textContent=error.message||'Push notifikácie sa nepodarilo zmeniť.';}
    finally{state.pushBusy=false;button.disabled=false;await refreshPushControl();}
  }
  function wireAccountPage(){
    const a=state.feed?.account||{};setAccountAvatar($('accountPageAvatar'),a);
    const form=$('accountProfileForm');if(form)form.onsubmit=async event=>{event.preventDefault();const message=$('accountProfileMessage');message.textContent=publicText('Saving…');try{await BlinqAuth.update({data:{telegram_nick:$('accountTelegramNick').value.trim(),blinq_avatar_variant:$('accountAvatarVariant').value}});message.textContent=publicText('Profile updated.');await loadFeed(false);}catch(error){message.textContent=error.message;}};
    document.querySelectorAll('[data-avatar-page-variant]').forEach(button=>button.onclick=()=>{const value=button.dataset.avatarPageVariant||'m',input=$('accountAvatarVariant');if(input)input.value=value;document.querySelectorAll('[data-avatar-page-variant]').forEach(node=>{const active=node===button;node.classList.toggle('is-active',active);node.setAttribute('aria-pressed',active?'true':'false');});setAccountAvatar($('accountPageAvatar'),{...a,avatar_variant:value});});
    document.querySelectorAll('[data-plan-link-missing]').forEach(button=>button.onclick=()=>{const message=$('accountProfileMessage');if(message)message.textContent=`Doplň odkaz pre ${button.dataset.planLinkMissing?.toUpperCase()||'plán'} v Admin → Členstvá.`;});
    document.querySelectorAll('[data-reactivate-free]').forEach(button=>button.onclick=async()=>{button.disabled=true;const ok=await reactivateFreeMembership($('accountProfileMessage'));button.disabled=false;if(ok)setRoute('account',false);});
    const reset=$('accountPasswordReset');if(reset)reset.onclick=async()=>{const message=$('accountProfileMessage');message.textContent=publicText('Sending recovery email…');try{await BlinqAuth.reset(a.email);message.textContent=publicText('Password reset email sent.');}catch(error){message.textContent=error.message;}};
    const logout=$('accountSignOut');if(logout)logout.onclick=signOutCurrentSession;
    const pushToggle=$('accountPushToggle');if(pushToggle&&!pushToggle.disabled){pushToggle.onclick=toggleBrowserPush;refreshPushControl();}
    document.querySelectorAll('[data-goat-request]').forEach(button=>button.onclick=()=>{const nick=String(state.feed?.account?.telegram_nick||'').trim();const input=$('accountTelegramNick');const message=$('accountProfileMessage');if(!nick){if(message)message.textContent=lcopy('Add your Telegram nickname first, save the profile, then request GOAT access.','Najprv doplň Telegram prezývku, ulož profil a potom požiadaj o GOAT prístup.','Nejdřív doplň Telegram přezdívku, ulož profil a potom požádej o GOAT přístup.');input?.focus();return;}if(message)message.textContent=lcopy(`GOAT is invite-only. Your Telegram ${nick.startsWith('@')?nick:`@${nick}`} is saved.`,`GOAT je iba na pozvánku. Telegram ${nick.startsWith('@')?nick:`@${nick}`} máš uložený.`,`GOAT je pouze na pozvánku. Telegram ${nick.startsWith('@')?nick:`@${nick}`} máš uložený.`);});
  }
  function primeTableRows(){ return rankedPredictions(); }
  function aceProjectionTable(rows){
    if(!rows.length)return '<div class="state-card">No Aces / Double Faults projections are available yet.</div>';
    const body=rows.map(row=>{const p1=row?.player1?.name||row?.player1_name||'Player 1',p2=row?.player2?.name||row?.player2_name||'Player 2',projection=Number(row?.projection),opponent=Number(row?.opponent_projection),gap=Number(row?.projection_gap),score=Number(row?.projection_confidence),samples=row?.projection_samples||{};return `<tr><td>${escapeHtml(fmtDate(row?.date||row?.scheduled_at))}<small>${escapeHtml(fmtTime(row?.date||row?.scheduled_at))}</small></td><td><strong>${escapeHtml(p1)}</strong><small>vs ${escapeHtml(p2)}</small></td><td>${escapeHtml(row?.tournament||row?.competition||'—')}</td><td>${escapeHtml(aceProjectionTypeLabel(row))}</td><td>${escapeHtml(row?.pick||row?.selection||'—')}</td><td>${Number.isFinite(projection)?projection.toFixed(1):'—'}</td><td>${Number.isFinite(opponent)?opponent.toFixed(1):'—'}</td><td>${Number.isFinite(gap)?`+${gap.toFixed(1)}`:'—'}</td><td>${Number.isFinite(score)?`${Math.round(score*100)}/100`:'—'}</td><td>${Number.isFinite(Number(samples.player1))&&Number.isFinite(Number(samples.player2))?`${samples.player1}/${samples.player2}`:'—'}</td></tr>`}).join('');
    return `<div class="admin-table-wrap picks-table-wrap"><table class="admin-analytics-table picks-table"><thead><tr><th>Date</th><th>Match</th><th>Tournament</th><th>Market</th><th>Projection pick</th><th>Proj.</th><th>Opp. proj.</th><th>Gap</th><th>Score</th><th>Data</th></tr></thead><tbody>${body}</tbody></table></div><div class="results-limit-note">Projection only. No bookmaker odds or ROI are inferred until a verified Aces/DF price source is available.</div>`;
  }
  function sgProjectionTable(rows){
    if(!rows.length)return '<div class="state-card">No Sets / Games projections are available yet.</div>';
    const body=rows.map(row=>{const p1=row?.player1?.name||row?.player1_name||'Player 1',p2=row?.player2?.name||row?.player2_name||'Player 2',projection=Number(row?.projection),reference=Number(row?.reference_projection??row?.baseline_projection),gap=Number(row?.projection_gap),score=Number(row?.projection_confidence),samples=row?.projection_samples||{},unit=String(row?.projection_unit||'');const projectionText=Number.isFinite(projection)?(unit==='probability'?pct(projection):`${projection.toFixed(1)} games`):'—';const referenceText=Number.isFinite(reference)?(unit==='probability'?pct(reference):`${reference.toFixed(1)} games`):'—';const gapText=Number.isFinite(gap)?(unit==='probability'?`${(gap*100).toFixed(1)} pp`:`${gap.toFixed(1)} games`):'—';return `<tr><td>${escapeHtml(fmtDate(row?.date||row?.scheduled_at))}<small>${escapeHtml(fmtTime(row?.date||row?.scheduled_at))}</small></td><td><strong>${escapeHtml(p1)}</strong><small>vs ${escapeHtml(p2)}</small></td><td>${escapeHtml(row?.tournament||row?.competition||'—')}</td><td>${escapeHtml(row?.market_type||String(row?.market||'').replaceAll('_',' '))}</td><td>${escapeHtml(row?.pick||row?.selection||'—')}</td><td>${escapeHtml(projectionText)}</td><td>${escapeHtml(referenceText)}</td><td>${escapeHtml(gapText)}</td><td>${Number.isFinite(score)?`${Math.round(score*100)}/100`:'—'}</td><td>${Number.isFinite(Number(samples.player1))&&Number.isFinite(Number(samples.player2))?`${samples.player1}/${samples.player2}`:'—'}</td></tr>`}).join('');
    return `<div class="admin-table-wrap picks-table-wrap"><table class="admin-analytics-table picks-table"><thead><tr><th>Date</th><th>Match</th><th>Tournament</th><th>Market</th><th>Projection pick</th><th>Projection</th><th>Baseline</th><th>Gap</th><th>Score</th><th>Data</th></tr></thead><tbody>${body}</tbody></table></div><div class="results-limit-note">Projection only. Structured historical set/game scores are used; bookmaker odds and ROI stay blank until that market layer is separately calibrated and validated.</div>`;
  }
  function todayPublishedPickCount(membership=''){
    if(membership&&isAdminAccount()){
      if(!state.feed?.member_result_rules?.[membership])return null;
      return memberResultCohort(membership,bratislavaBettingDayKey(Date.now(),6)).size;
    }
    const memberCount=state.feed?.entitlements?.member_daily_pick_count;
    if(!isAdminAccount()&&memberCount!=null){
      const n=Number(memberCount);
      return Number.isFinite(n)&&n>=0?Math.trunc(n):null;
    }
    const n=Number(state.feed?.entitlements?.daily_pick_count);
    return Number.isFinite(n)&&n>=0?Math.trunc(n):null;
  }
  function renderDashboardResultsPreview(){
    const host=$('resultsPreviewContent');if(!host)return;
    const filters={category:'all',tour:'',surface:'',window:'today',dateFrom:'',dateTo:'',bettingDay:true};
    const allCategories=availableResultCategories().length===orderedResultCategories().length;
    const hasMemberTotal=!isAdminAccount()&&state.feed?.entitlements?.member_daily_pick_count!=null;
    const rows=filteredResults(filters),m=localResultMetrics(rows,'all',filters),
      total=statsHaveExcludedMarkets()||(!allCategories&&!hasMemberTotal)
        ?null:todayPublishedPickCount();
    host.innerHTML=`<div class="results-preview-metrics"><span><small>${escapeHtml(publicText('Record'))}</small><strong>${m.wins}-${m.losses}</strong></span><span><small>${escapeHtml(publicText('Hit rate'))}</small><strong>${m.hit==null?'—':pct(m.hit)}</strong></span><span><small>ROI</small><strong>${m.roi==null?'—':pct(m.roi)}</strong></span><span><small>${escapeHtml(publicText('Units'))}</small><strong>${m.unitSample?`${m.profit>=0?'+':''}${m.profit.toFixed(2)}u`:'—'}</strong></span></div>`;
    const progress=total==null?`${m.sample}`:`${m.sample}/${total}`;
    const progressText=lcopy(`${progress} settled today`,`${progress} vyhodnotených dnes`,`${progress} vyhodnocených dnes`);
    const count=$('resultsPreviewCount');if(count)count.textContent=progressText;
    const cardCount=$('resultsSeeAllCardCount');if(cardCount)cardCount.textContent=progressText;
  }

  function resultsSummary(){
    const filters=state.resultsFilters||{},rows=filteredResults(filters),category=filters.category||'all',m=localResultMetrics(rows,category,filters);
    const missingMemberRules=Boolean(isAdminAccount()&&filters.membership&&!state.feed?.member_result_rules?.[filters.membership]);
    // A custom range covering exactly today's 06:00–06:00 betting day is
    // the same published cohort as the Today preset. Historical ranges have
    // no authoritative all-published total in this results payload.
    const currentDay=bratislavaBettingDayKey(Date.now(),6);
    const exactCurrentBettingDay=filters.window==='custom'&&filters.bettingDay!==false
      &&filters.dateFrom===currentDay&&(filters.dateTo||filters.dateFrom)===currentDay
      &&!filters.tour&&!filters.surface;
    const todayTotal=(filters.window==='today'||exactCurrentBettingDay)
      &&category==='all'&&!statsHaveExcludedMarkets()
      &&(availableResultCategories().length===orderedResultCategories().length
        ||(!isAdminAccount()&&state.feed?.entitlements?.member_daily_pick_count!=null))
        ?todayPublishedPickCount(filters.membership):null;
    const sampleValue=todayTotal==null?String(m.sample):`${m.sample}/${todayTotal}`;
    const memberName=filters.membership?String(filters.membership).toUpperCase():'';
    const sampleNote=todayTotal==null
      ?lcopy('settled published rows','vyhodnotené publikované záznamy','vyhodnocené publikované záznamy')
      :memberName
        ?lcopy(`settled from ${todayTotal} ${memberName} picks published today`,`vyhodnotené z ${todayTotal} dnešných ${memberName} pickov`,`vyhodnocené z ${todayTotal} dnešních ${memberName} tipů`)
        :lcopy(`settled from ${todayTotal} published picks in the current betting day`,`vyhodnotené z ${todayTotal} dnešných publikovaných pickov`,`vyhodnocené z ${todayTotal} dnešních publikovaných tipů`);
    return metricCards([
      [publicText('Record'),missingMemberRules?'—':`${m.wins}-${m.losses}-${m.voids}`,lcopy('WIN - LOSS - VOID','VÝHRA - PREHRA - VOID','VÝHRA - PREHRA - VOID')],
      [publicText('Hit rate'),m.hit==null?'—':pct(m.hit),lcopy('filtered settled sample','filtrovaná vyhodnotená vzorka','filtrovaný vyhodnocený vzorek')],
      [publicText('Avg Odds'),m.avgOdds==null?'—':m.avgOdds.toFixed(2),m.oddsSample?lcopy(`${m.oddsSample} picks with displayed odds`,`${m.oddsSample} predikcií s kurzom`,`${m.oddsSample} predikcí s kurzem`):publicText('no odds')],
      ['ROI',m.roi==null?'—':pct(m.roi),lcopy('1u per settled pick with an accepted quote','1u na každý vyhodnotený tip s platným kurzom','1u na každý vyhodnocený tip s platným kurzem')],
      [publicText('Units'),m.unitSample?`${m.profit>=0?'+':''}${m.profit.toFixed(2)}u`:'—',lcopy('settled profit','vyhodnotený zisk','vyhodnocený zisk')],
      [publicText('Sample'),sampleValue,sampleNote],
    ]);
  }
  function primeDetailCard(m,index=0){
    const photo1=playerPhotoSource(m.raw||{},m.raw?.player1||{},'player1')||safePhotoUrl(m.p1Photo),photo2=playerPhotoSource(m.raw||{},m.raw?.player2||{},'player2')||safePhotoUrl(m.p2Photo);
    const avatar=(src,name)=>playerAvatarHtml(src,name,m.tour,'','player-avatar');
    const metrics=[[publicText('Odds'),Number.isFinite(m.odds)?m.odds.toFixed(2):'—'],[lcopy('History','História','Historie'),dataDepthMetric(m.raw||{})],[publicText('Surface'),surfaceSampleLabel(m.raw||{})]];
    const metricHtml=metrics.map(([label,value])=>{const raw=String(value);const tone=raw.trim().startsWith('+')?' metric-positive':raw.trim().startsWith('-')?' metric-negative':'';return `<span class="card-metric${tone}"><small>${escapeHtml(label)}</small><strong>${escapeHtml(raw)}</strong></span>`}).join('');
    return `<article class="prediction-card featured detail-pick-card match-card-v3"><div class="card-meta match-card-meta"><span class="tour">${escapeHtml(m.tour)} ${escapeHtml(m.tournament)}</span><span class="time">${timeDateHtml(m.date,'card-time-stack')}</span><span class="surface">${escapeHtml(String(m.surface||'').replaceAll('_',' ').toUpperCase())}</span></div><div class="players-row match-players-row"><div class="player">${avatar(photo1,m.p1)}<strong class="player-name">${escapeHtml(m.p1)}</strong></div><div class="vs match-vs">VS</div><div class="player">${avatar(photo2,m.p2)}<strong class="player-name">${escapeHtml(m.p2)}</strong></div></div><div class="pick-row match-pick-row"><div class="pick-copy"><small>${escapeHtml(lcopy('BlinQ prediction','Naša predikcia','Naše predikce'))}</small><strong class="pick-name">${escapeHtml(m.pick)}</strong></div><div class="pick-score"><div class="probability">${pct(m.probability)}</div><span class="confidence ${escapeHtml(m.confidence)}">${escapeHtml(confidenceLabel(m.confidence))}</span></div></div><div class="card-metrics-bar match-kpi-bar">${metricHtml}</div></article>`;
  }
  function detailCards(rows,key){
    // Only the dashboard is a preview. The full TOP page must show every
    // server-authorized qualifying selection, never a hidden 3-5 card cap.
    const cap=key==='top_daily'?(Array.isArray(rows)?rows.length:0):Math.max(3,Math.min(5,Number(state.ui?.dashboard?.detail_pick_limit)||5));
    const list=(rows||[]).slice(0,cap);
    if(!list.length)return `<div class="state-card">${escapeHtml(publicText('No published predictions are available in this section yet.'))}</div>`;
    const cards=key==='prime'?list.map(primeDetailCard).join(''):list.map((row,index)=>marketPreviewCard(row,key,index,false)).join('');
    return `<div class="detail-picks-grid">${cards}</div><div class="detail-picks-foot"><span>${escapeHtml(publicText(`Showing ${list.length} of ${(rows||[]).length} published pick${(rows||[]).length===1?'':'s'}.`))}</span><button type="button" class="btn btn-ghost" data-route="predictions">${escapeHtml(publicText('← Dashboard'))}</button></div>`;
  }


  function renderTop20MatchCoverage(){
    // This is discovery from the server-authorized board, not an extra TOP
    // offer or permission bypass. Missing board access means no disclosure.
    const feed=state.feed||{},meta=feed.board_meta||{};
    // board_upcoming itself has a 65% selection floor; using it would hide
    // important TOP20 duels such as Shelton-Fils below TOP qualification.
    // Only board-authorized plans receive the complete upcoming pool.
    if(meta.locked===true||!Array.isArray(feed.board_upcoming))return '';
    const board=Array.isArray(feed.upcoming)?feed.upcoming:[];
    if(!board.length)return '';
    const rankOf=(row,side)=>{
      const p=row?.[side]||{},rank=Number(p.rank);
      return Number.isInteger(rank)&&rank>=1&&rank<=20?rank:null;
    };
    const significant=board.filter(row=>row&&row.prediction_family!=='doubles'&&
      rankOf(row,'player1')!==null&&rankOf(row,'player2')!==null);
    if(!significant.length)return '';
    const selectedIds=new Set(marketRows('top_daily').map(row=>String(row?.event_id||'')));
    const valueIds=new Set(marketRows('value').map(row=>String(row?.event_id||'')));
    const primeIds=new Set(marketRows('prime').map(row=>String(row?.event_id||'')));
    const rows=significant.map(row=>{
      const event=String(row.event_id||''),m=normalize(row);
      const calibrated=Number(row?.blinq_probability);
      const hasCalibrated=row?.blinq_probability!==null&&row?.blinq_probability!==undefined&&Number.isFinite(calibrated);
      const depth=Number(row?.data_depth);
      const probability=hasCalibrated?calibrated:
        Number.isFinite(m.probability)&&Number.isFinite(depth)?0.5+(m.probability-0.5)*depth:null;
      const hasPrediction=Number.isFinite(probability)&&probability>=.5&&probability<1&&m.pickId;
      const status=selectedIds.has(event)
        ?lcopy('Published TOP selection','Publikovaný TOP tip','Publikovaný TOP tip')
        :valueIds.has(event)?'VALUE'
        :primeIds.has(event)?'PRIME'
        :!hasPrediction?lcopy('No verified model prediction in board','Bez overenej modelovej predikcie v prehľade','Bez ověřené modelové predikce v přehledu')
        :probability<.60?lcopy('Below the TOP 60% floor','Pod hranicou TOP 60 %','Pod hranicí TOP 60 %')
        :lcopy('Not confirmed in your visible TOP selection','Nepotvrdené vo vašej zobrazenej TOP ponuke','Nepotvrzeno ve vaší zobrazené TOP nabídce');
      const summary=hasPrediction?`${escapeHtml(m.pick)} · ${Math.round(probability*1000)/10}%`:
        escapeHtml(lcopy('No score','Bez skóre','Bez skóre'));
      return `<div class="route-sub route-rules"><strong>${escapeHtml(m.p1)} (#${rankOf(row,'player1')}) – ${escapeHtml(m.p2)} (#${rankOf(row,'player2')})</strong><span>${summary} · ${escapeHtml(status)}</span></div>`;
    }).join('');
    return `<section class="route-sub"><h3>${escapeHtml(lcopy('TOP 20 head-to-head coverage','Duel dvoch hráčov TOP 20','Duel dvou hráčů TOP 20'))}</h3><p>${escapeHtml(lcopy('Sports predictions from your authorized match board, independent of the TOP betting offer. A non-TOP status is not a new bet or an invented price.','Športové predikcie z vášho oprávneného prehľadu zápasov, oddelene od stávkovej ponuky TOP. Stav mimo TOP nie je nový tip ani vymyslený kurz.','Sportovní predikce z vašeho oprávněného přehledu zápasů, odděleně od sázkové nabídky TOP. Stav mimo TOP není nový tip ani smyšlený kurz.'))}</p>${rows}</section>`;
  }

  function contentLocale(){return ['sk','cz','en'].includes(locale)?locale:'sk';}
  function sitePage(route){
    const lang=contentLocale(), pages=state.siteContent?.pages||{};
    const local=pages?.[lang]?.[route];
    return local&&Object.keys(local).length?local:pages?.sk?.[route]||null;
  }
  function renderSiteContentPage(route){
    const page=sitePage(route);if(!page)return '';
    const updated=state.siteContent?.updated_at||'';
    const sections=(page.sections||[]).map((section,index)=>`<article class="content-section-card"><span class="content-section-index">${String(index+1).padStart(2,'0')}</span><div><h3>${escapeHtml(section.title||'')}</h3><p>${escapeHtml(section.body||'')}</p></div></article>`).join('');
    const faqs=(page.faq||[]).map((item,index)=>`<details class="content-faq" ${index===0?'open':''}><summary><span>${escapeHtml(item.q||'')}</span><svg viewBox="0 0 20 20" aria-hidden="true"><path d="m6 8 4 4 4-4"></path></svg></summary><p>${escapeHtml(item.a||'')}</p></details>`).join('');
    const operator=state.siteContent?.operator||{};
    const legalMeta=['terms','privacy','cookies'].includes(route)?`<div class="content-meta"><span>${escapeHtml(lcopy('Last updated','Posledná aktualizácia','Poslední aktualizace'))}: <strong>${escapeHtml(updated||'—')}</strong></span>${operator.legal_name&&!String(operator.legal_name).startsWith('DOPLNIŤ')?`<span>${escapeHtml(operator.legal_name)}</span>`:''}</div>`:'';
    const cookieSettings=route==='cookies'?`<div class="cookie-settings-card"><strong>${escapeHtml(lcopy('Cookie preferences','Nastavenia cookies','Nastavení cookies'))}</strong><p>${escapeHtml(lcopy('You can change optional analytics consent at any time.','Súhlas s nepovinnou analytikou môžete kedykoľvek zmeniť.','Souhlas s nepovinnou analytikou můžete kdykoli změnit.'))}</p><div><button class="btn btn-ghost" type="button" data-cookie-choice="essential">${escapeHtml(lcopy('Essential only','Iba nevyhnutné','Pouze nezbytné'))}</button><button class="btn btn-primary" type="button" data-cookie-choice="analytics">${escapeHtml(lcopy('Allow analytics','Povoliť analytiku','Povolit analytiku'))}</button></div></div>`:'';
    return `<section class="content-page"><header class="content-page-hero"><span>${escapeHtml(page.eyebrow||'BLINQ')}</span><h2>${escapeHtml(page.title||'')}</h2><p>${escapeHtml(page.subtitle||'')}</p>${legalMeta}</header>${sections?`<div class="content-section-grid">${sections}</div>`:''}${faqs?`<div class="content-faq-list">${faqs}</div>`:''}${cookieSettings}</section>`;
  }
  function normalizeComparatorPlayerName(value){
    const text=String(value||'').trim();
    const parts=text.split(',');
    const name=parts.length===2&&parts.every(part=>part.trim())?parts.reverse().join(' '):text;
    const letters={'ł':'l','ø':'o','đ':'d','ð':'d','þ':'th','æ':'ae','œ':'oe','ß':'ss'};
    return name.toLowerCase().replace(/[łøđðþæœß]/g,letter=>letters[letter]).normalize('NFKD')
      .replace(/[\u0300-\u036f]/g,'').replace(/[^a-z0-9]+/g,' ').trim();
  }
  function comparatorGrandSlamContext(tour='atp',surface='hard',date=new Date()){
    if(String(tour||'').toLowerCase()!=='atp')return '';
    const normalizedSurface=String(surface||'').toLowerCase();
    const majors=[
      {name:'Australian Open',surface:'hard',tokens:['australian open']},
      {name:'Roland Garros',surface:'clay',tokens:['roland garros','french open']},
      {name:'Wimbledon',surface:'grass',tokens:['wimbledon']},
      {name:'US Open',surface:'hard',tokens:['us open','u.s. open']}
    ];
    const pools=[state.feed?.upcoming,state.feed?.daily_picks,state.feed?.board_upcoming];
    const tournamentNames=pools.flatMap(rows=>Array.isArray(rows)?rows:[]).map(row=>String(row?.tournament||row?.tournament_name||row?.event_name||'').trim()).filter(Boolean);
    for(const major of majors){
      if(major.surface!==normalizedSurface)continue;
      if(tournamentNames.some(name=>major.tokens.some(token=>normalizeComparatorPlayerName(name).includes(normalizeComparatorPlayerName(token)))))return major.name;
    }
    const month=date.getUTCMonth()+1,day=date.getUTCDate(),md=month*100+day;
    if(normalizedSurface==='hard'&&md>=110&&md<=202)return 'Australian Open';
    if(normalizedSurface==='clay'&&md>=518&&md<=610)return 'Roland Garros';
    if(normalizedSurface==='grass'&&md>=623&&md<=714)return 'Wimbledon';
    if(normalizedSurface==='hard'&&md>=820&&md<=915)return 'US Open';
    return '';
  }
  function comparatorDefaultBestOf(tour='atp',surface='hard'){
    return String(tour||'').toLowerCase()==='atp'&&Boolean(comparatorGrandSlamContext(tour,surface))?5:3;
  }
  function comparatorState(){
    if(!state.comparator){
      const tour='atp',surface='hard';
      state.comparator={tour,surface,bestOf:comparatorDefaultBestOf(tour,surface),bestOfAuto:true,players:[null,null],result:null,error:'',loading:false,search:[[],[]],searchSeq:[0,0],expandedGroups:[[],[]]};
    }
    if(state.comparator.tour==='wta'&&Number(state.comparator.bestOf)!==3)state.comparator.bestOf=3;
    return state.comparator;
  }
  function comparatorPlayerLabel(player){
    return player?String(player.name||''):'';
  }
  function comparatorPlayerGroups(rows){
    // Display groups are not identity links: keep every canonical ID distinct.
    const grouped=new Map();
    (Array.isArray(rows)?rows:[]).forEach((player,index)=>{
      const key=normalizeComparatorPlayerName(player?.name);
      if(!key||!player?.player_id)return;
      if(!grouped.has(key))grouped.set(key,{key,index,rows:[]});
      const group=grouped.get(key);
      if(!group.rows.some(item=>String(item.player_id)===String(player.player_id)))group.rows.push(player);
    });
    const groups=[...grouped.values()];
    const superseded=new Set();
    // A reversed initial, e.g. "Svrčina D.", is presented under a matching
    // full-name group only when *one* unique full-name candidate exists.
    // Never treat this as proof that the underlying canonical IDs match.
    for(const shortGroup of groups){
      const parts=shortGroup.key.split(' ');
      if(parts.length!==2)continue;
      let surname='',initial='';
      if(parts[1].length===1&&parts[0].length>1){surname=parts[0];initial=parts[1];}
      else if(parts[0].length===1&&parts[1].length>1){surname=parts[1];initial=parts[0];}
      if(!surname)continue;
      const parents=groups.filter(group=>{
        if(group===shortGroup)return false;
        const tokens=group.key.split(' ');
        const fullName=tokens.length>=2&&tokens[0].length>1&&tokens[tokens.length-1]===surname&&tokens[0][0]===initial;
        if(!fullName)return false;
        const aliasConfirmed=shortGroup.rows.some(player=>
          (Array.isArray(player.aliases)?player.aliases:[]).some(alias=>normalizeComparatorPlayerName(alias)===group.key)
        );
        // A unique first-initial/surname candidate with the same tour and a
        // near-identical independently displayed ranking can be folded in the
        // search UI. Never reconcile its separate canonical ID or match history.
        const rankedPair=shortGroup.rows.length===1&&group.rows.length===1&&
          String(shortGroup.rows[0].tour||'').toLowerCase()===String(group.rows[0].tour||'').toLowerCase()&&
          Number(shortGroup.rows[0].rank)>0&&Number(group.rows[0].rank)>0&&
          Math.abs(Number(shortGroup.rows[0].rank)-Number(group.rows[0].rank))<=10;
        // Exact complete spelling exists independently in both a provider
        // row and historical row. Collapse only the historical abbreviated
        // suggestion for display, even if rankings are from different dates.
        const canonicalFull=group.rows.filter(player=>!String(player.player_id||'').startsWith('hist-js:'));
        const historicalFull=group.rows.filter(player=>String(player.player_id||'').startsWith('hist-js:'));
        const historicallyCorroborated=shortGroup.rows.length===1&&
          String(shortGroup.rows[0].player_id||'').startsWith('hist-js:')&&
          canonicalFull.length===1&&historicalFull.length>0&&
          group.rows.every(player=>String(player.tour||'').toLowerCase()===String(shortGroup.rows[0].tour||'').toLowerCase());
        return aliasConfirmed||rankedPair||historicallyCorroborated;
      });
      if(parents.length!==1)continue;
      const parent=parents[0];
      parent.shortNameGrouped=true;
      parent.index=Math.min(parent.index,shortGroup.index);
      for(const player of shortGroup.rows){
        if(!parent.rows.some(item=>String(item.player_id)===String(player.player_id)))parent.rows.push(player);
      }
      superseded.add(shortGroup);
    }
    return groups.filter(group=>!superseded.has(group)).map(group=>{
      group.rows.sort((a,b)=>{
        const full=name=>normalizeComparatorPlayerName(name).split(' ').every(token=>token.length>1)?1:0;
        // The deployed canonical provider ID remains the preferred record.
        // A historical-source ID is still selectable after expanding; it is
        // never silently linked or added to the provider record.
        const historical=item=>String(item?.player_id||'').startsWith('hist-js:')?1:0;
        return historical(a)-historical(b)||
          full(b.name)-full(a.name)||
          Number(b.matches_seen||0)-Number(a.matches_seen||0)||
          String(a.name||'').localeCompare(String(b.name||''))||
          String(a.player_id).localeCompare(String(b.player_id));
      });
      return group;
    }).sort((a,b)=>a.index-b.index);
  }
  function comparatorAutoPlayer(query,rows){
    const normalized=normalizeComparatorPlayerName(query);
    if(normalized.length<2||!Array.isArray(rows)||!rows.length)return null;
    const groups=comparatorPlayerGroups(rows);
    const unique=player=>{
      // Never auto-select one of multiple unresolved canonical IDs.
      return player&&!player.ambiguous_identity&&!groups.some(group=>group.rows.length>1&&group.rows.some(item=>String(item.player_id)===String(player.player_id)))?player:null;
    };
    const exact=rows.filter(player=>normalizeComparatorPlayerName(player?.name)===normalized);
    if(exact.length===1)return unique(exact[0]);
    const tokens=normalized.split(' ');
    if(tokens.length>1&&(tokens[0].length===1||tokens.at(-1).length===1))return null;
    const surname=rows.filter(player=>{
      const parts=normalizeComparatorPlayerName(player?.name).split(' ').filter(Boolean);
      return parts.length&&parts[parts.length-1]===normalized;
    });
    if(surname.length===1)return unique(surname[0]);
    if(normalized.length>=4&&rows.length===1)return unique(rows[0]);
    return null;
  }
  function comparatorSelectPlayer(side,player){
    const s=comparatorState();
    if(!player||![0,1].includes(Number(side)))return false;
    if(player.ambiguous_identity)return false;
    const other=s.players[1-Number(side)];
    if(other&&(String(other.player_id)===String(player.player_id)||
       normalizeComparatorPlayerName(other.name)===normalizeComparatorPlayerName(player.name))){
      s.error=lcopy('This player is already selected on the other side.','Tento hráč je už vybraný na druhej strane.','Tento hráč je již vybraný na druhé straně.');
      return false;
    }
    s.players[Number(side)]={player_id:player.player_id,name:player.name,rank:player.rank||null,tour:s.tour};
    s.search[Number(side)]=[];
    s.expandedGroups[Number(side)]=[];
    s.searchSeq[Number(side)]+=1;
    s.result=null;
    s.error='';
    return true;
  }
  function comparatorSearchHtml(side){
    const s=comparatorState(),rows=Array.isArray(s.search?.[side])?s.search[side]:[];
    if(!rows.length)return '';
    const groups=comparatorPlayerGroups(rows);
    const visible=groups.flatMap(group=>{
      // Presentation only: never merge historical/canonical IDs or match rows.
      const canonical=group.rows.filter(player=>!String(player.player_id||'').startsWith('hist-js:'));
      const candidates=canonical.length?canonical:group.rows;
      const full=group.shortNameGrouped?candidates.filter(player=>{
        const tokens=normalizeComparatorPlayerName(player.name).split(' ');
        return tokens.length>=2&&tokens.every(token=>token.length>1);
      }):[];
      const display=full.length?full:candidates;
      if(!display.length)return [];
      // Exactly one visible suggestion per normalized person name. Several
      // unresolved provider IDs share a label but are NOT a selectable ID.
      const first=display[0];
      return [{...first,ambiguous_identity:Boolean(first.ambiguous_identity)||display.length>1}];
    });
    const other=s.players[1-side];
    return `<div class="comparator-search-results">${visible.map(player=>{
      const alreadySelected=other&&(String(other.player_id)===String(player.player_id)||
        normalizeComparatorPlayerName(other.name)===normalizeComparatorPlayerName(player.name));
      const blocked=player.ambiguous_identity||alreadySelected;
      const status=player.ambiguous_identity
        ?lcopy('Identity needs verification','Identitu treba overiť','Identitu je třeba ověřit')
        :alreadySelected?lcopy('Already selected','Už vybraný','Již vybraný'):'';
      return `<button type="button" class="comparator-search-primary${blocked?' is-unavailable':''}" ${blocked?'disabled aria-disabled="true"':''} data-comparator-select="${side}" data-player-id="${escapeHtml(String(player.player_id||''))}" data-player-name="${escapeHtml(String(player.name||''))}" data-player-rank="${escapeHtml(String(player.rank??''))}"><strong>${escapeHtml(player.name||'—')}</strong><span>${escapeHtml(status||(String(player.tour||'').toUpperCase()+(Number(player.rank)>0?' · #'+String(player.rank):'')))}</span></button>`;
    }).join('')}</div>`;
  }

  function comparatorOfferFixtureId(left,right,tour,surface){
    const wanted=[String(left),String(right)].sort().join('|');
    const rows=['daily_picks','prime_picks','top_daily_picks','value_picks','upcoming','board_upcoming']
      .flatMap(key=>Array.isArray(state.feed?.[key])?state.feed[key]:[]);
    const ids=new Set();
    for(const row of rows){
      const fixture=row.fixture||row;
      const id=String(row.event_id||fixture.event_id||row.id||'');
      const pair=['player1','player2'].map(side=>String((fixture[side]||row[side])?.id||'')).sort().join('|');
      const started=Date.parse(fixture.scheduled_at||row.scheduled_at);
      if(/^[1-9]\d{0,17}$/.test(id)&&pair===wanted&&started>Date.now()&&
          String(fixture.tour||row.tour||'').toLowerCase()===tour&&
          String(fixture.surface||row.surface||'').toLowerCase().replaceAll(' ','_')===surface)ids.add(id);
    }
    return ids.size===1?[...ids][0]:'';
  }

  function pointAnalysisHtml(result){
    const card=result.match_context?.analysis_v2;
    if(!card)return '';
    const names=Object.fromEntries([result.player1,result.player2].map(p=>[p.player_id,p.name]));
    const pair=card.players.map(id=>names[id]||'--');
    const number=v=>typeof v==='number'?v.toFixed(1):'--';
    const percent=v=>typeof v==='number'?number(v*100)+' %':'--';
    const two=(v,format)=>Array.isArray(v)?v.map(format).join(' / '):'--';
    const entries=(obj,format)=>obj&&typeof obj==='object'?Object.entries(obj).map(([k,v])=>k+' · '+format(v)):['--'];
    const block=(key,label,lines)=>{
      const n=card[key]?.matches;
      return `<section><h5>${escapeHtml(label)}</h5><small>Zápasy · ${escapeHtml(Array.isArray(n)?n.join(' / '):String(n??'--'))}</small>${lines.map(line=>'<p>'+escapeHtml(String(line))+'</p>').join('')}</section>`;
    };
    const value=k=>card[k]?.value;
    const f=value('favorite'),s=value('scenarios'),o=value('other_projections'),form=value('form_vs_elo');
    const sides=(key,fn)=>Array.isArray(value(key))?value(key).map((v,i)=>pair[i]+' · '+fn(v)):['--'];
    return `<article class="point-analysis"><h4>Analýza zápasu v2</h4><p>${escapeHtml(pair.join(' / '))}</p><div>${[
      block('favorite','Favorit',[names[f?.player_id]||'--','Bodový model · '+two(f?.probabilities,percent),'BlinQ % · '+(names[result.match_context.selection_id]||'--')+' · '+percent(result.match_context.blinq_probability)]),
      block('set_score','Skóre na sety',entries(value('set_score'),percent)),
      block('scenarios','Scenáre',['Aspoň set · '+two(s?.at_least_one_set,percent),'Prvý set · '+two(s?.first_set,percent),'Obrat po strate setu · '+two(s?.comeback_given_first_set_loss,percent)]),
      block('exact_score','Najpravdepodobnejšie skóre',[...(value('exact_score')?.match_top3?.slice(0,3).map(x=>x.scores.join(', ')+' · '+percent(x.probability))||['--']),...(value('exact_score')?.by_set||[]).map(x=>x.set+'. set · '+x.top.slice(0,3).map(v=>v.score+' ('+percent(v.probability_if_played)+')').join(', '))]),
      block('serve_return','Podanie / return',sides('serve_return',v=>percent(v.serve_point)+' / '+percent(v.return_point))),
      block('predicted_stats','Esá / dvojchyby / brejky',sides('predicted_stats',v=>[v.aces,v.double_faults,v.breaks].map(x=>number(x?.value)).join(' / '))),
      block('other_projections','Gemy · over / under',entries(o?.totals,v=>percent(v.over)+' / '+percent(v.under))),
      block('other_projections','Handicap gemov',entries(o?.handicap,v=>two(v,percent))),
      block('other_projections','Aspoň jeden tiebreak',[percent(o?.tiebreak)]),
      block('form_vs_elo','Forma oproti Elo',['Elo · '+two(form?.elo_probability,percent),'Odchýlka · '+two(form?.recent_win_rate_minus_expected,v=>typeof v==='number'?number(v*100)+' p. b.':'--')]),
      block('head_to_head','Vzájomné zápasy',[two(value('head_to_head'),String)]),
      block('opponent_style','Štýl súpera',[two(value('opponent_style'),String)]),
      block('court_speed','Rýchlosť kurtu',[number(value('court_speed'))])
    ].join('')}</div></article>`;
  }
  function comparatorResultHtml(result){
    if(!result)return '';
    const p1=result.player1||{},p2=result.player2||{},a=p1.stats||{},b=p2.stats||{},h=result.h2h||{},fresh=result.artifact||{};
    const valid=v=>v!==null&&v!==undefined&&v!==''&&Number.isFinite(Number(v));
    const num=(v,dp=0)=>valid(v)?Number(v).toLocaleString(undefined,{minimumFractionDigits:dp,maximumFractionDigits:dp}):'—';
    const pct=v=>valid(v)?num(Number(v)*100,1)+' %':'—';
    const form=x=>valid(x?.matches)&&Number(x.matches)>0&&valid(x?.wins)?`${num(100*Number(x.wins)/Number(x.matches))} % (${num(x.wins)}/${num(x.matches)})`:'—';
    const quality=(x,key)=>valid(x?.surface_quality_samples?.[key])&&Number(x.surface_quality_samples[key])>=3&&valid(x?.[`surface_${key}_quality`])
       ?`${num(x[`surface_${key}_quality`],3)} · n=${num(x.surface_quality_samples[key])}`:'—';
    const rest=v=>valid(v)?`${num(v)} ${lcopy('days','dní','dní')}`:'--';
    const load=v=>`${valid(v?.matches)?num(v.matches):'--'} / ${valid(v?.sets)?num(v.sets):'--'}`;
    const context=result.match_context||{},speed=context.court_speed;
    const setting=context.setting==='indoor'?lcopy('Indoor','Hala','Hala'):
      context.setting==='outdoor'?lcopy('Outdoor','Vonku','Venku'):'--';
    const speedText=valid(speed?.value)?`${num(speed.value,1)} · n=${num(speed.matches)}`:'--';
    const offerPlayer=[p1,p2].find(player=>String(player.player_id)===String(context.selection_id||''));
    const matchFacts=[
      [lcopy('Setting','Hala / vonku','Hala / venku'),setting],
      [lcopy('Court speed (100 = surface average)','Rýchlosť kurtu (100 = priemer povrchu)','Rychlost kurtu (100 = průměr povrchu)'),speedText],
      ['BlinQ %',valid(context.blinq_probability)?pct(context.blinq_probability):'--'],
      [lcopy('Offer odds','Kurz z ponuky','Kurz z nabídky'),valid(context.odds)?num(context.odds,2):'--'],
    ];
    const better=(a,b)=>valid(a)&&valid(b)&&Number(a)!==Number(b)?(Number(a)>Number(b)?1:2):0;
    const stat=(label,v1,v2,hint='',best=0)=>`<div class="comparator-stat-row"><span>${escapeHtml(label)}${hint?`<small>${escapeHtml(hint)}</small>`:''}</span><strong class="${best===1?'compare-better':''}">${escapeHtml(String(v1))}</strong><strong class="${best===2?'compare-better':''}">${escapeHtml(String(v2))}</strong></div>`;
    const strip=x=>(x.recent_results||[]).length?(x.recent_results||[]).map(item=>`<span class="comparator-form-chip ${item.result==='W'?'won':'lost'}" title="${escapeHtml((item.result==='W'?lcopy('Win','Výhra','Výhra'):lcopy('Loss','Prehra','Prohra'))+' · '+String(item.surface||''))}">${item.result==='W'?'W':'L'}</span>`).join(''):`<small>${escapeHtml(lcopy('No verified results','Bez dostupných výsledkov','Bez dostupných výsledků'))}</small>`;
    const winRate=x=>Number(x?.matches)>0&&Number.isFinite(Number(x?.wins))?Math.max(0,Math.min(100,100*Number(x.wins)/Number(x.matches))):null;
    const bar=x=>winRate(x)===null?'':`<div class="comparator-win-meter" role="img" aria-label="${escapeHtml(lcopy('Win rate','Úspešnosť','Úspěšnost')+' '+num(winRate(x))+' %')}"><span style="width:${winRate(x).toFixed(1)}%"></span></div>`;
    // A descriptive rolling win-rate chart, not a predicted probability. Each
    // point corresponds to a completed match, not an equal amount of time.
    const surfaceTrend=x=>{
      const rows=(Array.isArray(x?.surface_recent_results)?x.surface_recent_results:[])
        .filter(row=>(row?.result==='W'||row?.result==='L')&&/^\d{4}-\d{2}-\d{2}T/.test(String(row?.played_at||'')))
        .slice(-20);
      const label=lcopy('Selected-surface form trend','Trend formy na povrchu','Trend formy na povrchu');
      if(rows.length<5)return `<div class="comparator-trend-empty">${escapeHtml(label)} · ${escapeHtml(lcopy('At least 5 recorded matches required','Treba aspoň 5 evidovaných zápasov','Je třeba alespoň 5 evidovaných zápasů'))}</div>`;
      const points=rows.slice(4).map((row,i)=>{
        const five=rows.slice(i,i+5);
        const rate=five.filter(item=>item.result==='W').length/5;
        const px=13+274*(rows.length===5?0.5:i/(rows.length-5));
        return [px.toFixed(1),(65-55*rate).toFixed(1)];
      });
      const line=points.map(p=>p.join(',')).join(' ');
      const first=rows[4].played_at.slice(0,10),last=rows[rows.length-1].played_at.slice(0,10);
      const lastRate=rows.slice(-5).filter(item=>item.result==='W').length*20;
      const summary=`${label}: ${lastRate} %, ${rows.length} ${lcopy('matches','zápasov','zápasů')}, ${first} – ${last}`;
      return `<div class="comparator-trend">
        <div class="comparator-trend-head"><span>${escapeHtml(label)}</span><strong>${lastRate} %</strong></div>
        <svg viewBox="0 0 300 76" role="img" aria-label="${escapeHtml(summary)}" focusable="false" preserveAspectRatio="none">
          <path d="M13 10H287 M13 37.5H287 M13 65H287" class="comparator-trend-grid"/>
          <polyline class="comparator-trend-line" points="${line}"/>
          <circle class="comparator-trend-end" cx="${points[points.length-1][0]}" cy="${points[points.length-1][1]}" r="3"/>
        </svg>
        <div class="comparator-trend-axis"><time>${escapeHtml(first)}</time><time>${escapeHtml(last)}</time></div>
        <small>${escapeHtml(lcopy('Rolling 5-match win rate · chronological matches, not equally spaced calendar time · n=','Úspešnosť za 5 zápasov · chronologicky podľa zápasov, nie kalendárnych odstupov · n=','Úspěšnost za 5 zápasů · chronologicky podle zápasů, ne kalendářních odstupů · n='))}${rows.length}</small>
      </div>`;
    };
    const coverageBadge=(label,value)=>{
      const n=Number(value);
      const count=Number.isFinite(n)&&n>=0?Math.floor(n):0;
      const cls=count>=10?'strong':count>=3?'partial':'thin';
      return `<span class="comparator-evidence-badge ${cls}" title="${escapeHtml(lcopy('Coverage only, not calibrated predictive confidence','Iba pokrytie dát, nie kalibrovaná istota predikcie','Jen pokrytí dat, ne kalibrovaná jistota predikce'))}"><b>${escapeHtml(label)}</b> n=${count}</span>`;
    };
    const playerCoverage=x=>`<div class="comparator-evidence-badges" aria-label="${escapeHtml(lcopy('Recorded statistics by type','Počty zaznamenaných štatistík','Počty zaznamenaných statistik'))}">
      ${coverageBadge(lcopy('Serve','Servis','Servis'),x?.surface_quality_samples?.serve)}
      ${coverageBadge(lcopy('Return','Return','Return'),x?.surface_quality_samples?.return)}
      ${coverageBadge(lcopy('BP saved','Záchr. BP','Odvr. BP'),x?.surface_special_rates?.break_point_save?.matches)}
      ${coverageBadge(lcopy('BP won','Prem. BP','Prom. BP'),x?.surface_special_rates?.break_point_convert?.matches)}
    </div>`;
    const playerForm=(player,x)=>`<article class="comparator-form-card">
      <h5>${escapeHtml(player.name||'—')}</h5>
      <div class="comparator-form-numbers"><span>${escapeHtml(lcopy('Last 5','Posledných 5','Posledních 5'))}<b>${escapeHtml(form(x.recent_5))}</b></span><span>${escapeHtml(lcopy('Last 10','Posledných 10','Posledních 10'))}<b>${escapeHtml(form(x.recent_10))}</b></span></div>
      ${bar(x.recent_10)}
      <div class="comparator-form-tape" aria-label="${escapeHtml(lcopy('Results oldest to newest','Výsledky od najstaršieho','Výsledky od nejstaršího'))}">${strip(x)}</div>
      <div class="comparator-surface-form">
        <div class="comparator-surface-caption"><span>${escapeHtml(lcopy('Surface last 10','Povrch · posledných 10','Povrch · posledních 10'))}</span><b>${escapeHtml(form(x.surface_recent_10))}</b></div>
        ${bar(x.surface_recent_10)}
        <small>${escapeHtml(lcopy('Only completed matches on selected surface; not a prediction confidence score.','Len dokončené zápasy na vybranom povrchu; nejde o istotu predikcie.','Jen dokončené zápasy na vybraném povrchu; nejde o jistotu predikce.'))}</small>
      </div>
      ${surfaceTrend(x)}
      ${playerCoverage(x)}
      <small class="comparator-evidence-caption">${escapeHtml(lcopy('Sample coverage, not model reliability','Pokrytie vzoriek, nie spoľahlivosť modelu','Pokrytí vzorků, ne spolehlivost modelu'))}</small>
    </article>`;
    const h2h=(record,label)=>`<div class="comparator-h2h-line"><span>${escapeHtml(label)}</span><strong>${Number(record?.matches)>0?escapeHtml(`${num(record.player1_wins)} : ${num(record.player2_wins)}`):'—'}</strong><small>${Number(record?.matches)>0?escapeHtml(`${num(record.matches)} ${lcopy('matches','zápasov','zápasů')}`):escapeHtml(lcopy('No recorded meetings','Bez evidovaných zápasov','Bez evidovaných zápasů'))}</small></div>`;
    const signals=(result.factors||[]).map(item=>`<span class="comparator-factor"><span>${escapeHtml(item.label||'')}</span><b>${escapeHtml(String(item.advantage_player_id)===String(p1.player_id)?p1.name:p2.name)}</b></span>`).join('');
    const band=String(result.confidence?.data_band||'low').toLowerCase();
    const qBand=String(result.quality?.band||band).toLowerCase(),qs=result.quality||{};
    const qName=qBand==='high'?lcopy('high','vysoká','vysoká'):qBand==='medium'?lcopy('medium','stredná','střední'):lcopy('low','nízka','nízká');
    const qCounts=valid(qs.player1_matches)&&valid(qs.player2_matches)
      ?` · ${num(qs.player1_matches)} / ${num(qs.player2_matches)} ${lcopy('matches','zápasov','zápasů')}`+(valid(qs.player1_surface_matches)&&valid(qs.player2_surface_matches)?` · ${lcopy('surface','povrch','povrch')} ${num(qs.player1_surface_matches)} / ${num(qs.player2_surface_matches)}`:''):'';
    const sample=lcopy('Data quality','Kvalita dát','Kvalita dat')+': '+qName+qCounts;
    const left=valid(p1.probability)?Math.max(0,Math.min(100,Number(p1.probability)*100)):50;
    const special=(x,key)=>{
      const metric=x?.surface_special_rates?.[key];
      return Number(metric?.matches)>=3&&valid(metric?.mean)&&Number(metric.mean)>=0&&Number(metric.mean)<=1
        ?pct(metric.mean)+' · n='+num(metric.matches):'—';
    };
    const marketRows=(key,label)=>{
      const data=result.markets?.[key],v1=data?.player1,v2=data?.player2;
      if(data?.data_quality==='low_data')return `<article class="comparator-market-card"><h5>${escapeHtml(label)}</h5><p>-- · ${escapeHtml(lcopy('Insufficient data','Málo dát','Málo dat'))}</p></article>`;
      const estimate=x=>valid(x?.estimate)?num(x.estimate,1)+' · n='+num(x.samples)+' ('+lcopy('effective','efekt.','efekt.')+' '+num(x.effective_samples,1)+')':'—';
      const total=valid(data?.total_estimate)?num(data.total_estimate,1):'—';
      const maxEstimate=Math.max(Number(v1?.estimate)||0,Number(v2?.estimate)||0);
      const comparison=maxEstimate>0&&valid(v1?.estimate)&&valid(v2?.estimate)
        ?`<div class="comparator-market-bars" role="img" aria-label="${escapeHtml(label+': '+String(p1.name||'—')+' '+num(v1.estimate,1)+', '+String(p2.name||'—')+' '+num(v2.estimate,1))}"><span class="comparator-market-bar comparator-market-bar-first"><i style="width:${Math.max(0,Math.min(100,100*Number(v1.estimate)/maxEstimate)).toFixed(1)}%"></i></span><span class="comparator-market-bar comparator-market-bar-second"><i style="width:${Math.max(0,Math.min(100,100*Number(v2.estimate)/maxEstimate)).toFixed(1)}%"></i></span></div>`
        :'';
      const evidence=x=>x&&valid(x.estimate)
        ?lcopy('Last stat','Posledná štat.','Poslední stat.')+': '+String(x.last_stat_match||'—').slice(0,10)
          +' · '+lcopy('Reliability','Spoľahlivosť','Spolehlivost')+': '+String(x.quality_band||'—')
          +(Array.isArray(x.illustrative_range)?' · '+lcopy('Approx. range','Orientačný rozsah','Orientační rozsah')+' '+num(x.illustrative_range[0],1)+'–'+num(x.illustrative_range[1],1):'')
        :lcopy('Insufficient or outdated verified statistics','Nedostatočné alebo zastarané overené štatistiky','Nedostatečné nebo zastaralé ověřené statistiky');
      return `<article class="comparator-market-card">
        <h5>${escapeHtml(label)}</h5>
        <div class="comparator-market-values"><span>${escapeHtml(p1.name||'—')}<strong>${escapeHtml(estimate(v1))}</strong></span><span>${escapeHtml(p2.name||'—')}<strong>${escapeHtml(estimate(v2))}</strong></span></div>
        ${comparison}
        <p>${escapeHtml(lcopy('Projected combined total','Projekcia spolu','Projekce celkem'))}: <b>${escapeHtml(total)}</b></p>
        <p>${escapeHtml(p1.name||'—')}: <small>${escapeHtml(evidence(v1))}</small></p>
        <p>${escapeHtml(p2.name||'—')}: <small>${escapeHtml(evidence(v2))}</small></p>
        <small>${escapeHtml(lcopy('Historical estimate, not a bookmaker line. Verified historical samples.','Odhad z histórie, nie vypísaná stávková hranica. Overená história hráčov.','Odhad z historie, ne sázková hranice. Ověřená historie hráčů.'))}</small>
      </article>`;
    };
    const marketCards=marketRows('aces',lcopy('Aces','Esá','Esa'))+
      marketRows('double_faults',lcopy('Double faults','Dvojchyby','Dvojchyby'));
    const evidenceCutoff=String(fresh.cutoff_utc||result.evidence?.history_cutoff_utc||'');
    const ageNote=valid(fresh.age_hours)?' · '+num(fresh.age_hours,1)+' h':'';
    const cutoffNote=evidenceCutoff?evidenceCutoff.slice(0,16).replace('T',' ')+' UTC':'—';
    const canonicalLatest=String(fresh.latest_canonical_completed_match_utc||'').slice(0,10)||'—';
    const statLatest=String(fresh.latest_market_stat_match_by_tour?.[result.tour]||'').slice(0,10)||'—';
    const lastDate=x=>String(x?.last_completed_match_utc||'').slice(0,10)||'—';
    return `<section class="comparator-result comparator-analytics" aria-live="polite">
      <header class="comparator-result-head"><small>${escapeHtml(lcopy('MATCH ANALYSIS','ANALÝZA ZÁPASU','ANALÝZA ZÁPASU'))}</small><h3>${escapeHtml(p1.name||'—')} <em>vs</em> ${escapeHtml(p2.name||'—')}</h3><p>${escapeHtml(lcopy('Model favourite','Favorit modelu','Favorit modelu'))}: <b>${escapeHtml(result.winner?.name||'—')}</b></p></header>
      <div class="comparator-prob-grid">
        ${[p1,p2].map(player=>`<article><small>${escapeHtml(player.name||'—')}</small><span>BlinQ · ${escapeHtml(lcopy('model probability','pravdepodobnosť modelu','pravděpodobnost modelu'))}</span><strong>${escapeHtml(pct(player.probability))}</strong><span>${escapeHtml(lcopy('Offer odds','Kurz v ponuke','Kurz v nabídce'))} <b>${player===offerPlayer&&valid(context.odds)?escapeHtml(num(context.odds,2)):'--'}</b></span><span>${escapeHtml(lcopy('Fair odds','Férový kurz','Férový kurz'))} ${escapeHtml(num(player.fair_odds,2))}</span></article>`).join('')}
      </div>
      <div class="comparator-prob-meter" role="img" aria-label="${escapeHtml(`${p1.name}: ${pct(p1.probability)}, ${p2.name}: ${pct(p2.probability)}`)}"><span style="width:${left.toFixed(2)}%"></span></div>
      <div class="comparator-quality"><b>${escapeHtml(sample)}</b><span>${escapeHtml(String(result.tour||'').toUpperCase())} · ${escapeHtml(String(result.surface||'').replace('_',' '))} · ${escapeHtml(lcopy('max sets','max. setov','max. setů'))} ${escapeHtml(String(result.best_of||3))}</span></div>
      <div class="comparator-analytics-body">
        <dl class="comparator-match-facts" aria-label="${escapeHtml(lcopy('Pre-match context','Predzápasový kontext','Předzápasový kontext'))}">
          ${matchFacts.map(([label,value])=>`<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`).join('')}
          ${offerPlayer?.name?`<div><dt>${escapeHtml(lcopy('Offer selection','Výber v ponuke','Výběr v nabídce'))}</dt><dd>${escapeHtml(offerPlayer.name)}</dd></div>`:''}
        </dl>
        <div class="comparator-evidence-time" role="status">${escapeHtml(lcopy('Verified snapshot cutoff','Cutoff overeného snapshotu','Cutoff ověřeného snapshotu'))}: <strong>${escapeHtml(cutoffNote)}</strong>${escapeHtml(ageNote)} ${fresh.stale?escapeHtml(lcopy('· older snapshot','· starší snapshot','· starší snapshot')):''}
          <span> · ${escapeHtml(lcopy('Last canonical match','Posledný zápas CDB','Poslední zápas CDB'))}: ${escapeHtml(canonicalLatest)}</span>
          <span> · ${escapeHtml(lcopy('Last market stats for tour','Posledná štatistika okruhu','Poslední statistika okruhu'))}: ${escapeHtml(statLatest)}</span></div>
        <div class="comparator-section-head"><h4>${escapeHtml(lcopy('Recent form','Aktuálna forma','Aktuální forma'))}</h4><small>${escapeHtml(lcopy('Completed matches before snapshot · oldest → newest','Zápasy pred snapshotom · od najstaršieho','Zápasy před snapshotem · od nejstaršího'))}</small></div>
        <div class="comparator-form-cards">${playerForm(p1,a)}${playerForm(p2,b)}</div>
        <div class="comparator-insight-grid">
          <article class="comparator-insight-card"><h4>${escapeHtml(lcopy('Head-to-head','Vzájomné zápasy','Vzájemné zápasy'))}</h4>
            <div class="comparator-h2h-names"><span>${escapeHtml(p1.name||'—')}</span><span>${escapeHtml(p2.name||'—')}</span></div>
            ${h2h(h.overall,lcopy('All surfaces','Celkovo','Celkem'))}
            ${h2h(h.surface,lcopy('Selected surface','Na povrchu','Na povrchu'))}
          </article>
          <article class="comparator-insight-card"><h4>${escapeHtml(lcopy('Rest & sample depth','Oddych a vzorka','Odpočinek a vzorek'))}</h4>
            ${stat(lcopy('Days since last match','Dni od posledného zápasu','Dny od posledního zápasu'),rest(a.days_since_last_match),rest(b.days_since_last_match))}
            ${stat(lcopy('Last 7 days','Posledných 7 dní','Posledních 7 dní'),load(a.fatigue_7d),load(b.fatigue_7d),lcopy('Matches / sets','Zápasy / sety','Zápasy / sety'))}
            ${stat(lcopy('Last 14 days','Posledných 14 dní','Posledních 14 dní'),load(a.fatigue_14d),load(b.fatigue_14d),lcopy('Matches / sets','Zápasy / sety','Zápasy / sety'))}
            ${stat(lcopy('Last completed match','Posledný započítaný zápas','Poslední započtený zápas'),lastDate(a),lastDate(b))}
            ${stat(lcopy('Recorded matches','Evidované zápasy','Evidované zápasy'),num(a.history_matches),num(b.history_matches))}
            ${stat(lcopy('Matches on surface','Zápasy na povrchu','Zápasy na povrchu'),num(a.surface_matches),num(b.surface_matches))}
          </article>
        </div>
        <div class="comparator-section-head"><h4>${escapeHtml(lcopy('Aces & double faults','Esá a dvojchyby','Esa a dvojchyby'))}</h4><small>${escapeHtml(lcopy('Pre-match projections from canonical completed matches','Predzápasové projekcie z dokončených zápasov CDB','Předzápasové projekce z dokončených zápasů CDB'))}</small></div>
        <div class="comparator-market-grid">${marketCards}</div>
        <div class="comparator-section-head"><h4>${escapeHtml(lcopy('Performance','Výkonnosť','Výkonnost'))}</h4><small>${escapeHtml(lcopy('Measured data, not bookmaker odds','Uložené dáta, nie stávkové kurzy','Uložená data, ne sázkové kurzy'))}</small></div>
        <div class="comparator-stats">
          <div class="comparator-stat-row comparator-stat-head"><span></span><strong>${escapeHtml(p1.name||'—')}</strong><strong>${escapeHtml(p2.name||'—')}</strong></div>
          ${stat(lcopy('Ranking','Rebríček','Žebříček'),valid(p1.rank)&&Number(p1.rank)>0?'#'+num(p1.rank):'—',valid(p2.rank)&&Number(p2.rank)>0?'#'+num(p2.rank):'—')}
          ${stat(lcopy('Overall Elo','Celkové Elo','Celkové Elo'),num(a.overall_elo,1),num(b.overall_elo,1),'',better(a.overall_elo,b.overall_elo))}
          ${stat(lcopy('Surface Elo','Povrchové Elo','Povrchové Elo'),num(a.surface_elo,1),num(b.surface_elo,1),'',better(a.surface_elo,b.surface_elo))}
          ${stat(lcopy('Wins · last 5','Výhry · posledných 5','Výhry · posledních 5'),form(a.recent_5),form(b.recent_5))}
          ${stat(lcopy('Wins · last 10','Výhry · posledných 10','Výhry · posledních 10'),form(a.recent_10),form(b.recent_10))}
          ${stat(lcopy('Wins · last 20','Výhry · posledných 20','Výhry · posledních 20'),form(a.recent_20),form(b.recent_20))}
          ${stat(lcopy('Wins · surface last 10','Výhry · povrch/10','Výhry · povrch/10'),form(a.surface_recent_10),form(b.surface_recent_10))}
          ${stat(lcopy('Wins · surface last 20','Výhry · povrch/20','Výhry · povrch/20'),form(a.surface_recent_20),form(b.surface_recent_20))}
          ${stat(lcopy('Serve quality index','Index kvality servisu','Index kvality servisu'),quality(a,'serve'),quality(b,'serve'),lcopy('0–1 index · minimum 3 available surface samples','Index 0–1 · min. 3 dostupné vzorky na povrchu','Index 0–1 · min. 3 dostupné vzorky na povrchu'))}
          ${stat(lcopy('Return quality index','Index kvality returnu','Index kvality returnu'),quality(a,'return'),quality(b,'return'),lcopy('0–1 index · not raw point-win percentage','Index 0–1 · nie priamo % vyhraných bodov','Index 0–1 · ne přímo % vyhraných bodů'))}
          ${stat(lcopy('Break-point save rate','Úspešnosť záchrany brejkbalov','Úspěšnost odvrácení brejkbolů'),special(a,'break_point_save'),special(b,'break_point_save'),lcopy('Observed charting fraction on selected surface · min. 3 samples','Pozorovaný podiel na povrchu · min. 3 vzorky','Pozorovaný podíl na povrchu · min. 3 vzorky'))}
          ${stat(lcopy('Break-point conversion','Premenené brejkbaly','Proměněné brejkboly'),special(a,'break_point_convert'),special(b,'break_point_convert'))}
          ${stat(lcopy('First-strike serve','Prvý úder po servise','První úder po podání'),special(a,'first_strike'),special(b,'first_strike'))}
          ${stat(lcopy('Return in play','Return v hre','Return ve hře'),special(a,'return_in_play'),special(b,'return_in_play'))}
        </div>
        ${signals?`<div class="comparator-section-head"><h4>${escapeHtml(lcopy('Supporting signals','Podporné signály','Podpůrné signály'))}</h4><small>${escapeHtml(lcopy('Direction of evidence, not causal model attribution','Smer signálov, nie vyčíslený vplyv na model','Směr signálů, ne vyčíslený vliv na model'))}</small></div><div class="comparator-factors">${signals}</div>`:''}
        <p class="comparator-analytics-note">${escapeHtml(lcopy('Model probabilities are estimates, not guaranteed results. Missing or limited samples are marked —. Only completed historical data before the UTC-day cutoff are used; no live odds.','Pravdepodobnosti sú odhady modelu, nie garancia. Chýbajúce alebo malé vzorky sú označené —. Používa sa len história pred dennou UTC uzávierkou, bez LIVE kurzov.','Pravděpodobnosti jsou odhady modelu, ne záruka. Chybějící nebo malé vzorky jsou označené —. Použita je jen historie před denní UTC uzávěrkou, bez LIVE kurzů.'))}</p>
      </div>
      ${pointAnalysisHtml(result)}
      <footer><span>${escapeHtml(lcopy('Model','Model','Model'))}: ${escapeHtml(shortModelVersion(result.model_version)||'—')}</span><span>${escapeHtml(lcopy('Snapshot','Snapshot','Snapshot'))}: ${escapeHtml(String(fresh.generated_at||'—').replace('T',' ').slice(0,16))} UTC</span></footer>
    </section>`;
  }
  const bracketComparison = {
    allowed: bracketAnalysisAllowed,
    accessMessage(){
      return lcopy('Match analysis is available in a higher plan.',
        'Analýza zápasu je dostupná vo vyššom programe.',
        'Analýza zápasu je dostupná ve vyšším programu.');
    },
    context(match){
      const context=match.analysis_context;
      if(context&&['atp','wta'].includes(context.tour)
        &&['hard','clay','grass','indoor_hard'].includes(context.surface)
        &&[3,5].includes(context.best_of)){
        return {tour:context.tour,surface:context.surface,bestOf:context.best_of};
      }
      const pools=[state.feed?.upcoming,state.feed?.board_upcoming,state.feed?.daily_picks];
      const row=match.event_id && pools.flatMap(rows=>Array.isArray(rows)?rows:[])
        .find(row=>String(row.event_id||row.id||'')===String(match.event_id));
      const fixture=row?.fixture||row;
      const tour=[fixture?.tour,row?.tour,context?.tour].map(value=>String(value||'').trim().toLowerCase())
        .find(value=>['atp','wta'].includes(value));
      const surface=[fixture?.surface,row?.surface,context?.surface].map(value=>String(value||'').trim().toLowerCase().replace(/[ -]+/g,'_'))
        .find(value=>['hard','clay','grass','indoor_hard'].includes(value));
      const bestOf=[fixture?.best_of,row?.best_of,context?.best_of].map(Number).find(value=>value===3||value===5);
      return {tour:tour||'',surface:surface||'',bestOf:bestOf||null};
    },
    search(name,tour){return BlinqAuth.comparatorPlayers(name,tour);},
    load(left,right,tour,surface,best_of,event_id){
      const pair={tour,surface,best_of,event_id};
      for(const [index,player] of [left,right].entries()){
        pair[`player${index+1}${player.player_id?'_id':''}`]=player.player_id||player.name;
      }
      return BlinqAuth.comparatorCompare(pair,'bracket');
    },
    render(host,result){host.innerHTML=comparatorResultHtml(result);},
  };
  function renderComparatorRoute(){
    const s=comparatorState(),p1=s.players[0],p2=s.players[1],major=comparatorGrandSlamContext(s.tour,s.surface);
    return `<section class="comparator-shell">
      <form id="comparatorForm" class="comparator-form">
        <div class="comparator-context">
          <label><span>${escapeHtml(lcopy('Tour','Okruh','Okruh'))}</span><select id="comparatorTour"><option value="atp"${s.tour==='atp'?' selected':''}>ATP</option><option value="wta"${s.tour==='wta'?' selected':''}>WTA</option></select></label>
          <label><span>${escapeHtml(lcopy('Surface','Povrch','Povrch'))}</span><select id="comparatorSurface"><option value="hard"${s.surface==='hard'?' selected':''}>Hard</option><option value="clay"${s.surface==='clay'?' selected':''}>Clay</option><option value="grass"${s.surface==='grass'?' selected':''}>Grass</option><option value="indoor_hard"${s.surface==='indoor_hard'?' selected':''}>Indoor hard</option></select></label>
          <label><span>${escapeHtml(lcopy('Maximum sets','Max. počet setov','Max. počet setů'))}</span><select id="comparatorBestOf"><option value="3"${Number(s.bestOf)===3?' selected':''}>3</option>${s.tour==='atp'?`<option value="5"${Number(s.bestOf)===5?' selected':''}>5</option>`:''}</select>${major&&s.tour==='atp'&&s.bestOfAuto? `<small class="comparator-auto-note">${escapeHtml(major)} · AUTO</small>`:''}</label>
        </div>
        <div class="comparator-player-grid">
          ${[0,1].map(side=>`<label class="comparator-player-field ${s.players[side]?'is-selected':''}"><span>${escapeHtml(side===0?lcopy('Player 1','Hráč 1','Hráč 1'):lcopy('Player 2','Hráč 2','Hráč 2'))}</span><input type="search" id="comparatorPlayer${side}" data-comparator-input="${side}" autocomplete="off" placeholder="${escapeHtml(lcopy('Type a name…','Napíš meno…','Napiš jméno…'))}" value="${escapeHtml(comparatorPlayerLabel(s.players[side]))}"/>${s.players[side]?`<small class="comparator-player-confirmed">✓ ${escapeHtml(lcopy('selected','vybraný','vybraný'))}${Number(s.players[side]?.rank)>0?` · #${escapeHtml(String(s.players[side].rank))}`:''}</small>`:''}<div id="comparatorSearch${side}" role="status" aria-live="polite">${comparatorSearchHtml(side)}</div></label>`).join('')}
        </div>
        ${s.error?`<div class="comparator-inline-message" role="alert">${escapeHtml(s.error)}</div>`:''}
        <div class="comparator-actions"><button class="btn btn-primary" type="submit" ${s.loading?'disabled':''}>${escapeHtml(s.loading?lcopy('Comparing…','Porovnávam…','Porovnávám…'):lcopy('Compare','Porovnať','Porovnat'))}</button></div>
      </form>
      ${s.loading?'<div class="compare-skeleton" role="status" aria-label="Načítavanie"></div>':comparatorResultHtml(s.result)}
    </section>`;
  }
  function wireComparator(){
    const host=$('routePanel'),form=$('comparatorForm');if(!host||!form)return;
    const s=comparatorState(),timers=[null,null];
    const refresh=()=>{if(state.route!=='compare')return;host.innerHTML=renderComparatorRoute();wireComparator();};
    form.querySelector('#comparatorTour')?.addEventListener('change',event=>{s.tour=event.target.value;s.bestOf=comparatorDefaultBestOf(s.tour,s.surface);s.bestOfAuto=true;s.players=[null,null];s.search=[[],[]];s.expandedGroups=[[],[]];s.result=null;s.error='';refresh();});
    form.querySelector('#comparatorSurface')?.addEventListener('change',event=>{s.surface=event.target.value;s.bestOf=comparatorDefaultBestOf(s.tour,s.surface);s.bestOfAuto=true;s.result=null;s.error='';refresh();});
    form.querySelector('#comparatorBestOf')?.addEventListener('change',event=>{s.bestOf=s.tour==='wta'?3:(Number(event.target.value)===5?5:3);s.bestOfAuto=false;s.result=null;s.error='';refresh();});
    form.querySelectorAll('[data-comparator-input]').forEach(input=>{
      const side=Number(input.dataset.comparatorInput);
      input.addEventListener('keydown',event=>{
        if(event.key==='Escape'){
          ++s.searchSeq[side];clearTimeout(timers[side]);s.search[side]=[];
          const box=$(`comparatorSearch${side}`);if(box)box.innerHTML='';
        }
      });
      input.addEventListener('input',()=>{
        const requestSeq=++s.searchSeq[side];
        s.players[side]=null;s.result=null;s.error='';s.search[side]=[];s.expandedGroups[side]=[];
        input.closest('.comparator-player-field')?.classList.remove('is-selected');
        input.closest('.comparator-player-field')?.querySelector('.comparator-player-confirmed')?.remove();
        const query=input.value.trim();clearTimeout(timers[side]);
        const box=$(`comparatorSearch${side}`);
        if(query.length<2){if(box)box.innerHTML='';return;}
        if(box)box.innerHTML=`<small class="comparator-search-status">${escapeHtml(lcopy('Searching…','Vyhľadávam…','Vyhledávám…'))}</small>`;
        const tour=s.tour;
        timers[side]=setTimeout(async()=>{
          const isCurrent=()=>s.searchSeq[side]===requestSeq&&s.tour===tour&&state.route==='compare'&&$(`comparatorPlayer${side}`)===input&&input.value.trim()===query;
          try{
            const data=await BlinqAuth.comparatorPlayers(query,tour);
            if(!isCurrent())return;
            s.search[side]=Array.isArray(data?.players)?data.players:[];
            const automatic=comparatorAutoPlayer(query,s.search[side]);
            if(automatic&&comparatorSelectPlayer(side,automatic)){refresh();return;}
            const target=$(`comparatorSearch${side}`);
            if(target)target.innerHTML=s.search[side].length?comparatorSearchHtml(side):`<small class="comparator-search-status">${escapeHtml(lcopy('No players found.','Nenašli sa žiadni hráči.','Nebyli nalezeni žádní hráči.'))}</small>`;
          }catch(error){
            if(!isCurrent())return;
            s.search[side]=[];
            const status=Number(error?.status||0);
            const message=status===401?lcopy('Sign in to search players.','Na vyhľadávanie sa prihlás.','Pro vyhledávání se přihlas.'):
              status===403?lcopy('Player search is not available for this account.','Vyhľadávanie nie je dostupné pre tento účet.','Vyhledávání není dostupné pro tento účet.'):
              status===429?lcopy('Too many searches. Try again shortly.','Priveľa vyhľadávaní. Skús to o chvíľu.','Příliš mnoho vyhledávání. Zkus to za chvíli.'):
              lcopy('Player search is temporarily unavailable.','Vyhľadávanie hráčov je dočasne nedostupné.','Vyhledávání hráčů je dočasně nedostupné.');
            const target=$(`comparatorSearch${side}`);
            if(target)target.innerHTML=`<small class="comparator-search-status comparator-search-error" role="alert">${escapeHtml(message)}</small>`;
          }
        },300);
      });
    });
    // Suggestions arrive after the initial render: delegate click and expand.
    form.addEventListener('click',event=>{
      const button=event.target.closest('[data-comparator-select]');
      if(!button||!form.contains(button))return;
      if(comparatorSelectPlayer(Number(button.dataset.comparatorSelect),{player_id:button.dataset.playerId,name:button.dataset.playerName,rank:button.dataset.playerRank||null}))refresh();
    });
    form.addEventListener('submit',async event=>{
      event.preventDefault();if(s.loading)return;
      if(!s.players[0]||!s.players[1]){s.error=lcopy('Select both players from the suggestions so their full canonical names are filled in.','Vyber oboch hráčov z ponuky, aby sa doplnilo celé meno.','Vyber oba hráče z nabídky, aby se doplnilo celé jméno.');refresh();return;}
      if(String(s.players[0].player_id)===String(s.players[1].player_id)||
         normalizeComparatorPlayerName(s.players[0].name)===normalizeComparatorPlayerName(s.players[1].name)){s.error=lcopy('Choose two different players.','Vyber dvoch rôznych hráčov.','Vyber dva různé hráče.');refresh();return;}
      s.loading=true;s.error='';s.result=null;refresh();
      try{
        const player1_id=s.players[0].player_id,player2_id=s.players[1].player_id;
        const event_id=comparatorOfferFixtureId(player1_id,player2_id,s.tour,s.surface);
        s.result=await BlinqAuth.comparatorCompare({player1_id,player2_id,event_id,tour:s.tour,surface:s.surface,best_of:Number(s.bestOf)||3});
      }catch(error){
        s.error=lcopy('Comparison is temporarily unavailable. Try again after the next data refresh.','Porovnanie je dočasne nedostupné. Skús ho po najbližšom dátovom refreshe.','Porovnání je dočasně nedostupné. Zkus ho po nejbližším datovém refreshi.');
      }finally{s.loading=false;refresh();}
    });
  }

  // Cache only rendered, already-authorized Results markup in this tab. No
  // localStorage/sessionStorage, server cache or cross-account reuse is involved.
  let resultsRouteMemo=null,resultsRenderFilteredRows=null;
  function resultsRouteKey(){
    const feed=state.feed||{},account=feed.account||{};
    return JSON.stringify([
      state.resultsFilters||{},state.resultsPage,state.resultsPageSize,
      locale,bratislavaBettingDayKey(Date.now(),6),
      feed.results_snapshot,Boolean(feed.results_boot_partial),
      Boolean(feed.results_today_ready),Boolean(feed.results_recent_ready),
      Boolean(feed.results_stale_ready),Boolean(feed.results_stale_full_ready),
      Boolean(feed.results_archive_unavailable),Boolean(feed.results_exclusions_unavailable),
      account.id||account.email||'',account.plan,account.status,account.role,account.is_admin,
      feed.entitlements||{},feed.member_result_rules||{}
    ]);
  }
  function renderResultsRouteContent(){
    const feed=state.feed||{},rows=feed.results;
    // The verified server revision is required for memoization. Ad-hoc demo
    // rows and incomplete/unavailable authorization paths always re-render.
    const safe=Boolean(!state.demoMode&&feed.results_snapshot
      &&Array.isArray(rows)&&!feed.results_archive_unavailable
      &&!feed.results_exclusions_unavailable&&resultsAccessAllowed());
    const key=safe?resultsRouteKey():'';
    if(safe&&resultsRouteMemo&&resultsRouteMemo.feed===feed
       &&resultsRouteMemo.ui===state.ui&&resultsRouteMemo.rows===rows
       &&resultsRouteMemo.rowCount===rows.length&&resultsRouteMemo.key===key){
      resultsRouteMemo.hits++;
      return resultsRouteMemo.html;
    }
    // Filter the same authorized ledger once for both KPI summary and table.
    // Previously each renderer independently traversed the entire history.
    const filtered=filteredResults();
    const previous=resultsRenderFilteredRows;
    let html;
    resultsRenderFilteredRows=filtered;
    try{
      html=resultsSummary()+`<div class="route-sub results-section-head results-section-clean">${renderResults()}</div>`;
    }finally{resultsRenderFilteredRows=previous;}
    resultsRouteMemo=safe?{feed,ui:state.ui,rows,rowCount:rows.length,
      key:resultsRouteKey(),html,hits:0}:null;
    return html;
  }
  function renderRoute(route){
    const host=$('routePanel'),feed=state.feed,p=feed.performance||{},history=feed.history||{},report=feed.model?.report||{}; let body='';
    if(route==='admin'){
      // Admin controls and prediction export stay usable while full Results
      // hydrate. The results CSV itself is fail-closed until completion.
      if(state.feed?.results_boot_partial&&!fullResultsError)loadCompleteResults();
      host.innerHTML=renderAdminRoute();wireAdmin();if(state.adminTab==='accounts'){loadAdminUsers();loadAdminAccountActivity();loadAdminTelemetry();}if(state.adminTab==='projects'){loadAdminProjectGroups();loadAdminUsers();loadAdminInsights();loadAdminInfoResults();}if(state.adminTab==='system')loadAdminDiagnostics();if(state.adminTab==='calibration')loadAdminCalibration();return;}
    if(route==='bracket'){
      window.BlinqBracket.open(host,
        ['daily','prime','value','ace','ace_winner','double_faults','sets','games'].flatMap(tab=>{
          const ent=dailyHubEntitlement(tab);
          return ent?.enabled!==false&&String(ent?.display_state||'active')==='active'?dailyHubRows(tab):[];
        }),
        row=>openMatch(normalize(row),'daily',row), bracketComparison);
      return;
    }
    if(route==='compare'){
      if(comparatorPlanAllowed()){host.innerHTML=renderComparatorRoute();wireComparator();}
      else{
        const minPlan=firstComparatorUnlockPlan(),required=String(upgradePlanLabel(minPlan)||minPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
        // Compact direct-link fallback; the nav icon exposes the Live-style hint.
        host.innerHTML=`<button type="button" class="comparator-locked-inline" data-upgrade-plan="${escapeHtml(minPlan)}" data-upgrade-section="${escapeHtml(lcopy('Match Comparator','Porovnávač','Porovnávač'))}" aria-label="${escapeHtml(lcopy(`Comparator available from ${required}`,`Porovnávač dostupný od úrovne ${required}`,`Porovnávač dostupný od úrovně ${required}`))}"><span aria-hidden="true">🔒</span><span>${escapeHtml(lcopy(`Available from ${required}`,`Dostupné od úrovne ${required}`,`Dostupné od úrovně ${required}`))}</span></button>`;
      }
      return;
    }
    if(route==='top200'){setRoute('predictions');return;}
    if(route==='prime'){
      const r=state.ui?.market_rules?.prime||{};
      const desc=lcopy(`Accuracy first · model ${Math.round(Number(r.min_win_probability||.85)*100)}%+ · depth ${Math.round(Number(r.min_data_depth||.80)*100)}%+ · surface ${Number(r.min_surface_matches||5)}+/player · preferred odds ${Number(r.preferred_min_odds||1.20).toFixed(2)}–${Number(r.preferred_max_odds||1.50).toFixed(2)}, with model and data-quality guardrails.`,`Presnosť na prvom mieste · model ${Math.round(Number(r.min_win_probability||.85)*100)}%+ · hĺbka dát ${Math.round(Number(r.min_data_depth||.80)*100)}%+ · povrch ${Number(r.min_surface_matches||5)}+ zápasov/hráč · preferovaný kurz ${Number(r.preferred_min_odds||1.20).toFixed(2)}–${Number(r.preferred_max_odds||1.50).toFixed(2)} · pravidlá modelu a kvality dát zostávajú aktívne.`,`Přesnost na prvním místě · model ${Math.round(Number(r.min_win_probability||.85)*100)}%+ · hloubka dat ${Math.round(Number(r.min_data_depth||.80)*100)}%+ · povrch ${Number(r.min_surface_matches||5)}+ zápasů/hráč · preferovaný kurz ${Number(r.preferred_min_odds||1.20).toFixed(2)}–${Number(r.preferred_max_odds||1.50).toFixed(2)} · pravidla modelu a kvality dat zůstávají aktivní.`);
      body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('ACCA rule'))}</strong><span>${escapeHtml(desc)}</span></div>${detailCards(primeTableRows(),'prime')}`;
    }
    else if(route==='top_daily'){
      const r=state.ui?.market_rules?.top_daily||{},day=state.feed?.market_selection?.odds_report?.betting_day||'current';
      const desc=lcopy(`TOP aims for at least 3 qualified predictions daily, with no count cap. Predictions are ordered by competition and model probability; odds are checked afterwards. The daily target never lowers qualification requirements.`, `TOP cieli na aspoň 3 kvalifikované predikcie denne, bez horného limitu počtu. Poradie určuje súťaž a modelová pravdepodobnosť; kurz sa kontroluje následne. Denný cieľ neznižuje požiadavky na kvalifikáciu.`, `TOP cílí na alespoň 3 kvalifikované predikce denně, bez horního limitu počtu. Pořadí určuje soutěž a modelová pravděpodobnost; kurz se kontroluje následně. Denní cíl nesnižuje požadavky na kvalifikaci.`);
      body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('TOP Predictions rule'))}</strong><span>${escapeHtml(desc)}</span></div>${detailCards(marketRows('top_daily'),'top_daily')}${renderTop20MatchCoverage()}`;
    }
    else if(route==='value'){
      const r=state.ui?.market_rules?.value||{},tiers=Array.isArray(r.fallback_tiers)?r.fallback_tiers.length:0;
      const desc=lcopy(`Value selection. Primary target: model ${Math.round(Number(r.min_probability||.55)*100)}%+ · odds ${Number(r.min_odds||1.80).toFixed(2)}+. ${tiers?`${tiers} configured fallback tiers may widen market thresholds while preserving model/data guardrails.`:'No fallback tier is configured.'}`,`Value výber. Hlavný cieľ: model ${Math.round(Number(r.min_probability||.55)*100)}%+ · kurz ${Number(r.min_odds||1.80).toFixed(2)}+. ${tiers?`${tiers} nastavených fallback úrovní môže rozšíriť trhové limity, pričom ostávajú zachované pravidlá modelu a dát.`:'Fallback úroveň nie je nastavená.'}`,`Value výběr. Hlavní cíl: model ${Math.round(Number(r.min_probability||.55)*100)}%+ · kurz ${Number(r.min_odds||1.80).toFixed(2)}+. ${tiers?`${tiers} nastavených fallback úrovní může rozšířit tržní limity při zachování pravidel modelu a dat.`:'Fallback úroveň není nastavena.'}`);
      body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('Value rule'))}</strong><span>${escapeHtml(desc)}</span></div>${detailCards(marketRows('value'),'value')}`;
    }
    else if(route==='ace') body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('Aces / Double Faults'))}</strong><span>${escapeHtml(lcopy(`Top ${Number(state.ui?.market_rules?.ace?.limit)||10} point-in-time count projections from stored event statistics. Projection score is not a calibrated win probability; odds/ROI stay blank until a verified price source exists.`,`Top ${Number(state.ui?.market_rules?.ace?.limit)||10} point-in-time predikcií z uložených štatistík zápasov. Skóre predikcie nie je kalibrovaná pravdepodobnosť výhry; kurz/ROI ostávajú prázdne, kým nebude dostupný overený zdroj kurzov.`,`Top ${Number(state.ui?.market_rules?.ace?.limit)||10} point-in-time predikcí z uložených statistik zápasů. Skóre predikce není kalibrovaná pravděpodobnost výhry; kurz/ROI zůstávají prázdné, dokud nebude dostupný ověřený zdroj kurzů.`))}</span></div>${detailCards(marketRows('ace'),'ace')}`;
    else if(route==='sg') body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('Sets / Games'))}</strong><span>${escapeHtml(lcopy('Point-in-time projections from structured historical set/game scores. Sets use long-match probability; Games use projected total versus the ATP/WTA best-of baseline. No odds/ROI are inferred yet.','Point-in-time predikcie zo štruktúrovaných historických skóre setov/hier. Sety používajú pravdepodobnosť dlhého zápasu; hry používajú projektovaný celkový počet oproti ATP/WTA baseline. Kurz/ROI sa zatiaľ neodvodzujú.','Point-in-time predikce ze strukturovaných historických skóre setů/her. Sety používají pravděpodobnost dlouhého zápasu; hry používají projektovaný celkový počet oproti ATP/WTA baseline. Kurz/ROI se zatím neodvozují.'))}</span></div>${detailCards(marketRows('sg'),'sg')}`;
    else if(route==='doubles') body=`<div class="route-sub route-rules"><strong>${escapeHtml(publicText('Doubles model'))}</strong><span>${escapeHtml(lcopy('Separate pair/team model only. Pair identity, pair history, individual strength, surface form and pair chemistry stay isolated from singles probabilities.','Iba samostatný model dvojíc/tímov. Identita dvojice, spoločná história, individuálna sila, forma na povrchu a súhra zostávajú oddelené od pravdepodobností dvojhry.','Pouze samostatný model dvojic/týmů. Identita dvojice, společná historie, individuální síla, forma na povrchu a souhra zůstávají oddělené od pravděpodobností dvouhry.'))}</span></div>${detailCards(marketRows('doubles'),'doubles')}`;
    else if(route==='results'){
      const needsFull=resultsWindowNeedsFullHistory(),needsToday=resultsWindowNeedsTodayOnly();
      if(state.feed?.results_boot_partial
         &&((needsFull&&!state.feed?.results_stale_full_ready)
           ||(needsToday?!state.feed?.results_today_ready:!state.feed?.results_recent_ready))){
        const error=needsFull?fullResultsError:(needsToday?todayResultsError:recentResultsError);
        const loading=needsFull?'Načítavam úplnú históriu Results…':
          (needsToday?'Načítavam dnešné výsledky…':'Načítavam výsledky za posledných 30 dní…');
        body='<div class="state-card">'+escapeHtml(error||loading)+'</div>';
        if(!error)(needsFull?loadCompleteResults():needsToday?loadTodayResults():loadRecentResults());
      }else{
      // An empty Today result is a valid outcome of the selected filters.
      // Never silently switch to All time and show results from other days.
      body=resultsAccessAllowed()?(renderResultsFilters()+renderResultsRouteContent()):resultsLockedCard();
      }
    }
    else if(route==='tournaments'){const names=[...new Set((feed.upcoming||[]).map(x=>x.tournament).filter(Boolean))].sort();body=`<div class="static-copy">${names.length?names.map(x=>`<span class="data-pill">${escapeHtml(x)}</span>`).join(''):escapeHtml(publicText('No upcoming tournament coverage is currently published.'))}</div>`;}
    else if(route==='players'){const names=[...new Set((feed.upcoming||[]).flatMap(x=>[x.player1?.name,x.player2?.name]).filter(Boolean))].sort();body=`<div class="static-copy">${names.length?names.map(x=>`<span class="data-pill">${escapeHtml(x)}</span>`).join(''):escapeHtml(publicText('No upcoming players are currently published.'))}</div>`;}
    else if(route==='stats'&&state.feed?.results_boot_partial){
      body='<div class="state-card">'+escapeHtml(fullResultsError||'Načítavam úplnú históriu Results…')+'</div>';
      if(!fullResultsError)loadCompleteResults();
    }
    else if(route==='stats') body=metricCards([[publicText('Vyhodnotené predikcie'),String(p.n??0),publicText('Published and scored')],[publicText('Accuracy'),p.accuracy!=null?pct(p.accuracy):'—',publicText('Observed results')],['Log loss',number(p.log_loss),publicText('Lower is better')],[publicText('Brier score'),number(p.brier_score),publicText('Probability quality')]])+`<div class="route-sub"><h3>${escapeHtml(publicText('Results'))}</h3>${renderResults()}</div>`;
    else if(route==='model'||route==='backtests'){const h=report.holdout||{},delta=report.delta_vs_elo||{};body=metricCards([[publicText('Model'),String(feed.model?.version||'—'),publicText('Production artifact')],['Holdout n',String(h.n??'—'),publicText('Chronological holdout')],['Holdout úspešnosť',h.accuracy!=null?pct(h.accuracy):'—',publicText('Evaluation report')],['Δ log loss vs Elo',delta.log_loss!=null?number(delta.log_loss):'—',publicText('Negative is better')]])+`<div class="route-sub static-copy"><h3>${escapeHtml(publicText('Data window'))}</h3><p>${escapeHtml(history.start?fmtDate(history.start):'—')} → ${escapeHtml(history.end?fmtDate(history.end):'—')} · ${escapeHtml(lcopy(`${history.matches??'—'} historical matches in the current serving metadata.`,`${history.matches??'—'} historických zápasov v aktuálnych metadátach.`,`${history.matches??'—'} historických zápasů v aktuálních metadatech.`))}</p><p>${escapeHtml(lcopy('No result here is presented as a guarantee. Holdout metrics describe a specific historical evaluation period.','Žiadny výsledok tu nie je prezentovaný ako záruka. Holdout metriky opisujú konkrétne historické obdobie vyhodnotenia.','Žádný výsledek zde není prezentován jako záruka. Holdout metriky popisují konkrétní historické období vyhodnocení.'))}</p></div>`;}
    else if(route==='account') body=renderAccountPage();
    else if(['how_blinq_works','methodology','model_data','faq','responsible_use','terms','privacy','cookies'].includes(route)) body=renderSiteContentPage(route);
    else body=`<div class="static-copy"><p>${escapeHtml(lcopy('This section is available in the BlinQ workspace.','Táto sekcia je dostupná v BlinQ.','Tato sekce je dostupná v BlinQ.'))}</p></div>`;
    host.innerHTML=`<div class="route-card route-card-clean">${body}</div>`; if(route!=='admin')translatePublicDom(host); window.BlinqUI.prepareRoute(host); if(route==='results')wireResultsFilters(); if(route==='account')wireAccountPage();  applyAccessStates(host);
  }

  let accessHintTimer=0,accessHintHoverTimer=0,accessHintTarget=null,accessHintPinnedByClick=false,upgradeReturnTarget=null,upgradeReturnTargetOverride=null;
  function accessHintTrigger(node){
    if(node?.closest?.('#accessHint')||$('upgradeDialog')?.open)return null;
    return node?.closest?.('[data-upgrade-plan]:not([data-upgrade-explicit="1"])');
  }
  function accessHintDetails(planId='elite',sectionLabel=''){
    const levelName=String(upgradePlanLabel(planId)||planId).replace(/^BlinQ\s+/i,'').toUpperCase();
    const section=String(sectionLabel||'').trim();
    return {levelName,title:lcopy(`Available from ${levelName}`,`Dostupné od úrovne ${levelName}`,`Dostupné od úrovně ${levelName}`),text:section?lcopy(`Upgrade for full access to ${section}.`,`Upgrade pre plný prístup k ${section}.`,`Upgrade pro plný přístup k ${section}.`):lcopy('Upgrade for full access.','Upgrade pre plný prístup.','Upgrade pro plný přístup.')};
  }
  function hideAccessHint(delay=0){
    clearTimeout(accessHintTimer);clearTimeout(accessHintHoverTimer);
    const run=()=>{const hint=$('accessHint');if(hint)hint.hidden=true;accessHintTarget=null;accessHintPinnedByClick=false;};
    if(delay)accessHintTimer=setTimeout(run,delay);else run();
  }
  function positionAccessHint(target){
    const hint=$('accessHint');if(!hint||hint.hidden||!target)return;
    const mobile=window.matchMedia('(max-width:720px)').matches;
    hint.classList.toggle('is-mobile',mobile);
    hint.style.left='';hint.style.top='';hint.style.right='';hint.style.bottom='';hint.style.transform='';
    if(mobile){hint.style.left='12px';hint.style.right='12px';hint.style.bottom='calc(82px + env(safe-area-inset-bottom, 0px))';return;}
    const r=target.getBoundingClientRect(),w=Math.min(310,window.innerWidth-24);
    hint.style.width=`${w}px`;
    const left=Math.max(12,Math.min(window.innerWidth-w-12,r.left+r.width/2-w/2));
    hint.style.left=`${left}px`;
    const h=hint.getBoundingClientRect().height,below=r.bottom+9;
    hint.style.top=`${below+h<window.innerHeight-10?below:Math.max(10,r.top-h-9)}px`;
  }
  function showAccessHint(target,planId='elite',sectionLabel='',autoHide=false){
    const hint=$('accessHint'),title=$('accessHintTitle'),text=$('accessHintText'),button=$('accessHintUpgrade');if(!hint||!target||!target.isConnected||hint.contains(target)||$('upgradeDialog')?.open)return;
    clearTimeout(accessHintHoverTimer);
    // A focus/hover event after the explicit click must not downgrade the
    // pinned hint to an ephemeral one: pointerout would otherwise hide it.
    const wasPinned=accessHintPinnedByClick&&accessHintTarget===target&&!hint.hidden;
    const pinned=autoHide||wasPinned;
    const d=accessHintDetails(planId,sectionLabel);accessHintTarget=target;accessHintPinnedByClick=pinned;
    if(title)title.textContent=d.title;if(text)text.textContent=d.text;
    if(button){button.textContent=`Upgrade na ${d.levelName}`;button.dataset.upgradePlan=planId;button.dataset.upgradeSection=sectionLabel||d.levelName;}
    hint.hidden=false;positionAccessHint(target);
    // Keep the original click timeout if another focus/hover event follows.
    if(autoHide){clearTimeout(accessHintTimer);accessHintTimer=setTimeout(()=>hideAccessHint(),4300);}
    else if(!pinned)clearTimeout(accessHintTimer);
  }

  function upgradePlanFeatureList(planId){
    const id=String(planId||'').toLowerCase();
    const managed=state.ui?.plans?.[id]?.features;
    if(Array.isArray(managed)&&managed.length)return managed.map(value=>String(value||'').trim()).filter(Boolean);
    const configured=state.presentationConfig?.tiers?.tiers?.[id]?.features;
    if(Array.isArray(configured)&&configured.length)return configured.map(value=>String(value||'').trim()).filter(Boolean);
    const features={
      pro:[
        lcopy('TOP predictions without a count cap','TOP predikcie bez limitu počtu','TOP predikce bez limitu počtu'),
        lcopy('3 PRIME value picks','3 PRIME value picky','3 PRIME value tipy'),
        lcopy('Full dashboard','Plný dashboard','Plný dashboard'),
        lcopy('Custom notifications','Vlastné upozornenia','Vlastní upozornění')
      ],
      elite:[
        lcopy('Everything in PRO','Všetko z PRO','Vše z PRO'),
        lcopy('VIP group','VIP skupina','VIP skupina'),
        'See All',
        lcopy('Overview + advanced analytics','Overview + pokročilé analýzy','Overview + pokročilé analýzy')
      ],
      legend:[
        lcopy('Everything in ELITE','Všetko z ELITE','Vše z ELITE'),
        lcopy('Results','Výsledky','Výsledky'),
        lcopy('Advanced performance statistics','Pokročilé štatistiky výkonu','Pokročilé statistiky výkonu'),
        lcopy('Long-term analytical view','Dlhodobý analytický prehľad','Dlouhodobý analytický přehled')
      ],
      goat:[
        lcopy('Everything in LEGEND','Všetko z LEGEND','Vše z LEGEND'),
        lcopy('Maximum BlinQ access','Maximum BlinQ','Maximum BlinQ'),
        lcopy('Partner / advertising privileges','Partner / reklamné privilégiá','Partnerská / reklamní privilegia'),
        lcopy('Banner advertising benefit','Výhoda na reklamný banner','Výhoda na reklamní banner')
      ]
    };
    return features[id]||[];
  }
  function renderUpgradeTierCard(id,p,requiredIndex,lockedContext=false,currentIndex=-1){
    const idx=membershipHierarchy.indexOf(id),below=requiredIndex>0&&idx<requiredIndex;
    const url=safeExternalUrl(p?.url||''),label=String(p?.label||id.toUpperCase()),title=p?.card_title||label;
    const short=String(p?.short_description||p?.description||p?.note||'').trim();
    const fullDescription=String(p?.description||p?.note||short).trim();
    const detail=fullDescription&&fullDescription!==short?fullDescription:'';
    const features=upgradePlanFeatureList(id);
    const required=Boolean(lockedContext&&idx===requiredIndex);
    const isCurrent=idx===currentIndex;
    const alreadyOwned=idx<currentIndex;
    const actionLabel=p?.cta_label||lcopy(`Upgrade to ${id.toUpperCase()}`,`Upgrade na ${id.toUpperCase()}`,`Upgrade na ${id.toUpperCase()}`);
    let action='';
    if(isCurrent&&url) action=`<a class="upgrade-tier-cta" href="${escapeHtml(url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(lcopy(`Extend ${id.toUpperCase()} membership`,`Predĺžiť členstvo ${id.toUpperCase()}`,`Prodloužit členství ${id.toUpperCase()}`))} →</a>`;
    else if(isCurrent) action=`<span class="upgrade-tier-cta is-disabled" aria-disabled="true">${escapeHtml(lcopy('Payment link not configured','Platobný odkaz nie je nastavený','Platební odkaz není nastaven'))}</span>`;
    else if(alreadyOwned) action=`<span class="upgrade-tier-cta is-disabled">${escapeHtml(lcopy('Already included','Už máte zahrnuté','Již máte zahrnuto'))}</span>`;
    else if(lockedContext&&below) action=`<span class="upgrade-tier-cta is-disabled">${escapeHtml(lcopy('Does not unlock this section','Neodomkne túto sekciu','Neodemkne tuto sekci'))}</span>`;
    else if(url) action=`<a class="upgrade-tier-cta" href="${escapeHtml(url)}" target="_blank" rel="noopener">${escapeHtml(actionLabel)} →</a>`;
    else action=`<button class="upgrade-tier-cta" type="button" data-upgrade-account-route="1">${escapeHtml(actionLabel)} →</button>`;
    const note=isCurrent
      ?`<span class="upgrade-tier-note">${escapeHtml(lcopy('Your current level','Vaša aktuálna úroveň','Vaše aktuální úroveň'))}</span>`
      :lockedContext&&below
      ?`<span class="upgrade-tier-note is-warning">${escapeHtml(lcopy('Does not unlock this section','Neodomkne túto sekciu','Neodemkne tuto sekci'))}</span>`
      :required?`<span class="upgrade-tier-note">${escapeHtml(lcopy('Required for this section','Potrebné pre túto sekciu','Potřebné pro tuto sekci'))}</span>`:'';
    // Historical English release notes must not leak into localized upgrade cards.
    // Preserve explicitly authored newer notes, if present.
    const legacyNotes=new Set([
      'Full core predictions and tournaments.',
      '180-day premium access; workspace permissions remain configurable in Admin.',
      '365-day premium access; workspace permissions remain configurable in Admin.',
      'Top-tier access with duration managed in Admin.'
    ]);
    const featureHeading=String(p?.note||'').trim();
    const displayFeatureHeading=legacyNotes.has(featureHeading)?'':featureHeading;
    return `<article class="upgrade-tier-card plan-${escapeHtml(id)}${required?' is-required':''}${lockedContext&&below?' is-below-required':''}">${note}<div class="upgrade-tier-top">${planAvatarPairHtml(id,p)}<div class="upgrade-tier-copy">${planEyebrowHtml(p)}<strong>${escapeHtml(publicPlanLabel(id,title))}</strong>${short?`<span>${escapeHtml(short)}</span>`:''}</div></div>${detail?`<p class="upgrade-tier-description">${escapeHtml(detail)}</p>`:''}${displayFeatureHeading?`<p class="upgrade-feature-heading">${escapeHtml(displayFeatureHeading)}</p>`:''}<ul class="upgrade-feature-list">${features.map(item=>`<li>${escapeHtml(item)}</li>`).join('')}</ul>${action}</article>`;
  }
  function showUpgradePrompt(planId='pro',sectionLabel='this content',lockedContext=false){
    const dialog=$('upgradeDialog'),host=$('upgradeDialogContent');if(!dialog||!host)return;
    if(dialog.open)return;
    upgradeReturnTarget=upgradeReturnTargetOverride?.isConnected?upgradeReturnTargetOverride:($('accessHint')?.contains(document.activeElement)?accessHintTarget:document.activeElement);
    upgradeReturnTargetOverride=null;
    hideAccessHint();
    const a=state.feed?.account||{};
    const requiredId=membershipHierarchy.includes(String(planId||'').toLowerCase())?String(planId).toLowerCase():'pro';
    const requiredIndex=lockedContext?Math.max(1,membershipHierarchy.indexOf(requiredId)):0;
    const requiredName=String(state.ui?.plans?.[requiredId]?.label||upgradePlanLabel(requiredId)||requiredId).replace(/^BlinQ\s+/i,'').toUpperCase();
    const isAdmin=Boolean(a.is_admin||String(a.role||'').toLowerCase()==='admin');
    const rawMembership=String(a.plan||((String(a.status||'').toLowerCase()==='trial')?'rookie':'rookie')).toLowerCase();
    const currentPlan=membershipHierarchy.includes(rawMembership)?rawMembership:'rookie';
    const currentLabel=String(a.plan_label||state.ui?.plans?.[currentPlan]?.label||currentPlan).replace(/^BlinQ\s+/i,'').toUpperCase();
    const accountName=String(a.name||a.telegram_nick||a.email||'BlinQ User');
    const avatar=accountAvatarUrl(a);
    const upgradePlans=['pro','elite','legend','goat'].filter(id=>state.ui?.plans?.[id]?.enabled!==false);
    const section=String(sectionLabel||'').trim();
    const availability=lockedContext
      ?lcopy(`This content requires ${requiredName} or higher.`, `Táto sekcia je dostupná od úrovne ${requiredName} a vyššie.`, `Tato sekce je dostupná od úrovně ${requiredName} a výše.`)
      :uiCopy('upgrade.generic_availability',lcopy('Choose the membership level that fits you best.','Vyber si úroveň, ktorá ti najviac vyhovuje.','Vyber si úroveň, která ti nejvíc vyhovuje.'));
    const badge=lockedContext
      ?uiCopyTemplate('upgrade.requires',lcopy(`Requires ${requiredName}`,`Vyžaduje ${requiredName}`,`Vyžaduje ${requiredName}`),{plan:requiredName})
      :uiCopy('upgrade.generic_badge',lcopy('Membership upgrade','Upgrade členstva','Upgrade členství'));
    const summaryLabel=isAdmin?'ADMIN':(currentLabel||'FREE');
    host.innerHTML=`<div class="upgrade-dialog-head"><div class="upgrade-dialog-intro"><span class="upgrade-dialog-eyebrow">${escapeHtml(uiCopy('upgrade.eyebrow',lcopy('BLINQ MEMBERSHIP','BLINQ ČLENSTVO','BLINQ ČLENSTVÍ')))}</span>${lockedContext?`<span class="upgrade-requires-pill is-required-context">▣ ${escapeHtml(badge)}</span>`:''}<h2 id="upgradeDialogTitle" class="upgrade-dialog-title">${escapeHtml(lcopy('Unlock higher access','Odomknúť ','Odemknout '))}<span class="accent">${escapeHtml(lcopy('higher access','vyšší prístup','vyšší přístup'))}</span></h2><p class="upgrade-dialog-copy"><strong>${escapeHtml(availability)}</strong></p></div><div class="upgrade-account-summary"><span class="upgrade-account-avatar">${avatar?`<img src="${escapeHtml(avatar)}" alt="">`:escapeHtml(accountAvatarFallback(a))}</span><div class="upgrade-account-copy"><small>${escapeHtml(lcopy('Your account','Tvoj účet','Tvůj účet'))}</small><strong>${escapeHtml(accountName)}</strong><b>${escapeHtml(summaryLabel)}</b></div></div></div><div class="upgrade-tier-heading"><div><h3>${escapeHtml(lcopy('Choose your level','Vyber si svoju úroveň','Vyber si svou úroveň'))}</h3></div></div><div class="upgrade-plan-grid">${upgradePlans.map(id=>renderUpgradeTierCard(id,state.ui?.plans?.[id]||{},requiredIndex,lockedContext,membershipHierarchy.indexOf(currentPlan))).join('')}</div>`;
    host.querySelectorAll('[data-upgrade-account-route]').forEach(button=>button.onclick=()=>{if(dialog.open)dialog.close();setRoute('account',true);});
    if(locale!=='en')translatePublicDom(dialog);if(!dialog.open)dialog.showModal();
    $('upgradeDialogClose')?.focus({preventScroll:true});
  }
  function clearPrivateWorkspaceState(){
    // Rendered Results HTML contains private member data; discard on sign-out.
    resultsRouteMemo=null;state._feedShellJustRendered=false;
    cancelResultsPreload();
    resultsLoadVersion++;todayResultsNonce++;recentResultsNonce++;todayResultsFlight=null;fullResultsFlight=null;recentResultsFlight=null;todayResultsError='';fullResultsError='';recentResultsError='';todayResultsSnapshot='';completeResultsSnapshot='';recentResultsSnapshot='';todayResultsDay='';recentResultsDay='';
    state.feed={upcoming:[],results:[],performance:{},history:{},model:null};
    lastFeedVisualSignature='';lastFeedBettingDay='';
    state.insights=[];state.insightsUnread=0;state.insightsLoading=false;state.insightsStorageUnavailable=false;
    state.userLiveRadarStatus=null;state.userLiveRadarLoading=false;state.liveRadarHeartbeat=null;state.privateUpdatesBusy=false;state.privateUpdatesLastPoll=0;
    state.adminUsers=null;state.adminUsersLoading=false;state.adminUsersError='';state.adminUsersWarning='';state.adminSelectedUser=null;
    state.adminFactoryPolling=false;state.adminFactoryRevision=0;state.adminTraining=null;state.adminTrainingBusy=false;state.adminTrainingMessage="";state.adminModelLab=null;state.adminModelLabBusy=false;state.adminModelLabMessage='';state.adminDiagnostics=null;state.adminDiagnosticsLoading=false;state.adminCollectionUi=null;state.adminCalibration=null;state.adminCalibrationLoading=false;state.adminCalibrationError='';state.adminInsights=null;state.adminInsightsLoading=false;state.adminInsightsError='';state.adminInsightEditingId='';state.adminLiveRadarStatus=null;state.adminLiveRadarLoading=false;
    state.railMatch=null;state.previewPlan=null;state.demoFeedBackup=null;state.demoMode=false;state.dashboardVisibility=null;state.pushConfig=null;state.pushBusy=false;
    state.projectGroups=[];state.projectGroupsLoading=false;state.projectGroupsError='';state.activeProjectGroupId='';
    state.adminProjectGroups=null;state.adminProjectGroupsLoading=false;state.adminProjectGroupsError='';state.adminProjectGroupId='';
    state.route='predictions';state.page=0;state.resultsPage=0;state.dailyHubExpanded=false;state.dashboardSearch='';
    Object.keys(state.marketPage||{}).forEach(key=>{state.marketPage[key]=0;});
    setInsightDrawer(false);closeProfileMenu();
    ['matchDialog','accountDialog','upgradeDialog','projectGroupsDialog'].forEach(id=>{const dialog=$(id);if(dialog?.open)dialog.close();});
    const shell=$('appShell');if(shell)shell.hidden=true;
  }
  async function signOutCurrentSession(){
    feedGeneration++;clearPrivateWorkspaceState();feedLoading=false;
    try{await BlinqAuth.signOut();}finally{auth('login');}
  }
  function closeProfileMenu(){
    const menu=$('profileMenu'),toggle=$('profileMenuToggle'),button=$('profileButton');
    if(menu)menu.hidden=true;
    if(toggle)toggle.setAttribute('aria-expanded','false');
    if(button)button.setAttribute('aria-expanded','false');
  }
  function toggleProfileMenu(){
    const menu=$('profileMenu'),shell=$('profileShell');
    if(!menu||!shell)return;
    const opening=menu.hidden;
    if(opening){
      // Mobile app shells clip overflow. Portal the dropdown so sign-out remains visible.
      const parent=window.matchMedia('(max-width:900px)').matches?document.body:shell;
      if(menu.parentElement!==parent)parent.appendChild(menu);
    }
    menu.hidden=!opening;
    $('profileMenuToggle')?.setAttribute('aria-expanded',opening?'true':'false');
    $('profileButton')?.setAttribute('aria-expanded',opening?'true':'false');
  }

  let feedLoading=false,feedGeneration=0,externalSessionTimer=null,bootPrefetchedFeed=null,lastFeedVisualSignature='',lastFeedBettingDay='';
  let resultsLoadVersion=0, resultsPreloadFlight=null, todayResultsFlight=null, fullResultsFlight=null, recentResultsFlight=null, todayResultsNonce=0, recentResultsNonce=0, todayResultsError='', fullResultsError='', recentResultsError='', resultsPreloadTimer=null, resultsPreloadAfterLoad=null, resultsPreloadEpoch=0, todayResultsSnapshot='', completeResultsSnapshot='', recentResultsSnapshot='', todayResultsDay='', recentResultsDay='';
  function cancelResultsPreload(){
    resultsPreloadEpoch++; // Also cancel already-running staged background pipelines.
    resultsPreloadFlight=null;
    if(resultsPreloadTimer!==null)clearTimeout(resultsPreloadTimer);
    resultsPreloadTimer=null;
    if(resultsPreloadAfterLoad!==null)window.removeEventListener('load',resultsPreloadAfterLoad);
    resultsPreloadAfterLoad=null;
  }
  function sameResultsReader(previous,nextFeed){
    const oldAccount=String(previous?.account?.id||previous?.account?.email||'').trim().toLowerCase();
    const newAccount=String(nextFeed?.account?.id||nextFeed?.account?.email||'').trim().toLowerCase();
    // A cached ledger is private, tier-scoped data. A matching account and
    // entitlement manifest are mandatory even for a short stale display.
    return Boolean(oldAccount&&oldAccount===newAccount
      &&previous?.entitlements?.results===true&&nextFeed?.entitlements?.results===true
      &&JSON.stringify(previous.entitlements)===JSON.stringify(nextFeed.entitlements)
      &&['plan','status','role','is_admin'].every(key=>
        String(previous?.account?.[key]??'')===String(nextFeed?.account?.[key]??'')));
  }
  function canKeepResultsPreloadOnFeedUpdate(nextFeed,day){
    const previous=state.feed;
    // The server snapshot binds the entire authorized ledger, not just today's
    // page. An unrelated prediction change must not restart a matching read.
    return Boolean(sameResultsReader(previous,nextFeed)
      &&previous?.results_boot_partial===true&&nextFeed?.results_boot_partial===true
      &&previous?.results_snapshot&&previous.results_snapshot===nextFeed.results_snapshot
      &&!nextFeed.results_archive_unavailable&&!nextFeed.results_exclusions_unavailable
      &&lastFeedBettingDay===day
      &&(resultsPreloadTimer!==null||resultsPreloadAfterLoad!==null||resultsPreloadFlight
        ||todayResultsFlight||recentResultsFlight||fullResultsFlight));
  }
  function reuseHydratedResultsOnRefresh(nextFeed){
    // Snapshot revisions bind the whole authorized ledger. When a new result
    // changes its revision, preserve the last authorized view while the new
    // ledger hydrates in the background; never show partial rows as complete.
    const current=state.feed;
    const allowed=Boolean(sameResultsReader(current,nextFeed)
      &&Array.isArray(current?.results)&&nextFeed?.results_boot_partial===true
      &&!nextFeed?.results_archive_unavailable&&!nextFeed?.results_exclusions_unavailable);
    const digest=String(nextFeed?.results_snapshot||'');
    const day=bratislavaBettingDayKey(Date.now(),6);
    const hadFull=Boolean(allowed&&completeResultsSnapshot
      &&(!current?.results_boot_partial||current?.results_stale_full_ready));
    const hadRecent=Boolean(allowed&&recentResultsSnapshot&&recentResultsDay===day
      &&current?.results_recent_ready===true);
    const hadToday=Boolean(allowed&&todayResultsSnapshot&&todayResultsDay===day
      &&current?.results_today_ready===true);
    const full=Boolean(hadFull&&digest===completeResultsSnapshot);
    const recent=Boolean(hadRecent&&digest===recentResultsSnapshot);
    const today=Boolean(hadToday&&digest===todayResultsSnapshot);
    const stale=Boolean(allowed&&digest&&!full&&!recent&&!today
      &&(hadFull||hadRecent||hadToday));
    nextFeed.results_stale_ready=stale;
    nextFeed.results_stale_full_ready=stale&&hadFull;
    if(full||recent||today||stale){
      nextFeed.results=current.results;
      nextFeed.results_today_ready=full||recent||today||hadToday;
      nextFeed.results_recent_ready=full||recent||(stale&&hadRecent);
      nextFeed.results_boot_partial=!full;
    }else{
      todayResultsSnapshot='';
      completeResultsSnapshot='';
      recentResultsSnapshot='';
      todayResultsDay='';
      recentResultsDay='';
    }
    return full||recent||today||stale;
  }
  function resultsWindowNeedsFullHistory(){
    const f=state.resultsFilters||{},w=String(f.window||'today');
    if(w==='all'||w==='90'||w==='365')return true;
    if(w==='custom'){
      const from=String(f.dateFrom||'');
      if(!from||f.bettingDay===false)return true;
      return from<dateOnlyAddDays(bratislavaBettingDayKey(Date.now(),6),-29);
    }
    return w==='30'&&f.bettingDay===false;
  }
  function resultsWindowNeedsTodayOnly(){
    const f=state.resultsFilters||{};
    if(f.bettingDay===false)return false;
    if(String(f.window||'today')==='today')return true;
    const day=bratislavaBettingDayKey(Date.now(),6);
    return f.window==='custom'&&f.dateFrom===day
      &&(f.dateTo||f.dateFrom)===day;
  }
  async function preloadResultsStages(generation,epoch){
    const active=()=>epoch===resultsPreloadEpoch&&generation===feedGeneration&&!$('appShell')?.hidden
      &&resultsAccessAllowed()&&state.feed?.results_boot_partial;
    if(!active())return;
    // Predictions and dashboard are already visible before this runs.
    await loadTodayResults();
    if(!active())return;
    await new Promise(resolve=>setTimeout(resolve,1500));
    if(!active())return;
    // Widen coverage in the background; never claim that today's rows
    // represent 30 days or all-time history.
    await loadRecentResults();
    if(!active())return;
    await new Promise(resolve=>setTimeout(resolve,2500));
    if(!active())return;
    await loadCompleteResults(true);
  }
  function scheduleResultsPreload(generation){
    cancelResultsPreload();
    const epoch=resultsPreloadEpoch;
    // Preserve fast authenticated dashboard: start only after page load,
    // with five seconds of breathing room for its first useful paint.
    if(generation!==feedGeneration||!state.feed?.results_boot_partial
       ||!resultsAccessAllowed()||['results','stats','admin'].includes(state.route))return;
    const afterPageLoad=()=>{
      resultsPreloadAfterLoad=null;
      if(generation!==feedGeneration||$('appShell')?.hidden
         ||!state.feed?.results_boot_partial||!resultsAccessAllowed())return;
      resultsPreloadTimer=setTimeout(()=>{
        resultsPreloadTimer=null;
        if(generation!==feedGeneration||$('appShell')?.hidden
           ||!state.feed?.results_boot_partial||!resultsAccessAllowed())return;
        const operation=preloadResultsStages(generation,epoch).catch(error=>{
          console.warn('[BlinQ Results] background hydration failed.',error);
        }).finally(()=>{if(resultsPreloadFlight===operation)resultsPreloadFlight=null;});
        resultsPreloadFlight=operation;
      },5000);
    };
    if(document.readyState==='complete')afterPageLoad();
    else{
      resultsPreloadAfterLoad=afterPageLoad;
      window.addEventListener('load',afterPageLoad,{once:true});
    }
  }
  async function loadTodayResults(){
    if(!state.feed?.results_boot_partial||state.feed?.results_today_ready
       ||!resultsAccessAllowed())return;
    if(fullResultsFlight)return fullResultsFlight;
    if(recentResultsFlight)return recentResultsFlight;
    if(todayResultsFlight)return todayResultsFlight;
    const version=resultsLoadVersion,generation=feedGeneration,nonce=++todayResultsNonce;
    const operation=(async()=>{
      for(let restart=0;restart<2;restart++){
        const complete=[];let snapshot='',scopeDay='',expectedTotal=null;
        try{
          for(let page=0;page<10000;page++){
            if(version!==resultsLoadVersion||generation!==feedGeneration||nonce!==todayResultsNonce)return;
            const batch=await BlinqAuth.resultsPage(page,500,snapshot,1,scopeDay);
            if(version!==resultsLoadVersion||generation!==feedGeneration||nonce!==todayResultsNonce)return;
            if(batch.scope_days!==1||batch.page!==page||batch.limit!==500)
              throw new Error('Invalid today Results page.');
            if(expectedTotal===null){expectedTotal=batch.total;snapshot=batch.snapshot;scopeDay=batch.scope_day||'';}
            if(batch.snapshot!==snapshot||batch.total!==expectedTotal||(batch.scope_day||'')!==scopeDay)
              throw new Error('Today Results snapshot changed.');
            complete.push(...batch.results);
            if(complete.length>expectedTotal)throw new Error('Today Results page has too many rows.');
            if(!batch.has_more){
              if(complete.length!==expectedTotal)throw new Error('Today Results history incomplete.');
              state.feed.results=complete;
              normalizeFeedAceOdds(state.feed);
              state.feed.results_today_ready=true;
              todayResultsSnapshot=snapshot;
              todayResultsDay=scopeDay||bratislavaBettingDayKey(Date.now(),6);
              todayResultsError='';
              if(state.route==='results'&&resultsWindowNeedsTodayOnly())renderRoute('results');
              else if(state.route==='predictions')renderDashboardResultsPreview();
              return;
            }
            if(!batch.results.length)throw new Error('Today Results pagination did not advance.');
          }
          throw new Error('Today Results exceeds the page limit.');
        }catch(error){
          if(restart===0&&Number(error?.status)===409
             &&String(error?.code||'')==='results_snapshot_changed')continue;
          throw error;
        }
      }
    })().catch(error=>{
      if(version===resultsLoadVersion&&generation===feedGeneration&&nonce===todayResultsNonce){
        // Speculative failure is retryable when the user opens Today.
        const visible=state.route==='results'&&resultsWindowNeedsTodayOnly();
        todayResultsError=visible?(error?.message||'Today Results unavailable.'):'';
        if(visible)renderRoute('results');
      }
    }).finally(()=>{if(todayResultsFlight===operation)todayResultsFlight=null;});
    todayResultsFlight=operation;
    return operation;
  }
  async function loadRecentResults(){
    if(!state.feed?.results_boot_partial||state.feed?.results_recent_ready
       ||!resultsAccessAllowed()||fullResultsFlight)return;
    if(recentResultsFlight)return recentResultsFlight;
    todayResultsNonce++;todayResultsFlight=null; // Wider scope supersedes today's in-flight view.
    const version=resultsLoadVersion,generation=feedGeneration,nonce=++recentResultsNonce;
    const operation=(async()=>{
      for(let restart=0;restart<2;restart++){
        const complete=[];let snapshot='',scopeDay='',expectedTotal=null;
        try{
          for(let page=0;page<10000;page++){
            if(version!==resultsLoadVersion||generation!==feedGeneration||nonce!==recentResultsNonce)return;
            const batch=await BlinqAuth.resultsPage(page,500,snapshot,30,scopeDay);
            if(version!==resultsLoadVersion||generation!==feedGeneration||nonce!==recentResultsNonce)return;
            if(batch.scope_days!==30||batch.page!==page||batch.limit!==500)
              throw new Error('Invalid 30-day Results page.');
            if(expectedTotal===null){expectedTotal=batch.total;snapshot=batch.snapshot;scopeDay=batch.scope_day||'';}
            if(batch.snapshot!==snapshot||batch.total!==expectedTotal||(batch.scope_day||'')!==scopeDay)
              throw new Error('Recent Results snapshot changed.');
            complete.push(...batch.results);
            if(complete.length>expectedTotal)throw new Error('Recent Results page has too many rows.');
            if(!batch.has_more){
              if(complete.length!==expectedTotal)throw new Error('Recent Results history incomplete.');
              state.feed.results=complete;
              normalizeFeedAceOdds(state.feed);
              state.feed.results_recent_ready=true;
              state.feed.results_today_ready=true;
              todayResultsSnapshot=snapshot;
              recentResultsSnapshot=snapshot;
              todayResultsDay=recentResultsDay=scopeDay||bratislavaBettingDayKey(Date.now(),6);
              recentResultsError='';
              if(state.route==='results'&&!resultsWindowNeedsFullHistory())renderRoute('results');
              else if(state.route==='predictions')renderDashboardResultsPreview();
              return;
            }
            if(!batch.results.length)throw new Error('Recent Results pagination did not advance.');
          }
          throw new Error('Recent Results history exceeds the page limit.');
        }catch(error){
          if(restart===0&&Number(error?.status)===409
             &&String(error?.code||'')==='results_snapshot_changed')continue;
          throw error;
        }
      }
    })().catch(error=>{
      if(version===resultsLoadVersion&&generation===feedGeneration&&nonce===recentResultsNonce){
        // A failed background stage must not strand the 30-day route.
        const visible=state.route==='results'&&!resultsWindowNeedsFullHistory()
          &&!resultsWindowNeedsTodayOnly();
        recentResultsError=visible?(error?.message||'30-day Results unavailable.'):'';
        if(visible)renderRoute('results');
      }
    }).finally(()=>{if(recentResultsFlight===operation)recentResultsFlight=null;});
    recentResultsFlight=operation;
    return operation;
  }
  async function loadCompleteResults(background=false) {
    if (!state.feed?.results_boot_partial || !resultsAccessAllowed()) return;
    if (fullResultsFlight) return fullResultsFlight;
    todayResultsNonce++;todayResultsFlight=null;
    recentResultsNonce++;recentResultsFlight=null; // Full read supersedes partial read.
    const version=resultsLoadVersion, generation=feedGeneration;
    const operation=(async()=>{
      for(let restart=0;restart<2;restart++){
        const complete=[];
        let snapshot='', expectedTotal=null;
        try {
          for(let page=0;page<10000;page++){
            if(version!==resultsLoadVersion||generation!==feedGeneration)return;
            // Yield between background pages so the visible dashboard stays responsive.
            if(background&&page>0&&state.route==='predictions')
              await new Promise(resolve=>setTimeout(resolve,180));
            if(version!==resultsLoadVersion||generation!==feedGeneration)return;
            const batch=await BlinqAuth.resultsPage(page,500,snapshot);
            if(version!==resultsLoadVersion||generation!==feedGeneration)return;
            if(expectedTotal===null){expectedTotal=batch.total;snapshot=batch.snapshot;}
            if(batch.snapshot!==snapshot||batch.total!==expectedTotal||
               batch.page!==page||batch.limit!==500)
              throw new Error('Results pagination changed during loading.');
            complete.push(...batch.results);
            if(complete.length>expectedTotal)throw new Error('Results page returned too many rows.');
            if(!batch.has_more){
              if(complete.length!==expectedTotal)throw new Error('Results history incomplete.');
              state.feed.results=complete;
              normalizeFeedAceOdds(state.feed);
              state.feed.results_boot_partial=false;
              state.feed.results_stale_full_ready=false;
              state.feed.results_stale_ready=false;
              completeResultsSnapshot=snapshot;
              recentResultsSnapshot=snapshot;
              todayResultsSnapshot=snapshot;
              todayResultsDay=recentResultsDay=bratislavaBettingDayKey(Date.now(),6);
              state.feed.results_recent_ready=true;
              state.feed.results_today_ready=true;
              fullResultsError='';
              if(['results','stats','admin'].includes(state.route))renderRoute(state.route);
              else if(state.route==='predictions')renderDashboardResultsPreview();
              return;
            }
            if(!batch.results.length)throw new Error('Results pagination did not advance.');
          }
          throw new Error('Results history exceeds the supported page count.');
        } catch(error){
          // If the backend ledger/entitlements changed between pages, restart
          // from page zero once. Never combine two different snapshots.
          if(restart===0&&Number(error?.status)===409
             &&String(error?.code||'')==='results_snapshot_changed')continue;
          throw error;
        }
      }
    })().catch(error=>{
      if(version===resultsLoadVersion&&generation===feedGeneration){
        // A speculative preload failure must not disable Results navigation:
        // retry on demand; show errors only when the user is already viewing it.
        const visible=['results','stats','admin'].includes(state.route);
        fullResultsError=visible?(error?.message||'Results history unavailable.'):'';
        if(visible)renderRoute(state.route);
      }
    }).finally(()=>{if(fullResultsFlight===operation)fullResultsFlight=null;});
    fullResultsFlight=operation;
    return operation;
  }
  async function syncExternalSession(){
    feedGeneration++;clearPrivateWorkspaceState();feedLoading=false;
    const generation=feedGeneration;
    let session=null;
    try{session=await BlinqAuth.restore();}catch(error){console.warn('[BlinQ auth] cross-tab session restore failed.',error);}
    if(generation!==feedGeneration)return;
    if(!session){auth('login');return;}
    try{await loadUiConfig();}catch(error){console.warn('[BlinQ UI] cross-tab config refresh failed; using last known config.',error);}
    if(generation!==feedGeneration)return;
    await loadFeed(false).catch(()=>{});
  }
  function handleSessionStorageEvent(event){
    const epochKey=typeof BlinqAuth.sessionEpochKey==='function'?BlinqAuth.sessionEpochKey():'blinq_v4_session_epoch';
    if(event.storageArea!==localStorage||event.key!==epochKey)return;
    clearTimeout(externalSessionTimer);externalSessionTimer=setTimeout(()=>{syncExternalSession().catch(error=>console.warn('[BlinQ auth] cross-tab session sync failed.',error));},40);
  }
  function feedVisualSignature(feed){
    // Ignore server-side timings: they change on every request without changing the UI.
    return JSON.stringify(feed,(key,value)=>(key.startsWith('__blinq_')||key==='generated_at')?undefined:value);
  }
  async function loadFeed(showLoading=true,{skipUnchanged=false}={}){
    if(feedLoading)return;feedLoading=true;const generation=feedGeneration;
    if(showLoading||$('appShell').hidden)window.BlinqUI.sync('loading');
    if(showLoading&&state.route==='predictions') $('predictionGrid').innerHTML=`<div class="state-card">${escapeHtml(publicText('Loading current model predictions…'))}</div>`;
    try{
      // Consume the one-shot boot prefetch; later refreshes request fresh data.
      const pendingFeed=bootPrefetchedFeed;bootPrefetchedFeed=null;
      const feed=(await (pendingFeed||BlinqAuth.feed()))||{};markBootTiming('Feed prevzatý');bootTimingProbe?.addBackendStages(feed?.__blinq_feed_stage_ms);bootTimingProbe?.addSizes?.(feed?.__blinq_feed_size_kb);if(generation!==feedGeneration)return;
      const feedSignature=feedVisualSignature(feed),day=bratislavaBettingDayKey(Date.now(),6);
      // The background history pipeline must not restart for unchanged data.
      if(skipUnchanged&&lastFeedVisualSignature===feedSignature&&lastFeedBettingDay===day
         &&state.feed?.account&&!$('appShell').hidden){
        // The server can advance its generation timestamp without changing a pick.
        // Update the freshness label only; never rebuild cards or reset Results.
        state.feed.generated_at=feed.generated_at;
        $('updatedAt').textContent=feed.generated_at?fmtTime(feed.generated_at):'—';
        window.BlinqUI.sync(feed.stale?'stale':'ready',feed.generated_at);
        return;
      }
      const keepResultsWork=skipUnchanged&&canKeepResultsPreloadOnFeedUpdate(feed,day);
      if(!keepResultsWork)cancelResultsPreload();
      reuseHydratedResultsOnRefresh(feed);
      if(!keepResultsWork){
        resultsLoadVersion++;todayResultsNonce++;recentResultsNonce++;
        todayResultsFlight=null;fullResultsFlight=null;recentResultsFlight=null;
        todayResultsError='';fullResultsError='';recentResultsError='';
      }
      state.feed=normalizeFeedAceOdds(feed); state.feed.upcoming=Array.isArray(feed?.upcoming)?feed.upcoming:[]; state.feed.results=Array.isArray(feed?.results)?feed.results:[];
      // News/RSS is presentation-only. Never hold an authenticated workspace
      // behind a slow external feed. Render immediately, then refresh the hero
      // only if this session generation is still current when news arrives.
      loadNewsPool().then(()=>{if(generation===feedGeneration&&state.route==='predictions')renderHeroBanner();}).catch(()=>{});
      loadAdminDraft(); renderAllUiContent(); populateFilters(); markBootTiming('Dashboard vykreslený');
      lastFeedVisualSignature=feedSignature;lastFeedBettingDay=day;
      const a=feed.account||{};
      $('profileName').textContent=a.name||a.email||publicText('BlinQ User');
      const resolvedPlan=accountPlan();
      const planLabel=resolvedPlan==='rookie'?publicPlanLabel('rookie'):(a.plan_label||state.ui?.plans?.[resolvedPlan]?.label||a.plan||publicText('Member'));
      $('profilePlan').textContent=(a.is_admin||String(a.role||'').toLowerCase()==='admin')?'Admin':planLabel;
      const profileTelegram=$('profileTelegram');if(profileTelegram)profileTelegram.textContent=String(a.telegram_nick||'TG —');
      const profileRegisteredEmail=$('profileRegisteredEmail');if(profileRegisteredEmail)profileRegisteredEmail.textContent=a.email||'—';
      const profileRemaining=$('profileRemaining');if(profileRemaining){const status=String(a.status||'active').toLowerCase();profileRemaining.textContent=status==='lifetime'?publicText('Lifetime'):a.expires_at?remainingLabel(a.expires_at):(status==='active'?publicText('Active'):publicText(status));}
      const planIcon={admin:'♛',rookie:'○',pro:'◇',elite:'✦',goat:'♛',legend:'♛',expired:'○'}[resolvedPlan]||'◇';
      const planIconHost=$('profilePlanIcon');if(planIconHost)planIconHost.textContent=planIcon;
      const member=$('memberStatus');
      if(member){
        const status=String(a.status||'active').toLowerCase();
        member.textContent=locale==='en'?(status==='trial'?`TRIAL · ${remainingLabel(a.expires_at)}`:status==='lifetime'?'LIFETIME':status.toUpperCase()):(status==='trial'?`${locale==='cz'?'ZKOUŠKA':'SKÚŠOBNÉ'} · ${remainingLabel(a.expires_at)}`:status==='lifetime'?(locale==='cz'?'DOŽIVOTNĚ':'DOŽIVOTNE'):publicText(status==='active'?'Active':status));
      }
      const profileButton=$('profileButton');if(profileButton)profileButton.dataset.plan=resolvedPlan;
      setAccountAvatar($('avatar'),a);
      const tooltipName=$('tooltipAccountName'),tooltipEmail=$('tooltipAccountEmail'),tooltipPlan=$('tooltipAccountPlan'),tooltipRemaining=$('tooltipAccountRemaining');
      if(tooltipName)tooltipName.textContent=a.name||a.email||publicText('BlinQ User');
      if(tooltipEmail)tooltipEmail.textContent=a.email||'—';
      if(tooltipPlan)tooltipPlan.textContent=String(a.plan||'').toLowerCase()==='rookie'?publicPlanLabel('rookie'):(a.plan_label||state.ui?.plans?.[String(a.plan||'').toLowerCase()]?.label||a.plan||planLabel||'Member');
      if(tooltipRemaining){const status=String(a.status||'active').toLowerCase();tooltipRemaining.textContent=status==='lifetime'?publicText('Lifetime'):a.expires_at?remainingLabel(a.expires_at):(status==='active'?publicText('Managed manually'):status.toUpperCase());}
      $('updatedAt').textContent=feed.generated_at?fmtTime(feed.generated_at):'—'; $('todayLabel').textContent=fmtToday();
      const fullModelVersion=String(feed?.model?.version||'').trim(),compactModelVersion=shortModelVersion(fullModelVersion);
      const staleNotice=$('staleNotice'); if(staleNotice){staleNotice.hidden=true;staleNotice.textContent='';} $('appShell').hidden=false; markBootTiming('Dashboard odkrytý'); if($('authDialog').open)$('authDialog').close();
      if(state.route==='admin'&&!isAdminAccount())state.route='predictions'; state._feedShellJustRendered=true;setRoute(state.route,false); applyAccessStates();renderDashboardKpis();loadInsights(true);window.BlinqUI.sync(feed.stale?'stale':'ready',feed.generated_at);
      if(!keepResultsWork&&state.feed?.results_stale_ready){
        // Do not blank an already opened Results view for a changed ledger.
        // Refresh the complete version asynchronously and swap only after the
        // server-authorized pages pass their snapshot/pagination checks.
        const revision=state.feed.results_snapshot;
        queueMicrotask(()=>{
          if(generation===feedGeneration&&state.feed?.results_snapshot===revision
             &&state.feed?.results_boot_partial&&resultsAccessAllowed()){
            loadCompleteResults(true).catch(()=>{});
          }
        });
      }else if(!keepResultsWork)scheduleResultsPreload(generation);
    }catch(error){if(generation!==feedGeneration)return;if(error.status===401){BlinqAuth.clear();clearPrivateWorkspaceState();auth('login');$('authMessage').textContent=publicText('Your session could not be authorized. Sign in again.');return;}if(error.status===403&&String(error.code||'').toLowerCase()==='email_not_verified'){clearPrivateWorkspaceState();auth('login');$('authMessage').textContent=publicText('Verify your email before opening BlinQ. You can resend the verification email below.');$('resendVerification').hidden=false;return;}if(error.status===403&&String(error.code||'').toLowerCase()==='account_suspended'){clearPrivateWorkspaceState();auth('login');$('authMessage').textContent=publicText('This BlinQ account is suspended. Contact us via the official BlinQ Telegram channel if you believe this is a mistake.');return;}window.BlinqUI.sync(navigator.onLine?'error':'offline');if(showLoading)showStatus(publicText('Data could not be refreshed. Please try again.'));if($('appShell').hidden){clearPrivateWorkspaceState();auth('login');$('authMessage').textContent=publicText(error.message||'The BlinQ workspace could not be opened. Please try again.');return;}if(showLoading&&state.route==='predictions')renderPredictions();throw error;}finally{if(generation===feedGeneration){feedLoading=false;window.BlinqUI.refreshFinished();}}
  }
  function uiVisualSignature(){
    return JSON.stringify([state.ui,state.presentationConfig,state.uiPublishedRevision,
      state.uiStorageAvailable,state.uiRuntimeNotice]);
  }
  async function refreshWorkspace(showLoading=false,{skipUnchanged=false}={}){
    const prior=skipUnchanged?uiVisualSignature():null;
    // Keep the existing dashboard mounted until the new feed/config is compared.
    // loadFeed performs the single necessary render only if something changed.
    try{await loadUiConfig(true);}
    catch(error){console.warn('[BlinQ UI] runtime UI refresh failed; keeping last known UI config.',error);}
    // Published CMS/config can change independently of the prediction feed.
    return loadFeed(showLoading,{skipUnchanged:skipUnchanged&&prior===uiVisualSignature()});
  }

  function showStatus(message){const n=$('statusBanner');n.textContent=message;n.hidden=!message;if(message)setTimeout(()=>{n.hidden=true},5000)}

  function setupEvents(){
    $('authDialog').addEventListener('cancel',e=>e.preventDefault()); $('authForm').addEventListener('submit',handleAuthSubmit); $('switchSignup').onclick=()=>auth(state.authMode==='login'?'signup':'login'); $('switchReset').onclick=()=>auth('reset');
    if($('publicContentDialogClose'))$('publicContentDialogClose').onclick=()=>$('publicContentDialog').close();
    if($('publicContentDialog'))$('publicContentDialog').addEventListener('click',e=>{if(e.target===$('publicContentDialog'))$('publicContentDialog').close();});
    document.addEventListener('click',event=>{const open=event.target.closest('[data-public-content]');if(open){event.preventDefault();showPublicContentDialog(open.dataset.publicContent);return;}const choice=event.target.closest('[data-cookie-choice]');if(choice){saveCookieConsent(choice.dataset.cookieChoice==='analytics'?'analytics':'essential');$('publicContentDialog')?.close();}});
    if($('cookieEssentialOnly'))$('cookieEssentialOnly').onclick=()=>saveCookieConsent('essential');
    if($('cookieAcceptAnalytics'))$('cookieAcceptAnalytics').onclick=()=>saveCookieConsent('analytics');
    $('resendVerification').onclick=async()=>{const node=$('authMessage');node.textContent=publicText('Sending verification email…');try{await BlinqAuth.resendVerification();node.textContent=publicText('Verification email sent again. Check your inbox and spam folder.');}catch(error){node.textContent=error.message;}};
    $('authPasswordToggle').onclick=()=>{const input=$('authPassword'),button=$('authPasswordToggle'),show=input.type==='password';input.type=show?'text':'password';button.textContent=publicText(show?'Hide':'Show');button.setAttribute('aria-pressed',show?'true':'false');button.setAttribute('aria-label',publicText(show?'Hide password':'Show password'));};
    $('refreshButton').onclick=()=>refreshWorkspace(true).catch(()=>{});$('syncRefresh').onclick=()=>refreshWorkspace(false).catch(()=>{}); ['tourFilter','tournamentFilter','surfaceFilter','confidenceFilter'].forEach(id=>$(id).addEventListener('change',()=>{state.page=0;state.showAll=false;renderPredictions()})); $('searchInput').addEventListener('input',()=>{state.page=0;state.showAll=false;renderPredictions()}); const headerSearch=$('headerSearchInput'); if(headerSearch)headerSearch.addEventListener('input',()=>{$('searchInput').value=headerSearch.value;state.page=0;state.showAll=false;renderPredictions();renderDailyHub();});
    $('prevPick').onclick=()=>{state.page=Math.max(0,state.page-1);renderPredictions()}; $('nextPick').onclick=()=>{state.page+=1;renderPredictions()}; $('dialogClose').onclick=()=>$('matchDialog').close(); $('matchDialog').addEventListener('click',e=>{if(e.target===$('matchDialog'))$('matchDialog').close()}); const accountDialog=$('accountDialog'); if($('accountDialogClose'))$('accountDialogClose').onclick=()=>accountDialog.close(); if(accountDialog)accountDialog.addEventListener('click',e=>{if(e.target===accountDialog)accountDialog.close()}); $('profileButton').onclick=e=>{e.stopPropagation();if(window.matchMedia('(max-width:900px)').matches){toggleProfileMenu();return;}closeProfileMenu();openAccountDialog();};
    $('profileMenuToggle').onclick=e=>{e.stopPropagation();toggleProfileMenu();};
    $('profileAccountLink').onclick=()=>{closeProfileMenu();openAccountDialog();};
    if($('profileProjectsLink'))$('profileProjectsLink').onclick=()=>openProjectGroupsDialog();
    $('profileAdminLink').onclick=()=>closeProfileMenu();
    const projectDialog=$('projectGroupsDialog');
    if($('projectGroupsClose'))$('projectGroupsClose').onclick=()=>projectDialog?.close();
    if(projectDialog)projectDialog.addEventListener('click',e=>{if(e.target===projectDialog)projectDialog.close();});
    if($('projectGroupBar'))$('projectGroupBar').onclick=event=>{const button=event.target.closest('[data-project-group-open]');if(button)openProjectGroupMessages(button.dataset.projectGroupOpen);};
    if($('projectGroupsDialogList'))$('projectGroupsDialogList').onclick=async event=>{
      const open=event.target.closest('[data-project-group-open]');
      if(open){projectDialog?.close();openProjectGroupMessages(open.dataset.projectGroupOpen);return;}
      const join=event.target.closest('[data-project-join]');
      const leave=event.target.closest('[data-project-leave]');
      const groupId=String(join?.dataset.projectJoin||leave?.dataset.projectLeave||'');if(!groupId)return;
      const button=join||leave;button.disabled=true;
      try{
        if(join)await BlinqAuth.joinProjectGroup(groupId);
        else await BlinqAuth.leaveProjectGroup(groupId);
        state.projectGroups=[];
        await loadProjectGroups(true);
        if(state.feed?.account)state.feed.account.project_groups=state.projectGroups.filter(group=>group.joined);
        renderProjectGroupBar();
        await loadInsights(true);
      }catch(error){showStatus(error?.message||'Projektovú skupinu sa nepodarilo upraviť.');button.disabled=false;}
    };
    document.addEventListener('click',e=>{const menu=$('profileMenu');if(menu&&!menu.hidden&&!menu.contains(e.target)&&!$('profileShell')?.contains(e.target))closeProfileMenu();});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('profileMenu')?.hidden){closeProfileMenu();$('profileButton')?.focus();}});
    $('headerLogoutButton').onclick=signOutCurrentSession;$('upgradeDialogClose').onclick=()=>$('upgradeDialog').close();$('upgradeDialog').addEventListener('click',e=>{if(e.target===$('upgradeDialog'))$('upgradeDialog').close()});
    if($('insightBell'))$('insightBell').onclick=()=>{const node=$('insightBell');if(node?.dataset.upgradePlan){showAccessHint(node,node.dataset.upgradePlan,node.dataset.upgradeSection||'Premium Info',true);return;}toggleInsightChannel('info');};
    if($('insightShortcut'))$('insightShortcut').onclick=event=>{const node=$('insightShortcut');if(node?.dataset.upgradePlan){showAccessHint(node,node.dataset.upgradePlan,node.dataset.upgradeSection||'Comeback LIVE',true);return;}toggleInsightChannel('live');};
    document.querySelectorAll('[data-open-insights]').forEach(node=>node.addEventListener('click',()=>setInsightDrawer(true,'info')));
    if($('insightDrawerClose'))$('insightDrawerClose').onclick=()=>setInsightDrawer(false);
    if($('insightBackdrop'))$('insightBackdrop').onclick=()=>setInsightDrawer(false);
    if($('insightDrawerToolbar'))$('insightDrawerToolbar').onclick=async event=>{const filter=event.target.closest('[data-insight-filter]');if(filter){state.insightFilter=filter.dataset.insightFilter||'all';renderInsightDrawer();return;}if(event.target.closest('[data-insight-read-all]')){const unread=state.insights.filter(item=>!item.read&&insightMatchesCurrentChannel(item));for(const item of unread){await markInsightRead(item.id);}renderInsightDrawer();}};
    if($('insightDrawerList'))$('insightDrawerList').onclick=event=>{
      const picture=event.target.closest('[data-insight-image-open]');
      if(picture){window.BlinqInsightMedia.open(picture);const article=picture.closest('[data-insight-id]');if(article)markInsightRead(article.dataset.insightId);return;}
      const liveTab=event.target.closest('[data-live-radar-tab]');if(liveTab){const tab=String(liveTab.dataset.liveRadarTab||'');state.liveRadarTab=['set2','results'].includes(tab)?tab:'comeback';state.insightFilter='all';renderInsightDrawer();return;}
      const article=event.target.closest('[data-insight-id]');if(article)markInsightRead(article.dataset.insightId);
      const matchButton=event.target.closest('[data-insight-match]');if(matchButton){const found=findRowByEventId(matchButton.dataset.insightMatch);if(found){setInsightDrawer(false);setRoute('predictions');openMatch(normalize(found.row),found.tab,found.row);}else showStatus(lcopy('This match is not on the current board.','Tento zápas už nie je v aktuálnej ponuke.','Tento zápas už není v aktuální nabídce.'));}
    };
    document.addEventListener('click',e=>{
      if(!e.target.closest('#profileShell'))closeProfileMenu();
      const dashboardToggle=e.target.closest('[data-dashboard-toggle]');if(dashboardToggle&&state.route==='predictions'){e.preventDefault();toggleDashboardSection(dashboardToggle.dataset.dashboardToggle);return;}
      const accessUpgrade=e.target.closest('#accessHintUpgrade');if(accessUpgrade){e.preventDefault();e.stopPropagation();upgradeReturnTargetOverride=accessHintTarget;showUpgradePrompt(accessUpgrade.dataset.upgradePlan||'elite',accessUpgrade.dataset.upgradeSection||'BlinQ',true);return;}
      const upgradeTarget=e.target.closest('[data-upgrade-plan]');
      const lockedResultsRoute=Boolean(upgradeTarget?.dataset?.uiElement==='SIDEBAR_RESULTS'&&upgradeTarget?.dataset?.route==='results');
      if(upgradeTarget&&state.route!=='admin'&&!lockedResultsRoute){e.preventDefault();e.stopPropagation();const plan=upgradeTarget.dataset.upgradePlan||'pro',section=upgradeTarget.dataset.upgradeSection||'this content';if(upgradeTarget.dataset.upgradeExplicit==='1')showUpgradePrompt(plan,section);else showAccessHint(upgradeTarget,plan,section,true);return;}
      const restricted=e.target.closest('[data-ui-element].ui-state-locked,[data-ui-element].ui-state-blurred,[data-ui-element].ui-state-hidden');
      const restrictedResultsRoute=Boolean(restricted?.dataset?.uiElement==='SIDEBAR_RESULTS'&&restricted?.dataset?.route==='results');
      if(restricted&&state.route!=='admin'&&!restrictedResultsRoute){e.preventDefault();e.stopPropagation();const plan=firstUnlockPlan(dashboardSectionKeyForSidebarElement(restricted.dataset.uiElement)||'top_daily',0,true);showAccessHint(restricted,plan,restricted.querySelector('span:nth-child(2)')?.textContent||'this content',true);return;}
      const banner=e.target.closest('[data-banner-slot]');if(banner)trackBanner(banner,'click');
      const prev=e.target.closest('[data-market-prev]');if(prev){const key=prev.dataset.marketPrev;state.marketPage[key]=Math.max(0,Number(state.marketPage[key]||0)-1);renderMarketSections();return;}
      const next=e.target.closest('[data-market-next]');if(next){const key=next.dataset.marketNext;state.marketPage[key]=Number(state.marketPage[key]||0)+1;renderMarketSections();return;}
      const target=e.target.closest('[data-route]');if(!target)return;const route=target.dataset.route;if(!routeMeta[route])return;e.preventDefault();if(route==='account'){openAccountDialog();return;}const upgradeDialog=$('upgradeDialog');if(upgradeDialog?.open&&target.closest('#upgradeDialog'))upgradeDialog.close();const matchDialog=$('matchDialog');if(matchDialog?.open&&target.closest('#matchDialog'))matchDialog.close();setRoute(route);
    });
    document.addEventListener('pointerover',e=>{if(accessHintPinnedByClick)return;const target=accessHintTrigger(e.target);if(!target||state.route==='admin'||window.matchMedia('(hover: none)').matches)return;if(e.relatedTarget instanceof Node&&target.contains(e.relatedTarget))return;clearTimeout(accessHintTimer);clearTimeout(accessHintHoverTimer);accessHintHoverTimer=setTimeout(()=>showAccessHint(target,target.dataset.upgradePlan||'elite',target.dataset.upgradeSection||'',false),320);});
    document.addEventListener('pointerout',e=>{if(accessHintPinnedByClick)return;const target=accessHintTrigger(e.target);if(!target)return;const next=e.relatedTarget;const hint=$('accessHint');if(next instanceof Node&&(target.contains(next)||hint?.contains(next)))return;clearTimeout(accessHintHoverTimer);hideAccessHint(240);});
    const accessHintNode=$('accessHint');
    if(accessHintNode){
      accessHintNode.addEventListener('focusin',()=>{clearTimeout(accessHintTimer);clearTimeout(accessHintHoverTimer);});
      accessHintNode.addEventListener('pointerenter',()=>{clearTimeout(accessHintTimer);clearTimeout(accessHintHoverTimer);});
      accessHintNode.addEventListener('pointerleave',e=>{if(accessHintPinnedByClick)return;const next=e.relatedTarget;if(next instanceof Node&&accessHintTarget?.contains?.(next))return;hideAccessHint(220);});
    }
    document.addEventListener('focusin',e=>{if(accessHintPinnedByClick)return;const target=accessHintTrigger(e.target);if(target&&state.route!=='admin')showAccessHint(target,target.dataset.upgradePlan||'elite',target.dataset.upgradeSection||'',false);});
    document.addEventListener('focusout',e=>{if(accessHintPinnedByClick)return;const hint=$('accessHint'),next=e.relatedTarget;if(next instanceof Node&&(hint?.contains(next)||accessHintTarget?.contains(next)))return;if(accessHintTrigger(e.target)||hint?.contains(e.target))hideAccessHint(180);});
    document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!$('accessHint')?.hidden){hideAccessHint();}});
    $('upgradeDialog').addEventListener('cancel',event=>{
      event.preventDefault();
      $('upgradeDialog').close();
      // The native close event may fire after the keypress returns. Restore
      // focus synchronously for keyboard Escape; the close handler still
      // covers explicit close buttons and backdrop dismissal.
      const target=upgradeReturnTarget;
      if(target?.isConnected)target.focus({preventScroll:true});
      hideAccessHint();
    });
    $('upgradeDialog').addEventListener('close',()=>{const target=upgradeReturnTarget;upgradeReturnTarget=null;const restore=()=>{if(target?.isConnected)target.focus({preventScroll:true});hideAccessHint();};restore();queueMicrotask(restore);});
    window.addEventListener('scroll',()=>{if(!accessHintPinnedByClick)hideAccessHint();},{passive:true});
    window.addEventListener('resize',()=>{if(accessHintTarget&&!$('accessHint')?.hidden)positionAccessHint(accessHintTarget);},{passive:true});
    let resizeTimer,lastCardCapacity=dashboardCardsPerPanel(); window.addEventListener('resize',()=>{clearTimeout(resizeTimer);resizeTimer=setTimeout(()=>{const capacity=dashboardCardsPerPanel();if(capacity===lastCardCapacity)return;lastCardCapacity=capacity;if(state.route==='predictions'){state.page=0;Object.keys(state.marketPage||{}).forEach(k=>{state.marketPage[k]=0;});renderPredictions();renderMarketSections();renderDashboardComposition();}},120)});
  }

  function setupLiveRefresh(){
    let lastAttempt=Date.now(),lastUiRefresh=Date.now(),refreshing=false;
    const refresh=()=>{
      const now=Date.now();
      // Refresh only the active workspace; never interrupt an edit or start overlapping reads.
      if(document.hidden||!navigator.onLine||document.activeElement?.matches('input,select,textarea')
         ||$('appShell').hidden||state.route==='admin'||state.demoMode
         ||document.querySelector('dialog[open]')||feedLoading||refreshing||now-lastAttempt<120000)return;
      lastAttempt=now;refreshing=true;
      // Keep the existing five-minute runtime configuration freshness, while
      // checking prediction/results changes every two minutes without a full UI rebuild.
      const withUi=now-lastUiRefresh>=5*60*1000;
      if(withUi)lastUiRefresh=now;
      const operation=withUi?refreshWorkspace(false,{skipUnchanged:true}):loadFeed(false,{skipUnchanged:true});
      Promise.resolve(operation).catch(()=>{}).finally(()=>{refreshing=false;});
    };
    const privateRefresh=()=>{if(!document.hidden&&navigator.onLine&&!$('appShell')?.hidden)refreshPrivateUpdates(false).catch(()=>{});};
    setInterval(refresh,60*1000);setInterval(privateRefresh,30*1000);
    // Update footer health on elapsed time without extra provider/API calls.
    setInterval(renderSystemFooterStatus,30*1000);
    setInterval(()=>{pollAdminModelFactory().catch(()=>{});},30*1000);
    document.addEventListener('visibilitychange',()=>{refresh();if(!document.hidden)refreshPrivateUpdates(true).catch(()=>{});});
    window.addEventListener('focus',refresh);
    window.addEventListener('online',()=>{lastAttempt=0;refresh();refreshPrivateUpdates(true).catch(()=>{});});
    window.addEventListener('offline',()=>window.BlinqUI.sync('offline'));
    window.addEventListener('storage',handleSessionStorageEvent);
    window.addEventListener('popstate',()=>{if(!$('appShell').hidden)setRoute(location.hash.slice(1)||'predictions',false);});
    window.addEventListener('hashchange',()=>{const route=location.hash.slice(1)||'predictions';if(!$('appShell').hidden&&route!==state.route)setRoute(route,false);});
  }

  // An opt-in diagnostic needs a readable, screenshot-friendly surface.
  // Native browser alerts have a fixed, often tiny viewport. This panel is
  // created only for explicit ?blinq_boot_trace=1 and carries timing text only.
  function showBootTracePanel(message){
    document.getElementById('blinqBootTracePanel')?.remove();
    const dialog=document.createElement('dialog');
    dialog.id='blinqBootTracePanel';
    dialog.setAttribute('aria-label','BlinQ – diagnostika načítania');
    dialog.style.cssText='box-sizing:border-box;width:min(98vw,1120px);height:92vh;max-width:none;max-height:none;padding:0;margin:auto;border:1px solid #4b5c70;border-radius:12px;background:#131a24;color:#f2f6fd;box-shadow:0 16px 60px rgba(0,0,0,.6);font-family:system-ui,sans-serif;z-index:2147483647';
    const layout=document.createElement('div');
    layout.style.cssText='display:flex;flex-direction:column;height:100%;min-height:0';
    const toolbar=document.createElement('div');
    toolbar.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:14px 18px;border-bottom:1px solid #39475a';
    const heading=document.createElement('strong');
    heading.textContent='BlinQ – diagnostika načítania';
    heading.style.cssText='font-size:16px';
    const buttons=document.createElement('div');
    buttons.style.cssText='display:flex;gap:10px';
    const button=(label,callback)=>{
      const node=document.createElement('button');
      node.type='button';node.textContent=label;
      node.style.cssText='padding:9px 13px;border:1px solid #6b7c91;border-radius:8px;background:#24364b;color:#fff;font:inherit;cursor:pointer';
      node.addEventListener('click',callback);
      return node;
    };
    const output=document.createElement('pre');
    output.textContent=message;
    output.style.cssText='flex:1;min-height:0;overflow:auto;box-sizing:border-box;padding:18px 22px;margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace;user-select:text';
    const copy=button('Kopírovať celý výpis',async()=>{
      try{
        await navigator.clipboard.writeText(message);
        copy.textContent='Skopírované';
      }catch{
        const range=document.createRange();
        range.selectNodeContents(output);
        const selection=window.getSelection();
        selection?.removeAllRanges();selection?.addRange(range);
        copy.textContent='Označené – stlač Ctrl+C';
      }
    });
    buttons.append(copy,button('Zavrieť',()=>dialog.close()));
    toolbar.append(heading,buttons);
    layout.append(toolbar,output);
    dialog.append(layout);
    dialog.addEventListener('close',()=>dialog.remove(),{once:true});
    document.body.append(dialog);
    dialog.showModal();
  }

  // Read-only, opt-in startup timing. Never runs on ordinary BlinQ URLs.
  // The diagnostic displays timing labels only; it never sends tokens or data.
  const bootTimingProbe=(() => {
    let enabled=false;
    try{enabled=new URLSearchParams(location.search).get('blinq_boot_trace')==='1';}catch{}
    if(!enabled)return null;
    const marks=[],backend=[];
    return {
      mark(label){marks.push([label,Math.round(performance.now())]);},
      addSizes(rows){
        if(!Array.isArray(rows))return;
        this.sizes=rows.slice(0,10).filter(r=>Array.isArray(r)&&typeof r[0]==='string'&&/^[A-Za-z0-9_]{1,40}$/.test(r[0])&&Number.isFinite(r[1])).map(([k,v])=>k+': '+v+' kB');
      },
      addBackendStages(stages){
        if(!Array.isArray(stages))return;
        stages.slice(0,16).forEach(item=>{
          if(!Array.isArray(item)||item.length!==2)return;
          const [name,value]=item;
          if(typeof name==='string'&&/^[a-z_]{2,32}$/.test(name)&&Number.isFinite(value)&&value>=0){
            backend.push([name,Math.round(value)]);
          }
        });
      },
      report(){
        const navigation=performance.getEntriesByType('navigation')[0];
        const phases=marks.map(([label,ms])=>`${label}: ${ms} ms`);
        if(Array.isArray(this.sizes)&&this.sizes.length)phases.push('Najväčšie časti feedu: '+this.sizes.join(', '));
        if(navigation)phases.unshift(`DOM pripravený: ${Math.round(navigation.domContentLoadedEventEnd)} ms`);
        // Resource Timing is same-origin, read-only, and omits tokens/account
        // data. It distinguishes gateway/TTFB, body transfer and JSON parse.
        const feedRequests=performance.getEntriesByType('resource').filter(x=>
          typeof x.name==='string'&&x.name.includes('/api/v1/feed'));
        const operation=BlinqAuth.feedDiagnostics?.();
        if(operation&&Array.isArray(operation.attempts)){
          const attempts=operation.attempts.slice(0,3);
          // Only transport metadata: never include URLs, identities or payloads.
          const rows=attempts.map((entry,index)=>{
            const resource=feedRequests[index];
            const exposed=Array.isArray(resource?.serverTiming)
              ?resource.serverTiming.filter(item=>['blinq_json','blinq_gzip'].includes(item.name)):[];
            const timingState=entry.timingHeader
              ?(exposed.length?'hlavička aj Resource Timing':'hlavička áno, Resource Timing nie')
              :'hlavička Server-Timing nedostupná';
            const server=entry.serverTiming?.length
              ?' ['+entry.serverTiming.map(([name,ms])=>name+' '+ms+' ms').join(', ')+']':'';
            return '#'+(index+1)+' '+entry.kind+' HTTP '+entry.status+
              ' '+entry.durationMs+' ms ('+entry.outcome+'), '+timingState+
              ', Content-Encoding '+entry.contentEncoding+server;
          });
          phases.unshift('Feed operácia '+operation.totalMs+' ms, dôvod ďalšieho pokusu: '+
            operation.fallback+'\n'+rows.join('\n'));
        }
        const network=feedRequests[feedRequests.length-1];
        if(network&&network.responseEnd>network.startTime){
          const firstByte=Math.max(0,network.responseStart-network.startTime);
          const transfer=Math.max(0,network.responseEnd-network.responseStart);
          const done=marks.find(item=>item[0]==='Feed API odpoveď');
          const afterTransfer=done?Math.max(0,done[1]-network.responseEnd):null;
          const decoded=network.decodedBodySize>0?(network.decodedBodySize/1048576).toFixed(1)+' MB JSON':'nezistené';
          const encoded=network.encodedBodySize>0?(network.encodedBodySize/1048576).toFixed(1)+' MB':'nezistené';
          phases.unshift('Feed sieť: TTFB '+Math.round(firstByte)+' ms, prenos '+Math.round(transfer)+' ms'+
            (afterTransfer!==null?', JSON '+Math.round(afterTransfer)+' ms':'')+
            ', veľkosť '+encoded+' / '+decoded+
            (feedRequests.length>1?', pokusy '+feedRequests.length:''));
          const encode=Array.isArray(network.serverTiming)?network.serverTiming.filter(item=>
            ['blinq_json','blinq_gzip'].includes(item.name)):[];
          if(encode.length){
            phases.unshift('Server kódovanie: '+encode.map(item=>
              (item.name==='blinq_json'?'JSON':'gzip')+' '+Math.round(item.duration)+' ms').join(', '));
          }
        }
        const steps=backend.map(([name,total],index)=>({
          name,total,delta:total-(index?backend[index-1][1]:0)
        })).sort((a,b)=>b.delta-a.delta).slice(0,6);
        const server=backend.length?'SERVER FEED: '+backend[backend.length-1][1]+' ms\n'+
          steps.map(x=>x.name+': +'+x.delta+' ms').join('\n')+'\n\n':'';
        const message='BlinQ – diagnostika načítania\n\n'+server+phases.join('\n')+'\n\nPošli snímku tejto diagnostiky.';
        console.info('[BlinQ boot timing]\n'+server+phases.join('\n'));
        setTimeout(()=>showBootTracePanel(message),450);
      }
    };
  })();
  function markBootTiming(label){bootTimingProbe?.mark(label);}

  function finishBootSplash(){const splash=$('bootSplash');if(!splash)return;splash.classList.add('is-done');setTimeout(()=>splash.remove(),220);}
  async function boot(){
    markBootTiming('Spustenie JS');
    setupEvents();window.BlinqUI.init();setupLiveRefresh();
    const hash=location.hash.replace(/^#/,'');if(routeMeta[hash])state.route=hash;

    // Authentication is a core subsystem. Editable UI/content configuration is
    // presentation state and must never be able to disable sign-in or delay the
    // login form behind an Azure storage/CMS cold start.
    const uiReady=loadUiConfig(true)
      .then(()=>{markBootTiming('UI konfigurácia pripravená');try{renderCookieConsent(false);}catch(error){console.warn('[BlinQ boot] cookie UI render failed.',error);}return true;})
      .catch(error=>{markBootTiming('UI konfigurácia chyba');console.warn('[BlinQ boot] UI config failed; auth remains available.',error);return false;});
    const authReady=BlinqAuth.init()
      .then(cfg=>{markBootTiming('Autentifikácia pripravená');return {cfg,error:null};})
      .catch(error=>{markBootTiming('Autentifikácia chyba');return {cfg:null,error};});

    try{
      let session=null;
      try{session=await BlinqAuth.restore();}
      catch(error){console.warn('[BlinQ boot] session restore failed; showing sign-in without destroying auth.',error);}
      markBootTiming('Obnovenie relácie dokončené');

      // Logged-out users see an immediately usable form. The submit action uses
      // BlinqAuth.ensureReady(), so a still-running init cannot create a race.
      if(!session){
        auth('login');
        // Update public/login presentation after the optional config arrives.
        uiReady.then(loaded=>{if(loaded&&$('appShell').hidden)renderAllUiContent();}).catch(()=>{});
        finishBootSplash();
      }

      // The backend validates the token. Prefetch its feed while independent
      // auth/config checks finish; do not render private data before they pass.
      const prefetchedFeed=session?BlinqAuth.feed():null;
      if(prefetchedFeed)prefetchedFeed.catch(()=>{}); // handle early rejection until loadFeed awaits it
      if(prefetchedFeed&&bootTimingProbe)prefetchedFeed.then(()=>markBootTiming('Feed API odpoveď'),()=>markBootTiming('Feed API chyba'));

      const {cfg,error:authError}=await authReady;
      if(cfg){
        state.authEnabled=Boolean(cfg.enabled&&String(cfg.provider||'').toLowerCase()==='firebase');
        if($('authSubmit')?.dataset.busy!=='1')$('authSubmit').disabled=!state.authEnabled;
        if(state.authEnabled&&$('authMessage')?.textContent===publicText('Authentication is temporarily unavailable.'))$('authMessage').textContent='';
      }else{
        state.authEnabled=false;
        if($('authSubmit'))$('authSubmit').disabled=true;
        if(authError)showStatus(authError.message);
        if($('authDialog')?.open)$('authMessage').textContent=publicText(authError?.message||'Authentication is temporarily unavailable.');
        if(!session)return;
      }

      if(cfg?.recovery){auth('recovery');return;}
      if(!session)return;

      // Workspace rendering can use UI configuration, but failure falls back to
      // repository defaults and can never invalidate a Firebase session.
      await uiReady;
      bootPrefetchedFeed=prefetchedFeed;
      await loadFeed();
    }catch(error){
      showStatus(error?.message||'The BlinQ workspace could not be opened. Please try again.');
      if($('appShell').hidden)auth('login');
    }finally{finishBootSplash();markBootTiming('Loader ukončený');bootTimingProbe?.report();}
  }
  boot();
})();
