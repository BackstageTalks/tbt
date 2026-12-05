const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm');
const source=fs.readFileSync(require('node:path').join(__dirname,'../web/app.js'),'utf8');
const start=source.indexOf('  function projectionResultSelectionText('),end=source.indexOf('  function projectionResultNumber(',start);
for(const locale of ['sk','cz','en']){
 const context={lcopy:(en,sk,cz)=>({en,sk,cz})[locale]};vm.createContext(context);vm.runInContext(source.slice(start,end),context);
 const render=context.projectionResultSelectionText,unit=locale==='sk'?'esá':locale==='cz'?'esa':'aces';
 const base={market:'aces',projection:10.8,market_line:6.5};
 const duplicate=render({...base,selection:'Hubert Hurkacz Over 6.5 Aces · Over 6.5 Aces'});
 assert.equal((duplicate.match(/Over 6\.5/gi)||[]).length,1);
 assert.match(duplicate,/Hubert Hurkacz/);
 assert.match(duplicate,new RegExp(unit,'i'));
 assert.match(render({...base,projection:4,selection:'Hurkacz Over 6.5 Aces'}),/Over 6\.5/); // explicit published side wins
 assert.match(render({...base,selection:'Hurkacz',projection_direction:'under'}),/Under 6\.5/);
 assert.doesNotMatch(render({market:'aces',selection:'Hurkacz',market_line:null,projection:8}),/0\.0/);
 assert.equal(render({...base,selection:'Over 6.5 Aces · Over 7.5 Aces'}).match(/Over/g).length,2); // do not collapse different contracts
}
console.log('Projection labels: SK/CZ/EN, duplicate contracts, explicit side and missing line passed.');

const priceStart=source.indexOf('  function verifiedMostAcesApiProOdds(');
const priceEnd=source.indexOf('  // Locally statistically grounded ACES odds:',priceStart);
const tableStart=source.indexOf('  function projectionOddsHtml(');
const tableEnd=source.indexOf('  function dailyHubRow(',tableStart);
const cardStart=source.indexOf('  function marketPreviewCard(');
const cardEnd=source.indexOf('  function renderMarketSection(',cardStart);
const appContext={lcopy:(_en,sk)=>sk,firstFinite:Number,hubNumberHtml:(value,label)=>[value,label]};
vm.createContext(appContext);
vm.runInContext(source.slice(priceStart,priceEnd)+source.slice(tableStart,tableEnd),appContext);
const stats={market:'most_aces', event_id:'fixture-example', selection_id:'P1',
 player1:{id:'P1'},player2:{id:'P2'},scheduled_at:'2026-12-06T15:00:00Z',
 price_status:'priced_projection',price_contract:'player_superiority',
 odds_source:'blinq_statistical',odds:1.64,statistical_more_aces_odds:1.64};
const unchanged=JSON.stringify(stats);
assert.deepEqual(appContext.projectionOddsHtml(stats),['—','Bez overeného kurzu']);
assert.equal(JSON.stringify(stats),unchanged);
assert.deepEqual(appContext.projectionOddsHtml({...stats,price_status:'projection_only',odds:null}),['—','Bez overeného kurzu']);
const exact={...stats,odds_source:'fortuna_sk',provider_id:4,odds_bookmaker:'Fortuna SK',
 odds_contract_version:'most_aces_fortuna_v1',odds_provider_event_id:'ufo:mtch:test',
 odds_market_name:'Zápas: Viac es',captured_at:'2026-12-06T12:55:00Z',
 issued_at:'2026-12-06T13:00:00Z',odds:1.87};
assert.deepEqual(appContext.projectionOddsHtml(exact),['1.87','Fortuna SK']);
for(const changes of [{captured_at:exact.scheduled_at},{captured_at:'2026-12-06T13:00:01Z'},{selection_id:'other'},
 {odds_market_name:'1. set: Viac es'},{odds_market_name:'Zápas: Počet es'},{odds_bookmaker:'Unknown'}]){
 assert.deepEqual(appContext.projectionOddsHtml({...exact,...changes}),['—','Bez overeného kurzu']);
}
assert.match(source.slice(cardStart,cardEnd),/mostAcesPrice=.*mostAcesOfferPrice\(row\)/);
console.log('Most Aces offer: model-only price hidden, genuine bookmaker source labelled, no model mutation.');
