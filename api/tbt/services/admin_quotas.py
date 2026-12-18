"""Private reporting only. No configuration here is consumed by reservation code."""
import calendar
import json
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .admin_storage import UI_TABLE, _table, _storage_not_found
from .propline_live import PROVIDER_DAILY_PLAN_LIMIT, MIN_PROVIDER_REMAINING
from ..providers.quota_sample import TENNIS_ACCOUNTS
from ..providers.shared_budget import status, SharedBudgetUnavailable

POOLS = {
    "pro": "TennisAPI PRO",
    "prop": "PropLine · PROPL",
    **{"prop" + k: "PropLine " + k for k in ("B", "M", "K", "D", "L", "BT")},
    "matchstat": "Matchstat · Tennis API ATP/WTA/ITF",
    **{"matchstat" + k: "Matchstat " + k for k in ("B", "BT", "D", "K", "L", "M")},
    "raptor": "TennisRaptor · RapidAPI",
    **{"raptor" + k: "TennisRaptor " + k for k in ("B", "BT", "D", "K", "L", "M")},
    "ash": "API.SH · Tennis Abstract",
    **{"ash" + k: "API.SH " + k for k in ("B", "BT", "D", "K", "L", "M")},
    "allsports": "AllSportsAPI2",
    "live": "Tennis Live API",
    "odds": "The Odds API",
    **{"tdb" + k: "Tennis Database API · " + (k or "Hlavný")
       for k in ("", "B", "BT", "D", "K", "L", "M")},
    "predictions": "Tennis Predictions API",
}
TENNIS_BATCH = {key: 100 for key in POOLS if key.startswith("raptor")}
TENNIS_BATCH.update({key: 500 for key in POOLS if key.startswith("ash")})
GROUPS = {"prop": ("PropLine", "PROPL"), "tdb": ("Tennis Database API", "Hlavný"),
          "matchstat": ("Matchstat", "Hlavný"), "raptor": ("TennisRaptor", "Hlavný"),
          "ash": ("API.SH", "ASH")}


def account_meta(pool):
    for prefix, (provider, primary) in GROUPS.items():
        if pool.startswith(prefix):
            return dict(provider=provider, account=pool[len(prefix):] or primary)
    return {}

UTC = timezone.utc
PART = "quotaReport"
EMPTY = dict(kind="", time="", zone="", day=None)


class Conflict(Exception):
    pass


def validate(c):
    if not isinstance(c, dict) or c.keys() != EMPTY.keys():
        raise ValueError
    kind = c["kind"]
    if kind in ("", "rolling"):
        if c != dict(EMPTY, kind=kind):
            raise ValueError
        return
    if kind == "monthly":
        if type(c["day"]) is not int or not 1 <= c["day"] <= 31:
            raise ValueError
    elif kind != "daily" or c["day"] is not None:
        raise ValueError
    if not isinstance(c["time"], str) or not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", c["time"]):
        raise ValueError
    zone = c["zone"]
    if not isinstance(zone, str) or len(zone) > 64 or not re.fullmatch(r"UTC|[A-Za-z_]+(?:/[A-Za-z0-9_+-]+)+", zone):
        raise ValueError
    try:
        ZoneInfo(zone)
    except ZoneInfoNotFoundError:
        raise ValueError from None


def window(c, now):
    validate(c)
    if not c["time"]:
        return None
    zone = ZoneInfo(c["zone"])
    today = now.astimezone(zone).date()
    h, m = map(int, c["time"].split(":"))
    points = []
    for offset in range(-2, 3):
        date = today + timedelta(days=offset)
        if c["day"]:
            y, month = divmod(today.year * 12 + today.month - 1 + offset, 12)
            date = today.replace(year=y, month=month+1,
                                 day=min(c["day"], calendar.monthrange(y, month+1)[1]))
        # First occurrence in autumn, shift through the spring gap.
        points.append(datetime(date.year, date.month, date.day, h, m, tzinfo=zone).astimezone(UTC))
    return dict(start=max(p for p in points if p <= now).isoformat(),
                end=min(p for p in points if p > now).isoformat())


def read(table, key):
    try:
        return table.get_entity(partition_key=PART, row_key=key)
    except Exception as exc:
        if not _storage_not_found(exc):
            raise
        return None


def write(table, key, old, **values):
    from azure.core import MatchConditions
    row = dict(PartitionKey=PART, RowKey=key, **values)
    try:
        if old is None:
            table.create_entity(row)
        else:
            table.update_entity(row, mode="merge", etag=old.metadata["etag"],
                                match_condition=MatchConditions.IfNotModified)
    except Exception as exc:
        if getattr(exc, "status_code", None) in (409, 412) or type(exc).__name__ == "_StorageWriteConflict":
            raise Conflict from exc
        raise


def configure(pool, body, actor, now):
    if pool not in POOLS or not isinstance(body, dict) or set(body) != {"config", "version"}:
        raise ValueError
    c = body["config"]
    preview = window(c, now)
    if actor is None:
        return dict(period=preview)
    table = _table(UI_TABLE)
    old = read(table, pool)
    if body["version"] != (old or {}).get("version", ""):
        raise Conflict
    version = uuid4().hex
    audit = json.loads((old or {}).get("history", "[]"))
    audit.append(dict(actor=str(actor)[:128], at=now.isoformat(),
                      before=json.loads((old or {}).get("config", "null")), after=c))
    write(table, pool, old, config=json.dumps(c), version=version,
          history=json.dumps(audit[-32:], ensure_ascii=False))
    return dict(version=version, period=preview)


AUDIT_SECONDS = 72 * 3600


def _accumulate(old, sample):
    """Update bounded UTC buckets atomically with the existing sample/ETag."""
    buckets = json.loads((old or {}).get("buckets", "{}"))
    slot = sample["at"] // AUDIT_SECONDS
    bucket = buckets.setdefault(str(slot), dict(samples=0, success=0, calls=0,
                                                nonempty=0, fields=0, measured=0))
    bucket["samples"] += 1
    bucket["success"] += int(200 <= sample.get("status", 0) < 300)
    if "fields" in sample:
        bucket["fields"] += sample["fields"]
        bucket["calls"] += sample["calls"]
        if sample["nonempty"] is None:
            bucket["unknown"] = True
        else:
            bucket["nonempty"] += sample["nonempty"]
        bucket["measured"] += 1
    elif sample.get("quality") and sample["quality"][0]:
        calls, nonempty = sample["quality"]
        bucket["calls"] += calls
        bucket["nonempty"] += nonempty
        bucket["measured"] += 1
    return json.dumps({k: v for k, v in buckets.items() if int(k) >= slot - 2})


def _audit(rows, pool, now):
    # Closed intervals only. Never count the hourly gain and its requests twice.
    slot = int(now.timestamp()) // AUDIT_SECONDS - 1
    def bucket(key):
        return json.loads(rows.get("last-" + key, {}).get("buckets", "{}")).get(str(slot))

    gain = bucket("gain") if pool == "pro" else None
    data = gain or bucket(pool) or {}
    calls = data.get("calls") or None
    result = dict(start=datetime.fromtimestamp(slot * AUDIT_SECONDS, UTC).isoformat(),
                  end=datetime.fromtimestamp((slot + 1) * AUDIT_SECONDS, UTC).isoformat(),
                  basis=None, grade=None, calls=calls, fields=(gain or {}).get("fields"),
                  samples=data.get("samples", 0), success=None, nonempty=None)
    if not data:
        return result
    if calls:
        result["samples"] = data["measured"]
        result["nonempty"] = None if data.get("unknown") else data["nonempty"]
        result["basis"] = "cdb" if gain else "responses"
        numerator = data["fields"] if gain else data["nonempty"]
        denominator = calls
    else:
        result.update(basis="http", success=data["success"])
        numerator, denominator = data["success"], data["samples"]
    if denominator >= 3:
        a, b, c = (1, .5, .1) if gain else (.9, .75, .5)
        ratio = numerator / denominator
        result["grade"] = ("A" if ratio >= a else "B" if ratio >= b else "C"
                           if ratio >= c else "D" if numerator else "F")
    return result


def accept(samples, now):
    if not isinstance(samples, dict):
        raise ValueError
    normalized = {TENNIS_ACCOUNTS.get(k, k): v for k, v in samples.items()}
    if len(normalized) != len(samples):
        raise ValueError
    samples = normalized
    if not samples.keys() <= POOLS.keys() | {"gain", "matchstatMain"}:
        raise ValueError
    table = _table(UI_TABLE)
    for pool, sample in samples.items():
        if pool == "gain":
            if (not isinstance(sample, dict) or set(sample) != {"at", "fields", "calls", "nonempty"}
                    or not all(type(sample[k]) is int and 0 <= sample[k] <= 10**10 for k in ("at","fields","calls"))
                    or not sample["calls"] or (sample["nonempty"] is not None and
                    (type(sample["nonempty"]) is not int or not 0 <= sample["nonempty"] <= sample["calls"]))):
                raise ValueError
        else:
            check_sample(sample, pool)
        if not now.timestamp()-86400 <= sample["at"] <= now.timestamp()+30:
            raise ValueError
        key = "last-" + pool
        for retry in range(3):
            old = read(table, key)
            if old and json.loads(old["sample"])["at"] >= sample["at"]:
                break
            try:
                write(table, key, old, sample=json.dumps(sample), buckets=_accumulate(old, sample))
                break
            except Conflict:
                if retry == 2:
                    raise


def check_sample(s, pool=None):
    max_window = 32 * 86400 if pool in TENNIS_BATCH else 86400
    if not isinstance(s, dict) or set(s) - {"quality", "reset"} != {"at", "limit", "left", "status"}:
        raise ValueError
    if type(s["at"]) is not int or type(s["status"]) is not int or not 100 <= s["status"] <= 599:
        raise ValueError
    if "reset" in s and (type(s["reset"]) is not int or not s["at"] < s["reset"] <= s["at"]+max_window):
        raise ValueError
    quality = s.get("quality")
    if quality is not None and not (isinstance(quality, list) and len(quality) == 2
            and all(type(x) is int for x in quality) and 0 <= quality[1] <= quality[0] <= 10**7):
        raise ValueError
    for v in (s["limit"], s["left"]):
        if v is not None and (type(v) is not int or not 0 <= v <= 10**9):
            raise ValueError


def report(now):
    rows = {r["RowKey"]: r for r in _table(UI_TABLE).query_entities("PartitionKey eq 'quotaReport'")}
    try:
        budget = status(now=now)
    except SharedBudgetUnavailable:
        budget = None
    results = []
    for pool, name in POOLS.items():
        row = rows.get(pool, {})
        guard = None
        plan = PROVIDER_DAILY_PLAN_LIMIT if pool.startswith("prop") else None
        if pool in TENNIS_BATCH:
            plan = 1000
        default = EMPTY
        if pool == "pro" and budget:
            plan = budget["provider_plan_limit"]
            guard = {k: budget[k] for k in ("global_limit", "global_spent", "global_remaining",
                     "reserved_provider_headroom", "itf_daily_limit", "itf_spent", "next_reset_utc")}
            end = datetime.fromisoformat(guard["next_reset_utc"])
            default = dict(EMPTY, kind="daily", zone="UTC", time=end.strftime("%H:%M"))
        c = json.loads(row["config"]) if row else default
        period = window(c, now)
        # Historical matchstat samples mixed accounts. Keep settings, isolate new readings.
        reading = "matchstatMain" if pool == "matchstat" else pool
        sample = json.loads(rows.get("last-"+reading, {}).get("sample", "null"))
        state = "Bez merania"
        left = used = observed = None
        reset = None
        if sample:
            check_sample(sample, pool)
            observed = datetime.fromtimestamp(sample["at"], UTC)
            if (pool.startswith("prop") or pool in TENNIS_BATCH) and sample.get("reset"):
                reset = datetime.fromtimestamp(sample["reset"], UTC)
            limit = sample["limit"]
            left = sample["left"]
            plan = plan or limit
            if sample["status"] == 429:
                state = "HTTP 429 · neoverené"
            elif sample["status"] >= 400 or left is None or not plan:
                state = "Neúplné údaje"
            elif (limit is not None and limit != plan) or left > plan:
                state = "Nesúlad limitu"
                left = None
            else:
                used = plan - left
                if (guard and observed < end - timedelta(days=1)) or (reset and now >= reset):
                    state = "Pred obnovou · neoverené"
                elif now - observed > timedelta(minutes=60):
                    state = "Zastarané"
                elif not guard and not reset:
                    state = "Obdobie neoverené"
                else:
                    state = "Posledné meranie"
        quality = (sample or {}).get("quality")
        efficiency = (f"Posledná úloha · neprázdne odpovede {quality[1]} z {quality[0]} HTTP pokusov. "
                      "Prírastok CDB a výťažnosť na volanie nie sú overené." if quality else None)
        gain = json.loads(rows.get("last-gain", {}).get("sample", "null")) if pool == "pro" else None
        if gain:
            when = datetime.fromtimestamp(gain["at"], UTC).strftime("%d.%m.%Y %H:%M UTC")
            nonempty = gain["nonempty"] if gain["nonempty"] is not None else "—"
            efficiency = (f"Posledný overený hodinový zber · {when} · HTTP pokusy {gain['calls']} · "
                          f"neprázdne odpovede {nonempty} · nové hodnoty v CDB {gain['fields']} · "
                          f"{gain['fields']/gain['calls']:.3f} hodnôt na pokus")
        policy = None
        if pool in TENNIS_BATCH:
            unit = "bezplatných kreditov" if pool.startswith("ash") else "požiadaviek Basic"
            policy = (f"1 000 požiadaviek mesačne na kľúč · max. 50 denne na kľúč, 350 denne na poskytovateľa · {unit} · zoznam do {TENNIS_BATCH[pool]} zápasov na volanie")
            if reset and now >= reset:
                left = used = None
        elif pool == "prop":
            policy = f"Predvolená rezerva LIVE · {MIN_PROVIDER_REMAINING}"
        elif pool.startswith("prop"):
            policy = "Rezerva pri zbere kurzov · 50 · pri zbere štatistík · 10"
        results.append(dict(**account_meta(pool), audit=_audit(rows, reading, now), policy=policy, efficiency=efficiency, reset=reset.isoformat() if reset else None, id=pool, name=name, guard=guard, plan=plan, left=left, used=used,
                            state=state, observed=observed.isoformat() if observed else None,
                            config=c, version=row.get("version", ""), period=period))
    return dict(pools=results, now=now.isoformat())


def tennis_balances(now):
    """Minimal internal projection. An observation can only reduce an allocation."""
    rows = {r["RowKey"]: r for r in _table(UI_TABLE).query_entities("PartitionKey eq 'quotaReport'")}
    result = {}
    for pool in TENNIS_ACCOUNTS.values():
        try:
            sample = json.loads(rows["last-" + pool]["sample"])
            check_sample(sample, pool)
            observed = datetime.fromtimestamp(sample["at"], UTC)
            if not now - timedelta(minutes=60) <= observed <= now:
                continue
            if sample["status"] == 429:
                result[pool] = {"blocked": True}
                continue
            limit, left = sample["limit"], sample["left"]
            if not (200 <= sample["status"] < 300 and limit and left is not None and left <= limit):
                continue
            if pool in TENNIS_BATCH and limit != 1000:
                continue
            if sample.get("reset"):
                end = datetime.fromtimestamp(sample["reset"], UTC)
            else:
                period = window(json.loads(rows[pool]["config"]), now)
                if not period or observed < datetime.fromisoformat(period["start"]):
                    continue
                end = datetime.fromisoformat(period["end"])
            if end > now:
                result[pool] = dict(left=left, reset=int(end.timestamp()), observed=sample["at"])
        except (KeyError, ValueError, TypeError, OverflowError, OSError):
            continue
    return result
