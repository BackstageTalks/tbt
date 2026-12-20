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
LOADER = (ASSETS / "BlinQ-app-loading-iQ.webp").read_bytes()
STATIC = (ASSETS / "blinq-loader-static.webp").read_bytes()


def test_loader_is_dark_animated_webp_with_fallbacks_and_no_progress_track():
    assert '/assets/BlinQ-web-loading-iQ.webp' in INDEX
    assert '/assets/blinq-loader-static.webp' in INDEX
    assert '/assets/blinq-loader.gif' not in INDEX
    assert 'prefers-reduced-motion: reduce' in INDEX
    assert 'boot-tennis-track' not in INDEX
    assert LOADER[:4] == b'RIFF' and LOADER[8:12] == b'WEBP'
    assert b'ANIM' in LOADER[:4096]
    assert STATIC[:4] == b'RIFF' and STATIC[8:12] == b'WEBP'
    assert b'ANIM' not in STATIC[:4096]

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
    for asset in ('BlinQ-app-loading-iQ.webp', 'BlinQ-web-loading-iQ.webp', 'blinq-loader-static.webp'):
        assert f'/assets/{asset}?v={cache}&p={PATCH_NUM}&loader=12' in INDEX


def test_loader_current_is_compact_centered_and_without_duplicate_logo():
    assert 'width:min(352px,calc(100vw - 40px))!important' in CSS
    assert 'aspect-ratio:704/410!important' in CSS
    assert 'background:#031314!important' in CSS
    assert 'class="blinq-loader-media"' in INDEX
    assert 'src="/assets/BlinQ-web-loading-iQ.webp' in INDEX
    assert 'srcset="/assets/BlinQ-web-loading-iQ.webp' in INDEX
    assert 'srcset="/assets/blinq-loader-static.webp' in INDEX
    assert 'filter:none!important' in CSS
    assert LOADER[:4] == b'RIFF' and b'ANIM' in LOADER[:4096]


def test_loader_prefers_reduced_motion_before_either_animation():
    picture = INDEX.split('<picture class="blinq-loader-media">', 1)[1].split('</picture>', 1)[0]
    reduced = picture.index('media="(prefers-reduced-motion: reduce)" srcset="/assets/blinq-loader-static.webp?')
    installed = picture.index('media="(display-mode: standalone)" srcset="/assets/BlinQ-app-loading-iQ.webp?')
    browser = picture.index('<source srcset="/assets/BlinQ-web-loading-iQ.webp?')
    assert reduced < installed < browser
    assert 'width="704" height="410"' in picture


def test_loader_motion_finishes_within_two_seconds_then_holds():
    # Read the WebP container without adding a decoder to the CI environment.
    data = LOADER
    assert len(data) < 350_000
    assert data[12:16] == b'VP8X'
    assert int.from_bytes(data[24:27], 'little') + 1 == 704
    assert int.from_bytes(data[27:30], 'little') + 1 == 410
    pos = 12
    durations = []
    while pos < len(data):
        size = int.from_bytes(data[pos+4:pos+8], 'little')
        if data[pos:pos+4] == b'ANMF':
            durations.append(int.from_bytes(data[pos+20:pos+23], 'little'))
        pos += 8 + size + size % 2
    assert pos == len(data)
    assert 0 < sum(durations[:-1]) <= 2000
    assert sum(durations) == 7000


def test_glass_loader_and_caption():
    web = (ASSETS / 'BlinQ-web-loading-iQ.webp').read_bytes()
    for data in (web, LOADER):
        assert data[:4] == b'RIFF' and data[8:12] == b'WEBP'
        assert data[12:16] == b'VP8X' and data[20] & 0x10  # transparency
        assert b'ANIM' in data[:4096]
    assert 'Načítavam <strong>BlinQ</strong> Intelligence<span class="boot-dots" aria-hidden="true">...</span>' in INDEX
    assert '@media (prefers-reduced-motion: no-preference)' in CSS
