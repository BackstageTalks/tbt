"""Regression tests for the small, shared web deploy contract."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from optimize_web_assets import ASSETS as OPTIMIZER_ASSETS  # noqa: E402
from stamp_web_deployment import ASSETS as STAMP_ASSETS, stamp  # noqa: E402
from web_deploy_contract import (  # noqa: E402
    DEPLOYED_ASSETS, OPTIMIZED_ASSETS, asset_references, read_release,
    remove_deployment_query, version_asset_url,
)


class WebDeployContractTests(unittest.TestCase):
    def test_optimizer_and_stamper_preserve_exact_asset_sets(self):
        self.assertEqual(OPTIMIZER_ASSETS, ("app.js", "blinq-app.css"))
        self.assertEqual(STAMP_ASSETS, ("blinq-app.css", "app.js", "auth.js", "responsive.js"))
        self.assertEqual(OPTIMIZER_ASSETS, OPTIMIZED_ASSETS)
        self.assertEqual(STAMP_ASSETS, DEPLOYED_ASSETS)

    def test_twice_stamped_artifacts_remain_identical_and_hash_match(self):
        with tempfile.TemporaryDirectory() as folder:
            web = Path(folder)
            release = {"patch": "736-r33", "visual_revision": "test-visual"}
            (web / "release.json").write_text(json.dumps(release), encoding="utf-8")
            self.assertEqual(read_release(web), release)
            sha = "1" * 40
            html = ['  <title>BlinQ · Tennis Intelligence</title>']
            for name in DEPLOYED_ASSETS:
                data = (name * 5).encode("utf-8")
                (web / name).write_bytes(data)
                html.append(f'<link rel="stylesheet" href="/{name}?v=7360&p=33" />' if name.endswith(".css")
                            else f'<script src="/{name}?v=7360&p=33"></script>')
            (web / "index.html").write_text("\n".join(html) + "\n", encoding="utf-8")
            first = stamp(web, sha)
            html_first = (web / "index.html").read_text(encoding="utf-8")
            second = stamp(web, sha)
            self.assertEqual(first, second)
            self.assertEqual((web / "index.html").read_text(encoding="utf-8"), html_first)
            self.assertEqual(first["git_sha"], sha)
            self.assertEqual(first["asset_manifest_version"], 2)
            self.assertEqual(first["entrypoints_sha256"]["index.html"],
                             hashlib.sha256(html_first.encode()).hexdigest())
            self.assertEqual(html_first.count('name="blinq-deployment-sha"'), 1)
            self.assertEqual(html_first.count("&deploy=" + sha[:12]), 4)
            self.assertEqual(len(first["files_sha256"]), 4)
            for name in DEPLOYED_ASSETS:
                self.assertEqual(first["files_sha256"][name],
                                 hashlib.sha256((web / name).read_bytes()).hexdigest())
            self.assertEqual(json.loads((web / "deployment.json").read_text()), first)
            # A new deploy must invalidate the old browser cache even when
            # release version and committed query strings are unchanged.
            next_sha = "2" * 40
            newer = stamp(web, next_sha)
            updated_html = (web / "index.html").read_text(encoding="utf-8")
            self.assertEqual(newer["git_sha"], next_sha)
            self.assertEqual(updated_html.count("&deploy=" + next_sha[:12]), 4)
            self.assertNotIn("&deploy=" + sha[:12], updated_html)
            self.assertEqual(newer["files_sha256"], first["files_sha256"])

    def test_all_entrypoint_assets_are_stamped_without_touching_data_or_external_urls(self):
        with tempfile.TemporaryDirectory() as folder:
            web = Path(folder)
            (web / "release.json").write_text('{"patch":"736-r61","visual_revision":"test"}')
            assets = (*DEPLOYED_ASSETS, "mobile.css", "mobile.js", "popup.js", "auth/action/action.js")
            for name in assets:
                (web / name).parent.mkdir(parents=True, exist_ok=True)
                (web / name).write_text("/* " + name + " */")
            html = '<head><title>Test</title>\n' + "\n".join(
                f'<link rel="stylesheet" href="/{name}">' if name.endswith(".css")
                else f'<script src="/{name}?v=1"></script>' for name in DEPLOYED_ASSETS)
            html += '''
<link rel='stylesheet' href='/mobile.css#theme'>
<script data-label="src='unrelated.js'" src="/mobile.js?v=1&amp;other=2#boot"></script>
<script src="https://cdn.example.test/external.js"></script>
<script src="//cdn.example.test/other.js"></script>
<script type="application/json" src="/config/data.json"></script>
<link rel="preload" href="/assets/photo.webp">
<img src="/assets/photo.webp?v=1">
<!-- <script src="/not-an-asset.js"></script> -->
</head>'''
            (web / "index.html").write_text(html)
            (web / "match-popout.html").write_text('<head><title>Popup</title><script src="popup.js"></script></head>')
            (web / "auth/action/index.html").write_text('<head><title>Account</title><script src="action.js"></script></head>')
            sha = "a" * 40
            marker = stamp(web, sha)
            self.assertEqual(set(marker["files_sha256"]), set(assets))
            self.assertEqual(set(marker["entrypoints_sha256"]), {"index.html", "match-popout.html", "auth/action/index.html"})
            stamped = (web / "index.html").read_text()
            self.assertIn("/mobile.css?deploy=" + sha[:12] + "#theme", stamped)
            self.assertIn("&amp;other=2&amp;deploy=" + sha[:12] + "#boot", stamped)
            for unchanged in ('https://cdn.example.test/external.js', '//cdn.example.test/other.js',
                              '/config/data.json', '/assets/photo.webp?v=1'):
                self.assertIn('src="' + unchanged + '"', stamped)
            self.assertIn('src="action.js?deploy=' + sha[:12] + '"', (web / "auth/action/index.html").read_text())
            self.assertEqual(stamp(web, sha), marker)
            self.assertEqual((web / "index.html").read_text(), stamped)
            next_sha = "b" * 40
            stamp(web, next_sha)
            self.assertNotIn("deploy=" + sha[:12], (web / "match-popout.html").read_text())
            self.assertIn("deploy=" + next_sha[:12], (web / "match-popout.html").read_text())

    def test_cache_keys_preserve_queries_and_fragments(self):
        sha = "a" * 40
        for url in ("/app.js", "/app.js#boot", "/app.js?v=1&x=2#boot", "/app.js?v=1&amp;x=2#boot"):
            versioned = version_asset_url(url, sha)
            self.assertEqual(remove_deployment_query(versioned), url)
            self.assertEqual(version_asset_url(versioned, sha), versioned)
        self.assertEqual(remove_deployment_query("/app.js?deploy=" + sha[:12] + "&v=1"), "/app.js?v=1")

    def test_missing_or_escaping_assets_fail_before_html_is_written(self):
        with tempfile.TemporaryDirectory() as folder:
            web = Path(folder)
            (web / "release.json").write_text('{"patch":"736-r61","visual_revision":"test"}')
            html = '<title>Test</title>\n' + "\n".join(
                f'<link rel="stylesheet" href="/{name}">' if name.endswith(".css")
                else f'<script src="/{name}"></script>' for name in DEPLOYED_ASSETS)
            (web / "index.html").write_text(html)
            with self.assertRaises(FileNotFoundError):
                stamp(web, "a" * 40)
            self.assertEqual((web / "index.html").read_text(), html)
            with self.assertRaisesRegex(ValueError, "outside"):
                asset_references('<script src="../secret.js"></script>')


if __name__ == "__main__":
    unittest.main()
