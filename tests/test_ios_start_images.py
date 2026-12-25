"""iPhone shows a startup image only for its exact screen, so every link needs a picture of the right size."""
import re
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from build_ios_start_images import SCREENS, links  # noqa: E402

INDEX = (ROOT / "web/index.html").read_text(encoding="utf-8")


def png(path):
    """Width, height and colour type (2 = RGB, 3 = palette) from the PNG header."""
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n" and b"tRNS" not in data, path
    return struct.unpack(">II", data[16:24]) + (data[25],)


def test_every_screen_has_its_picture():
    assert links() in INDEX and INDEX.count("apple-touch-startup-image") == len(SCREENS)
    for width, height, ratio, _ in SCREENS:
        image = png(ROOT / f"web/assets/start/{width}x{height}-{ratio}.png")
        assert image == (width * ratio, height * ratio, 3)
    assert len(list((ROOT / "web/assets/start").iterdir())) == len(SCREENS)


def test_home_screen_icon_is_opaque():
    path = re.search(r'rel="apple-touch-icon" href="(/[^?"]+)', INDEX).group(1)
    assert png(ROOT / "web" / path.lstrip("/")) == (180, 180, 2)
