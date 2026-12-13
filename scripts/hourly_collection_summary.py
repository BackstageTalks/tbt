import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from _bootstrap import ROOT  # noqa: F401
from tbt.services.hourly_collection import build_run, publish_run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=".cache/tbt/history", type=Path)
    args = parser.parse_args()
    args.dir.mkdir(parents=True, exist_ok=True)
    report = build_run(
        args.dir, os.environ["GITHUB_RUN_ID"], os.environ["GITHUB_RUN_ATTEMPT"],
        datetime.now(timezone.utc), os.getenv("FALLBACK_EXPECTED") == "true",
        primary_mode="extras" if os.getenv("MODE") == "extras" else "statistics",
    )
    path = args.dir / "hourly_collection_summary.json"
    # Actions runs and uploaded artifacts are not private. Keep any match keys,
    # source details and cohort state solely in the existing private Admin store.
    count_fields = ("attempts", "verified_attempts", "incomplete_runs",
                    "statistics_paid_fields_per_1000", "extras_markers_per_1000_extras_attempts")
    summary = {key: report["totals"][key] for key in count_fields}
    path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({"hourly_collection_summary": summary}, sort_keys=True), flush=True)
    publish_run(report)
    try:
        from tbt.providers.quota_sample import stage_gain
        stage_gain(report)
    except Exception:
        pass  # This optional projection cannot invalidate a published run.


if __name__ == "__main__":
    main()
