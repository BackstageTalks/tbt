import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / 'web' / 'app.js').read_text(encoding='utf-8')
AUTH = (ROOT / 'web' / 'auth.js').read_text(encoding='utf-8')
INDEX = (ROOT / 'web' / 'index.html').read_text(encoding='utf-8')
CSS735 = (ROOT / 'web' / 'blinq-app.css').read_text(encoding='utf-8')
CSS736 = (ROOT / 'web' / 'blinq-app.css').read_text(encoding='utf-8')
CSS = CSS735 + '\n' + CSS736
UI = json.loads((ROOT / 'web' / 'ui-config.json').read_text(encoding='utf-8'))
SITE = json.loads((ROOT / 'web' / 'config' / 'site-content.json').read_text(encoding='utf-8'))


def test_runtime_css_is_consolidated_on_current_asset_revision():
    assert UI['revision'] == '7.3.6'
    assert UI['asset_revision'] == 7360
    patch = re.search(r'<meta name="blinq-web-patch" content="736-r(\d+)"', INDEX)
    assert patch
    assert f'/blinq-app.css?v=7360&p={patch.group(1)}' in INDEX
    assert 'final-polish-' not in INDEX


def test_login_loader_and_footer_use_current_approved_assets():
    assert "/assets/blinq_background.webp" not in CSS736  # Canonical background replaces the legacy one.
    assert 'url("/assets/blinq_page_background.webp")' in CSS736
    assert '--blinq-login-loader-backdrop' in CSS736
    assert 'background-image:var(--blinq-login-loader-backdrop)!important' in CSS736
    assert '<picture class="blinq-loader-media">' in INDEX
    assert 'media="(display-mode: standalone) and (prefers-reduced-motion: reduce)" srcset="/assets/blinq-loader-static.webp' in INDEX
    assert 'srcset="/assets/BlinQ-web-loading-iQ.webp' in INDEX
    assert '<img src="/assets/BlinQ-web-loading-iQ.webp' in INDEX
    assert '/assets/blinq-loader.gif' not in INDEX
    for name in ('BlinQ-web-loading-iQ.webp', 'blinq-loader-static.webp', 'blinq_page_background.webp'):
        assert (ROOT / 'web' / 'assets' / name).is_file()
    assert '/assets/blinq_loading_scene_v736.webp' not in CSS736
    assert CSS735.count("/assets/blinq_logo.svg") >= 2
    assert 'bootEyebrow' in INDEX and 'bootStatus' in INDEX
    assert 'auth-copy h2' in CSS and 'font-size:17px' in CSS


def test_footer_is_minimal_and_uses_live_worker_freshness_status():
    assert 'site-footer site-footer-minimal' in INDEX
    assert 'id="footerSystemStatus"' in INDEX
    assert 'id="footerHealthLabel">BlinQ —' in INDEX
    assert 'id="footerFeedUpdate">Aktualizácia —' in INDEX
    assert 'renderSystemFooterStatus' in APP
    assert 'renderFooterConfig' not in APP


def test_helper_copy_is_json_backed():
    assert 'ui_copy' in SITE
    assert 'loading' in SITE['ui_copy'] and 'auth' in SITE['ui_copy'] and 'footer' not in SITE['ui_copy']


def test_admin_exposes_system_and_info_audiences_without_retired_support():
    assert "['system','Systém','Diagnostika']" in APP
    assert "membershipHierarchy.filter" in APP
    assert "['support'" not in APP.lower()
    assert 'SUPPORT STORAGE' not in APP


def test_live_radar_not_mislabelled_offline_when_only_history_storage_is_down():
    assert 'História upozornení je dočasne nedostupná. LIVE radar ďalej funguje.' in json.dumps(UI, ensure_ascii=False)
    assert "if(channel==='live')" in APP
    assert 'insight-storage-note' in CSS


def test_storage_errors_are_user_friendly():
    assert 'ADMIN_STORAGE_UNAVAILABLE' in AUTH

def test_admin_storage_reuses_unified_or_media_connection(monkeypatch):
    from tbt.services import admin_storage
    for key in ('BLINQ_ADMIN_STORAGE_CONNECTION_STRING','BLINQ_STORAGE_CONNECTION_STRING','BLINQ_MEDIA_STORAGE_CONNECTION_STRING','AzureWebJobsStorage'):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv('BLINQ_MEDIA_STORAGE_CONNECTION_STRING','UseDevelopmentStorage=true')
    value, source = admin_storage._connection_string_source()
    assert value == 'UseDevelopmentStorage=true'
    assert source == 'BLINQ_MEDIA_STORAGE_CONNECTION_STRING'
    monkeypatch.setenv('BLINQ_STORAGE_CONNECTION_STRING','DefaultEndpointsProtocol=https;AccountName=x;AccountKey=y')
    value, source = admin_storage._connection_string_source()
    assert source == 'BLINQ_STORAGE_CONNECTION_STRING'


def test_storage_diagnostics_explain_private_service_dependency():
    from tbt.services import admin_storage
    import inspect
    source = inspect.getsource(admin_storage.admin_storage_diagnostics)
    assert 'recommended_setting' in source
    assert 'premium_info' in source and 'live_alert_history' in source and 'admin_config' in source
    assert 'INFO STORAGE' in APP and 'LIVE DATA' in APP
    assert 'BLINQ_STORAGE_CONNECTION_STRING' in APP


def test_frontend_release_probe_and_no_cache_entry_document():
    release=json.loads((ROOT/'web'/'release.json').read_text(encoding='utf-8'))
    static=json.loads((ROOT/'web'/'staticwebapp.config.json').read_text(encoding='utf-8'))
    assert release['frontend_marker']=='blinq-web-736'
    assert 'data-web-release="7.3.6"' in INDEX
    for route in ('/','/index.html','/release.json'):
        rule=next(row for row in static['routes'] if row.get('route')==route)
        assert 'no-store' in rule['headers']['Cache-Control']


def test_stale_data_workflow_cannot_roll_back_frontend():
    data=(ROOT/'.github'/'workflows'/'data.yml').read_text(encoding='utf-8')
    player=(ROOT/'.github'/'workflows'/'player-enrichment.yml').read_text(encoding='utf-8')
    ci=(ROOT/'.github'/'workflows'/'ci.yml').read_text(encoding='utf-8')
    assert 'BLINQ_SKIP_STALE_DEPLOY=true' in data
    assert 'git rev-parse origin/main' in data
    assert 'ref: main' in player
    assert 'Verify deployed frontend release' in ci
    assert 'blinq-web-736' in ci
