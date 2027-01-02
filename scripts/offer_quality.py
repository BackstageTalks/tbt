"""Private daily aggregates. A later schedule never repairs strict pair evidence."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from market_anchor_shadow import _odds, _prob, _utc, market_evidence


def metrics(rows, available):
    days = {d for d, *_ in rows}
    graded = [(d, y, p, o) for d, y, p, o in rows if y is not None]
    priced = [y*o-1 for _, y, _, o in graded if o is not None]
    n = len(graded)
    return dict(issued=len(rows), observed_days=len(available), active_days=len(days),
                empty_days=len(available-days), winning_days=len({d for d, y, _, _ in graded if y}),
                settled=n, wins=sum(y for _, y, _, _ in graded),
                hit=sum(y for _, y, _, _ in graded)/n if n else None,
                mean_probability=sum(p for _, _, p, _ in graded)/n if n else None,
                brier=sum((p-y)**2 for _, y, p, _ in graded)/n if n else None,
                priced=len(priced), roi=sum(priced)/len(priced) if priced else None)


def quality(ledger):
    reasons = Counter()
    groups = defaultdict(list)
    days = set()
    seen = set()
    zone = ZoneInfo("Europe/Bratislava")
    for record in ledger:
        for pub in record.get("market_publications") or []:
            section = pub.get("section")
            if (section not in ("top_daily","prime","value") or pub.get("market") != "match_winner"
                    or pub.get("publication_status") != "published"):
                continue
            snap = pub.get("issued_snapshot") or {}
            issued = _utc(pub.get("issued_at"))
            if not isinstance(snap, dict):
                reasons["invalid_snapshot"] += 1
                continue
            clock = snap.get("offer_clock") or {}
            start = _utc(snap.get("scheduled_at")) or _utc(clock.get("scheduled_at_confirmation"))
            current = _utc(record.get("scheduled_at"))
            try:
                day = date.fromisoformat(pub.get("betting_day"))
            except (ValueError, TypeError):
                reasons["missing_day"] += 1
                continue
            key = (record.get("event_id"), section, day, pub.get("selection_id"))
            if not key[0] or not key[-1] or key in seen:
                reasons["duplicate_or_unkeyed"] += 1
                continue
            seen.add(key)
            days.add(day)
            if snap.get("event_id") is not None and str(snap["event_id"]) != str(key[0]):
                reasons["snapshot_event_conflict"] += 1
                continue
            if not start:
                reasons["no_original_schedule"] += 1
            elif current and current != start:
                reasons["schedule_changed"] += 1
            if issued and (issued.astimezone(zone)-timedelta(hours=6)).date() != day:
                reasons["different_offer_day"] += 1
            try:
                pair = market_evidence(record, pub)
            except (TypeError, ValueError, AttributeError):
                pair = "malformed"
            reasons["pair_"+pair if isinstance(pair, str) else "verified_pair"] += 1
            p = _prob(pub.get("model_probability"))
            o = _odds(pub.get("odds"))
            if (p is None or not issued or not (start or current) or issued >= (start or current)
                    or any(snap.get(k) is not None and str(snap[k]) != str(pub.get(k))
                           for k in ("odds","model_probability","selection_id","section"))):
                reasons["inadmissible"] += 1
                continue
            res = pub.get("result") or {}
            y = res.get("correct")
            if type(y) is not bool or res.get("status") == "void":
                y = None
            row = (day,y,p,o)
            if isinstance(pair, str) and pair == "timing_invalid":
                reasons["timing_" + section] += 1
            groups[section].append(row)
            if not isinstance(pair, str):
                groups[section+"_paired"].append(row)
                groups[section+"_market"].append((day, y, pair[0], o))
                groups[section+"_blend"].append((day, y, .5*p + .5*pair[0], o))
            if section == "value" and o and (p-.05)*o > 1.05:
                groups["value_stress"].append(row)
                if not isinstance(pair, str):
                    groups["value_stress_paired"].append(row)
    names = ("top_daily","prime","value","value_stress")
    return dict(reasons=dict(reasons), groups={k:metrics(groups[k], days) for s in names
                for k in ((s,s+"_paired") if s == "value_stress" else
                          (s,s+"_paired",s+"_market",s+"_blend"))})
