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


def test_first_price_of_an_offered_match_is_a_notice_like_a_new_pick():
    table, later = Table(), NOW + timedelta(hours=1)
    morning = (NOW - timedelta(hours=5)).isoformat()    # 08:00 Bratislava

    def lock(name, *prices, **extra):
        return {**row(name, hours=4), "observed": morning, "rank": 1,
                "books": [dict(book="Niké SK", price=p) for p in prices], **extra}

    def news(now, *rows, items=()):
        board = tt_push.with_priced(table, dict(day="2026-12-22", items=list(items), winners={"2026-12-22": list(rows)}), now)
        return board["items"]

    assert news(NOW, lock("Bez"), lock("S kurzom", 1.4)) == []    # the base offer, also right after a deployment
    assert news(later, lock("Bez"), lock("S kurzom", 1.4, 1.5)) == []
    first = news(later, lock("Bez", 1.45), lock("S kurzom", 1.4))
    assert [(r["players"][0], r["card"], r["observed"]) for r in first] == [("Bez", "winner", later.isoformat())]
    assert news(later + timedelta(hours=1), lock("Bez", 1.45))[0]["observed"] == later.isoformat()
    assert news(later, lock("Bez", 1.45, score=[3, 0])) == []
    sent, _ = run(table, first, [device()])
    assert [(b["title"], b["body"]) for _, b, _ in sent] == [("TT · doplnený kurz", "17:00 · Bez – Súper")]
    assert "1.45" not in str(sent) and run(table, first, [device()])[0] == []

    shown = lock("Zobrazený", 1.4, observed=(NOW - timedelta(minutes=30)).isoformat())    # before the first run
    fresh = lock("Nový", 1.4, observed=later.isoformat())
    for _ in range(2):    # a repeated board continues with unsent notices
        added = news(later, lock("Ráno", 1.3), shown, fresh)
        assert [(r["players"][0], r.get("priced")) for r in added] == [("Nový", None)]
    first_run = tt_push.with_priced(Table(), dict(day="2026-12-22", winners={"2026-12-22": [lock("Ráno", 1.3), shown]}), NOW)
    assert first_run["items"] == []
    # The same match in TOP and LOCKS is one notice.
    assert len(run(Table(), news(later, lock("Ráno", 1.3), fresh, items=[row("Nový", hours=4, added=True)]), [device()])[0]) == 1


def test_price_notice_follows_the_locks_access():
    from tbt.services.tt_board import sees
    ui = {"dashboard": {"tt_hub": {"tabs": {"daily": {"plans": {"pro": "all"}}, "winner": {"plans": {"pro": "locked"}}}}}}
    assert sees(ui, "pro", {"rank": 1}) and not sees(ui, "pro", {"rank": 1, "card": "winner"})


def test_a_czech_price_waits_for_the_slovak_one():
    table, morning = Table(), (NOW - timedelta(hours=5)).isoformat()
    base = {**row("Ráno", hours=4), "observed": morning, "rank": 1, "books": []}
    late = {**row("Nový", hours=4), "observed": (NOW + timedelta(minutes=5)).isoformat(), "rank": 2}

    def names(minutes, *books):
        rows = [{**r, "books": [dict(book=b, price=1.7) for b in books]} for r in (base, late)]
        board = tt_push.with_priced(table, dict(day="2026-12-22", winners={"2026-12-22": rows}), NOW + timedelta(minutes=minutes))
        return [r["players"][0] for r in board["items"]]

    tt_push.with_priced(table, dict(day="2026-12-22", winners={"2026-12-22": [base]}), NOW)
    assert names(10, "Tipsport") == []
    assert names(20, "Tipsport", "Niké SK") == ["Ráno", "Nový"]


def test_setka_offer_results_and_added_notice():
    from tbt.services import tt_board
    pick = row("A", league="Setka Cup", added=True, rank=1, probability=.8, price=1.6, book="Fortuna SK")
    board = dict(day=str(tt_board.betting_day(NOW)), items=[pick], generated=NOW.isoformat())
    tt_board.validate_day(board, NOW)
    sent, _ = run(Table(), [pick], [device()])
    assert len(sent) == 1
    pick["score"] = [3, 1]
    tt_board.validate_day(board, NOW)
    assert tt_board.results_view(board, NOW, 24, open_rows=False)["items"] == [pick]
    assert not tt_push.due(board, NOW)


def test_setka_is_separate_from_same_time_and_display_names():
    table = Table()
    previous = row("A", added=True, league="TT Cup")
    new = dict(previous, league="Setka Cup")
    sent, _ = run(table, [previous, new], [device()])
    assert len(sent) == 2
    assert len({body["tag"] for _, body, _ in sent}) == 2
    assert not run(table, [previous, new], [device()])[0]
