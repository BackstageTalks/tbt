"""Descriptive DF replay. Bulk opening prices have no verified receipt timestamp."""
import argparse
from collections import defaultdict
from datetime import timedelta
import gzip
from itertools import groupby
import json
from pathlib import Path
from zipfile import ZipFile

from _bootstrap import ROOT
from import_cdb_bulk_odds import dec, side
from tbt.data.history_snapshot import load_snapshot
from tbt.services.ace_selection import _history_index, _projection, _number, EXCLUDED_STATUSES


def opening_band(market):
    if market.get("marketId") != 1 or market.get("isLive") is not False:
        return None
    prices = {c.get("name"): dec(c.get("initialFractionalValue")) for c in market.get("choices", [])}
    if set(prices) != {"1", "2"}:
        return None
    odds = side(prices["1"], prices["2"])
    if odds:
        return min(4, int(abs(odds["player1_implied_probability"] - 0.5) * 10))


def audit(history, archive):
    bands = {}
    with ZipFile(archive) as source:
        for name in sorted(source.namelist()):
            if not name.endswith(".json.gz"):
                continue
            markets = json.loads(gzip.decompress(source.read(name))).get("odds", {})
            for eid, market in markets.items():
                band = opening_band(market) if isinstance(market, dict) else None
                if band is not None:
                    # Multiple daily observations with conflicting opening bands are ambiguous.
                    if eid in bands and bands[eid] != band:
                        bands[eid] = None
                    else:
                        bands[eid] = band

    prior = defaultdict(list)
    totals = defaultdict(lambda: [0, 0.0, 0.0])
    count, total = 0, 0.0
    for path in sorted(history):
        for day, group in groupby(load_snapshot(path), key=lambda m: m.scheduled_at.date()):
            rows = list(group)
            for m in rows:
                payload = m.provider_payload or {}
                identity = payload.get("_tbt_event_identity") or {}
                eid = str(payload.get("_tbt_provider_event_id") or identity.get("event_id") or "")
                band = bands.get(eid)
                if band is None or str(identity.get("event_id") or eid) != eid or not m.is_completed:
                    continue
                players = [str(m.player1_id), str(m.player2_id)]
                if {str(identity.get("home")), str(identity.get("away"))} != set(players):
                    continue
                for i, player in enumerate(players):
                    actual = _number((m.stats or {}).get(f"p{i+1}_double_faults"))
                    if actual is None:
                        continue
                    estimate = _projection(player, players[1-i], "double_faults", prior,
                                           total / count if count else 2.5, m.scheduled_at,
                                           surface=str(m.surface or "unknown").lower(), best_of=m.best_of)
                    if estimate:
                        residual = actual - estimate["estimate"]
                        cell = totals[(str(m.tour), str(m.best_of), band)]
                        cell[0] += 1
                        cell[1] += residual
                        cell[2] += abs(residual)
            # Update after the whole day to exclude same-day result leakage.
            eligible = [m for m in rows if m.is_completed and str(m.status).lower() not in EXCLUDED_STATUSES]
            if eligible:
                history_rows, _, _ = _history_index(eligible, eligible[-1].scheduled_at + timedelta(seconds=1))
                for player, samples in history_rows.items():
                    for sample in samples:
                        value = sample["own_double_faults"]
                        if value is not None:
                            count += 1
                            total += value
                        if value is not None or sample["opponent_double_faults"] is not None:
                            prior[player].append(sample)
    return [{"tour": t, "best_of": b, "band": k, "n_players": n,
             "mean_actual_minus_projected": round(r/n, 4), "mae": round(a/n, 4)}
            for (t, b, k), (n, r, a) in sorted(totals.items())]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("history", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(audit(args.history, args.archive)))
