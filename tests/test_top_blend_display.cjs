const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../web/app.js'),'utf8');
const start=source.indexOf('  function marketProbability('),end=source.indexOf('  function surfaceSampleLabel(',start);
assert(start>=0&&end>start);
const context={};vm.createContext(context);vm.runInContext(source.slice(start,end),context);
const shown=context.marketProbability,row={blinq_probability:.69,blend_probability:.62};
assert.equal(shown({...row,selection_tier:'ranked_core'}),.62);          // TOP
assert.equal(shown(row),.69);                                           // LOCKS carry a blend but no TOP marker
assert.equal(shown({...row,selection_tier:'low_odds_fill'}),.69);
for(const bad of [undefined,null,'',0,1,1.2,-.1,'x'])                   // blend switched off or invalid
  assert.equal(shown({...row,blend_probability:bad,selection_tier:'ranked_core'}),.69);
assert.equal(shown({market:'most_aces',projection_confidence:.7,selection_tier:'ranked_core',blend_probability:.6}),.7);
console.log('TOP shows the blend; every other section keeps the model percentage.');
