const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

class Element {
  constructor(name) { this.name = name; this.children = []; this.events = {}; this.isConnected = true; }
  append(...nodes) { this.children.push(...nodes); }
  setAttribute(name, val) { this[name] = val; }
  after(node) { this.card = node; }
  matches(marker) { return this.name === marker; }
  querySelectorAll(marker) { return this.children.flatMap(n => n.matches?.(marker) ? [n] : []); }
  addEventListener(event, cb) { this.events[event] = cb; }
}

const code = fs.readFileSync('web/offer-push-controls.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));
async function exercise(ready) {
  const calls = [];
  const auth = {
    pushConfig: async () => ({offer_notifications_ready: ready, public_key:'YQ'}),
    pushPreferences: async () => ({offers:false, insights:true, match_reminders:true}),
    pushSubscribe: async (sub, options) => { calls.push(['subscribe', sub, options]); },
    pushUnsubscribe: async (endpoint, channel) => { calls.push(['unsubscribe', endpoint, channel]); },
  };
  const sub = {endpoint:'fixture-endpoint',toJSON:()=>({'mock':true})};
  const registration = {pushManager:{getSubscription:async()=>sub}};
  const worker = {getRegistration:async()=>registration, register:async()=>registration, ready:Promise.resolve()};
  const document = { body: new Element('body'), documentElement: {lang:'sk'},
    createElement: name => new Element(name), createTextNode: x=>x };
  const anchor = new Element('[data-match-reminders]');
  document.body.append(anchor);
  const Notification = {permission:'default', requestPermission:async()=>{ calls.push(['permission']); return 'granted'; }};
  const MutationObserver = class { observe(){} };
  vm.runInNewContext(code, {window:{BlinqAuth:auth, PushManager:{}, Notification}, navigator:{serviceWorker:worker},
    document, Element, MutationObserver, Notification, atob, Uint8Array});
  await tick();
  assert.equal(calls.length, 0, 'mounting never asks permission or subscribes');
  if (!ready) {
    assert.equal(anchor.card, undefined);
    return;
  }
  const toggle = anchor.card.children[1].children[0].children[0];
  assert.equal(toggle.checked, false);
  toggle.checked=true;
  await toggle.events.change();
  assert.equal(calls[0][0], 'permission');
  assert.equal(calls[1][0], 'subscribe');
  assert.equal(calls[1][2].channel, 'offers');
  assert.equal(toggle.checked,true);
  toggle.checked=false;
  await toggle.events.change();
  assert.deepEqual(calls[2], ['unsubscribe','fixture-endpoint','offers']);
  assert.equal(toggle.checked,false);
}
(async()=>{ await exercise(false); await exercise(true); console.log('Offer push controls: default hidden, read-only mount, explicit offers-only opt-in/off.'); })()
  .catch(error=>{console.error(error);process.exitCode=1;});
