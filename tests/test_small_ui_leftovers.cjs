const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const source=fs.readFileSync('web/app.js','utf8');
const body=source.slice(source.indexOf('  function smallUiLeftoversEnabled'),source.indexOf('  window.BlinqShortSystemNotice'));
const route=source.slice(source.indexOf('  function routePresentationMeta(route)'),source.indexOf('\n  }',source.indexOf('  function routePresentationMeta(route)'))+4);
function harness(flag,locale='sk'){
  const state={ui:{presentation_flags:{small_ui_leftovers_v1:flag}}};
  const publicText=x=>x;
  const prior=['eyebrow','original','subtitle'];
  const routeMeta={compare:prior,results:prior};
  return eval(body+route+'\n({shortSystemNotice,routePresentationMeta})');
}
test('default off copy and route byte-identical',()=>{
  for(const flag of [false,undefined,'true',1]){
    const h=harness(flag);
    assert.equal(h.shortSystemNotice('Účet bol uložený.'),'Účet bol uložený.');
    assert.equal(h.routePresentationMeta('compare')[1],'original');
  }
});
test('single short standalone system notice loses full stop only',()=>{
  const h=harness(true);
  for(const s of ['Účet bol uložený','No draws are available today','Wyniki są niedostępne','Výsledky nejsou dostupné'])
    assert.equal(h.shortSystemNotice(s+'.'),s);
});
test('multisentence, URLs, numerical/date metadata and punctuation preserved',()=>{
  const h=harness(true);
  for(const s of ['Nejde to. Skús znova.','https://example.net.','Páči sa ti to?','Uložené!','31.12.2026.','Verzia v7.2.3.','Kurz 1.75.','napr. uložené.','Počkaj…'])
    assert.equal(h.shortSystemNotice(s),s);
});
test('Comparator localized, other routes unchanged',()=>{
  for(const [locale,expected] of Object.entries({sk:'Porovnávač',cz:'Porovnávač',en:'Comparator',de:'Vergleich',pl:'Porównywarka',hu:'Összehasonlító'})){
    const h=harness(true,locale);
    assert.equal(h.routePresentationMeta('compare')[1],expected);
    assert.equal(h.routePresentationMeta('results')[1],'original');
  }
});
