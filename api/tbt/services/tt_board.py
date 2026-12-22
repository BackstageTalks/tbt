"""Short-lived TTBT display cache, isolated from the tennis feed and CDB."""
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json

TZ = ZoneInfo("Europe/Bratislava")
ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "blinq-tt-board-v1"
BOOKS = ("Niké SK","Fortuna SK","Tipsport SK")
MAX_DAILY = 100  # safety bound; TTBT publishes every match that passes its filters


def valid_books(row):
    """Optional list of every matched bookmaker. The row price is their mean."""
    books = row.get("books")
    if books is None:
        return True
    if not isinstance(books,list) or not 1<=len(books)<=len(BOOKS):
        return False
    for b in books:
        if (not isinstance(b,dict) or set(b)!={"book","price"} or b["book"] not in BOOKS
                or type(b["price"]) not in (int,float) or not isfinite(b["price"]) or b["price"]<=1):
            return False
    names = [b["book"] for b in books]
    mean = sum(b["price"] for b in books)/len(books)
    return len(set(names))==len(names) and row["book"] in names and abs(mean-row["price"])<=.0051


def publisher(token):
    import jwt
    jwks = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=5)
    key = jwks.get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=AUDIENCE,
                        issuer=ISSUER, options={"require":["exp","iat","sub"]})
    return (claims.get("repository_id") == "1505577914"
            and claims.get("ref") == "refs/heads/main"
            and claims.get("workflow_ref") == "BackstageTalks/TTBT/.github/workflows/display.yml@refs/heads/main"
            and claims.get("event_name") in ("workflow_dispatch","workflow_run"))


def validate(board, now):
    if not isinstance(board,dict):
        raise ValueError("type")
    history = board.get("history",{})
    if not isinstance(history,dict) or len(history)>89:
        raise ValueError("history")
    current = date.fromisoformat(board["day"])
    if current!=now.astimezone(TZ).date():
        raise ValueError("day")
    for day,items in history.items():
        if not 1<=(current-date.fromisoformat(day)).days<90:
            raise ValueError("outside window")
        validate_day(dict(day=day,items=items,generated=board["generated"]),now)
    validate_day({k:v for k,v in board.items() if k!="history"},now)
    return board


def validate_day(board, now):
    if set(board) != {"day","items","generated"}:
        raise ValueError("day")
    stamp = datetime.fromisoformat(board["generated"])
    if stamp.tzinfo is None or stamp > now or not isinstance(board["items"],list) or len(board["items"])>MAX_DAILY:
        raise ValueError("snapshot")
    for n,r in enumerate(board["items"],1):
        if set(r)-{"excluded","books","added"}!={"start","players","side","probability","price","book","rank","observed","score"}:
            raise ValueError("fields")
        start = datetime.fromisoformat(r["start"])
        seen = datetime.fromisoformat(r["observed"])
        if (type(r.get("excluded",False)) is not bool or type(r.get("added",False)) is not bool or start.tzinfo is None or seen.tzinfo is None or start.astimezone(TZ).date().isoformat()!=board["day"]
            or not seen<start or seen>stamp or r["rank"]!=n or r["side"] not in (0,1)
            or not isinstance(r["players"],list) or len(r["players"])!=2
            or not all(isinstance(p,str) and 0<len(p)<=100 for p in r["players"])
            or not .5<=r["probability"]<=1 or not isfinite(r["price"]) or r["price"]<1.5
            or r["book"] not in BOOKS or not valid_books(r)
            or (r["score"] is not None and sorted(r["score"]) not in ([0,3],[1,3],[2,3]))):
            raise ValueError("row")
    return board


def results_view(board,now,hours):
    today = now.astimezone(TZ).date()
    cutoff = now-timedelta(hours=hours) if hours is not None else None
    days = dict(board.get("history",{}))
    if board.get("day"):
        days[board["day"]] = board["items"]
    rows = []
    for day,items in days.items():
        if not 0<=(today-date.fromisoformat(day)).days<90:
            continue
        for r in items:
            if cutoff is None or datetime.fromisoformat(r["start"])>=cutoff:
                rows.append(r)
    return dict(items=sorted(rows,key=lambda r:r["start"],reverse=True),
                generated=board.get("generated"),day=str(today),hours=hours)


def snapshot(incoming=None, *, results=False):
    from .media_storage import _blob_service, _container_name
    from azure.core.exceptions import ResourceNotFoundError
    from azure.core import MatchConditions
    now = datetime.now(timezone.utc)
    blob = _blob_service().get_blob_client(_container_name(),"ttbt/board-v1.json")
    try:
        stream = blob.download_blob()
        old = json.loads(stream.readall())
    except ResourceNotFoundError:
        old = None
    if incoming is not None:
        validate(incoming,now)
        if old is None:
            blob.upload_blob(json.dumps(incoming).encode(),overwrite=False)
        elif (datetime.fromisoformat(old["generated"]) < datetime.fromisoformat(incoming["generated"])
              or (old["generated"]==incoming["generated"] and "history" in incoming and "history" not in old)):
            blob.upload_blob(json.dumps(incoming).encode(),overwrite=True,etag=stream.properties.etag,
                             match_condition=MatchConditions.IfNotModified)
        return snapshot(results=True)
    if results:
        return old or {"items":[]}
    if old is None or old["day"]!=now.astimezone(TZ).date().isoformat():
        return {"items":[]}
    return validate_day({k:v for k,v in old.items() if k!="history"},now)
