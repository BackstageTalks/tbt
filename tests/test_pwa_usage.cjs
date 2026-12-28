'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto'),{test}=require('node:test');
const src=fs.readFileSync('web/auth.js','utf8').replace('  window.BlinqAuth = {','  window.pwaTest={observePwa,startPwaObservation};\n  window.BlinqAuth = {');
function store(){const m=new Map();return {getItem:k=>m.get(k)??null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k)};}
async function fixture({enabled=true,standalone=true,consent='analytics',visible='visible',signed=true,ua='Android',storage=store()}={}){
 let time=Date.parse('2026-12-28T12:00:00Z'),timers=0;
 class Clock extends Date{static now(){return time}}
 let posts=[];
 const ctx={console,localStorage:storage,sessionStorage:store(),URLSearchParams,Math,Date:Clock,crypto:{randomUUID},
  AbortSignal:{timeout:()=>undefined},performance:{getEntriesByType:()=>[]},
  navigator:{onLine:true,userAgent:ua,platform:ua},document:{readyState:'complete',visibilityState:visible,addEventListener(){}},
  location:{origin:'https://synthetic.test',pathname:'/',hash:''},history:{replaceState(){}},
  matchMedia:()=>({matches:standalone}),setTimeout:()=>0,setInterval:()=>{timers++;return 0;},clearInterval(){},clearTimeout(){},addEventListener(){},
  fetch:async(url,opts)=>{
   if(url==='/api/v1/auth/config')return {ok:true,status:200,json:async()=>({enabled:true,provider:'firebase',project_id:'blinq-182',server_ready:true,pwa_stats_enabled:enabled})};
   assert.equal(url,'/api/v1/telemetry/pwa-usage');
   posts.push({body:JSON.parse(opts.body),headers:opts.headers});return {ok:true,status:200,json:async()=>({recorded:true})};
  }};
 ctx.window=ctx;vm.createContext(ctx);vm.runInContext(src,ctx);
 if(consent) storage.setItem('blinq_cookie_consent_v1',consent);
 if(signed) storage.setItem('blinq_v4_session',JSON.stringify({access_token:'synthetic',expires_at:time/1000+36000}));
 await ctx.BlinqAuth.init();
 return {ctx,posts,storage,timerCount:()=>timers,advance:ms=>{time+=ms},tick:()=>ctx.pwaTest.observePwa()};
}
test('disabled and ordinary web add no timer, id or request',async()=>{
 for(const args of [{enabled:false},{standalone:false}]){
  const f=await fixture(args);await f.tick();
  assert.equal(f.timerCount(),0);assert.equal(f.storage.getItem('blinq_pwa_instance_v1'),null);assert.equal(f.posts.length,0);
 }
});
test('unconsented, hidden and unauthenticated visits do not track',async()=>{
 for(const args of [{consent:'essential'},{consent:''},{visible:'hidden'},{signed:false}]){
  const f=await fixture(args);await f.tick();assert.equal(f.posts.length,0);
  assert.equal(f.storage.getItem('blinq_pwa_instance_v1'),null);
 }
});
test('first opening and heartbeat reuse one random id, no raw UA, pause on opt out',async()=>{
 const f=await fixture();await Promise.all([f.tick(),f.tick(),f.tick()]);
 assert.equal(f.posts.length,1);const first=f.posts[0].body;
 assert.deepEqual(Object.keys(first).sort(),['consent','instance','platform']);assert.equal(first.platform,'android');assert.equal(first.consent,true);
 assert.equal(first.instance,f.storage.getItem('blinq_pwa_instance_v1'));
 f.advance(30000);await f.tick();assert.equal(f.posts.length,1);
 f.advance(100000);await f.tick();assert.equal(f.posts.length,2);assert.equal(f.posts[1].body.instance,first.instance);
 f.advance(130000);f.storage.setItem('blinq_cookie_consent_v1','essential');await f.tick();assert.equal(f.posts.length,2);
});
