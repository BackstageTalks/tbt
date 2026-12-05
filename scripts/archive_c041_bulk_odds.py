#!/usr/bin/env python3
"""Archive the exact already-paid Actions ZIP to a private, unpublished draft."""

from contextlib import contextmanager
import hashlib
import json
import os
import urllib.error
import urllib.parse
import urllib.request

SOURCE_REPO = "BackstageTalks/tbt"
TARGET_REPO = "BackstageTalks/tbt-data"
TARGET_REPO_ID = 1357702448
SOURCE_RUN_ID = 45135311353
ARTIFACT_ID = 14800780568
SOURCE_NAME = "bulk-odds-2024-02-27-2026-11-22"
ARCHIVE_NAME = SOURCE_NAME + ".zip"
SUMS_NAME = "SHA256SUMS"
TAG = SOURCE_NAME + "-v1"
ZIP_SIZE = 16_740_941
ZIP_SHA256 = "a7e4b47231f25adb5cd55d0bb62047cfde0c952c0671bbc65c6a49018e2966b0"
RELEASE_BODY = "C-041 exact Actions archive; source artifact 14800780568, run 45135311353."
API = "https://api.github.com"
UPLOAD_API = "https://uploads.github.com"
JSON_ACCEPT = "application/vnd.github+json"
BINARY_ACCEPT = "application/octet-stream"
VERSION = "2022-11-28"


SAFE_PHASES = frozenset({
    "source_meta", "source_download", "target_check", "release_create", "asset_upload", "readback",
})


def safe_phase(value):
    return value if type(value) is str and value in SAFE_PHASES else None


def safe_status(value):
    return value if type(value) is int and 100 <= value <= 599 else None


class ArchiveError(RuntimeError):
    """Keep operator-facing fields separate from exception text."""

    def __init__(self, message, *, phase=None, http_status=None):
        super().__init__(message)
        self.phase = safe_phase(phase)
        self.http_status = safe_status(http_status)

    def public_diagnostic(self):
        # Never output str(self), a provider body, headers, URLs or causes.
        phase = safe_phase(self.phase)
        status = safe_status(self.http_status)
        return f"phase={phase or 'none'} http_status={status if status is not None else 'none'}"


@contextmanager
def archive_phase(phase):
    try:
        yield
    except ArchiveError as error:
        # Keep a more specific nested phase, such as a private-repo check
        # during readback. Only known phases and actual int codes survive.
        error.phase = safe_phase(error.phase) or safe_phase(phase)
        error.http_status = safe_status(error.http_status)
        raise
    except Exception:
        # urllib and JSON errors may include a signed URL or response body.
        raise ArchiveError("GitHub operation did not complete.", phase=phase) from None


def require(condition, message, *, http_status=None):
    if not condition:
        raise ArchiveError(message, http_status=http_status)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def expected_sums():
    return f"{ZIP_SHA256}  {ARCHIVE_NAME}\n".encode("ascii")


class NoAutomaticRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def signed_download_location(location):
    """Trust GitHub's HTTPS blob hosts only; do not forward API credentials."""
    if type(location) is not str or not location:
        return False
    try:
        url = urllib.parse.urlsplit(location)
        return (
            url.scheme == "https"
            and url.username is None
            and url.password is None
            and url.port in (None, 443)
            and bool(url.hostname)
            and url.hostname.endswith((".blob.core.windows.net", ".githubusercontent.com"))
        )
    except ValueError:
        return False


class GitHub:
    def __init__(self, token, opener=None):
        require(bool(token), "Required runner credential missing.")
        self.token = token
        self.opener = opener or urllib.request.build_opener(NoAutomaticRedirect())

    def request(self, base, path, *, accept, limit, data=None, content_type=None, download=False):
        headers = {
            "Authorization": "Bearer " + self.token,
            "Accept": accept,
            "X-GitHub-Api-Version": VERSION,
            "User-Agent": "BlinQ-C041-private-archive",
        }
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(base + path, data=data, headers=headers)
        for hop in range(4):
            try:
                with self.opener.open(req, timeout=40) as response:
                    status = safe_status(response.status)
                    require(status == (200 if data is None else 201),
                            "Unexpected GitHub status.", http_status=status)
                    result = response.read(limit + 1)
                    require(len(result) <= limit, "GitHub response exceeds the expected bound.",
                            http_status=status)
                    return result
            except urllib.error.HTTPError as error:
                with error:
                    status = safe_status(error.code)
                    location = error.headers.get("Location") if error.headers is not None else None
                    if (
                        download and data is None and hop < 3
                        and status in {301, 302, 303, 307, 308}
                        and signed_download_location(location)
                    ):
                        # Create a new request rather than copying the authorization header.
                        req = urllib.request.Request(location, headers={"Accept": BINARY_ACCEPT})
                        continue
                    raise ArchiveError("GitHub request failed or redirect not allowed.",
                                       http_status=status) from None
        raise ArchiveError("GitHub binary read exceeded the redirect limit.")

    def json(self, path, payload=None):
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        return json.loads(self.request(
            API, path, accept=JSON_ACCEPT, limit=32 * 1024 * 1024, data=data,
            content_type="application/json" if data is not None else None,
        ))

    def download(self, path, size, *, accept=BINARY_ACCEPT):
        # Actions artifact /zip answers 415 to application/octet-stream and
        # 302 to the JSON media type; release assets need octet-stream.
        return self.request(API, path, accept=accept, limit=size, download=True)

    def upload(self, release_id, name, data):
        require(type(release_id) is int and release_id > 0, "Invalid destination release ID.")
        require(name in (ARCHIVE_NAME, SUMS_NAME), "Invalid private asset name.")
        path = f"/repos/{TARGET_REPO}/releases/{release_id}/assets?" + urllib.parse.urlencode({"name": name})
        raw = self.request(
            UPLOAD_API, path, accept=JSON_ACCEPT, limit=64 * 1024, data=data,
            content_type="application/zip" if name == ARCHIVE_NAME else "text/plain",
        )
        return json.loads(raw)


SOURCE_PREFIX = f"/repos/{SOURCE_REPO}/actions/artifacts/{ARTIFACT_ID}"
TARGET_PREFIX = f"/repos/{TARGET_REPO}"
RELEASES_PATH = TARGET_PREFIX + "/releases"


@archive_phase("target_check")
def check_private(target):
    repo = target.json(TARGET_PREFIX)
    require(
        isinstance(repo, dict)
        and repo.get("id") == TARGET_REPO_ID
        and repo.get("full_name") == TARGET_REPO
        and repo.get("private") is True
        and repo.get("visibility") == "private",
        "Destination is not the expected private repository.",
    )


def validate_release(release):
    require(
        release.get("tag_name") == TAG
        and release.get("draft") is True
        and release.get("prerelease") is True
        and release.get("body") == RELEASE_BODY
        and type(release.get("id")) is int
        and release["id"] > 0,
        "Expected C-041 draft prerelease is missing or unsafe.",
    )
    return release["id"]


@archive_phase("target_check")
def find_release(target):
    # The tag-specific API is unsuitable for a draft. With Contents:write the
    # list endpoint includes unpublished drafts. Scan all pages for ambiguity.
    candidates = []
    for page in range(1, 21):
        releases = target.json(f"{RELEASES_PATH}?per_page=100&page={page}")
        require(isinstance(releases, list), "Invalid private release inventory.")
        candidates.extend(release for release in releases if release.get("tag_name") == TAG)
        if len(releases) < 100:
            require(len(candidates) <= 1, "Duplicate C-041 release tag.")
            return validate_release(candidates[0]) if candidates else None
    raise ArchiveError("Private release inventory exceeds the bounded search.")


def asset_specs():
    sums = expected_sums()
    return {ARCHIVE_NAME: (ZIP_SIZE, ZIP_SHA256), SUMS_NAME: (len(sums), sha256(sums))}


def asset_id(asset, name):
    size, digest = asset_specs()[name]
    require(
        asset.get("name") == name
        and asset.get("state") == "uploaded"
        and asset.get("size") == size
        and asset.get("digest") in (None, "sha256:" + digest)
        and type(asset.get("id")) is int
        and asset["id"] > 0,
        "Private asset metadata failed verification.",
    )
    return asset["id"]


@archive_phase("readback")
def inventory(target, release_id):
    check_private(target)
    release = target.json(f"{RELEASES_PATH}/{release_id}")
    require(validate_release(release) == release_id, "Private release identity changed.")
    assets = target.json(f"{RELEASES_PATH}/{release_id}/assets?per_page=100")
    require(isinstance(assets, list) and len(assets) <= 2, "Unexpected private asset inventory.")
    by_name = {}
    for asset in assets:
        name = asset.get("name")
        require(name in asset_specs() and name not in by_name, "Unexpected or duplicate private asset.")
        by_name[name] = asset_id(asset, name)
    require(len(set(by_name.values())) == len(by_name), "Duplicate private asset ID.")
    return by_name


@archive_phase("readback")
def verify_asset(target, name, ident):
    size, digest = asset_specs()[name]
    contents = target.download(f"{RELEASES_PATH}/assets/{ident}", size)
    require(len(contents) == size and sha256(contents) == digest, "Private asset readback differs.")
    if name == SUMS_NAME:
        require(contents == expected_sums(), "Private checksum manifest differs.")


def source_zip(source):
    with archive_phase("source_meta"):
        meta = source.json(SOURCE_PREFIX)
        require(
            meta.get("id") == ARTIFACT_ID
            and meta.get("workflow_run", {}).get("id") == SOURCE_RUN_ID
            and meta.get("name") == SOURCE_NAME
            and meta.get("expired") is False
            and meta.get("size_in_bytes") == ZIP_SIZE
            and meta.get("digest") == "sha256:" + ZIP_SHA256,
            "Source artifact identity, size or digest failed verification.",
        )
    with archive_phase("source_download"):
        zipped = source.download(SOURCE_PREFIX + "/zip", ZIP_SIZE, accept=JSON_ACCEPT)
        require(
            len(zipped) == ZIP_SIZE and sha256(zipped) == ZIP_SHA256,
            "Source ZIP bytes did not match the pinned digest.",
        )
        return zipped


def archive(source, target):
    check_private(target)
    release_id = find_release(target)
    assets = inventory(target, release_id) if release_id is not None else {}
    for name, ident in assets.items():
        verify_asset(target, name, ident)
    # Verify the original before any destination write. A complete private copy
    # can be reverified without access to the public source after its removal.
    pending = {}
    if ARCHIVE_NAME not in assets:
        pending[ARCHIVE_NAME] = source_zip(source)
    if SUMS_NAME not in assets:
        pending[SUMS_NAME] = expected_sums()
    if release_id is None:
        check_private(target)
        with archive_phase("release_create"):
            release_id = validate_release(target.json(RELEASES_PATH, {
                "tag_name": TAG, "target_commitish": "main", "name": TAG,
                "body": RELEASE_BODY, "draft": True, "prerelease": True,
            }))
    with archive_phase("target_check"):
        require(find_release(target) == release_id, "Private draft release inventory changed.")
    for name, contents in pending.items():
        latest = inventory(target, release_id)
        with archive_phase("asset_upload"):
            require(latest == assets, "Private asset inventory changed; no overwrite attempted.")
            assets[name] = asset_id(target.upload(release_id, name, contents), name)
    # Use a fresh release/asset inventory and authenticated download by numeric
    # asset ID, not response echoes, the upload stream or public browser URLs.
    latest = inventory(target, release_id)
    with archive_phase("readback"):
        require(latest == assets and set(latest) == set(asset_specs()), "Private archive is incomplete.")
    if pending:
        for name, ident in latest.items():
            verify_asset(target, name, ident)
    return release_id


def main():
    if not (
        os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
        and os.environ.get("GITHUB_REF") == "refs/heads/main"
        and os.environ.get("GITHUB_REPOSITORY") == SOURCE_REPO
    ):
        raise SystemExit("C-041 requires a manual workflow run on the source repository's main.")
    try:
        with archive_phase("source_meta"):
            source = GitHub(os.environ.get("C041_SOURCE_ACTIONS_TOKEN", ""))
        with archive_phase("target_check"):
            target = GitHub(os.environ.get("C041_PRIVATE_RELEASE_TOKEN", ""))
        archive(source, target)
        print("C-041 verified: identical ZIP and checksum manifest read back from a private draft.")
    except ArchiveError as exc:
        raise SystemExit(f"C-041 blocked: {exc.public_diagnostic()}") from None
    except Exception:
        # Even transport errors can include signed storage URLs in their text.
        raise SystemExit("C-041 blocked: private transfer or verification failed.") from None


if __name__ == "__main__":
    main()
