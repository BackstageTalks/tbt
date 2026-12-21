"""Offline contract tests for the BlinQ Telegram publisher."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
import importlib.util
import json
import hashlib
import os
import sys
import types

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/telegram_offer_publisher.py"
spec = importlib.util.spec_from_file_location("blinq_telegram_offer", SCRIPT)
tg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tg)

NOW = datetime(2026, 10, 31, 7, 0, tzinfo=timezone.utc)  # 08:00 Bratislava


def row(identifier, player="A", category="top"):
    start = (NOW + timedelta(hours=4)).isoformat()
    data = dict(event_id=str(identifier), scheduled_at=start, tour="ATP",
                player1={"id": "p1", "name": player},
                player2={"id": "p2", "name": "B"},
                winner_id="p1", betting={"selection_id": "p1", "odds": 1.8,
                                           "blinq_probability": 0.7, "expected_value": 0.25})
    if category == "aces":
        data["player1"]["rank"] = 140
        data["player2"]["rank"] = 690
        data.update(market="aces", projection=8.3, opponent_projection=5.4,
                    projection_confidence=0.72)
        del data["betting"]
        data["selection_id"] = "p1"
    return data


def priced_ou(ace):
    """Provider-verified player ACES O/U offer for current-day tests."""
    return {**ace, "price_contract": "player_total_ou", "ou_side": "over",
            "market_line": 7.5, "price_status": "priced_projection",
            "odds": 1.93, "model_probability": 0.68,
            "odds_contract_version": "ace_df_real_api_v1",
            "odds_source": "propline", "odds_bookmaker": "TestBook",
            "provider_id": 2, "captured_at": NOW.isoformat(),
            "market_publications": [{
                "section":"ace", "market":"aces",
                "selection_id":str(ace["selection_id"]),
                "publication_key":f"ace:total:{ace['event_id']}:{ace['selection_id']}:over:7.5",
                "market_line":7.5, "ou_side":"over",
            }]}


def settings(**kwargs):
    c = dict(enabled=True, sections={"top": True, "value": True, "aces": True},
             schedule={"enabled": True, "time": "08:00", "weekdays": list(range(7))},
             max_per_section=7, layout="combined", free_top_pick=True,
             show_probability=True, show_odds=True)
    return dict(c, **kwargs)


def offer():
    return dict(confirmed_only=True, betting_day="2026-10-31",
                generated_at=NOW.isoformat(),
                top_daily_picks=[row(i, f"Player Surname{i}") for i in range(1, 6)],
                value_picks=[row(42, "Value")],
                ace_picks=[priced_ou(row(51, "Server", "aces")), row(52, "DF", "aces") | {"market": "double_faults"}])





def test_compact_name_keeps_family_before_generational_suffix():
    cases={
        "Martin Damm Jr.":"Damm junior",
        "Martin Damm junior":"Damm junior",
        "John Smith Sr.":"Smith senior",
        "Alex Smith II":"Smith II",
        "Alex Smith III":"Smith III",
        "Daniil Medvedev":"Medvedev",
        "Li Na":"Na",
        "Alice Li":"Li",
    }
    for full, expected in cases.items():
        assert tg._compact_player_name(full)==expected
        assert tg._name_map([row(101,full)])[full]==expected
        assert f" | {expected} | " in tg.fmt(row(101,full),"top",settings())
    # A player whose display name ends in an initial must not become just that initial.
    assert tg._compact_player_name("Player A.")=="Player A."
    # Never identify two differently named players with the same compact surname alone.
    mapping=tg._name_map([row(101,"Martin Damm Jr."),row(102,"John Damm Jr.")])
    assert mapping["Martin Damm Jr."]!=mapping["John Damm Jr."]

def test_telegram_omits_ev_everywhere_including_value_and_full_daily_message():
    cfg=settings()
    top=tg.fmt(row(88,"Sinner"),"top",cfg,index=1)
    value=tg.fmt(row(89,"Hijikata"),"value",cfg,index=4)
    value_long=tg.fmt(row(90,"Alexander ExtraordinaryLongSurname"),"value",cfg,index=5)
    assert top.endswith(" | 1.80")
    assert value.endswith(" | 1.80")
    assert value_long.endswith(" | 1.80")
    assert all("EV" not in line for line in (top,value,value_long))
    assert all("\n" not in line for line in (top,value,value_long))
    combined=tg.messages(offer(),cfg,NOW)
    assert len(combined)==2
    assert all("EV" not in message["text"] for message in combined)
    assert "🅅 | Value" in combined[0]["text"]


def test_aces_prediction_contracts_and_mobile_compaction():
    cfg=settings()
    count=row(90,"Daniil Medvedev","aces")
    count.update(price_status="projection_only")
    unpriced=tg.fmt(count,"aces",cfg,index=6)
    assert "Medvedev | " in unpriced
    assert "najviac" in unpriced
    assert "≈8.3" in unpriced
    assert unpriced.endswith(" | 0" ) is False

    superiority=dict(count, price_contract="player_superiority",price_status="priced_projection",
                     odds=2.0)
    priced=tg.fmt(superiority,"aces",cfg,index=6)
    assert f"najviac | ≈8.3 | {tg.working_ace_odds(superiority):.2f}" in priced
    assert "72.0%" not in priced  # the optional confidence was dropped to fit mobile
    assert len(priced)<=65  # still one compact row; confidence is removed first

    over=dict(count,price_contract="player_total_ou",price_status="priced_projection",
              market_line=8.5,ou_side="over",model_probability=0.65,odds=1.9)
    text=tg.fmt(over,"aces",cfg,index=2)
    assert "O 8.5" in text
    assert f"O 8.5 | ≈8.3 | {tg.working_ace_odds(over):.2f}" in text
    assert "Over 8.5" not in text
    under=dict(over,ou_side="under")
    under_text=tg.fmt(under,"aces",cfg,index=2)
    assert f"U 8.5 | ≈8.3 | {tg.working_ace_odds(under):.2f}" in under_text
    assert "Under 8.5" not in under_text
    assert "72.0%" not in text  # model O/U probability differs from most-aces confidence
    assert "EV" not in text
    bad=dict(over)
    bad.pop("market_line")
    try:
        tg.fmt(bad,"aces",cfg)
    except ValueError:
        pass
    else:
        raise AssertionError("Invalid O/U contract rendered as valid pick")


def test_ace_projection_is_player_specific_and_missing_data_is_not_fabricated():
    cfg=settings()
    ace=row(92,"Selected Player","aces")
    ace["price_contract"]="player_superiority"
    ace["odds"]=1.85
    rendered=tg.fmt(ace,"aces",cfg)
    assert "Player | " in rendered
    assert f"najviac | ≈8.3 | {tg.working_ace_odds(ace):.2f}" in rendered
    assert "5.4" not in rendered  # opponent's projection is never substituted
    assert "\n" not in rendered

    missing=dict(ace)
    missing.pop("projection")
    assert "≈" not in tg.fmt(missing,"aces",cfg)
    for invalid in ("not-a-number", float("nan"), float("inf"), -1):
        corrupt=dict(ace,projection=invalid)
        assert "≈" not in tg.fmt(corrupt,"aces",cfg)

    numeric_string=dict(ace,projection="6.25")
    assert "≈6.2" in tg.fmt(numeric_string,"aces",cfg)
    premium=tg.messages(offer(),cfg,NOW)[0]["text"]
    aces=[line for line in premium.splitlines() if line.startswith("🄰 |")]
    assert len(aces)==1 and "≈8.3" in aces[0]
    assert all("≈" not in line for line in premium.splitlines()
               if line.startswith(("🅃 |","🅅 |")))


def test_daily_queue_is_durable_idempotent_and_full_offer_override(tmp_path, monkeypatch):
    from types import SimpleNamespace
    state_path=tmp_path/"state.json"
    args=SimpleNamespace(now=NOW.isoformat(),state=str(state_path),config_url="https://unit.invalid/api/v1/ui-config")
    monkeypatch.setattr(tg,"config",lambda *_:settings())
    tg.queue_daily(args)
    queued=tg.load(state_path)
    ident=tg._daily_id(NOW)
    assert queued["attempts"][ident]["status"]=="queued"
    tg.queue_daily(args)
    assert tg.load(state_path)==queued

    disabled=settings()
    disabled.update(enabled=False,max_per_section=1,layout="separate",
                    sections={"top":False,"value":False,"aces":False},
                    free_top_pick=False)
    monkeypatch.setattr(tg,"config",lambda *_:disabled)
    monkeypatch.setattr(tg,"snapshot",lambda *_:offer())
    out=tmp_path/"prepared"
    tg.prepare(SimpleNamespace(now=NOW.isoformat(),state=str(state_path),
                               output=str(out),config_url="https://unit.invalid/api/v1/ui-config",
                               daily=True))
    msgs=tg.load(out/"messages.json")
    assert [x["audience"] for x in msgs]==["premium","free"]
    premium=msgs[0]["text"]
    assert premium.index("🅃 | Surname1")<premium.index("🅅 | Value")<premium.index("🄰 | Server")
    assert "🆓" in msgs[1]["text"]
    result=tg.load(out/"state.json")
    assert result["attempts"][ident]["status"]=="reserved"
    assert len(result["attempts"][ident]["rows"])==9
    assert [r["channel"] for r in result["attempts"][ident]["rows"][-2:]]==["free","free"]
    assert [r["market"] for r in result["attempts"][ident]["rows"][-2:]]==["match_winner","aces"]
    assert result["attempts"][ident]["rows"][-1]["section"]=="ace"
    assert result["free_aces_picks"][tg.day(NOW)]==msgs[1]["free_aces_identity"]
    tg.queue_daily(SimpleNamespace(now=NOW.isoformat(),state=str(out/"state.json"),config_url=args.config_url))
    assert tg.load(out/"state.json")["attempts"][ident]["status"]=="reserved"


def test_old_admin_schedule_does_not_duplicate_0620_delivery(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    state_path=tmp_path/"state.json"
    ident=tg._daily_id(NOW)
    tg.save(state_path,{"schema":1,"attempts":{ident:{
        "status":"sent","message_ids":[702,703],"rows":[{"event_id":"one"}]}}})
    monkeypatch.setattr(tg,"config",lambda *_: settings())
    monkeypatch.setattr(tg,"snapshot",
                        lambda *_: (_ for _ in ()).throw(AssertionError("Must not read/send again")))
    args=SimpleNamespace(now=NOW.isoformat(),state=str(state_path),
                         output=str(tmp_path/"out"),config_url="https://unit.invalid/api/v1/ui-config")
    tg.prepare(args)
    assert "daily_offer_already_reserved" in capsys.readouterr().out
    assert not (tmp_path/"out"/"ready").exists()
    assert tg.load(state_path)["attempts"][ident]["status"]=="sent"


def test_daily_dispatch_does_not_duplicate_other_publisher(tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    state_path=tmp_path/"state.json"
    tg.save(state_path,{"schema":1,"attempts":{"2026-10-31:schedule:2026-10-31":{
        "status":"reserved","rows":[{"event_id":"one"}]}}})
    monkeypatch.setattr(tg,"config",lambda *_: settings(enabled=False))
    monkeypatch.setattr(tg,"snapshot",
                        lambda *_: (_ for _ in ()).throw(AssertionError("Must not read/send again")))
    args=SimpleNamespace(now=NOW.isoformat(),state=str(state_path),
                         output=str(tmp_path/"out"),config_url="https://unit.invalid/api/v1/ui-config",
                         daily=True)
    tg.prepare(args)
    assert "daily_offer_already_reserved" in capsys.readouterr().out
    assert not (tmp_path/"out"/"ready").exists()



def test_one_time_format_reissue_preserves_exact_previous_picks_and_dedup(tmp_path, monkeypatch):
    from types import SimpleNamespace
    confirmed=offer()
    cfg=settings(enabled=False)
    base_messages=tg.messages(confirmed,settings(),NOW)
    original=[]
    for section,items in (("top",confirmed["top_daily_picks"]),
                          ("value",confirmed["value_picks"]),
                          ("aces",[confirmed["ace_picks"][0]])):
        original.extend(tg.result_reference(row,section) for row in items)
    free_id=base_messages[1]["free_event_id"]
    free_row=next(row for row in confirmed["top_daily_picks"] if row["event_id"]==free_id)
    original.append(tg.result_reference(free_row,"free"))
    sent_id=tg._daily_id(NOW)
    prior={"status":"sent","message_ids":[702,703],"rows":original}
    state={"schema":1,"attempts":{sent_id:prior},"free_picks":{tg.day(NOW):free_id}}
    state_file=tmp_path/"private.json"
    tg.save(state_file,state)
    monkeypatch.setattr(tg,"config",lambda *_:cfg)
    monkeypatch.setattr(tg,"snapshot",lambda *_:confirmed)
    args=SimpleNamespace(now=NOW.isoformat(),state=str(state_file),
                         output=str(tmp_path/"repost"),config_url="https://unit.invalid/api/v1/ui-config",
                         daily=False,preview_format=True)
    tg.prepare(args)
    rendered=tg.load(tmp_path/"repost"/"messages.json")
    assert [m["audience"] for m in rendered]==["premium","free"]
    assert all("EV" not in m["text"] for m in rendered)
    assert "O 7.5" in rendered[0]["text"]
    staged=tg.load(tmp_path/"repost"/"state.json")
    assert staged["attempts"][sent_id]==prior
    repost_id=tg.day(NOW)+":repost:format-v2-no-ev"
    assert staged["reposts"][repost_id]["status"]=="reserved"
    assert staged["reposts"][repost_id]["rows"]==[]
    tg.save(tmp_path/"repost"/"receipt.json",[704,705])
    tg.mark_sent(SimpleNamespace(output=str(tmp_path/"repost")))
    sent=tg.load(tmp_path/"repost"/"state.json")
    assert sent["reposts"][repost_id]["message_ids"]==[704,705]
    assert sent["reposts"][repost_id]["status"]=="sent"
    assert sent["attempts"][sent_id]==prior
    args.state=str(tmp_path/"repost"/"state.json")
    args.output=str(tmp_path/"repeat")
    tg.prepare(args)
    assert not (tmp_path/"repeat"/"ready").exists()

    # A distinct, operator-requested revision can be posted once without
    # changing the prior daily publication, its settlement, or the v2 reissue.
    args.preview_revision="format-tva-v3"
    args.state=str(tmp_path/"repost"/"state.json")
    args.output=str(tmp_path/"tva-reissue")
    tg.prepare(args)
    tva=tg.load(tmp_path/"tva-reissue"/"messages.json")
    assert len(tva)==2
    assert "🅃 | Surname1" in tva[0]["text"]
    assert "🅅 | Value" in tva[0]["text"]
    assert "🄰 | Server" in tva[0]["text"]
    assert "🆓 FREE |" in tva[1]["text"]
    assert all("EV" not in m["text"] for m in tva)
    reissue=tg.load(tmp_path/"tva-reissue"/"state.json")
    new_id=tg.day(NOW)+":repost:format-tva-v3"
    assert reissue["reposts"][new_id]["status"]=="reserved"
    assert reissue["reposts"][new_id]["rows"]==[]
    assert reissue["reposts"][repost_id]["status"]=="sent"
    assert reissue["attempts"][sent_id]==prior
    args.state=str(tmp_path/"tva-reissue"/"state.json")
    args.output=str(tmp_path/"tva-repeat")
    tg.prepare(args)
    assert not (tmp_path/"tva-repeat"/"ready").exists()


def test_classic_format_and_deterministic_free_pick():
    first = tg.messages(offer(), settings(), NOW)
    second = tg.messages(offer(), settings(), NOW)
    assert first == second
    assert [x["audience"] for x in first] == ["premium", "free"]
    assert first[0]["text"].startswith("🎾 BlinQ | Tennis Intelligence")
    assert "Data Betting" not in first[0]["text"]
    assert "🅃 | Surname1 | " in first[0]["text"]
    assert " | " in first[0]["text"]
    assert "🎾 TOP Picks | BlinQ" not in first[0]["text"]
    assert "💎 VALUE Picks | BlinQ" not in first[0]["text"]
    assert "🎯 ESÁ | BlinQ" not in first[0]["text"]
    premium = first[0]["text"]
    assert premium.index("🅃 | Surname1") < premium.index("🅃 | Surname5")
    assert premium.index("🅃 | Surname5") < premium.index("🅅 | Value")
    assert premium.index("🅅 | Value") < premium.index("🄰 | Server")
    assert premium.count("📅") == 1
    assert all(prefix in premium for prefix in ("🅃 | Surname1","🅅 | Value","🄰 | Server"))
    assert all(tg.OFFER_ICONS[k] == glyph for k,glyph in (("top","🅃"),("value","🅅"),("aces","🄰")))
    assert all(glyph in premium for glyph in ("🅃 |", "🅅 |", "🄰 |"))
    assert "🏆 TOP |" not in premium and "💎 VALUE |" not in premium and "🎯 ACES |" not in premium
    assert all(tg.fmt(row(1000+i, "Test"), section, settings()).startswith(label+" | ") for i,(section,label) in enumerate((("top","🅃"),("value","🅅"),("aces","🄰"))))
    assert all(" | " in row for row in premium.splitlines() if row.startswith(("🅃 |", "🅅 |", "🄰 |")))
    assert not any(number in premium for number in tg.NUMBER_EMOJIS)
    assert "EV" not in premium
    assert "🆓 | Surname" in first[1]["text"]
    assert first[1]["text"].count("🆓") == 2
    assert "FREE |" not in first[1]["text"]
    assert "O 7.5" in first[0]["text"]
    assert "aces 8.3" not in first[0]["text"]
    assert "esá" not in first[0]["text"]
    assert "Double Fault" not in first[0]["text"]
    # The user's mark removes ONLY the duplicate FREE heading, not the FREE pick
    # or the standard disclaimer/footer shared by both messages.
    assert "🎾 FREE | BlinQ" not in first[1]["text"]
    free_rows=[line for line in first[1]["text"].splitlines() if line.startswith("🆓 | ")]
    assert len(free_rows)==2
    assert "Surname" in free_rows[0] and "Server" in free_rows[1]
    assert "O 7.5" in free_rows[1] and "1.93" in free_rows[1]
    assert "\n".join(free_rows) in first[1]["text"]  # no blank line between picks
    assert first[1]["free_aces_identity"]==tg._free_aces_identity(offer()["ace_picks"][0])
    assert all("ℹ️ Analytical preview by BlinQ Stat Engine" in x["text"] for x in first)
    assert all(x["text"].endswith("by BlinQ Stat Engine") for x in first)
    assert all(tg.telegram_link_entities(x["text"]) for x in first)
    assert first[0]["text"].splitlines()[-1].startswith("ℹ️ Analytical preview")
    assert first[1]["text"].splitlines()[-1].startswith("ℹ️ Analytical preview")


def test_free_aces_pinned_selection_and_atp_wta_quality_gate():
    snap=offer()
    candidate=priced_ou(row(101,"WTA Server","aces") | {"tour":"WTA","competition":"WTA 250"})
    bad=priced_ou(row(102,"UTR Server","aces") | {"tour":"UTR"})
    snap["ace_picks"]=[bad,candidate]
    out=tg.messages(snap,settings(),NOW)
    free=out[1]
    assert free["free_aces_identity"]==tg._free_aces_identity(candidate)
    assert "UTR Server" not in free["text"]
    assert free["text"].count("🆓 | ")==2
    assert tg.messages(snap,settings(),NOW,free_event_id=free["free_event_id"],
                       free_aces_identity=free["free_aces_identity"])==out
    try:
        tg.messages(snap,settings(),NOW,free_aces_identity=tg._free_aces_identity(bad))
    except RuntimeError as exc:
        assert "Frozen FREE ACES" in str(exc)
    else:
        raise AssertionError("Excluded tour accepted as FREE ESÁ")


def test_no_valid_aces_never_fabricates_or_sends_partial_free_message():
    snap=offer()
    snap["ace_picks"]=[priced_ou(row(300,"UTR","aces")|{"tour":"UTR"})]
    out=tg.messages(snap,settings(),NOW)
    assert len(out)==1 and out[0]["audience"]=="premium"
    assert "🆓" not in out[0]["text"]


def test_free_aces_reference_has_exact_market_contract_and_is_not_premium():
    ref=tg.result_reference(offer()["ace_picks"][0],"free_aces")
    assert ref["channel"]=="free"
    assert ref["section"]=="ace" and ref["market"]=="aces"
    assert ref["market_line"]==7.5 and ref["projection_direction"]=="over"
    assert ref["publication_key"].startswith("ace:total:")


def test_free_only_does_not_show_other_premium_rows():
    cfg = settings(sections={"top": False, "value": False, "aces": False})
    messages = tg.messages(offer(), cfg, NOW)
    assert len(messages) == 1 and messages[0]["audience"] == "free"
    assert "🎾 TOP Picks" not in messages[0]["text"]
    assert "VALUE Picks" not in messages[0]["text"]


def test_stale_unconfirmed_and_started_are_blocked():
    stale = offer()
    stale["betting_day"] = "2026-10-30"
    try:
        tg.messages(stale, settings(), NOW)
    except RuntimeError:
        pass
    else:
        raise AssertionError("Stale snapshot accepted")
    expired = offer()
    expired["top_daily_picks"][0]["scheduled_at"] = (NOW - timedelta(minutes=1)).isoformat()
    m = tg.messages(expired, settings(sections={"top": True, "value": False, "aces": False}, free_top_pick=False), NOW)
    assert "Surname1" not in m[0]["text"]


def test_due_window_and_manual_request():
    cfg = settings()
    assert tg.due(cfg, NOW) == "schedule:2026-10-31"
    assert tg.due(cfg, NOW + timedelta(hours=2)) is None
    cfg["schedule"]["enabled"] = False
    cfg["manual_request"] = {"id": "abcdef123456", "created_at": NOW.isoformat()}
    assert tg.due(cfg, NOW) == "manual:abcdef123456"
    assert tg.due(cfg, NOW + timedelta(minutes=91)) is None


def test_scheduled_2330_survives_midnight_betting_day():
    now = datetime(2026, 10, 31, 22, 30, tzinfo=timezone.utc)
    cfg = settings()
    cfg["schedule"]["time"] = "23:30"
    cfg["schedule"]["weekdays"] = [5]  # Saturday Oct 31
    assert tg.due(cfg, now) == "schedule:2026-10-31"


def test_snapshot_checksum_guard(tmp_path, monkeypatch):
    import pytest
    raw = json.dumps(offer()).encode()
    name = "daily_offer_snapshot.json"
    manifest = "_tbt_bundle_manifest.json"
    files = {name: raw, manifest: json.dumps({"files": {name: {
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}}).encode()}
    calls = []

    def fake_run(args, *, check):
        calls.append(args)
        assert check and [args[i+1] for i, v in enumerate(args) if v == "--pattern"] == [manifest, name]
        target = Path(args[args.index("--dir")+1])
        for file, payload in files.items():
            (target / file).write_bytes(payload)

    monkeypatch.setattr(tg.subprocess, "run", fake_run)
    assert tg.snapshot(tmp_path)["confirmed_only"] is True
    assert len(calls) == 1
    files[name] = b"x" * len(raw)
    with pytest.raises(RuntimeError, match="digest mismatch"):
        tg.snapshot(tmp_path)
    files[name] = json.dumps({"confirmed_only": False}).encode()
    files[manifest] = json.dumps({"files": {name: {
        "sha256": hashlib.sha256(files[name]).hexdigest(), "bytes": len(files[name])}}}).encode()
    with pytest.raises(RuntimeError, match="Unconfirmed"):
        tg.snapshot(tmp_path)
    for missing in (name, manifest):
        (tmp_path / missing).write_bytes(files.pop(missing))
        with pytest.raises(FileNotFoundError):
            tg.snapshot(tmp_path)
        files[missing] = (tmp_path / missing).read_bytes()


def test_telegram_routes_free_to_single_configured_chat(monkeypatch, tmp_path):
    monkeypatch.setenv("TGB", "fake-secret")
    monkeypatch.setenv("TGCH", "-100111")
    monkeypatch.setenv("TGCH_FREE", "-100222")
    tmp_path.joinpath("ready").write_text("reservation")
    tg.save(tmp_path / "messages.json", [
        {"audience": "premium", "text": "VIP"},
        {"audience": "free", "text": "FREE"}])
    seen = []
    outgoing = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def read(self, *_): return b'{"ok":true,"result":{"message_id":123}}'
    def fake_open(req, **kwargs):
        values = tg.urllib.parse.parse_qs(req.data.decode())
        seen.append(values["chat_id"][0])
        outgoing.append(values)
        return Response()
    monkeypatch.setattr(tg.urllib.request, "urlopen", fake_open)
    tg.send(types.SimpleNamespace(output=str(tmp_path)))
    assert seen == ["-100111", "-100111"]
    assert all("entities" not in x for x in outgoing)  # legacy unbranded messages still work

def test_compact_separate_mode_order_without_category_headings():
    out = tg.messages(offer(), settings(layout="separate", free_top_pick=False), NOW)
    assert len(out) == 3
    for message,pick in zip(out,("Surname1","Value","Server")):
        assert message["audience"] == "premium"
        assert {"Surname1":"🅃", "Value":"🅅", "Server":"🄰"}[pick]+" | "+pick in message["text"]
        assert "🎾 TOP Picks" not in message["text"]
        assert "💎 VALUE Picks" not in message["text"]
        assert "🎯 ESÁ" not in message["text"]


def test_telegram_footer_text_link_is_clickable_and_utf16_safe():
    # Telegram offsets are UTF-16 code units (emojis are surrogate pairs).
    body = "🎾 BlinQ | Tennis Intelligence\n1️⃣ Test\n" + tg.branded_footer(
        "ℹ️ Analytical preview only\n🧠 by BackstageTalks Data Engine")
    assert body.endswith("ℹ️ Analytical preview by BlinQ Stat Engine")
    assert "\nby BlinQ Stat Engine" not in body
    assert tg.branded_footer() == "ℹ️ Analytical preview by BlinQ Stat Engine"
    assert tg.branded_footer("ℹ️ Analytical preview only") == tg.branded_footer()
    entities = tg.telegram_link_entities(body)
    assert len(entities) == 1
    link = entities[0]
    assert link["url"] == "https://agreeable-sky-011a7fe10.7.azurestaticapps.net/follow-the-data/"
    encoded = body.encode("utf-16-le")
    start = link["offset"] * 2
    end = (link["offset"] + link["length"]) * 2
    assert encoded[start:end].decode("utf-16-le") == "BlinQ Stat Engine"


def test_telegram_send_post_contains_real_link_entities(monkeypatch, tmp_path):
    monkeypatch.setenv("TGB", "test-secret")
    monkeypatch.setenv("TGCH", "-100111")
    (tmp_path / "ready").write_text("reservation")
    tg.save(tmp_path / "messages.json", [
        {"audience": "premium", "text": "🎾\n" + tg.branded_footer()}])
    seen = []
    class Response:
        def __enter__(self): return self
        def __exit__(self, *_): pass
        def read(self, *_): return b'{"ok":true,"result":{"message_id":700}}'
    def fake_open(req, **kwargs):
        seen.append(tg.urllib.parse.parse_qs(req.data.decode()))
        return Response()
    monkeypatch.setattr(tg.urllib.request, "urlopen", fake_open)
    tg.send(types.SimpleNamespace(output=str(tmp_path)))
    assert len(seen) == 1
    posted_entities = json.loads(seen[0]["entities"][0])
    assert posted_entities == tg.telegram_link_entities(seen[0]["text"][0])
    assert "parse_mode" not in seen[0]  # untrusted players never parsed as HTML



def test_admin_section_limit_7_does_not_cap_telegram_or_pagination():
    sample=offer()
    sample["top_daily_picks"]=[row(i,f"Top Surname{i}") for i in range(1,75)]
    sample["value_picks"]=[row(100+i,f"Value Person{i}") for i in range(1,27)]
    sample["ace_picks"]=[priced_ou(row(200+i,f"Aces Server{i}","aces")) for i in range(1,28)]
    cfg=settings(max_per_section=7,free_top_pick=False)
    out=tg.messages(sample,cfg,NOW)
    assert len(out)>=2
    assert all(item["audience"]=="premium" for item in out)
    assert all(len(item["text"].encode("utf-16-le"))//2<=4096 for item in out)
    lines="\n".join(x["text"] for x in out)
    for ident in ("Surname1 |", "Surname74 |", "Person1 |", "Person26 |", "Server1 |", "Server27 |"):
        assert lines.count(ident)==1
    assert lines.index("Surname74 |")<lines.index("Person1 |")<lines.index("Server1 |")
    assert lines.count("📅") == len(out)


def test_admin_section_limit_7_does_not_cap_frozen_results_ledger(tmp_path, monkeypatch):
    from types import SimpleNamespace
    sample=offer()
    sample["top_daily_picks"]=[row(i,f"Top Player{i}") for i in range(1,18)]
    sample["value_picks"]=[row(100+i,f"Value Person{i}") for i in range(1,6)]
    sample["ace_picks"]=[priced_ou(row(200+i,f"Aces Server{i}","aces")) for i in range(1,4)]
    cfg=settings(max_per_section=7,free_top_pick=False)
    cfg["schedule"]["enabled"]=False
    cfg["manual_request"]={"id":"fullsend001","created_at":NOW.isoformat()}
    monkeypatch.setattr(tg,"config",lambda *_: cfg)
    monkeypatch.setattr(tg,"snapshot",lambda *_:sample)
    out=tmp_path/"out"
    tg.prepare(SimpleNamespace(now=NOW.isoformat(),state=str(tmp_path/"state.json"),
                               output=str(out),config_url="https://test.invalid/api/v1/ui-config"))
    state=tg.load(out/"state.json")
    attempts=list(state["attempts"].values())
    assert len(attempts)==1
    selected=attempts[0]["rows"]
    assert len(selected)==25
    assert [sum(x["channel"]==section for x in selected) for section in ("top","value","aces")]==[17,5,3]
    assert len(tg.load(out/"messages.json"))>=1


def test_new_aces_telegram_excludes_most_aces_and_unpriced_local_fallback():
    source=offer()
    source["ace_picks"]=[
        row(99,"Most Player","aces") | {"price_contract":"player_superiority",
                                           "odds":1.77, "price_status":"priced_projection"},
        row(100,"Local Player","aces") | {"price_status":"projection_only"},
        priced_ou(row(101,"Over Player","aces")),
    ]
    chosen=tg.select_groups(source,settings(),NOW)
    assert [r["event_id"] for r in chosen["aces"]]==["101"]
    assert "najviac" not in tg.messages(source,settings(),NOW)[0]["text"]


def test_legacy_aces_reissue_lookup_can_recover_frozen_superiority_identity():
    source=offer()
    legacy=row(98,"Legacy Player","aces")
    source["ace_picks"]=[legacy]
    settings_legacy={"sections":{"top":True,"value":True,"aces":True},
                     "free_top_pick":True,"include_started":True,
                     "max_per_section":0,"aces_ou_only":False}
    assert [r["event_id"] for r in tg.select_groups(source,settings_legacy,NOW)["aces"]]==["98"]
    assert not tg.select_groups(source,settings(),NOW).get("aces")


def test_ou_reissue_preserves_nonaces_and_replaces_legacy_superiority():
    published=offer()
    legacy=row(98,"Legacy Player","aces")
    old_rows=[]
    for channel,entries in (("top",published["top_daily_picks"]),("value",published["value_picks"])):
        old_rows.extend(tg.result_reference(r,channel) for r in entries)
    old_rows.append(tg.result_reference(legacy,"aces"))
    old_rows.append(tg.result_reference(published["top_daily_picks"][0],"free"))
    revised=tg._reissue_with_verified_aces_ou(published,{"rows":old_rows},NOW)
    assert len(revised["top_daily_picks"])==5
    assert len(revised["value_picks"])==1
    assert len(revised["ace_picks"])==1
    assert revised["ace_picks"][0]["price_contract"]=="player_total_ou"
    frozen=tg.result_reference(revised["ace_picks"][0],"aces")
    assert frozen["market_line"]==7.5
    assert frozen["projection_direction"]=="over"
    assert frozen["publication_key"].startswith("ace:total:")
    assert "O 7.5" in tg.messages(revised,settings(),NOW)[0]["text"]
    assert "najviac" not in tg.messages(revised,settings(),NOW)[0]["text"]
    rejected=published|{"ace_picks":[legacy]}
    try:
        tg._reissue_with_verified_aces_ou(rejected,{"rows":old_rows},NOW)
    except RuntimeError as exc:
        assert "No eligible player Aces O/U" in str(exc)
    else:
        raise AssertionError("Legacy superiority must never be resent as O/U")



def test_new_ace_line_cushion_above_one_with_v1_frozen_compatibility():
    base=row(770,"Hurkacz","aces") | {"projection":10.90}
    fresh=tg._local_player_aces_ou(base)
    assert fresh is not None
    assert fresh["market_line"]==9.5
    assert base["projection"]-fresh["market_line"]>1.0
    assert fresh["local_ou_line_basis"]=="model_projection_min_gt_1_ace_v2"
    assert tg._eligible_local_player_aces_ou(fresh)
    assert tg._local_player_aces_ou(base|{"projection":12.57})["market_line"]==11.5

    # A half-ace threshold at EXACTLY 1.0 cushion must be rejected.
    exact=tg._local_player_aces_ou(base|{"projection":10.5})
    assert exact["market_line"]==8.5
    assert 10.5-exact["market_line"]>1
    assert tg._local_player_aces_ou(base|{"projection":1.4}) is None

    # Old issued v1 identities keep their original line and still validate.
    old=tg._local_player_aces_ou(base,legacy=True)
    assert old["market_line"]==10.5
    assert old["local_ou_line_basis"]=="model_projection_half_ace_v1"
    assert tg._eligible_local_player_aces_ou(old)
    assert not tg._eligible_local_player_aces_ou(fresh|{"market_line":10.5})
    assert not tg._eligible_local_player_aces_ou(old|{"market_line":9.5})


def test_web_telegram_top_parity_same_cutoff():
    """Same confirmed snapshot gives the same still-prestart TOP identities."""
    from tbt.services.entitlements import _daily_rows

    past = row(301, "Started")
    past["scheduled_at"] = (NOW - timedelta(minutes=1)).isoformat()
    future = row(302, "Future")
    confirmed = {
        "betting_day": "2026-10-31",
        "generated_at": NOW.isoformat(),
        "top_daily_picks": [past, future],
        "value_picks": [],
        "ace_picks": [],
    }
    website_full_day = _daily_rows(confirmed)
    telegram = tg.select_groups(confirmed, settings(), NOW)
    web_actionable = [
        item for item in website_full_day
        if tg.stamp(item["scheduled_at"]) > NOW
    ]
    assert {item["event_id"] for item in web_actionable} == {
        item["event_id"] for item in telegram["top"]
    } == {"302"}
    # A started pick remains historical on the daily board, not a new TG bet.
    assert {item["event_id"] for item in website_full_day} == {"301", "302"}


def test_legacy_oct31_telegram_aces_preserves_ranked_challengers_and_wta125():
    snapshot=offer()
    snapshot["ace_picks"]=[
        priced_ou(row(201,"ATP Player","aces")|{"tour":"ATP"}),
        priced_ou(row(202,"WTA Player","aces")|{"tour":"WTA","competition":"WTA 250"}),
        priced_ou(row(203,"ITF Player","aces")|{"tour":"ITF"}),
        priced_ou(row(204,"Challenger Player","aces")|{"tour":"ATP Challenger"}),
        priced_ou(row(205,"WTA125 Player","aces")|{"tour":"WTA 125"}),
        priced_ou(row(206,"Unknown Player","aces")|{"tour":None}),
    ]
    chosen=tg.select_groups(snapshot,settings(),NOW)
    assert [r["event_id"] for r in chosen["aces"]]==["201","202","203","204","205"]
    assert len(chosen["top"])==5 and len(chosen["value"])==1


def test_legacy_telegram_matches_serving_for_named_challengers():
    from tbt.services.feed import main_tour_aces
    snapshot=offer()
    rows=[
        priced_ou(row(301,"ATP","aces")|{"tour":"ATP","tournament":"Main draw"}),
        priced_ou(row(302,"WTA","aces")|{"tour":"WTA","tournament":"WTA 250 event"}),
        priced_ou(row(303,"Challenger","aces")|{"tour":"ATP","tournament":"Istanbul Challenger"}),
        priced_ou(row(304,"WTA125","aces")|{"tour":"WTA","tournament":"WTA 125 Mumbai"}),
    ]
    snapshot["ace_picks"]=rows
    chosen=tg.select_groups(snapshot,settings(),NOW)["aces"]
    assert [x["event_id"] for x in chosen]==["301","302","303","304"]
    assert [x["event_id"] for x in chosen]==[x["event_id"] for x in rows if main_tour_aces(x)]


def test_next_day_wta_aces_web_and_telegram_share_finalized_grade_filter():
    """Same final offer yields identical eligible prestart IDs in web and TG."""
    from tbt.services.feed import visible_feed

    now = datetime(2026, 11, 19, 7, tzinfo=timezone.utc)
    cases = [
        ("wta250", "WTA", "WTA 250", "Krakow Open", True),
        ("wta500", "WTA", "WTA 500", "WTA Main", True),
        ("wtafinals", "WTA", "WTA Finals", "Riyadh", True),
        ("grand", "WTA", "Grand Slam", "Wimbledon", True),
        ("wta125", "WTA", "WTA 125", "WTA 125", True),
        ("generic", "WTA", "WTA", "Unknown Women's", True),
        ("itf", "ITF", "ITF Women", "ITF W100", True),
        ("junior", "WTA", "WTA Junior", "Junior Open", False),
        ("atp_ch", "ATP", "ATP Challenger", "ATP Challenger", True),
        ("atp", "ATP", "ATP 250", "ATP Main", True),
    ]
    cards = []
    for i, (key, tour, competition, tournament, _) in enumerate(cases):
        candidate = priced_ou(row(900 + i, key, "aces"))
        candidate.update(event_id=key, tour=tour, competition=competition,
                         tournament=tournament,
                         scheduled_at=(now + timedelta(hours=4)).isoformat(),
                         captured_at=(now - timedelta(hours=1)).isoformat())
        cards.append(candidate)
    finalized = offer()
    finalized.update(betting_day="2026-11-19", generated_at=now.isoformat(),
                     ace_picks=cards)
    web_rows = visible_feed(finalized, now=now)["ace_picks"]
    tg_rows = tg.select_groups(finalized, settings(), now)["aces"]
    expected = {key for key, _, _, _, eligible in cases if eligible}
    assert {r["event_id"] for r in web_rows} == expected
    assert {r["event_id"] for r in tg_rows} == expected
    assert finalized["ace_picks"] == cards  # no mutation of frozen source
