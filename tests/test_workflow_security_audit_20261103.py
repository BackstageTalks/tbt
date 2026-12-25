"""Guard audited workflow shell inputs and external action provenance."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
WF = ROOT / ".github" / "workflows"
AZURE = "Azure/static-web-apps-deploy@1a947af9992250f3bc2e68ad0754c0b0c11566c9"
GOOGLE = "google-github-actions/auth@7c6bc770dae815cd3e89ee6cdf493a5fab2cc093"


def test_verified_action_shas_in_all_affected_workflows():
    for name in ("ci.yml", "data.yml", "player-enrichment.yml", "ui-hotfix-deploy.yml"):
        value = (WF / name).read_text(encoding="utf-8")
        assert AZURE in value, name
        assert "Azure/static-web-apps-deploy@v1" not in value
    google = (WF / "blinq-private-drive-cdb-audit-bridge.yml").read_text(encoding="utf-8")
    assert GOOGLE in google
    assert "google-github-actions/auth@v3" not in google


_UNTRUSTED_SHELL_EXPRESSION = re.compile(
    r"\$\{\{\s*(?:inputs\.|github\.event\.|github\.head_ref\b|github\.ref_name\b)"
)


def _risky_shell_lines(lines):
    """Check both 'run:' and '- run:', but not surrounding step env fields."""
    in_script = False
    run_key_indent = -1
    for number, line in enumerate(lines, 1):
        match = re.match(r"^\s*(?:-\s*)?run:\s*(.*)$", line)
        if match:
            in_script = True
            run_key_indent = line.index("run:")
        elif in_script and line.strip():
            indentation = len(line) - len(line.lstrip())
            if indentation <= run_key_indent:
                in_script = False
        if in_script and _UNTRUSTED_SHELL_EXPRESSION.search(line):
            yield number


def test_untrusted_workflow_event_and_dispatch_inputs_stay_out_of_shell_source():
    paths = sorted(WF.glob("*.yml")) + sorted(WF.glob("*.yaml"))
    assert len(paths) >= 100, "Workflow audit unexpectedly missing files"
    for path in paths:
        lines = path.read_text(encoding="utf-8").splitlines()
        violations = list(_risky_shell_lines(lines))
        assert not violations, (path.name, violations)


def test_shell_interpolation_scanner_recognizes_inline_and_block_run():
    sample = [
        "  - name: Demonstration",
        "    env:",
        "      SAFE_AS_ENV: ${{ github.event.pull_request.title }}",
        "    run: |",
        '      echo "safe $SAFE_AS_ENV"',
        "  - run: echo '${{ inputs.untrusted }}'",
        "  - run: |",
        "      python -c 'print(1)'",
        "      echo '${{ github.head_ref }}'",
    ]
    assert list(_risky_shell_lines(sample)) == [6, 9]


def test_existing_data_limits_and_cdb_single_writer_guards_unchanged():
    data = (WF / "data.yml").read_text(encoding="utf-8")
    assert "HOURLY_AUTOFILL: ${{ inputs.hourly_autofill && 'true' || 'false' }}" in data
    assert '"${HOURLY_AUTOFILL}" == "true"' in data
    assert '10#$MAX_REQUESTS > 14500' in data
    assert "tbt-crossrepo-writer-" in data
    model = (WF / "model-factory-preflight.yml").read_text(encoding="utf-8")
    assert '"$REQUEST_ID" =~ ^[0-9a-f]{24}$' in model


def test_production_ci_dependency_actions_pinned_to_commits():
    ci = (WF / "ci.yml").read_text(encoding="utf-8")
    expected = {
        "actions/checkout": ("11bd71901bbe5b1630ceea73d27597364c9af683", 2),
        "actions/setup-python": ("a26af69be951a213d495a4c3e4e4022e16d87065", 2),
        "actions/setup-node": ("49933ea5288caeca8642d1e84afbd3f7d6820020", 2),
        "actions/upload-artifact": ("ea165f8d65b6e75b540449e92b4886f43607fa02", 1),
    }
    for action, (sha, occurrences) in expected.items():
        assert len(sha) == 40 and re.fullmatch(r"[0-9a-f]{40}", sha)
        assert ci.count(f"uses: {action}@{sha}") == occurrences
        assert not re.search(rf"uses:\s+{re.escape(action)}@v\d+\b", ci)
    assert AZURE in ci


def test_secondary_production_workflows_pin_external_actions():
    expected = {
        "ui-hotfix-deploy.yml": {
            "actions/checkout": "11bd71901bbe5b1630ceea73d27597364c9af683",
            "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
            "actions/setup-node": "49933ea5288caeca8642d1e84afbd3f7d6820020",
        },
        "admin-production-release.yml": {
            "actions/checkout": "11bd71901bbe5b1630ceea73d27597364c9af683",
            "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
            "actions/upload-artifact": "ea165f8d65b6e75b540449e92b4886f43607fa02",
        },
        "blinq-ui-production-watchdog.yml": {
            "actions/checkout": "11bd71901bbe5b1630ceea73d27597364c9af683",
            "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
            "actions/setup-node": "49933ea5288caeca8642d1e84afbd3f7d6820020",
        },
    }
    for filename, actions in expected.items():
        content = (WF / filename).read_text(encoding="utf-8")
        for action, sha in actions.items():
            assert re.fullmatch(r"[0-9a-f]{40}", sha)
            assert content.count(f"uses: {action}@{sha}") == 1, (filename, action)
            assert not re.search(rf"uses:\s+{re.escape(action)}@v\d+\b", content)

def test_release_critical_data_cdb_model_actions_pinned():
    """Pin previously audited official major versions in active writer/release workflows."""
    expected = {
        "data.yml": {"actions/checkout": 8, "actions/setup-python": 5,
                     "actions/upload-artifact": 18, "actions/download-artifact": 1},  # +1 intraday empty-offer receipt (#2538)
        "data-hourly-quota-gapfill.yml": {"actions/checkout": 1},
        "cdb-drive-inbox.yml": {"actions/checkout": 2, "actions/setup-python": 2},
        "cdb-global-writer-validation.yml": {"actions/checkout": 1,
                                            "actions/setup-python": 1},
        "model-factory-preflight.yml": {"actions/checkout": 1,
                                        "actions/setup-python": 1,
                                        "actions/upload-artifact": 1},
    }
    # Each independently mergeable monitor contributes exactly one audited
    # artifact action when its implementation file is present. The original
    # 18 actions still have the same strict count and SHA checks.
    data = (WF / "data.yml").read_text(encoding="utf-8")
    # Daily scorecard runs privately on runner temp; no artifact action is
    # authorized. The previously merged blend monitor retains its own pin.
    assert "daily_scorecard_upload" not in data
    assert "api_usage_report_upload" not in data
    for implementation, step_id in (
        ("blinq_daily_blend.py", "daily_blend_monitor_upload"),
    ):
        present = (ROOT / "scripts" / implementation).is_file()
        blocks = [b for b in data.split("\n      - name: ")
                  if f"\n        id: {step_id}\n" in b]
        assert len(blocks) == int(present), (implementation, step_id)
        if present:
            expected["data.yml"]["actions/upload-artifact"] += 1
            assert blocks[0].count(
                "uses: actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02"
            ) == 1, step_id
    # Private paired checkout is no longer an externally logging Action.
    # Preserve the reviewed fixed-main read-only scope and process-local
    # credentials while retaining the official SHA pin for app checkout.
    lock = (WF / "cdb-global-writer-validation.yml").read_text(encoding="utf-8")
    paired = lock.split("      - name: Checkout paired private data candidate\n", 1)[1].split("\n      - ", 1)[0]
    assert lock.count("permission-contents: read") == 2
    assert "uses: actions/checkout" not in paired
    assert "python3 scripts/private_ci_guard.py cdb-lock-checkout" in paired
    assert "GH_TOKEN: ${{ steps.research_token_2.outputs.token }}" in paired
    assert "gh api --hostname github.com --method GET repos/BackstageTalks/tbt-data" in paired
    assert '.private == true and .visibility == "private"' in paired
    assert "git clone --quiet --depth=1 --single-branch --branch main --no-tags --no-recurse-submodules" in paired
    assert "https://github.com/BackstageTalks/tbt-data.git private-data" in paired
    assert "GIT_CONFIG_KEY_0=http.https://github.com/.extraheader" in paired
    assert "GIT_CONFIG_KEY_1=http.followRedirects GIT_CONFIG_VALUE_1=false" in paired
    assert "unset auth GH_TOKEN" in paired
    assert "git -C private-data symbolic-ref --short HEAD" in paired
    assert "git -C private-data rev-parse --verify refs/remotes/origin/main" in paired
    assert "git -C private-data config --local --get-regexp" in paired
    shas = {
        "actions/checkout": "11bd71901bbe5b1630ceea73d27597364c9af683",
        "actions/setup-python": "a26af69be951a213d495a4c3e4e4022e16d87065",
        "actions/upload-artifact": "ea165f8d65b6e75b540449e92b4886f43607fa02",
        "actions/download-artifact": "d3f86a106a0bac45b974a628896c90dbdf5c8093",
    }
    for file_name, action_counts in expected.items():
        src = (WF / file_name).read_text(encoding="utf-8")
        for action, count in action_counts.items():
            sha = shas[action]
            assert re.fullmatch(r"[0-9a-f]{40}", sha)
            assert src.count(f"uses: {action}@{sha}") == count, (file_name, action)
            assert not re.search(rf"uses:\s+{re.escape(action)}@v\d+\b", src)
