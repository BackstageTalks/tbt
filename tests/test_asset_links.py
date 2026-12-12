import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_static_asset_contract_is_configured():
    cfg = json.loads((ROOT / "web" / "ui-config.json").read_text(encoding="utf-8"))
    assets = cfg["assets"]
    assert assets["favicon"] == "/assets/blinq_favi.png"
    assert assets["background"] == "/assets/blinq_page_background.webp"
    assert assets["player_fallback"] == {
        "atp": "/assets/missing_foto_m.webp",
        "wta": "/assets/missing_foto_w.webp",
    }
    js = (ROOT / "web/app.js").read_text(encoding="utf-8")
    for plan, metal in {'rookie': 'bronze', 'pro': 'silver', 'elite': 'gold', 'legend': 'platinum', 'goat': 'diamond'}.items():
        assert f"{plan}:'{metal.title()}'" in js
        assert (ROOT / f"web/assets/{metal}.webp").is_file()



def test_web_links_favicon_background_and_fallback_logic():
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    css = (ROOT / "web" / "blinq-app.css").read_text(encoding="utf-8")
    js = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert '/assets/blinq_favi.png' in html
    assert "/assets/blinq_background.webp" in css
    assert "playerFallbackUrl" in js
    assert "accountAvatarUrl" in js
    assert "tooltipAccountRemaining" in js
