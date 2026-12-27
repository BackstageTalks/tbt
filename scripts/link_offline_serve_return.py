"""Offline linker for owned tennis CSVs and Match Charting Project data.

Read-only by design. It never writes canonical history or calls a provider.

It links offline rows to the private canonical history using exact normalized
player pairs plus date/tour and independent metadata evidence. Ambiguous,
conflicting, or weak matches fail closed.

Typical use:
  PYTHONPATH=api:scripts python scripts/link_offline_serve_return.py \
    --history-dir .cache/tbt/history \
    --source-csv atp_matches_2024.csv --source-csv wta_matches_2024.csv \
    --charting-zip tennis_project_old.zip \
    --out-dir .cache/tbt/offline-linker
"""
from __future__ import annotations

import argparse
import csv
from hashlib import sha256
import json
import math
import re
import unicodedata
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from _bootstrap import ROOT  # noqa: F401
from tbt.data.history_snapshot import load_partitions
from tbt.data.history_safety import select_exact_provider_quarantine
from tbt.models.feature_builder import FeatureBuilder


RICH_CHARTING_FIELDS = {
    "first_strike_serve_win",
    "return_in_play_rate",
    "return_deep_rate",
    "break_point_serve_win",
    "break_point_return_win",
    "net_points_win",
    "attacking_points_rate",
    "unforced_error_rate",
}


STAT_FIELDS = {
    "aces",
    "double_faults",
    "first_serve_win",
    "second_serve_win",
    "service_points_won",
    "return_points_won",
    # Normalized Match Charting Project rates. Every value is bounded 0..1;
    # FeatureBuilder later turns these into rolling point-in-time features.
    "first_strike_serve_win",
    "return_in_play_rate",
    "return_deep_rate",
    "break_point_serve_win",
    "break_point_return_win",
    "net_points_win",
    "attacking_points_rate",
    "unforced_error_rate",
}


def _ascii(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or ""))
    return "".join(ch for ch in text if not unicodedata.combining(ch))


def _norm_text(value: object) -> str:
    text = _ascii(value).lower().replace("_", " ")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _norm_name(value: object) -> str:
    text = _norm_text(value)
    # "Last, First" is uncommon in the supplied files, but normalize it when
    # the original representation clearly uses a comma.
    raw = _ascii(value)
    if "," in raw:
        left, right = raw.split(",", 1)
        swapped = _norm_text(f"{right} {left}")
        if swapped:
            return swapped
    return text


ROUND_ALIASES = {
    "f": "f",
    "final": "f",
    "finals": "f",
    "sf": "sf",
    "semifinal": "sf",
    "semi final": "sf",
    "semi finals": "sf",
    "qf": "qf",
    "quarterfinal": "qf",
    "quarter final": "qf",
    "quarter finals": "qf",
    "r16": "r16",
    "round of 16": "r16",
    "r32": "r32",
    "round of 32": "r32",
    "r64": "r64",
    "round of 64": "r64",
    "r128": "r128",
    "1st round qualifying": "q1",
    "2nd round qualifying": "q2",
    "3rd round qualifying": "q3",
    "q1": "q1",
    "q2": "q2",
    "q3": "q3",
    "rr": "rr",
}


def _norm_round(value: object) -> str:
    text = _norm_text(value)
    return ROUND_ALIASES.get(text, text)


def _norm_surface(value: object) -> str:
    text = _norm_text(value)
    if "clay" in text:
        return "clay"
    if "grass" in text:
        return "grass"
    if "hard" in text:
        return "hard"
    if "carpet" in text:
        return "carpet"
    return text or "unknown"


def _tour_from_path(path: str) -> str:
    name = Path(path).name.lower()
    if "wta" in name or "charting-w-" in name:
        return "wta"
    return "atp"


def _parse_yyyymmdd(value: object) -> date | None:
    text = re.sub(r"[^0-9]", "", str(value or ""))
    if len(text) != 8:
        return None
    try:
        return datetime.strptime(text, "%Y%m%d").date()
    except ValueError:
        return None


def _num(value: object) -> float | None:
    if value in (None, ""):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if math.isfinite(result) else None


def _rate(numerator: object, denominator: object) -> float | None:
    num, den = _num(numerator), _num(denominator)
    if num is None or den is None or den <= 0 or num < 0 or num > den:
        return None
    value = num / den
    return value if 0 <= value <= 1 else None



def _paired_percent(row: dict[str, object], own: str, opponent: str) -> float | None:
    """Observed percentages only: reject missing, out-of-range and 0+0 pairs.

    These are direct match-level percentages, not invented denominators. A
    1.01-point tolerance permits independent integer rounding of two sides.
    """
    left, right = _num(row.get(own)), _num(row.get(opponent))
    if (left is None or right is None or not 0 <= left <= 100
            or not 0 <= right <= 100 or abs(left + right - 100) > 1.01):
        return None
    return left / 100


def _service_stats(prefix: str, row: dict[str, object]) -> dict[str, float]:
    svpt = _num(row.get(f"{prefix}_svpt"))
    first_in = _num(row.get(f"{prefix}_1stIn"))
    first_won = _num(row.get(f"{prefix}_1stWon"))
    second_won = _num(row.get(f"{prefix}_2ndWon"))
    aces = _num(row.get(f"{prefix}_ace"))
    dfs = _num(row.get(f"{prefix}_df"))
    result: dict[str, float] = {}
    for field, value in (("aces", aces), ("double_faults", dfs)):
        if value is not None and value >= 0 and float(value).is_integer():
            result[field] = float(value)
    first = _rate(first_won, first_in)
    second_den = None if svpt is None or first_in is None else svpt - first_in
    second = _rate(second_won, second_den)
    service = None
    if first_won is not None and second_won is not None and svpt and svpt > 0:
        service = _rate(first_won + second_won, svpt)
    if service is None:
        opponent = "l" if prefix == "w" else "w"
        service = _paired_percent(row, f"{prefix}_service_points_won_pct",
                                  f"{opponent}_return_points_won_pct")
    for field, value in (
        ("first_serve_win", first),
        ("second_serve_win", second),
        ("service_points_won", service),
    ):
        if value is not None:
            result[field] = value
    return result


def _return_rate(opponent_prefix: str, row: dict[str, object]) -> float | None:
    svpt = _num(row.get(f"{opponent_prefix}_svpt"))
    first_won = _num(row.get(f"{opponent_prefix}_1stWon"))
    second_won = _num(row.get(f"{opponent_prefix}_2ndWon"))
    if svpt is not None and first_won is not None and second_won is not None and svpt > 0:
        lost = svpt - first_won - second_won
        return _rate(lost, svpt)
    player = "w" if opponent_prefix == "l" else "l"
    return _paired_percent(row, f"{player}_return_points_won_pct",
                           f"{opponent_prefix}_service_points_won_pct")


@dataclass(frozen=True)
class OfflineMatch:
    source: str
    source_match_id: str
    tour: str
    event_date: date
    player_a: str
    player_b: str
    winner: str
    tournament: str
    surface: str
    round_name: str
    best_of: int | None
    stats_a: dict[str, float]
    stats_b: dict[str, float]
    source_player_a_id: str = ""
    source_player_b_id: str = ""
    source_id_namespace: str = ""
    # Match-day evidence is not the same as tournament-start evidence.
    source_date_kind: str = "match_exact"
    chart_score: tuple = ()
    chart_conflict: bool = False

    @property
    def pair_key(self) -> tuple[str, str]:
        return tuple(sorted((_norm_name(self.player_a), _norm_name(self.player_b))))


def _sackmann_rows(paths: Iterable[str]) -> Iterable[OfflineMatch]:
    for raw_path in paths:
        path = Path(raw_path)
        fallback_tour = _tour_from_path(path.name)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for idx, row in enumerate(csv.DictReader(handle), start=2):
                row_tour = _norm_text(row.get("league"))
                tour = row_tour if row_tour in {"atp", "wta"} else fallback_tour
                day = _parse_yyyymmdd(row.get("tourney_date"))
                winner = str(row.get("winner_name") or "").strip()
                loser = str(row.get("loser_name") or "").strip()

                # Some owned Library exports retain abbreviated display names
                # (for example "N. Kulti") but expose a stable alphabetic slug
                # in winner_id/loser_id (for example "nicklas-kulti"). Prefer
                # that slug only when it is clearly name-like; ordinary
                # numeric Sackmann player IDs keep the original display name.
                def identity_name(display_name: str, raw_id: object) -> str:
                    sid = str(raw_id or "").strip()
                    if sid and any(ch.isalpha() for ch in sid) and not sid.isdigit():
                        candidate = sid.replace("-", " ").replace("_", " ").strip()
                        if len(candidate.split()) >= 2:
                            return candidate
                    return display_name

                # Native Sackmann columns identify players in the Sackmann
                # namespace. Generic Drive-normalized rows retain external
                # IDs in source_* fields; they MUST NOT be promoted to
                # Sackmann IDs or used for name inference.
                drive_normalized = "source_winner_id" in row or "source_loser_id" in row
                winner_source_id = str((
                    row.get("source_winner_id") if drive_normalized else row.get("winner_id")
                ) or "").strip()
                loser_source_id = str((
                    row.get("source_loser_id") if drive_normalized else row.get("loser_id")
                ) or "").strip()
                if not drive_normalized:
                    winner = identity_name(winner, row.get("winner_id"))
                    loser = identity_name(loser, row.get("loser_id"))
                if not day or not winner or not loser:
                    continue
                w_stats = _service_stats("w", row)
                l_stats = _service_stats("l", row)
                w_ret = _return_rate("l", row)
                l_ret = _return_rate("w", row)
                if w_ret is not None:
                    w_stats["return_points_won"] = w_ret
                if l_ret is not None:
                    l_stats["return_points_won"] = l_ret

                w_bp_saved, w_bp_faced = _num(row.get("w_bpSaved")), _num(row.get("w_bpFaced"))
                l_bp_saved, l_bp_faced = _num(row.get("l_bpSaved")), _num(row.get("l_bpFaced"))
                w_bp_serve = _rate(w_bp_saved, w_bp_faced)
                l_bp_serve = _rate(l_bp_saved, l_bp_faced)
                w_bp_return = _rate(
                    None if l_bp_saved is None or l_bp_faced is None else l_bp_faced - l_bp_saved,
                    l_bp_faced,
                )
                l_bp_return = _rate(
                    None if w_bp_saved is None or w_bp_faced is None else w_bp_faced - w_bp_saved,
                    w_bp_faced,
                )
                if w_bp_serve is None:
                    w_bp_serve = _paired_percent(
                        row, "w_break_points_saved_pct", "l_break_points_won_pct")
                if l_bp_serve is None:
                    l_bp_serve = _paired_percent(
                        row, "l_break_points_saved_pct", "w_break_points_won_pct")
                if w_bp_return is None:
                    w_bp_return = _paired_percent(
                        row, "w_break_points_won_pct", "l_break_points_saved_pct")
                if l_bp_return is None:
                    l_bp_return = _paired_percent(
                        row, "l_break_points_won_pct", "w_break_points_saved_pct")
                for stats, serve_bp, return_bp in (
                    (w_stats, w_bp_serve, w_bp_return),
                    (l_stats, l_bp_serve, l_bp_return),
                ):
                    if serve_bp is not None:
                        stats["break_point_serve_win"] = serve_bp
                    if return_bp is not None:
                        stats["break_point_return_win"] = return_bp
                if not w_stats and not l_stats:
                    continue
                bo = _num(row.get("best_of"))
                yield OfflineMatch(
                    source=f"sackmann:{path.name}",
                    source_match_id=str(row.get("source_record_id") or "").strip() or (
                        str(row.get("tourney_id") or "") + ":" + str(row.get("match_num") or idx)
                    ),
                    tour=tour,
                    event_date=day,
                    player_a=winner,
                    player_b=loser,
                    winner=winner,
                    tournament=str(row.get("tourney_name") or ""),
                    surface=_norm_surface(row.get("surface")),
                    round_name=_norm_round(row.get("round")),
                    best_of=int(bo) if bo in (3.0, 5.0) else None,
                    stats_a=w_stats,
                    stats_b=l_stats,
                    source_player_a_id=winner_source_id,
                    source_player_b_id=loser_source_id,
                    source_id_namespace="drive-unverified" if drive_normalized else "sackmann",
                    # Only the SHA-bound Drive adapter can attest an actual
                    # match_date/UTC start. Original Sackmann CSVs contain
                    # tournament starts even when the day happens to match.
                    source_date_kind=(
                        "match_exact" if drive_normalized
                        and row.get("source_date_kind") == "match_exact"
                        else "tournament_start"
                    ),
                )



def _all_matches_rows(paths: Iterable[str]) -> Iterable[OfflineMatch]:
    """Read player-centric ATP all_matches exports.

    The source stores one row per player/match and uses tournament start_date
    rather than exact match date. Both orientations may be present; the linker
    safely merges complementary fields only after canonical identity checks.
    """
    for raw_path in paths:
        path = Path(raw_path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for idx, row in enumerate(csv.DictReader(handle), start=2):
                try:
                    event_day = datetime.strptime(str(row.get("start_date") or "").strip(), "%Y-%m-%d").date()
                except ValueError:
                    continue
                player = str(row.get("player_name") or row.get("player_id") or "").strip()
                opponent = str(row.get("opponent_name") or row.get("opponent_id") or "").strip()
                if not player or not opponent:
                    continue
                doubles = str(row.get("doubles") or "").strip().lower()
                if doubles in {"t", "true", "1", "yes"}:
                    continue

                def count_rate(num_key: str, den_key: str) -> float | None:
                    return _rate(row.get(num_key), row.get(den_key))

                stats: dict[str, float] = {}
                for field, key in (("aces", "aces"), ("double_faults", "double_faults")):
                    value = _num(row.get(key))
                    if value is not None and value >= 0 and float(value).is_integer():
                        stats[field] = float(value)
                for field, value in (
                    ("first_serve_win", count_rate("first_serve_points_made", "first_serve_points_attempted")),
                    ("second_serve_win", count_rate("second_serve_points_made", "second_serve_points_attempted")),
                    ("service_points_won", count_rate("service_points_won", "service_points_attempted")),
                    ("return_points_won", count_rate("return_points_won", "return_points_attempted")),
                    ("break_point_serve_win", count_rate("break_points_saved", "break_points_against")),
                    ("break_point_return_win", count_rate("break_points_made", "break_points_attempted")),
                ):
                    if value is not None:
                        stats[field] = value
                if not stats:
                    continue

                victory = str(row.get("player_victory") or "").strip().lower()
                winner = player if victory in {"t", "true", "1", "yes"} else opponent if victory in {"f", "false", "0", "no"} else ""
                yield OfflineMatch(
                    source=f"all-matches:{path.name}",
                    source_match_id=f"{event_day.isoformat()}:{_norm_name(player)}:{_norm_name(opponent)}:{idx}",
                    tour="atp",
                    event_date=event_day,
                    player_a=player,
                    player_b=opponent,
                    winner=winner,
                    tournament=str(row.get("tournament") or ""),
                    surface=_norm_surface(row.get("court_surface")),
                    round_name=_norm_round(row.get("round")),
                    best_of=None,
                    stats_a=stats,
                    stats_b={},
                    source_player_a_id=str(row.get("player_id") or "").strip(),
                    source_player_b_id=str(row.get("opponent_id") or "").strip(),
                    source_id_namespace="all-matches",
                    source_date_kind="tournament_start",
                )



KAGGLE_HWAITT_SURFACE_MAP = {
    "1": "hard",
    "2": "clay",
    "3": "hard",   # indoor hard collapses to canonical hard for identity evidence
    "4": "carpet",
    "5": "grass",
}


def _kaggle_hwaitt_surface(value: object) -> str:
    try:
        key = str(int(float(str(value).strip())))
    except (TypeError, ValueError):
        return "unknown"
    return KAGGLE_HWAITT_SURFACE_MAP.get(key, "unknown")


def _kaggle_hwaitt_player_stats(row: dict[str, object], side: str) -> dict[str, float]:
    """Extract only raw current-match statistics from Kaggle Tennis 2011-2019.

    Deliberately excludes *_A, *_L5, *_CUR result/model fields and the separate
    *_picks.csv model outputs. The returned current-match statistics are used
    only as historical observations; FeatureBuilder snapshots point-in-time
    features before applying the current match result.
    """
    result: dict[str, float] = {}

    for field, key in (
        ("aces", f"Aces_{side}"),
        ("double_faults", f"DoubleFaults_{side}"),
    ):
        value = _num(row.get(key))
        if value is not None and value >= 0 and float(value).is_integer():
            result[field] = float(value)

    serves_total = _num(row.get(f"ServesTotal_{side}"))
    first_in = _num(row.get(f"Serve1st_{side}"))
    first_won = _num(row.get(f"Serve1stWon_{side}"))
    second_won = _num(row.get(f"Serve2ndWon_{side}"))

    first_rate = _rate(first_won, first_in)
    second_den = None if serves_total is None or first_in is None else serves_total - first_in
    second_rate = _rate(second_won, second_den)
    service_rate = None
    if (
        first_won is not None
        and second_won is not None
        and serves_total is not None
        and serves_total > 0
    ):
        service_rate = _rate(first_won + second_won, serves_total)

    return_rate = _rate(
        row.get(f"ReceivingPointsWon_{side}"),
        row.get(f"ReceivingPointsTotal_{side}"),
    )
    break_return_rate = _rate(
        row.get(f"BreakPointsConverted_{side}"),
        row.get(f"BreakPointsTotal_{side}"),
    )

    for field, value in (
        ("first_serve_win", first_rate),
        ("second_serve_win", second_rate),
        ("service_points_won", service_rate),
        ("return_points_won", return_rate),
        ("break_point_return_win", break_return_rate),
    ):
        if value is not None:
            result[field] = float(value)
    return result


def _kaggle_hwaitt_rows(paths: Iterable[str]) -> Iterable[OfflineMatch]:
    """Read the CC BY-NC 4.0 Kaggle Tennis 2011-2019 ATP/WTA match tables."""
    for raw_path in paths:
        path = Path(raw_path)
        tour = _tour_from_path(path.name)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for idx, row in enumerate(csv.DictReader(handle), start=2):
                try:
                    day = datetime.strptime(str(row.get("GameD") or "").strip(), "%Y-%m-%d").date()
                except ValueError:
                    continue
                player_a = str(row.get("Name_1") or "").strip()
                player_b = str(row.get("Name_2") or "").strip()
                if not player_a or not player_b or _norm_name(player_a) == _norm_name(player_b):
                    continue

                result = _num(row.get("GRes_CUR_1"))
                if result not in {0.0, 1.0}:
                    continue
                winner = player_a if result == 1.0 else player_b

                stats_a = _kaggle_hwaitt_player_stats(row, "1")
                stats_b = _kaggle_hwaitt_player_stats(row, "2")
                if not stats_a and not stats_b:
                    continue

                yield OfflineMatch(
                    source=f"kaggle-hwaitt:{path.name}",
                    source_match_id=(
                        f"{tour}:{day.isoformat()}:{_norm_name(player_a)}:"
                        f"{_norm_name(player_b)}:{idx}"
                    ),
                    tour=tour,
                    event_date=day,
                    player_a=player_a,
                    player_b=player_b,
                    winner=winner,
                    tournament=str(row.get("TName") or "").strip(),
                    surface=_kaggle_hwaitt_surface(row.get("Surface")),
                    round_name="",
                    best_of=None,
                    stats_a=stats_a,
                    stats_b=stats_b,
                )


_CHARTING_MATCH_HEADERS = [
    "match_id", "Player 1", "Player 2", "Pl 1 hand", "Pl 2 hand",
    "Date", "Tournament", "Round", "Time", "Court", "Surface", "Umpire",
    "Best of", "Final TB?", "Charted by",
]


def _charting_match_metadata(raw, *, conflicts=None) -> list[dict[str, str]]:
    """Repair known short/duplicate MCP match rows before linking.

    A few current Match Charting Project rows omit player-name or Surface
    columns instead of leaving an empty CSV field, which shifts later values
    left. Some of those rows are paired with a complementary duplicate row.
    Repair only structural omissions that are provable from the row shape and
    merge duplicates field-wise; never invent a surface or player identity.
    """
    text = (line.decode("utf-8-sig", errors="replace") for line in raw)
    reader = csv.reader(text)
    header = next(reader, [])
    if header != _CHARTING_MATCH_HEADERS:
        # Keep the parser fail-closed if upstream changes its schema.
        return []

    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    valid_surfaces = {"hard", "clay", "grass", "carpet"}
    hand_codes = {"R", "L", "U"}

    for values in reader:
        if not values:
            continue
        values = list(values)

        # Some rows omit Player 1 / Player 2 entirely and begin with hands.
        if len(values) >= 3 and values[1] in hand_codes and values[2] in hand_codes:
            values = values[:1] + ["", ""] + values[1:]

        # Some rows omit Surface entirely, leaving Umpire in the Surface slot
        # and Best-of (3/5) in the Umpire slot.
        if len(values) > 11:
            surface = _norm_surface(values[10])
            shifted_best_of = str(values[11] or "").strip()
            if surface not in valid_surfaces and shifted_best_of in {"3", "5"}:
                values = values[:10] + [""] + values[10:]

        values = values[: len(header)] + [""] * max(0, len(header) - len(values))
        row = dict(zip(header, values))
        mid = str(row.get("match_id") or "").strip()
        if mid:
            grouped[mid].append(row)

    merged_rows: list[dict[str, str]] = []
    for rows in grouped.values():
        merged = {key: "" for key in header}
        for row in rows:
            for key in header:
                value = str(row.get(key) or "").strip()
                if not value:
                    continue
                if key in {"Player 1", "Player 2"} and value in hand_codes:
                    continue
                if key == "Surface" and _norm_surface(value) not in valid_surfaces:
                    continue
                if key == "Best of" and value not in {"3", "5"}:
                    continue
                if (conflicts is not None and merged[key] and key in {
                    "Player 1", "Player 2", "Date", "Tournament", "Round", "Surface", "Best of"
                } and _norm_text(value) != _norm_text(merged[key])):
                    conflicts.add(row["match_id"])
                if not merged[key]:
                    merged[key] = value
        merged_rows.append(merged)
    return merged_rows


# Whole normalized labels only. Do not remove city, draw, tier or tour tokens.
_CHART_ROUNDS = {
    **ROUND_ALIASES, "quarterfinals": "qf", "semifinals": "sf",
    "round of 128": "r128", "round robin": "rr",
}
_CHART_EVENTS = {
    "wimbledon london great britain": "wimbledon",
    "roland garros": "french open",
    "miami masters": "miami",
    "miami usa": "miami",
    "french open paris france": "french open",
    "madrid spain": "madrid",
}


# Directional MCP -> CDB labels. Keep entire labels, including punctuation,
# to avoid transitive aliases between cities or between tours.
_CHART_PAIRS = {
    "atp": {
        ("Almaty", "Almaty, Kazakhstan"),
        ("Athens", "Athens, Greece"),
        ("Australian Open", "Australian Open, Melbourne, Australia"),
        ("Australian Open", "Australian Open, Men"),
        ("Barcelona", "Barcelona, Spain"),
        ("Basel", "Basel, Switzerland"),
        ("Bastad", "Bastad, Sweden"),
        ("Beijing", "Beijing, China"),
        ("Brisbane", "Brisbane, Australia"),
        ("Brussels", "Brussels, Belgium"),
        ("Canada Masters", "Montreal"),
        ("Canada Masters", "Montreal, Canada"),
        ("Canada Masters", "Toronto"),
        ("Chengdu", "Chengdu, China"),
        ("Cincinnati Masters", "Cincinnati"),
        ("Cincinnati Masters", "Cincinnati, USA"),
        ("Doha", "Doha, Qatar"),
        ("Dubai", "Dubai, UAE"),
        ("Estoril", "Estoril, Portugal"),
        ("Gijon", "Gijon, Spain"),
        ("Gstaad", "Gstaad, Switzerland"),
        ("Halle", "Halle, Germany"),
        ("Hamburg", "Hamburg, Germany"),
        ("Hangzhou", "Hangzhou, China"),
        ("Hong Kong", "Hong Kong, Hong Kong"),
        ("Indian Wells Masters", "Indian Wells"),
        ("Indian Wells Masters", "Indian Wells, USA"),
        ("Kitzbuhel", "Kitzbuhel, Austria"),
        ("Lyon", "Lyon, France"),
        ("Madrid Masters", "ATP Madrid Masters"),
        ("Mallorca", "Mallorca, Spain"),
        ("Monte Carlo Masters", "Monte Carlo"),
        ("Monte Carlo Masters", "Monte Carlo, Monaco"),
        ("Montpellier", "Montpellier, France"),
        ("Munich", "Munich, Germany"),
        ("Newport", "Newport, USA"),
        ("Paris Masters", "Paris"),
        ("Paris Masters", "Paris, France"),
        ("Queens Club", "London"),
        ("Rio de Janeiro", "Rio de Janeiro, Brazil"),
        ("Rome", "ATP Rome Masters"),
        ("Rome Masters", "ATP Rome Masters"),
        ("Rome Masters", "ATP Rome Masters, Italy"),
        ("Rome Masters", "Rome, Italy"),
        ("Rotterdam", "Rotterdam, Netherlands"),
        ("Shanghai Masters", "Shanghai"),
        ("Shanghai Masters", "Shanghai, China"),
        ("Sydney", "ATP Sydney"),
        ("Tel Aviv", "Tel Aviv, Israel"),
        ("Tokyo", "Tokyo, Japan"),
        ("Tour Finals", "ATP Finals"),
        ("Tour Finals", "Tour Finals Turin, Italy"),
        ("US Open", "US Open, Men"),
        ("US Open", "US Open, New York, USA"),
        ("Vienna", "Vienna, Austria"),
        ("Washington", "Washington, USA"),
        ("Winston Salem", "Winston Salem, USA"),
        ("Winston-Salem", "Winston Salem, USA"),
        ("s Hertogenbosch", "S-Hertogenbosch, Netherlands"),
    },
    "wta": {
        ("Athens", "Athens, Greece"),
        ("Australian Open", "Australian Open, Melbourne, Australia"),
        ("Australian Open", "Australian Open, Women"),
        ("Beijing", "Beijing, China"),
        ("Charleston", "Charleston, USA"),
        ("Doha", "Doha, Qatar"),
        ("Guadalajara", "Guadalajara, Mexico"),
        ("Guangzhou", "Guangzhou, China"),
        ("Hobart", "Hobart, Australia"),
        ("Hong Kong", "Hong Kong, Hong Kong"),
        ("Indian Wells", "Indian Wells, USA"),
        ("Montreal", "Montreal, Canada"),
        ("Ningbo", "Ningbo, China"),
        ("Olympics", "Olympic Tournament Paris, France, Women"),
        ("Osaka", "Osaka, Japan"),
        ("Rome", "WTA 1000 Rome"),
        ("Rome", "WTA 1000 Rome, Italy"),
        ("Strasbourg", "Strasbourg, France"),
        ("Tokyo", "Tokyo, Japan"),
        ("Toronto", "Toronto, Canada"),
        ("US Open", "US Open, New York, USA"),
        ("US Open", "US Open, Women"),
        ("Washington", "Washington, USA"),
        ("Wuhan", "Wuhan, China"),
    },
}
_CHART_BARE_CITIES = {"paris", "london", "toronto", "montreal"}


def _chart_event(value, tour):
    label = _norm_text(value)
    by_tour = {
        "atp": {"wimbledon men": "wimbledon", "roland garros men": "french open",
                "madrid masters": "madrid"},
        "wta": {"wimbledon women": "wimbledon", "roland garros women": "french open",
                "wta 1000 madrid": "madrid"},
    }
    if label in by_tour.get(tour, {}):
        return by_tour[tour][label]
    return _CHART_EVENTS.get(label, label)


def _chart_score(last_points):
    """Read the pre-point game counts at set boundaries. Pts is server-first,
    unlike Gm1/Gm2 and PtWinner. A last recorded point need not end a match.
    """
    wins = [0, 0]
    sets = []
    for row in last_points:
        if [int(row[2]), int(row[3])] != wins or row[13] not in ("1", "2") or row[9] not in ("1", "2"):
            raise ValueError("unverified point orientation")
        games = [int(row[4]), int(row[5])]
        side = int(row[13]) - 1
        points = row[6].split("-")
        if row[9] != row[13]:
            points.reverse()
        tb = None
        if games == [6, 6] and row[8].lower() == "true":
            own, other = map(int, points)
            if own < 6 or own <= other:
                raise ValueError("unfinished tiebreak")
            tb = other
        elif points not in (["AD", "40"], ["40", "0"], ["40", "15"], ["40", "30"]):
            raise ValueError("unfinished game")
        games[side] += 1
        if games[side] <= games[1 - side]:
            raise ValueError("unfinished set")
        sets.append((*games, tb))
        wins[side] += 1
    return side, tuple(sets if side == 0 else [(b, a, tb) for a, b, tb in sets])


def _chart_results(archive, code):
    from itertools import groupby
    results = {}
    for filename in sorted(archive.namelist()):
        if not filename.startswith(f"charting-{code}-points-") or not filename.endswith(".csv"):
            continue
        with archive.open(filename) as raw:
            reader = csv.reader(line.decode("utf-8-sig", errors="replace") for line in raw)
            header = next(reader)
            if header != "match_id,Pt,Set1,Set2,Gm1,Gm2,Pts,Gm#,TbSet,Svr,1st,2nd,Notes,PtWinner".split(","):
                raise ValueError(f"Unrecognized MCP points schema: {filename}")
            for mid, rows in groupby(filter(bool, reader), key=lambda r: r[0]):
                try:
                    # Some files are not in point order inside a match.
                    ordered = sorted(rows, key=lambda r: int(r[1]))
                    if mid in results or any(int(r[1]) != i for i, r in enumerate(ordered, 1)):
                        raise ValueError("duplicate or missing point")
                    last = [list(group)[-1] for _, group in groupby(ordered, key=lambda r: r[2:4])]
                    results[mid] = _chart_score(last)
                except (ValueError, IndexError):
                    results[mid] = None
    return results


def _charting_rows(path: str, *, strict: bool = False) -> Iterable[OfflineMatch]:
    """Yield charting matches with Overview plus high-confidence specialist rates.

    Specialist tables are normalized at match level here, not in the model.
    Only rows with unambiguous denominators are accepted; missing/zero
    denominators remain missing. This keeps raw charting quirks out of the
    canonical history and preserves a bounded 0..1 importer contract.
    """
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for code, tour in (("m", "atp"), ("w", "wta")):
            match_name = f"charting-{code}-matches.csv"
            overview_name = f"charting-{code}-stats-Overview.csv"
            if match_name not in names or overview_name not in names:
                continue

            results = _chart_results(archive, code) if strict else {}
            conflicts = set()

            def load_stat_rows(dataset: str, wanted_row: str) -> dict[str, dict[str, dict[str, str]]]:
                filename = f"charting-{code}-stats-{dataset}.csv"
                values: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
                if filename not in names:
                    return values
                with archive.open(filename) as raw:
                    text = (line.decode("utf-8-sig", errors="replace") for line in raw)
                    for stat in csv.DictReader(text):
                        if str(stat.get("row") or "").strip().lower() != wanted_row.lower():
                            continue
                        mid = str(stat.get("match_id") or "")
                        player = _norm_name(stat.get("player"))
                        if mid and player:
                            if strict and player in values[mid] and values[mid][player] != stat:
                                conflicts.add(mid)
                            values[mid][player] = stat
                return values

            overview: dict[str, dict[str, dict[str, str]]] = defaultdict(dict)
            with archive.open(overview_name) as raw:
                text = (line.decode("utf-8-sig", errors="replace") for line in raw)
                for row in csv.DictReader(text):
                    if str(row.get("set") or "").strip().lower() != "total":
                        continue
                    mid, player = str(row.get("match_id") or ""), _norm_name(row.get("player"))
                    if strict and player in overview[mid] and overview[mid][player] != row:
                        conflicts.add(mid)
                    overview[mid][player] = row

            serve_basics = load_stat_rows("ServeBasics", "Total")
            return_outcomes = load_stat_rows("ReturnOutcomes", "Total")
            return_depth = load_stat_rows("ReturnDepth", "Total")
            net_points = load_stat_rows("NetPoints", "NetPoints")
            key_serve = load_stat_rows("KeyPointsServe", "BP")
            key_return = load_stat_rows("KeyPointsReturn", "BPO")
            shot_types = load_stat_rows("ShotTypes", "Total")

            def specialist_stats(mid: str, player_name: str) -> dict[str, float]:
                key = _norm_name(player_name)
                result: dict[str, float] = {}

                src = serve_basics.get(mid, {}).get(key)
                if src:
                    value = _rate(src.get("pts_won_lte_3_shots"), src.get("pts"))
                    if value is not None:
                        result["first_strike_serve_win"] = value

                src = return_outcomes.get(mid, {}).get(key)
                if src:
                    value = _rate(src.get("in_play"), src.get("returnable"))
                    if value is not None:
                        result["return_in_play_rate"] = value

                src = return_depth.get(mid, {}).get(key)
                if src:
                    # MCP very_deep is a subset of deep; deep alone is the
                    # correct numerator rather than deep + very_deep.
                    value = _rate(src.get("deep"), src.get("returnable"))
                    if value is not None:
                        result["return_deep_rate"] = value

                src = key_serve.get(mid, {}).get(key)
                if src:
                    value = _rate(src.get("pts_won"), src.get("pts"))
                    if value is not None:
                        result["break_point_serve_win"] = value

                src = key_return.get(mid, {}).get(key)
                if src:
                    value = _rate(src.get("pts_won"), src.get("pts"))
                    if value is not None:
                        result["break_point_return_win"] = value

                src = net_points.get(mid, {}).get(key)
                if src:
                    value = _rate(src.get("pts_won"), src.get("net_pts"))
                    if value is not None:
                        result["net_points_win"] = value

                src = shot_types.get(mid, {}).get(key)
                if src:
                    ending = _num(src.get("pt_ending"))
                    winners = _num(src.get("winners"))
                    forced = _num(src.get("induced_forced"))
                    unforced = _num(src.get("unforced"))
                    attacking = None if winners is None or forced is None else winners + forced
                    attack_rate = _rate(attacking, ending)
                    error_rate = _rate(unforced, ending)
                    if attack_rate is not None:
                        result["attacking_points_rate"] = attack_rate
                    if error_rate is not None:
                        result["unforced_error_rate"] = error_rate
                return result

            with archive.open(match_name) as raw:
                for row in _charting_match_metadata(raw, conflicts=conflicts if strict else None):
                    mid = str(row.get("match_id") or "")
                    day = _parse_yyyymmdd(row.get("Date"))
                    p1, p2 = str(row.get("Player 1") or "").strip(), str(row.get("Player 2") or "").strip()
                    if not mid or not day or not p1 or not p2:
                        continue
                    stat_rows = overview.get(mid, {})
                    a_raw = stat_rows.get(_norm_name(p1))
                    b_raw = stat_rows.get(_norm_name(p2))
                    if not a_raw or not b_raw:
                        continue

                    def stats(src: dict[str, str], player_name: str) -> dict[str, float]:
                        serve_pts = _num(src.get("serve_pts"))
                        first_in = _num(src.get("first_in"))
                        first_won = _num(src.get("first_won"))
                        second_in = _num(src.get("second_in"))
                        second_won = _num(src.get("second_won"))
                        return_pts = _num(src.get("return_pts"))
                        return_won = _num(src.get("return_pts_won"))
                        result: dict[str, float] = {}
                        for field, key_name in (("aces", "aces"), ("double_faults", "dfs")):
                            value = _num(src.get(key_name))
                            if value is not None and value >= 0 and value.is_integer():
                                result[field] = float(value)
                        for field, value in (
                            ("first_serve_win", _rate(first_won, first_in)),
                            ("second_serve_win", _rate(second_won, second_in)),
                            ("service_points_won", _rate(
                                None if first_won is None or second_won is None else first_won + second_won,
                                serve_pts,
                            )),
                            ("return_points_won", _rate(return_won, return_pts)),
                        ):
                            if value is not None:
                                result[field] = value
                        result.update(specialist_stats(mid, player_name))
                        return result

                    bo = _num(row.get("Best of"))
                    result = results.get(mid)
                    yield OfflineMatch(
                        source=f"charting:{Path(path).name}:{code}",
                        source_match_id=mid,
                        tour=tour,
                        event_date=day,
                        player_a=p1,
                        player_b=p2,
                        winner=(p1, p2)[result[0]] if result else "",
                        chart_score=result[1] if result else (),
                        chart_conflict=strict and (mid in conflicts or not result or len(stat_rows) != 2),
                        tournament=str(row.get("Tournament") or ""),
                        surface=_norm_surface(row.get("Surface")),
                        round_name=_norm_round(row.get("Round")),
                        best_of=int(bo) if bo in (3.0, 5.0) else None,
                        stats_a=stats(a_raw, p1),
                        stats_b=stats(b_raw, p2),
                    )


def _livetennisapi_reconstructed_rows(paths: Iterable[str]) -> Iterable[OfflineMatch]:
    """Read private, derived LiveTennisAPI reconstructed pressure stages.

    The raw reconstructed tapes are intentionally not accepted here. This
    parser consumes only an internal derived CSV whose rows carry match
    identity plus bounded break-point serve/return rates. The raw source stays
    outside the repository and the derived stage is fetched from private
    tbt-data by the guarded workflow.
    """
    for raw_path in paths:
        path = Path(raw_path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for idx, row in enumerate(csv.DictReader(handle), start=2):
                source_match_id = str(row.get("source_match_id") or "").strip()
                day_text = str(row.get("scheduled_date_utc") or "").strip()
                p1 = str(row.get("player1_name") or "").strip()
                p2 = str(row.get("player2_name") or "").strip()
                if not source_match_id or not day_text or not p1 or not p2:
                    continue
                try:
                    event_day = datetime.strptime(day_text, "%Y-%m-%d").date()
                except ValueError:
                    continue

                def rate(key: str) -> float | None:
                    value = _num(row.get(key))
                    if value is None or not 0.0 <= value <= 1.0:
                        return None
                    return float(value)

                a_stats = {}
                b_stats = {}
                for field, key in (
                    ("break_point_serve_win", "p1_break_point_serve_win"),
                    ("break_point_return_win", "p1_break_point_return_win"),
                ):
                    value = rate(key)
                    if value is not None:
                        a_stats[field] = value
                for field, key in (
                    ("break_point_serve_win", "p2_break_point_serve_win"),
                    ("break_point_return_win", "p2_break_point_return_win"),
                ):
                    value = rate(key)
                    if value is not None:
                        b_stats[field] = value
                if not a_stats and not b_stats:
                    continue

                winner_side = str(row.get("winner") or "").strip()
                winner = p1 if winner_side == "1" else p2 if winner_side == "2" else ""
                best_of = _num(row.get("best_of"))
                yield OfflineMatch(
                    source=f"livetennisapi-reconstructed:{path.name}",
                    source_match_id=source_match_id,
                    tour="wta",
                    event_date=event_day,
                    player_a=p1,
                    player_b=p2,
                    winner=winner,
                    tournament=str(row.get("tournament") or ""),
                    surface=_norm_surface(row.get("surface")),
                    round_name=_norm_round(row.get("round")),
                    best_of=int(best_of) if best_of in (3.0, 5.0) else None,
                    stats_a=a_stats,
                    stats_b=b_stats,
                )



def _livetennisapi_derived_rows(paths: Iterable[str]) -> Iterable[OfflineMatch]:
    """Read private match-level aggregates derived from Live Tennis API PBP.

    Raw PBP is intentionally not redistributed. Only complete-tape,
    match-level service/return rates are accepted here.
    """
    for raw_path in paths:
        path = Path(raw_path)
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            for idx, row in enumerate(csv.DictReader(handle), start=2):
                source_match_id = str(row.get("source_match_id") or "").strip()
                day_text = str(row.get("scheduled_date_utc") or "").strip()
                p1 = str(row.get("player1_name") or "").strip()
                p2 = str(row.get("player2_name") or "").strip()
                if not source_match_id or not day_text or not p1 or not p2:
                    continue
                try:
                    event_day = datetime.strptime(day_text, "%Y-%m-%d").date()
                except ValueError:
                    continue

                def rate(key: str) -> float | None:
                    value = _num(row.get(key))
                    if value is None or not 0.0 <= value <= 1.0:
                        return None
                    return float(value)

                a_stats = {}
                b_stats = {}
                for field, key in (
                    ("service_points_won", "p1_service_points_won"),
                    ("return_points_won", "p1_return_points_won"),
                ):
                    value = rate(key)
                    if value is not None:
                        a_stats[field] = value
                for field, key in (
                    ("service_points_won", "p2_service_points_won"),
                    ("return_points_won", "p2_return_points_won"),
                ):
                    value = rate(key)
                    if value is not None:
                        b_stats[field] = value
                if not a_stats and not b_stats:
                    continue

                winner_side = str(row.get("winner_side") or "").strip()
                winner = p1 if winner_side == "1" else p2 if winner_side == "2" else ""
                yield OfflineMatch(
                    source=f"livetennisapi-derived:{path.name}",
                    source_match_id=source_match_id,
                    tour="wta",
                    event_date=event_day,
                    player_a=p1,
                    player_b=p2,
                    winner=winner,
                    tournament=str(row.get("tournament") or ""),
                    surface=_norm_surface(row.get("surface")),
                    round_name="",
                    best_of=None,
                    stats_a=a_stats,
                    stats_b=b_stats,
                )


def _read_verified_player_crosswalk(path: str, expected_sha256: str) -> dict[tuple[str, str, str], str]:
    """Load only explicitly independently verified, SHA-pinned player links.

    A candidate name crosswalk (including build_crosswalk's unique-alias rows)
    is NOT an independent identity attestation and must not be used here.
    Source namespaces prevent conflating unrelated providers' numeric IDs.
    """
    if not path and not expected_sha256:
        return {}
    if not path or not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("Verified crosswalk requires both path and pinned SHA-256")
    raw = Path(path).read_bytes()
    if sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Verified crosswalk SHA-256 mismatch")
    payload = json.loads(raw)
    if not isinstance(payload, dict) or payload.get("schema") != 1 or not isinstance(payload.get("players"), list):
        raise ValueError("Invalid verified player crosswalk contract")
    links: dict[tuple[str, str, str], str] = {}
    for row in payload["players"]:
        if not isinstance(row, dict) or row.get("independently_verified") is not True:
            raise ValueError("Crosswalk contains unverified identity; fail closed")
        namespace = str(row.get("source_id_namespace") or "")
        tour = str(row.get("tour") or "").lower()
        source_id = str(row.get("source_player_id") or "").strip()
        canonical_id = str(row.get("canonical_player_id") or "").strip()
        evidence = str(row.get("evidence_ref") or "").strip()
        if namespace not in {"sackmann", "all-matches"} or tour not in {"atp", "wta"} or not all((source_id, canonical_id, evidence)):
            raise ValueError("Crosswalk missing source namespace, identity or independent evidence")
        key = namespace, tour, source_id
        if key in links:
            raise ValueError("Duplicate verified crosswalk source ID; fail closed")
        links[key] = canonical_id
    return links


def _verified_ids(source: OfflineMatch, links: dict[tuple[str, str, str], str]
                  ) -> tuple[tuple[str, str] | None, str | None]:
    if not source.source_id_namespace:
        return None, None
    a, b = source.source_player_a_id, source.source_player_b_id
    if not a or not b:
        return None, None
    left = links.get((source.source_id_namespace, source.tour, a))
    right = links.get((source.source_id_namespace, source.tour, b))
    if left or right:
        if not left or not right:
            return None, "partial_verified_player_ids"
        if left == right:
            return None, "colliding_verified_player_ids"
        return (left, right), None
    return None, None


def _tournament_score(a: str, b: str) -> tuple[int, str]:
    na, nb = _norm_text(a), _norm_text(b)
    if not na or not nb:
        return 0, "tournament_missing"
    if na == nb:
        return 2, "tournament_exact"
    ta, tb = set(na.split()), set(nb.split())
    overlap = len(ta & tb) / max(1, len(ta | tb))
    if overlap >= 0.6:
        return 1, "tournament_tokens"
    return 0, "tournament_mismatch"


def _canonical_winner_name(match) -> str:
    if str(match.winner_id or "") == str(match.player1_id):
        return str(match.player1_name or "")
    if str(match.winner_id or "") == str(match.player2_id):
        return str(match.player2_name or "")
    return ""


def _candidate_score(source: OfflineMatch, match,
                     verified_ids: tuple[str, str] | None = None, *,
                     charting_mode: str = "legacy") -> tuple[int, list[str], bool]:
    evidence: list[str] = []
    score = 0
    source_names = source.pair_key
    canonical_names = tuple(sorted((_norm_name(match.player1_name), _norm_name(match.player2_name))))
    if source.tour != str(match.tour or "").lower():
        return -100, ["pair_or_tour_mismatch"], False
    if verified_ids:
        canonical_ids = {str(match.player1_id), str(match.player2_id)}
        if set(verified_ids) != canonical_ids:
            return -100, ["verified_player_id_pair_mismatch"], False
        evidence.append("verified_player_id_pair")
    elif source_names != canonical_names:
        return -100, ["pair_or_tour_mismatch"], False

    signed_delta = (match.scheduled_at.astimezone(timezone.utc).date() - source.event_date).days
    delta = abs(signed_delta)
    if source.source_date_kind == "tournament_start":
        # Tourney start is NOT a match date, including zero/one-day deltas.
        # The 16-day forward-only window is permitted solely for supported
        # tournament-start sources and requires stronger metadata below.
        if not source.source.startswith(("sackmann:", "all-matches:")) or not 0 <= signed_delta <= 16:
            return -100, ["date_mismatch"], False
        score += 1
        evidence.append("date_tournament_window")
    elif source.source_date_kind == "match_exact":
        if delta == 0:
            score += 4
            evidence.append("date_exact")
        elif delta == 1:
            score += 1
            evidence.append("date_plusminus_1")
        else:
            return -100, ["date_mismatch"], False
    else:
        return -100, ["date_kind_unverified"], False

    canonical_surface = _norm_surface(match.surface)
    if source.surface not in ("", "unknown") and canonical_surface not in ("", "unknown"):
        if source.surface == canonical_surface:
            score += 1
            evidence.append("surface")
        else:
            evidence.append("surface_conflict")
            return score, evidence, False

    if charting_mode not in ("legacy", "aliases", "strict"):
        raise ValueError("invalid charting mode")
    aliases = source.source.startswith("charting:") and charting_mode != "legacy"
    strict = aliases and charting_mode == "strict"
    if aliases:
        a, b = (_chart_event(v, source.tour) for v in (source.tournament, match.tournament))
        labels = (source.tournament, match.tournament)
        listed = labels in _CHART_PAIRS.get(source.tour, ())
        ts, te = (2, "tournament_exact") if listed or (a and a == b) else (0, "tournament_mismatch")
    else:
        ts, te = _tournament_score(source.tournament, match.tournament)
    score += ts
    evidence.append(te)

    cr, sr = _norm_round(match.round_name), source.round_name
    if aliases:
        cr, sr = _CHART_ROUNDS.get(cr, cr), _CHART_ROUNDS.get(_norm_text(sr), _norm_text(sr))
    if strict:
        if (source.chart_conflict or not source_names[0] or source_names[0] == source_names[1]
                or source_names != canonical_names or match.player1_id == match.player2_id
                or not match.player1_id or not match.player2_id):
            return score, evidence + ["ambiguous_chart_identity_or_score"], False
        if (not ts or a in {"unknown", "na", "n a"} or cr != sr or cr not in _CHART_ROUNDS.values()
                or canonical_surface not in {"hard", "clay", "grass", "carpet"}
                or "surface" not in evidence):
            return score, evidence + ["unverified_chart_metadata"], False
    if cr and sr:
        if cr == sr:
            score += 1
            evidence.append("round")
        else:
            evidence.append("round_conflict")

    if source.best_of and match.best_of:
        if int(source.best_of) == int(match.best_of):
            score += 1
            evidence.append("best_of")
        else:
            evidence.append("best_of_conflict")
            return score, evidence, False

    if source.winner:
        canonical_winner = _canonical_winner_name(match)
        if not canonical_winner:
            evidence.append("canonical_winner_missing")
            return score, evidence, False
        if verified_ids:
            if _norm_name(source.winner) == _norm_name(source.player_a):
                winning_id = verified_ids[0]
            elif _norm_name(source.winner) == _norm_name(source.player_b):
                winning_id = verified_ids[1]
            else:
                evidence.append("source_winner_unresolved")
                return score, evidence, False
            if str(match.winner_id) != winning_id:
                evidence.append("winner_id_conflict")
                return score, evidence, False
        elif _norm_name(source.winner) != _norm_name(canonical_winner):
            evidence.append("winner_conflict")
            return score, evidence, False
        score += 3
        evidence.append("winner")

    if strict and source.chart_score:
        from tbt.data.tennis_score import compare_evidence
        best_of = source.best_of or match.best_of
        if not best_of or not source.winner:
            return score, evidence + ["unverified_chart_score"], False
        tier, reason = compare_evidence({"score": source.chart_score, "best_of": best_of}, match)
        # When canonical scores are partial, compare_evidence still checks
        # every available game, set, tiebreak and aggregate for contradiction.
        if not tier and reason not in ("cdb_result_or_partial_score_only", "service_games_total_unconfirmed"):
            return score, evidence + [reason], False
        evidence.append(reason if tier else "score_partial_or_missing")

    if strict and any(_norm_text(label) in _CHART_BARE_CITIES for label in labels):
        if "exact_set_games" not in evidence:
            return score, evidence + ["bare_city_requires_exact_set_games"], False

    # Source-specific gates. Match Charting identity is already constrained by
    # exact normalized player pair + tour and a narrow date window. Requiring an
    # exact tournament string discarded many legitimate rows because event names
    # differ across sources (sponsor/location aliases). Keep this fail-closed:
    # exact match date is mandatory, round conflicts are rejected, and at least
    # three corroboration points beyond the pair/date must be present. Exact
    # tournament agreement is worth two points; token-level tournament agreement,
    # surface, round and best-of are each worth one.
    if source.source.startswith("charting:"):
        corroboration_points = 0
        if "tournament_exact" in evidence:
            corroboration_points += 2
        elif "tournament_tokens" in evidence:
            corroboration_points += 1
        corroboration_points += int("surface" in evidence)
        corroboration_points += int("round" in evidence)
        corroboration_points += int("best_of" in evidence)
        accepted = (
            "date_exact" in evidence
            and "round_conflict" not in evidence
            and corroboration_points >= 3
            and score >= 7
        )
    elif source.source.startswith(("livetennisapi-reconstructed:", "livetennisapi-derived:")):
        # Restricted reconstructed stages are date-exact and winner-verified.
        # Rows with an honest missing winner stay out of the automatic stage.
        accepted = "date_exact" in evidence and "winner" in evidence and score >= 8
    else:
        accepted = "winner" in evidence and score >= 8
    # Tournament-start dates need explicit complete corroboration even for
    # matches played on day zero or day one. This also protects direct users
    # of the linker that do not pass through cdb_inbox_stage.
    if "date_tournament_window" in evidence:
        accepted = accepted and {
            "winner", "tournament_exact", "round", "surface", "best_of"
        }.issubset(evidence) and not {
            "round_conflict", "surface_conflict", "best_of_conflict"
        }.intersection(evidence)
    # Verified player IDs resolve identity, not the match. Never accept a
    # conflicting event, round or venue by virtue of the crosswalk alone.
    if verified_ids and any(reason in evidence for reason in (
        "round_conflict", "tournament_mismatch", "tournament_missing"
    )):
        accepted = False
    return score, evidence, accepted


def _orientation(source: OfflineMatch, match, verified_ids: tuple[str, str] | None = None) -> tuple[dict[str, float], dict[str, str]] | None:
    a, b = _norm_name(source.player_a), _norm_name(source.player_b)
    p1, p2 = _norm_name(match.player1_name), _norm_name(match.player2_name)
    if verified_ids:
        if verified_ids == (str(match.player1_id), str(match.player2_id)):
            mapping = {"a": "p1", "b": "p2"}
        elif verified_ids == (str(match.player2_id), str(match.player1_id)):
            mapping = {"a": "p2", "b": "p1"}
        else:
            return None
    elif a == p1 and b == p2:
        mapping = {"a": "p1", "b": "p2"}
    elif a == p2 and b == p1:
        mapping = {"a": "p2", "b": "p1"}
    else:
        return None
    incoming: dict[str, float] = {}
    for side, stats in (("a", source.stats_a), ("b", source.stats_b)):
        prefix = mapping[side]
        for field, value in stats.items():
            if field not in STAT_FIELDS:
                continue
            incoming[f"{prefix}_{field}"] = float(value)
    return incoming, mapping


def _quality_ready(stats: dict[str, float | None]) -> bool:
    return all(
        FeatureBuilder._extract_quality(stats, prefix)[0] is not None
        and FeatureBuilder._extract_quality(stats, prefix)[1] is not None
        for prefix in ("p1", "p2")
    )



# Conflict rescue is deliberately narrower than ordinary additive linking.
# A row that disagrees with populated CDB statistics is not trusted for ANY
# new field. For an otherwise disputed match, a missing field must have the
# exact same value from independently charted points and another source.
# ATP all-matches and Sackmann archive records count as ONE source family:
# they can share upstream observations and are not independent votes.
def _reconciliation_family(source: str) -> str:
    prefix = str(source).split(":", 1)[0]
    if prefix in {"sackmann", "all-matches"}:
        return "atp_archive"
    if prefix == "charting":
        return "manual_charting"
    if prefix == "kaggle-hwaitt":
        return "kaggle_hwaitt"
    # Unknown families are never independent corroborators.
    return "uncorroborated"


def _reconcile_linked_fields(
    existing: dict[str, float | None],
    rows: list[dict],
) -> tuple[dict[str, float], list[dict], dict[str, list[int]], set[str]]:
    """Return only additive, defensible fields; quarantine disputed evidence.

    There is NO auto-resolution by source majority, tolerance, or precedence.
    A canonical conflict taints its entire source row. A disputed field is
    never staged. Every staged field on a contested match needs a charting
    witness plus a non-charting witness from a different source family.
    """
    proposals: dict[str, list[tuple[int, float]]] = defaultdict(list)
    conflicts: list[dict] = []
    tainted: set[int] = set()
    for index, row in enumerate(rows):
        for key, raw in row["stats"].items():
            value = float(raw)
            old = existing.get(key)
            if old is not None:
                if not math.isfinite(value) or abs(float(old) - value) > 1e-6:
                    tainted.add(index)
                    conflicts.append({
                        "key": key, "reason": "canonical_conflict",
                        "existing": old, "incoming": value,
                        "source": row["source"], "source_match_id": row["source_match_id"],
                    })
            elif not math.isfinite(value):
                tainted.add(index)
                conflicts.append({
                    "key": key, "reason": "invalid_source_value",
                    "source": row["source"], "source_match_id": row["source_match_id"],
                })
            else:
                proposals[key].append((index, value))

    # Compare ALL observed values, including values from tainted source rows.
    # An outlying source can therefore veto the field, never silently be ignored.
    disputed: set[str] = set()
    for key, observations in proposals.items():
        reference = observations[0][1]
        if any(abs(value - reference) > 1e-6 for _, value in observations[1:]):
            disputed.add(key)
            conflicts.append({
                "key": key, "reason": "source_conflict",
                "observations": [
                    {"source": rows[index]["source"],
                     "source_match_id": rows[index]["source_match_id"], "value": value}
                    for index, value in observations
                ],
            })

    contested = bool(conflicts)
    accepted: dict[str, float] = {}
    field_sources: dict[str, list[int]] = {}
    blocked: set[str] = set(disputed)
    for key, observations in proposals.items():
        if key in disputed:
            continue
        trusted = [(i, value) for i, value in observations if i not in tainted]
        if not trusted:
            blocked.add(key)
            continue
        if contested:
            families = {_reconciliation_family(rows[i]["source"]) for i, _ in trusted}
            # Only independently charted match facts can corroborate a
            # disputed record; two archives of the same upstream are not enough.
            if "manual_charting" not in families or not (families - {"manual_charting", "uncorroborated"}):
                blocked.add(key)
                continue
        accepted[key] = trusted[0][1]
        field_sources[key] = sorted({i for i, _ in trusted})
    return accepted, conflicts, field_sources, blocked


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--history-dir", required=True)
    ap.add_argument("--isolate-provider-collisions", action="store_true")
    ap.add_argument("--expected-provider-quarantine", type=int, default=0)
    ap.add_argument("--source-csv", action="append", default=[])
    ap.add_argument("--all-matches-csv", action="append", default=[])
    ap.add_argument("--kaggle-hwaitt-csv", action="append", default=[])
    ap.add_argument("--charting-zip", default="")
    ap.add_argument("--livetennisapi-reconstructed-csv", action="append", default=[])
    ap.add_argument("--livetennisapi-derived-csv", action="append", default=[])
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--verified-player-crosswalk", default="")
    ap.add_argument("--verified-player-crosswalk-sha256", default="")
    ap.add_argument("--matching-strategy", choices=("name_only", "verified_ids"), default="verified_ids")
    ap.add_argument("--require-verified-identities", action="store_true",
                    help="Fail closed: no name-only fallback for external TML data")
    args = ap.parse_args()
    if args.isolate_provider_collisions != (args.expected_provider_quarantine > 0):
        ap.error("Exact positive provider quarantine expectation and isolation flag must agree")
    if args.require_verified_identities and args.matching_strategy != "verified_ids":
        ap.error("--require-verified-identities needs verified_ids matching")
    links = _read_verified_player_crosswalk(
        args.verified_player_crosswalk, args.verified_player_crosswalk_sha256
    ) if args.matching_strategy == "verified_ids" else {}
    if args.matching_strategy == "name_only" and (args.verified_player_crosswalk or args.verified_player_crosswalk_sha256):
        raise ValueError("name_only comparison must not load a verified crosswalk")

    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)
    matches, safety, protected_ids = select_exact_provider_quarantine(
        load_partitions(args.history_dir),
        expected_rows=args.expected_provider_quarantine,
        preserve_quarantined=False,
    )
    assert not protected_ids.intersection(str(m.match_id) for m in matches)

    canonical_by_day_pair: dict[tuple[str, date, tuple[str, str]], list] = defaultdict(list)
    canonical_by_day_ids: dict[tuple[str, date, frozenset[str]], list] = defaultdict(list)
    by_id = {str(m.match_id): m for m in matches}
    for match in matches:
        pair = tuple(sorted((_norm_name(match.player1_name), _norm_name(match.player2_name))))
        tour = str(match.tour or "").lower()
        day = match.scheduled_at.astimezone(timezone.utc).date()
        canonical_by_day_pair[(tour, day, pair)].append(match)
        canonical_by_day_ids[(tour, day, frozenset((str(match.player1_id), str(match.player2_id))))].append(match)

    sources: list[OfflineMatch] = list(_sackmann_rows(args.source_csv))
    sources.extend(_all_matches_rows(args.all_matches_csv))
    sources.extend(_kaggle_hwaitt_rows(args.kaggle_hwaitt_csv))
    if args.charting_zip:
        sources.extend(_charting_rows(args.charting_zip))
    sources.extend(_livetennisapi_reconstructed_rows(args.livetennisapi_reconstructed_csv))
    sources.extend(_livetennisapi_derived_rows(args.livetennisapi_derived_csv))

    counts = Counter()
    per_source = Counter()
    weak_review: list[dict] = []
    linked: dict[str, list[dict]] = defaultdict(list)

    for source in sources:
        counts["source_rows"] += 1
        per_source[source.source] += 1
        verified_ids, identity_error = _verified_ids(source, links)
        if args.require_verified_identities and not verified_ids:
            counts["blocked_no_two_verified_source_player_ids"] += 1
            continue
        if identity_error:
            counts["identity_crosswalk_quarantined"] += 1
            weak_review.append({
                "source": source.source, "source_match_id": source.source_match_id,
                "reason": identity_error,
            })
            continue
        candidates = []
        deltas = (range(0, 17) if source.source_date_kind == "tournament_start"
                  else (-1, 0, 1))
        for delta in deltas:
            day = source.event_date + timedelta(days=delta)
            if verified_ids:
                candidates.extend(canonical_by_day_ids.get((source.tour, day, frozenset(verified_ids)), []))
            else:
                candidates.extend(canonical_by_day_pair.get((source.tour, day, source.pair_key), []))
        # Same canonical row can only appear once, but de-duplicate defensively.
        unique = {str(m.match_id): m for m in candidates}
        scored = []
        for match in unique.values():
            score, evidence, accepted = _candidate_score(source, match, verified_ids)
            if score > -100:
                scored.append((score, accepted, match, evidence))
        scored.sort(key=lambda item: item[0], reverse=True)

        if not scored:
            counts["unmatched"] += 1
            continue
        top_score = scored[0][0]
        top = [item for item in scored if item[0] == top_score]
        if len(top) != 1:
            counts["ambiguous"] += 1
            weak_review.append({
                "source": source.source,
                "source_match_id": source.source_match_id,
                "reason": "ambiguous",
                "candidate_match_ids": [str(item[2].match_id) for item in top],
                "score": top_score,
            })
            continue
        score, accepted, match, evidence = top[0]
        if not accepted:
            counts["weak_evidence"] += 1
            weak_review.append({
                "source": source.source,
                "source_match_id": source.source_match_id,
                "reason": "weak_evidence",
                "candidate_match_id": str(match.match_id),
                "score": score,
                "evidence": evidence,
            })
            continue
        oriented = _orientation(source, match, verified_ids)
        if not oriented:
            counts["orientation_unverified"] += 1
            continue
        incoming, mapping = oriented
        if not incoming:
            counts["no_supported_stats"] += 1
            continue
        counts["identity_linked"] += 1
        if verified_ids:
            counts["verified_id_linked"] += 1
        else:
            counts["name_linked"] += 1
        linked[str(match.match_id)].append({
            "source": source.source,
            "source_match_id": source.source_match_id,
            "score": score,
            "evidence": evidence,
            "mapping": mapping,
            # Keep external source IDs as namespaced provenance alongside
            # the canonical match ID; never replace canonical player IDs.
            "source_player_a_id": source.source_player_a_id,
            "source_player_b_id": source.source_player_b_id,
            "source_id_namespace": source.source_id_namespace,
            "stats": incoming,
        })

    staged: list[dict] = []
    quarantine: list[dict] = []
    staged_field_counts = Counter()
    quality_before = sum(1 for m in matches if _quality_ready(m.stats or {}))
    projected_quality = quality_before

    for mid, rows in linked.items():
        match = by_id[mid]
        existing = dict(match.stats or {})
        merged, conflict, field_sources, blocked = _reconcile_linked_fields(existing, rows)
        if conflict:
            counts["stat_conflict_matches"] += 1
            counts["conflicted_stat_fields"] += len({item["key"] for item in conflict})
            counts["blocked_conflicted_fields"] += len(blocked)
            quarantine.append({
                "match_id": mid,
                "conflicts": conflict,
                "blocked_missing_fields": sorted(blocked),
                "rescued_fields": sorted(merged),
                "sources": [
                    {k: row[k] for k in ("source", "source_match_id", "score", "evidence", "mapping", "source_player_a_id", "source_player_b_id", "source_id_namespace")}
                    for row in rows
                ],
            })
            if merged:
                counts["partial_staged_matches"] += 1
                counts["rescued_stat_fields"] += len(merged)
        if not merged:
            if not conflict:
                counts["already_present"] += 1
            continue
        used_indices = sorted({index for indices in field_sources.values() for index in indices})
        provenance = [
            {k: rows[index][k] for k in ("source", "source_match_id", "score", "evidence", "mapping", "source_player_a_id", "source_player_b_id", "source_id_namespace")}
            for index in used_indices
        ]

        projected = dict(existing)
        projected.update(merged)
        was_ready = _quality_ready(existing)
        is_ready = _quality_ready(projected)
        if is_ready and not was_ready:
            projected_quality += 1
        staged_field_counts.update(merged.keys())
        if any(
            key.split("_", 1)[1] in RICH_CHARTING_FIELDS
            for key in merged
            if "_" in key
        ):
            counts["rich_staged_matches"] += 1
        staged.append({
            "schema": 1,
            "match_id": mid,
            "canonical": {
                "tour": str(match.tour or "").lower(),
                "scheduled_date_utc": match.scheduled_at.astimezone(timezone.utc).date().isoformat(),
                "player1_id": str(match.player1_id),
                "player1_name": str(match.player1_name),
                "player2_id": str(match.player2_id),
                "player2_name": str(match.player2_name),
                "surface": str(match.surface or ""),
                "tournament": str(match.tournament or ""),
                "round_name": str(match.round_name or ""),
                "winner_id": str(match.winner_id or ""),
            },
            "incoming_stats": merged,
            "sources": provenance,
            "field_source_indices": {
                key: [used_indices.index(i) for i in indices]
                for key, indices in sorted(field_sources.items())
            },
            "quality_ready_before": was_ready,
            "quality_ready_after": is_ready,
            "import_ready": True,
        })
        counts["staged_matches"] += 1

    report = {
        "schema": 1,
        "canonical_rows": len(matches),
        "full_canonical_rows": safety["input_rows"],
        "excluded_ambiguous_provider_rows": safety["quarantined_rows"],
        "source_rows": len(sources),
        "counts": dict(counts),
        "source_rows_by_source": dict(per_source),
        "staged_field_counts": dict(sorted(staged_field_counts.items())),
        "quality_ready_before": quality_before,
        "quality_ready_projected_after": projected_quality,
        "quality_ready_projected_added": projected_quality - quality_before,
        "production_mutated": False,
        "api_requests": 0,
        "matching_strategy": args.matching_strategy,
        "require_verified_identities": bool(args.require_verified_identities),
        "verified_crosswalk_sha256": args.verified_player_crosswalk_sha256 or None,
        "verified_crosswalk_entries": len(links),
        "note": "Read-only linker. No canonical history write and no provider call occurred.",
    }
    (out / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    with (out / "auto_linked.jsonl").open("w", encoding="utf-8") as handle:
        for row in staged:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (out / "review.jsonl").open("w", encoding="utf-8") as handle:
        for row in weak_review:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (out / "quarantine.jsonl").open("w", encoding="utf-8") as handle:
        for row in quarantine:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    from _clean_exit import run
    run(main)
