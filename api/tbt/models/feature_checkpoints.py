"""Year-checkpointed point-in-time feature build (bit-identical, faster reruns).

The training frame is a strictly sequential replay: features for a match
depend on every earlier completed match. A full replay of ~1M matches takes
~50 min. Between runs, history usually changes only in the most recent
period, so we persist, per calendar year Y (UTC):

* ``state-Y.pkl``  – the FeatureBuilder state just BEFORE the first match of Y
* ``frame-Y.pkl``  – the feature rows produced for matches of year Y
* ``manifest.json`` – a config fingerprint and, per year, the SHA-256 of every
  completed match that precedes Y (the full prefix, all fields)

On the next run we resume from the latest year whose prefix hash and config
fingerprint still match, reuse the stored rows of earlier years and replay
only the rest. Any change to an older match, to the builder code or to the
profile flags changes the hash/fingerprint, so the build falls back to an
earlier year or a full replay. Year boundaries coincide with the builder's
calendar-day batches, so the result is identical to one full replay
(verified with ``assert_frame_equal(check_exact=True)``).
"""
from __future__ import annotations

import ast
from datetime import timezone
from hashlib import sha256
import json
import pickle
from pathlib import Path
import platform
from typing import Callable

import numpy as np
import pandas as pd

SCHEMA = 3  # v3: per-file SHA-256 + fingerprint of the code the builder uses
KEEP_STATES = 3  # states are large; keep only the most recent years


def _feature_sources(package_root: Path) -> list[Path]:
    """Every package file the feature build can execute, found by its imports.

    Follows absolute, relative and function-level imports from the builder, so
    a new helper (Elo, rates, schemas…) is covered without a hand-kept list.
    An import that cannot be read statically falls back to the whole package:
    that costs only speed, never correctness.
    """
    package = package_root.name
    pending = [package_root / "models/feature_builder.py",
               package_root / "models/feature_checkpoints.py"]
    found: set[Path] = set()
    while pending:
        path = pending.pop()
        if path in found or not path.is_file():
            continue
        found.add(path)
        parts = [package, *path.relative_to(package_root).parts[:-1]]
        # Importing a module also runs every parent package.
        for depth in range(1, len(parts) + 1):
            pending.append(package_root.joinpath(*parts[1:depth]) / "__init__.py")
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                base = parts[:len(parts) - node.level + 1] if node.level else []
                base = base + (node.module.split(".") if node.module else [])
                names = [".".join([*base, alias.name]) for alias in node.names] + [".".join(base)]
            else:
                called = getattr(node, "func", None)
                name = getattr(called, "id", None) or getattr(called, "attr", None)
                if name not in {"__import__", "import_module"}:
                    continue
                literal = node.args[0] if len(node.args) == 1 and not node.keywords else None
                if not (isinstance(literal, ast.Constant) and isinstance(literal.value, str)):
                    return sorted(package_root.rglob("*.py"))
                names = [literal.value]
            for name in names:
                if name.split(".")[0] == package:
                    target = package_root.joinpath(*name.split(".")[1:])
                    pending += [target.with_suffix(".py"), target / "__init__.py"]
    return sorted(found)


def _config_fingerprint(builder) -> str:
    from . import feature_builder as fb_module
    # Unrelated code (betting, web API, Telegram…) must not force a ~70 min
    # replay of one million matches; anything the features use must.
    package_root = Path(fb_module.__file__).resolve().parents[1]
    digest = sha256()
    for source in _feature_sources(package_root):
        digest.update(source.relative_to(package_root).as_posix().encode())
        digest.update(source.read_bytes())
    digest.update(repr((platform.python_version(), np.__version__, pd.__version__)).encode())
    flags = {k: v for k, v in sorted(vars(builder).items())
             if isinstance(v, (bool, int, float, str))}
    digest.update(json.dumps({"schema": SCHEMA, "flags": flags,
                              "features": list(fb_module.FEATURE_NAMES)},
                             sort_keys=True).encode())
    return digest.hexdigest()


def _year(match) -> int:
    return match.scheduled_at.astimezone(timezone.utc).year


def _prefix_hashes(completed) -> dict[int, str]:
    """{Y: sha256 of all completed matches strictly before year Y}."""
    out: dict[int, str] = {}
    digest = sha256()
    current = None
    for match in completed:
        year = _year(match)
        if year != current:
            out[year] = digest.copy().hexdigest()
            current = year
        digest.update(repr(match).encode("utf-8"))
        digest.update(b"\x00")
    return out


def build_with_checkpoints(builder_factory: Callable[[], object], matches,
                           cache_dir: Path, *, log=print) -> tuple[pd.DataFrame, dict]:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    completed = sorted((m for m in matches if m.is_completed),
                       key=lambda m: (m.scheduled_at, m.match_id))
    builder = builder_factory()
    config = _config_fingerprint(builder)
    hashes = _prefix_hashes(completed)
    years = sorted(hashes)
    manifest_path = cache_dir / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text())
    except (OSError, ValueError):
        manifest = {}
    stored = manifest.get("years", {}) if manifest.get("config") == config else {}

    def file_ok(name, expected):
        path = cache_dir / name
        return (isinstance(expected, str) and path.is_file()
                and sha256(path.read_bytes()).hexdigest() == expected)

    resume_year = None
    for year in reversed(years):
        entry = stored.get(str(year))
        if (entry and entry.get("prefix_sha256") == hashes[year]
                and file_ok(f"state-{year}.pkl", entry.get("state_sha256"))
                and all(stored.get(str(y), {}).get("prefix_sha256") == hashes[y]
                        and file_ok(f"frame-{y}.pkl", stored.get(str(y), {}).get("frame_sha256"))
                        for y in years if y < year)):
            resume_year = year
            break

    frames: list[pd.DataFrame] = []
    if resume_year is not None:
        builder = pickle.loads((cache_dir / f"state-{resume_year}.pkl").read_bytes())
        for y in years:
            if y < resume_year:
                frames.append(pd.read_pickle(cache_dir / f"frame-{y}.pkl"))
    start = resume_year if resume_year is not None else years[0] if years else None
    log(json.dumps({"feature_checkpoint": {
        "resume_year": resume_year, "years": len(years),
        "reused_rows": int(sum(len(f) for f in frames)),
        "replay_years": [y for y in years if start is not None and y >= start]}}))

    new_years = dict(stored) if resume_year is not None else {}
    by_year: dict[int, list] = {}
    for match in completed:
        by_year.setdefault(_year(match), []).append(match)
    for y in years:
        if start is None or y < start:
            continue
        state_bytes = pickle.dumps(builder, protocol=5)
        (cache_dir / f"state-{y}.pkl").write_bytes(state_bytes)
        frame = builder.build_training_frame(by_year[y])
        frame.to_pickle(cache_dir / f"frame-{y}.pkl")
        new_years[str(y)] = {
            "prefix_sha256": hashes[y], "rows": int(len(frame)),
            "state_sha256": sha256(state_bytes).hexdigest(),
            "frame_sha256": sha256((cache_dir / f"frame-{y}.pkl").read_bytes()).hexdigest(),
        }
        frames.append(frame)

    keep = set(years[-KEEP_STATES:])
    for path in cache_dir.glob("state-*.pkl"):
        if int(path.stem.split("-")[1]) not in keep:
            path.unlink()
    for path in cache_dir.glob("frame-*.pkl"):
        if int(path.stem.split("-")[1]) not in hashes:
            path.unlink()
    manifest_path.write_text(json.dumps({"schema": SCHEMA, "config": config,
                                         "years": {k: v for k, v in new_years.items()
                                                   if int(k) in hashes}},
                                        sort_keys=True, indent=1))
    frame = pd.concat(frames, ignore_index=True) if frames else builder.build_training_frame([])
    return frame, {"resume_year": resume_year, "replayed_years": len(
        [y for y in years if start is not None and y >= start])}
