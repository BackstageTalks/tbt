"""Short-lived TTBT display cache, isolated from the tennis feed and CDB."""
from datetime import datetime, timezone
from math import isfinite
from zoneinfo import ZoneInfo
import json

TZ = ZoneInfo("Europe/Bratislava")
ISSUER = "https://token.actions.githubusercontent.com"
AUDIENCE = "blinq-tt-board-v1"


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
    if set(board) != {"day","items","generated"} or board["day"] != now.astimezone(TZ).date().isoformat():
        raise ValueError("day")
    stamp = datetime.fromisoformat(board["generated"])
    if stamp.tzinfo is None or stamp > now or not isinstance(board["items"],list) or len(board["items"])>5:
        raise ValueError("snapshot")
    for n,r in enumerate(board["items"],1):
        if set(r)!={"start","players","side","probability","price","book","rank","observed","score"}:
            raise ValueError("fields")
        start = datetime.fromisoformat(r["start"])
        seen = datetime.fromisoformat(r["observed"])
        if (start.tzinfo is None or seen.tzinfo is None or start.astimezone(TZ).date().isoformat()!=board["day"]
            or not seen<start or seen>stamp or r["rank"]!=n or r["side"] not in (0,1)
            or not isinstance(r["players"],list) or len(r["players"])!=2
            or not all(isinstance(p,str) and 0<len(p)<=100 for p in r["players"])
            or not .5<=r["probability"]<=1 or not isfinite(r["price"]) or r["price"]<1.5
            or r["book"] not in ("Niké SK","Fortuna SK","Tipsport SK")
            or (r["score"] is not None and sorted(r["score"]) not in ([0,3],[1,3],[2,3]))):
            raise ValueError("row")
    return board


def snapshot(incoming=None):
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
        elif datetime.fromisoformat(old["generated"]) < datetime.fromisoformat(incoming["generated"]):
            blob.upload_blob(json.dumps(incoming).encode(),overwrite=True,etag=stream.properties.etag,
                             match_condition=MatchConditions.IfNotModified)
        return snapshot()
    if old is None or old["day"]!=now.astimezone(TZ).date().isoformat():
        return {"items":[]}
    return validate(old,now)
