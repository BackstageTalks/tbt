"""Private, point-in-time evidence keyed to exact issued TOP/VALUE contracts."""
from __future__ import annotations

from copy import deepcopy
from hashlib import sha256
import json
import math
import os
import re

from .issued_authority import row_authority_key
from .market_anchored_rank import (
    EMERGENCY_MIN_FAIR, EMERGENCY_MIN_MODEL_NO_FAIR, EMERGENCY_MIN_SURFACE_MATCHES,
    rank_mode, top_max_market_gap, top_require_market_side_enabled,
)
from .market_selection import (
    TOP_FALLBACK_MIN_ODDS, VALUE_MIN_ODDS, _low_odds_fill_floor, _value_serve_return_minimum,
)
from .publication import (
    _evidence_hash, _market_commitment_from_feed_row, _market_ledger_index, _market_row_section,
)
from .top_policy import timestamp


SECTIONS = (("TOP", "top_daily_picks", "top_daily_rule"),
            ("VALUE", "value_picks", "value_rule"))
PENDING_FILE = "pending-pick-evidence.json"
MAX_PENDING_BYTES = 2 * 1024 * 1024
MAX_RECORD_BYTES = 48 * 1024
_HEX = re.compile(r"[0-9a-f]{64}")


def _prediction_identity(row):
    return (
        str(row["event_id"]), row["created_at"], row["scheduled_at"], row["model_version"],
        *(str(row[side]["id"]) for side in ("player1", "player2")),
        *(row[side]["probability"] for side in ("player1", "player2")),
    )


def pick_evidence_key(row, feed_key):
    betting = row["betting"]
    return sha256(_encode((
        row_authority_key(row, feed_key), _prediction_identity(row),
        betting.get("provider_id"), betting.get("odds_source"), betting.get("captured_at"),
        betting.get("blinq_probability"), row.get("blinq_probability"),
    ))).hexdigest()


def _encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def capture_model_input(target, row, inputs):
    """Record the actual model input frame values before model preprocessing."""
    values = {}
    for name, value in inputs.items():
        numeric = float(value) if value is not None else None
        values[name] = numeric if numeric is not None and math.isfinite(numeric) else None
    target[_prediction_identity(row)] = values


def _selector_for_pick(selection, rule_key, tier):
    rule = deepcopy(selection[rule_key])
    rule["rank_mode"] = rank_mode()
    if rule_key == "top_daily_rule":
        rule["require_market_side"] = top_require_market_side_enabled()
        rule["maximum_model_market_gap"] = top_max_market_gap()
        rule["applied_min_data_depth"] = rule["min_data_depth"]
        rule["applied_min_odds"] = max(TOP_FALLBACK_MIN_ODDS, rule["core_min_odds"])
        rule["applied_min_probability"] = rule["core_min_probability"]
        rule["applied_min_surface_matches_each"] = rule["min_surface_matches_each"]
        if tier == "low_odds_fill":
            rule["applied_min_odds"] = _low_odds_fill_floor()
        if tier == "emergency_fill":
            rule["applied_min_probability"] = None
            rule["applied_min_surface_matches_each"] = EMERGENCY_MIN_SURFACE_MATCHES
            rule["emergency_min_market_fair"] = EMERGENCY_MIN_FAIR
            rule["emergency_min_model_without_valid_market_fair"] = EMERGENCY_MIN_MODEL_NO_FAIR
    else:
        rule["applied_min_probability"] = rule["min_probability"]
        rule["applied_min_data_depth"] = rule["min_data_depth"]
        rule["applied_min_surface_matches_each"] = rule["min_surface_matches_each"]
        rule["applied_min_odds"] = max(VALUE_MIN_ODDS, rule["min_odds"])
        rule["allowed_competitions"] = [
            part.strip() for part in os.getenv("TBT_VALUE_LEVELS", "").split(",") if part.strip()
        ]
        rule["minimum_serve_return_edge_if_enabled"] = _value_serve_return_minimum()
    return {"policy": selection.get("selection_policy"),
            "rule": rule, "section_priority": deepcopy(selection["exclusive_assignment"]["priority"])}


def collect_selected_evidence(feed, input_evidence):
    """Snapshot selector metadata before any older confirmed cards are carried forward."""
    selection = feed["market_selection"]
    drafts = {}
    for section, feed_key, rule in SECTIONS:
        for row in feed.get(feed_key, []):
            inputs = input_evidence.get(_prediction_identity(row))
            start, created = (timestamp(row.get(key)) for key in ("scheduled_at", "created_at"))
            if inputs is None or start is None or created is None or created >= start:
                continue
            betting = row["betting"]
            captured = timestamp(betting.get("captured_at"))
            if captured is None or captured >= start:
                continue
            key = pick_evidence_key(row, feed_key)
            quality = row.get("quality") or {}
            drafts[key] = {
                "section": section,
                "event_id": str(row["event_id"]),
                "betting_day": betting["betting_day"],
                "scheduled_at": row["scheduled_at"],
                "created_at": row["created_at"],
                "model_version": row["model_version"],
                "players": [{"id": str(row[side]["id"]), "name": row[side]["name"]}
                            for side in ("player1", "player2")],
                "selected_player_id": str(betting["selection_id"]),
                "raw_probability": betting["model_probability"],
                "display_probability": row["blinq_probability"],
                "coverage": {"depth": row.get("data_depth"),
                             "surface_matches": [(quality.get(side) or {}).get("surface_matches")
                                                 for side in ("player1", "player2")],
                             "availability": deepcopy(quality.get("feature_evidence"))},
                "model_inputs": inputs,
                "missing_inputs": [name for name, value in inputs.items() if value is None],
                "selection_tier": row.get("selection_tier"),
                "selector": _selector_for_pick(selection, rule, row.get("selection_tier")),
            }
    return drafts


def _row_keys(feed):
    for _, feed_key, _ in SECTIONS:
        for row in feed.get(feed_key) or []:
            try:
                yield pick_evidence_key(row, feed_key)
            except (KeyError, TypeError, ValueError):
                continue


def write_pending_evidence(directory, feed, drafts):
    path = directory / PENDING_FILE
    path.unlink(missing_ok=True)
    records = {key: drafts[key] for key in _row_keys(feed) if key in drafts}
    if records:
        data = _encode({"schema": 1, "generated_at": feed["generated_at"], "records": records})
        if len(data) > MAX_PENDING_BYTES:
            raise ValueError("Pick evidence exceeded staging limit")
        path.write_bytes(data)


def confirmed_records(pending, deployed, snapshot, ledger, run_id):
    """Archive only original predictions proven by the exact issuance receipt."""
    generation = pending.get("generated_at")
    if (pending.get("schema") != 1 or snapshot.get("confirmed_only") is not True
            or (snapshot.get("final_offer") or {}).get("issuer_run_id") != run_id
            or not generation or generation != deployed.get("generated_at")
            or generation != snapshot.get("source_feed_generated_at")):
        raise ValueError("Pick evidence generation did not match confirmed publication")
    deployed_rows = set(_row_keys(deployed))
    ledger_index = _market_ledger_index(ledger)
    for _, feed_key, _ in SECTIONS:
        for row in snapshot.get(feed_key) or []:
            try:
                key = pick_evidence_key(row, feed_key)
            except (KeyError, TypeError, ValueError):
                continue
            record = pending["records"].get(key)
            if key not in deployed_rows or not record or record["betting_day"] != snapshot.get("betting_day"):
                continue
            section = _market_row_section(feed_key, row)
            commitment = _evidence_hash(_market_commitment_from_feed_row(row, section))
            publications = ledger_index.get(str(row["event_id"]), {}).get("market_publications") or []
            receipts = [(item.get("issued_snapshot") or {}) for item in publications
                        if item.get("issued_at") and item.get("publication_status") == "published"]
            if any(receipt.get("source") == "pre_deploy_feed_confirmed"
                   and receipt.get("feed_generated_at") == generation
                   and receipt.get("commitment_sha256") == commitment for receipt in receipts):
                yield key, record


def evidence_container(*, create=False):
    """Use a dedicated private container outside the public media proxy."""
    from azure.core.exceptions import ResourceExistsError
    from .media_storage import _blob_service

    client = _blob_service().get_container_client("blinq-pick-evidence")
    if create:
        try:
            client.create_container()
        except ResourceExistsError:
            pass
    if client.get_container_properties().get("public_access") is not None:
        raise RuntimeError("Pick evidence container must be private")
    return client


def read_pick_evidence(container, key):
    from azure.core.exceptions import ResourceNotFoundError

    if not _HEX.fullmatch(key):
        raise ValueError("Invalid pick evidence key")
    blob = container.get_blob_client(f"issued/{key}.json")
    try:
        raw = blob.download_blob(offset=0, length=MAX_RECORD_BYTES + 1).readall()
    except ResourceNotFoundError:
        return None
    if len(raw) > MAX_RECORD_BYTES:
        raise ValueError("Pick evidence exceeded record limit")
    document = json.loads(raw)
    if document.get("schema") != 1 or document.get("key") != key:
        raise ValueError("Pick evidence identity mismatch")
    return document["record"]
