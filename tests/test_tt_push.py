"""One notice per added TT match and device, never repeated, never for the first batch."""
from datetime import datetime, timedelta, timezone

from tbt.services import tt_push
from tbt.services.push_notifications import PUSH_CHANNELS

NOW = datetime(2026, 12, 22, 12, tzinfo=timezone.utc)


class Conflict(Exception):
    status_code = 409


class Table:
    def __init__(self):
        self.rows = {}

    def create_entity(self, row):
        key = row["PartitionKey"], row["RowKey"]
        if key in self.rows:
            raise Conflict()
        self.rows[key] = dict(row)

    def get_entity(self, *, partition_key, row_key):
        return dict(self.rows[partition_key, row_key])

    def update_entity(self, row, *, mode):
        self.rows[row["PartitionKey"], row["RowKey"]].update(row)


def row(name, hours=2, **extra):
    return dict(players=[name, "Súper"], side=0, start=(NOW + timedelta(hours=hours)).isoformat(),
                observed=NOW.isoformat(), score=None, **extra)


def device(char="a", minutes=60, partition="tt"):
    return {"PartitionKey": partition, "RowKey": char * 64,
            "updated_at": (NOW - timedelta(minutes=minutes)).isoformat()}


def run(table, rows, devices, recheck=lambda d: {"endpoint": d["RowKey"]}, fail=None):
    sent = []

    def send(token, body, ttl):
        if fail:
            raise fail
        sent.append((token["endpoint"][0], body, ttl))
    result = tt_push.drain(table, dict(day="2026-12-22", items=rows), now=NOW, recipients=lambda: devices,
                           recheck=recheck, send=send, clock=lambda: NOW)
    return sent, result


def test_each_added_match_once_per_device():
    table = Table()
    rows = [row("Ranný"), row("Nový A", added=True), row("Nový B", hours=1, added=True),
            row("Začatý", hours=-1, added=True), dict(row("Hotový", added=True), score=[3, 0])]
    devices = [device("a"), device("b"), device("c", minutes=-5), device("d", partition="offer")]
    sent, _ = run(table, rows, devices)
    assert [(d, b["body"]) for d, b, _ in sent] == [
        (d, text) for d in "ab" for text in ("14:00 · Nový B – Súper", "15:00 · Nový A – Súper")]
    assert all(b["url"] == "/#tt" and "tip" not in str(b).lower() for _, b, _ in sent)
    assert len({b["tag"] for _, b, _ in sent}) == 2
    assert run(table, rows, devices)[0] == []
    assert len(run(table, rows + [row("Nový C", added=True)], devices)[0]) == 2


def test_ambiguous_send_is_not_replayed_and_access_is_required():
    table = Table()
    rows = [row("Nový", added=True)]
    assert run(table, rows, [device()], recheck=lambda d: None) == ([], {"attempts": 0, "accepted": 0, "ambiguous": 0})
    assert not table.rows
    assert run(table, rows, [device()], fail=TimeoutError())[1]["ambiguous"] == 1
    assert run(table, rows, [device()])[0] == []


def test_yesterday_board_sends_nothing_and_channel_exists():
    assert tt_push.drain(Table(), dict(day="2026-12-21", items=[row("X", added=True)]), now=NOW,
                         recipients=lambda: [device()], recheck=None, send=None)["attempts"] == 0
    assert PUSH_CHANNELS["tt"] == tt_push.PARTITION
