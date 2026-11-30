'use strict';

// Pure presentation contracts against the real bracket helpers. These checks
// do not substitute for Chromium layout, focus or screenshot verification.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function runtime(lang = 'sk') {
  const source = fs.readFileSync(path.join(__dirname, '../web/bracket.js'), 'utf8');
  const exportLine = 'window.BlinqBracket = { open };';
  assert.equal(source.split(exportLine).length, 2, 'Locate the single existing renderer export');
  const context = { window: {}, document: { documentElement: { lang } } };
  vm.runInNewContext(source.replace(exportLine,
    'window.BlinqBracket = { frozenPrediction, validPredictionSummary, predictionState, predictionReason, percent, analysisContext };'), context);
  return context.window.BlinqBracket;
}

function fixture(overrides = {}) {
  return {
    id: 'draw-qf1', event_id: '101', winner_id: 'a', pending_slot: false,
    players: [{ id: 'a', name: 'Adam Novák', score: '6 6' },
              { id: 'b', name: 'Oliver Urban', score: '3 4' }],
    prediction: {
      event_id: '101', player_ids: ['a', 'b'], predicted_winner_id: 'a',
      probability: .724, frozen_at: '2026-11-27T08:05:00+00:00',
      first_persisted_at: '2026-11-27T08:06:00+00:00',
      generated_at: '2026-11-27T08:00:00+00:00', model_version: 'demo-7.2.1',
      source: 'offer', outcome: 'correct', ...overrides,
    },
  };
}

const summary = () => ({
  correct: 3, incorrect: 1, evaluated: 4, pending: 1, excluded: 1,
  recorded: 6, without_prediction: 1, rate: .75,
  first_frozen_at: '2026-11-27T08:05:00+00:00',
  last_frozen_at: '2026-11-29T08:05:00+00:00',
});

test('current analysis uses exact event evidence before inherited tournament format without inventing a prediction', () => {
  const api = runtime();
  const match = fixture();
  delete match.prediction;
  match.current_analysis_context = {
    event_id: '101', edition_id: '12:34', player_ids: ['b', 'a'],
    tour: 'atp', surface: 'clay', best_of: 3, source: 'normalized_provider_event',
  };
  const before = JSON.stringify(match);
  const context = api.analysisContext(match, {tour: 'atp', surface: 'clay', bestOf: 5}, '12:34');
  assert.deepEqual({...context}, {tour: 'atp', surface: 'clay', bestOf: 3});
  assert.equal(JSON.stringify(match), before);
  assert.equal(api.frozenPrediction(match), null);
});

test('current context rejects another event, edition, participant pair, or unsupported format', () => {
  const api = runtime();
  const valid = {event_id: '101', edition_id: '12:34', player_ids: ['a', 'b'], tour: 'atp', surface: 'clay', best_of: 3};
  for (const patch of [
    {event_id: '102'}, {event_id: ''}, {edition_id: '12:35'}, {player_ids: ['a', 'c']},
    {player_ids: ['a', 'a']}, {player_ids: ['a']}, {tour: 'doubles'},
    {surface: 'unknown'}, {best_of: '3'}, {tour: 'wta', best_of: 5},
  ]) {
    const match = fixture();
    delete match.prediction;
    match.current_analysis_context = {...valid, ...patch};
    assert.deepEqual({...api.analysisContext(match, {}, '12:34')}, {tour: '', surface: '', bestOf: null});
  }
});

test('saved forecast context automatically restores known inputs for the same event and edition', () => {
  const api = runtime();
  const match = fixture({edition_id: '12:34', forecast_context: {tour: 'atp', surface: 'hard', best_of: 3}});
  const before = JSON.stringify(match);
  const context = api.analysisContext(match, {tour: 'atp'}, '12:34');
  assert.deepEqual({...context}, {tour: 'atp', surface: 'hard', bestOf: 3});
  assert.equal(JSON.stringify(match), before);
  assert.equal(api.frozenPrediction(match).outcome, 'correct');
  assert.equal(api.frozenPrediction(match).probability, .724);
});

test('a saved forecast never overrides complete current context or contradictory partial facts', () => {
  const api = runtime();
  const match = fixture({edition_id: '12:34', forecast_context: {tour: 'atp', surface: 'hard', best_of: 3}});
  const explicit = {tour: 'atp', surface: 'clay', bestOf: 3};
  assert.deepEqual({...api.analysisContext(match, explicit, '12:34')}, explicit);
  assert.deepEqual({...api.analysisContext(match, {surface: 'clay'}, '12:34')}, {tour: '', surface: 'clay', bestOf: null});
  assert.deepEqual({...api.analysisContext(match, {}, '12:35')}, {tour: '', surface: '', bestOf: null});
  match.prediction.player_ids = ['a', 'c'];
  assert.deepEqual({...api.analysisContext(match, {}, '12:34')}, {tour: '', surface: '', bestOf: null});
});

test('incomplete contexts from different sources are not combined into an automatic model request', () => {
  const api = runtime();
  const match = fixture({edition_id: '12:34', forecast_context: {surface: 'hard', best_of: 3}});
  match.current_analysis_context = {event_id: '101', edition_id: '12:34', player_ids: ['a', 'b'], tour: 'atp'};
  assert.deepEqual({...api.analysisContext(match, {}, '12:34')}, {tour: '', surface: '', bestOf: null});
});

test('a saved pick retains its original player, probability and provenance without mutation', () => {
  const api = runtime();
  const match = fixture();
  const before = JSON.stringify(match);
  const record = api.frozenPrediction(match);
  assert.equal(record.player, match.players[0]);
  assert.equal(record.probability, .724);
  assert.equal(record.model_version, 'demo-7.2.1');
  assert.equal(record.frozen_at, '2026-11-27T08:05:00+00:00');
  assert.equal(record.first_persisted_at, '2026-11-27T08:06:00+00:00');
  assert.notEqual(record.first_persisted_at, record.frozen_at);
  assert.equal(JSON.stringify(match), before);
  // A correct fixture's result is not enough to invent a historical pick.
  delete match.prediction;
  assert.equal(api.frozenPrediction(match), null);
});

test('a pending saved pick without persistence evidence never invents a receipt from its frozen time', () => {
  const api = runtime();
  const match = fixture({ outcome: 'pending', outcome_reason: 'awaiting_persistence_evidence' });
  delete match.prediction.first_persisted_at;
  const before = JSON.stringify(match);
  const record = api.frozenPrediction(match);
  assert.equal(record.player, match.players[0]);
  assert.equal(record.probability, .724);
  assert.equal(record.frozen_at, '2026-11-27T08:05:00+00:00');
  assert.equal(Object.hasOwn(record, 'first_persisted_at'), false);
  assert.equal(api.predictionState(record), 'Čaká na overenie');
  assert.match(api.predictionReason(record), /overený čas prvého uloženia/);
  assert.equal(JSON.stringify(match), before);
});

test('finite numeric probabilities include the boundaries, but reject coercible and non-finite values', () => {
  const api = runtime();
  for (const probability of [0, .5, 1]) {
    assert.equal(api.frozenPrediction(fixture({ probability })).probability, probability);
  }
  for (const probability of [NaN, Infinity, -Infinity, -.001, 1.001, true, false, '0.7', '', null, undefined]) {
    assert.equal(api.frozenPrediction(fixture({ probability })), null, `Reject probability ${String(probability)}`);
  }
});

test('pick identity is exact for event and player pair, independent of pair order', () => {
  const api = runtime();
  assert.ok(api.frozenPrediction(fixture({ player_ids: ['b', 'a'] })));
  assert.ok(api.frozenPrediction(fixture({ event_id: 101 })));
  for (const override of [
    { event_id: '102' }, { event_id: null }, { event_id: undefined },
    { player_ids: ['a', 'c'] }, { player_ids: ['a', 'a'] },
    { player_ids: ['a', 'b', 'c'] }, { player_ids: ['a'] },
    { player_ids: null }, { player_ids: 'a,b' },
    { predicted_winner_id: 'c' }, { predicted_winner_id: null },
  ]) assert.equal(api.frozenPrediction(fixture(override)), null, JSON.stringify(override));
});

test('placeholders, absent identities and unnamed predicted players never display a pick', () => {
  const api = runtime();
  for (const mutate of [
    match => { match.pending_slot = true; },
    match => { match.players = []; },
    match => { match.players = [match.players[0]]; },
    match => { match.players[1].id = 'a'; },
    match => { match.players[0].id = ''; },
    match => { match.players[0].name = ''; },
  ]) {
    const match = fixture();
    mutate(match);
    assert.equal(api.frozenPrediction(match), null);
  }
});

test('malformed timestamps, versions and outcomes are hidden instead of presented as saved evidence', () => {
  const api = runtime();
  for (const override of [
    { frozen_at: '' }, { frozen_at: null }, { frozen_at: 'not a timestamp' },
    { frozen_at: 1 }, { frozen_at: 1795785900000 },
    { model_version: '' }, { model_version: '   ' }, { model_version: null },
    { model_version: true }, { model_version: 7.2 }, { model_version: {} },
    { outcome: '' }, { outcome: 'won' }, { outcome: true }, { outcome: null },
  ]) assert.equal(api.frozenPrediction(fixture(override)), null, JSON.stringify(override));
  for (const outcome of ['pending', 'correct', 'incorrect', 'excluded']) {
    assert.equal(api.frozenPrediction(fixture({ outcome })).outcome, outcome);
  }
});

test('three successes out of four evaluated picks means 75%, independently of pending and excluded counts', () => {
  const api = runtime();
  assert.equal(api.validPredictionSummary(summary()), true);
  assert.equal(api.percent(.75).replace(/\s/g, ' '), '75,0 %');
  assert.equal(api.validPredictionSummary({ ...summary(), rate: 3 / 6 }), false);
  assert.equal(api.validPredictionSummary({ ...summary(), rate: 3 / 7 }), false);
});

test('no evaluated sample uses null accuracy; a genuine zero success rate remains numeric zero', () => {
  const api = runtime();
  const empty = { correct: 0, incorrect: 0, evaluated: 0, pending: 0,
    excluded: 0, recorded: 0, without_prediction: 2, rate: null };
  assert.equal(api.validPredictionSummary(empty), true);
  assert.equal(api.validPredictionSummary({ ...empty, rate: 0 }), false);
  const losses = { ...empty, incorrect: 2, evaluated: 2, recorded: 2, rate: 0 };
  assert.equal(api.validPredictionSummary(losses), true);
  assert.equal(api.validPredictionSummary({ ...losses, rate: null }), false);
});

test('inconsistent counts and invalid numeric summary fields fail closed', () => {
  const api = runtime();
  for (const override of [
    { evaluated: 5 }, { recorded: 7 }, { correct: 4 },
    { pending: -1 }, { excluded: '1' }, { without_prediction: true },
    { without_prediction: 1.5 }, { without_prediction: NaN },
    { without_prediction: Infinity }, { without_prediction: Number.MAX_SAFE_INTEGER + 1 },
    { rate: '0.75' }, { rate: true }, { rate: NaN }, { rate: Infinity },
    { rate: -.1 }, { rate: 1.1 },
  ]) assert.equal(api.validPredictionSummary({ ...summary(), ...override }), false, JSON.stringify(override));
  for (const value of [null, undefined, {}, Object.create({}), true, '75%']) {
    assert.equal(api.validPredictionSummary(value), false);
  }
});

test('pending result, start verification and persistence verification have distinct explanations', () => {
  const api = runtime();
  assert.equal(api.predictionState({ outcome: 'pending', outcome_reason: 'awaiting_result' }), 'Čaká na výsledok');
  for (const outcome_reason of ['awaiting_start_evidence', 'invalid_start_evidence', 'awaiting_persistence_evidence']) {
    const record = { outcome: 'pending', outcome_reason };
    assert.equal(api.predictionState(record), 'Čaká na overenie');
    assert.notEqual(api.predictionReason(record), 'Čaká na výsledok');
  }
  assert.match(api.predictionReason({ outcome: 'pending', outcome_reason: 'awaiting_start_evidence' }), /chýba potvrdenie/);
  const persistence = { outcome: 'pending', outcome_reason: 'awaiting_persistence_evidence' };
  assert.match(api.predictionReason(persistence), /overený čas prvého uloženia/);
  assert.notEqual(api.predictionReason(persistence),
    api.predictionReason({ outcome: 'pending', outcome_reason: 'awaiting_start_evidence' }));
});

test('excluded outcomes explain retirement, late freezing and late publication without claiming a win or loss', () => {
  const api = runtime();
  for (const outcome_reason of ['retired', 'late_freeze', 'late_publication']) {
    assert.equal(api.predictionState({ outcome: 'excluded', outcome_reason }), 'Nezapočítané');
  }
  assert.match(api.predictionReason({ outcome: 'excluded', outcome_reason: 'retired' }), /skrečom/);
  assert.match(api.predictionReason({ outcome: 'excluded', outcome_reason: 'late_freeze' }), /nebola uložená pred začiatkom/);
  assert.match(api.predictionReason({ outcome: 'excluded', outcome_reason: 'late_publication' }), /trvalo uložená až po začiatku/);
  assert.notEqual(api.predictionReason({ outcome: 'excluded', outcome_reason: 'late_publication' }),
    api.predictionReason({ outcome: 'excluded', outcome_reason: 'late_freeze' }));
  assert.equal(api.predictionState({ outcome: 'correct' }), '✓ Správna');
  assert.equal(api.predictionState({ outcome: 'incorrect' }), '× Nesprávna');
});

test('unknown and Object prototype reason keys never throw or render object contents', () => {
  const api = runtime();
  for (const outcome_reason of ['unknown', '__proto__', 'constructor', 'toString', 'hasOwnProperty']) {
    const record = { outcome: 'excluded', outcome_reason };
    assert.equal(api.predictionReason(record), 'Táto predikcia sa nezapočítava do úspešnosti.');
    assert.equal(api.predictionState({ ...record, outcome: 'pending' }), 'Čaká na výsledok');
  }
});

test('the state labels and percentage follow the active SK, CS and EN locale', () => {
  assert.equal(runtime('cs').predictionState({ outcome: 'pending', outcome_reason: 'awaiting_start_evidence' }), 'Čeká na ověření');
  assert.equal(runtime('cs').predictionState({ outcome: 'pending', outcome_reason: 'awaiting_persistence_evidence' }), 'Čeká na ověření');
  assert.equal(runtime('en').predictionState({ outcome: 'pending', outcome_reason: 'awaiting_persistence_evidence' }), 'Awaiting verification');
  assert.match(runtime('en').predictionReason({ outcome: 'excluded', outcome_reason: 'late_publication' }), /persisted after the match started/);
  assert.equal(runtime('en').predictionState({ outcome: 'correct' }), '✓ Correct');
  assert.equal(runtime('en').predictionState({ outcome: 'excluded' }), 'Not counted');
  assert.equal(runtime('en').percent(.75), '75.0%');
});
