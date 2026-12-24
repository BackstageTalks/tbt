import df_foreign_report as df


def choice(raw, line, odds, outcome="OTHER"):
    return {"rawName": raw, "line": line, "odds": odds, "canonicalOutcome": outcome, "isActive": True}


def document(book, received, *markets):
    row = {"eventId": "9", "home": "Ann Alpha", "away": "Bea Beta", "startTime": "2027-01-01T10:00:00Z", "live": False,
           "markets": [{"canonicalMarket": "OTHER", "period": "FULL_TIME", "isActive": True, **market} for market in markets]}
    return {"book": book, "feed": "events", "pages": [{"received_at": received, "rows": [row]}]}


BET365 = {"rawName": "Double Fault Totals", "moreInfo": {"subMarket": "Ann Alpha"},
          "selections": [choice("2+", 2, 1.3), choice("3+", 3, 1.7)]}
BETFAIR = {"rawName": "Ann Alpha Total Double Faults",
           "selections": [choice("Over", 2.5, 1.6, "OVER"), choice("Under", 2.5, 2.2, "UNDER")]}
ROW = {"section": "double_faults", "match_id": "m", "selected_player_id": "a", "player1_id": "b", "player2_id": "a",
       "scheduled_at": "2027-01-01T10:00:00+00:00", "projection": 5.0}


def finished(count):
    return {"m": {"names": ("Bea Beta", "Ann Alpha"), "faults": (9.0, count)}}


def test_both_price_shapes_become_player_lines():
    assert df.quotes([document("bet365", "2027-01-01T08:00:00Z", BET365)])[0]["lines"] == {(0, "over", 1.5): 1.3, (0, "over", 2.5): 1.7}
    assert df.quotes([document("betfair-sb", "2027-01-01T08:00:00Z", BETFAIR)])[0]["lines"] == {(0, "over", 2.5): 1.6, (0, "under", 2.5): 2.2}


def test_only_the_last_price_before_the_start_counts():
    late = {**BETFAIR, "selections": [choice("Over", 2.5, 9.0, "OVER")]}
    rows = df.quotes([document("betfair-sb", "2027-01-01T10:00:00Z", late), document("betfair-sb", "2027-01-01T09:00:00Z", BETFAIR),
                      document("betfair-sb", "2027-01-01T07:00:00Z", late), document("mozzart", "2027-01-01T07:00:00Z", late)])
    assert [row["lines"][0, "over", 2.5] for row in rows] == [1.6]


def test_result_belongs_to_the_selected_player():
    prices = df.quotes([document("betfair-sb", "2027-01-01T08:00:00Z", BETFAIR), document("bet365", "2027-01-01T08:00:00Z", BET365)])
    won = df.report([ROW], prices, finished(3.0))["books"]
    assert (won["betfair-sb"]["won"], won["betfair-sb"]["profit"], won["bet365"]["profit"]) == (1, 0.6, 0.7)
    assert df.report([ROW], prices, finished(2.0))["books"]["betfair-sb"]["profit"] == -1
    assert df.report([ROW], prices, {})["books"] == {}


def test_low_odds_and_low_chance_make_no_pick():
    assert df.best_pick(5.0, 0, {(0, "over", 2.5): 1.49, (1, "over", 2.5): 3.0}) is None
    assert df.best_pick(2.5, 0, {(0, "over", 2.5): 3.0, (0, "under", 2.5): 1.4}) is None


def test_first_silent_row_of_a_player_is_kept():
    def snapshot(at, projection):
        return {"generated_at": at, "offer_shadow": {"variants": {"x": [{**ROW, "projection": projection}]}}}
    assert [row["projection"] for row in df.silent_rows([snapshot("2027-01-01T08", 4.0), snapshot("2027-01-01T06", 5.0)])] == [5.0]
