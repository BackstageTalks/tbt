"""Only local bare Git remotes and simulated providers. No production credentials."""
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tennis_actions import Journal, LOCAL, nightly_plan, tda_grants
from tennis_nightly import run
from tennis_persistent_worker import execute


def git(*args):
    subprocess.run(["git", *args], check=True, capture_output=True)


def clone():
    global serial
    serial += 1
    dest = base / str(serial)
    git("clone", "-q", "--branch", "tennis-state-v1", remote, dest)
    return Journal(dest)


def rejected(fn):
    try:
        fn()
    except (RuntimeError, ValueError, subprocess.CalledProcessError):
        return
    raise AssertionError("fail-closed gate accepted invalid state")


with TemporaryDirectory() as tmp, patch.dict(os.environ, GITHUB_RUN_ID="fixture"), \
        patch("socket.socket.connect", side_effect=AssertionError) as net:
    base = Path(tmp)
    serial = 0
    remote = base / "remote"
    origin = base / "origin"
    git("init", "--bare", remote)
    git("init", "-b", "tennis-state-v1", origin)
    root = origin / "tennis"
    root.mkdir()
    now = datetime(2026,12,18,2,30,tzinfo=LOCAL)
    grant = dict(reset="2027-01-01T00:00:00Z", allocated=2, daily_cap=1, authorized=True)
    spec = dict(version=1, abstract={"ASH":dict(grant,queries=[dict(player="fixture")])},
                raptor={"RAPIDAPI_KEY":dict(grant, yesterday=True, allocated=0)}, tda={"TDA":grant})
    (root/"plan.json").write_text(json.dumps(spec))
    (root/"tda-days.json").write_bytes(b"{}")
    (root/"integrity.json").write_text(json.dumps({"tda-days.json":hashlib.sha256(b"{}").hexdigest()}))
    git("-C",origin,"add","tennis")
    git("-C",origin,"-c","user.name=test","-c","user.email=t@example.org","commit","-qm","init")
    git("-C",origin,"push",remote,"HEAD:refs/heads/tennis-state-v1")
    a,b = clone(),clone()
    calls = []

    def fetch(route,path,params):
        other = clone()
        db = sqlite3.connect(other.root/"quota.db")
        assert db.execute("select sum(n) from attempts").fetchone()[0] == len(calls)+1
        db.close()
        calls.append(params.get("offset",0))
        if len(calls)==2:
            raise TimeoutError
        return dict(matches=[dict(match_id="fixture")],next_offset=500)

    def worker(root,provider,items,clock,checkpoint):
        return execute(root,items,fetch,clock,scoped=True,checkpoint=checkpoint)

    def dispatch(journal):
        return run(journal.root,nightly_plan(journal.plan,now),worker,lambda:now,checkpoint=journal.save)

    assert dispatch(a)["abstract"]["calls"] == 1
    rejected(lambda:dispatch(b))
    assert dispatch(clone())["dispatch"]["reason"] == "already_claimed"
    now = now.replace(day=19)
    assert dispatch(clone())["abstract"]["status"]=="failed"
    now = now.replace(day=20)
    assert dispatch(clone())["abstract"]["status"]=="quota"
    assert calls == [0,500]
    c = clone()
    assert tda_grants(c,now,["TDA"])[0] == {"TDA":1}
    rejected(lambda:tda_grants(c,now.replace(year=2027),["TDA"]))
    (c.root/"quota.db").unlink()
    rejected(lambda: Journal(c.path))
    net.assert_not_called()
    print("Private origin: reservation readback, stale push, restart, timeout, cycle cap, expiry OK")

from tennis_actions import apply_balances
accounts = {"abstract": {"ASH":dict(grant), "ASH_B":dict(grant), "ASH_BT":dict(grant)}}
apply_balances(accounts, {"ash":{"blocked":True}, "ashB":{"left":0,"observed":int(now.timestamp()),
    "reset":int(datetime.fromisoformat(grant["reset"]).timestamp())}}, now, ("abstract",))
assert accounts["abstract"]["ASH_B"]["daily_cap"] == 0
assert not accounts["abstract"]["ASH"]["authorized"]
assert not accounts["abstract"]["ASH_BT"]["authorized"]
