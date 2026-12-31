import atexit
import hashlib
import os
import shutil
import uuid
import json
import re
import subprocess
import sys
import tempfile
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

try:
    from .cdb_global_writer_lock import RATE_LIMIT_MAX_WAIT, _rate_limit_delay, _split_http_response
except ImportError:  # standalone scripts with PYTHONPATH=scripts
    from cdb_global_writer_lock import RATE_LIMIT_MAX_WAIT, _rate_limit_delay, _split_http_response

_TRANSIENT_GH_ERROR = re.compile(
    r"(?:HTTP\s+(?:5[0-9]{2})\b|connection reset|timed? out|timeout|temporary failure|TLS handshake|unexpected EOF|EOF)",
    re.IGNORECASE,
)


_GH_TIMEOUT_SECONDS = int(os.environ.get("TBT_GH_TIMEOUT_SECONDS", "1800"))
_URL = re.compile(r"https?://\S+")


_GH_CALLS = Counter()


def _count_gh(args):
    """What this process asks of GitHub, by kind. Downloads cost lookup + file."""
    words = [str(a) for a in args]
    if not _GH_CALLS and os.environ.get("GITHUB_ACTIONS") == "true":
        atexit.register(_report_gh)
    if words[:1] == ["api"]:
        path = next((w for w in words[1:] if w.startswith("repos/")), "")
        kind = "file" if "/releases/assets/" in path and "PATCH" not in words and "DELETE" not in words else "api"
        _GH_CALLS[kind] += 1
    else:
        _GH_CALLS["file"] += words[:2] in (["release", "download"], ["release", "upload"])
        _GH_CALLS["lookup"] += 1


def _report_gh():
    # stderr: several callers parse stdout.
    print(json.dumps({"github_requests": {"program": Path(sys.argv[0]).name,
                                          "estimated": sum(_GH_CALLS.values()), **_GH_CALLS}},
                     sort_keys=True), file=sys.stderr, flush=True)


def _redact(text):
    """AUD-18: never echo URLs (signed asset links, private paths) into logs."""
    return _URL.sub("<url>", str(text or ""))


def _run_gh(args, *, max_attempts=3):
    """Preserve existing bounded transient retries; handle explicit rate limits separately."""
    command = ["gh", *map(str, args)]
    # For single API requests, preserve the actual response headers for
    # throttling decisions and strip them before returning the original body.
    include = (bool(args) and args[0] == "api"
               and "--paginate" not in args and "--include" not in args and "-i" not in args)
    if include:
        command.insert(2, "--include")
    deadline = time.monotonic() + RATE_LIMIT_MAX_WAIT
    attempt = 0
    while True:
        _count_gh(args)
        try:
            # AUD-10: a hung gh process must not block the run forever.
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=_GH_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            result = subprocess.CompletedProcess(command, 124, "", "gh operation timed out")
        stdout = getattr(result, "stdout", "") or ""
        status, headers, body = _split_http_response(stdout) if include else (None, {}, stdout)
        if include:
            result = subprocess.CompletedProcess(getattr(result, "args", command), result.returncode, body, result.stderr)
        if result.returncode == 0:
            return result
        stderr = result.stderr.strip()
        delay = _rate_limit_delay(status, headers, stderr + "\n" + (body or ""))
        if delay is not None:
            if time.monotonic() + delay >= deadline:
                return result
            print(f"GitHub CLI rate limit; retrying in {delay}s", file=sys.stderr)
            time.sleep(delay)
            if time.monotonic() >= deadline:
                return result
            continue
        # Bare 403/429, auth and missing resources never get rate retries.
        if status in (401, 403, 404, 429) or re.search(r"\bHTTP\s+(401|403|404|429)\b", stderr, re.I):
            return result
        transient = bool(_TRANSIENT_GH_ERROR.search(stderr))
        if list(args[:2]) == ["release", "upload"]:
            transient |= bool(re.search(r"HTTP (?:409|422)\b", stderr, re.I))
        attempt += 1
        if not transient or attempt >= max_attempts:
            return result
        delay = min(2 ** attempt, 16)
        if time.monotonic() + delay >= deadline:
            return result
        print(f"GitHub CLI transient failure; retrying in {delay}s ({attempt + 1}/{max_attempts}): {_redact(stderr)[:220]}",
              file=sys.stderr)
        time.sleep(delay)


def gh(*args):
    result = _run_gh(args)
    if result.returncode:
        raise RuntimeError(f"GitHub CLI operation failed: {_redact(result.stderr.strip())[:500]}")
    return result.stdout


def assert_history_rows_monotonic(previous, proposed, *, approved_removals=None):
    """Reject any CDB year-row regression before publishing a canonical bundle.

    This is a conservation guard, not a replacement for exact identity QA.
    Genuine deletions/corrections require an isolated reviewed recovery path.
    """
    if not isinstance(previous, dict) or not isinstance(proposed, dict):
        raise ValueError("Invalid historical inventory")
    old = previous.get("years")
    new = proposed.get("years")
    if not isinstance(old, dict) or not old or not isinstance(new, dict) or not new:
        raise ValueError("Invalid CDB history years inventory")
    for year, metadata in old.items():
        if not isinstance(metadata, dict) or type(metadata.get("rows")) is not int:
            raise ValueError(f"Old CDB year count invalid: {year}")
        candidate = new.get(year)
        if not isinstance(candidate, dict) or type(candidate.get("rows")) is not int:
            raise ValueError(f"CDB year removed or row count invalid: {year}")
        allowed = len((approved_removals or {}).get(int(year), ()))
        if candidate["rows"] < metadata["rows"] - allowed:
            raise ValueError(
                f"CDB_YEAR_ROW_REGRESSION_BLOCKED year={year} "
                f"previous={metadata['rows']} proposed={candidate['rows']}"
            )



def assert_history_partition_bundle_atomic(paths, remove_names=()):
    """Fail closed when an annual Parquet changes without its year inventory.

    The canonical 78-year manifest is authoritative. A partition-only upload
    would bypass the per-year row conservation guard and could strand readers
    on an inconsistent history snapshot. This check never writes state.
    """
    names = {Path(path).name for path in paths}
    removing = set(map(str, remove_names))
    changed = names | removing
    annual = {name for name in changed if re.fullmatch(r"history-\d{4}\.parquet", name)}
    if annual and "history_manifest.json" not in names:
        raise ValueError("CDB_ANNUAL_MANIFEST_REQUIRED: canonical year mutation without history inventory")
    if "history_manifest.json" in removing:
        raise ValueError("CDB_HISTORY_MANIFEST_REMOVAL_BLOCKED")



def assert_history_identities_conserved(previous_file, candidate_file, *, year, approved_removed_ids=()):
    """Fail before upload if an existing canonical match ID/identity disappears.

    Row-count floors alone cannot detect a delete/rekey replaced by another
    match. The immutable original ID and its UTC kickoff/player orientation
    must remain; corrections require the separate reviewed repair procedure.
    Never print match IDs, player names or canonical stat values.
    """
    import pyarrow.parquet as pq

    fields = ("match_id", "player1_id", "player2_id", "scheduled_at")

    def identities(path):
        source = pq.ParquetFile(path)
        if not set(fields).issubset(source.schema_arrow.names):
            raise ValueError(f"CDB_IDENTITY_SCHEMA_MISSING year={year}")
        rows = {}
        for batch in source.iter_batches(columns=list(fields), batch_size=12000):
            data = batch.to_pydict()
            for mid, p1, p2, instant in zip(*(data[field] for field in fields)):
                if (not mid or not p1 or not p2 or p1 == p2 or
                        instant is None or mid in rows):
                    raise ValueError(f"CDB_IDENTITY_INVALID_OR_DUPLICATE year={year}")
                if (instant.tzinfo is None or
                        instant.astimezone(timezone.utc).year != year):
                    raise ValueError(f"CDB_IDENTITY_WRONG_UTC_YEAR year={year}")
                rows[mid] = (p1, p2, instant)
        if len(rows) != source.metadata.num_rows:
            raise ValueError(f"CDB_IDENTITY_COUNT_MISMATCH year={year}")
        return rows

    original = identities(previous_file)
    proposed = identities(candidate_file)
    old_ids = set(original)
    new_ids = set(proposed)
    approved = set(approved_removed_ids or ())
    removed = old_ids - new_ids
    # Reviewed de-duplication only: exactly the approved IDs may disappear.
    if approved and removed != approved:
        raise ValueError(
            f"CDB_APPROVED_REMOVAL_MISMATCH year={year} "
            f"removed={len(removed)} approved={len(approved)}"
        )
    missing = len(removed - approved)
    altered = sum(original[mid] != proposed[mid] for mid in old_ids & new_ids)
    if missing or altered:
        raise ValueError(
            f"CDB_IDENTITY_CONSERVATION_BLOCKED year={year} "
            f"missing_old_ids={missing} changed_original_identities={altered}"
        )
    return {"year": year, "existing_ids_preserved": len(old_ids),
            "new_ids": len(new_ids - old_ids), "changed_original_identities": 0}


class ReleaseStore:
    def __init__(self, repository, tag, directory, *, require_existing=False, draft=False):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository):
            raise ValueError("Expected owner/repository")
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", tag):
            raise ValueError("Invalid release tag")
        self.repository, self.tag, self.directory = repository, tag, Path(directory)
        info = json.loads(gh("repo", "view", repository, "--json", "visibility"))
        if info.get("visibility") != "PRIVATE":
            raise ValueError("Training data destination must be PRIVATE")
        if draft:
            # The tag endpoint hides drafts; creating a second release here
            # would publish an empty, permanently locked one.
            reserved = json.loads(gh("release", "view", tag, "--repo", repository,
                                     "--json", "isDraft"))
            if reserved.get("isDraft") is not True:
                raise RuntimeError("Reserved draft release was already published")
            self.directory.mkdir(parents=True, exist_ok=True)
            return
        # Look up the exact tag directly. A long release history must not make
        # an existing fixed tag look absent merely because it fell off page 1.
        lookup = _run_gh(
            [
                "api",
                f"repos/{repository}/releases/tags/{tag}",
            ]
        )
        if lookup.returncode:
            stderr = lookup.stderr.strip()
            if (
                "HTTP 404" in stderr
                or "Not Found" in stderr
                or "not found" in stderr.lower()
            ):
                if require_existing:
                    raise FileNotFoundError("Required private release does not exist; read-only snapshot refused")
                gh(
                    "release",
                    "create",
                    tag,
                    "--repo",
                    repository,
                    "--title",
                    "TBT private tennis history",
                    "--notes",
                    "Compact training partitions and resumable download progress. No API credentials.",
                )
            else:
                raise RuntimeError(
                    "GitHub release lookup failed: "
                    + stderr[:500]
                )
        self.directory.mkdir(parents=True, exist_ok=True)

    BUNDLE_MANIFEST = "_tbt_bundle_manifest.json"

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _asset_names(self) -> set[str]:
        # Preserve the normal gh release view contract. A stale tag view can
        # report "release not found" even when the authenticated release ID
        # and its assets exist. Only in that specific case, consult the
        # existing paginated REST inventory; all other failures stay closed.
        try:
            payload = json.loads(
                gh(
                    "release",
                    "view",
                    self.tag,
                    "--repo",
                    self.repository,
                    "--json",
                    "assets",
                )
            )
        except RuntimeError as exc:
            if "release not found" not in str(exc).lower():
                raise
            return set(self._release_asset_inventory())
        return {
            str(asset.get("name"))
            for asset in payload.get("assets", [])
            if asset.get("name")
        }

    def _download_current_asset_after_stale_404(self, name: str) -> None:
        """Recover when tag-based GitHub release metadata points to a deleted asset.

        A --clobber upload deletes and recreates asset IDs. GitHub can cache the
        tag view used by 'gh release download' after the exact release-ID asset
        listing has already been refreshed. Never turn a 404 into an empty feed:
        resolve the current asset by ID and verify the downloaded byte count.
        The committed bundle SHA-256 check still runs after all downloads.
        """
        release_id = int(gh(
            "api", f"repos/{self.repository}/releases/tags/{self.tag}",
            "--jq", ".id",
        ).strip())
        pages = json.loads(gh(
            "api", "--paginate", "--slurp",
            f"repos/{self.repository}/releases/{release_id}/assets?per_page=100",
        ))
        if not isinstance(pages, list):
            raise ValueError("Invalid release asset inventory")
        assets = [
            asset
            for page in pages
            for asset in (page if isinstance(page, list) else [page])
            if isinstance(asset, dict)
        ]
        current = next(
            (asset for asset in assets if asset.get("name") == name
             and asset.get("state") == "uploaded"), None,
        )
        if current is None:
            raise FileNotFoundError(
                f"Release asset {name} disappeared during deployment; "
                "retry when the prediction release upload is complete"
            )
        self._download_asset_id(name, current)

    def _download_asset_id(self, name, current):
        asset_id = int(current["id"])
        expected_bytes = int(current["size"])
        if expected_bytes <= 0:
            raise ValueError(f"Release asset {name} is empty")
        self.directory.mkdir(parents=True, exist_ok=True)
        # A partial response must never overwrite an existing verified file.
        command = ["gh", "api", "-H", "Accept: application/octet-stream",
                   f"repos/{self.repository}/releases/assets/{asset_id}"]
        deadline = time.monotonic() + RATE_LIMIT_MAX_WAIT
        attempt = 0
        while True:
            _count_gh(command[1:])
            with tempfile.NamedTemporaryFile(
                mode="wb", prefix=".blinq-asset-", suffix=".part",
                dir=self.directory, delete=False,
            ) as handle:
                temporary = Path(handle.name)
                try:
                    # AUD-10: a hung download must not block the run forever.
                    result = subprocess.run(command, stdout=handle, stderr=subprocess.PIPE,
                                            timeout=_GH_TIMEOUT_SECONDS)
                except subprocess.TimeoutExpired:
                    result = subprocess.CompletedProcess(command, 124, None, b"gh operation timed out")
            if not result.returncode:
                break
            # Same bounded patience as _run_gh: outages and explicit rate limits only.
            error = (result.stderr or b"").decode("utf-8", "replace")
            delay = _rate_limit_delay(None, {}, error)
            if delay is None:
                attempt += 1
                if attempt >= 3 or not _TRANSIENT_GH_ERROR.search(error):
                    break
                delay = 2 ** attempt
            elif time.monotonic() + delay >= deadline:
                break
            temporary.unlink(missing_ok=True)
            time.sleep(delay)
        try:
            if result.returncode:
                detail = (result.stderr or b"").decode("utf-8", "replace").strip()
                raise RuntimeError(
                    f"Current release asset {name} (id {asset_id}) could not be "
                    f"downloaded: {detail[:350]}"
                )
            received = temporary.stat().st_size
            if received != expected_bytes:
                raise RuntimeError(
                    f"Current release asset {name} (id {asset_id}) has "
                    f"{received} bytes; expected {expected_bytes}; refusing "
                    "a partial or non-binary GitHub API response"
                )
            temporary.replace(self.directory / name)
        finally:
            temporary.unlink(missing_ok=True)

    def _download_asset(self, name: str) -> None:
        try:
            gh(
                "release", "download", self.tag,
                "--repo", self.repository, "--pattern", name,
                "--dir", self.directory, "--clobber",
            )
        except RuntimeError as exc:
            # Some gh versions report "release not found" for stale tag views.
            # Validate the exact authenticated release and asset by REST API.
            # Permission, quota and missing-asset failures still fail closed.
            message = str(exc)
            if not (re.search(r"HTTP\s+404\b", message)
                    or re.search(r"release not found", message, re.IGNORECASE)):
                raise
            print(
                f"Stale tag release asset for {name}; refreshing by release ID",
                file=sys.stderr,
            )
            self._download_current_asset_after_stale_404(name)

    def _read_local_bundle_manifest(self) -> dict:
        path = self.directory / self.BUNDLE_MANIFEST
        if not path.is_file():
            return {}
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            return {}
        return value if isinstance(value, dict) else {}

    def download(
        self,
        extra_names=(),
        *,
        required_names=(),
        require_bundle_manifest=False,
        pin_asset_ids=False,
    ):
        if pin_asset_ids:
            inventory = self._release_asset_inventory()
            assets = set(inventory)

            def download_asset(name):
                self._download_asset_id(name, inventory[name])
        else:
            assets = self._asset_names()
            download_asset = self._download_asset
        required = {str(name) for name in required_names}
        missing = sorted(required - assets)
        if missing:
            raise FileNotFoundError(
                "Required release assets are missing: " + ", ".join(missing)
            )

        bundle_manifest = {}
        bundle_files = {}
        if self.BUNDLE_MANIFEST in assets:
            download_asset(self.BUNDLE_MANIFEST)
            try:
                bundle_manifest = json.loads(
                    (self.directory / self.BUNDLE_MANIFEST).read_text(encoding="utf-8")
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError("Invalid committed bundle manifest") from exc
            if not isinstance(bundle_manifest, dict):
                raise ValueError("Invalid committed bundle manifest")
            bundle_files = bundle_manifest.get("files")
            if not isinstance(bundle_files, dict):
                raise ValueError("Invalid committed bundle manifest")
        elif require_bundle_manifest or required:
            raise FileNotFoundError(
                f"Required release bundle manifest is missing: {self.BUNDLE_MANIFEST}"
            )

        if pin_asset_ids:
            # During a guarded swap the manifest can still reference the old
            # bytes while their asset ID is temporarily named blinq-rollback-*.
            by_digest = {asset.get("digest"): asset for asset in inventory.values()
                         if asset.get("digest")}
            for name, metadata in bundle_files.items():
                if not isinstance(metadata, dict):
                    continue
                pinned = by_digest.get("sha256:" + str(metadata.get("sha256", "")))
                if pinned:
                    inventory[name] = pinned
                    assets.add(name)

        history_pattern = re.compile(r"history-\d{4}\.parquet")
        remote_history_assets = {name for name in assets if history_pattern.fullmatch(name)}
        committed_history_assets = {
            name for name in bundle_files if history_pattern.fullmatch(str(name))
        }
        history_evidence = bool(
            remote_history_assets
            or committed_history_assets
            or "history_manifest.json" in bundle_files
        )
        if history_evidence and "history_manifest.json" not in assets:
            raise FileNotFoundError(
                "Required history manifest is missing: history_manifest.json"
            )
        missing_committed_history = sorted(committed_history_assets - assets)
        if missing_committed_history:
            raise FileNotFoundError(
                "Committed history bundle references missing release assets: "
                + ", ".join(missing_committed_history)
            )

        selected = {
            name
            for name in assets
            if (
                name in required
                or name in extra_names
                or name in {
                    "history_manifest.json",
                    "download_progress.json",
                    "request_budget.json",
                }
                or re.fullmatch(r"history-\d{4}\.parquet", name)
            )
        }

        for name in sorted(selected):
            download_asset(name)

        # history_manifest.json is the authoritative partition inventory.
        # A missing remote partition must fail closed instead of silently
        # shrinking the training corpus to the assets that happen to exist.
        if "history_manifest.json" in assets:
            history_manifest_path = self.directory / "history_manifest.json"
            try:
                history_manifest = json.loads(
                    history_manifest_path.read_text(encoding="utf-8")
                )
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                raise ValueError("Invalid history manifest") from exc

            years = history_manifest.get("years")
            if not isinstance(years, dict):
                raise ValueError("Invalid history manifest: missing years map")

            expected_history_assets = set()
            for year, metadata in years.items():
                if not isinstance(metadata, dict):
                    raise ValueError(f"Invalid history manifest entry for year {year}")
                asset = str(metadata.get("asset") or f"history-{int(year):04d}.parquet")
                if not re.fullmatch(r"history-\d{4}\.parquet", asset):
                    raise ValueError(f"Invalid history partition asset in manifest: {asset}")
                expected_history_assets.add(asset)

            missing_history = sorted(expected_history_assets - assets)
            if missing_history:
                raise FileNotFoundError(
                    "History manifest references missing release assets: "
                    + ", ".join(missing_history)
                )

            missing_local_history = sorted(
                name
                for name in expected_history_assets
                if not (self.directory / name).is_file()
            )
            if missing_local_history:
                raise FileNotFoundError(
                    "History download is incomplete: "
                    + ", ".join(missing_local_history)
                )

        manifest = bundle_manifest if self.BUNDLE_MANIFEST in assets else {}
        manifest_files = bundle_files if isinstance(bundle_files, dict) else {}
        integrity_required = set(required)
        if history_evidence:
            integrity_required.add("history_manifest.json")
            integrity_required.update(remote_history_assets)
        uncovered = [name for name in integrity_required if not (
            isinstance(manifest_files, dict)
            and isinstance(manifest_files.get(name), dict)
            and re.fullmatch(r"[0-9a-f]{64}", str(manifest_files[name].get("sha256", "")))
        )]
        if uncovered:
            raise RuntimeError("Required assets lack checksum coverage: " + ", ".join(sorted(uncovered)))
        files = manifest.get("files") if isinstance(manifest, dict) else None
        if isinstance(files, dict):
            for name, meta in files.items():
                if name not in selected:
                    continue
                path = self.directory / name
                if not path.is_file():
                    raise RuntimeError(
                        f"Release bundle is incomplete: missing local asset {name}"
                    )
                expected = (
                    meta.get("sha256")
                    if isinstance(meta, dict)
                    else None
                )
                if expected and self._sha256(path) != expected:
                    raise RuntimeError(
                        f"Release bundle checksum mismatch for {name}"
                    )

        return sorted(selected)

    def upload(self, paths):
        paths = [str(p) for p in paths if Path(p).is_file()]
        if paths:
            gh(
                "release",
                "upload",
                self.tag,
                *paths,
                "--repo",
                self.repository,
                "--clobber",
            )

    def _remote_bundle_files(self):
        assets = self._asset_names()
        if self.BUNDLE_MANIFEST not in assets:
            return {}
        # Use the same stale-ID 404 recovery as initial bundle downloads.
        # A direct gh release download can reference a deleted asset ID after
        # concurrent release --clobber; resolve the current asset by ID instead.
        self._download_asset(self.BUNDLE_MANIFEST)
        value = json.loads(
            (self.directory / self.BUNDLE_MANIFEST).read_text(encoding="utf-8")
        )
        files = value.get("files")
        if not isinstance(files, dict):
            raise ValueError("Invalid committed bundle manifest")
        return dict(files)

    def _release_asset_inventory(self):
        """Current release asset IDs and GitHub-computed digests, across all pages."""
        release_id = int(gh(
            "api", f"repos/{self.repository}/releases/tags/{self.tag}", "--jq", ".id",
        ).strip())
        pages = json.loads(gh(
            "api", "--paginate", "--slurp",
            f"repos/{self.repository}/releases/{release_id}/assets?per_page=100",
        ))
        if not isinstance(pages, list):
            raise ValueError("Invalid release assets response")
        assets = {}
        for page in pages:
            for asset in (page if isinstance(page, list) else [page]):
                if isinstance(asset, dict) and asset.get("name") and asset.get("state") == "uploaded":
                    assets[asset["name"]] = asset
        return assets

    def _asset_api(self, method, asset_id, *, name=None):
        args = ["api", "--method", method,
                f"repos/{self.repository}/releases/assets/{int(asset_id)}"]
        if name is not None:
            args.extend(["-f", f"name={name}"])
        try:
            return gh(*args)
        except RuntimeError as exc:
            # The API can commit a rename even if gh cannot parse its response.
            # Only reconcile this known ambiguous diagnostic, never retry it.
            if (self.repository != "BackstageTalks/tbt-data"
                    or self.tag != "tbt-data-v1" or method != "PATCH"
                    or not name or "unexpected end of JSON input" not in str(exc)):
                raise
            current = self._release_asset_inventory()
            asset = current.get(name)
            if (asset and asset.get("id") == int(asset_id)
                    and asset.get("state") == "uploaded"
                    and re.fullmatch(r"sha256:[0-9a-f]{64}", str(asset.get("digest", "")))
                    and type(asset.get("size")) is int and asset["size"] >= 0
                    and sum(item.get("id") == int(asset_id) for item in current.values()) == 1):
                return ""  # Exact identity now has the intended name.
            raise

    def _verified_asset(self, assets, name, path):
        asset = assets.get(name)
        return bool(
            asset and asset.get("digest") == "sha256:" + self._sha256(path)
            and int(asset.get("size") or -1) == path.stat().st_size
        )

    @staticmethod
    def _prediction_stage_timeout(size):
        # Allow a 120s setup margin plus a conservative 512 KiB/s transfer
        # (a 230 MB asset gets about 9 minutes). Two uploads plus four bounded
        # inventory calls cost at most 1800s, not two 30-minute hangs.
        return max(1, min(_GH_TIMEOUT_SECONDS, 840,
                          120 + (size + 524287) // 524288))

    def _prediction_stage_command(self, args, timeout):
        """One CLI operation, without an implicit retry of a write."""
        _count_gh(args)
        return subprocess.run(["gh", *map(str, args)], capture_output=True,
                              text=True, timeout=timeout)

    def _prediction_candidate_inventory(self):
        """Complete paginated inventory incl. unfinished assets.

        Absence from the uploaded-only view is not proof of absence: GitHub
        may retain an unfinished ('starter') asset after a failed upload.
        Fail closed on any malformed page or duplicate identity.
        """
        def read(*args):
            try:
                result = self._prediction_stage_command(
                    args, min(30, max(1, _GH_TIMEOUT_SECONDS)))
            except subprocess.TimeoutExpired:
                raise RuntimeError("Prediction candidate inventory timed out") from None
            if result.returncode:
                raise RuntimeError("Prediction candidate inventory failed: " +
                                   _redact(result.stderr.strip())[:500])
            return result.stdout

        release_id = int(read("api", f"repos/{self.repository}/releases/tags/{self.tag}",
                              "--jq", ".id").strip())
        if release_id <= 0:
            raise ValueError("Invalid prediction release ID")
        pages = json.loads(read(
            "api", "--paginate", "--slurp",
            f"repos/{self.repository}/releases/{release_id}/assets?per_page=100",
        ))
        if not isinstance(pages, list) or not pages:
            raise ValueError("Invalid prediction candidate inventory")
        assets, ids = {}, set()
        for page in pages:
            if not isinstance(page, list):
                raise ValueError("Invalid prediction candidate inventory page")
            for asset in page:
                if not isinstance(asset, dict):
                    raise ValueError("Invalid prediction candidate inventory asset")
                name, asset_id = asset.get("name"), asset.get("id")
                if (not isinstance(name, str) or not name or name in assets
                        or type(asset_id) is not int or asset_id <= 0 or asset_id in ids
                        or not isinstance(asset.get("state"), str)):
                    raise ValueError("Ambiguous prediction candidate inventory")
                assets[name] = asset
                ids.add(asset_id)
        return assets

    def _upload_prediction_candidate(self, staged_path, original, old):
        """Recover one unique prediction staging upload after confirmed absence.

        Never use --clobber: even a stale inventory cannot authorize deleting
        an asset that appears between the observation and the next upload.
        The guarded caller still owns rollback, renames, and manifest commit.
        """
        candidate = staged_path.name
        timeout = self._prediction_stage_timeout(staged_path.stat().st_size)
        args = ("release", "upload", self.tag, str(staged_path),
                "--repo", self.repository)
        for attempt in range(2):
            timed_out = False
            try:
                result = self._prediction_stage_command(args, timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
            if not timed_out and result.returncode:
                stderr = result.stderr.strip()
                # A timed-out first PUT can complete after the absence
                # observation and race the no-clobber retry (409/422).
                # Network errors and server failures may likewise follow
                # committed bytes. Only reconcile exact existing bytes;
                # these result codes never authorize any further attempt.
                statuses = re.findall(r"\bHTTP\s+(\d{3})\b", stderr, re.I)
                denied = re.search(
                    r"rate limit|unauthorized|authentication|forbidden|not found|bad credentials",
                    stderr, re.I)
                allowed_status = all(code in {"409", "422"} or code.startswith("5")
                                     for code in statuses)
                # gh can detect the duplicate locally before making a PUT,
                # in which case there is no HTTP status in its diagnostic.
                duplicate = re.search(
                    r"\basset under the same name already exists:", stderr, re.I)
                ambiguous = bool(statuses or duplicate or _TRANSIENT_GH_ERROR.search(stderr))
                if denied or not allowed_status or not ambiguous:
                    raise RuntimeError("Prediction candidate upload failed: " +
                                       _redact(stderr)[:500])
            assets = self._prediction_candidate_inventory()
            canonical = assets.get(original.name)
            if (not canonical or canonical.get("state") != "uploaded"
                    or any(canonical.get(k) != old.get(k)
                           for k in ("id", "digest", "size"))):
                raise RuntimeError("Canonical prediction asset changed during staging")
            asset = assets.get(candidate)
            if asset is not None:
                if (asset.get("state") == "uploaded"
                        and self._verified_asset(assets, candidate, original)):
                    return asset
                raise RuntimeError("Prediction candidate exists but is not verified")
            if not timed_out or attempt:
                raise RuntimeError("Prediction candidate upload not verified")
            print("Prediction candidate upload timed out; verified absence, retrying once",
                  file=sys.stderr)
        raise AssertionError("unreachable prediction candidate upload")

    def _guarded_publish(self, path, token):
        """Stage bytes before renaming the previous canonical asset.

        --clobber directly on the canonical name can destroy its sole copy on
        an HTTP 500. The old asset is instead renamed to a rollback alias,
        retained until the bundle checksum commit is independently verified.
        """
        path = Path(path)
        name = path.name
        assets = self._release_asset_inventory()
        old = assets.get(name)
        if self._verified_asset(assets, name, path):
            return None
        if old is None:
            # New names have no existing copy to lose, but must still be
            # rolled back if a later manifest/checksum commit fails.
            self.upload([path])
            uploaded = self._release_asset_inventory().get(name)
            if not self._verified_asset({name: uploaded}, name, path):
                raise RuntimeError(f"Release upload verification failed for {name}")
            return (name, None, int(uploaded["id"]), None)

        candidate = f"blinq-candidate-{token}-{name}"
        backup = f"blinq-rollback-{token}-{name}"
        with tempfile.TemporaryDirectory() as staged_dir:
            staged_path = Path(staged_dir) / candidate
            shutil.copyfile(path, staged_path)
            if (self.repository == "BackstageTalks/tbt-data"
                    and self.tag == "tbt-predictions-v1"):
                staged = self._upload_prediction_candidate(staged_path, path, old)
            else:
                try:
                    self.upload([staged_path])  # A unique filename; never clobbers canonical.
                except RuntimeError:
                    # A 5xx can happen after a successful upload. Accept only the
                    # exact server-side SHA-256 and byte count, not just an HTTP code.
                    if not self._verified_asset(self._release_asset_inventory(), candidate, path):
                        raise
                staged = self._release_asset_inventory().get(candidate)
        if not staged or not self._verified_asset({candidate: staged}, candidate, path):
            raise RuntimeError(f"Staged release asset verification failed: {name}")

        old_id, staged_id = int(old["id"]), int(staged["id"])
        try:
            self._asset_api("PATCH", old_id, name=backup)
            self._asset_api("PATCH", staged_id, name=name)
            if not self._verified_asset(self._release_asset_inventory(), name, path):
                raise RuntimeError(f"Published release digest mismatch: {name}")
        except Exception:
            # Restore the previous name if the failure happened during swap.
            # Preserve the old alias if GitHub itself is unavailable.
            try:
                current = self._release_asset_inventory()
                if backup in current:
                    if name in current:
                        self._asset_api("DELETE", int(current[name]["id"]))
                    self._asset_api("PATCH", old_id, name=name)
            except Exception as restore_error:
                print(f"ERROR: retained release rollback {backup}: {restore_error}", file=sys.stderr)
            raise
        return (name, old_id, staged_id, backup)

    def _rollback_guarded(self, swaps):
        """Reverse completed swaps after a later upload/checksum failure."""
        for name, old_id, new_id, backup in reversed(swaps):
            try:
                current = self._release_asset_inventory()
                if old_id is None:
                    if name in current and int(current[name]["id"]) == new_id:
                        self._asset_api("DELETE", new_id)
                    continue
                if backup not in current:
                    continue
                if name in current:
                    self._asset_api("DELETE", int(current[name]["id"]))
                self._asset_api("PATCH", old_id, name=name)
            except Exception as exc:
                print(f"ERROR: manual recovery may be needed for {backup}: {exc}", file=sys.stderr)

    def _cleanup_guarded(self, swaps):
        for _name, old_id, _new_id, backup in swaps:
            if old_id is None:
                continue
            try:
                self._asset_api("DELETE", old_id)
            except Exception as exc:
                # A leftover backup can be recovered/cleaned on the next run.
                print(f"WARNING: retained verified rollback {backup}: {exc}", file=sys.stderr)

    @staticmethod
    def _candidate_tokens(assets):
        tokens = set()
        for name in assets:
            match = re.fullmatch(r"blinq-candidate-([0-9a-f]{32})-(.+)", name)
            if match:
                tokens.add(match.group(1))
        return tokens

    def _recover_verified_prediction_orphans(self, assets, groups, journals, extra_tokens=()):
        """Garbage-collect abandoned prediction transactions ONLY after read-back.

        A second interrupted publication may leave several journal tokens behind.
        Choosing one rollback token can overwrite a newer, fully committed feed.
        Instead, first verify the current feed, ledger, daily offer and bundle
        manifest together. No canonical asset is ever renamed or deleted here.
        A failed read-back returns None without making any remote changes.
        """
        if self.tag != "tbt-predictions-v1":
            return None
        tokens = set(groups) | set(journals) | set(extra_tokens)
        if not tokens:
            return None

        canonical = {"feed.json", "ledger.json", "daily_offer_snapshot.json",
                     self.BUNDLE_MANIFEST}
        if not canonical.issubset(assets):
            return None
        transient = {}
        for name, asset in assets.items():
            if name.startswith(("blinq-rollback-", "blinq-candidate-", "blinq-txn-")):
                rollback = re.fullmatch(r"blinq-rollback-([0-9a-f]{32})-(.+)", name)
                candidate = re.fullmatch(r"blinq-candidate-([0-9a-f]{32})-(.+)", name)
                journal = re.fullmatch(r"blinq-txn-([0-9a-f]{32})\.json", name)
                match = rollback or candidate or journal
                if match is None or match.group(1) not in tokens:
                    raise RuntimeError("Unrecognized pending prediction release asset")
                if (rollback or candidate) and match.group(2) not in canonical:
                    raise RuntimeError("Pending prediction asset has unexpected target")
                transient[name] = asset

        # Check the durable journals before touching anything, including SHA-256.
        for token, asset in journals.items():
            name = f"blinq-txn-{token}.json"
            self._download_asset(name)
            path = self.directory / name
            if not self._verified_asset({name: asset}, name, path):
                raise RuntimeError("Pending prediction journal digest mismatch")
            evidence = json.loads(path.read_text(encoding="utf-8"))
            created = evidence.get("created")
            target = evidence.get("target_bundle_sha256")
            if (evidence.get("schema") != 1 or not isinstance(created, list)
                    or len(created) != len(set(created))
                    or any(name not in canonical for name in created)
                    or not isinstance(target, str)
                    or not re.fullmatch(r"[0-9a-f]{64}", target)):
                raise ValueError("Invalid pending prediction journal")

        try:
            # Independent strict download checks all three serving files against
            # the committed manifest. Never infer validity from HTTP 200 alone.
            with tempfile.TemporaryDirectory() as directory:
                previous_directory = self.directory
                try:
                    self.directory = Path(directory)
                    self.download(required_names=(
                        "feed.json", "ledger.json", "daily_offer_snapshot.json"))
                finally:
                    self.directory = previous_directory
        except (RuntimeError, ValueError, FileNotFoundError, OSError, TypeError):
            # A partially committed bundle must use the existing single-token
            # rollback path, or fail closed when multiple tokens are present.
            return None

        # Do not delete rollback evidence after a concurrent release asset swap.
        stable = {name: (asset.get("id"), asset.get("digest"), asset.get("size"))
                  for name, asset in assets.items() if name in canonical | set(transient)}
        latest = self._release_asset_inventory()
        if any((latest.get(name, {}).get("id"),
                latest.get(name, {}).get("digest"),
                latest.get(name, {}).get("size")) != before
               for name, before in stable.items()):
            raise RuntimeError("Prediction release changed during orphan verification")

        # Candidate first, backup second, journal last: an interrupted cleanup
        # remains safely repeatable on the next run.
        cleanup_names = sorted(transient, key=lambda n: (
            0 if n.startswith("blinq-candidate-") else
            1 if n.startswith("blinq-rollback-") else 2, n))
        for name in cleanup_names:
            latest = self._release_asset_inventory()
            if any((latest.get(n, {}).get("id"),
                    latest.get(n, {}).get("digest"),
                    latest.get(n, {}).get("size")) != stable[n]
                   for n in canonical):
                raise RuntimeError("Canonical prediction bundle changed during cleanup")
            if (latest.get(name, {}).get("id"),
                    latest.get(name, {}).get("digest"),
                    latest.get(name, {}).get("size")) != stable[name]:
                raise RuntimeError("Pending prediction asset changed during cleanup")
            self._asset_api("DELETE", int(transient[name]["id"]))

        after = self._release_asset_inventory()
        if any(name in after for name in transient):
            raise RuntimeError("Prediction transaction debris remains after cleanup")
        if any((after.get(n, {}).get("id"),
                after.get(n, {}).get("digest"),
                after.get(n, {}).get("size")) != stable[n]
               for n in canonical):
            raise RuntimeError("Canonical prediction bundle changed after cleanup")
        return {"pending_transactions": len(tokens),
                "status": "committed_generation_verified",
                "orphan_assets_cleaned": len(transient)}

    def prepare_canonical_history_write(self):
        """Reconcile only a harmless journal before opening another CDB write.

        A failed checkpoint can leave a journal after its local rollback, then
        finally attempt another checkpoint. Do not let unresolved transactions
        overlap. The safe empty-journal case needs no canonical rename/delete.
        Other recovery cases must follow separately reviewed recovery.
        """
        if self.repository != "BackstageTalks/tbt-data" or self.tag != "tbt-data-v1":
            return
        from cdb_global_writer_lock import verify
        verify(self.repository, Path(".cdb-global-writer-lock.json"))
        assets = self._release_asset_inventory()
        pending = {name: asset for name, asset in assets.items()
                   if name.startswith(("blinq-rollback-", "blinq-txn-"))}
        if not pending:
            return
        if len(pending) != 1:
            raise RuntimeError("CDB pending transactions require review before collection/write")
        name, journal = next(iter(pending.items()))
        if not re.fullmatch(r"blinq-txn-[0-9a-f]{32}\.json", name):
            raise RuntimeError("CDB pending rollback requires review before collection/write")
        # Never change the caller's local generation while reading the old journal.
        original = self.directory
        with tempfile.TemporaryDirectory() as directory:
            try:
                self.directory = Path(directory)
                self._download_asset(name)
                journal_path = self.directory / name
                if not self._verified_asset({name: journal}, name, journal_path):
                    raise RuntimeError("CDB pending journal checksum mismatch")
                evidence = json.loads(journal_path.read_text(encoding="utf-8"))
                if (not isinstance(evidence, dict) or evidence.get("schema") != 1
                        or evidence.get("created") != []
                        or not re.fullmatch(r"[0-9a-f]{64}", str(evidence.get("target_bundle_sha256", "")))):
                    raise RuntimeError("CDB pending non-empty journal requires review")
                # Independently download the current canonical files; never use
                # the caller's local candidate or a stale checksum inventory.
                self.download(require_bundle_manifest=True)
                bundle = json.loads((self.directory / self.BUNDLE_MANIFEST).read_text(encoding="utf-8"))
                files = bundle.get("files")
                if not isinstance(files, dict) or not files:
                    raise RuntimeError("CDB pending journal has no verified bundle")
                # Check all covered release assets, including those not locally
                # downloaded by the history reader, against the committed manifest.
                for filename, meta in files.items():
                    asset = assets.get(filename)
                    if (not isinstance(meta, dict) or not asset
                            or asset.get("digest") != "sha256:" + str(meta.get("sha256", ""))
                            or type(meta.get("bytes")) is not int or asset.get("size") != meta["bytes"]):
                        raise RuntimeError("CDB pending journal bundle mismatch")
                # The manifest itself must be exactly the initial remote asset.
                if not self._verified_asset(assets, self.BUNDLE_MANIFEST,
                                            self.directory / self.BUNDLE_MANIFEST):
                    raise RuntimeError("CDB pending journal bundle moved during verification")
            finally:
                self.directory = original
        # Any change during readback vetoes cleanup. Only the exact empty journal
        # is removed; staged candidates are retained, canonical assets untouched.
        def signature(inventory):
            return {n: (a.get("id"), a.get("digest"), a.get("size"), a.get("state"))
                    for n, a in inventory.items()}
        if signature(self._release_asset_inventory()) != signature(assets):
            raise RuntimeError("CDB pending journal inventory changed during verification")
        self._asset_api("DELETE", int(journal["id"]))
        after = signature(self._release_asset_inventory())
        expected = signature(assets)
        del expected[name]
        if after != expected:
            raise RuntimeError("CDB pending journal cleanup could not be verified")

    def recover_interrupted_swaps(self):
        """Finish or roll back an interrupted bundle under the existing CDB lock.

        A journal is uploaded before touching any canonical names. The journal
        identifies newly created assets, which otherwise have no old alias to
        restore. A committed generation is accepted only when its exact final
        checksum digest matches the journal and a normal download verifies.
        """
        if self.repository != "BackstageTalks/tbt-data" or self.tag not in {
            "tbt-data-v1", "tbt-predictions-v1",
        }:
            raise ValueError("Recovery requires a supported private production release")
        if self.tag == "tbt-data-v1":
            from cdb_global_writer_lock import verify
            verify(self.repository, Path(".cdb-global-writer-lock.json"))
        # tbt-predictions-v1 is serialized by the existing workflow's
        # tbt-production-deploy concurrency group, not the CDB writer lock.
        assets = self._release_asset_inventory()
        groups = {}
        journals = {}
        for name, asset in assets.items():
            rollback = re.fullmatch(r"blinq-rollback-([0-9a-f]{32})-(.+)", name)
            journal = re.fullmatch(r"blinq-txn-([0-9a-f]{32})\.json", name)
            if rollback:
                groups.setdefault(rollback.group(1), []).append((rollback.group(2), asset))
            if journal:
                journals[journal.group(1)] = asset
        tokens = set(groups) | set(journals)
        if not tokens and self.tag == "tbt-predictions-v1":
            # A restored swap can leave ONLY candidate aliases (no rollback or
            # journal). Garbage-collect them strictly after the same read-back,
            # otherwise every serving preflight fails on the leftover alias.
            candidates = self._candidate_tokens(assets)
            if candidates:
                recovered = self._recover_verified_prediction_orphans(
                    assets, groups, journals, extra_tokens=candidates)
                if recovered is None:
                    raise RuntimeError(
                        "Candidate-only release debris without verified serving bundle")
                return recovered
        if not tokens:
            return {"pending_transactions": 0, "status": "clean"}
        # A healthy, read-back-verified serving generation supersedes orphaned
        # rollback/journal tokens, even when several old transactions remain.
        # No cleanup is attempted when that generation cannot be verified.
        if self.tag == "tbt-predictions-v1":
            recovered = self._recover_verified_prediction_orphans(assets, groups, journals)
            if recovered is not None:
                return recovered
        if len(tokens) != 1:
            raise RuntimeError("Multiple pending bundle swaps; manual review required")
        token = next(iter(tokens))
        entries = groups.get(token, [])
        journal = journals.get(token)
        created = []
        expected_sha = None
        if journal:
            name = f"blinq-txn-{token}.json"
            self._download_asset(name)
            path = self.directory / name
            if not self._verified_asset({name: journal}, name, path):
                raise RuntimeError("Interrupted release journal digest mismatch")
            evidence = json.loads(path.read_text(encoding="utf-8"))
            created = evidence.get("created", [])
            expected_sha = evidence.get("target_bundle_sha256")
            if (
                not isinstance(created, list)
                or len(created) != len(set(created))
                or any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+", v) for v in created)
                or not isinstance(expected_sha, str)
                or not re.fullmatch(r"[0-9a-f]{64}", expected_sha)
            ):
                raise ValueError("Invalid interrupted release journal")
        # Without a journal (e.g., interruption during cleanup), integrity
        # readback alone decides whether the current release is committed.
        current_bundle = assets.get(self.BUNDLE_MANIFEST)
        candidate_committed = (
            expected_sha is None
            or (
                current_bundle is not None
                and current_bundle.get("digest") == "sha256:" + expected_sha
            )
        )
        committed = False
        if candidate_committed:
            try:
                with tempfile.TemporaryDirectory() as directory:
                    original_directory = self.directory
                    try:
                        self.directory = Path(directory)
                        if self.tag == "tbt-predictions-v1":
                            self.download(required_names=(
                                "feed.json", "ledger.json", "daily_offer_snapshot.json",
                            ))
                        else:
                            self.download()
                    finally:
                        self.directory = original_directory
                committed = True
            except (RuntimeError, ValueError, FileNotFoundError, OSError):
                committed = False

        if not committed:
            for name, old in reversed(entries):
                current = self._release_asset_inventory()
                if name in current:
                    self._asset_api("DELETE", int(current[name]["id"]))
                self._asset_api("PATCH", int(old["id"]), name=name)
            for name in created:
                current = self._release_asset_inventory()
                if name in current:
                    self._asset_api("DELETE", int(current[name]["id"]))
            with tempfile.TemporaryDirectory() as directory:
                original_directory = self.directory
                try:
                    self.directory = Path(directory)
                    self.download()
                finally:
                    self.directory = original_directory
        else:
            for _name, asset in entries:
                self._asset_api("DELETE", int(asset["id"]))
        if journal is not None:
            self._asset_api("DELETE", int(journal["id"]))
        return {"pending_transactions": 1, "status": (
            "committed_generation_verified" if committed
            else "previous_generation_restored")}

    def upload_bundle(self, paths, *, before_upload=None, remove_names=(), approved_removals=None,
                      profile_dob_marker=None):
        """Upload related assets, then commit their checksums last.

        Readers that see a partial overwrite will fail checksum verification
        instead of silently consuming a mixed generation.  Removals are applied
        before the replacement manifest is committed so a reader can fail closed,
        but can never silently consume a stale deleted partition.
        """
        # Cross-repository Actions concurrency does not exist. A lock check at
        # the actual production release writer prevents future workflows from
        # silently bypassing the explicit acquire/release job steps.
        if (
            self.repository == "BackstageTalks/tbt-data"
            and self.tag in {"tbt-data-v1", "tbt-training-table-v1"}
            and os.environ.get("GITHUB_ACTIONS") == "true"
        ):
            from cdb_global_writer_lock import verify
            verify(self.repository, Path(".cdb-global-writer-lock.json"))
        files = [Path(p) for p in paths]
        removals = {str(name) for name in remove_names}
        player_assets = self.repository == "BackstageTalks/tbt-data" and self.tag == "tbt-player-assets-v1"
        if profile_dob_marker is not None and not player_assets:
            raise ValueError("DOB transaction is restricted to the private player asset release")
        if player_assets:
            inventory = self._release_asset_inventory()
            pending = {n for n in inventory if n.startswith("blinq-profile-dob-inflight-")}
            debris = {n for n in inventory if n.startswith(("blinq-txn-","blinq-candidate-","blinq-rollback-"))}
            if debris:
                raise RuntimeError("Unresolved player asset transaction requires manual review")
            if profile_dob_marker is None:
                if pending:
                    raise RuntimeError("Player DOB publication in progress or awaiting recovery")
            else:
                marker = Path(profile_dob_marker)
                if (pending != {marker.name} or not self._verified_asset(inventory, marker.name, marker)
                        or [p.name for p in files] != ["player_profiles.json"] or removals
                        or before_upload is None):
                    raise RuntimeError("Invalid guarded player DOB publication")
                from cdb_global_writer_lock import verify
                verify(self.repository, Path(".cdb-global-writer-lock.json"))
        if self.repository == "BackstageTalks/tbt-data" and self.tag == "tbt-data-v1":
            assert_history_partition_bundle_atomic(files, removals)
            self.prepare_canonical_history_write()
        previous = self._remote_bundle_files()
        if before_upload is not None:
            before_upload()
        if any(not path.is_file() for path in files):
            raise FileNotFoundError("Bundle asset is missing")
        if len({path.name for path in files}) != len(files):
            raise ValueError("Duplicate bundle asset names")
        if any(not re.fullmatch(r"[A-Za-z0-9_.-]+", name) for name in removals):
            raise ValueError("Invalid release asset name")
        if removals & {path.name for path in files}:
            raise ValueError("Cannot upload and remove the same bundle asset")
        if not files and not removals:
            return

        # Canonical history writes must not shrink or delete an existing year.
        # This is checked against the current private release, not an old stage.
        if (
            self.repository == "BackstageTalks/tbt-data"
            and self.tag == "tbt-data-v1"
            and any(path.name == "history_manifest.json" for path in files)
        ):
            if "history_manifest.json" in previous:
                with tempfile.TemporaryDirectory(prefix="blinq-cdb-row-guard-") as temp:
                    remote = Path(temp) / "history_manifest.json"
                    gh(
                        "release", "download", self.tag,
                        "--repo", self.repository, "--pattern",
                        "history_manifest.json", "--dir", str(temp),
                    )
                    if self._sha256(remote) != previous["history_manifest.json"]["sha256"]:
                        raise RuntimeError("Canonical history manifest changed before write")
                    candidate_path = next(
                        path for path in files if path.name == "history_manifest.json"
                    )
                    assert_history_rows_monotonic(
                        json.loads(remote.read_text(encoding="utf-8")),
                        json.loads(candidate_path.read_text(encoding="utf-8")),
                        approved_removals=approved_removals,
                    )

        # The count-only manifest guard can miss an old ID silently removed
        # while new rows make total rows increase. Compare exact live identities
        # before any canonical upload. A provider correction of an established
        # ID must go through separately reviewed recovery, never normal backfill.
        if self.repository == "BackstageTalks/tbt-data" and self.tag == "tbt-data-v1":
            year_files = [
                path for path in files
                if re.fullmatch(r"history-\d{4}\.parquet", path.name)
                and path.name in previous
            ]
            if year_files:
                with tempfile.TemporaryDirectory(prefix="blinq-cdb-identity-guard-") as directory:
                    for path in year_files:
                        gh(
                            "release", "download", self.tag,
                            "--repo", self.repository, "--pattern", path.name,
                            "--dir", directory,
                        )
                        remote = Path(directory) / path.name
                        expected = previous[path.name]
                        if (not remote.is_file()
                                or self._sha256(remote) != expected["sha256"]
                                or remote.stat().st_size != expected["bytes"]):
                            raise RuntimeError(
                                "CDB_AUTHORITATIVE_YEAR_MOVED_OR_CORRUPT " + path.name
                            )
                        year_number = int(path.stem.split("-")[-1])
                        assert_history_identities_conserved(
                            remote, path, year=year_number,
                            approved_removed_ids=(approved_removals or {}).get(year_number, ()),
                        )

        guarded = (
            self.repository == "BackstageTalks/tbt-data"
            and (self.tag in {"tbt-data-v1", "tbt-predictions-v1"}
                 or (player_assets and profile_dob_marker is not None))
        )
        remote_assets = self._asset_names() if removals else set()
        if not guarded:
            for name in sorted(removals & remote_assets):
                gh(
                    "release",
                    "delete-asset",
                    self.tag,
                    name,
                    "--repo",
                    self.repository,
                    "--yes",
                )

        retained = {
            name: meta
            for name, meta in previous.items()
            if name not in removals
        }
        manifest = {
            "schema": 1,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "files": {
                **retained,
                **{path.name: {
                    "sha256": self._sha256(path),
                    "bytes": int(path.stat().st_size),
                } for path in files},
            },
        }

        # Never clobber the authoritative history inventory in the same GitHub
        # upload as the larger parquet payloads. A transient GitHub 5xx can
        # fail a multi-asset --clobber halfway through, leaving the manifest
        # deleted even though an earlier version had been readable.
        history_inventory = [p for p in files if p.name == "history_manifest.json"]
        payload_files = [p for p in files if p.name != "history_manifest.json"]
        if not guarded:
            if payload_files:
                self.upload(payload_files)
            if history_inventory:
                self.upload(history_inventory)

        manifest_path = self.directory / self.BUNDLE_MANIFEST
        temporary = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
        temporary.write_text(
            json.dumps(manifest, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        temporary.replace(manifest_path)
        if not guarded:
            self.upload([manifest_path])
            return

        token = uuid.uuid4().hex
        # Durable pre-write journal also identifies names that are entirely new.
        # Without it, a killed process could orphan an uncommitted new partition.
        old_names = self._asset_names()
        created = sorted(
            path.name for path in [*payload_files, *history_inventory, manifest_path]
            if path.name not in old_names
        )
        journal_name = f"blinq-txn-{token}.json"
        journal_path = self.directory / journal_name
        journal_path.write_text(json.dumps({
            "schema": 1, "created": created,
            "target_bundle_sha256": self._sha256(manifest_path),
        }, sort_keys=True), encoding="utf-8")
        self.upload([journal_path])  # Unique filename; canonical assets still untouched.
        if not self._verified_asset(self._release_asset_inventory(), journal_name, journal_path):
            raise RuntimeError("Release transaction journal was not verified")
        swaps = []
        try:
            # Retention/identity repairs must not delete the only partition
            # copy before the new committed inventory is available.
            for name in sorted(removals & remote_assets):
                asset = self._release_asset_inventory().get(name)
                if asset is None:
                    raise FileNotFoundError(f"Partition vanished during removal: {name}")
                old_id = int(asset["id"])
                backup = f"blinq-rollback-{token}-{name}"
                self._asset_api("PATCH", old_id, name=backup)
                swaps.append((name, old_id, None, backup))
            for path in [*payload_files, *history_inventory]:
                result = self._guarded_publish(path, token)
                if result is not None:
                    swaps.append(result)
            # Before committing the new checksum inventory, independently
            # compare every covered remote asset to its expected digest and
            # byte count. This catches stale prior metadata and partial writes
            # without downloading or spending provider requests.
            current = self._release_asset_inventory()
            for name, metadata in manifest["files"].items():
                asset = current.get(name)
                if (
                    asset is None
                    or asset.get("digest") != "sha256:" + metadata["sha256"]
                    or int(asset.get("size") or -1) != metadata["bytes"]
                ):
                    raise RuntimeError(f"Remote CDB checkpoint digest mismatch: {name}")
            result = self._guarded_publish(manifest_path, token)
            if result is not None:
                swaps.append(result)
        except Exception:
            self._rollback_guarded(swaps)
            # Remove newly created uncommitted assets as well as restored swaps.
            for name in created:
                try:
                    asset = self._release_asset_inventory().get(name)
                    if asset is not None:
                        self._asset_api("DELETE", int(asset["id"]))
                except Exception as restore_error:
                    print(f"ERROR: uncommitted new asset {name}: {restore_error}", file=sys.stderr)
            # Leave the journal if any rollback step failed. Recovery is safe
            # to repeat under the next global lock before provider requests.
            raise
        self._cleanup_guarded(swaps)
        try:
            journal_asset = self._release_asset_inventory().get(journal_name)
            if journal_asset:
                self._asset_api("DELETE", int(journal_asset["id"]))
        except Exception as exc:
            print(f"WARNING: retained committed release journal {journal_name}: {exc}", file=sys.stderr)

