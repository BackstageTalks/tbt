"""Offline immutable-writer regressions; no GitHub or bookmaker requests."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import archive_fortuna_aces as writer

DAY = "2026-11-30"
PATH = "research/fortuna-aces/2026-11-30/fortuna-20261129220645568248Z-46315313356-2.json"


def report():
    return {"schema": 2, "source": "public_fortuna_sk", "target_betting_day": DAY,
            "captured_at": "2026-11-29T22:06:45.568248+00:00", "status": "audited",
            "coverage_truncated": False, "events_in_target_window": [], "exact_aces_pairs": 0,
            "cdb_writes": 0, "published_picks_changed": 0, "provider_paid_calls": 0}


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()


class FakeGitHub:
    def __init__(self, *, existing=None, blob=False, write_error=None, path=PATH):
        self.saved = existing
        self.blob = blob
        self.write_error = write_error
        self.path = path
        self.calls = []
        self.puts = []
        self.metadata_transform = None
        self.blob_transform = None

    def __call__(self, args):
        self.calls.append(list(args))
        if "PUT" in args:
            payload_path = Path(args[args.index("--input") + 1])
            payload = json.loads(payload_path.read_text(encoding="utf-8"))
            self.puts.append(payload)
            if self.saved is not None:
                raise subprocess.CalledProcessError(1, args, stderr=b"gh: sha wasn't supplied (HTTP 422)")
            self.saved = base64.b64decode(payload["content"])
            if self.write_error:
                raise self.write_error
            return b'{"content":{"sha":"write_response_is_not_evidence"}}'
        if "/git/blobs/" in args[-1]:
            value = {"sha": blob_sha(self.saved), "size": len(self.saved), "encoding": "base64",
                     "content": base64.encodebytes(self.saved).decode("ascii")}
            if self.blob_transform:
                value = self.blob_transform(value)
            return json.dumps(value).encode()
        if self.saved is None:
            raise subprocess.CalledProcessError(1, args, stderr=b"gh: Not Found (HTTP 404)")
        value = {"type": "file", "path": self.path, "size": len(self.saved), "sha": blob_sha(self.saved),
                 "encoding": "none" if self.blob else "base64",
                 "content": "" if self.blob else base64.encodebytes(self.saved).decode("ascii")}
        if self.metadata_transform:
            value = self.metadata_transform(value)
        return json.dumps(value).encode()


class ImmutableFortunaArchive(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "capture.json"
        self.raw = (json.dumps(report(), ensure_ascii=False, indent=2) + "\n").encode()
        self.path.write_bytes(self.raw)

    def archive(self, fake, **kwargs):
        return writer.archive(self.path, repo=kwargs.pop("repo", writer.DATA_REPO),
                              run_id=kwargs.pop("run_id", "46315313356"),
                              attempt=kwargs.pop("attempt", "2"), runner=fake, **kwargs)

    def test_create_exact_utf8_bytes_and_independent_readback_without_update_sha(self):
        data = report()
        data["note"] = "Súkromné pozorovanie: esá"
        self.raw = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode()
        self.path.write_bytes(self.raw)
        fake = FakeGitHub()
        receipt = self.archive(fake)
        self.assertEqual(fake.saved, self.raw)
        self.assertEqual(receipt["status"], "PERSISTED_VERIFIED_READBACK")
        self.assertEqual(receipt["archive_path"], PATH)
        self.assertEqual(receipt["sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertTrue(receipt["created"])
        self.assertEqual(len(fake.calls), 3)
        self.assertEqual(len(fake.puts), 1)
        self.assertNotIn("sha", fake.puts[0])
        self.assertEqual(fake.puts[0]["branch"], "main")
        self.assertEqual(fake.calls[-1], ["gh", "api", f"repos/{writer.DATA_REPO}/contents/{PATH}?ref=main"])
        self.assertFalse(Path(fake.calls[1][-1]).exists())

    def test_verified_identical_repeat_is_a_read_only_noop(self):
        fake = FakeGitHub(existing=self.raw)
        receipt = self.archive(fake)
        self.assertFalse(receipt["created"])
        self.assertEqual(len(fake.calls), 1)
        self.assertFalse(fake.puts)

    def test_existing_same_json_with_different_bytes_is_conflict(self):
        existing = json.dumps(report()).encode()
        fake = FakeGitHub(existing=existing)
        with self.assertRaisesRegex(writer.ArchiveError, "immutable_archive_conflict"):
            self.archive(fake)
        self.assertEqual(fake.saved, existing)
        self.assertFalse(fake.puts)

    def test_contents_without_inline_bytes_reads_verified_blob(self):
        fake = FakeGitHub(blob=True)
        receipt = self.archive(fake)
        self.assertEqual(receipt["sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertTrue(fake.calls[-1][-1].endswith("/git/blobs/" + blob_sha(self.raw)))

    def test_ambiguous_put_success_requires_readback_and_never_repeats_put(self):
        fake = FakeGitHub(write_error=subprocess.TimeoutExpired("gh", 60))
        receipt = self.archive(fake)
        self.assertEqual(receipt["status"], "PERSISTED_VERIFIED_READBACK")
        self.assertFalse(receipt["created"])
        self.assertEqual(len(fake.puts), 1)
        self.assertEqual(len(fake.calls), 3)

    def test_missing_after_failed_create_is_not_success(self):
        calls = []
        def failed(args):
            calls.append(args)
            raise subprocess.CalledProcessError(1, args, stderr=b"gh: Not Found (HTTP 404)")
        with self.assertRaisesRegex(writer.ArchiveError, "archive_create_not_verified"):
            self.archive(failed)
        self.assertEqual(sum("PUT" in args for args in calls), 1)

    def test_auth_or_network_read_error_never_starts_write(self):
        for stderr in (b"gh: Bad credentials (HTTP 401)", b"gh: forbidden (HTTP 403)",
                       b"network error", b"bad credentials secret-value"):
            with self.subTest(stderr=stderr):
                calls = []
                def failed(args):
                    calls.append(args)
                    raise subprocess.CalledProcessError(1, args, stderr=stderr)
                with self.assertRaisesRegex(writer.ArchiveError, "archive_read_unavailable") as caught:
                    self.archive(failed)
                self.assertEqual(len(calls), 1)
                self.assertNotIn("secret-value", str(caught.exception))

    def test_unavailable_or_truncated_capture_is_preserved_not_dropped(self):
        for status, truncated in (("source_unavailable", True), ("audited", True),
                                  ("no_exact_aces_market_available", False)):
            with self.subTest(status=status, truncated=truncated):
                data = report()
                data.update(status=status, coverage_truncated=truncated)
                raw = (json.dumps(data) + "\n").encode()
                self.path.write_bytes(raw)
                fake = FakeGitHub()
                self.archive(fake)
                self.assertEqual(fake.saved, raw)

    def test_terminal_time_is_converted_to_utc_for_new_capture_filename(self):
        data = report()
        data["completed_at"] = "2026-11-29T23:07:12.000039+01:00"
        self.path.write_text(json.dumps(data))
        target = "research/fortuna-aces/2026-11-30/fortuna-20261129220712000039Z-46315313356-2.json"
        fake = FakeGitHub(path=target)
        receipt = self.archive(fake)
        self.assertEqual(receipt["archive_path"], target)
        self.assertEqual(fake.calls[0][-1], f"repos/{writer.DATA_REPO}/contents/{target}?ref=main")

    def test_newer_failure_from_older_run_sorts_after_prior_success(self):
        old_receipt = self.archive(FakeGitHub())
        data = report()
        data.update(captured_at="2026-11-30T05:10:00+00:00", status="source_unavailable",
                    coverage_truncated=True)
        self.path.write_text(json.dumps(data))
        target = "research/fortuna-aces/2026-11-30/fortuna-20261130051000000000Z-100-3.json"
        new_receipt = self.archive(FakeGitHub(path=target), run_id="100", attempt="3")
        self.assertGreater(new_receipt["archive_path"], old_receipt["archive_path"])

    def test_invalid_or_earlier_terminal_time_rejected_before_network(self):
        for value in ("2026-11-29T22:06:45", None, "", "2026-11-29T22:06:44Z"):
            with self.subTest(completed_at=value):
                data = report()
                data["completed_at"] = value
                self.path.write_text(json.dumps(data))
                fake = FakeGitHub()
                with self.assertRaises(writer.ArchiveError):
                    self.archive(fake)
                self.assertFalse(fake.calls)

    def test_invalid_repo_day_and_run_identifiers_make_zero_requests(self):
        bad_args = [{"repo": "BackstageTalks/tbt"}, {"repo": writer.DATA_REPO + "/../tbt"},
                    {"run_id": "../other"}, {"run_id": "1?ref=other"}, {"run_id": "0"},
                    {"run_id": True}, {"run_id": "１２３"}, {"attempt": "-1"}, {"attempt": None}]
        for args in bad_args:
            with self.subTest(args=args):
                fake = FakeGitHub()
                with self.assertRaises(writer.ArchiveError):
                    self.archive(fake, **args)
                self.assertFalse(fake.calls)
        for day in ("2026-02-30", "2026-11-30/../other", "20261130", "2026-1-1"):
            data = report()
            data["target_betting_day"] = day
            self.path.write_text(json.dumps(data))
            fake = FakeGitHub()
            with self.assertRaisesRegex(writer.ArchiveError, "invalid_target_day"):
                self.archive(fake)
            self.assertFalse(fake.calls)

    def test_invalid_report_contract_makes_zero_requests(self):
        changes = [{"schema": 1}, {"schema": 2.0}, {"source": "propline_free"},
                   {"cdb_writes": 1}, {"published_picks_changed": 1}, {"provider_paid_calls": False},
                   {"status": "unknown"}, {"status": []}, {"coverage_truncated": "false"},
                   {"events_in_target_window": {}}, {"exact_aces_pairs": True},
                   {"captured_at": "2026-11-29T22:00:00"}]
        for changed in changes:
            with self.subTest(changed=changed):
                data = report()
                data.update(changed)
                self.path.write_text(json.dumps(data))
                fake = FakeGitHub()
                with self.assertRaises(writer.ArchiveError):
                    self.archive(fake)
                self.assertFalse(fake.calls)

    def test_duplicate_keys_nonfinite_and_non_utf8_json_are_rejected(self):
        for raw in (b'{"schema": 1, "schema": 2}', b'{"value": NaN}', b'{"value":"\xff"}', b'[]'):
            self.path.write_bytes(raw)
            fake = FakeGitHub()
            with self.assertRaisesRegex(writer.ArchiveError, "invalid_report_json"):
                self.archive(fake)
            self.assertFalse(fake.calls)

    def test_report_size_limit_is_enforced_before_network(self):
        fake = FakeGitHub()
        with patch.object(writer, "MAX_ARCHIVE_BYTES", len(self.raw) - 1):
            with self.assertRaisesRegex(writer.ArchiveError, "invalid_report_size"):
                self.archive(fake)
        self.assertFalse(fake.calls)

    def test_remote_oversized_blob_is_rejected(self):
        fake = FakeGitHub(existing=self.raw, blob=True)
        fake.blob_transform = lambda value: {**value, "size": writer.MAX_ARCHIVE_BYTES + 1}
        with self.assertRaisesRegex(writer.ArchiveError, "archive_blob_metadata_mismatch"):
            self.archive(fake)
        self.assertFalse(fake.puts)

    def test_remote_oversized_metadata_is_rejected_before_blob_fetch(self):
        fake = FakeGitHub(existing=self.raw, blob=True)
        fake.metadata_transform = lambda value: {**value, "size": writer.MAX_ARCHIVE_BYTES + 1}
        with self.assertRaisesRegex(writer.ArchiveError, "archive_size_invalid"):
            self.archive(fake)
        self.assertEqual(len(fake.calls), 1)

    def test_path_blob_id_and_corrupt_bytes_are_never_trusted(self):
        cases = [({"path": "canonical/file.json"}, "archive_path_mismatch"),
                 ({"sha": "../../canonical"}, "invalid_archive_blob_id"),
                 ({"sha": "0" * 40}, "archive_blob_checksum_mismatch"),
                 ({"content": "!!!"}, "invalid_archive_base64")]
        for values, reason in cases:
            with self.subTest(reason=reason):
                fake = FakeGitHub(existing=self.raw)
                fake.metadata_transform = lambda value: {**value, **values}
                with self.assertRaisesRegex(writer.ArchiveError, reason):
                    self.archive(fake)
                self.assertFalse(fake.puts)

    def test_readback_difference_after_create_is_conflict(self):
        fake = FakeGitHub()
        def tampered(args):
            response = fake(args)
            if "PUT" in args:
                fake.saved += b" "
            return response
        with self.assertRaisesRegex(writer.ArchiveError, "immutable_archive_conflict"):
            self.archive(tampered)
        self.assertEqual(len(fake.puts), 1)


if __name__ == "__main__":
    unittest.main()
