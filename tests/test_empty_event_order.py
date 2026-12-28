from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone

from empty_event_order import EMPTY, PROBE, EmptyEventOrder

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
