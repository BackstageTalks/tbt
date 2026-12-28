"""Join the existing collector's board locally. Never call a provider or a store."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta
from threading import Thread
from types import SimpleNamespace

from pulse_sk_offer import BOOKS, match_events
from tbt.services.market_selection import attach_match_winner_market, _belongs_to_public_offer_day
from tbt.services.match_winner_quote import aware_time
from tbt.services.winner_wave import (
    Pair, PULSE_MAX_AGE, choose, identity, model_for, number, observed_pair, start_time, two_wave,
)


def prefetch_board(read):
    """One optional read in parallel with model preparation, no join or polling.

    The private reader already retries transport failures. A stalled store must
    not block publication or worker shutdown. No provider client is involved.
    """
    available = [SimpleNamespace(data={})]

    def fetch():
        try:
            available[0] = read()
        except Exception as exc:
            print("Optional winner board unavailable", type(exc).__name__, flush=True)

    try:
        Thread(target=fetch, daemon=True, name="stored-tennis-offer").start()
    except RuntimeError:
        print("Optional winner board unavailable", flush=True)
    return lambda: available[0]


def event_id(row):
    return str(row.get("event_id") or "").strip()


def context(row, now):
    return dict(event=event_id(row), players=identity(row), winner=str(row.get("winner_id") or ""),
                start=start_time(row), now=now)


def pulse_pairs(offer, rows, now):
    """Match both players and the scheduled start, reject ambiguous fixtures."""
    linked = {}
    events = [e for e in offer if isinstance(e, dict) and e.get("book") in BOOKS and e.get("event_id")
              and not e.get("live") and not e.get("suspended") and e.get("winner")]
    for event, matches in match_events(events, rows).items():
        row = next(r for r in rows if event_id(r) == event)
        slots = identity(row)
        for raw, order in matches:
            prices = raw["winner"]
            stamp, updated = aware_time(raw.get("captured_at")), aware_time(raw.get("source_updated_at"))
            if (not isinstance(prices, dict) or set(prices) != {"0", "1"} or not updated or not stamp
                    or updated > stamp or stamp - updated > timedelta(hours=1)):
                continue
            pair = Pair(event, (slots[order[0]], slots[order[1]]), (prices["0"], prices["1"]),
                        BOOKS[raw["book"]], 5, stamp, aware_time(raw.get("scheduled_at")),
                        str(raw["event_id"]), updated)
            if pair.usable(event=event, players=slots, start=start_time(row), now=now):
                linked.setdefault(event, []).append(pair)
    return linked


def all_pairs(row, propline, pulse, now):
    """All directly observed books, never the existing median or a cross-book pair."""
    event = event_id(row)
    players, start = identity(row), start_time(row)
    direct = observed_pair(row)
    books = [direct] if direct and direct.provider != 5 else []
    # The per-book pairs live only in memory. All source clocks must exist.
    for entry in propline.get(event, ()):
        if not entry.get("price_at") or not entry.get("book"):
            continue
        books.append(Pair(event, tuple(entry["players"]), tuple(entry["prices"]), entry["book"], 2,
                          aware_time(entry["captured_at"]), aware_time(entry["scheduled_at"]),
                          entry["provider_event"], aware_time(entry["price_at"])))
    books.extend(pulse.get(event, ()))
    return [p for p in books if p.usable(event=event, players=players, start=start, now=now)]


def price_row(row, pair, day):
    """Bind the complete contract to the original pick. VALUE retains its original row."""
    prices = [pair.price(pid) for pid in identity(row)]
    raw = [1 / price for price in prices]
    market = {
        "player1_odds": prices[0], "player2_odds": prices[1],
        "player1_implied_probability": raw[0] / sum(raw), "player2_implied_probability": raw[1] / sum(raw),
        "raw_overround": sum(raw) - 1, "odds_bookmaker": pair.book,
        "odds_bookmakers": [pair.book], "odds_bookmaker_count": 1,
        "odds_price_basis": "single_classical_book", "odds_provider_event_id": pair.provider_event,
        "odds_source_id": pair.source_id or None,
        "odds_price_at": (pair.captured if pair.provider == 5 else pair.price_at or pair.captured).isoformat(),
        "odds_price_latest_at": pair.captured.isoformat(),
    }
    return attach_match_winner_market(row, market, captured_at=pair.captured,
                                      provider_id=pair.provider, betting_day=day)


def prepare(predictions, offer, propline, *, now, day):
    """Prepare an optional selector view. The original prediction list is never edited."""
    rows = [r for r in predictions if isinstance(r, dict) and r.get("prediction_family") != "doubles"
            and _belongs_to_public_offer_day(r, day)]
    counts = Counter(event_id(r) for r in rows)
    # A missing or malformed optional board must not hide an API price.
    try:
        pulse = pulse_pairs(offer, rows, now)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        pulse = {}
    quotes = {}
    for row in rows:
        event = event_id(row)
        model = model_for(row)
        if not event or counts[event] != 1 or model is None:
            continue
        args = context(row, now)
        pairs = all_pairs(row, propline, pulse, now)
        api = choose((p for p in pairs if p.provider != 5), **args)
        # A median of several books is steadier than the best single price, which
        # would always flatter the selected side. Keep it when the card has one.
        issued = observed_pair(row)
        if issued and issued.consensus and issued.usable(event=event, players=args["players"],
                                                         start=args["start"], now=now):
            api = issued
        first = api or choose(pairs, **args)
        if first is None:
            continue
        evidence = two_wave(model, first, **args)
        # Keep the original API metadata, e.g. its opening prices and source ID.
        same = observed_pair(row)
        priced = row if same and (same.book, same.provider, same.captured, same.prices) == (
            first.book, first.provider, first.captured, first.prices) else price_row(row, first, day)
        quotes[event] = {"betting": priced["betting"], "match_winner_market": priced["match_winner_market"],
                         "issued_probability": evidence["probability"]}
    return quotes, pulse


def book_pairs(predictions, offer, propline, *, now, day):
    """Every named bookmaker's verified pair per match, for the separate ACCA ticket."""
    rows = [r for r in predictions if isinstance(r, dict) and r.get("prediction_family") != "doubles"
            and _belongs_to_public_offer_day(r, day)]
    try:
        pulse = pulse_pairs(offer, rows, now)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError):
        pulse = {}
    return {event_id(row): all_pairs(row, propline, pulse, now) for row in rows}


def _previous_by_key(feed):
    previous = {}
    for section in ("upcoming", "top_daily_picks", "prime_picks"):
        for row in (feed or {}).get(section) or []:
            if isinstance(row, dict) and isinstance(row.get("winner_wave"), dict):
                previous[section, event_id(row), frozenset(identity(row)), str(row.get("winner_id"))] = row["winner_wave"]
    return previous


def decorate(feed, prior_feed, pulse, *, now):
    """Derive a replaceable display overlay after the immutable daily snapshot.

    Read the model from the issued card, even when today's selector has changed.
    No publication, selected price, result, ROI or ordering field is overwritten.
    """
    previous = _previous_by_key(prior_feed)
    audit = []
    value = {event_id(row) for row in feed.get("value_picks") or []}
    for section in ("top_daily_picks", "prime_picks", "upcoming"):
        cards = []
        for original in feed.get(section) or []:
            row = dict(original)
            row.pop("winner_wave", None)
            cards.append(row)
            event, model, start = event_id(row), model_for(row), start_time(row)
            if (not event or model is None or start is None or row.get("prediction_family") == "doubles"
                    or event in value or row.get("market") not in (None, "match_winner")):
                continue
            args = context(row, now)
            prior = previous.get((section, event, frozenset(args["players"]), args["winner"]))
            if prior and prior.get("scheduled_at") != row.get("scheduled_at"):
                prior = None
            b = row.get("betting") or {}
            publication = next((p for p in row.get("market_publications") or []
                                if p.get("market") == "match_winner" and p.get("issued_at")
                                and str(p.get("selection_id")) == args["winner"]), {})
            # An old actual issue did not freeze a blended display probability.
            # Do not silently relabel it as a new two-wave issue.
            fixed = number(publication.get("issued_probability"))
            if publication and fixed is None and not prior:
                continue
            if publication:
                frozen_model = number(publication.get("model_probability"))
                if frozen_model is None or not .5 <= frozen_model < 1:
                    continue
                model = frozen_model
                if prior and number(prior.get("model_probability")) != model:
                    prior = None
            elif prior:
                frozen_model = number(prior.get("model_probability"))
                if frozen_model is None or not .5 <= frozen_model < 1:
                    prior = None
                else:
                    model = frozen_model
            initial = observed_pair(row)
            issued_at = (aware_time(publication.get("issued_at")) or aware_time(row.get("issued_at"))
                         or aware_time((prior or {}).get("first_seen_at")) or now)
            if prior:
                base = {k: prior.get(k) for k in ("issued_probability", "issued_odds", "first_seen_at",
                                                   "issued_captured_at", "issued_source", "issued_bookmaker")}
            else:
                first = two_wave(model, initial, **args)
                fixed = fixed if fixed is not None else number(row.get("issued_probability"))
                base = {
                    "first_seen_at": issued_at.isoformat(),
                    "issued_probability": fixed if fixed is not None else first["probability"],
                    "issued_odds": number(b.get("odds")) if section != "upcoming" or initial else None,
                    "issued_captured_at": b.get("captured_at"), "issued_source": b.get("odds_source"),
                    "issued_bookmaker": b.get("odds_bookmaker"),
                }
            # Repeated refreshes may see another API quote on an upcoming model row.
            # Only a genuinely *later* Pulse observation is allowed to refine it.
            boundary = max(issued_at, aware_time(base["issued_captured_at"]) or issued_at)
            latest = choose(pulse.get(event, ()), **args)
            update = two_wave(model, None, latest, issued_at=boundary, **args)
            view = {
                **base, "scheduled_at": row.get("scheduled_at"), "model_probability": model,
                "wave": int(base["issued_odds"] is not None), "source": base["issued_source"] or "model",
                "bookmaker": base["issued_bookmaker"], "captured_at": base["issued_captured_at"],
                "odds": base["issued_odds"], "probability": base["issued_probability"],
            }
            if (prior and prior.get("wave") == 2 and (last := aware_time(prior.get("captured_at")))
                    and (start <= now or timedelta(0) <= now - last <= PULSE_MAX_AGE)):
                view = dict(prior)
            if update and update["wave"] == 2 and latest.captured > (aware_time(view["captured_at"]) or boundary):
                view.update(update)
            row["winner_wave"] = view
            audit.append({"section": section, "event_id": event, "selection_id": args["winner"], **view})
        if section in feed:
            feed[section] = cards
    return audit
