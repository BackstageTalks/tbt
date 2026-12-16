import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess
import sys

import pytest

import offline_offer_core as tool
from test_server_entitlements import board_row, feed
from tbt.services.entitlements import filter_feed_for_access, build_daily_access_state


@pytest.fixture
def bundle(tmp_path):
    payload = feed()
    payload["upcoming"].append(board_row(900))
    for key, markets in (("ace_picks", ["aces", "double_faults", "most_aces"]),
                         ("sg_picks", ["sets", "games"])):
        for i, row in enumerate(payload[key]):
            row.update(event_id="shared", market=markets[i % len(markets)],
                       selection_id=f"{key}-{i}", issued_at="2026-12-16T09:00:00Z")
            row["betting"]["odds"] = 1.75 + i / 10
    payload["results"] = [{"historical_fixture": "x" * 65536}]
    source = tmp_path / "synthetic.json"
    source.write_bytes(tool.encode(payload))
    directory = tmp_path / "bundle"
    pin = tool.build(source, directory)
    return payload, source, directory, pin


@pytest.mark.parametrize("status,plan", [
    ("expired", "expired"), ("trial", "rookie"), ("active", "rookie"),
    ("active", "pro"), ("active", "elite"), ("active", "legend"),
    ("active", "goat"), ("active", "admin")])
def test_same_input_visible_cards_and_permissions(bundle, status, plan):
    payload, _, directory, pin = bundle
    access = {"status": status, "plan": plan, "is_admin": plan == "admin"}
    access["_daily_allocations"] = build_daily_access_state(
        access, payload, now=datetime(2026, 12, 16, 10, tzinfo=timezone.utc))[0]["sections"]
    expected, permissions = filter_feed_for_access(payload, access)
    actual, policy = tool.read_offer(directory, pin, access)
    assert actual == {k: expected[k] for k in tool.CARD_FIELDS}
    assert policy == permissions
    if plan != "expired":
        assert actual["prime_picks"]
    if plan == "elite":
        assert len({r["selection_id"] for r in actual["ace_picks"]}) == 8


def test_access_rechecked(bundle):
    _, _, directory, pin = bundle
    for access in ({}, {"status": "suspended", "plan": "elite"}):
        with pytest.raises(PermissionError):
            tool.read_offer(directory, pin, access)
    counts = [len(tool.read_offer(directory, pin, {"status": "active", "plan": p})
                  [0]["prime_picks"]) for p in ("elite", "rookie")]
    assert counts == [8, 1]


def test_cli_and_open_inventory(bundle, tmp_path):
    _, source, directory, pin = bundle
    cli = [sys.executable, str(Path(tool.__file__))]
    again = tmp_path / "second"
    assert subprocess.check_output([*cli, "build", source, again], text=True).strip() == pin
    assert (directory / tool.CORE).read_bytes() == (again / tool.CORE).read_bytes()
    print("fixture/core/manifest bytes:", source.stat().st_size,
          (directory / tool.CORE).stat().st_size, (directory / tool.MANIFEST).stat().st_size)
    access = tmp_path / "context.json"
    access.write_text('{"status":"active","plan":"elite"}')
    assert json.loads(subprocess.check_output([*cli, "read", again, pin, access]))["ace_picks"] == 8
    # Audit all Python file opens (including builtins and sqlite connections)
    # in an isolated interpreter, after imports and through the full reader.
    check = """
import sys
from offline_offer_core import read_offer
events = []
def audit(event, args):
    if event in ('open', 'sqlite3.connect'):
        events.append((event, args[0]))
sys.addaudithook(audit)
read_offer(sys.argv[1], sys.argv[2], {'status':'active','plan':'elite'})
assert [p for _, p in events if not isinstance(p, int)] == [
    sys.argv[1], 'manifest.json', 'offer-core.json'], events
"""
    subprocess.run([sys.executable, "-c", check, directory, pin], check=True)


@pytest.mark.parametrize("change", [
    {"schema": "v2"}, {"generation": ""}, {"file": "../offer-core.json"},
    {"file": "/tmp/archive"}, {"sha256": "0"*64}, {"bytes": 1}, {"bytes": True},
])
def test_reject_even_when_manifest_pin_matches(bundle, change):
    _, _, directory, _ = bundle
    path = directory / tool.MANIFEST
    raw = tool.encode(json.loads(path.read_bytes()) | change)
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        tool.read_offer(directory, tool.digest(raw), {"status": "active", "plan": "elite"})


def test_unapproved_missing_and_symlink(bundle):
    _, source, directory, pin = bundle
    access = {"status": "trial"}
    with pytest.raises(ValueError, match="unapproved"):
        tool.read_offer(directory, "0"*64, access)
    core = directory / tool.CORE
    core.unlink()
    with pytest.raises(FileNotFoundError):
        tool.read_offer(directory, pin, access)
    core.symlink_to(source)
    with pytest.raises(OSError):
        tool.read_offer(directory, pin, access)


def test_runtime_tab_override(bundle):
    payload, _, directory, pin = bundle
    access = {"status": "active", "plan": "elite"}
    cfg = {"dashboard": {"daily_hub": {"tabs": {
        "prime": {"enabled": True, "plans": {"elite": {
            "visible_rows": 2, "blur_remaining": True, "tab_enabled": True, "see_all": False
        }}}
    }}}}
    expected, permissions = filter_feed_for_access(payload, access, cfg)
    actual, received = tool.read_offer(directory, pin, access, cfg)
    assert actual["prime_picks"] == expected["prime_picks"]
    assert len(actual["prime_picks"]) == 2
    assert received == permissions


@pytest.mark.parametrize("plan,random_pro", [("rookie", False), ("pro", False), ("pro", True)])
def test_independent_daily_allocations(tmp_path, plan, random_pro):
    from test_server_entitlements import _stable_random_cfg
    from tbt.services.entitlements import _row_access_key

    now = datetime(2026, 12, 16, 10, tzinfo=timezone.utc)
    account = {"status": "active", "plan": plan, "id": "synthetic-member"}
    cfg = _stable_random_cfg("pro", 3) if random_pro else None

    def allocate(payload, prior):
        return build_daily_access_state(
            account, payload, cfg, now=now, existing_day=prior.get("day", ""),
            existing_allocations=prior.get("sections"),
        )[0]

    full_state, core_state = {}, {}
    for count in (1, 8):
        full = feed(count)
        full["results"] = [{"synthetic_history": True}]
        source = tmp_path / "source.json"
        source.write_bytes(tool.encode(full))
        directory = tmp_path / str(count)
        pin = tool.build(source, directory)
        core = json.loads((directory / tool.CORE).read_bytes())
        assert "results" not in core
        prior_keys = core_state.get("sections", {}).get("prime", [])
        full_state = allocate(full, full_state)
        core_state = allocate(core, core_state)
        assert core_state == full_state
        actual, _ = tool.read_offer(directory, pin, account | {
            "_daily_allocations": core_state["sections"]}, cfg)
        expected, _ = filter_feed_for_access(full, account | {
            "_daily_allocations": full_state["sections"]}, cfg)
        assert actual == {key: expected[key] for key in tool.CARD_FIELDS}
        if plan == "rookie" or random_pro:
            keys = core_state["sections"]["prime"]
            assert keys[:len(prior_keys)] == prior_keys
            assert len(keys) == (min(count, 3) if random_pro else 1)
            assert set(keys) == {_row_access_key(row) for row in actual["prime_picks"]}
            # An independently allocated disjoint pool must award different IDs.
            alternative = dict(core, prime_picks=[dict(r, event_id="alt-" + r["event_id"])
                                                  for r in core["prime_picks"]])
            assert set(allocate(alternative, {})["sections"]["prime"]).isdisjoint(keys)
