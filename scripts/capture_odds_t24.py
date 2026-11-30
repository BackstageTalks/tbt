"""Hourly: freeze tomorrow's Match Winner board (1 RapidAPI call)."""
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from tbt.providers.rapidapi import RapidTennisClient  # noqa: E402
from tbt.services.odds_t24 import capture  # noqa: E402

client = RapidTennisClient()
client.request_limit = 1
print(json.dumps(capture(client, datetime.now(timezone.utc))))
