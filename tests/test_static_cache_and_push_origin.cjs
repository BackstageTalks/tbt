'use strict';
const assert = require('node:assert/strict');
const {execFileSync} = require('node:child_process');
const fs = require('node:fs');
const vm = require('node:vm');

const sw = fs.readFileSync('web/blinq-sw.js', 'utf8');
const config = JSON.parse(fs.readFileSync('web/staticwebapp.config.json', 'utf8'));
const cache = Object.fromEntries(config.routes.map(route => [route.route, route.headers?.['Cache-Control'] || '']));

// Only deploy-stamped public assets can be reused; no private state is cached.
const html = fs.readFileSync('web/index.html', 'utf8');
for (const path of ['/app.js', '/auth.js', '/responsive.js', '/blinq-app.css']) {
  assert.equal(cache[path], 'public, max-age=300, must-revalidate');
  assert.ok(html.includes(path + '?v='), path + ' must have a release URL');
}
for (const path of ['/', '/index.html', '/ui-config.json', '/release.json', '/deployment.json']) {
  assert.match(cache[path], /no-store/, path);
}
// Verify the deployed URLs, independently of which Python module owns the
// stamping helper. A source substring stopped testing this after extraction.
const deployment = JSON.parse(execFileSync('python', ['-c', `
import json, tempfile
from pathlib import Path
from scripts.stamp_web_deployment import stamp
with tempfile.TemporaryDirectory(prefix='blinq-cache-contract-') as directory:
    web = Path(directory)
    for name in ['app.js', 'auth.js', 'responsive.js', 'blinq-app.css', 'extra.css']:
        (web / name).write_text('/* fixture */')
    (web / 'release.json').write_text(json.dumps({'patch': 'fixture', 'visual_revision': 'fixture'}))
    (web / 'index.html').write_text('<title>Fixture</title>'
        '<script src="/app.js?v=1"></script><script src="/auth.js?v=1"></script>'
        '<script src="/responsive.js?v=1"></script>'
        '<link rel="stylesheet" href="/blinq-app.css?v=1">'
        '<link rel="stylesheet" href="/extra.css">')
    marker = stamp(web, 'a' * 40)
    print(json.dumps({'html': (web / 'index.html').read_text(), 'files': sorted(marker['files_sha256'])}))
`], {encoding: 'utf8'}));
for (const asset of ['/app.js', '/auth.js', '/responsive.js', '/blinq-app.css']) {
  assert.ok(deployment.html.includes(asset + '?v=1&deploy=aaaaaaaaaaaa'), asset);
}
assert.ok(deployment.html.includes('/extra.css?deploy=aaaaaaaaaaaa'));
assert.deepEqual(deployment.files, ['app.js', 'auth.js', 'blinq-app.css', 'extra.css', 'responsive.js']);

async function click(url, existingWindow = false) {
  const handlers = {};
  const seen = {closed: 0, focused: 0, navigated: [], opened: []};
  const self = {
    location: {origin: 'https://blinq.example'},
    addEventListener: (name, handler) => { handlers[name] = handler; },
    registration: {showNotification: async () => {}},
  };
  const windowClient = {
    navigate: async target => { seen.navigated.push(target); },
    focus: async () => { seen.focused += 1; },
  };
  const clients = {
    matchAll: async () => existingWindow ? [windowClient] : [],
    openWindow: async target => { seen.opened.push(target); },
  };
  vm.runInNewContext(sw, {self, clients, URL}, {filename: 'blinq-sw.js'});
  assert.equal(typeof handlers.notificationclick, 'function');
  assert.equal(typeof handlers.push, 'function');
  let task;
  handlers.notificationclick({
    notification: {data: {url}, close: () => { seen.closed += 1; }},
    waitUntil: promise => { task = promise; },
  });
  await task;
  assert.equal(seen.closed, 1);
  return seen;
}

(async () => {
  assert.deepEqual((await click('/#results')).opened, ['https://blinq.example/#results']);
  const sameOrigin = await click('https://blinq.example/path?x=1', true);
  assert.deepEqual(sameOrigin.navigated, ['https://blinq.example/path?x=1']);
  assert.equal(sameOrigin.focused, 1);
  for (const bad of [
    'https://evil.example/phishing', '//evil.example/phishing',
    'javascript:alert(1)', 'data:text/html,evil',
    'blob:https://blinq.example/uuid',
    'https://blinq.example@evil.example/path',
    'https://user:password@blinq.example/path',
    'http://blinq.example/insecure', 'http://[invalid',
  ]) {
    assert.deepEqual((await click(bad)).opened, ['https://blinq.example/#predictions'], bad);
  }
  console.log('Same-origin push navigation and safe public asset revalidation: PASS');
})().catch(err => { console.error(err); process.exitCode = 1; });
