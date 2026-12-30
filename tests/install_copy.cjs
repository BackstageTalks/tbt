const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
function copy(path) {
  const script = fs.readFileSync(path, 'utf8');
  const start = script.indexOf('const texts =');
  const end = script.indexOf('const locale', start);
  return vm.runInNewContext(script.slice(start,end)+'; texts');
}
const current = copy('web/blinq-install.js');
const original = process.argv[2] && copy(process.argv[2]);
assert.deepEqual(Object.keys(current), ['sk','cz','en','de','pl','hu']);
for (const [lang, text] of Object.entries(current)) {
  assert(!('androidNote' in text));
  assert.match(text.iosNote, /16\.4/);
  assert.match(text.ios.join(' '), /Safari/);
  for (const kind of ['android','ios','pc']) {
    assert.equal(text[kind].length, kind==='pc'?2:3);
    for (const step of text[kind]) assert(!/Chrome|Edge|\.\s*$/i.test(step),step);
    if (original && kind !== 'pc')
      assert.deepEqual([...text[kind]], [...original[lang][kind]].map(s=>s.replace(/\.$/,'')));
  }
  if (original) {
    assert.equal(text.iosNote, original[lang].iosNote);
    assert.match(original[lang].androidNote, /Chrome/);
    assert.match(original[lang].pc.join(' '), /Chrome/);
  }
}
