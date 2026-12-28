"""One real-book ACCA candidate per day, independently issued and settled."""
from __future__ import annotations

from copy import deepcopy
from itertools import combinations
from math import prod
from datetime import timedelta
import os

from .market_selection import _market_card, _belongs_to_public_offer_day
from .top_policy import competition_group, rejection_reasons
from .market_blend import blend
from .winner_wave import identity, model_for, observed_pair, start_time, number
from .match_winner_quote import aware_time
from .price_integrity import post_start_winner_quote

ENV = "TBT_ACCA_TRIPLE"
ASSET = "acca_triple_ledger.json"
KEY = "acca_triple"
MIN_ODDS, MAX_ODDS = 1.20, 1.35
GRADED = {"won","lost","void"}
COMPETITIONS = {"ATP","WTA","Challenger","WTA 125"}


def enabled():
    return os.getenv(ENV, "").strip().lower() == "true"


def eligible_legs(rows, pairs_by_event, *, day, now, price_row):
    """Use only the original model and actual pair for each specific book."""
    catalog = {}
    counts = {}
    for row in rows:
        event = str(row.get("event_id") or "")
        counts[event] = counts.get(event,0)+1
    for row in rows:
        event = str(row.get("event_id") or "")
        model, players, start = model_for(row), identity(row), start_time(row)
        winner = str(row.get("winner_id") or "")
        if (not event or counts[event]!=1 or model is None or start is None
                or competition_group(row) not in COMPETITIONS
                or not _belongs_to_public_offer_day(row,day) or row.get("prediction_family")=="doubles"):
            continue
        direct = observed_pair(row)
        candidates = [*pairs_by_event.get(event,()),direct]
        newest = {}
        conflicts = set()
        for pair in candidates:
            if not pair or not pair.usable(event=event,players=players,start=start,now=now):
                continue
            book = pair.book.strip().casefold()
            # A primary provider's opaque source ID is not a verified
            # bookmaker identity. It can price one match in B1 but cannot
            # prove that three distinct legs are available at the same book.
            # A median of several books is a fair price, not a book either.
            if pair.consensus or book.startswith("primary:"): continue
            old = newest.get(book)
            if old is None or pair.captured>old.captured:
                newest[book]=pair
                conflicts.discard(book)
            elif pair.captured==old.captured and any(pair.price(x)!=old.price(x) for x in players):
                conflicts.add(book)
        for book,pair in newest.items():
            if book in conflicts: continue
            odds = pair.price(winner)
            if not MIN_ODDS <= odds <= MAX_ODDS: continue
            card = _market_card(price_row(row,pair,day))
            if card is None or post_start_winner_quote(card): continue
            # The ticket has its own fixed price interval. Preserve all other
            # current TOP identity/history/evidence and price-integrity guards.
            reasons=set(rejection_reasons(card))-{"missing_or_low_odds","probability_below_fixed_floor"}
            if reasons: continue
            other=pair.price(players[1-players.index(winner)])
            market=(1/odds)/(1/odds+1/other)
            names=[str((row.get(slot) or {}).get("name") or "") for slot in ("player1","player2")]
            catalog.setdefault(book,{})[event]={
                "event_id":event,"players":list(players),"player_names":names,
                "selection_id":winner,"selection":names[players.index(winner)],"odds":odds,
                "probability":blend(model,market),"model_probability":model,
                "bookmaker":pair.book,"source":pair.provider,"captured_at":pair.captured.isoformat(),
                "scheduled_at":start.isoformat(),"provider_event_id":pair.provider_event,
            }
    return catalog


def _distinct(legs):
    ids=[p for leg in legs for p in leg["players"]]
    return len(set(ids))==len(ids) and len({leg["event_id"] for leg in legs})==len(legs)


def choose_ticket(catalog, *, day, now, added, size=3):
    """Rank the surest available event set; pick highest product if same set."""
    books_for_event={}
    for book,items in catalog.items():
        for event in items:
            books_for_event.setdefault(event,set()).add(book)
    best=None
    for book,items in sorted(catalog.items()):
        for group in combinations(sorted(items),size):
            common=set.intersection(*(books_for_event[event] for event in group))
            # Visit each feasible combination exactly once, then retain the
            # highest actual common-book product for the same three matches.
            if not common or book!=min(common): continue
            choices=[]
            for common_book in common:
                legs=[catalog[common_book][event] for event in group]
                if _distinct(legs):
                    choices.append((-prod(x["odds"] for x in legs),common_book,legs))
            if not choices: continue
            product,chosen_book,legs=min(choices,key=lambda x:x[:2])
            legs=sorted(legs,key=lambda x:(-x["probability"],x["event_id"]))
            rank=(tuple((-leg["probability"],leg["event_id"]) for leg in legs),product,chosen_book)
            if best is None or rank<best[0]: best=(rank,legs)
    if best is None: return None
    _,legs=best
    return {"day":day,"bookmaker":legs[0]["bookmaker"],"legs":list(legs),
            "odds":prod(x["odds"] for x in legs),"probability":prod(x["probability"] for x in legs),
            "added":bool(added),"prepared_at":now.isoformat(),"issued_at":None,
            "status":"pending_confirmation","result":{"status":"pending","profit_units":None}}


def only_common_book_block(catalog,size=3):
    """Diagnostic: enough disjoint legs overall but no book can supply them."""
    merged={}
    for book in catalog.values(): merged.update(book)
    return any(_distinct(x) for x in combinations(merged.values(),size))


def empty_state():
    return {"schema":1,"tickets":[],"private_doubles":[]}


def validate_state(state):
    if not isinstance(state,dict) or state.get("schema")!=1: raise ValueError("invalid ACCA ledger")
    for key in ("tickets","private_doubles"):
        rows=state.get(key)
        if not isinstance(rows,list) or any(not isinstance(x,dict) or not x.get("day") for x in rows):
            raise ValueError("invalid ACCA ticket list")
        if len({x["day"] for x in rows})!=len(rows): raise ValueError("duplicate ACCA day")
    return state


def _grade(leg, source, issued):
    if not source or frozenset(identity(source))!=frozenset(leg["players"]): return None
    result=source.get("result") or {}
    start=aware_time(result.get("scheduled_at") or source.get("scheduled_at"))
    scheduled=aware_time(leg.get("scheduled_at"))
    actual=aware_time(result.get("actual_start_at") or source.get("actual_start_at")) or start
    if (not start or not scheduled or not actual or min(start,actual)<=issued
            or abs(start-scheduled)>timedelta(hours=24)
            or source.get("settlement_quarantine") or source.get("excluded_reason")):
        return None
    if result.get("status")=="void": return "void"
    winner=str(result.get("winner_id") or "")
    if winner in leg["players"] and type(result.get("correct")) is bool:
        return "won" if winner==leg["selection_id"] else "lost"
    return None


def settle(ticket, observed, now):
    if ticket["result"]["status"] in GRADED or not (issued:=aware_time(ticket.get("issued_at"))):
        return ticket
    statuses=[_grade(leg,observed.get(leg["event_id"]),issued) for leg in ticket["legs"]]
    if "lost" in statuses: outcome,units="lost",-1.
    elif any(x is None for x in statuses): return ticket
    elif all(x=="void" for x in statuses): outcome,units="void",0.
    else: outcome,units="won",prod(leg["odds"] for leg,state in zip(ticket["legs"],statuses) if state=="won")-1
    return {**ticket,"result":{"status":outcome,"profit_units":units,"leg_statuses":statuses,
                               "settled_at":now.isoformat()}}


def update(state, catalog, records, *, day, now, morning):
    state=deepcopy(validate_state(state))
    observed={}
    for row in records:
        event=str(row.get("event_id") or "")
        observed[event]=row if event not in observed else None
    for key,size in (("tickets",3),("private_doubles",2)):
        rows=[settle(x,observed,now) for x in state[key]]
        if not any(x["day"]==day for x in rows):
            ticket=choose_ticket(catalog,day=day,now=now,added=not morning,size=size)
            if ticket:
                if size==2:
                    ticket={**ticket,"status":"measurement_only","issued_at":now.isoformat()}
                rows.append(ticket)
        state[key]=rows
    return state


def confirm(state, shown, *, now):
    result=deepcopy(validate_state(state))
    if not shown: return result
    for i,ticket in enumerate(result["tickets"]):
        if ticket["day"]!=shown.get("day"): continue
        if ticket.get("issued_at"):
            # Idempotent retry may still carry the pre-confirmation presentation.
            if _contract(ticket)!=_contract(shown): raise ValueError("changed ACCA contract")
            return result
        if ticket!=shown: raise ValueError("different ACCA pending candidate")
        from .winner_wave import PULSE_MAX_AGE
        from .match_winner_quote import MAX_PRICE_AGE
        if (now>=min(aware_time(x["scheduled_at"]) for x in ticket["legs"])
                or any(not timedelta(0)<=now-aware_time(leg["captured_at"])<=(PULSE_MAX_AGE if leg["source"]==5 else MAX_PRICE_AGE)
                       for leg in ticket["legs"])):
            result["tickets"][i]={**ticket,"status":"expired_unpublished"}
        else:
            result["tickets"][i]={**ticket,"status":"issued","issued_at":now.isoformat()}
        return result
    raise ValueError("missing ACCA pending candidate")


def _contract(ticket):
    return {k:ticket.get(k) for k in ("day","bookmaker","legs","odds","probability","added","prepared_at")}


def stats(rows):
    graded=[r for r in rows if r.get("issued_at") and r["result"]["status"] in {"won","lost"}]
    units=sum(r["result"]["profit_units"] for r in graded)
    return {"settled":len(graded),"won":sum(r["result"]["status"]=="won" for r in graded),
            "profit_units":units,"roi":units/len(graded) if graded else None,
            "review_after":100,"profit_proven":False}


def display(state,day,now):
    tickets=validate_state(state)["tickets"]
    return {"ticket":deepcopy(next((x for x in tickets if x["day"]==day and x["status"]!="expired_unpublished"
                and (x.get("issued_at") or now<min(aware_time(leg["scheduled_at"]) for leg in x["legs"]))),None)),
            "results":deepcopy([x for x in tickets if x.get("issued_at") and x["result"]["status"] in GRADED]),
            "stats":stats(tickets)}
