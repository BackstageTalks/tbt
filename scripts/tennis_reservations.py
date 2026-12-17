"""One durable SQLite file on the persistent worker. Never use a disposable runner disk."""
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo
from tennis_purpose_plan import ROUTES, DAILY_TARGET, HARD_STOP, KEY_DAY, KEY_MONTH


class Ledger:
    def __init__(self, path, clock=lambda: datetime.now(ZoneInfo("Europe/Bratislava")), *, account_for=ROUTES.__getitem__):
        self.clock = clock
        self.account_for = account_for
        self.db = sqlite3.connect(path, timeout=15, isolation_level=None)
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("""CREATE TABLE IF NOT EXISTS attempts(
            provider TEXT, account TEXT, day TEXT, cycle INTEGER, n INTEGER NOT NULL,
            PRIMARY KEY(provider, account, day, cycle))""")

    def close(self):
        self.db.close()

    def reservation(self, snapshots, *, scoped=False):
        """Snapshot remaining excludes all reservations up to this point.
        Read ledger baseline BEFORE retrieving live provider balances.
        """
        baseline = self.db.execute("SELECT provider,account,cycle,SUM(n) FROM attempts GROUP BY 1,2,3").fetchall()
        before = {(p,a,c):n for p,a,c,n in baseline}
        balances = snapshots()
        def reserve(route, reset, day, cap):
            if route not in balances or type(cap) is not int or cap <= 0 or (
                    not scoped and cap not in (DAILY_TARGET, HARD_STOP)):
                return False
            remaining, _, expiry = balances[route]
            if expiry != reset or type(remaining) is not int or remaining <= 0:
                return False
            p, a, d, cycle = route[0], self.account_for(route), day.isoformat(), int(reset.timestamp())
            self.db.execute("BEGIN IMMEDIATE")
            try:
                now = self.clock()
                spent = self.db.execute("SELECT COALESCE(SUM(n),0) FROM attempts WHERE provider=? AND day=?", (p,d)).fetchone()[0]
                account_spent = self.db.execute("SELECT COALESCE(SUM(n),0) FROM attempts WHERE provider=? AND account=? AND day=?", (p,a,d)).fetchone()[0]
                used = self.db.execute("SELECT COALESCE(SUM(n),0) FROM attempts WHERE provider=? AND account=? AND cycle=?", (p,a,cycle)).fetchone()[0]
                if (now.date() != day or now >= reset or spent >= HARD_STOP or
                        account_spent >= min(cap, KEY_DAY) or used >= KEY_MONTH or
                        used - before.get((p,a,cycle),0) >= remaining):
                    self.db.rollback()
                    return False
                self.db.execute("""INSERT INTO attempts VALUES(?,?,?,?,1)
                    ON CONFLICT(provider,account,day,cycle) DO UPDATE SET n=n+1""",(p,a,d,cycle))
                self.db.commit()
                return True
            except BaseException:
                self.db.rollback()
                raise
        return balances, reserve


def run_job(path, pending, snapshots, *, extra_for=(), clock=lambda: datetime.now(ZoneInfo("Europe/Bratislava"))):
    from tennis_key_config import selected_key
    from tennis_purpose_plan import schedule_once
    ledger = Ledger(path, clock)
    try:
        keys = {route: selected_key(route[0], name.split("_")[-1] if name not in ("ASH","RAPIDAPI_KEY") else "main")
                for route, name in ROUTES.items() if route in pending}
        balances, reserve = ledger.reservation(snapshots)
        return schedule_once(pending, balances, reserve, lambda route, name, request: request(keys[route]),
                             now=clock, extra_for=extra_for)
    finally:
        ledger.close()
