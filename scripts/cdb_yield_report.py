"""What each API really added to the CDB on one TennisAPI quota day, and what stopped working.

Reads only: run status in this repository plus the private evidence that the writers
already archive in tbt-data. No provider calls and no CDB access. Output holds counts
only. A run ends red when a problem is new since the day before; the Sunday report lists all.
"""
import argparse
import base64
from collections import Counter
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from tbt.providers.quota_clock import PROVIDER_RESET_UTC, provider_day_start
from tennis_state import REPO as DATA, State

CODE = os.getenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
ARCHIVE = "research/cdb-yield"
# Every API that has a daily job of its own: (name, workflow file).
JOBS = (("TennisAPI", "cdb-fill.yml"), ("TennisAPI predikcie", "data.yml"), ("Matchstat", "matchstat-daily.yml"),
        ("Raptor + API.SH", "tennis-nightly.yml"), ("TDA", "tda-cdb-audit.yml"),
        ("PropLine štatistiky", "propline-stats-harvest.yml"), ("PropLine uzávierka", "propline-nightly-closeout.yml"),
        ("The Odds", "odds-t24-capture.yml"))
OK_STOPS = {None, "", "run_cap_reached", "day_cap_reached", "daily_cap_reached", "all_done"}


class _NoAuthRedirect(HTTPRedirectHandler):
    """Release assets redirect to signed storage, which must not receive the token."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None:
            new.remove_header("Authorization")
        return new


def api(path, token, *, raw=False, body=None):
    request = Request("https://api.github.com/repos/" + path, method="PUT" if body else "GET",
                      data=json.dumps(body).encode() if body else None,
                      headers={"Authorization": "Bearer " + os.environ[token],
                               "Accept": "application/octet-stream" if raw else "application/vnd.github+json"})
    with build_opener(_NoAuthRedirect).open(request, timeout=45) as response:
        return json.load(response)


def bounds(day):
    """The quota day that ends with the TennisAPI reset on `day` (UTC)."""
    end = datetime.combine(day, PROVIDER_RESET_UTC, timezone.utc)
    return end - timedelta(days=1), end


def last_closed(now):
    return provider_day_start(now).date()


def day_runs(day):
    """{workflow file: Counter of conclusions} for real (not pull-request) runs on main."""
    start, end = bounds(day)
    found = {}
    for _, workflow in JOBS:
        query = (f"{CODE}/actions/workflows/{workflow}/runs?branch=main&per_page=100"
                 f"&created={start:%Y-%m-%dT%H:%M:%SZ}..{end - timedelta(seconds=1):%Y-%m-%dT%H:%M:%SZ}")
        found[workflow] = Counter(run["conclusion"] or run["status"] for run in api(query, "GITHUB_TOKEN")["workflow_runs"]
                                  if run["event"] in ("workflow_dispatch", "schedule", "repository_dispatch"))
    return found


def day_releases(day):
    start, end = bounds(day)
    for page in range(1, 11):
        rows = api(f"{DATA}/releases?per_page=100&page={page}", "TBT_DATA_GH_TOKEN")
        for row in rows:
            # created_at is the tagged commit's date; only published_at is the release time.
            if row.get("published_at") and start <= datetime.fromisoformat(row["published_at"].replace("Z", "+00:00")) < end:
                yield row
        if len(rows) < 100:
            return


def asset(release, name):
    for item in release["assets"]:
        if item["name"] == name:
            return api(f"{DATA}/releases/assets/{item['id']}", "TBT_DATA_GH_TOKEN", raw=True)
    raise ValueError(f"chýba {name}")


def fill_gain(summaries):
    # Release enumeration order is not chronological. A clean final run
    # must also clear an earlier run's stop reason.
    total = Counter()
    latest = None
    stop = None
    for row in summaries:
        order = row.get("_release_order", ())
        if latest is None or order >= latest:
            latest = order
            stop = row.get("budget_stop_reason")
            if not stop and row.get("itf_daily_limit_reached") and (row.get("budget_denial") or {}).get("reason") == "itf_daily_limit":
                stop = "itf_daily_limit (ITF only)"
        value = row.get("statistics_data_value") or {}
        total["calls"] += int(row.get("used_calls") or 0)
        total["matches"] += int(row.get("enriched") or 0)
        total["conflicts"] += int(row.get("existing_cdb_conflict_event_ids") or 0)
        total["empty"] += int(row.get("empty_statistics") or 0)
        # Counted from the persisted partitions after the write, not from the response.
        total["fields"] += sum((row.get("persisted_new_values_by_field") or {}).values())
        total["ready"] += int(value.get("new_quality_ready_rows") or 0)
    return dict(total, stop=stop)


def harvest(days, day):
    """(rows per provider, problems) from one tennis job's private state."""
    entry = (days or {}).get(day.isoformat())
    if not entry:
        return {}, {"bez uloženého výsledku"}
    rows, problems = {}, set()
    for name, report in sorted((entry.get("report") or {}).items()):
        provider = name.split(":")[0] if ":" in name else "TDA"
        row = rows.setdefault(provider, Counter())
        for key, source in (("calls", "calls"), ("candidates", "candidates"), ("conflicts", "conflicts")):
            row[key] += int(report.get(source) or 0)
        if report.get("not_configured"):
            row["without_key"] += 1
        elif report.get("stop") not in OK_STOPS:
            # The weekly cooldown after HTTP 402 is the same open problem, not a new one.
            stop = "bez kreditu" if report["stop"] in ("HTTP_402", "payment_cooldown") else report["stop"]
            problems.add(f"{name}: {stop}")
    return {name: dict(row) for name, row in rows.items()}, problems


def matchstat(reports):
    row, problems = Counter(), set()
    for report in reports:
        row["calls"] += int(report.get("requests") or 0)
        for key, state in (report.get("keys") or {}).items():
            if state.get("stop_reason") not in OK_STOPS:
                problems.add(f"Matchstat {key}: {state['stop_reason']}")
    return dict(row), problems


def job_problems(runs):
    problems = set()
    for name, workflow in JOBS:
        seen = runs.get(workflow) or Counter()
        if not seen:
            problems.add(f"{name}: nebežal")
        elif not seen["success"]:
            problems.add(f"{name}: žiadny úspešný beh")
        elif seen["failure"] >= 3 and seen["failure"] > seen["success"]:
            problems.add(f"{name}: väčšina behov zlyhala")
    return problems


def build(day, runs, fills, staged, raws, nightly, tda):
    """staged: [(provider, evidence report)] of guarded NULL-only imports."""
    problems = job_problems(runs)
    table = {"TennisAPI dopĺňanie": fill_gain(fills)}
    stats, issues = matchstat(raws)
    table["Matchstat"] = stats
    problems |= issues
    for provider, evidence in staged:
        provider = "TennisAPI iný import" if provider == "TennisAPI" else provider
        row = table.setdefault(provider, {})
        row["fields"] = row.get("fields", 0) + int(evidence.get("added_stat_values") or 0)
        row["matches"] = row.get("matches", 0) + int(evidence.get("matched_rows") or 0)
    for label, days in (("Raptor + API.SH", nightly), ("TDA", tda)):
        rows, issues = harvest(days, day)
        for name, row in rows.items():
            table[{"raptor": "Raptor", "ash": "API.SH"}.get(name, name)] = dict(row, archive_only=True)
        problems |= {f"{label}: {text}" if "bez ulož" in text else text for text in issues}
    for name in ("Raptor", "API.SH"):
        if name in table and not table[name].get("calls"):
            problems.add(f"{name}: 0 volaní")
    return {"schema": 1, "day": day.isoformat(), "providers": table, "problems": sorted(problems)}


def usage(day):
    """[HTTP attempts, answers with data] of TennisAPI from the archived per-job ledger."""
    from api_usage_report import PrivateArchive, aggregate
    archive = PrivateArchive()
    archive.initialize()
    name = bounds(day)[0].date().isoformat()  # the ledger names a day by its start
    rows, shards = archive.load_day(name)
    rows = [row for row in rows if row["provider"] == "tennisapi1"]
    if not shards or not rows:
        return None
    totals = aggregate(rows, name)
    data = len({row["id"] for row in rows if not row["cache_hit"] and row["outcome"] in ("data", "unchanged")})
    return [totals["paid_attempts"], data]


def admin_audit(report, attempts, raws, nightly, tda, now):
    """Per-key counts for the Admin cards. None = not measured."""
    day = date.fromisoformat(report["day"])
    start, end = bounds(day)
    table, pools = report["providers"], {}

    def put(pool, calls, nonempty=None, fields=None, ready=None, shared=None):
        pools[pool] = dict(calls=calls, nonempty=nonempty, fields=fields, ready=ready, shared_fields=shared)

    gain = table.get("TennisAPI dopĺňanie") or {}
    if attempts:
        put("pro", *attempts, gain.get("fields", 0), gain.get("ready", 0))
    calls = Counter()
    for raw in raws:
        for key, state in (raw.get("keys") or {}).items():
            calls["matchstat" + ("" if key == "primary" else key)] += int(state.get("requests") or 0)
    for pool, count in calls.items():
        put(pool, count, shared=table.get("Matchstat", {}).get("fields", 0))
    for days in (nightly, tda):
        for name, row in (((days or {}).get(report["day"]) or {}).get("report") or {}).items():
            if row.get("not_configured"):
                continue
            provider, _, slot = name.partition(":") if ":" in name else ("tdb", "", name.removeprefix("TDA").lstrip("_"))
            count = int(row.get("calls") or 0)
            filled = int(row.get("http_200") or 0) - int(row.get("empty_responses") or 0) if "http_200" in row else None
            put(provider + ("" if slot == "main" else slot), count, filled, 0)  # archive only, never written
    return {"at": int(now.timestamp()), "start": int(start.timestamp()), "end": int(end.timestamp()), "pools": pools}


def publish(audit):
    request = Request(os.environ["BLINQ_BASE_URL"].rstrip("/") + "/api/v1/internal/quota-samples", method="POST",
                      data=json.dumps({"audit": audit}, separators=(",", ":")).encode(),
                      headers={"X-Blinq-Worker-Token": os.environ["QUOTA_TOKEN"], "Content-Type": "application/json"})
    with build_opener().open(request, timeout=20) as response:
        answer = json.load(response)
        # HTTP 200 alone also covers a different audit that Admin kept instead of this one.
        if answer.get("ok") is not True or answer.get("audit") not in ("stored", "identical"):
            raise RuntimeError("Admin audit not stored")


def show(value):
    return "–" if value is None else f"{value:,}".replace(",", " ")


def render(report, fresh):
    lines = [f"### Prínos API do CDB · {report['day']}", "",
             "| API | Volania | Zápasy | Nové polia v CDB | Nové zápasy pre model | Kandidáti (nezapísaní) | Konflikty | Zastavenie |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for name, row in report["providers"].items():
        archived = row.get("archive_only")
        lines.append("| " + " | ".join([name, show(row.get("calls")), show(row.get("matches")),
            "0 (iba archív)" if archived else show(row.get("fields", 0)), show(row.get("ready")),
            show(row.get("candidates")), show(row.get("conflicts")), str(row.get("stop") or "–")]) + " |")
    lines += ["", "Nové polia sú overené spätným čítaním po zápise. Kandidáti sú nájdené hodnoty bez prísneho overenia, "
              "nie prínos. Pomlčka znamená, že job údaj nemeria."]
    if report["problems"]:
        lines += ["", "**Problémy**", ""]
        lines += [f"- {'NOVÉ · ' if item in fresh else 'trvá · '}{item}" for item in report["problems"]]
    return "\n".join(lines) + "\n"


def staged_provider(tag):
    """The evidence tag carries the import run; its title names the source."""
    run = re.search(r"-(\d+)-\d+$", tag)
    title = api(f"{CODE}/actions/runs/{run[1]}", "GITHUB_TOKEN")["display_title"] if run else ""
    return title.split()[0] if title.split()[:1] in (["Matchstat"], ["TennisAPI"], ["Legacy"]) else "Iný import"


def archive_path(day):
    return f"{DATA}/contents/{ARCHIVE}/{day}.json"


def read_archive(day):
    """Report document and its revision; a missing file is distinct from an error."""
    try:
        item = api(archive_path(day), "TBT_DATA_GH_TOKEN")
        return json.loads(base64.b64decode(item["content"])), item["sha"]
    except HTTPError as error:
        if error.code == 404:
            return None, None
        raise


def previous(day):
    """Problems of an archived day, None when that day has no report."""
    report, _ = read_archive(day)
    return None if report is None else set(report["problems"])


def archive(report, sha):
    # sha=None is create-only. Use CAS for the delivery receipt too, so it
    # cannot amend a different report version if this run is interrupted.
    body = {"branch": "main", "message": "Archive CDB yield report [skip ci]",
            "content": base64.b64encode(json.dumps(report, ensure_ascii=False, sort_keys=True).encode()).decode()}
    if sha is not None:
        body["sha"] = sha
    return api(archive_path(report["day"]), "TBT_DATA_GH_TOKEN", body=body)["content"]["sha"]


def audit_digest(audit):
    encoded = json.dumps(audit, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


ADMIN_ERROR = "Admin: doručenie kvality čerpania nebolo potvrdené"


def deliver(report, sha, now):
    """Replay the exact previously archived request and persist an API acknowledgement."""
    delivery = report["admin_delivery"]
    audit = delivery["audit"]
    day = date.fromisoformat(report["day"])
    expected = tuple(int(value.timestamp()) for value in bounds(day))
    if (day != last_closed(now) or (audit["start"], audit["end"]) != expected
            or audit_digest(audit) != delivery["sha256"]
            or not now.timestamp() - 86400 <= audit["at"] <= now.timestamp() + 30):
        raise ValueError("Archived Admin audit has a wrong window, timestamp or digest")
    publish(audit)
    accepted = dict(delivery, accepted_at=int(datetime.now(timezone.utc).timestamp()))
    archive(dict(report, admin_delivery=accepted), sha)
    print(f"{day}: Admin API accepted audit {delivery['sha256']}")


def emit(report, fresh):
    text = render(report, fresh)
    print(text)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(text)
    if fresh:
        for item in sorted(fresh):
            print(f"::error title=BlinQ API::{item}")
        raise SystemExit(1)


def mark_delivery_failure(report, fresh, error):
    status = f" ({error.code})" if isinstance(error, HTTPError) else ""
    print(f"Admin audit: {type(error).__name__}{status}")
    fresh.add(ADMIN_ERROR)
    return dict(report, problems=sorted({*report["problems"], ADMIN_ERROR}))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", default="")
    parser.add_argument("--no-archive", action="store_true")
    parser.add_argument("--if-missing", action="store_true", help="reuse any report already archived and retry pending Admin delivery")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    day = date.fromisoformat(args.day) if args.day else last_closed(now)
    if not args.no_archive and api(DATA, "TBT_DATA_GH_TOKEN").get("private") is not True:
        raise RuntimeError("CDB yield archive repository must be private")
    existing, sha = (None, None) if args.no_archive else read_archive(day)
    delivery = (existing or {}).get("admin_delivery")
    pending = delivery is not None and delivery.get("accepted_at") is None
    if existing is not None and (args.if_missing or (pending and day == last_closed(now))):
        if day != last_closed(now) or (delivery and delivery.get("accepted_at") is not None):
            print(f"{day}: already reported; no Admin delivery pending for the current quota day")
            return
        if delivery is not None:
            try:
                deliver(existing, sha, datetime.now(timezone.utc))
            except Exception as error:
                fresh = set()
                emit(mark_delivery_failure(existing, fresh, error), fresh)
            return
        # A legacy archive (or a failed preparation) has no exact request.
        # Repair it from existing GitHub evidence only; never run collectors.
        print(f"{day}: rebuilding Admin delivery payload from archived evidence")
    nightly, tda = State("nightly").data.get("days"), State("tda").data.get("days")  # also proves the repo is private
    fills, staged, raws = [], [], []
    for release in day_releases(day):
        tag = release["tag_name"]
        if tag.startswith("blinq-cdb-fill-auto-"):
            published = datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
            fills.append(dict(asset(release, "summary.json"), _release_order=(published, release["id"])))
        elif tag.startswith("blinq-cdb-staged-stats-evidence-"):
            staged.append((staged_provider(tag), asset(release, "batch.json")))
        elif tag.startswith("blinq-matchstat-raw-"):
            raws.append(asset(release, "report.json"))
    report = build(day, day_runs(day), fills, staged, raws, nightly, tda)
    fresh = set(report["problems"])
    if day.weekday() != 6:  # The Sunday report repeats everything still open.
        fresh -= previous(day - timedelta(days=1)) or set()
    if not args.no_archive:
        prep_now = datetime.now(timezone.utc)
        error = None
        should_deliver = day == last_closed(prep_now)
        if should_deliver:
            try:
                audit = admin_audit(report, usage(day), raws, nightly, tda, prep_now)
                report["admin_delivery"] = {"audit": audit, "sha256": audit_digest(audit)}
            except Exception as exc:
                error = exc
        elif delivery is not None:
            report["admin_delivery"] = delivery
        if error is not None and existing is not None:
            # Never replace the last good archive and its receipt with a report that has no payload.
            return emit(mark_delivery_failure(existing, fresh, error), fresh)
        sha = archive(report, sha)
        if should_deliver and "admin_delivery" in report:
            try:
                deliver(report, sha, datetime.now(timezone.utc))
            except Exception as exc:
                error = exc
        if error is not None:
            report = mark_delivery_failure(report, fresh, error)
    emit(report, fresh)


if __name__ == "__main__":
    main()
