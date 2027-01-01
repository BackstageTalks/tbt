'use strict';
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');
const web = path.resolve(__dirname, '../web');
const app = fs.readFileSync(path.join(web, 'app.js'), 'utf8');
const bracket = fs.readFileSync(path.join(web, 'bracket.js'), 'utf8');
const offer = fs.readFileSync(path.join(web, 'locales/offer-ux.js'), 'utf8');
function fn(source, name) {
  const start = source.indexOf('  function ' + name + '(');
  assert.ok(start >= 0, name);
  const end = source.indexOf('\n  }', start);
  assert.ok(end > start, name);
  return source.slice(start, end + 4);
}
const copySource = app.match(/  const lcopy=[^\n]+/)[0];
const uxSource = app.match(/  const offerUx=[^\n]+/)[0];
const escapeHtml = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const published = [{rank:1, outcome:'win', price:1.75, players:['A','B'], side:0, card:'daily', league:'elite', probability:.8, score:[3,1]}, {rank:2,outcome:'pending', price:1.65}];
function sandbox(locale, items=[]) {
  const s = {
    locale, window:{}, escapeHtml, publicText:x=>x, metricCards:x=>JSON.stringify(x), pct:x=>String(100*x)+'%',
    state:{feed:{},resultsFilters:{window:'today',category:'all'}}, isAdminAccount:()=>true,
    localResultMetrics:()=>({wins:1,losses:0,voids:0,hit:1,avgOdds:1.75,oddsSample:1,roi:.75,profit:.75,unitSample:1,sample:1}),
    filteredResults:()=>[], selectedResultsMembership:f=>f.membership||'', resultsMembershipRulesMissing:()=>false,
    settledPublishedEntries:()=>[{},{},{}], memberTiers:{elite:'Gold'},
    bratislavaBettingDayKey:()=> '2025-12-01',statsHaveExcludedMarkets:()=>false,
    availableResultCategories:()=>['all'],orderedResultCategories:()=>['all'],
    todayPublishedPickCount:()=>2,resultNoOddsLabel:()=> 'No odds',
    loadTT:()=>{},loadHB:()=>{},ttResultsAllowed:()=>true,hbResultsAllowed:()=>true,
    ttResultsCache:{hours:24},hbResultsCache:{hours:24,cards:{daily:items}},ttPending:false,hbPending:false,
    ttFilters:{window:'today',category:'daily'},hbFilters:{window:'today',category:'daily'},
    resultsPeriodOptions:()=>({options:[['today','Today']]}),
    resultsMembershipOptions:()=>[],ttVisibleCards:()=>['daily'],hbVisibleCards:()=>['daily'],
    ttPeriod:()=>items,hbPeriod:()=>items,ttRule:()=> 'all',hbRule:()=> 'all',
    ttOutcome:p=>({kind:p.outcome,profit:p.outcome==='win'?.75:null}),
    hbOutcome:p=>({kind:p.outcome,profit:p.outcome==='win'?.75:null}),
    ttCardLabel:x=>x,hbCardLabel:x=>x,hbLeagueName:x=>x,HB_LEAGUES:new Map(),
    ttResultsPage:0,hbResultsPage:0,topResultsPager:()=> '',
    sideAvatarHtml:()=> '',ttPlayer:(p,i)=>p.players[i],ttLeagueVisual:()=> '',ttLeagueKey:()=>'tt-elite-series',TT_LEAGUE_LOGOS:new Map(['tt-elite-series','czech-liga-pro','tt-cup'].map(id=>[id,{name:id}])),
    ttPrice:p=>String(p.price),ttDots:()=>'',fmtResultDate:()=>'',fmtTime:()=> '',
    hbTeamBadge:()=>'',hbLeagueVisual:()=>'',hbPick:p=>p.players[p.side],hbPrice:p=>String(p.price),hbDots:()=> '',
  };
  vm.createContext(s);
  vm.runInContext(offer,s);
  const names=['tennisReceiptUiEnabled','tennisOfferScope','dailyHubPredictionCountLabel','resultsSample','emptyResultsExplanation','resultsSummary','sportOfferOptions','addedBadgeText','sportResultsRows','sportResultsLabel','ttSummary','hbSummary','renderTTResults','renderHBResults','ttResultsRow','hbResultsRow'];
  vm.runInContext(copySource+'\n'+uxSource+'\n'+names.map(x=>fn(app,x)).join('\n')+'\nthis.calls={'+names.join(',')+'};',s);
  return s;
}
const expected={
 sk:{settled:'vyhodnotené predikcie',partial:'vyhodnotené z 2 vydaných predikcií',roi:'1u na každú vyhodnotenú predikciu',today:'Pre vybrané filtre dnes nie sú vyhodnotené predikcie (06:00–06:00)',published:'Vyhodnotené / vydané dnes · 2 predikcie',tt:'V tomto období nie sú vyhodnotené TT predikcie.',member:'Žiadna nepatrí do členstva Gold.'},
 cz:{settled:'vyhodnocené predikce',partial:'vyhodnocené z 2 vydaných predikcí',roi:'1u na každou vyhodnocenou predikci',today:'Pro vybrané filtry dnes nejsou vyhodnocené predikce (06:00–06:00)',published:'dnešních publikovaných predikcí',tt:'V tomto období nejsou vyhodnocené TT predikce.',member:'Žádná nepatří do členství Gold.'},
 en:{settled:'settled predictions',partial:'settled from 2 published predictions',roi:'1u per settled prediction',today:'No settled predictions match these filters today (06:00–06:00)',published:'published predictions in the current betting day',tt:'No settled TT predictions in this period.',member:'none is assigned to Gold'},
};
for (const [locale,e] of Object.entries(expected)) {
  test(locale+': tennis summary, published sample and empty states',()=>{
    const s=sandbox(locale),c=s.calls;
    assert.equal(c.resultsSample(1,1,2)[1],'1/2'); assert.equal(c.resultsSample(1,1,2)[2],e.partial);
    assert.equal(c.resultsSample(2,2,2)[1],'2'); assert.equal(c.resultsSample(2,2,2)[2],e.settled);
    const metrics=JSON.parse(c.resultsSummary());
    assert.deepEqual(metrics.map(x=>x[1]),['1-0-0','100%','1.75','75%','+0.75u','1/2']);
    assert.ok(metrics[3][2].startsWith(e.roi)); assert.ok(metrics[5][2].includes(e.published));
    assert.equal(c.emptyResultsExplanation([], 'all',{window:'today'}),e.today);
    assert.ok(c.emptyResultsExplanation([], 'all',{window:'30',membership:'elite'}).includes(e.member));
  });
  test(locale+': TT and HB zero & nonempty results',()=>{
    const empty=sandbox(locale),full=sandbox(locale,published);
    for(const f of ['renderTTResults','renderHBResults']){
      const zero=empty.calls[f](),nonzero=full.calls[f]();
      assert.ok(zero.includes(e.settled)); const roi=f==='renderTTResults'?{sk:'1u na každú vyhodnotenú EXTRA predikciu',cz:'1u na každou vyhodnocenou EXTRA predikci',en:'1u per settled EXTRA prediction'}[locale]:e.roi;
      assert.ok(zero.includes(roi)); assert.ok(nonzero.includes(roi));
      if(f==='renderTTResults')assert.ok(zero.includes(e.tt));
      assert.ok(nonzero.includes(e.partial));assert.ok(nonzero.includes('1/2'));
      assert.ok(nonzero.includes('+0.75u')); assert.ok(nonzero.includes('PRED.'));
      assert.ok(!nonzero.includes('>TIP<'));
    }
  });
}
test('offer UX: DE, PL and HU still use their existing localized Results notice',()=>{
  const s=sandbox('en');
  for(const [lang,value] of [
    ['de','Für diese Filter gibt es heute keine ausgewerteten Tipps (06:00–06:00)'],
    ['pl','Dziś brak rozliczonych typów dla tych filtrów (06:00–06:00)'],
    ['hu','Ma nincsenek kiértékelt tippek ezekhez a szűrőkhöz (06:00–06:00)'],
  ]) assert.equal(s.window.BlinqOfferUx(lang,'todayResultsEmpty','fallback'),value);
});
test('bracket summaries and published detail retain financial gating and localize text/title/ARIA',()=>{
  const copy = bracket.match(/  const copy = [\s\S]*?;\n/)[0];
  const element=(tag,text='',cls='')=>({tag,text,cls,children:[],attrs:{},classList:{add(){}},append(...x){this.children.push(...x)},setAttribute(k,v){this.attrs[k]=v}});
  for(const [lang,words] of [['sk',['Predikcie s kurzom','Správne – nesprávne predikcie','Vydané predikcie']],['cs',['Predikce s kurzem','Správné – nesprávné predikce','Vydané predikce']],['en',['Predictions with odds','Correct – incorrect predictions','Published predictions']]]){
    const s={document:{documentElement:{lang}},activeView:{financialsAllowed:true},element};
    vm.createContext(s);
    vm.runInContext(copy+['percent','validPredictionSummary','yieldText','predictionSummary','appendPublishedDetail'].map(x=>fn(bracket,x)).join('\n')+'\nthis.calls={predictionSummary,appendPublishedDetail};',s);
    const summary={correct:1,incorrect:0,evaluated:1,recorded:1,pending:0,excluded:0,without_prediction:0,rate:1,yield_sample:1,yield_units:.75};
    const panel=s.calls.predictionSummary(summary);
    assert.ok(panel.attrs['aria-label']);
    const shown=JSON.stringify(panel);
    assert.ok(shown.includes(words[0]));assert.ok(shown.includes(words[1]));
    s.activeView.financialsAllowed=false;
    assert.ok(!JSON.stringify(s.calls.predictionSummary(summary)).includes(words[0]));
    const detail=element('dialog');s.calls.appendPublishedDetail(detail,{event_id:'m'},[{event_id:'m',market:'match_winner',selection:'A'}],null,true);
    assert.ok(JSON.stringify(detail).includes(words[2]));
  }
});


test('new English source keys preserve legacy DE/PL/HU dictionary translations',()=>{
  const aliases={
    '1u per settled pick with an accepted quote':'1u per settled prediction with an accepted quote',
    'Published picks':'Published predictions',
    'Saved prediction records conflict. This pick is excluded from accuracy.':'Saved prediction records conflict. This prediction is excluded from accuracy.',
  };
  for(const lang of ['de','pl','hu']){
    const dictionary=JSON.parse(fs.readFileSync(path.join(web,'locales',lang+'.json'),'utf8'));
    for(const [oldKey,newKey] of Object.entries(aliases)){
      assert.ok(dictionary[oldKey]); assert.equal(dictionary[newKey],dictionary[oldKey]);
    }
  }
});
