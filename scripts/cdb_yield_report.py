"""What each API really added to the CDB on one Bratislava day, and what stopped working.

Reads only: run status in this repository plus the private evidence that the writers
already archive in tbt-data. No provider calls and no CDB access. Output holds counts
only. A run ends red when a problem is new since the day before; on Mondays it lists all.
"""
import argparse
import base64
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import json
import os
import re
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

from tennis_state import REPO as DATA, State

ZONE = ZoneInfo("Europe/Bratislava")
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
    start = datetime.combine(day, time(), ZONE)
    return start.astimezone(timezone.utc), datetime.combine(day + timedelta(days=1), time(), ZONE).astimezone(timezone.utc)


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
    total = Counter()
    for row in summaries:
        value = row.get("statistics_data_value") or {}
        total["calls"] += int(row.get("used_calls") or 0)
        total["matches"] += int(row.get("enriched") or 0)
        total["conflicts"] += int(row.get("existing_cdb_conflict_event_ids") or 0)
        total["empty"] += int(row.get("empty_statistics") or 0)
        # Counted from the persisted partitions after the write, not from the response.
        total["fields"] += sum((row.get("persisted_new_values_by_field") or {}).values())
        total["ready"] += int(value.get("new_quality_ready_rows") or 0)
    return dict(total, stop=_last(row.get("budget_stop_reason") for row in summaries))


def _last(values):
    kept = [value for value in values if value]
    return kept[-1] if kept else None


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


def previous(day):
    try:
        item = api(f"{DATA}/contents/{ARCHIVE}/{day}.json", "TBT_DATA_GH_TOKEN")
        return set(json.loads(base64.b64decode(item["content"]))["problems"])
    except HTTPError as error:
        if error.code == 404:
            return set()
        raise


def archive(report):
    path = f"{DATA}/contents/{ARCHIVE}/{report['day']}.json"
    body = {"branch": "main", "message": "Archive CDB yield report [skip ci]",
            "content": base64.b64encode(json.dumps(report, ensure_ascii=False, sort_keys=True).encode()).decode()}
    try:
        body["sha"] = api(path, "TBT_DATA_GH_TOKEN")["sha"]
    except HTTPError as error:
        if error.code != 404:
            raise
    api(path, "TBT_DATA_GH_TOKEN", body=body)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--day", default="")
    parser.add_argument("--no-archive", action="store_true")
    args = parser.parse_args()
    day = date.fromisoformat(args.day) if args.day else datetime.now(ZONE).date() - timedelta(days=1)
    nightly, tda = State("nightly").data.get("days"), State("tda").data.get("days")  # also proves the repo is private
    fills, staged, raws = [], [], []
    for release in day_releases(day):
        tag = release["tag_name"]
        if tag.startswith("blinq-cdb-fill-auto-"):
            fills.append(asset(release, "summary.json"))
        elif tag.startswith("blinq-cdb-staged-stats-evidence-"):
            staged.append((staged_provider(tag), asset(release, "batch.json")))
        elif tag.startswith("blinq-matchstat-raw-"):
            raws.append(asset(release, "report.json"))
    report = build(day, day_runs(day), fills, staged, raws, nightly, tda)
    fresh = set(report["problems"])
    if day.weekday() != 6:  # Monday's run covers Sunday and repeats everything still open.
        fresh -= previous(day - timedelta(days=1))
    if not args.no_archive:
        archive(report)
    text = render(report, fresh)
    print(text)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(text)
    if fresh:
        for item in sorted(fresh):
            print(f"::error title=BlinQ API::{item}")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
