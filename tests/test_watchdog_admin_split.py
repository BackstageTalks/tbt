"""The live watchdog must reproduce the same admin split that deploys apply."""
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from check_live_ui_revision import revision_files, verify_once
from split_admin import split_admin
from stamp_web_deployment import stamp

SHA = "a" * 40


@pytest.fixture
def release(tmp_path):
    source, served = tmp_path / "source", tmp_path / "served"
    shutil.copytree(ROOT / "web", source / "web")
    (source / "scripts").mkdir()
    for name in ("web_deploy_contract.py", "split_admin.py"):
        shutil.copyfile(ROOT / "scripts" / name, source / "scripts" / name)
    shutil.copytree(source / "web", served)
    split_admin(served)
    stamp(served, SHA)

    def fetch(url):
        path = url.split("?", 1)[0].removeprefix("https://test.invalid").strip("/")
        if path in ("", "follow-the-data"):
            path = "index.html"
        elif path == "auth/action":
            path = "auth/action/index.html"
        return (served / path).read_bytes()

    return source / "web", served, fetch


def test_split_release_is_verified(release):
    web, served, fetch = release
    assert (served / "admin-panel.js").is_file()
    assert verify_once(web, "https://test.invalid", fetch) == SHA


@pytest.mark.parametrize("name", ["admin-panel.js", "admin-csv-export.js", "telegram-admin.css"])
def test_modified_lazy_admin_file_is_rejected(release, name):
    web, served, fetch = release
    with (served / name).open("a", encoding="utf-8") as target:
        target.write("\n/* tampered */\n")
    with pytest.raises(ValueError, match=name):
        verify_once(web, "https://test.invalid", fetch)


def test_revision_before_the_split_keeps_its_original_files(release):
    web, _, _ = release
    (web.parent / "scripts" / "split_admin.py").unlink()
    files = revision_files(web, SHA)
    assert "admin-panel.js" not in files
    assert files["app.js"] == (web / "app.js").read_bytes()


def test_git_history_uses_the_split_of_the_deployed_commit(release):
    web, served, _ = release
    root = web.parent

    def git(*args):
        return subprocess.run(["git", "-C", str(root), "-c", "user.name=CI", "-c", "user.email=ci@example.test", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("remote", "add", "origin", str(root))
    git("add", ".")
    git("commit", "-qm", "deployed")
    sha = git("rev-parse", "HEAD")
    (root / "scripts" / "split_admin.py").write_text("raise SystemExit(1)\n")
    git("commit", "-qam", "later transform")
    files = revision_files(web, sha)
    for name in ("app.js", "admin-panel.js"):
        assert files[name] == (served / name).read_bytes()


@pytest.mark.parametrize("checkout", ["main", "unmerged"])
def test_unmerged_revision_never_executes_its_split(release, monkeypatch, checkout):
    import check_live_ui_revision as watchdog

    web, _, _ = release
    root = web.parent

    def git(*args):
        return subprocess.run(["git", "-C", str(root), "-c", "user.name=CI", "-c", "user.email=ci@example.test", *args],
                              check=True, capture_output=True, text=True).stdout.strip()

    git("init", "-q", "-b", "main")
    git("add", ".")
    git("commit", "-qm", "release")
    git("remote", "add", "origin", str(root))
    git("checkout", "-qb", "unmerged")
    (root / "scripts" / "split_admin.py").write_text("raise SystemExit(1)\n")
    git("commit", "-qam", "untrusted transform")
    untrusted = git("rev-parse", "HEAD")
    git("checkout", "-q", checkout)
    executed = []
    monkeypatch.setattr(watchdog, "apply_admin_split", lambda *args: executed.append(args))
    with pytest.raises(ValueError, match="not a verified main release"):
        watchdog.revision_files(web, untrusted)
    assert executed == []


def test_split_runs_without_our_environment(release, monkeypatch):
    import check_live_ui_revision as watchdog

    web, _, _ = release
    monkeypatch.setenv("BLINQ_WATCHDOG_GITHUB_TOKEN", "synthetic-token")
    files = {name: (web / name).read_bytes() for name in
             ("app.js", "index.html", "admin-csv-export.js", "telegram-admin.css")}
    probe = b"import os, pathlib\npathlib.Path('web/app.js').write_text(str('BLINQ_WATCHDOG_GITHUB_TOKEN' in os.environ))\n"
    assert watchdog.apply_admin_split(files, probe)["app.js"] == b"False"


def test_watchdog_job_only_runs_on_main():
    import yaml

    path = ROOT / ".github/workflows/blinq-ui-production-watchdog.yml"
    job = yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"]["watch"]
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["steps"][0]["with"]["persist-credentials"] is False
