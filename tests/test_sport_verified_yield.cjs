'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const app=fs.readFileSync(require('node:path').join(__dirname,'../web/app.js'),'utf8');
const names=['ttYieldPrice','sportYieldSummary','sportYieldCaption','ttOutcome','ttSummary','hbYieldPrice','hbOutcome','hbSummary','sportResultsRows'];
function fn(name){const start=app.indexOf('  function '+name+'('),end=app.indexOf('\n  }',start);assert.ok(start>=0&&end>start);return app.slice(start,end+4)}
function sandbox(enable=true){const x={state:{ui:{dashboard:{tt_hub:{verified_yield:enable},handball_hub:{verified_yield:enable}}}},lcopy:(en)=>en};vm.createContext(x);vm.runInContext(names.map(fn).join('\n')+'\nthis.f={'+names.join(',')+'}',x);return x.f}
const frozen='2026-12-28T10:00:00Z',start='2026-12-28T11:00:00Z';
const lock={winner:true,players:['A','B'],rank:1,side:0,start,observed:frozen,score:[3,1],
  books:[{book:'Niké SK',price:1.6},{book:'Tipsport',price:1.9}],yield_quote:{book:'Niké SK',price:1.6,observed:'2026-12-28T09:59:00Z'}};
test('TT only priced settlements enter YIELD, informational quotes do not',()=>{
 const f=sandbox(),unpriced={...lock,yield_quote:null},lost={...lock,score:[1,3]},pending={...lock,score:null},excluded={...lost,excluded:true};
 const m=f.ttSummary([lock,unpriced,{...unpriced,score:[1,3]},lost,pending,excluded]);
 assert.equal(m.n,4);assert.equal(m.wins,2);assert.equal(m.priced,2);assert.ok(Math.abs(m.profit+0.4)<1e-10);
 assert.ok(Math.abs(m.roi+0.2)<1e-10);assert.equal(m.avg,1.6);
 assert.equal(f.ttOutcome(unpriced).profit,null);assert.equal(f.ttOutcome({...unpriced,score:[1,3]}).profit,null);
 assert.equal(f.ttSummary([unpriced]).roi,null);assert.equal(f.ttSummary([unpriced]).avg,null);
 assert.equal(f.sportYieldCaption(m),'Verified odds: 2/4');
});
test('TT LOCKS without any bookmaker price count in no statistic, won or lost',()=>{
 for(const on of [true,false]){
  const f=sandbox(on),none={...lock,books:[],yield_quote:null},m=f.ttSummary([lock,none,{...none,score:[0,3]}]);
  assert.equal(m.n,1);assert.equal(m.wins,1);
  assert.equal(f.ttOutcome(none).kind,'void');assert.equal(f.ttOutcome({...none,score:[0,3]}).kind,'void');
  assert.equal(f.ttOutcome({...none,score:null}).kind,'pending');assert.equal(f.ttOutcome({...none,excluded:true}).kind,'void');
 }
});
test('TT rejects late, stale, wrong book, extreme and mismatched receipt prices',()=>{
 const f=sandbox();
 for(const q of [{...lock.yield_quote,observed:'2026-12-28T11:00:00Z'},{...lock.yield_quote,observed:'2026-12-28T09:49:59Z'},
 {...lock.yield_quote,book:'Tipsport',price:1.9},{...lock.yield_quote,price:1.61},{...lock.yield_quote,price:Infinity}]){
  assert.equal(f.ttYieldPrice({...lock,yield_quote:q}),null);
 }
 assert.equal(f.ttYieldPrice({...lock,yield_quote:{...lock.yield_quote,observed:'2026-12-28T10:59:59Z'}}),1.6);
 const old=sandbox(false);
 assert.equal(old.ttOutcome(lock).profit,null);
 assert.equal(old.ttSummary([{...lock,winner:false,price:1.6}]).n,1);
});
test('all categories dedup same side even if displayed pair reversed; TOP wins over LOCKS; totals separate',()=>{
 const f=sandbox(),top={...lock,winner:false,price:1.7},reverse={...lock,players:['B','A'],side:1};
 const goals={...top,card:'goals',line:57.5};
 const rows={daily:[top],winner:[reverse],goals:[goals]};
 const selected=f.sportResultsRows(['daily','winner','goals'],{membership:'gold',offer:'all'},(_,a,b,id)=>rows[id],()=> 'all',true);
 assert.equal(selected.length,2);assert.equal(selected[0].winner,false);assert.equal(selected[1].card,'goals');
 const member=f.sportResultsRows(['daily','winner'],{membership:'gold',offer:'all'},(_,a,b,id)=>rows[id],id=>id==='daily'?'hidden':'all',true);
 assert.equal(member.length,1);assert.equal(member[0].winner,true);
});
test('HB TOP and O/U only; unpriced win/loss count hit but not stake; void and open untouched',()=>{
 const f=sandbox(),top={card:'daily',side:0,price:1.5,score:[30,25]},goals={card:'goals',side:1,line:57.5,price:1.8,score:[30,25]};
 const noPrice={...top,price:null},rows=[top,goals,noPrice,{...noPrice,score:[25,30]},{...top,score:null},{...top,excluded:true}];
 const m=f.hbSummary(rows);
 assert.equal(m.n,4);assert.equal(m.wins,3);assert.equal(m.priced,2);assert.ok(Math.abs(m.profit-1.3)<1e-10);
 assert.equal(f.hbOutcome({...noPrice,score:[25,30]}).profit,null);
 assert.equal(f.hbSummary([noPrice]).roi,null);
 assert.equal(f.hbYieldPrice({...top,card:'winner'}),null);
});
test('home YIELD KPI uses the same eligible category scope as Results',()=>{
 const top={...lock,winner:false,price:1.6},extra={...lock,players:['C','D'],rank:2};
 const hbTop={card:'daily',players:['C','D'],rank:1,side:0,price:1.5,start,score:[30,25]},
   hbGoal={...hbTop,card:'goals',side:1,line:57.5,price:1.8};
 const x={state:{ui:{dashboard:{tt_hub:{verified_yield:true},handball_hub:{verified_yield:true}}}},lcopy:en=>en,
   accountPlan:()=> 'elite',ttKpiWindow:v=>v,ttKpiLabel:v=>v,TT_KPI_DAYS:['3','7'],hbResultsCache:{hours:null},
   ttVisibleCards:()=>['daily','winner'],hbVisibleCards:()=>['daily','goals'],
   ttRule:()=> 'all',hbRule:()=> 'all',ttPeriod:(v,a,b,id)=>id==='winner'?[lock,extra]:[top],hbPeriod:(v,a,b,id)=>id==='goals'?[hbGoal]:[hbTop]};
 vm.createContext(x);
 vm.runInContext([...names,'ttKpiValue','hbKpiValue'].map(fn).join('\n')+'\nthis.f={ttKpiValue,hbKpiValue}',x);
 assert.equal(x.f.ttKpiValue({metric:'units',period:'3',caption:true}).value,'+1.20u');
 assert.equal(x.f.hbKpiValue({metric:'units',period:'3',caption:true}).value,'+1.30u');
 x.ttRule=id=>id==='winner'?'locked':'all';
 assert.equal(x.f.ttKpiValue({metric:'units',period:'3',caption:true}).value,'+0.60u');
});
