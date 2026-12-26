"""Private actual-start evidence archival contract. No provider or storage calls.

The authenticated worker attests its persisted readback. A private append-only
archive must retain every link; a hash alone is not a trusted external source.
"""
from copy import deepcopy
import hashlib
import json
from datetime import timedelta

from .actual_start_receipts import (OVERFLOW, RETENTION, aware, clean_map,
                                    verified_for_row)

SOURCE = "private_match_status_worker_readback_v1"
MAX_GAP = timedelta(hours=2)
MAX_READBACK_LAG = timedelta(minutes=10)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def _digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def snapshot_reference(snapshot):
    if not isinstance(snapshot, dict) or "actual_start_receipts" not in snapshot:
        return None
    stamp = aware(snapshot.get("updated_at"))
    receipts = snapshot.get("actual_start_receipts")
    if stamp is None or not isinstance(receipts, dict) or clean_map(receipts, stamp) != receipts:
        raise ValueError("Invalid private actual-start snapshot")
    return {"updated_at": stamp.isoformat(),
            "sha256": _digest({"updated_at": stamp.isoformat(), "receipts": receipts})}


def attest(previous, saved, persisted, readback_at):
    """Build detached metadata only after exact independent persisted readback."""
    current = snapshot_reference(saved)
    if current is None or snapshot_reference(persisted) != current:
        raise ValueError("Private actual-start readback mismatch")
    prior = snapshot_reference(previous)
    updated = aware(current["updated_at"])
    if readback_at.tzinfo is None or not timedelta(0) <= readback_at - updated <= MAX_READBACK_LAG:
        raise ValueError("Invalid private actual-start readback clock")
    if prior and aware(prior["updated_at"]) >= updated:
        raise ValueError("Nonmonotonic private actual-start snapshot")
    return {"schema": 1, "source": SOURCE, "snapshot": current, "previous": prior,
            "readback_at": readback_at.isoformat(),
            "complete": OVERFLOW not in saved["actual_start_receipts"]}


def worker_archive_fields(previous, saved, persisted, readback_at, *, enabled=False):
    """Expose only independently verified receipt evidence to the opt-in worker."""
    if enabled is not True:
        return {}
    try:
        meta = attest(previous, saved, persisted, readback_at)
        return {"actual_start_archive": meta,
                "actual_start_receipts": deepcopy(persisted["actual_start_receipts"])}
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        return {"actual_start_archive_unverified": True}


def envelope(response):
    """Accept only the detached attestation plus exact receipt map, never member rows."""
    if not isinstance(response, dict) or not isinstance(response.get("actual_start_archive"), dict):
        raise ValueError("Worker has no actual-start archival attestation")
    result = {"attestation": response["actual_start_archive"],
              "receipts": response.get("actual_start_receipts")}
    validate(result)
    return result


def validate(record):
    if not isinstance(record, dict) or set(record) != {"attestation", "receipts"}:
        raise ValueError("Invalid private actual-start archive envelope")
    meta = record["attestation"]
    expected = {"schema", "source", "snapshot", "previous", "readback_at", "complete"}
    if (not isinstance(meta, dict) or set(meta) != expected or type(meta["schema"]) is not int
            or meta["schema"] != 1 or meta["source"] != SOURCE or type(meta["complete"]) is not bool):
        raise ValueError("Invalid actual-start archive attestation")
    ref = meta["snapshot"]
    if not isinstance(ref, dict) or set(ref) != {"updated_at", "sha256"}:
        raise ValueError("Invalid actual-start snapshot reference")
    updated, checked = aware(ref["updated_at"]), aware(meta["readback_at"])
    if (not updated or not checked or not timedelta(0) <= checked - updated <= MAX_READBACK_LAG or
            snapshot_reference({"updated_at": ref["updated_at"],
                                "actual_start_receipts": record["receipts"]}) != ref or
            meta["complete"] != (OVERFLOW not in record["receipts"])):
        raise ValueError("Invalid archived actual-start readback")
    previous = meta["previous"]
    if previous is not None:
        if (not isinstance(previous, dict) or set(previous) != {"updated_at", "sha256"}
                or not isinstance(previous["sha256"], str) or len(previous["sha256"]) != 64
                or any(c not in "0123456789abcdef" for c in previous["sha256"])
                or not aware(previous["updated_at"]) or aware(previous["updated_at"]) >= updated):
            raise ValueError("Invalid archived predecessor")
    return updated, checked


def _still_live(item, now):
    when = aware(item.get("conflicted_at") if item.get("status") == "conflict" else item.get("observed_at"))
    return when is not None and when + RETENTION >= now


class ArchiveEvidence:
    """A complete, independently pinned private archive chain.

    Only first observations with a complete seven-day transfer window and no
    observed tombstone, overflow, or identity reuse are admitted. Caller must
    independently verify the source commit/path/digest manifest; this validates
    semantic and temporal chain integrity, not external authorization.
    """
    def __init__(self, records, *, expected_predecessor=None):
        self.items = {}
        self.conflicts = set()
        self.overflow = []
        self.end = None
        self.start = None
        self.covered_through = None
        self.anchored = expected_predecessor is not None
        # An independently pinned later anchor permits only observations
        # first seen after that selected archive segment begins.
        prior = expected_predecessor
        prior_map = {}
        for record in records:
            updated, checked = validate(record)
            meta, receipts = record["attestation"], record["receipts"]
            if meta["previous"] != prior:
                raise ValueError("Missing or divergent actual-start archive link")
            if self.end is not None and (checked < self.end or updated - aware(prior["updated_at"]) > MAX_GAP):
                raise ValueError("Actual-start archive clock gap")
            if self.start is None:
                self.start = updated
            if OVERFLOW in prior_map and OVERFLOW in receipts:
                if aware(receipts[OVERFLOW]["observed_at"]) < aware(prior_map[OVERFLOW]["observed_at"]):
                    raise ValueError("Actual-start overflow marker moved backwards")
            # A missing immutable first observation/tombstone during retention
            # is a lost link even if the snapshot digests themselves agree.
            if OVERFLOW not in receipts:
                for eid, old in prior_map.items():
                    if not _still_live(old, updated):
                        continue
                    new = receipts.get(eid)
                    if eid == OVERFLOW:
                        raise ValueError("Active actual-start overflow marker disappeared")
                    if old != new and not (old["status"] == "verified_explicit"
                                           and isinstance(new, dict) and new.get("status") == "conflict"):
                        raise ValueError("Actual-start receipt changed/disappeared inside retention")
            for eid, item in receipts.items():
                if eid == OVERFLOW:
                    # Any loss since the prior archived tick could be older
                    # than the latest marker. Cover the whole observation gap.
                    lower = aware(prior["updated_at"]) if prior else updated
                    self.overflow.append((min(lower, aware(item["observed_at"])),
                                          aware(item["observed_at"]) + RETENTION))
                    continue
                if item["status"] == "conflict":
                    self.conflicts.add(eid)
                    continue
                old = self.items.get(eid)
                if old and old != item:
                    self.conflicts.add(eid)
                else:
                    self.items[eid] = deepcopy(item)
            self.end = checked
            self.covered_through = updated
            prior, prior_map = meta["snapshot"], receipts
        if self.start is None:
            raise ValueError("Empty private actual-start archive")

    def verified(self, row, now):
        if self.end > now:
            return None
        eid = str(row.get("event_id") or "")
        item = self.items.get(eid)
        if not item or eid in self.conflicts:
            return None
        observed = aware(item["observed_at"])
        deadline = observed + RETENTION
        # A later anchor cannot prove the preceding window did not lose a
        # receipt. Warm up one full retention interval before admitting a new
        # observation in that segment.
        first_admissible = self.start + (RETENTION if self.anchored else timedelta(0))
        if observed < first_admissible or deadline > self.covered_through:
            return None
        if any(first <= deadline and last >= observed for first, last in self.overflow):
            return None
        # The contemporaneous receipt is validated at its original time, not
        # aged out merely because the independently archived chain is historical.
        return verified_for_row({eid: item}, row, observed)
