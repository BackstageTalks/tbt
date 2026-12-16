from propline_aces_shadow import _merge_intraday


def _q(event, player, thr, status="observed", pid="p1", mid="m1"):
    return {"event_id": event, "match_id": mid, "player": player, "player_id": pid,
            "threshold": thr, "bookmaker": "napoleon", "status": status, "model_probability": 0.7}


def test_intraday_merge_only_adds_new_lines_and_keeps_one_pick():
    morning = {"betting_day": "2026-12-14", "counts": {"shadow_picks": 1, "modelled_quotes": 1},
               "quotes": [_q("e1", "A", 8, "shadow_pick")]}
    fresh = {"observed_at": "2026-12-14T15:00:00+00:00", "source_snapshot_sha256": "x",
             "quotes": [_q("e1", "A", 8, "qualified_not_selected"),
                        _q("e1", "A", 9, "shadow_pick"),
                        _q("e2", "B", 5, "shadow_pick", pid="p2", mid="m2")]}
    out = _merge_intraday(morning, fresh)
    assert out["quotes"][0] == morning["quotes"][0]
    assert [q["status"] for q in out["quotes"]] == ["shadow_pick", "qualified_not_selected", "shadow_pick"]
    assert out["counts"]["shadow_picks"] == 2 and out["intraday_updates"][0]["added_quotes"] == 2
    assert _merge_intraday(out, fresh) == out


def test_new_player_gets_pick_from_added_lines_and_counts_consistent():
    morning = {"betting_day": "d", "counts": {"shadow_picks": 0, "modelled_quotes": 0,
               "qualified_quotes": 0, "raw_quotes": 0}, "quotes": []}
    fresh = {"observed_at": "t", "source_snapshot_sha256": "x",
             "quotes": [_q("e2", "B", 5, "qualified_not_selected", pid="p2", mid="m2"),
                        _q("e2", "B", 6, "qualified_not_selected", pid="p2", mid="m2")]}
    out = _merge_intraday(morning, fresh)
    assert sum(q["status"] == "shadow_pick" for q in out["quotes"]) == 1
    assert out["counts"] == {"shadow_picks": 1, "modelled_quotes": 2, "qualified_quotes": 2, "raw_quotes": 2}


def test_intraday_archive_mode_skips_receipt_and_cdb():
    from prepare_evening_aces import prepare
    calls = []
    assert prepare("2026-12-14", None, request=lambda *a, **k: calls.append(a), intraday=True) == "intraday"
    assert calls == []
