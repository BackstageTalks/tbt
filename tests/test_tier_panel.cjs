const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/app.js','utf8');
const code = source.slice(source.indexOf('  function tierPanel('),source.indexOf('  async function loadTierResults('));
const settings = {items:[
  {key:'OFFER_PINS',value:'WTA 500',options:['ATP 500','WTA 500']},
  {key:'OFFER_MIN_N',value:100},{key:'OFFER_MIN_ROI',value:0}
],active:['ATP 500'],held:[]};
const row = (tier,lower,roi) => ({tier,market:'value',windows:Object.fromEntries([14,30,90,180].map(k=>
  [k,{lower,roi,n:k===14?99:100,series:[['2026-01-01',2]],coverage:.6}]))});
const state = {adminShadow:{tiers:[row('ATP 500',-.02,.5),row('WTA 500',.01,.1)]}};
const render = () => vm.runInNewContext(code+';tierPanel(settings)',{state,settings,escapeHtml:String});
const button = () => render().match(/data-admin-action="tier-change"[^>]+/)[0];
assert.doesNotMatch(button(),/disabled/);
assert.match(render(),/zvážte odobratie/);
assert.match(render(),/Nízke pokrytie/);
assert.match(render(),/1\. WTA 500/);
state.offerDays=14;
assert.match(button(),/disabled/);
state.offerDays=90;
settings.items[2].value=1;
assert.match(button(),/disabled/);
state.offerMarket='top';
assert.doesNotMatch(render(),/tier-change/);
