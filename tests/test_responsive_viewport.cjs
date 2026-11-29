'use strict';

// Exercise the shipped responsive adapter with browser-shaped viewport events.
// No DOM/CSS or provider requests are required for the keyboard detection logic.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function harness(width, height, visual = true) {
  const classes = new Set();
  const properties = new Map();
  const viewportEvents = new Map();
  const windowEvents = new Map();
  const frames = new Map();
  let frameId = 0;
  const document = {
    documentElement: {clientWidth: width, clientHeight: height,
      style: {setProperty: (key, value) => properties.set(key, value)}},
    body: {classList: {toggle: (name, enabled) => enabled ? classes.add(name) : classes.delete(name)}},
    getElementById: () => null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {},
  };
  const window = {
    innerWidth: width, innerHeight: height,
    addEventListener: (name, callback) => windowEvents.set(name, callback),
    visualViewport: visual ? {width, height, scale: 1,
      addEventListener: (name, callback) => viewportEvents.set(name, callback)} : undefined,
  };
  const context = vm.createContext({window, document,
    requestAnimationFrame: callback => {frames.set(++frameId, callback); return frameId;},
    cancelAnimationFrame: id => frames.delete(id),
  });
  vm.runInContext(fs.readFileSync(path.join(__dirname, '../web/responsive.js'), 'utf8'), context);
  const flush = () => {for (const [id, callback] of frames) {frames.delete(id); callback();}};
  window.BlinqUI.init();
  flush();
  return {window, classes, properties, resize(value) {
    Object.assign(window.visualViewport, value);
    viewportEvents.get('resize')();
    flush();
  }};
}

const phone = harness(390, 844);
assert.equal(phone.classes.has('blinq-mobile-layout'), true);
assert.equal(phone.classes.has('blinq-mobile-keyboard-open'), false);
phone.resize({width: 195, height: 422, scale: 2});
assert.equal(phone.classes.has('blinq-mobile-keyboard-open'), false,
  'pinch zoom must not hide the bottom navigation as though a keyboard opened');
assert.equal(phone.properties.get('--bq-viewport-height'), '844px');
phone.resize({width: 390, height: 500, scale: 1});
assert.equal(phone.classes.has('blinq-mobile-keyboard-open'), true,
  'an actual keyboard viewport reduction must still be recognized');
assert.equal(phone.properties.get('--bq-viewport-height'), '500px');
phone.resize({width: 195, height: 250, scale: 2});
assert.equal(phone.classes.has('blinq-mobile-keyboard-open'), true,
  'keyboard detection must continue to work while the page is zoomed');
phone.resize({width: 390, height: 844, scale: 1});
assert.equal(phone.classes.has('blinq-mobile-keyboard-open'), false);

const desktop = harness(1440, 900);
desktop.resize({width: 720, height: 450, scale: 2});
assert.equal(desktop.classes.has('blinq-mobile-layout'), false,
  'desktop pinch zoom must not change the CSS layout breakpoint');
assert.equal(desktop.classes.has('blinq-mobile-keyboard-open'), false);
assert.equal(desktop.properties.get('--bq-viewport-height'), '900px');

const legacy = harness(390, 844, false);
assert.equal(legacy.classes.has('blinq-mobile-layout'), true);
assert.equal(legacy.classes.has('blinq-mobile-keyboard-open'), false);
assert.equal(legacy.properties.get('--bq-viewport-height'), '844px');
console.log('Responsive viewport zoom/keyboard regression: PASS');
