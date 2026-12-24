from __future__ import annotations

import hashlib
import math
from datetime import datetime, timezone
from typing import Any, Iterable


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def stable_hash(value: str) -> int:
    return int(hashlib.sha256(value.encode("utf-8")).hexdigest()[:16], 16)


def deterministic_id(parts: Iterable[Any]) -> str:
    text = "|".join(str(p or "") for p in parts)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:24]


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def safe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    if isinstance(value, str):
        text = value.strip().replace("%", "").replace(",", ".")
        try:
            result = float(text)
        except ValueError:
            return None
        if "%" in value or result > 1.5:
            return result / 100.0
        return result
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


RATE_STAT_SUFFIXES = frozenset({
    "first_serve_in",
    "first_serve_win",
    "second_serve_win",
    "service_points_won",
    "ace_rate",
    "return_points_won",
    "break_points_won",
})


def is_rate_stat_field(name: Any) -> bool:
    text = str(name or "").strip().lower()
    if text.startswith("p1_") or text.startswith("p2_"):
        text = text[3:]
    return text in RATE_STAT_SUFFIXES


def normalize_rate(value: Any, *, percent_hint: bool = False) -> float | None:
    """Normalize an explicitly rate-like value without guessing count units.

    Numeric strings and numeric JSON values have identical semantics.
    - 0..1 is accepted as an already-normalized fraction.
    - an explicit trailing '%' is accepted as 0..100 percent.
    - with percent_hint=True, values >1 and <=100 are accepted as percent.
    - values >1 without an explicit percent signal are rejected rather than guessed.
    - missing/invalid/non-finite values remain missing.
    """
    if value is None or value == "" or isinstance(value, bool):
        return None

    explicit_percent = False
    if isinstance(value, str):
        text = value.strip().replace(",", ".")
        if not text:
            return None
        if text.endswith("%"):
            explicit_percent = True
            text = text[:-1].strip()
        try:
            result = float(text)
        except ValueError:
            return None
    else:
        try:
            result = float(value)
        except (TypeError, ValueError):
            return None

    if not math.isfinite(result) or result < 0:
        return None

    if explicit_percent:
        return result / 100.0 if result <= 100 else None

    if result <= 1:
        return result

    if percent_hint and result <= 100:
        return result / 100.0

    return None


def safe_int(value: Any) -> int | None:
    try:
        if value in (None, ""):
            return None
        return int(float(value))
    except (TypeError, ValueError):
        return None


def parse_datetime(value: Any) -> datetime:
    """Parse a required provider timestamp without manufacturing a fallback time."""
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        ts = float(value)
        if not math.isfinite(ts):
            raise ValueError(f"Invalid datetime value: {value!r}")
        # Provider timestamps may be seconds or milliseconds.
        if ts > 10_000_000_000:
            ts /= 1000.0
        try:
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
        except (OverflowError, OSError, ValueError) as exc:
            raise ValueError(f"Invalid datetime value: {value!r}") from exc
    elif isinstance(value, str) and value.strip():
        text = value.strip().replace("Z", "+00:00")
        dt = None
        for candidate in (text, text.replace(" ", "T", 1)):
            try:
                dt = datetime.fromisoformat(candidate)
                break
            except ValueError:
                continue
        if dt is None:
            for fmt in (
                "%Y-%m-%d",
                "%d.%m.%Y",
                "%Y/%m/%d",
                "%Y-%m-%d %H:%M:%S",
            ):
                try:
                    dt = datetime.strptime(text, fmt)
                    break
                except ValueError:
                    continue
        if dt is None:
            raise ValueError(f"Invalid datetime value: {value!r}")
    else:
        raise ValueError("Missing datetime value")

    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def surface_is_indoor(value: Any) -> bool:
    """True only when the surface text itself says indoor: "Red clay indoor", "Hard - I", "I.hard"."""
    text = str(value or "").strip().lower()
    return "indoor" in text or text.startswith("i.hard") or text.endswith("- i")


def normalize_surface(value: Any) -> str:
    text = str(value or "").strip().lower()
    if "clay" in text:    # indoor clay is clay; the hall is a separate fact
        return "clay"
    if surface_is_indoor(text):
        return "indoor_hard"
    if "grass" in text:
        return "grass"
    if "carpet" in text:
        return "carpet"
    if "hard" in text or "acrylic" in text:
        return "hard"
    return "unknown"


def surface_setting(value: Any) -> bool | None:
    """True indoor, False outdoor, None when neither a flag nor the surface text says it."""
    if isinstance(value, bool):
        return value
    if surface_is_indoor(value):
        return True
    text = str(value or "").strip().lower()
    return False if "outdoor" in text or text.endswith("- o") else None


def event_surface_text(event: dict[str, Any]) -> Any:
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    return event.get("groundType") or event.get("surface") or tournament.get("groundType") or unique.get("groundType")


def event_hall_witnesses(event: dict[str, Any]) -> tuple:
    """Every flag and court text of a raw event, its tournament and unique tournament. The parser and the brackets share it."""
    tournament = event.get("tournament") if isinstance(event.get("tournament"), dict) else {}
    unique = tournament.get("uniqueTournament") if isinstance(tournament.get("uniqueTournament"), dict) else {}
    court = event.get("court")
    flags = [{"true": True, "1": True, "false": False, "0": False}.get(str(event.get(key)).strip().lower())
             for key in ("indoor", "isIndoor")]
    texts = [event.get(key) for key in ("groundType", "surface", "courtName")]
    texts += [court.get(key) for key in ("name", "court_name", "type")] if isinstance(court, dict) else [court]
    texts += [scope.get(key) for scope in (tournament, unique) for key in ("groundType", "ground_type")]
    return *flags, *(text for text in texts if isinstance(text, str))


def agreed_setting(*witnesses: Any) -> bool | None:
    """True or False when all witnesses that state the setting agree, otherwise None."""
    said = {surface_setting(value) for value in witnesses} - {None}
    return said.pop() if len(said) == 1 else None


def clay_hall(surface: str, *witnesses: Any) -> dict[str, bool]:
    """{"indoor": True} for clay when every witness that states the setting says indoor, otherwise nothing.

    Indoor hard already says it in the surface. An unmarked court and contradicting witnesses stay unknown.
    """
    return {"indoor": True} if surface == "clay" and agreed_setting(*witnesses) is True else {}


def first_present(mapping: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in mapping and mapping[key] not in (None, ""):
            return mapping[key]
    return None


def dig(mapping: Any, *path: str) -> Any:
    cur = mapping
    for key in path:
        if not isinstance(cur, dict) or key not in cur:
            return None
        cur = cur[key]
    return cur


def logit(p: float) -> float:
    p = clamp(p, 1e-6, 1 - 1e-6)
    return math.log(p / (1 - p))
