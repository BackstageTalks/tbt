"""Only expose weather that was available by the prediction decision."""
from datetime import datetime, timezone
import math


def forecast_features(row, start, cutoff):
    if not isinstance(row, dict) or row.get("status") != "forecast":
        return {}
    try:
        issued=datetime.fromisoformat(row["issued_at"] if row.get("source")=="open-meteo-previous-runs" else row["fetched_at"])
        valid=datetime.fromisoformat(row["hour"]+"+00:00")
    except (KeyError,TypeError,ValueError):
        return {}
    if (row.get("source") not in ("open-meteo-previous-runs","open-meteo-forecast")
            or not issued.tzinfo or not cutoff.tzinfo or not start.tzinfo
            or issued>cutoff or issued>=start or valid!=start.astimezone(timezone.utc).replace(minute=0,second=0,microsecond=0)):
        return {}
    return {k:row[k] for k in ("temperature_c","relative_humidity_pct","wind_speed_kmh","wind_gusts_kmh","precipitation_mm","rain_probability")
            if type(row.get(k)) in (int,float) and math.isfinite(row[k])}
