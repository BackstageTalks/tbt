import json
from pathlib import Path

from tbt.services.admin_storage import validate_ui_config

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
UI = json.loads((WEB / "ui-config.json").read_text(encoding="utf-8"))
APP = (WEB / "app.js").read_text(encoding="utf-8")
INDEX = (WEB / "index.html").read_text(encoding="utf-8")
CSS = (WEB / "blinq-app.css").read_text(encoding="utf-8")


def test_r32_identity_background_and_loader_contract():
    release = json.loads((WEB / "release.json").read_text(encoding="utf-8"))
    theme = json.loads((WEB / "config" / "site-theme.json").read_text(encoding="utf-8"))
    banners = json.loads((WEB / "config" / "banners.json").read_text(encoding="utf-8"))
    assert release["patch"] == UI["ui_patch"] == "736-r61"
    assert 'content="736-r61"' in INDEX
    assert (WEB / "assets" / "blinq_page_background.webp").is_file()
    assert theme["background"]["image"] == "/assets/blinq_page_background.webp"
    assert banners["main_banner"]["slides"][0]["site_background_url"] == "/assets/blinq_page_background.webp"
    assert "/assets/BlinQ-web-loading-iQ.webp?v=7360&p=61" in INDEX
    assert "/assets/blinq-loader-static.webp?v=7360&p=61" in INDEX
    assert "/assets/blinq-loader.gif" not in INDEX
    assert (WEB / "assets" / "BlinQ-web-loading-iQ.webp").is_file()
    # The boot loader and page/auth now use the same canonical background.
    assert 'boot-splash.boot-splash-tennis' in CSS
    assert 'url("/assets/blinq_page_background.webp")' in CSS
    assert '/assets/blinq_background.webp' not in CSS


def test_r32_top_short_odds_boundary_and_value_priority_survive_ranked_top():
    market = (ROOT / "api" / "tbt" / "services" / "market_selection.py").read_text(encoding="utf-8")
    top = UI["market_rules"]["top_daily"]
    assert "PRIME_MAX_ODDS_EXCLUSIVE = 1.50" in market
    assert "TOP_FALLBACK_MIN_ODDS = 1.50" in market
    assert "TOP_DYNAMIC_FALLBACK_MIN_PROBABILITY = 0.60" in market
    assert "TOP_MIN_DATA_DEPTH = 0.30" in market
    assert top["min_odds"] == 1.5
    assert top["fallback_min_odds"] == 1.5
    assert top["dynamic_fallback_tiers"] == []
    assert top["limit"] == 5 and top["target_count"] == 3
    assert UI["market_rules"]["match_winner_assignment"]["exclusive"] is True
    assert UI["market_rules"]["match_winner_assignment"]["priority"][:2] == ["value", "top_daily"]


def test_r32_results_are_public_categories_only_and_admin_window_is_configurable():
    engine = (ROOT / "api" / "tbt" / "services" / "engine.py").read_text(encoding="utf-8")
    entitlements = (ROOT / "api" / "tbt" / "services" / "entitlements.py").read_text(encoding="utf-8")
    assert 'PUBLIC_RESULT_SECTIONS = {"top200", "top_daily", "prime", "value", "doubles", "ace", "ace_winner", "double_faults", "sets", "games"}' in engine
    assert 'str(p.get("section") or "").strip().lower() in PUBLIC_RESULT_SECTIONS' in engine
    assert '"model"' not in engine.split("PUBLIC_RESULT_SECTIONS =", 1)[1].split("\n", 1)[0]
    for value in ('"24h": 24', '"48h": 48', '"3d": 72', '"7d": 168', '"14d": 336', '"30d": 720', '"all": None'):
        assert value in entitlements
    assert "data-admin-display-history" in APP
    assert "['24h','24H'],['48h','48H']" in APP
    assert "function resultsLockedCard()" in APP
    assert "firstResultsUnlockPlan()" in APP
    assert "restrictedResultsRoute" in APP


def test_r32_detail_info_live_and_visual_cleanup_contract():
    validate_ui_config(UI)
    assert "toggle('detail'" in APP and "data-admin-display-access" in APP
    assert "data-admin-detail-section" in APP
    assert "match-detail-lock-icon" in CSS
    assert "Ranking trend" not in APP and "Trend rebríčka" not in APP
    assert "Prečo BlinQ" not in APP and "Why BlinQ" not in APP
    assert "dailyHubBoardNotice" not in INDEX
    assert "tg-panel-mark" not in APP
    assert "dialog-meta{display:none!important}" in CSS
    assert "Preserve the established detail-card visual; improve only lower-panel readability." in CSS
    assert "info_min_level" in APP and "live_min_level" in APP
    assert "save-info-access" in APP and "save-live-access" in APP
    assert "is-access-locked" in APP
    assert 'id="footerFeedUpdate">Aktualizácia —' in INDEX
    assert "@keyframes blinqStatusBreath" in CSS


def test_r32_custom_email_is_gmail_safe_and_action_page_csp_safe():
    email = (ROOT / "api" / "tbt" / "services" / "auth_email.py").read_text(encoding="utf-8")
    function_app = (ROOT / "api" / "function_app.py").read_text(encoding="utf-8")
    auth_js = (WEB / "auth.js").read_text(encoding="utf-8")
    action_html = (WEB / "auth" / "action" / "index.html").read_text(encoding="utf-8")
    swa = json.loads((WEB / "staticwebapp.config.json").read_text(encoding="utf-8"))
    # Gmail often blocks CID images on first delivery and displays inline PNGs
    # as separate attachments. BlinQ's identity must remain legible without
    # loading any external or embedded images.
    assert 'Blin<span style="color:#43e6a0">Q</span>' in email
    assert 'src="cid:blinq-logo"' not in email
    assert 'filename="blinq.png"' not in email
    assert '@app.route(route="v1/auth/email", methods=["POST"])' in function_app
    assert "send_blinq_action_email" in function_app
    assert "/api/v1/auth/email" in auth_js
    assert "sendOobCode" not in auth_js
    assert '<img class="logo" src="/assets/blinq_logo.svg" alt="BlinQ">' in action_html
    assert '<script src="/auth/action/action.js?v=7360&p=61"></script>' in action_html
    assert '<script>' not in action_html
    assert any(route.get("route") == "/auth/action" and route.get("rewrite") == "/auth/action/index.html" for route in swa["routes"])
