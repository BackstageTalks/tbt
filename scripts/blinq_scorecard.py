#!/usr/bin/env python3
"""Private, offline C-031 scorecard. No network, provider, model or KPI writes.

Consume existing local artifacts only. A matching local manifest proves bundle
consistency, not independent remote freshness. Missing or partial evidence is
NOT_MEASURED. The report never contains individual picks, IDs, names or odds.
"""
import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
from statistics import NormalDist
from zoneinfo import ZoneInfo

if __package__:
    from . import _bootstrap
else:
    import _bootstrap

from tbt.providers.quota_clock import PROVIDER_BUDGET_WINDOW, next_provider_reset, provider_day_start
from tbt.providers.shared_budget import GLOBAL_CEILING, PROVIDER_PLAN_LIMIT, SLOT_OFFSET_SECONDS, SLOT_SECONDS

ZONE = ZoneInfo("Europe/Bratislava")
UTC = timezone.utc
N_MIN = 100
DAYS_MIN = 30
ROLLING_DAYS = 90
TARGET = .75
SECTIONS = {"top_daily": "TOP", "value": "VALUE"}

LABELS = {
    1: "CDB integrity", 2: "No blocked imports (ITF gate)",
    3: "API utilization and validated yield", 4: "Offer confirmed by 05:45",
    5: "At least 5 qualified predictions", 6: "TOP accuracy",
    7: "VALUE accuracy", 8: "At least 3 priced player aces predictions",
    9: "Zero publications after actual start", 10: "Web / Telegram parity",
    11: "Mobile / PC visual parity", 12: "Automatic recovery",
    13: "Zero confirmed critical issues", 14: "Zero required manual interventions",
}
PRODUCERS = {
    "ledger": "tbt-predictions-v1/ledger.json + _tbt_bundle_manifest.json",
    "itf": "scripts/itf_staging_auto.py status",
    "budget": "api/tbt/providers/shared_budget.py schema 2 summary",
    "yield": "scripts/audit_tennisapi_bulk_cdb_yield.py (one audit, not daily ledger)",
    "morning": "serving-readback / scripts/morning_reliability.py",
    "starts": "api/tbt/services/match_status.py schema 1 snapshot",
    "telegram": "scripts/audit_telegram_web_parity.py",
    "cdb": "scripts/download_stable_cdb.py source-snapshot.json",
}


def clock(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone(UTC) if dt.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def day_value(value):
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError):
        return None


def nat(value):
    return type(value) is int and value >= 0


def number(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def odds(value):
    return value if number(value) and value > 1 else None


def obj(value):
    return value if isinstance(value, dict) else {}


def identity(value):
    return str(value).strip() if type(value) in (str, int) else ""


def unique_object(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate JSON key")
        result[key] = value
    return result


def invalid_constant(_):
    raise ValueError("Non-finite JSON constant")


def read_json(path):
    raw = Path(path).read_bytes()
    value = json.loads(raw, object_pairs_hook=unique_object, parse_constant=invalid_constant)
    return value, sha256(raw).hexdigest(), len(raw)


def load_artifacts(paths, *, allow_malformed_ledger_rows=False):
    result = {}
    for key, producer in PRODUCERS.items():
        path = paths.get(key)
        source = {"producer": producer}
        if path is None:
            result[key] = (None, source, "artifact not supplied")
            continue
        try:
            value, digest, size = read_json(path)
            source["sha256"] = digest
            if key == "ledger":
                manifest_path = paths.get("manifest")
                if manifest_path is None:
                    raise ValueError("ledger manifest required")
                manifest, manifest_hash, _ = read_json(manifest_path)
                entry = obj(obj(obj(manifest).get("files")).get("ledger.json"))
                if entry.get("sha256") != digest or entry.get("bytes") != size:
                    raise ValueError("ledger manifest mismatch")
                if not isinstance(value, list) or (
                    not allow_malformed_ledger_rows and any(not isinstance(r, dict) for r in value)
                ):
                    raise ValueError("invalid ledger shape")
                source["manifest_sha256"] = manifest_hash
            elif not isinstance(value, dict):
                raise ValueError("invalid artifact shape")
            result[key] = (value, source, None)
        except (OSError, ValueError, TypeError, OverflowError):
            result[key] = (None, source, "unreadable, malformed or unverified artifact")
    return result


def wilson(wins, n):
    if not nat(wins) or not nat(n) or wins > n:
        raise ValueError("Invalid binomial counts")
    if n == 0:
        return None
    z = NormalDist().inv_cdf(.975)
    p = wins / n
    den = 1 + z * z / n
    center = (p + z * z / (2 * n)) / den
    radius = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return [max(0., center - radius), min(1., center + radius)]


def accuracy_state(wins, n, days):
    interval = wilson(wins, n)
    status = ("INSUFFICIENT_SAMPLE" if n < N_MIN or days < DAYS_MIN else
              "PASS" if interval[0] >= TARGET else "FAIL")
    return status, {"wins": wins, "decided": n, "distinct_betting_days": days,
                    "hit_rate": wins / n if n else None, "wilson95": interval,
                    "min_decided": N_MIN, "min_days": DAYS_MIN, "target": TARGET}


def criterion(key, status, value, sources, missing=None):
    if status not in {"PASS", "FAIL", "INSUFFICIENT_SAMPLE", "NOT_MEASURED"}:
        raise ValueError("Invalid criterion status")
    return {"id": key, "criterion": LABELS[key], "status": status, "value": value,
            "source": sources, "missing": list(missing or [])}


def source(a, *keys):
    return [a[key][1] for key in keys]


def unavailable(key, a, keys, *missing, value=None):
    reasons = [a[k][2] for k in keys if a[k][2]]
    return criterion(key, "NOT_MEASURED", value, source(a, *keys),
                     list(dict.fromkeys(reasons + list(missing))))


def issued_rows(ledger, end, as_of, *, window_days=ROLLING_DAYS, unscoped=None, scoped=None):
    """Deduplicate identical published contracts; flag conflicting duplicates.

    Bet day is the explicitly frozen day (including approved early publication),
    never inferred from a 06:00 subtraction. Results are not taken from a
    match-level or mutable prepared record.
    """
    start = date.min if window_days is None else end - timedelta(days=window_days - 1)
    rows, conflicts = {}, set()
    invalid = Counter()
    # Daily projection reports malformed evidence separately. Defaults
    # preserve the approved C-031 criterion semantics.
    def reject_unscoped(kind, section=None):
        if unscoped is None:
            invalid[section or "ledger"] += 1
        else:
            unscoped[kind] += 1

    for rec in ledger:
        if not isinstance(rec, dict):
            reject_unscoped("malformed_ledger_row")
            continue
        pubs = rec.get("market_publications", [])
        if pubs is None:
            pubs = []
        if not isinstance(pubs, list):
            reject_unscoped("malformed_publications_list")
            continue
        for pub in pubs:
            if not isinstance(pub, dict):
                reject_unscoped("malformed_publication")
                continue
            if pub.get("publication_status") != "published":
                continue
            section = identity(pub.get("section"))
            d = day_value(pub.get("betting_day"))
            issued = clock(pub.get("issued_at"))
            if d is not None and not start <= d <= end:
                continue
            if issued is not None and issued > as_of:
                continue
            event = identity(rec.get("event_id"))
            canonical = identity(rec.get("match_id")) or event
            market, selection = identity(pub.get("market")), identity(pub.get("selection_id"))
            if not all((section, d, issued, event, canonical, market, selection)):
                if not section or d is None:
                    reject_unscoped("missing_category_or_betting_day", section)
                else:
                    (invalid if scoped is None else scoped)[section] += 1
                continue
            key = (canonical, market, section, selection, d)
            # Ignore exact duplicates but never silently choose conflicting evidence.
            snapshot = obj(pub.get("issued_snapshot"))
            outcome = obj(pub.get("result"))
            signature = (event, pub.get("publication_key"), pub.get("issued_at"),
                         pub.get("odds"), pub.get("model_probability"), outcome, snapshot)
            if key in rows and rows[key]["signature"] != signature:
                conflicts.add(key)
            elif key not in rows:
                rows[key] = {"rec": rec, "pub": pub, "day": d, "issued": issued,
                             "event": event, "canonical": canonical, "market": market,
                             "section": section, "selection": selection, "signature": signature}
    for key in conflicts:
        invalid[key[2]] += 1
        rows.pop(key, None)
    return list(rows.values()), invalid


def accuracy(rows, invalid, section, as_of):
    counts, matches = Counter(), {}
    day_conflicts, other_conflicts = set(), set()
    for row in rows:
        if row["section"] != section or row["market"] != "match_winner":
            continue
        result = obj(row["pub"].get("result"))
        outcome = result.get("status")
        correct = result.get("correct")
        settled = clock(result.get("settled_at"))
        if outcome == "void":
            counts["void"] += 1
            continue
        if type(correct) is not bool:
            counts["ungraded"] += 1
            continue
        if (outcome not in (None, "hit", "miss")
                or (outcome == "hit" and not correct)
                or (outcome == "miss" and correct)):
            counts["invalid_outcome"] += 1
            continue
        if settled is None or settled < row["issued"] or settled > as_of:
            counts["unverified_settlement_time"] += 1
            continue
        key = (row["canonical"], row["market"])
        sig = (row["selection"], row["day"], correct)
        if key in matches and matches[key] != sig:
            selection, _, outcome_correct = matches[key]
            if (selection, outcome_correct) == (sig[0], sig[2]):
                day_conflicts.add(key)
            else:
                other_conflicts.add(key)
        matches.setdefault(key, sig)
    wins = sum(v[2] for v in matches.values())
    days = len({v[1] for v in matches.values()})
    status, value = accuracy_state(wins, len(matches), days)
    value.update(counts)
    value["invalid_publications"] = invalid[section] + invalid["ledger"]
    if day_conflicts or other_conflicts:
        # Count each match once, even with multiple conflicting publications.
        value["different_day_only"] = len(day_conflicts - other_conflicts)
        value["different_selection_or_result"] = len(other_conflicts)
    if day_conflicts or other_conflicts or value["invalid_publications"] or counts["invalid_outcome"]:
        return "NOT_MEASURED", value, ["conflicting or malformed published evidence"]
    # A missing settlement timestamp is not a decided observation. If a
    # sufficient sample exists but unverified decided outcomes remain, do not
    # certify a threshold using a selectively incomplete decided population.
    if counts["unverified_settlement_time"] and status != "INSUFFICIENT_SAMPLE":
        return "NOT_MEASURED", value, ["settlement time missing or outside as-of cutoff"]
    return status, value, []


def confirmed(row):
    pub, rec = row["pub"], row["rec"]
    snap = obj(pub.get("issued_snapshot"))
    if (snap.get("schema") != 2 or snap.get("source") != "pre_deploy_feed_confirmed"
            or clock(snap.get("confirmed_at")) != row["issued"]):
        return {}
    fields = {"event_id": row["event"], "section": row["section"],
              "market": row["market"], "selection_id": row["selection"]}
    if any(identity(snap.get(k)) != v for k, v in fields.items()):
        return {}
    price = odds(pub.get("odds"))
    if price is None or price != odds(snap.get("odds")):
        return {}
    schedule = clock(snap.get("scheduled_at"))
    if schedule is None or schedule != clock(rec.get("scheduled_at")):
        return {}
    return snap


def player_ids(row):
    rec = row["rec"]
    players = {identity(obj(rec.get(side)).get("id")) for side in ("player1", "player2")}
    if "" not in players and len(players) == 2:
        return players
    return set()


def actual_start(row, snapshot, as_of):
    if not snapshot or snapshot.get("schema") != 1:
        return None
    updated = clock(snapshot.get("updated_at"))
    if updated is None or updated > as_of:
        return None
    status = obj(obj(snapshot.get("statuses")).get(row["event"]))
    expected = player_ids(row)
    observed = {identity(status.get("provider_home_id")), identity(status.get("provider_away_id"))}
    checked, started = clock(status.get("checked_at")), clock(status.get("actual_started_at"))
    if (len(expected) != 2 or expected != observed or checked is None or started is None
            or not started <= checked <= updated):
        return None
    return started


def winner_quote(row, snap):
    if not snap or row["market"] != "match_winner":
        return False
    pair = obj(snap.get("two_way_match_winner"))
    left, right = odds(pair.get("player1_odds")), odds(pair.get("player2_odds"))
    players = obj(snap.get("players"))
    ids = [identity(obj(players.get(side)).get("id")) for side in ("player1", "player2")]
    provider = pair.get("provider_id")
    capture = clock(pair.get("captured_at"))
    scheduled = clock(snap.get("scheduled_at"))
    return (left is not None and right is not None and all(ids) and len(set(ids)) == 2
            and set(ids) == player_ids(row) and row["selection"] in ids
            and type(provider) is int and provider > 0
            and provider == snap.get("provider_id") == row["pub"].get("provider_id", provider)
            and odds(row["pub"].get("odds")) == (left, right)[ids.index(row["selection"])]
            and capture is not None and capture == clock(snap.get("market_captured_at"))
            and scheduled is not None and capture <= row["issued"] < scheduled)


def ace_quote(row, snap):
    pub = row["pub"]
    ev = obj(snap.get("ace_ou_probability_evidence"))
    quote = obj(ev.get("quote"))
    capture = clock(quote.get("captured_at"))
    scheduled = clock(snap.get("scheduled_at"))
    line = pub.get("market_line")
    evidence_players = ev.get("player_ids")
    if not isinstance(evidence_players, list) or len(evidence_players) != 2:
        return False
    return (bool(snap) and row["market"] == "aces"
            and pub.get("price_contract") == "player_total_ou"
            and pub.get("odds_contract_version") == "ace_df_real_api_v1"
            and pub.get("price_status") == "priced_projection"
            and pub.get("ou_side") in {"over", "under"} and number(line)
            and 0 <= line <= 100 and line * 2 == int(line * 2)
            and ev.get("schema") == 1 and identity(ev.get("event_id")) == row["event"]
            and identity(ev.get("selection_id")) == row["selection"]
            and set(map(identity, evidence_players)) == player_ids(row)
            and ev.get("basis") == "player-aces-discretized-normal-v1"
            and clock(ev.get("scheduled_at")) == scheduled
            and len(player_ids(row)) == 2 and row["selection"] in player_ids(row)
            and ev.get("side") == pub.get("ou_side") and ev.get("line") == line
            and quote.get("source") in {"rapidapi", "propline", "fortuna_sk", "pulse_sk"}
            and quote.get("source") == pub.get("odds_source")
            and pub.get("provider_id") == {"rapidapi": 1, "propline": 2, "fortuna_sk": 4, "pulse_sk": 5}[quote["source"]]
            and odds(quote.get("decimal_odds")) is not None
            and 1.50 <= quote["decimal_odds"] <= 100 and quote["decimal_odds"] != 2
            and quote["decimal_odds"] == pub.get("odds")
            and capture is not None and capture == clock(pub.get("captured_at"))
            and scheduled is not None and capture <= row["issued"] < scheduled)


def itf_metric(a, as_of):
    value = a["itf"][0]
    if not value:
        return unavailable(2, a, ["itf"], "current ITF gate status required")
    observed, oldest = clock(value.get("observed_at")), clock(value.get("oldest_pending_at"))
    pending, status = value.get("pending_assets"), value.get("status")
    if (value.get("schema") != 1 or observed is None or not timedelta(0) <= as_of - observed <= timedelta(hours=26)
            or not nat(pending) or (pending == 0 and value.get("oldest_pending_at") is not None)
            or (pending > 0 and (oldest is None or oldest > observed))
            or status != ("clear" if pending == 0 else
                          "blocked" if observed - oldest >= timedelta(hours=48) else "pending")):
        return unavailable(2, a, ["itf"], "stale or inconsistent ITF gate evidence")
    legacy = value.get("legacy_unprovable_assets")
    blocked = pending > 0 and as_of - oldest >= timedelta(hours=48)
    return criterion(2, "FAIL" if blocked else "PASS",
                     {"blocked_gate": int(blocked), "pending_assets": pending,
                      "legacy_unprovable_assets": legacy if nat(legacy) else None,
                      "scope": "ITF 48-hour gate only; quarantine is not an import"},
                     source(a, "itf"))


def api_metric(a, as_of):
    value = {"utilization": {"status": "NOT_MEASURED"}, "efficiency": {"status": "NOT_MEASURED"}}
    b = a["budget"][0]
    violation = False
    if b:
        reset = clock(b.get("next_reset_utc"))
        slot = b.get("updated_slot")
        start_slot = b.get("provider_day_start_slot")
        spent, plan, limit = b.get("global_spent"), b.get("provider_plan_limit"), b.get("global_limit")
        try:
            observed = datetime.fromtimestamp(slot * SLOT_SECONDS + SLOT_OFFSET_SECONDS, UTC) if nat(slot) else None
            period_start = datetime.fromtimestamp(start_slot * SLOT_SECONDS + SLOT_OFFSET_SECONDS, UTC) if nat(start_slot) else None
        except (ValueError, OverflowError, OSError):
            observed = period_start = None
        if (b.get("schema") == 2 and b.get("window") == PROVIDER_BUDGET_WINDOW
                and plan == PROVIDER_PLAN_LIMIT and limit == GLOBAL_CEILING and nat(spent)
                and observed and period_start and reset and period_start <= observed < reset
                and period_start == provider_day_start(observed) and reset == next_provider_reset(observed)
                and observed <= as_of < reset
                and as_of - observed < timedelta(minutes=10)):
            violation = spent > limit or b.get("global_remaining") != max(0, limit - spent)
            value["utilization"] = {"status": "FAIL" if violation else "NOT_MEASURED",
                "reserved_requests": spent, "provider_limit": plan, "global_ceiling": limit,
                "reserved_over_provider_limit": spent / plan,
                "reserved_over_global_ceiling": spent / limit,
                "target_range": [.95, .97], "next_reset_utc": reset.isoformat(),
                "scope": "point-in-time reservations, not closed-day billed usage"}
    y = a["yield"][0]
    if y and y.get("schema") == 1 and y.get("scope") == "ATP_WTA_2023_2026_CDB_EXACT_READ_ONLY":
        req = y.get("provider_requests_including_retries")
        fields = ("verified_net_new_cdb_matches", "verified_net_new_cdb_statistic_values",
                  "verified_historical_prematch_odds")
        if nat(req) and all(nat(y.get(k)) for k in fields):
            value["efficiency"]["audit_only"] = {
                "requests": req, "scope": y["scope"],
                **{k: y[k] for k in fields},
                "verified_values_per_request": y[fields[1]] / req if req else None,
                "verified_matches_per_request": y[fields[0]] / req if req else None,
                "verified_odds_per_request": y[fields[2]] / req if req else None,
            }
    return criterion(3, "FAIL" if violation else "NOT_MEASURED", value,
                     source(a, "budget", "yield"),
                     ["closed provider-day billed ledger and same-window validated persisted gain by request type required",
                      "a read-only yield audit is not daily persisted CDB gain"])


def morning_metric(a, today, invalid, end, as_of):
    selected = [r for r in today if r["section"] in SECTIONS and r["market"] == "match_winner"]
    confirmed_rows = [r for r in selected if confirmed(r) and r["issued"].astimezone(ZONE).date() == end]
    first = min((r["issued"] for r in confirmed_rows), default=None)
    value = {"first_confirmed_at": first.astimezone(ZONE).isoformat() if first else None,
             "confirmed_publications": len(confirmed_rows)}
    m = a["morning"][0] or {}
    counts, auth = obj(m.get("visible_counts")), obj(m.get("offer_authority_keys"))
    generated = clock(m.get("generated_at"))
    visible = (m.get("betting_day") == end.isoformat() and m.get("stale") is False
               and generated is not None and generated <= as_of
               and any(nat(counts.get(k)) and counts[k] > 0 for k in ("top_daily_picks", "value_picks"))
               and any(auth.get(k) for k in ("top", "value")))
    if not first or not visible:
        return unavailable(4, a, ["ledger", "morning"],
                           "first confirmed nonempty offer plus same-day serving authority/readback required", value=value)
    on_time = first.astimezone(ZONE).time() <= time(5, 45)
    if not on_time and (len(confirmed_rows) != len(selected)
                        or invalid["ledger"] or any(invalid[s] for s in SECTIONS)):
        return unavailable(4, a, ["ledger", "morning"],
                           "earlier publication cannot be excluded from incomplete evidence", value=value)
    return criterion(4, "PASS" if on_time else "FAIL", value, source(a, "ledger", "morning"))


def build(a, as_of, end):
    if as_of.tzinfo is None or end > as_of.astimezone(ZONE).date():
        raise ValueError("Invalid report cutoff")
    result = {}
    ledger = a["ledger"][0]
    rows, invalid = issued_rows(ledger, end, as_of) if ledger is not None else ([], Counter())
    today = [r for r in rows if r["day"] == end]
    starts = a["starts"][0]
    cdb = a["cdb"][0] or {}
    result[1] = unavailable(1, a, ["cdb"],
        "independent previous manifest and authorized identity/statistics delta ledger required",
        value={"stable_snapshot_report_verified": cdb.get("status") == "verified" if cdb else None})
    result[2] = itf_metric(a, as_of)
    result[3] = api_metric(a, as_of)
    result[4] = morning_metric(a, today, invalid, end, as_of)
    # A frozen selector_contract records configuration, not a proof of all
    # approved filters. Report useful partial evidence; do not infer quality.
    unique_today, quote_keys, prestart_keys, partial_keys = set(), set(), set(), set()
    ace_keys, ace_unknown = set(), set()
    violations, checked, unknown = 0, 0, 0
    for row in today:
        key = (row["canonical"], row["market"])
        snap = confirmed(row)
        start = actual_start(row, starts, as_of)
        unique_today.add(key)
        priced = winner_quote(row, snap) or ace_quote(row, snap)
        if priced:
            quote_keys.add(key)
        if start is None:
            unknown += 1
        else:
            checked += 1
            if row["issued"] >= start:
                violations += 1
            else:
                prestart_keys.add(key)
                if priced:
                    partial_keys.add(key)
        if row["section"] == "ace" and row["market"] == "aces":
            if ace_quote(row, snap) and (start is None or row["issued"] < start):
                ace_keys.add(key)
            else:
                ace_unknown.add(key)
    result[5] = unavailable(5, a, ["ledger", "starts"],
        "complete approved selector-filter replay or independently verified per-publication filter proof missing",
        value={"unique_match_market": len(unique_today) if ledger is not None else None,
               "verified_price": len(quote_keys) if ledger is not None else None,
               "verified_actual_prestart": len(prestart_keys) if ledger is not None else None,
               "price_and_actual_prestart": len(partial_keys) if ledger is not None else None,
               "qualified": None, "target": 5})
    for key, section in ((6, "top_daily"), (7, "value")):
        if ledger is None:
            result[key] = unavailable(key, a, ["ledger"], "checksum-bound issued ledger required")
        else:
            status, value, missing = accuracy(rows, invalid, section, as_of)
            result[key] = criterion(key, status, value, source(a, "ledger"), missing)
    if ledger is None:
        result[8] = unavailable(8, a, ["ledger"], "immutable issued ace O/U contracts required")
    else:
        count = len(ace_keys)
        value = {"verified_priced_match_markets": count, "unknown_or_rejected": len(ace_unknown),
                 "target": 3, "actual_start_unknown_is_not_quality_proof": True}
        # A lower bound of 3 proves target availability. For a smaller count
        # an unfinished day, invalid rows or unknown contracts cannot prove failure.
        if count >= 3:
            result[8] = criterion(8, "PASS", value, source(a, "ledger", "starts"))
        elif (today and end < as_of.astimezone(ZONE).date() and not ace_unknown
              and not invalid["ace"] and not invalid["ledger"]):
            result[8] = criterion(8, "FAIL", value, source(a, "ledger", "starts"))
        else:
            result[8] = unavailable(8, a, ["ledger", "starts"], "complete day or all price contracts not yet proven", value=value)
    value = {"checked": checked, "unknown_actual_start": unknown,
             "started_by_issuance": violations if ledger is not None else None,
             "published_observations": len(today) if ledger is not None else None}
    if violations:
        result[9] = criterion(9, "FAIL", value, source(a, "ledger", "starts"))
    elif ledger is not None and checked and not unknown and not sum(invalid.values()):
        result[9] = criterion(9, "PASS", value, source(a, "ledger", "starts"))
    else:
        result[9] = unavailable(9, a, ["ledger", "starts"],
            "explicit identity-matched actual start for every issued observation required; schedule is not actual start", value=value)
    telegram = a["telegram"][0] or {}
    reports = telegram.get("reports")
    scoped = [r for r in reports if isinstance(r, dict) and r.get("day") == end.isoformat()] if isinstance(reports, list) else []
    if telegram.get("schema") == 1 and len(scoped) == 1 and scoped[0].get("parity") == "mismatch":
        result[10] = criterion(10, "FAIL", {"days_with_disagreement": 1}, source(a, "telegram"))
    elif (telegram.get("schema") == 1 and len(scoped) == 1
          and scoped[0].get("parity") == "verified_same_contract"
          and telegram.get("complete_member_render_verification") is True
          and scoped[0].get("member_account_render_verified") is True):
        result[10] = criterion(10, "PASS", {"days_with_disagreement": 0}, source(a, "telegram"))
    else:
        result[10] = unavailable(10, a, ["telegram"],
            "same-day issued identity/results parity and complete independent member render required",
            value={"pre_entitlement_contract_verified": len(scoped) == 1 and scoped[0].get("parity") == "verified_same_contract"})
    missing = {
        11: "complete device/role screenshot regression evidence",
        12: "incident denominator, eligible recovery cases, independent recovery readback and SLA",
        13: "current complete confirmed P0 issue inventory (not merely open issue count)",
        14: "complete operational intervention ledger, excluding approvals and planned work",
    }
    for key, reason in missing.items():
        result[key] = criterion(key, "NOT_MEASURED", None, [{"producer": reason}], [reason])
    return {"schema": 1, "private": True, "as_of": as_of.astimezone(UTC).isoformat(),
            "betting_day": end.isoformat(), "accuracy_window_days": ROLLING_DAYS,
            "criteria": [result[k] for k in range(1, 15)]}


def summary(report):
    counts = Counter(item["status"] for item in report["criteria"])
    lines = ["Private BlinQ scorecard: " + report["betting_day"],
             " | ".join(f"{key}={counts[key]}" for key in ("PASS", "FAIL", "INSUFFICIENT_SAMPLE", "NOT_MEASURED"))]
    for item in report["criteria"]:
        lines.append(f'{item["id"]:02d} {item["criterion"]}: {item["status"]}')
    return "\n".join(lines) + "\n"


def private_write(path, body):
    # Exclusive creation; never overwrite any artifact or follow an existing link.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(body)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in PRODUCERS:
        parser.add_argument("--" + key, type=Path)
    parser.add_argument("--manifest", type=Path, help="Local bundle manifest for ledger")
    parser.add_argument("--as-of", required=True, help="Timezone-aware report cutoff")
    parser.add_argument("--day", type=date.fromisoformat, help="Betting day, default Bratislava date")
    parser.add_argument("--out", type=Path, required=True, help="New private JSON file")
    parser.add_argument("--summary", type=Path, required=True, help="New private text file")
    args = parser.parse_args(argv)
    as_of = clock(args.as_of)
    if as_of is None:
        parser.error("Timezone-aware --as-of required")
    end = args.day or as_of.astimezone(ZONE).date()
    if args.out.resolve() == args.summary.resolve() or args.out.exists() or args.summary.exists():
        parser.error("Two distinct new output files required")
    report = build(load_artifacts(vars(args)), as_of, end)
    private_write(args.out, json.dumps(report, indent=2, sort_keys=True, allow_nan=False) + "\n")
    private_write(args.summary, summary(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
