from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from forecast_shadow import capture
from tbt.models.forecast_features import forecast_features

NOW=datetime(2026,10,1,tzinfo=timezone.utc)
START=NOW+timedelta(hours=2)

class Store(dict):
    calls=0
    def reserve(self,day):
        self.calls+=1
        return True
    def read(self,k):return self.get(k)
    def freeze(self,k,v):return self.setdefault(k,v)


def test_indoor_missing_city_cache():
    match=SimpleNamespace(indoor=True,surface="hard",tournament_id="5",tour="atp",scheduled_at=START)
    store=Store()
    fetch=lambda *_:{"temperature_c":16,"wind_speed_kmh":13}
    ts={"atp:id:5":{"venue_keys":["v"]}}
    vs={"v":{"city":"Nice","country_code":"FR","latitude":44.0,"longitude":7.0}}
    assert capture(match,ts,vs,store,lambda:NOW,fetch)["status"]=="indoor"
    match.indoor=False
    assert capture(match,ts,{},store,lambda:NOW,fetch)["status"]=="unknown"
    assert store.calls==0
    one=capture(match,ts,vs,store,lambda:NOW,fetch)
    assert capture(match,ts,vs,store,lambda:NOW,fetch)==one and store.calls==1
    assert forecast_features(one,START,NOW)["temperature_c"]==16
    assert not forecast_features(dict(one,fetched_at=START.isoformat()),START,NOW)
    assert not forecast_features(dict(one,source="reanalysis"),START,NOW)
    assert not forecast_features(dict(one,source="open-meteo-previous-runs",issued_at=(NOW+timedelta(minutes=1)).isoformat()),START,NOW)
