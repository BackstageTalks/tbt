"""Bounded public Fortuna SK player-aces capture; no CDB or publication writes.

Only complete, full-match player O/U markets are eligible. The public rendered
HTML is compressed into the archive so consumers can independently replay every
price, participant, native market ID and scheduled time. No signed-in session is
used. A failed/partial scan is evidence of unavailable coverage, not an empty
offer and never permission to reuse an older positive quote.
"""
from __future__ import annotations

import argparse
import base64
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import gzip
import hashlib
from html import escape, unescape
from html.parser import HTMLParser
import io
import json
import math
from pathlib import Path
import re
import time as clock
import unicodedata
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

from fortuna_aces_bounds import MAX_CATEGORIES, MAX_EVENTS

ORIGIN = "https://www.ifortuna.sk"
INDEX = ORIGIN + "/stavkovanie/tenis?tab=matches"
TZ = ZoneInfo("Europe/Bratislava")
MAX_HTML_BYTES = 5_000_000
DEFAULT_MAX_SECONDS = 300
NEXT_DAY_MAX_SECONDS = 600
SOURCE = "public_fortuna_sk"
EVENT_ID = re.compile(r"ufo:mtch:[A-Za-z0-9-]+\Z")
MARKET_ID = re.compile(r"ufo:mkt:[A-Za-z0-9-]+\Z")
DATE_TIME = re.compile(r"\b(\d{1,2})\.\s*(\d{1,2})\.\s*(\d{4})\s+(\d{1,2}):(\d{2})\b")
LINE = re.compile(r"\s*([+-]|viac ako|menej ako|over|under)\s*(\d{1,2}(?:[.,]\d+)?)\s*\Z")
ACES_LABEL = re.compile(r"\b(es|esa|aces?)\b")
MARKET_CARD = '[data-testing-selector="MatchDetailCard"]'
FINISHED_DETAIL = ('[data-testing-selector="DetailPage"] '
                   '[data-testing-selector="FinishedMatchSubpage"] '
                   '[data-testing-selector="EmptyStateCard"]')
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
CAPTURE_REASONS = frozenset((
    "ambiguous_bookmaker_local_time", "ambiguous_bookmaker_start_time",
    "capture_time_budget_exceeded", "event_redirect_mismatch",
    "invalid_fortuna_source", "missing_ambiguous_or_live_event",
    "missing_or_ambiguous_players", "oversized_or_empty_html",
    "public_market_cards_missing", "public_markets_not_rendered",
    "public_page_unavailable", "public_rate_limited", "public_access_denied", "source_host_not_permitted",
))


class CaptureStopped(RuntimeError):
    """A hard time or provider backoff gate; do not make further requests."""


class DetailWithoutQuote(ValueError):
    """A rendered detail that cannot supply a prematch ace price."""


def norm(value):
    plain = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join("".join(c for c in plain if not unicodedata.combining(c)).split())


def _source_path(url):
    if not isinstance(url, str):
        return None
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    if (p.scheme != "https" or p.netloc != "www.ifortuna.sk"
            or p.username or p.password or p.fragment
            or "%" in p.path or ".." in p.path):
        return None
    parts = p.path.strip("/").split("/")
    if parts[:2] != ["stavkovanie", "tenis"]:
        return None
    return parts


def is_simulated_path(parts):
    """Fortuna "Simulated Reality League" (srl-*) events are virtual, never real tennis."""
    return any(norm(part).startswith("srl-") or "simulated-reality" in norm(part)
               for part in parts[2:4])


def is_detail_url(url):
    parts = _source_path(url)
    return bool(parts and len(parts) >= 5 and not urlsplit(url).query
                and not is_simulated_path(parts))


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
        self.categories = []
        self.stack = []
        self.category_depths = []
        self.empty_category = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        depth = len(self.stack)
        if attrs.get("data-testing-selector") == "OfferSportCategoryContainer":
            self.category_depths.append(depth)
        if attrs.get("data-testing-selector") == "EmptyStateCard" and self.category_depths:
            self.empty_category = True
        if tag not in VOID:
            self.stack.append(tag)
        if tag != "a":
            return
        url = urljoin(ORIGIN, attrs.get("href") or "")
        parts = _source_path(url)
        if not parts or len(parts) < 3 or is_simulated_path(parts):
            return
        query = parse_qs(urlsplit(url).query)
        if query.get("tab") == ["outrights"]:
            return
        # Discover all tennis tours from actual links, including Challenger
        # and ITF. Never manufacture category or event URLs.
        cleaned = ORIGIN + urlsplit(url).path.rstrip("/")
        if len(parts) < 5 and query.get("tab") == ["matches"]:
            cleaned += "?tab=matches"
        target = self.urls if len(parts) >= 5 else self.categories
        if cleaned not in target:
            target.append(cleaned)

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        depth = len(self.stack) - 1 - self.stack[::-1].index(tag)
        del self.stack[depth:]
        self.category_depths[:] = [d for d in self.category_depths if d < depth]

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)


def select_diverse_urls(urls, limit):
    groups = {}
    for url in urls:
        if is_detail_url(url):
            key = tuple(_source_path(url)[2:4])
            if url not in groups.setdefault(key, []):
                groups[key].append(url)
    chosen = []
    while groups and len(chosen) < limit:
        for group in list(groups):
            chosen.append(groups[group].pop(0))
            if not groups[group]:
                del groups[group]
            if len(chosen) == limit:
                break
    return chosen


def market_kind(label):
    label = norm(unescape(label))
    # An explicit full-match label excludes totals, set/tiebreak props and
    # the unverified two/three-way Most Aces settlement contract.
    if (not label.startswith("zapas:")
            or not ACES_LABEL.search(label)
            or not re.search(r"\b(pocet|total)\b", label)
            or re.search(r"\b(set\w*|tiebreak|tajbrejk|viac|najviac|most|more)\b", label)):
        return None
    return "player_aces_ou"


class _Detail(HTMLParser):
    """Read public DOM attributes without pooling outcomes across card bounds."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.captures = []
        self.ids, self.players, self.starts, self.cards = [], [], [], []
        self.active_cards = []
        self.detail_depth = self.finished_depth = None
        self.finished = self.offer_loaded = False
        self.live = False

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        depth = len(self.stack)
        selector = attrs.get("data-testing-selector")
        if selector == "DetailPage":
            self.detail_depth = depth
            self.ids.append(attrs.get("data-id") or "")
            self.live |= (attrs.get("data-is-live") == "true"
                          or norm(attrs.get("data-status")) in ("live", "inplay", "in_play"))
        if self.detail_depth is not None:
            if selector == "FinishedMatchSubpage":
                self.finished_depth = depth
            if selector == "EmptyStateCard" and self.finished_depth is not None:
                self.finished = True
            if selector == "FixtureStripeContent" and attrs.get("is-loading") == "false":
                self.offer_loaded = True
        if selector in ("LiveStartDateTime", "LiveMatchScore", "LiveScoreboard"):
            self.live = True
        if "participants-panel__participant-label" in (attrs.get("class") or "").split():
            self.captures.append([depth, "player", []])
        if selector == "PrematchStartDateTime":
            self.captures.append([depth, "start", []])
        if selector == "MatchDetailCard":
            card = {"label": attrs.get("aria-label") or "", "outcomes": [],
                    "expanded": attrs.get("aria-expanded") != "false"}
            self.cards.append(card)
            self.active_cards.append((depth, card))
        if attrs.get("data-outcome") is not None and self.active_cards:
            self.active_cards[-1][1]["outcomes"].append(attrs["data-outcome"])
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag not in self.stack:
            return
        depth = len(self.stack) - 1 - self.stack[::-1].index(tag)
        del self.stack[depth:]
        if self.detail_depth is not None and depth <= self.detail_depth:
            self.detail_depth = None
        if self.finished_depth is not None and depth <= self.finished_depth:
            self.finished_depth = None
        for item in list(self.captures):
            if item[0] >= depth:
                value = " ".join("".join(item[2]).split())
                (self.players if item[1] == "player" else self.starts).append(value)
                self.captures.remove(item)
        self.active_cards[:] = [(d, c) for d, c in self.active_cards if d < depth]

    def handle_data(self, data):
        for capture in self.captures:
            capture[2].append(" " + data + " ")


def _scheduled(values):
    parsed = set()
    for value in values:
        match = DATE_TIME.search(value)
        if not match:
            # Responsive layouts repeat the selector on date-only/time-only
            # children. Accept a unique FULL timestamp, never infer from parts.
            continue
        d, m, y, hh, mm = map(int, match.groups())
        naive = datetime(y, m, d, hh, mm)
        a, b = (naive.replace(tzinfo=TZ, fold=fold) for fold in (0, 1))
        if a.utcoffset() != b.utcoffset():
            raise ValueError("ambiguous_bookmaker_local_time")
        parsed.add(a.astimezone(timezone.utc))
    if len(parsed) != 1:
        raise ValueError("ambiguous_bookmaker_start_time")
    return parsed.pop()


def _pairs(card, players):
    label = norm(card["label"])
    named = [p for p in players if re.search(r"(?<!\w)" + re.escape(norm(p)) + r"(?!\w)", label)]
    if len(named) != 1 or not card["expanded"]:
        return []
    groups = {}
    for value in card["outcomes"]:
        try:
            raw = json.loads(value)
            if not isinstance(raw, dict):
                return []
            market_id = raw.get("marketId")
            if not isinstance(market_id, str) or not MARKET_ID.fullmatch(market_id):
                return []
            groups.setdefault(market_id, []).append(raw)
        except (TypeError, ValueError):
            return []
    result = []
    for market_id, outcomes in groups.items():
        if len(outcomes) != 2:
            continue
        sides = {}
        for raw in outcomes:
            selection = LINE.fullmatch(norm(raw.get("longName")))
            try:
                price = float(raw["odds"])
            except (TypeError, ValueError, KeyError, OverflowError):
                break
            option_id = raw.get("id")
            if (raw.get("displayType") != "OPEN" or isinstance(raw.get("odds"), bool)
                    or not math.isfinite(price) or not 1.01 <= price <= 100
                    or not selection or not isinstance(option_id, str) or not option_id.strip()):
                break
            line = float(selection[2].replace(",", "."))
            # Half-ace lines have no integer push; no inferred N+ alternative.
            side = "+" if selection[1] in ("+", "viac ako", "over") else "-"
            if not 0.5 <= line <= 99.5 or line % 1 != 0.5 or side in sides:
                break
            sides[side] = (line, price, option_id)
        if (set(sides) != {"+", "-"} or sides["+"][0] != sides["-"][0]
                or sides["+"][2] == sides["-"][2]):
            continue
        result.append({"market_id": market_id, "player": named[0], "line": sides["+"][0],
                       "over": sides["+"][1], "under": sides["-"][1],
                       "over_option_id": sides["+"][2], "under_option_id": sides["-"][2]})
    return result


def parse_detail(html, url, captured_at):
    if (not is_detail_url(url) or not isinstance(captured_at, datetime)
            or captured_at.tzinfo is None or not isinstance(html, str)):
        raise ValueError("invalid_fortuna_source")
    raw = html.encode("utf-8")
    if not 0 < len(raw) <= MAX_HTML_BYTES:
        raise ValueError("oversized_or_empty_html")
    page = _Detail()
    page.feed(html)
    page.close()
    if page.finished and page.ids == [""] and not (page.live or page.players or page.starts or page.cards):
        raise DetailWithoutQuote("finished_events")
    if (page.live or page.finished or len(set(page.ids)) != 1
            or not EVENT_ID.fullmatch(page.ids[0])):
        raise ValueError("missing_ambiguous_or_live_event")
    if len(page.players) != 2 or not all(page.players) or norm(page.players[0]) == norm(page.players[1]):
        raise ValueError("missing_or_ambiguous_players")
    if not page.cards:
        raise ValueError("public_market_cards_missing")
    if not page.starts and page.offer_loaded and all(
        norm(card["label"]) and not ACES_LABEL.search(norm(card["label"])) for card in page.cards
    ):
        # A loaded offer can show its other markets while omitting the start
        # time entirely. It supplies no eligible player-aces market to price.
        raise DetailWithoutQuote("no_aces_without_start_events")
    scheduled = _scheduled(page.starts)
    markets = [{"market_name": c["label"], "kind": "player_aces_ou",
                "outcomes_observed": len(c["outcomes"]), "verified_pairs": _pairs(c, page.players)}
               for c in page.cards if market_kind(c["label"]) == "player_aces_ou"]
    return {"provider": "fortuna_sk", "event_id": page.ids[0], "players": page.players,
            "scheduled_at": scheduled.isoformat(),
            "captured_at": captured_at.astimezone(timezone.utc).isoformat(),
            "source_url": url, "source_sha256": hashlib.sha256(raw).hexdigest(),
            "source_html_gzip_b64": base64.b64encode(gzip.compress(raw, mtime=0)).decode("ascii"),
            "market_groups_seen": len(page.cards), "aces_markets": markets}


def decode_source_html(event):
    encoded = event.get("source_html_gzip_b64")
    if not isinstance(encoded, str) or not 0 < len(encoded) <= 7_000_000:
        raise ValueError("invalid_source_evidence")
    compressed = base64.b64decode(encoded, validate=True)
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as source:
        raw = source.read(MAX_HTML_BYTES + 1)
    if not 0 < len(raw) <= MAX_HTML_BYTES or hashlib.sha256(raw).hexdigest() != event.get("source_sha256"):
        raise ValueError("source_evidence_checksum_mismatch")
    return raw.decode("utf-8")


def _bounds(day):
    return (datetime.combine(day, time(6), TZ).astimezone(timezone.utc),
            datetime.combine(day + timedelta(days=1), time(6), TZ).astimezone(timezone.utc))


def _capture_error(url, exc):
    result = {"url": url, "error": type(exc).__name__}
    reason = str(exc)
    if reason in CAPTURE_REASONS:
        result["reason"] = reason
    return result


def _time_limit(allow_same_day):
    return DEFAULT_MAX_SECONDS if allow_same_day else NEXT_DAY_MAX_SECONDS


def collect(target_day, *, get, now=None, max_events=MAX_EVENTS, allow_same_day=False,
            sleep_seconds=0.35, max_seconds=DEFAULT_MAX_SECONDS, private_scan=None):
    if not isinstance(target_day, date) or isinstance(target_day, datetime):
        raise ValueError("invalid_target_day")
    if isinstance(max_events, bool) or not isinstance(max_events, int) or not 1 <= max_events <= MAX_EVENTS:
        raise ValueError(f"max_events_must_be_1_to_{MAX_EVENTS}")
    time_limit = _time_limit(allow_same_day)
    if type(max_seconds) is not int or not 1 <= max_seconds <= time_limit:
        raise ValueError(f"max_seconds_must_be_1_to_{time_limit}")
    fixed_clock = now is not None
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("timezone_required")
    start, end = _bounds(target_day)
    if now >= end or (now >= start and not allow_same_day):
        raise ValueError("past_day_or_same_day_not_enabled")
    if target_day > now.astimezone(TZ).date() + timedelta(days=1):
        raise ValueError("target_day_too_far_ahead")
    report = {"schema": 2, "source": SOURCE, "mode": "read_only_aces",
              "target_betting_day": target_day.isoformat(), "captured_at": now.isoformat(),
              "completed_at": now.isoformat(), "status": "audited",
              "target_start": start.isoformat(), "target_end": end.isoformat(),
              "provider_requests": 0, "catalog_requests": 0, "detail_requests": 0,
              "request_count_basis": "top_level_page_navigations",
              "candidate_urls": 0, "detail_limit": max_events, "detail_cap_skipped": 0,
              "detail_stop_skipped": 0, "coverage_truncated": False, "events_in_target_window": [],
              "exact_aces_pairs": 0, "already_started_events": 0, "outside_target_events": 0,
              "finished_events": 0, "no_aces_without_start_events": 0,
              "errors": [], "provider_paid_calls": 0, "cdb_writes": 0, "published_picks_changed": 0}
    deadline = clock.monotonic() + max_seconds

    def fetch(url, kind):
        if clock.monotonic() >= deadline:
            raise CaptureStopped("capture_time_budget_exceeded")
        if report["provider_requests"] and sleep_seconds:
            clock.sleep(sleep_seconds)
            if clock.monotonic() >= deadline:
                raise CaptureStopped("capture_time_budget_exceeded")
        report["provider_requests"] += 1
        report[kind + "_requests"] += 1
        if private_scan is not None and kind == "detail":
            opened.append(url)
        html = get(url)
        if clock.monotonic() >= deadline:
            raise CaptureStopped("capture_time_budget_exceeded")
        return html

    opened = []
    links = Links()
    empty_index = False
    stopped = False
    try:
        index_html = fetch(INDEX, "catalog")
        links.feed(index_html)
        empty_index = links.empty_category
        categories = list(links.categories[:MAX_CATEGORIES])
        report["coverage_truncated"] |= len(links.categories) > MAX_CATEGORIES
        for category in categories:
            try:
                sub = Links()
                sub.feed(fetch(category, "catalog"))
                for url in sub.urls:
                    if url not in links.urls:
                        links.urls.append(url)
            except (OSError, ValueError, RuntimeError) as exc:
                report["errors"].append(_capture_error(category, exc))
                if isinstance(exc, CaptureStopped):
                    stopped = True
                    break
    except (OSError, ValueError, RuntimeError) as exc:
        report["errors"].append(_capture_error(INDEX, exc))
        stopped = isinstance(exc, CaptureStopped)
    report["candidate_urls"] = len(links.urls)
    detail_urls = select_diverse_urls(links.urls, max_events)
    report["detail_cap_skipped"] = len(links.urls) - len(detail_urls)
    report["coverage_truncated"] |= bool(report["detail_cap_skipped"])
    for url in (() if stopped else detail_urls):
        try:
            html = fetch(url, "detail")
            captured = now if fixed_clock else datetime.now(timezone.utc)
            event = parse_detail(html, url, captured)
            scheduled = datetime.fromisoformat(event["scheduled_at"])
            if scheduled <= captured:
                report["already_started_events"] += 1
            elif start <= scheduled < end:
                report["events_in_target_window"].append(event)
            else:
                report["outside_target_events"] += 1
        except DetailWithoutQuote as exc:
            report[str(exc)] += 1
        except (OSError, ValueError, RuntimeError) as exc:
            report["errors"].append(_capture_error(url, exc))
            if isinstance(exc, CaptureStopped) or clock.monotonic() >= deadline:
                stopped = True
                break
    if stopped:
        report["detail_stop_skipped"] = len(detail_urls) - report["detail_requests"]
    report["completed_at"] = (now if fixed_clock else datetime.now(timezone.utc)).isoformat()
    report["exact_aces_pairs"] = sum(len(m["verified_pairs"])
        for e in report["events_in_target_window"] for m in e["aces_markets"])
    report["coverage_truncated"] |= bool(report["errors"])
    if (not links.urls and not empty_index) or report["errors"]:
        report["status"] = "source_unavailable"
    elif not report["exact_aces_pairs"]:
        report["status"] = "no_exact_aces_market_available"
    if private_scan is not None:
        # Keep URLs and bindings separate from the public artifact. Parsed
        # details only verify identities of opened links, never unopened ones.
        private_scan.update(schema=1, kind="fortuna-scan", day=target_day.isoformat(),
                            completed_at=report["completed_at"], limit=max_events,
                            catalog_count=len(links.urls), opened_count=len(opened),
                            urls=list(links.urls), scanned_urls=opened, bindings=[
                                {k: e[k] for k in ("source_url", "players", "scheduled_at")}
                                for e in report["events_in_target_window"]])
    return report


def _validate_navigation(response, current_url):
    if response is not None and response.status == 403:
        raise CaptureStopped("public_access_denied")
    if response is not None and response.status == 429:
        raise CaptureStopped("public_rate_limited")
    if response is None or response.status != 200 or not _source_path(current_url):
        raise RuntimeError("public_page_unavailable")


def collect_rendered(target_day, *, max_events=MAX_EVENTS, allow_same_day=False,
                     max_seconds=DEFAULT_MAX_SECONDS, private_scan=None):
    from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout, sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page(locale="sk-SK", timezone_id="Europe/Bratislava")
            # Fresh anonymous context only; no user cookies or credentials.
            page.set_default_timeout(12_000)

            def rendered(url):
                if not _source_path(url):
                    raise ValueError("source_host_not_permitted")
                try:
                    response = page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                    _validate_navigation(response, page.url)
                    if is_detail_url(url):
                        page.wait_for_selector(f"{MARKET_CARD}, {FINISHED_DETAIL}", timeout=12_000)
                        if page.url.rstrip("/") != url.rstrip("/"):
                            raise RuntimeError("event_redirect_mismatch")
                        cards = page.locator(MARKET_CARD)
                        for i in range(min(cards.count(), 150)):
                            card = cards.nth(i)
                            if (market_kind(card.get_attribute("aria-label") or "") != "player_aces_ou"
                                    or card.get_attribute("aria-expanded") != "false"):
                                continue
                            header = card.locator('div.cursor-pointer[tabindex="0"]')
                            if header.count() == 1:
                                # Expand only the market heading. Never click
                                # outcomes, betslips, login or account controls.
                                header.click(timeout=3000)
                                page.wait_for_timeout(250)
                        return page.content()
                    page.wait_for_function("""() => !!document.querySelector(
                      '[data-testing-selector="OfferSportCategoryContainer"] [data-testing-selector="EmptyStateCard"]')
                      || [...document.querySelectorAll('a[href]')].some(a =>
                      a.origin === 'https://www.ifortuna.sk' && a.pathname.startsWith('/stavkovanie/tenis/')
                      && a.pathname.split('/').filter(Boolean).length >= 5)""", timeout=12_000)
                    seen = set()
                    for _ in range(4):
                        seen.update(page.eval_on_selector_all('a[href]', 'nodes => nodes.map(a => a.href)'))
                        page.evaluate('window.scrollTo(0, document.body.scrollHeight)')
                        page.wait_for_timeout(200)
                    return page.content() + "".join('<a href="' + escape(u, quote=True) + '"></a>' for u in sorted(seen))
                except BrowserTimeout as exc:
                    raise RuntimeError("public_markets_not_rendered") from exc
                except BrowserError as exc:
                    raise RuntimeError("public_page_unavailable") from exc

            return collect(target_day, get=rendered, max_events=max_events, allow_same_day=allow_same_day,
                           max_seconds=max_seconds, private_scan=private_scan)
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target-day", type=date.fromisoformat, required=True)
    parser.add_argument("--max-events", type=int, default=MAX_EVENTS)
    parser.add_argument("--max-seconds", type=int, default=DEFAULT_MAX_SECONDS)
    parser.add_argument("--allow-same-day", action="store_true")
    parser.add_argument("--out", default="reports/fortuna-aces/odds.json")
    parser.add_argument("--private-scan-out")
    args = parser.parse_args()
    if not 1 <= args.max_events <= MAX_EVENTS:
        parser.error(f"max-events must be 1..{MAX_EVENTS}")
    time_limit = _time_limit(args.allow_same_day)
    if not 1 <= args.max_seconds <= time_limit:
        parser.error(f"max-seconds must be 1..{time_limit}")
    private_scan = {} if args.private_scan_out else None
    try:
        report = collect_rendered(args.target_day, max_events=args.max_events, allow_same_day=args.allow_same_day,
                                  max_seconds=args.max_seconds,
                                  **({"private_scan": private_scan} if private_scan is not None else {}))
    except Exception as exc:
        # Browser installation/startup failure is not a zero-market success.
        report = {"schema": 2, "source": SOURCE, "target_betting_day": args.target_day.isoformat(),
                  "captured_at": datetime.now(timezone.utc).isoformat(), "status": "source_unavailable",
                  "coverage_truncated": True, "events_in_target_window": [], "exact_aces_pairs": 0,
                  "errors": [{"error": type(exc).__name__}], "cdb_writes": 0,
                  "published_picks_changed": 0, "provider_paid_calls": 0}
    dest = Path(args.out)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(report, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    if private_scan:
        try:
            from ace_pairing_freeze import local_write
            local_write(args.private_scan_out, private_scan)
        except (OSError, RuntimeError, TypeError, ValueError):
            print(json.dumps({"ace_pairing_shadow": "FORTUNA_SCAN_FREEZE_UNAVAILABLE"}))
    summary = {k: report.get(k) for k in ("status", "target_betting_day", "provider_requests",
               "candidate_urls", "detail_requests", "detail_limit", "detail_cap_skipped",
               "detail_stop_skipped", "exact_aces_pairs", "coverage_truncated", "cdb_writes",
               "finished_events", "no_aces_without_start_events")}
    summary["error_counts"] = dict(sorted(Counter(
        item.get("reason", item["error"]) for item in report["errors"]
    ).items()))
    print(json.dumps(summary))
    if report["status"] == "source_unavailable" or report["coverage_truncated"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
