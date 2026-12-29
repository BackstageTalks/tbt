"""Audit existing morning and Match Status reports. Emit aggregate findings only."""
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from point_shadow_blob import _url, read_blob


TITLE = "BlinQ – denná kontrola zdravia rána"


def gh(*args):
    return subprocess.check_output(["gh", *map(str, args)], text=True, encoding="utf-8")


def reports(log):
    for line in log.splitlines():
        match = re.match(r"^([^\t]+)\t[^\t]+\t\S+Z (.*)$", line)
        if match and "\x1b" not in match[2] and "^[[" not in match[2]:
            yield match[1], match[2]


def shadow_recent(cards, now):
    floor = now - timedelta(hours=26)
    return any(datetime.fromisoformat(card["frozen_at"]) >= floor
               for card in cards.values() if card.get("frozen_at"))


def sg_freezes(cards, now):
    """Count market captures by local freeze day, independently of base cards."""
    zone = ZoneInfo("Europe/Bratislava")
    today = now.astimezone(zone).date()
    days = {(today - timedelta(days=n)).isoformat(): {"sets": 0, "games": 0}
            for n in range(7, 0, -1)}
    for card in cards.values():
        evidence = card.get("sg_shadow", {})
        if not isinstance(evidence, dict):
            raise ValueError("Invalid SG evidence")
        for market in ("sets", "games"):
            if market not in evidence:
                continue
            row = evidence[market]
            if row["market"] != market:
                raise ValueError("Inconsistent SG market")
            frozen = datetime.fromisoformat(row["frozen_at"])
            start = datetime.fromisoformat(card["scheduled_at"])
            if frozen.tzinfo is None or start.tzinfo is None:
                raise ValueError("Missing SG timezone")
            day = frozen.astimezone(zone).date().isoformat()
            if day in days and frozen < start:
                days[day][market] += 1
    return days


SG_NAMES = {"sets": "SETY", "games": "GEMY"}


def sg_records(logs):
    """Selection, handoff failures and freeze counters printed by the prediction runs."""
    selected, failures, freezes = [], [], []
    for log in logs:
        candidates, late = [], False
        for _, msg in reports(log):
            if msg.startswith("BLINQ_SG_SELECTION "):
                candidates.append(json.loads(msg.split(" ", 1)[1])["candidates"])
            elif msg.startswith("BLINQ_SG_FREEZE "):
                freezes.append(json.loads(msg.split(" ", 1)[1]) or {})
            elif msg.startswith('{"BLINQ_SG_HANDOFF"'):
                row = json.loads(msg)
                if row.get("warning") or row["BLINQ_SG_HANDOFF"].get("reason") in ("memory_gate", "low_memory", "memory_unavailable"):
                    reason = row["BLINQ_SG_HANDOFF"].get("reason")
                    failures.append(reason if reason in (
                        "memory_gate", "low_memory", "memory_unavailable",
                        "MissingCandidatePredictions") else "other")
                late |= row["BLINQ_SG_HANDOFF"].get("reason") == "outside_window"
        if not late:  # afternoon runs never freeze by design
            selected += candidates
    return selected, failures, freezes


def sg_capture_findings(logs, stored, day):
    """Yesterday had candidates (ITF never is one) but the private measurement kept none.

    Rows that only lacked a price are normal. No candidates means silence.
    """
    selected, failures, freezes = sg_records(logs)
    if not selected:
        return {f"SG meranie {day}: chýbajú počty výberu"}
    errors = set()
    for market, name in SG_NAMES.items():
        if not all(_count(row.get(market, 0)) for row in selected):
            raise ValueError("Invalid SG candidate count")
        candidates = max(row.get(market, 0) for row in selected)
        if not candidates or stored.get(market):
            continue
        if not all(_count(row.get(market, {}).get(key, 0))
                   for row in freezes for key in ("offered", "unpriced", "started")):
            raise ValueError("Invalid SG freeze count")
        offered = sum(row.get(market, {}).get("offered", 0) for row in freezes)
        # Matches that started before the freeze are lost to the clock, not to a fault.
        excused = sum(row.get(market, {}).get(k, 0) for row in freezes for k in ("unpriced", "started"))
        if offered > excused:
            why = f"ponúknutých {offered}, bez kurzu alebo po začiatku {excused}"
        elif not offered and failures:
            why = "odovzdanie zlyhalo: " + ", ".join(sorted(set(failures)))
        elif not freezes:
            why = "meranie sa nespustilo"
        else:
            continue
        errors.add(f"SG meranie {day} {name}: kandidátov {candidates}, uložených 0 ({why})")
    return errors


def shadow_findings(now, day_logs=None):
    try:
        cards, etag = read_blob(_url("READ"))
        if not etag:  # read_blob returns ({}, None) on 404.
            raise ValueError("No stored snapshot")
        daily = sg_freezes(cards, now)
        recent = shadow_recent(cards, now)
    except Exception:
        # Never log signed URLs or turn an unreadable snapshot into zero counts.
        print('BLINQ_SG_READBACK {"status":"unavailable"}')
        return {"SG shadow sa nepodarilo načítať"}
    print("BLINQ_SG_READBACK " + json.dumps({"status": "read", "daily": daily}))
    errors = set()
    if day_logs is not None:
        day = max(daily)  # the last completed local day
        try:
            errors |= sg_capture_findings(day_logs(day), daily[day], day)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
            errors.add(f"SG meranie {day}: nedostupné podklady")
    if not recent:
        errors.add("SG shadow: za posledných 26 hodín nie je uložený žiadny zápas")
    return errors


POINT_SHADOW_JOB = "Post-deploy point model and SG shadow"
_POINT_SHADOW_CORE = "python scripts/point_shadow_job.py"
_BAD_JOB_CONCLUSIONS = {"failure", "cancelled", "timed_out", "startup_failure", "action_required"}


def point_shadow_findings(log, jobs):
    """Audit the consumer separately from market counts and optional job success."""
    errors = set()
    attempted = False
    superseded = False
    for job, msg in reports(log):
        if job == "pipeline" and msg.startswith("BLINQ_SG_HANDOFF "):
            # This marker is emitted before upload. A subsequent producer
            # failure or explicit skip cancels the expectation below.
            try:
                row = json.loads(msg.split(" ", 1)[1])
                attempted = (isinstance(row, dict) and all(
                    isinstance(row.get(market), dict)
                    and all(_count(row[market].get(key)) for key in ("offered", "matched_event"))
                    and row[market]["matched_event"] <= row[market]["offered"]
                    for market in ("sets", "games")
                ))
            except (ValueError, KeyError, TypeError):
                attempted = False
        elif job == "pipeline" and msg.startswith('{"BLINQ_SG_HANDOFF"'):
            try:
                row = json.loads(msg)
                reason = row["BLINQ_SG_HANDOFF"].get("reason")
                if row.get("warning") or reason in (
                        "disabled", "outside_window", "memory_gate",
                        "low_memory", "memory_unavailable"):
                    attempted = False
                elif reason == "no_sg_context":
                    # Emitted after the base point handoff has staged.
                    attempted = True
            except (ValueError, KeyError, TypeError, AttributeError):
                attempted = False
        elif job in ("deploy", "Deploy current prediction generation") and (
                msg.startswith("##[notice]Skipping deployment: this data workflow started on ")
                or msg.startswith("##[warning]Skipping old data-redeploy ")):
            superseded = True

    consumers = [job for job in jobs if job.get("name") == POINT_SHADOW_JOB]
    deploy_ok = any(job.get("name") in ("deploy", "Deploy current prediction generation")
                    and job.get("conclusion") == "success" for job in jobs)
    expected = attempted and deploy_ok and not superseded
    ran = False
    for job in consumers:
        conclusion = job.get("conclusion")
        if conclusion in _BAD_JOB_CONCLUSIONS:
            errors.add("Post-deploy point shadow: job zlyhal")
            ran = True
            continue
        if conclusion == "skipped":
            continue
        if conclusion != "success":
            if expected or conclusion:
                errors.add("Post-deploy point shadow: chýba potvrdený výsledok jobu")
            ran = True
            continue
        ran = True
        steps = job.get("steps")
        if isinstance(steps, list):
            # The workflow has job-level continue-on-error, so inspect step
            # conclusions even if Actions marks the whole run successful.
            if any(step.get("conclusion") in _BAD_JOB_CONCLUSIONS
                   for step in steps if isinstance(step, dict)):
                errors.add("Post-deploy point shadow: krok zlyhal")
            else:
                core = [step for step in steps if isinstance(step, dict)
                        and _POINT_SHADOW_CORE in (step.get("name") or "")]
                if expected and (len(core) != 1 or core[0].get("conclusion") != "success"):
                    errors.add("Post-deploy point shadow: chýba potvrdenie kroku")
        elif expected:
            errors.add("Post-deploy point shadow: chýba potvrdenie kroku")
    if expected and not ran:
        errors.add("Post-deploy point shadow: očakávaný job chýba alebo bol preskočený")
    return errors


def morning_findings(log, jobs, day):
    errors = point_shadow_findings(log, jobs) if jobs is not None else set()
    offer = False
    empty = top_value_zero = False
    sections = ("top_daily_picks", "prime_picks", "value_picks", "ace_picks", "sg_picks", "doubles_picks")
    for job, msg in reports(log):
        if msg.startswith("BLINQ_SERVING_READBACK "):
            data = json.loads(msg.split(" ", 1)[1])
            counts = data.get("visible_counts", {})
            if data.get("target_offer_day") != day:
                continue
            # The last readback for today wins, including a recovery deployment.
            current = (data.get("status") == "verified" and data.get("stale") is False
                       and data.get("betting_day") == day and isinstance(counts, dict))
            top_value_zero = current and all(
                _count(counts.get(k)) and counts[k] == 0 for k in ("top_daily_picks", "value_picks"))
            empty = current and all(_count(counts.get(k)) and counts[k] == 0 for k in sections)
            offer = current and any(_count(counts.get(k)) and counts[k] > 0
                                    for k in ("top_daily_picks", "value_picks"))
        if job == "pipeline" and msg.startswith("{") and "morning_memory_budget" in msg:
            row = json.loads(msg)
            if row.get("warning") == "morning_memory_budget" and row.get("skipped") == "point_handoff":
                errors.add("point_handoff preskočený")
        if any(s in msg for s in ("Admin offer flags unavailable", "Admin offer flags stale", "Admin offer flags cache write failed")):
            errors.add("Admin prepínače")
        if "COMPARATOR_DEGRADED" in msg or "no_verified_comparator" in msg or "comparator index / directory mismatch" in msg:
            errors.add("Komparátor")
    if empty:
        errors.add("ALARM: 0 tipov v dnešnej rannej ponuke vo všetkých sekciách")
    elif top_value_zero:
        errors.add("Dnešný feed je čerstvý, viditeľné TOP 0 a VALUE 0")
    elif not offer:
        errors.add("Chýba potvrdenie dnešnej ponuky TOP alebo VALUE")
    return errors


def comparator_unavailable(diag):
    if diag.get("budget_stop_reason") == "index_unavailable":
        return True
    return any("mismatch" in str(label).lower() and count
               for label, count in (diag.get("inference_errors") or {}).items())


def morning_group_findings(runs, fetch_log, fetch_jobs, day):
    # The refresh and deploy-current recovery share the exact parent run title.
    # Do not mix independent morning orchestrators from the same day.
    matching = [run for run in runs
                if re.fullmatch(r"BlinQ morning refresh \d+", run["displayTitle"])]
    if not matching:
        return {"Chýba ranný beh"}
    title = matching[0]["displayTitle"]
    errors, logs = set(), []
    for run in reversed([run for run in matching if run["displayTitle"] == title]):
        if run["status"] != "completed":
            errors.add("Ranný beh nedokončený")
            continue
        try:
            log = fetch_log(run["databaseId"])
            if not re.search(r"Z   MODE: (?:current-refresh|refresh|deploy-current)\s*$", log, re.M):
                errors.add("Neoverený režim ranného behu")
                continue
            logs.append(log)
            run_jobs = fetch_jobs(run["databaseId"])
            errors.update(point_shadow_findings(log, run_jobs))
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            errors.add("Nedostupné podklady ranného behu")
    # Keep skipped phases and warnings from refresh even when recovery deploy succeeds.
    return errors | morning_findings("\n".join(logs), None, day)


def _count(value):
    return type(value) is int and value >= 0


def match_status_report(log):
    diag = coverage = None
    invalid = False
    for job, msg in reports(log):
        if not msg.startswith("{") or ("brackets_readback_verified" not in msg and "verified_both" not in msg):
            continue
        try:
            row = json.loads(msg)
            if job == "match-status" and row.get("brackets_readback_verified") is True:
                candidate = row["brackets"]["prediction_diagnostics"]
                if not all(_count(candidate.get(k)) for k in ("fallback_candidates", "fallback_frozen")):
                    raise ValueError("Invalid diagnostics counters")
                if candidate.get("inference_errors") is not None and not isinstance(candidate["inference_errors"], dict):
                    raise ValueError("Invalid inference errors")
                diag = candidate
            if "verified_both" in row:
                both, upcoming = row["verified_both"], row["verified_upcoming"]
                if not (_count(both) and _count(upcoming) and both <= upcoming):
                    raise ValueError("Invalid coverage counters")
                coverage = (both, upcoming)
        except (ValueError, KeyError, TypeError, AttributeError):
            invalid = True
    return diag, coverage, invalid


def collect(now):
    today = now.astimezone(ZoneInfo("Europe/Bratislava")).date().isoformat()
    after = (now - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")

    def runs(workflow, start):
        return json.loads(gh("run", "list", "-w", workflow, "--branch", "main", "--created", ">="+start,
                             "--limit", 300, "--json", "databaseId,displayTitle,status,conclusion"))

    def fetch_log(rid):
        return gh("run", "view", rid, "--log")

    def fetch_jobs(rid):
        return json.loads(gh("run", "view", rid, "--json", "jobs"))["jobs"]

    today_runs = runs("data.yml", today)
    errors = morning_group_findings(today_runs, fetch_log, fetch_jobs, today)

    def day_logs(day):
        # Deploy-only handoffs never select or freeze anything.
        done = {run["databaseId"] for run in today_runs}
        for run in runs("data.yml", day):
            if (run["databaseId"] not in done and run["status"] == "completed"
                    and "deploy handoff" not in run["displayTitle"]):
                yield fetch_log(run["databaseId"])

    errors.update(shadow_findings(now, day_logs))
    candidates = frozen = ticks = 0
    coverage = None
    for run in runs("match-status.yml", after):
        if run["status"] != "completed" or run["conclusion"] == "skipped":
            continue
        if run["conclusion"] != "success":
            errors.add("Neúspešný beh Match Status")
        try:
            log = fetch_log(run["databaseId"])
        except (OSError, subprocess.CalledProcessError):
            errors.add("Nedostupný Match Status report")
            continue
        diag, tick_coverage, invalid = match_status_report(log)
        if invalid:
            errors.add("Neplatný Match Status report")
        if diag is None:
            errors.add("Neúplný Match Status report")
        else:
            if comparator_unavailable(diag):
                errors.add("Komparátor")
            candidates += diag["fallback_candidates"]
            frozen += diag["fallback_frozen"]
            ticks += 1
        if coverage is None and tick_coverage is not None:
            coverage = tick_coverage
    if not ticks or candidates and not frozen:
        errors.add("Match Status bez dôkazu o pokrytí kandidátov")
    if coverage is None:
        errors.add("Chýba meranie predzápasových kurzov")
    else:
        print(f"Overené kurzy medzi nadchádzajúcimi tipmi: {coverage[0]}/{coverage[1]}")
        # A complete outage is observable even with a small slate. With no
        # upcoming fixtures there is no price denominator to evaluate.
        if coverage[1] > 0 and coverage[0] == 0:
            errors.add(f"Žiadne overené predzápasové kurzy (0/{coverage[1]})")
    return errors


def alarm_inventory(kind, fields, *filters):
    # A blank, truncated or malformed listing cannot prove absence. Listing
    # labels without --search avoids gh's empty stdout for no search results.
    rows = json.loads(gh(kind, "list", *filters, "--limit", 100, "--json", fields))
    if not isinstance(rows, list) or len(rows) >= 100:
        raise ValueError("Incomplete alarm inventory")
    for row in rows:
        name = "title" if kind == "issue" else "name"
        if not isinstance(row, dict) or not isinstance(row.get(name), str) or not row[name].strip():
            raise ValueError("Invalid alarm inventory")
        if kind == "issue" and (not _count(row.get("number")) or not row["number"]):
            raise ValueError("Invalid issue number")
    return rows


def main():
    try:
        errors = collect(datetime.now(timezone.utc))
    except Exception as exc:
        errors = {"Nedostupné podklady: " + type(exc).__name__}
    findings = "\n".join("- " + error for error in sorted(errors))
    # Preserve the safe aggregate independently of issue/label permissions.
    if os.getenv("GITHUB_STEP_SUMMARY"):
        try:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                print("### " + TITLE, findings or "Bez zistení.", sep="\n\n", file=summary)
        except OSError:
            # The auxiliary summary must never block the primary issue alarm.
            print("::warning::Nepodarilo sa uložiť súhrn rannej kontroly.")
    if not errors:
        return
    body = Path(os.environ["RUNNER_TEMP"]) / "health-alarm.md"
    body.write_text(findings +
                    f"\n\n[Beh](https://github.com/{os.environ['GITHUB_REPOSITORY']}/actions/runs/{os.environ['GITHUB_RUN_ID']})", encoding="utf-8")
    opened = alarm_inventory("issue", "number,title", "--label", "alarm", "--state", "open")
    existing = next((i for i in opened if i["title"] == TITLE), None)
    if existing:
        gh("issue", "comment", existing["number"], "--body-file", body)
    else:
        labels = alarm_inventory("label", "name")
        if not any(label["name"] == "alarm" for label in labels):
            gh("label", "create", "alarm", "--color", "B60205")
        gh("issue", "create", "--title", TITLE, "--label", "alarm", "--body-file", body)


if __name__ == "__main__":
    main()
