from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
# telegram-admin.css is loaded only in Admin, so the sizes must be in a sheet every member loads.
CSS = (WEB / "blinq-unified-skin.css").read_text(encoding="utf-8")


def test_each_panel_text_has_its_own_size():
    for field in ("eyebrow", "title", "description"):
        assert f"sizeSelect('{field}_size'" in APP
        assert f"has-tg-{field}-size" in CSS and f"var(--tg-{field}-size)" in CSS
    assert "TELEGRAM_TEXT_SIZES=[12,13,14,16,18,20,22,24,26,28,32]" in APP


def test_only_listed_sizes_reach_the_page():
    assert "return TELEGRAM_TEXT_SIZES.includes(size)?size:0" in APP
    assert "else delete cfg[t.dataset.tgField]" in APP
