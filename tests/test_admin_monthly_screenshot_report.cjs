'use strict';
const fs=require('node:fs');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const app=fs.readFileSync('web/app.js','utf8');
const css=fs.readFileSync('web/blinq-app.css','utf8');
const html=fs.readFileSync('web/index.html','utf8');
const start=app.indexOf('  const MONTHLY_SECTIONS=[');
const end=app.indexOf('  function renderResults(){',start);
assert.ok(start>=0&&end>start);
const fixtures=[
  {row:{scheduled_at:'2026-11-01T12:00:00+01:00',tour:'ATP',surface:'hard'},publication:{section:'top_daily',market:'match_winner',price_status:'priced',odds:1.7,result:{outcome:'win',staked_units:2,profit_units:0.7}},categories:['top_daily'],allowed:['pro','elite','legend','goat']},
  {row:{scheduled_at:'2026-11-03T12:00:00+01:00',tour:'WTA',surface:'clay'},publication:{section:'value',market:'match_winner',price_status:'priced',odds:1.9,result:{outcome:'loss',staked_units:1,profit_units:-1}},categories:['value'],allowed:['rookie','pro','elite','legend','goat']},
  {row:{scheduled_at:'2026-11-05T12:00:00+01:00',tour:'ATP',surface:'hard'},publication:{section:'top_daily',market:'match_winner',price_status:'priced',odds:2,result:{outcome:'void',staked_units:0,profit_units:0}},categories:['top_daily'],allowed:['elite','legend','goat']}
];
const state={feed:{results:fixtures.map(x=>x.row),member_result_rules:{rookie:{},pro:{},elite:{},legend:{},goat:{}}}};
const sandbox={
 state,
 bratislavaBettingDayKey:x=>typeof x==='number'?'2026-11-07':String(x||'').slice(0,10),
 publicationOutcome:p=>({kind:p?.result?.outcome||'pending'}),
 approvedLocalAceResultOdds:()=>NaN,
 aceWithoutMarketOdds:()=>false,
 statsHaveExcludedMarkets:()=>false,
 resultPublicationMatchesWindow:()=>true,
 localResultMetrics:()=>({wins:0,losses:0,voids:0,profit:0}),
 escapeHtml:x=>String(x??'').replace(/[&<>"']/g,ch=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch])),
 filteredResults:f=>fixtures.filter(x=>x.row.scheduled_at.slice(0,10)>=f.dateFrom&&x.row.scheduled_at.slice(0,10)<=f.dateTo&&(!f.tour||f.tour===x.row.tour)&&(!f.surface||f.surface===x.row.surface)),
 settledPublishedEntries:(xs,c,f)=>xs.filter(x=>!f.membership||x.allowed.includes(f.membership))
};
vm.createContext(sandbox);
// Tier names come from the real source, so the report cannot drift from the membership map.
const tiers=app.match(/  const memberTiers=Object\.freeze\(\{[\s\S]*?\}\);/)?.[0];
assert.ok(tiers);
vm.runInContext(tiers+'\n'+app.slice(start,end)+'\nthis.monthly={monthlyMonthEnd,monthlyPerformanceState,monthlyMetricRows,monthlyMetricSummary,renderMonthlyPerformance};',sandbox);
const t=sandbox.monthly,p=t.monthlyPerformanceState();
p.from='2026-11-01';p.to='2026-11-07';
assert.equal(t.monthlyMonthEnd('2026-11','2026-11-07'),7);
assert.equal(t.monthlyMonthEnd('2026-10','2026-11-07'),31);
assert.equal(t.monthlyMonthEnd('2026-12','2026-11-07'),0);
assert.equal(t.monthlyMonthEnd('2024-02','2024-03-01'),29);
const elite=t.monthlyMetricSummary(t.monthlyMetricRows('elite'));
const rookie=t.monthlyMetricSummary(t.monthlyMetricRows('rookie'));
assert.equal(elite.all.length,3);
assert.equal(elite.n,2);
assert.ok(Math.abs(elite.profit+.3)<1e-9,'frozen 1u profit remains unchanged despite legacy stake');
assert.equal(elite.voids,1);
assert.equal(rookie.all.length,1);
assert.equal(rookie.profit,-1);
let rendered=t.renderMonthlyPerformance();
assert.ok(rendered.includes('Prehľad všetkých levelov')&&rendered.includes('monthly-tables-pair'));
assert.ok(!rendered.includes('monthly-focused-table'));
p.level='elite';p.view='report';
rendered=t.renderMonthlyPerformance();
for(const token of ['is-report-mode','monthly-focused-table','Kumulatívny profit · Gold','monthly-profit-area','1. – 7. deň','Režim screenshotu','+0,70 u','-0,30 u','<h2>Prehľad obdobia</h2>']) assert.ok(rendered.includes(token),token);
assert.ok(!rendered.includes('monthly-tables-pair'));
// The monthly report is nested under Analytika. Keep its useful heading, not a second breadcrumb.
assert.equal((rendered.match(/<h2>Prehľad obdobia<\/h2>/g)||[]).length,1);
assert.ok(!rendered.includes('BlinQ · ADMIN / ANALYTIKA'));
assert.ok(rendered.includes('role="region" aria-label="Denný report – posúvateľná tabuľka" tabindex="0"'), 'daily report keyboard access');
// The table shows newest first while "Spolu" remains a chronological running total.
const focusedBody=rendered.split('monthly-grid-table monthly-focused-table')[1]?.split('<tbody>')[1]?.split('</tbody>')[0]||'';
const displayedDays=[...focusedBody.matchAll(/<th scope="row">([^<]+)<\/th>/g)].map(match=>match[1]);
assert.deepEqual(displayedDays,['7.','6.','5.','4.','3.','2.','1.'], 'focused daily report must show latest betting day first, including days without settlements');
const newestRow=focusedBody.match(/<tr><th scope="row">7\.<\/th>[\s\S]*?<\/tr>/)?.[0]||'';
assert.ok(newestRow.includes('-0,30 u'), 'newest row must retain its chronological cumulative total');
assert.match(css, /\.monthly-focused-card \.monthly-table-scroll\{\s*max-height:min\(62dvh,560px\);\s*overflow-y:auto;overflow-x:auto;/, 'daily report vertical scrollbar and bound');
assert.ok(css.includes('scrollbar-gutter:stable;scrollbar-width:thin;'), 'stable scrollbar track');
assert.ok(css.includes('.monthly-focused-card .monthly-focused-table thead th{\n  position:sticky;top:0;z-index:2'), 'headers sticky while scrolling');
assert.equal(html.split('monthly-report-scroll=20261122').length,3, 'JS and CSS cache keys updated');
assert.ok(rendered.includes('<th>Spolu</th>') && !rendered.includes('<th>Kumulatívne</th>'), 'daily report total header');
assert.ok(css.includes('content:"Spolu";font-size:11px'), 'mobile report total header');
assert.ok(!css.includes('content:"Kumul. u"'), 'retired mobile header');
assert.ok(css.includes('.monthly-focused-table td:nth-child(n+3){\n  text-align:center!important\n}'), 'profit and total cells centered');
assert.ok(html.split('monthly-report-table=20261113').length===3, 'both JS and CSS cache keys updated');
assert.ok(!rendered.includes('1. – 30. deň'));
// Selected-level screenshot report hides the three specifically removed notes.
assert.ok(!rendered.includes('Overené vyhodnotenia · 1 u / predikciu'));
assert.ok(!rendered.includes('Profit normalizovaný na 1 u / tip'));
assert.ok(!rendered.includes('Vzorka 3 unikátnych vyhodnotených predikcií'));
// SVG uses different strokes and shaded areas on each side of zero.
for(const token of ['monthlyAboveZero','monthlyBelowZero',
  'class="monthly-loss-line" clip-path="url(#monthlyBelowZero)"',
  'class="monthly-profit-line" clip-path="url(#monthlyAboveZero)"',
  'class="monthly-loss-area" clip-path="url(#monthlyBelowZero)"']) {
  assert.ok(rendered.includes(token),'missing negative/positive chart split: '+token);
}
assert.ok(rendered.includes('monthly-negative-point'), 'negative last value must have orange endpoint');
assert.ok(!rendered.includes('title='));
p.fullscreen=true;
rendered=t.renderMonthlyPerformance();
assert.ok(rendered.includes('is-monthly-fullscreen')&&rendered.includes('Zavrieť fullscreen'));
p.view='overview';
rendered=t.renderMonthlyPerformance();
assert.ok(!rendered.includes('is-monthly-fullscreen'));
assert.ok(rendered.includes('Vzorka 3 unikátnych vyhodnotených predikcií'), 'overview explanatory note retained');
// Date calendars filter all KPI metrics and support inclusive cross-month intervals.
p.view='report';p.level='elite';p.fullscreen=false;
p.from='2026-11-03';p.to='2026-11-03';
const daily=t.monthlyMetricSummary(t.monthlyMetricRows('elite'),'elite');
assert.equal(daily.all.length,1);
assert.equal(daily.wins,0);
assert.equal(daily.losses,1);
assert.equal(daily.profit,-1);
rendered=t.renderMonthlyPerformance();
assert.ok(rendered.includes('type="date" id="monthlyDateFrom"'), 'from date calendar');
assert.ok(rendered.includes('type="date" id="monthlyDateTo"'), 'to date calendar');
assert.ok(!rendered.includes('id="monthlyDay"')&&!rendered.includes('id="monthlyMonth"'), 'obsolete selectors');
assert.ok(rendered.includes('Denný profit · Gold'), 'one-day chart');
assert.ok(rendered.includes('3. deň · 06:00–06:00'), 'betting-day definition');
assert.ok(rendered.includes('<tbody><tr><th scope="row">3.</th>'), 'only selected day');
assert.ok(!rendered.includes('<th scope="row">1.</th>'), 'no unrelated day rows');
p.from='2026-11-06';p.to='2026-11-06';
assert.equal(t.monthlyMetricRows('elite').length,0, 'empty date is empty report');
p.from='2026-11-01';p.to='2026-11-03';
assert.equal(t.monthlyMetricRows('elite').length,2, 'partial inclusive range');
assert.ok(Math.abs(t.monthlyMetricSummary(t.monthlyMetricRows('elite'),'elite').profit+.3)<1e-9, 'partial profit');
p.from='2026-10-31';p.to='2026-11-03';
rendered=t.renderMonthlyPerformance();
assert.equal(t.monthlyMetricRows('elite').length,2, 'cross-month range');
assert.ok(rendered.includes('31. 10.')&&rendered.includes('3. 11.'), 'cross-month day labels');
assert.ok(rendered.includes('2026-10-31 – 2026-11-03'), 'range header');
p.from='2026-11-03';p.to='2026-11-01';
assert.equal(t.monthlyMetricRows('elite').length,0, 'reverse range rejected');
p.from='2026-11-01';p.to='2026-11-09';
assert.equal(t.monthlyMetricRows('elite').length,0, 'future range rejected');
p.from='2026-11-01';p.to='2026-11-07';
assert.equal(t.monthlyMetricRows('elite').length,3, 'full month preserved');
assert.equal(app.split("['monthlyDateFrom','from']").length,3, 'both admin and results event handlers');
assert.ok(app.includes("if(monthly.from>monthly.to)monthly[field==='from'?'to':'from']=value"),'endpoints normalized');
p.from='2026-12-01';p.to='2026-12-05';p.view='report';p.fullscreen=false;
rendered=t.renderMonthlyPerformance();
assert.ok(rendered.includes('Zvolené obdobie nie je platné.')&&!rendered.includes('monthly-profit-area'));
p.from='2026-11-01';p.to='2026-11-07';
delete state.feed.member_result_rules.elite;
assert.ok(!t.renderMonthlyPerformance().includes('is-report-mode'));
assert.ok(app.includes('monthly.fullscreen=!Boolean(monthly.fullscreen)'));
assert.ok(app.includes('monthly.filtersExpanded=advancedFilters.open'));
assert.ok(css.includes('monthly-performance.is-monthly-fullscreen'));
assert.ok(css.includes('--monthly-accent:#2df2ad'));
assert.ok(css.includes('stroke:#f5a24c'), 'negative graph line should be amber');
assert.ok(css.includes('rgba(1,17,13,.87)'), 'fullscreen must preserve see-through dark BlinQ background');
assert.ok(html.includes('monthly-report-glass=20261107'));
assert.ok(html.includes('monthly-loss-line=20261107'));
console.log('Admin monthly BlinQ screenshot report: PASS');
