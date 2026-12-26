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


def test_probe_round_robin_and_no_global_unlock(match_factory):
    # Three misses for every event. The first 20 probes cover 20 events,
    # even when the ordinary order has many rows from each one.
    events = [str(n) for n in range(100, 125)]
    stored = [_match(match_factory, f"s{event}-{n}", event=event, answer=False)
              for event in events for n in range(3)]
    rows = [_match(match_factory, f"{event}-{n}", event=event)
            for event in events for n in range(3)]
    order = EmptyEventOrder(rows, stored, NOW)
    answers = dict.fromkeys((m.match_id for m in rows), False)
    answers["100-0"] = True
    assert _ask(order, answers) == [f"{event}-0" for event in events[:PROBE]] + ["100-1", "100-2"]
    assert order.probe_yielded == PROBE
    assert order.recovered_yielded == 2
    assert order.deferred_asked == PROBE + 2
    assert order.not_asked == len(rows) - PROBE - 2


def test_recovered_event_does_not_override_other_day_blocker(match_factory):
    day1 = NOW - timedelta(days=90)
    day2 = day1 + timedelta(days=1)
    stored = [_match(match_factory, f"s{n}", when=day1, answer=False) for n in range(3)]
    stored += [_match(match_factory, f"t{n}", when=day2, answer=False) for n in range(3)]
    rows = [_match(match_factory, f"a{n}", when=day1) for n in range(20)]
    rows += [_match(match_factory, f"b{n}", when=day2) for n in range(5)]
    order = EmptyEventOrder(rows, stored, NOW)
    answers = dict.fromkeys((m.match_id for m in rows), False)
    answers["a0"] = True
    assert _ask(order, answers) == [f"a{n}" for n in range(20)]
    assert order.not_asked == 5 and order.recovered_yielded == 0


def test_recovery_does_not_open_another_event_month(match_factory):
    first = NOW - timedelta(days=90)
    second = first - timedelta(days=31)
    stored = [_match(match_factory, f"s{n}", when=first, answer=False) for n in range(3)]
    rows = [_match(match_factory, f"a{n}", when=first) for n in range(25)]
    rows += [_match(match_factory, f"b{n}", when=second) for n in range(25)]
    order = EmptyEventOrder(rows, stored, NOW)
    answers = dict.fromkeys((m.match_id for m in rows), False)
    answers["a0"] = True
    asked = _ask(order, answers)
    assert asked[:20] == [f"{side}{n}" for n in range(10) for side in ("a", "b")]
    assert asked[20:] == [f"a{n}" for n in range(10,25)]
    assert order.probe_yielded == PROBE and order.recovered_yielded == 15
    assert order.not_asked == 15


def test_small_deferred_queue_and_stale_positive_not_a_new_hit(match_factory):
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
    rows = [_match(match_factory, f"a{n}") for n in range(7)]
    order = EmptyEventOrder(rows, stored, NOW)
    assert _ask(order, dict.fromkeys((m.match_id for m in rows), False)) == [m.match_id for m in rows]
    assert (order.probe_yielded, order.recovered_yielded, order.not_asked) == (7, 0, 0)
    # A caller may bail out or reuse an existing marker. It is not a new
    # positive observation that can unlock the unproven tail.
    rows = [_match(match_factory, "already", answer=True)] + [_match(match_factory, f"x{n}") for n in range(25)]
    order = EmptyEventOrder(rows, stored, NOW)
    assert len(list(order)) == PROBE
    assert (order.recovered_yielded, order.not_asked) == (0, len(rows)-PROBE)
