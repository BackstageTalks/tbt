"""Admin-only bridge to the existing protected training workflow."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path
from datetime import datetime, timezone
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

from .admin_storage import _table, UI_TABLE, AdminStorageUnavailable
from .training_profiles import RESEARCH_PROFILES, TRAINING_PROFILES

APP = "BackstageTalks/tbt"
DATA = "BackstageTalks/tbt-data"
WORKFLOW = "protected-frozen-cdb-candidate.yml"


class TrainingUnavailable(RuntimeError):
    pass


class TrainingBlocked(RuntimeError):
    pass


def github(path, payload=None, missing_ok=False):
    token = os.getenv("BLINQ_TRAINING_DISPATCH_TOKEN" if payload is not None else "BLINQ_TRAINING_GITHUB_TOKEN", "").strip()
    if not token:
        raise TrainingUnavailable("Tréning nie je nakonfigurovaný na serveri.")
    req = Request("https://api.github.com/repos/" + path,
                  data=json.dumps(payload).encode() if payload is not None else None,
                  headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
                           "Content-Type": "application/json", "User-Agent": "BlinQ-Model-Lab"},
                  method="POST" if payload is not None else "GET")
    # Retry reads only. POST dispatches are not idempotent without a separate
    # request ID/read-back and must NEVER be blindly replayed after a timeout.
    attempts = 3 if payload is None else 1
    for attempt in range(attempts):
        try:
            with urlopen(req, timeout=15) as response:
                raw = response.read()
                return json.loads(raw) if raw else {}
        except HTTPError as exc:
            if exc.code == 404 and missing_ok:
                return None
            if (payload is None and exc.code in (429, 500, 502, 503, 504)
                    and attempt + 1 < attempts):
                print("MODEL_TRAINING_GITHUB_READ_RETRY attempt="
                      + str(attempt + 1) + " http=" + str(exc.code), flush=True)
                time.sleep(2 ** attempt)
                continue
            raise TrainingUnavailable(
                "GitHub požiadavku nepotvrdil. Stav treba obnoviť; neopakuj spustenie naslepo."
            ) from exc
        except (URLError, TimeoutError) as exc:
            if payload is None and attempt + 1 < attempts:
                print("MODEL_TRAINING_GITHUB_READ_RETRY attempt="
                      + str(attempt + 1) + " network_timeout", flush=True)
                time.sleep(2 ** attempt)
                continue
            raise TrainingUnavailable(
                "GitHub je nedostupný; výsledok požiadavky nie je potvrdený."
            ) from exc
        except ValueError as exc:
            raise TrainingUnavailable(
                "GitHub vrátil neplatnú odpoveď; výsledok nie je potvrdený."
            ) from exc
    raise TrainingUnavailable("GitHub read retry limit reached; result unverified.")


def inspect(read=github):
    runs = read(f"{APP}/actions/workflows/{WORKFLOW}/runs?per_page=30")["workflow_runs"]
    # Push-triggered no-op runs (conclusion "skipped") must not move the queue
    # base; otherwise a stored Admin request is orphaned by any unrelated push.
    runs = [r for r in runs if r.get("conclusion") != "skipped"][:10]
    latest = runs[0] if runs else None
    busy = False
    for status in ("queued", "in_progress", "waiting", "pending", "requested"):
        busy = bool(read(f"{APP}/actions/workflows/{WORKFLOW}/runs?status={status}&per_page=1")["workflow_runs"]) or busy
    # Prove private repository access before accepting a missing ref.
    read(DATA)
    path = f"{DATA}/git/ref/tags/blinq-cdb-global-writer"
    first = read(path, missing_ok=True)
    second = read(path, missing_ok=True)
    locked = first is not None or second is not None
    base = str(latest["id"]) if latest else "initial"
    return {"runs": [{k: r.get(k) for k in ("id", "status", "conclusion", "head_sha", "html_url", "created_at")} for r in runs],
            "base": base, "can_start": not busy and not locked,
            "reason": "Tréning už beží alebo čaká." if busy else "Dátový zámok je obsadený. Po zlyhaní vyžaduje overenie vlastníka." if locked else "Pripravené na nový tréning."}


def _read_shadow_outcome(run):
    """Worker-only readback of this exact run attempt, never a browser claim."""
    name = f"model-factory-outcome-{run['id']}-{run['run_attempt']}"
    inventory = github(f"{APP}/actions/runs/{run['id']}/artifacts?per_page=100")
    found = [a for a in inventory.get("artifacts", [])
             if a.get("name") == name and a.get("expired") is False]
    if not found:
        return None  # Older workflows did not publish this report.
    if len(found) != 1:
        raise TrainingUnavailable("Nejednoznačný výsledok shadow aktivácie.")
    with tempfile.TemporaryDirectory(prefix="blinq-training-outcome-") as directory:
        env = dict(os.environ, GH_TOKEN=os.environ.get("BLINQ_TRAINING_GITHUB_TOKEN", ""))
        proc = subprocess.run(["gh", "run", "download", str(run["id"]), "-R", APP,
                               "-n", name, "-D", directory],
                              env=env, capture_output=True, text=True, timeout=120)
        path = Path(directory) / "model-factory-outcome.json"
        if proc.returncode or not path.is_file() or path.stat().st_size > 32768:
            raise TrainingUnavailable("Výsledok shadow aktivácie sa nepodarilo nezávisle overiť.")
        result = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(result, dict) or result.get("schema") != 1
            or str(result.get("run_id")) != str(run["id"])
            or str(result.get("run_attempt")) != str(run["run_attempt"])
            or result.get("code_sha") != run["head_sha"]
            or result.get("candidate_tag") != f"blinq-candidate-frozen-{run['id']}-{run['run_attempt']}"
            or result.get("state") not in {"SHADOW_ACTIVE", "SHADOW_BLOCKED"}
            or result.get("production_mutated") is not False
            or not isinstance(result.get("reasons"), list)
            or any(not isinstance(r, str) or len(r) > 200 for r in result["reasons"])):
        raise TrainingUnavailable("Výsledok nepatrí tomuto tréningu.")
    if result["state"] == "SHADOW_ACTIVE" and (result.get("remote_readback") != "VERIFIED" or result["reasons"]):
        raise TrainingUnavailable("Shadow aktivácia nemá potvrdený readback.")
    return result


def collect_status():
    result = inspect()
    if result["runs"]:
        run = result["runs"][0]
        detail = github(f"{APP}/actions/runs/{run['id']}")
        run["run_attempt"] = detail["run_attempt"]
        jobs = github(f"{APP}/actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100")
        if jobs.get("total_count") != len(jobs.get("jobs", [])):
            raise TrainingUnavailable("Priebeh tréningu nie je úplný.")
        result["steps"] = [{"name": step["name"], "status": step.get("status"),
                            "conclusion": step.get("conclusion")}
                           for job in jobs.get("jobs", []) for step in job.get("steps", [])]
        result["failed_steps"] = [s["name"] for s in result["steps"]
                                  if s["conclusion"] in {"failure", "timed_out", "cancelled"}]
        result["active_steps"] = [step["name"] for job in jobs.get("jobs", [])
                                  for step in job.get("steps", []) if step.get("status") == "in_progress"]
        if run.get("status") == "completed" and run.get("conclusion") == "success":
            try:
                result["shadow_outcome"] = _read_shadow_outcome(run)
            except (TrainingUnavailable, ValueError, OSError, subprocess.TimeoutExpired):
                result["shadow_outcome"] = None
                result["outcome_warning"] = "Tréning skončil; výsledok shadow aktivácie zatiaľ nie je overený."
    rows = github(f"{DATA}/releases?per_page=100")
    result["candidates"] = []
    for row in rows:
        if not row["tag_name"].startswith("blinq-candidate-frozen-"):
            continue
        assets = {a["name"] for a in row.get("assets", []) if a.get("size", 0) > 0}
        present = {"model.joblib", "training_report.json", "_tbt_bundle_manifest.json"} <= assets
        result["candidates"].append({"tag": row["tag_name"], "url": row["html_url"],
                                     "complete": present,
                                     "label": "Model uložený · kvalita neoverená" if present else "Nedokončený tréning"})
    result["candidate_scope"] = "Kandidáti z posledných 100 releases"
    return result


PARTITION = "model-training-queue"


def row(key):
    try:
        return _table(UI_TABLE).get_entity(partition_key=PARTITION, row_key=key)
    except KeyError:
        return None
    except Exception as exc:
        if getattr(exc, "status_code", None) == 404:
            return None
        raise AdminStorageUnavailable("Training storage unavailable") from exc


def save(key, payload):
    try:
        _table(UI_TABLE).upsert_entity({"PartitionKey": PARTITION, "RowKey": key,
            "payload": json.dumps(payload, ensure_ascii=False)}, mode="replace")
    except Exception as exc:
        raise AdminStorageUnavailable("Training storage unavailable") from exc


def status():
    stored = row("snapshot")
    if not stored:
        raise TrainingUnavailable("Čaká sa na prvú synchronizáciu tréningu.")
    result = json.loads(stored["payload"])
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(result["observed_at"])).total_seconds()
    if age < -60 or age > 5400:
        result.update(can_start=False, reason="Stav je neaktuálny. Čaká sa na synchronizáciu.")
    if row("request-" + result["base"]):
        result.update(can_start=False, reason="Požiadavka bola uložená. Čaká sa na potvrdenie behu; neposielaj ju znova.")
        claim = row("claim-" + result["base"])
        if claim and (datetime.now(timezone.utc) - datetime.fromisoformat(claim["created_at"])).total_seconds() > 600:
            result["reason"] = "Worker prevzal požiadavku, ale beh ešte nie je potvrdený. Vyžaduje sa kontrola; ďalší tréning je blokovaný."
    return result


def start(payload, actor):
    if not isinstance(payload, dict) or set(payload) - {"profile", "auto_shadow"}:
        raise ValueError("Neplatná požiadavka na tréning.")
    profile = payload.get("profile", "top-7.2.1")
    if profile not in TRAINING_PROFILES:
        raise ValueError("Neplatný tréningový profil.")
    auto_shadow = payload.get("auto_shadow", False)
    if not isinstance(auto_shadow, bool) or (auto_shadow and profile not in RESEARCH_PROFILES):
        raise ValueError("Neplatná požiadavka na shadow tréning.")
    # Both Admin entrypoints share the same queue guard. A candidate training
    # request must not leapfrog an active Drive import or shadow activation.
    # Lazy import avoids a module cycle; an unavailable table fails closed.
    from .model_lab import _row as lab_row, _json as lab_json
    if lab_row("active") is not None:
        raise TrainingBlocked("Model Factory má rozpracovanú operáciu. Obnov stav.")
    # P0: 7.2.2 is never a shortcut around an unverified 7.2.1 champion.
    # A durable production-readback checkpoint must match the live snapshot.
    if profile == "accuracy-7.2.2":
        promotion = lab_json("last_promotion")
        lab_snapshot = lab_json("snapshot")
        approval = promotion.get("approval") if isinstance(promotion, dict) else None
        if (not isinstance(approval, dict) or promotion.get("state") != "WORKFLOW_VERIFIED"
                or not isinstance(lab_snapshot, dict)
                or approval.get("source_sha256") != lab_snapshot.get("champion_sha256")
                or not isinstance(promotion.get("run"), dict)
                or promotion["run"].get("conclusion") != "success"):
            raise TrainingBlocked("P0: 7.2.1 musí mať overený produkčný read-back pred tréningom 7.2.2.")
    if auto_shadow:
        preflight = lab_json("last_preflight")
        record = preflight.get("run") if isinstance(preflight, dict) else None
        try:
            age = (datetime.now(timezone.utc) - datetime.fromisoformat(
                preflight["verified_at"].replace("Z", "+00:00"))).total_seconds()
        except (AttributeError, KeyError, TypeError, ValueError):
            age = float("inf")
        lab_snapshot = lab_json("snapshot")
        approval = preflight.get("approval") if isinstance(preflight, dict) else None
        if (not isinstance(lab_snapshot, dict) or not isinstance(approval, dict)
                or approval.get("expected_champion_sha256") != lab_snapshot.get("champion_sha256")
                or not isinstance(record, dict) or preflight.get("state") != "WORKFLOW_VERIFIED"
                or record.get("status") != "completed" or record.get("conclusion") != "success"
                or record.get("artifact_verified") is not True
                or not isinstance(record.get("preflight_report"), dict)
                or int(record["preflight_report"].get("eligible_rows") or 0) < 500000
                or not 0 <= age <= 86400):
            raise TrainingBlocked("Model Factory: najprv treba čerstvý overený audit dát ATP/WTA pre aktuálneho championa.")
    current = status()
    if not current["can_start"]:
        raise TrainingBlocked(current["reason"])
    try:
        _table(UI_TABLE).create_entity({"PartitionKey": PARTITION,
            "RowKey": "request-" + current["base"], "actor": str(actor),
            "profile": profile, "auto_shadow": auto_shadow, "base": current["base"],
            "created_at": datetime.now(timezone.utc).isoformat()})
    except Exception as exc:
        raise TrainingBlocked("Požiadavka už existuje alebo úložisko nie je dostupné. Obnov stav.") from exc
    return {"state": "QUEUED", "message": "Požiadavka uložená. Worker ju prevezme pri najbližšej kontrole (bežne do 30 minút). Obnov stav pre potvrdenie behu."}


def sync(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("snapshot"), dict):
        raise ValueError("Invalid worker snapshot")
    snapshot = payload["snapshot"]
    if not isinstance(snapshot.get("can_start"), bool) or not str(snapshot.get("base", "")).isdigit() and snapshot.get("base") != "initial":
        raise ValueError("Invalid snapshot state")
    snapshot["observed_at"] = datetime.now(timezone.utc).isoformat()
    save("snapshot", snapshot)
    # Independent durable readback, not merely an acknowledged write.
    if json.loads(row("snapshot")["payload"]) != snapshot:
        raise AdminStorageUnavailable("Snapshot readback mismatch")
    request = row("request-" + snapshot["base"])
    pending = None
    if request and snapshot["can_start"] and payload.get("claim") is True:
        try:
            _table(UI_TABLE).create_entity({"PartitionKey": PARTITION,
                "RowKey": "claim-" + snapshot["base"],
                "created_at": datetime.now(timezone.utc).isoformat()})
        except Exception:
            # A prior claim or unknown store result must never redispatch.
            return {"stored": True, "pending": None, "claim_blocked": True}
        pending = {"base": request["base"], "profile": request["profile"],
                   "auto_shadow": request.get("auto_shadow") is True}
    return {"stored": True, "pending": pending}
