"""Private, fast-forward-only checkpoints for disposable Actions runners."""
import json
import hashlib
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Europe/Bratislava")
REF = "refs/heads/tennis-state-v1"


class Journal:
    def __init__(self, path):
        self.path = path
        self.failed = True
        self.head = self.git("rev-parse", "HEAD")
        if self.git("status", "--porcelain") or self.remote() != self.head:
            raise RuntimeError("stale checkout")
        if any(line.startswith(("120000", "160000")) for line in
               self.git("ls-tree", "-r", "HEAD", "tennis").splitlines()):
            raise RuntimeError("invalid state tree")
        self.root = path / "tennis"
        self.plan = json.loads((self.root / "plan.json").read_text())
        if self.plan["version"] != 1:
            raise ValueError("state version")
        if json.loads((self.root / "integrity.json").read_text()) != self.inventory():
            raise ValueError("state missing or changed")
        self.root.chmod(0o700)
        self.failed = False

    def inventory(self):
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                for p in self.root.iterdir() if p.is_file()
                and p.name not in ("plan.json", "integrity.json") and not p.name.endswith(".lock")}

    def git(self, *args):
        return subprocess.run(["git", "-c", "core.hooksPath=/dev/null",
              "-c", "credential.helper=!gh auth git-credential", *args],
              cwd=self.path, capture_output=True, check=True, timeout=90,
              text=True).stdout.strip()

    def remote(self):
        return self.git("ls-remote", "--exit-code", "origin", REF).split()[0]

    def save(self):
        if self.failed:
            raise RuntimeError("checkpoint failed")
        self.failed = True
        (self.root / "integrity.json").write_text(json.dumps(self.inventory(), sort_keys=True))
        self.git("add", "-f", "--", "tennis", ":(exclude)tennis/*.lock")
        if self.git("diff", "--cached", "--name-only"):
            self.git("-c", "user.name=BlinQ Actions", "-c", "user.email=actions@users.noreply.github.com",
                     "commit", "-qm", "Tennis checkpoint " + os.environ["GITHUB_RUN_ID"])
            if self.remote() != self.head:
                raise RuntimeError("concurrent state change")
            self.git("push", "origin", "HEAD:" + REF)
            self.head = self.git("rev-parse", "HEAD")
        if self.remote() != self.head:
            raise RuntimeError("unconfirmed checkpoint")
        self.failed = False


def apply_balances(plan, readings, now, providers):
    """Never use a displayed balance as permission or transfer it across accounts."""
    for provider in providers:
        prefix, pool = {"raptor": ("RAPIDAPI_KEY","raptor"), "abstract": ("ASH","ash"),
                        "tda": ("TDA","tdb")}[provider]
        for key, entry in plan.get(provider, {}).items():
            try:
                reading = readings[pool + key.removeprefix(prefix).removeprefix("_")]
                expiry = datetime.fromisoformat(entry["reset"])
                left = reading["left"]
                if (type(left) is not int or left < 0 or reading["reset"] != int(expiry.timestamp())
                        or not 0 <= now.timestamp() - reading["observed"] <= 3600):
                    raise ValueError("unverified reading")
                entry["daily_cap"] = min(entry["daily_cap"], left)
            except (KeyError, TypeError, ValueError):
                entry["authorized"] = False


def admin_balances():
    import httpx
    token = os.environ["BLINQ_SHARED_API_BUDGET_TOKEN"].strip()
    if not token:
        raise ValueError("missing worker token")
    result = httpx.get("https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/internal/tennis-balances",
                       headers={"X-Blinq-Worker-Token":token}, timeout=15, follow_redirects=False)
    result.raise_for_status()
    readings = result.json()["accounts"]
    if not isinstance(readings, dict):
        raise ValueError("invalid readings")
    return readings


def grant(entry, now):
    # Exclusive allowance net of external usage, immutable until this reset.
    expiry = datetime.fromisoformat(entry["reset"])
    n = entry["allocated"]
    cap = entry["daily_cap"]
    if (entry["authorized"] is not True or expiry.tzinfo is None
            or expiry.astimezone(timezone.utc) <= now.astimezone(timezone.utc)
            or any(type(v) is not int or v < 0 for v in (n, cap))):
        raise ValueError("invalid grant")
    return n, cap


def nightly_plan(plan, now):
    from tennis_purpose_plan import ROUTES
    items = []
    for provider in ("raptor", "abstract"):
        try:
            group = []
            entries = plan[provider]
            names = {name for (p, _), name in ROUTES.items() if p == provider}
            if not entries or not set(entries) <= names:
                raise ValueError("unknown account")
            for (p, purpose), name in ROUTES.items():
                if p != provider or name not in entries:
                    continue
                entry = entries[name]
                n, cap = grant(entry, now)
                item = dict(provider=p, purpose=purpose, batch=entry.get("batch", "history"),
                            remaining=n, subscription_limit=min(n, 1000), daily_cap=min(50, cap),
                            reset=entry["reset"], as_of=now.date().isoformat())
                if entry.get("yesterday") is True:
                    item["yesterday"] = True
                else:
                    item["queries"] = entry["queries"]
                if entry.get("gap_day") == now.date().isoformat():
                    item["verified_gaps"] = entry.get("verified_gaps", [])
                group.append(item)
            items.extend(group)
        except (KeyError, ValueError, TypeError):
            # Invalid project plan must not prevent the other provider's run.
            items.append(dict(provider=provider, purpose="invalid"))
    return items


def tda_grants(journal, now, projects):
    entries = journal.plan["tda"]
    if set(entries) != set(projects):
        raise ValueError("incomplete grants")
    day = now.date().isoformat()
    path = journal.root / "tda-days.json"
    days = json.loads(path.read_text())
    if day in days:
        raise RuntimeError("audit already reserved")
    caps, grants = {}, {}
    for key, entry in entries.items():
        n, cap = grant(entry, now)
        cycle = int(datetime.fromisoformat(entry["reset"]).timestamp())
        spent = sum(row[key]["n"] for row in days.values() if row[key]["cycle"] == cycle)
        caps[key] = min(5, cap, max(0, n-spent))
        grants[key] = dict(authorized=True, day=day, remaining=caps[key])
    return caps, grants


def audit(journal, validate):
    import tda_audit as tda
    now = datetime.now(LOCAL)
    caps, grants = tda_grants(journal, now, tda.PROJECTS)
    os.environ["TDA_APPROVED_CAPS"] = json.dumps(caps)
    os.environ["TDA_DAILY_GRANTS"] = json.dumps(grants)
    tda.run(validate=True)
    if validate:
        return
    path = journal.root / "tda-days.json"
    days = json.loads(path.read_text())
    days[now.date().isoformat()] = {
        key: dict(n=n, cycle=int(datetime.fromisoformat(journal.plan["tda"][key]["reset"]).timestamp()))
        for key, n in caps.items()}
    path.write_text(json.dumps(days, sort_keys=True))
    journal.save()
    # Entire allowance stays reserved even if cancelled before the first call.
    tda.run()


def main():
    os.umask(0o077)
    if (os.environ["GITHUB_REF"] != "refs/heads/main" or os.environ["GITHUB_RUN_ATTEMPT"] != "1"
            or os.environ["GITHUB_EVENT_NAME"] != "workflow_dispatch"):
        raise RuntimeError("invalid dispatch")
    journal = Journal(Path(os.environ["RUNNER_TEMP"]) / "state")
    apply_balances(journal.plan, admin_balances(), datetime.now(LOCAL),
                   ("tda",) if sys.argv[1] in ("validate","audit") else ("raptor","abstract"))
    if sys.argv[1] in ("validate", "audit"):
        audit(journal, sys.argv[1] == "validate")
        return
    if sys.argv[1] != "nightly":
        raise ValueError("invalid job")
    from tennis_nightly import run
    plan = nightly_plan(journal.plan, datetime.now(LOCAL))
    report = run(journal.root, plan, checkpoint=journal.save)
    if "dispatch" in report and report["dispatch"]["status"] == "failed":
        raise RuntimeError("invalid dispatch")
    saved = json.loads((journal.root / "nightly.json").read_text())
    if datetime.fromisoformat(saved["started"]).astimezone(LOCAL).date() != datetime.now(LOCAL).date():
        raise RuntimeError("stale report")
    if any(saved[p]["status"] not in ("ok", "quota", "idle") for p in ("raptor","abstract")):
        raise RuntimeError("collection incomplete")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        raise SystemExit("Private tennis job stopped: " + type(exc).__name__) from None
