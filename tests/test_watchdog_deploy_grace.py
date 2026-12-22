"""Synthetic-only tests of the production watchdog CLI and Actions proof."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from scripts import check_live_ui_revision as watchdog
from scripts import watchdog_deploy_grace as grace

EXPECTED, LIVE = "a" * 40, "b" * 40
REPO, RUN = "SyntheticOwner/TestRepo", 8901
NOW = datetime(2034, 7, 15, 8, tzinfo=timezone.utc)


def run(path=grace.CI, **override):
    return {
        "id": RUN, "path": path, "event": "push", "head_sha": EXPECTED,
        "status": "in_progress", "conclusion": None, "head_branch": "main",
        "head_repository": {"full_name": REPO}, "run_attempt": 1,
        "created_at": (NOW - timedelta(minutes=2)).isoformat(),
        "head_commit": {"id": EXPECTED, "timestamp": (NOW - timedelta(minutes=2)).isoformat()},
        **override,
    }


def checks(**override):
    return {
        "name": "checks", "head_sha": EXPECTED, "run_id": RUN,
        "status": "in_progress", "conclusion": None,
        "started_at": (NOW - timedelta(minutes=1)).isoformat(),
        "completed_at": None, "steps": [{"name": "verify", "conclusion": None}], **override,
    }


def upload_job(path=grace.CI, **override):
    name, step = grace.PUBLISHERS[path]
    return {
        **checks(), "name": name,
        "steps": [{"name": step, "status": "in_progress", "conclusion": None,
                   "started_at": (NOW - timedelta(seconds=30)).isoformat(),
                   "completed_at": None}],
        **override,
    }


def proof(r, jobs, *, explicit=True, now=NOW):
    return grace.evaluate_proof(r, jobs, repo=REPO, expected_sha=EXPECTED,
                                explicit_ci=explicit, now=now)


class Time:
    elapsed = 0.0

    def pause(self, seconds):
        self.elapsed += seconds

    def now(self):
        return NOW + timedelta(seconds=self.elapsed)


def reader(*, initial=None, later=None, bad_comparison=False):
    reads = []
    initial = (run(), [checks()]) if initial is None else initial
    later = initial if later is None else later

    def get(path):
        reads.append(path)
        if path.startswith("compare/"):
            return {"status": "ahead", "behind_by": int(bad_comparison), "ahead_by": 2,
                    "base_commit": {"sha": LIVE}, "merge_base_commit": {"sha": LIVE}}
        if path.startswith("actions/runs?"):
            return {"workflow_runs": [initial[0]]}
        if path == f"actions/runs/{RUN}":
            return later[0]
        if path.startswith(f"actions/runs/{RUN}/jobs"):
            return {"jobs": later[1] if f"actions/runs/{RUN}" in reads else initial[1]}
        raise AssertionError("Unknown fixture route")
    return get, reads


def wait(read, probe, *, seconds=40, explicit=True):
    clock = Time()
    result = grace.wait_for_exact_deploy(
        live_sha=LIVE, expected_sha=EXPECTED, repo=REPO, explicit_ci=explicit,
        read=read, probe=probe, monotonic=lambda: clock.elapsed, clock=clock.now,
        pause=clock.pause, wait_seconds=seconds, poll_seconds=5,
    )
    return result, clock.elapsed


class DeploymentGraceTests(TestCase):
    def test_real_current_ci_predicate_and_exact_commit_marker_are_required(self):
        source = (Path(__file__).resolve().parents[1] / ".github/workflows/ci.yml").read_text()
        self.assertTrue(grace.explicit_main_push_deploy(source, "Synthetic [deploy-current]"))
        self.assertFalse(grace.explicit_main_push_deploy(source, "ordinary CI"))
        self.assertFalse(grace.explicit_main_push_deploy(source, "[deploy-current] [audit-only]"))
        self.assertFalse(grace.explicit_main_push_deploy(source.replace("needs: checks", "needs: arbitrary"),
                                                        "[deploy-current]"))

    def test_explicit_running_or_queued_push_has_original_nonrenewable_deadline(self):
        original = (NOW - timedelta(minutes=2))
        self.assertEqual(proof(run(), [checks()]).deadline, original + grace.MAX_CI_GRACE)
        queued = proof(run(status="queued"), [checks(status="queued", started_at=None, steps=[])])
        self.assertEqual(queued.phase, "explicit_main_push_ci")
        self.assertIsNone(proof(run(), [], explicit=True))
        self.assertIsNone(proof(run(), [checks()], explicit=False))
        self.assertIsNone(proof(run(run_attempt=2), [checks()]))
        prior_commit = {"id": EXPECTED, "timestamp": (NOW - grace.MAX_CI_GRACE).isoformat()}
        self.assertIsNone(proof(run(head_commit=prior_commit), [checks()]))
        self.assertIsNone(proof(run(head_commit={"id": LIVE, "timestamp": original.isoformat()}), [checks()]))
        expired = run(created_at=(NOW - grace.MAX_CI_GRACE).isoformat())
        self.assertIsNone(proof(expired, [checks()]))

    def test_actual_upload_is_allowed_without_guessing_ci_marker(self):
        path = ".github/workflows/data.yml"
        accepted = proof(run(path, event="workflow_dispatch"), [upload_job(path)], explicit=False)
        self.assertEqual(accepted.phase, "exact_upload")
        for changes in ({"head_sha": LIVE}, {"head_branch": "other"},
                        {"head_repository": {"full_name": "other/repo"}},
                        {"event": "pull_request"}, {"run_attempt": 2}):
            self.assertIsNone(proof(run(path, **changes), [upload_job(path)], explicit=False))

    def test_failure_unknown_and_completed_never_allow_grace(self):
        for checked in (
            checks(status="completed", conclusion="failure"),
            checks(status="in_progress", steps=[{"conclusion": "failure"}]),
            checks(head_sha=LIVE), checks(status="unknown"),
        ):
            self.assertIsNone(proof(run(), [checked]))
        self.assertIsNone(proof(run(status="completed", conclusion="success"), [checks()]))
        for status, conclusion in (("completed", "skipped"), ("completed", "failure")):
            self.assertIsNone(proof(run(), [checks(), upload_job(status=status, conclusion=conclusion)]))
        skipped_upload = upload_job()
        skipped_upload["steps"][0].update(status="completed", conclusion="skipped")
        self.assertIsNone(proof(run(), [checks(), skipped_upload]))
        self.assertIsNone(proof(run(), [checks(), upload_job(steps=[])]))

    def test_stale_waits_only_for_verified_exact_running_release_and_rechecks_bytes(self):
        get, reads = reader()
        replies = iter([("stale", LIVE), ("current", EXPECTED)])
        outcome, elapsed = wait(get, lambda _: next(replies))
        self.assertEqual((outcome, elapsed), ("current", 10))
        self.assertIn(f"actions/runs/{RUN}", reads)

    def test_wrong_sha_no_job_or_nonancestor_never_starts_grace(self):
        for get, _ in (
            reader(initial=(run(head_sha=LIVE), [checks()])),
            reader(initial=(run(), [])),
            reader(bad_comparison=True),
        ):
            self.assertEqual(wait(get, lambda _: self.fail("must not probe")), ("stale", 0))

    def test_proof_disappearing_or_failure_returns_to_original_escalation(self):
        for changed in (
            (run(status="completed", conclusion="failure"), []),
            (run(status="completed", conclusion="success"), []),
            (run(run_attempt=2), [checks()]),
            (run(), [checks(status="unknown")]),
        ):
            get, _ = reader(later=changed)
            self.assertEqual(wait(get, lambda _: ("stale", LIVE)), ("stale", 5))

    def test_timeout_is_fixed_even_if_ci_keeps_running(self):
        get, _ = reader()
        self.assertEqual(wait(get, lambda _: ("stale", LIVE), seconds=12), ("stale", 12))
        self.assertEqual(wait(get, lambda _: ("timeout", None)), ("stale", 5))

    def test_byte_or_stamp_mismatch_during_grace_is_not_deferred(self):
        get, reads = reader()
        self.assertEqual(wait(get, lambda _: ("unverified", None)), ("unverified", 5))
        self.assertNotIn(f"actions/runs/{RUN}", reads)


class WatchdogCliTests(TestCase):
    def main(self, probes, grace_result=None):
        args = ["check", "--require-current", "--await-exact-deploy", "--retries", str(len(probes)), "--delay", "0"]
        with (patch("sys.argv", args),
              patch.object(watchdog, "verify_current", side_effect=probes),
              patch.object(watchdog, "try_exact_deploy_grace", return_value=grace_result) as deferred):
            code = watchdog.main()
        return code, deferred.call_count

    def test_cli_passes_only_after_full_verification(self):
        stale = watchdog.StaleServingRelease(LIVE, ["web/app.js"])
        self.assertEqual(self.main([stale, stale], "current"), (0, 1))
        self.assertEqual(self.main([stale, stale], "stale"), (2, 1))
        self.assertEqual(self.main([stale, stale], "unverified"), (1, 1))

    def test_cli_never_uses_deploy_to_hide_bad_asset_manifest_or_changed_identity(self):
        bad = ValueError("outdated or modified frontend file: app.js")
        stale = watchdog.StaleServingRelease(LIVE, ["web/app.js"])
        self.assertEqual(self.main([bad, stale], "current"), (1, 0))
        self.assertEqual(self.main([bad, bad], "current"), (1, 0))
        shifted = watchdog.StaleServingRelease("c" * 40, ["web/app.js"])
        self.assertEqual(self.main([stale, shifted], "current"), (1, 0))

    def test_child_uses_full_cli_and_bounds_probe(self):
        args = SimpleNamespace(web=Path("web"), url="http://example.invalid", token="fixture")
        process = SimpleNamespace(returncode=2, stdout=f"BLINQ_WATCHDOG_STALE_VERIFIED {LIVE}\n", stderr="")
        with patch.object(watchdog.subprocess, "run", return_value=process) as run_cli:
            self.assertEqual(watchdog.recheck_cli(args, 4), ("stale", LIVE))
        self.assertIn("--require-current", run_cli.call_args.args[0])
        self.assertNotIn("--await-exact-deploy", run_cli.call_args.args[0])
        self.assertEqual(run_cli.call_args.kwargs["timeout"], 4)

    def test_bounded_cli_probe_checks_actual_bytes_and_full_currentness(self):
        import contextlib
        from functools import partial
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import io
        import json
        from pathlib import Path
        import subprocess
        import tempfile
        from threading import Thread

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            web = root / "web"
            web.mkdir()

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            git("init", "-q")
            git("config", "user.email", "synthetic@example.invalid")
            git("config", "user.name", "Fixture")
            html = '<head>\n  <title>Fixture</title>\n  <script src="/app.js?v=1"></script>\n</head>\n'
            assets = {name: b"fixture bytes " + name.encode() for name in watchdog.FRONTEND_FILES}
            assets["release.json"] = b'{"patch":"fixture-patch","visual_revision":"fixture-rev"}'
            for name, payload in assets.items():
                (web / name).write_bytes(payload)
            (web / "index.html").write_text(html)
            git("add", "web")
            git("commit", "-qm", "Synthetic immutable deployed release")
            previous = git("rev-parse", "HEAD")
            (web / "app.js").write_bytes(b"new main bytes")
            git("add", "web/app.js")
            git("commit", "-qm", "Synthetic newer release")
            current = git("rev-parse", "HEAD")

            files = {}

            def serve(sha, supplied):
                files.clear()
                files.update({"/" + name: payload for name, payload in supplied.items()})
                stamped = html.replace(
                    "  <title>Fixture</title>",
                    f'  <meta name="blinq-deployment-sha" content="{sha}" />\n  <title>Fixture</title>',
                ).replace('app.js?v=1"', f'app.js?v=1&deploy={sha[:12]}"')
                files["/"] = files["/follow-the-data/"] = stamped.encode()
                files["/deployment.json"] = json.dumps({
                    "git_sha": sha, "patch": "fixture-patch", "visual_revision": "fixture-rev",
                    "files_sha256": {
                        name: watchdog.sha256(supplied[name]) for name in watchdog.STAMPED_FILES
                    },
                }).encode()

            class Handler(BaseHTTPRequestHandler):
                def log_message(self, *args):
                    pass

                def do_GET(self):
                    data = files.get(self.path.split("?", 1)[0])
                    self.send_response(200 if data is not None else 404)
                    self.end_headers()
                    self.wfile.write(data or b"")

            with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
                server_thread = Thread(target=server.serve_forever, daemon=True)
                server_thread.start()
                try:
                    args = SimpleNamespace(
                        web=web, url=f"http://127.0.0.1:{server.server_port}", token="synthetic",
                    )
                    verify = partial(watchdog.recheck_cli, args, 8)
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                        serve(previous, assets)
                        self.assertEqual(verify(), ("stale", previous))
                        files["/app.js"] = b"altered live bytes"
                        self.assertEqual(verify(), ("unverified", None))
                        serve(current, {**assets, "app.js": b"new main bytes"})
                        self.assertEqual(verify(), ("current", None))
                finally:
                    server.shutdown()
                    server_thread.join()


class QueuedDeployTests(TestCase):
    """A deploy that waits for the production lock is not an incident (22 Dec 2026)."""
    LIVE, HEAD = "a" * 40, "b" * 40

    def ask(self, minutes=40, run=None, jobs=None, behind=0):
        from datetime import datetime, timedelta, timezone
        from scripts.watchdog_deploy_grace import queued_deploy
        now = datetime(2026, 12, 22, 15, 50, tzinfo=timezone.utc)
        oldest = (now - timedelta(minutes=minutes)).isoformat()
        run = {"id": 7, "head_sha": self.HEAD, "event": "push", "status": "pending", **(run or {})}
        jobs = [{"name": "checks", "status": "queued", "conclusion": None}] if jobs is None else jobs

        def read(path):
            if path.startswith("compare/"):
                return {"status": "ahead", "behind_by": behind, "ahead_by": 2,
                        "base_commit": {"sha": self.LIVE}, "merge_base_commit": {"sha": self.LIVE},
                        "commits": [{"commit": {"committer": {"date": oldest}}}]}
            return {"jobs": jobs} if path.endswith("jobs?per_page=100") else {"workflow_runs": [run]}

        return queued_deploy(read, live_sha=self.LIVE, expected_sha=self.HEAD, now=now)

    def test_waiting_deploy_is_accepted(self):
        self.assertEqual(self.ask(), 7)
        done = {"name": "checks", "status": "completed", "conclusion": "success"}
        waiting = {"name": "deploy", "status": "pending", "conclusion": None}
        self.assertEqual(self.ask(run={"status": "in_progress"}, jobs=[done, waiting]), 7)

    def test_everything_else_stays_an_incident(self):
        self.assertIsNone(self.ask(minutes=90))  # oldest missing commit, so merges cannot extend it
        self.assertIsNone(self.ask(behind=1))
        self.assertIsNone(self.ask(run={"status": "completed"}))
        self.assertIsNone(self.ask(run={"head_sha": "c" * 40}))
        self.assertIsNone(self.ask(run={"event": "pull_request"}))
        self.assertIsNone(self.ask(run={"head_commit": {"message": "Report [audit-only]"}}))
        self.assertIsNone(self.ask(jobs=[{"name": "checks", "status": "completed", "conclusion": "failure"}]))
        self.assertIsNone(self.ask(jobs=[{"name": "deploy", "status": "completed", "conclusion": "skipped"}]))
