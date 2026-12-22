import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock, patch

import pytest
import function_app as app
from tbt.providers import shared_budget
from tbt.providers.quota_sample import efficiency
from tbt.services import admin_quotas as q
from tbt.services.admin_storage import _VersionedStorageEntity

NOW = datetime(2026, 12, 13, 22, 9, tzinfo=timezone.utc)
DAILY = dict(q.EMPTY, kind="daily", zone="UTC", time="22:09")


def test_clock():
    for ago in (1, 3600, 22*3600):
        assert q.window(DAILY, NOW-timedelta(seconds=ago))["end"] == NOW.isoformat()
    assert q.window(DAILY, NOW)["start"] == NOW.isoformat()
    assert q.window(dict(q.EMPTY, kind="rolling"), NOW) is None
    local = dict(DAILY, zone="Europe/Bratislava", time="02:30")
    for month, day, hour in ((3, 29, 1), (10, 25, 0)):
        midnight = datetime(2026, month, day, tzinfo=timezone.utc)
        assert q.window(local, midnight)["end"] == (midnight+timedelta(hours=hour, minutes=30)).isoformat()
    monthly = dict(DAILY, kind="monthly", day=31)
    assert q.window(monthly, NOW.replace(month=2))["end"].startswith("2026-02-28")
    assert q.window(monthly, NOW.replace(month=3))["end"].startswith("2026-03-31")


@pytest.mark.parametrize("change", [dict(time="24:00"), dict(day=1), dict(extra=0),
                                    dict(zone="../UTC"), dict(zone="Bad/Zone"), dict(kind="monthly", day=True)])
def test_invalid(change):
    with pytest.raises(ValueError):
        q.validate(dict(DAILY, **change))


@pytest.fixture
def table(monkeypatch):
    t = Mock()
    rows = {}
    def get(partition_key, row_key):
        if row_key not in rows:
            raise KeyError
        return rows[row_key]

    def write(entity, **kwargs):
        key = entity["RowKey"]
        if key in rows:
            assert kwargs["etag"] == rows[key].metadata["etag"]
        rows[key] = _VersionedStorageEntity(entity, object())

    t.get_entity.side_effect = get
    t.update_entity.side_effect = t.create_entity.side_effect = write
    t.query_entities.side_effect = lambda _: list(rows.values())
    monkeypatch.setattr(q, "_table", lambda _: t)
    monkeypatch.setattr(q, "_storage_not_found", lambda exc: isinstance(exc, KeyError))
    budget = shared_budget._summary([], shared_budget._now_slot(NOW))
    monkeypatch.setattr(q, "status", Mock(return_value=dict(budget, itf_spent=30)))
    return t


def test_private_save(table):
    body = dict(version="", config=dict(DAILY, time="15:00"))
    with patch.object(shared_budget, "reserve", side_effect=AssertionError):
        saved = q.configure("pro", body, "private-user", NOW)
        q.status.assert_not_called()
        with pytest.raises(q.Conflict):
            q.configure("pro", body, "second", NOW)
        report = q.report(NOW)
        pro = report["pools"][0]
        assert pro["config"] == body["config"]
        assert pro["guard"]["global_limit"] == 14500 and pro["guard"]["reserved_provider_headroom"] == 500
        assert pro["guard"]["itf_daily_limit"] == 9000 and pro["plan"] == 15000
        assert "22:09" in pro["guard"]["next_reset_utc"]
        assert "private-user" not in json.dumps(report)
        q.configure("pro", dict(body, version=saved["version"]), "second", NOW)
        assert "private-user" in table.update_entity.call_args.args[0]["history"]


def test_snapshots(table):
    def sample(limit, left, age=0, status=200):
        return dict(at=int(NOW.timestamp())-age, left=left, limit=limit, status=status)
    samples = dict(pro=sample(15000, 13, 1), propB=sample(1000, 300),
                   propM=sample(1000, 124, 3601), propK=sample(900, 0),
                   propD=sample(None, None, status=429))
    q.accept(samples, NOW)
    q.accept(samples, NOW)
    q.accept(dict(propB=sample(1000, 700, 100)), NOW)
    pools = {p["id"]:p for p in q.report(NOW)["pools"]}
    assert pools["propB"]["used"] == 700
    assert pools["propM"]["used"] == 876 and pools["propM"]["state"] == "Zastarané"
    assert pools["propK"]["used"] is None
    assert pools["propD"]["state"].startswith("HTTP 429")
    assert pools["pro"]["state"].startswith("Pred obnovou")
    assert pools["matchstat"]["used"] is None
    table.update_entity.assert_not_called()
    assert table.create_entity.call_count == len(samples)


@pytest.mark.parametrize("method", ["GET", "PUT", "POST"])
@pytest.mark.parametrize("user,code", [(None,401), ({"email_verified":False},403)])
def test_non_admin(method, user, code):
    with patch.object(app, "_verified_user", return_value=user), patch.object(q, "_table") as storage:
        result = (app.admin_quota_report if method == "GET" else app.admin_api_quotas)(Mock(method=method))
        assert result.status_code == code
        assert result.headers["Cache-Control"] == "private, no-store"
        storage.assert_not_called()


def test_job_quality():
    row = dict(id="1", provider="pro", outcome="data", cache_hit=False)
    assert efficiency([row, row, dict(row,id="2",cache_hit=True),
                       dict(row,id="3",outcome="http")], "pro") == [2,1]


def test_runner_snapshot_and_reporting(tmp_path, monkeypatch, table):
    from tbt.providers import quota_sample as runner
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("BLINQ_QUOTA_SAMPLE", "1")
    monkeypatch.delenv("BLINQ_API_USAGE_SPOOL", raising=False)
    monkeypatch.setenv("QUOTA_TOKEN", "test-token")
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    resp = Mock(status_code=200, extensions={"network_stream":True}, headers={
        "X-Daily-Remaining":"100", "X-Daily-Limit":"1000", "X-API-Key":"test-secret",
        "X-Daily-Reset":str(int(NOW.timestamp())+60), "x-ratelimit-requests-remaining":"14000"})
    with patch("httpx.post") as post:
        runner.observe("propM", resp)
        runner.observe("tennisapi1.p.rapidapi.com", resp)
        post.assert_not_called()
        runner.publish()
        data = post.call_args.kwargs["json"]
        assert set(data) == {"propM","pro"}
        assert "test-secret" not in json.dumps(data)
        q.accept(data, NOW)
        for minutes in (0, 1):
            pools = {p["id"]:p for p in q.report(NOW+timedelta(minutes=minutes))["pools"]}
            assert pools["pro"]["used"] == 1000
            assert pools["propM"]["state"].startswith("Pred obnovou" if minutes else "Posledné")
        assert post.call_count == 1


def test_read_only_and_invalid_pool(table):
    with patch.object(app, "_admin_user", return_value=({"id":"admin"},None)):
        req = Mock(method="GET")
        assert app.admin_quota_report(req).status_code == 200
        req.method = "POST"
        req.get_body.return_value = b"{}"
        req.route_params = {"pool":"pro"}
        req.get_json.return_value = dict(config=DAILY, version="")
        assert app.admin_api_quotas(req).status_code == 200
        req.method = "PUT"
        req.route_params = {"pool":"other"}
        assert app.admin_api_quotas(req).status_code == 400
        table.create_entity.assert_not_called()
        table.update_entity.assert_not_called()



def test_verified_cdb_gain(table, monkeypatch):
    from tbt.providers import quota_sample as runner
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    totals = dict(verified_attempts=4, attempts=4, incomplete_runs=1,
                  endpoints={"private-path":{"200_data":3, "transport":1}}, fields={"aces":6})
    assert runner.verified_gain({"totals":totals}) is None
    totals["incomplete_runs"] = 0
    q.accept({"gain":runner.verified_gain({"totals":totals})}, NOW)
    result = q.report(NOW)["pools"][0]["efficiency"]
    assert "1.500" in result and "neprázdne odpovede 3" in result and "private-path" not in result


def test_tennis_cards(table):
    def cards(at):
        return {p["id"]: p for p in q.report(at)["pools"]}

    initial = cards(NOW)
    for pool in ("ash",):
        assert initial[pool]["plan"] == 1000 and initial[pool]["used"] is None
        assert initial[pool]["left"] is None
        policy = initial[pool]["policy"]
        assert "kreditov" in policy
        assert "50 denne na kľúč" in policy and "350 denne na poskytovateľa" in policy
        assert q.configure(pool, dict(config=dict(DAILY, kind="monthly", day=1),
                                     version=""), None, NOW)["period"]
    at = int(NOW.timestamp())
    samples = dict(ash=dict(at=at, status=200, limit=None, left=870),
                   ashB=dict(at=at, status=200, limit=1000, left=799, reset=at+172800))
    q.accept(samples, NOW)
    current = cards(NOW)
    assert current["ash"]["used"] == 130 and current["ashB"]["used"] == 201
    assert cards(NOW + timedelta(days=2))["ashB"]["used"] is None
    with pytest.raises(ValueError):
        q.check_sample(samples["ashB"], "prop")

def test_quality_closed_windows(table):
    close = datetime.fromtimestamp((int(NOW.timestamp()) // q.AUDIT_SECONDS + 1) * q.AUDIT_SECONDS, timezone.utc)
    def audit(at, pool):
        return next(p["audit"] for p in q.report(at)["pools"] if p["id"] == pool)

    for i in range(3):
        at = NOW + timedelta(seconds=i)
        sample = dict(at=int(at.timestamp()), status=200, limit=None, left=None)
        samples = dict(prop=sample, pro=dict(sample, quality=[10, 10]),
                       ash=dict(sample, quality=[4, 3]),
                       gain=dict(at=sample["at"], calls=4, nonempty=None, fields=0))
        q.accept(samples, at)
        q.accept(samples, at)
    assert audit(NOW, "pro")["grade"] is None
    pro = audit(close, "pro")
    assert (pro["grade"], pro["calls"], pro["nonempty"], pro["fields"]) == ("F", 12, None, 0)
    assert audit(close, "ash")["grade"] == "B"
    assert audit(close, "prop")["basis"] == "http"
    assert audit(close, "prop")["samples"] == 3
    assert audit(close, "ashBT")["grade"] is None
    assert audit(close + timedelta(hours=24), "pro")["grade"] is None


def test_quota_accounts(table, tmp_path, monkeypatch):
    from tbt.providers import quota_sample as runner
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("BLINQ_QUOTA_SAMPLE", "1")
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    samples = {}
    for slot in runner.MATCHSTAT:
        response = Mock(extensions={"network_stream": True}, status_code=200,
                        headers={"x-ratelimit-requests-limit": "50",
                                 "x-ratelimit-requests-remaining": str(40-len(samples))})
        runner.observe("tennis-api-atp-wta-itf.p.rapidapi.com", response, account=slot)
        raw = (tmp_path / f"quota-matchstat{slot}.json").read_text()
        assert set(json.loads(raw)) == {"at", "status", "limit", "left"}
        samples["matchstat" + slot] = json.loads(raw)
    samples["matchstat"] = dict(samples["matchstatMain"], left=0)
    samples["ashBT"] = dict(samples["matchstatMain"], limit=1000, left=800,
                               reset=int(NOW.timestamp())+172800)
    samples["ashK"] = dict(samples["ashBT"], left=793)
    q.accept(samples, NOW)
    pools = {p["id"]: p for p in q.report(NOW)["pools"]}
    assert pools["matchstat"]["used"] == 10
    assert pools["matchstatBT"]["used"] == 12
    assert pools["matchstatK"]["used"] == 14
    assert pools["matchstatL"]["used"] == 15
    assert pools["matchstatM"]["used"] == 16
    assert pools["ashBT"]["used"] == 200
    assert pools["ash"]["account"] == "ASH" and pools["ash"]["used"] is None
    assert pools["ashK"]["used"] == 207 and "kreditov" in pools["ashK"]["policy"]
    assert [p["account"] for p in pools.values() if p.get("provider") == "API.SH"] == [
        "ASH", "B", "BT", "D", "K", "L", "M"]
    assert pools["propK"]["provider"] == "PropLine"
    assert not [k for k in pools if k.startswith(("raptor", "tdb")) or k == "odds"]  # retired 22 Dec 2026

def test_tennis_account_publish(table, tmp_path, monkeypatch):
    from tbt.providers import quota_sample as runner
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("BLINQ_QUOTA_SAMPLE", "1")
    monkeypatch.delenv("BLINQ_API_USAGE_SPOOL", raising=False)
    monkeypatch.setenv("QUOTA_TOKEN", "offline")
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    expected = {}
    for prefix, pool in (("ASH", "ash"),):
        for slot in ("", "B", "BT", "D", "K", "L", "M"):
            name = prefix + ("_" + slot if slot else "")
            left = 90 - len(expected)
            runner.observe(name, Mock(status_code=200, headers={
                "x-ratelimit-requests-limit": "100", "x-ratelimit-requests-remaining": str(left)}))
            expected[pool + slot] = left
    with patch("httpx.post") as post:
        runner.publish()
    samples = post.call_args.kwargs["json"]
    assert {k: v["left"] for k, v in samples.items()} == expected
    q.accept(samples, NOW)
    with pytest.raises(ValueError):
        q.accept({"ASH_BT": samples["ashBT"], "ashBT": samples["ashBT"]}, NOW)


def test_matchstat_timeout_replaces_previous_zero_only_for_l(table, tmp_path, monkeypatch):
    from tbt.providers import quota_sample as runner
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("BLINQ_QUOTA_SAMPLE", "1")
    monkeypatch.setenv("RAPIDAPI_KEY_L", "fixture-L")
    monkeypatch.setattr(runner.time, "time", lambda: NOW.timestamp())
    old = dict(at=int(NOW.timestamp())-30, status=200, left=0, limit=50)
    q.accept({"matchstatL": old, "matchstatM": old}, NOW)
    runner.matchstat_timeout("fixture-L")
    failed = json.loads((tmp_path / "quota-matchstatL.json").read_text())
    q.accept({"matchstatL": failed}, NOW)
    pools = {p["id"]:p for p in q.report(NOW)["pools"]}
    assert pools["matchstatL"]["left"] is pools["matchstatL"]["used"] is None
    assert pools["matchstatL"]["state"].startswith("Timeout")
    assert pools["matchstatL"]["observed"] == (NOW-timedelta(seconds=30)).isoformat()
    assert pools["matchstatM"]["left"] == 0
    with pytest.raises(ValueError):
        q.accept({"matchstatL": dict(failed, left=0)}, NOW)


def test_daily_audit_replaces_the_grade_until_it_is_two_days_old(table):
    end = int(NOW.timestamp())
    blank = dict.fromkeys(q.AUDIT_FIELDS)
    pools = {"pro": dict(blank, calls=11534, nonempty=7482, fields=219674, ready=117),
             "matchstat": dict(blank, calls=50, shared_fields=33480)}
    sample = dict(at=end + 660, start=end - 86400, end=end, pools=pools)
    later = NOW + timedelta(minutes=11)
    q.accept({"audit": sample}, later)
    shown = {p["id"]: p["audit"] for p in q.report(later)["pools"]}
    assert (shown["pro"]["basis"], shown["pro"]["grade"], shown["pro"]["ready"]) == ("daily", "C", 117)
    assert shown["matchstat"]["shared_fields"] == 33480 and shown["matchstat"]["grade"] is None
    assert shown["ash"]["basis"] is None
    old = {p["id"]: p["audit"] for p in q.report(NOW + timedelta(days=2, minutes=1))["pools"]}
    assert old["pro"]["basis"] != "daily"
    for bad in (dict(sample, pools={"other": pools["pro"]}), dict(sample, end=end + 5000),
                dict(sample, pools={"pro": dict(pools["pro"], nonempty=20000)})):
        with pytest.raises(ValueError):
            q.accept({"audit": bad}, later)


def test_daily_audit_deduplicates_retry_and_rejects_late_older_window(table):
    end = int(NOW.timestamp()) - 3600
    counts = dict(dict.fromkeys(q.AUDIT_FIELDS), calls=15, nonempty=9)
    active = dict(at=end, start=end - 86400, end=end, pools={"pro": counts})
    older = dict(at=end + 1800, start=end - 2 * 86400, end=end - 86400,
                 pools={"pro": dict(counts, calls=99)})
    q.accept({"audit": active}, NOW)
    entry = q.read(table, "last-audit")
    q.accept({"audit": active}, NOW)
    q.accept({"audit": older}, NOW)
    assert q.read(table, "last-audit") == entry
    correction = dict(active, at=end + 1800, pools={"pro": dict(counts, calls=20)})
    q.accept({"audit": correction}, NOW)
    assert json.loads(q.read(table, "last-audit")["sample"]) == correction


def test_daily_audit_receipt_is_given_only_for_the_stored_content(table, monkeypatch):
    """Sender -> HTTP function -> storage: a different audit with the same end and time is not accepted."""
    import io
    import azure.functions as func
    import cdb_yield_report as sender
    end = int(datetime.now(timezone.utc).timestamp()) - 60
    counts = dict(dict.fromkeys(q.AUDIT_FIELDS), calls=15, nonempty=9)
    first = dict(at=end, start=end - 86400, end=end, pools={"pro": counts})

    class Opener:
        def open(self, request, timeout):
            result = app.internal_quota_samples(func.HttpRequest(
                method="POST", url=request.full_url, headers={}, body=request.data))
            assert result.status_code == 200
            return io.BytesIO(result.get_body())
    monkeypatch.setattr(app, "_live_worker_token_ok", lambda req: True)
    monkeypatch.setattr(sender, "build_opener", Opener)
    monkeypatch.setenv("BLINQ_BASE_URL", "https://example.test")
    monkeypatch.setenv("QUOTA_TOKEN", "t")
    sender.publish(first)
    sender.publish(first)  # an exact repeat is already stored
    for other in (dict(first, pools={"pro": dict(counts, calls=99)}),
                  dict(first, start=end - 2 * 86400, end=end - 86400)):
        with pytest.raises(RuntimeError, match="not stored"):
            sender.publish(other)
    assert json.loads(q.read(table, "last-audit")["sample"]) == first


def test_propline_client_reports_the_account_in_use(tmp_path, monkeypatch):
    """The production account had no reading since 15 Dec 2026: its client never reported."""
    import io
    from tbt.services import propline_live as live
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("BLINQ_QUOTA_SAMPLE", "1")
    monkeypatch.setenv("PROPL", "main-key")
    monkeypatch.setenv("PROPL_M", "m-key")

    class Answer(io.BytesIO):
        status, headers = 200, {"X-Daily-Limit": "1000", "X-Daily-Remaining": "640"}
    monkeypatch.setattr(live.urllib.request, "urlopen", lambda *a, **k: Answer(b"[]"))
    for key, pool in (("main-key", "prop"), ("m-key", "propM")):
        assert live.PropLineClient(key, max_calls=1).get("/x") == []
        sample = json.loads((tmp_path / f"quota-{pool}.json").read_text())
        assert (sample["limit"], sample["left"], sample["status"]) == (1000, 640, 200)
        q.check_sample(sample, pool)
    live.PropLineClient("unknown", max_calls=1).get("/x")
    assert len(list(tmp_path.iterdir())) == 2
    assert not {"allsports", "live", "predictions"} & q.POOLS.keys()
