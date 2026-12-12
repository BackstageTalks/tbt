const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../web/app.js'), 'utf8');
const env = {
  state:{ui:{assets:{admin_avatar_plan:'goat', account_avatars:{elite:{default:'/assets/obsolete.webp'}}}}},
  document:{createElement:()=>({addEventListener(type, cb){this[type]=cb;}})}
};
const section=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
vm.runInNewContext([
  ...['initials','safeUiAsset','avatarAssetSrc'].map(name=>source.split('\n').find(line=>line.includes('const '+name+' ='))),
  section('const memberTiers=', 'const playerMetaLabel'),
  section('function publicPlanLabel(', 'function dashboardSectionKeyForSidebarElement')
].join('\n'),env);
const host={classList:{add(){},remove(){}},appendChild(img){this.img=img;img.parentNode=this;}};
const plans={rookie:'Bronze',pro:'Silver',elite:'Gold',legend:'Platinum',goat:'Diamond'};
for(const plan of [...Object.keys(plans),'rookie']){
  for(const avatar_variant of ['m','w','','bad']){
    env.setAccountAvatar(host,{plan,avatar_variant,status:'active',name:'Alex Test'});
    assert.equal(host.img.src.split('?')[0],'/assets/'+plans[plan].toLowerCase()+'.webp');
    assert.equal(env.publicPlanLabel(plan,'stale'),plans[plan]);
  }
}
host.img.error();
assert.equal(host.textContent,'AT');
assert.match(env.accountAvatarUrl({role:'admin'}),/diamond\.webp/);
assert.match(env.accountAvatarUrl({status:'trial',plan:'elite'}),/bronze\.webp/);
for(const account of [null,{plan:'goat',status:'expired'},{plan:'constructor',status:'active'}]){
  assert.equal(env.accountAvatarUrl(account),'');
}
console.log('Member tiers and avatar fallbacks passed');
