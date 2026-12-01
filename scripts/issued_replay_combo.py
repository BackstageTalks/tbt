"""Offline, aggregate-only replay over already-normalized immutable publications.

This module never accesses data sources, emits recommendations, or writes history.
Probability products are independence estimates, not validated joint probabilities.
"""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from itertools import combinations
from math import comb, isfinite, log, prod, sqrt
from random import Random
from zoneinfo import ZoneInfo


_ZONE = ZoneInfo("Europe/Bratislava")
_MIN_SAMPLE = 30
_SECTIONS = {"top_daily", "prime", "value", "ace"}
_VARIANTS = (
    ("primary_top_locks_2", (2,), "winner"),
    ("primary_top_locks_3", (3,), "winner"),
    ("primary_top_locks_mix", (2, 3), "winner"),
    ("top_locks_plus_aces", (2, 3), "with_ace"),
    ("one_aces_two_legs", (2,), "ace_only"),
    ("one_aces_three_legs", (3,), "ace_only"),
    ("top_and_locks_required", (2, 3), "both"),
    *((f"calibrated_control_{n}", (n,), "control") for n in (2, 3, 4)),
    *((f"market_favorites_control_{n}", (n,), "favorites") for n in (2, 3, 4)),
)
_BUCKETS = tuple(f"{i * 5:02d}-{(i + 1) * 5:02d}" for i in range(20))
_LEG_LIMIT = 48
_ENUMERATION_LIMIT = 100_000
_CANDIDATE_LIMIT = 4_000
_SEARCH_LIMIT = 200_000
_SOURCES = ("model", "market_no_vig", "public_shrunk")


def _number(value):
    if type(value) not in (float, int):
        return None
    try:
        value = float(value)
    except OverflowError:
        return None
    return value if isfinite(value) else None


def _prob(value):
    value = _number(value)
    return value if value is not None and 0 <= value <= 1 else None


def _price(value):
    value = _number(value)
    return value if value is not None and 1 < value <= 100 else None


def _time(value):
    return isinstance(value, datetime) and value.utcoffset() == timedelta(0)


def _identity(value):
    return isinstance(value, str) and bool(value.strip()) or type(value) is int and value > 0


def _day(value):
    if not isinstance(value, str):
        return None
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None
    return day if day.isoformat() == value else None


def _cut(day):
    return datetime.combine(day, time(6, 1), tzinfo=_ZONE).astimezone(timezone.utc)


def _row(raw):
    """Validate replay-critical timestamps even after the caller joins evidence."""
    if not isinstance(raw, dict):
        return None
    section, market, day = raw.get("section"), raw.get("market"), _day(raw.get("day"))
    issued, captured = raw.get("issued"), raw.get("market_captured")
    scheduled, actual = raw.get("scheduled"), raw.get("actual_start")
    odds = _price(raw.get("odds"))
    proof = raw.get("evidence")
    if (not isinstance(section, str) or section not in _SECTIONS or day is None
            or not isinstance(proof, dict) or type(proof.get("schema")) is not int or proof["schema"] != 2
            or odds is None or not all(_identity(raw.get(k)) for k in ("event_id", "selection_id"))
            or not all(map(_time, (issued, captured, scheduled, actual)))
            or not captured <= issued < min(actual, scheduled)):
        return None
    contract, line, side = raw.get("price_contract"), _number(raw.get("line")), raw.get("side")
    if section == "ace":
        if market != "aces" or contract != "player_total_ou" or line is None or line < 0 or side not in ("over", "under"):
            return None
        segment = f"aces_{side}"
    else:
        if market != "match_winner":
            return None
        contract, line, side, segment = None, None, None, "match_winner"
    other = _price(raw.get("other_odds"))
    settled = raw.get("settled_at")
    # Even a terminal settlement is not a usable calibration witness if its
    # immutable availability time does not follow the observed match start.
    settled = settled if _time(settled) and settled > actual else None
    outcome = raw.get("outcome")
    outcome = outcome if outcome in ("win", "loss", "void") else "pending"
    if settled is None:
        outcome = "pending"
    tournament = raw.get("tournament_id")
    version = proof.get("model_version")
    return {
        "day": day, "section": section, "event": str(raw["event_id"]),
        "key": (str(raw["event_id"]), str(raw["selection_id"]), market, contract, line, side),
        "segment": segment, "version": version if _identity(version) else None,
        "tournament": str(tournament) if _identity(tournament) else None,
        "odds": odds, "issued": issued, "scheduled": scheduled, "actual": actual, "settled": settled,
        "outcome": outcome, "nominal": {
            "model": _prob(raw.get("model_probability")),
            "market_no_vig": float(Decimal(str(other)) / (Decimal(str(other)) + Decimal(str(odds))))
            if other is not None else None,
            "public_shrunk": _prob(raw.get("blinq_probability")),
            "rank": _prob(raw.get("rank_probability")),
        },
    }


def _bucket(p):
    return min(19, int(Decimal(str(p)) * 20))


def _dedup(rows):
    by_key = defaultdict(list)
    for row in rows:
        by_key[row["key"]].append(row)
    result = []
    for group in by_key.values():
        winner = min(group, key=lambda row: row["issued"])
        tied = [row for row in group if row["issued"] == winner["issued"]]
        # Across sections the exact same leg may be published simultaneously.
        # Conflicting immutable copies do not get resolved from their outcomes.
        if any(any(row[k] != winner[k] for k in (
                "day", "odds", "scheduled", "actual", "nominal", "version", "tournament")) for row in tied):
            continue
        kept = dict(winner, sections=frozenset(row["section"] for row in tied))
        # Late settlement disagreement can suppress scoring, never the
        # original nomination. The conservative availability is the latest
        # confirmation if every duplicate copy reports the same endpoint.
        if len({row["outcome"] for row in tied}) > 1 or any(row["settled"] is None for row in tied):
            kept.update(outcome="pending", settled=None)
        else:
            kept["settled"] = max(row["settled"] for row in tied)
        result.append(kept)
    return sorted(result, key=lambda r: (r["day"], r["issued"], str(r["key"])))


def _fit_prior(rows, day, as_of):
    bins = defaultdict(Counter)
    for row in rows:
        if (row["day"] >= day or row["settled"] is None or row["settled"] >= as_of
                or row["outcome"] not in ("win", "loss")):
            continue
        for source, p in row["nominal"].items():
            if p is not None and (source == "market_no_vig" or row["version"] is not None):
                version = None if source == "market_no_vig" else row["version"]
                bins[row["segment"], version, source, _bucket(p)][row["outcome"]] += 1
    return bins


def _calibrate(row, source, bins):
    p = row["nominal"][source]
    if p is None or source != "market_no_vig" and row["version"] is None:
        return None
    version = None if source == "market_no_vig" else row["version"]
    evidence = bins.get((row["segment"], version, source, _bucket(p)))
    n = sum(evidence.values()) if evidence else 0
    if n < _MIN_SAMPLE:
        return None
    # Laplace smoothing uses no later rows or nominal ranking score as prior.
    return (evidence["win"] + 1) / (n + 2)


def _wilson(wins, n):
    z = 1.959963984540054
    p = wins / n
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    width = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n) / (1 + z * z / n)
    return {"lower": max(0., center - width), "upper": min(1., center + width)}


def _score(pairs):
    n = len(pairs)
    wins = sum(o for _, o in pairs)
    out = dict(n=n, wins=wins, mean_probability=None, hit_rate=None, wilson_95=None, brier=None, log_loss=None)
    if n < _MIN_SAMPLE:
        return out
    def clipped(p):
        return min(1 - 1e-12, max(1e-12, p))
    out.update(
        mean_probability=sum(p for p, _ in pairs) / n, hit_rate=wins / n, wilson_95=_wilson(wins, n),
        brier=sum((p - o) ** 2 for p, o in pairs) / n,
        log_loss=-sum(log(clipped(p if o else 1 - p)) for p, o in pairs) / n,
    )
    return out


def _calibration_comparison(rows, keys):
    # Every source reported in a comparison is scored on the same eligible rows.
    common = [(p, y) for p, y in rows if all(p.get(key) is not None for key in keys)]
    high = [(p, y) for p, y in common if p["model"] >= .75]
    out = {"common_n": len(common), "common_model_p_ge_075_n": len(high), "sources": {}}
    for key in keys:
        series = [(p[key], y) for p, y in common]
        grouped = [[] for _ in _BUCKETS]
        for p, y in series:
            grouped[_bucket(p)].append((p, y))
        out["sources"][key] = {
            "overall": _score(series), "on_common_model_p_ge_075": _score([(p[key], y) for p, y in high]),
            "probability_bands_pct": {name: _score(bucket) for name, bucket in zip(_BUCKETS, grouped)},
        }
    return out


def _nomination_p(row):
    # Aces O/U has a frozen model-side p, but no public shrunk winner score.
    source = "public_shrunk" if row["segment"] == "match_winner" else "model"
    return row["calibrated"][source]


def _pool(rows, cut):
    offered = [r for r in rows if r["issued"] < cut < min(r["scheduled"], r["actual"])]
    tournament = [r for r in offered if r["tournament"] is not None]
    calibrated = [r for r in tournament if _nomination_p(r) is not None]
    return calibrated, len(offered), len(tournament)


def _candidates(pool, sizes, policy):
    winner_sections = {"top_daily", "prime", "value"} if policy in ("control", "favorites") else {"top_daily", "prime"}
    allow_ace = policy in ("with_ace", "ace_only")
    rows = [r for r in pool if r["sections"] & winner_sections or allow_ace and "ace" in r["sections"]]
    if policy == "favorites":
        rows = [r for r in rows if 1.20 <= r["odds"] <= 1.50
                and r["nominal"]["market_no_vig"] is not None and r["nominal"]["market_no_vig"] >= .5]
    if len(rows) > _LEG_LIMIT or sum(comb(len(rows), size) for size in sizes) > _ENUMERATION_LIMIT:
        return None
    index = {value: i for i, value in enumerate(sorted({r["event"] for r in rows}))}
    choices = []
    for size in sizes:
        for legs in combinations(rows, size):
            if len({r["event"] for r in legs}) != size or len({r["tournament"] for r in legs}) != size:
                continue
            aces = sum("ace" in r["sections"] for r in legs)
            if aces > 1 or policy == "ace_only" and aces != 1:
                continue
            if policy == "both" and not any("top_daily" in a["sections"] and "prime" in b["sections"]
                                           for a in legs for b in legs if a is not b):
                continue
            p = prod(_nomination_p(r) for r in legs)
            if p < .50:
                continue
            price = prod(Decimal(str(r["odds"])) for r in legs)
            if not Decimal("1.80") <= price <= Decimal("2.20"):
                continue
            mask = sum(1 << index[r["event"]] for r in legs)
            choices.append((p, float(price), mask, legs))
            if len(choices) > _CANDIDATE_LIMIT:
                return None
    return sorted(choices, key=lambda c: (-c[0], tuple(str(r["key"]) for r in c[3])))


def _portfolio(choices):
    if choices is None:
        return None
    best, quality, visited = (), 0., 0

    def search(start, selected, mask, score):
        nonlocal best, quality, visited
        if (len(selected), score) > (len(best), quality):
            best, quality = selected, score
        slots = 3 - len(selected)
        if not slots:
            return
        for i in range(start, len(choices)):
            visited += 1
            if visited > _SEARCH_LIMIT:
                raise OverflowError
            n = min(slots, len(choices) - i)
            optimistic = score + sum(c[0] for c in choices[i:i + n])
            if len(selected) + n < len(best) or len(selected) + n == len(best) and optimistic <= quality:
                break
            c = choices[i]
            if not c[2] & mask:
                search(i + 1, (*selected, c), mask | c[2], score + c[0])

    try:
        search(0, (), 0, 0.)
    except OverflowError:
        return None
    return best


def _ticket(combo):
    p, original, _, legs = combo
    outcomes = [r["outcome"] for r in legs]
    if "pending" in outcomes:
        return "pending", p, original, None, None, False
    active = [r for r in legs if r["outcome"] != "void"]
    if not active:
        return "void", p, original, None, None, False
    adjusted = prod(r["odds"] for r in active)
    won = "loss" not in outcomes
    return ("win" if won else "loss"), p, original, adjusted, (adjusted - 1. if won else -1.), len(active) == len(legs)


def _intervals(per_day):
    if len(per_day) < 2:
        return None
    rng = Random(6029)
    samples = [[], []]
    for _ in range(400):
        days = rng.choices(per_day, k=len(per_day))
        n = sum(d[0] for d in days)
        samples[0].append(sum(d[1] for d in days) / n)
        samples[1].append(sum(d[2] for d in days) / n)
    ordered = [sorted(vals) for vals in samples]
    return {name: {"lower": vals[10], "upper": vals[389]}
            for name, vals in zip(("hit_rate", "flat_roi"), ordered)}


def _portfolio_stats(used):
    state = Counter(ticket[0] for _, ticket in used)
    decided = [(day, t) for day, t in used if t[0] in ("win", "loss")]
    n = len(decided)
    out = {
        "nominated": len(used), "win": state["win"], "loss": state["loss"],
        "void": state["void"], "pending": state["pending"], "decided": n,
        "repriced_decided": sum(not t[5] for _, t in decided),
        "sufficient_sample": n >= _MIN_SAMPLE,
        "mean_original_odds": None, "mean_effective_odds": None, "flat_roi": None, "hit_rate": None,
        "daily_bootstrap_95": None,
        "full_nonvoid_probability_comparison": _score([(t[1], int(t[0] == "win")) for _, t in decided if t[5]]),
    }
    if n >= _MIN_SAMPLE:
        per_day = defaultdict(lambda: [0, 0, 0.])
        for day, t in decided:
            per_day[day][0] += 1
            per_day[day][1] += t[0] == "win"
            per_day[day][2] += t[4]
        out.update(
            mean_original_odds=sum(t[2] for _, t in used) / len(used),
            mean_effective_odds=sum(t[3] for _, t in decided) / n,
            flat_roi=sum(t[4] for _, t in decided) / n, hit_rate=state["win"] / n,
            daily_bootstrap_95=_intervals(list(per_day.values())),
        )
    return out


def combo_report(rows, *, covered_days=None):
    """Return fixed-key aggregate evidence; never infer empty missing archive days.

    A row is trusted to be an immutable issued record only after normalization by
    the caller. Missing start/price witnesses suppress it; missing settlement
    availability makes its outcome pending. Provide only explicitly proved complete
    offer dates as internal capacity denominators. Missing dates do not become
    zero-capacity days; row-level calibration is available without those dates.
    """
    raw = list(rows)
    validated = [row for item in raw if (row := _row(item)) is not None]
    rows = _dedup(validated)
    proved_by_input = covered_days is not None
    reported_days = sorted({_day(value) for value in covered_days or ()} - {None})
    by_day, by_segment = defaultdict(list), defaultdict(list)
    for row in rows:
        by_day[row["day"]].append(row)
    covered = set(reported_days)
    # Row-level score completeness does not prove a complete day's offer.
    # This still allows matched-row calibration without claiming capacity.
    calibration_days = covered if proved_by_input else set(by_day)
    for day in sorted(covered | set(by_day)):
        if not by_day[day]:
            continue
        nomination_cut = _cut(day)
        # Scoring a forecast uses a freeze before the day's first issue, not
        # material learned between that issue and the later nomination time.
        fold_cut = min(nomination_cut, min(row["issued"] for row in by_day[day]))
        eval_bins = _fit_prior(rows, day, fold_cut)
        nom_bins = eval_bins if fold_cut == nomination_cut or day not in covered else _fit_prior(rows, day, nomination_cut)
        for row in by_day[day]:
            row["calibrated"] = {source: _calibrate(row, source, nom_bins) for source in (*_SOURCES, "rank")}
            if day in calibration_days and row["outcome"] in ("win", "loss"):
                forward = {source: _calibrate(row, source, eval_bins) for source in (*_SOURCES, "rank")}
                by_segment[row["segment"]].append((row["nominal"], forward, int(row["outcome"] == "win")))
    calibration = {}
    for segment in ("match_winner", "aces_over", "aces_under"):
        triples = by_segment[segment]
        keys = _SOURCES if segment == "match_winner" else ("model", "market_no_vig")
        nominal, forward = [(n, y) for n, _, y in triples], [(c, y) for _, c, y in triples]
        calibration[segment] = {
            "nominal": _calibration_comparison(nominal, keys),
            "chronological": _calibration_comparison(forward, keys),
            "model_only_nominal": _calibration_comparison(nominal, ("model",)),
            "model_only_chronological": _calibration_comparison(forward, ("model",)),
            "frozen_rank_calibrated_only": _calibration_comparison(forward, (*keys, "rank")),
        }
    variants = {}
    pools = {day: _pool(by_day[day], _cut(day)) for day in reported_days}
    for name, sizes, policy in _VARIANTS:
        histogram, zero_reasons, all_tickets = Counter(), Counter(), []
        by_size = {size: [] for size in sizes}
        excluded_days = 0
        for day in reported_days:
            pool, offered_n, known_n = pools[day]
            portfolio = _portfolio(_candidates(pool, sizes, policy))
            if portfolio is None:
                excluded_days += 1
                continue
            histogram[len(portfolio)] += 1
            if not portfolio:
                zero_reasons[
                    "no_asof_rows" if not offered_n else "no_stable_tournament" if not known_n
                    else "no_calibrated_legs" if not pool else "no_qualifying_portfolio"
                ] += 1
            for combo in portfolio:
                record = (day, _ticket(combo))
                all_tickets.append(record)
                by_size[len(combo[3])].append(record)
        variants[name] = {
            "days_with_n": {str(n): histogram[n] for n in range(4)},
            "zero_reason_days": {reason: zero_reasons[reason] for reason in (
                "no_asof_rows", "no_stable_tournament", "no_calibrated_legs", "no_qualifying_portfolio")},
            "search_limit_days_not_scored": excluded_days,
            "all": _portfolio_stats(all_tickets),
            "by_legs": {str(size): _portfolio_stats(tickets) for size, tickets in by_size.items()},
        }
    return {
        "schema": 1,
        "basis": {
            "bratislava_local_cut_hour": 6, "bratislava_local_cut_minute": 1, "odds_lower": 1.80, "odds_upper": 2.20,
            "minimum_independence_estimate": .50, "minimum_reportable_sample": _MIN_SAMPLE,
            "rank_used_for_nomination": False, "joint_probability_is_estimate": True,
        },
        "coverage": {
            "input_records": len(raw), "proved_records": len(validated), "unique_contracts": len(rows),
            "missing_actual_start": sum(isinstance(item, dict) and not _time(item.get("actual_start")) for item in raw),
            "missing_settlement_availability": sum(r["settled"] is None for r in rows),
            "missing_model_version": sum(r["version"] is None for r in rows),
            "missing_tournament": sum(r["tournament"] is None for r in rows),
            "missing_model_probability": sum(r["nominal"]["model"] is None for r in rows),
            "missing_public_probability": sum(r["nominal"]["public_shrunk"] is None for r in rows),
            "missing_market_pair": sum(r["nominal"]["market_no_vig"] is None for r in rows),
            "missing_frozen_rank": sum(r["nominal"]["rank"] is None for r in rows),
            "covered_days": len(reported_days), "observed_issue_days": len(by_day),
            "explicit_covered_days_provided": proved_by_input,
        },
        "calibration": calibration,
        "portfolio": variants,
    }


# Literal egress allowlist; never infer public keys from normalized evidence.
COMBO_AGGREGATE_FIELDS = frozenset("""
0 1 2 3 4
00-05 05-10 10-15 15-20 20-25 25-30 30-35 35-40 40-45 45-50
50-55 55-60 60-65 65-70 70-75 75-80 80-85 85-90 90-95 95-100
aces_over aces_under all basis bratislava_local_cut_hour bratislava_local_cut_minute
brier by_legs calibrated_control_2 calibrated_control_3 calibrated_control_4
calibration chronological common_model_p_ge_075_n common_n coverage covered_days
daily_bootstrap_95 days_with_n decided explicit_covered_days_provided flat_roi
frozen_rank_calibrated_only full_nonvoid_probability_comparison hit_rate input_records
joint_probability_is_estimate log_loss loss lower market_favorites_control_2
market_favorites_control_3 market_favorites_control_4 market_no_vig match_winner
mean_effective_odds mean_original_odds mean_probability minimum_independence_estimate
minimum_reportable_sample missing_actual_start missing_frozen_rank missing_market_pair missing_model_probability
missing_model_version missing_public_probability missing_settlement_availability missing_tournament
model model_only_chronological model_only_nominal n no_asof_rows no_calibrated_legs
no_qualifying_portfolio no_stable_tournament nominal nominated observed_issue_days
odds_lower odds_upper on_common_model_p_ge_075 one_aces_three_legs one_aces_two_legs
overall pending portfolio primary_top_locks_2 primary_top_locks_3 primary_top_locks_mix
probability_bands_pct proved_records public_shrunk rank rank_used_for_nomination
repriced_decided schema search_limit_days_not_scored sources sufficient_sample
top_and_locks_required top_locks_plus_aces unique_contracts upper void wilson_95 win wins zero_reason_days
""".split())
