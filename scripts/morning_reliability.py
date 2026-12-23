"""Morning publication checks. All times use the Bratislava business calendar."""
from datetime import datetime
from zoneinfo import ZoneInfo
import json
import os
from urllib.request import Request, urlopen

ZONE = ZoneInfo("Europe/Bratislava")
PICKS = {"top_daily_picks": "TOP", "value_picks": "VALUE", "prime_picks": "LOCKS",
         "ace_picks": "esá", "sg_picks": "SETY a GEMY", "doubles_picks": "štvorhry"}


def alarm_reason(readback, day):
    if readback.get("betting_day") != day or readback.get("stale") is not False:
        return "chýba čerstvý feed pre dnešný deň"
    if readback.get("ready") is not True:
        return "dnešný feed nie je pripravený"
    counts = readback.get("visible_counts")
    markets = (("top_daily_picks", "top"), ("value_picks", "value"))
    if not isinstance(counts, dict) or not all(
        type(counts.get(k)) is int and counts[k] >= 0 for k in ("upcoming", *PICKS)
    ):
        return "neúplné počty v dnešnom feede"
    if not counts["upcoming"]:
        return "dnešný feed je čerstvý, ale nemá žiadny zápas"
    if not any(counts[k] for k, _ in markets):
        return None  # Published. Zero TOP and VALUE is a valid result of the filters.
    authority = readback.get("offer_authority_keys") or {}
    for key, section in markets:
        keys = authority.get(section)
        if counts[key] and isinstance(keys, list) and any(
            isinstance(item, str) and item.strip() for item in keys
        ):
            return None
    return "chýba potvrdenie vydania pre viditeľnú sekciu TOP alebo VALUE"


def alarm():
    day = datetime.now(ZONE).date().isoformat()
    try:
        req = Request(os.environ["PUBLIC_BASE"].rstrip("/") + "/api/v1/internal/serving-readback",
                      headers={"X-Blinq-Worker-Token": os.environ["WORKER_TOKEN"], "Cache-Control": "no-cache"})
        with urlopen(req, timeout=15) as result:
            readback = json.load(result)
            reason = alarm_reason(readback, day)
            if reason is None:
                counts = readback["visible_counts"]
                summary = ", ".join(f"{name} {counts[key]}" for key, name in PICKS.items())
                level = "notice" if any(counts[key] for key in PICKS) else "warning"
                print(f"::{level} title=BlinQ 06:30::{day}: ponuka vyšla ({summary})")
                return
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        reason = "publikovaný feed sa nepodarilo overiť"
    # Alarm = failed workflow run. GitHub e-mails the owner about failed
    # scheduled runs (Settings → Notifications → Actions), no extra secrets.
    print(f"::error title=BlinQ 06:30 alarm::{day}: {reason}")
    raise SystemExit(f"BlinQ 06:30 — {day}: {reason}")

if __name__ == "__main__":
    alarm()
