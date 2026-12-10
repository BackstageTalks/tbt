"""Replay seven days of completed doubles fixtures; archived odds are descriptive."""
from datetime import datetime, timedelta, timezone
import argparse
import gzip
import json
from pathlib import Path
from zipfile import ZipFile
from unittest.mock import patch

from _bootstrap import ROOT
from audit_df_opening_bands import opening_band
from tbt.schemas import MatchRecord
from tbt.services import doubles_selection


def fixture(row):
    return MatchRecord(
        match_id=row["event_id"], tour=row["tour"], scheduled_at=datetime.fromisoformat(row["scheduled_at"]),
        player1_id=row["player1_id"], player2_id=row["player2_id"],
        player1_name=row["player1_name"], player2_name=row["player2_name"], surface=row["surface"],
        tournament=row["tournament"], round_name=row["round_name"],
        provider_payload={"id": row["event_id"], "homeTeam": {"players": row["player1_members"]},
                          "awayTeam": {"players": row["player2_members"]}},
    )


def replay(history_path, archive, end):
    rows = json.loads(history_path.read_text(encoding="utf-8"))["matches"]
    summary = []
    with ZipFile(archive) as source:
        for offset in range(6, -1, -1):
            start = end - timedelta(days=offset)
            day = start.date().isoformat()
            cohort = [r for r in rows if r["scheduled_at"][:10] == day]
            prior = [r for r in rows if r["scheduled_at"][:10] < day]
            fixtures = [fixture(r) for r in cohort]
            clock = start - timedelta(microseconds=1)
            outcomes = {r["event_id"]: str(r["winner_id"]) for r in cohort}
            predicted, report = doubles_selection.build_predictions(prior, fixtures, now=clock)
            scores = {}
            for variant, settings in (("current", {}), ("without_history", {"MIN_PAIR_MATCHES": 0, "MIN_MEMBER_MATCHES": 0}),
                                      ("without_depth", {"MIN_DATA_DEPTH": 0})):
                forecasts = predicted
                if settings:
                    with patch.multiple(doubles_selection, **settings):
                        forecasts, _ = doubles_selection.build_predictions(prior, fixtures, now=clock)
                errors = [(r["player1"]["probability"] - (outcomes[r["event_id"]] == r["player1"]["id"])) ** 2
                          for r in forecasts if outcomes.get(r["event_id"]) in (r["player1"]["id"], r["player2"]["id"])]
                scores[variant] = {"n": len(errors), "squared_error": sum(errors)}
            rejects = report["rejected"]
            entry = {"scores": scores, "day": day, "fixtures": len(cohort),
                     "history_gate": rejects.get("history_gate", 0), "identity": rejects.get("identity", 0),
                     "members": rejects.get("members", 0), "history": rejects.get("history", 0),
                     "depth": rejects.get("depth", 0), "predicted": len(predicted), "priced_in_archive": None}
            filename = day + ".json.gz"
            if filename in source.namelist():
                odds = json.loads(gzip.decompress(source.read(filename))).get("odds", {})
                entry["priced_in_archive"] = sum(opening_band(odds.get(p["event_id"]) or {}) is not None
                                                 for p in predicted)
            summary.append(entry)
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history", type=Path)
    parser.add_argument("archive", type=Path)
    parser.add_argument("end_day", help="Last complete UTC day, YYYY-MM-DD")
    args = parser.parse_args()
    end = datetime.strptime(args.end_day, "%Y-%m-%d").replace(tzinfo=timezone.utc)
    print(json.dumps(replay(args.history, args.archive, end)))
