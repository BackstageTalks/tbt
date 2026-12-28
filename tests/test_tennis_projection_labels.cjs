const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const source=fs.readFileSync('web/app.js','utf8');
const body=source.slice(source.indexOf('  function tennisProjectionCardLabels(row){'),source.indexOf('  function projectionOddsHtml(row){'));
function harness(flag){
  const state={ui:{presentation_flags:{tennis_projection_labels_v1:flag}}};
  const lcopy=(en,sk,cz)=>sk;
  const publicText=x=>x;
  const escapeHtml=x=>x.replaceAll('<','&lt;').replaceAll('>','&gt;');
  const localAceOfferDisplayPrice=r=>r.localLine?{}:null;
  const localAceOuModelBand=r=>r.localBand?{}:null;
  const verifiedFrozenMostAcesLocalOdds=r=>r.verifiedLocal?1.59:NaN;
  const authenticAceWinnerProjection=r=>r.ownProjection===true;
  return eval(body+'\ntennisProjectionCardLabels');
}
const frozen=Object.freeze({market:'most_aces',price_contract:'player_superiority',verifiedLocal:true});
test('switch strict, defaults off',()=>{
  for(const flag of [undefined,false,null,'true',1])assert.equal(harness(flag)(frozen),'');
});
test('local most aces reports non-losing draw and explicitly non-bookmaker price',()=>{
  const text=harness(true)(frozen);
  assert.match(text,/Remíza neprehráva/);
  assert.match(text,/Štatistická predikcia, nie kurz stávkovej/);
});
test('three-way draw loses, no local price label',()=>{
  const text=harness(true)({market:'most_aces',price_contract:'player_superiority',odds_contract_version:'most_aces_pulse_3way_v1'});
  assert.match(text,/Remíza prehráva/);
  assert.doesNotMatch(text,/Remíza neprehráva|Štatistická predikcia/);
});
test('only proven local price or model line gets disclaimer',()=>{
  const labels=harness(true);
  for(const field of ['localLine','localBand','ownProjection','verifiedLocal'])
    assert.match(labels({market:'aces',[field]:true}),/Štatistická predikcia/);
  assert.equal(labels({market:'aces',odds:1.55}),'');
  assert.equal(labels({market:'match_winner',odds:1.55}),'');
});
