import gzip
import io
import json
import tarfile

import pytest

import private_daily_odds as store
from import_cdb_bulk_odds import load_bulk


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
        store.save(tmp_path, "1")
    with pytest.raises(SystemExit):
        store.pack(tmp_path, tmp_path / "days.tar")
