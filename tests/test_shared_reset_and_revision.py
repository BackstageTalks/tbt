from concurrent.futures import ThreadPoolExecutor
from threading import Lock
from copy import deepcopy
from types import SimpleNamespace
from tbt.services.reset_budget import claim


class Conflict(Exception):
    status_code = 412


class Entity(dict):
    pass


class Table:
    def __init__(self):
        self.row = None
        self.version = 0
        self.lock = Lock()

    def get_entity(self, **kw):
        with self.lock:
            if not self.row:
                raise KeyError
            row = Entity(self.row)
            row.metadata = {"etag": self.version}
            return row

    def create_entity(self, row):
        with self.lock:
            if self.row:
                raise Conflict
            self.row, self.version = row, 1

    def update_entity(self, row, *, etag, **kw):
        with self.lock:
            if self.version != etag:
                raise Conflict
            self.row = row
            self.version += 1


def test_two_instances_and_expiry():
    table = Table()
    def instance(_):
        return claim("client", table=table, client_limit=1, clock=lambda: 100)
    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(instance, range(2))) == 1
    assert claim("client", table=table, client_limit=1, clock=lambda: 400)


def test_older_correction_and_order():
    import function_app as api
    rows = [{"outcome":1}, {"outcome":2}]
    old = api._authorized_results_revision(rows)
    assert old == api._authorized_results_revision(deepcopy(rows))
    assert old != api._authorized_results_revision(rows[::-1])
    rows[0]["outcome"] = 1.0
    assert old != api._authorized_results_revision(rows)
