"""Private bounded runtime transfer buffer, NOT an immutable historical archive.

A reported schedule/poll is never kickoff. Historical CLV additionally requires
a separately retained and independently verified archival provenance chain.
"""
from datetime import datetime, timezone, timedelta
import re

FIELDS = ("event_id", "player1_id", "player2_id", "tournament_id", "season_id")
_ID = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")
RETENTION = timedelta(days=7)
LIMIT = 600
OVERFLOW = '__history_incomplete__'


def _id(value):
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    text = str(value).strip()
    return text if _ID.fullmatch(text) else None


def aware(value):
    if not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo is not None else None
    except (ValueError, TypeError, OverflowError):
        return None


def _epoch(value):
    if isinstance(value, bool) or not (type(value) in (int, float) or isinstance(value, str) and value.isdigit()):
        return None
    try:
        value = float(value)
        return datetime.fromtimestamp(value / 1000 if value > 1e12 else value, timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def _schedule(value):
    return _epoch(value) if type(value) in (int, float) or isinstance(value, str) and value.isdigit() else aware(value)


def _values(values, parser):
    """Distinguish no witness from malformed/disagreeing witnesses."""
    parsed = [parser(v) for v in values if v not in (None, "")]
    if not parsed:
        return "missing", None
    if parsed[0] is None or any(v is None or v != parsed[0] for v in parsed):
        return "conflict", None
    return "ok", parsed[0]


def explicit(event):
    present = any(event.get(k) not in (None, "") for k in ("actualStartTimestamp", "actual_started_at"))
    values = []
    for key, parser in (("actualStartTimestamp", _epoch), ("actual_started_at", aware)):
        if event.get(key) not in (None, ""):
            values.append(parser(event[key]))
    return present, values[0] if values and all(v is not None and v == values[0] for v in values) else None


def _obj(value):
    return value if isinstance(value, dict) else {}


def _witnesses(record, *, provider=False):
    if not provider and "clv_native_identity" in record:
        record = clv_native_row(record)
    a, b = ("homeTeam", "awayTeam") if provider else ("player1", "player2")
    fields = {
        "event_id": _values([record.get(k) for k in ("id", "eventId", "event_id")] if provider else
                            [record.get(k) for k in ("event_id", "id", "match_id")], _id),
        "tournament_id": _values([record.get("tournamentId"), _obj(record.get("tournament")).get("id")] if provider else
                                 [record.get("tournament_id"), record.get("tournamentId")], _id),
        "season_id": _values([record.get("seasonId"), record.get("seasonid"), _obj(record.get("season")).get("id")] if provider else
                             [record.get("season_id"), record.get("seasonId")], _id),
        "scheduled_at": _values([record.get(k) for k in ("startTimestamp", "startTime", "scheduledAt", "scheduled_at")] if provider else
                                [record.get(k) for k in ("scheduled_at", "date")], _schedule if provider else aware),
        "_p1": _values([_obj(record.get(a)).get("id")], _id),
        "_p2": _values([_obj(record.get(b)).get("id")], _id),
    }
    return fields


def _complete(fields):
    if any(status != "ok" for status, value in fields.values()):
        return None
    p = sorted([fields["_p1"][1], fields["_p2"][1]])
    if p[0] == p[1]:
        return None
    return dict(event_id=fields["event_id"][1], player1_id=p[0], player2_id=p[1],
                tournament_id=fields["tournament_id"][1], season_id=fields["season_id"][1],
                scheduled_at=fields["scheduled_at"][1].isoformat())


def row_identity(row):
    """Full canonical native event identity; missing edition is not invented."""
    return _complete(_witnesses(row))


def native_identity_for_prediction(raw,row):
    """Bind the native event and edition to a coherent prediction, never infer an ID."""
    if not isinstance(raw,dict) or not isinstance(row,dict):
        return None
    native=_complete(_witnesses(raw,provider=True))
    if native is None:
        return None
    view={k:row.get(k) for k in ('event_id','player1','player2','tournament_id','tournamentId','scheduled_at','date')}
    view['season_id']=native['season_id']
    if row.get('season_id') not in (None,'',native['season_id']) or row.get('seasonId') not in (None,'',native['season_id']):
        return None
    return native if _complete(_witnesses(view)) == native else None


def clv_native_row(row):
    """Validate a prospective native marker; app deterministic ID is not a native alias."""
    if not isinstance(row,dict) or 'clv_native_identity' not in row:
        return row
    witness=row['clv_native_identity']
    view={k:row.get(k) for k in ('event_id','player1','player2','tournament_id','tournamentId','season_id','seasonId','scheduled_at','date')}
    if not isinstance(witness,dict) or _complete(_witnesses(view)) != witness:
        return {**view,'id':True}
    if row.get('id') and row.get('match_id') and row['id'] != row['match_id']:
        return {**view,'id':True}
    return view


def _contradicts(fields, identity):
    if any(status == "conflict" for status, _ in fields.values()):
        return True
    if identity is None:
        return fields["_p1"][0] == fields["_p2"][0] == "ok" and fields["_p1"][1] == fields["_p2"][1]
    expected_pair = {identity["player1_id"], identity["player2_id"]}
    for key, (status, value) in fields.items():
        if status != "ok":
            continue
        if key in ("_p1", "_p2"):
            if value not in expected_pair:
                return True
        elif (value.isoformat() if key == "scheduled_at" else value) != identity[key]:
            return True
    return fields["_p1"][0] == fields["_p2"][0] == "ok" and fields["_p1"][1] == fields["_p2"][1]


def sanitize(eid, receipt, now):
    if not isinstance(receipt, dict) or not isinstance(eid, str) or _id(eid) != eid or now.tzinfo is None:
        return None
    if receipt.get("status") == "conflict" and receipt.get("event_id") == eid:
        conflict = aware(receipt.get("conflicted_at"))
        if conflict and now - RETENTION <= conflict <= now:
            return {"event_id": eid, "status": "conflict", "conflicted_at": conflict.isoformat()}
        return None
    if receipt.get("status") != "verified_explicit" or receipt.get("source") != "tennis_api_pro":
        return None
    if any(not isinstance(receipt.get(k), str) or _id(receipt[k]) != receipt[k] for k in FIELDS):
        return None
    if receipt["event_id"] != eid or receipt["player1_id"] >= receipt["player2_id"]:
        return None
    scheduled, actual, observed = (aware(receipt.get(k)) for k in ("scheduled_at", "actual_started_at", "observed_at"))
    if (not scheduled or not actual or not observed or
            not scheduled - timedelta(hours=24) <= actual <= observed <= now or
            actual > scheduled + timedelta(days=2) or observed < now - RETENTION):
        return None
    return {**{k: receipt[k] for k in FIELDS}, "scheduled_at": scheduled.isoformat(),
            "actual_started_at": actual.isoformat(), "observed_at": observed.isoformat(),
            "status": "verified_explicit", "source": "tennis_api_pro"}



def _overflow_time(raw, now):
    """Malformed/future marker is an unbounded loss: quarantine from now."""
    if OVERFLOW not in raw:
        return None
    marker = _obj(raw[OVERFLOW])
    stamp = aware(marker.get("observed_at")) if marker.get("status") == "incomplete" else None
    if stamp is None or stamp > now:
        return now
    return stamp if now - RETENTION <= stamp else None


def _mark_loss(receipts, now):
    # Latest loss, not the first one, sets the end of the quarantine window.
    previous = _overflow_time(receipts, now)
    receipts[OVERFLOW] = {"status": "incomplete",
                          "observed_at": max(now, previous or now).isoformat()}

def update(receipts, row, event, now, *, response_at=None):
    eid = _id(row.get("event_id") or row.get("id") or row.get("match_id"))
    if not eid or eid == OVERFLOW:
        return
    prior = sanitize(eid, receipts.get(eid), now)
    if prior and prior["status"] == "conflict":
        return
    present, actual = explicit(event)
    rf, ef = _witnesses(row), _witnesses(event, provider=True)
    identity = _complete(rf)
    expected = prior or identity
    def put(value):
        if eid not in receipts and len(receipts) >= LIMIT:
            _mark_loss(receipts, now)
        else:
            receipts[eid] = value
    def quarantine():
        put({"event_id": eid, "status": "conflict", "conflicted_at": now.isoformat()})
    # A missing witness is not a contrary witness. Never create a receipt from
    # a sparse response or incomplete current canonical row.
    if _contradicts(rf, expected):
        if prior or present:
            quarantine()
        return
    # Provider payload must establish the same native event before any of its
    # clocks/edition/player witnesses can confirm or contradict this receipt.
    if ef["event_id"][0] == "missing":
        return
    if _contradicts(ef, expected):
        if prior or present:
            quarantine()
        return
    if not present:
        return
    if actual is None or (prior and actual != aware(prior["actual_started_at"])):
        quarantine()
        return
    raw_state = event.get("status")
    state = str(_obj(raw_state).get("type") or (raw_state if isinstance(raw_state, str) else "")).strip().lower()
    if state and state not in ("inprogress", "in progress", "live", "started", "finished", "ended", "completed", "retired"):
        quarantine()
        return
    if prior or not state or not identity or _complete(ef) != identity:
        return
    # The snapshot is frozen at scan start. A kickoff during I/O can be
    # confirmed on the next poll without poisoning the event for a week.
    if response_at is not None and now < actual <= response_at:
        return
    candidate = sanitize(eid, {**identity, "actual_started_at": actual.isoformat(),
                         "observed_at": now.isoformat(), "status": "verified_explicit",
                         "source": "tennis_api_pro"}, now)
    if candidate is None:
        quarantine()
    else:
        put(candidate)


def clean_map(raw, now, tracked=None):
    """Bounded history survives cohort rollover; consumers rejoin exact identity.

    Tracked is retained for caller compatibility; never remove a valid
    receipt solely because the current cohort rolled over. Keep recent
    tombstones and immutable first explicit observations.
    """
    if not isinstance(raw, dict):
        return {}
    valid = {}
    for eid, value in raw.items():
        item = sanitize(eid, value, now)
        if item is not None:
            valid[eid] = item
    marked = _overflow_time(raw, now)
    if len(valid) > LIMIT:
        # Primary settlement remains autonomous; quarantine CLV admission for
        # the entire incomplete window instead of dropping evidence silently.
        # Every truncation loses fresh evidence and restarts the quarantine.
        marked = now
        valid = dict(sorted(valid.items(), key=lambda pair: (
            pair[1]["status"] != "conflict",
            pair[1].get("conflicted_at") or pair[1].get("observed_at"), pair[0]
        ))[:LIMIT])
    if marked is not None:
        valid[OVERFLOW] = {"status": "incomplete", "observed_at": marked.isoformat()}
    return valid


def verified_for_row(raw, row, now):
    """Never use historical receipt solely by event ID."""
    ident = row_identity(row)
    if ident is None or not isinstance(raw, dict) or OVERFLOW in raw:
        return None
    item = sanitize(ident["event_id"], raw.get(ident["event_id"]), now)
    if not item or item.get("status") != "verified_explicit" or any(item[k] != v for k, v in ident.items()):
        return None
    return item


def compatible_row(row, receipt):
    """Any present row identity witness must be consistent with the receipt."""
    return isinstance(row, dict) and isinstance(receipt, dict) and not _contradicts(_witnesses(row), receipt)


def reconcile_rows(receipts, rows, now):
    """Check current canonical aliases even for already settled tracked events."""
    for eid, row in rows.items():
        prior = sanitize(eid, receipts.get(eid), now)
        if prior and prior.get("status") == "verified_explicit" and not compatible_row(row, prior):
            receipts[eid] = {"event_id": eid, "status": "conflict", "conflicted_at": now.isoformat()}
