const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(process.argv[2]||'web/app.js','utf8');
const layer=source.slice(source.indexOf("  const PANEL_KEY='blinq.panel.hidden'"),source.indexOf('  function panelNodes(){'));
const save=source.slice(source.indexOf('  function panelSaved(pref,reset=false){'),source.indexOf('  function panelCard(){'));
let persisted=new Map(),network=[],online=true,epoch='epoch-a';
const localStorage={getItem:k=>k==='epoch'?epoch:persisted.get(k)||null,setItem:(k,v)=>persisted.set(k,v),removeItem:k=>persisted.delete(k)};
const state={feed:{account:{id:'a',plan:'legend'}},ui:{dashboard:{mobile_panel:{rookie:{order:['info','tt','upgrade','live'],hidden:['live'],locked:['live','upgrade']},legend:{order:['info','tt','live','upgrade'],hidden:['hb'],locked:['info']}}}}};
const context={state,isAdminAccount:()=>false,ttStored:k=>localStorage.getItem(k),localStorage,accountPlan:()=>state.feed.account.plan,lcopy:(en,sk)=>sk,hbName:()=> 'Hádzaná',window:{addEventListener(){},matchMedia:()=>({matches:true})},navigator:{get onLine(){return online}},document:{querySelectorAll:()=>[]},applyPanel(){},BlinqAuth:{sessionEpochKey:()=>'epoch',updateNavigationPreferences:request=>new Promise((resolve,reject)=>network.push({request,id:state.feed.account.id,resolve,reject}))}};
vm.createContext(context);vm.runInContext(layer+save+'\nwindowTest={panelRule,panelNormalize,panelPreference,panelHidden,panelDefaultOrder,panelAccountKey,panelSaved,panelReadRecord,panelHydrateAccount,panelScheduleSync,panelSyncMessage};',context);
const t=context.windowTest,plain=v=>JSON.parse(JSON.stringify(v));
const tick=()=>new Promise(r=>setImmediate(r));
const def=(revision=0)=>({version:1,revision,reset:true,order:[],hidden:[]});
function login(id,e,record=def(),plan='legend'){epoch=e;state.feed.account={id,plan,navigation_preferences:record};t.panelHydrateAccount(state.feed.account);}
function resolve(request,rev){request.resolve({id:request.id,navigation_preferences:{version:1,revision:rev,reset:request.request.reset,order:plain(request.request.order),hidden:plain(request.request.hidden)}});}
async function main(){
 login('a','epoch-a');
 assert.equal(t.panelAccountKey(),'blinq.panel.preferences.v1.a');
 assert.deepEqual(plain(t.panelPreference().hidden),['hb']);
 let pref=t.panelPreference();pref.hidden.push('results');assert(t.panelSaved(pref));await tick();
 assert.equal(network.length,1);const old=network.shift();assert.equal(old.id,'a');
 // Switch before completion: old success cannot touch B or mark A as synced.
 login('b','epoch-b');
 resolve(old,1);await tick();await tick();
 assert.deepEqual(plain(t.panelPreference().hidden),['hb']);
 assert.equal(t.panelReadRecord('blinq.panel.preferences.v1.a').pending,true);
 assert.equal(t.panelReadRecord().revision,0);
 // Offline, then retry current B with no blocking read.
 online=false;pref=t.panelPreference();pref.hidden.push('compare');assert(t.panelSaved(pref));await tick();assert.equal(network.length,0);
 assert(t.panelReadRecord().pending);online=true;t.panelScheduleSync();await tick();
 const b=network.shift();assert.equal(b.id,'b');resolve(b,1);await tick();await tick();
 assert.equal(t.panelReadRecord().revision,1);assert.equal(t.panelReadRecord().pending,false);assert(t.panelPreference().hidden.includes('compare'));
 // Retry after a lost response: exact re-login server state confirms A.
 const aPending=t.panelReadRecord('blinq.panel.preferences.v1.a');
 login('a','epoch-a2',{...aPending,revision:1,pending:false});
 assert.equal(t.panelReadRecord().pending,false);assert(t.panelPreference().hidden.includes('results'));
 // Two rapid edits serialize. First success rebases second, no dropped edit.
 pref=t.panelPreference();pref.hidden.push('tt');assert(t.panelSaved(pref));await tick();
 const a1=network.shift();pref=t.panelPreference();pref.hidden.push('compare');assert(t.panelSaved(pref));await tick();
 assert.equal(network.length,0);resolve(a1,2);await tick();await tick();
 const a2=network.shift();assert.equal(a2.request.expected_revision,2);assert(a2.request.hidden.includes('compare'));resolve(a2,3);await tick();await tick();
 assert.equal(t.panelReadRecord().revision,3);assert.equal(t.panelReadRecord().pending,false);
 // Conflict chooses authenticated server record, clearly signals reapply.
 pref=t.panelPreference();pref.hidden.push('bracket');assert(t.panelSaved(pref));await tick();
 const c=network.shift();c.reject({code:'navigation_preference_conflict',navigationConflict:{account_id:'a',navigation_preferences:def(4)}});await tick();await tick();
 assert.equal(t.panelReadRecord().revision,4);assert.equal(t.panelReadRecord().reset,true);assert.match(t.panelSyncMessage(),/inom zariadení/);
 // An Upgrade locked by Admin remains present and locked after level change/reset.
 state.feed.account.plan='rookie';assert(!t.panelPreference().hidden.includes('upgrade'));assert(t.panelRule().locked.includes('upgrade'));
 assert(t.panelSaved(null,true));await tick();const reset=network.shift();assert(reset.request.reset);assert.deepEqual(plain(reset.request.order),[]);resolve(reset,5);await tick();await tick();assert.equal(t.panelReadRecord().revision,5);
 // Epoch change before old view can save: no new request is sent.
 epoch='epoch-other';assert.equal(t.panelSaved(t.panelPreference()),false);await tick();assert.equal(network.length,0);
 // Upgrade intent survives temporary mandatory policy after unrelated edit.
 login('policy-user','epoch-policy',{version:1,revision:1,reset:false,order:['upgrade','tt','tennis','results','bracket','compare','projects','live','hb','info'],hidden:['upgrade']});
 assert(t.panelPreference().hidden.includes('upgrade'));
 state.feed.account.plan='rookie';assert(!t.panelPreference().hidden.includes('upgrade'));
 let policyEdit=t.panelPreference();policyEdit.hidden.push('compare');assert(t.panelSaved(policyEdit));await tick();
 const lockedIntent=network.shift();assert(lockedIntent.request.hidden.includes('upgrade'));assert.equal(lockedIntent.request.order[0],'upgrade');
 resolve(lockedIntent,2);await tick();await tick();
 state.feed.account.plan='legend';assert(t.panelPreference().hidden.includes('upgrade'));assert(t.panelPreference().hidden.includes('compare'));
 assert.equal(t.panelPreference().order[0],'upgrade');
 // An old flight for the same UID must not strand new-epoch pending edits.
 login('relogin','epoch-relogin-one');
 pref=t.panelPreference();pref.hidden.push('results');assert(t.panelSaved(pref));await tick();
 const staleFlight=network.shift();
 login('relogin','epoch-relogin-two');
 pref=t.panelPreference();pref.hidden.push('compare');assert(t.panelSaved(pref));await tick();assert.equal(network.length,0);
 staleFlight.reject({code:'PROFILE_SESSION_CHANGED'});await tick();await tick();
 const resumed=network.shift();assert(resumed&&resumed.request.hidden.includes('compare'));resolve(resumed,1);await tick();await tick();
 assert.equal(t.panelReadRecord().pending,false);
 // Nothing is fixed in code: Admin may unlock or hide Upgrade on Bronze; an untouched Bronze starts with it locked.
 const rules=state.ui.dashboard.mobile_panel,kept=rules.rookie;
 rules.rookie={...kept,hidden:['upgrade'],locked:[]};assert.deepEqual(plain(t.panelRule('rookie').locked),[]);assert(t.panelRule('rookie').hidden.includes('upgrade'));
 delete rules.rookie;assert.deepEqual(plain(t.panelRule('rookie').locked),['upgrade']);assert.deepEqual(plain(t.panelRule('pro').locked),[]);rules.rookie=kept;
 console.log('PASS two accounts, delayed response isolation, offline/retry, lost-response hydration, serialized edits, conflict, policy, reset, stale epoch, locked intent and same-UID relogin');
}
main().catch(e=>{console.error(e);process.exitCode=1;});
