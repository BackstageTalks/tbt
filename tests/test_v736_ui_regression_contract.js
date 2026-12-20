'use strict';
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const app = fs.readFileSync('web/app.js','utf8');
const css = fs.readFileSync('web/blinq-app.css','utf8');
const html = fs.readFileSync('web/index.html','utf8');
const tiers = JSON.parse(fs.readFileSync('web/config/membership-tiers.json','utf8'));
const ui = JSON.parse(fs.readFileSync('web/ui-config.json','utf8'));
const loader = fs.readFileSync('web/assets/BlinQ-app-loading-iQ.webp');
const reduced = fs.readFileSync('web/assets/blinq-loader-static.webp');
const background = fs.readFileSync('web/assets/blinq_page_background.webp');
const config = JSON.parse(fs.readFileSync('web/staticwebapp.config.json','utf8'));

// Loading: canonical animated WebP and static reduced-motion WebP.
const patchNum = ui.ui_patch.split('r').pop();
for (const file of ['BlinQ-app-loading-iQ.webp','BlinQ-web-loading-iQ.webp','blinq-loader-static.webp']) {
  assert.ok(html.includes('/assets/' + file + '?v=' + ui.asset_revision + '&p=' + patchNum), file);
}
assert.match(html,/prefers-reduced-motion: reduce/);
assert.equal(loader.toString('ascii',0,4),'RIFF');
assert.equal(loader.toString('ascii',8,12),'WEBP');
assert.ok(loader.subarray(0,4096).includes(Buffer.from('ANIM')));
assert.equal(reduced.toString('ascii',0,4),'RIFF');
assert.equal(reduced.toString('ascii',8,12),'WEBP');
assert.ok(!reduced.subarray(0,4096).includes(Buffer.from('ANIM')));
assert.equal(background.toString('ascii',0,4),'RIFF');
assert.equal(background.toString('ascii',8,12),'WEBP');
assert.ok(html.includes('src="/assets/BlinQ-web-loading-iQ.webp?'));
assert.ok(html.includes('srcset="/assets/BlinQ-web-loading-iQ.webp?'));
assert.ok(html.includes('media="(display-mode: standalone) and (prefers-reduced-motion: reduce)" srcset="/assets/blinq-loader-static.webp?'));
for (const [oldPath, target] of [
  ['/assets/blinq-loader.webp','/assets/BlinQ-web-loading-iQ.webp'],
  ['/assets/blinq-loader.gif','/assets/BlinQ-web-loading-iQ.webp'],
  ['/assets/blinq_background.webp','/assets/blinq_page_background.webp']
]) {
  const routes = config.routes.filter(r => r.route === oldPath);
  assert.equal(routes.length, 1, oldPath);
  assert.equal(routes[0].redirect, target);
  assert.equal(routes[0].statusCode, 302);
  assert.equal(routes[0].headers['Cache-Control'], 'no-store');
  assert.ok(fs.existsSync('web' + target), target);
  assert.ok(!html.includes(oldPath) && !css.includes(oldPath), oldPath);
}
assert.match(css,/background:#031314!important/);
assert.ok(css.includes('.anti-share-watermarks{display:none!important}'));
assert.ok(css.includes('#dashboardHero::after'));

// Fallbacks: CSP-safe delegated handler, no inline onerror.
assert.match(app,/handleAssetImageError/);
assert.match(app,/data-player-photo/);
assert.match(app,/data-tournament-logo/);
assert.equal(app.includes('onerror='),false);

// Results layout: tournament and match are distinct columns; location is optional explicit metadata.
assert.match(app,/<th>Turnaj<\/th><th>Zápas<\/th>/);
assert.match(app,/tournamentIdentityHtml\(r\)/);
assert.equal(app.includes("if(!location&&rawName.includes(','))"),false);

// Membership: all tier feature copy comes from JSON; generic Upgrade isn't a locked-content prompt.
for (const id of ['rookie','pro','elite','legend','goat']) assert.ok(Array.isArray(tiers.tiers[id].features) && tiers.tiers[id].features.length);
assert.match(app,/if\(Array\.isArray\(data\.features\)\)p\.features=data\.features\.map/);
assert.match(app,/p\.note=String\(data\.short_description\|\|data\.description\|\|''\)\.trim\(\)/);
for (const legacy of [
  'Entry access to the BlinQ workspace.',
  'Full core predictions and tournaments.',
  'The highest publicly available BlinQ tier.',
  'Private all-access'
]) {
  assert.equal(tiers.tiers.rookie.description === legacy, false);
  assert.equal(tiers.tiers.pro.description === legacy, false);
  assert.equal(tiers.tiers.legend.description === legacy, false);
  assert.equal(tiers.tiers.goat.card_title === legacy, false);
}
assert.match(app,/showUpgradePrompt\(plan,section\)/);
assert.match(app,/lockedContext/);

// Daily table: professional clean final action cell, no dangling arrow.
const daily = app.split('function dailyHubRow')[1].split('function dailyHubLockedRow')[0];
assert.equal(daily.includes('aria-hidden="true">→</span>'),false);
assert.match(css,/hub-action-cell \.hub-detail/);

// Match detail Market Intelligence must understand secondary-provider fallback
// provenance and show a timestamped verified quote without claiming it is current.
const marketTrend = app.split('function renderMatchMarketTrend')[1].split('function renderMotivationPanel')[0];
for (const token of [
  'match_winner_market',
  'odds_bookmaker',
  'odds_source',
  'Verified quote',
  'A second verified observation is needed to draw the market trend.'
]) assert.ok(marketTrend.includes(token), token);
assert.match(marketTrend,/provider_id/);
assert.match(marketTrend,/captured_at/);
const renderTrend=vm.runInNewContext('(function renderMatchMarketTrend'+marketTrend+')',{
  lcopy:en=>en, escapeHtml:String, contentLocale:()=> 'en',
});
const singleVerified=renderTrend({
  event_id:'fixture',scheduled_at:'2026-12-05T15:00:00Z',winner_id:'1',
  player1:{id:'1'},player2:{id:'2'},
  betting:{odds_source:'propline',odds_bookmaker:'Example Book'},
  match_winner_market:{provider_id:2,captured_at:'2026-12-05T14:45:00Z',player1_odds:2.1,player2_odds:1.75},
});
assert.ok(singleVerified.includes('<span>Verified quote</span> · <time datetime="2026-12-05T14:45:00.000Z">'));
assert.doesNotMatch(singleVerified,/Verified current quote/);
assert.match(singleVerified,/Pick odds: <strong>2\.10<\/strong>/);
assert.match(singleVerified,/PropLine · Example Book/);
assert.match(singleVerified,/A second verified observation is needed to draw the market trend/);
assert.match(singleVerified,/movement between observations, not the closing value of the issued prediction/);
assert.doesNotMatch(singleVerified,/market-trend-chart|Observed CLV proxy/);

// Admin health cards expose the concrete runtime checks requested for launch.
for (const label of ['PLAYER IMAGES','TOURNAMENT LOGOS','INFO STORAGE','LIVE DATA']) assert.ok(app.includes(label), label);

const patch = html.match(/<meta name="blinq-web-patch" content="736-r(\d+)"/);
assert.ok(patch);
console.log(`PASS: BlinQ 7.3.6-r${patch[1]} UI regression contract`);
