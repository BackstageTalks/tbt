"""Run from an independent read-only monitor after the local deadline."""
import json
import subprocess
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

def read(path):
    return json.loads(subprocess.check_output(["gh","api","repos/BackstageTalks/tbt/actions/"+path]))

def healthy(today):
    result = read("workflows/tennis-nightly.yml/runs?branch=main&event=workflow_dispatch&per_page=100")
    for run in result["workflow_runs"]:
        if datetime.fromisoformat(run["created_at"]).astimezone(today.tzinfo).date() != today.date():
            continue
        if run["conclusion"] != "success" or run["run_attempt"] != 1:
            continue
        jobs = read("runs/"+str(run["id"])+"/jobs")
        if any(s["name"]=="Daily report verified" and s["conclusion"]=="success"
               for j in jobs["jobs"] for s in j["steps"]):
            return True
    return False

if __name__=="__main__":
    try:
        if healthy(datetime.now(ZoneInfo("Europe/Bratislava"))):
            sys.exit(0)
    except Exception:
        pass
    sys.exit("::error::tennis-nightly daily report missing, failed or unverifiable")
