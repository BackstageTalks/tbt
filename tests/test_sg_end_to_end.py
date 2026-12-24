"""One non-ITF match from the real selector to the stored capture and the morning count.

Only the network is replaced: the Slovak board, the transfer blob and the private snapshot.
"""
import gzip
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock
from urllib.error import HTTPError

import pytest

import health_morning as health
import pipeline
import point_shadow_blob as store
import point_shadow_job as job
import tbt.services.sg_selection as sg
from pulse_sk_offer import compact, offer_totals, price_totals
from tbt.models import point_anchor
from tbt.schemas import MatchRecord

UTC = timezone.utc


def played(key, when, a, b, sets, games):
    return MatchRecord(match_id=key, tour="atp", scheduled_at=when, player1_id=a, player1_name=a,
                       player2_id=b, player2_name=b, winner_id=a, status="finished", surface="hard",
                       best_of=3, tournament="History", tournament_level="ATP 250",
                       stats={"total_sets": sets, "total_games": games,
                              "p1_sets_won": 2, "p2_sets_won": sets - 2})


@pytest.mark.parametrize("pause", ["sk", "true"])
def test_selected_sets_and_games_are_stored_and_counted(monkeypatch, tmp_path, capsys, pause):
    monkeypatch.setattr(sg, "GAMES_MISMATCH", (0.0, 1.0, 0.0, 0.0, 0.0))
    monkeypatch.setattr(sg, "LONG_MISMATCH", (0.0, 1.0, 0.0, 0.0, 0.0))
    for name in ("BLINQ_POINT_MODEL_SHADOW", "BLINQ_POINT_SG_SHADOW"):
        monkeypatch.setenv(name, "true")
    for name in ("TBT_SETS_SUSPENDED", "TBT_GAMES_SUSPENDED"):
        monkeypatch.setenv(name, pause)
    monkeypatch.setenv("GITHUB_OUTPUT", str(tmp_path / "output"))
    monkeypatch.setenv("POINT_INPUT_ATTEMPT", "1")
    monkeypatch.setattr(pipeline, "_optional_allowed", lambda phase: True)

    now = datetime.now(UTC)
    start = now + timedelta(hours=4)
    fixture = MatchRecord("future", "atp", start, "A", "Alpha", "B", "Beta", surface="hard", best_of=3,
                          tournament="Future Open", tournament_level="ATP 250", status="notstarted", provider_payload={"id": 999})
    row = {"id": "future", "event_id": "999", "scheduled_at": start.isoformat(), "created_at": now.isoformat(),
           "tour": "ATP", "tournament": "Future Open", "competition": "ATP 250", "surface": "hard", "best_of": 3,
           "best_of_source": "provider", "player1": {"id": "A", "name": "Alpha", "probability": .52},
           "player2": {"id": "B", "name": "Beta", "probability": .48}, "winner_id": "A", "data_depth": .8}
    history = []
    for i in range(12):
        when = now - timedelta(days=20 + i * 8)
        history += [played(f"a{i}", when, "A", f"X{i}", 3, 31), played(f"b{i}", when, "B", f"Y{i}", 3, 30)]
    history += [played(f"z{i}", now - timedelta(days=30 + i * 3), f"P{i}", f"Q{i}", 2, 19) for i in range(60)]

    # The Slovak board, exactly as the collector stores it.
    raw = {"eventId": "external", "home": "Alpha", "away": "Beta", "startTime": start.isoformat(),
           "updatedAt": now.isoformat(), "markets": [
               {"canonicalMarket": "TOTAL_" + metric, "period": "FULL_TIME", "isActive": True, "marketId": metric,
                "selections": [{"canonicalOutcome": side, "line": line, "odds": price, "isActive": True}
                               for side, price in (("OVER", 1.8), ("UNDER", 1.9))]}
               for metric, line in (("SETS", 2.5), ("GAMES", 22.5))]}
    event, = compact("nike-sk", [raw], now)
    links = {"999": [(event, {0: 0, 1: 1})]}
    markets, lines = {}, {}
    offer_totals(links, markets, lines)
    live, report = sg.select_sg_picks(history, [row], now=now, available_markets_by_event=markets,
                                      bookmaker_lines_by_event=lines)
    assert not live and report["candidate_cards"] == {"sets": 1, "games": 1}
    rows, priced = price_totals(live + report["shadow_only_candidates"], links, datetime.now(UTC))
    assert priced == {"priced": 2}

    transfer = tmp_path / "transfer"
    blob = MagicMock()
    blob.upload_blob.side_effect = lambda source, **_: transfer.write_bytes(source.read())
    blob.download_blob.return_value.readinto.side_effect = lambda out: out.write(transfer.read_bytes())
    monkeypatch.setattr(job, "blob", lambda: blob)
    champion = tmp_path / "model"
    champion.write_bytes(b"champion")
    from hashlib import sha256
    import build_point_model_shadow as builder
    digest = sha256(b"champion").hexdigest()
    monkeypatch.setattr(point_anchor, "MODEL_SHA", digest)
    monkeypatch.setattr(builder, "MODEL_SHA", digest)
    floors = {**report["adaptive_confidence_floor"], **report["shadow_confidence_floor"]}
    pipeline._point_shadow_after_offer([fixture], [row], [], champion, champion, history,
                                       (rows, rows, {}, {}, floors), {}, links)
    assert "point_input_attempt=1" in (tmp_path / "output").read_text()

    saved = {}

    def http(request, timeout):
        if isinstance(request, str):
            if not saved:
                raise HTTPError(request, 404, "", {}, None)
            answer = MagicMock(headers={"ETag": "tag"})
            answer.read.return_value = saved["body"]
        else:
            saved["body"], answer = request.data, MagicMock()
        answer.__enter__.return_value = answer
        return answer

    monkeypatch.setenv("BLINQ_POINT_BLOB_WRITE_URL", "https://example.invalid/w")
    monkeypatch.setenv("BLINQ_POINT_BLOB_READ_URL", "https://example.invalid/r")
    monkeypatch.setattr(store, "urlopen", http)
    assert job.run()["computed_before_start"] == 1
    card = json.loads(gzip.decompress(saved["body"]))["cards"]["future"]
    assert {m: r["bookmaker"] for m, r in card["sg_shadow"].items()} == {"sets": "Niké", "games": "Niké"}
    log = capsys.readouterr().out
    assert "point_model_shadow_failed" not in log and "Alpha" not in log
    freeze = json.loads(next(l for l in log.splitlines() if l.startswith("BLINQ_SG_FREEZE ")).split(" ", 1)[1])
    assert {m: (c["offered"], c["prepared"]) for m, c in freeze.items()} == {"sets": (1, 1), "games": (1, 1)}

    # The next morning's health check reads the same stored snapshot.
    health.shadow_findings(now + timedelta(days=1))
    daily = json.loads(capsys.readouterr().out.split(" ", 1)[1])["daily"]
    assert sum(d["sets"] for d in daily.values()) == sum(d["games"] for d in daily.values()) == 1
