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

    # A hit opens its own event, until three empty answers in a row close it again.
    order = EmptyEventOrder([_match(match_factory, name) for name in names], stored, NOW)
    assert _ask(order, {**dict.fromkeys(names, False), "e5": True}) == names[:9]
    assert (order.deferred_asked, order.not_asked) == (9, 51)


def test_a_hit_does_not_open_unrelated_events(match_factory):
    """26 Dec 2026: 6,472 known-empty matches waited behind the sample; one hit would have opened all of them."""
    fresh = [_match(match_factory, f"{e}-{n}", event=f"ev{e}") for e in range(100) for n in range(10)]
    stored = [_match(match_factory, f"s{e}-{n}", event=f"ev{e}", answer=False) for e in range(100) for n in range(3)]
    answers = {m.match_id: m.match_id.startswith("4-") for m in fresh}
    order = EmptyEventOrder(fresh, stored, NOW)
    asked = _ask(order, answers)
    # Different events are sampled, the event with statistics is read whole, then 20 more empties end the run.
    assert asked[:4] == ["0-0", "1-0", "2-0", "3-0"] and asked[4:14] == [f"4-{n}" for n in range(10)]
    assert asked[14:] == [f"{e}-0" for e in range(5, 25)]
    assert (order.deferred, order.deferred_asked, order.not_asked) == (1000, 34, 966)


def test_another_year_of_the_event_stays_closed(match_factory):
    old = [_match(match_factory, f"o{n}", when=NOW - timedelta(days=800)) for n in range(4)]
    new = [_match(match_factory, f"n{n}") for n in range(30)]
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
    answers = {**{m.match_id: True for m in old}, **{m.match_id: False for m in new}}
    asked = _ask(EmptyEventOrder([*new, *old], stored, NOW), answers)
    assert asked[:5] == ["n0", "o0", "o1", "o2", "o3"] and len(asked) == 25


def test_new_matches_are_asked_before_every_known_empty_one(match_factory):
    known = [_match(match_factory, f"k{n}") for n in range(30)]
    new = [_match(match_factory, f"n{n}", event="new", when=NOW - timedelta(days=1900)) for n in range(5)]
    stored = [_match(match_factory, f"s{n}", answer=False) for n in range(3)]
    answers = {**{m.match_id: False for m in known}, **{m.match_id: True for m in new}}
    assert _ask(EmptyEventOrder([*known, *new], stored, NOW), answers)[:5] == [m.match_id for m in new]
