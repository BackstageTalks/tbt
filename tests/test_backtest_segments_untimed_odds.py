import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

SCRIPT = Path(__file__).parents[1] / "scripts/backtest_segments_readonly.py"


def test_prices_without_quote_time_are_not_opening_odds(tmp_path):
    def row(year, kind):
        market = {"price_kind": kind, "opening": {"player1_odds": 1.4, "player2_odds": 3.0}}
        return {"match_id": f"{year}{kind}", "scheduled_at": f"{year}-03-01T12:00:00Z", "player1_id": "1",
                "player2_id": "2", "winner_id": "1", "tournament_level": "ATP 250", "stats_json": "{}",
                "provider_context_json": json.dumps({"_tbt_market_history": market}),
                "player1_rank": 10, "player2_rank": 20}
    for year in range(2022, 2027):
        rows = [row(year, "historical_open_close"), row(year, "historical_two_way_unspecified_timestamp")]
        pd.DataFrame(rows * 40).to_parquet(tmp_path / f"history-{year}.parquet")
    out = subprocess.run([sys.executable, str(SCRIPT), str(tmp_path)], capture_output=True, text=True, check=True)
    line = next(x for x in out.stdout.splitlines() if x.startswith("TOP ATP"))
    assert "n=   200" in line, out.stdout
