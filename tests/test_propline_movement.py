from datetime import datetime, timezone

from tbt.services.propline_movement import american_to_decimal, build_series, match_rows, movement_for


def _snap():
    t1, t2 = "2026-12-14T08:00:00+00:00", "2026-12-14T09:00:00+00:00"
    return {"events": {"1": {"home_team": "Ana Kos", "away_team": "Eva Mala",
                             "commence_time": "2026-12-14T12:00:00Z"}},
            "base": [["1", "pinnacle", "h2h", "Ana Kos", None, -150, t1],
                     ["1", "pinnacle", "h2h", "Eva Mala", None, 130, t1]],
            "changes": [["1", "pinnacle", "h2h", "Ana Kos", None, -200, t2],
                        ["1", "pinnacle", "h2h", "Eva Mala", None, 170, t2],
                        ["1", "pinnacle", "h2h", "Ana Kos", None, -300, "2026-12-14T12:30:00+00:00"]]}


def test_american_to_decimal():
    assert american_to_decimal(150) == 2.5
    assert american_to_decimal(-200) == 1.5
    assert american_to_decimal(None) is None


def test_movement_attached_before_cutoff_only():
    events = build_series([_snap()])
    row = {"player1": {"id": "a", "name": "Ana Kos"}, "player2": {"id": "b", "name": "Eva Mala"},
           "winner_id": "a", "scheduled_at": "2026-12-14T12:00:00+00:00"}
    matched = match_rows([row], events)
    assert matched[id(row)] == "1"
    mv = movement_for(row, events["1"])
    assert mv["bookmaker"] == "pinnacle"
    assert len(mv["history"]) == 2  # 12:30 quote is after the start
    assert mv["pick_open_odds"] == round(1 + 100 / 150, 4)
    assert mv["pick_latest_odds"] == 1.5
    assert mv["pick_change_pct"] < 0


def test_ambiguous_or_far_events_are_not_matched():
    events = build_series([_snap()])
    row = {"player1": {"id": "a", "name": "Ana Kos"}, "player2": {"id": "b", "name": "Eva Mala"},
           "scheduled_at": "2026-12-15T12:00:00+00:00"}
    assert match_rows([row], events) == {}


def test_withdrawn_quote_clears_side_and_provider_start_tightens_cutoff():
    snap = _snap()
    snap["events"]["1"]["commence_time"] = "2026-12-14T08:30:00Z"  # provider starts earlier
    snap["changes"].insert(0, ["1", "pinnacle", "h2h", "Eva Mala", None, None, "2026-12-14T08:10:00+00:00"])
    events = build_series([snap])
    row = {"player1": {"id": "a", "name": "Ana Kos"}, "player2": {"id": "b", "name": "Eva Mala"},
           "winner_id": "a", "scheduled_at": "2026-12-14T09:30:00+00:00", "event_id": "e1"}
    mv = movement_for(row, events["1"])
    # 08:00 point only: Eva withdrawn at 08:10, 09:00 change is after provider start 08:30
    assert [h["captured_at"] for h in mv["history"]] == ["2026-12-14T08:00:00+00:00"]
    assert mv["provider"] == "propline_snapshot" and "source_updated_at" not in mv["history"][0]


def test_baseline_absence_withdraws_and_book_choice_uses_prestart_points():
    first = _snap()
    first["started_at_utc"] = "2026-12-14T08:00:00+00:00"
    first["changes"] = []
    second = {"started_at_utc": "2026-12-14T09:00:00+00:00", "events": first["events"],
              "base": [["1", "pinnacle", "h2h", "Ana Kos", None, -200, "2026-12-14T09:00:00+00:00"]],
              "changes": []}
    events = build_series([second, first])
    eva = events["1"]["books"]["pinnacle"]["Eva Mala"]
    assert eva[-1][1] is None  # absent from the 09:00 full state
    late = {"started_at_utc": "2026-12-14T13:00:00+00:00", "events": first["events"],
            "base": [["1", "bet365", "h2h", "Ana Kos", None, -150, "2026-12-14T10:00:00+00:00"],
                     ["1", "bet365", "h2h", "Eva Mala", None, 120, "2026-12-14T10:00:00+00:00"]],
            "changes": []}
    only_late_pinnacle = {"started_at_utc": "2026-12-14T07:00:00+00:00", "events": first["events"],
                          "base": [["1", "pinnacle", "h2h", "Ana Kos", None, -150, "2026-12-14T12:30:00+00:00"],
                                   ["1", "pinnacle", "h2h", "Eva Mala", None, 120, "2026-12-14T12:30:00+00:00"]],
                          "changes": []}
    ev = build_series([only_late_pinnacle, late])
    row = {"player1": {"id": "a", "name": "Ana Kos"}, "player2": {"id": "b", "name": "Eva Mala"},
           "winner_id": "a", "scheduled_at": "2026-12-14T12:00:00+00:00"}
    assert movement_for(row, ev["1"])["bookmaker"] == "bet365"


def test_snapshots_come_from_one_git_fetch_and_fall_back_to_rest(monkeypatch, tmp_path):
    import gzip
    import json
    import subprocess
    from tbt.services import propline_movement as pm

    source = tmp_path / "source"
    day = source / pm.ROOT / "2026-12-22"
    day.mkdir(parents=True)
    (day / "10-1.json.gz").write_bytes(gzip.compress(json.dumps({"started_at_utc": "a"}).encode()))
    old = source / pm.ROOT / "2026-12-01"
    old.mkdir()
    (old / "10-1.json.gz").write_bytes(gzip.compress(b'{"started_at_utc": "old"}'))
    for args in (["init", "-q"], ["config", "uploadpack.allowFilter", "true"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(source), *args], check=True)
    real, seen = subprocess.run, []

    def run(args, **kw):
        seen.append(args)
        return real([a.replace("https://github.com/o/r", source.as_uri()) for a in args], **kw)

    monkeypatch.setattr(pm.subprocess, "run", run)
    monkeypatch.setattr(pm, "_github_get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("REST used")))
    assert pm.load_snapshots("o/r", "secret-token", ["2026-12-22", "2026-12-21"]) == [{"started_at_utc": "a"}]
    assert "secret-token" not in str(seen)

    def broken(args, **kw):
        raise subprocess.CalledProcessError(128, args)

    monkeypatch.setattr(pm.subprocess, "run", broken)
    blob = (day / "10-1.json.gz").read_bytes()
    monkeypatch.setattr(pm, "_github_get", lambda repo, path, token, raw: blob if raw else [{"name": "10-1.json.gz"}])
    assert pm.load_snapshots("o/r", "secret-token", ["2026-12-22"]) == [{"started_at_utc": "a"}]
