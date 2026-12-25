"""Prevent canonical release writers from bypassing the cross-repository lock."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / ".github" / "workflows"

WRITERS = (
    "alimoh89-preparation.yml",
    "cdb-identity-reconcile.yml",
    "cdb-service-complement-write.yml",
    "cdb-staged-stats-import.yml",
    "cdb-sackmann-csv-dry-run.yml",
    "cdb-sackmann-profile-dob.yml",
    "cdb-context-key-import.yml",
    "cdb-rank-import.yml",
    "cdb-bulk-odds-import.yml",
    "cdb-stats-orientation-fix.yml",
    "cdb-dedupe-hist-js.yml",
    "data.yml",
    "drive-pbpx-canonical-enrichment.yml",
    "kaggle-wta-2016-2017-odds.yml",
    "research-source-finalize.yml",
    "research-source-integration.yml",
    "tennis-data-historical-odds.yml",
    "training-data-enrichment.yml",
    "training-db-rebuild.yml",
    "valuebet-market-history.yml",
    "wimbledon-1992-1995-link.yml",
    "wta-rank-gapfill.yml",
)


def test_every_known_cdb_writer_obtains_and_releases_global_lock():
    for name in WRITERS:
        path = ROOT / name
        contents = path.read_text(encoding="utf-8")
        assert "python scripts/cdb_global_writer_lock.py acquire" in contents, name
        assert "python scripts/cdb_global_writer_lock.py release --if-held" in contents, name
        assert "        if: always()" in contents, name
        # GitHub retains only one pending run per concurrency.group even when
        # cancel-in-progress=false. The global tag lock is the serializer.
        assert "github.run_id" in contents.split("jobs:", 1)[0], name
        assert "group: tbt-history-data-writer" not in contents, name


def test_main_data_pipeline_never_cancels_while_owner():
    text = (ROOT / "data.yml").read_text(encoding="utf-8")
    assert "cancel-in-progress: false" in text
    assert "[replace-stale-data-run]" not in text


def test_lock_contract_checks_current_private_main_not_old_working_branch():
    import shlex

    contents = (ROOT / "cdb-global-writer-validation.yml").read_text(encoding="utf-8")
    step = contents.split("      - name: Checkout paired private data candidate\n", 1)[1].split("\n      - ", 1)[0]
    assert "GH_TOKEN: ${{ steps.research_token_2.outputs.token }}" in step
    assert "uses: actions/checkout" not in step
    lines = step.splitlines()
    start = next(i for i, line in enumerate(lines) if line.strip() == "python3 scripts/private_ci_guard.py cdb-lock-checkout <<'BLINQ_PRIVATE_AUDIT'")
    end = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == "BLINQ_PRIVATE_AUDIT")
    body = "\n".join(line.strip() for line in lines[start + 1:end] if not line.strip().startswith("#"))
    joined = body.replace("\\\n", " ")
    clone = next(line for line in joined.splitlines() if "git clone " in line)
    argv = shlex.split(clone[clone.index("git clone "):])
    assert argv == [
        "git", "clone", "--quiet", "--depth=1", "--single-branch", "--branch", "main",
        "--no-tags", "--no-recurse-submodules", "https://github.com/BackstageTalks/tbt-data.git", "private-data",
    ]
    assert "gh api --hostname github.com --method GET repos/BackstageTalks/tbt-data" in body
    assert '.private == true and .visibility == "private"' in body
    assert body.index("gh api ") < body.index("git clone ")
    assert "GIT_CONFIG_KEY_0=http.https://github.com/.extraheader" in joined
    assert "GIT_CONFIG_KEY_1=http.followRedirects GIT_CONFIG_VALUE_1=false" in joined
    assert "unset auth GH_TOKEN" in body
    assert 'test "$(git -C private-data symbolic-ref --short HEAD)" = main' in body
    assert 'test "$(git -C private-data rev-parse --verify HEAD)" = "$(git -C private-data rev-parse --verify refs/remotes/origin/main)"' in body
    assert body.index("symbolic-ref --short HEAD") < body.index("checkout --quiet --detach HEAD")
    assert "git -C private-data checkout --quiet --detach HEAD" in body
    assert "git -C private-data remote get-url origin" in body
    assert "git -C private-data rev-parse --verify HEAD" in body
    assert "git -C private-data status --porcelain" in body
    assert "git -C private-data config --local --get-regexp" in joined
    assert "exit 1\nelse\ntest \"$?\" = 1\nfi" in body
    assert "fix/cdb-global-single-writer-20261010" not in step
    assert "cmp scripts/cdb_global_writer_lock.py private-data/scripts/cdb_global_writer_lock.py" in contents


def test_pairwise_push_dryrun_never_falls_through_to_writer_approval():
    text = (ROOT / "cdb-service-pairwise-guarded.yml").read_text(encoding="utf-8")
    assert 'or request.get("mode") == "dry-run":' in text
    assert 'request.get("approved_by_operator") is False' in text
    assert 'raise SystemExit(0)' in text
    assert 'assert request.get("mode") == "write"' in text
    assert 'assert request.get("approved_by_operator") is True' in text
    assert '--isolate-provider-collisions' not in text
    assert 'assert safety["status"] == "IDENTITY_SAFE"' in text
    assert 'assert r.get("quarantined_rows_proven_unchanged", 0) == 0' in text
