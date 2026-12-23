import gzip
import io
import json
import tarfile

import pytest

import private_daily_odds as store
from import_cdb_bulk_odds import build, load_bulk


def _day(folder, name, event):
    folder.mkdir(exist_ok=True)
    market = {"marketId": 1, "isLive": False, "choices": [
        {"name": "1", "fractionalValue": "1/2"}, {"name": "2", "fractionalValue": "6/4"}]}
    with gzip.open(folder / f"{name}.json.gz", "wt") as file:
        json.dump({"odds": {event: market}}, file)


def test_days_round_trip_into_the_importer(tmp_path):
    source = tmp_path / "source"
    _day(source, "2023-01-02", "5")
    _day(source, "2023-01-01", "4")
    (source / "_report.json").write_text("{}")
    assert store.pack(source, tmp_path / "days.tar") == ("2023-01-01", "2023-01-02")
    assert store.unpack(tmp_path / "days.tar", tmp_path / "out" / "daily") == 2
    assert set(load_bulk(tmp_path / "out")) == {"4", "5"}


@pytest.mark.parametrize("name", ["../2023-01-01.json.gz", "x/2023-01-01.json.gz", "notes.txt"])
def test_unexpected_members_are_refused(tmp_path, name):
    with tarfile.open(tmp_path / "bad.tar", "w") as archive:
        info = tarfile.TarInfo(name)
        info.size = 1
        archive.addfile(info, io.BytesIO(b"x"))
    with pytest.raises(SystemExit):
        store.unpack(tmp_path / "bad.tar", tmp_path / "out")


def test_public_repository_and_empty_collection_are_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "gh", lambda *_args: '{"visibility": "PUBLIC"}')
    with pytest.raises(SystemExit):
        store.save(tmp_path, "1-1")
    with pytest.raises(SystemExit):
        store.pack(tmp_path, tmp_path / "days.tar")


def test_each_run_gets_its_own_release_and_load_reads_them_all(tmp_path, monkeypatch, capsys):
    releases = {}

    def gh(*args):
        if args[:2] == ("repo", "view"):
            return '{"visibility": "PRIVATE"}'
        if args[0] == "api":
            return json.dumps([[{"ref": f"refs/tags/{tag}"} for tag in releases]])
        if args[1] == "create":
            assert args[2] not in releases
            path = store.Path(args[3])
            releases[args[2]] = (path.name, path.read_bytes())
        if args[1] == "download":
            name, data = releases[args[2]]
            folder = store.Path(args[args.index("-D") + 1])
            folder.mkdir(exist_ok=True)
            (folder / name).write_bytes(data)
        return ""

    monkeypatch.setattr(store, "gh", gh)
    for run, day in (("11-1", "2023-01-01"), ("11-2", "2023-01-02")):
        _day(tmp_path / run, day, run)
        store.save(tmp_path / run, run)
    assert set(releases) == {"tennisapi-daily-odds-v1-11-1", "tennisapi-daily-odds-v1-11-2"}
    store.load(tmp_path / "out" / "daily")
    assert json.loads(capsys.readouterr().out.splitlines()[-1]) == {"archives": 2, "days": 2}
    assert set(load_bulk(tmp_path / "out")) == {"11-1", "11-2"}


@pytest.mark.parametrize("folder, policy", [("daily", "research_only_quote_time_unknown"),
                                            ("pinned", "opening_only_candidate; closing_validation_only")])
def test_prices_without_a_quote_time_stay_research_only(tmp_path, folder, policy):
    side = {"fractionalValue": "1/1", "initialFractionalValue": "1/1"}
    _day(tmp_path / folder, "2023-01-01", "5")
    odds = load_bulk(tmp_path)["5"]
    context = json.dumps({"_tbt_event_identity": {"event_id": "5", "home": "1", "away": "2"}})
    changed, why = build(context, "1", "1", {"5": (side, side, *odds[2:])})
    value = changed[1]["_tbt_market_history"]
    assert why == "staged" and value["model_feature_policy"] == policy
    assert (value["price_kind"] == "historical_open_close") == (folder == "pinned")
