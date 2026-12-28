"""Two observations of a fixed tennis prediction. No I/O, fitting or settlement."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import math
import os

from .market_blend import blend
from .match_winner_quote import MAX_PRICE_AGE, aware_time

ENV = "TBT_BLEND_TWO_WAVE"
PULSE_MAX_AGE = timedelta(hours=8)  # same contract as the stored Slovak board
SOURCES = {1: "primary", 2: "propline", 3: "the_odds_api", 5: "pulse_sk"}
SLOTS = ("player1", "player2")


def enabled():
    return os.getenv(ENV, "").strip().lower() == "true"


def number(value):
    if isinstance(value, bool):
        return None
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def identity(row):
    return tuple(str((row.get(slot) or {}).get("id") or "").strip() for slot in SLOTS)


def model_for(row):
    """Use only the original, oriented model number, including on repeated refreshes."""
    winner = str(row.get("winner_id") or "")
    ids = identity(row)
    if not all(ids) or len(set(ids)) != 2 or winner not in ids:
        return None
    model = number((row.get(SLOTS[ids.index(winner)]) or {}).get("probability"))
    return model if model is not None and .5 <= model < 1 else None


def start_time(row):
    starts = [aware_time(row[k]) for k in ("scheduled_at", "start_at", "start_time",
                                           "actual_start", "actual_start_at", "original_scheduled_at")
              if row.get(k) is not None]
    status = "".join(c for c in str(row.get("status") or "").lower() if c.isalpha())
    if (not starts or None in starts or row.get("live") or row.get("result") or row.get("runtime_match_started")
            or row.get("is_completed") or status in
            {"live", "inprogress", "started", "cancelled", "canceled", "finished", "completed",
             "ended", "retired", "abandoned", "interrupted", "postponed", "walkover"}):
        return None
    return min(starts)


@dataclass(frozen=True)
class Pair:
    """One verified book, one event and two opposite sides, in the source order."""
    event: str
    players: tuple[str, str]
    prices: tuple[float, float]
    book: str
    provider: int
    captured: datetime
    start: datetime
    provider_event: str = ""
    price_at: datetime | None = None
    source_id: str = ""
    consensus: bool = False  # stored classical median of several named books

    def usable(self, *, event, players, start, now):
        if (self.provider not in SOURCES or not self.book or (self.book.casefold() == "median" and not self.consensus)
                or not event or self.event != event or len(self.players) != 2
                or len(set(players)) != 2 or not all(players) or set(self.players) != set(players)
                or len(self.prices) != 2
                or not all(number(v) is not None and 1.01 <= float(v) <= 100 for v in self.prices)):
            return False
        if not all(aware_time(t) is not None for t in (now, start, self.start, self.captured)):
            return False
        if abs(self.start - start) > timedelta(minutes=30) or now >= min(self.start, start):
            return False
        age = PULSE_MAX_AGE if self.provider == 5 else MAX_PRICE_AGE
        if not timedelta(0) <= now - self.captured <= age:
            return False
        if self.price_at is not None:
            if aware_time(self.price_at) is None or self.price_at > self.captured:
                return False
            if self.provider == 5:
                return self.captured - self.price_at <= timedelta(hours=1)
            return now - self.price_at <= MAX_PRICE_AGE
        return True

    def price(self, winner):
        return float(self.prices[self.players.index(winner)])


def observed_pair(row):
    """The price already attached to the card: one named book, or a verified median.

    A classical median of at least two named books is the price BlinQ issues
    today, so it is kept whole. It is never decomposed into single books, and a
    book is never inferred from the provider.
    """
    b, m = row.get("betting") or {}, row.get("match_winner_market") or {}
    provider = b.get("provider_id")
    winner, players = str(row.get("winner_id") or ""), identity(row)
    stamp = aware_time(b.get("captured_at"))
    if (provider not in SOURCES or winner not in players or b.get("market") != "match_winner"
            or str(b.get("selection_id") or "") != winner or m.get("provider_id") != provider
            or not stamp or aware_time(m.get("captured_at")) != stamp):
        return None
    consensus = b.get("odds_price_basis") == "classical_median"
    if consensus:
        # Stored snapshots keep the provenance on the card only, so the market
        # may omit a field but must never contradict it.
        books, middle = b.get("odds_bookmakers"), b.get("odds_market_median") or {}
        if (not isinstance(books, list) or not all(books) or len(set(books)) != len(books) or len(books) < 2
                or b.get("odds_bookmaker_count") != len(books)
                or any(m.get(k) is not None and m[k] != b.get(k)
                       for k in ("odds_bookmakers", "odds_bookmaker_count"))
                or any(number(middle.get(side)) is None
                       or abs(number(middle[side]) - (number(m.get(side + "_odds")) or 0)) > 1e-3
                       for side in SLOTS)):
            return None
    elif any(d.get("odds_price_basis") == "classical_median" or d.get("odds_bookmaker_count") not in (None, 1)
             or len(d.get("odds_bookmakers") or []) > 1 for d in (b, m)):
        return None
    if any(m.get(k) is not None and str(m[k]) != str(b.get(k)) for k in (
            "odds_source", "odds_source_id", "odds_provider_event_id", "odds_bookmaker",
            "odds_price_basis", "odds_price_at", "odds_price_latest_at")):
        return None
    if b.get("odds_source") not in (None, SOURCES[provider]):
        return None
    source_id = str(b.get("odds_source_id") or "").strip()
    book = str(b.get("odds_bookmaker") or "").strip()
    if not book and provider == 1 and source_id:
        book = f"primary:{source_id}"
    if consensus:
        book = "median"
    elif not book or any(d.get("odds_bookmakers") and list(d["odds_bookmakers"]) != [book] for d in (b, m)):
        return None
    prices = tuple(number(m.get(side + "_odds")) for side in SLOTS)
    if None in prices or number(b.get("odds")) != prices[players.index(winner)]:
        return None
    first = aware_time(b.get("odds_price_at"))
    latest = aware_time(b.get("odds_price_latest_at"))
    if ((b.get("odds_price_at") is not None and first is None)
            or (b.get("odds_price_latest_at") is not None
                and (latest is None or latest > stamp or (first and latest < first)))):
        return None
    return Pair(str(row.get("event_id") or ""), players, prices, book, provider, stamp, start_time(row),
                str(b.get("odds_provider_event_id") or ""), first, source_id, consensus)


def choose(pairs, *, event, players, winner, start, now):
    """One current pair. Newest first, then best on that side, then stable book ID."""
    if winner not in players:
        return None
    valid = [p for p in pairs if p and p.usable(event=event, players=players, start=start, now=now)]
    return min(valid, key=lambda p: (-p.captured.timestamp(), -p.price(winner), p.book), default=None)


def two_wave(model, first, pulse=None, *, event, players, winner, start, now, issued_at=None):
    """Return display evidence only. A second observation never becomes a new prior.

    `issued_at` is the frozen observation boundary for an already public pick.
    A first price at issue (including Pulse) has no added label. A later Pulse
    price on an unpriced pick does have one, but cannot create a morning stake.
    """
    model = number(model)
    if (model is None or not .5 <= model < 1 or winner not in players
            or len(set(players)) != 2 or not all(players) or not event):
        return None
    args = dict(event=event, players=players, start=start, now=now)
    initial = first if first and first.usable(**args) else None
    valid_pulse = pulse and pulse.provider == 5 and pulse.usable(**args)
    if issued_at is not None and (not aware_time(issued_at) or issued_at > now):
        return None
    newer = bool(valid_pulse and (initial is None or pulse.captured > initial.captured)
                 and (issued_at is None or pulse.captured > issued_at))
    pair = pulse if newer else initial
    if pair is None:
        return {"wave": 0, "source": "model", "probability": model, "odds": None,
                "model_probability": model, "captured_at": None}
    price = pair.price(winner)
    opposite = float(pair.prices[1 - pair.players.index(winner)])
    fair = (1 / price) / (1 / price + 1 / opposite)
    return {
        "wave": 2 if newer and (first is not None or issued_at is not None) else 1,
        "source": SOURCES[pair.provider], "bookmaker": pair.book,
        "provider_event_id": pair.provider_event, "captured_at": pair.captured.isoformat(),
        "odds": price, "other_odds": opposite, "model_probability": model,
        "market_probability": fair, "probability": blend(model, fair),
    }
