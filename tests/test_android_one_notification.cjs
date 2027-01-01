// Android shows several BlinQ notifications as one, so the status bar keeps the iQ icon.
const assert = require('assert'), fs = require('fs'), vm = require('vm'), path = require('path');
const code = fs.readFileSync(path.join(__dirname, '../web/blinq-sw.js'), 'utf8');

function worker(userAgent) {
  const handlers = {}, shown = [];
  const registration = {
    async showNotification(title, options) {
      const old = shown.findIndex(row => row.tag === options.tag);
      if (old >= 0) shown.splice(old, 1);
      const row = {title, ...options, close() { shown.splice(shown.indexOf(row), 1); }};
      shown.push(row);
    },
    async getNotifications() { return [...shown]; },
  };
  const self = {addEventListener: (name, run) => { handlers[name] = run; }, registration,
    navigator: {userAgent}, location: {origin: 'https://blinq.is-cool.dev'}};
  vm.runInNewContext(code, {self, URL, Date, Promise, console, caches: {}, clients: {}, fetch() {}, Response: class {}});
  const push = data => { let done; handlers.push({data: {json: () => data}, waitUntil: p => { done = p; }}); return done; };
  return {push, shown};
}
const match = (n, extra) => ({title: `Match ${n}`, body: `Pick ${n}`, url: '/#tt', type: 'info', tag: `m${n}`, ...extra});

(async () => {
  const phone = worker('Mozilla/5.0 (Linux; Android 16)');
  await phone.push(match(1));
  assert.deepStrictEqual(phone.shown.map(r => [r.title, r.tag]), [['Match 1', 'm1']]);
  await Promise.all([phone.push(match(2)), phone.push(match(3, {url: '/#predictions'}))]);
  assert.strictEqual(phone.shown.length, 1);
  assert.strictEqual(phone.shown[0].title, 'BlinQ');
  assert.strictEqual(phone.shown[0].body, 'Match 3 Pick 3\nMatch 2 Pick 2\nMatch 1 Pick 1');
  assert(phone.shown[0].badge.includes('blinq-badge-192.png'));
  assert.strictEqual(phone.shown[0].data.url, '/#predictions');
  await phone.push(match(2, {body: 'New'}));
  assert.strictEqual(phone.shown[0].body, 'Match 2 New\nMatch 3 Pick 3\nMatch 1 Pick 1', 'the same tag replaces its line');
  phone.shown.length = 0;
  await phone.push(match(4));
  assert.strictEqual(phone.shown[0].title, 'Match 4', 'dismissed notifications do not come back');

  const same = worker('Android');
  await same.push(match(1)); await same.push(match(2));
  assert.strictEqual(same.shown[0].data.url, '/#tt');

  const odds = worker('Android');
  await odds.push(match(1, {title: 'TT'})); await odds.push(match(2, {title: 'TT'}));
  assert.deepStrictEqual([odds.shown[0].title, odds.shown[0].body], ['TT', 'Pick 2\nPick 1']);

  const computer = worker('Mozilla/5.0 (Windows NT 10.0)');
  await computer.push(match(1)); await computer.push(match(2));
  assert.deepStrictEqual(computer.shown.map(r => r.tag), ['m1', 'm2']);
  console.log('ok');
})().catch(error => { console.error(error); process.exit(1); });
