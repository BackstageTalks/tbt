"""Lightweight prediction publication state transitions.

This module intentionally depends only on the Python standard library so the
post-deploy confirmation step does not require the training/scientific stack.
"""
from __future__ import annotations

import os

from datetime import datetime, timedelta, timezone
from copy import deepcopy
import hashlib
import json
from zoneinfo import ZoneInfo

from .ace_ou_evidence import (
    FIELD as ACE_OU_EVIDENCE_FIELD,
    exact_ace_contract,
    predeploy_ace_ou_evidence,
    public_market_publication,
)

PUBLICATION_CUTOFF_MINUTES = 5


def _prediction_commitment(row):
    """Return the immutable prediction identity that a public feed commits to.

    Publication is about a concrete pick/probability, not just an event id.
    Mutable lifecycle fields such as ``issued_at``, ``publication_status`` and
    later result data are deliberately excluded.
    """
    if not isinstance(row, dict):
        raise ValueError("Invalid prediction publication row")

    event_id = str(row.get("event_id") or "").strip()
    if not event_id:
        raise ValueError("Prediction publication row is missing event_id")

    player1 = row.get("player1")
    player2 = row.get("player2")
    if not isinstance(player1, dict) or not isinstance(player2, dict):
        raise ValueError(f"Prediction publication row {event_id} is missing players")

    p1_id = str(player1.get("id") or "").strip()
    p2_id = str(player2.get("id") or "").strip()
    if not p1_id or not p2_id or p1_id == p2_id:
        raise ValueError(f"Prediction publication row {event_id} has invalid player identity")

    if player1.get("probability") is None or player2.get("probability") is None:
        raise ValueError(f"Prediction publication row {event_id} is missing probabilities")
    winner_id = str(row.get("winner_id") or "").strip()
    if winner_id not in {p1_id, p2_id}:
        raise ValueError(f"Prediction publication row {event_id} has invalid winner_id")

    scheduled_at = str(row.get("scheduled_at") or "").strip()
    model_version = str(row.get("model_version") or "").strip()
    if not scheduled_at or not model_version:
        raise ValueError(
            f"Prediction publication row {event_id} is missing schedule/model identity"
        )

    return (
        event_id,
        str(row.get("id") or ""),
        scheduled_at,
        model_version,
        str(row.get("created_at") or ""),
        p1_id,
        player1.get("probability"),
        p2_id,
        player2.get("probability"),
        winner_id,
        row.get("confidence"),
    )


def _index_published_rows(rows):
    if not isinstance(rows, list):
        raise ValueError("Published prediction rows must be a list")
    indexed = {}
    for row in rows:
        commitment = _prediction_commitment(row)
        event_id = commitment[0]
        if event_id in indexed:
            raise ValueError(f"Duplicate published prediction event_id: {event_id}")
        indexed[event_id] = commitment
    return indexed


def validate_publication_candidate(feed, ledger):
    """Bind every upcoming feed pick to the exact corresponding ledger pick.

    The serving feed may be a subset of the ledger, but a row that is public
    must commit to the same players, probability, winner, model and schedule as
    the ledger record that will later receive ``issued_at``.
    """
    if not isinstance(feed, dict):
        raise ValueError("Invalid prediction feed")
    upcoming = feed.get("upcoming")
    if not isinstance(upcoming, list):
        raise ValueError("Invalid prediction feed: upcoming")
    if not isinstance(ledger, list):
        raise ValueError("Invalid prediction ledger")

    ledger_index = {}
    for row in ledger:
        if not isinstance(row, dict):
            raise ValueError("Invalid prediction ledger row")
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            raise ValueError("Prediction ledger row is missing event_id")
        if event_id in ledger_index:
            raise ValueError(f"Duplicate prediction ledger event_id: {event_id}")
        ledger_index[event_id] = row

    published = _index_published_rows(upcoming)
    for event_id, commitment in published.items():
        ledger_row = ledger_index.get(event_id)
        if ledger_row is None:
            raise RuntimeError(
                f"Prediction feed/ledger mismatch: {event_id} is missing from ledger"
            )
        if _prediction_commitment(ledger_row) != commitment:
            raise RuntimeError(
                f"Prediction feed/ledger mismatch for event {event_id}; "
                "refusing to publish or confirm a different pick"
            )
    return upcoming


def _evidence_hash(value) -> str:
    payload = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def prepare_publication_evidence(ledger, published_rows, now=None, *, feed_generated_at=None):
    """Freeze prediction evidence before public deployment without issuing it.

    prepared_publication is operational evidence for a deployment attempt.
    It deliberately does not set issued_at and therefore cannot affect ROI,
    settlement, Results, or the immutable issued population. A later successful
    deployment must confirm the exact same commitment.
    """
    now = now or datetime.now(timezone.utc)
    commitments = _index_published_rows(published_rows)
    rows_by_event = {
        _prediction_commitment(row)[0]: row
        for row in published_rows
        if isinstance(row, dict)
    }
    prepared = []
    seen = set()
    for source in ledger:
        if not isinstance(source, dict):
            raise ValueError("Invalid prediction ledger row")
        row = dict(source)
        event_id = str(row.get("event_id") or "").strip()
        if not event_id or event_id in seen:
            raise ValueError("Invalid or duplicate prediction ledger event_id")
        seen.add(event_id)
        expected = commitments.get(event_id)
        if expected is None or row.get("issued_at"):
            prepared.append(row)
            continue
        commitment = _prediction_commitment(row)
        if commitment != expected:
            raise RuntimeError(
                f"Prediction evidence mismatch for event {event_id}; refusing deploy"
            )
        card = rows_by_event[event_id]
        p1 = card.get("player1") if isinstance(card.get("player1"), dict) else {}
        p2 = card.get("player2") if isinstance(card.get("player2"), dict) else {}
        row["prepared_publication"] = {
            "schema": 1,
            "source": "pre_deploy_feed",
            "prepared_at": now.isoformat(),
            "feed_generated_at": feed_generated_at,
            "commitment_sha256": _evidence_hash(commitment),
            "event_id": event_id,
            "scheduled_at": card.get("scheduled_at"),
            "model_version": card.get("model_version"),
            "winner_id": card.get("winner_id"),
            "confidence": card.get("confidence"),
            "data_depth": card.get("data_depth"),
            "stats_available": (
                card.get("stats_available")
                if isinstance(card.get("stats_available"), bool) else None
            ),
            "quality": (
                deepcopy(card.get("quality"))
                if isinstance(card.get("quality"), dict) else None
            ),
            "players": {
                "player1": {
                    "id": str(p1.get("id") or ""),
                    "probability": p1.get("probability"),
                    "rank": p1.get("rank"),
                },
                "player2": {
                    "id": str(p2.get("id") or ""),
                    "probability": p2.get("probability"),
                    "rank": p2.get("rank"),
                },
            },
        }
        prepared.append(row)
    return sorted(prepared, key=lambda r: r["scheduled_at"])


def confirm_publication(ledger, published_rows, now=None, *, require_prepared=False):
    """Confirm first public availability after a successful deployment.

    Confirmation requires the exact immutable prediction commitment that was
    deployed, not merely a matching event id. If the match has already started,
    the record is excluded rather than backdated. Existing issued_at values are
    immutable.
    """
    now = now or datetime.now(timezone.utc)
    published = _index_published_rows(published_rows)
    confirmed = []
    seen_ledger_ids = set()

    for source in ledger:
        if not isinstance(source, dict):
            raise ValueError("Invalid prediction ledger row")
        row = dict(source)
        event_id = str(row.get("event_id") or "").strip()
        if not event_id:
            raise ValueError("Prediction ledger row is missing event_id")
        if event_id in seen_ledger_ids:
            raise ValueError(f"Duplicate prediction ledger event_id: {event_id}")
        seen_ledger_ids.add(event_id)

        deployed_commitment = published.get(event_id)
        if deployed_commitment is None or row.get("issued_at"):
            confirmed.append(row)
            continue
        commitment = _prediction_commitment(row)
        if deployed_commitment != commitment:
            raise RuntimeError(
                f"Deployed prediction does not match ledger commitment for event {event_id}"
            )
        if require_prepared:
            prepared_evidence = row.get("prepared_publication")
            if not isinstance(prepared_evidence, dict):
                raise RuntimeError(
                    f"Prediction {event_id} lacks pre-deploy evidence; refusing confirmation"
                )
            if prepared_evidence.get("commitment_sha256") != _evidence_hash(commitment):
                raise RuntimeError(
                    f"Prediction {event_id} pre-deploy evidence does not match deployed commitment"
                )

        scheduled_at = datetime.fromisoformat(row["scheduled_at"])
        cutoff = scheduled_at - timedelta(minutes=PUBLICATION_CUTOFF_MINUTES)
        if now >= cutoff:
            row["publication_status"] = "expired_unpublished"
            row["excluded_reason"] = (
                "not_confirmed_before_start"
                if now >= scheduled_at
                else "inside_publication_cutoff"
            )
        else:
            row["issued_at"] = now.isoformat()
            row["publication_status"] = "published"
        confirmed.append(row)
    return sorted(confirmed, key=lambda r: r["scheduled_at"])


_MARKET_SECTION_KEYS = {
    "top200": "top200_picks",
    "top_daily": "top_daily_picks",
    "prime": "prime_picks",
    "value": "value_picks",
    "doubles": "doubles_picks",
    # Projection-only markets are frozen at deploy time so Results can later
    # grade the exact projection that users actually saw.
    "ace": "ace_picks",
    "ace_winner": "ace_picks",
    "double_faults": "ace_picks",
    "sets": "sg_picks",
    "games": "sg_picks",
}


def _section_feed_rows(feed, section, key):
    rows = feed.get(key, [])
    if rows is None:
        return []
    if not isinstance(rows, list):
        raise ValueError(f"Invalid market section: {key}")
    if section in {"ace", "ace_winner", "double_faults", "sets", "games"}:
        expected_market = "aces" if section == "ace" else "most_aces" if section == "ace_winner" else section
        return [
            row for row in rows
            if isinstance(row, dict)
            and str(row.get("market") or "").strip().lower() == expected_market
        ]
    return rows


def _winner_issue(row):
    """Bind the issued blend and quote, never a later presentation overlay."""
    if "issued_probability" not in row:
        return ()
    contract = row.get("betting") or row
    return (("winner_wave_v1", row["issued_probability"], contract.get("provider_id"),
             contract.get("captured_at"), contract.get("odds_bookmaker"), contract.get("odds_source_id"),
             contract.get("fair_implied_probability"),
             *([row["added"]] if type(row.get("added")) is bool else [])),)


def _market_commitment_from_feed_row(row, section):
    if not isinstance(row, dict):
        raise ValueError("Invalid market publication feed row")
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    event_id = str(row.get("event_id") or "").strip()
    selection_id = str(betting.get("selection_id") or row.get("selection_id") or "").strip()
    market = str(betting.get("market") or row.get("market") or "").strip()
    if not event_id or not selection_id or not market:
        raise ValueError(f"Invalid {section} market publication identity")
    return (
        event_id,
        section,
        market,
        selection_id,
        betting.get("odds") if betting else row.get("odds"),
        betting.get("model_probability") if betting else row.get("probability"),
        betting.get("edge") if betting else row.get("edge"),
        betting.get("expected_value") if betting else row.get("expected_value"),
        betting.get("betting_day") if betting else row.get("betting_day"),
        # Projection identity. These are None for Match Winner publications.
        row.get("projection"),
        row.get("opponent_projection"),
        row.get("projection_scope"),
        row.get("projection_metric"),
        row.get("projection_confidence"),
        row.get("projection_label"),
    ) + exact_ace_contract(row) + _winner_issue(row)


def _market_commitment_from_publication(event_id, publication):
    if not isinstance(publication, dict):
        raise ValueError("Invalid market publication ledger row")
    return (
        str(event_id or "").strip(),
        str(publication.get("section") or "").strip(),
        str(publication.get("market") or "").strip(),
        str(publication.get("selection_id") or "").strip(),
        publication.get("odds"),
        publication.get("model_probability"),
        publication.get("edge"),
        publication.get("expected_value"),
        publication.get("betting_day"),
        publication.get("projection"),
        publication.get("opponent_projection"),
        publication.get("projection_scope"),
        publication.get("projection_metric"),
        publication.get("projection_confidence"),
        publication.get("projection_label"),
    ) + exact_ace_contract(publication) + _winner_issue(publication)


def _prepared_market_commitment_hash(commitment):
    # Preserve pre-existing pre-deployment hashes. The added ACES identity is
    # matched exactly by the ledger lookup and frozen independently below.
    winner = isinstance(commitment[-1], tuple) and commitment[-1][:1] == ("winner_wave_v1",)
    return _evidence_hash(commitment if winner else commitment[:15])


def _value_issuance_evidence_ready(feed_row: dict) -> tuple[bool, str]:
    """Value must carry enough pre-match evidence to create an exact issue snapshot.

    Historical rows are never reconstructed. This contract applies only to a
    newly deployed Value card before its publication is confirmed.
    """
    if not isinstance(feed_row, dict):
        return False, "invalid_card"
    betting = feed_row.get("betting") if isinstance(feed_row.get("betting"), dict) else {}

    def finite_number(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return None
        return number if number == number and abs(number) != float("inf") else None

    odds = finite_number(betting.get("odds") if betting else feed_row.get("odds"))
    fair = finite_number(
        betting.get("fair_implied_probability")
        if betting else feed_row.get("fair_implied_probability")
    )
    model = finite_number(
        betting.get("model_probability")
        if betting else feed_row.get("model_probability")
    )
    if odds is None or odds <= 1:
        return False, "missing_real_odds"
    if fair is None or not 0 < fair < 1:
        return False, "missing_two_sided_fair_probability"
    if model is None or not 0 < model < 1:
        return False, "missing_model_probability"

    quality = feed_row.get("quality")
    if not isinstance(quality, dict):
        return False, "missing_quality_snapshot"
    for side in ("player1", "player2"):
        row = quality.get(side)
        if not isinstance(row, dict):
            return False, "missing_quality_snapshot"
        surface = finite_number(row.get("surface_matches"))
        if surface is None or surface < 0:
            return False, "missing_surface_sample"

    depth = finite_number(feed_row.get("data_depth"))
    if depth is None or not 0 <= depth <= 1:
        return False, "missing_data_depth"
    return True, ""


def validate_market_publication_candidate(feed, ledger):
    """Bind every odds-backed section row to an exact ledger snapshot.

    This prevents a Daily / Prime / Value row from being deployed with odds or a
    selection that are not represented in the private publication ledger.
    """
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid market publication artifacts")
    ledger_index = {}
    for row in ledger:
        if not isinstance(row, dict):
            continue
        event_id = str(row.get("event_id") or "").strip()
        if event_id:
            ledger_index[event_id] = row

    validated = 0
    for section, key in _MARKET_SECTION_KEYS.items():
        for feed_row in _section_feed_rows(feed, section, key):
            commitment = _market_commitment_from_feed_row(feed_row, section)
            event_id = commitment[0]
            if section == "value":
                ready, reason = _value_issuance_evidence_ready(feed_row)
                if not ready:
                    raise RuntimeError(
                        f"Value issuance evidence incomplete for event {event_id}: {reason}; "
                        "refusing deployment without an exact pre-match audit trail"
                    )
            ledger_row = ledger_index.get(event_id)
            if ledger_row is None:
                raise RuntimeError(f"Market feed/ledger mismatch: {event_id} missing from ledger")
            publications = [
                item for item in ledger_row.get("market_publications", []) or []
                if isinstance(item, dict)
            ]
            candidates = [
                item for item in publications
                if _market_commitment_from_publication(event_id, item) == commitment
            ]
            if not candidates and section in {"top_daily", "prime", "value", "doubles"}:
                # Legacy Match Winner publications created before betting-day
                # persistence can still be validated exactly on every immutable
                # field except the absent day. This is accepted only for one
                # uniquely issued snapshot; ambiguity remains fail-closed.
                legacy = []
                for item in publications:
                    stored = _market_commitment_from_publication(event_id, item)
                    if (
                        stored[:8] == commitment[:8]
                        and stored[8] in (None, "")
                        and stored[9:] == commitment[9:]
                        and item.get("issued_at")
                        and item.get("publication_status") == "published"
                    ):
                        legacy.append(item)
                if legacy:
                    # Old ledgers can contain lifecycle-duplicate rows for the
                    # exact same issued snapshot. Collapse only byte-for-byte
                    # immutable market commitments; conflicting prices/picks
                    # remain ambiguous and fail closed below.
                    unique_legacy = {}
                    for item in legacy:
                        signature = _market_commitment_from_publication(event_id, item)
                        unique_legacy.setdefault(signature, item)
                    if len(unique_legacy) == 1:
                        candidates = list(unique_legacy.values())
            if not candidates:
                raise RuntimeError(
                    f"Market feed/ledger mismatch for {section} event {event_id}; "
                    "refusing to publish an untracked odds snapshot"
                )
            validated += 1
    return validated


def restore_published_market_snapshots(feed, ledger, *, quarantine_report=None):
    """Reuse a uniquely identified issued snapshot; never rewrite the ledger.

    Current predictions may drift after an offer was issued. Only a published
    snapshot with the same event/section/market/selection/betting day may replace
    that presentation. Unknown, pending-only or ambiguous mismatches still fail.
    """
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid market publication artifacts")
    result = deepcopy(feed)
    index = {}
    for row in ledger:
        if not isinstance(row, dict):
            continue
        event = str(row.get("event_id") or "").strip()
        if event in index:
            raise ValueError(f"Duplicate publication ledger event: {event}")
        index[event] = row
    for section, key in _MARKET_SECTION_KEYS.items():
        key_present = key in result
        rows = _section_feed_rows(result, section, key)

        # Odds-backed bets remain strictly fail-closed: a deployment must never
        # guess which price/probability users were shown. Projection-only ESA
        # cards are different: legacy ledgers can contain more than one issued
        # snapshot for the same event/player/metric because early schemas had no
        # betting-day identity. When such a legacy row cannot be resolved
        # uniquely, omit only that projection from the serving feed rather than
        # blocking the entire application deployment. Nothing is rewritten in
        # the ledger, and no projection is invented. A fresh refresh will create
        # the canonical v2 publication candidate.
        restored_rows = []
        for row in rows:
            commitment = _market_commitment_from_feed_row(row, section)
            publications = [p for p in index.get(commitment[0], {}).get("market_publications", []) or [] if isinstance(p, dict)]
            exact_publications = [
                p for p in publications
                if _market_commitment_from_publication(commitment[0], p) == commitment
            ]
            if exact_publications:
                # The public section row is also the source used by the hourly
                # runtime settlement overlay. Preserve the exact issued ledger
                # publication on that row so a finished match can appear in
                # Results immediately, without waiting for the next full data
                # refresh. Pending candidates remain publication-free until the
                # deployment confirmation writes issued_at.
                issued_exact = [
                    p for p in exact_publications
                    if p.get("issued_at")
                    and str(p.get("publication_status") or "") == "published"
                ]
                if len(issued_exact) == 1:
                    frozen = issued_exact[0]
                    row["market_publications"] = [public_market_publication(frozen)]
                    if section == "ace" and (
                            {row.get("odds_source"), frozen.get("odds_source")} & {"fortuna_sk", "pulse_sk"}):
                        # The commitment may match while the current capture
                        # has changed. Keep the provenance of the issued price.
                        for field in (
                            "provider_id", "captured_at", "odds_market_name", "odds_source",
                            "odds_bookmaker", "odds_provider_event_id", "odds_contract_version",
                            "odds_market_id", "odds_source_url", "odds_source_sha256",
                            "odds_scheduled_at", "odds_pair", "odds_over_option_id", "odds_under_option_id",
                        ):
                            row.pop(field, None)
                            if field in frozen:
                                row[field] = deepcopy(frozen[field])
                restored_rows.append(row)
                continue

            matches = []
            legacy_dayless_matches = []
            for publication in publications:
                stored = _market_commitment_from_publication(commitment[0], publication)
                same_identity = stored[:4] == commitment[:4]
                same_day = stored[8] == commitment[8]
                # Projection scope + metric are part of the semantic identity.
                # They disambiguate e.g. player aces from any future totals.
                if section in {"ace", "ace_winner", "double_faults", "sets", "games"}:
                    same_identity = (
                        same_identity
                        and stored[11] == commitment[11]
                        and stored[12] == commitment[12]
                        and stored[15:] == commitment[15:]
                    )
                issued = (
                    publication.get("issued_at")
                    and publication.get("publication_status") == "published"
                )
                if same_identity and same_day and issued:
                    matches.append(publication)
                elif (
                    same_identity
                    and issued
                    and section in {"top_daily", "prime", "value", "doubles"}
                    and stored[8] in (None, "")
                ):
                    # Pre-betting-day Match Winner ledgers have immutable issued
                    # odds/probabilities but no betting_day field. If there is
                    # exactly one such immutable snapshot for this event/section/
                    # selection, it is safer to restore that known public offer
                    # than to crash refresh or invent the current drifting price.
                    legacy_dayless_matches.append(publication)

            if not matches and legacy_dayless_matches:
                matches = legacy_dayless_matches

            if matches:
                # Multiple ledger rows are safe only when they encode exactly
                # the same immutable snapshot. This also covers old Match Winner
                # ledgers that duplicated one issued row without betting-day
                # identity. Collapse lifecycle-only duplicates; never choose
                # between conflicting prices, probabilities or selections.
                unique = {}
                for publication in matches:
                    signature = _market_commitment_from_publication(commitment[0], publication)
                    unique.setdefault(signature, publication)
                matches = list(unique.values())

            if len(matches) != 1:
                if section in {"ace", "ace_winner", "double_faults", "sets", "games"}:
                    # Legacy conflicting publications must never be guessed.
                    # Make deliberate card-level suppression explicit so the
                    # pipeline integrity check can distinguish it from a
                    # serialization or market-section regression.
                    if quarantine_report is not None:
                        quarantine_report.append({
                            "event_id": commitment[0],
                            "market": "aces" if section == "ace" else "most_aces" if section == "ace_winner" else section,
                            "reason": (
                                "ambiguous_issued_legacy_snapshots"
                                if len(matches) > 1 else
                                "no_compatible_issued_snapshot"
                            ),
                        })
                    continue

                # Legacy Match Winner ledgers can contain conflicting rows that
                # were all marked published after repeated refreshes. The first
                # actual issuance is the immutable public commitment; later
                # published rows must not replace it. Resolve only when there is
                # one uniquely earliest valid issued_at timestamp.
                issued = []
                for publication in matches:
                    raw_issued_at = publication.get("issued_at")
                    try:
                        issued_at = datetime.fromisoformat(
                            str(raw_issued_at).replace("Z", "+00:00")
                        )
                    except (TypeError, ValueError):
                        continue
                    if issued_at.tzinfo is None:
                        continue
                    issued.append((issued_at, publication))
                if issued:
                    earliest = min(item[0] for item in issued)
                    earliest_rows = [item[1] for item in issued if item[0] == earliest]
                    earliest_unique = {}
                    for publication in earliest_rows:
                        signature = _market_commitment_from_publication(
                            commitment[0], publication
                        )
                        earliest_unique.setdefault(signature, publication)
                    if len(earliest_unique) == 1:
                        matches = list(earliest_unique.values())

                if len(matches) != 1:
                    # A current selector row must never block the whole betting-day
                    # publication only because a legacy ledger contains conflicting
                    # already-issued Match Winner snapshots. In the pipeline we have
                    # an immutable prior daily-offer source immediately afterwards;
                    # quarantine only this current row and let carry-forward restore
                    # the exact previously displayed card when ledger evidence
                    # matches it byte-for-byte. Direct callers without an explicit
                    # quarantine sink remain strict/fail-closed.
                    if (
                        quarantine_report is not None
                        and section in {"top_daily", "prime", "value", "doubles"}
                    ):
                        quarantine_report.append({
                            "event_id": commitment[0],
                            "market": "match_winner",
                            "section": section,
                            "reason": "ambiguous_issued_legacy_match_winner_snapshots",
                        })
                        continue
                    raise RuntimeError(f"Market feed/ledger mismatch for {section} event {commitment[0]}; no unique issued snapshot")

            snapshot = matches[0]
            # Keep the immutable issued publication next to the public card.
            # match_status.runtime_settled_results consumes this exact record
            # to build same-day Results rows from the external status snapshot.
            row["market_publications"] = [public_market_publication(snapshot)]
            if section in {"prime", "top_daily"}:
                row.pop("issued_probability", None)
                row.pop("added", None)
                row.pop("added_at", None)
                if type(snapshot.get("added")) is bool:
                    row["added"] = snapshot["added"]
                    if snapshot.get("added") and snapshot.get("issued_at"):
                        row["added_at"] = snapshot["issued_at"]
                if "issued_probability" in snapshot:
                    row["issued_probability"] = row["blend_probability"] = snapshot["issued_probability"]
            betting = row.get("betting")
            if isinstance(betting, dict):
                for field in ("odds", "model_probability", "edge", "expected_value", "fair_implied_probability", "captured_at", "provider_id", "selection"):
                    betting[field] = deepcopy(snapshot.get(field))
                # Never label a frozen legacy quote with a later candidate's book.
                if snapshot.get("market") == "match_winner":
                    from .match_winner_quote import PROVENANCE_FIELDS
                    for field in PROVENANCE_FIELDS:
                        betting.pop(field, None)
                        if field in snapshot:
                            betting[field] = deepcopy(snapshot[field])
            for field, source in (("probability", "model_probability"), ("odds", "odds"), ("edge", "edge"), ("expected_value", "expected_value"), ("fair_implied_probability", "fair_implied_probability"), ("pick", "selection"), ("selection", "selection")):
                if field in row or not betting:
                    row[field] = deepcopy(snapshot.get(source))
            # Prime cards read player probabilities rather than the flattened
            # market probability. Keep both presentations of this offer aligned.
            probability = snapshot.get("model_probability")
            players = [row.get("player1"), row.get("player2")]
            if isinstance(probability, (int, float)) and 0 <= probability <= 1 and all(isinstance(p, dict) for p in players):
                selected = [p for p in players if str(p.get("id")) == commitment[3]]
                if len(selected) == 1:
                    for player in players:
                        player["probability"] = probability if player is selected[0] else 1 - probability
                    row["confidence"] = max(probability, 1 - probability)
            if section in {"ace", "ace_winner", "double_faults", "sets", "games"}:
                for field in (
                    "projection", "opponent_projection", "reference_projection", "market_line",
                    "projection_gap", "projection_scope", "projection_metric",
                    "projection_direction", "projection_confidence", "projection_label",
                    "projection_kind", "projection_subject", "projection_samples",
                    "projection_unit", "best_of", "data_depth", "price_status",
                    "price_contract", "ou_side", "model_probability", "expected_value",
                    "provider_id", "captured_at", "odds_market_name",
                    "odds_source", "odds_bookmaker", "odds_provider_event_id",
                    "price_basis", "odds_contract_version",
                ):
                    if field in snapshot:
                        row[field] = deepcopy(snapshot.get(field))
                # Restore the exact issued Fortuna evidence, never leave a
                # newer archive's provenance on a frozen older price.
                for field in (
                    "odds_market_id", "odds_source_url", "odds_source_sha256",
                    "odds_scheduled_at", "odds_pair", "odds_over_option_id", "odds_under_option_id",
                ):
                    row.pop(field, None)
                    if field in snapshot:
                        row[field] = deepcopy(snapshot[field])
            restored_rows.append(row)

        if key_present:
            if key in {"sg_picks", "ace_picks"}:
                expected_market = "aces" if section == "ace" else "most_aces" if section == "ace_winner" else section
                untouched = [
                    item for item in result.get(key, []) or []
                    if not isinstance(item, dict)
                    or str(item.get("market") or "").strip().lower() != expected_market
                ]
                result[key] = untouched + restored_rows
            else:
                result[key] = restored_rows
    validate_market_publication_candidate(result, ledger)
    return result



def _row_betting_day(row, *, timezone_name="Europe/Bratislava", start_hour=6):
    """Resolve one public row to the BlinQ betting day (06:00 local boundary)."""
    if not isinstance(row, dict):
        return ""
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    explicit = str(row.get("betting_day") or betting.get("betting_day") or "").strip()
    if explicit:
        return explicit
    raw = row.get("scheduled_at") or row.get("start_at") or row.get("start_time") or row.get("date")
    if not raw:
        return ""
    try:
        moment = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except ValueError:
        return ""
    if moment.tzinfo is None:
        return ""
    zone = ZoneInfo(timezone_name)
    local = moment.astimezone(zone)
    boundary = local.replace(hour=int(start_hour), minute=0, second=0, microsecond=0)
    if local < boundary:
        boundary -= timedelta(days=1)
    return boundary.date().isoformat()


def _current_betting_day(now, *, timezone_name="Europe/Bratislava", start_hour=6):
    if now.tzinfo is None:
        raise ValueError("carry-forward now must be timezone-aware")
    zone = ZoneInfo(timezone_name)
    local = now.astimezone(zone)
    boundary = local.replace(hour=int(start_hour), minute=0, second=0, microsecond=0)
    if local < boundary:
        boundary -= timedelta(days=1)
    return boundary.date().isoformat()


def prepared_offer_clock(payload, now, *, timezone_name="Europe/Bratislava", start_hour=6):
    """C-011: instant whose betting day a prepared (pre-06:00) offer belongs to.

    Returns the opening 06:00 local instant of ``prepared_offer_day`` only when
    the payload is a strictly valid early generation for that day AND the real
    clock is still in exactly the previous betting day (D-1, never D-2 or
    earlier) and the generation is not future-dated. Otherwise returns ``now``
    unchanged, so payloads without ``prepared_offer_day`` (flag OFF) behave
    exactly as before. Never used for ``issued_at`` timestamps.
    """
    if not isinstance(payload, dict) or payload.get("prepared_offer_day") is None:
        return now
    from .feed import prepared_offer_fresh
    prepared = payload.get("prepared_offer_day")
    try:
        generated = datetime.fromisoformat(
            str(payload.get("generated_at") or "").replace("Z", "+00:00"))
    except ValueError:
        return now
    if not isinstance(now, datetime) or now.tzinfo is None:
        return now
    if not prepared_offer_fresh(payload, prepared, generated, now=now,
                                timezone_name=timezone_name, start_hour=start_hour):
        return now
    opening = datetime.fromisoformat(prepared).date()
    if _current_betting_day(now, timezone_name=timezone_name, start_hour=start_hour) \
            != (opening - timedelta(days=1)).isoformat():
        return now
    return datetime(opening.year, opening.month, opening.day, int(start_hour),
                    tzinfo=ZoneInfo(timezone_name)).astimezone(timezone.utc)


def assert_no_prepared_offer_regression(candidate_day, current_snapshot):
    """Refuse to replace an already prepared/confirmed later-day offer.

    After a C-011 early publication for day D (before 06:00), a generation
    still targeting D-1 must not overwrite the D snapshot/feed.
    """
    if not isinstance(current_snapshot, dict):
        return
    current_day = str(current_snapshot.get("betting_day") or "")
    if current_day and str(candidate_day) < current_day:
        raise RuntimeError(
            "Candidate offer day " + str(candidate_day)
            + " is older than the already prepared offer day " + current_day
            + "; refusing to overwrite it"
        )


def carry_forward_prepared_offer(
    feed, prior_sources, ledger, *, now, offer_now,
    timezone_name="Europe/Bratislava", start_hour=6,
):
    """C-011 carry-forward for an early generation prepared for the next day.

    The prepared day's sections are built on the offer clock. The still-
    current previous day keeps exactly its already *issued* rows, so members
    see an unchanged D-1 board until 06:00 and no new D-1 row is issued.
    """
    result, report = carry_forward_betting_day_market_rows(
        feed, prior_sources, ledger, now=offer_now,
        timezone_name=timezone_name, start_hour=start_hour,
    )
    previous, _ = carry_forward_betting_day_market_rows(
        feed, prior_sources, ledger, now=now,
        timezone_name=timezone_name, start_hour=start_hour,
    )
    index = _market_ledger_index(ledger)
    kept_previous = {}
    for key in dict.fromkeys(_MARKET_SECTION_KEYS.values()):
        rows = [row for row in previous.get(key) or []
                if isinstance(row, dict) and _issued_exact_market_row(row, key, index)]
        if rows:
            result[key] = rows + list(result.get(key) or [])
        kept_previous[key] = len(rows)
    report = {**report, "previous_day_issued_kept": kept_previous}
    result["market_selection"] = {
        **(result.get("market_selection") or {}),
        "daily_offer_snapshot": report,
    }
    return result, report


def _market_row_section(key, row):
    market = str(
        (row.get("betting") or {}).get("market")
        if isinstance(row.get("betting"), dict)
        else row.get("market") or ""
    ).strip().lower()
    market = market or str(
        row.get("market") or row.get("projection_metric") or ""
    ).strip().lower()
    if key == "ace_picks":
        return "double_faults" if market == "double_faults" else "ace_winner" if market == "most_aces" else "ace" if market == "aces" else ""
    if key == "sg_picks":
        return market if market in {"games", "sets"} else ""
    return {
        "top200_picks": "top200",
        "top_daily_picks": "top_daily",
        "prime_picks": "prime",
        "value_picks": "value",
        "doubles_picks": "doubles",
    }.get(key, "")


def _market_ledger_index(ledger):
    index = {}
    for source in ledger:
        if not isinstance(source, dict):
            continue
        event_id = str(source.get("event_id") or "").strip()
        if event_id:
            index[event_id] = source
    return index


def _immutable_issued_betting_day(publication, *, timezone_name, start_hour):
    """Infer a legacy issuance day only from its frozen pre-match start."""
    explicit = str(publication.get("betting_day") or "").strip()
    if explicit:
        return explicit
    frozen = publication.get("issued_snapshot")
    if not isinstance(frozen, dict):
        return ""
    return _row_betting_day({"scheduled_at": frozen.get("scheduled_at")},
                            timezone_name=timezone_name, start_hour=start_hour)


def _issued_exact_market_row(
    row, key, ledger_index, *, betting_day=None, timezone_name="Europe/Bratislava", start_hour=6,
):
    section = _market_row_section(key, row)
    if not section:
        return False
    try:
        commitment = _market_commitment_from_feed_row(row, section)
    except ValueError:
        return False
    source = ledger_index.get(commitment[0]) or {}
    for publication in source.get("market_publications", []) or []:
        if not isinstance(publication, dict):
            continue
        if not publication.get("issued_at"):
            continue
        if str(publication.get("publication_status") or "") != "published":
            continue
        if betting_day is not None:
            issued_day = _immutable_issued_betting_day(
                publication, timezone_name=timezone_name, start_hour=start_hour,
            )
            # Do not let a moved fixture promote a previously issued legacy
            # contract into a new daily offer. Unknown start evidence still
            # reaches the existing strict start check; it is not guessed here.
            if issued_day and issued_day != betting_day:
                continue
        try:
            if _market_commitment_from_publication(commitment[0], publication) == commitment:
                return True
        except ValueError:
            continue
    return False


def _market_row_identity(row, key, *, timezone_name="Europe/Bratislava", start_hour=6):
    section = _market_row_section(key, row)
    if not section:
        return None
    event_id = str(row.get("event_id") or "").strip()
    # One immutable public choice per event + section + day.
    # A later model/price flip must not replace or duplicate an issued pick.
    return (
        event_id,
        section,
        _row_betting_day(
            row,
            timezone_name=timezone_name,
            start_hour=start_hour,
        ),
    )


def _market_row_before_cutoff(row, now, cutoff_minutes=PUBLICATION_CUTOFF_MINUTES, *, selection_boundary=None):
    # Recovery can carry both the original schedule and an updated start.
    starts = [row[field] for field in ("scheduled_at", "start_at", "start_time")
              if row.get(field) is not None]
    cutoff = now + timedelta(minutes=max(0, int(cutoff_minutes)))
    for raw in starts:
        try:
            scheduled = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        except ValueError:
            return False
        if scheduled.utcoffset() is None or scheduled <= cutoff:
            return False
        if selection_boundary is not None and scheduled < selection_boundary:
            return False
    return bool(starts)


def _offer_match_market(row):
    betting = row.get("betting") or {}
    match = str(row.get("match_id") or row.get("event_id") or "").strip()
    market = str(betting.get("market") or row.get("market") or "").strip().lower()
    return (match, market) if match and market else None


def _issued_offer_keys(ledger, day):
    return {(str(source.get("match_id") or source.get("event_id") or "").strip(),
             str(pub.get("market") or "").strip().lower())
            for source in ledger if isinstance(source, dict)
            for pub in source.get("market_publications") or [] if isinstance(pub, dict)
            and pub.get("publication_status") == "published" and pub.get("issued_at")
            and pub.get("betting_day") == day}


def validate_issued_offer_preserved(feed, ledger, day):
    """Refuse an incomplete replay if neither prior source restored an issued contract."""
    expected = {_market_commitment_from_publication(source.get("event_id"), pub)
                for source in ledger if isinstance(source, dict)
                for pub in source.get("market_publications") or [] if isinstance(pub, dict)
                and pub.get("section") in _MARKET_SECTION_KEYS and pub.get("betting_day") == day
                and pub.get("publication_status") == "published" and pub.get("issued_at")}
    if not expected:
        return
    for section, key in _MARKET_SECTION_KEYS.items():
        for row in _section_feed_rows(feed, section, key):
            expected.discard(_market_commitment_from_feed_row(row, section))
    if expected:
        raise RuntimeError("Prepared offer omits an already-issued market contract")


# Freeze premium categories after the first confirmed morning publication.
# PRIME, sets/games, settlement and historical Results remain independent.
DAILY_TELEGRAM_MARKET_KEYS = ("top_daily_picks", "value_picks", "ace_picks")
DAILY_TELEGRAM_SECTIONS = frozenset(("top_daily", "value", "ace", "ace_winner", "double_faults"))


def _row_intraday_cutoff(row, default):
    """Deploy steps may not see the admin env; trust the cutoff stamped at append."""
    try:
        value = int(row.get("intraday_cutoff_min"))
    except (TypeError, ValueError):
        return default
    return max(PUBLICATION_CUTOFF_MINUTES, min(240, value))


def intraday_append_settings():
    """Owner switch: after the confirmed morning offer, hourly refreshes may only
    APPEND new picks (issued rows stay immutable), with a larger start cutoff."""
    raw = str(os.environ.get("TBT_INTRADAY_APPEND", "true")).strip().lower()
    enabled = raw not in ("0", "false", "no", "off")
    try:
        cutoff = int(float(os.environ.get("TBT_INTRADAY_CUTOFF_MIN") or 30))
    except ValueError:
        cutoff = 30
    return enabled, max(PUBLICATION_CUTOFF_MINUTES, min(240, cutoff))


def daily_telegram_offer_locked(
    ledger, *, now=None, timezone_name="Europe/Bratislava", start_hour=6,
):
    """Use immutable issued ledger evidence even if the prior snapshot is stale."""
    if not isinstance(ledger, list):
        raise ValueError("Invalid frozen offer ledger")
    now = now or datetime.now(timezone.utc)
    day = _current_betting_day(now, timezone_name=timezone_name, start_hour=start_hour)
    return any(
        isinstance(source, dict)
        and isinstance(publication, dict)
        and publication.get("issued_at")
        and publication.get("publication_status") == "published"
        and publication.get("section") in DAILY_TELEGRAM_SECTIONS
        and (_immutable_issued_betting_day(publication, timezone_name=timezone_name, start_hour=start_hour)
             or _row_betting_day(source, timezone_name=timezone_name, start_hour=start_hour)) == day
        for source in ledger
        for publication in ((source.get("market_publications") or []) if isinstance(source, dict) else [])
    )


# A deployment takes minutes, so a pick this close to its cutoff is left out at once.
EXPIRED_INTRADAY_MARGIN_MINUTES = 10


def omit_expired_intraday_rows(
    feed, ledger, *, now=None, deployed=None, timezone_name="Europe/Bratislava", start_hour=6,
):
    """Leave out never-issued intraday picks that reached their start cutoff.

    Such a pick can no longer be published and must not stop the whole deploy.
    Issued rows, rows of any other origin and rows without a valid start clock
    stay, so the freeze guard below still judges them.

    ``deployed`` is the feed prepared earlier in the same release: only rows it
    already left out are removed, so later steps compare equal content.
    """
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid frozen offer inputs")
    now = now or datetime.now(timezone.utc)
    # A release may be prepared just before the betting day turns and be
    # confirmed after it, so later steps also accept the day it started on.
    clocks = [now] if deployed is None else [now, now - timedelta(hours=2)]
    days = {
        _current_betting_day(clock, timezone_name=timezone_name, start_hour=start_hour)
        for clock in clocks
        if daily_telegram_offer_locked(
            ledger, now=clock, timezone_name=timezone_name, start_hour=start_hour)
    }
    if not days:
        return feed, {}
    index = _market_ledger_index(ledger)
    default_cutoff = intraday_append_settings()[1]
    result, omitted = feed, {}
    for key in DAILY_TELEGRAM_MARKET_KEYS:
        rows = feed.get(key) or []
        if not isinstance(rows, list):
            raise ValueError("Invalid frozen offer category: " + key)
        retained = None if deployed is None else {
            _market_commitment_from_feed_row(row, _market_row_section(key, row))
            for row in deployed.get(key) or []
            if isinstance(row, dict) and row.get("publication_source") == "intraday"
        }
        kept = []
        for row in rows:
            expired = (
                isinstance(row, dict)
                and row.get("publication_source") == "intraday"
                and _row_betting_day(row, timezone_name=timezone_name, start_hour=start_hour) in days
                and not _issued_exact_market_row(row, key, index)
                and _market_row_starts_by(
                    row, now + timedelta(minutes=_row_intraday_cutoff(row, default_cutoff)
                                         + EXPIRED_INTRADAY_MARGIN_MINUTES))
                and (retained is None or _market_commitment_from_feed_row(
                    row, _market_row_section(key, row)) not in retained)
            )
            if not expired:
                kept.append(row)
        if len(kept) != len(rows):
            if result is feed:
                result = dict(feed)
            result[key] = kept
            omitted[key] = len(rows) - len(kept)
    return result, omitted


def _market_row_starts_by(row, limit):
    """True only when every known start clock is valid and one is not after limit."""
    starts = []
    for field in ("scheduled_at", "start_at", "start_time"):
        if row.get(field) is None:
            continue
        try:
            start = datetime.fromisoformat(str(row[field]).replace("Z", "+00:00"))
        except ValueError:
            return False
        if start.utcoffset() is None:
            return False
        starts.append(start)
    return any(start <= limit for start in starts)


def validate_no_late_telegram_offer_rows(
    feed, ledger, *, now=None, timezone_name="Europe/Bratislava", start_hour=6,
):
    """Refuse new morning-offer contracts before Azure deploy.

    A confirmed release snapshot may be superseded by an unconfirmed candidate
    during a concurrent refresh, so the immutable issued ledger is the guard.
    """
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid frozen offer inputs")
    now = now or datetime.now(timezone.utc)
    day = _current_betting_day(now, timezone_name=timezone_name, start_hour=start_hour)
    locked = daily_telegram_offer_locked(
        ledger, now=now, timezone_name=timezone_name, start_hour=start_hour,
    )
    if not locked:
        return {"locked": False, "betting_day": day, "new": 0}
    index = _market_ledger_index(ledger)
    intraday, intraday_cutoff = intraday_append_settings()
    new = {}
    for key in DAILY_TELEGRAM_MARKET_KEYS:
        rows = feed.get(key) or []
        if not isinstance(rows, list):
            raise ValueError("Invalid frozen offer category: " + key)
        extra = sum(
            isinstance(row, dict)
            and _row_betting_day(row, timezone_name=timezone_name, start_hour=start_hour) == day
            and not _issued_exact_market_row(row, key, index)
            # Intraday append: a not-yet-issued row is legal only while its
            # match is still safely before the intraday cutoff.
            and not (intraday and row.get("publication_source") == "intraday"
                     and _market_row_before_cutoff(row, now, _row_intraday_cutoff(row, intraday_cutoff)))
            for row in rows
        )
        if extra:
            new[key] = extra
    if new:
        raise RuntimeError(
            "Already-issued morning offer cannot acquire new Telegram-category picks: "
            + ", ".join(f"{key}={count}" for key, count in sorted(new.items()))
        )
    return {"locked": True, "betting_day": day, "new": 0, "intraday_append": intraday}


def _top_display_probability(row):
    """Use the same adjusted confidence as the public TOP card."""
    betting = row.get("betting") if isinstance(row.get("betting"), dict) else {}
    for value in (row.get("blinq_probability"), betting.get("blinq_probability"), row.get("probability")):
        if value is None:
            continue
        try:
            probability = float(value)
        except (ValueError, TypeError):
            continue
        if 0 <= probability <= 100:
            return probability / 100 if probability > 1 else probability
    return None


def carry_forward_betting_day_market_rows(
    feed,
    prior_feed,
    ledger,
    *,
    now=None,
    timezone_name="Europe/Bratislava",
    start_hour=6,
    publication_cutoff_minutes=PUBLICATION_CUTOFF_MINUTES,
):
    """Keep the public offer monotonic for one BlinQ betting day.

    prior_feed may be one dict or an ordered list of sources. Passing both the
    daily snapshot and previous feed makes recovery resilient even when one
    source is accidentally empty or incomplete.

    Old rows are carried only when immutable ledger evidence proves they were
    already published. New rows append only while they are safely before the
    publish cutoff and the category is not locked by the confirmed daily offer.
    Existing rows never disappear merely because an event starts.
    """
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid daily snapshot artifacts")
    if isinstance(prior_feed, dict):
        prior_sources = [prior_feed]
    elif isinstance(prior_feed, (list, tuple)) and all(isinstance(item, dict) for item in prior_feed):
        prior_sources = list(prior_feed)
    else:
        raise ValueError("Invalid daily snapshot prior sources")

    now = now or datetime.now(timezone.utc)
    day = _current_betting_day(now, timezone_name=timezone_name, start_hour=start_hour)
    result = deepcopy(feed)
    ledger_index = _market_ledger_index(ledger)
    frozen_after_confirmation = daily_telegram_offer_locked(
        ledger, now=now, timezone_name=timezone_name, start_hour=start_hour,
    ) or any(
        source.get("confirmed_only") is True
        and source.get("betting_day") == day
        # A successful empty confirmation is not an issued premium offer.
        # PRIME and other independent sections cannot lock the first TOP/VALUE/ACES.
        and any(isinstance(source.get(key), list) and source[key]
                for key in DAILY_TELEGRAM_MARKET_KEYS)
        for source in prior_sources
    )

    intraday_enabled, intraday_cutoff = intraday_append_settings()
    occupied = _issued_offer_keys(ledger, day)
    supplement = bool(occupied) or frozen_after_confirmation
    for source in prior_sources:
        for key in set(_MARKET_SECTION_KEYS.values()):
            for row in source.get(key) or []:
                if (isinstance(row, dict) and _row_betting_day(row, timezone_name=timezone_name,
                        start_hour=start_hour) == day and _issued_exact_market_row(row, key, ledger_index)):
                    occupied.add(_offer_match_market(row))

    report = {
        "betting_day": day,
        "carried": {},
        "new": {},
        "skipped_cutoff": {},
        "skipped_top_fallback": {},
        "skipped_post_confirmation": {},
        "intraday_new": {},
        "moved_from_another_day": {},
        "top_core_available": {},
        "total": {},
    }
    confirmed_today = {
        (key, _market_row_identity(row, key, timezone_name=timezone_name, start_hour=start_hour))
        for source in prior_sources
        if source.get("confirmed_only") is True and source.get("betting_day") == day
        for key in DAILY_TELEGRAM_MARKET_KEYS
        for row in source.get(key) or [] if isinstance(row, dict)
    }

    def moved_into_day(row, key):
        """A pick issued for another day whose match was moved past 06:00.

        It settles where it was issued. After today's offer is confirmed it must
        not join it: that stopped every hourly refresh on 19 December 2026.
        """
        return (frozen_after_confirmation and key in DAILY_TELEGRAM_MARKET_KEYS
                and _issued_exact_market_row(row, key, ledger_index)
                and not _issued_exact_market_row(row, key, ledger_index, betting_day=day,
                                                 timezone_name=timezone_name, start_hour=start_hour)
                and (key, _market_row_identity(row, key, timezone_name=timezone_name,
                                               start_hour=start_hour)) not in confirmed_today)

    processed_keys = set()
    for section, key in _MARKET_SECTION_KEYS.items():
        if key in processed_keys:
            continue
        processed_keys.add(key)

        current_rows = result.get(key) if isinstance(result.get(key), list) else []
        prior_rows = []
        for source in prior_sources:
            rows = source.get(key) if isinstance(source.get(key), list) else []
            prior_rows.extend(rows)
        moved = sum(isinstance(row, dict)
                    and _row_betting_day(row, timezone_name=timezone_name, start_hour=start_hour) == day
                    and moved_into_day(row, key) for row in prior_rows + current_rows)
        if moved:
            report["moved_from_another_day"][key] = moved
            prior_rows = [row for row in prior_rows if not isinstance(row, dict) or not moved_into_day(row, key)]
            current_rows = [row for row in current_rows if not isinstance(row, dict) or not moved_into_day(row, key)]

        kept = []
        seen = set()
        carried = 0

        for row in prior_rows:
            if not isinstance(row, dict):
                continue
            if _row_betting_day(
                row,
                timezone_name=timezone_name,
                start_hour=start_hour,
            ) != day:
                continue
            if not _issued_exact_market_row(row, key, ledger_index):
                continue
            ident = _market_row_identity(
                row,
                key,
                timezone_name=timezone_name,
                start_hour=start_hour,
            )
            if not ident or ident in seen:
                continue
            carried_row = deepcopy(row)
            carried_row.pop("winner_wave", None)  # refreshed separately after publication integrity
            kept.append(carried_row)
            seen.add(ident)
            carried += 1

        # Later refreshes preserve issued morning picks, but the fresh selector
        # can see fewer core picks after those morning matches have started.
        # Before admitting NEW 65–67% fallbacks, count all eligible core picks
        # across both the immutable daily offer and current discovery.
        core_floor, core_minimum = 0.68, 5
        core_ids = set()
        if key == "top_daily_picks":
            config = (result.get("market_selection") or {}).get("top_daily_rule") or {}
            if isinstance(config, dict):
                try:
                    core_floor = float(config.get("core_min_probability", 0.68))
                    core_minimum = max(1, int(config.get("fallback_only_if_core_count_below", 5)))
                except (ValueError, TypeError):
                    core_floor, core_minimum = 0.68, 5
            for row in kept:
                if (_top_display_probability(row) or 0) + 1e-12 >= core_floor:
                    core_ids.add(_market_row_identity(row, key, timezone_name=timezone_name, start_hour=start_hour))
            for row in current_rows:
                if not isinstance(row, dict) or _row_betting_day(row, timezone_name=timezone_name, start_hour=start_hour) != day:
                    continue
                ident = _market_row_identity(row, key, timezone_name=timezone_name, start_hour=start_hour)
                if not ident or ident in seen:
                    continue
                if not (_issued_exact_market_row(row, key, ledger_index)
                        or _market_row_before_cutoff(row, now, publication_cutoff_minutes)):
                    continue
                if (_top_display_probability(row) or 0) + 1e-12 >= core_floor:
                    core_ids.add(ident)

        new_count = 0
        skipped_cutoff = 0
        skipped_top_fallback = 0
        skipped_post_confirmation = 0
        intraday_new = 0
        for row in current_rows:
            if not isinstance(row, dict):
                continue
            if _row_betting_day(
                row,
                timezone_name=timezone_name,
                start_hour=start_hour,
            ) != day:
                continue
            ident = _market_row_identity(
                row,
                key,
                timezone_name=timezone_name,
                start_hour=start_hour,
            )
            if not ident or ident in seen:
                continue

            already_published = _issued_exact_market_row(row, key, ledger_index)
            intraday_row = False
            if (frozen_after_confirmation and key in DAILY_TELEGRAM_MARKET_KEYS
                    and not already_published):
                if not intraday_enabled:
                    skipped_post_confirmation += 1
                    continue
                if not _market_row_before_cutoff(row, now, intraday_cutoff):
                    skipped_cutoff += 1
                    continue
                intraday_row = True
            market_key = _offer_match_market(row)
            if supplement and not already_published and (not market_key or market_key in occupied):
                continue
            if not already_published and not _market_row_before_cutoff(
                row,
                now,
                publication_cutoff_minutes,
            ):
                skipped_cutoff += 1
                continue
            if key == "value_picks" and not already_published:
                from .market_selection import VALUE_LIMIT
                if VALUE_LIMIT is not None and len(kept) >= VALUE_LIMIT:
                    # Owner 2026-12-20: at most VALUE_LIMIT VALUE picks a day,
                    # counting picks already issued earlier in the same day.
                    continue
            if (key == "top_daily_picks" and not already_published
                    and type(row.get("added")) is not bool
                    and len(core_ids) >= core_minimum
                    and (_top_display_probability(row) or 0) + 1e-12 < core_floor):
                # A never-issued weak pick can be skipped. A previously issued
                # one is immutable and must remain visible and settle normally.
                skipped_top_fallback += 1
                continue

            if key == "top_daily_picks" and not already_published and row.get("added") is True:
                from .top_blend import ADDED_TOP_LIMIT
                if not intraday_enabled or sum(x.get("added") is True for x in kept) >= ADDED_TOP_LIMIT:
                    continue
                if not _market_row_before_cutoff(row, now, intraday_cutoff):
                    skipped_cutoff += 1
                    continue
                intraday_row = True
            added = deepcopy(row)
            if intraday_row:
                added["publication_source"] = "intraday"
                added["intraday_cutoff_min"] = intraday_cutoff
                added.setdefault("intraday_published_at", now.isoformat())
                intraday_new += 1
            kept.append(added)
            seen.add(ident)
            occupied.add(market_key)
            new_count += 1

        result[key] = kept
        report["carried"][key] = carried
        report["new"][key] = new_count
        report["skipped_cutoff"][key] = skipped_cutoff
        report["skipped_top_fallback"][key] = skipped_top_fallback
        report["skipped_post_confirmation"][key] = skipped_post_confirmation
        report["intraday_new"][key] = intraday_new
        if key == "top_daily_picks":
            report["top_core_available"][key] = len(core_ids)
        report["total"][key] = len(kept)

    validate_issued_offer_preserved(result, ledger, day)
    result["market_selection"] = {
        **(result.get("market_selection") or {}),
        "daily_offer_snapshot": report,
    }
    return result, report

def build_daily_offer_snapshot(
    feed, *, now=None, timezone_name="Europe/Bratislava", start_hour=6,
    offer_day_now=None,
):
    """Persist only the current betting-day public offer rows.

    This is deliberately separate from feed.json. A later refresh may legitimately
    have zero future fixtures, but that must never erase rows users already saw
    earlier in the same BlinQ day. Pending rows may be present in this snapshot;
    carry_forward_betting_day_market_rows still requires issued ledger evidence
    before it carries a row after it disappears from current discovery.
    """
    if not isinstance(feed, dict):
        raise ValueError("Invalid daily offer feed")
    now = now or datetime.now(timezone.utc)
    # C-011: the day may come from the prepared-offer clock; generated_at
    # always stays the real time.
    day = _current_betting_day(offer_day_now or now, timezone_name=timezone_name,
                               start_hour=start_hour)
    snapshot = {
        "schema": 1,
        "betting_day": day,
        "generated_at": now.astimezone(timezone.utc).isoformat(),
    }
    if feed.get("prepared_offer_day") is not None and feed.get("prepared_offer_day") == day:
        snapshot["prepared_offer_day"] = day
    totals = {}
    for key in dict.fromkeys(_MARKET_SECTION_KEYS.values()):
        rows = feed.get(key) if isinstance(feed.get(key), list) else []
        kept = [
            deepcopy(row)
            for row in rows
            if isinstance(row, dict)
            and _row_betting_day(
                row,
                timezone_name=timezone_name,
                start_hour=start_hour,
            ) == day
        ]
        for card in kept:
            card.pop("winner_wave", None)  # never freeze a display-only refresh into issuance
        snapshot[key] = kept
        totals[key] = len(kept)
    snapshot["totals"] = totals
    # Telegram's _daily_rows must see the same current TOP policy as the web.
    rule = (feed.get("market_selection") or {}).get("top_daily_rule")
    if isinstance(rule, dict):
        snapshot["market_selection"] = {"top_daily_rule": deepcopy(rule)}
    return snapshot


def final_offer_digest(snapshot):
    """Hash the exact frozen premium offer and its TOP selector policy.

    The digest is stored inside the manifest-verified private confirmed release.
    It is *not* inferred from a mutable website page or live odds.
    """
    if not isinstance(snapshot, dict):
        raise ValueError("Invalid daily offer finality source")
    payload = {
        "betting_day": snapshot.get("betting_day"),
        "source_feed_generated_at": snapshot.get("source_feed_generated_at"),
        "top_daily_rule": ((snapshot.get("market_selection") or {}).get("top_daily_rule")),
        "sections": {
            key: snapshot.get(key)
            for key in ("top_daily_picks", "value_picks", "ace_picks")
        },
    }
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()



def _frozen_access_contract(ui_config):
    """Keep only non-sensitive entitlement rules effective at issuance."""
    if not isinstance(ui_config, dict):
        return None
    hub = ((ui_config.get("dashboard") or {}).get("daily_hub") or {})
    tabs = hub.get("tabs") if isinstance(hub, dict) else {}
    frozen_tabs = {}
    allowed_plans = ("rookie", "pro", "elite", "legend", "goat")
    allowed_rule_keys = (
        "visible_rows", "blur_remaining", "see_all", "selection_mode",
        "display_state", "tab_enabled", "row_overrides",
    )
    if isinstance(tabs, dict):
        for tab_id, raw_tab in tabs.items():
            if not isinstance(raw_tab, dict):
                continue
            plans = raw_tab.get("plans") if isinstance(raw_tab.get("plans"), dict) else {}
            frozen_plans = {}
            for plan in allowed_plans:
                raw_rule = plans.get(plan)
                if not isinstance(raw_rule, dict):
                    continue
                frozen_plans[plan] = {
                    key: deepcopy(raw_rule.get(key))
                    for key in allowed_rule_keys
                    if key in raw_rule
                }
            frozen_tabs[str(tab_id)] = {
                "enabled": raw_tab.get("enabled") is not False,
                "plans": frozen_plans,
            }
    return {
        "schema": 1,
        "source": "effective_ui_config_at_issuance",
        "ui_patch": str(ui_config.get("ui_patch") or ""),
        "access_contract_revision": ui_config.get("access_contract_revision"),
        "daily_hub_enabled": hub.get("enabled") is not False if isinstance(hub, dict) else True,
        "tabs": frozen_tabs,
    }


def build_confirmed_daily_offer_snapshot(
    feed,
    ledger,
    *,
    now=None,
    timezone_name="Europe/Bratislava",
    start_hour=6,
    ui_config=None,
    offer_day_now=None,
):
    """Persist only rows that the ledger proves were actually published."""
    if not isinstance(feed, dict) or not isinstance(ledger, list):
        raise ValueError("Invalid confirmed daily offer artifacts")
    snapshot = build_daily_offer_snapshot(
        feed,
        now=now,
        timezone_name=timezone_name,
        start_hour=start_hour,
        offer_day_now=offer_day_now,
    )
    ledger_index = _market_ledger_index(ledger)
    totals = {}
    for key in dict.fromkeys(_MARKET_SECTION_KEYS.values()):
        rows = snapshot.get(key) if isinstance(snapshot.get(key), list) else []
        kept = [
            deepcopy(row)
            for row in rows
            if isinstance(row, dict)
            and _issued_exact_market_row(
                row, key, ledger_index, betting_day=snapshot["betting_day"],
                timezone_name=timezone_name, start_hour=start_hour,
            )
        ]
        snapshot[key] = kept
        totals[key] = len(kept)
    snapshot["totals"] = totals
    snapshot["confirmed_only"] = True
    # Confirmation time and the deployed web feed's generation are distinct.
    # The Telegram website parity check must compare the immutable source
    # generation, never the timestamp of a later idempotent confirmation.
    snapshot["source_feed_generated_at"] = feed.get("generated_at")
    # Signed finality certificate: Telegram is driven by this confirmed private
    # offer, irrespective of the order in which the web client displays it.
    snapshot["final_offer"] = {
        "schema": 1,
        "status": "final",
        "betting_day": snapshot["betting_day"],
        "confirmed_at": snapshot["generated_at"],
        "premium_sha256": final_offer_digest(snapshot),
    }
    access_contract = _frozen_access_contract(ui_config)
    if access_contract is not None:
        snapshot["access_contract"] = access_contract
    return snapshot

def _prepared_model_version(card, publication):
    version = str(card.get("model_version") or publication.get("model_version") or "").strip()
    if version:
        return version
    doubles = card.get("doubles") if isinstance(card.get("doubles"), dict) else {}
    return str(doubles.get("model") or "").strip()


def _prepared_player_ranks(card):
    players = {}
    for side in ("player1", "player2"):
        player = card.get(side) if isinstance(card.get(side), dict) else {}
        rank = player.get("rank")
        try:
            number = float(rank) if rank is not None else None
        except (ValueError, TypeError):
            number = None
        if number is not None and not 0 < number < float("inf"):
            number = None
        players[side] = {
            "id": str(player.get("id") or ""),
            "rank": int(number) if number is not None else None,
            "probability": player.get("probability"),
        }
    return players


def _prepared_native_identity(card,row):
    """Only matching prospective native identity and names enter the frozen witness."""
    from .actual_start_receipts import row_identity
    identities=[row_identity(r) if isinstance(r.get('clv_native_identity'),dict) else None for r in (card,row)]
    if not identities[0] or identities[0]!=identities[1]:
        return {}
    for side in ('player1','player2'):
        a,b=card.get(side),row.get(side)
        if not isinstance(a,dict) or not isinstance(b,dict) or str(a.get('id'))!=str(b.get('id')) or not isinstance(a.get('name'),str) or not a['name'].strip() or a['name']!=b.get('name'):
            return {}
    return {'tournament_id':identities[0]['tournament_id'],'season_id':identities[0]['season_id'],'players':{side:{**_prepared_player_ranks(card)[side],'name':card[side]['name']} for side in ('player1','player2')}}


def _prepared_sg_clv_quote(card,pub,now):
    """Preserve exact SG quote evidence, without repurposing winner-market provenance."""
    from .actual_start_receipts import aware
    market=card.get('market')
    if market not in ('sets','games') or pub.get('market')!=market or card.get('betting') or card.get('match_winner_market'):
        return {}
    fields=('odds_source','odds_bookmaker','odds_provider_event_id','odds_scheduled_at','odds_market_id','captured_at','market_line','selection_id','odds','price_status','provider_id','odds_bookmaker_count','odds_price_basis')
    if any(card.get(k)!=pub.get(k) for k in fields):
        return {}
    if card.get('odds_source')!='pulse_sk' or card.get('odds_bookmaker') not in ('Niké','Tipsport','Fortuna SK') or not card.get('odds_provider_event_id') or card.get('price_status')!='priced_projection':
        return {}
    if card.get('odds_bookmaker_count') not in (None,1) or card.get('odds_price_basis')=='classical_median':
        return {}
    issue_quote=aware(card.get('captured_at')); schedule=aware(card.get('scheduled_at')); source_schedule=aware(card.get('odds_scheduled_at'))
    if not issue_quote or not schedule or source_schedule!=schedule or not issue_quote<=now<schedule:
        return {}
    sid=str(card.get('selection_id') or '').split(':');line=card.get('market_line');odds=card.get('odds')
    if len(sid)!=3 or sid[0]!=market or sid[1] not in ('over','under') or type(line) not in (int,float) or not 0.5<=line<=60.5 or line%1!=0.5 or type(odds) not in (int,float) or not 1<odds<1000:
        return {}
    try:
        if float(sid[2])!=line:return {}
    except ValueError:return {}
    return {**{k:deepcopy(card[k]) for k in fields if card.get(k) is not None},'ou_side':sid[1], 'odds_bookmaker_count':1}


def _clv_confirmation_witness(card,row,pub,prepared,now):
    """Confirm independently frozen CLV identity/quote against the actual deployed card.

    This evidence is optional; missing or changed metadata must not change an
    otherwise valid issued market or rewrite any historical snapshot.
    """
    from .actual_start_receipts import aware
    try:
        native=_prepared_native_identity(card,row)
        if not native or any(native.get(k)!=prepared.get(k) for k in ('tournament_id','season_id')):
            return None
        for side in ('player1','player2'):
            if any(native['players'][side].get(k)!=prepared.get('players',{}).get(side,{}).get(k) for k in ('id','name')):
                return None
        schedule=aware(card.get('scheduled_at')); prepared_at=aware(prepared.get('prepared_at'))
        if not schedule or schedule!=aware(prepared.get('scheduled_at')) or not prepared_at or not prepared_at<=now<schedule:
            return None
        if pub.get('market') in ('sets','games'):
            sg=_prepared_sg_clv_quote(card,pub,prepared_at)
            if not sg or not sg.get('odds_market_id') or any(prepared.get(k)!=v for k,v in sg.items()):
                return None
            if prepared.get('betting') or prepared.get('two_way_match_winner'):
                return None
        elif pub.get('market')=='match_winner':
            betting=card.get('betting'); market=card.get('match_winner_market')
            if not isinstance(betting,dict) or not betting or not isinstance(market,dict) or not market:
                return None
            if betting!=prepared.get('betting') or market!=prepared.get('two_way_match_winner'):
                return None
            quote=aware(betting.get('captured_at'))
            if not quote or quote!=aware(market.get('captured_at')) or not quote<=prepared_at or prepared.get('market_captured_at')!=betting.get('captured_at'):
                return None
        else:
            return None
        digest=hashlib.sha256(json.dumps(prepared,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
        return {'schema':1,'source':'deployed_card_prepared_reverified','issued_at':now.isoformat(),'prepared_sha256':digest}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return None


def _validate_two_way_market_evidence(card, *, event_id, section):
    market = card.get("match_winner_market")
    if not isinstance(market, dict):
        raise RuntimeError(
            f"{section} event {event_id} lacks two-way Match Winner evidence"
        )
    required = (
        "player1_odds",
        "player2_odds",
        "player1_implied_probability",
        "player2_implied_probability",
        "captured_at",
        "provider_id",
    )
    missing = [name for name in required if market.get(name) in (None, "")]
    if missing:
        raise RuntimeError(
            f"{section} event {event_id} incomplete two-way market evidence: "
            + ", ".join(missing)
        )
    return deepcopy(market)


def prepare_market_publication_evidence(ledger, deployed_feed, now=None):
    """Freeze every pending market card before any public Azure deployment."""
    now = now or datetime.now(timezone.utc)
    validate_market_publication_candidate(deployed_feed, ledger)

    deployed_rows = {}
    for section, key in _MARKET_SECTION_KEYS.items():
        for position, card in enumerate(_section_feed_rows(deployed_feed, section, key), start=1):
            commitment = _market_commitment_from_feed_row(card, section)
            deployed_rows.setdefault(commitment, []).append((position, card))

    market_selection = (
        deployed_feed.get("market_selection")
        if isinstance(deployed_feed.get("market_selection"), dict) else {}
    )
    rule_keys = {
        "top200": "top200_rule",
        "top_daily": "top_daily_rule",
        "prime": "prime_rule",
        "value": "value_rule",
        "doubles": "doubles_rule",
    }

    prepared_ledger = []
    prepared_count = 0
    for source in ledger:
        row = dict(source)
        event_id = str(row.get("event_id") or "").strip()
        publications = [
            dict(item)
            for item in row.get("market_publications", []) or []
            if isinstance(item, dict)
        ]
        for publication in publications:
            if publication.get("issued_at") or publication.get("publication_status") == "published":
                continue
            section = str(publication.get("section") or "").strip()
            commitment = _market_commitment_from_publication(event_id, publication)
            candidates = deployed_rows.get(commitment) or []
            if section not in _MARKET_SECTION_KEYS or not candidates:
                continue
            if len(candidates) != 1:
                raise RuntimeError(
                    f"Ambiguous pre-deploy market evidence for {section} event {event_id}"
                )
            position, card = candidates[0]
            betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
            model_version = _prepared_model_version(card, publication)
            if str(publication.get("market") or "") == "match_winner":
                if section in {"top_daily", "prime", "value", "doubles"} and not model_version:
                    raise RuntimeError(
                        f"{section} event {event_id} lacks model identity before deploy"
                    )
                two_way = _validate_two_way_market_evidence(
                    card, event_id=event_id, section=section
                )
            else:
                two_way = None

            publication["model_version"] = model_version or publication.get("model_version")
            publication["prepared_snapshot"] = {
                "schema": 2,
                "source": "pre_deploy_feed",
                "prepared_at": now.isoformat(),
                "feed_generated_at": deployed_feed.get("generated_at"),
                "commitment_sha256": _prepared_market_commitment_hash(commitment),
                "event_id": event_id,
                "section": section,
                "market": publication.get("market"),
                "selection": publication.get("selection"),
                "selection_id": publication.get("selection_id"),
                "offer_position": position,
                "scheduled_at": card.get("scheduled_at"),
                "model_version": model_version or None,
                "model_probability": (
                    betting.get("model_probability")
                    if betting else publication.get("model_probability")
                ),
                "blinq_probability": (
                    _top_display_probability(card)
                    if section in {"top_daily", "prime", "value"} else
                    card.get("probability")
                ),
                "odds": (
                    betting.get("odds")
                    if betting else publication.get("odds")
                ),
                "fair_implied_probability": (
                    betting.get("fair_implied_probability")
                    if betting else publication.get("fair_implied_probability")
                ),
                "edge": (
                    betting.get("edge")
                    if betting else publication.get("edge")
                ),
                "expected_value": (
                    betting.get("expected_value")
                    if betting else publication.get("expected_value")
                ),
                "provider_id": (
                    betting.get("provider_id")
                    if betting else publication.get("provider_id")
                ),
                "market_captured_at": (
                    betting.get("captured_at")
                    if betting else publication.get("captured_at")
                ),
                "betting": deepcopy(betting) if betting else None,
                "two_way_match_winner": two_way,
                "players": _prepared_player_ranks(card),
                "quality": (
                    deepcopy(card.get("quality"))
                    if isinstance(card.get("quality"), dict) else None
                ),
                "stats_available": (
                    card.get("stats_available")
                    if isinstance(card.get("stats_available"), bool) else None
                ),
                "data_depth": card.get("data_depth"),
                "selector_contract": (
                    deepcopy(market_selection.get(rule_keys.get(section)))
                    if isinstance(market_selection.get(rule_keys.get(section)), dict)
                    else None
                ),
                "projection": {
                    key: deepcopy(card.get(key))
                    for key in (
                        "projection",
                        "opponent_projection",
                        "reference_projection",
                        "market_line",
                        "projection_gap",
                        "projection_scope",
                        "projection_metric",
                        "projection_direction",
                        "projection_confidence",
                        "projection_label",
                        "projection_kind",
                        "projection_subject",
                        "projection_samples",
                        "projection_unit",
                        "best_of",
                        "price_status",
                        "price_contract",
                        "ou_side",
                    )
                    if key in card
                },
            }
            publication["prepared_snapshot"].update(_prepared_native_identity(card, row))
            publication["prepared_snapshot"].update(_prepared_sg_clv_quote(card, publication, now))
            if section == "ace":
                evidence = predeploy_ace_ou_evidence(
                    card, row, publication, feed_generated_at=deployed_feed.get("generated_at"),
                    prepared_at=now,
                )
                if evidence is not None:
                    publication["prepared_snapshot"][ACE_OU_EVIDENCE_FIELD] = evidence
            prepared_count += 1
        row["market_publications"] = publications
        prepared_ledger.append(row)
    return prepared_ledger, prepared_count


def confirm_market_publications(ledger, deployed_feed, now=None, *, require_prepared=False):
    """Confirm section-specific betting publications after deployment."""
    now = now or datetime.now(timezone.utc)
    validate_market_publication_candidate(deployed_feed, ledger)

    deployed = set()
    deployed_rows = {}
    deployed_positions = {}
    for section, key in _MARKET_SECTION_KEYS.items():
        for position, row in enumerate(_section_feed_rows(deployed_feed, section, key), start=1):
            commitment = _market_commitment_from_feed_row(row, section)
            deployed.add(commitment)
            deployed_positions[commitment] = position
            # Presentation-only ranking may be added after private candidate creation.
            # Record the exact card displayed at the first confirmed issuance.
            deployed_rows.setdefault(commitment, []).append(row)

    confirmed = []
    newly_confirmed = 0
    for source in ledger:
        row = dict(source)
        publications = [dict(item) for item in row.get("market_publications", []) or [] if isinstance(item, dict)]
        for publication in publications:
            if publication.get("issued_at") or publication.get("publication_status") == "published":
                continue
            section = str(publication.get("section") or "").strip()
            commitment = _market_commitment_from_publication(row.get("event_id"), publication)
            if section not in _MARKET_SECTION_KEYS or commitment not in deployed:
                continue
            if require_prepared:
                prepared_snapshot = publication.get("prepared_snapshot")
                if not isinstance(prepared_snapshot, dict):
                    raise RuntimeError(
                        f"{section} event {row.get('event_id')} lacks pre-deploy market evidence"
                    )
                if prepared_snapshot.get("commitment_sha256") != _prepared_market_commitment_hash(commitment):
                    raise RuntimeError(
                        f"{section} event {row.get('event_id')} prepared evidence mismatch"
                    )
                if int(prepared_snapshot.get("offer_position") or 0) != int(
                    deployed_positions[commitment]
                ):
                    raise RuntimeError(
                        f"{section} event {row.get('event_id')} changed offer position after evidence prepare"
                    )
                if section == "ace" and ACE_OU_EVIDENCE_FIELD in prepared_snapshot:
                    cards = deployed_rows[commitment]
                    evidence = predeploy_ace_ou_evidence(
                        cards[0], row, publication, feed_generated_at=deployed_feed.get("generated_at"),
                        prepared_at=prepared_snapshot.get("prepared_at"),
                    ) if len(cards) == 1 else None
                    if evidence is None or evidence != prepared_snapshot[ACE_OU_EVIDENCE_FIELD]:
                        raise RuntimeError(f"ACEs O/U evidence mismatch for event {row.get('event_id')}")
            scheduled_at = datetime.fromisoformat(str(row.get("scheduled_at") or "").replace("Z", "+00:00"))
            if scheduled_at.tzinfo is None:
                raise ValueError("Naive market publication schedule")
            cutoff = scheduled_at - timedelta(minutes=PUBLICATION_CUTOFF_MINUTES)
            cards = deployed_rows[commitment]
            if (now >= cutoff or not all(_market_row_before_cutoff(card, now) for card in cards)
                    or not _market_row_before_cutoff(row, now)):
                publication["publication_status"] = "expired_unpublished"
                publication["excluded_reason"] = (
                    "not_confirmed_before_start"
                    if not all(_market_row_before_cutoff(item, now, 0) for item in [row, *cards])
                    else "inside_publication_cutoff"
                )
                continue
            publication["offer_position"] = deployed_positions[commitment]
            publication["issued_at"] = now.isoformat()
            publication["publication_status"] = "published"
            if require_prepared:
                evidence = deepcopy(publication["prepared_snapshot"])
                evidence["source"] = "pre_deploy_feed_confirmed"
                evidence["confirmed_at"] = now.isoformat()
                publication["issued_snapshot"] = evidence
                # Seal prospective CLV only if exact new evidence is still
                # present on the deployed card. Do not disturb issuance itself.
                publication.pop("clv_confirmation_witness", None)
                witness=_clv_confirmation_witness(cards[0], row, publication, publication["prepared_snapshot"], now) if len(cards)==1 else None
                if witness is not None:
                    publication["clv_confirmation_witness"]=witness
            if (
                not require_prepared
                and section in {"top_daily", "prime", "value"}
                and publication.get("market") == "match_winner"
            ):
                candidates = deployed_rows.get(commitment) or []
                if len(candidates) == 1:
                    card = candidates[0]
                    betting = card.get("betting") if isinstance(card.get("betting"), dict) else {}
                    players = {}
                    for side in ("player1", "player2"):
                        player = card.get(side) if isinstance(card.get(side), dict) else {}
                        rank = player.get("rank")
                        try:
                            rank_number = float(rank) if rank is not None else None
                        except (ValueError, TypeError):
                            rank_number = None
                        if rank_number is not None and not 0 < rank_number < float("inf"):
                            rank_number = None
                        players[side] = {
                            "id": str(player.get("id") or ""),
                            "rank": int(rank_number) if rank_number is not None else None,
                        }
                    evidence = {
                        "schema": 1,
                        "source": "deployed_feed_at_issuance",
                        "captured_at": now.isoformat(),
                        "model_probability": betting.get("model_probability"),
                        "blinq_probability": _top_display_probability(card),
                        "model_version": card.get("model_version"),
                        "ranks": players,
                        "rank_provenance": "public_card_snapshot_not_verified_historical_rank",
                        "quality": deepcopy(card.get("quality")) if isinstance(card.get("quality"), dict) else None,
                        "stats_available": card.get("stats_available") if isinstance(card.get("stats_available"), bool) else None,
                        "data_depth": card.get("data_depth"),
                    }
                    # The market commitment matches exactly. Historical ranking
                    # provenance is NOT implied by this presentation snapshot.
                    if evidence["model_probability"] == publication.get("model_probability"):
                        publication["issued_snapshot"] = evidence
            if (section in {"prime", "top_daily", "value"}
                    and publication.get("market") == "match_winner"
                    and isinstance(publication.get("issued_snapshot"), dict)):
                # Frozen only on first confirmation. Never infer the actual start from a plan.
                publication["issued_snapshot"]["offer_clock"] = {
                    "declared_day": publication.get("betting_day"),
                    "confirmation_day": _current_betting_day(now),
                    "scheduled_at_confirmation": scheduled_at.isoformat(),
                    "confirmed_at": now.isoformat(),
                    "selection_policy": publication.get("selection_policy"),
                }
            if section == "value" and not isinstance(publication.get("issued_snapshot"), dict):
                raise RuntimeError(
                    f"Value issuance snapshot was not frozen for event {row.get('event_id')}; "
                    "refusing to confirm an unauditable Value publication"
                )
            newly_confirmed += 1
        row["market_publications"] = publications
        confirmed.append(row)
    return confirmed, newly_confirmed
