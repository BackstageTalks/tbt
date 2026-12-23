"""Owner 2026-12-22: SETS and GAMES are published only with a Slovak price."""
import os
import subprocess
from pathlib import Path

import pytest
import yaml

from tbt.services import offer_flags, sg_selection


@pytest.mark.parametrize("market", ["sets", "games"])
def test_admin_switch_never_opens_other_prices(monkeypatch, market):
    key = f"TBT_{market.upper()}_SUSPENDED"
    suspended = getattr(sg_selection, market + "_suspended")
    env = offer_flags.as_env({key: {"value": False}})
    assert env == {key: "sk"}
    monkeypatch.setenv(key, env[key])
    # Paused by default; only a Slovak-priced pick is released later.
    assert suspended() and sg_selection.slovak_only(market)

    env = offer_flags.as_env({key: {"value": True}})
    monkeypatch.setenv(key, env[key])
    assert env == {key: "true"} and suspended() and not sg_selection.slovak_only(market)


def test_other_switches_keep_plain_values():
    assert offer_flags.as_env({"TBT_VALUE_SERVE_RETURN": {"value": False}}) == {"TBT_VALUE_SERVE_RETURN": "false"}


@pytest.mark.parametrize("key", ["TBT_GAMES_SUSPENDED", "TBT_SETS_SUSPENDED"])
def test_repository_variable_cannot_open_other_prices(key):
    path = Path(__file__).parents[1] / ".github/workflows/data.yml"
    text = path.read_text(encoding="utf-8")
    values = [scope["env"][key] for job in yaml.safe_load(text)["jobs"].values()
              for scope in (job, *job.get("steps", [])) if key in (scope.get("env") or {})]
    assert values == ["sk"] and f"vars.{key}" not in text


@pytest.mark.parametrize("sent, used", [("false", "sk"), ("", "sk"), ("sk", "sk"), ("true", "true")])
def test_old_api_or_cache_cannot_open_other_prices(sent, used):
    text = (Path(__file__).parents[1] / ".github/workflows/data.yml").read_text(encoding="utf-8")
    start = text.index("for k in TBT_GAMES_SUSPENDED TBT_SETS_SUSPENDED")
    end = text.index('python scripts/pipeline.py "${args[@]}"', start)
    # After both flag sources, right before the pipeline.
    assert start > text.index('done < "$flags_file"') and start > text.index("Admin offer flag: $k=$v")
    script = "set -euo pipefail\n" + text[start:end] + 'echo "$TBT_GAMES_SUSPENDED $TBT_SETS_SUSPENDED"'
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True,
                            env={**os.environ, "TBT_GAMES_SUSPENDED": sent, "TBT_SETS_SUSPENDED": sent})
    assert result.stdout.split() == [used, used]
