"""Short-lived TTBT display cache, isolated from the tennis feed and CDB."""
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json
import zlib

TZ = ZoneInfo("Europe/Bratislava")
ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "blinq-tt-board-v1"
BOOKS = ("Niké SK","Fortuna SK","Tipsport SK","Tipsport")
LEAGUES = ("Czech Liga Pro","TT Cup","Setka Cup")  # a row without a league is TT Elite Series
MAX_DAILY = 100  # safety bound; TTBT publishes every match that passes its filters


MAX_WINNERS = 10+MAX_DAILY  # LOCKS a day: the ten surest and every pick below the TOP odds; a safety bound
CARDS = ("daily","winner","sets","points","first_points","handicap","first_handicap","results")
PLANS = ("rookie","pro","elite","legend","goat")
KPI_DAYS = ("3","7","14","30","180","365","all")
KPI_METRICS = ("today_picks","success","avg_odds","roi","units")
KEEP_DAYS = 366
MAX_BODY = 28_000_000  # as received; Azure Static Web Apps accepts 30 MB
MAX_BOARD = 80_000_000  # unpacked; the largest board that validate() accepts is about 66 MB, 15 MB packed (test)
DAY_START = 6  # the offer and results count betting days, 06:00 to 06:00 Bratislava


def betting_day(moment):
    local = moment.astimezone(TZ)
    return local.date()-timedelta(days=local.hour<DAY_START)


def validate_cards(hub):
    """Admin settings of the TT page: dashboard.tt_hub.tabs."""
    tabs = hub.get("tabs") if isinstance(hub,dict) else None
    if not isinstance(tabs,dict) or not set(hub)<={"tabs","kpi_days","kpi_cards","kpi_captions","fourth_card","min_plan","access","history","verified_yield"} or hub.get("min_plan",PLANS[0]) not in PLANS or hub.get("kpi_days","30") not in KPI_DAYS or not set(tabs)<=set(CARDS):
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
            or type(hub.get("fourth_card",True)) is not bool or type(hub.get("verified_yield",False)) is not bool):
        raise ValueError("Invalid TT KPI display")
    for card,row in tabs.items():
        if (not isinstance(row,dict) or not set(row)<={"enabled","label","plans"}
                or type(row.get("enabled",True)) is not bool
                or not isinstance(row.get("label",""),str) or len(row.get("label",""))>24
                or not isinstance(row.get("plans",{}),dict) or not set(row.get("plans",{}))<=set(PLANS)):
            raise ValueError(f"Invalid TT card: {card}")
        for rule in row.get("plans",{}).values():
            if not (rule in ("all","locked","hidden") if isinstance(rule,str)
                    else card in ("daily","winner") and type(rule) is int and 0<=rule<=MAX_DAILY):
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


def history_hours(ui,plan,tennis):
    """Results history of the TT page. A level without its own setting follows tennis."""
    from .entitlements import RESULT_HISTORY_WINDOW_OPTIONS
    hub = ((ui or {}).get("dashboard") or {}).get("tt_hub") or {}
    own = (hub.get("history") or {}).get(plan if plan in PLANS else PLANS[0])
    if plan=="admin" or own not in RESULT_HISTORY_WINDOW_OPTIONS:
        return tennis
    return RESULT_HISTORY_WINDOW_OPTIONS[own]


def card_rule(ui,card,plan):
    """'all', 'locked', 'hidden' or a number of rows. Unset cards are open."""
    hub = ((ui or {}).get("dashboard") or {}).get("tt_hub") or {}
    row = (hub.get("tabs") or {}).get(card) or {}
    if row.get("enabled",True) is False:
        return "hidden"
    if plan=="admin":
        return "all"
    rule = (row.get("plans") or {}).get(plan)
    if rule is None and card=="winner":    # until set on its own, it opens no more than TOP does
        rule = (((hub.get("tabs") or {}).get("daily") or {}).get("plans") or {}).get(plan)
    rule = "all" if rule is None else rule
    if not page_open(hub,plan):
        return "hidden" if rule=="hidden" else "locked"
    return rule


def sees(ui,plan,row):
    """The same cut as limited(): a notice never names a match that is locked for the member."""
    rule = card_rule(ui,row.get("card","daily"),plan)
    return rule=="all" or type(rule) is int and row["rank"]<=rule


def limited(board,rule):
    """Today's offer cut to the rule; the reader learns only how many rows are locked."""
    if rule=="all":
        return board
    items = board.get("items") or []
    n = rule if type(rule) is int else 0
    return {**board,"items":items[:n],"locked":0 if rule=="hidden" else len(items[n:])}


def today_total(board,rules):
    """Matches in today's visible cards, each once. Rules are for the items and winners lists."""
    return len({(r["start"],*r["players"]) for key,rule in zip(("items","winners"),rules) if rule!="hidden"
                for r in board.get(key) or []})


def limited_winners(board,rule):
    """The same cut for today's winner predictions, which travel next to the offer."""
    cut = limited({"items":board.get("winners") or []},rule)
    return {**board,"winners":cut["items"],"winners_locked":cut.get("locked",0)}


def read_body(body):
    """The published board, plain or gzip. The unpacked size is bounded while reading."""
    if len(body)>MAX_BODY:
        raise ValueError("too large")
    if body[:2]==b"\x1f\x8b":
        stream = zlib.decompressobj(31)
        body = stream.decompress(body,MAX_BOARD)
        if not stream.eof or stream.unused_data:
            raise ValueError("too large or damaged")
    return json.loads(body)


def member_offer(board,rules):
    """Today's cards of one member. A LOCKS row leaves the offer once the member sees the match in TOP.

    Ranks and results are untouched: the results keep every issued row.
    """
    cut = limited_winners(limited(board,rules[0]),rules[1])
    seen = {(r["start"],*r["players"]) for r in cut.get("items") or []}
    return {**cut,"winners":[r for r in cut["winners"] if (r["start"],*r["players"]) not in seen],
            "total":today_total(board,rules)}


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


# Exact pairs of repository ID and name. TTBT stays until the switch to the public TTBT2 is proved.
SOURCES = {("1505577914","BackstageTalks/TTBT"),("1513029311","BackstageTalks/TTBT2")}


def trusted_source(claims,sources):
    """Only display.yml on main of an approved repository, started by hand or after another workflow."""
    return (claims.get("ref") == "refs/heads/main"
            and claims.get("event_name") in ("workflow_dispatch","workflow_run")
            and any(claims.get("repository_id") == number
                    and claims.get("workflow_ref") == f"{name}/.github/workflows/display.yml@refs/heads/main"
                    for number,name in sources))


def publisher(token):
    import jwt
    jwks = jwt.PyJWKClient(ISSUER + "/.well-known/jwks", timeout=5)
    key = jwks.get_signing_key_from_jwt(token)
    claims = jwt.decode(token, key.key, algorithms=["RS256"], audience=AUDIENCE,
                        issuer=ISSUER, options={"require":["exp","iat","sub"]})
    return trusted_source(claims,SOURCES)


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
    validate_day({k:v for k,v in board.items() if k not in ("history","winners")},now)
    validate_winners(board.get("winners",{}),current,datetime.fromisoformat(board["generated"]))
    return board


def valid_match(r,day,rank,stamp):
    """Checks shared by priced picks and winner predictions."""
    start = datetime.fromisoformat(r["start"])
    seen = datetime.fromisoformat(r["observed"])
    return (type(r.get("excluded",False)) is bool and start.tzinfo is not None and seen.tzinfo is not None
            and betting_day(start).isoformat()==day and seen<start and seen<=stamp
            and r["rank"]==rank and r["side"] in (0,1)
            and isinstance(r["players"],list) and len(r["players"])==2
            and all(isinstance(p,str) and 0<len(p)<=100 for p in r["players"])
            and .5<=r["probability"]<=1
            and (r["score"] is None or sorted(r["score"]) in ([0,3],[1,3],[2,3])))


def valid_yield_quote(row,stamp):
    """Optional first Slovak price from the trusted TT publisher, not informational odds.

    It was known at issue, at most ten minutes old, or it is the first one seen before kickoff.
    """
    if "yield_quote" not in row:
        return True
    q = row["yield_quote"]
    try:
        if (not isinstance(q,dict) or set(q)!={"book","price","observed"}
                or q["book"] not in ("Niké SK","Fortuna SK")
                or type(q["price"]) not in (int,float) or not isfinite(q["price"]) or q["price"]<=1):
            return False
        frozen, seen, start = (datetime.fromisoformat(v) for v in (row["observed"],q["observed"],row["start"]))
        return (frozen.tzinfo is not None and seen.tzinfo is not None
                and frozen-seen<=timedelta(minutes=10) and seen<start and seen<=stamp
                and any(b["book"]==q["book"] and b["price"]==q["price"] for b in row["books"]))
    except (TypeError,ValueError,KeyError,OverflowError):
        return False


def validate_winners(days, current, stamp):
    """Predictions without an odds condition, by betting day. Their prices are information only."""
    if not isinstance(days,dict) or len(days)>KEEP_DAYS:
        raise ValueError("winners")
    for day,items in days.items():
        if (not 0<=(current-date.fromisoformat(day)).days<KEEP_DAYS
                or not isinstance(items,list) or len(items)>MAX_WINNERS):
            raise ValueError("winners")
        for n,r in enumerate(items,1):
            if set(r)-{"excluded","yield_quote"}!={"start","players","side","probability","rank","observed","score","books"}:
                raise ValueError("winner fields")
            books = r["books"]
            if (not valid_match(r,day,n,stamp) or not isinstance(books,list) or len(books)>len(BOOKS)
                    or not all(isinstance(b,dict) and set(b)=={"book","price"} and b["book"] in BOOKS
                               and type(b["price"]) in (int,float) and isfinite(b["price"]) and b["price"]>1 for b in books)
                    or len({b["book"] for b in books})!=len(books) or not valid_yield_quote(r,stamp)):
                raise ValueError("winner")


def validate_day(board, now):
    if set(board) != {"day","items","generated"}:
        raise ValueError("day")
    stamp = datetime.fromisoformat(board["generated"])
    if stamp.tzinfo is None or stamp > now or not isinstance(board["items"],list) or len(board["items"])>MAX_DAILY:
        raise ValueError("snapshot")
    for n,r in enumerate(board["items"],1):
        if set(r)-{"excluded","books","added","league"}!={"start","players","side","probability","price","book","rank","observed","score"}:
            raise ValueError("fields")
        if (not valid_match(r,board["day"],n,stamp) or type(r.get("added",False)) is not bool
                or "league" in r and r["league"] not in LEAGUES
                or not isfinite(r["price"]) or r["price"]<1.4 or r["book"] not in BOOKS or not valid_books(r)):
            raise ValueError("row")
    return board


def mark_added(rows):
    """LOCKS carry no flag, so the first issue of the day from 06:00 to 09:00 is the morning offer, as for TOP."""
    if not rows or not all(r.get("observed") for r in rows):
        return rows
    first = min(datetime.fromisoformat(r["observed"]) for r in rows)
    late = not 6<=first.astimezone(TZ).hour<9
    return [{**r,"added":True} if late or datetime.fromisoformat(r["observed"])!=first else r for r in rows]


def with_added(board):
    """Marked before Admin exclusions, so leaving out the first issue cannot turn a later one into the base offer."""
    return {**board,"winners":{day:mark_added(rows) for day,rows in (board.get("winners") or {}).items()}}


def results_view(board,now,hours,open_rows=True,open_winners=True):
    today = betting_day(now)
    keep = KEEP_DAYS if hours is None else max(1,-(-hours//24))
    days = dict(board.get("history",{}))
    if board.get("day"):
        days[board["day"]] = board["items"]

    def rows(source,opened):
        found = [r for day,items in source.items() if 0<=(today-date.fromisoformat(day)).days<keep
                 for r in items if opened or r["score"] is not None or r.get("excluded")]
        return sorted(found,key=lambda r:r["start"],reverse=True)

    return dict(items=rows(days,open_rows),winners=rows(board.get("winners",{}),open_winners),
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
    board = validate_day({k:v for k,v in old.items() if k not in ("history","winners")},now)
    return {**board,"winners":(old.get("winners") or {}).get(old["day"],[])}
