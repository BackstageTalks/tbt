"""Offline regression contract for segregated research credentials (#2169)."""
from pathlib import Path

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"
RESEARCH = "secrets.TBT_RESEARCH_APP_PRIVATE_KEY"
LEGACY_RESEARCH = "secrets.TBT_RESEARCH_GH_TOKEN"
MINT = "actions/create-github-app-token@fee1f7d63c2ff003460e3d139729b119787bc349"
PRODUCTION = "secrets.TBT_DATA_GH_TOKEN"
MISSING = "Chýba TBT_RESEARCH_APP_ID alebo TBT_RESEARCH_APP_PRIVATE_KEY"

MIGRATED = (
    "721-identity-probe-readonly.yml",
    "alimoh89-preparation.yml",
    "atp-2021-2023-weekly-rank-guarded-import.yml",
    "atp-weekly-rank-guarded-import.yml",
    "audit-cdb-bp-opponent-native-dryrun.yml",
    "audit-cdb-bp-opponent-null-current.yml",
    "audit-cdb-serve-return-current.yml",
    "blinq-atp-2016-2018-cdb-guarded.yml",
    "blinq-atp-futures-current-cdb-audit.yml",
    "blinq-atp-futures-source-audit.yml",
    "blinq-bp-opponent-2023-24-guarded.yml",
    "blinq-current-source-field-delta.yml",
    "blinq-drive-content-audit.yml",
    "blinq-fresh-private-archive-qa.yml",
    "blinq-minmaxxxer-cdb-guarded.yml",
    "blinq-minmaxxxer-cdb-readonly.yml",
    "blinq-private-drive-cdb-audit-bridge.yml",
    "blinq-top-721-funnel.yml",
    "blinq-uploaded-2025-26-cdb-guarded.yml",
    "blinq-wimbledon2023-five-row-guarded-publish.yml",
    "blinq-wta2016-2020-shared-gap-audit.yml",
    "blinq-wta2023-2024-verified-rank-gaps.yml",
    "blinq-wta2024-current-cdb-overlap.yml",
    "blinq-wta2025-verified-rank-gaps.yml",
    "blinq-wta2026-drive-cdb-readonly.yml",
    "blinq-wta2026-verified-rank-gaps.yml",
    "cdb-2026-loss-audit.yml",
    "cdb-canonical-gap-audit.yml",
    "cdb-global-writer-validation.yml",
    "cdb-recent-match-audit.yml",
    "cdb-sackmann-bp-guarded.yml",
    "cdb-sackmann-counts-guarded.yml",
    "cdb-secondary-id-private-offline-ci.yml",
    "cdb-service-complement-audit.yml",
    "cdb-service-complement-write.yml",
    "cdb-service-pairwise-guarded.yml",
    "cdb-service-pairwise-preflight.yml",
    "cdb-vendor-season-candidate-audit.yml",
    "clv-linkage-audit.yml",
    "current-model-top-readonly.yml",
    "kaggle-gap-acquisition-audit.yml",
    "kaggle-hwaitt-history-enrichment.yml",
    "kaggle-research-bundle.yml",
    "kaggle-wta-2016-2017-odds.yml",
    "model-factory-preflight.yml",
    "model-shadow-evaluation-readonly.yml",
    "most-aces-roi-readonly.yml",
    "offline-uploaded-history-enrichment.yml",
    "offline-uploaded-odds.yml",
    "probability-depth-native-replay.yml",
    "rank00s-private-offline-ci.yml",
    "research-quality-availability-gate.yml",
    "research-source-finalize.yml",
    "research-source-integration.yml",
    "reusable-wta-oldrank-publish.yml",
    "segment-backtest-readonly.yml",
    "selection-replay-readonly.yml",
    "tennisapi-2016-cdb-native-audit.yml",
    "tml-atp-guarded-cdb-import.yml",
    "trust-evidence-readback.yml",
    "verify-atp-release-checkpoints.yml",
    "verify-usopen-serve-sidecar.yml",
    "wikidata-tennis-identity.yml",
    "wimbledon-1992-1995-link.yml",
    "wimbledon-research.yml",
    "wta-rank-history-audit.yml",
)


@pytest.mark.parametrize("filename", MIGRATED)
def test_research_token_only(filename):
    source = (WORKFLOWS / filename).read_text(encoding="utf-8")
    assert RESEARCH in source
    assert PRODUCTION not in source
    assert MISSING in source
    assert LEGACY_RESEARCH not in source
    jobs = yaml.safe_load(source)["jobs"]
    mints = [step for job in jobs.values() for step in job.get("steps", [])
             if str(step.get("uses", "")).startswith("actions/create-github-app-token@")]
    assert mints
    for step in mints:
        assert step["uses"] == MINT
        assert step["with"]["owner"] == "BackstageTalks"
        assert step["with"]["repositories"] == "tbt-data"
        assert step["with"]["permission-contents"] in {"read", "write"}
        assert "skip-token-revoke" not in step["with"]


def test_main_ci_keeps_production_deploy_separate():
    source = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    checks, deploy = source.split("\n  deploy:", 1)
    assert PRODUCTION not in checks
    assert checks.count(MINT) == 8
    assert LEGACY_RESEARCH not in source
    assert checks.count(MISSING) == 8
    assert PRODUCTION in deploy
    assert RESEARCH not in deploy


def test_lock_parity_is_not_weakened():
    source = (WORKFLOWS / "cdb-global-writer-validation.yml").read_text(encoding="utf-8")
    assert "cmp scripts/cdb_global_writer_lock.py private-data/scripts/cdb_global_writer_lock.py" in source
    assert "tests/test_cdb_global_writer_lock.py" in source


def test_retired_audits_are_not_runnable():
    for name in ("aces-mayo-original-shape-audit.yml", "cdb-2026-four-identity-triage.yml"):
        assert not (WORKFLOWS / name).exists()
