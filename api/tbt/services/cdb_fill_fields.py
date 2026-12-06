"""CDB-fill post-match field registry and conservative key-based extraction.

The serving model's existing rate names are not renamed or reinterpreted.
New count fields use _won_n / _total_n; set fields preserve the canonical
p1_/p2_ prefix so MatchRecord.swapped() continues to work.
This module is pure: no provider, storage, clock or publishing operations.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import math
import re

TOLERANCE = 0.005
SIDES = ("p1", "p2")
WEIGHTS = {"aces": 1.0, "df": 1.0, "serve": 1.0, "return": 1.0,
           "bp": 0.8, "games": 0.5, "streak": 0.5, "score": 0.5}


@dataclass(frozen=True)
class Field:
    group: str
    report: str
    unit: str


REGISTRY = {}
KEYS = {}


def _register(keys, name, group, report, *, ratio=False, legacy_total=None):
    """Provider key aliases are explicit, not UI labels or array positions."""
    for key in keys:
        if key in KEYS:
            raise ValueError("Duplicate provider-key mapping")
        KEYS[key] = (name, group, ratio, legacy_total)
    metrics = {name: "ratio" if ratio else "count"}
    if ratio:
        metrics.update({name + "_won_n": "count", name + "_total_n": "count"})
        if legacy_total:
            metrics[legacy_total] = "count"
    for side in SIDES:
        for period in ("", "set1_", "set2_", "set3_", "set4_", "set5_"):
            for metric, unit in metrics.items():
                REGISTRY[f"{side}_{period}{metric}"] = Field(group, report, unit)


_register(("ace", "aces"), "aces", "aces", "aces")
_register(("doublefault", "doublefaults", "doublefaulterrors"), "double_faults", "df", "df")
_register(("firstserveaccuracy",), "first_serve_in", "serve_return", "serve", ratio=True)
_register(("firstservepoints", "firstservepointswon", "1stservepointswon",
           "1stservepoints", "firstservepointsaccuracy"), "first_serve_win",
          "serve_return", "serve", ratio=True)
_register(("secondservepoints", "secondservepointswon", "2ndservepointswon",
           "2ndservepoints", "secondservepointsaccuracy"), "second_serve_win",
          "serve_return", "serve", ratio=True)
_register(("servicepointswon", "servicepoints"), "service_points_won",
          "serve_return", "serve", ratio=True, legacy_total="service_points_total")
_register(("returnpointswon", "returnpoints"), "return_points_won",
          "serve_return", "return", ratio=True, legacy_total="return_points_total")
_register(("firstreturnpoints", "firstreturnpointswon"), "first_return_win",
          "serve_return", "return", ratio=True)
_register(("secondreturnpoints", "secondreturnpointswon"), "second_return_win",
          "serve_return", "return", ratio=True)
_register(("breakpointssaved",), "break_point_serve_win", "bp", "bp", ratio=True)
_register(("breakpointsconverted", "breakpointsscored"), "break_point_return_win",
          "bp", "bp", ratio=True)
_register(("servicegames", "servicegamesplayed"), "service_games_played_n", "games", "games")
_register(("servicegameswon",), "service_games_won_n", "games", "games")
_register(("returngameswon", "receivergameswon"), "return_games_won_n", "games", "games")
_register(("totalgameswon", "gameswon"), "games_won", "games", "games")
_register(("maxpointsinrow", "maximumpointsinrow"), "max_points_in_row_n", "streak", "streak")
_register(("maxgamesinrow", "maximumgamesinrow"), "max_games_in_row_n", "streak", "streak")
# Existing canonical breakpoint alias is still a fraction, never a raw count.
for side in SIDES:
    for period in ("", "set1_", "set2_", "set3_", "set4_", "set5_"):
        REGISTRY[f"{side}_{period}break_points_won"] = Field("bp", "bp", "ratio")
    REGISTRY[f"{side}_return_break_points_converted_count"] = Field("bp", "bp", "count")

# Explicit raw counts from native ALL/SET keys, not percentages.
RAW = {"servicepointsscored": ("service_points_won", "serve"),
       "receiverpointsscored": ("return_points_won", "return"),
       "pointstotal": ("points_won_n", "serve")}
_register((), "points_won_n", "serve_return", "serve")

# Use natural count names for whole point ratios rather than *_won_won_n.
for side in SIDES:
    for period in ("", "set1_", "set2_", "set3_", "set4_", "set5_"):
        for stem in ("service_points", "return_points"):
            for suffix in ("won", "total"):
                REGISTRY[f"{side}_{period}{stem}_{suffix}_n"] = Field(
                    "serve_return", "serve" if stem == "service_points" else "return", "count")
            for suffix in ("won", "total"):
                REGISTRY.pop(f"{side}_{period}{stem}_won_{suffix}_n", None)

for side in SIDES:
    for name in ("sets_won", "first_set_won", "second_set_won"):
        REGISTRY[f"{side}_{name}"] = Field("score", "score", "count")
    for n in range(1, 6):
        REGISTRY[f"{side}_set{n}_games"] = Field("score", "score", "count")
for name in ("total_sets", "total_games", "tiebreak_sets", "straight_sets", "deciding_set"):
    REGISTRY[name] = Field("score", "score", "count")

PERIOD = re.compile(r"^(?:SET\s*|S)?([1-5])(?:ST|ND|RD|TH)?(?:\s*SET)?$", re.I)


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


def count(value):
    value = number(value)
    return int(value) if value is not None and value.is_integer() else None


def valid(field, value):
    meta = REGISTRY.get(field)
    if meta is None or type(value) not in (int, float) or not math.isfinite(value):
        return False
    return 0 <= value <= 1 if meta.unit == "ratio" else value >= 0 and value == int(value)


def equivalent(field, a, b):
    return valid(field, a) and valid(field, b) and abs(a - b) <= (
        TOLERANCE + 1e-12 if REGISTRY[field].unit == "ratio" else 0)


def count_names(name):
    if name in ("service_points_won", "return_points_won"):
        name = name.removesuffix("_won")
    return name + "_won_n", name + "_total_n"


def _observations(item, side, ratio):
    """Return typed observations, including explicit 0/0 counts (no rate).

    A display fraction corroborates numeric counts, and a rounded displayed
    percentage corroborates the exact fraction to 0.5 percentage point.
    Bare numeric values cannot silently become ratios.
    """
    raw = item.get(side + "Value")
    total = item.get(side + "Total")
    text = item.get(side)
    if not ratio:
        values = [count(v) for v in (raw, text) if v is not None]
        if not values:
            return {}, False
        return ({"count": values[0]}, False) if None not in values and len(set(values)) == 1 else ({}, True)
    pairs = []
    rate = None
    if total is not None:
        a, b = count(raw), count(total)
        if a is None or b is None or a > b:
            return {}, True
        pairs.append((a, b))
    if isinstance(text, str):
        m = re.search(r"(\d+)\s*/\s*(\d+)", text)
        if m:
            a, b = map(int, m.groups())
            if a > b:
                return {}, True
            pairs.append((a, b))
        p = re.search(r"(\d+(?:\.\d+)?)\s*%", text)
        if p:
            rate = float(p[1]) / 100
            if not 0 <= rate <= 1:
                return {}, True
    if pairs:
        if len(set(pairs)) != 1:
            return {}, True
        a, b = pairs[0]
        if rate is not None and b and abs(rate - a / b) > TOLERANCE + 1e-12:
            return {}, True
        return {"won": a, "total": b, **({"ratio": a / b} if b else {})}, False
    if rate is not None:
        return {"ratio": rate}, False
    return {}, False


@dataclass
class Extraction:
    values: dict
    conflicts: set
    observed: int
    usable: int
    unknown_keys: Counter


def extract(payload, *, home_is_player1, expected_sets=None, existing=None):
    """Independent field-family validation, exact orientation supplied by caller.

    Utilization counts source side-items, not inflated derived output cells.
    Unrecognized numeric source observations count against utilization.
    """
    if not isinstance(payload, dict) or not isinstance(payload.get("statistics"), list):
        return Extraction({}, set(), 0, 0, Counter())
    existing = existing or {}
    values, bad, slots, unknown = {}, set(), [], Counter()
    seen_periods = set()
    prefixes = {}
    raw_points = defaultdict(dict)
    raw_bp = defaultdict(dict)

    def put(key, value):
        meta = REGISTRY[key]
        if not valid(key, value) or (key in values and not equivalent(key, values[key], value)):
            bad.add(meta.group)
            return
        values.setdefault(key, value)

    def pair(prefix, name, obs, legacy_total=None):
        won, total = count_names(name)
        for k, v in obs.items():
            put(prefix + {"won": won, "total": total, "ratio": name}[k], v)
        if legacy_total and "total" in obs:
            put(prefix + legacy_total, obs["total"])

    for period in payload["statistics"]:
        if not isinstance(period, dict):
            continue
        label = str(period.get("period", "")).strip()
        match = PERIOD.fullmatch(label)
        n = 0 if label.upper() == "ALL" else int(match[1]) if match else None
        if n is None:
            continue
        if n in seen_periods:
            # Duplicate periods cannot establish a trustworthy observation.
            bad.update(meta.group for meta in REGISTRY.values())
            continue
        seen_periods.add(n)
        if expected_sets is not None and n > expected_sets:
            bad.update(meta.group for meta in REGISTRY.values())
            continue
        period_prefix = "" if n == 0 else f"set{n}_"
        prefixes[n] = period_prefix
        groups = period.get("groups")
        if not isinstance(groups, list):
            continue
        for group in groups:
            if not isinstance(group, dict) or not isinstance(group.get("statisticsItems"), list):
                continue
            for item in group["statisticsItems"]:
                if not isinstance(item, dict):
                    continue
                key = re.sub(r"[^a-z0-9]", "", str(item.get("key") or "").lower())
                for side in ("home", "away"):
                    if not any(item.get(side + suffix) is not None for suffix in ("", "Value", "Total")):
                        continue
                    player = "p1" if (side == "home") == home_is_player1 else "p2"
                    prefix = f"{player}_{period_prefix}"
                    if key in RAW:
                        name, _ = RAW[key]
                        obs, invalid = _observations(item, side, False)
                        slots.append(("serve_return", bool(obs) and not invalid))
                        if invalid:
                            bad.add("serve_return")
                        elif obs:
                            prev = raw_points[n].get((player, name))
                            if prev is not None and prev != obs["count"]:
                                bad.add("serve_return")
                            raw_points[n][player, name] = obs["count"]
                        continue
                    spec = KEYS.get(key)
                    if spec is None:
                        unknown[key or "missing_key"] += 1
                        slots.append((None, False))
                        continue
                    name, family, ratio, legacy = spec
                    obs, invalid = _observations(item, side, ratio)
                    # Native bare BP-scored count is not a percentage.
                    if key == "breakpointsscored" and not obs and not invalid:
                        obs, invalid = _observations(item, side, False)
                        if obs:
                            raw_bp[n][player] = obs["count"]
                            put(prefix + name + "_won_n", obs["count"])
                    slots.append((family, bool(obs) and not invalid))
                    if invalid:
                        bad.add(family)
                    elif obs and "count" not in obs:
                        pair(prefix, name, obs, legacy)
                    elif obs and not ratio:
                        put(prefix + name, obs["count"])

    for n, period_prefix in prefixes.items():
        def key(side, name):
            return f"{side}_{period_prefix}{name}"

        def get(side, name):
            return values.get(key(side, name))

        for player, other in (("p1", "p2"), ("p2", "p1")):
            own = raw_points[n].get((player, "service_points_won"))
            ret = raw_points[n].get((other, "return_points_won"))
            own_ret = raw_points[n].get((player, "return_points_won"))
            pts = raw_points[n].get((player, "points_won_n"))
            if own is not None:
                put(key(player, "service_points_won_n"), own)
            if own_ret is not None:
                put(key(player, "return_points_won_n"), own_ret)
            if pts is not None:
                put(key(player, "points_won_n"), pts)
                if own is not None and own_ret is not None and pts != own + own_ret:
                    bad.add("serve_return")
            if own is not None and ret is not None:
                denominator = own + ret
                if denominator <= 0:
                    bad.add("serve_return")
                else:
                    for side, name, win in ((player, "service_points_won", own),
                                            (other, "return_points_won", ret)):
                        pair(key(side, ""), name, {"won": win, "total": denominator,
                             "ratio": win / denominator}, name.removesuffix("_won") + "_total")

            for first, second, whole in (("first_serve_win", "second_serve_win", "service_points_won"),
                                         ("first_return_win", "second_return_win", "return_points_won")):
                aw, at = count_names(first)
                bw, bt = count_names(second)
                a, b, c, d = (get(player, x) for x in (aw, at, bw, bt))
                if None not in (a, b, c, d) and b + d > 0:
                    pair(key(player, ""), whole, {"won": a + c, "total": b + d,
                         "ratio": (a + c) / (b + d)}, whole.removesuffix("_won") + "_total")

            for a, b in (("first_serve_win", "first_return_win"),
                         ("second_serve_win", "second_return_win"),
                         ("service_points_won", "return_points_won"),
                         ("break_point_serve_win", "break_point_return_win")):
                family = "bp" if a.startswith("break") else "serve_return"
                aw, at = count_names(a)
                bw, bt = count_names(b)
                left, right = get(player, a), get(other, b)
                lw, lt, rw, rt = (get(player, aw), get(player, at), get(other, bw), get(other, bt))
                if lt is not None and rt is not None and lt != rt:
                    bad.add(family)
                denominator = lt if lt is not None else rt
                if denominator is not None:
                    if lw is not None and rw is not None and lw + rw != denominator:
                        bad.add(family)
                    elif lw is not None or rw is not None:
                        lw = lw if lw is not None else denominator - rw
                        rw = rw if rw is not None else denominator - lw
                        for side, name, w in ((player, a, lw), (other, b, rw)):
                            pair(key(side, ""), name, {"won": w, "total": denominator,
                                 **({"ratio": w / denominator} if denominator else {})},
                                 name.removesuffix("_won") + "_total"
                                 if name in ("service_points_won", "return_points_won") else None)
                if left is not None and right is not None and abs(left + right - 1) > TOLERANCE + 1e-12:
                    bad.add(family)
            bp = get(player, "break_point_return_win")
            if bp is not None:
                put(key(player, "break_points_won"), bp)
            converted = get(player, "break_point_return_win_won_n")
            if converted is not None and n == 0:
                put(key(player, "return_break_points_converted_count"), converted)
            served, won, lost = (get(player, "service_games_played_n"),
                                 get(player, "service_games_won_n"), get(other, "return_games_won_n"))
            if served is not None and ((won is not None and won > served) or
                    (lost is not None and lost > served) or
                    (won is not None and lost is not None and won + lost != served)):
                bad.add("games")
            own_games = get(player, "games_won")
            if own_games is not None and won is not None and get(player, "return_games_won_n") is not None:
                if own_games != won + get(player, "return_games_won_n"):
                    bad.add("games")

    # Complete set coverage must reconcile; partial coverage may not exceed ALL.
    for field, value in list(values.items()):
        if not field.startswith(("p1_", "p2_")) or re.match(r"p[12]_set[1-5]_", field):
            continue
        meta = REGISTRY[field]
        if meta.unit != "count" or meta.group == "score" or field.endswith("converted_count"):
            continue
        side, suffix = field[:3], field[3:]
        set_values = [values.get(f"{side}set{n}_{suffix}") for n in range(1, 6) if n in prefixes]
        observed = [v for v in set_values if v is not None]
        if not observed:
            continue
        if meta.group == "streak":
            if max(observed) > value:
                bad.add(meta.group)
        elif sum(observed) > value or (expected_sets is not None and len(observed) == expected_sets
                                       and sum(observed) != value):
            bad.add(meta.group)

    conflict_fields = {k for k, v in values.items() if existing.get(k) is not None
                       and not equivalent(k, existing[k], v)}
    bad.update(REGISTRY[k].group for k in conflict_fields)
    result = {k: v for k, v in values.items() if REGISTRY[k].group not in bad}
    usable = sum(bool(ok and family not in bad) for family, ok in slots)
    return Extraction(result, conflict_fields | {f"group:{g}" for g in bad},
                      len(slots), usable, unknown)


def missing_fields(stats, coverage):
    """Only proven source coverage drives completeness; unknown fields aren't zero."""
    return frozenset(k for k in coverage if k in REGISTRY and stats.get(k) is None)


def weighted_gap(stats, coverage):
    return sum(WEIGHTS[REGISTRY[k].report] for k in missing_fields(stats, coverage))


def null_additions(existing, incoming):
    """Return independent families that can safely supplement the canonical row."""
    conflicts = {k for k, v in incoming.items()
                 if k not in REGISTRY or not valid(k, v) or
                 (existing.get(k) is not None and not equivalent(k, existing[k], v))}
    blocked = {REGISTRY[k].group for k in conflicts if k in REGISTRY}
    return ({k: v for k, v in incoming.items() if k in REGISTRY and
             valid(k, v) and REGISTRY[k].group not in blocked and existing.get(k) is None},
            conflicts)
