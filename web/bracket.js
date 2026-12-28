(() => {
  'use strict';

  const copy = (sk, en, cs = sk) => document.documentElement.lang.startsWith('sk') ? sk :
    document.documentElement.lang.startsWith('cs') ? cs : en;
  const title = () => copy('Pavúk turnaja', 'Tournament draw', 'Pavouk turnaje');

  function percent(value) {
    return new Intl.NumberFormat(document.documentElement.lang || 'sk', {
      style: 'percent', minimumFractionDigits: 1, maximumFractionDigits: 1,
    }).format(value);
  }

  function frozenPrediction(match) {
    const record = match.prediction;
    if (!record || match.pending_slot || record.event_id == null ||
        String(record.event_id) !== String(match.event_id)) return null;
    const players = Array.isArray(match.players) ? match.players : [];
    const ids = players.map(player => String(player?.id || '')).sort();
    const recordedIds = Array.isArray(record.player_ids) ? record.player_ids.map(String).sort() : [];
    if (ids.length !== 2 || !ids[0] || ids[0] === ids[1] || recordedIds.length !== 2 ||
        ids.some((id, index) => id !== recordedIds[index]) ||
        typeof record.probability !== 'number' || !Number.isFinite(record.probability) ||
        record.probability < 0 || record.probability > 1 ||
        !['pending', 'correct', 'incorrect', 'excluded'].includes(record.outcome)) return null;
    const player = players.find(item => item && String(item.id) === String(record.predicted_winner_id));
    if (!player?.name) return null;
    return { ...record, player };
  }

  function predictionState(record) {
    if (record.outcome === 'correct') return copy('✓ Správna', '✓ Correct', '✓ Správná');
    if (record.outcome === 'incorrect') return copy('× Nesprávna', '× Incorrect', '× Nesprávná');
    if (record.outcome === 'excluded') return copy('Nezapočítané', 'Not counted', 'Nezapočítáno');
    if (['awaiting_start_evidence', 'invalid_start_evidence', 'awaiting_persistence_evidence'].includes(record.outcome_reason)) {
      return copy('Čaká na overenie', 'Awaiting verification', 'Čeká na ověření');
    }
    return copy('Čaká na výsledok', 'Awaiting result', 'Čeká na výsledek');
  }

  function predictionReason(record) {
    const reasons = {
      retired: ['Zápas sa skončil skrečom; do úspešnosti sa nezapočítava.', 'Retired match; excluded from accuracy.', 'Zápas skončil skrečí; do úspěšnosti se nezapočítává.'],
      void: ['Zápas sa nevyhodnocuje; do úspešnosti sa nezapočítava.', 'Void match; excluded from accuracy.', 'Zápas se nevyhodnocuje; do úspěšnosti se nezapočítává.'],
      late_freeze: ['Predikcia nebola uložená pred začiatkom zápasu.', 'The prediction was not frozen before the match started.', 'Predikce nebyla uložena před začátkem zápasu.'],
      late_publication: ['Predikcia bola trvalo uložená až po začiatku zápasu; do úspešnosti sa nezapočítava.', 'The prediction was persisted after the match started; excluded from accuracy.', 'Predikce byla trvale uložena až po začátku zápasu; do úspěšnosti se nezapočítává.'],
      participant_change: ['Účastníci zápasu sa nezhodujú s uloženou predikciou.', 'The participants do not match the saved prediction.', 'Účastníci zápasu neodpovídají uložené predikci.'],
      conflicting_result_evidence: ['Zdrojové údaje uvádzajú rozdielnych víťazov. Predikcia sa zatiaľ nezapočítava.', 'Source evidence reports conflicting winners. The prediction is excluded from accuracy.', 'Zdrojové údaje uvádějí různé vítěze. Predikce se zatím nezapočítává.'],
      conflicting_start_evidence: ['Zdrojové údaje uvádzajú rozdielne časy začiatku. Predikcia sa nezapočítava.', 'Source evidence reports conflicting start times. The prediction is excluded from accuracy.', 'Zdrojové údaje uvádějí různé časy začátku. Predikce se nezapočítává.'],
      conflicting_prediction_record: ['Uložené záznamy predikcie sa nezhodujú. Do úspešnosti sa nezapočítava.', 'Saved prediction records conflict. This prediction is excluded from accuracy.', 'Uložené záznamy predikce se neshodují. Do úspěšnosti se nezapočítává.'],
      invalid_prediction_record: ['Uložený záznam neobsahuje dostatočné údaje na overenie.', 'The saved record lacks sufficient evidence for evaluation.', 'Uložený záznam neobsahuje dostatečné údaje k ověření.'],
      awaiting_start_evidence: ['Výsledok je známy. Ešte chýba potvrdenie, že predikcia bola uložená pred začiatkom zápasu.', 'The result is known. Confirmation that this prediction was frozen before the match is still missing.', 'Výsledek je známý. Ještě chybí potvrzení, že predikce byla uložena před začátkem zápasu.'],
      invalid_start_evidence: ['Časové údaje zatiaľ neumožňujú spoľahlivé vyhodnotenie.', 'Timing evidence does not yet allow reliable evaluation.', 'Časové údaje zatím neumožňují spolehlivé vyhodnocení.'],
      awaiting_persistence_evidence: ['Zatiaľ chýba overený čas prvého uloženia predikcie. Do úspešnosti sa ešte nezapočítava.', 'The time of first persistence is not yet verified. This prediction is not counted in accuracy yet.', 'Zatím chybí ověřený čas prvního uložení predikce. Do úspěšnosti se ještě nezapočítává.'],
    };
    return Object.hasOwn(reasons, record.outcome_reason) ? copy(...reasons[record.outcome_reason]) :
      record.outcome === 'excluded' ? copy('Táto predikcia sa nezapočítava do úspešnosti.', 'This prediction is excluded from accuracy.', 'Tato predikce se nezapočítává do úspěšnosti.') : predictionState(record);
  }

  function predictionBlock(match, details = false) {
    if (match.pending_slot) return null;
    const record = frozenPrediction(match);
    const block = element('div', '', 'bracket-forecast' + (details ? ' bracket-forecast-details' : ''));
    if (!record) {
      block.classList.add('bracket-forecast-empty');
      block.append(element('span', copy('Bez predikcie', 'No saved prediction', 'Bez predikce')));
      block.title = copy('K tomuto zápasu nie je uložená predzápasová predikcia.', 'No pre-match prediction is saved for this match.', 'K tomuto zápasu není uložena předzápasová predikce.');
      return block;
    }
    block.classList.add('bracket-forecast-recorded');
    const line = element('div', '', 'bracket-forecast-pick');
    const label = element('div', '', 'bracket-forecast-selection');
    label.append(element('span', copy('Predikcia', 'Prediction', 'Predikce'), 'bracket-forecast-label'),
      element('strong', record.player.name, 'bracket-forecast-name'));
    const probability = element('strong', percent(record.probability), 'bracket-forecast-probability');
    probability.title = copy('Pôvodná pravdepodobnosť modelu', 'Original model probability', 'Původní pravděpodobnost modelu');
    if (activeView?.financialsAllowed === true && Number.isFinite(record.odds) && record.odds > 1) {
      label.append(element('small', (record.odds_kind === 'prematch' ? copy('Predzápasový kurz', 'Pre-match odds', 'Předzápasový kurz') : copy('Kurz pri predikcii', 'Odds at prediction', 'Kurz při predikci')) + ' ' + record.odds.toFixed(2)));
    }
    line.append(label, probability);
    const status = element('span', predictionState(record), 'bracket-forecast-state bracket-outcome-' + record.outcome);
    status.title = predictionReason(record);
    block.append(line, status);
    if (details && (record.outcome === 'excluded' || ['awaiting_start_evidence', 'invalid_start_evidence', 'awaiting_persistence_evidence'].includes(record.outcome_reason))) {
      block.append(element('p', predictionReason(record), 'bracket-forecast-note'));
    }
    return block;
  }

  function validPredictionSummary(summary) {
    const fields = ['correct', 'incorrect', 'evaluated', 'pending', 'excluded', 'recorded', 'without_prediction'];
    if (!summary || fields.some(key => !Number.isSafeInteger(summary[key]) || summary[key] < 0) ||
        summary.evaluated !== summary.correct + summary.incorrect ||
        summary.recorded !== summary.evaluated + summary.pending + summary.excluded) return false;
    return summary.evaluated === 0 ? summary.rate === null :
      typeof summary.rate === 'number' && Number.isFinite(summary.rate) &&
      Math.abs(summary.rate - summary.correct / summary.evaluated) <= .00001;
  }

  function yieldText(summary) {
    if (!summary?.yield_sample || !Number.isFinite(summary.yield_units)) {
      return '—';
    }
    const rate = summary.yield_units / summary.yield_sample;
    const value = new Intl.NumberFormat(document.documentElement.lang || 'sk', {
      style: 'percent', minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: 'exceptZero',
    }).format(rate);
    return value;
  }

  function predictionSummary(summary) {
    if (!validPredictionSummary(summary)) return null;
    const panel = element('section', '', 'bracket-prediction-summary');
    panel.setAttribute('aria-label', copy('Úspešnosť predikcií v turnaji', 'Tournament prediction accuracy', 'Úspěšnost predikcí v turnaji'));
    const main = element('div', '', 'bracket-summary-main');
    const result = element('div', '', 'bracket-summary-result');
    const {correct, evaluated} = summary;
    const correctLabel = correct === 1 ? 'správna' : correct >= 2 && correct <= 4 ? 'správne' : 'správnych';
    const needsVowel = /^(?:1[467]$|[467]|100$)/.test(String(evaluated));
    result.append(element('strong', summary.rate === null ? '—' : percent(summary.rate), 'bracket-summary-rate'),
      element('span', evaluated ? copy(
        `${correct} ${correctLabel} ${needsVowel ? 'zo' : 'z'} ${evaluated}`,
        `${correct} correct out of ${evaluated}`,
        `${correct} správně ${needsVowel ? 'ze' : 'z'} ${evaluated}`,
      ) : copy('Zatiaľ bez vyhodnotených predikcií', 'No evaluated predictions yet', 'Zatím bez vyhodnocených predikcí'), 'bracket-summary-sample'));
    main.append(element('p', copy('Úspešnosť predikcií', 'Prediction accuracy', 'Úspěšnost predikcí'), 'bracket-summary-label'), result);
    const counts = element('dl', '', 'bracket-summary-counts');
    const labels = [
      ['correct', copy('Správne', 'Correct', 'Správně')], ['incorrect', copy('Nesprávne', 'Incorrect', 'Nesprávně')],
      ['pending', copy('Čaká', 'Pending', 'Čeká')], ['excluded', copy('Nezapočítané', 'Not counted', 'Nezapočítáno')],
    ];
    for (const [key, label] of labels) {
      const item = element('div', '', 'bracket-summary-count bracket-outcome-' + (key === 'pending' ? 'pending' : key === 'excluded' ? 'excluded' : key));
      item.append(element('dt', label), element('dd', String(summary[key])));
      counts.append(item);
    }
    const footer = element('div', '', 'bracket-summary-footer');
    footer.append(element('span', copy('Bez predikcie: ', 'No prediction: ', 'Bez predikce: ') + summary.without_prediction),
    element('div', '', 'bracket-summary-actions'));
    const metrics = element('div', '', 'bracket-summary-metrics');
    const balance = element('div');
    balance.append(element('p', copy('Skóre', 'Record', 'Skóre'), 'bracket-figure-label'),
      element('strong', correct + '–' + summary.incorrect, 'bracket-summary-figure'));
    balance.title = copy('Správne – nesprávne predikcie', 'Correct – incorrect predictions', 'Správné – nesprávné predikce');
    const gain = element('div');
    gain.append(element('p', 'Yield', 'bracket-figure-label'),
      element('strong', yieldText(summary), 'bracket-summary-figure'),
      element('small', copy('Predikcie s kurzom', 'Predictions with odds', 'Predikce s kurzem') + ' ' + (summary.yield_sample || 0) + '/' + evaluated, 'bracket-figure-sample'));
    gain.title = copy('Čistý zisk ako percento vkladov pri vklade 1 u na predikciu s kurzom', 'Net profit as a percentage of stakes at 1 u per priced prediction', 'Čistý zisk jako procento vkladů při vkladu 1 u na predikci s kurzem');
    // #2239: Yield only when the server explicitly allowed bracket financials.
    if (activeView?.financialsAllowed === true && Number.isFinite(summary.yield_sample)) metrics.append(main, balance, gain);
    else { metrics.classList.add('bracket-summary-metrics--sport'); metrics.append(main, balance); }
    panel.append(metrics, counts, footer);
    return panel;
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  let selectedTournament = '';
  let selectedDraw = '';
  let activeView = null;
  // First shown round of each draw in this session: a round key or 'all'.
  const roundStarts = new Map();

  const roundKey = round => String(round?.name || '').trim().toLowerCase().replace(/[\s_-]+/g, '');
  const qualificationKeys = new Set(['qualification', 'qualifications', 'qualifying']);
  function roundName(round) {
    const name = String(round.name || '').trim();
    const key = roundKey(round);
    if (qualificationKeys.has(key)) return copy('Kvalifikácia', 'Qualifying', 'Kvalifikace');
    const names = {
      final: ['Finále', 'Final'], finals: ['Finále', 'Final'], f: ['Finále', 'Final'],
      semifinal: ['Semifinále', 'Semifinals'], semifinals: ['Semifinále', 'Semifinals'], sf: ['Semifinále', 'Semifinals'],
      quarterfinal: ['Štvrťfinále', 'Quarterfinals', 'Čtvrtfinále'],
      quarterfinals: ['Štvrťfinále', 'Quarterfinals', 'Čtvrtfinále'], qf: ['Štvrťfinále', 'Quarterfinals', 'Čtvrtfinále'],
      roundof16: ['Osemfinále', 'Round of 16', 'Osmifinále'], r16: ['Osemfinále', 'Round of 16', 'Osmifinále'],
      roundof32: ['1/16 finále', 'Round of 32'], r32: ['1/16 finále', 'Round of 32'],
      roundof64: ['1/32 finále', 'Round of 64'], r64: ['1/32 finále', 'Round of 64'],
      roundof128: ['1/64 finále', 'Round of 128'], r128: ['1/64 finále', 'Round of 128'],
      qualificationfinal: ['Finále kvalifikácie', 'Qualification Final', 'Finále kvalifikace'],
      qualifyingfinal: ['Finále kvalifikácie', 'Qualifying Final', 'Finále kvalifikace'],
      qualificationround1: ['1. kolo kvalifikácie', 'Qualification Round 1', '1. kolo kvalifikace'],
      qualificationround2: ['2. kolo kvalifikácie', 'Qualification Round 2', '2. kolo kvalifikace'],
      qualificationround3: ['3. kolo kvalifikácie', 'Qualification Round 3', '3. kolo kvalifikace'],
      qualifyinground1: ['1. kolo kvalifikácie', 'Qualifying Round 1', '1. kolo kvalifikace'],
      qualifyinground2: ['2. kolo kvalifikácie', 'Qualifying Round 2', '2. kolo kvalifikace'],
      qualifyinground3: ['3. kolo kvalifikácie', 'Qualifying Round 3', '3. kolo kvalifikace'],
      roundrobin: ['Skupinová fáza', 'Round robin', 'Skupinová fáze'],
    };
    return Object.hasOwn(names, key) ? copy(...names[key]) : name || copy('Kolo', 'Round');
  }

  const qualifying = round => /^(quali|q\d)/.test(roundKey(round));

  // A draw opens at the round of 16, or at its first main round when that one
  // is missing. Group stages, qualification lists and repeated names stay whole.
  function defaultStart(rounds) {
    const keys = rounds.map(roundKey);
    if (new Set(keys).size !== keys.length || keys.some(key => !key || key.includes('robin') || key.includes('group'))) return 0;
    const sixteen = keys.findIndex(key => key === 'roundof16' || key === 'r16');
    if (sixteen >= 0) return sixteen;
    return Math.max(0, rounds.findIndex(round => !qualifying(round)));
  }

  function firstRound(rounds, saved) {
    if (saved === 'all') return 0;
    const index = saved ? rounds.findIndex(round => roundKey(round) === saved) : -1;
    return index >= 0 ? index : defaultStart(rounds);
  }

  function rangeChoice(round, rounds, start, onChange) {
    const field = element('span', '', 'bracket-range');
    const select = element('select');
    select.setAttribute('aria-label', copy('Zobraziť od kola', 'Show from round', 'Zobrazit od kola'));
    select.title = select.getAttribute('aria-label');
    select.dataset.bracketFocus = 'range-' + roundKey(round);
    for (const [value, name] of [['all', copy('Celý žreb', 'Full draw', 'Celý los')],
      ...rounds.map(item => [roundKey(item), copy('Od: ', 'From: ', 'Od: ') + roundName(item)]).slice(1)]) {
      const option = element('option', name);
      option.value = value;
      select.append(option);
    }
    select.value = start ? roundKey(rounds[start]) : 'all';
    select.addEventListener('change', () => onChange(select.value));
    field.append(select);
    return field;
  }

  function dismissOutside(dialog) {
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right ||
          event.clientY < box.top || event.clientY > box.bottom) dialog.close();
    });
  }

  function bracketTabs(view, tournaments, current, panel) {
    const tabs = element('div', '', 'bracket-tournaments');
    tabs.setAttribute('role', 'tablist');
    tabs.setAttribute('aria-label', copy('Aktuálne turnaje', 'Current tournaments', 'Aktuální turnaje'));
    const select = index => {
      selectedTournament = tournaments[index].id;
      selectedDraw = '';
      view.position = null;
      render(view, tournaments, true);
    };
    tournaments.forEach((item, index) => {
      const tab = element('button', item.name || copy('Turnaj', 'Tournament'), 'bracket-tournament');
      tab.type = 'button';
      tab.id = 'bracket-tab-' + index;
      tab.dataset.bracketFocus = 'tournament-' + item.id;
      tab.setAttribute('role', 'tab');
      tab.setAttribute('aria-controls', panel.id);
      tab.setAttribute('aria-selected', String(item === current));
      tab.tabIndex = item === current ? 0 : -1;
      if (item === current) panel.setAttribute('aria-labelledby', tab.id);
      tab.addEventListener('click', () => select(index));
      tab.addEventListener('keydown', event => {
        const targets = {
          ArrowLeft: (index - 1 + tournaments.length) % tournaments.length,
          ArrowRight: (index + 1) % tournaments.length,
          Home: 0,
          End: tournaments.length - 1,
        };
        if (!Object.hasOwn(targets, event.key)) return;
        event.preventDefault();
        select(targets[event.key]);
      });
      tabs.append(tab);
    });
    return tabs;
  }

  function connectMatches(board, cards) {
    const links = [];
    const rounds = [...board.querySelectorAll('.bracket-round-matches')];
    for (const [id, entry] of cards) {
      const target = cards.get(entry.parentId);
      // Only explicit, forward progression is authoritative. Partial feeds may
      // deliberately omit parent_id; never invent a path from array indices.
      if (!target || target.roundIndex <= entry.roundIndex) continue;
      const line = element('span', '', 'bracket-link');
      line.setAttribute('aria-hidden', 'true');
      line.dataset.from = id;
      line.dataset.to = entry.parentId;
      board.append(line);
      links.push({ source: entry, target, line });
    }
    let scheduled = 0;
    let disconnected = false;
    const layout = () => {
      scheduled = 0;
      if (disconnected || !board.isConnected || window.matchMedia?.('(max-width: 600px)').matches) return;
      const gap = 16;
      const groups = rounds.map(round => [...round.children]);
      const boardTop = board.getBoundingClientRect().top;
      const origins = rounds.map(round => round.getBoundingClientRect().top - boardTop);
      const heights = new Map(groups.flat().map(slot => [slot, slot.getBoundingClientRect().height]));
      const baseHeight = Math.max(0, ...groups.map(slots =>
        slots.reduce((total, slot) => total + heights.get(slot), 0) + Math.max(0, slots.length - 1) * gap));
      const centers = new Map();
      const entries = new Map([...cards.values()].map(entry => [entry.slot, entry]));
      let totalHeight = baseHeight;
      // Position each parent against its actual incoming matches. Variable
      // names, scores and missing rounds cannot make cards overlap.
      for (const [roundIndex, slots] of groups.entries()) {
        const usedHeight = slots.reduce((total, slot) => total + heights.get(slot), 0);
        const freeSpace = Math.max(0, baseHeight - usedHeight) / Math.max(1, slots.length);
        let naturalTop = freeSpace / 2;
        let cursor = 0;
        for (const slot of slots) {
          const entry = entries.get(slot);
          const card = entry?.card || slot.querySelector('.bracket-match');
          const slotBox = slot.getBoundingClientRect();
          const cardBox = card.getBoundingClientRect();
          const offset = cardBox.top - slotBox.top + cardBox.height / 2;
          const incoming = links.filter(link => link.target === entry)
            .map(link => centers.get(link.source)).filter(Number.isFinite);
          const desired = incoming.length
            ? incoming.reduce((sum, center) => sum + center, 0) / incoming.length - origins[roundIndex] - offset
            : naturalTop;
          const top = Math.max(cursor, desired);
          slot.style.top = top + 'px';
          if (entry) centers.set(entry, origins[roundIndex] + top + offset);
          cursor = top + heights.get(slot) + gap;
          naturalTop += heights.get(slot) + freeSpace;
          totalHeight = Math.max(totalHeight, cursor - gap);
        }
      }
      for (const round of rounds) round.style.height = Math.ceil(totalHeight) + 'px';
      const frame = board.getBoundingClientRect();
      const boxes = new Map([...cards.values()].map(({ card }) => [card, card.getBoundingClientRect()]));
      for (const { source, target, line } of links) {
        const from = boxes.get(source.card);
        const to = boxes.get(target.card);
        const y1 = from.top + from.height / 2;
        const y2 = to.top + to.height / 2;
        line.style.left = (from.right - frame.left) + 'px';
        line.style.top = (Math.min(y1, y2) - frame.top) + 'px';
        line.style.width = Math.max(0, to.left - from.right) + 'px';
        line.style.height = Math.abs(y1 - y2) + 'px';
        line.classList.toggle('bracket-link-up', y2 < y1);
      }
    };
    const schedule = () => {
      if (!scheduled && !disconnected) scheduled = requestAnimationFrame(layout);
    };
    const observer = new ResizeObserver(schedule);
    observer.observe(board);
    for (const slots of rounds) for (const slot of slots.children) observer.observe(slot);
    layout();
    return { disconnect() {
      disconnected = true;
      cancelAnimationFrame(scheduled);
      observer.disconnect();
    } };
  }

  function roundNavigation(view, toolbar, viewport, columns, rounds) {
    const nav = element('nav', '', 'bracket-round-nav');
    nav.setAttribute('aria-label', copy('Kolá turnaja', 'Tournament rounds', 'Kola turnaje'));
    let selected = Math.min(view.position?.round || 0, rounds.length - 1);
    let pinned = true;
    const buttons = [];
    const compact = window.matchMedia('(max-width: 600px)');
    const fitRound = () => {
      if (!compact.matches) {
        viewport.style.removeProperty('--bracket-compact-height');
        return;
      }
      const column = columns.children[selected];
      if (!column) return;
      const frame = columns.getBoundingClientRect();
      const active = column.getBoundingClientRect();
      const pad = parseFloat(getComputedStyle(columns).paddingBottom) || 0;
      const height = Math.ceil(active.bottom - frame.top + pad) + 'px';
      if (viewport.style.getPropertyValue('--bracket-compact-height') !== height) {
        viewport.style.setProperty('--bracket-compact-height', height);
      }
    };
    const select = index => {
      selected = index;
      buttons.forEach((button, i) => {
        if (i === index) button.setAttribute('aria-current', 'step');
        else button.removeAttribute('aria-current');
      });
      const active = buttons[index];
      if (active) {
        const box = active.getBoundingClientRect();
        const frame = nav.getBoundingClientRect();
        if (box.left < frame.left) nav.scrollLeft -= frame.left - box.left;
        else if (box.right > frame.right) nav.scrollLeft += box.right - frame.right;
      }
      view.position = { key: selectedTournament + '/' + selectedDraw, round: index, left: viewport.scrollLeft };
      fitRound();
    };
    const go = index => {
      pinned = true;
      const target = columns.children[index];
      viewport.scrollTo({ left: Math.max(0, target.offsetLeft - columns.children[0].offsetLeft), behavior: 'instant' });
      select(index);
    };
    rounds.forEach((round, index) => {
      const button = element('button', roundName(round), 'bracket-round-jump');
      button.type = 'button';
      button.setAttribute('aria-controls', columns.children[index].id);
      button.dataset.bracketFocus = 'round-' + index;
      button.addEventListener('click', () => go(index));
      button.addEventListener('keydown', event => {
        const targets = { ArrowLeft: Math.max(0, index - 1), ArrowRight: Math.min(rounds.length - 1, index + 1), Home: 0, End: rounds.length - 1 };
        if (!Object.hasOwn(targets, event.key)) return;
        event.preventDefault();
        go(targets[event.key]);
        buttons[targets[event.key]].focus({ preventScroll: true });
      });
      buttons.push(button);
      nav.append(button);
    });
    const unpin = () => { pinned = false; };
    for (const name of ['pointerdown', 'wheel', 'touchstart', 'keydown']) viewport.addEventListener(name, unpin, { passive: true });
    viewport.addEventListener('scroll', () => {
      if (!pinned || compact.matches && viewport.scrollLeft !== view.position?.left) {
        const starts = [...columns.querySelectorAll('.bracket-round')].map(column => column.offsetLeft - columns.children[0].offsetLeft);
        let nearest = 0;
        starts.forEach((start, index) => { if (Math.abs(start - viewport.scrollLeft) < Math.abs(starts[nearest] - viewport.scrollLeft)) nearest = index; });
        if (viewport.scrollLeft > 0 && viewport.scrollLeft + viewport.clientWidth >= viewport.scrollWidth - 2) nearest = rounds.length - 1;
        select(nearest);
      } else if (view.position) view.position.left = viewport.scrollLeft;
    }, { passive: true });
    viewport.addEventListener('focusin', event => {
      if (!compact.matches) return;
      const column = event.target.closest('.bracket-round');
      const index = [...columns.children].indexOf(column);
      if (index >= 0 && index < rounds.length && index !== selected) {
        go(index);
        viewport.scrollTop = 0;
      }
    });
    toolbar.prepend(nav);
    const savedLeft = view.position?.left || 0;
    viewport.scrollLeft = savedLeft;
    select(selected);
    let previousWidth = viewport.clientWidth;
    const observer = new ResizeObserver(() => {
      if (!viewport.isConnected) return;
      if (viewport.clientWidth !== previousWidth) {
        previousWidth = viewport.clientWidth;
        go(selected);
      } else fitRound();
    });
    observer.observe(viewport);
    for (const column of [...columns.children].slice(0, rounds.length)) observer.observe(column);
    return observer;
  }

  function choice(label, items, selected, onChange) {
    const field = element('label', label, 'bracket-choice');
    const select = element('select');
    for (const item of items) {
      const option = element('option', item.name);
      option.value = item.id;
      select.append(option);
    }
    select.value = selected;
    select.addEventListener('change', () => onChange(select.value));
    field.append(select);
    return field;
  }

  function playerLine(player, won, match) {
    const line = element('span', '', 'bracket-player');
    const name = element('span', player?.name || copy('Zatiaľ neurčený', 'To be determined', 'Zatím neurčený'), 'bracket-player-name');
    if (!player?.name) line.classList.add('bracket-player-unknown');
    name.title = name.textContent;
    if (won) {
      line.classList.add('bracket-winner');
      name.setAttribute('aria-label', copy('Víťaz: ', 'Winner: ', 'Vítěz: ') + name.textContent);
    }
    const score = element('span', '', 'bracket-score');
    const value = String(player?.score ?? '').trim();
    // A provider score may be a match total or a set sequence. Split only a
    // recognised numeric sequence; preserve every other supplied format.
    if (/^\d+(?:\(\d+\))?(?:\s+\d+(?:\(\d+\))?)+$/.test(value)) {
      for (const [index, token] of value.split(/\s+/).entries()) {
        if (index) score.append(document.createTextNode(' '));
        score.append(element('span', token, 'bracket-set-score'));
      }
      score.setAttribute('aria-label', value);
    } else score.textContent = value;
    const meta = activeView?.playerRows?.get(match.event_id + '/' + String(player?.name || '').trim().toLowerCase()) || {};
    const flag = activeView?.flagIcon?.(meta.country || player?.country_code, true);
    if (flag) line.insertAdjacentHTML('beforeend', flag);
    const rank = Number(meta.rank || player?.rank);
    if (Number.isInteger(rank) && rank > 0) name.append(element('small', ' #' + rank, 'bracket-rank'));
    const picked = player?.id && player.id === match.prediction?.predicted_winner_id;
    const prediction = match.prediction;
    // #2239: only server-authorized bracket prices; never a daily-feed fallback.
    const odds = activeView?.financialsAllowed !== true ? null : prediction
      ? (prediction.player_prices ? prediction.player_prices[player?.id] : (picked ? prediction.odds : null))
      : player?.match_winner_odds;
    line.append(name);
    if (Number.isFinite(odds) && odds > 1) {
      line.append(element('small', copy('Kurz', 'Odds') + ' ' + odds.toFixed(2), 'bracket-score'));
    }
    if (value) line.append(score);
    return line;
  }

  function matchLines(node, match) {
    for (const player of match.players) {
      node.append(playerLine(player, Boolean(match.winner_id && match.winner_id === player.id), match));
    }
  }

  function matchPanel(button, match, predictions, openDetail, analysisAllowed = false) {
    const dialog = element('dialog', '', 'bracket-match-panel');
    dialog.setAttribute('aria-label', copy('Zápas', 'Match'));
    const close = element('button', '×', 'bracket-close');
    close.type = 'button';
    close.setAttribute('aria-label', copy('Zavrieť', 'Close', 'Zavřít'));
    close.addEventListener('click', () => dialog.close());
    dialog.append(close, element('h2', copy('Zápas', 'Match')));
    matchLines(dialog, match);
    const recorded = analysisAllowed ? frozenPrediction(match) : null;
    if (recorded) {
      dialog.append(element('h3', copy('Uložená predikcia', 'Saved prediction', 'Uložená predikce')),
        predictionBlock(match, true));
    }

    appendPublishedDetail(dialog, match, predictions, openDetail, recorded);

    button.closest('.bracket-view').append(dialog);
    const anchor = button.getBoundingClientRect();
    dialog.style.setProperty('--bracket-x', Math.round(anchor.right) + 'px');
    dialog.style.setProperty('--bracket-y', Math.round(anchor.top) + 'px');
    dismissOutside(dialog);
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (!document.querySelector('#matchDialog[open]')) button.focus();
    }, { once: true });
    dialog.showModal();
  }

  function appendPublishedDetail(dialog, match, predictions, openDetail, recorded) {
    const rows = match.event_id ? predictions.filter(row =>
      String(row?.event_id || row?.id || '') === String(match.event_id) &&
      !row.locked && !row.blurred && !row.redacted) : [];
    const markets = new Map([
      ['match_winner', copy('Víťaz', 'Winner', 'Vítěz')],
      ['aces', copy('Esá', 'Aces', 'Esa')],
      ['most_aces', copy('Viac es', 'Most aces', 'Více es')],
      ['double_faults', copy('Dvojchyby', 'Double faults')],
      ['sets', copy('Sety', 'Sets')],
      ['games', copy('Gamy', 'Games')],
    ]);
    const shown = new Set();
    const list = element('dl', '', 'bracket-predictions');
    for (const row of rows) {
      const market = String(row.market || 'match_winner').toLowerCase();
      const selection = row.selection || row.pick || row.predicted_winner_name;
      if (!markets.has(market) || shown.has(market) || typeof selection !== 'string' || !selection.trim()) continue;
      shown.add(market);
      list.append(element('dt', markets.get(market)), element('dd', selection));
      if (shown.size === 4) break;
    }
    if (shown.size) dialog.append(element('h3', recorded
      ? copy('Vydané predikcie', 'Published predictions', 'Vydané predikce') : copy('Predikcie', 'Predictions', 'Predikce')), list);
    if (rows.length && openDetail) {
      const detail = element('button', copy('Detail zápasu', 'Match details'), 'btn btn-ghost');
      detail.type = 'button';
      detail.addEventListener('click', () => {
        dialog.close();
        openDetail(rows[0]);
      });
      dialog.append(detail);
    }
  }

  function playerLookup(player, tour, comparison) {
    const field = element('div', '', 'bracket-player-lookup');
    const label = element('label', player.name);
    const input = element('input');
    input.type = 'search';
    input.value = player.name;
    label.append(input);
    const search = element('button', copy('Vyhľadať', 'Search', 'Vyhledat'), 'bracket-analysis-action');
    search.type = 'button';
    const select = element('select');
    select.setAttribute('aria-label', copy('Potvrdiť hráča', 'Confirm player', 'Potvrdit hráče') + ' · ' + player.name);
    const hint = element('small');
    hint.setAttribute('role', 'status');
    field.append(label, search, select, hint);
    const reset = () => {
      const placeholder = element('option', copy('Vyberte hráča…', 'Select player…', 'Vyberte hráče…'));
      placeholder.value = '';
      select.replaceChildren(placeholder);
    };
    reset();
    input.addEventListener('input', reset);
    search.addEventListener('click', async () => {
      const query = input.value.trim();
      if (query.length < 2) return;
      reset();
      search.disabled = true;
      hint.textContent = copy('Vyhľadávam…', 'Searching…', 'Vyhledávám…');
      try {
        const result = await comparison.search(query, tour);
        if (!field.isConnected || input.value.trim() !== query) return;
        for (const candidate of (result?.players || [])) {
          if (!candidate.player_id || !candidate.name || candidate.ambiguous_identity) continue;
          const choice = element('option', candidate.name);
          choice.value = candidate.player_id;
          select.append(choice);
        }
        hint.textContent = select.options.length > 1 ? '' : copy(
          'Bez jednoznačnej zhody. Skúste doplniť celé meno.',
          'No unambiguous match. Try entering the full name.',
          'Bez jednoznačné shody. Zkuste doplnit celé jméno.',
        );
      } catch {
        if (field.isConnected) hint.textContent = copy('Vyhľadávanie zlyhalo.', 'Search failed.', 'Vyhledávání selhalo.');
      } finally {
        search.disabled = false;
      }
    });
    return { field, select };
  }

  function renderComparisonPreview(host, result, comparison) {
    const players = [result?.player1, result?.player2];
    const probabilities = players.map(player => player?.probability);
    if (!players.every(player => typeof player?.name === 'string' && player.name.trim()) ||
        !probabilities.every(value => typeof value === 'number' && Number.isFinite(value) && value >= 0 && value <= 1)) {
      comparison.render(host, result);
      return;
    }
    const preview = element('div', '', 'bracket-comparison-preview');
    const grid = element('div', '', 'bracket-preview-grid');
    for (const [index, player] of players.entries()) {
      const card = element('div', '', 'bracket-preview-player' + (probabilities[index] > probabilities[1 - index] ? ' is-favourite' : ''));
      card.append(element('span', player.name, 'bracket-preview-name'),
        element('strong', percent(probabilities[index]), 'bracket-preview-probability'));
      grid.append(card);
    }
    const meter = element('div', '', 'bracket-prob-meter');
    meter.setAttribute('role', 'img');
    meter.setAttribute('aria-label', players.map((player, i) => player.name + ': ' + percent(probabilities[i])).join(' · '));
    const left = element('span', '', 'bracket-prob-meter-fill');
    left.style.width = (probabilities[0] * 100).toFixed(2) + '%';
    meter.append(left);
    preview.append(grid, meter);
    const details = element('details', '', 'bracket-comparison-details');
    details.append(element('summary', copy('Podrobnosti analýzy', 'Analysis details', 'Podrobnosti analýzy')));
    const full = element('div', '', 'bracket-comparison');
    details.append(full);
    details.addEventListener('toggle', () => {
      if (details.open && !full.hasChildNodes()) comparison.render(full, result);
    });
    host.replaceChildren(preview, details);
  }

  function comparisonFor(view, match) {
    const { analysisAllowed, comparison } = view;
    if (activeView !== view || analysisAllowed === false || !comparison || match.pending_slot ||
        !['allowed', 'accessMessage', 'context', 'load', 'render'].every(name => typeof comparison[name] === 'function') ||
        match.players.length !== 2 || !match.players.every(player => player?.name) ||
        // A missing native id is resolved by name lookup, never guessed.
        (match.players[0].id && String(match.players[0].id) === String(match.players[1].id))) return null;
    return comparison;
  }

  function analysisContext(match, known, editionId) {
    const normalize = value => ({
      tour: ['atp', 'wta'].includes(value?.tour) ? value.tour : '',
      surface: ['hard', 'clay', 'grass', 'indoor_hard'].includes(value?.surface) ? value.surface : '',
      bestOf: [3, 5].includes(value?.bestOf ?? value?.best_of) ? (value.bestOf ?? value.best_of) : null,
    });
    const complete = value => value.tour && value.surface && value.bestOf &&
      !(value.tour === 'wta' && value.bestOf === 5);
    const context = normalize(known);
    const players = Array.isArray(match.players) ? match.players : [];
    const ids = players.map(player => String(player?.id || '')).sort();
    const current = match.current_analysis_context;
    const currentIds = Array.isArray(current?.player_ids) ? current.player_ids.map(String).sort() : [];
    const bound = current && editionId && String(current.edition_id || '') === String(editionId) &&
      match.event_id != null && String(current.event_id || '') === String(match.event_id) &&
      ids.length === 2 && ids[0] && ids[0] !== ids[1] && currentIds.length === 2 &&
      ids.every((id, index) => id === currentIds[index]);
    const currentContext = normalize(bound ? current : null);
    // Direct event evidence takes precedence over tournament-wide inheritance.
    if (complete(currentContext)) return currentContext;
    if (complete(context)) return context;
    const saved = frozenPrediction(match);
    const savedContext = saved && editionId && String(saved.edition_id || '') === String(editionId)
      ? saved.forecast_context : null;
    // Each fallback is a complete, identity-bound context. Do not combine
    // unrelated partial records or replace known facts with contradictory ones.
    const candidate = normalize(savedContext);
    if (complete(candidate) && Object.keys(context).every(key => !context[key] || context[key] === candidate[key])) {
      return candidate;
    }
    return context;
  }

  function analysisPanel(button, match, comparison, view, editionId) {
    // An analysis opened today is never a retroactive issued prediction.
    const dialog = element('dialog', '', 'bracket-match-panel bracket-analysis-panel');
    const heading = copy('Predikcia', 'Prediction', 'Predikce');
    dialog.setAttribute('aria-label', heading);
    const close = element('button', '×', 'bracket-close');
    close.type = 'button';
    close.setAttribute('aria-label', copy('Zavrieť', 'Close', 'Zavřít'));
    close.addEventListener('click', () => dialog.close());
    dialog.append(close, element('h2', heading));
    const matchHeader = element('div', '', 'bracket-analysis-match');
    matchLines(matchHeader, match);
    dialog.append(matchHeader);
    const stored = frozenPrediction(match);
    if (stored) dialog.append(predictionBlock(match, true));
    else dialog.append(element('p', copy('Bez predikcie', 'No saved prediction', 'Bez predikce'), 'bracket-no-forecast'));
    const current = element('section', '', 'bracket-current-analysis');
    current.append(element('h3', copy('Aktuálna analýza', 'Current analysis', 'Aktuální analýza')));
    const status = element('p', '', 'bracket-status');
    status.setAttribute('role', 'status');
    const output = element('div', '', 'bracket-analysis-results');
    const [p1, p2] = match.players;
    let start;
    if (!comparison.allowed()) {
      status.textContent = comparison.accessMessage();
      current.append(status);
    } else {
      const context = analysisContext(match, comparison.context(match), editionId);
      const inputs = element('details', '', 'bracket-analysis-inputs');
      inputs.append(element('summary', copy('Upraviť vstupy', 'Edit inputs', 'Upravit vstupy')));
      const form = element('form', '', 'bracket-analysis-form');
      const fields = element('div', '', 'bracket-analysis-fields');
      const identities = element('div', '', 'bracket-analysis-fields bracket-identity-fields');
      let selected = null;
      let sequence = 0;
      const option = (id, name = id) => ({ id, name });
      const unknown = option('', copy('Vyberte…', 'Select…', 'Vyberte…'));
      const tour = choice(copy('Okruh', 'Tour'), [unknown, option('atp', 'ATP'), option('wta', 'WTA')], context.tour, updateFormat);
      const surface = choice(copy('Povrch', 'Surface'), [
        unknown, option('hard', copy('Tvrdý', 'Hard')), option('clay', copy('Antuka', 'Clay')),
        option('grass', copy('Tráva', 'Grass')), option('indoor_hard', copy('Tvrdý v hale', 'Indoor hard')),
      ], context.surface, () => {});
      const format = choice(copy('Max. počet setov', 'Maximum sets', 'Max. počet setů'),
        [unknown, option('3'), option('5')], String(context.bestOf || ''), () => {});
      const tourSelect = tour.querySelector('select');
      const surfaceSelect = surface.querySelector('select');
      const formatSelect = format.querySelector('select');
      for (const select of [tourSelect, surfaceSelect, formatSelect]) select.required = true;
      function updateFormat() {
        identities.replaceChildren();
        selected = null;
        formatSelect.options[2].disabled = tourSelect.value !== 'atp';
        if (tourSelect.value === 'wta' && formatSelect.value === '5') formatSelect.value = '';
      }
      updateFormat();
      fields.append(tour, surface, format);
      const submit = element('button', copy('Aktualizovať', 'Update', 'Aktualizovat'), 'bracket-analysis-action');
      submit.type = 'submit';
      form.append(fields, identities, submit);
      inputs.append(form);
      current.append(status, output, inputs);
      const sameRequest = token => dialog.open && dialog.isConnected && sequence === token &&
        activeView === view && view.analysisAllowed !== false && comparison.allowed();
      form.addEventListener('submit', async event => {
        event.preventDefault();
        if (submit.disabled || !sameRequest(sequence)) return;
        if (!form.checkValidity()) {
          inputs.open = true;
          return;
        }
        if (selected && selected.some(lookup => !lookup.select.value)) {
          inputs.open = true;
          status.textContent = copy('Potvrďte hráčov.', 'Confirm players.', 'Potvrďte hráče.');
          return;
        }
        const token = ++sequence;
        submit.disabled = true;
        fields.inert = true;
        identities.inert = true;
        output.replaceChildren(element('div', '', 'bracket-preview-skeleton'));
        status.textContent = copy('Načítavam…', 'Loading…', 'Načítám…');
        const args = [tourSelect.value, surfaceSelect.value, Number(formatSelect.value), match.event_id];
        const identity = (withIds) => [p1, p2].map((player, index) => ({
          name: player.name,
          player_id: selected ? selected[index].select.value : withIds ? String(player.id || '') : '',
        }));
        try {
          let result;
          try {
            const [left, right] = identity(true);
            result = await comparison.load(left, right, ...args);
          } catch (error) {
            if (!sameRequest(token)) return;
            if (![404, 409].includes(error?.status) || selected) throw error;
            // Native fixture ids can differ from the comparator directory.
            // Retry by names, never choose an ambiguous identity by similarity.
            const [left, right] = identity(false);
            result = await comparison.load(left, right, ...args);
          }
          if (!sameRequest(token)) return;
          renderComparisonPreview(output, result, comparison);
          status.textContent = '';
          if (!inputs.contains(document.activeElement)) inputs.open = false;
        } catch (error) {
          if (!sameRequest(token)) return;
          output.replaceChildren();
          if ([404, 409].includes(error?.status) && comparison.search && !selected) {
            selected = [p1, p2].map(player => playerLookup(player, tourSelect.value, comparison));
            identities.append(...selected.map(lookup => lookup.field));
            inputs.open = true;
          }
          status.textContent = [400, 404, 409].includes(error?.status)
            ? copy('Skontrolujte hráčov a vstupy.', 'Check players and inputs.', 'Zkontrolujte hráče a vstupy.')
            : error?.status === 403 ? comparison.accessMessage()
              : copy('Analýzu sa nepodarilo načítať.', 'Could not load analysis.', 'Analýzu se nepodařilo načíst.');
          inputs.open = true;
        } finally {
          if (sameRequest(token)) {
            submit.disabled = false;
            fields.inert = false;
            identities.inert = false;
          }
        }
      });
      dialog.addEventListener('close', () => { sequence++; }, { once: true });
      const showMissing = () => {
        const missing = [
          !tourSelect.value && copy('okruh', 'tour', 'okruh'),
          !surfaceSelect.value && copy('povrch', 'surface', 'povrch'),
          !formatSelect.value && copy('formát zápasu', 'match format', 'formát zápasu'),
        ].filter(Boolean);
        if (missing.length) {
          inputs.open = true;
          status.textContent = copy('Doplňte: ', 'Select: ', 'Doplňte: ') + missing.join(', ') + '.';
        }
      };
      start = () => {
        if (form.checkValidity()) form.requestSubmit();
        else showMissing();
      };
    }
    dialog.append(current);
    appendPublishedDetail(dialog, match, view.predictions, view.openDetail, stored);
    button.closest('.bracket-view').append(dialog);
    dismissOutside(dialog);
    dialog.addEventListener('close', () => {
      dialog.remove();
      if (button.isConnected && !document.querySelector('#matchDialog[open]')) button.focus();
    }, { once: true });
    dialog.showModal();
    start?.();
  }

  function appendRoundStats(part, items) {
    const list = element('dl', '', 'bracket-round-stats');
    for (const item of Array.isArray(items) ? items : []) {
      const counts = item?.counts;
      const fields = ['correct', 'incorrect', 'pending', 'excluded'];
      if (!counts || fields.some(key => !Number.isSafeInteger(counts[key]) || counts[key] < 0)) continue;
      const evaluated = counts.correct + counts.incorrect;
      if (!Number.isSafeInteger(evaluated)) continue;
      const name = typeof item.label === 'string' && item.label ? roundName({name: item.label}) :
        copy('Neurčené kolo', 'Unknown round', 'Neurčené kolo');
      const value = element('dd');
      value.append(element('span', evaluated ? copy(
        `${counts.correct} z ${evaluated} vyhodnotených`, `${counts.correct} of ${evaluated} evaluated`, `${counts.correct} z ${evaluated} vyhodnocených`,
      ) : copy('Zatiaľ bez vyhodnotených predikcií', 'No evaluated predictions yet', 'Zatím bez vyhodnocených predikcí')),
      element('small', copy(
        `Čaká: ${counts.pending} · Nezapočítané: ${counts.excluded}`,
        `Pending: ${counts.pending} · Not counted: ${counts.excluded}`,
        `Čeká: ${counts.pending} · Nezapočítáno: ${counts.excluded}`,
      )));
      list.append(element('dt', name), value);
    }
    part.append(list.childElementCount ? list : element('p', (window.BlinqShortSystemNotice || (value => value))(copy(
      'Zatiaľ bez záznamov podľa kôl.', 'No round records yet.', 'Zatím bez záznamů podle kol.',
    ))));
  }

  function tournamentStatsButton(panel, sections, inlineHost) {
    if (!Array.isArray(sections) || !sections.length) return;
    const accuracy = sections.find(section => section.id === 'accuracy')?.items?.[0]?.value;
    const button = element('button', '🎯 ' + (accuracy ?? '—'), 'bracket-stats-trigger');
    button.type = 'button';
    button.dataset.bracketFocus = 'statistics';
    if (inlineHost) {
      button.classList.add('bracket-stats-trigger-inline');
      button.textContent = copy('Podľa kôl', 'By round', 'Podle kol');
    }
    button.setAttribute('aria-haspopup', 'dialog');
    button.setAttribute('aria-label', copy('Štatistiky turnaja', 'Tournament statistics', 'Statistiky turnaje'));
    button.addEventListener('click', () => {
      const dialog = element('dialog', '', 'bracket-stats-dialog');
      dialog.setAttribute('aria-label', button.getAttribute('aria-label'));
      const close = element('button', '×', 'bracket-close');
      close.type = 'button';
      close.setAttribute('aria-label', copy('Zavrieť', 'Close', 'Zavřít'));
      close.addEventListener('click', () => dialog.close());
      dialog.append(close);
      const rounds = sections.find(section => section.id === 'rounds' && section.round_counts_version === 1);
      const ordered = rounds ? [rounds, ...sections.filter(section => section !== rounds)] : sections;
      for (const section of ordered) {
        const part = element('section');
        if (section === rounds) {
          part.append(element('h3', copy('Podľa kôl', 'By round', 'Podle kol')));
          appendRoundStats(part, section.items);
          dialog.append(part);
          continue;
        }
        part.append(element('h3', String(section.title ?? '')));
        const list = element('dl');
        for (const item of section.items || []) {
          const value = element('dd', String(item.value ?? '—'));
          if (item.hint) value.append(element('small', String(item.hint)));
          list.append(element('dt', String(item.label ?? '')), value);
        }
        part.append(list);
        dialog.append(part);
      }
      dialog.addEventListener('click', event => {
        if (event.target !== dialog) return;
        const box = dialog.getBoundingClientRect();
        if (event.clientX < box.left || event.clientX > box.right ||
            event.clientY < box.top || event.clientY > box.bottom) dialog.close();
      });
      dialog.addEventListener('close', () => { dialog.remove(); button.focus(); }, { once: true });
      panel.append(dialog);
      dialog.showModal();
    });
    (inlineHost || panel).append(button);
  }

  function render(view, tournaments, selectingTournament = false) {
    const oldTabs = view.root.querySelector('.bracket-tournaments');
    const tabsLeft = oldTabs?.scrollLeft || 0;
    const focusKey = selectingTournament ? 'tournament-' + selectedTournament :
      view.root.contains(document.activeElement) ? document.activeElement.dataset.bracketFocus : null;
    const restoreFocus = () => {
      if (focusKey) [...view.root.querySelectorAll('[data-bracket-focus]')]
        .find(node => node.dataset.bracketFocus === focusKey)?.focus({ preventScroll: true });
    };
    view.lines?.disconnect();
    view.navigation?.disconnect();
    view.root.replaceChildren();
    const current = tournaments.find(item => item.id === selectedTournament) || tournaments[0];
    if (!current) {
      view.root.append(element('p', (window.BlinqShortSystemNotice || (value => value))(copy('Dnes nie je dostupný žiadny pavúk.', 'No draws are available today.', 'Dnes není dostupný žádný pavouk.')), 'bracket-status'));
      return;
    }
    selectedTournament = current.id;
    const draw = current.draws.find(item => item.id === selectedDraw) ||
      current.draws.find(item => item.rounds.some(round => !qualifying(round))) || current.draws[0];
    const panel = element('div', '', 'bracket-panel');
    panel.id = 'bracket-active-tournament';
    panel.setAttribute('role', 'tabpanel');
    panel.tabIndex = 0;
    panel.dataset.bracketFocus = 'tournament-panel';
    const tabs = bracketTabs(view, tournaments, current, panel);
    view.root.append(tabs, panel);
    // Keep the clicked tab under the pointer. Only reveal the clipped edge
    // for keyboard navigation or a partially visible tournament.
    tabs.scrollLeft = tabsLeft;
    if (selectingTournament || !oldTabs) {
      const active = tabs.querySelector('[aria-selected="true"]');
      const frame = tabs.getBoundingClientRect();
      const box = active.getBoundingClientRect();
      if (box.left < frame.left) tabs.scrollLeft -= frame.left - box.left;
      else if (box.right > frame.right) tabs.scrollLeft += box.right - frame.right;
    }
    const summary = view.analysisAllowed !== false ? predictionSummary(current.prediction_summary) : null;
    if (summary) panel.append(summary);
    if (view.analysisAllowed !== false) {
      tournamentStatsButton(panel, current.tournament_stats, summary?.querySelector('.bracket-summary-actions'));
    }
    if (!draw) {
      panel.append(element('p', copy(
        'Žreb zatiaľ nie je dostupný.',
        'The draw is not available yet.',
        'Los zatím není dostupný.',
      ), 'bracket-status'));
      restoreFocus();
      return;
    }
    selectedDraw = draw.id;
    const positionKey = selectedTournament + '/' + selectedDraw;
    const uniqueRounds = new Set(draw.rounds.map(roundKey)).size === draw.rounds.length;
    const start = uniqueRounds ? firstRound(draw.rounds, roundStarts.get(positionKey)) : 0;
    const visibleRounds = draw.rounds.slice(start);
    if (view.position?.key !== positionKey) view.position = null;
    if (current.draws.length > 1) {
      const draws = current.draws.map((item, index) => ({
        ...item, name: item.name || copy('Žreb ', 'Draw ', 'Los ') + (index + 1),
      }));
      const controls = element('div', '', 'bracket-controls');
      controls.append(choice(copy('Žreb', 'Draw', 'Los'), draws, draw.id, id => {
        selectedDraw = id;
        view.position = null;
        render(view, tournaments);
        view.root.querySelector('select')?.focus();
      }));
      controls.querySelector('select').dataset.bracketFocus = 'draw-choice';
      panel.append(controls);
    }
    if (!draw.rounds.length) {
      panel.append(element('p', draw.partial ? copy(
        'Neúplný žreb · zápasy ešte neboli zverejnené.',
        'Partial draw · matches have not been published yet.',
        'Neúplný los · zápasy ještě nebyly zveřejněny.',
      ) : copy('Zápasy ešte neboli zverejnené.', 'Matches have not been published yet.', 'Zápasy ještě nebyly zveřejněny.'), 'bracket-status'));
      restoreFocus();
      return;
    }
    const qualificationOnly = draw.rounds.length === 1 && qualificationKeys.has(roundKey(draw.rounds[0]));
    const viewport = element('div', '', qualificationOnly ? 'bracket-viewport bracket-viewport--qualification' : 'bracket-viewport');
    viewport.tabIndex = 0;
    viewport.dataset.bracketFocus = 'viewport';
    viewport.setAttribute('role', 'region');
    viewport.setAttribute('aria-label', title());
    const columns = element('div', '', 'bracket-rounds');
    const matchCards = new Map();
    for (const [roundIndex, round] of visibleRounds.entries()) {
      const column = element('section', '', 'bracket-round');
      column.id = 'bracket-round-' + roundIndex;
      const heading = element('h2', roundName(round));
      heading.id = column.id + '-title';
      const count = round.matches.filter(match => !match.pending_slot).length;
      const badge = element('span', String(count), 'bracket-round-count');
      badge.setAttribute('aria-label', copy('Zverejnené zápasy: ', 'Published matches: ', 'Zveřejněné zápasy: ') + count);
      heading.append(badge);
      column.setAttribute('aria-labelledby', heading.id);
      column.append(heading);
      if (uniqueRounds && draw.rounds.length > 1) {
        column.classList.add('bracket-round-ranged');
        column.append(rangeChoice(round, draw.rounds, start, value => {
          roundStarts.set(positionKey, value);
          view.position = null;
          render(view, tournaments);
          const selects = [...view.root.querySelectorAll('.bracket-range select')];
          (selects.find(node => node.dataset.bracketFocus === 'range-' + roundKey(round)) || selects[0])?.focus({ preventScroll: true });
        }));
      }
      const cards = element('div', '', 'bracket-round-matches');
      for (const match of round.matches) {
        const card = element(match.pending_slot ? 'div' : 'button', '', 'bracket-match');
        if (match.pending_slot) {
          card.classList.add('bracket-match-pending');
        } else {
          card.type = 'button';
          card.setAttribute('aria-haspopup', 'dialog');
          card.addEventListener('click', () => {
            const comparison = comparisonFor(view, match);
            if (comparison) analysisPanel(card, match, comparison, view, current.id);
            else matchPanel(card, match, view.predictions, view.openDetail, view.analysisAllowed !== false);
          });
        }
        card.dataset.matchId = match.id || '';
        card.dataset.bracketFocus = 'match-' + (match.id || '');
        matchLines(card, match);
        const slot = element('div', '', 'bracket-match-slot');
        slot.dataset.matchId = match.id || '';
        if (match.pending_slot) slot.classList.add('bracket-slot-pending');
        const meta = element('div', '', 'bracket-match-meta');
        meta.append(element('span', match.pending_slot
          ? copy('Čaká na postupujúcich', 'Awaiting qualifiers', 'Čeká na postupující')
          : match.winner_id ? copy('Ukončené', 'Completed', 'Ukončeno') : copy('Zápas', 'Match'),
        match.winner_id ? 'bracket-match-state bracket-match-complete' : 'bracket-match-state'));
        const scheduledAt = match.analysis_context?.scheduled_at;
        if (!match.pending_slot && scheduledAt && Number.isFinite(Date.parse(scheduledAt))) {
          const date = new Date(scheduledAt);
          const time = element('time', new Intl.DateTimeFormat(document.documentElement.lang || 'sk', {
            day: 'numeric', month: 'numeric', hour: '2-digit', minute: '2-digit',
          }).format(date));
          time.dateTime = date.toISOString();
          time.title = date.toLocaleString(document.documentElement.lang || 'sk');
          meta.append(time);
        }
        slot.append(meta, card);
        if (view.analysisAllowed !== false) {
          const forecast = predictionBlock(match);
          if (forecast) slot.append(forecast);
        }
        if (comparisonFor(view, match)) {
          const analysis = element('button', copy('Analýza', 'Analysis', 'Analýza'), 'bracket-analysis-action');
          analysis.type = 'button';
          analysis.dataset.bracketFocus = 'analysis-' + (match.id || '');
          analysis.setAttribute('aria-haspopup', 'dialog');
          analysis.setAttribute('aria-label', analysis.textContent + ' · ' + match.players.map(player => player.name).join(' – '));
          analysis.addEventListener('click', () => {
            const comparison = comparisonFor(view, match);
            if (comparison) analysisPanel(analysis, match, comparison, view, current.id);
          });
          const actions = element('div', '', 'bracket-match-actions');
          actions.append(analysis);
          slot.append(actions);
        }
        cards.append(slot);
        if (match.id) matchCards.set(match.id, { card, slot, parentId: match.parent_id, roundIndex });
      }
      column.append(cards);
      columns.append(column);
    }
    viewport.append(columns);
    const toolbar = element('div', '', 'bracket-round-toolbar');
    if (columns.querySelector('.bracket-winner')) {
      toolbar.append(element('span', copy('Víťaz zápasu', 'Match winner', 'Vítěz zápasu'), 'bracket-legend'));
    }
    if (!qualificationOnly || toolbar.childElementCount) panel.append(toolbar);
    if (draw.partial) {
      panel.append(element('p', copy(
        'Neúplný žreb · zobrazené sú dostupné zápasy',
        'Partial draw · showing available matches',
        'Neúplný los · zobrazeny jsou dostupné zápasy',
      ), 'bracket-round-context bracket-partial'));
    }
    panel.append(viewport);
    // A flat qualification list has no cross-round connectors or nav target.
    // Keep the semantic round heading/count and the incomplete-draw note.
    view.lines = qualificationOnly ? null : connectMatches(columns, matchCards);
    view.navigation = qualificationOnly ? null : roundNavigation(view, toolbar, viewport, columns, visibleRounds);
    restoreFocus();
  }

  async function open(host, predictions = [], openDetail, comparison, flagIcon) {
    let view = activeView?.root.parentNode === host && activeView.root.isConnected ? activeView : null;
    if (!view) {
      activeView?.lines?.disconnect();
      activeView?.navigation?.disconnect();
      const root = element('div', '', 'bracket-view');
      const status = element('p', copy('Načítavam pavúky…', 'Loading draws…', 'Načítám pavouky…'), 'bracket-status');
      status.setAttribute('role', 'status');
      root.append(status);
      host.replaceChildren(root);
      view = { root, request: 0 };
      activeView = view;
    }
    const { root } = view;
    const request = ++view.request;
    view.predictions = Array.isArray(predictions) ? predictions : [];
    view.playerRows = new Map();
    for (const row of view.predictions) {
      if (!row || row.locked || row.blurred || row.redacted) continue;
      const event = String(row.event_id || row.id || '');
      if (!event) continue;
      for (const side of [1, 2]) {
        const key = 'player' + side;
        const p = row[key] || {};
        const name = String(p.name || row[key + '_name'] || '').trim().toLowerCase();
        if (!name) continue;
        const id = event + '/' + name;
        const meta = view.playerRows.get(id) || {};
        meta.country ||= p.country_code || p.country_code2 || p.country_code3 || row[key + '_country_code'] || row['p'+side+'_country_code'];
        meta.rank ||= p.rank || p.ranking || p.current_rank || row[key + '_rank'] || row['p'+side+'_rank'];
        view.playerRows.set(id, meta);
      }
    }
    view.flagIcon = flagIcon;
    view.openDetail = openDetail;
    view.comparison = view.analysisAllowed === false ? null : comparison;
    try {
      const data = await window.BlinqAuth.tournamentBrackets();
      if (activeView !== view || request !== view.request || !root.isConnected) return;
      if (data.schema !== 1 || !Array.isArray(data.tournaments)) throw new Error('Invalid bracket feed');
      for (const tournament of data.tournaments) {
        if (!tournament || !Array.isArray(tournament.draws)) throw new Error('Invalid tournament');
        for (const draw of tournament.draws) {
          if (!draw || !Array.isArray(draw.rounds) || draw.rounds.some(round => !round || !Array.isArray(round.matches) ||
            round.matches.some(match => !match || !Array.isArray(match.players) ||
              match.players.some(player => !player || typeof player !== 'object')))) throw new Error('Invalid draw');
        }
      }
      // Server decides per level (Admin → Zobrazenie → Analýza v pavúku).
      const preview = comparison?.preview?.();     // Admin sees the site as a level
      view.analysisAllowed = data.analysis_allowed !== false && preview?.analysis !== false;
      view.financialsAllowed = data.financials_allowed === true && preview?.financials !== false;
      view.comparison = view.analysisAllowed ? comparison : null;
      const tournaments = data.tournaments.slice().sort((a, b) =>
        Number(Boolean(b.draws.length)) - Number(Boolean(a.draws.length)) || String(a.name || '').localeCompare(String(b.name || '')));
      view.tournaments = tournaments;
      const dialog = root.querySelector('dialog[open]');
      if (dialog) {
        if (!view.analysisAllowed) {
          const privateMatchDetail = Boolean(dialog.querySelector('.bracket-forecast-details'));
          root.querySelectorAll('.bracket-match-actions, .bracket-stats-trigger, .bracket-forecast, .bracket-prediction-summary').forEach(node => node.remove());
          if (privateMatchDetail || dialog.matches('.bracket-analysis-panel, .bracket-stats-dialog')) {
            // close queues an event; revoke private DOM and stale deferred work
            // now instead of waiting for that later event to remove the dialog.
            view.pendingRender = null;
            dialog.close();
            dialog.remove();
            render(view, tournaments);
            root.querySelector('.bracket-panel')?.focus({ preventScroll: true });
            return;
          }
        }
        // Keep a comparison form intact during background refresh. Apply the
        // newest feed after closing; a server-side denial takes effect now.
        if (view.pendingRender !== dialog) {
          view.pendingRender = dialog;
          dialog.addEventListener('close', () => {
            if (view.pendingRender !== dialog) return;
            view.pendingRender = null;
            if (activeView === view && root.isConnected) {
              render(view, view.tournaments);
            }
          }, { once: true });
        }
        return;
      }
      view.pendingRender = null;
      render(view, tournaments);
    } catch {
      if (activeView === view && request === view.request && root.isConnected) {
        if (root.querySelector('dialog[open]')) return;
        view.pendingRender = null;
        view.lines?.disconnect();
        view.navigation?.disconnect();
        root.replaceChildren();
        const status = element('p', copy('Pavúky sú dočasne nedostupné.', 'Draws are temporarily unavailable.', 'Pavouci jsou dočasně nedostupní.'), 'bracket-status');
        status.setAttribute('role', 'status');
        const retry = element('button', copy('Skúsiť znova', 'Retry', 'Zkusit znovu'), 'btn btn-ghost');
        retry.type = 'button';
        retry.addEventListener('click', () => open(host, predictions, openDetail, comparison, flagIcon));
        root.append(status, retry);
      }
    }
  }

  window.BlinqBracket = { open };
})();
