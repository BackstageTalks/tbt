"""Morning Telegram must read the same current published generation as web."""
from datetime import datetime, timezone
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import telegram_offer_publisher as tg

NOW = datetime(2026,11,7,5,30,tzinfo=timezone.utc)
GENERATED = "2026-11-07T05:25:00+00:00"
CONFIRMED_AT = "2026-11-07T05:29:00+00:00"

@pytest.fixture
def sources(monkeypatch):
    # These are already vetted by the existing signed private release reader.
    offer={"schema":1,"confirmed_only":True,"betting_day":"2026-11-07",
           "generated_at":CONFIRMED_AT,
           "source_feed_generated_at":GENERATED}
    web={"ok":True,"schema":1,"ready":True,"stale":False,
         "betting_day":"2026-11-07","generated_at":GENERATED,
         "visible_counts":{"top_daily_picks":3,"value_picks":1,
                           "ace_picks":9}}
    monkeypatch.setattr(tg,"select_groups",lambda *a,**kw:{
        "top":[{}, {}, {}], "value":[{}], "aces":[{} for _ in range(9)]
    })
    from tbt.services import issued_authority
    monkeypatch.setattr(issued_authority, "row_authority_key", lambda row, key: key + ":exact")
    web["offer_authority_keys"] = {k: [v + ":exact"] for k, v in tg.SECTIONS.items()}
    return offer,web

def test_early_send_allowed_for_current_verified_website_generation(sources):
    offer,site=sources
    assert tg.verified_website_morning_parity(offer,site,NOW)=={
        "betting_day":"2026-11-07","eligible":13,
        "website_generation_verified":True,
    }

@pytest.mark.parametrize("change",[
    {"stale":True},
    {"ready":False},
    {"generated_at":"2026-11-07T05:26:00+00:00"},
    {"betting_day":"2026-11-06"},
    {"schema":2},
    {"ok":False},
    {"visible_counts":{"top_daily_picks":3,"value_picks":1,"ace_picks":8}},
    {"visible_counts":{"top_daily_picks":3,"value_picks":1,"ace_picks":"9"}},
    {"visible_counts":{}},
])
def test_no_send_for_stale_partial_or_unverified_website(sources,change):
    offer,site=sources
    with pytest.raises(ValueError):
        tg.verified_website_morning_parity(offer,{**site,**change},NOW)

def test_no_send_if_source_feed_generation_missing_or_changed(sources):
    offer,site=sources
    for source in (None, "", "2026-11-07T05:26:00+00:00"):
        with pytest.raises(ValueError):
            tg.verified_website_morning_parity(
                {**offer, "source_feed_generated_at":source}, site, NOW)


def test_no_send_if_private_snapshot_is_wrong_day(sources):
    offer,site=sources
    with pytest.raises(ValueError):
        tg.verified_website_morning_parity({**offer,"betting_day":"2026-11-06"},site,NOW)


def test_same_generation_and_counts_do_not_authorize_different_picks(sources):
    offer, site = sources
    site["offer_authority_keys"]["top"] = ["another-contract"] * 3
    with pytest.raises(ValueError, match="exact issued"):
        tg.verified_website_morning_parity(offer, site, NOW)


def test_same_generation_web_five_top_cannot_send_only_three(sources):
    """A subset is not a complete morning offer, even with a matching SHA/day."""
    offer, site = sources
    site["offer_authority_keys"]["top"] += ["missing-top-4", "missing-top-5"]
    site["visible_counts"]["top_daily_picks"] = 5
    with pytest.raises(ValueError, match="additional issued morning picks"):
        tg.verified_website_morning_parity(offer, site, NOW)


def test_exact_web_value_contracts_also_must_match(sources):
    offer, site = sources
    site["offer_authority_keys"]["value"].append("late-value")
    with pytest.raises(ValueError, match="additional issued morning picks"):
        tg.verified_website_morning_parity(offer, site, NOW)


def test_aces_parity_still_accepts_other_website_ace_markets(sources):
    offer, site = sources
    site["offer_authority_keys"]["aces"].extend(["most-aces-contract", "double-faults-contract"])
    assert tg.verified_website_morning_parity(offer, site, NOW)["website_generation_verified"]


@pytest.mark.parametrize("section", ["top", "value"])
def test_symmetric_parity_rejects_web_picks_in_entire_missing_section(
        sources, monkeypatch, section):
    offer, site = sources
    # select_groups omits empty categories rather than returning an empty list.
    selected = {"aces": [{} for _ in range(9)]}
    other = "value" if section == "top" else "top"
    selected[other] = [{}]
    monkeypatch.setattr(tg, "select_groups", lambda *a, **kw: selected)
    with pytest.raises(ValueError, match="additional issued morning picks"):
        tg.verified_website_morning_parity(offer, site, NOW)


@pytest.mark.parametrize("section", ["top", "value"])
def test_empty_symmetric_category_needs_explicit_empty_exact_readback(
        sources, monkeypatch, section):
    offer, site = sources
    other = "value" if section == "top" else "top"
    monkeypatch.setattr(tg, "select_groups", lambda *a, **kw: {other: [{}]})
    site["offer_authority_keys"][section] = []
    site["visible_counts"][tg.SECTIONS[section]] = 0
    # The narrower Telegram ACE contract may be empty despite website ACE rows.
    assert tg.verified_website_morning_parity(offer, site, NOW)["eligible"] == 1
    del site["offer_authority_keys"][section]
    with pytest.raises(ValueError, match="Invalid website issued contracts"):
        tg.verified_website_morning_parity(offer, site, NOW)
