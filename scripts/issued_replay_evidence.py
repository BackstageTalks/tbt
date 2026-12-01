"""Private evidence admission for aggregate-only research. No network here."""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from math import isclose, isfinite
import hashlib
import json
import re
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Bratislava")
WIN_SECTIONS = frozenset({"top_daily", "prime", "value"})
SECTIONS = WIN_SECTIONS | {"ace"}
PROVIDERS = {"primary": "rapidapi", "rapidapi": "rapidapi",
             "tennisapi_provider_1": "rapidapi", "propline": "propline",
             "fortuna_sk": "fortuna_sk", "the_odds": "the_odds",
             "the_odds_api": "the_odds"}
TOURS = frozenset({"ATP", "WTA", "CHALLENGER", "ITF", "ATP CHALLENGER",
                   "WTA 125", "ITF MEN", "ITF WOMEN", "GRAND SLAM"})


def obj(x):
    return x if isinstance(x, dict) else {}


def stamp(x):
    if not isinstance(x, (str, datetime)):
        return None
    try:
        dt = datetime.fromisoformat(x.replace("Z", "+00:00")) if isinstance(x, str) else x
        return dt.astimezone(timezone.utc) if dt.utcoffset() is not None else None
    except (ValueError, OverflowError):
        return None


def num(x, low, high, *, open_low=False):
    if x is None or isinstance(x, bool):
        return None
    try:
        n = float(x)
        return n if isfinite(n) and (low < n if open_low else low <= n) and n <= high else None
    except (ValueError, TypeError, OverflowError):
        return None


def ident(x):
    if isinstance(x, bool) or not isinstance(x, (str, int)):
        return None
    s = str(x).strip()
    return s if re.fullmatch(r"[A-Za-z0-9._:-]{1,128}", s) else None


def offer_day(when):
    local = when.astimezone(TZ)
    return (local.date() - timedelta(days=local.time() < time(6))).isoformat()


def commitment_digest(row, pub):
    # Same frozen 15-field contract as publication._prepared_market_commitment_hash.
    keys = ("odds","model_probability","edge","expected_value","betting_day",
            "projection","opponent_projection","projection_scope","projection_metric",
            "projection_confidence","projection_label")
    data = [str(row.get("event_id") or "").strip(),
            *(str(pub.get(k) or "").strip() for k in ("section","market","selection_id")),
            *(pub.get(k) for k in keys)]
    raw = json.dumps(data,ensure_ascii=False,sort_keys=True,separators=(",",":"),default=str).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def frozen_snapshot(row, pub):
    snapshot = obj(pub.get("issued_snapshot"))
    prepared = obj(pub.get("prepared_snapshot"))
    issued = stamp(pub.get("issued_at"))
    generated = stamp(snapshot.get("feed_generated_at"))
    prepared_at = stamp(snapshot.get("prepared_at"))
    expected = dict(prepared, source="pre_deploy_feed_confirmed", confirmed_at=pub.get("issued_at"))
    if (snapshot != expected or prepared.get("schema") != 2 or prepared.get("source") != "pre_deploy_feed"
            or generated is None or prepared_at is None or issued is None or not generated <= prepared_at <= issued
            or snapshot.get("commitment_sha256") != commitment_digest(row, pub)):
        return None
    if (ident(snapshot.get("event_id")) != ident(row.get("event_id"))
            or ident(snapshot.get("selection_id")) != ident(pub.get("selection_id"))
            or snapshot.get("section") != pub.get("section") or snapshot.get("market") != pub.get("market")
            or not snapshot.get("model_version") or snapshot.get("model_version") != pub.get("model_version")):
        return None
    return snapshot


def normalized_rows(ledger, since, until, *, now):
    if not isinstance(ledger, list):
        raise ValueError("Invalid issued ledger schema")
    counts = Counter({k:0 for k in ("considered", "legacy_or_unproven", "identity_or_contract",
                                    "time_or_day_conflict", "duplicate_conflict", "duplicate_exact",
                                    "eligible", "raw_settled_time_missing", "missing_actual_start")})
    output, conflicts = {}, set()
    for row in ledger:
        for pub in obj(row).get("market_publications") or []:
            pub = obj(pub)
            section = pub.get("section")
            issued = stamp(pub.get("issued_at"))
            if (section not in SECTIONS or pub.get("publication_status") != "published"
                    or issued is None or not since.isoformat() <= offer_day(issued) <= until.isoformat()):
                continue
            counts["considered"] += 1
            if pub.get("excluded_reason"):
                counts["identity_or_contract"] += 1
                continue
            proof = frozen_snapshot(row, pub)
            if proof is None:
                counts["legacy_or_unproven"] += 1
                continue
            result = obj(pub.get("result"))
            scheduled = stamp(proof.get("scheduled_at"))
            observed = stamp(result.get("scheduled_at"))
            # Never backdate a pick by using an updated later fixture time.
            actual = stamp(result.get("actual_started_at") or result.get("actual_start_at"))
            starts = [x for x in (scheduled, observed, actual) if x is not None]
            day = pub.get("betting_day")
            if (scheduled is None or not starts or issued >= min(starts) or issued > now
                    or day != offer_day(issued) or day != offer_day(scheduled)):
                counts["time_or_day_conflict"] += 1
                continue
            if actual is None:
                counts["missing_actual_start"] += 1
            event, selected = ident(row.get("event_id")), ident(pub.get("selection_id"))
            players = obj(proof.get("players"))
            ids = [ident(obj(players.get(side)).get("id")) for side in ("player1", "player2")]
            if not event or not selected or None in ids or ids[0] == ids[1] or selected not in ids:
                counts["identity_or_contract"] += 1
                continue
            market = pub.get("market")
            contract, line, side = None, None, None
            quote = obj(proof.get("two_way_match_winner"))
            betting = obj(proof.get("betting"))
            odds = num(proof.get("odds"), 1, 100, open_low=True)
            selected_native = ids.index(selected)
            other = None
            captured = stamp(proof.get("market_captured_at"))
            model = num(proof.get("model_probability"), 0, 1)
            blinq = num(proof.get("blinq_probability"), 0, 1)
            if section in WIN_SECTIONS and market == "match_winner":
                odds_pair = [num(quote.get(f"player{i}_odds"), 1, 100, open_low=True) for i in (1, 2)]
                if (odds is not None and odds_pair[selected_native] is not None
                        and isclose(odds, odds_pair[selected_native], rel_tol=0, abs_tol=.0001)
                        and captured is not None and captured <= issued):
                    other = odds_pair[1-selected_native]
                else:
                    odds = None
            elif section == "ace" and market == "aces":
                ace = obj(proof.get("ace_ou_probability_evidence"))
                contract, line, side = pub.get("price_contract"), num(pub.get("market_line"), 0, 100), pub.get("ou_side")
                if (contract != "player_total_ou" or line is None or side not in {"over", "under"}
                        or ace.get("schema") != 1 or ident(ace.get("selection_id")) != selected
                        or ident(ace.get("event_id")) != event or ace.get("line") != line or ace.get("side") != side
                        or stamp(ace.get("scheduled_at")) != scheduled):
                    counts["identity_or_contract"] += 1
                    continue
                ac = obj(ace.get("quote"))
                probs = obj(ace.get("probabilities"))
                model = num(probs.get("win"), 0, 1)
                blinq = None
                captured = stamp(ac.get("captured_at"))
                if not (ac.get("source") in {"rapidapi","propline","fortuna_sk"} and captured is not None
                        and captured <= issued and num(ac.get("decimal_odds"),1,100,open_low=True)==odds):
                    odds = None
            else:
                counts["identity_or_contract"] += 1
                continue
            if num(pub.get("odds"), 1, 100, open_low=True) != odds:
                odds, other = None, None
            if result.get("status") in {"void", "push"}:
                outcome = "void"
            elif result.get("correct") is True:
                outcome = "win"
            elif result.get("correct") is False:
                outcome = "loss"
            else:
                outcome = "pending"
            settled_at = stamp(result.get("corrected_at") or result.get("settled_at"))
            if outcome in {"win", "loss", "void"} and not (settled_at and issued < settled_at <= now
                                                           and settled_at >= min(starts)):
                counts["raw_settled_time_missing"] += 1
                outcome, settled_at = "pending", None
            provider = PROVIDERS.get(betting.get("odds_source") or quote.get("odds_source"))
            if section=="ace":
                provider = PROVIDERS.get(obj(obj(proof.get("ace_ou_probability_evidence")).get("quote")).get("source"))
            book = betting.get("odds_bookmaker") or quote.get("odds_bookmaker")
            if not isinstance(book,str) or not 1 <= len(book.strip()) <= 96:
                book = None
            provider_event_id = ident(betting.get("odds_provider_event_id") or quote.get("odds_provider_event_id"))
            # Names are never exposed. The CLV module may use them only after a
            # stable provider event and exact bookmaker already match.
            tour = str(row.get("tour") or "").upper()
            variant = {
                "day":day,"section":section,"event_id":event,"selection_id":selected,
                "tour":tour if tour in TOURS else "OTHER","tournament_id":ident(row.get("tournament_id")),
                "scheduled":min(scheduled, observed) if observed is not None else scheduled,
                "actual_start":actual,"issued":issued,"market":market,"market_captured":captured,
                "odds":odds,"other_odds":other,"outcome":outcome,"settled_at":settled_at,
                "model_probability":model,"blinq_probability":blinq,"rank_probability":None,
                "book":book.strip() if book else None,"provider":provider,"provider_event_id":provider_event_id,
                "price_contract":contract,"line":line,"side":side,"evidence":proof,
            }
            key = (day, section, event, selected, market, contract, line, side)
            old = output.get(key)
            if key in conflicts:
                continue
            if old is not None and old != variant:
                output.pop(key)
                conflicts.add(key)
                counts["duplicate_conflict"] += 1
            elif old is not None:
                counts["duplicate_exact"] += 1
            else:
                output[key] = variant
    counts["eligible"] = len(output)
    return list(output.values()), dict(counts)


def proven_offer_days(snapshot, rows, since, until):
    """Only a complete final offer verified by the cutoff counts as a day."""
    sections = {"top_daily_picks":"top_daily","prime_picks":"prime","value_picks":"value","ace_picks":"ace"}
    final = obj(snapshot.get("final_offer"))
    day = snapshot.get("betting_day")
    try:
        day_obj = date.fromisoformat(day)
    except (TypeError, ValueError):
        return ()
    confirmed = stamp(final.get("confirmed_at"))
    day_start = datetime.combine(day_obj, time(6), TZ)
    cut = day_start + timedelta(minutes=1)
    if (snapshot.get("schema") != 1 or snapshot.get("confirmed_only") is not True
            or not since <= day_obj <= until or day_obj.isoformat() != day
            or final.get("schema") != 1 or final.get("status") != "final" or final.get("betting_day") != day
            or not confirmed or not day_start <= confirmed <= cut
            or confirmed != stamp(snapshot.get("generated_at"))):
        return ()
    frozen_premium = {
        "betting_day":day,
        "source_feed_generated_at":snapshot.get("source_feed_generated_at"),
        "top_daily_rule":obj(snapshot.get("market_selection")).get("top_daily_rule"),
        "sections":{key:snapshot.get(key) for key in ("top_daily_picks","value_picks","ace_picks")},
    }
    encoded = json.dumps(frozen_premium,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode("utf-8")
    if final.get("premium_sha256") != hashlib.sha256(encoded).hexdigest():
        return ()
    totals = obj(snapshot.get("totals"))
    expect = set()
    for name, section in sections.items():
        bucket = snapshot.get(name)
        if not isinstance(bucket,list) or type(totals.get(name)) is not int or len(bucket) != totals[name]:
            return ()
        for row in bucket:
            if not isinstance(row,dict):
                return ()
            market = row.get("market") or ("match_winner" if section != "ace" else None)
            if section=="ace" and market in {"most_aces","double_faults"}:
                continue
            if (section=="ace" and market!="aces") or (section!="ace" and market!="match_winner"):
                return ()
            event = ident(row.get("event_id"))
            chosen = ident(row.get("selection_id") or obj(row.get("betting")).get("selection_id"))
            line = num(row.get("market_line"),0,100) if section=="ace" else None
            side = row.get("ou_side") if section=="ace" else None
            contract=(section,event,chosen,market,line,side)
            if (not event or not chosen or contract in expect
                    or (section=="ace" and (line is None or side not in {"over","under"}))):
                return ()
            expect.add(contract)
    relevant = [r for r in rows if r["day"]==day and r["issued"]<cut]
    observed={(r["section"],r["event_id"],r["selection_id"],r["market"],r["line"],r["side"])
              for r in relevant}
    if not observed==expect or any(r["actual_start"] is None or r["odds"] is None for r in relevant):
        return ()
    return (day,)
