"""Private prospective identity proof. No historical reconstruction or provider I/O."""
from collections import Counter
import hashlib
import json
import re
from datetime import datetime, timezone
from tbt.services.actual_start_receipts import row_identity, aware
from issued_replay_evidence import frozen_snapshot


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()


class _Incomplete(ValueError):
    """Only static codes may leave the private archive boundary."""


def freeze_at_confirmation(row,pub,*,confirmed_at,source_manifest_sha256):
    if not pub.get("issued_snapshot"):
        raise _Incomplete("issued_snapshot")
    if not pub.get("prepared_snapshot"):
        raise _Incomplete("prepared_snapshot")
    proof=frozen_snapshot(row,pub)
    if not proof:
        raise _Incomplete("snapshot_mismatch")
    if (not isinstance(confirmed_at,datetime) or confirmed_at.tzinfo is None
            or aware(pub.get('issued_at')) != confirmed_at or not isinstance(source_manifest_sha256,str)
            or not re.fullmatch(r'[a-f0-9]{64}',source_manifest_sha256)):
        raise _Incomplete("confirmation_time_or_manifest")
    if not isinstance(pub.get("publication_key"), str) or not pub["publication_key"]:
        raise _Incomplete("publication_key")
    players=proof.get('players') or {}
    identity=row_identity(dict(event_id=proof.get('event_id'),player1=players.get('player1'),player2=players.get('player2'),tournament_id=proof.get('tournament_id'),season_id=proof.get('season_id'),scheduled_at=proof.get('scheduled_at'),tournamentId=proof.get('tournamentId'),seasonId=proof.get('seasonId'),date=proof.get('date')))
    if not identity:
        for field, alias in (("event_id", "event_id"), ("scheduled_at", "date"),
                             ("tournament_id", "tournamentId"), ("season_id", "seasonId")):
            if proof.get(field) in (None, "") and proof.get(alias) in (None, ""):
                raise _Incomplete(field)
        for side in ("player1", "player2"):
            if not isinstance(players.get(side), dict) or players[side].get("id") in (None, ""):
                raise _Incomplete(side + "_id")
        raise _Incomplete("identity_conflict")
    confirmation={'schema':1,'source':'deployed_card_prepared_reverified','issued_at':pub.get('issued_at'),'prepared_sha256':digest(pub.get('prepared_snapshot'))}
    if pub.get('clv_confirmation_witness')!=confirmation:
        raise _Incomplete("confirmation_witness")
    key=pub.get('publication_key')
    return {'schema':1,'source':'confirmed_publication','publication_hash':hashlib.sha256(key.encode()).hexdigest(),'issued_at':pub['issued_at'],'snapshot_sha256':digest(proof),'identity':identity,'source_manifest_sha256':source_manifest_sha256}


class IssuedIdentityEvidence:
    """Caller independently verifies private archive provenance and pin before read."""
    def __init__(self, raw, *, sha256, private_commit):
        if not re.fullmatch(r'[a-f0-9]{40}',private_commit or '') or hashlib.sha256(raw).hexdigest()!=sha256:
            raise ValueError('sidecar pin mismatch')
        if len(raw)>16*1024*1024:
            raise ValueError('sidecar size')
        def unique(pairs):
            obj={}
            for key,val in pairs:
                if key in obj: raise ValueError('duplicate key')
                obj[key]=val
            return obj
        records=json.loads(raw,object_pairs_hook=unique)
        if not isinstance(records,list): raise ValueError('sidecar schema')
        self.records={}
        for record in records:
            if not isinstance(record,dict) or set(record)!={'schema','source','publication_hash','issued_at','snapshot_sha256','identity','source_manifest_sha256'} or record['schema']!=1 or record['source']!='confirmed_publication':
                raise ValueError('sidecar record')
            if any(not isinstance(record[k],str) or not re.fullmatch(r'[a-f0-9]{64}',record[k]) for k in ('publication_hash','snapshot_sha256','source_manifest_sha256')) or not aware(record['issued_at']) or not isinstance(record['identity'],dict):
                raise ValueError('sidecar fields')
            key=record['publication_hash']
            if key in self.records: raise ValueError('duplicate publication')
            self.records[key]=record
    def verified(self,row,pub,proof):
        key=pub.get('publication_key')
        if not isinstance(key,str) or not key:return False
        stored=self.records.get(hashlib.sha256(key.encode()).hexdigest())
        if not stored:return False
        try:
            expected=freeze_at_confirmation(row,pub,confirmed_at=aware(pub['issued_at']),source_manifest_sha256=stored['source_manifest_sha256'])
            return stored==expected and stored['snapshot_sha256']==digest(proof)
        except (ValueError,TypeError,KeyError):
            return False


def archive_confirmed_new(rows, *, confirmed_at, source_manifest_sha256, ledger_readback, authority_readback, repository, check_private, put_new, remote_sha):
    if (repository!='BackstageTalks/tbt-data' or ledger_readback is not True or authority_readback is not True
            or not isinstance(confirmed_at,datetime) or confirmed_at.tzinfo is None):
        raise ValueError('confirmation authority unavailable')
    records=[];seen=set();reasons=Counter()
    for row in rows:
        for pub in row.get('market_publications') or []:
            if pub.get('publication_status')!='published' or aware(pub.get('issued_at'))!=confirmed_at:
                continue
            try:
                record=freeze_at_confirmation(row,pub,confirmed_at=confirmed_at,source_manifest_sha256=source_manifest_sha256)
            except _Incomplete as exc:
                reasons[exc.args[0]] += 1
                continue
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                reasons["invalid_record"] += 1
                continue
            if record['publication_hash'] in seen: raise ValueError('duplicate issuance')
            seen.add(record['publication_hash']);records.append(record)
    result = {"archived": len(records), "incomplete": sum(reasons.values())}
    if reasons:
        result["incomplete_reasons"] = dict(reasons)
    if not records:
        return result
    if check_private() is not True:raise ValueError('private destination unverified')
    raw=json.dumps(sorted(records,key=lambda r:r['publication_hash']),sort_keys=True,separators=(',',':'),allow_nan=False).encode()
    if len(raw)>1024*1024:raise ValueError('sidecar capture bound')
    sha=hashlib.sha256(raw).hexdigest()
    when=confirmed_at.astimezone(timezone.utc)
    path=f'data/odds-snapshot/v1/clv/issued-identity/v1/{when:%Y/%m/%d/%H%M%S%f}-{sha}.json'
    expected=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest()
    put_new(repository,path,raw)
    persisted=remote_sha(repository,path)
    if persisted.returncode or persisted.stdout.strip()!=expected:raise ValueError('sidecar readback mismatch')
    return {**result, "readback_verified": True}
