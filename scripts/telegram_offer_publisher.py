"""Read confirmed BlinQ offer and publish through Telegram without paid APIs."""
import argparse, hashlib, json, math, os, re, subprocess, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from tbt.services.entitlements import _daily_rows
from tbt.services.feed import main_tour_aces, prepared_offer_fresh
from ace_working_odds import PRICE_BASIS, working_ace_odds, selected_ace_odds, verified_ace_odds, eligible_local_ace_projection
from offer_start_check import guard_telegram_starts
TZ=ZoneInfo("Europe/Bratislava")
SECTIONS={"top":"top_daily_picks","value":"value_picks","aces":"ace_picks"}
LABELS={"top":"🏆 TOP","value":"💎 VALUE","aces":"🎯 ACES"}
# Native Telegram FREE button (🆓) has no TOP/VALUE/ACES Unicode equivalents.
# Keep compact, client-independent ASCII labels instead of simulated custom emoji.
OFFER_ICONS={"top":"🅃","value":"🅅","aces":"🄰"}
SENDING_FIELDS={"offer":"offer_sending_enabled","results":"results_sending_enabled"}
OFFER_RESERVATION=r"([0-9]{4}-[0-9]{2}-[0-9]{2}):(?:daily|schedule|manual):[^:]+"
TERMINAL_OR_RESERVED=("reserved","sent","stopped")
STOP_REASONS=("disabled","configuration_unavailable")
def load(p): return json.loads(Path(p).read_text(encoding="utf-8"))
def save(p,x):
    p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
def stamp(v):
    d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
    if d.tzinfo is None: raise ValueError("Timezone required")
    return d.astimezone(timezone.utc)
def day(d):
    x=d.astimezone(TZ)
    return (x-timedelta(days=1) if x.hour<6 else x).date().isoformat()
def config(url):
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+/api/v1/ui-config",url): raise ValueError("Invalid endpoint")
    with urllib.request.urlopen(url,timeout=20) as f: data=f.read(1000001)
    if len(data)>1000000: raise ValueError("Oversize config")
    x=json.loads(data)
    if x.get("storage_available") is not True or x.get("runtime_configured") is not True: raise RuntimeError("Unverified live Admin config")
    v=(x.get("config") or {}).get("telegram_bot") or {}
    s=v.get("schedule") or {}; cats=v.get("sections") or {}
    if not isinstance(v,dict) or not isinstance(s,dict) or not isinstance(cats,dict): raise ValueError("Invalid configuration")
    if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d",str(s.get("time","08:15"))): raise ValueError("Invalid clock")
    if any(type(cats.get(k,False)) is not bool for k in SECTIONS): raise ValueError("Invalid categories")
    if type(v.get("max_per_section",0)) is not int or not 0<=v.get("max_per_section",0)<=1000: raise ValueError("Invalid limit")
    if v.get("layout","combined") not in ("combined","separate"): raise ValueError("Invalid layout")
    if not isinstance(s.get("weekdays",list(range(7))),list) or any(type(n) is not int or n not in range(7) for n in s.get("weekdays",list(range(7)))): raise ValueError("Invalid weekdays")
    for f in ("enabled","include_started","show_probability","show_odds","free_top_pick"):
        if type(v.get(f,False)) is not bool: raise ValueError("Invalid "+f)
    if type(s.get("enabled",False)) is not bool: raise ValueError("Invalid schedule enabled")
    for kind in SENDING_FIELDS:
        sending_enabled(v,kind)
    return v

def sending_enabled(cfg,kind):
    field=SENDING_FIELDS[kind]
    value=cfg.get(field,True)
    if type(value) is not bool:
        raise ValueError("Invalid "+field)
    return value

def _live_stop_reason(url,kind):
    try:
        return None if sending_enabled(config(url),kind) else "disabled"
    except (OSError,ValueError,TypeError,AttributeError,RuntimeError):
        return "configuration_unavailable"
def due(v,now):
    if not v.get("enabled") or not (any((v.get("sections") or {}).get(k) for k in SECTIONS) or v.get("free_top_pick",True)): return None
    r=v.get("manual_request") or {}
    if isinstance(r,dict) and re.fullmatch("[A-Za-z0-9_-]{8,80}",str(r.get("id",""))):
        age=(now-stamp(r.get("created_at"))).total_seconds()
        if 0<=age<=5400 and day(stamp(r["created_at"]))==day(now): return "manual:"+r["id"]
    s=v.get("schedule") or {};local=now.astimezone(TZ)
    if not s.get("enabled"): return None
    h,m=map(int,s.get("time","08:15").split(":"));planned=local.replace(hour=h,minute=m,second=0,microsecond=0)
    # Accept the prior local calendar day's late schedule after midnight.
    if planned>local:planned-=timedelta(days=1)
    if planned.weekday() not in s.get("weekdays",list(range(7))):return None
    if day(planned)==day(now) and 0<=(local-planned).total_seconds()<=5400: return "schedule:"+day(now)
    return None
def snapshot(dest):
    dest=Path(dest);dest.mkdir(parents=True,exist_ok=True)
    # Resolve both assets against one release listing. A partial download
    # must never borrow a missing file from an earlier polling attempt.
    with TemporaryDirectory(dir=dest) as attempt:
        subprocess.run(["gh", "release", "download", "tbt-predictions-v1",
                        "--repo", "BackstageTalks/tbt-data",
                        "--pattern", "_tbt_bundle_manifest.json",
                        "--pattern", "daily_offer_snapshot.json",
                        "--dir", attempt], check=True)
        m = (load(Path(attempt) / "_tbt_bundle_manifest.json").get("files") or {}).get("daily_offer_snapshot.json") or {}
        data = (Path(attempt) / "daily_offer_snapshot.json").read_bytes()
    if len(data)>12000000 or m.get("bytes")!=len(data) or hashlib.sha256(data).hexdigest()!=m.get("sha256"): raise RuntimeError("Verified snapshot digest mismatch")
    x=json.loads(data)
    if x.get("confirmed_only") is not True: raise RuntimeError("Unconfirmed offer")
    return x
def num(v):
    try: return float(v) if v is not None else None
    except (TypeError,ValueError): return None
NUMBER_EMOJIS=("1️⃣","2️⃣","3️⃣","4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟")
HEADER="🎾 BlinQ | Tennis Intelligence"
FOOTER="ℹ️ Analytical preview"
BRAND_LINK_TEXT="BlinQ Stat Engine"
BRAND_FOOTER="by " + BRAND_LINK_TEXT
BRAND_URL="https://agreeable-sky-011a7fe10.7.azurestaticapps.net/follow-the-data/"


def branded_footer(value=None):
    """Compact one-line standard footer; preserve other Admin disclaimers."""
    text=str(value or FOOTER).strip()
    for old in ("🧠 by BackstageTalks Data Engine", "by BackstageTalks Data Engine",
                BRAND_FOOTER):
        text=text.replace(old,"").strip()
    if text in ("ℹ️ Analytical preview only","ℹ️ Analytical preview"):
        return FOOTER+" "+BRAND_FOOTER
    return (text+"\n" if text else "")+BRAND_FOOTER


def telegram_link_entities(message):
    """Offsets are Telegram UTF-16 code units, not Python codepoints.

    Text entities are safer than interpolating player names into HTML parse mode.
    """
    pos=message.rfind(BRAND_FOOTER)
    if pos<0:
        return []
    start=pos+len("by ")
    return [{"type":"text_link",
             "offset":len(message[:start].encode("utf-16-le"))//2,
             "length":len(BRAND_LINK_TEXT.encode("utf-16-le"))//2,
             "url":BRAND_URL}]

def _selection_name(row):
    bet=row.get("betting") or {}
    sid=str(bet.get("selection_id") or row.get("selection_id") or row.get("winner_id") or "")
    for player in (row.get("player1") or {},row.get("player2") or {}):
        if str(player.get("id"))==sid and player.get("name"):
            return str(player["name"]).strip()
    return str(row.get("pick") or row.get("selection") or sid).strip()

def _compact_player_name(full):
    """Never render a generational suffix or an initial as the surname."""
    parts=str(full or "").strip().split()
    if not parts:
        return "—"
    suffixes={"jr", "junior", "sr", "senior", "ii", "iii", "iv", "v"}
    def bare(part):
        return part.strip(".,").casefold()
    if len(parts)>=2 and bare(parts[-1]) in suffixes:
        # The actual family name precedes the generation suffix.
        family=parts[-2]
        suffix="junior" if bare(parts[-1]) in {"jr", "junior"} else (
            "senior" if bare(parts[-1]) in {"sr", "senior"} else parts[-1])
        return family+" "+suffix
    if len(parts)>=2 and len(parts[-1].strip("."))==1:
        return parts[-2]+" "+parts[-1]
    return parts[-1]


def _name_map(rows):
    # Preserve compact surname-style Telegram names while disambiguating collisions.
    names=list(dict.fromkeys(_selection_name(row) for row in rows))
    surnames={}
    for full in names:
        surname=_compact_player_name(full)
        surnames.setdefault(surname.casefold(),[]).append(full)
    names_out={}
    for full in names:
        parts=full.split()
        surname=_compact_player_name(full)
        if len(surnames[surname.casefold()])>1 and len(parts)>1:
            initials="".join(item[:1].upper()+"." for item in parts[:-1])
            names_out[full]=initials+" "+surname
        else:
            names_out[full]=surname
    # Shared initials are ambiguous: keep complete names instead.
    used={}
    for full,display in names_out.items():
        used.setdefault(display.casefold(),[]).append(full)
    return {full:(full if len(used[display.casefold()])>1 else display)
            for full,display in names_out.items()}

def fmt(r,k,c,index=1,name_map=None,prefix_override=None):
    bet=r.get("betting") or {}
    selected=_selection_name(r)
    name=((name_map or {}).get(selected) or _compact_player_name(selected)) if selected else "—"
    time=stamp(r["scheduled_at"]).astimezone(TZ).strftime("%H:%M")
    if k=="aces":
        contract=str(r.get("price_contract") or "").lower()
        if contract=="player_total_ou":
            side=str(r.get("ou_side") or "").lower()
            market_line=num(r.get("market_line"))
            if side not in ("over","under") or market_line is None or market_line<0:
                raise ValueError("Incomplete confirmed ACES over/under contract")
            values=[f"{'O' if side == 'over' else 'U'} {market_line:.1f}"]
            # O/U probability and Most Aces confidence describe different outcomes.
            confidence=num(r.get("model_probability"))
        else:
            # The model predicts which player will hit the most aces;
            # its numeric count projection is not a bookmaker line.
            values=["najviac"]
            confidence=num(r.get("projection_confidence"))
        if confidence is not None:
            values.append(f"{(confidence*100 if abs(confidence)<=1 else confidence):.1f}%")
        # This is the selected player's expected ace count, not the bookmaker
        # O/U line and not the combined projection for both competitors.
        projection=num(r.get("projection"))
        if projection is not None and math.isfinite(projection) and projection>=0:
            values.append(f"≈{projection:.1f}")
    else:
        prob=num(bet.get("blinq_probability") or bet.get("model_probability") or r.get("blinq_probability") or r.get("probability"))
        values=[f"{(prob*100 if abs(prob)<=1 else prob):.1f}%" if prob is not None else "—"] if c.get("show_probability",True) else []
    odds=selected_ace_odds(r)[0] if k=="aces" else num(bet.get("odds") or r.get("odds"))
    if c.get("show_odds",True):
        values.append(f"{odds:.2f}" if odds is not None and odds>1 else "—")
    prefix=prefix_override or OFFER_ICONS[k]
    line=f"{prefix} | {name} | {time} | "+" | ".join(values)
    if k=="aces" and len(line)>44 and confidence is not None:
        # Keep the exact prediction and genuine odds readable on narrow phones.
        values=[item for item in values if item!=f"{(confidence*100 if abs(confidence)<=1 else confidence):.1f}%"]
        line=f"{prefix} | {name} | {time} | "+" | ".join(values)
    return line

def _local_player_aces_ou(row, *, legacy=False):
    """Local Aces Over threshold; newly created contracts keep >1 ace cushion.

    legacy=True reproduces the immutable v1 threshold for already frozen rows.
    No bookmaker quote, model count or previously issued contract is modified.
    """
    if (not isinstance(row,dict) or row.get("market")!="aces"
            or str(row.get("selection_id") or "") not in
            {str((row.get("player1") or {}).get("id") or ""),
             str((row.get("player2") or {}).get("id") or "")}):
        return None
    projection=num(row.get("projection"))
    if projection is None or not math.isfinite(projection) or projection<1.0:
        return None
    # This is explicitly a locally computed half-ace threshold. Never
    # represent it as a price or threshold offered by a bookmaker.
    line=(max(0.5,math.floor(projection-0.5)+0.5) if legacy
          else max(0.5,math.floor(projection-1.5-1e-9)+0.5))
    if projection<=line or (not legacy and projection-line<=1.0):
        return None
    return {**row,"price_contract":"player_total_ou",
            "market_line":line,"ou_side":"over",
            "local_ou_line_basis":("model_projection_half_ace_v1" if legacy
                                    else "model_projection_min_gt_1_ace_v2"),
            "price_status":"projection_only",
            "odds":None,"provider_id":None,
            "odds_source":None,"odds_bookmaker":None,
            "odds_contract_version":None,"model_probability":None}


def _eligible_local_player_aces_ou(row):
    basis=row.get("local_ou_line_basis") if isinstance(row,dict) else None
    if basis not in ("model_projection_half_ace_v1","model_projection_min_gt_1_ace_v2"):
        return False
    original={**row,"price_contract":"player_superiority",
              "market_line":None,"ou_side":None,
              "local_ou_line_basis":None}
    calculated=_local_player_aces_ou(original,legacy=(basis=="model_projection_half_ace_v1"))
    return (calculated is not None
            and num(row.get("market_line"))==num(calculated.get("market_line"))
            and str(row.get("ou_side"))=="over"
            and str(row.get("price_contract"))=="player_total_ou"
            and num(row.get("odds")) is None)


def select_groups(x,c,now):
    today=day(now)
    generated=stamp(x["generated_at"])
    # C-011: an early (05:00-06:00) generation is accepted only via the same
    # strictly validated prepared_offer_day rule as the member feed.
    if (x.get("betting_day")!=today or generated>now+timedelta(minutes=5)
            or (day(generated)!=today and not prepared_offer_fresh(x,today,generated,now=now))):
        raise RuntimeError("Wrong betting day")
    got={};seen=set()
    for k,key in SECTIONS.items():
        if not (c.get("sections") or {}).get(k) and not (k in ("top","aces") and c.get("free_top_pick",True)):
            continue
        source=_daily_rows(x) if k=='top' else (x.get(key) or [])
        if not isinstance(source,list):raise ValueError("Invalid confirmed offer section")
        rows=[]
        for r in source:
            if not isinstance(r,dict) or not r.get("event_id") or (k=="aces" and r.get("market")!="aces"):
                continue
            # Intraday appends are app-only (owner decision 2026-12-14): never
            # posted to Telegram and never part of the frozen morning contract.
            if r.get("publication_source")=="intraday":
                continue
            # New Telegram ESÁ: main-tour ATP/WTA only; historical receipts
            # remain immutable and are evaluated by the Results workflow.
            if k=="aces" and not main_tour_aces(r):
                continue
            # Fresh ACE bets require an exact, independently verified player O/U.
            # Preserve previously issued legacy rows only for immutable reissues.
            if (k=="aces" and c.get("aces_ou_only",True)
                    and not (r.get("price_contract")=="player_total_ou"
                             and (verified_ace_odds(r) is not None
                                  or _eligible_local_player_aces_ou(r)))):
                continue
            if not all(isinstance(r.get(p),dict) for p in ("player1","player2")):continue
            try:start=stamp(r["scheduled_at"])
            except (ValueError,KeyError,TypeError):continue
            if start.astimezone(TZ).date().isoformat()!=today or day(start)!=today:continue
            if not c.get("include_started",False) and start<=now:continue
            selector=str((r.get("betting") or {}).get("selection_id") or r.get("selection_id") or r.get("winner_id") or r.get("pick") or "")
            ident=(str(r["event_id"]),"aces" if k=="aces" else "match_winner",selector)
            if not selector or ident in seen:continue
            seen.add(ident);rows.append(r)
            # Every eligible bet is kept; Admin display limits never truncate Telegram.
        if rows:got[k]=rows
    return got

def verified_website_morning_parity(offer, readback, now):
    """Require the live website serving generation before early TG delivery.

    The signed private daily snapshot must carry the original deployed feed
    generation, which is distinct from the later confirmation timestamp.
    Section counts reject incomplete public boards.
    Never query providers or accept a stale, merely-HTTP-200 response.
    """
    if not isinstance(readback, dict) or readback.get("ok") is not True:
        raise ValueError("Website serving readback unavailable")
    today=day(now)
    if (readback.get("schema") != 1 or readback.get("ready") is not True
            or readback.get("stale") is not False
            or readback.get("betting_day") != today
            or not isinstance(offer.get("source_feed_generated_at"), str)
            or readback.get("generated_at") != offer.get("source_feed_generated_at")
            or offer.get("betting_day") != today
            or offer.get("confirmed_only") is not True):
        raise ValueError("Morning offer and website serving generation differ")
    counts=readback.get("visible_counts")
    if not isinstance(counts, dict):
        raise ValueError("Missing visible website category counts")
    selections=select_groups(offer, {"sections":{k:True for k in SECTIONS},
        "free_top_pick":True, "include_started":False,"max_per_section":0},now)
    if not selections:
        raise ValueError("No future confirmed morning picks")
    required={
        "top":("top_daily_picks","value_picks"),
        "value":("value_picks",),
        "aces":("ace_picks",),
    }
    for category, rows in selections.items():
        keys=required[category]
        if any(type(counts.get(k)) is not int or counts[k] < 0 for k in keys):
            raise ValueError("Invalid website section counts")
        if sum(counts[k] for k in keys) < len(rows):
            raise ValueError("Website is missing confirmed morning selections")
    from tbt.services.issued_authority import row_authority_key
    actual = readback.get("offer_authority_keys")
    if not isinstance(actual, dict):
        raise ValueError("Missing exact website issued contracts")
    # select_groups omits empty sections. TOP and VALUE are symmetric even
    # when Telegram has no rows; ACE is intentionally a narrower web subset.
    for category in SECTIONS:
        rows = selections.get(category, [])
        if category == "aces" and not rows:
            continue
        observed = actual.get(category)
        if not isinstance(observed, list) or any(not isinstance(k, str) for k in observed):
            raise ValueError("Invalid website issued contracts")
        expected = {row_authority_key(row, SECTIONS[category]) for row in rows}
        if not expected.issubset(set(observed)):
            raise ValueError("Website differs from exact issued morning contracts")
        # A subset-only check let 3 confirmed TOP rows pass while the web had 5.
        # ESÁ is narrower (verified player O/U only) than the full ace board.
        if category in ("top", "value") and set(observed) != expected:
            raise ValueError("Website has additional issued morning picks absent from Telegram")
    return {"betting_day":today,"eligible":sum(len(v) for v in selections.values()),
            "website_generation_verified":True}


def verify_prepared_site(confirmed, config_url, now):
    token = os.environ.get("BLINQ_LIVE_WORKER_TOKEN")
    if not token:
        raise RuntimeError("Existing worker credential required for exact morning readback")
    base = config_url.removesuffix("/api/v1/ui-config")
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+", base):
        raise ValueError("Invalid website origin")
    req = urllib.request.Request(base + "/api/v1/internal/serving-readback",
        headers={"X-Blinq-Worker-Token": token, "Cache-Control": "no-cache"})
    with urllib.request.urlopen(req, timeout=25) as response:
        body = response.read(200001)
    if len(body) > 200000:
        raise ValueError("Oversize website readback")
    return verified_website_morning_parity(confirmed, json.loads(body), now)



# The 17 November release predates this strict receipt fence. Never reinterpret
# historical sends or retroactively hide an already-published bet.
EXACT_DAILY_FENCE_FROM = "2026-11-18"


def verify_frozen_daily_offer(offer, ledger_state, now, *,
                              activation_day=EXACT_DAILY_FENCE_FROM):
    """Fail closed if an already reserved/sent TG offer differs from the board.

    Compare the *full pre-start eligible market offer at reservation time*, not
    a later future-only website view. Already-started picks are not new offers,
    and FREE previews are duplicates of the premium immutable selections.
    This is a read-only contract check, never a Telegram send or ledger writer.
    """
    active_day = day(now)
    if active_day < activation_day:
        return {"status": "legacy_day", "betting_day": active_day, "locked": False}
    if not isinstance(ledger_state, dict) or not isinstance(ledger_state.get("attempts"), dict):
        raise RuntimeError("Telegram ledger unavailable: cannot prove no post-send offer drift")
    batches = [
        (key, record) for key, record in ledger_state["attempts"].items()
        if isinstance(key, str) and key.startswith(active_day + ":")
        and isinstance(record, dict) and record.get("status") in ("reserved", "sent")
        and not key.startswith(active_day + ":repost:")
    ]
    if not batches:
        return {"status": "not_reserved", "betting_day": active_day, "locked": False}
    if len(batches) != 1:
        raise RuntimeError("Ambiguous multiple same-day Telegram offer reservations")
    _, record = batches[0]
    try:
        reserved_at = stamp(record["reserved_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise RuntimeError("Telegram offer freeze has no valid reservation clock") from exc
    if day(reserved_at) != active_day:
        raise RuntimeError("Telegram reservation day mismatch")
    rows = record.get("rows")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("Telegram reservation contains no frozen exact selections")
    if not isinstance(offer, dict) or offer.get("betting_day") != active_day:
        raise RuntimeError("Candidate and frozen Telegram betting days differ")
    # The confirmed snapshot may have been regenerated after the send. Use the
    # frozen reservation time to reconstruct *which rows could have been sent*.
    selection_view = {**offer, "generated_at": reserved_at.isoformat()}
    chosen = select_groups(
        selection_view,
        {"sections": {k: True for k in SECTIONS},
         "free_top_pick": False, "include_started": False,
         "max_per_section": 0},
        reserved_at,
    )
    counts = {}
    for category in SECTIONS:
        expected = [result_reference(row, category) for row in chosen.get(category, [])]
        frozen = [row for row in rows if isinstance(row, dict) and row.get("channel") == category]
        if len(expected) != len(frozen) or any(
            not _same_frozen_selection(
                current, original,
                legacy_winner_key_day=(active_day if offer.get("confirmed_only") is True else None))
            or current.get("scheduled_at") != original.get("scheduled_at")
            for current, original in zip(expected, frozen)
        ):
            raise RuntimeError(
                "Telegram exact offer freeze violation: " + category
                + " website/confirmed=" + str(len(expected))
                + " reserved/sent=" + str(len(frozen))
            )
        counts[category] = len(frozen)
    return {"status": "verified", "betting_day": active_day,
            "locked": True, "counts": counts}


def _free_aces_identity(row):
    """Freeze the exact O/U bet, not just a match that may carry two lines."""
    return [str(row["event_id"]),str(row.get("selection_id") or ""),
            str(row.get("ou_side") or ""),str(row.get("market_line") or "")]


def messages(x,c,now,free_event_id=None,free_aces_identity=None,
             include_free_aces=True,legacy_free_label=False):
    got=select_groups(x,c,now)
    if not got:return []
    today=day(now)
    date=now.astimezone(TZ).strftime("%d.%m.%Y")
    footer=branded_footer(c.get("footer"))
    outbound=[]
    # User-facing order: TOP -> Value -> Aces, without category headings.
    # 0 means ALL issued/eligible picks; never silently truncate the offer.
    # Telegram's 4096 character cap is handled by splitting the message.
    premium_groups=[(key,rows) for key,rows in got.items()
                    if (c.get("sections") or {}).get(key)]
    shown=[row for _,rows in premium_groups for row in rows]
    names=_name_map(shown)
    def lines(records):
        return "\n".join(fmt(row,key,c,i,names) for i,(key,row) in enumerate(records,1))
    def split_long_message(records):
        # If the complete published offer will not fit one Telegram message,
        # split at row boundaries; preserve original order and global numbering.
        base=[HEADER,f"📅 {date}"]
        chunks=[]
        current=[]
        for index,(key,row) in enumerate(records,1):
            line=fmt(row,key,c,index,names)
            candidate="\n\n".join(base+["\n".join(current+[line]),footer])
            if len(candidate.encode("utf-16-le"))//2>4096:
                if not current:
                    raise RuntimeError("A Telegram prediction row exceeds safe size")
                chunks.append("\n\n".join(base+["\n".join(current),footer]))
                current=[line]
                if len("\n\n".join(base+[line,footer]).encode("utf-16-le"))//2>4096:
                    raise RuntimeError("A Telegram prediction row exceeds safe size")
            else:
                current.append(line)
        if current:
            chunks.append("\n\n".join(base+["\n".join(current),footer]))
        return chunks

    if premium_groups:
        if c.get("layout","combined")=="separate":
            for key,rows in premium_groups:
                outbound.extend({"audience":"premium","text":message}
                                for message in split_long_message([(key,row) for row in rows]))
        else:
            records=[(key,row) for key,rows in premium_groups for row in rows]
            outbound.extend({"audience":"premium","text":message}
                            for message in split_long_message(records))
    if c.get("free_top_pick",True) and got.get("top"):
        # Stable deterministic pseudo-random selection by betting day.
        # A different action run on the same day cannot select another FREE pick.
        candidates=[row for row in got["top"] if str(row.get("event_id"))==str(free_event_id)] if free_event_id else got["top"]
        if not candidates: raise RuntimeError("Previously issued FREE TOP event is no longer in confirmed TOP; refusing changed FREE pick")
        winner=min(candidates,key=lambda r:hashlib.sha256(
            (today+"|"+str(r.get("event_id"))+"|"+str((r.get("betting") or {}).get("selection_id") or r.get("winner_id"))).encode("utf-8")).hexdigest())
        free_ace=None
        if include_free_aces:
            candidates=got.get("aces",[])
            if free_aces_identity is not None:
                candidates=[r for r in candidates if _free_aces_identity(r)==free_aces_identity]
                if not candidates:
                    raise RuntimeError("Frozen FREE ACES O/U is no longer an eligible confirmed bet")
            if candidates:
                free_ace=min(candidates,key=lambda r:hashlib.sha256(
                    (today+"|free-aces|"+json.dumps(_free_aces_identity(r))).encode("utf-8")).hexdigest())
        # Never publish a partial or unpriced two-pick FREE preview.
        # Legacy explicitly approved reposts keep their original one-TOP format.
        if not include_free_aces or free_ace is not None:
            prefix="🆓 FREE" if legacy_free_label else "🆓"
            free_lines=[fmt(winner,"top",c,1,prefix_override=prefix)]
            if free_ace is not None:
                free_lines.append(fmt(free_ace,"aces",c,2,prefix_override="🆓"))
            free="\n".join([f"📅 {date}",""]+free_lines)
            item={"audience":"free","text":"\n\n".join([HEADER,free,footer]),
                  "free_event_id":str(winner.get("event_id"))}
            if free_ace is not None:
                item["free_aces_identity"]=_free_aces_identity(free_ace)
            outbound.append(item)
    if any(len(item["text"].encode("utf-16-le"))//2>4096 for item in outbound):
        raise RuntimeError("Telegram message exceeds 4096 UTF-16 units")
    return outbound


def result_reference(row,section):
    """Immutable compact reference to a sendable and subsequently gradable pick."""
    betting=row.get("betting") or {}
    real_section={"top":"top_daily","value":"value","aces":"ace",
                  "free":"top_daily","free_aces":"ace"}[section]
    market="aces" if section in ("aces","free_aces") else "match_winner"
    selection=str(betting.get("selection_id") or row.get("selection_id") or row.get("winner_id") or "")
    pubs=[p for p in row.get("market_publications") or [] if isinstance(p,dict)
          and p.get("section")==real_section and str(p.get("market") or market)==market
          and str(p.get("selection_id") or p.get("winner_id") or "")==selection]
    pub=pubs[0] if len(pubs)==1 else {}
    if market=="aces":
        odds, verified_provider = selected_ace_odds(row, selection_id=selection)
        if row.get("price_contract") == "player_total_ou":
            if _eligible_local_player_aces_ou(row):
                # Separate immutable Telegram-only contract; no synthetic
                # provider / CDB publication or claim of externally quoted line.
                line=num(row["market_line"])
                pub={"publication_key":("local-aces-ou-v1:"
                      +str(row["event_id"])+":"+selection+":over:"+f"{line:.1f}"),
                     "market_line":line,"ou_side":"over"}
                verified_provider=False
            else:
                # The real contract must correspond to exactly one provider
                # publication, not a legacy player-superiority market.
                if len(pubs)!=1 or not pub.get("publication_key"):
                    raise RuntimeError("Confirmed player ACES O/U missing unique issued publication")
                if (str(pub.get("ou_side") or "").lower()!=str(row.get("ou_side") or "").lower()
                        or num(pub.get("market_line"))!=num(row.get("market_line"))):
                    raise RuntimeError("ACES O/U publication line or side mismatch")
    else:
        odds=num(pub.get("odds") or betting.get("odds") or row.get("odds"))
        verified_provider=False
    return {"event_id":str(row["event_id"]), "section":real_section,
            "channel":"free" if section=="free_aces" else section, "market":market, "selection_id":selection,
            "publication_key":str(pub.get("publication_key") or ""),
            "market_line":pub.get("market_line"),
            "projection_direction":str(pub.get("ou_side") or pub.get("projection_direction") or ""),
            "scheduled_at":str(row["scheduled_at"]),
            "name":_selection_name(row), "odds":odds if odds and odds>1 else None,
            "price_basis":PRICE_BASIS if market=="aces" and odds and not verified_provider else None,
            "projection":num(row.get("projection")) if market=="aces" else None}

def _same_frozen_selection(current, frozen, *, allow_aces_price_update=False,
                           legacy_winner_key_day=None):
    """No change to the sent bet; handle missing pre-issuance winner key only.

    A Telegram reservation can precede the final canonical market publication
    that assigns its deterministic key. Only that *exact* canonical key may be
    supplied by the confirmed private snapshot later. No price/selection/clock
    changes and no exception for ACE line/side contracts or existing keys.
    """
    for key in ("event_id","section","channel","market","selection_id",
                "market_line","projection_direction"):
        if str(current.get(key) or "")!=str(frozen.get(key) or ""):
            return False
    if str(current.get("publication_key") or "")!=str(frozen.get("publication_key") or ""):
        channel=str(frozen.get("channel") or "")
        section={"top":"top_daily","value":"value"}.get(channel)
        event=str(frozen.get("event_id") or "")
        selection=str(frozen.get("selection_id") or "")
        expected=(f"{section}:match_winner:{legacy_winner_key_day}:{event}:{selection}"
                  if section and legacy_winner_key_day and event and selection else "")
        if not (section and str(frozen.get("section") or "")==section
                and str(frozen.get("market") or "")=="match_winner"
                and not frozen.get("publication_key")
                and expected and str(current.get("publication_key") or "")==expected):
            return False
    if (allow_aces_price_update and frozen.get("channel")=="aces"
            and current.get("price_basis")==PRICE_BASIS):
        return (current.get("price_basis")==PRICE_BASIS
                and (num(current.get("odds")) or 0)>=1.60
                and (num(current.get("odds")) or 0)<=1.80)
    old_price=num(frozen.get("odds"));new_price=num(current.get("odds"))
    return (old_price is None and new_price is None) or (
        old_price is not None and new_price is not None
        and abs(old_price-new_price)<0.00001)

def _original_offer_only(confirmed, sent, now, *, allow_aces_price_update=False):
    """Make a reformat of the previously issued offer, never new model picks."""
    source=select_groups(confirmed,{"sections":{k:True for k in SECTIONS},
        "free_top_pick":True,"include_started":True,"max_per_section":0,
        "aces_ou_only":False},now)
    selected={key:[] for key in SECTIONS}
    used=set()
    for frozen in sent.get("rows") or []:
        section=frozen.get("channel")
        if section=="free":
            continue
        if section not in SECTIONS:
            raise RuntimeError("Unexpected original Telegram section")
        matches=[row for row in source.get(section,[])
                 if _same_frozen_selection(result_reference(row,section),frozen,
                       allow_aces_price_update=allow_aces_price_update)]
        if len(matches)!=1:
            raise RuntimeError("Original issued Telegram pick no longer matches a unique confirmed snapshot row")
        identity=(section,str(frozen["event_id"]),str(frozen["selection_id"]))
        if identity in used:
            raise RuntimeError("Duplicated frozen original identity")
        used.add(identity)
        selected[section].append(matches[0])
    if len(used)!=len([row for row in sent.get("rows") or [] if row.get("channel")!="free"]):
        raise RuntimeError("Frozen publication count mismatch")
    # Keep the original TOP set through the shared public selection helper.
    frozen_offer={**confirmed,"top_daily_picks":selected["top"],
                  "value_picks":selected["value"],"ace_picks":selected["aces"]}
    if _daily_rows(frozen_offer)!=selected["top"]:
        raise RuntimeError("Frozen original TOP no longer passes exact public TOP selection")
    return frozen_offer


def _reissue_with_verified_aces_ou(confirmed, sent, now):
    """Keep issued TOP/VALUE/FREE, replace obsolete superiority ACE bets with new O/U."""
    frozen_nonaces={"rows":[row for row in sent.get("rows") or []
                           if row.get("channel") != "aces"]}
    frozen=_original_offer_only(confirmed,frozen_nonaces,now)
    only_aces={"sections":{"top":False,"value":False,"aces":True},
               "free_top_pick":False,"include_started":False,
               "max_per_section":0,"aces_ou_only":True}
    # Keep the model's selected players. Prefer confirmed provider player O/U;
    # otherwise use BlinQ's separately sourced statistical O/U and local price.
    # Never transform old Most Aces bookmaker prices into a player total.
    source=select_groups(confirmed,{**only_aces,"aces_ou_only":False},now).get("aces",[])
    aces=[]
    for row in source:
        if row.get("price_contract")=="player_total_ou" and verified_ace_odds(row) is not None:
            aces.append(row)
        elif eligible_local_ace_projection(row):
            local=_local_player_aces_ou(row)
            if local is not None and _eligible_local_player_aces_ou(local):
                aces.append(local)
    if not aces:
        raise RuntimeError("No eligible player Aces O/U contract from confirmed BlinQ model or provider")
    return {**frozen,"ace_picks":aces}


def mark_sent(args):
    """Finalize full sends or an explicit switch stop, never an ambiguous send."""
    out=Path(args.output)
    ident=(out/"ready").read_text(encoding="utf-8").strip()
    state=load(out/"state.json")
    attempt=(state.get("attempts") or {}).get(ident) or (state.get("reposts") or {}).get(ident)
    receipt=load(out/"receipt.json")
    if not attempt or not isinstance(receipt,list):
        raise RuntimeError("Missing confirmed Telegram receipt")
    expected=load(out/"messages.json")
    if (not isinstance(expected,list) or not expected or
            not all(type(n) is int and n>0 for n in receipt)):
        raise RuntimeError("Invalid Telegram send receipt")
    stopped=out/"delivery-stopped.json"
    if stopped.exists():
        stop=load(stopped)
        if (not isinstance(stop,dict) or stop.get("id")!=ident or
                stop.get("reason") not in STOP_REASONS or len(receipt)>=len(expected) or
                attempt.get("status")!="reserved"):
            raise RuntimeError("Invalid stopped Telegram delivery")
        attempt.update(status="stopped",stop_reason=stop["reason"],
                       stopped_at=datetime.now(timezone.utc).isoformat(),message_ids=receipt)
        save(out/"state.json",state)
        print(json.dumps({"status":"stopped","reason":stop["reason"],"confirmed":len(receipt)}))
        return
    if len(receipt)!=len(expected):
        raise RuntimeError("Incomplete Telegram send receipt")
    attempt["status"]="sent"
    attempt["sent_at"]=datetime.now(timezone.utc).isoformat()
    attempt["message_ids"]=receipt
    save(out/"state.json",state)
    print(json.dumps({"status":"sent","id":ident,"confirmed":len(receipt)}))

def _daily_id(now):
    return day(now)+":daily:0620"

def queue_daily(a):
    """Durable, data-free send intent. Commit this ledger before waiting for data."""
    now=stamp(a.now) if a.now else datetime.now(timezone.utc)
    ident=_daily_id(now)
    reason=_live_stop_reason(a.config_url,"offer")
    if reason:
        print(json.dumps({"status":"skipped","reason":"offer_"+reason}))
        return
    state=load(a.state) if Path(a.state).is_file() else {"schema":1,"attempts":{}}
    attempts=state.setdefault("attempts",{})
    if not isinstance(attempts,dict):raise RuntimeError("Invalid state")
    # Never schedule another premium batch for a day already reserved or sent.
    if any(key.startswith(day(now)+":") and isinstance(value,dict)
           and value.get("status") in TERMINAL_OR_RESERVED
           for key,value in attempts.items()):
        print(json.dumps({"status":"skipped","reason":"already_reserved_or_sent","id":ident}))
        return
    if ident not in attempts:
        attempts[ident]={"status":"queued","queued_at":now.isoformat()}
        save(a.state,state)
    print(json.dumps({"status":"queued","id":ident}))

def prepare(a):
    now=stamp(a.now) if a.now else datetime.now(timezone.utc);v=config(a.config_url)
    repost=getattr(a,"preview_format",False)
    if not repost and not sending_enabled(v,"offer"):
        print(json.dumps({"status":"skipped","reason":"offer_disabled"}))
        return
    if getattr(a,"daily",False) or repost:
        # Explicit operator-approved issue; no mutation to Admin configuration.
        v={**v,"enabled":True,"sections":{k:True for k in SECTIONS},
           "layout":"combined","max_per_section":0,"free_top_pick":True}
        if repost:
            v["include_started"]=True  # Editing the exact morning offer, not new picks
        revision=getattr(a,"preview_revision","format-v2-no-ev")
        if not re.fullmatch(r"[A-Za-z0-9-]{8,48}",revision):
            raise ValueError("Invalid explicit preview revision")
        key="repost:"+revision if repost else "daily:0620"
    else:
        key=due(v,now)
    if not key:print('{"status":"skipped","reason":"not_due"}');return
    old=load(a.state) if Path(a.state).is_file() else {"schema":1,"attempts":{}}
    attempts=old.get("attempts")
    if not isinstance(attempts,dict):raise RuntimeError("Invalid state")
    ident=day(now)+":"+key
    reposts=old.get("reposts") or {}
    if not isinstance(reposts,dict):raise RuntimeError("Invalid repost ledger")
    if repost and ident in reposts:
        print('{"status":"skipped","reason":"repost_already_reserved_or_sent"}');return
    # A legacy Admin schedule, a manual request and the 06:20 daily job must
    # never independently publish the same betting day's offer.
    # Explicit, separately tracked operator-approved format reposts are exempt.
    if not repost and any(k!=ident and k.startswith(day(now)+":")
                       and isinstance(val,dict) and val.get("status") in TERMINAL_OR_RESERVED
                       for k,val in attempts.items()):
        print('{"status":"skipped","reason":"daily_offer_already_reserved"}');return
    if not repost and ident in attempts and attempts[ident].get("status")!="queued":
        print('{"status":"skipped","reason":"already_reserved"}');return
    previous=attempts.get(_daily_id(now)) if repost else None
    if repost and (not isinstance(previous,dict) or previous.get("status")!="sent"
                   or not previous.get("message_ids") or not previous.get("rows")):
        raise RuntimeError("No previously confirmed same-day Telegram delivery to reformat")
    out=Path(a.output)
    sticky=old.get("free_picks") if isinstance(old.get("free_picks"),dict) else {}
    sticky_aces=old.get("free_aces_picks") if isinstance(old.get("free_aces_picks"),dict) else {}
    confirmed=snapshot(out/"assets")
    if not repost and day(now) >= EXACT_DAILY_FENCE_FROM:
        # The signed private release is the final source. No public web
        # serving generation is required to authorize the Telegram offer.
        from telegram_publication_barrier import (
            verify_final_offer_snapshot, verify_live_publication_barrier,
        )
        print("Telegram final private offer:", json.dumps(
            verify_final_offer_snapshot(confirmed, now), sort_keys=True,
        ))
        print("Telegram final offer writer gate:", json.dumps(
            verify_live_publication_barrier(
                confirmed, token=os.getenv("BLINQ_GITHUB_ACTIONS_TOKEN"),
                repository=os.getenv("GITHUB_REPOSITORY"), now=now,
                final_offer_only=True,
            ), sort_keys=True,
        ))
    if getattr(a, "verify_site", False):
        # Validate THIS snapshot in the preparing job, not an earlier waiter snapshot.
        verify_prepared_site(confirmed, a.config_url, now)
    price_correction=repost and revision in ("aces-local-prices-20261101-v1","aces-standard-feed-20261101-v2")
    ace_ou_reissue=repost and revision=="aces-player-ou-20261102-v1"
    if ace_ou_reissue and day(now)!="2026-11-02":
        raise RuntimeError("Operator-approved ACE O/U revision expired")
    if ace_ou_reissue:
        confirmed=_reissue_with_verified_aces_ou(confirmed,previous,now)
    elif repost:
        confirmed=_original_offer_only(confirmed,previous,now,
            allow_aces_price_update=price_correction)
    # Reposts must not silently add a new FREE selection to historical receipts.
    issued_free_aces=not repost or any(
        r.get("channel")=="free" and r.get("market")=="aces"
        for r in previous.get("rows",[]))
    msg=messages(confirmed,v,now,free_event_id=sticky.get(day(now)),
                 free_aces_identity=sticky_aces.get(day(now)),
                 include_free_aces=issued_free_aces,
                 legacy_free_label=repost and not issued_free_aces)
    if not msg:print('{"status":"skipped","reason":"no_eligible_rows"}');return
    if repost and not ace_ou_reissue and len(msg)!=len(previous["message_ids"]):
        raise RuntimeError("Reformatted message count does not match original receipts")
    groups=select_groups(confirmed,v,now)
    sent_rows=[]
    for section,rows in groups.items():
        if not (v.get("sections") or {}).get(section):
            continue
        for row in rows:
            sent_rows.append(result_reference(row,section))
    free=next((item for item in msg if item.get("audience")=="free"),None)
    if free:
        top=next((row for row in groups.get("top",[]) if str(row.get("event_id"))==free["free_event_id"]),None)
        if top is None:raise RuntimeError("FREE pick missing from confirmed TOP")
        sent_rows.append(result_reference(top,"free"))
        if free.get("free_aces_identity") is not None:
            exact=[row for row in groups.get("aces",[])
                   if _free_aces_identity(row)==free["free_aces_identity"]]
            if len(exact)!=1:
                raise RuntimeError("FREE ESÁ missing unique confirmed ATP/WTA O/U")
            sent_rows.append(result_reference(exact[0],"free_aces"))
    if not sent_rows:raise RuntimeError("No exact Telegram rows to evaluate")
    if not repost:
        guard_telegram_starts(sent_rows, betting_day=day(now), now=now)
    if repost:
        original=previous["rows"]
        if ace_ou_reissue:
            preserved=[row for row in sent_rows if row.get("channel")!="aces"]
            frozen=[row for row in original if row.get("channel")!="aces"]
            if len(preserved)!=len(frozen) or any(
                    not _same_frozen_selection(new,old)
                    for new,old in zip(preserved,frozen)):
                raise RuntimeError("Reissue would change original TOP VALUE or FREE")
            if not any(row.get("channel")=="aces" and row.get("market_line") is not None
                       and row.get("projection_direction") in ("over","under")
                       for row in sent_rows):
                raise RuntimeError("Reissue has no exactly frozen player ACE O/U")
        elif len(sent_rows)!=len(original) or any(
                not _same_frozen_selection(now_row,old_row,
                    allow_aces_price_update=price_correction)
                for now_row,old_row in zip(sent_rows,original)):
            raise RuntimeError("Preview would change previously published picks")
    save(out/"messages.json",msg)
    slot=reposts if repost else attempts
    slot[ident]={"reserved_at":now.isoformat(),"status":"reserved",
                 "source_feed_generated_at":confirmed.get("source_feed_generated_at"),
                 "snapshot_sha256":hashlib.sha256(json.dumps(confirmed,sort_keys=True,separators=(",",":")).encode()).hexdigest(),
                 "rows":sent_rows if (not repost or ace_ou_reissue) else [],
                 "supersedes_daily":bool(ace_ou_reissue),
                 "sha256":hashlib.sha256(json.dumps(msg,ensure_ascii=False).encode()).hexdigest()}
    for item in msg:
        if item.get("audience")=="free" and item.get("free_event_id"):
            sticky[day(now)]=item["free_event_id"]
            if item.get("free_aces_identity") is not None:
                sticky_aces[day(now)]=item["free_aces_identity"]
    save(out/"state.json",{**old,"schema":1,
        "attempts":dict(list(attempts.items())[-100:]),
        "reposts":dict(list(reposts.items())[-30:]),
        "free_picks":dict(list(sticky.items())[-30:]),
        "free_aces_picks":dict(list(sticky_aces.items())[-30:])})
    (out/"ready").write_text(ident,encoding="utf-8")
    print(json.dumps({"status":"reserved","id":ident,"messages":len(msg)}))
def send(a):
    token=os.getenv("TGB");chat=os.getenv("TGCH")
    if not token or not chat:raise RuntimeError("Missing GH Secrets TGB or TGCH")
    if not (Path(a.output)/"ready").is_file():raise RuntimeError("Missing durable reservation")
    # Close the prepare -> Telegram API race: the reservation is already
    # persisted to the private git branch, so re-read the final signed release
    # and live exact website IDs immediately before the first sendMessage.
    raw_now=getattr(a,"now","")
    now=stamp(raw_now) if raw_now else datetime.now(timezone.utc)
    reserved_id=(Path(a.output)/"ready").read_text(encoding="utf-8").strip()
    # Result/reformat deliveries are not newly issued picks.
    is_new_offer = re.fullmatch(OFFER_RESERVATION,reserved_id)
    kind=("results" if re.fullmatch(r"results:\d{4}-\d{2}-\d{2}",reserved_id)
          else "offer" if is_new_offer or reserved_id.startswith("more-aces:") else None)
    receipts=[]
    out=Path(a.output)

    def should_stop():
        if not kind:
            return False  # Existing separately authorized historical paths.
        reason=_live_stop_reason(a.config_url,kind)
        if not reason:
            return False
        save(out/"receipt.json",receipts)
        save(out/"delivery-stopped.json",{"id":reserved_id,"reason":reason})
        print(json.dumps({"status":"stopped","reason":reason,"confirmed":len(receipts)}))
        return True

    if is_new_offer and is_new_offer[1] != day(now):
        raise RuntimeError("Telegram offer reservation belongs to a different day")
    reserved_rows = None
    if kind:
        frozen_state=load(out/"state.json")
        entry=(frozen_state.get("attempts") or {}).get(reserved_id) or {}
        if entry.get("status")!="reserved" or (out/"receipt.json").exists() or (out/"delivery-stopped.json").exists():
            raise RuntimeError("Telegram reservation cannot be replayed")
        if is_new_offer:
            reserved_rows = entry.get("rows")
            guard_telegram_starts(reserved_rows, betting_day=is_new_offer[1], now=now)
        if should_stop():
            return
    if (day(now)>=EXACT_DAILY_FENCE_FROM and reserved_id.startswith(day(now)+":")
            and ":repost:" not in reserved_id):
        current=snapshot(Path(a.output)/"final-check")
        from telegram_publication_barrier import (
            verify_final_offer_snapshot, verify_live_publication_barrier,
        )
        print("Telegram final private offer:", json.dumps(
            verify_final_offer_snapshot(current, now), sort_keys=True,
        ))
        print("Telegram final offer writer gate:", json.dumps(
            verify_live_publication_barrier(
                current,token=os.getenv("BLINQ_GITHUB_ACTIONS_TOKEN"),
                repository=os.getenv("GITHUB_REPOSITORY"),now=now,
                final_offer_only=True,
            ), sort_keys=True,
        ))
        # Do not allow a refresh of even non-premium snapshot metadata to
        # replace the exact asset that was reserved before Telegram calls.
        frozen=load(Path(a.output)/"state.json")
        reserved=(frozen.get("attempts") or {}).get(reserved_id) or {}
        digest=hashlib.sha256(json.dumps(
            current,sort_keys=True,separators=(",",":"),
        ).encode()).hexdigest()
        if digest != reserved.get("snapshot_sha256"):
            raise RuntimeError("Final Telegram snapshot changed after reservation")
        print("Telegram pre-send exact freeze:", json.dumps(
            verify_frozen_daily_offer(current,frozen,now), sort_keys=True,
        ))
    for item in load(out/"messages.json"):
        if not isinstance(item,dict) or item.get("audience") not in ("free","premium","elite"): raise RuntimeError("Invalid reserved recipient")
        destination=chat
        # Telegram text_link entities keep the visible footer compact and
        # clickable without untrusted player text passing through HTML parsing.
        body={"chat_id":destination,"text":item["text"],"disable_web_page_preview":"true"}
        entities=telegram_link_entities(item["text"])
        if entities:
            body["entities"]=json.dumps(entities,ensure_ascii=False)
        if should_stop():
            return
        if is_new_offer:
            send_at = stamp(raw_now) if raw_now else datetime.now(timezone.utc)
            guard_telegram_starts(reserved_rows, betting_day=is_new_offer[1], now=send_at)
        req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage",data=urllib.parse.urlencode(body).encode(),method="POST")
        try:
            with urllib.request.urlopen(req,timeout=30) as f: answer=json.loads(f.read(16384))
        except Exception as exc:
            raise RuntimeError("Telegram request failed (credentials redacted): "+exc.__class__.__name__) from None
        if not answer.get("ok") or not (answer.get("result") or {}).get("message_id"):raise RuntimeError("Telegram send not confirmed")
        message_id=int(answer["result"]["message_id"])
        receipts.append(message_id)
        save(Path(a.output)/"receipt.json",receipts)
        print("Telegram accepted message_id="+str(message_id))
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("action",choices=["prepare","queue-daily","send","mark-sent"])
    p.add_argument("--config-url",default="https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/ui-config")
    p.add_argument("--state",default="ops/telegram-bot-state.json");p.add_argument("--output",default="/tmp/blinq-telegram");p.add_argument("--now",default="")
    p.add_argument("--daily",action="store_true",help="Operator-approved full daily offer")
    p.add_argument("--verify-site",action="store_true",help="Recheck exact prepared generation and issued contracts before reservation")
    p.add_argument("--preview-format",action="store_true",help="One-time repost of exact sent offer with updated presentation")
    p.add_argument("--preview-revision",default="format-v2-no-ev",help="Stable unique operator-approved repost revision")
    a=p.parse_args();{"prepare":prepare,"queue-daily":queue_daily,"send":send,"mark-sent":mark_sent}[a.action](a)
