"""Offline regression tests for the live Azure UI drift watchdog."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.check_live_ui_revision import pending_deploy_age_seconds, FRONTEND_FILES, STAMPED_FILES, original_index, revision_files, sha256, verify_once
from scripts.stamp_web_deployment import stamp

SHA = "a" * 40


class UiWatchdogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.web = Path(self.tmp.name)
        self.files = {}
        for name in FRONTEND_FILES:
            data = b'{"release":"7.3.6","patch":"736-r61","visual_revision":"green-login-loader-20260924"}' if name == "release.json" else (b"current_" + name.encode())
            (self.web / name).write_bytes(data)
            self.files["/" + name] = data

        self.html = '<!doctype html>\n<head>\n  <title>BlinQ</title>\n  <script src="/app.js?v=1"></script>\n</head>\n'
        (self.web / "index.html").write_text(self.html, encoding="utf-8")
        live_html = self.html.replace(
            "  <title>BlinQ</title>",
            f'  <meta name="blinq-deployment-sha" content="{SHA}" />\n  <title>BlinQ</title>',
        ).replace('app.js?v=1"', f'app.js?v=1&deploy={SHA[:12]}"')
        self.files["/"] = live_html.encode()
        self.files["/follow-the-data/"] = live_html.encode()
        marker = {
            "git_sha": SHA,
            "patch": "736-r61",
            "visual_revision": "green-login-loader-20260924",
            "files_sha256": {
                name: sha256(self.files["/" + name]) for name in STAMPED_FILES
            },
        }
        self.files["/deployment.json"] = json.dumps(marker).encode()

    def fetch(self, url):
        route = url.split("?")[0].split("test.invalid")[-1]
        return self.files[route]

    def test_current_site_passes_when_deployment_sha_is_not_main(self):
        self.assertEqual(verify_once(self.web, "https://test.invalid", self.fetch), SHA)

    def test_newer_checkout_is_not_falsely_treated_as_live_drift(self):
        # Azure's valid deployed SHA is older than the CI checkout. The
        # immutable release is the source of truth; a later HEAD is unrelated.
        original = {name: (self.web / name).read_bytes()
                    for name in (*FRONTEND_FILES, "index.html")}
        (self.web / "app.js").write_bytes(b"new_head_app")
        (self.web / "index.html").write_text("<html>new main HTML</html>")
        expected = lambda _web, sha: original if sha == SHA else None
        self.assertEqual(verify_once(self.web, "https://test.invalid", self.fetch,
                                     source_loader=expected), SHA)
        # A genuine cross-route drift still fails even against the right SHA.
        self.files["/follow-the-data/"] = b"<html>broken SPA route</html>"
        with self.assertRaisesRegex(ValueError, "/follow-the-data/"):
            verify_once(self.web, "https://test.invalid", self.fetch,
                        source_loader=expected)

    def test_invalid_revision_fails_closed_even_if_current_files_match(self):
        with self.assertRaisesRegex(ValueError, "Cannot verify"):
            verify_once(self.web, "https://test.invalid", self.fetch,
                        source_loader=lambda *_: (_ for _ in ()).throw(
                            ValueError("Cannot verify exact deployed revision from Git history")))

    def test_revision_files_reads_actual_git_commit_not_newer_checkout(self):
        root = self.web / "checkout"
        web = root / "web"
        web.mkdir(parents=True)
        for name in (*FRONTEND_FILES, "index.html"):
            shutil.copy2(self.web / name, web / name)
        def git(*args):
            return subprocess.run(["git", "-C", str(root), *args],
                                  check=True, capture_output=True).stdout.decode().strip()
        git("init", "-q")
        git("config", "user.email", "ci@example.test")
        git("config", "user.name", "CI")
        git("add", "web")
        git("commit", "-qm", "first deployed frontend")
        deployed_sha = git("rev-parse", "HEAD")
        original = revision_files(web, deployed_sha)
        (web / "app.js").write_text("newer main release")
        (web / "index.html").write_text("<html>new main</html>")
        # HEAD equality must not make uncommitted work trusted release evidence.
        self.assertEqual(revision_files(web, deployed_sha), original)
        git("add", "web")
        git("commit", "-qm", "later checkout revision")
        checked = revision_files(web, deployed_sha)
        self.assertEqual(checked, original)
        self.assertNotEqual(checked["app.js"], (web / "app.js").read_bytes())

    def test_direct_cli_import_can_load_optimizer(self):
        # CI executes scripts/check_live_ui_revision.py directly, not as a package.
        script_dir = Path(__file__).resolve().parents[1] / "scripts"
        probe = (
            "import sys, pathlib, unittest.mock; "
            f"sys.path.insert(0, {str(script_dir)!r}); "
            "import check_live_ui_revision as mod; "
            "import optimize_web_assets as optimizer; "
            "files={'app.js':b'code','blinq-app.css':b'css','release.json':b'{}'}; "
            "fake=lambda web,out: (out.mkdir(parents=True,exist_ok=True), "
            "[(out/name).write_bytes(files[name]) for name in optimizer.ASSETS]); "
            "p=unittest.mock.patch.object(optimizer,'build',fake); "
            "p.start(); "
            "result=mod.build_optimized_revision(files); "
            "assert result['app.js']==b'code'; "
            "p.stop()"
        )
        completed = subprocess.run(
            [__import__("sys").executable, "-c", probe],
            cwd=self.web, capture_output=True, text=True,
        )
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_exact_optimized_deployment_passes_and_modified_js_is_rejected(self):
        # The production pipeline intentionally rewrites whitespace in JS/CSS.
        # Trust neither the live checksum manifest nor the CDN without
        # reproducing those bytes from the immutable Git sources.
        release = json.loads(self.files["/release.json"])
        visual = release["visual_revision"]
        app = (f"/* BlinQ visual revision: {visual} */\n"
               "function verifiedAceProviderOdds(){}").encode()
        css = (b"/* BlinQ runtime patch 7.3.6-r61 */\n"
               b"/* BlinQ visual revision green-login-loader-20260924 */\nbody{}")
        self.files["/app.js"] = app
        self.files["/blinq-app.css"] = css
        meta = json.loads(self.files["/deployment.json"])
        for name in ("app.js", "blinq-app.css"):
            meta["files_sha256"][name] = sha256(self.files["/" + name])
        self.files["/deployment.json"] = json.dumps(meta).encode()

        calls = []
        def reproducible_build(raw):
            calls.append(True)
            return {**raw, "app.js": app, "blinq-app.css": css}

        self.assertEqual(verify_once(
            self.web, "https://test.invalid", self.fetch,
            optimized_builder=reproducible_build
        ), SHA)
        self.assertEqual(len(calls), 1)

        # Even a forged, internally consistent deployment.json cannot pass
        # if its JS differs from the reproducibly optimized Git source.
        self.files["/app.js"] = app + b"malicious change"
        meta["files_sha256"]["app.js"] = sha256(self.files["/app.js"])
        self.files["/deployment.json"] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "app.js"):
            verify_once(self.web, "https://test.invalid", self.fetch,
                        optimized_builder=reproducible_build)

    def test_detects_stale_app_even_with_success_http(self):
        self.files["/app.js"] = b"old_application"
        with self.assertRaisesRegex(ValueError, "app.js"):
            verify_once(self.web, "https://test.invalid", self.fetch)

    def test_detects_stale_spa_route_even_if_root_is_current(self):
        self.files["/follow-the-data/"] = b"<html>old login</html>"
        with self.assertRaisesRegex(ValueError, "/follow-the-data/"):
            verify_once(self.web, "https://test.invalid", self.fetch)

    def test_detects_mismatched_html_even_with_valid_sha(self):
        self.files["/"] = self.files["/"].replace(b"BlinQ", b"OldBlinQ")
        with self.assertRaisesRegex(ValueError, "HTML on /"):
            verify_once(self.web, "https://test.invalid", self.fetch)

    def test_detects_invalid_deployment_integrity(self):
        meta = json.loads(self.files["/deployment.json"])
        meta["files_sha256"]["app.js"] = "0" * 64
        self.files["/deployment.json"] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "checksum: app.js"):
            verify_once(self.web, "https://test.invalid", self.fetch)

    def test_stamp_reversal_keeps_unrelated_query_parts(self):
        html = '<meta name="blinq-deployment-sha" content="' + SHA + '" />\n<script src="/app.js?v=1&deploy=' + SHA[:12] + '&other=1"></script>'
        self.assertIn("v=1&other=1", original_index(html))
        self.assertNotIn(SHA, original_index(html))

    def complete_site(self):
        """Publish an isolated three-entrypoint v2 fixture from pinned source."""
        html = '<head>\n  <title>BlinQ</title>\n' + "\n".join(
            f'<link rel="stylesheet" href="/{name}?v=1">' if name.endswith(".css")
            else f'<script src="/{name}?v=1"></script>' for name in STAMPED_FILES)
        html += '\n<link rel="stylesheet" href="/blinq-unified-skin.css">\n</head>'
        (self.web / "index.html").write_text(html)
        (self.web / "blinq-unified-skin.css").write_bytes(b"body{color:green}")
        (self.web / "match-popout.html").write_text('<head><title>Popup</title><script src="/match-popout.js"></script></head>')
        (self.web / "match-popout.js").write_bytes(b"/* popup */")
        (self.web / "auth/action").mkdir(parents=True)
        (self.web / "auth/action/index.html").write_text('<head><title>Account</title><script src="action.js"></script></head>')
        (self.web / "auth/action/action.js").write_bytes(b"/* account */")
        source = {str(path.relative_to(self.web)): path.read_bytes()
                  for path in self.web.rglob("*") if path.is_file()}
        source["__deployment_manifest_version__"] = b"2"
        stamp(self.web, SHA)
        self.files = {"/" + str(path.relative_to(self.web)): path.read_bytes()
                      for path in self.web.rglob("*") if path.is_file()}
        self.files["/"] = self.files["/index.html"]
        self.files["/follow-the-data/"] = self.files["/index.html"]
        self.files["/auth/action"] = self.files["/auth/action/index.html"]
        return lambda _web, _sha: source

    def test_complete_manifest_verifies_new_assets_and_all_entrypoints(self):
        loader = self.complete_site()
        self.assertEqual(verify_once(self.web, "https://test.invalid", self.fetch,
                                    source_loader=loader), SHA)
        self.files["/blinq-unified-skin.css"] = b"stale styles"
        # Forging a matching live hash does not hide divergence from Git.
        meta = json.loads(self.files["/deployment.json"])
        meta["files_sha256"]["blinq-unified-skin.css"] = sha256(self.files["/blinq-unified-skin.css"])
        self.files["/deployment.json"] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "blinq-unified-skin.css"):
            verify_once(self.web, "https://test.invalid", self.fetch, source_loader=loader)

    def test_complete_manifest_cannot_omit_an_asset_or_downgrade(self):
        loader = self.complete_site()
        original = self.files["/deployment.json"]
        meta = json.loads(original)
        del meta["files_sha256"]["blinq-unified-skin.css"]
        self.files["/deployment.json"] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "every source script/stylesheet"):
            verify_once(self.web, "https://test.invalid", self.fetch, source_loader=loader)
        meta = json.loads(original)
        del meta["asset_manifest_version"]
        self.files["/deployment.json"] = json.dumps(meta).encode()
        with self.assertRaisesRegex(ValueError, "complete asset manifest required by its source"):
            verify_once(self.web, "https://test.invalid", self.fetch, source_loader=loader)

    def test_popup_and_account_action_must_match_exact_stamped_html(self):
        loader = self.complete_site()
        for path in ("/match-popout.html", "/auth/action"):
            with self.subTest(path=path):
                original = self.files[path]
                self.files[path] = original.replace(b"?deploy=" + SHA[:12].encode(), b"?deploy=" + b"b" * 12)
                with self.assertRaisesRegex(ValueError, "modified HTML"):
                    verify_once(self.web, "https://test.invalid", self.fetch, source_loader=loader)
                self.files[path] = original

    def test_manifest_requirement_and_asset_inventory_are_pinned_to_source_commit(self):
        root = self.web / "checkout"
        web = root / "web"
        web.mkdir(parents=True)
        for name in (*FRONTEND_FILES, "index.html"):
            shutil.copy2(self.web / name, web / name)
        (web / "index.html").write_text(self.html.replace("</head>", '<link rel="stylesheet" href="/extra.css">\n</head>'))
        (web / "extra.css").write_bytes(b"extra-css")
        (root / "scripts").mkdir()
        (root / "scripts/web_deploy_contract.py").write_text("DEPLOYMENT_MANIFEST_VERSION = 2\n")
        def git(*args):
            return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True).stdout.decode().strip()
        git("init", "-q")
        git("config", "user.email", "ci@example.test")
        git("config", "user.name", "CI")
        git("add", ".")
        git("commit", "-qm", "complete deployment contract")
        sha = git("rev-parse", "HEAD")
        (root / "scripts/web_deploy_contract.py").write_text("DEPLOYMENT_MANIFEST_VERSION = 1\n")
        files = revision_files(web, sha)
        self.assertEqual(files["__deployment_manifest_version__"], b"2")
        self.assertEqual(files["extra.css"], b"extra-css")


    def test_pending_deploy_age_dates_oldest_undeployed_runtime_commit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            env = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                   "GIT_COMMITTER_EMAIL": "t@t", "PATH": __import__("os").environ["PATH"]}
            run = lambda *a, **kw: subprocess.run(["git", "-C", tmp, *a], check=True,
                                                  capture_output=True, text=True, env={**env, **kw})
            run("init", "-q")
            (root / "web").mkdir()
            (root / "web/app.js").write_text("1")
            run("add", "-A"); run("commit", "-qm", "a", GIT_COMMITTER_DATE="1000000000 +0000")
            live = run("rev-parse", "HEAD").stdout.strip()
            self.assertIsNone(pending_deploy_age_seconds(root, live, now=1000000100))
            (root / "web/app.js").write_text("2")
            run("add", "-A"); run("commit", "-qm", "b", GIT_COMMITTER_DATE="1000000600 +0000")
            self.assertEqual(pending_deploy_age_seconds(root, live, now=1000001200), 600)
            self.assertIsNone(pending_deploy_age_seconds(root, "0" * 40, now=1000001200))

if __name__ == "__main__":
    unittest.main()
