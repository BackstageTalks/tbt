"""Read-only, same-contract closing prices and separate no-margin movement."""
from __future__ import annotations

import os
from collections import defaultdict
from datetime import timedelta
from statistics import median

from closing_archives import prop_frames
from closing_receipts import price, same_contract, stamp
from issued_replay_evidence import frozen_snapshot
from propline_evening_quotes import _event_identity
from pulse_sk_clv import contract, same_pulse_contract, verified_actual

HOUR = timedelta(hours=1)
WINNERS = ("MATCH_RESULT", "h2h")


def _players(row):
    return [row.get(k) or {} for k in ("player1", "player2")]


def _order(names, row, start):
    """Reuse the collector's unique pair orientation, never a surname-only join."""
    if len(set(names)) != 2 or not all(isinstance(s, str) and s.strip() for s in names):
        return None
    own = [p.get("name") for p in _players(row)]
    if own == list(names):
        return {0: 0, 1: 1}
    if own == list(reversed(names)):
        return {0: 1, 1: 0}
    return _event_identity({"players": list(names), "scheduled_at": start}, row)


def _pair(items):
    if len(items) != 2 or any(not price(q.get("odds")) for q in items):
        return False
    q, other = items
    if any(q.get(k) != other.get(k) for k in ("home", "away", "home_id", "away_id", "completed_at")):
        return False
    if q["provider"] == "rapidapi":
        sides = {str(q.get("home_id")), str(q.get("away_id"))}
        return len(sides) == 2 and sides == {str(item.get("selection_id")) for item in items}
    if q["market"] == "MATCH_RESULT":
        sides = {"HOME", "AWAY"}
    elif q["market"] == "h2h":
        sides = {q["home"], q["away"]}
    else:
        return {str(item["selection"]).lower() for item in items} == {"over", "under"}
    return len(sides) == 2 and sides == {item["selection"] for item in items}


def pairs(rows):
    groups = defaultdict(list)
    for q in rows:
        key = tuple(q.get(k) for k in ("provider", "event_id", "bookmaker", "market", "line",
                                        "subject", "archive_source", "captured_at", "scheduled_at"))
        groups[key].append(q)
    return [items for items in groups.values() if _pair(items)]


def _chosen(pair, row, x, start):
    q = pair[0]
    if q["market"] not in WINNERS or q.get("line") is not None:
        return None
    order = _order((q.get("home"), q.get("away")), row, start)
    if order is None:
        return None
    ids = [str(p.get("id") or "") for p in _players(row)]
    selected = str(x.get("selection_id") or "")
    if not all(ids) or ids.count(selected) != 1:
        return None
    slot = next(i for i, j in order.items() if j == ids.index(selected))
    side = ("HOME", "AWAY")[slot] if q["market"] == "MATCH_RESULT" else (q["home"], q["away"])[slot]
    return pair if q["selection"] == side else pair[::-1]


def strict_order(names, proof, row):
    """Only frozen identities, never inferred aliases or prices."""
    frozen = (proof or {}).get("players") or {}
    native = _players(row)
    ids = [str(p.get("id") or "").strip() for p in native]
    if len(set(ids)) != 2 or not all(ids):
        return None
    own = []
    for index, key in enumerate(("player1", "player2")):
        player = frozen.get(key) or {}
        name = player.get("name")
        if (str(player.get("id") or "") != ids[index] or name != native[index].get("name")
                or not isinstance(name, str) or not name.strip()):
            return None
        own.append(name)
    if len(set(own)) != 2 or len(names) != 2 or set(names) != set(own):
        return None
    return {i: own.index(name) for i, name in enumerate(names)}


def _book_contract(row, x, proof, pulse, start, issued):
    """A provider spelling can be bound only via the exact *issued* sample.

    This mapping is private. No late price is used to infer which native player
    won the selection. Older archives without individual capture clocks can
    still match exact names, but cannot establish a spelling change.
    """
    strict = os.getenv("BLINQ_STRICT_PULSE_IDENTITY") == "true"
    base = contract(row, x, proof) if proof else None
    if not base:
        return None
    if strict and (not row.get("event_id") or str(row["event_id"]) != str(proof.get("event_id"))
                   or stamp(proof.get("scheduled_at")) != start or issued >= start):
        return None
    when = stamp(proof.get("market_captured_at"))
    if not when or not when <= issued or proof.get("odds") != x.get("odds"):
        return None
    native = [proof["players"][side] for side in ("player1", "player2")]
    if any(str(a.get("id")) != str(b.get("id")) or a.get("name") != b.get("name")
           for a, b in zip(native, _players(row))):
        return None
    linked = []
    for pair in pulse:
        q = pair[0]
        if (not q.get("per_event") or q["captured_at"] != when or q["completed_at"] > issued
                or q["scheduled_at"] != start or any(q[k] != base[k] for k in
                ("bookmaker", "event_id", "market", "line"))):
            continue
        if strict and (q.get("provider") != "pulse_sk" or not when <= q["completed_at"] <= issued):
            return None
        names = (q["home"], q["away"])
        order = strict_order(names, proof, row) if strict else _order(names, row, start)
        if not order:
            return None
        by_native = names if order[0] == 0 else names[::-1]
        updated = {**base, "players": by_native}
        if base["market"] == "MATCH_RESULT":
            winner = proof.get("two_way_match_winner") or {}
            original = [winner.get(side + "_odds") for side in ("player1", "player2")]
            if stamp(winner.get("captured_at")) != when or any(
                original[order[("HOME", "AWAY").index(item["selection"])]] != item["odds"]
                for item in pair
            ):
                return None
            updated["side"] = by_native[base["players"].index(base["side"])]
        if [item["odds"] for item in pair if same_pulse_contract(updated, item)] != [x["odds"]]:
            return None
        linked.append(updated)
    if strict:
        return linked[0] if len(linked) == 1 else None
    return linked[0] if len(linked) == 1 else base if not linked else None


def _observation(selected):
    q, other = selected
    return dict(selected=q["odds"], other=other["odds"], captured_at=stamp(q["captured_at"]).isoformat(),
                completed_at=stamp(q.get("completed_at") or q["captured_at"]).isoformat())


def _pp(point):
    return 100 * point["other"] / (point["selected"] + point["other"])


def movement(books, cutoff):
    """Paired de-vigged changes in percentage points, independent of issued odds."""
    common = {}
    for book, data in books.items():
        first, last = data["first"], data["last"]
        if (stamp(first["completed_at"]) < stamp(last["captured_at"])
                and timedelta(0) <= cutoff - stamp(last["captured_at"]) <= HOUR):
            common[book] = data
    if not common:
        return {}
    sharp = [key for key in common if key.casefold() == "pinnacle"]
    if len(sharp) == 1:
        common = {sharp[0]: common[sharp[0]]}
    changes = [_pp(d["last"]) - _pp(d["first"]) for d in common.values()]
    return dict(movement_pp=median(changes), movement_basis="pinnacle" if len(sharp) == 1 else "common_median",
                movement_at=max(stamp(d["last"]["captured_at"]) for d in common.values()).isoformat(),
                movement_books=len(common))


def _market_pairs(frames, row, x, start, *, whole_board):
    if x["market"] != "match_winner":
        return {}
    by_book = defaultdict(list)
    for at, frame in frames:
        for pair in frame:
            q = pair[0]
            picked = _chosen(pair, row, x, start)
            if picked:
                by_book[q["bookmaker"]].append((at, q["event_id"], _observation(picked)))
    out = {}
    for book, rows in by_book.items():
        if not book or len({eid for _, eid, _ in rows}) != 1 or len({at for at, _, _ in rows}) != len(rows):
            continue
        first, last = rows[0], rows[-1]
        # All books in a whole-board move must be present at both endpoints.
        if whole_board and (first[0] != frames[0][0] or last[0] != frames[-1][0]):
            continue
        out[book] = dict(event_id=first[1], first=first[2], last=last[2])
    return out


class Evidence:
    """The confirmed batch is small; filter by schedule before decoding quote deltas."""

    def __init__(self, source, first, last, now, starts, *, historical_actual=None, issued_identity=None):
        self.by_event = defaultdict(list)
        self.by_start = defaultdict(list)
        self.hourly = defaultdict(list)
        self.actual = source.actual(now)
        self.historical_actual = historical_actual
        self.issued_identity = issued_identity
        for q in source.legacy(first, last):
            if stamp(q["scheduled_at"]) in starts:
                self.by_event[str(q["event_id"])].append(q)
        for q in source.pulse(first - timedelta(hours=8), last):
            if q["scheduled_at"] in starts:
                self.by_start[q["scheduled_at"]].append(q)
        self.pulse_observed = getattr(source, "pulse_observed", {})
        self.by_event = {eid: pairs(rows) for eid, rows in self.by_event.items()}
        self.by_start = {at: pairs(rows) for at, rows in self.by_start.items()}
        for doc in source.hourly(first, last):
            wanted = {eid for eid, meta in doc["events"].items()
                      if stamp(meta.get("commence_time")) in starts and not meta.get("doubles")}
            for at, rows in prop_frames(doc, wanted, first, last):
                self.hourly[at].extend(pairs(rows))

    def quote(self, key, row, x, now, lead):
        start, issued = stamp(row["scheduled_at"]), stamp(x["issued_at"])
        proof = frozen_snapshot(row, x)
        actual = verified_actual(row, x, proof, self.actual, now) if proof else None
        # A current worker buffer is an observed actual clock, not the mature
        # independently pinned historical identity and complete retention chain.
        from pulse_sk_clv import ArchiveEvidence, IssuedIdentityEvidence
        strict_actual = (verified_actual(row, x, proof, self.historical_actual, now, self.issued_identity)
                         if proof and isinstance(self.historical_actual, ArchiveEvidence)
                         and isinstance(self.issued_identity, IssuedIdentityEvidence) else None)
        if strict_actual and actual and strict_actual != actual:
            return dict(publication_hash=key, market=x["market"], section=x["section"],
                        closing_quality="actual_clock_conflict", closing_odds=None, last_known_odds=None,
                        clv_pct=None, actual_observation_clv_pct=None, scheduled_proxy_clv_pct=None, movement_pp=None, pulse_pairs={})
        actual = strict_actual or actual
        cutoff = min(start, actual or start, stamp(row.get("original_scheduled_at")) or start)
        out = dict(publication_hash=key, market=x["market"], section=x["section"],
                   selection_id=x.get("selection_id"), issued_at=issued.isoformat(),
                   issued_odds=x["odds"] if price(x.get("odds")) else None,
                   scheduled_at=start.isoformat(), target_at=(start-timedelta(minutes=max(0,lead))).isoformat(), lead_minutes=lead,
                   observed_at=now.isoformat(), clock_basis="strict_actual" if strict_actual else "actual_observation" if actual else "scheduled",
                   actual_started_at=actual.isoformat() if actual else None, received_at=None,
                   closing_quality="missing", closing_odds=None, last_known_odds=None,
                   clv_pct=None, actual_observation_clv_pct=None, scheduled_proxy_clv_pct=None, movement_pp=None, pulse_pairs={})
        if (x.get("publication_status") != "published" or x.get("excluded_reason")
                or not issued < cutoff or not row.get("event_id") or not x.get("selection_id")
                or (proof and (stamp(proof.get("scheduled_at")) != start or proof.get("odds") != x.get("odds")))
                or ((x.get("issued_snapshot") or x.get("prepared_snapshot")) and not proof)):
            return out
        result = x.get("result") or {}
        if result.get("scheduled_at") and stamp(result["scheduled_at"]) != start:
            return out
        # A conflicting explicit clock is never an excuse to fall back to schedule.
        if (str(row["event_id"]) in self.actual and not actual) or "__history_incomplete__" in self.actual:
            return out
        for scope in (row, result):
            for field in ("actual_start", "actual_start_at", "actual_started_at"):
                if scope.get(field) not in (None, "") and (not actual or stamp(scope[field]) != actual):
                    return out
        end = min(cutoff, start-timedelta(minutes=max(0,lead))+timedelta(microseconds=1), now + timedelta(microseconds=1))
        pulse = self.by_start.get(start, [])
        book_contract = _book_contract(row, x, proof, pulse, start, issued) if x.get("odds_source") == "pulse_sk" else None
        pulse_frames = defaultdict(list)
        for pair in pulse:
            q = pair[0]
            if issued <= q["requested_at"] <= q["captured_at"] <= q["completed_at"] < end:
                pulse_frames[q["captured_at"]].append(pair)
        pulse_frames = sorted(pulse_frames.items())
        out["pulse_pairs"] = _market_pairs(pulse_frames, row, x, start, whole_board=False)
        out["pulse_pairs"] = {book:data for book,data in out["pulse_pairs"].items()
                              if not any(stamp(data["last"]["completed_at"]) < t < end
                                         for t in self.pulse_observed.get(book, ())) }
        hourly = [(at, [pair for pair in frame if pair[0]["scheduled_at"] == start
                        and pair[0]["requested_at"] >= issued])
                  for at, frame in sorted(self.hourly.items()) if issued <= at < end]
        # Start at the first successful post-issue observation of the event, never
        # at a later favourable price. Empty final ticks preserve withdrawals.
        while hourly and not any(_chosen(p, row, x, start) for p in hourly[0][1]):
            hourly.pop(0)
        prop = _market_pairs(hourly, row, x, start, whole_board=True)
        for provider, books in (("propline", prop), ("pulse_sk", out["pulse_pairs"])):
            moved = movement(books, min(actual or start, now))
            if moved:
                out.update(moved, movement_source=provider)
                break
        if not out["issued_odds"] or x.get("odds_price_basis") == "classical_median":
            return out
        possible = []
        ids = {str(row["event_id"]), str(x.get("odds_provider_event_id"))}
        # A full board supersedes previous PropLine observations, including
        # a prior conventional board if the contract has since been withdrawn.
        latest = max((at for at in self.hourly if issued < at < end), default=None)
        for eid in ids:
            for pair in self.by_event.get(eid, []):
                q = pair[0]
                at = stamp(q["captured_at"])
                if q.get("provider") == "propline" and latest and at <= latest:
                    continue
                if stamp(q["scheduled_at"]) == start and issued < at < end:
                    possible.extend(item for item in pair if same_contract(row, x, item))
        if latest:
            for pair in self.hourly[latest]:
                q = pair[0]
                if q["scheduled_at"] == start and q["requested_at"] >= issued:
                    possible.extend(item for item in pair if same_contract(row, x, item))
        if book_contract:
            listed = [q for at, frame in pulse_frames if at > issued
                      for pair in frame for q in pair if same_pulse_contract(book_contract, q)]
            # A later independently completed full scan of this bookmaker
            # with no matching contract is a withdrawal, not last known closing.
            latest_book = max((t for t in self.pulse_observed.get(book_contract["bookmaker"], ())
                               if issued < t < end), default=None)
            possible.extend(q for q in listed
                            if not latest_book or q["completed_at"] >= latest_book)
        if not possible:
            return out
        at = max(stamp(q["captured_at"]) for q in possible)
        latest_quotes = [q for q in possible if stamp(q.get("completed_at") or q["captured_at"]) >= at]
        if len({q["odds"] for q in latest_quotes}) != 1:
            return {**out, "closing_quality": "ambiguous"}
        close = max(latest_quotes, key=lambda q: stamp(q["captured_at"]))
        out.update(last_known_odds=close["odds"], received_at=at.isoformat(),
                   source=close["archive_source"], provider=close["provider"], closing_quality="last_known")
        if now < (actual or start) or (actual or start) - at > HOUR:
            return out
        # Preserve the clock distinction. A scheduled proxy can never become
        # verified historical CLV, even with a perfectly comparable quote.
        same_named_book = (close.get("provider") in ("propline", "pulse_sk")
                           and bool(x.get("odds_bookmaker")) and x["odds_bookmaker"] == close.get("bookmaker"))
        out.update(closing_quality="closing", closing_odds=close["odds"],
                   contract_scope="same_book_contract" if same_named_book else "same_provider_unknown_book")
        # A provider route without a named bookmaker is never strict same-book
        # CLV, even when its native actual-start receipt later matures.
        field = ("clv_pct" if strict_actual else "actual_observation_clv_pct") if actual and same_named_book else "scheduled_proxy_clv_pct" if not actual else None
        if field:
            out[field] = 100 * (out["issued_odds"] / close["odds"] - 1)
        return out
