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
    assert "/assets/blinq_page_background.webp" in css
    assert "/assets/blinq_background.webp" not in css
    assert "playerFallbackUrl" in js
    assert "accountAvatarUrl" in js
    assert "tooltipAccountRemaining" in js


def test_legacy_loader_and_background_paths_redirect_to_existing_webp():
    web = ROOT / "web"
    config = json.loads((web / "staticwebapp.config.json").read_text(encoding="utf-8"))
    redirects = {row["route"]: row for row in config["routes"] if "redirect" in row}
    expected = {
        "/assets/blinq-loader.webp": "/assets/BlinQ-web-loading-iQ.webp",
        "/assets/blinq-loader.gif": "/assets/BlinQ-web-loading-iQ.webp",
        "/assets/blinq_background.webp": "/assets/blinq_page_background.webp",
    }
    for old, new in expected.items():
        assert redirects[old]["redirect"] == new
        assert redirects[old]["statusCode"] == 302
        assert redirects[old]["headers"]["Cache-Control"] == "no-store"
        image = (web / new.lstrip("/")).read_bytes()
        assert image[:4] == b"RIFF" and image[8:12] == b"WEBP"
    for path in web.rglob("*.css"):
        css = path.read_text(encoding="utf-8")
        assert not any(old in css for old in expected), path
    for path in web.rglob("*.html"):
        html = path.read_text(encoding="utf-8")
        assert not any(old in html for old in expected), path
    assert (web / "assets/blinq-loader-static.webp").is_file()
