const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('web/app.js','utf8');
const start=source.indexOf('  function renderMatchMarketTrend(');
const end=source.indexOf('  function renderMotivationPanel(',start);
assert.ok(start>0&&end>start);
const ctx={
  lcopy:(en,sk)=>sk,
  escapeHtml:x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;'),
  contentLocale:()=> 'sk',
};
vm.createContext(ctx);
vm.runInContext(source.slice(start,end),ctx);

const row={
  event_id:'fixture-match',scheduled_at:'2026-11-02T15:00:00Z',
  player1:{id:'1',name:'Player A'},
  player2:{id:'2',name:'Player B'},
  winner_id:'1',betting:{odds_source:'tennisapi_provider_1'},
  match_winner_market:{
    provider_id:1,bookmaker:'tennisapi_provider_1',
    captured_at:'2026-11-02T14:45:00Z',
    player1_odds:3.00,player2_odds:1.36,
  },
};
const currentOnly=ctx.renderMatchMarketTrend(row);
assert.ok(currentOnly.includes('<span>Overený kurz</span> · <time datetime="2026-11-02T14:45:00.000Z">'));
const quoteTimeText=new Date(row.match_winner_market.captured_at).toLocaleString('sk-SK',{
  day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',
});
assert.ok(currentOnly.includes('>'+quoteTimeText+'</time>'),'visible timestamp must remain the stored quote time');
assert.equal((currentOnly.match(/<time datetime=/g)||[]).length,1);
assert.doesNotMatch(currentOnly,/aktuálny kurz|Pozorované CLV/);
assert.match(currentOnly,/3\.00/);
assert.match(currentOnly,/druhý overený záznam/);
assert.doesNotMatch(currentOnly,/market-trend-chart/);
const point=(time,odds1,odds2=1.8,observed=time)=>({
  event_id:'fixture-match',provider:'propline',bookmaker:'Book A',
  source_event_id:'fixture-provider-event',captured_at:time,source_updated_at:time,observed_at:observed,
  scheduled_cutoff_at:'2026-11-02T15:00:00Z',odds1,odds2,
});
const first=point('2026-11-02T12:00:00Z',2.4,1.6);
const last=point('2026-11-02T14:30:00Z',2.1,1.8,'2026-11-02T14:31:00Z');
const history={
  provider:'propline',bookmaker:'Book A',
  verified:true,exact_event_id_used:true,history:[first,last],
};
const render=(points,changes={})=>ctx.renderMatchMarketTrend({
  ...row,market_movement:{...history,history:points},...changes,
});
const ready=render(history.history);
assert.match(ready,/market-trend-chart/);
assert.match(ready,/PropLine · Book A/);
assert.match(ready,/Iný overený zdroj/);
assert.match(ready,/3\.00/);
assert.match(ready,/2\.40 → 2\.10/);
assert.match(ready,/nie CLV vydanej predikcie/);
assert.doesNotMatch(ready,/Pozorované CLV \(proxy\)|druhý overený záznam/);

for(const alternate of [
  {...last,bookmaker:'Book B'},
  {...last,provider:'tennisapi_provider_1'},
  {...last,event_id:'other'},
  {...last,source_event_id:'different-native-event'},
  {...last,market:'first_set'},
  {...last,suspended:true},
  {...last,isLive:true},
  {...last,active:false},
  {...last,observed_at:null},
  {...last,observed_at:'2026-11-02T14:29:59Z'},
  {...last,observed_at:'2026-11-02T14:45:01Z'},
  {...last,observed_at:'2026-11-02T15:00:00Z'},
  {...last,source_updated_at:'2026-11-02T14:29:59Z'},
  {...last,source_updated_at:undefined},
  {...last,scheduled_cutoff_at:undefined},
  {...last,scheduled_cutoff_at:last.observed_at},
  {...last,captured_at:'2026-11-02T14:30:00',observed_at:'2026-11-02T14:30:00'},
  {...last,scheduled_cutoff_at:'2026-11-02T14:30:00Z'},
]){
  const rejected=render([first,alternate]);
  assert.match(rejected,/druhý overený záznam/);
  assert.doesNotMatch(rejected,/market-trend-chart/);
}

const sameBookDifferentProvider=render(history.history,{
  match_winner_market:{...row.match_winner_market,bookmaker:'Book A'},
});
assert.match(sameBookDifferentProvider,/2\.40 → 2\.10/);
assert.match(sameBookDifferentProvider,/Iný overený zdroj[^<]*TennisAPI · Book A[^<]*3\.00/);
assert.doesNotMatch(sameBookDifferentProvider,/2\.40 → 3\.00/);
const sameSourceMarket={
  ...row.match_winner_market,source:'propline',provider_id:2,bookmaker:'Book A',
  odds_provider_event_id:'fixture-provider-event',odds_price_at:'2026-11-02T14:44:00Z',
};
const sameSource=render(history.history,{
  betting:{odds_source:'propline'},match_winner_market:sameSourceMarket,
});
assert.match(sameSource,/2\.40 → 3\.00/);
assert.doesNotMatch(sameSource,/Iný overený zdroj/);
const missingCurrentMarketClock=render(history.history,{
  betting:{odds_source:'propline'},match_winner_market:{...sameSourceMarket,odds_price_at:undefined},
});
assert.match(missingCurrentMarketClock,/2\.40 → 2\.10/);
assert.match(missingCurrentMarketClock,/Iný overený zdroj/);
const exactAgeBoundary=render([first,{...last,observed_at:'2026-11-02T14:45:00Z'}]);
assert.match(exactAgeBoundary,/2\.40 → 2\.10/);
const median=render(history.history,{
  betting:{odds_source:'propline'},match_winner_market:{...sameSourceMarket,odds_price_basis:'classical_median'},
});
assert.match(median,/2\.40 → 2\.10/);
assert.match(median,/Iný overený zdroj/);
const unknownBook=render(history.history,{
  betting:{odds_source:'propline'},match_winner_market:{...sameSourceMarket,bookmaker:''},
});
assert.match(unknownBook,/2\.40 → 2\.10/);
assert.match(unknownBook,/Iný overený zdroj/);

const late=point('2026-11-02T15:00:07Z',8.8);
const postStart=render([...history.history,late],{
  match_winner_market:{...row.match_winner_market,captured_at:late.captured_at},
});
assert.match(postStart,/2\.40 → 2\.10/);
assert.doesNotMatch(postStart,/8\.80|3\.00/);
assert.doesNotMatch(render([first,last],{actual_started_at:last.observed_at}),/market-trend-chart|3\.00/);
assert.doesNotMatch(render([first,last],{scheduled_at:undefined}),/market-trend-chart|Overený kurz/);
assert.doesNotMatch(render([first,last],{scheduled_at:last.captured_at}),/market-trend-chart|3\.00/);

const conflict={...last,odds1:3.1};
const distinct=point('2026-11-02T14:40:00Z',2.3);
for(const variants of [[last,conflict],[conflict,last]]){
  const final=render([first,...variants,distinct]);
  assert.match(final,/2\.40 → 2\.30/);
  assert.match(final,/2 meraní/);
  assert.doesNotMatch(final,/3\.10|2\.10/);
}
const identical=render([first,last,{...last}]);
assert.match(identical,/2\.40 → 2\.10/);
assert.match(identical,/2 meraní/);
const conflictAgainstCurrent=render(history.history,{
  betting:{odds_source:'propline'},match_winner_market:{...sameSourceMarket,captured_at:last.observed_at,odds_price_at:last.captured_at},
});
assert.match(conflictAgainstCurrent,/2\.40/);
assert.doesNotMatch(conflictAgainstCurrent,/market-trend-chart|2\.10|3\.00/);

const ambiguousLegacy=ctx.renderMatchMarketTrend({...row,market_movement:undefined,match_winner_market:undefined,
  betting:{odds_history_verified:true,odds_history:[first,{...last,provider:'other'}]}});
assert.doesNotMatch(ambiguousLegacy,/market-trend-chart/);
console.log('Match Detail: exact provider/book/event, cutoff, conflict handling and market-movement label PASS');
