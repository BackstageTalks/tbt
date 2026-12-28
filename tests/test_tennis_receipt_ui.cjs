const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const src=fs.readFileSync('web/app.js','utf8');
const body=src.slice(src.indexOf('  function tennisReceiptUiEnabled'),src.indexOf('  function resultsMobileScopeLabel'));
function harness(flag){
  const state={ui:{presentation_flags:{tennis_receipt_ui_v1:flag}}};
  const lcopy=(en,sk,cz)=>sk;
  const escapeHtml=x=>x.replaceAll('<','&lt;').replaceAll('>','&gt;');
  const fmtTime=()=> '10:15';
  return eval(body+'\n({tennisOfferScope,tennisOfferIncludes,tennisAddedNotice,tennisStrictReceipt,tennisMovementNotice,tennisReceiptSummary,tennisReceiptDetail})');
}
const p={added:true,issued_at:'2027-01-03T09:15:00Z',odds:2.1,tennis_receipt:{strict_true_clv:true,clv_pct:5,closing_odds:2,movement_at:'2027-01-03T12:15:00Z',movement_pp:3}};
test('disabled strict false: no labels or scope changes',()=>{
  for(const flag of [null,false,undefined,1,'true']){
    const h=harness(flag);
    assert.equal(h.tennisOfferScope({offer:'added'}),'all');
    assert.equal(h.tennisAddedNotice(p),'');
    assert.equal(h.tennisMovementNotice(p),'');
    assert.equal(h.tennisReceiptDetail(p),'');
  }
});
test('unknown legacy only in all, explicit added true only',()=>{
  const h=harness(true);
  for(const scope of ['added','morning']){
    assert.equal(h.tennisOfferIncludes({},scope),false);
    assert.equal(h.tennisOfferIncludes({added:'true'},scope),false);
  }
  assert.equal(h.tennisOfferIncludes({added:false},'morning'),true);
  assert.equal(h.tennisOfferIncludes(p,'added'),true);
  assert.equal(h.tennisOfferIncludes({},'all'),true);
  assert.match(h.tennisAddedNotice(p),/Doplnené · 10:15/);
});
test('strict actual quote only and CLV math must agree',()=>{
  const h=harness(true);
  assert.match(h.tennisReceiptDetail(p),/2.00 · CLV \+5.00%/);
  for (const bad of [{strict_true_clv:false},{clv_pct:12},{closing_odds:0},{closing_odds:'2'}])
    assert.equal(h.tennisReceiptDetail({...p,tennis_receipt:{...p.tennis_receipt,...bad}}),'');
});
test('movement is signed and threshold at two points',()=>{
  const h=harness(true);
  assert.match(h.tennisMovementNotice(p),/correct.*\+3.0/);
  assert.match(h.tennisMovementNotice({...p,tennis_receipt:{...p.tennis_receipt,movement_pp:-2}}),/wrong.*-2.0/);
  assert.equal(h.tennisMovementNotice({...p,tennis_receipt:{...p.tennis_receipt,movement_pp:1.999}}),'');
});
test('minimum 30 strict samples; no proxy or null averages',()=>{
  const h=harness(true);
  const items=Array.from({length:29},()=>({publication:p}));
  assert.deepEqual(h.tennisReceiptSummary(items),{sample:29,mean:null});
  assert.deepEqual(h.tennisReceiptSummary([...items,{publication:{...p,tennis_receipt:{...p.tennis_receipt,strict_true_clv:false}}}]),{sample:29,mean:null});
  assert.deepEqual(h.tennisReceiptSummary([...items,{publication:p}]),{sample:30,mean:5});
});
