"""Read-only prerequisite for nightly PropLine collection, outside its shared lock."""
from datetime import datetime, timedelta, timezone
import time
from zoneinfo import ZoneInfo

from stage_aces_offer_cdb import load_cdb_report, stage

LOCAL = ZoneInfo("Europe/Bratislava")


def wait_for_archive(*, clock=lambda: datetime.now(timezone.utc), read=load_cdb_report,
                     sleep=time.sleep, attempts=31):
    start = clock()
    day = (start.date() + timedelta(days=1)).isoformat()
    for attempt in range(attempts):
        now = clock()
        if (now.date() != start.date() or (now.hour, now.minute) >= (23, 55)
                or (now.date() == now.astimezone(LOCAL).date()
                    and now.astimezone(LOCAL).hour < 23)):
            raise RuntimeError("Outside evening archive window")
        report, status = read(day=day, now=now)
        if status == "cdb_verified" and report:
            captured = datetime.fromisoformat(report["captured_at"].replace("Z", "+00:00"))
            local = captured.astimezone(LOCAL)
            if (captured.astimezone(timezone.utc).date() == start.date()
                    and (local.date() > start.date() or local.hour == 23)):
                payload = stage(report, day=day, now=now)
                print(f"Verified evening PropLine archive for {day}: {payload['status']}")
                return
            status = "wrong_evening"
        if attempt + 1 < attempts:
            print(f"Waiting for {day} ace archive ({status})", flush=True)
            sleep(60)
    raise RuntimeError(f"No verified evening PropLine archive for {day}, closeout blocked")


if __name__ == "__main__":
    wait_for_archive()
