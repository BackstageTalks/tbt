"""Run-scoped private transfer of the offer and only its players' history."""
import gzip
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from tbt.schemas import MatchRecord


def blob():
    from azure.storage.blob import BlobServiceClient
    from azure.core.exceptions import ResourceExistsError
    connection = (os.getenv("BLINQ_POINT_HANDOFF_STORAGE")
                  or os.getenv("BLINQ_MEDIA_STORAGE_CONNECTION_STRING")
                  or os.environ["BLINQ_STORAGE_CONNECTION_STRING"])
    container = BlobServiceClient.from_connection_string(connection).get_container_client("point-model-shadow")
    try:
        container.create_container()
    except ResourceExistsError:
        pass
    return container.get_blob_client(f"handoffs/{os.environ['GITHUB_RUN_ID']}/{os.environ['POINT_INPUT_ATTEMPT']}.jsonl.gz")


def stage(upcoming, predictions, history, sg, weather, digest):
    from tbt.models.point_model import competition
    from zoneinfo import ZoneInfo
    output_path = os.getenv("GITHUB_OUTPUT")
    attempt = os.getenv("POINT_INPUT_ATTEMPT", "")
    if output_path and not re.fullmatch(r"[1-9][0-9]*", attempt):
        raise ValueError("Point shadow handoff requires a valid workflow run attempt")
    zone = ZoneInfo("Europe/Bratislava")
    now = datetime.now(timezone.utc)
    wanted = {r["id"] for r in predictions}
    fixtures = [m for m in upcoming if m.match_id in wanted
                and competition(m) in {"ATP", "WTA", "Challenger", "WTA 125"}
                and m.scheduled_at > now and (m.scheduled_at.astimezone(zone).date()
                - now.astimezone(zone).date()).days <= 1]
    players = {p for m in fixtures for p in (m.player1_id, m.player2_id)}
    ids = {m.match_id for m in fixtures}
    rows = [{"id": row["id"], "event_id": row["event_id"], "scheduled_at": row["scheduled_at"],
             "created_at": row["created_at"], "player1": {"id": row["player1"]["id"],
             "probability": row["player1"]["probability"]}, "player2": {"id": row["player2"]["id"]}}
            for row in predictions if row["id"] in ids]
    events = {row["event_id"] for row in rows}
    if sg:
        offer, fresh, primary, alternatives, floors = sg
        sg = ([r for r in offer if r.get("event_id") in events],
              [r for r in fresh if r.get("event_id") in events],
              {k: v for k, v in primary.items() if k in events},
              {k: v for k, v in alternatives.items() if k in events}, floors)
        print("BLINQ_SG_HANDOFF " + json.dumps({
            m: {"offered": sum(row.get("market") == m for row in offer),
                "matched_event": sum(row.get("market") == m for row in sg[0])}
            for m in ("sets", "games")
        }))
    header = {"fixtures": [m.to_storage_dict() for m in fixtures],
              "predictions": rows,
              "sg": sg, "weather": weather, "digest": digest}
    with TemporaryDirectory() as directory:
        path = Path(directory) / "input.gz"
        with gzip.open(path, "wt", encoding="utf-8", compresslevel=1) as stream:
            stream.write(json.dumps(header, allow_nan=False) + "\n")
            for m in history:
                if (now.year - 3 <= m.scheduled_at.year and m.scheduled_at < now
                        and (m.player1_id in players or m.player2_id in players)):
                    stream.write(json.dumps(m.to_storage_dict(), allow_nan=False) + "\n")
        with path.open("rb") as source:
            blob().upload_blob(source, overwrite=True)
    # A memory-gated or failed producer must not schedule a consumer that can
    # only look up a nonexistent blob. Do not claim readiness before upload.
    if output_path:
        with Path(output_path).open("a", encoding="utf-8") as output:
            output.write(f"point_input_attempt={attempt}\n")


def record(data):
    data["scheduled_at"] = datetime.fromisoformat(data["scheduled_at"])
    return MatchRecord(**data)


def read_history(path, cutoff):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        next(stream)
        for line in stream:
            match = record(json.loads(line))
            if match.scheduled_at < cutoff:
                yield match


def run():
    from build_point_model_shadow import capture_morning
    with TemporaryDirectory() as directory:
        path = Path(directory) / "input.gz"
        with path.open("wb") as stream:
            blob().download_blob().readinto(stream)
        with gzip.open(path, "rt", encoding="utf-8") as stream:
            header = json.loads(next(stream))
        return capture_morning([record(r) for r in header["fixtures"]], header["predictions"],
                               None, path, header["sg"], header["weather"],
                               verified_digest=header["digest"])


if __name__ == "__main__":
    print(json.dumps(run()))
