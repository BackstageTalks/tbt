from copy import deepcopy
from datetime import datetime

import pytest

from aces_sk_market_shadow import score_fortuna_lines
from test_fortuna_aces_quotes import card, html, option, report, MORNING, DAY


def score(cards, archive, now=MORNING):
    return score_fortuna_lines(cards, archive, now=now, betting_day=DAY)


def test_actual_fortuna_contracts_recompute_probability_on_each_line():
    def market(line, id_):
        return ("Zápas: Počet es Ben Shelton",
                [option(side, line=line, market_id=f"ufo:mkt:{id_}",
                        option_id=f"ufo:outc:{id_}{i}")
                 for i, side in enumerate(("over", "under"))])
    archive = report(html(markets=[market(10.5, 1), market(12.5, 2)]))
    rows = [{**card(), "market_line": 8.5, "probability": .99}]
    original = deepcopy((rows, archive))
    out = score(rows, archive)
    assert (rows, archive) == original
    assert len(out) == 4
    odds = {(x["line"], x["side"]): x["probability"] for x in out}
    assert odds[10.5, "over"] > .5 > odds[12.5, "over"]
    assert odds[10.5, "over"] + odds[10.5, "under"] == pytest.approx(1)
    assert all(x["player_id"] == "p2" and x["source"] == "fortuna_sk"
               and x["shadow_only"] and x["decimal_price"] == 1.90 for x in out)


def test_does_not_confirm_wrong_market_unavailable_side_or_tampered_archive():
    for label, options in [
        ("1. set: Počet es Ben Shelton", [option("over"), option("under")]),
        ("Zápas: Viac es", [option("over"), option("under")]),
        ("Zápas: Počet es Ben Shelton", [option("over"), {**option("under"), "displayType": "CLOSED"}]),
    ]:
        assert not score([card()], report(html(markets=[(label, options)])))
    tampered = report()
    tampered["events_in_target_window"][0]["aces_markets"][0]["verified_pairs"][0]["over"] = 99
    assert not score([card()], tampered)


def test_never_confirms_started_issued_or_ambiguous():
    assert not score([card(), {**card(), "event_id": "other"}], report())
    assert not score([card()], report(), datetime.fromisoformat(card()["scheduled_at"]))
    for fields in ({"issued_at": MORNING.isoformat()}, {"runtime_match_started": True},
                   {"projection": None}, {"scheduled_at": "2026-11-30T14:00:00+00:00"}):
        assert not score([{**card(), **fields}], report())


def test_shadow_market_rows_never_write_job_summary_or_artifact(tmp_path, monkeypatch, capsys):
    """The offline scorer must never emit its per-market rows in a CI runner."""
    import socket
    import subprocess

    def unexpected_export(*_args, **_kwargs):
        pytest.fail("The shadow scorer must not use a socket or child process")

    monkeypatch.setattr(socket, "socket", unexpected_export)
    monkeypatch.setattr(subprocess, "Popen", unexpected_export)
    runner = tmp_path / "runner"
    artifacts = runner / "artifacts"
    artifacts.mkdir(parents=True)
    summary = runner / "step-summary.md"
    summary.write_text("unchanged existing summary\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setenv("GITHUB_WORKSPACE", str(tmp_path))
    monkeypatch.setenv("RUNNER_TEMP", str(runner))
    monkeypatch.setenv("ARTIFACT_DIR", str(artifacts))
    before = sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*"))

    rows = score([card()], report())

    assert len(rows) == 2  # Prove there was real per-market output to protect.
    for row in rows:
        assert row["market_id"] and row["option_id"] and row["decimal_price"] > 1
    assert summary.read_text(encoding="utf-8") == "unchanged existing summary\n"
    assert not list(artifacts.iterdir())
    assert sorted(path.relative_to(tmp_path) for path in tmp_path.rglob("*")) == before
    assert capsys.readouterr() == ("", "")


def test_no_workflow_or_production_python_entrypoint_imports_shadow_scorer():
    """Keep the per-market pricing helper out of all CI/publishing paths."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    helper = root / "scripts" / "aces_sk_market_shadow.py"
    paths = (
        list((root / ".github" / "workflows").glob("*.y*ml"))
        + list((root / "scripts").rglob("*.py"))
        + list((root / "api").rglob("*.py"))
    )
    for path in paths:
        if path != helper:
            code = path.read_text(encoding="utf-8")
            assert "aces_sk_market_shadow" not in code, path.relative_to(root)
            assert "score_fortuna_lines" not in code, path.relative_to(root)
