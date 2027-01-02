const assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),test=require('node:test'),vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'..','web','app.js'),'utf8');
const body=source.slice(source.indexOf("  function ttOffer(id='daily'){"),source.indexOf('  // LOCKS informational odds'));
const winners=source.match(/ {2}function ttWinners\(data\)\{.*\}\n/)[0];
function offer(cache,rule,id){const c={ttCache:cache,ttRule:()=>rule};vm.createContext(c);vm.runInContext(body+winners+`;out=ttOffer(${JSON.stringify(id)})`,c);return c.out;}
const row=(n,start)=>({n,start,players:['A'+n,'B'+n]});
const rows=()=>[row('strong','2027-01-02T18:45:00Z'),row('none',''),row('mid','2027-01-02T05:50:00Z'),row('offset','2027-01-02T10:00:00+01:00'),row('same','2027-01-02T05:50:00Z')];
const names=x=>Array.from(x.items,r=>r.n).join();
test('EXTRA and DAILY show the earliest start first',()=>{
  for(const [id,key] of [['daily','items'],['winner','winners']])assert.equal(names(offer({[key]:rows()},'all',id)),'mid,same,offset,strong,none');
});
test('a limited level keeps the same picks and the cache keeps its order',()=>{
  const cache={items:rows(),locked:1},out=offer(cache,3,'daily');
  assert.equal(names(out),'mid,strong,none');assert.equal(out.locked,3);assert.equal(cache.items[0].n,'strong');
});
