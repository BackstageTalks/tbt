"""Offer SHADOW testing: virtual (never published) picks in excluded categories.

Every betting day the pipeline re-runs the normal selector on a deep copy of
the same pre-start slate with the admin 'Ponuka' exclusions opened up (all
Value competitions, TOP low-odds fill).
Each virtual pick is tagged with its category and whether the LIVE rules
would have published it. The first capture per day is frozen; results are
settled read-only from canonical completed matches. Nothing here touches the
public offer, Telegram, the CDB or provider quota.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from hashlib import sha256
import json
import os
from typing import Any
from unittest.mock import patch

SCHEMA = 1
MIN_LEAD_SECONDS = 600
SECTIONS = {"top": "top_daily_picks", "value": "value_picks"}
ALL_LEVELS = "ATP,WTA,Challenger,WTA 125,ITF-M,ITF-W"
VARIANTS: dict[str, dict[str, str]] = {
    # Value in every competition. The key is kept so its settled history continues.
    # The older "value_all_levels" captures used a filter that no longer exists.
    "value_all_no_sr": {"TBT_VALUE_LEVELS": ALL_LEVELS},
    # Legacy research only. Live TOP has a hard floor at 1.50.
    "top_low_odds": {"TBT_TOP_LOW_ODDS_FLOOR": "1.40", "TBT_TOP_MIN_PICKS": "10"},
    # 30.11. "Istota": 1.40-1.60, odds shortened since opening, model >= market
    # +1 b. and <= +15 b. (market study: 1.50-1.60 + move = 74 %).
    "top_istota": {"TBT_TOP_LOW_ODDS_FLOOR": "1.40", "TBT_TOP_MIN_PICKS": "10",
                   "TBT_TOP_MAX_ODDS": "1.60", "TBT_TOP_REQUIRE_STEAM": "true",
                   "TBT_TOP_REQUIRE_MARKET_SIDE": "true",
                   "TBT_TOP_MIN_MARKET_GAP": "0.01", "TBT_TOP_MAX_MARKET_GAP": "0.15"},
    "top_market_guard": {"TBT_TOP_REQUIRE_MARKET_SIDE": "true", "TBT_TOP_MAX_MARKET_GAP": "0.15"},
    # TOP + Value ranked by the calibrated raw model instead of the
    # depth-shrunk BlinQ %, which under-states ITF/UTR favourites (24.11
    # audit, 11,640 settled: ITF-W shown 63 % vs 70 % won; raw model 69.5 %).
    "calibrated_model": {},
}
MULTI_SECTION = {"calibrated_model", "aces_all_levels", "aces_line_first"}
SECTION_LABELS = {"top": "TOP", "value": "Value", "most_aces": "Viac es",
                  "aces_over": "Esá over", "aces_under": "Esá under",
                  "double_faults": "Dvojchyby", "aces": "Esá"}
# Logit slope per competition on the raw model probability (24.11 audit,
# 10.10-22.11). 1.0 = raw model already calibrated.
CALIBRATION_SLOPES = {"Challenger": 0.80, "UTR": 0.85, "unknown": 0.90}
VARIANT_LABELS = {
    "value_all_levels": "Value · staré pravidlo (do 22. 12. 2026)",
    "value_all_no_sr": "Value · všetky súťaže",
    "top_low_odds": "TOP · kurz od 1,40",
    "top_istota": "TOP · Istota (1,40–1,60 + pohyb kurzu + model ≥ trh)",
    "top_itf_w35": "TOP · ITF ženy W35+ (istota od 60 %, kurz od 1,50)",
    "top_market_guard": "TOP · favorit trhu + rozdiel model−trh ≤ 15 b.",
    "top_market": "TOP · favorit trhu od 55 %, model súhlasí",
    "top_market_refused": "TOP · favorit trhu od 55 %, model nesúhlasí (vyradené)",
    "top_history_skip": "TOP · história: PRESKOČIŤ (pauza, počet zápasov, Elo)",
    "top_history_keep": "TOP · história: nechať",
    "top_drop_skip": "TOP · šanca podľa kurzu klesla o 3 b.: PRESKOČIŤ",
    "top_drop_keep": "TOP · šanca podľa kurzu neklesla: nechať",
    "calibrated_model": "TOP + Value · kalibrovaný model",
    "aces_all_levels": "Viac es / Dvojchyby · všetky súťaže",
    "aces_line_first": "Esá · line-first (Prop-Line)",
    "df_main_draw_paused": "Dvojchyby · hlavný pavúk ATP/WTA · kontrola po 100",
}


def _ts(value):
    if isinstance(value, datetime):
        return value if value.tzinfo else None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return parsed if parsed.tzinfo else None


def _num(value):
    import math
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def category(card: dict[str, Any]) -> str:
    from .top_policy import competition_group
    group = competition_group(card)
    if group == "ITF":
        return "ITF-M" if str(card.get("tour") or "").upper() == "ATP" else "ITF-W"
    return str(group or "unknown")


def calibrated_probability(raw, group):
    import math
    p = _num(raw)
    if p is None or not 0 < p < 1:
        return None
    slope = CALIBRATION_SLOPES.get(group, 1.0)
    return 1.0 / (1.0 + math.exp(-slope * math.log(p / (1.0 - p))))


def _calibrated_rows(rows):
    out = []
    for row in rows:
        copied = deepcopy(row)
        betting = copied.get("betting")
        if isinstance(betting, dict):
            p = calibrated_probability(betting.get("model_probability"), category(copied))
            if p is not None:
                betting["blinq_probability"] = p
                copied["blinq_probability"] = p
        out.append(copied)
    return out


def line_first_rows(picks, predictions) -> list[dict]:
    """Virtual Aces O/U tips from the Prop-Line line-first candidate (PR #1798).

    Only real offered lines; under only with a real over/under pair (enforced
    by the candidate). Graded against the selected player's CDB ace count.
    """
    by_event = {str(r.get("event_id")): r for r in predictions or [] if isinstance(r, dict)}
    rows = []
    for pick in picks or []:
        if not isinstance(pick, dict) or not pick.get("candidate_only"):
            continue
        event = str(pick.get("event_id") or "")
        source = by_event.get(event)
        side = str(pick.get("ou_side") or "").lower()
        line = _num(pick.get("market_line"))
        if source is None or side not in ("over", "under") or line is None:
            continue
        p1 = str((source.get("player1") or {}).get("id") or "")
        p2 = str((source.get("player2") or {}).get("id") or "")
        sel = str(pick.get("selection_id") or "")
        if not (p1 and p2 and sel in (p1, p2)):
            continue
        rows.append({
            "section": "aces_" + side, "category": category(source), "event_id": event,
            "match_id": str(source.get("id") or ""), "selected_player_id": sel,
            "player1_id": p1, "player2_id": p2,
            "scheduled_at": str(source.get("scheduled_at")),
            "odds": _num(pick.get("odds")), "probability": _num(pick.get("probability")),
            "projection": _num(pick.get("projection")), "market_line": line,
            "ou_side": side, "tier": pick.get("selection_rule"), "published": False,
        })
    return rows


def build_ace_shadow(history, predictions, *, now, live_picks, projection_pool=None) -> list[dict]:
    """Most Aces + Double Faults candidates with the tour gate opened.

    Graded as player superiority (selected player more aces / DFs than the
    opponent). O/U lines come later with the Prop-Line line-first candidate.
    """
    from . import ace_selection
    live = {(str(c.get("event_id")), str(c.get("market")), str(c.get("selection_id")))
            for c in live_picks or [] if isinstance(c, dict)}
    live |= {(e, "most_aces" if m == "aces" else m, sid) for e, m, sid in live}
    universe = max(1, len(predictions))
    with patch.dict(os.environ, {"TBT_ACE_MIN_STAT_MATCHES": "10", "TBT_ACES_MIN_GAP": ""}), patch.object(ace_selection, "ace_eligibility_reason", lambda _row: "eligible"):
        winners, _ = ace_selection.select_ace_winner_picks(history, predictions, now=now)
        others, _ = ace_selection.select_ace_picks(
            history, predictions, now=now, per_market_limit=universe,
            total_limit=2 * universe, target_count=universe,
            available_markets_by_event=None, allow_local_aces_fallback=False, shadow=True)
    rows = []
    if projection_pool is not None:
        projection_pool.extend(others)
    for card in list(winners) + [c for c in others if c.get("market") == "double_faults"]:
        p1 = str((card.get("player1") or {}).get("id") or "")
        p2 = str((card.get("player2") or {}).get("id") or "")
        sel = str(card.get("selection_id") or "")
        event = str(card.get("event_id") or "")
        if not (p1 and p2 and sel in (p1, p2) and event):
            continue
        market = str(card.get("market"))
        rows.append({
            "paused_main_draw": market == "double_faults" and not ace_selection.eligible_projection(
                card, market, tuple(card["projection_samples"][side] for side in ("player1", "player2"))),
            "section": market, "category": category(card), "event_id": event,
            "match_id": str(card.get("id") or ""), "selected_player_id": sel,
            "player1_id": p1, "player2_id": p2,
            "scheduled_at": str(card.get("scheduled_at")), "odds": None,
            "probability": _num(card.get("projection_confidence")),
            "projection": _num(card.get("projection")),
            "tier": card.get("projection_model"),
            "published": (event, market, sel) in live,
        })
    return rows


# TOP rules that keep every ITF match out of the live offer. Only this private
# variant ignores them; all evidence, price and depth checks stay.
ITF_W35_OPENED = {"competition_not_approved", "itf_probability_not_above_65", "itf_odds_above_1_70"}


def itf_w35_rows(predictions) -> list[dict]:
    """Virtual TOP picks from ITF women W35+ (study 23.12.2026: 177 picks, 59 % won)."""
    from .market_selection import _market_card
    from .top_policy import is_itf_w35plus, rejection_reasons
    rows = []
    for source in predictions:
        card = _market_card(deepcopy(source)) if is_itf_w35plus(source) else None
        if card is None or set(rejection_reasons(card)) - ITF_W35_OPENED:
            continue
        bet = card["betting"]
        rows.append({
            "section": "top", "category": category(card), "event_id": str(source["event_id"]),
            "match_id": str(source.get("id") or ""),
            "selected_player_id": str(bet["selection_id"]),
            "player1_id": str(source["player1"]["id"]), "player2_id": str(source["player2"]["id"]),
            "scheduled_at": str(source.get("scheduled_at")), "odds": _num(bet.get("odds")),
            "probability": _num(card.get("probability")), "tier": "itf_w35",
            "quote_at": str(bet.get("captured_at") or ""), "published": False,
        })
    return rows


# 23.12.2026: the market leads, our model only removes its suspected mistakes.
MARKET_MIN_FAIR = 0.55
MARKET_DAILY_LIMIT = 5
MARKET_OPENED = {"probability_below_fixed_floor", "missing_or_low_odds"}


def market_rows(predictions) -> tuple[list[dict], list[dict]]:
    """(picks, refused): market favourites from 1.50, split by whether the model agrees.

    ``picks`` is the whole variant, at most five a day by market probability.
    ``refused`` is every favourite the filter removed, so the filter itself is measured.
    ``published`` stays False: dropping the picks shared with live TOP would bias the result.
    """
    from .market_anchored_rank import valid_prestart_fair
    from .market_selection import TOP_FALLBACK_MIN_ODDS, _market_card
    from .top_policy import rejection_reasons
    picks, refused = [], []
    for source in predictions:
        card = _market_card(deepcopy(source))
        fair = valid_prestart_fair(card) if card else None
        if fair is None or set(rejection_reasons(card)) - MARKET_OPENED:
            continue
        bet, agrees = card["betting"], fair >= 0.5
        ids = [str(source["player1"]["id"]), str(source["player2"]["id"])]
        side = ids.index(str(bet["selection_id"]))
        odds = _num(bet.get("odds"))
        if not agrees:
            side, fair = 1 - side, 1.0 - fair
            odds = _num((source.get("match_winner_market") or {}).get(f"player{side + 1}_odds"))
        if fair + 1e-12 < MARKET_MIN_FAIR or odds is None or odds < TOP_FALLBACK_MIN_ODDS:
            continue
        (picks if agrees else refused).append({
            "section": "top", "category": category(card), "event_id": str(source["event_id"]),
            "match_id": str(source.get("id") or ""), "selected_player_id": ids[side],
            "player1_id": ids[0], "player2_id": ids[1],
            "scheduled_at": str(source.get("scheduled_at")), "odds": odds, "probability": fair,
            "tier": "market", "quote_at": str(bet.get("captured_at") or ""), "published": False,
        })
    order = lambda r: (-r["probability"], r["event_id"])
    return sorted(picks, key=order)[:MARKET_DAILY_LIMIT], sorted(refused, key=order)


# 24.12.2026: which live TOP picks should have been skipped? Study on 208,854 favourites
# with an opening price: long break and many more matches than the opponent, plus Elo below
# the market, lose 4 points more than the price says (2023-25, H1 2026 and H2 2026 alike).
# Weights were fitted before 2026 and the limit is the top fifth of H1 2026; do not tune here.
HISTORY_WEIGHTS = {"elo": -0.056, "surface_elo": -0.095, "rest": 0.101, "matches": 0.057}
HISTORY_SKIP = 0.114
DROP_SKIP = 0.03


def _logit(p, low, high):
    import math
    p = min(high, max(low, p))
    return math.log(p / (1.0 - p))


def history_risk(card, source) -> float | None:
    """Risk of the selected market favourite from its history; None when anything is unknown."""
    import math
    from .market_anchored_rank import valid_prestart_fair
    fair = valid_prestart_fair(card)
    ids = [str((source.get(k) or {}).get("id") or "") for k in ("player1", "player2")]
    selected = str((card.get("betting") or {}).get("selection_id") or "")
    if fair is None or fair < 0.5 or selected not in ids:
        return None
    order = ("player1", "player2") if selected == ids[0] else ("player2", "player1")
    profiles = [(source[k].get("presentation") or {}) for k in order]
    values = {key: [_num((p.get("context") or {}).get(key)) for p in profiles]
              for key in ("overall_elo", "surface_elo", "rest_days")}
    values["matches"] = [_num(p.get("history_matches")) for p in profiles]
    if any(v is None for pair in values.values() for v in pair) or min(values["matches"]) < 0:
        return None
    market = _logit(fair, .5, .97)
    elo = lambda pair: _logit(1.0 / (1.0 + 10 ** ((pair[1] - pair[0]) / 400.0)), .02, .98) - market
    rest = [math.log1p(min(60.0, max(0.0, v))) for v in values["rest_days"]]
    played = [math.log1p(v) for v in values["matches"]]
    w = HISTORY_WEIGHTS
    return (w["elo"] * elo(values["overall_elo"]) + w["surface_elo"] * elo(values["surface_elo"])
            + w["rest"] * (rest[0] - rest[1]) + w["matches"] * (played[0] - played[1]))


def implied_drop(card, source) -> float | None:
    """How much the selected side's market chance fell since the first quote; None when unknown."""
    from .market_anchored_rank import valid_prestart_fair
    fair, market = valid_prestart_fair(card), source.get("match_winner_market") or {}
    selected = str((card.get("betting") or {}).get("selection_id") or "")
    ids = [str((source.get(k) or {}).get("id") or "") for k in ("player1", "player2")]
    if fair is None or selected not in ids:
        return None
    for kind in ("t24", "opening"):
        first = [_num(market.get(f"player{n}_{kind}_odds")) for n in (1, 2)]
        if all(v is not None and v > 1 for v in first):
            shares = [1.0 / v for v in first]
            return shares[ids.index(selected)] / sum(shares) - fair
    return None


def skip_rows(cards, by_event) -> dict[str, list[dict]]:
    """The live TOP picks split by two private skip rules. A pick without evidence is in neither half.

    ``published`` stays False: these are the live picks themselves and must not be left out.
    """
    out = {f"top_{rule}_{half}": [] for rule in ("history", "drop") for half in ("skip", "keep")}
    for card in cards:
        source = by_event.get(str(card.get("event_id") or ""))
        if source is None:
            continue
        bet = card.get("betting") or {}
        for rule, value, limit in (("history", history_risk(card, source), HISTORY_SKIP),
                                   ("drop", implied_drop(card, source), DROP_SKIP)):
            if value is None:
                continue
            out[f"top_{rule}_{'skip' if value >= limit else 'keep'}"].append({
                "section": "top", "category": category(card), "event_id": str(source["event_id"]),
                "match_id": str(source.get("id") or ""), "selected_player_id": str(bet["selection_id"]),
                "player1_id": str(source["player1"]["id"]), "player2_id": str(source["player2"]["id"]),
                "scheduled_at": str(source.get("scheduled_at")), "odds": _num(bet.get("odds")),
                "probability": _num(card.get("probability")), "tier": rule, "value": round(value, 4),
                "published": False,
            })
    return out


def build_offer_shadow(predictions, *, observed_at, public_offer_day, extra_variants=None, tier_picks=None):
    from .market_selection import (select_market_sections, value_level_ok,
                                   _belongs_to_public_offer_day)
    clock = _ts(observed_at)
    if clock is None or not public_offer_day:
        raise ValueError("Offer shadow needs aware clock and betting day")
    prepared, by_event = [], {}
    for source in predictions or []:
        if not isinstance(source, dict) or source.get("prediction_family") == "doubles":
            continue
        if not _belongs_to_public_offer_day(source, public_offer_day):
            continue
        start = _ts(source.get("scheduled_at"))
        if start is None or (start - clock).total_seconds() <= MIN_LEAD_SECONDS:
            continue
        event = str(source.get("event_id") or "")
        p1 = str((source.get("player1") or {}).get("id") or "")
        p2 = str((source.get("player2") or {}).get("id") or "")
        if not event or not p1 or not p2 or p1 == p2 or event in by_event:
            continue
        copied = deepcopy(source)
        by_event[event] = copied
        prepared.append(copied)
    if not prepared:
        return None
    # Live picks (current env) so virtual rows can be marked as published.
    live = select_market_sections(deepcopy(prepared), public_offer_day=public_offer_day)
    live_keys = {(s, str(c.get("event_id")), str((c.get("betting") or {}).get("selection_id")))
                 for s, k in SECTIONS.items() for c in live.get(k, [])}
    variants = {}
    for name, env in VARIANTS.items():
        source_rows = _calibrated_rows(prepared) if name == "calibrated_model" else deepcopy(prepared)
        # Shadow variants compare against the champion order, never the blend (PR #2507).
        with patch.dict(os.environ, {**env, "TBT_MARKET_BLEND": "false"}):
            result = select_market_sections(
                source_rows, public_offer_day=public_offer_day,
                _legacy_low_odds_shadow=name in {"top_low_odds", "top_istota"},
            )
        rows = []
        for section, key in SECTIONS.items():
            if name.startswith("value") and section != "value":
                continue
            if name.startswith("top") and section != "top":
                continue
            for card in result.get(key, []):
                event = str(card.get("event_id") or "")
                source = by_event.get(event)
                betting = card.get("betting") or {}
                selection = str(betting.get("selection_id") or "")
                if source is None:
                    continue
                if name == "top_low_odds" and card.get("selection_tier") != "low_odds_fill":
                    continue
                p1 = str(source["player1"]["id"])
                p2 = str(source["player2"]["id"])
                if selection not in (p1, p2):
                    continue
                published = (section, event, selection) in live_keys
                rows.append({
                    "section": section, "category": category(card),
                    "event_id": event, "match_id": str(source.get("id") or ""),
                    "selected_player_id": selection, "player1_id": p1, "player2_id": p2,
                    "scheduled_at": str(source.get("scheduled_at")),
                    "odds": _num(betting.get("odds")),
                    "probability": _num(card.get("probability")),
                    "tier": card.get("selection_tier"),
                    "live_level_ok": bool(value_level_ok(card)),
                    "published": published,
                })
        variants[name] = rows
    variants["top_itf_w35"] = itf_w35_rows(prepared)
    variants["top_market"], variants["top_market_refused"] = market_rows(prepared)
    variants.update(skip_rows(live.get(SECTIONS["top"], []), by_event))
    for name, rows in (extra_variants or {}).items():
        if name in VARIANT_LABELS and isinstance(rows, list):
            # AUD-19: only fixtures of today's prepared pre-start slate.
            variants[name] = [r for r in rows if isinstance(r, dict)
                              and str(r.get("event_id") or "") in by_event]
    from .tiers import tier_of
    from .tier_results import totals
    baseline = list(totals(tier_picks or [], by_event))
    # Keep all public and legacy experimental selections untouched.
    defaults = {k: "" for k in os.environ if k.startswith(("TBT_VALUE_", "TBT_TOP_"))}
    defaults["TBT_RANK_SOURCE"] = ""
    defaults["TBT_MARKET_BLEND"] = "false"   # tier baseline stays independent (PR #2507)
    with patch.dict(os.environ, defaults), patch(
            "tbt.services.market_selection.value_level_ok", return_value=True):
        shadow = select_market_sections(deepcopy(prepared), public_offer_day=public_offer_day)
    for section, key in SECTIONS.items():
        for card in shadow.get(key, []):
            event = str(card.get("event_id"))
            src = by_event.get(event)
            bet = card.get("betting") or {}
            if src:
                baseline.append(dict(section=section, event_id=event, match_id=str(src.get("id")),
                                     selected_player_id=str(bet.get("selection_id")),
                                     player1_id=str(src["player1"]["id"]), player2_id=str(src["player2"]["id"]),
                                     scheduled_at=str(src["scheduled_at"]), odds=_num(bet.get("odds")),
                                     quote_at=str(bet.get("captured_at") or ""), provider_id=bet.get("provider_id")))
    for row in baseline:
        src = by_event[row["event_id"]]
        row["competition_tier"] = tier_of(src if src.get("tournament_level") or str(src.get("competition") or "").strip().lower() in {"", "unknown"}
                                          else {**src, "tournament_level": src["competition"]})
    variants["tier_baseline"] = baseline
    capture = {"schema": SCHEMA, "public_offer_day": public_offer_day,
               "captured_at": clock.isoformat(), "variants": variants}
    capture["sha256"] = _digest(capture)
    return capture


def _digest(capture):
    payload = {k: v for k, v in capture.items() if k != "sha256"}
    return sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False,
                             separators=(",", ":")).encode()).hexdigest()


def first_day_capture(history, *, public_offer_day):
    for snap in (history or {}).get("snapshots") or []:
        cap = snap.get("offer_shadow")
        if isinstance(cap, dict) and cap.get("public_offer_day") == public_offer_day:
            return cap
    return None


def _row_won(row, match):
    """Winner sections: match winner. Aces/DF: player superiority; ties void."""
    section = row.get("section")
    if section in ("top", "value", "prime"):
        return str(match.winner_id) == row["selected_player_id"]
    stats = getattr(match, "stats", None) or {}
    mine = "p1" if str(match.player1_id) == row["selected_player_id"] else "p2"
    if section in ("aces_over", "aces_under"):
        count, line = _num(stats.get(f"{mine}_aces")), _num(row.get("market_line"))
        if count is None or line is None or count < 0 or count == line:
            return None
        return count > line if section == "aces_over" else count < line
    stat = {"most_aces": "aces", "aces": "aces", "double_faults": "double_faults"}.get(section)
    if not stat:
        return None
    other = "p2" if mine == "p1" else "p1"
    a, b = _num(stats.get(f"{mine}_{stat}")), _num(stats.get(f"{other}_{stat}"))
    if a is None or b is None or a == b:
        return None
    return a > b


def _blank():
    return {"issued": 0, "settled": 0, "correct": 0, "staked": 0, "returned": 0.0,
            "odds_sum": 0.0}


def settle_month(history, matches, *, asof) -> dict:
    """Aggregate per variant -> category, ONLY rows not published live."""
    clock = _ts(asof)
    by_match = {}
    for m in matches or []:
        if getattr(m, "is_completed", False):
            mid = str(getattr(m, "match_id", "") or "")
            if mid:
                by_match[mid] = m
    out: dict[str, dict[str, dict]] = {v: {} for v in VARIANT_LABELS}
    days = set()
    for snap in (history or {}).get("snapshots") or []:
        cap = snap.get("offer_shadow")
        if not isinstance(cap, dict) or cap.get("schema") != SCHEMA:
            continue
        if cap.get("sha256") != _digest(cap) or cap["public_offer_day"] in days:
            continue
        days.add(cap["public_offer_day"])
        for variant, rows in (cap.get("variants") or {}).items():
            if variant not in out:
                continue
            seen_contracts = set()
            for row in rows:
                if row.get("published"):
                    continue  # already measured as a live pick
                contract = (row.get("section"), row.get("event_id"), row.get("selected_player_id"),
                            row.get("ou_side"), row.get("market_line"))
                if contract in seen_contracts:
                    continue  # one virtual stake per contract per day
                seen_contracts.add(contract)
                key = row.get("category") or "unknown"
                if variant in MULTI_SECTION:
                    key = SECTION_LABELS.get(row.get("section"), str(row.get("section"))) + " · " + key
                dest = out[variant].setdefault(key, _blank())
                dest["issued"] += 1
                match = by_match.get(row.get("match_id"))
                start = _ts(row.get("scheduled_at"))
                if (match is None or start is None or clock is None or clock <= start
                        or {str(match.player1_id), str(match.player2_id)}
                        != {row["player1_id"], row["player2_id"]}
                        or str(match.winner_id) not in (row["player1_id"], row["player2_id"])):
                    continue
                won = _row_won(row, match)
                if won is None:
                    continue
                dest["settled"] += 1
                odds = row.get("odds")
                priced = isinstance(odds, (int, float)) and odds > 1
                if priced:
                    dest["staked"] += 1
                    dest["odds_sum"] += odds
                if won:
                    dest["correct"] += 1
                    if priced:
                        dest["returned"] += odds
    for cats in out.values():
        for d in cats.values():
            d["returned"] = round(d["returned"], 4)
            d["odds_sum"] = round(d["odds_sum"], 4)
    return {"schema": SCHEMA, "days": len(days), "variants": out}


def summarize(months: dict[str, dict]) -> dict:
    """Combine stored month aggregates into the admin view."""
    total: dict[str, dict[str, dict]] = {}
    for month in sorted(months):
        for variant, cats in (months[month].get("variants") or {}).items():
            for cat, d in cats.items():
                t = total.setdefault(variant, {}).setdefault(cat, _blank())
                for k in t:
                    t[k] += d.get(k, 0)
    rows = []
    for variant, cats in total.items():
        for cat, d in sorted(cats.items()):
            rows.append({
                "variant": variant, "label": VARIANT_LABELS.get(variant, variant),
                "category": cat, "issued": d["issued"], "settled": d["settled"],
                "correct": d["correct"],
                "hit_rate": d["correct"] / d["settled"] if d["settled"] else None,
                "avg_odds": d["odds_sum"] / d["staked"] if d["staked"] else None,
                "roi": (d["returned"] / d["staked"] - 1.0) if d["staked"] else None,
                "profit_units": round(d["returned"] - d["staked"], 2),
            })
    return {"rows": rows, "months": sorted(months),
            "days": sum(int(m.get("days") or 0) for m in months.values())}


PARTITION = "offer-shadow-v1"


def save_month(month: str, report: dict) -> None:
    from .admin_storage import _table, UI_TABLE, AdminStorageUnavailable
    if not (isinstance(month, str) and len(month) == 7 and month[4] == "-"):
        raise ValueError("invalid_month")
    if not isinstance(report, dict) or report.get("schema") != SCHEMA:
        raise ValueError("invalid_report")
    import zlib
    report = dict(report)
    packed = zlib.compress(json.dumps(report.pop("tier_rows", [])).encode())
    if len(packed) > 800_000:
        raise ValueError("tier_report_too_large")
    chunks = {f"tiers{i//60000}": packed[i:i+60000] for i in range(0, len(packed), 60000)}
    body = json.dumps(report, separators=(",", ":"))
    if len(body) > 30_000:
        raise ValueError("report_too_large")
    try:
        _table(UI_TABLE).upsert_entity({"PartitionKey": PARTITION, "RowKey": month,
                                        "payload": body, **chunks}, mode="replace")
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to save offer shadow") from exc


def load_months() -> dict[str, dict]:
    from .admin_storage import _table, UI_TABLE, AdminStorageUnavailable
    try:
        import zlib
        def unpack(e):
            report = json.loads(e["payload"])
            if "tiers0" in e:
                data = b"".join(e[f"tiers{i}"] for i in range(len(e)) if f"tiers{i}" in e)
                report["tier_rows"] = json.loads(zlib.decompress(data))
            return report
        return {str(e["RowKey"]): unpack(e)
                for e in _table(UI_TABLE).query_entities(f"PartitionKey eq '{PARTITION}'")}
    except Exception as exc:
        raise AdminStorageUnavailable("Unable to read offer shadow") from exc
