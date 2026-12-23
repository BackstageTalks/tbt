"""Short-lived TTBT display cache, isolated from the tennis feed and CDB."""
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json

TZ = ZoneInfo("Europe/Bratislava")
ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "blinq-tt-board-v1"
BOOKS = ("Niké SK","Fortuna SK","Tipsport SK","Tipsport")
MAX_DAILY = 100  # safety bound; TTBT publishes every match that passes its filters


CARDS = ("daily","sets","points","first_points","handicap","first_handicap","results")
PLANS = ("rookie","pro","elite","legend","goat")
KPI_DAYS = ("3","7","14","30","180","365","all")
KPI_METRICS = ("today_picks","success","avg_odds","roi","units")
KEEP_DAYS = 366
DAY_START = 6  # the offer and results count betting days, 06:00 to 06:00 Bratislava


def betting_day(moment):
    local = moment.astimezone(TZ)
    return local.date()-timedelta(days=local.hour<DAY_START)


def validate_cards(hub):
    """Admin settings of the TT page: dashboard.tt_hub.tabs."""
    tabs = hub.get("tabs") if isinstance(hub,dict) else None
    if not isinstance(tabs,dict) or not set(hub)<={"tabs","kpi_days","kpi_cards","kpi_captions","fourth_card","min_plan","access","history"} or hub.get("min_plan",PLANS[0]) not in PLANS or hub.get("kpi_days","30") not in KPI_DAYS or not set(tabs)<=set(CARDS):
        raise ValueError("Invalid TT page configuration")
    access = hub.get("access",{})
    if not isinstance(access,dict) or not set(access)<=set(PLANS) or any(type(v) is not bool for v in access.values()):
        raise ValueError("Invalid TT page access")
    from .entitlements import RESULT_HISTORY_WINDOW_OPTIONS
    history = hub.get("history",{})
    if (not isinstance(history,dict) or not set(history)<=set(PLANS)
            or any(not isinstance(v,str) or v not in RESULT_HISTORY_WINDOW_OPTIONS for v in history.values())):
        raise ValueError("Invalid TT results history")
    cards,captions = hub.get("kpi_cards"),hub.get("kpi_captions")
    if cards is not None and not (isinstance(cards,list) and len(cards)==4 and all(
            isinstance(c,dict) and set(c)=={"metric","period"} and c["metric"] in KPI_METRICS
            and c["period"] in (("today",) if c["metric"]=="today_picks" else ("auto",*KPI_DAYS)) for c in cards)):
        raise ValueError("Invalid TT KPI cards")
    if (captions is not None and not (isinstance(captions,list) and len(captions)==4 and all(type(c) is bool for c in captions))
            or type(hub.get("fourth_card",True)) is not bool):
        raise ValueError("Invalid TT KPI display")
    for card,row in tabs.items():
        if (not isinstance(row,dict) or not set(row)<={"enabled","label","plans"}
                or type(row.get("enabled",True)) is not bool
                or not isinstance(row.get("label",""),str) or len(row.get("label",""))>24
                or not isinstance(row.get("plans",{}),dict) or not set(row.get("plans",{}))<=set(PLANS)):
            raise ValueError(f"Invalid TT card: {card}")
        for rule in row.get("plans",{}).values():
            if not (rule in ("all","locked","hidden") if isinstance(rule,str)
                    else card=="daily" and type(rule) is int and 0<=rule<=MAX_DAILY):
                raise ValueError(f"Invalid TT card access: {card}")


def page_open(hub,plan):
    """Admin → Zobrazenie: TT on or off for each level. Unset levels are open."""
    if plan=="admin":
        return True
    level = plan if plan in PLANS else PLANS[0]
    if "access" in hub:
        return (hub["access"] or {}).get(level,True) is True
    first = hub.get("min_plan")    # the older setting "from this level up", until the next publish
    return first not in PLANS or PLANS.index(level)>=PLANS.index(first)


def history_hours(ui,plan):
    """Results history of the TT page. A level without its own setting follows tennis."""
    from .entitlements import RESULT_HISTORY_WINDOW_OPTIONS, _results_history_hours
    hub = ((ui or {}).get("dashboard") or {}).get("tt_hub") or {}
    own = (hub.get("history") or {}).get(plan if plan in PLANS else PLANS[0])
    if plan=="admin" or own not in RESULT_HISTORY_WINDOW_OPTIONS:
        return _results_history_hours(ui,plan)
    return RESULT_HISTORY_WINDOW_OPTIONS[own]


def card_rule(ui,card,plan):
    """'all', 'locked', 'hidden' or a number of rows. Unset cards are open."""
    hub = ((ui or {}).get("dashboard") or {}).get("tt_hub") or {}
    row = (hub.get("tabs") or {}).get(card) or {}
    if row.get("enabled",True) is False:
        return "hidden"
    if plan=="admin":
        return "all"
    rule = (row.get("plans") or {}).get(plan,"all")
    if not page_open(hub,plan):
        return "hidden" if rule=="hidden" else "locked"
    return rule


def limited(board,rule):
    """Today's offer cut to the rule; the reader learns only how many rows are locked."""
    if rule=="all":
        return board
    items = board.get("items") or []
    n = rule if type(rule) is int else 0
    return {**board,"items":items[:n],"locked":0 if rule=="hidden" else len(items[n:])}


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
    if not isinstance(history,dict) or len(history)>=KEEP_DAYS:
        raise ValueError("history")
    current = date.fromisoformat(board["day"])
    if current!=betting_day(now):
        raise ValueError("day")
    for day,items in history.items():
        if not 1<=(current-date.fromisoformat(day)).days<KEEP_DAYS:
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
        if (type(r.get("excluded",False)) is not bool or type(r.get("added",False)) is not bool or start.tzinfo is None or seen.tzinfo is None or betting_day(start).isoformat()!=board["day"]
            or not seen<start or seen>stamp or r["rank"]!=n or r["side"] not in (0,1)
            or not isinstance(r["players"],list) or len(r["players"])!=2
            or not all(isinstance(p,str) and 0<len(p)<=100 for p in r["players"])
            or not .5<=r["probability"]<=1 or not isfinite(r["price"]) or r["price"]<1.4
            or r["book"] not in BOOKS or not valid_books(r)
            or (r["score"] is not None and sorted(r["score"]) not in ([0,3],[1,3],[2,3]))):
            raise ValueError("row")
    return board


def results_view(board,now,hours,open_rows=True):
    today = betting_day(now)
    keep = KEEP_DAYS if hours is None else max(1,-(-hours//24))
    days = dict(board.get("history",{}))
    if board.get("day"):
        days[board["day"]] = board["items"]
    rows = []
    for day,items in days.items():
        if not 0<=(today-date.fromisoformat(day)).days<keep:
            continue
        for r in items:
            if not open_rows and r["score"] is None and not r.get("excluded"):
                continue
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
    if old is None or old["day"]!=betting_day(now).isoformat():
        return {"items":[]}
    return validate_day({k:v for k,v in old.items() if k!="history"},now)
