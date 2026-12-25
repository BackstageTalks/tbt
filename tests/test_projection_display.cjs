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

const priceStart=source.indexOf('  function verifiedFortunaAceContract(');
const priceEnd=source.indexOf('  // Locally statistically grounded ACES odds:',priceStart);
const tableStart=source.indexOf('  function stableAceDisplayOdds(');
const tableEnd=source.indexOf('  function dailyHubRow(',tableStart);
const cardStart=source.indexOf('  function marketPreviewCard(');
const cardEnd=source.indexOf('  function renderMarketSection(',cardStart);
const appContext={lcopy:(_en,sk)=>sk,firstFinite:Number,acePlaceholderOdds:()=>false,localAceOuModelBand:()=>null,escapeHtml:String,hubNumberHtml:(value,label,marks)=>[value,label,marks]};
vm.createContext(appContext);
const localWinnerStart=source.indexOf('  function authenticLocalAceProjection(');
const localWinnerEnd=source.indexOf('  function authenticMarketSectionRow(',localWinnerStart);
assert(localWinnerStart>=0&&localWinnerEnd>localWinnerStart);
vm.runInContext(source.slice(localWinnerStart,localWinnerEnd)+source.slice(priceStart,priceEnd)+
 source.slice(tableStart,tableEnd),appContext);
const stats={market:'most_aces', event_id:'fixture-example', selection_id:'P1',
 player1:{id:'P1'},player2:{id:'P2'},scheduled_at:'2026-12-06T15:00:00Z',
 price_status:'priced_projection',price_contract:'player_superiority',
 odds_source:'blinq_statistical',odds:1.64,statistical_more_aces_odds:1.64};
const unchanged=JSON.stringify(stats);
assert.deepEqual(appContext.projectionOddsHtml(stats),['—','Bez overeného kurzu','']);
assert.equal(JSON.stringify(stats),unchanged);
assert.deepEqual(appContext.projectionOddsHtml({...stats,price_status:'projection_only',odds:null}),['—','Bez overeného kurzu','']);
const exact={...stats,odds_source:'fortuna_sk',provider_id:4,odds_bookmaker:'Fortuna SK',
 odds_contract_version:'most_aces_fortuna_v1',odds_provider_event_id:'ufo:mtch:test',
 odds_market_name:'Zápas: Viac es',captured_at:'2026-12-06T12:55:00Z',
 issued_at:'2026-12-06T13:00:00Z',odds:1.87};
assert.deepEqual(appContext.projectionOddsHtml(exact),['1.87','Kurz','f']);
for(const changes of [{captured_at:exact.scheduled_at},{captured_at:'2026-12-06T13:00:01Z'},{selection_id:'other'},
 {odds_market_name:'1. set: Viac es'},{odds_market_name:'Zápas: Počet es'},{odds_bookmaker:'Unknown'}]){
 assert.deepEqual(appContext.projectionOddsHtml({...exact,...changes}),['—','Bez overeného kurzu','']);
}
assert.deepEqual(appContext.projectionOddsHtml({...exact,odds_source:'rapidapi',provider_id:1}),['1.87','Kurz','']);
const local={...stats,projection_model:'ace-count-projection-v4',projection_confidence:.70,
 projection:8,opponent_projection:5,price_basis:'blinq_user_most_aces_confidence_band_v1',
 odds_contract_version:'most_aces_local_statistical_v1'};
assert.deepEqual(appContext.projectionOddsHtml(local),['—','Bez overeného kurzu','']);
const localSignal={...local,price_status:'projection_only',odds:null,odds_source:null,
 ace_winner_source:'issued_aces_signal_only',statistical_more_aces_price_basis:'blinq_user_most_aces_confidence_band_v1'};
assert.deepEqual(appContext.projectionOddsHtml(localSignal),['—','Bez overeného kurzu','']);
assert.deepEqual(appContext.projectionOddsHtml({...localSignal,statistical_more_aces_odds:1.55}),
 ['—','Bez overeného kurzu','']);
const dots=appContext.skMarksHtml(appContext.skMarks({sk_books:['f','n','x'],betting:{odds_source:'pulse_sk',provider_id:5,odds_bookmaker:'Tipsport'}}));
assert.deepEqual(dots.match(/#[0-9a-f]{6}/g),['#ff922b','#459dff','#ffda35']);
assert.match(dots,/aria-label="Dostupné na SK: 3 z 3"/);
assert.doesNotMatch(dots,/Nik|Tipsport|Fortuna/); // names never reach the page
assert.equal(appContext.skMarksHtml(appContext.skMarks({})),'');
assert.deepEqual(appContext.projectionOddsHtml({...local,sk_books:['t']}),['—','Bez overeného kurzu','t']);
assert.match(source.slice(cardStart,cardEnd),/acesPrice=aceOfferPrice\(row\)/);
const total={...exact,market:'aces',price_contract:'player_total_ou',
 odds_contract_version:'ace_df_real_api_v1',market_line:6.5,ou_side:'under',
 odds_market_id:'ufo:mkt:test',odds_source_sha256:'a'.repeat(64),
 odds_over_option_id:'o',odds_under_option_id:'u',odds_scheduled_at:exact.scheduled_at,
 odds_pair:{over:1.9,under:1.87},
 odds_source_url:'https://www.ifortuna.sk/stavkovanie/tenis/atp/test-tour/test-match'};
assert.deepEqual(appContext.projectionOddsHtml(total),['1.87','Kurz','f']);
const {player1,player2,...flatTotal}=total;
const propline={...flatTotal,odds_source:'propline',provider_id:2,odds_bookmaker:'Example Book',odds:2.125};
assert.deepEqual(appContext.projectionOddsHtml(propline),['2.13','Kurz','']);
assert.notEqual(appContext.projectionOddsHtml({...propline,odds_bookmaker:'PrizePicks'})[0],'2.13');
assert.deepEqual(appContext.projectionOddsHtml({...propline,captured_at:propline.scheduled_at}),
 ['—','Bez O/U kurzu',undefined]);
assert.deepEqual(appContext.projectionOddsHtml(flatTotal),['—','Bez O/U kurzu',undefined]);
assert.deepEqual(appContext.projectionOddsHtml({...total,ou_side:'over'}),['—','Bez O/U kurzu',undefined]);
assert.deepEqual(appContext.projectionOddsHtml({...total,captured_at:'2026-12-06T13:00:01Z'}),['—','Bez O/U kurzu',undefined]);
const localTotal={event_id:'synthetic-local-total',market:'aces',selection_id:'P1',player1:{id:'P1'},player2:{id:'P2'},
 scheduled_at:'2026-12-06T15:00:00Z',price_status:'projection_only',price_contract:'player_total_ou',odds:null,
 local_ou_line_basis:'model_projection_min_gt_1_ace_v2',market_line:6.5,ou_side:'over',
 projection_model:'ace-count-projection-v4',projection:8.1,opponent_projection:5.1,projection_confidence:.79};
assert.deepEqual(appContext.projectionOddsHtml(localTotal),[appContext.stableAceDisplayOdds(localTotal).toFixed(2),'BlinQ kurz',undefined]);
assert.deepEqual(appContext.projectionOddsHtml({...localTotal,market_line:5.5}),['—','Bez O/U kurzu',undefined]);
assert.equal(localTotal.odds,null);
console.log('Most Aces offer: unverified price hidden, frozen BlinQ price plain, only exact Fortuna badged; local total visibly labelled, no model mutation.');
