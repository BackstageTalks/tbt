"""Read-only inventory and impact classifier. Inputs are local exports, no dispatch or deletion."""
from collections import Counter, defaultdict
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def inventory(root, runs, history=None):
    history = history or {}
    files = sorted((root / ".github/workflows").glob("*.y*ml"))
    names = {p.name for p in files}
    calls = defaultdict(set)
    if names:
        refs = subprocess.run(["git", "grep", "-n", "-I", "-E", r"[.]ya?ml", "--", ".github", "scripts", "api", "web"],
                              cwd=root, capture_output=True, check=False)
        if refs.returncode not in (0, 1):
            raise RuntimeError("unavailable dependency index")
        for record in refs.stdout.decode("utf-8", errors="replace").splitlines():
            source, _, line = record.partition(":")
            for name in set(re.findall(r"[\w.-]+\.ya?ml\b", line)) & names:
                if Path(source).name != name:
                    calls[name].add(source)
    for p in files:
        text = p.read_text(encoding="utf-8")
        found = [row for row in runs if row[1] == ".github/workflows/" + p.name]
        events = sorted({row[4] for row in found})
        yield {"workflow": p.name, "last": max((row[2] for row in found), default=history.get(p.name)),
               "observed_events": events, "runs": len(found),
               "status": "observed" if found else "manual_or_external" if "workflow_dispatch" in text else "review",
               "reusable": bool(re.search(r"(?m)^\s*workflow_call:", text)),
               "uses": sorted(set(re.findall(r"(?m)^\s*(?:-\s*)?uses:\s*([^\s@]+)",text))),
               "references": sorted(calls[p.name])}


def readback_lines(run, attempt, lines):
    """Use only the verified worker output, never echoed commands."""
    for line in lines:
        match = re.fullmatch(r"(?:.*?\d{4}-\d\d-\d\dT[0-9:.]+Z )?BLINQ_SERVING_READBACK (\{.*\})", line.rstrip())
        if match:
            value = json.loads(match[1])
            yield {**value, "run": str(run), "attempt": str(attempt)}


def impact(receipts, deliveries):
    """Only independent, matching readbacks count. Later success alone proves nothing."""
    index = defaultdict(list)
    for proof in deliveries:
        index[(proof["run"], proof["attempt"])].append(proof)
    attempts = Counter((r["run"], r["attempt"]) for r in receipts)
    for receipt in receipts:
        key = receipt["run"], receipt["attempt"]
        matches = index[key]
        problems = set(receipt.get("issues", []))
        if attempts[key] != 1:
            problems.add("duplicate_receipt")
        if receipt.get("stage") != "prepared" or receipt.get("schema") != 1:
            problems.add("invalid_receipt")
        if receipt.get("source") not in ("admin", "response"):
            problems.add("degraded_settings")
        if len(matches) != 1:
            problems.add("missing_delivery" if not matches else "ambiguous_delivery")
        else:
            proof = matches[0]
            # Feed SHA binds all sections. Do not equate serving with a sent notification.
            if proof.get("status") != "verified" or proof.get("stale") is not False:
                problems.add("unverified_serving")
            if (not receipt.get("target_offer_day")
                    or receipt.get("target_offer_day") != proof.get("target_offer_day")):
                problems.add("target_day_mismatch")
            if (not re.fullmatch(r"[a-f0-9]{64}", receipt.get("file_sha256", ""))
                    or receipt.get("file_sha256") != proof.get("file_sha256")):
                problems.add("delivery_mismatch")
        yield {"run": key[0], "attempt": key[1], "issues": sorted(problems), "confirmed": not problems}
    for run, attempt in sorted(set(index) - set(attempts)):
        yield {"run": run, "attempt": attempt, "issues": ["missing_receipt"], "confirmed": False}


def failures(runs):
    result = Counter()
    seen, versions = set(), set()
    for run, path, created, status, event, attempt, sha in sorted(runs, key=lambda a:a[2], reverse=True):
        if status == "success":
            seen.add(path)
            versions.add((path,sha))
        elif status == "failure":
            state = "same_sha" if (path,sha) in versions else "other_sha" if path in seen else "no_later_success"
            result[state] += 1
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("runs", type=Path, help="JSON repo -> [id,path,UTC,status,event,attempt,sha] rows")
    cli.add_argument("--history", type=Path, help="JSON filename -> last observed UTC before the window")
    cli.add_argument("--receipts", type=Path)
    cli.add_argument("--deliveries", type=Path)
    cli.add_argument("--readback", nargs=3, action="append", metavar=("RUN","ATTEMPT","LOG"))
    args = cli.parse_args()
    runs = json.loads(args.runs.read_bytes())
    history = json.loads(args.history.read_bytes()) if args.history else {}
    output = {"inventory":list(inventory(ROOT, runs["tbt"], history)),
              "failure_followup":{repo:failures(rows) for repo,rows in runs.items()}}
    if args.receipts:
        proofs = json.loads(args.deliveries.read_bytes()) if args.deliveries else []
        for run, attempt, log in args.readback or []:
            proofs.extend(readback_lines(run, attempt, Path(log).read_text(encoding="utf-8").splitlines()))
        output["impact"] = list(impact(json.loads(args.receipts.read_bytes()), proofs))
    print(json.dumps(output, sort_keys=True))
