'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const handlers = {}, notifications = [], windows = [];

vm.runInNewContext(fs.readFileSync('web/blinq-sw.js', 'utf8'), {
  URL, Date, Number, String,
  self: {
    location:{origin:'https://blinq.example'},
    registration:{showNotification:(title, opts)=>{notifications.push([title, opts]);return Promise.resolve();}},
    addEventListener:(name, fn)=>{handlers[name]=fn;},
  },
  clients:{matchAll:async()=>[],openWindow:async url=>windows.push(url)},
});

(async ()=>{
  const push = value=>handlers.push({data:{json:()=>value},waitUntil:()=>{}});
  push({title:'No late reminder',type:'match_reminder',expires_at:new Date(Date.now()-1000).toISOString()});
  push({title:'No malformed expiry',type:'match_reminder_test'});
  push({title:'No late ACE notice',type:'ace_added',expires_at:new Date(Date.now()-1000).toISOString()});
  push({title:'No malformed ACE expiry',type:'ace_added'});
  assert.equal(notifications.length,0);
  push({title:'Players · TOP',type:'match_reminder',url:'/?blinq_match=example#predictions',
    expires_at:new Date(Date.now()+30000).toISOString()});
  push({title:'Existing INFO',type:'info'});
  push({title:'Tenis · doplnené ESÁ',type:'ace_added',url:'/#predictions',
    expires_at:new Date(Date.now()+30000).toISOString()});
  assert.equal(notifications.length,3);
  assert.equal(notifications[2][1].renotify,false);
  assert.equal(notifications[0][1].renotify,false);
  let pending;
  handlers.notificationclick({notification:{close(){},data:notifications[0][1].data}, waitUntil:p=>{pending=p;}});
  await pending;
  assert.equal(windows[0],'https://blinq.example/?blinq_match=example#predictions');
})().catch(err=>{process.exitCode=1;console.error(err);});
