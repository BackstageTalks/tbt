"""Explain the opening shared balance. Never grant or reserve API calls."""
from datetime import datetime, timezone
import json
import os

from tbt.providers.quota_clock import daytime_collection_ceiling, history_window
from tbt.providers.shared_budget import GLOBAL_CEILING


def opening_balance(remaining: int, now: datetime) -> dict:
    if type(remaining) is not int or not 0 <= remaining <= GLOBAL_CEILING:
        raise ValueError("Invalid shared balance")
    phase = history_window(now)
    result = {"phase": phase, "global_remaining": remaining}
    if phase == "day":
        protected = GLOBAL_CEILING - daytime_collection_ceiling(now)
        result["protected"] = protected
        result["daytime_headroom"] = max(0, remaining - protected)
        result["constraint"] = (
            "global_ceiling" if remaining == 0 else
            "prediction_reserve" if remaining <= protected else
            "subject_to_other_limits"
        )
    return result


if __name__ == "__main__":
    print(json.dumps(opening_balance(int(os.environ["CDB_FILL_OPENING_REMAINING"]),
                                     datetime.now(timezone.utc))))
