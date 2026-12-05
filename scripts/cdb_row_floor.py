"""Single source for the canonical CDB row-count floor (C-031 B, #2065).

Replaces the stale hardcoded 993759 in workflows. The floor is the
``rows_after`` of the last approved ledger entry. Any lower count is a
regression unless a new, evidenced ledger entry explains it.
"""
from __future__ import annotations

import json
from pathlib import Path

LEDGER = Path(__file__).with_name("cdb_row_count_ledger.json")


def load_ledger(path: Path = LEDGER) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    entries = data.get("entries") if isinstance(data, dict) else None
    if data.get("schema") != 1 or not isinstance(entries, list) or not entries:
        raise ValueError("Invalid CDB row-count ledger")
    previous = None
    for entry in entries:
        rows = entry.get("rows_after") if isinstance(entry, dict) else None
        if type(rows) is not int or rows <= 0 or not str(entry.get("evidence") or "").strip():
            raise ValueError("Ledger entry needs positive rows_after and evidence")
        if "delta" in entry:
            before = entry.get("rows_before")
            if type(before) is not int or type(entry["delta"]) is not int or before + entry["delta"] != rows:
                raise ValueError("Ledger delta does not reconcile")
        if previous is not None and str(entry.get("date")) < str(previous.get("date")):
            raise ValueError("Ledger entries must be chronological")
        previous = entry
    return entries


def floor(path: Path = LEDGER) -> int:
    return load_ledger(path)[-1]["rows_after"]


def check(count: object, label: str = "CDB row-count regression", path: Path = LEDGER) -> int:
    if type(count) is not int:
        raise AssertionError(f"{label}: non-integer count")
    minimum = floor(path)
    if count < minimum:
        raise AssertionError(f"{label}: {count} < approved floor {minimum}")
    return count


if __name__ == "__main__":
    print(floor())
