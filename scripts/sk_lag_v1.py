"""Private, prospective Slovak-price lag research (D5).

The inputs come exclusively from authenticated stored archive observations;
the evaluator never fetches a quote, changes an offer, or trains a model.
A missing availability proof is not equivalent to a historic capture time.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import math
import os
from statistics import median

RULE = "sk_lag_v1"
REPOSITORY = "BackstageTalks/tbt-data"
MIN_LEAD = timedelta(minutes=30)
MAX_FOREIGN_AGE = timedelta(minutes=15)
SK = {"nike": "nike-sk", "niké": "nike-sk", "nike-sk": "nike-sk",
      "tipsport": "tipsport", "fortuna sk": "fortuna-sk",
      "fortuna-sk": "fortuna-sk", "doxxbet": "doxxbet-sk", "doxxbet-sk": "doxxbet-sk"}
# An allow-list avoids misclassifying an unrecognised Slovak book as foreign.
FOREIGN = {"pinnacle", "betfair_ex_eu", "bet365", "williamhill", "unibet", "draftkings", "fanduel"}


def enabled():
    return os.environ.get("BLINQ_SK_LAG_V1_ENABLED") == "true"


def stamp(value):
    try:
        dt = value if isinstance(value, datetime) else datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (TypeError, ValueError, OverflowError):
        return None


def price(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
        return value if math.isfinite(value) and 1.01 <= value <= 100 else None
    except (TypeError, ValueError, OverflowError):
        return None


def _identity(card):
    p1, p2 = (card.get("player1") or {}, card.get("player2") or {})
    ids = tuple(str(p.get("id") or "").strip() for p in (p1, p2))
    names = tuple(str(p.get("name") or "").strip() for p in (p1, p2))
    event = str(card.get("event_id") or "").strip()
    start = stamp(card.get("scheduled_at"))
    tour = str(card.get("tour") or "").strip().upper()
    if not (event and start and all(ids) and all(names) and len(set(ids)) == len(set(names)) == 2):
        return None
    if card.get("prediction_family") == "doubles" or any("/" in n for n in names):
        return None
    if tour in {"ATP", "WTA", "CHALLENGER", "WTA 125", "WTA125"}:
        scope = "primary"
    elif tour == "ITF":
        scope = "itf_separate"
    else:
        return None
    return event, ids, names, start, scope


def _observation(pair, identity, side):
    """Align exact pair names and exact start, never rely on provider event ID alone."""
    if not isinstance(pair, (list, tuple)) or len(pair) != 2 or not all(isinstance(q, dict) for q in pair):
        return None
    a, b = pair
    event, ids, names, start, _scope = identity
    keys = ("provider", "event_id", "bookmaker", "market", "line", "home", "away",
            "requested_at", "captured_at", "completed_at", "scheduled_at", "archive_source")
    if any(a.get(k) != b.get(k) for k in keys) or not str(a.get("event_id") or ""):
        return None
    capture, asked, done = (stamp(a.get(k)) for k in ("captured_at", "requested_at", "completed_at"))
    if not (capture and asked and done and asked <= capture <= done < start
            and stamp(a.get("scheduled_at")) == start and a.get("line") is None):
        return None
    pair_names = (a.get("home"), a.get("away"))
    if pair_names not in (names, names[::-1]):
        return None
    # Match the *person*, not the first position of a provider pair.
    slot = pair_names.index(names[side])
    if a.get("provider") == "pulse_sk" and a.get("market") == "MATCH_RESULT":
        expected = ("HOME", "AWAY")
        book = SK.get(str(a.get("bookmaker") or "").casefold())
        family = "pulse"
    elif a.get("provider") == "propline" and a.get("market") == "h2h":
        expected = pair_names
        book = str(a.get("bookmaker") or "").casefold()
        book = book if book in FOREIGN else None
        family = "foreign"
    else:
        return None
    by_side = {q.get("selection"): price(q.get("odds")) for q in pair}
    if not book or set(by_side) != set(expected) or not all(by_side.values()):
        return None
    selected, other = (by_side[expected[slot]], by_side[expected[1-slot]])
    return {"event_id": a["event_id"], "book": book, "family": family, "capture": capture,
            "completed": done, "price": selected, "other": other,
            "chance": other / (selected + other)}


def _frame(identity, side, foreign_frames, at, decision, max_age=MAX_FOREIGN_AGE):
    """Return one observed full board (not stale quotes stitched across books).
    Frame availability is independently pinned by the archive reader.
    """
    eligible = []
    for frame in foreign_frames:
        captured, available = stamp(frame.get("captured_at")), stamp(frame.get("available_at"))
        if not (captured and available and captured <= available <= decision
                and timedelta(0) <= at - captured <= max_age):
            continue
        eligible.append((captured, available, frame))
    if not eligible:
        return {}
    # A missing/ambiguous quote in the latest observed full board stays missing.
    latest = max(t[0] for t in eligible)
    candidates = [t[2] for t in eligible if t[0] == latest]
    if len(candidates) != 1:
        return {}
    obs = [o for pair in candidates[0].get("pairs") or []
           if (o := _observation(pair, identity, side)) and o["family"] == "foreign"
           and o["capture"] == latest and o["completed"] <= decision]
    if len({o["event_id"] for o in obs}) != 1:
        return {}
    counts = Counter(o["book"] for o in obs)
    return {o["book"]: o for o in obs if counts[o["book"]] == 1}


def _movement(identity, side, frames, at, decision, current):
    # Compare only the same foreign books and a single earlier observed board.
    eligible = []
    for frame in frames:
        captured = stamp(frame.get("captured_at"))
        if captured and at - timedelta(hours=6) <= captured < at:
            older = _frame(identity, side, frames, captured, decision)
            overlap = set(older) & set(current)
            if len(overlap) >= 3:
                eligible.append((captured, median(current[b]["chance"]-older[b]["chance"] for b in overlap)))
    return min(eligible)[1] * 100 if eligible else None


def evaluate(cards, pulse_pairs, foreign_frames, *, decision, previous=()):
    """First qualifying signal per canonical match; immutable prior signals are
    never overwritten. No returned row is a prediction or a public KPI.
    """
    if not (decision := stamp(decision)):
        raise ValueError("verified decision clock required")
    identities = [(c, k) for c in cards if (k := _identity(c))]
    old = {str(r["event_id"]) for r in previous}
    collisions = Counter((tuple(sorted(k[2])), k[3]) for _, k in identities)
    canonical = Counter(k[0] for _, k in identities)
    signals = []
    stats = Counter()
    for card, k in identities:
        event, ids, names, start, scope = k
        if event in old or canonical[event] != 1 or collisions[tuple(sorted(names)), start] != 1:
            continue
        if card.get("runtime_match_started") is True or start - decision <= MIN_LEAD:
            continue
        stats["candidate_matches"] += 1
        possibilities = []
        for side in (0, 1):
            observations = [o for pair in pulse_pairs if (o := _observation(pair, k, side))
                            and o["family"] == "pulse" and o["completed"] <= decision
                            and timedelta(0) <= decision-o["capture"] <= timedelta(hours=1)]
            # Never treat conflicting duplicate same-book quote observations as new evidence.
            counts = Counter((o["book"], o["capture"]) for o in observations)
            for o in observations:
                if counts[o["book"], o["capture"]] != 1 or o["price"] < 1.50:
                    continue
                board = _frame(k, side, foreign_frames, o["capture"], decision)
                if len(board) < 3:
                    continue
                p = median(v["chance"] for v in board.values())
                if p < .50 or Decimal(str(o["price"])) * Decimal(str(p)) < Decimal("1.02"):
                    continue
                possibilities.append((o, board, p, side))
        if not possibilities:
            continue
        # The earliest signal wins; deterministic tie-breaker within one capture.
        o, board, p, side = min(possibilities, key=lambda x: (
            x[0]["capture"], -(x[0]["price"]*x[2]), x[0]["book"], ids[x[3]]))
        signals.append({"schema": 1, "rule": RULE, "shadow_only": True, "scope": scope, "event_id": event,
                        "player_ids": list(ids), "selection_id": ids[side], "scheduled_at": start.isoformat(),
                        "signal_at": o["capture"].isoformat(), "recorded_at": decision.isoformat(),
                        "bookmaker": o["book"], "book_event_id": o["event_id"], "price": o["price"],
                        "foreign_chance": p, "foreign_book_count": len(board),
                        "movement_6h_pp": _movement(k, side, foreign_frames, o["capture"], decision, board)})
        stats[scope] += 1
    return signals, dict(stats)


def private_path(record, kind="signals"):
    if kind not in {"signals", "settlements"} or record.get("rule") != RULE or record.get("shadow_only") is not True:
        raise ValueError("invalid private research record")
    event = str(record["event_id"])
    if not event:
        raise ValueError("invalid match identity")
    return f"research/{RULE}/{kind}/{sha256(event.encode()).hexdigest()}.json"


def publish_private(records, *, repo, is_private, put_if_absent, kind="signals"):
    """Default-off, caller supplies authenticated private create-only sink.
    Always persist an identical event path, never update it or write elsewhere.
    """
    if not enabled():
        return {"status": "disabled", "added": 0}
    if repo != REPOSITORY or is_private() is not True:
        return {"status": "private_destination_unverified", "added": 0}
    added = sum(put_if_absent(private_path(r, kind), r) is True for r in records)
    return {"status": "ok", "added": added}

def settle(records, results, foreign_frames, *, decision, previous=()):
    """Verified final only; append a separate settlement, never rewrite a signal."""
    if not (decision := stamp(decision)):
        raise ValueError("verified settlement clock required")
    old = {str(r["event_id"]) for r in previous}
    out = []
    for r in records:
        event = str(r.get("event_id") or "")
        verified = results.get(event) or {}
        actual = stamp(verified.get("actual_start"))
        finished = stamp(verified.get("finished_at"))
        ids = tuple(str(v) for v in r.get("player_ids") or ())
        names = tuple(verified.get("player_names") or ())
        start = stamp(r.get("scheduled_at"))
        signal = stamp(r.get("signal_at"))
        selected = str(r.get("selection_id") or "")
        winner = str(verified.get("winner_id") or "")
        if (not event or event in old or r.get("rule") != RULE
                or r.get("shadow_only") is not True or verified.get("confirmed") is not True
                or verified.get("actual_start_verified") is not True or len(ids) != 2 or len(set(ids)) != 2
                or len(names) != 2 or len(set(names)) != 2 or not all(names)
                or tuple(str(v) for v in verified.get("player_ids") or ()) != ids
                or stamp(verified.get("scheduled_at")) != start
                or not signal or not actual or not finished or not signal < actual < finished <= decision
                or winner not in ids or selected not in ids or not price(r.get("price"))):
            continue
        identity = event, ids, names, start, r["scope"]
        book = _frame(identity, ids.index(selected), foreign_frames,
                      actual - timedelta(microseconds=1), decision, timedelta(hours=1))
        p = median(v["chance"] for v in book.values()) if len(book) >= 3 else None
        row = {"schema": 1, "rule": RULE, "shadow_only": True, "scope": r["scope"], "event_id": event,
               "result": "won" if selected == winner else "lost",
               "profit": r["price"] - 1 if selected == winner else -1,
               "closing_chance": p, "closing_book_count": len(book),
               "return_against_close": r["price"] * p - 1 if p is not None else None,
               "recorded_at": decision.isoformat()}
        out.append(row)
    return out


def evaluate_archives(cards, archives, *, decision, available_at, previous=()):
    """Adapter to A2 pinned archive reader. The callback must return independently
    recorded availability for the successful PropLine tick, or None.
    Do not substitute request completion or file generation for archive access.
    """
    if not enabled():
        return [], {"status":"disabled"}
    from closing_archives import prop_frames
    from closing_observations import pairs
    if not (decision := stamp(decision)) or not callable(available_at):
        raise ValueError("availability proof required")
    first = decision - timedelta(hours=7)
    pulse = pairs(list(archives.pulse(decision-timedelta(hours=2), decision)))
    identity = { (tuple(sorted(k[2])), k[3]) for card in cards if (k:=_identity(card)) }
    frames = []
    for doc in archives.hourly(first, decision):
        wanted={eid for eid,m in doc.get("events",{}).items()
                if (tuple(sorted((str(m.get("home_team") or ""),str(m.get("away_team") or "")))),
                    stamp(m.get("commence_time"))) in identity and m.get("doubles") is not True}
        for at, observations in prop_frames(doc,wanted,first,decision):
            available=stamp(available_at(doc,at))
            if available and at<=available<=decision:
                frames.append({"captured_at":at,"available_at":available,"pairs":pairs(observations)})
    return evaluate(cards,pulse,frames,decision=decision,previous=previous)
