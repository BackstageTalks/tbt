from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from empty_event_order import EMPTY, PROBE, EmptyEventOrder, priority_year, selected_priority_year, utc_year

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


def _match(match_factory, name, *, when=NOW - timedelta(days=90), event="7", answer=None):
    marker = {} if answer is None else {"_tbt_statistics": (
        {"status": "available"} if answer else {"status": "unavailable", "reason": EMPTY})}
    return replace(match_factory(name, "1", "2", "1"), scheduled_at=when, tournament="M15 X",
                   tournament_id=event, round_name="Qualification", tournament_level="ITF Men",
                   provider_payload=marker)


def _ask(order, answers):
    asked = []
    for match in order:
        asked.append(match.match_id)
        match.provider_payload = _answered(answers[match.match_id])
    return asked


def _answered(found):
    return {"_tbt_statistics": {"status": "available"} if found else {"status": "unavailable", "reason": EMPTY}}


def test_rest_of_an_empty_day_goes_last_and_nothing_is_dropped(match_factory):
    empty = [_match(match_factory, f"e{n}") for n in range(5)]
    good = [_match(match_factory, f"g{n}", event="8") for n in range(3)]
    order = EmptyEventOrder([*empty, *good], [], NOW)
    asked = _ask(order, {**{m.match_id: False for m in empty}, **{m.match_id: True for m in good}})
    assert asked == ["e0", "e1", "g0", "g1", "g2", "e2", "e3", "e4"]
    assert order.deferred == order.deferred_asked == 3


def test_one_hit_keeps_the_event_and_stored_answers_count(match_factory):
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(2)]
    fresh = [_match(match_factory, "x"), _match(match_factory, "y", event="8")]
    assert _ask(EmptyEventOrder(fresh, stored, NOW), {"x": False, "y": True}) == ["y", "x"]
    stored.append(_match(match_factory, "hit", answer=True))
    assert _ask(EmptyEventOrder(fresh, stored, NOW), {"x": False, "y": True}) == ["x", "y"]


def test_recent_matches_are_never_deferred(match_factory):
    recent = NOW - timedelta(days=2)
    stored = [_match(match_factory, f"s{n}", when=recent, answer=False) for n in range(50)]
    fresh = [_match(match_factory, "x", when=recent), _match(match_factory, "y", when=recent)]
    order = EmptyEventOrder(fresh, stored, NOW)
    assert _ask(order, {"x": False, "y": False}) == ["x", "y"] and order.deferred == 0


def test_hopeless_rest_is_only_sampled_until_a_sample_has_statistics(match_factory):
    names = [f"e{n}" for n in range(60)]
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
    order = EmptyEventOrder([_match(match_factory, name) for name in names], stored, NOW)
    assert _ask(order, dict.fromkeys(names, False)) == names[:PROBE]
    assert (order.deferred, order.deferred_asked, order.not_asked) == (60, PROBE, 60 - PROBE)

    order = EmptyEventOrder([_match(match_factory, name) for name in names], stored, NOW)
    assert _ask(order, {**dict.fromkeys(names, False), "e5": True}) == names
    assert order.not_asked == 0


def test_discovery_spreads_across_days_and_recovers_only_matching_day(match_factory):
    rows = []
    stored = []
    for day in range(25):
        when = NOW - timedelta(days=90 + day)
        stored.extend(_match(match_factory, f"s{day}-{i}", when=when, answer=False) for i in range(2))
        rows.extend(_match(match_factory, f"{day}-{i}", when=when) for i in range(40))
    order = EmptyEventOrder(rows, stored, NOW)
    asked = _ask(order, {m.match_id: m.match_id == "0-0" for m in rows})
    assert asked == [f"{i}-0" for i in range(PROBE)] + [f"0-{i}" for i in range(1, 40)]
    assert order.not_asked == 941
    assert (order.probe_yielded, order.recovered_yielded) == (PROBE, 39)
    assert order.probe_yielded + order.recovered_yielded == order.deferred_asked


def _night_row(match_factory, name, tour, year, event, *, answer=None):
    return replace(_match(match_factory, name, when=datetime(year, 1, 15, 12, tzinfo=timezone.utc),
                          event=event, answer=answer), tour=tour,
                   tournament="Open", tournament_level=f"{tour.upper()} 250", round_name="1")


def test_night_discovery_is_bounded_and_balances_tour_year_before_event_days(match_factory):
    # Synthetic reproduction of skewed ordinary priority: >20 old ATP event
    # days first, while both tours and multiple seasons have deferred candidates.
    cohorts = (("atp", 2022), ("wta", 2021), ("atp", 2026), ("wta", 2026))
    rows, stored = [], []
    for tour, year in cohorts:
        for i in range(25):
            event = f"{tour}-{year}-{i}"
            rows.append(_night_row(match_factory, event, tour, year, event))
            stored.extend(_night_row(match_factory, f"{event}-s{j}", tour, year, event, answer=False)
                          for j in range(2))
    names = {m.match_id: False for m in rows}
    old = EmptyEventOrder(rows, stored, NOW)
    assert _ask(old, names) == [m.match_id for m in rows[:PROBE]]
    # New instances are needed: the first replay changed the provider markers.
    rows = [replace(m, provider_payload={}) for m in rows]
    order = EmptyEventOrder(rows, stored, NOW, diverse_night_probe=True)
    asked = _ask(order, names)
    assert len(asked) == len(set(asked)) == PROBE
    assert asked[:4] == ["atp-2026-0", "wta-2026-0", "atp-2022-0", "wta-2021-0"]
    assert order.discovery_yielded_by_cohort == Counter({f"{t}:{y}": 5 for t, y in cohorts})
    assert order.not_asked == len(rows) - PROBE


def test_night_discovery_prefers_less_tested_event_day_and_only_releases_proven_day(match_factory):
    def row(name, event, *, answer=None, day=15):
        return replace(_night_row(match_factory, name, "atp", 2022, event, answer=answer),
                       scheduled_at=datetime(2022, 1, day, 12, tzinfo=timezone.utc))
    stored = [row("weak-a", "weak", answer=False), row("weak-b", "weak", answer=False)]
    stored += [row(f"strong-{i}", "strong", answer=False) for i in range(8)]
    stored += [row(f"weak-next-{i}", "weak", answer=False, day=16) for i in range(2)]
    rows = [row(f"strong-c{i}", "strong") for i in range(30)]
    rows += [row(f"weak-next-c{i}", "weak", day=16) for i in range(30)]
    rows += [row(f"weak-c{i}", "weak") for i in range(30)]
    answers = dict.fromkeys((m.match_id for m in rows), False)
    answers["weak-c0"] = True
    order = EmptyEventOrder(rows, stored, NOW, diverse_night_probe=True)
    asked = _ask(order, answers)
    assert asked[:3] == ["weak-next-c0", "weak-c0", "strong-c0"]
    assert len(asked) == PROBE + 29
    assert asked[-29:] == [f"weak-c{i}" for i in range(1, 30)]
    assert order.not_asked == len(rows) - len(asked)
    assert order.discovery_yielded_by_cohort == {"atp:2022": PROBE}


def test_night_discovery_keeps_regular_priority_and_does_not_change_ordinary_queue(match_factory):
    regular = [_night_row(match_factory, f"r{i}", "atp", 2021, f"r{i}") for i in range(24)]
    itf = [_match(match_factory, f"i{i}", when=datetime(2026, 8, 1, 12, tzinfo=timezone.utc),
                  event=f"i{i}") for i in range(24)]
    ordinary = [_night_row(match_factory, "ordinary", "wta", 2026, "ordinary")]
    stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
              for m in regular + itf for j in range(2)]
    rows = itf + regular + ordinary
    result = EmptyEventOrder(rows, stored, NOW, diverse_night_probe=True)
    asked = _ask(result, {m.match_id: m.match_id == "ordinary" for m in rows})
    assert asked == ["ordinary", *[m.match_id for m in regular[:PROBE]]]


def test_itf_prioritizes_proven_day_within_gap_size(match_factory):
    from scripts.download_tennis_history import auto_statistics_order

    old = _match(match_factory, "old")
    old.stats = {}
    unknown = replace(old, match_id="unknown", scheduled_at=old.scheduled_at + timedelta(days=1))
    recent = replace(old, match_id="fresh", scheduled_at=NOW - timedelta(days=1))
    near = replace(unknown, match_id="near", stats={"p1_service_points_won": .6})
    order = EmptyEventOrder([], [_match(match_factory, "hit", answer=True)], NOW)
    rows = [unknown, old, recent, near]
    assert list(auto_statistics_order(rows, set(), NOW)) == [near, recent, unknown, old]
    assert list(auto_statistics_order(rows, set(), NOW, day_hit=order.has_day_hit)) == [
        near, recent, old, unknown]


def test_unchanged_old_empty_marker_is_not_a_new_miss(match_factory):
    rows = [_match(match_factory, str(i), answer=False) for i in range(25)]
    order = EmptyEventOrder(rows, rows, NOW, stop_empty_day=True)
    assert len(list(order)) == PROBE
    assert not order.empty_prefix_stop and not order.skipped_same_day


def test_an_empty_answer_right_after_the_match_does_not_close_its_day(match_factory):
    def stored(after):
        rows = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
        for row in rows:
            row.provider_payload["_tbt_statistics"]["fetched_at"] = (row.scheduled_at + after).isoformat()
        return rows
    fresh = [_match(match_factory, "x"), _match(match_factory, "y", event="8")]
    answers = {"x": True, "y": True}
    assert _ask(EmptyEventOrder(fresh, stored(timedelta(hours=3)), NOW), answers) == ["x", "y"]
    fresh = [_match(match_factory, "x"), _match(match_factory, "y", event="8")]
    assert _ask(EmptyEventOrder(fresh, stored(timedelta(days=8)), NOW), answers) == ["y", "x"]


def test_daytime_current_year_discovery_cannot_be_blocked_by_old_empty_prefix(match_factory):
    # The observed daytime 5-empty prefix could stop before either 2026 tour.
    old = [_night_row(match_factory, f"old{i}", "atp", 2022, f"old{i}") for i in range(25)]
    newer = [_night_row(match_factory, f"{tour}-{i}", tour, 2026, f"{tour}-{i}")
             for tour in ("atp", "wta") for i in range(8)]
    stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
              for m in old + newer for j in range(2)]
    baseline = EmptyEventOrder(old + newer, stored, NOW, stop_empty_day=True)
    answers = dict.fromkeys((m.match_id for m in old + newer), False)
    assert _ask(baseline, answers) == [m.match_id for m in old[:5]]
    rows = [replace(m, provider_payload={}) for m in old + newer]
    order = EmptyEventOrder(rows, stored, NOW, stop_empty_day=True,
                            diverse_night_probe=True, preferred_year=2026)
    asked = _ask(order, answers)
    assert asked == ["atp-0", "wta-0", "atp-1", "wta-1", "atp-2"]
    assert order.empty_prefix_stop and order.probe_yielded == 5
    assert order.not_asked == len(rows) - 5
    assert order.discovery_yielded_by_cohort == {"atp:2026": 3, "wta:2026": 2}


def test_current_year_probe_releases_only_positive_exact_day_and_keeps_cooldown(match_factory):
    old = [_night_row(match_factory, f"old{i}", "atp", 2022, f"old{i}") for i in range(10)]
    atp = [_night_row(match_factory, f"a{i}", "atp", 2026, "a") for i in range(3)]
    wta = [_night_row(match_factory, f"w{i}", "wta", 2026, "w") for i in range(3)]
    itf = [_match(match_factory, f"i{i}", when=datetime(2026, 8, 1, 12, tzinfo=timezone.utc),
                  event="i") for i in range(3)]
    cooling = [_night_row(match_factory, "cool", "atp", 2026, "cool")]
    all_rows = old + atp + wta + itf + cooling
    stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
              for m in old + atp[:1] + wta[:1] + itf[:1] for j in range(2)]
    # Three recently confirmed empty answers for a mature exact event/day.
    for j in range(3):
        m = replace(cooling[0], match_id=f"cool-s{j}", provider_payload=_answered(False))
        m.provider_payload["_tbt_statistics"]["fetched_at"] = (NOW - timedelta(days=1)).isoformat()
        stored.append(m)
    order = EmptyEventOrder(all_rows, stored, NOW, stop_empty_day=True,
                            diverse_night_probe=True, preferred_year=2026)
    order.policy = object()  # existing verified-yield cooldown is enabled
    answers = dict.fromkeys((m.match_id for m in all_rows), False)
    answers.update(w0=True, w1=True, w2=True)
    asked = _ask(order, answers)
    assert asked[:2] == ["a0", "w0"]
    assert asked.index("old0") < asked.index("i0")
    assert asked[-2:] == ["w1", "w2"]
    assert not ({"a1", "a2", "i1", "i2", "cool"} & set(asked))
    assert order.cooldown_held == 1
    assert order.recovered_yielded == 2 and order.probe_yielded <= PROBE
    assert order.not_asked == len(all_rows) - len(asked)


def test_priority_season_rollover_and_config_validation(match_factory):
    import pytest
    from scripts.download_tennis_history import auto_statistics_order
    now = datetime(2027, 1, 1, 1, tzinfo=timezone.utc)
    assert priority_year(now) == 2027
    assert priority_year(now, "2026") == 2026
    for phase in ("day", "night"):
        assert selected_priority_year(now, phase, explicit_backfill=False, followup=False) == 2027
        assert selected_priority_year(now, phase, explicit_backfill=True, followup=False) is None
        assert selected_priority_year(now, phase, explicit_backfill=False, followup=True) is None
    assert selected_priority_year(now, "morning", explicit_backfill=False, followup=False) is None
    for bad in ("2026.0", " 2026", "0", "9999", "２０２６"):
        with pytest.raises(ValueError):
            priority_year(now, bad)
    old = _night_row(match_factory, "old", "atp", 2022, "old")
    new = replace(_night_row(match_factory, "new", "wta", 2026, "new"),
                  player1_id="9", player2_id="10")
    assert list(auto_statistics_order([old, new], {"1"}, NOW)) == [old, new]
    assert list(auto_statistics_order([old, new], {"1"}, NOW, preferred_year=2026)) == [new, old]
    boundary = replace(new, scheduled_at=datetime(2027, 1, 1, 1,
                        tzinfo=timezone(timedelta(hours=2))))
    assert utc_year(boundary) == 2026


def test_current_year_itf_cannot_consume_probes_before_older_regular(match_factory):
    from types import SimpleNamespace
    from itf_enrichment_budget import ItfEnrichmentBudget, ItfEnrichmentCapReached
    from tbt.tour_scope import match_is_itf_like

    # No current-year regular candidates. The old implementation placed all
    # current ITF probes before older regular work; a denial consumed all
    # discovery slots without provider calls, and a zero cap stopped at once.
    def rows():
        regular = [_night_row(match_factory, f"r{i}", "atp", 2022, f"r{i}") for i in range(25)]
        itf = [_match(match_factory, f"i{i}", when=datetime(2026, 8, 1, 12, tzinfo=timezone.utc),
                      event=f"i{i}") for i in range(25)]
        stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
                  for m in regular + itf for j in range(2)]
        return itf + regular, stored

    for itf_denied, maximum in ((True, PROBE), (False, 0)):
        candidates, stored = rows()
        order = EmptyEventOrder(candidates, stored, NOW, stop_empty_day=True,
                                diverse_night_probe=True, preferred_year=2026)
        provider = SimpleNamespace(request_count=0, request_limit=PROBE)
        budget = ItfEnrichmentBudget(maximum)
        asked = []
        # Real caller branches: the denial skips ITF; the per-run ITF cap
        # terminates. Neither must be reached before regular discovery.
        for match in order:
            if itf_denied and match_is_itf_like(match):
                continue
            try:
                with budget.for_candidate(provider, match):
                    asked.append(match.match_id)
                    provider.request_count += 1
                    match.provider_payload = _answered(False)
            except ItfEnrichmentCapReached:
                break
        assert asked == [f"r{i}" for i in range(5)]
        assert provider.request_count == 5 and budget.requests == 0
        assert order.probe_yielded == 5 and order.empty_prefix_stop
        assert order.not_asked == len(candidates) - 5


def test_ordinary_itf_cap_does_not_preempt_positive_regular_deferred_probes(match_factory):
    from types import SimpleNamespace
    from scripts.download_tennis_history import _continue_regular_after_itf_cap
    from itf_enrichment_budget import ItfEnrichmentBudget, ItfEnrichmentCapReached
    from tbt.providers.budget import RequestBudgetExceeded
    from tbt.tour_scope import match_is_itf_like

    # Regular rows have already been deferred by a mature empty day; current ITF
    # rows are ordinary, so they are yielded BEFORE the regular deferred phase.
    def run(maximum, total, deadline_after=None):
        regular = [_night_row(match_factory, f"r{i}", "atp", 2022, f"r{i}") for i in range(25)]
        itf = [_match(match_factory, f"i{i}", when=datetime(2026, 8, 1, 12, tzinfo=timezone.utc),
                      event=f"i{i}") for i in range(25)]
        stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
                  for m in regular for j in range(2)]
        order = EmptyEventOrder(regular + itf, stored, NOW, stop_empty_day=True,
                                diverse_night_probe=True, preferred_year=2026)
        provider = SimpleNamespace(request_count=0, request_limit=total)
        budget = ItfEnrichmentBudget(maximum)
        asked = []
        denied = False
        stopped = None
        try:
            for match in order:
                if denied and match_is_itf_like(match):
                    continue
                try:
                    with budget.for_candidate(provider, match):
                        if deadline_after is not None and provider.request_count >= deadline_after:
                            raise RequestBudgetExceeded("Provider deadline reached")
                        if provider.request_count >= provider.request_limit:
                            raise RequestBudgetExceeded("Per-run request limit exhausted")
                        provider.request_count += 1
                        asked.append(match.match_id)
                        match.provider_payload = _answered(match.match_id == "r0")
                except ItfEnrichmentCapReached:
                    if _continue_regular_after_itf_cap(True, order, match):
                        denied = True
                        continue
                    break
        except RequestBudgetExceeded as exc:
            stopped = str(exc)
        assert provider.request_limit == total
        return asked, budget.requests, order, stopped, denied

    for maximum in (0, 1):
        asked, paid_itf, order, stopped, denied = run(maximum, 50)
        assert denied and not stopped and paid_itf == maximum
        assert asked == [f"i{i}" for i in range(maximum)] + [f"r{i}" for i in range(PROBE)]
        assert order.probe_yielded == PROBE  # positive regular probe keeps discovery open

        # The global cap still stops the caller even after the local ITF cap
        # was deferred, and the original provider limit is restored.
        asked, paid_itf, _order, stopped, denied = run(maximum, 3)
        assert stopped == "Per-run request limit exhausted" and denied and paid_itf == maximum
        assert asked == [f"i{i}" for i in range(maximum)] + [f"r{i}" for i in range(3 - maximum)]

        asked, paid_itf, _order, stopped, denied = run(maximum, 50, deadline_after=maximum + 1)
        assert stopped == "Provider deadline reached" and denied and paid_itf == maximum
        assert asked == [f"i{i}" for i in range(maximum)] + ["r0"]

    example = _match(match_factory, "itf")
    ordinary = EmptyEventOrder([], [], NOW, preferred_year=2026)
    legacy = EmptyEventOrder([], [], NOW)
    assert not _continue_regular_after_itf_cap(False, ordinary, example)
    assert not _continue_regular_after_itf_cap(True, legacy, example)
    assert not _continue_regular_after_itf_cap(True, None, example)
    assert not _continue_regular_after_itf_cap(True, ordinary, _night_row(
        match_factory, "regular", "atp", 2026, "regular"))


def test_cohort_diagnostics_count_actual_deferred_and_probe_pool_without_ids(match_factory):
    cooled = _night_row(match_factory, "cooled-c", "atp", 2026, "cooled")
    regular = _night_row(match_factory, "regular-c", "atp", 2026, "regular")
    old = _night_row(match_factory, "old-c", "wta", 2025, "old")
    itf = replace(_match(match_factory, "itf-c", event="itf"), tour="wta",
                  tournament_level="ITF Women")
    ordinary = _night_row(match_factory, "ordinary-c", "atp", 2026, "ordinary")
    marker = {"_tbt_statistics": {"status": "unavailable", "reason": EMPTY,
                                "fetched_at": (NOW - timedelta(days=1)).isoformat()}}
    stored = [replace(cooled, match_id=f"cooled-s{i}", provider_payload=marker) for i in range(3)]
    stored += [replace(row, match_id=f"{row.match_id}-s{i}", provider_payload=_answered(False))
               for row in (regular, old, itf) for i in range(2)]
    candidates = [cooled, regular, old, itf, ordinary]
    order = EmptyEventOrder(candidates, stored, NOW, diverse_night_probe=True,
                            stop_empty_day=True, preferred_year=2026)
    order.policy = object()
    seen = _ask(order, {row.match_id: row is ordinary for row in candidates})
    assert seen == ["ordinary-c", "regular-c", "old-c", "itf-c"]
    result = order.cohort_diagnostics()
    assert result["eligible_complete"] and result["ordinary_scan_complete"]
    assert result["probe_pool_classification_complete"]
    cohorts = result["by_utc_year_tour_lane"]
    assert cohorts["2026:atp:regular"] == {
        "eligible": 3, "scanned": 3, "deferred": 2, "cooled": 1,
        "prior_empty_probe_eligible": 1, "discovery_yielded": 1, "recovered_yielded": 0}
    assert cohorts["2025:wta:regular"]["prior_empty_probe_eligible"] == 1
    assert cohorts["2026:wta:itf"]["prior_empty_probe_eligible"] == 1
    assert sum(c["deferred"] for c in cohorts.values()) == order.deferred
    assert sum(c["cooled"] for c in cohorts.values()) == order.cooldown_held
    assert sum(c["discovery_yielded"] for c in cohorts.values()) == order.probe_yielded


def test_cohort_diagnostics_partial_scan_is_explicit_and_year_is_utc(match_factory):
    deferred = _night_row(match_factory, "deferred", "atp", 2026, "deferred")
    ordinary = replace(_night_row(match_factory, "ordinary", "wta", 2026, "ordinary"),
                       scheduled_at=datetime(2026, 1, 1, 0, 30,
                                             tzinfo=timezone(timedelta(hours=2))))
    untouched = _night_row(match_factory, "untouched", "wta", 2026, "untouched")
    stored = [replace(deferred, match_id=f"stored-{i}", provider_payload=_answered(False))
              for i in range(2)]
    order = EmptyEventOrder([deferred, ordinary, untouched], stored, NOW,
                            diverse_night_probe=True, preferred_year=2026)
    iterator = iter(order)
    assert next(iterator) is ordinary
    result = order.cohort_diagnostics()
    assert result["eligible_complete"]
    assert not result["ordinary_scan_complete"]
    assert not result["probe_pool_classification_complete"]
    cohorts = result["by_utc_year_tour_lane"]
    assert cohorts["2026:atp:regular"]["deferred"] == 1
    assert cohorts["2025:wta:regular"]["scanned"] == 1
    assert cohorts["2026:wta:regular"]["eligible"] == 1
    assert cohorts["2026:wta:regular"]["scanned"] == 0
    assert sum(c["prior_empty_probe_eligible"] for c in cohorts.values()) == 0
    iterator.close()


def test_target_regular_discovery_precedes_productive_old_itf_and_shares_cap(match_factory):
    target = [_night_row(match_factory, f"target{i}", "atp", 2021, f"target{i}") for i in range(25)]
    productive = [_match(match_factory, f"old{i}", when=datetime(2019, 8, 1, 12, tzinfo=timezone.utc),
                         event="old") for i in range(30)]
    fallback_deferred = [_match(match_factory, f"old-deferred{i}", when=datetime(2019, 9, 2, 12, tzinfo=timezone.utc),
                                event=f"old-deferred{i}") for i in range(30)]
    stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
              for m in target + fallback_deferred for j in range(2)]
    rows = target + productive + fallback_deferred
    answers = {m.match_id: m in productive for m in rows}
    baseline = EmptyEventOrder(rows, stored, NOW, diverse_night_probe=True, preferred_year=2026)
    assert next(iter(baseline)).match_id == "old0"
    order = EmptyEventOrder(rows, stored, NOW, diverse_night_probe=True,
                            preferred_year=2026, target_regular_floor=2020)
    asked = []
    for m in order:
        asked.append(m.match_id)
        assert order.is_deferred_trial is (m in target)
        m.provider_payload = _answered(answers[m.match_id])
    assert asked[:PROBE] == [m.match_id for m in target[:PROBE]]
    assert asked[PROBE:] == [m.match_id for m in productive]
    assert len(asked) == len(set(asked))
    assert order.probe_yielded == PROBE and order.not_asked == 35
    assert order.target_discovery_before_fallback


def test_target_regular_probe_respects_cooling_and_exact_day_recovery(match_factory):
    target = [_night_row(match_factory, f"target{i}", "atp", 2021, "target") for i in range(4)]
    cool = _night_row(match_factory, "cool", "atp", 2022, "cool")
    old = _match(match_factory, "old", when=datetime(2019,8,1,12,tzinfo=timezone.utc), event="old")
    stored = [replace(target[0], match_id=f"target-s{i}", provider_payload=_answered(False))
              for i in range(2)]
    for i in range(3):
        m = replace(cool, match_id=f"cool-s{i}", provider_payload=_answered(False))
        m.provider_payload["_tbt_statistics"]["fetched_at"] = (NOW-timedelta(days=1)).isoformat()
        stored.append(m)
    order = EmptyEventOrder([*target,cool,old],stored,NOW,diverse_night_probe=True,
                            stop_empty_day=True,preferred_year=2026,target_regular_floor=2020)
    order.policy = object()
    asked = _ask(order, {m.match_id:True for m in [*target,cool,old]})
    assert asked == [*[m.match_id for m in target], "old"]
    assert order.probe_yielded == 1 and order.recovered_yielded == 3 and order.cooldown_held == 1


def test_target_regular_queue_priority_preserves_selected_season_and_live_order(match_factory):
    from scripts.download_tennis_history import auto_statistics_order
    live = _night_row(match_factory,"live","atp",2026,"live")
    live = replace(live,scheduled_at=NOW-timedelta(days=1))
    recent = _night_row(match_factory,"recent","wta",2026,"recent")
    target = _night_row(match_factory,"target","atp",2020,"target")
    old = _night_row(match_factory,"old","atp",2019,"old")
    old = replace(old,player1_id="active")
    itf = _match(match_factory,"itf")
    rows=[old,itf,target,recent,live]
    ordinary=list(auto_statistics_order(rows,{"active"},NOW,preferred_year=2026))
    assert ordinary.index(old)<ordinary.index(target)
    result=list(auto_statistics_order(rows,{"active"},NOW,preferred_year=2026,target_regular_floor=2020))
    assert [m.match_id for m in result]==["live","recent","target","old","itf"]


def test_target_boundary_does_not_charge_probe_spend_to_first_fallback_tour(match_factory):
    from scripts.download_tennis_history import auto_statistics_order
    target = [_night_row(match_factory,f"target{i}","atp",2021,f"target{i}") for i in range(5)]
    older = [_night_row(match_factory,f"{tour}{i}",tour,2019,f"{tour}{i}")
             for tour in ("atp","wta") for i in range(3)]
    stored = [replace(m, match_id=f"{m.match_id}-s{j}", provider_payload=_answered(False))
              for m in target for j in range(2)]
    count = 0
    queue = auto_statistics_order(target+older,set(),NOW,request_count=lambda:count,
                                  preferred_year=2026,target_regular_floor=2020,emit_target_boundary=True)
    order = EmptyEventOrder(queue,stored,NOW,diverse_night_probe=True,
                            preferred_year=2026,target_regular_floor=2020)
    asked=[]
    for m in order:
        count += 1
        asked.append(m.match_id)
        m.provider_payload=_answered(True)
    assert asked[:5]==[m.match_id for m in target]
    assert asked[5:]==["atp0","wta0","atp1","wta1","atp2","wta2"]
    assert order.probe_yielded==5 and count==11


def test_target_five_empty_distinct_days_stop_entire_run_discovery(match_factory):
    target = [_night_row(match_factory,f"target{i}","atp",2021,f"target{i}") for i in range(5)]
    fallback = [_night_row(match_factory,f"old{i}","atp",2019,f"old{i}") for i in range(10)]
    stored = [replace(m,match_id=f"{m.match_id}-s{j}",provider_payload=_answered(False))
              for m in target+fallback for j in range(2)]
    order=EmptyEventOrder(target+fallback,stored,NOW,diverse_night_probe=True,
                          stop_empty_day=True,preferred_year=2026,target_regular_floor=2020)
    asked=_ask(order,{m.match_id:False for m in target+fallback})
    assert asked==[m.match_id for m in target]
    assert order.probe_yielded==5 and order.empty_prefix_stop and order.not_asked==10


def test_target_positive_probe_prevents_fallback_empty_prefix_reset(match_factory):
    target = [_night_row(match_factory,"target","atp",2021,"target")]
    fallback = [_night_row(match_factory,f"old{i}","atp",2019,f"old{i}") for i in range(25)]
    stored = [replace(m,match_id=f"{m.match_id}-s{j}",provider_payload=_answered(False))
              for m in target+fallback for j in range(2)]
    order=EmptyEventOrder(target+fallback,stored,NOW,diverse_night_probe=True,
                          stop_empty_day=True,preferred_year=2026,target_regular_floor=2020)
    asked=_ask(order,{m.match_id:m in target for m in target+fallback})
    assert asked==["target",*[m.match_id for m in fallback[:PROBE-1]]]
    assert order.probe_yielded==PROBE and not order.empty_prefix_stop and order.not_asked==6


def test_lazy_target_queue_without_boundary_fails_before_fallback(match_factory):
    import unittest
    target=_night_row(match_factory,"target","atp",2021,"target")
    fallback=_night_row(match_factory,"fallback","atp",2019,"fallback")
    stored=[replace(target,match_id=f"stored{i}",provider_payload=_answered(False)) for i in range(2)]
    order=EmptyEventOrder(iter([target,fallback]),stored,NOW,target_regular_floor=2020)
    with unittest.TestCase().assertRaisesRegex(ValueError,"Missing target fallback boundary"):
        next(iter(order))
    assert order.probe_yielded==0
