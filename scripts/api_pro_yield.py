"""Bounded API PRO feedback from private immutable CDB fill receipts."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from tbt.providers.quota_clock import history_window
from tbt.services.statistics_gapfill import MODEL_INPUT_FIELDS
from tbt.tour_scope import match_is_itf_like

FIELDS = frozenset(MODEL_INPUT_FIELDS)
MIN_CALLS = 20
MIN_RUNS = 2
MAX_RUNS = 12
AGE = timedelta(days=14)
REPO = "BackstageTalks/tbt-data"


def bucket(match):
    tour = str(match.tour).lower()
    family = "itf" if match_is_itf_like(match) else "main"
    return f"{family}:{tour}"


def event(match):
    draw = "qualif" in f"{match.tournament} {match.round_name}".lower()
    key = [bucket(match), match.scheduled_at.year, str(match.tournament_id or match.tournament), draw]
    return sha256(json.dumps(key).encode()).hexdigest()[:24]


def natural(n):
    return type(n) is int and n >= 0


def validated(summary, proof):
    """Only learn when all model additions reconcile with independent NULL-only readback."""
    data = summary["api_pro"]
    fields = summary["persisted_new_values_by_field"]
    count = proof["persisted_new_statistic_values"]
    if (not natural(count) or fields != proof["persisted_new_values_by_field"]
            or not natural(proof["repeat_new_values"]) or summary["lane"] != "auto" or summary.get("collection_error")
            or proof["status"] != ("VERIFIED" if count else "VERIFIED_NO_NEW_FIELDS")
            or proof["repeat_new_values"] != 0 or not natural(data["version"]) or data["version"] != 1
            or data["phase"] not in ("day", "night") or not isinstance(fields, dict)
            or not all(natural(n) for n in proof["persisted_new_values_by_field"].values())
            or not all(natural(n) for n in fields.values()) or sum(fields.values()) != count):
        raise ValueError("unverified")
    calls = summary["used_calls"]
    costs = [summary.get(name, 0) for name in ("backfill_requests", "rescan_requests")]
    if not all(natural(n) for n in costs):
        raise ValueError("invalid calendar cost")
    calendar = sum(costs)
    if not natural(calls) or not natural(calendar) or not 0 <= calendar <= calls <= 14500:
        raise ValueError("invalid spend")
    paid = gained = 0
    for key, row in data["events"].items():
        if not re.fullmatch(r"(?:main|itf):[a-z0-9_-]+:[0-9a-f]{24}", key):
            raise ValueError("invalid event")
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("invalid event shape")
        attempts, wins = row
        if not natural(attempts) or not attempts or not natural(wins) or wins > attempts * len(FIELDS):
            raise ValueError("invalid sample")
        paid += attempts
        gained += wins
    if (not natural(data["local"]) or paid != calls - calendar
            or not natural(data["statistics_calls"]) or not natural(data["paid_model_fields"])
            or data["statistics_calls"] != paid or data["paid_model_fields"] != gained
            or gained + data["local"] != sum(fields.get(k, 0) for k in FIELDS)):
        raise ValueError("unreconciled")
    return data


def fetch(now):
    # No provider traffic. Only fixed private repo, immutable releases and digest-checked assets.
    def api(path, accept):
        return subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}", "-H", f"Accept: {accept}"],
                                       timeout=6, stderr=subprocess.DEVNULL)
    releases = json.loads(api("releases?per_page=100", "application/vnd.github+json"))
    candidates = []
    for release in releases[:100]:
        tag = release["tag_name"]
        match = re.fullmatch(r"blinq-cdb-fill-auto-([0-9]+)-[0-9]+", tag)
        if not match or not release.get("immutable") or release.get("draft"):
            continue
        stamp = datetime.fromisoformat(release["published_at"].replace("Z", "+00:00"))
        if not timedelta(0) <= now - stamp <= AGE:
            continue
        candidates.append((stamp, match[1], release["assets"]))

    # Publication time only reserves download slots. A late receipt can cross
    # a boundary, so only the verified payload determines its learning phase.
    seen, selected, overflow = set(), [], []
    slots = Counter()
    for stamp, run_id, assets in sorted(candidates, key=lambda row: row[0], reverse=True):
        if run_id in seen:
            continue
        seen.add(run_id)
        window = "night" if history_window(stamp) == "night" else "other"
        queue = selected if slots[window] < MAX_RUNS // 2 else overflow
        queue.append((stamp, run_id, assets))
        slots[window] += 1
    selected.extend(overflow[:MAX_RUNS - len(selected)])
    selected.sort(key=lambda row: row[0], reverse=True)

    def read(item):
        _stamp, run_id, assets = item
        def get(name):
            asset = next(a for a in assets if a["name"] == name)
            if asset["size"] > 2_000_000:
                raise ValueError("oversized")
            raw = api(f"releases/assets/{int(asset['id'])}", "application/octet-stream")
            if "sha256:" + sha256(raw).hexdigest() != asset["digest"]:
                raise ValueError("digest")
            return json.loads(raw)
        try:
            summary = get("summary.json")
            if "api_pro" not in summary:
                return None
            data = validated(summary, get("statistics_readback.json"))
            calendar = []
            attempts = summary.get("backfill_requests", 0)
            found = summary.get("backfill_new_matches")
            days = summary.get("backfill_days")
            if (attempts and natural(found) and natural(days) and days > 0
                    and not summary.get("backfill_provider_error") and not summary.get("budget_stopped")):
                calendar = [attempts, found]
            return [run_id, data["phase"], data["events"], calendar]
        except (KeyError, ValueError, TypeError, AttributeError, StopIteration, subprocess.SubprocessError):
            print("::warning::Skipped unusable API PRO receipt", file=sys.stderr)
            return None

    with ThreadPoolExecutor(max_workers=3) as pool:
        return [sample for sample in pool.map(read, selected) if sample]


class YieldPolicy:
    def __init__(self, phase, players, samples=()):
        self.phase, self.players = phase, players
        self.observed = defaultdict(Counter)
        self.run_ids = defaultdict(set)
        self.local = 0
        self.events = defaultdict(lambda: [0, 0])
        self.runs = len(samples)
        self.calendar = []
        for run_id, period, events, calendar in samples:
            if phase == period and calendar:
                self.calendar.append(calendar)
            for key, (calls, gains) in events.items():
                family, identity = key.rsplit(":", 1)
                # Pool event evidence across windows, but learn tour shares per window.
                for target in ([identity, family] if phase == period else [identity]):
                    self.observed[target].update(calls=calls, gains=gains)
                    self.run_ids[target].add(run_id)

    def trial_days(self, default):
        # Give the next run a chance to discover a productive date, but
        # halve the initial dry scan after two fruitless paid blocks.
        recent = self.calendar[:2]
        if (len(recent) == 2 and sum(c for c, _ in recent) >= 60
                and all(found == 0 for _, found in recent)):
            return max(1, default // 2)
        return default

    def weight(self, family):
        counts = self.observed.get(family)
        if not counts or counts["calls"] < MIN_CALLS or len(self.run_ids[family]) < MIN_RUNS:
            return 1
        # Bounded movement keeps both tours exploring even after a poor sample.
        rate = counts["gains"] / counts["calls"]
        return min(1.25, .75 + rate / 4)

    def priority(self, match):
        active = bool({str(match.player1_id), str(match.player2_id)} & self.players)
        return (not active, -self.weight(event(match)) if self.runs else -1)

    def record(self, match, before, calls):
        gains = sum(before.get(k) is None and (match.stats or {}).get(k) is not None for k in FIELDS)
        if not calls:
            self.local += gains
            return
        row = self.events[f"{bucket(match)}:{event(match)}"]
        row[0] += calls
        row[1] += gains

    def report(self, total):
        calls = sum(r[0] for r in self.events.values())
        gains = sum(r[1] for r in self.events.values())
        return dict(version=1, phase=self.phase, runs=self.runs, events=dict(self.events),
                    local=self.local, paid_model_fields=gains, statistics_calls=calls,
                    fields_per_100_statistics_calls=round(100*gains/calls, 3) if calls else None,
                    fields_per_100_total_calls=round(100*gains/total, 3) if total else None,
                    weights={k: self.weight(k) for k in sorted(self.observed) if ":" in k})


def load(phase, players):
    try:
        samples = json.loads(Path(os.environ["CDB_YIELD_INPUT"]).read_text())
        return YieldPolicy(phase, players, samples)
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return YieldPolicy(phase, players)


if __name__ == "__main__":
    print(json.dumps(fetch(datetime.now(timezone.utc))))
