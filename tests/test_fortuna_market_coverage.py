"""Offline market coverage tests against existing synthetic Fortuna HTML."""
import base64
from copy import deepcopy
from datetime import timedelta
import json

import pytest

from test_fortuna_aces_quotes import CAPTURE, DAY, html, option
from fortuna_aces_capture import parse_detail
import fortuna_market_coverage as m


def url(slug, i):
    return f"https://www.ifortuna.sk/stavkovanie/tenis/{slug}/synthetic-tournament/synthetic-{i}"


def event(slug, i, markets):
    return parse_detail(html(event_id=f"ufo:mtch:{i}", markets=markets), url(slug, i), CAPTURE)


def capture_report(events, unopened=()):
    urls = [e["source_url"] for e in events]
    completed = (CAPTURE + timedelta(seconds=2)).isoformat()
    raw = {"schema": 2, "source": "public_fortuna_sk", "target_betting_day": DAY,
           "completed_at": completed, "status": "audited", "coverage_truncated": bool(unopened),
           "candidate_urls": len(urls) + len(unopened), "detail_requests": len(urls),
           "events_in_target_window": events}
    scan = {"schema": 1, "kind": "fortuna-scan", "day": DAY, "completed_at": completed,
            "catalog_count": raw["candidate_urls"], "opened_count": len(urls),
            "urls": urls + list(unopened), "scanned_urls": urls}
    return raw, scan


def test_all_levels_market_types_unknown_and_dedup():
    aces = [("Zápas: Počet es Ben Shelton", [option("over"), option("under")])]
    winner = [("Zápas: Víťaz", [option("over")])]
    events = [event("atp", 1, aces + winner), event("wta", 2, winner),
              event("atp-challenger", 3, aces), event("wta-125", 4, winner),
              event("itf-muzi", 5, winner)]
    raw, scan = capture_report(events, [url("wta", 99)])
    raw["events_in_target_window"].append(deepcopy(events[0]))
    r = m.build(raw, scan)
    assert r["status"] == "PARTIAL_OR_UNKNOWN"
    assert r["levels"]["ATP"]["verified_target_matches"] == 1
    assert r["levels"]["ATP"]["matches_with_odds"] == 1
    assert r["levels"]["ATP"]["aces_market_matches"] == 1
    assert r["levels"]["ATP"]["market_types"]["winner"]["priced_matches"] == 1
    assert r["levels"]["WTA"]["unopened_candidate_urls"] == 1
    for level in ("ATP", "WTA", "Challenger", "WTA125", "ITF"):
        assert r["levels"][level]["verified_target_matches"] == 1
    assert r["main_tour_aces_observed"] is True
    assert r["main_tour_priced_aces_observed"] is True
    assert r["extra_provider_requests"] == 0
    assert "synthetic-" not in json.dumps(r)
    assert m.tour(url("srl-1", 10)) is None


def test_no_open_odds_corrupt_evidence_and_unknown():
    no_price = event("atp", 1, [("Zápas: Počet es Ben Shelton", [])])
    raw, scan = capture_report([no_price])
    r = m.build(raw, scan)
    assert r["levels"]["ATP"]["aces_market_matches"] == 1
    assert r["levels"]["ATP"]["aces_priced_matches"] == 0
    assert r["levels"]["ATP"]["matches_with_odds"] == 0
    assert r["main_tour_aces_observed"] is True
    assert r["main_tour_priced_aces_observed"] is False
    assert m.record_first(r, runner=lambda _: pytest.fail("unpriced market must not contact archive")) == "NOT_OBSERVED"
    raw["events_in_target_window"][0]["source_sha256"] = "0" * 64
    r = m.build(raw)
    assert r["status"] == "PARTIAL_OR_UNKNOWN"
    assert r["rejected_details"] == 1
    assert r["levels"]["ATP"]["unopened_candidate_urls"] is None
    assert not r["main_tour_aces_observed"]
    assert not r["main_tour_priced_aces_observed"]


def test_first_marker_create_only_and_no_repeat(monkeypatch):
    raw, scan = capture_report([event("atp", 1, [("Zápas: Počet es Ben Shelton", [option("over")])])])
    report = m.build(raw, scan)
    store = {}
    calls = []
    monkeypatch.setattr(m, "_get_json", lambda *a, **k: {"full_name": m.DATA_REPO, "private": True})
    monkeypatch.setattr(m, "_read_existing", lambda repo, path, runner: store.get(path))
    def runner(args):
        from pathlib import Path
        payload = json.loads(Path(args[-1]).read_text())
        assert "sha" not in payload
        calls.append(args[3])
        store[m.MARKER_PATH] = base64.b64decode(payload["content"])
        return b"{}"
    assert m.record_first(report, runner=runner) == "FIRST_OBSERVED"
    assert m.record_first(report, runner=runner) == "ALREADY_RECORDED"
    assert len(calls) == 1
    report["first_seen_status"] = "FIRST_OBSERVED"
    assert "FIRST VERIFIED MAIN-TOUR PRICED ACES" in m.markdown(report)
    assert json.loads(store[m.MARKER_PATH])["basis"] == "priced_aces"
    report["main_tour_priced_aces_observed"] = False
    assert m.record_first(report, runner=runner) == "NOT_OBSERVED"


def test_coverage_workflow_requires_successful_capture():
    from pathlib import Path
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/fortuna-aces.yml").read_text()
    coverage = workflow.split("id: fortuna_market_coverage", 1)[1].split("- name:", 1)[0]
    assert "steps.capture.outcome == 'success'" in coverage
    assert "steps.capture.outcome != 'skipped'" not in coverage


def test_exact_pair_is_not_any_open_ace_price():
    report, scan = capture_report([
        event("atp", 8, [("Zápas: Počet es Ben Shelton", [option("over"), option("under")])]),
        event("itf-muzi", 9, [("Zápas: Počet es Ben Shelton", [option("over")])]),
        event("wta", 10, [("Zápas: Počet es Ben Shelton", [])]),
    ])
    view = m.build(report, scan)
    keys = ("aces_market_matches", "aces_priced_matches", "aces_exact_pairs")
    assert tuple(view["levels"]["ATP"][k] for k in keys) == (1, 1, 1)
    assert tuple(view["levels"]["ITF"][k] for k in keys) == (1, 1, 0)
    assert tuple(view["levels"]["WTA"][k] for k in keys) == (1, 0, 0)
    assert "Exact O/U pairs" in m.markdown(view)
