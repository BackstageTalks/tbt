"""Membership templates must stay translatable in the de/pl/hu catalogs."""
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = re.compile(r"\{[^{}]*\}")


@pytest.mark.parametrize("language", ["de", "pl", "hu"])
def test_catalog_keeps_placeholders(language):
    catalog = json.loads((ROOT / f"web/locales/{language}.json").read_text(encoding="utf-8"))
    changed = {key: value for key, value in catalog.items()
               if isinstance(value, str) and "{plan}" in key
               and sorted(PLACEHOLDER.findall(key)) != sorted(PLACEHOLDER.findall(value))}
    assert changed == {}


@pytest.mark.skipif(not shutil.which("node"), reason="node is required")
@pytest.mark.parametrize("language,expected", [
    ("de", "Erfordert PRO"), ("pl", "Wymagane PRO"), ("hu", "Szükséges szint: PRO"),
    ("en", "Requires PRO"), ("sk", "Vyžaduje PRO"),
])
def test_template_is_translated_before_plan_is_inserted(language, expected):
    app = (ROOT / "web/app.js").read_text(encoding="utf-8")
    source = app[app.index("  function uiCopy("):app.index("  function applyEditableUiCopy(")]
    path = ROOT / f"web/locales/{language}.json"
    catalog = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    copy = json.loads((ROOT / "web/config/site-content.json").read_text(encoding="utf-8"))["ui_copy"]
    script = (f"const locale={json.dumps(language)},catalog={json.dumps(catalog)},"
              f"state={{siteContent:{{ui_copy:{json.dumps(copy)}}}}};"
              "const publicText=v=>catalog[v]??v;" + source
              + "process.stdout.write(uiCopyTemplate('upgrade.requires','',{plan:'PRO'}));")
    result = subprocess.run([shutil.which("node"), "-"], input=script, text=True,
                            encoding="utf-8", capture_output=True, check=True)
    assert result.stdout == expected
