"""Private runtime evidence only. No schedule/poll time is an actual kickoff."""
from datetime import datetime, timezone, timedelta
import re

_FIELDS = ('event_id', 'player1_id', 'player2_id', 'tournament_id', 'season_id')
_ID = re.compile(r'[A-Za-z0-9_.:-]{1,64}\Z')

def _id(v):
    if isinstance(v, bool) or not isinstance(v, (int,str)):
        return ''
    v = str(v).strip()
    return v if _ID.fullmatch(v) else ''

def aware(v):
    if not isinstance(v,str): return None
    try:
        t=datetime.fromisoformat(v.replace('Z','+00:00'))
        return t.astimezone(timezone.utc) if t.tzinfo is not None else None
    except (ValueError,TypeError,OverflowError): return None

def _epoch(v):
    if isinstance(v,bool) or not (type(v) in (int,float) or isinstance(v,str) and v.isdigit()): return None
    try:
        v=float(v); return datetime.fromtimestamp(v/1000 if v>1e12 else v,timezone.utc)
    except (ValueError,OverflowError,OSError): return None

def explicit(event):
    """Return (present, timestamp). Malformed or disagreeing aliases fail closed."""
    vals=[]
    for key,parser in (('actualStartTimestamp',_epoch),('actual_started_at',aware)):
        if key in event and event[key] not in (None,''):
            vals.append(parser(event[key]))
    return bool(vals), vals[0] if vals and all(v is not None and v==vals[0] for v in vals) else None

def _obj(v): return v if isinstance(v,dict) else {}

def _same_ids(*values):
    ids=[_id(v) for v in values if v not in (None,'')]
    return ids[0] if ids and all(i and i==ids[0] for i in ids) else ''

def identity(row,event):
    eid=_same_ids(event.get('id'),event.get('eventId'),event.get('event_id'))
    rid=_same_ids(row.get('event_id'),row.get('id'),row.get('match_id'))
    p=sorted((_id(_obj(row.get('player1')).get('id')),_id(_obj(row.get('player2')).get('id'))))
    e=sorted((_id(_obj(event.get('homeTeam')).get('id')),_id(_obj(event.get('awayTeam')).get('id'))))
    tournament=_same_ids(event.get('tournamentId'),_obj(event.get('tournament')).get('id'))
    # Native season/edition is required; never infer it from a reused tournament name/ID.
    season=_same_ids(event.get('seasonId'),event.get('seasonid'),_obj(event.get('season')).get('id'))
    rs=_same_ids(row.get('season_id'),row.get('seasonId'))
    schedule=aware(row.get('scheduled_at') or row.get('date'))
    schedules=[]
    for k in ('startTimestamp','startTime','scheduledAt','scheduled_at'):
        if event.get(k) not in (None,''):
            v=event[k]; schedules.append(_epoch(v) if type(v) in (int,float) or isinstance(v,str) and v.isdigit() else aware(v))
    if not eid or eid!=rid or p!=e or not p[0] or p[0]==p[1] or not tournament or tournament!=_id(row.get('tournament_id')) or not season or (rs and rs!=season) or not schedule or not schedules or any(v!=schedule for v in schedules): return None
    return dict(event_id=eid,player1_id=p[0],player2_id=p[1],tournament_id=tournament,season_id=season,scheduled_at=schedule.isoformat())

def sanitize(eid, receipt, now):
    if not isinstance(receipt,dict) or not _id(eid) or now.tzinfo is None: return None
    if receipt.get('status')=='conflict' and receipt.get('event_id')==eid:
        return {'event_id':eid,'status':'conflict'}
    if receipt.get('status')!='verified_explicit' or receipt.get('source')!='tennis_api_pro': return None
    if any(not _id(receipt.get(k)) for k in _FIELDS) or receipt['event_id']!=eid or receipt['player1_id']>=receipt['player2_id']: return None
    scheduled=aware(receipt.get('scheduled_at')); actual=aware(receipt.get('actual_started_at')); observed=aware(receipt.get('observed_at'))
    if not scheduled or not actual or not observed or not scheduled-timedelta(hours=24)<=actual<=observed<=now or actual>scheduled+timedelta(days=2): return None
    return {**{k:receipt[k] for k in _FIELDS},'scheduled_at':scheduled.isoformat(),'actual_started_at':actual.isoformat(),'observed_at':observed.isoformat(),'status':'verified_explicit','source':'tennis_api_pro'}

def update(receipts,row,event,now):
    eid=_id(row.get('event_id') or row.get('id') or row.get('match_id'))
    if not eid: return
    prior=receipts.get(eid); present,actual=explicit(event); ident=identity(row,event)
    if prior and prior.get('status')=='conflict': return
    def quarantine(): receipts[eid]={'event_id':eid,'status':'conflict'}
    if not ident or (prior and any(prior.get(k)!=v for k,v in ident.items())):
        if prior or present: quarantine()
        return
    if not present: return  # same confirmed identity, later omission preserves first receipt
    state=str(_obj(event.get('status')).get('type') or event.get('status') or '').strip().lower()
    if state not in ('inprogress','in progress','live','started','finished','ended','completed','retired') or actual is None:
        quarantine(); return
    candidate=sanitize(eid,{**ident,'actual_started_at':actual.isoformat(),'observed_at':now.isoformat(),'status':'verified_explicit','source':'tennis_api_pro'},now)
    if candidate is None or prior and prior.get('actual_started_at')!=candidate.get('actual_started_at'):
        quarantine();return
    if prior is None: receipts[eid]=candidate


def clean_map(raw,now,tracked=None):
    if not isinstance(raw,dict):return {}
    return {eid:clean for eid,r in raw.items() if isinstance(eid,str) and (tracked is None or eid in tracked) and (clean:=sanitize(eid,r,now)) is not None}
