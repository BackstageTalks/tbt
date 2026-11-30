from pathlib import Path

import yaml

from paired_shadow_post_publish import run

ROOT = Path(__file__).resolve().parents[1]


def test_missing_handoff_is_a_noop(tmp_path):
    assert run(tmp_path, "BackstageTalks/tbt-data") == {"status": "NO_HANDOFF"}


def test_post_publish_job_is_isolated_and_provider_free():
    wf = yaml.safe_load((ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8"))
    job = wf["jobs"]["paired_shadow"]
    assert job["continue-on-error"] is True
    assert set(job["needs"]) == {"pipeline", "deploy"}
    text = yaml.safe_dump(job)
    assert "RAPIDAPI_KEY" not in text and "API_BUDGET" not in text
    assert "paired_shadow_post_publish.py" in text
