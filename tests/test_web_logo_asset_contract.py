"""BlinQ logo contract: one compact vector, drawn like the startup logo."""
from __future__ import annotations

from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]


def test_logo_is_compact_and_preserves_public_svg_semantics():
    raw = (ROOT / "web/assets/blinq_logo.svg").read_bytes()
    assert len(raw) < 20_000, "Logo regression: it must stay a vector without embedded images"
    content = raw.decode("utf-8")
    root = ET.fromstring(content)
    assert root.get("viewBox") == "0 0 900 450"
    assert root.get("role") == "img"
    assert root.get("aria-label") == "BlinQ"
    assert "<image" not in content and "data:" not in content and "<style" not in content


def test_header_and_startup_share_the_same_drawing():
    logo = (ROOT / "web/assets/blinq_logo.svg").read_text(encoding="utf-8")
    index = (ROOT / "web/index.html").read_text(encoding="utf-8")
    startup = index.split('<svg class="boot-logo"', 1)[1].split("</svg>", 1)[0]
    # Letters, strings and frame are the long paths; a change in one must reach the other.
    paths = [d for d in re.findall(r' d="([^"]+)"', logo) if len(d) > 200]
    assert len(paths) == 3
    assert all(f'd="{d}"' in startup for d in paths)


def test_header_logo_differs_only_in_the_strings():
    full = (ROOT / "web/assets/blinq_logo.svg").read_text(encoding="utf-8")
    small = (ROOT / "web/assets/blinq_logo_small.svg").read_text(encoding="utf-8")
    strings = r'<path stroke="#f3faf7"[^>]*/>'
    assert re.sub(strings, "", small) == re.sub(strings, "", full)
    vertical = lambda text: len(re.findall(r"-120V120", re.search(strings, text).group(0)))
    assert (vertical(full.replace("-120 V", "-120V").replace(" -120V120", "-120V120")), vertical(small)) == (18, 12)
    assert 'class="brand-source-logo" src="/assets/blinq_logo_small.svg' in (ROOT / "web/index.html").read_text(encoding="utf-8")
