from pathlib import Path

CSS = (Path(__file__).resolve().parents[1] / "web/blinq-app.css").read_text(encoding="utf-8")


def test_long_account_email_wraps():
    rule = next(line for line in CSS.splitlines()
                if line.startswith("body#blinqPremium .account-profile-head h2,"))
    assert "overflow-wrap:anywhere" in rule


def test_wide_admin_table_scrolls_inside_its_panel():
    assert ".admin-table-wrap {max-width:100%;overflow-x:auto}" in CSS
