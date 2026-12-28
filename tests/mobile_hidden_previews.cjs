const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('web/app.js','utf8');
const body = name => {
  const pos = source.indexOf('  function '+name+'(');
  assert(pos >= 0);
  return source.slice(pos, source.indexOf('\n  }', pos)+4);
};
for(const hidden of [true,false]){
  let cards=0, previews=0;
  const grid={closest:s=>hidden&&s==='.runtime-hooks',classList:{remove(){}},
    appendChild(){cards++},style:{setProperty(){}}};
  const count={};
  const ctx={
    rankedPredictions:()=>[{}, {}, {}],dashboardPlanEntitlement:()=>({}),
    accountPlan:()=>'elite',dashboardPreviewLimit:()=>3,dashboardCardsPerPanel:()=>3,
    $:id=>['predictionGrid','resultsPreviewContent'].includes(id)?grid:id==='matchCount'?count:{},
    state:{page:0},publicText:x=>x,window:{BlinqUI:{pager(){}}},
    renderCard:()=>({}),renderDots(){},renderDashboardComposition(){},applyAccessStates(){},
    translatePublicDom(){},availableResultCategories(){previews++;throw Error('preview')},
  };
  vm.runInNewContext(body('renderPredictions')+'\n'+body('renderDashboardResultsPreview'),ctx);
  ctx.renderPredictions();
  assert.equal(count.textContent,3);
  assert.equal(cards,hidden?0:3);
  if(hidden)ctx.renderDashboardResultsPreview();
  else assert.throws(ctx.renderDashboardResultsPreview,/preview/);
  assert.equal(previews,hidden?0:1);
}
