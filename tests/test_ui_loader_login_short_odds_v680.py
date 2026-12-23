from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]
RELEASE = json.loads((ROOT/'web'/'release.json').read_text(encoding='utf-8'))
PATCH = str(RELEASE['patch'])
PATCH_NUM = PATCH.rsplit('r',1)[-1]
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "blinq-app.css").read_text(encoding="utf-8")
ASSETS = ROOT / "web" / "assets"


def test_startup_is_one_inline_logo_without_old_loader():
    splash = INDEX.split('id="bootSplash"', 1)[1].split('id="appShell"', 1)[0]
    assert splash.count('<svg class="boot-logo"') == 1
    for part in ('boot-racket', 'boot-wave', 'boot-ball-x', 'boot-ball-y', 'boot-ball-spin'):
        assert f'class="{part}"' in splash
    assert '<img' not in splash and '<picture' not in splash
    assert 'boot-tennis-track' not in INDEX
    assert '\n  .boot-logo .boot-ball-x{animation:blinqBallX' in CSS.split('@media (prefers-reduced-motion:no-preference){', 1)[1]
    for old in ('BlinQ-app-loading-iQ.webp', 'BlinQ-web-loading-iQ.webp', 'blinq-loader-static.webp'):
        assert old not in INDEX + CSS and not (ASSETS / old).exists()


def test_auth_login_hides_signup_only_telegram_field():
    assert 'id="nameLabel" hidden' in INDEX
    assert ".auth-card label[hidden]{display:none!important}" in CSS
    assert "background:linear-gradient(100deg,#35e69c,#47efbd)!important" in CSS


def test_short_odds_public_labels_replace_prime_in_results_and_cards():
    assert "prime:'LOCKS'" in APP
    assert "key==='prime'?'LOCKS Prediction'" in APP
    assert "publicText('LOCKS rule')" in APP
    assert "No LOCKS predictions available yet" in APP
    assert "Načítavam Prime predikcie" not in APP
    assert "Pravidlo Prime" not in APP
    assert "Prime predikcia" not in APP


def test_frontend_cache_bust_for_final_ui_pass():
    cfg = json.loads((ROOT / 'web' / 'ui-config.json').read_text(encoding='utf-8'))
    cache = str(cfg['asset_revision'])
    for asset in ('blinq-app.css','app.js'):
        assert f'/{asset}?v={cache}' in INDEX
