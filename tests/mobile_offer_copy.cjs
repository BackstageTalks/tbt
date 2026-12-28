const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/app.js','utf8');
const ctx={locale:'sk'};
for(const name of ['offerRoundLabel','surfaceShortName','dailyHubPredictionCountLabel']){
  const pos = source.indexOf('  function '+name+'(');
  assert(pos >= 0,name);
  vm.runInNewContext(source.slice(pos,source.indexOf('\n  }',pos)+4),ctx);
}
for(const [raw,want] of Object.entries({hard:'Tvrdý povrch',indoor_hard:'Halový tvrdý povrch',grass:'Tráva',clay:'Antuka',indoor_clay:'Halová antuka'})){
  assert.equal(ctx.surfaceShortName(raw),want);
}
for(const [raw,want] of Object.entries({Qualification:'Kvalifikácia',Q1:'1. kolo kvalifikácie','Qualifying round 2':'2. kolo kvalifikácie','Final Qualification':'Finále kvalifikácie',QF:'QF'})){
  assert.equal(ctx.offerRoundLabel(raw),want);
}
assert.deepEqual([1,2,4,5,21].map(ctx.dailyHubPredictionCountLabel),['1 predikcia','2 predikcie','4 predikcie','5 predikcií','21 predikcií']);
assert(source.includes("compare:['POROVNÁVAČ','Porovnávač'"));
ctx.locale='en';
assert.equal(ctx.offerRoundLabel('Qualification'),'Qualification');
assert.equal(ctx.surfaceShortName('clay'),'Clay');
