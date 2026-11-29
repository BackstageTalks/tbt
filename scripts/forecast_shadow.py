"""Frozen hourly Open-Meteo forecasts, independent of the canonical writer."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
from urllib.parse import urlencode
from urllib.request import urlopen

from build_tournament_venue_master import _tournament_key

FIELDS = {"temperature_2m":"temperature_c","relative_humidity_2m":"relative_humidity_pct",
          "wind_speed_10m":"wind_speed_kmh","wind_gusts_10m":"wind_gusts_kmh",
          "precipitation":"precipitation_mm","precipitation_probability":"rain_probability"}


def location(match, tournaments, venues):
    tournament = tournaments.get(_tournament_key(match), {})
    if match.indoor is True or match.surface == "indoor_hard":
        return "indoor", None
    settings = tournament.get("indoor_values", [])
    if match.indoor is None and settings == [True]:
        return "indoor", None
    if match.indoor is not False and settings != [False]:
        return "unknown", None
    keys = tournament.get("venue_keys", [])
    venue = venues.get(keys[0], {}) if len(keys)==1 else {}
    if not venue.get("city") or not venue.get("country_code") or any(
        type(venue.get(k)) not in (int,float) or not math.isfinite(venue[k]) for k in ("latitude","longitude")):
        return "unknown", None
    return "outdoor", venue


def fetch(venue, hour):
    params = dict(latitude=venue["latitude"],longitude=venue["longitude"],hourly=",".join(FIELDS),
                  timezone="GMT",start_date=hour[:10],end_date=hour[:10])
    with urlopen("https://api.open-meteo.com/v1/forecast?"+urlencode(params),timeout=12) as resp:
        data=json.load(resp)["hourly"]
    idx=data["time"].index(hour)
    return {name:data[key][idx] for key,name in FIELDS.items()}


def capture(match, tournaments, venues, store, clock, fetcher=fetch):
    start=match.scheduled_at.astimezone(timezone.utc)
    now=clock()
    if now>=start:
        return None
    status, venue=location(match,tournaments,venues)
    if status!="outdoor":
        return {"status":status}
    hour=start.strftime("%Y-%m-%dT%H:00")
    key="cities/"+sha256(json.dumps([venue[k] for k in ("city","country_code","latitude","longitude")]+[hour]).encode()).hexdigest()
    saved=store.read(key)
    if saved is None:
        if not store.reserve(now.date().isoformat()):
            return None
        values=fetcher(venue,hour)
        fetched=clock()
        if fetched>=start:
            return None
        saved=store.freeze(key,dict(status="forecast",source="open-meteo-forecast",hour=hour,
                                    fetched_at=fetched.isoformat(),**values))
    if datetime.fromisoformat(saved["fetched_at"])>=start:
        return None
    return saved


class ForecastStore:
    def __init__(self):
        import os
        from azure.storage.blob import BlobServiceClient
        from azure.core.exceptions import ResourceExistsError
        service=BlobServiceClient.from_connection_string(os.environ["BLINQ_MEDIA_STORAGE_CONNECTION_STRING"])
        self.container=service.get_container_client("point-model-shadow")
        try:
            self.container.create_container()
        except ResourceExistsError:
            pass

    def blob(self,key):
        return self.container.get_blob_client("weather-v1/"+key+".json")

    def read(self,key):
        from azure.core.exceptions import ResourceNotFoundError
        try:
            return json.loads(self.blob(key).download_blob().readall())
        except ResourceNotFoundError:
            return None

    def freeze(self,key,value):
        from azure.core.exceptions import ResourceExistsError
        try:
            self.blob(key).upload_blob(json.dumps(value,allow_nan=False),overwrite=False)
            return value
        except ResourceExistsError:
            return self.read(key)

    def reserve(self,day):
        from azure.core import MatchConditions
        from azure.core.exceptions import ResourceExistsError, ResourceModifiedError, ResourceNotFoundError
        blob=self.blob("quota/"+day)
        for _ in range(8):
            try:
                try:
                    stream=blob.download_blob()
                except ResourceNotFoundError:
                    blob.upload_blob("1",overwrite=False)
                    return True
                count=int(stream.readall())
                if count>=500:
                    return False
                blob.upload_blob(str(count+1),overwrite=True,etag=stream.properties.etag,
                                 match_condition=MatchConditions.IfNotModified)
                return True
            except (ResourceExistsError,ResourceModifiedError):
                continue
        return False


def morning(upcoming, predictions, history):
    from build_tournament_venue_master import build
    from pathlib import Path
    from zoneinfo import ZoneInfo
    import os
    base=Path(os.getenv("BLINQ_VENUE_MASTER_DIR",".cache/tbt/production"))
    if all((base/f).is_file() for f in ("tournament_master.json","venue_master.json")):
        ts=json.loads((base/"tournament_master.json").read_bytes())["tournaments"]
        vs=json.loads((base/"venue_master.json").read_bytes())["venues"]
    else:
        ts,vs,_=build(history)
    tournaments={r["tournament_key"]:r for r in ts}
    venues={r["venue_key"]:r for r in vs}
    ids={r.get("id") for r in predictions}
    now=lambda:datetime.now(timezone.utc)
    store=ForecastStore()
    cards={}
    today=now().astimezone(ZoneInfo("Europe/Bratislava")).date()
    for m in upcoming:
        if m.match_id not in ids or m.scheduled_at.astimezone(ZoneInfo("Europe/Bratislava")).date()!=today:
            continue
        try:
            value=capture(m,tournaments,venues,store,now)
            if value and value["status"]!="unknown":
                cards[m.match_id]=store.freeze("matches/"+sha256((m.match_id+m.scheduled_at.isoformat()).encode()).hexdigest(),value)
        except (OSError,ValueError,KeyError):
            continue
    return cards
