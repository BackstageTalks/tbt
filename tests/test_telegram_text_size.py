from pathlib import Path

WEB = Path(__file__).resolve().parents[1] / "web"
APP = (WEB / "app.js").read_text(encoding="utf-8")
CSS = (WEB / "telegram-admin.css").read_text(encoding="utf-8")


def test_each_panel_text_has_its_own_size():
    for field in ("eyebrow", "title", "description"):
        assert f"sizeSelect('{field}_size'" in APP
        assert f"var(--tg-{field}-size," in CSS
    assert "TELEGRAM_TEXT_SIZES=[12,13,14,16,18,20,22,24,26,28,32]" in APP


def test_only_listed_sizes_reach_the_page():
    assert "return TELEGRAM_TEXT_SIZES.includes(size)?size:0" in APP
    assert "else delete cfg[t.dataset.tgField]" in APP
