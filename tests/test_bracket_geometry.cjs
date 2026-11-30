'use strict';

// Algorithm checks against the real renderer with controlled measurements.
// This is not browser layout, accessibility or visual verification.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function runtime() {
  const source = fs.readFileSync(path.join(__dirname, '../web/bracket.js'), 'utf8');
  const exportLine = 'window.BlinqBracket = { open };';
  assert.ok(source.includes(exportLine), 'The renderer export must be explicitly located');
  const frames = new Map();
  const observers = [];
  let sequence = 0;
  const context = {
    window: {},
    document: {
      documentElement: { lang: 'sk' },
      createElement: () => ({
        style: {}, dataset: {}, attributes: {},
        setAttribute(key, value) { this.attributes[key] = value; },
        classList: { toggle() {} },
      }),
    },
    ResizeObserver: class {
      constructor(callback) { this.callback = callback; observers.push(this); }
      observe() {}
      disconnect() { this.disconnected = true; }
    },
    requestAnimationFrame(callback) { frames.set(++sequence, callback); return sequence; },
    cancelAnimationFrame(id) { frames.delete(id); },
  };
  vm.runInNewContext(source.replace(exportLine,
    'window.BlinqBracket = { connectMatches, roundName };'), context);
  return {
    ...context.window.BlinqBracket, observers, frames,
    flush() {
      const current = [...frames.values()];
      frames.clear();
      current.forEach(callback => callback());
    },
  };
}

function scene(specs) {
  const frame = { top: 77, left: 31 };
  const cards = new Map();
  const links = [];
  const rounds = specs.map((spec, roundIndex) => {
    const round = {
      style: {}, children: [],
      getBoundingClientRect: () => ({ top: frame.top + spec.origin }),
    };
    for (const item of spec.matches) {
      const slot = {
        style: {},
        getBoundingClientRect() {
          return { top: frame.top + spec.origin + (parseFloat(this.style.top) || 0), height: item.height };
        },
      };
      const card = {
        getBoundingClientRect() {
          const left = frame.left + roundIndex * 260;
          return { top: slot.getBoundingClientRect().top + (item.cardOffset ?? 20),
            height: item.cardHeight ?? 70, left, right: left + 220 };
        },
      };
      slot.querySelector = () => card;
      round.children.push(slot);
      cards.set(item.id, { slot, card, parentId: item.parentId, roundIndex });
    }
    return round;
  });
  const board = {
    isConnected: true,
    querySelectorAll: () => rounds,
    append(line) { links.push(line); },
    getBoundingClientRect: () => frame,
  };
  return { board, cards, rounds, links, frame };
}

const center = entry => {
  const box = entry.card.getBoundingClientRect();
  return box.top + box.height / 2;
};
const closeTo = (actual, expected) => assert.ok(Math.abs(actual - expected) < 0.001,
  `Expected ${actual} to equal ${expected}`);

test('parent alignment uses one board coordinate system despite unequal round headings', () => {
  const api = runtime();
  const draw = scene([
    { origin: 80, matches: [{ id: 'a', parentId: 'final', height: 100 }, { id: 'b', parentId: 'final', height: 100 }] },
    { origin: 40, matches: [{ id: 'final', height: 100 }] },
  ]);
  api.connectMatches(draw.board, draw.cards);
  closeTo(center(draw.cards.get('final')), (center(draw.cards.get('a')) + center(draw.cards.get('b'))) / 2);
  for (const link of draw.links) {
    const source = draw.cards.get(link.dataset.from).card.getBoundingClientRect();
    const target = draw.cards.get(link.dataset.to).card.getBoundingClientRect();
    closeTo(parseFloat(link.style.left), source.right - draw.frame.left);
    closeTo(parseFloat(link.style.width), target.left - source.right);
    closeTo(parseFloat(link.style.top), Math.min(source.top + source.height / 2, target.top + target.height / 2) - draw.frame.top);
    closeTo(parseFloat(link.style.height), Math.abs(source.top + source.height / 2 - target.top - target.height / 2));
  }
});

test('unequal cards stay separated and all measured cards fit within each round', () => {
  const api = runtime();
  const draw = scene([
    { origin: 80, matches: [
      { id: 'q1', parentId: 's1', height: 120 }, { id: 'q2', parentId: 's1', height: 140, cardOffset: 30 },
      { id: 'q3', parentId: 's2', height: 100 }, { id: 'q4', parentId: 's2', height: 150, cardHeight: 90 },
    ] },
    { origin: 40, matches: [{ id: 's1', parentId: 'f', height: 140 }, { id: 's2', parentId: 'f', height: 120 }] },
    { origin: 60, matches: [{ id: 'f', height: 140, cardOffset: 25 }] },
  ]);
  api.connectMatches(draw.board, draw.cards);
  for (const round of draw.rounds) {
    let previousBottom = -Infinity;
    for (const slot of round.children) {
      const top = parseFloat(slot.style.top);
      assert.ok(top >= previousBottom + 16, 'Adjacent cards require a visible gap');
      previousBottom = top + slot.getBoundingClientRect().height;
      assert.ok(previousBottom <= parseFloat(round.style.height), 'A card cannot extend past its round');
    }
  }
  for (const [parent, left, right] of [['s1', 'q1', 'q2'], ['s2', 'q3', 'q4'], ['f', 's1', 's2']]) {
    closeTo(center(draw.cards.get(parent)), (center(draw.cards.get(left)) + center(draw.cards.get(right))) / 2);
  }
});

test('only supplied forward parent IDs produce connectors, including non-indexed pairings', () => {
  const api = runtime();
  const draw = scene([
    { origin: 40, matches: [
      { id: 'a', parentId: 'p2', height: 100 }, { id: 'b', parentId: 'p1', height: 100 },
      { id: 'missing', parentId: 'unpublished', height: 100 }, { id: 'self', parentId: 'self', height: 100 },
      { id: 'unknown', height: 100 },
    ] },
    { origin: 40, matches: [{ id: 'p1', parentId: 'a', height: 100 }, { id: 'p2', height: 100 }] },
  ]);
  api.connectMatches(draw.board, draw.cards);
  assert.deepEqual(draw.links.map(link => [link.dataset.from, link.dataset.to]), [['a', 'p2'], ['b', 'p1']]);
});

test('resize recomputes geometry without drift; disconnect cancels queued work', () => {
  const api = runtime();
  const specs = [
    { origin: 80, matches: [{ id: 'a', parentId: 'p', height: 100 }, { id: 'b', parentId: 'p', height: 100 }] },
    { origin: 40, matches: [{ id: 'p', height: 100 }] },
  ];
  const draw = scene(specs);
  const connection = api.connectMatches(draw.board, draw.cards);
  specs[0].origin = 100;
  specs[0].matches[0].height = 160;
  api.observers[0].callback();
  api.flush();
  closeTo(center(draw.cards.get('p')), (center(draw.cards.get('a')) + center(draw.cards.get('b'))) / 2);
  const snapshot = [...draw.cards.values()].map(entry => entry.slot.style.top);
  api.observers[0].callback();
  api.flush();
  assert.deepEqual([...draw.cards.values()].map(entry => entry.slot.style.top), snapshot);
  api.observers[0].callback();
  assert.equal(api.frames.size, 1);
  connection.disconnect();
  assert.equal(api.frames.size, 0);
  assert.equal(api.observers[0].disconnected, true);
  api.observers[0].callback();
  assert.equal(api.frames.size, 0);
});

test('known rounds are translated while unknown or prototype-like labels remain literal', () => {
  const api = runtime();
  assert.equal(api.roundName({ name: 'Semi-finals' }), 'Semifinále');
  assert.equal(api.roundName({ name: 'Quarterfinals' }), 'Štvrťfinále');
  assert.equal(api.roundName({ name: 'Qualification Round 1' }), '1. kolo kvalifikácie');
  assert.equal(api.roundName({ name: 'Qualifying Round 3' }), '3. kolo kvalifikácie');
  assert.equal(api.roundName({ name: 'Qualification Final' }), 'Finále kvalifikácie');
  for (const name of ['constructor', '__proto__', 'toString', '<script>alert(1)</script>', 'Regional qualifying playoff']) {
    assert.equal(api.roundName({ name }), name);
  }
});
