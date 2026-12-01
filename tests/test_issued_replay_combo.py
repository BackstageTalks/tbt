import json
from datetime import date, timedelta
from unittest import TestCase

from issued_replay_combo import (
    COMBO_AGGREGATE_FIELDS, _cut, _portfolio, _portfolio_stats, _ticket, combo_report,
)


START = date(2026, 10, 1)
TARGET = START + timedelta(days=1)


def issue(day, marker, *, odds=1.4, section="top_daily", outcome="win", tournament=None, **changes):
    cut = _cut(day)
    return {
        "day": day.isoformat(), "section": section, "event_id": "PRIVATE-event-" + marker,
        "selection_id": "PRIVATE-selection-" + marker,
        "market": "aces" if section == "ace" else "match_winner",
        "tournament_id": tournament or "PRIVATE-tournament-" + marker,
        "odds": odds, "other_odds": None if section == "ace" else round(odds * 3, 3),
        "price_contract": "player_total_ou" if section == "ace" else None,
        "line": 6.5 if section == "ace" else None, "side": "over" if section == "ace" else None,
        "issued": cut - timedelta(seconds=30), "market_captured": cut - timedelta(minutes=4),
        "scheduled": cut + timedelta(hours=4), "actual_start": cut + timedelta(hours=4),
        "settled_at": cut + timedelta(hours=6), "outcome": outcome,
        "model_probability": .86, "blinq_probability": None if section == "ace" else .85,
        "rank_probability": None, "evidence": {"schema": 2, "model_version": "PRIVATE-VERSION"},
        "provider": "PRIVATE-PROVIDER", "book": "PRIVATE-BOOK",
        "provider_event_id": "PRIVATE-provider-event-" + marker, **changes,
    }


def training(section="top_daily", size=32):
    return [issue(START, f"{section}-train-{i}", section=section) for i in range(size)]


def report(rows, day=TARGET):
    return combo_report(rows, covered_days=[day.isoformat()])


def assert_public_aggregate(value):
    if isinstance(value, dict):
        assert set(value) <= COMBO_AGGREGATE_FIELDS
        for child in value.values():
            assert_public_aggregate(child)
    else:
        assert value is None or type(value) in (int, float, bool), type(value)


class ComboReplay(TestCase):
    def test_calendar_absence_never_becomes_a_zero_day(self):
        rows = training()
        observed = combo_report(rows)
        self.assertEqual(observed["coverage"]["observed_issue_days"], 1)
        self.assertEqual(observed["coverage"]["covered_days"], 0)
        self.assertEqual(observed["portfolio"]["primary_top_locks_2"]["days_with_n"],
                         {"0": 0, "1": 0, "2": 0, "3": 0})
        self.assertEqual(observed["calibration"]["match_winner"]["nominal"]["common_n"], 32)
        covered = report(rows)
        self.assertEqual(covered["portfolio"]["primary_top_locks_2"]["zero_reason_days"]["no_asof_rows"], 1)

    def test_calibration_only_knows_prior_settlements_before_cut(self):
        late = issue(START, "time-tie", settled_at=_cut(TARGET))
        future = [issue(TARGET, "first", odds=1.2), issue(TARGET, "second", odds=1.5, section="prime")]
        before = report(training(size=29) + [late] + future)
        self.assertEqual(before["portfolio"]["primary_top_locks_2"]["days_with_n"]["0"], 1)
        self.assertEqual(before["portfolio"]["primary_top_locks_2"]["zero_reason_days"]["no_calibrated_legs"], 1)
        late["settled_at"] -= timedelta(microseconds=1)
        after = report(training(size=29) + [late] + future)
        self.assertEqual(after["portfolio"]["primary_top_locks_2"]["days_with_n"]["1"], 1)
        self.assertEqual(after["portfolio"]["primary_top_locks_2"]["all"]["hit_rate"], None)
        self.assertEqual(after["calibration"]["match_winner"]["chronological"]["common_n"], 0,
                         "Settlement between the first issue and 06:01 is known for nominations only")
        late["settled_at"] = future[0]["issued"] - timedelta(microseconds=1)
        final = report(training(size=29) + [late] + future)
        self.assertEqual(final["calibration"]["match_winner"]["chronological"]["common_n"], 2)

    def test_three_distinct_combos_are_frozen_at_0601_and_not_filled(self):
        fixed = [issue(TARGET, f"day-{i}", odds=1.25 if i % 2 else 1.6,
                       section="prime" if i % 2 else "top_daily") for i in range(6)]
        excluded = [
            issue(TARGET, "late", issued=_cut(TARGET)),
            issue(TARGET, "unknown-tournament", tournament_id=None),
            issue(TARGET, "unknown-start", actual_start=None),
            issue(TARGET, "started", issued=_cut(TARGET) - timedelta(seconds=50),
                  actual_start=_cut(TARGET) - timedelta(seconds=20)),
        ]
        out = report(training() + fixed + excluded)
        res = out["portfolio"]["primary_top_locks_2"]
        self.assertEqual(res["days_with_n"], {"0": 0, "1": 0, "2": 0, "3": 1})
        self.assertEqual(res["all"]["nominated"], 3)
        self.assertEqual(out["coverage"]["missing_actual_start"], 1)
        # Later settlement changes the evaluation, never the number nominated.
        fixed[0]["outcome"] = "loss"
        fixed[1]["settled_at"] = None
        settled = report(training() + list(reversed(fixed)) + excluded)["portfolio"]["primary_top_locks_2"]
        self.assertEqual(settled["days_with_n"], res["days_with_n"])
        self.assertEqual(settled["all"]["pending"], 1)

    def test_unknown_or_shared_tournament_cannot_be_used(self):
        rows = training() + [
            issue(TARGET, "a", tournament="same-edition"),
            issue(TARGET, "b", tournament="same-edition"),
            issue(TARGET, "c", tournament_id=None),
        ]
        out = report(rows)
        self.assertEqual(out["portfolio"]["primary_top_locks_2"]["all"]["nominated"], 0)
        self.assertEqual(out["coverage"]["missing_tournament"], 1)

    def test_aces_use_only_the_real_side_model_probability_when_pair_absent(self):
        rows = training() + training("ace")
        rows += [issue(TARGET, "w", odds=1.4), issue(TARGET, "a", odds=1.4, section="ace")]
        rows += [issue(TARGET, "wrong-ace", odds=1.4, section="ace", price_contract="predicted_line")]
        out = report(rows)
        self.assertEqual(out["portfolio"]["primary_top_locks_2"]["all"]["nominated"], 0)
        self.assertEqual(out["portfolio"]["one_aces_two_legs"]["all"]["nominated"], 1)
        ace = out["calibration"]["aces_over"]
        self.assertEqual(ace["model_only_nominal"]["common_n"], 1)
        self.assertEqual(ace["model_only_chronological"]["common_n"], 1)
        self.assertEqual(ace["chronological"]["common_n"], 0, "never invent the other side")
        self.assertEqual(out["calibration"]["match_winner"]["frozen_rank_calibrated_only"]["common_n"], 0)

    def test_unqualified_rank_or_model_versions_never_fill_missing_calibration(self):
        rows = training() + [
            issue(TARGET, "new-model", evidence={"schema": 2, "model_version": "different"}, rank_probability=.99),
            issue(TARGET, "unproved", evidence={"schema": 1}, rank_probability=.99),
            issue(TARGET, "public-absent", blinq_probability=None, rank_probability=.99),
        ]
        result = report(rows)
        self.assertEqual(result["portfolio"]["primary_top_locks_2"]["all"]["nominated"], 0)
        self.assertEqual(result["calibration"]["match_winner"]["frozen_rank_calibrated_only"]["common_n"], 0)

    def test_future_conflicting_duplicate_settlement_does_not_change_nomination(self):
        first = issue(TARGET, "same")
        paired = issue(TARGET, "other")
        other_section = dict(first, section="prime", outcome="loss")
        out = report(training() + [first, paired, other_section])
        stats = out["portfolio"]["primary_top_locks_2"]["all"]
        self.assertEqual(stats["nominated"], 1)
        self.assertEqual(stats["pending"], 1)
        self.assertEqual(stats["decided"], 0)

    def test_frozen_rank_is_calibrated_separately_on_identical_rows(self):
        older = [dict(row, rank_probability=.81) for row in training()]
        now = [issue(TARGET, f"rank-{i}", rank_probability=.81,
                     outcome="win" if i < 16 else "loss") for i in range(32)]
        out = report(older + now)
        c = out["calibration"]["match_winner"]["frozen_rank_calibrated_only"]
        self.assertEqual(c["common_n"], 32)
        self.assertEqual({source["overall"]["n"] for source in c["sources"].values()}, {32})
        self.assertAlmostEqual(c["sources"]["rank"]["overall"]["mean_probability"], 33 / 34)
        self.assertFalse(out["basis"]["rank_used_for_nomination"])

    def test_search_budget_does_not_turn_uncalculated_days_into_zero_days(self):
        now = [issue(TARGET, f"big-{i}") for i in range(49)]
        variant = report(training() + now)["portfolio"]["primary_top_locks_2"]
        self.assertEqual(variant["search_limit_days_not_scored"], 1)
        self.assertEqual(sum(variant["days_with_n"].values()), 0)

    def test_exact_packing_beats_greedy_ties_and_reprices_void_after_nomination(self):
        choices = [(.95, 2, 0b0011, ()), (.9, 2, 0b0101, ()), (.8, 2, 0b1010, ())]
        self.assertEqual([x[2] for x in _portfolio(choices)], [0b0101, 0b1010])
        settled = _ticket((.8, 2., 3, [{"odds": 1.5, "outcome": "win"}, {"odds": 1.35, "outcome": "void"}]))
        self.assertEqual(settled, ("win", .8, 2., 1.5, .5, False))
        zero = _ticket((.8, 2., 3, [{"odds": 1.5, "outcome": "void"}, {"odds": 1.35, "outcome": "void"}]))
        self.assertEqual(zero[0], "void")
        self.assertEqual(zero[4], None)
        stats = _portfolio_stats([(START + timedelta(days=i), settled) for i in range(30)] + [(START, zero)])
        self.assertEqual(stats["flat_roi"], .5)
        self.assertEqual(stats["hit_rate"], 1)
        self.assertEqual(stats["decided"], 30)
        self.assertEqual(stats["full_nonvoid_probability_comparison"]["n"], 0)
        self.assertEqual(stats["daily_bootstrap_95"]["flat_roi"], {"lower": .5, "upper": .5})
        assert_public_aggregate(stats)

    def test_report_egress_has_no_raw_strings_or_arbitrary_keys(self):
        out = report(training() + [issue(TARGET, "SECRET"), issue(TARGET, "COVERED")])
        assert_public_aggregate(out)
        serialized = json.dumps(out, allow_nan=False)
        for disallowed in ("PRIVATE", "SECRET", "COVERED", START.isoformat(), TARGET.isoformat()):
            self.assertNotIn(disallowed, serialized)
