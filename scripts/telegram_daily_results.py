"""Read-only previous betting-day Telegram results from verified BlinQ archive.

Never grade from prediction confidence or model output. Only persisted
match-status-snapshot settlements are trusted. Pending rows remain pending.
"""
from __future__ import annotations
import argparse
import json
import os
import re
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
import telegram_offer_publisher as tg


def previous_day(now):
    local = now.astimezone(tg.TZ)
    if local.hour < 6:
        raise RuntimeError("The previous BlinQ betting day is not closed yet")
    return (local.date() - timedelta(days=1)).isoformat()


def unreported_day(state, now):
    """Oldest unresolved issued day: current BlinQ day or its predecessor.

    The 06:00 rollover must not discard a late finishing prior-day match.
    Never resurrect older historic offers on routine worker ticks.
    """
    today=tg.day(now)
    yesterday=(datetime.fromisoformat(today).date()-timedelta(days=1)).isoformat()
    for target_day in (yesterday,today):
        if "results:"+target_day in (state.get("attempts") or {}):
            continue
        if extract_sent(state,target_day):
            return target_day
    return None


def approved_historical_results_day(state, day):
    """One operator-frozen recovery; ordinary ticks never reach old offers."""
    if day != "2026-11-03":
        raise RuntimeError("Unapproved historical Telegram results day")
    attempts = state.get("attempts") or {}
    original = attempts.get(day + ":daily:0620") or {}
    if (original.get("status") != "sent"
            or original.get("message_ids") != [730, 731]
            or not original.get("sent_at")):
        raise RuntimeError("Missing immutable Nov 3 Telegram issuance receipt")
    sent = extract_sent(state, day)
    if (len(sent) != 13
            or sum(row.get("channel") == "aces" for row in sent) != 9
            or sum(row.get("channel") == "free" for row in sent) != 1):
        raise RuntimeError("Historic Nov 3 Telegram issuer cohort changed")
    # Even a reserved prior attempt is never dispatched twice.
    return None if "results:" + day in attempts else day


def all_settled(rows, archived):
    """Require every issued selection, including the duplicate FREE reference.

    Missing/ambiguous published O/U market or stat evidence remains pending.
    """
    return all(evaluate(row,archived)["status"] in ("won","lost","void") for row in rows)


def archive(url, day):
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", url):
        raise ValueError("Only HTTPS results API is allowed")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("Invalid betting day")
    key = os.getenv("BLINQ_LIVE_WORKER_TOKEN") or ""
    if not key:
        raise RuntimeError("Missing existing BLINQ_LIVE_WORKER_TOKEN")
    request = urllib.request.Request(
        url + "/api/v1/internal/telegram/settled-results?day=" + day,
        headers={"Accept": "application/json", "X-Blinq-Worker-Token": key},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError("Verified settlements unavailable")
            body = response.read(5_000_001)
    except Exception as exc:
        raise RuntimeError("Verified settlement endpoint is unavailable: " + exc.__class__.__name__) from None
    if len(body) > 5_000_000:
        raise RuntimeError("Results API response exceeds limit")
    payload = json.loads(body)
    if (not isinstance(payload, dict) or payload.get("schema") != 1
            or payload.get("betting_day") != day
            or payload.get("source") != "verified_match_status_snapshot"
            or not isinstance(payload.get("rows"), list)):
        raise RuntimeError("Invalid verified settlement response")
    return payload["rows"]


def website_results(url, day):
    """Read the same verified pre-entitlement Results source used by the site.

    The website's different market on the same match is never an eligible
    fallback. A missing/partial serving source is NOT a verified outcome.
    """
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", url):
        raise ValueError("Only HTTPS results API is allowed")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise ValueError("Invalid betting day")
    key = os.getenv("BLINQ_LIVE_WORKER_TOKEN") or ""
    if not key:
        raise RuntimeError("Missing existing BLINQ_LIVE_WORKER_TOKEN")
    request = urllib.request.Request(
        url + "/api/v1/internal/telegram/site-results-parity?day=" + day,
        headers={"Accept": "application/json", "Cache-Control": "no-cache",
                 "X-Blinq-Worker-Token": key},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            if response.status != 200:
                raise RuntimeError("Website Results unavailable")
            body = response.read(5_000_001)
    except Exception as exc:
        raise RuntimeError("Website Results unavailable: " + exc.__class__.__name__) from None
    if len(body) > 5_000_000:
        raise RuntimeError("Website Results response exceeds limit")
    payload = json.loads(body)
    if (not isinstance(payload, dict) or payload.get("schema") != 1
            or payload.get("betting_day") != day
            or payload.get("source") != "website_results_pre_entitlement_v1"
            or payload.get("member_render_verified") is not False
            or payload.get("results_archive_unavailable") is not False
            or payload.get("results_exclusions_unavailable") is not False
            or payload.get("provider_requests") != 0
            or not isinstance(payload.get("rows"), list)):
        raise RuntimeError("Invalid or incomplete website Results source")
    return payload["rows"]


def exact_website_fallback(sent, archived, site_rows):
    """Reuse only exact, independently graded website publications.

    Prefer archived matches; conflicting same-contract outcomes fail closed.
    Website prices never override or reprice original Telegram contracts.
    """
    merged = list(archived)
    fallback_count = 0
    seen_fallbacks = set()
    for pick in sent:
        authoritative = match_result(pick, archived)
        website = match_result(pick, site_rows)
        if website is None:
            continue
        if str(website.get("scheduled_at") or "") != str(pick.get("scheduled_at") or ""):
            continue
        if authoritative is not None:
            a = (authoritative.get("result") or {})
            b = (website.get("result") or {})
            if (a.get("void") is True) != (b.get("void") is True):
                raise RuntimeError("Archive and website exact result conflict")
            if a.get("void") is not True and a.get("correct") != b.get("correct"):
                raise RuntimeError("Archive and website exact result conflict")
            if (pick.get("market") == "aces"
                    and a.get("actual_count") is not None
                    and b.get("actual_count") is not None
                    and a.get("actual_count") != b.get("actual_count")):
                raise RuntimeError("Archive and website player statistic conflict")
            continue
        # Archived source lacks this original contract, but website already
        # serves a confirmed *identical* publication. Do not use a bare score
        # or a different model, side, market or line for this decision.
        # FREE is a mirror of an already-issued TOP result. Count and insert
        # its exact publication only once, even when both channel refs appear.
        exact_key = (str(pick.get(k) or "") for k in (
            "event_id","section","market","selection_id",
            "publication_key","market_line","projection_direction"))
        frozen = tuple(exact_key)
        if frozen not in seen_fallbacks:
            merged.append(website)
            seen_fallbacks.add(frozen)
            fallback_count += 1
    return merged, fallback_count


def extract_sent(state, target_day):
    attempts = state.get("attempts") or {}
    if not isinstance(attempts, dict):
        raise ValueError("Corrupted Telegram delivery ledger")
    # A specifically approved, fully sent reissue replaces the old morning
    # presentation for reporting; never double-count the old Most Aces bets.
    superseding=[(key,value) for key,value in (state.get("reposts") or {}).items()
                 if key.startswith(target_day+":repost:") and isinstance(value,dict)
                 and value.get("supersedes_daily") is True
                 and value.get("status")=="sent"]
    if len(superseding)>1:
        raise RuntimeError("Ambiguous superseding Telegram delivery")
    source=dict(superseding) if superseding else attempts
    picked = {}
    for key, attempt in sorted(source.items()):
        if not key.startswith(target_day + ":") or not isinstance(attempt, dict):
            continue
        if attempt.get("status") != "sent":
            continue
        records = attempt.get("rows") or []
        if not isinstance(records, list) or not records:
            raise RuntimeError("Missing exact sent-pick references")
        if not attempt.get("message_ids"):
            raise RuntimeError("Sent attempt without Telegram receipt")
        for row in records:
            if not isinstance(row, dict):
                raise RuntimeError("Invalid sent-pick reference")
            if row.get("channel") not in ("top", "value", "aces", "free"):
                raise RuntimeError("Unexpected Telegram category")
            if not (row.get("event_id") and row.get("selection_id") and row.get("scheduled_at")):
                raise RuntimeError("Incomplete sent-pick reference")
            if tg.day(tg.stamp(row["scheduled_at"])) != target_day:
                raise RuntimeError("Sent reference belongs to another betting day")
            identity=(row["channel"], str(row["event_id"]), str(row["selection_id"]),
                      str(row.get("publication_key") or ""), str(row.get("market_line") or ""),
                      str(row.get("projection_direction") or ""))
            existing=picked.get(identity)
            if existing is not None and existing != row:
                raise RuntimeError("Conflicting sent Telegram pick identity")
            picked[identity] = row
    return list(picked.values())


def _line_key(value):
    """AUD-05: 8, 8.0 and "8.0" are the same market line."""
    try:
        return f"{float(value):.2f}"
    except (TypeError, ValueError):
        return str(value or "")


def match_result(sent, settled):
    """Match exactly one authoritative settlement (no fuzzy name matches)."""
    found=[]
    for row in settled:
        if not isinstance(row, dict):
            continue
        if any(str(row.get(key) or "") != str(sent.get(key) or "")
               for key in ("event_id", "selection_id", "section", "market")):
            continue
        frozen_pub=str(sent.get("publication_key") or "")
        archived_pub=str(row.get("publication_key") or "")
        if frozen_pub and frozen_pub != archived_pub:
            continue
        if sent.get("market")=="aces":
            if _line_key(sent.get("market_line")) != _line_key(row.get("market_line")):
                continue
            if str(sent.get("projection_direction") or "") != str(row.get("projection_direction") or ""):
                continue
        result=row.get("result")
        if not isinstance(result,dict) or result.get("runtime_source")!="match_status_snapshot":
            continue
        if type(result.get("correct")) is not bool and result.get("void") is not True:
            continue
        found.append(row)
    if len(found)>1:
        raise RuntimeError("Ambiguous archive settlements for an exact published pick")
    return found[0] if found else None


def evaluate(sent, archive_rows, *, postponed=False):
    record=match_result(sent,archive_rows)
    # A one-day operator-approved report exemption, never a settled archive
    # result or a fabricated postponement of the actual finished fixture.
    if postponed and record is None:
        return {"status":"postponed","units":0.0,"stake":0,"odds":sent.get("odds")}
    result=(record or {}).get("result") or {}
    if record is None:
        return {"status":"pending","units":None,"stake":0,"odds":sent.get("odds")}
    if result.get("void") is True:
        return {"status":"void","units":0.0,"stake":0,"odds":sent.get("odds")}
    good=result.get("correct")
    if type(good) is not bool:
        return {"status":"pending","units":None,"stake":0,"odds":sent.get("odds")}
    odds=tg.num(sent.get("odds"))
    archived_odds=tg.num(record.get("odds"))
    calibrated_aces = (
        sent.get("market") == "aces"
        and sent.get("price_basis") == tg.PRICE_BASIS
        and odds is not None
        and abs(odds - (tg.working_ace_odds(sent) or 0)) < 0.000001
    )
    priced=(odds is not None and odds>1 and archived_odds is not None
            and abs(odds-archived_odds)<0.000001) or calibrated_aces
    if sent["market"]=="aces" and not calibrated_aces and record.get("price_status")!="priced_projection":
        priced=False
    units=(odds-1 if good else -1.0) if priced else None
    return {"status":"won" if good else "lost",
            "units":units,"stake":1 if priced else 0,"odds":odds}


def report_rows(rows, archive_rows, category, day_text, footer):
    icons={"won":"✅","lost":"❌","void":"➖","pending":"⏳"}
    counts={name:0 for name in icons}
    units=0.0; priced=0
    labels={"top":"TOP","value":"VALUE","aces":"ACES","free":"FREE"}
    ordered=[r for r in rows if r.get("channel")==category]
    if not ordered:
        return None
    if len(ordered)>40:
        raise RuntimeError("Too many Telegram report entries")
    date_text=datetime.fromisoformat(day_text).strftime("%d.%m.%y")
    lines=[tg.HEADER,"",f"📊 Results | BlinQ {labels[category]}",f"📅 {date_text}",""]
    for i,row in enumerate(ordered,1):
        item=evaluate(row,archive_rows)
        status=item["status"];counts[status]+=1
        if item["units"] is not None:units+=item["units"];priced+=item["stake"]
        price=tg.num(row.get("odds"));price_text=f"{price:.2f}" if price and price>1 else "—"
        unit_text=f"{item['units']:+.2f}u" if item["units"] is not None else (
            "Pending" if status=="pending" else "—" if status!="void" else "+0.00u")
        symbol="🆓" if category=="free" else tg.NUMBER_EMOJIS[i-1] if i<=10 else f"{i}."
        name=tg._compact_player_name(row.get("name") or "—")
        start=tg.stamp(row["scheduled_at"]).astimezone(tg.TZ).strftime("%H:%M")
        lines.append(f"{symbol} {icons[status]} {name} | {start} | {price_text} | {unit_text}")
    roi=f"ROI {units/priced*100:+.1f}%" if priced else "ROI —"
    lines.extend(["",f"✅{counts['won']} ❌{counts['lost']} ➖{counts['void']} ⏳{counts['pending']} | {units:+.2f}u | {roi}"])
    if counts["pending"]:
        lines.append("⏳ Priebežné vyhodnotenie – neuzavreté zápasy bez výsledku.")
    if (counts["won"]+counts["lost"])>priced:
        lines.append("ℹ️ Neocenené projekcie sú mimo výpočtu jednotiek a ROI.")
    lines.extend(["",footer])
    message="\n".join(lines)
    if len(message)>4096:
        raise RuntimeError("Telegram results message too large")
    return {"audience":"free" if category=="free" else "premium",
            "text":message,
            "counts":counts,
            "priced_decisions":priced}



def _pct(numerator, denominator, signed=False):
    return (f"{numerator / denominator * 100:+.1f}%" if signed else f"{numerator / denominator * 100:.1f}%") if denominator else "—"


def combined_daily_report(rows, archive_rows, day_text, footer, *, postponed_keys=frozenset(), include_market_breakdown=False):
    """One premium daily results scorecard for the entire confirmed sent offer.

    Free picks are a separate audience and must never inflate premium totals.
    The only monetary denominator is the number of genuinely priced 1u
    decisions. VOID/PENDING and projection-only picks don't create ROI stakes.
    """
    categories=("top", "value", "aces")
    ordered=[(category,row) for category in categories
             for row in rows if row.get("channel")==category]
    if not ordered:
        return []
    statuses=("won","lost","void","pending") + (("postponed",) if postponed_keys else ())
    stats={section:{**{status:0 for status in statuses},"units":0.0,"priced":0}
           for section in categories}
    names={}
    for _,row in ordered:
        full=str(row.get("name") or "—").strip()
        short=tg._compact_player_name(full)
        names.setdefault(short.casefold(),set()).add(full)
    lines=[]
    for index,(section,row) in enumerate(ordered,1):
        frozen_identity=(str(row.get("event_id") or ""),
                         str(row.get("selection_id") or ""),
                         str(row.get("publication_key") or ""))
        outcome=evaluate(row,archive_rows,postponed=frozen_identity in postponed_keys)
        status=outcome["status"]
        if status not in stats[section]:
            raise RuntimeError("Unexpected settlement status in verified report")
        bucket=stats[section]
        bucket[status]+=1
        if outcome["units"] is not None:
            bucket["units"]+=outcome["units"]
            bucket["priced"]+=outcome["stake"]
        full=str(row.get("name") or "—").strip()
        short=tg._compact_player_name(full)
        name=full if len(names[short.casefold()])>1 else short
        odds=tg.num(row.get("odds"))
        odds_text=f"{odds:.2f}" if odds is not None and odds>1 else "—"
        result_text=("—" if status=="postponed" else
                     f"{outcome['units']:+.2f}u" if outcome["units"] is not None else
                     "+0.00u" if status=="void" else "—")
        # Match the issued offer: uniform monochrome square for the category.
        # Keep W/L at the end; a purple marker denotes confirmed VOID, while
        # hourglass is reserved for unresolved / postponed, never a loss.
        category=tg.OFFER_ICONS[section]
        outcome_icon={"won":"✅","lost":"❌","void":"🟪 VOID",
                      "pending":"⏳","postponed":"🕓 POSTPONED"}[status]
        detail = "🟪 VOID" if status=="void" else "⏳ PENDING" if status=="pending" else f"{result_text} {outcome_icon}"
        lines.append(f"{category} {name} | {odds_text} | {detail}")

    total={status:sum(stats[s][status] for s in categories) for status in statuses}
    total_profit=sum(stats[s]["units"] for s in categories)
    total_staked=sum(stats[s]["priced"] for s in categories)
    decisions=total["won"]+total["lost"]
    win=_pct(total["won"],decisions)
    roi=_pct(total_profit,total_staked,signed=True) if total_staked else "—"
    # Separate winning-match selection from Aces: a mixed hit rate can hide
    # severe losses on actual winner bets. Never change settlement or stakes.
    winner = {
        "won": stats["top"]["won"] + stats["value"]["won"],
        "lost": stats["top"]["lost"] + stats["value"]["lost"],
        "units": stats["top"]["units"] + stats["value"]["units"],
        "priced": stats["top"]["priced"] + stats["value"]["priced"],
    }
    ace = stats["aces"]
    winner_decisions = winner["won"] + winner["lost"]
    ace_decisions = ace["won"] + ace["lost"]
    summary_tail = [
        f"✅ WIN {total['won']} | ❌ LOSS {total['lost']}",
        f"🟪 VOID {total['void']} | ⏳ PENDING {total['pending']}",
    ]
    if include_market_breakdown and any(section in ("top", "value") for section, _ in ordered):
        winner_roi = _pct(winner["units"], winner["priced"], signed=True) if winner["priced"] else "—"
        summary_tail.append(
            f"🏆 Víťazi TOP+VALUE {winner['won']}/{winner_decisions} | "
            f"{_pct(winner['won'], winner_decisions)} | {winner['units']:+.2f}u | ROI {winner_roi}"
        )
    if include_market_breakdown and any(section == "aces" for section, _ in ordered):
        ace_roi = _pct(ace["units"], ace["priced"], signed=True) if ace["priced"] else "—"
        summary_tail.append(
            f"🎾 ESÁ {ace['won']}/{ace_decisions} | "
            f"{_pct(ace['won'], ace_decisions)} | {ace['units']:+.2f}u | ROI {ace_roi}"
        )
    if include_market_breakdown:
        summary_tail.append("📊 Celkom TOP+VALUE+ESÁ")
    summary_tail.append(f"🎯 {win} | 💰 {total_profit:+.2f}u | ROI {roi}")
    if total.get("postponed"):
        summary_tail.append(
            f"🕓 POSTPONED {total['postponed']} | bez overených es – "
            "nezapočítané do WIN/LOSS ani ROI. Zápas bol odohraný.")
    if decisions > total_staked:
        summary_tail.append("ℹ️ Projekcie bez potvrdeného kurzu sú mimo zisku a ROI.")
    day_label=datetime.fromisoformat(day_text).strftime("%d.%m.%Y")
    header=[tg.HEADER, f"📊 Results | {day_label}"]
    closing="\n".join([*summary_tail,"",footer])
    def size(text):
        return len(text.encode("utf-16-le"))//2
    def compose(rows_text, include_closing=False):
        parts=[*header]
        if rows_text:
            parts.append("\n".join(rows_text))
        if include_closing:
            parts.append(closing)
        else:
            parts.append(footer)
        return "\n\n".join(parts)
    # Prefer one complete daily report when it fits. For longer days,
    # all rows are preserved, and the financial/quality summary is posted last.
    if size(compose(lines,True))<=4096:
        pages=[compose(lines,True)]
    else:
        pages=[]
        current=[]
        for line in lines:
            if size(compose(current+[line]))>4096:
                if not current:
                    raise RuntimeError("A settlement line is too long for Telegram")
                pages.append(compose(current))
                current=[]
            current.append(line)
        if size(compose(current,True))<=4096:
            pages.append(compose(current,True))
        else:
            if current:
                pages.append(compose(current))
            if size(compose([],True))>4096:
                raise RuntimeError("Telegram settlement summary exceeds 4096 units")
            pages.append(compose([],True))
    if any(size(message)>4096 for message in pages):
        raise RuntimeError("Telegram result pagination exceeds message limit")
    return [
        {"audience":"premium","text":page,
         "counts":total if i==len(pages)-1 else {k:0 for k in total},
         "priced_decisions":total_staked if i==len(pages)-1 else 0,
         "profit_units":total_profit if i==len(pages)-1 else 0.0}
        for i,page in enumerate(pages)
    ]


def prepare(args):
    now=tg.stamp(args.now) if args.now else datetime.now(timezone.utc)
    # Match-status worker dispatches us after each 30-minute reconciliation.
    # Also accept legacy external ticks without the obsolete 07:00 time gate.
    cfg=tg.config(args.config_url)
    if not tg.sending_enabled(cfg,"results"):
        print(json.dumps({"status":"skipped","reason":"results_delivery_disabled"}))
        return
    # Operator-approved automatic ELITE settlement follows the existing
    # match-status clock, even if legacy Admin schedule/toggles are disabled.
    # Explicit ELITE destination secret and exact verified archive remain mandatory.
    if not getattr(args,"elite_auto",False) and (
            cfg.get("enabled") is not True or cfg.get("results_enabled") is not True):
        print(json.dumps({"status":"skipped","reason":"results_disabled"}))
        return
    state=tg.load(args.state)
    if not isinstance(state,dict) or not isinstance(state.get("attempts"),dict):
        raise RuntimeError("Invalid durable Telegram state")
    historical_day=getattr(args,"historical_day","")
    nov09_exception=bool(getattr(args,"postpone_unverifiable_20261109",False))
    if historical_day and not getattr(args,"elite_auto",False):
        raise RuntimeError("Historical Telegram send requires explicit ELITE authorization")
    target_day=unreported_day(state,now)
    if nov09_exception:
        if historical_day not in ("", "2026-11-09"):
            raise RuntimeError("Postponed recovery approved only for 9 Nov")
        target_day="2026-11-09"
        morning=(state["attempts"].get("2026-11-09:daily:0620") or {})
        if (morning.get("status")!="sent" or morning.get("message_ids")!=[749,750]
                or morning.get("sha256")!="72c17bc8125a7b270351d81b5884f6a16af321acc941ef332a7c675435035b41"
                or "results:2026-11-09" in state["attempts"]):
            print(json.dumps({"status":"skipped","reason":"nov09_receipt_missing_or_already_reserved"}))
            return
    elif historical_day:
        target_day=approved_historical_results_day(state,historical_day)
    if not target_day:
        print(json.dumps({"status":"skipped","reason":"no_unreported_issued_day"}))
        return
    key="results:"+target_day
    sent=extract_sent(state,target_day)
    nov09_wright=("17520979","484870","local-aces-ou-v1:17520979:484870:over:3.5")
    postponed_keys=frozenset()
    if nov09_exception:
        frozen=[r for r in sent if (str(r.get("event_id") or ""),
                str(r.get("selection_id") or ""),
                str(r.get("publication_key") or ""))==nov09_wright]
        if (len(sent)!=6 or len(frozen)!=1
                or frozen[0].get("channel")!="aces"
                or frozen[0].get("market_line")!=3.5
                or frozen[0].get("projection_direction")!="over"
                or sorted(r.get("channel") for r in sent)!=
                   ["aces","aces","aces","free","top","value"]):
            raise RuntimeError("Original Nov 9 issued offer contract changed")
    verified=archive(args.api_url,target_day)
    pending=[row for row in sent if evaluate(row,verified)["status"]=="pending"]
    if pending:
        # Website Results may already display the exact original bet while
        # the narrower Telegram archive endpoint has not surfaced it yet.
        # It must be the identical published contract and verified provenance.
        site_rows=website_results(args.api_url,target_day)
        verified, recovered=exact_website_fallback(sent,verified,site_rows)
        print(json.dumps({"source":"website_results_pre_entitlement_v1",
                          "exact_fallbacks":recovered,
                          "issued_references":len(sent)}))
        pending=[row for row in sent if evaluate(row,verified)["status"]=="pending"]
    if nov09_exception:
        pending_identities={(str(r.get("event_id") or ""),
                             str(r.get("selection_id") or ""),
                             str(r.get("publication_key") or "")) for r in pending}
        if pending_identities=={nov09_wright}:
            postponed_keys=frozenset({nov09_wright})
            pending=[]
        elif pending_identities:
            raise RuntimeError("Nov 9 has additional unverified published bets")
    if pending:
        print(json.dumps({"status":"waiting","reason":"issued_picks_not_all_settled",
                          "day":target_day,"settled":len(sent)-len(pending),
                          "total":len(sent)}))
        return
    footer=tg.branded_footer(cfg.get("footer"))
    # Only a complete ELITE scorecard is delivered; the duplicate FREE
    # reference is used for completion checks but never inflates ROI.
    posts=combined_daily_report(sent,verified,target_day,footer,postponed_keys=postponed_keys)
    for post in posts:
        post["audience"]="elite"
    if not posts:
        print(json.dumps({"status":"skipped","reason":"no_results_to_report"}))
        return
    if nov09_exception:
        counts={k:sum(p["counts"].get(k,0) for p in posts)
                for k in ("won","lost","void","pending","postponed")}
        if counts!={"won":3,"lost":1,"void":0,"pending":0,"postponed":1}:
            raise RuntimeError("Nov 9 actual verified Results differ from frozen scorecard")
    if historical_day and not nov09_exception:
        # Independently pinned by the original 13/13 archive readback.
        counts={k:sum(p["counts"][k] for p in posts) for k in ("won","lost","void","pending")}
        if counts != {"won":6,"lost":5,"void":1,"pending":0}:
            raise RuntimeError("Nov 3 restored archive scorecard differs from frozen receipt")
    state["attempts"][key]={
        "status":"reserved","reserved_at":now.isoformat(),
        "betting_day":target_day,
        "counts":{k:sum(p["counts"][k] for p in posts) for k in
                  (("won","lost","void","pending","postponed") if nov09_exception
                   else ("won","lost","void","pending"))},
    }
    out=Path(args.output)
    tg.save(out/"messages.json",[{"audience":p["audience"],"text":p["text"]} for p in posts])
    tg.save(out/"state.json",state)
    out.mkdir(parents=True,exist_ok=True)
    (out/"ready").write_text(key,encoding="utf-8")
    print(json.dumps({"status":"reserved","day":target_day,"messages":len(posts),
                      "counts":state["attempts"][key]["counts"]}))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("action",choices=["prepare"])
    parser.add_argument("--config-url",default="https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/ui-config")
    parser.add_argument("--api-url",default="https://agreeable-sky-011a7fe10.7.azurestaticapps.net")
    parser.add_argument("--state",default="ops/telegram-bot-state.json")
    parser.add_argument("--output",default="/tmp/blinq-telegram")
    parser.add_argument("--now",default="")
    parser.add_argument("--external-tick",action="store_true")
    parser.add_argument("--elite-auto",action="store_true",help="Operator-approved automatic ELITE settlement independent of old Admin switches")
    parser.add_argument("--historical-day",default="",help="Guarded exact historical Results recovery")
    parser.add_argument("--postpone-unverifiable-20261109",action="store_true",
                        help="One-time 9 Nov Wright original O/U report; no Results archive mutation")
    args=parser.parse_args()
    prepare(args)
