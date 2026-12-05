from datetime import datetime, timezone

import pytest

from scripts.c046_morning_evidence import read_morning_publication


REPO = "BackstageTalks/tbt"
NOW = datetime(2026, 12, 6, 7, tzinfo=timezone.utc)


def fixture(*, run=None, asset=None, list_count=1):
    run_attrs = dict(id=555, run_attempt=2, display_title="BlinQ morning refresh 321",
                     event="workflow_dispatch", path=".github/workflows/data.yml",
                     head_branch="main", status="completed", conclusion="success",
                     created_at="2026-12-06T04:15:00Z")
    run_attrs.update(run or {})
    name = "morning-confirmed-" + "0" * 64 + "-2"
    art_attrs = dict(name=name, created_at="2026-12-06T04:51:00Z", expired=False)
    art_attrs.update(asset or {})
    requests = []

    def get_json(url):
        requests.append(url)
        if url.endswith("/runs/555/artifacts?per_page=100"):
            return {"total_count": 1, "artifacts": [art_attrs]}
        assert "/workflows/data.yml/runs?" in url
        assert "branch=main" in url and "event=workflow_dispatch" in url
        return {"total_count": list_count, "workflow_runs": [run_attrs]}

    return get_json, requests


def test_confirmed_receipt_exact_attempt_and_no_data_download():
    getter, requests = fixture()
    assert read_morning_publication(NOW, REPO, getter)
    assert len(requests) == 2


@pytest.mark.parametrize("run,asset", [
    ({"head_branch": "unreviewed"}, {}),
    ({"display_title": "BlinQ manual API collection api-abc"}, {}),
    ({"created_at": "2026-12-05T05:30:00Z"}, {}),
    ({"conclusion": "failure"}, {}),
    ({"run_attempt": 3}, {}),
    ({}, {"expired": True}),
    ({}, {"created_at": "2026-12-06T03:59:00Z"}),
    ({}, {"created_at": "2026-12-06T09:00:00Z"}),
])
def test_mismatched_or_stale_proof_stays_closed(run, asset):
    getter, _ = fixture(run=run, asset=asset)
    assert not read_morning_publication(NOW, REPO, getter)


def test_missing_or_unavailable_metadata_stays_closed():
    getter, _ = fixture(list_count=101)
    assert not read_morning_publication(NOW, REPO, getter)
    def unavailable(_):
        raise OSError("no access")
    assert not read_morning_publication(NOW, REPO, unavailable)
