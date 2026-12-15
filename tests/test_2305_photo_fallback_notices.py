"""#2305: player photo fallback chain and short notices without trailing period."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "web/app.js").read_text(encoding="utf-8")
OFFER = (ROOT / "web/locales/offer-ux.js").read_text(encoding="utf-8")


def test_doubles_members_use_local_fallback_not_bare_initials():
    body = APP.split("function sideAvatarHtml", 1)[1].split("function applyPlayerAvatarHost", 1)[0]
    assert "doubles-member-initials" not in body
    assert "'doubles-member-avatar'" in body


def test_legacy_player_image_endpoint_is_not_a_photo_source():
    safe = APP.split("const safePhotoUrl", 1)[1].split("\n", 1)[0]
    assert "player-image" not in safe


def test_offer_short_notices_have_no_trailing_period():
    bad = re.findall(r":'([^'\n]+)\.'", OFFER)
    assert not bad, bad


def test_offer_fallback_notices_have_no_trailing_period():
    for line in APP.splitlines():
        if "offerUx('no" in line or "offerUx('unavailable'" in line:
            assert ".'" not in line.split("offerUx(", 1)[1], line


def test_provider_placeholder_detected_on_load():
    body = APP.split("function handleAssetImageLoad", 1)[1][:600]
    assert "isPlaceholderPortrait(img)" in body and "using-fallback" in body
