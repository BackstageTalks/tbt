"""Owner-requested TEN player Aces O/U quote policy, default OFF.

Publish only a verified Slovak player-total quote, evaluated on its actual line.
API-only candidates stay internal. No new prediction model, API request, local synthetic price,
retroactive issue or change to other markets. Existing issuance guards remain.
"""
from datetime import datetime, timedelta
import os

from ace_working_odds import verified_ace_odds
from tbt.services.projection_odds import _is_dfs_book


def enabled(env=None):
    source = os.environ if env is None else env
    return str(source.get("TBT_ACES_SK_ONLY", "")).strip().lower() == "true"


def _ace(row):
    return str(row.get("market") or "").strip().lower() == "aces"


def _stamp(raw):
    try:
        d = datetime.fromisoformat(str(raw or "").replace("Z", "+00:00"))
        return d if d.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def _valid_quote(row, now, allowed):
    source = str(row.get("odds_source") or "").lower()
    if (source not in allowed or _is_dfs_book(row.get("odds_bookmaker"))
            or row.get("price_contract") != "player_total_ou"
            or verified_ace_odds(row) is None):
        return False
    captured, scheduled = _stamp(row.get("captured_at")), _stamp(row.get("scheduled_at"))
    selection = str(row.get("selection_id") or "")
    ids = [str((row.get(side) or {}).get("id") or "") for side in ("player1", "player2")]
    if not (captured and scheduled and captured <= now < scheduled and captured < scheduled
            and row.get("event_id") and all(ids) and ids[0] != ids[1] and selection in ids):
        return False
    if source in ("pulse_sk", "fortuna_sk"):
        provider_start = _stamp(row.get("odds_scheduled_at"))
        return bool(provider_start and captured < provider_start and now < provider_start
                    and now-captured <= timedelta(hours=8)
                    and abs(provider_start-scheduled) <= timedelta(minutes=30))
    return True


def minimum_probability(env=None):
    source = os.environ if env is None else env
    # 55% is a separately switchable, owner-requested trial for player
    # totals only; actual SK line probability, never superiority or other markets.
    return 0.55 if enabled(source) and str(source.get("TBT_ACES_SK_MIN55", "")).strip().lower() == "true" else 0.60


def minimum_cushion(env=None):
    source = os.environ if env is None else env
    # Separately reversible, owner-gated removal for actual SK player O/U only.
    return 0.0 if enabled(source) and str(source.get("TBT_ACES_SK_NO_CUSHION", "")).strip().lower() == "true" else 1.5


def filter_new_aces(rows, issued_event_ids, now, *, min_probability=None, min_cushion=None):
    """Only a genuine current Slovak O/U quote may issue a new player-total card."""
    from math import isfinite
    from tbt.services.projection_odds import _player_ou_probability
    minimum = minimum_probability() if min_probability is None else min_probability
    cushion = minimum_cushion() if min_cushion is None else min_cushion
    if cushion not in (0.0, 1.5):
        raise ValueError("unsupported player Aces cushion")
    if minimum not in (0.55, 0.60):
        raise ValueError("unsupported player Aces probability floor")
    issued = {str(event_id) for event_id in issued_event_ids}
    out = []
    report = dict(sk_qualified=0, api_only_waiting=0, no_verified_sk_price=0,
                  below_probability=0, added_55_to_60=0, prior_issued_retained=0)
    for row in rows or []:
        if not _ace(row):
            out.append(row)
        elif str(row.get("event_id") or "") in issued:
            # Existing immutable offer snapshot restores the originally issued card.
            report["prior_issued_retained"] += 1
            out.append(row)
        elif not _valid_quote(row, now, ("pulse_sk", "fortuna_sk")):
            report["api_only_waiting" if _valid_quote(row, now, ("rapidapi", "propline"))
                   else "no_verified_sk_price"] += 1
        else:
            try:
                mean, line = float(row["projection"]), float(row["market_line"])
                side = row["ou_side"]
                if not (isfinite(mean) and mean >= 0 and isfinite(line)
                        and abs(mean-line) >= cushion-1e-9
                        and ((side == "over" and line < mean) or (side == "under" and line > mean))):
                    raise ValueError("invalid model cushion/side")
                over = _player_ou_probability(mean, "aces", line)
                probability = over if side == "over" else 1-over
            except (ValueError, TypeError, KeyError, OverflowError):
                report["below_probability"] += 1
                continue
            if probability < minimum:
                report["below_probability"] += 1
                continue
            # Exact provider market and fresh source timestamps verified above.
            # Reprice probability on the offered line, not on API/superiority.
            priced = dict(row, model_probability=round(probability, 4),
                          expected_value=round(probability * float(row["odds"]) - 1, 4))
            if probability < 0.60:
                report["added_55_to_60"] += 1
            report["sk_qualified"] += 1
            out.append(priced)
    return out, report


def mark_issued_sk_sources(feed):
    """Display evidence from the actual quote, even if its board is now absent."""
    book_mark = {"Tipsport": "t", "Niké": "n", "Fortuna SK": "f"}
    for row in feed.get("ace_picks") or []:
        if (_ace(row) and row.get("odds_source") in ("pulse_sk", "fortuna_sk")
                and verified_ace_odds(row) is not None):
            mark = book_mark.get(row.get("odds_bookmaker"))
            if mark:
                row["sk_books"] = [v for v in ("n", "t", "f")
                                   if v in set(row.get("sk_books") or []) | {mark}]
