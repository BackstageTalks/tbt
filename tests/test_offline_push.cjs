const vm = require('node:vm');
const assert = require('node:assert/strict');
const handlers = {};
let shown, opened, closed;
const self = {
  location: new URL('https://example.org/'),
  addEventListener: (type, cb) => handlers[type] = cb,
  registration: {showNotification: async (title, opts) => { shown = {title, ...opts}; }}
};
const clients = {matchAll: async () => [], openWindow: async url => { opened = url; }};
vm.runInNewContext(require('node:fs').readFileSync('web/blinq-sw.js','utf8'), {self, clients, URL});
(async () => {
  let pending;
  const waitUntil = p => { pending = p; };
  handlers.push({data: {json: () => ({title: 'Test', url: '/#predictions'})}, waitUntil});
  await pending;
  assert.equal(shown.title, 'Test');
  handlers.notificationclick({notification: {...shown, close: () => { closed = true; }}, waitUntil});
  await pending;
  assert.ok(closed);
  assert.equal(opened, 'https://example.org/#predictions');
  for (const [mode, path] of [['navigate','/api/v1/test'], ['cors','/odds'], ['no-cors','/app.js'], ['no-cors','/style.css']]) {
    handlers.fetch({request: {method:'GET', mode, destination:'document', url:self.location.origin+path},
      respondWith: () => assert.fail(path)});
  }
})();
