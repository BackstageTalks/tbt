"""Pure typed Sackmann boxscore normalization; no storage or provider calls."""
from __future__ import annotations

import re
from .player_identity import normalize_player_name
from ..services.cdb_fill_fields import REGISTRY, count_names, valid, equivalent, null_additions

_RAW = ("ace", "df", "svpt", "1stIn", "1stWon", "2ndWon", "SvGms", "bpSaved", "bpFaced")
_RATIO = ("first_serve_in", "first_serve_win", "second_serve_win",
          "service_points_won", "return_points_won", "first_return_win",
          "second_return_win", "break_point_serve_win", "break_point_return_win")
_SIDES = ("p1", "p2")
SACKMANN_RATE_FIELDS = frozenset(f"{s}_{k}" for s in _SIDES for k in _RATIO)
SACKMANN_COUNT_FIELDS = frozenset(
    f"{s}_{k}" for s in _SIDES
    for k in ("aces", "double_faults", "service_games_played_n",
              "service_points_total", "return_points_total",
              "return_break_points_converted_count",
              *(x for r in _RATIO for x in count_names(r)))
)
assert all(REGISTRY[k].unit == "count" for k in SACKMANN_COUNT_FIELDS)
assert all(REGISTRY[k].unit == "ratio" for k in SACKMANN_RATE_FIELDS)
SACKMANN_FIELDS = SACKMANN_RATE_FIELDS | SACKMANN_COUNT_FIELDS


def uint(value):
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("invalid_count")
    token = str(value).strip()
    if not re.fullmatch(r"[0-9]+", token):
        raise ValueError("invalid_count")
    return int(token)


def complete_score(pairs, best_of, *, winner_first=True):
    """Conventional completed singles only. Do not reinterpret match tiebreaks."""
    if best_of not in (3, 5) or not pairs or len(pairs) > best_of:
        return None
    need = best_of // 2 + 1
    wins = [0, 0]
    for i, pair in enumerate(pairs):
        if len(pair) != 2 or any(type(x) is not int or x < 0 for x in pair):
            return None
        a, b = pair
        hi, lo = max(a, b), min(a, b)
        if not (hi == 6 and lo <= 4 or hi == 7 and lo in (5, 6)):
            return None
        if max(wins) == need:
            return None
        wins[int(b > a)] += 1
    if max(wins) != need or (wins[0] > wins[1]) != winner_first:
        return None
    return tuple(tuple(pair) for pair in pairs)


def source_score(row):
    try:
        best = uint(row.get("best_of"))
    except ValueError:
        return None
    pairs = []
    for token in str(row.get("score") or "").split():
        m = re.fullmatch(r"([0-9]{1,2})-([0-9]{1,2})(?:\(([0-9]{1,2})\))?", token)
        if not m:
            return None
        a, b = int(m[1]), int(m[2])
        if m[3] is not None and {a, b} != {6, 7}:
            return None
        pairs.append((a, b))
    return complete_score(pairs, best)


def _ratio(out, side, name, won, total):
    if won is None or total is None:
        return
    if not 0 <= won <= total:
        raise ValueError("won_exceeds_total")
    a, b = count_names(name)
    out[side + "_" + a] = won
    out[side + "_" + b] = total
    if total:
        out[side + "_" + name] = won / total


def _raw(row, side):
    values = {k: uint(row.get(side + "_" + k)) for k in _RAW}
    a, d, s, f, fw, sw, g, bs, bf = (values[k] for k in _RAW)
    if s is not None and s <= 0 or g is not None and g <= 0:
        raise ValueError("zero_completed_service_total")
    if s is not None and f is not None and f > s:
        raise ValueError("first_in_exceeds_total")
    if f is not None and fw is not None and fw > f:
        raise ValueError("first_won_exceeds_total")
    if s is not None and f is not None and sw is not None and sw > s - f:
        raise ValueError("second_won_exceeds_total")
    if s is not None and fw is not None and sw is not None and fw + sw > s:
        raise ValueError("service_won_exceeds_total")
    if a is not None and fw is not None and sw is not None and a > fw + sw:
        raise ValueError("aces_exceed_service_wins")
    if d is not None and s is not None and f is not None and sw is not None and d > s - f - sw:
        raise ValueError("double_faults_exceed_second_losses")
    if bf is not None and bs is not None and bs > bf:
        raise ValueError("bp_saved_exceeds_faced")
    if bf is not None and s is not None and bf > s:
        raise ValueError("bp_faced_exceeds_service_points")
    return values


def source_statistics(row, *, winner_is_p1):
    """Map original counts; missing numerators/denominators remain unknown."""
    w, l = _raw(row, "w"), _raw(row, "l")
    out = {}
    for side, own, opp in (("p1", w, l), ("p2", l, w)) if winner_is_p1 else (("p1", l, w), ("p2", w, l)):
        for native, field in (("ace", "aces"), ("df", "double_faults"), ("SvGms", "service_games_played_n")):
            if own[native] is not None:
                out[side + "_" + field] = own[native]
        s, f, fw, sw = (own[k] for k in ("svpt", "1stIn", "1stWon", "2ndWon"))
        os, of, ofw, osw = (opp[k] for k in ("svpt", "1stIn", "1stWon", "2ndWon"))
        _ratio(out, side, "first_serve_in", f, s)
        _ratio(out, side, "first_serve_win", fw, f)
        _ratio(out, side, "second_serve_win", sw, s-f if None not in (s, f) else None)
        _ratio(out, side, "service_points_won", fw+sw if None not in (fw, sw) else None, s)
        _ratio(out, side, "return_points_won", os-ofw-osw if None not in (os, ofw, osw) else None, os)
        _ratio(out, side, "first_return_win", of-ofw if None not in (of, ofw) else None, of)
        _ratio(out, side, "second_return_win", os-of-osw if None not in (os, of, osw) else None,
               os-of if None not in (os, of) else None)
        _ratio(out, side, "break_point_serve_win", own["bpSaved"], own["bpFaced"])
        bf, bs = opp["bpFaced"], opp["bpSaved"]
        converted = bf-bs if None not in (bf, bs) else None
        _ratio(out, side, "break_point_return_win", converted, bf)
        if converted is not None:
            out[side + "_return_break_points_converted_count"] = converted
        if s is not None:
            out[side + "_service_points_total"] = s
        if os is not None:
            out[side + "_return_points_total"] = os
    if not set(out) <= SACKMANN_FIELDS or any(not valid(k, v) for k, v in out.items()):
        raise ValueError("invalid_registry_field")
    return out


def additions(existing, incoming):
    """Reject conflicting groups, not populated cells; never reinterpret old BP alias."""
    if not isinstance(existing, dict) or not set(incoming) <= SACKMANN_FIELDS:
        raise ValueError("invalid_stats")
    add, conflicts = null_additions(existing, incoming)
    # Check every incoming count pair against existing ratios and vice versa.
    # This matters when an original numerator or denominator is absent in CSV.
    merged = dict(existing)
    merged.update({k: v for k, v in incoming.items() if merged.get(k) is None})
    for side in _SIDES:
        for name in _RATIO:
            rate = side + "_" + name
            n, d = (side + "_" + x for x in count_names(name))
            if not {rate, n, d} & incoming.keys():
                continue
            a, b, r = (merged.get(k) for k in (n, d, rate))
            if a is not None and b is not None:
                if not valid(n, a) or not valid(d, b) or a > b:
                    conflicts.update((n, d))
                elif r is not None and (not b or not equivalent(rate, r, a/b)):
                    conflicts.add(rate)
    blocked = {REGISTRY[k].group for k in conflicts}
    return {k: v for k, v in add.items() if REGISTRY[k].group not in blocked}, conflicts
