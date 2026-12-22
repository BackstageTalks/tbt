"""7.2.3: larger boost, labels from 2022, short recent calibration."""
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from tbt.models.ensemble import TennisEnsemble
from tbt.services import training
from tbt.services.training_profiles import (
    BOOST_723_PARAMS, CALIBRATION_723_DAYS, RESEARCH_PROFILES, TRAINING_PROFILES,
    VERSION_PREFIXES,
)

ROOT = Path(__file__).resolve().parents[1]
PROFILE = "boost-7.2.3"


def _frame(start="2021-06-01", end="2026-12-01", per_day=3):
    days = pd.date_range(start, end, tz="UTC").repeat(per_day)
    return pd.DataFrame({"scheduled_at": days, "match_id": np.arange(len(days)).astype(str),
                         "target": np.arange(len(days)) % 2})


class _Champion:
    metadata = {"history_end": "2026-10-26T12:00:00Z"}


def test_learning_window_starts_in_2022_and_older_profiles_keep_2024():
    frame = _frame(end="2024-06-01")
    assert training._candidate_learning_window(frame, PROFILE).scheduled_at.min() == pd.Timestamp("2022-01-01", tz="UTC")
    assert training._candidate_learning_window(frame, "top-7.2.1").scheduled_at.min() == pd.Timestamp("2024-01-01", tz="UTC")


def test_split_uses_all_older_days_and_never_touches_the_holdout():
    frame = training._candidate_learning_window(_frame(), PROFILE)
    as_of = pd.Timestamp("2026-12-01T10:00:00Z")
    train, cal, test, reason = training._candidate_time_partitions(frame, PROFILE, _Champion(), as_of=as_of)
    assert reason is None
    # The same eligible holdout as 7.2.1: only days unseen by the champion.
    _, _, reference, _ = training._candidate_time_partitions(frame, "top-7.2.1", _Champion(), as_of=as_of)
    assert list(test.match_id) == list(reference.match_id)
    assert test.scheduled_at.min() == pd.Timestamp("2026-10-27", tz="UTC")
    assert cal.scheduled_at.max() == pd.Timestamp("2026-10-26", tz="UTC")
    assert cal.scheduled_at.dt.normalize().nunique() == CALIBRATION_723_DAYS
    assert train.scheduled_at.max() == cal.scheduled_at.min() - pd.Timedelta(days=1)
    ids = [set(part.match_id) for part in (train, cal, test)]
    assert not ids[0] & ids[1] and not ids[1] & ids[2] and not ids[0] & ids[2]
    before_holdout = frame[frame.scheduled_at < test.scheduled_at.min()]
    assert len(train) + len(cal) == len(before_holdout)


def test_too_little_history_is_refused():
    with pytest.raises(ValueError, match="too small"):
        training._split_recent_calibration(_frame("2026-01-01", "2026-03-20"), CALIBRATION_723_DAYS)


def test_only_723_changes_the_trees():
    default = TennisEnsemble().boost.get_params()
    assert training._new_production_ensemble().boost.get_params() == default
    tuned = training._new_production_ensemble(boost_params=BOOST_723_PARAMS).boost.get_params()
    assert {k: v for k, v in tuned.items() if default[k] != v} == BOOST_723_PARAMS
    source = (ROOT / "api/tbt/services/training.py").read_text(encoding="utf-8")
    assert 'BOOST_723_PARAMS if training_profile == "boost-7.2.3" else None' in source


def test_profile_is_known_everywhere_and_never_promotes_itself():
    assert VERSION_PREFIXES[PROFILE] == "v7.2.3-"
    assert PROFILE in RESEARCH_PROFILES and "standard" not in RESEARCH_PROFILES
    assert TRAINING_PROFILES == RESEARCH_PROFILES | {"standard"}
    read = lambda name: (ROOT / name).read_text(encoding="utf-8")
    # A research profile always fails the automatic promotion gate.
    assert ('if args.training_profile in RESEARCH_PROFILES:\n            eligible = False'
            in read("scripts/pipeline.py"))
    workflow = read(".github/workflows/protected-frozen-cdb-candidate.yml")
    for profile in TRAINING_PROFILES:
        assert profile in workflow and profile in read("web/app.js")
        assert f'"{profile}"' in read("scripts/train_candidate.py")
    assert "default: top-7.2.1" in workflow
    assert "--promote" not in workflow.replace("No --promote", "")


def test_only_window_matches_get_lookups_and_values_are_unchanged(monkeypatch):
    """Dropping older rows before the rank lookups must not change any value."""
    from tbt.schemas import MatchRecord
    days = pd.date_range("2021-12-20", periods=60, tz="UTC").repeat(60)
    matches = [MatchRecord(
        match_id=f"m{i}", tour="atp" if i % 2 else "wta", scheduled_at=day.to_pydatetime(),
        player1_id=str(i % 41 + 1), player2_id=str((i + 7) % 41 + 1),
        player1_name=f"P{i % 41 + 1}", player2_name=f"P{(i + 7) % 41 + 1}",
        winner_id=str((i % 41 if i % 3 else (i + 7) % 41) + 1), surface="hard")
        for i, day in enumerate(days)]
    original, looked_up, seen = training._augment_feature_columns, [], {}

    def spy(frame, rows, provider, names, fields, *, extractor, inplace=False):
        looked_up.append((len(frame), len(list(rows))))
        return original(frame, rows, object(), names, fields, inplace=inplace,
                        extractor=lambda _, m: {n: len(m.match_id) + m.scheduled_at.day for n in names})

    def stop(frame, *args, **kwargs):
        seen["frame"] = frame
        raise RuntimeError("stop before fit")
    monkeypatch.setattr(training, "_augment_feature_columns", spy)
    monkeypatch.setattr(training, "_candidate_time_partitions", stop)

    def run():
        with pytest.raises(RuntimeError, match="stop before fit"):
            training.train_from_matches(list(matches), training_profile=PROFILE)
        return seen.pop("frame")
    fast = run()
    in_window = sum(m.scheduled_at.year >= 2022 for m in matches)
    assert looked_up and all(pair == (in_window, in_window) for pair in looked_up)
    # The previous order: look everything up, cut the window at the very end.
    cut = training._candidate_learning_window
    monkeypatch.setattr(training, "_candidate_learning_window", lambda frame, profile: frame)
    slow = cut(run(), PROFILE)
    pd.testing.assert_frame_equal(fast, slow, check_exact=True)
