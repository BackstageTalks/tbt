import dataclasses
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys

import pandas as pd

from tbt.models import feature_checkpoints as checkpoints
from tbt.models.feature_builder import FeatureBuilder
from tbt.models.feature_checkpoints import build_with_checkpoints
from tbt.schemas import MatchRecord

ROOT = Path(__file__).resolve().parents[1]


def _history(count=900):
    return [
        MatchRecord(
            match_id=f"ck-{i}", tour=("atp" if i % 2 else "wta"),
            scheduled_at=datetime(2023, 11, 1, tzinfo=timezone.utc) + timedelta(days=i // 3),
            player1_id=str(i % 17 + 1), player2_id=str((i + 1) % 17 + 1),
            player1_name=f"Player {i % 17 + 1}", player2_name=f"Player {(i+1) % 17 + 1}",
            winner_id=str(i % 17 + 1 if i % 3 else (i + 1) % 17 + 1),
            surface=("hard", "clay", "grass")[i % 3],
        )
        for i in range(count)
    ]


def _full(matches):
    return FeatureBuilder().build_training_frame(matches).reset_index(drop=True)


def _ck(matches, d):
    frame, info = build_with_checkpoints(FeatureBuilder, matches, d, log=lambda _s: None)
    return frame.reset_index(drop=True), info


def test_checkpointed_build_is_bit_identical_and_resumes(tmp_path):
    matches = _history()
    full = _full(matches)
    cold, info = _ck(matches, tmp_path)
    assert info["resume_year"] is None
    pd.testing.assert_frame_equal(full, cold, check_exact=True)
    warm, info = _ck(matches, tmp_path)
    assert info["resume_year"] == 2024 and info["replayed_years"] == 1
    pd.testing.assert_frame_equal(full, warm, check_exact=True)


def test_change_in_older_year_forces_earlier_replay(tmp_path):
    matches = _history()
    _ck(matches, tmp_path)
    k = next(i for i, m in enumerate(matches) if m.scheduled_at.year == 2023)
    changed = list(matches)
    changed[k] = dataclasses.replace(changed[k], player1_rank=7)
    frame, info = _ck(changed, tmp_path)
    assert info["resume_year"] == 2023
    pd.testing.assert_frame_equal(_full(changed), frame, check_exact=True)


def test_code_or_flag_change_invalidates(tmp_path):
    matches = _history(300)
    _ck(matches, tmp_path)
    frame, info = build_with_checkpoints(
        lambda: FeatureBuilder(point_weighted_quality=True), matches, tmp_path,
        log=lambda _s: None)
    assert info["resume_year"] is None


def _package(root, extra=""):
    files = {
        "__init__.py": "", "models/__init__.py": "", "services/__init__.py": "",
        "models/feature_builder.py": "from ..schemas import A\nfrom .elo import e\n"
                                     "def f():\n    from tbt.services.countries import c\n" + extra,
        "models/elo.py": "from tbt import utils\n", "utils.py": "", "schemas.py": "",
        "services/countries.py": "", "services/betting.py": "",
    }
    for name, text in files.items():
        path = root / "tbt" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root / "tbt"


def test_cache_key_covers_every_import_kind_but_not_unrelated_code(tmp_path):
    root = _package(tmp_path)
    names = {p.relative_to(root).as_posix() for p in checkpoints._feature_sources(root)}
    assert names == {"__init__.py", "models/__init__.py", "services/__init__.py",
                     "models/feature_builder.py", "models/elo.py", "utils.py",
                     "schemas.py", "services/countries.py"}


def test_unreadable_dynamic_import_falls_back_to_the_whole_package(tmp_path):
    root = _package(tmp_path, "import importlib\nimportlib.import_module(name)\n")
    assert root / "services/betting.py" in checkpoints._feature_sources(root)


def test_literal_dynamic_import_is_followed_like_a_normal_one(tmp_path):
    root = _package(tmp_path, "__import__('datetime')\n__import__('tbt.services.betting')\n")
    found = checkpoints._feature_sources(root)
    assert root / "services/betting.py" in found and root / "services/__init__.py" in found


def test_real_builder_loads_only_modules_covered_by_the_cache_key():
    """Runtime proof: modules the builder really imports are all in the key."""
    script = (
        "import sys, json\n"
        "from test_feature_checkpoints import _history, FeatureBuilder\n"
        "FeatureBuilder().build_training_frame(_history(60))\n"
        "print(json.dumps([m.__file__ for n, m in sys.modules.items() "
        "if n.split('.')[0] == 'tbt' and getattr(m, '__file__', None)]))\n")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(
        [str(ROOT / "api"), str(ROOT / "scripts"), str(ROOT / "tests")])}
    done = subprocess.run([sys.executable, "-c", script], env=env, cwd=ROOT,
                          capture_output=True, text=True, check=True)
    loaded = {Path(p).resolve() for p in json.loads(done.stdout.splitlines()[-1])}
    covered = set(checkpoints._feature_sources((ROOT / "api/tbt").resolve()))
    assert loaded and loaded <= covered
    assert len(covered) < 40  # unrelated services must stay out
