"""Verify the exact, immutable readback proof chain for Sackmann waves."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from cdb_sackmann_csv_stage import SEASON_SCOPES, previous_scope

PUBLIC_REPO = "BackstageTalks/tbt"
PRIVATE_REPO = "BackstageTalks/tbt-data"
WORKFLOW_PATH = ".github/workflows/cdb-sackmann-csv-dry-run.yml"
RUN_PROOF = re.compile(r"blinq-sackmann-readback-([1-9][0-9]*)-([1-9][0-9]*)-(pilot-original|pilot-expanded)")
SHA = re.compile(r"[0-9a-f]{40}")


def proof_tag(scope):
    if scope not in SEASON_SCOPES:
        raise ValueError("invalid_season_for_fixed_proof")
    return "blinq-sackmann-season-complete-" + scope


def predecessor(scope):
    return "pilot-original" if scope == "pilot-expanded" else previous_scope(scope)


def tag_matches_scope(tag, scope):
    if scope in SEASON_SCOPES:
        return tag == proof_tag(scope)
    legacy = RUN_PROOF.fullmatch(tag)
    return bool(legacy and legacy[3] == scope)


def verified_documents(tag, scope, publication, repeated):
    if not tag_matches_scope(tag, scope):
        raise ValueError("wrong_predecessor_scope")
    if (publication.get("scope") != scope or repeated.get("scope") != scope
            or type(publication.get("repeat_new_values")) is not int
            or publication["repeat_new_values"] != 0
            or type(repeated.get("counts", {}).get("new_stat_values")) is not int
            or repeated["counts"]["new_stat_values"] != 0):
        raise ValueError("invalid_or_nonzero_repeat_proof")
    sha = publication.get("workflow_sha")
    if not isinstance(sha, str) or not SHA.fullmatch(sha):
        raise ValueError("invalid_readback_sha")
    if scope in SEASON_SCOPES:
        run_id, attempt = publication.get("workflow_run_id"), publication.get("workflow_run_attempt")
        if any(type(n) is not int or n < 1 for n in (run_id, attempt)):
            raise ValueError("missing_season_run_identity")
    else:
        run_id, attempt = map(int, RUN_PROOF.fullmatch(tag).groups()[:2])
    return sha, run_id, attempt


def require_previous_attempt(run, sha, run_id, attempt, comparison):
    if (run.get("id"), run.get("run_attempt"), run.get("head_sha"), run.get("head_branch"),
        run.get("event"), run.get("status"), run.get("conclusion"), run.get("path")) != (
        run_id, attempt, sha, "main", "workflow_dispatch", "completed", "success", WORKFLOW_PATH
    ):
        raise ValueError("preceding_original_main_attempt_not_successful")
    if comparison not in {"identical", "ahead"}:
        raise ValueError("preceding_sha_is_not_ancestor")


def gh(*args, public=False):
    env = dict(os.environ)
    if public:
        env["GH_TOKEN"] = env["PUBLIC_REPO_TOKEN"]
    return subprocess.run(["gh", *args], env=env, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL).stdout


def load_proof(tag, scope):
    if not tag_matches_scope(tag, scope):
        raise ValueError("wrong_predecessor_scope")
    release = json.loads(gh("api", f"repos/{PRIVATE_REPO}/releases/tags/{tag}"))
    if release.get("tag_name") != tag or release.get("draft") is not False or release.get("immutable") is not True:
        raise ValueError("readback_proof_not_immutable")
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        gh("release", "download", tag, "--repo", PRIVATE_REPO, "--dir", work)
        basenames = {"publication.json", "second-run-report.json"}
        expected = {}
        for line in (root / "READBACK-SHA256SUMS").read_text(encoding="ascii").splitlines():
            digest, name = line.split(maxsplit=1)
            if name not in basenames or name in expected or not re.fullmatch(r"[a-f0-9]{64}", digest):
                raise ValueError("invalid_readback_checksum_inventory")
            expected[name] = digest
        if set(expected) != basenames:
            raise ValueError("incomplete_readback_checksum_inventory")
        data = {n: (root / n).read_bytes() for n in basenames}
        if any(hashlib.sha256(data[n]).hexdigest() != expected[n] for n in basenames):
            raise ValueError("readback_checksum_mismatch")
        return verified_documents(tag, scope, json.loads(data["publication.json"]),
                                  json.loads(data["second-run-report.json"]))


def verify_predecessor(scope, tag, reviewed):
    parent = predecessor(scope)
    if not SHA.fullmatch(reviewed):
        raise ValueError("invalid_reviewed_sha")
    sha, rid, attempt = load_proof(tag, parent)
    run = json.loads(gh("api", f"repos/{PUBLIC_REPO}/actions/runs/{rid}/attempts/{attempt}", public=True))
    comparison = json.loads(gh("api", f"repos/{PUBLIC_REPO}/compare/{sha}...{reviewed}", public=True))
    require_previous_attempt(run, sha, rid, attempt, comparison.get("status"))


def completion_exists(scope):
    tag = proof_tag(scope)
    ref = "refs/tags/" + tag
    refs = json.loads(gh("api", f"repos/{PRIVATE_REPO}/git/matching-refs/tags/{tag}"))
    if not isinstance(refs, list) or any(not isinstance(item, dict) or "ref" not in item for item in refs):
        raise ValueError("unverified_completion_ref_inventory")
    exact = [item for item in refs if item["ref"] == ref]
    if not exact:
        return False
    if len(exact) != 1:
        raise ValueError("ambiguous_completion_ref")
    load_proof(tag, scope)  # Fail closed on an incomplete or unverifiable marker.
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("predecessor", "completed", "tag"))
    parser.add_argument("scope")
    parser.add_argument("--proof")
    parser.add_argument("--reviewed")
    args = parser.parse_args()
    if args.action == "tag":
        print(proof_tag(args.scope))
    elif args.action == "completed":
        print("true" if completion_exists(args.scope) else "false")
    else:
        verify_predecessor(args.scope, args.proof or "", args.reviewed or "")


if __name__ == "__main__":
    main()
