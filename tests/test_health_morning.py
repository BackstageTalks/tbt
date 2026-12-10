import json
import pytest
from scripts import health_morning as health


@pytest.mark.parametrize("errors,opened,expected", [
    (set(), [], []),
    ({"Komparátor"}, [], ["create"]),
    ({"Admin prepínače"}, [{"number": 123, "title": health.TITLE}], ["comment"]),
])
def test_one_alarm(errors, opened, expected, tmp_path, monkeypatch):
    commands = []
    def gh(*args):
        if args[:2] == ("label", "list"):
            return "[]"
        if args[:2] == ("issue", "list"):
            return json.dumps(opened)
        if args[0] == "issue":
            commands.append(args[1])
    monkeypatch.setattr(health, "collect", lambda now: errors)
    monkeypatch.setattr(health, "gh", gh)
    for key in ("RUNNER_TEMP", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.setenv(key, str(tmp_path))
    health.main()
    assert commands == expected


@pytest.mark.parametrize("marker", ["Admin offer flags unavailable", "Admin offer flags stale",
                                    "COMPARATOR_DEGRADED", "no_verified_comparator"])
def test_old_and_new_warnings(marker):
    messages = "pipeline\tstep\t2026-12-10T03:00:00Z ##[warning]" + marker
    expected = "Admin prepínače" if marker.startswith("Admin") else "Komparátor"
    assert expected in health.morning_findings(messages, [], "2026-12-10")


@pytest.mark.parametrize("diag,expected", [
    ({"fallback_candidates": 5}, False),
    ({"inference_errors": {"ComparatorIndexError:comparator index / directory mismatch": 1}}, True),
    ({"budget_stop_reason": "index_unavailable"}, True),
    ({"inference_errors": {"ComparatorIndexError:player_not_found": 1}}, False),
])
def test_match_status_comparator_compatibility(diag, expected):
    assert health.comparator_unavailable(diag) is expected
