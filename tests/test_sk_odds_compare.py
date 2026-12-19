import sk_odds_compare as c


def row(book, players, *prices, start="2026-12-20T10:00:00+00:00", betradar=None):
    return {"book": book, "players": list(players), "league": "X", "betradar": betradar, "scheduled_at": start,
            "prices": [[market, "FULL_TIME", side, line, None, odds] for market, side, line, odds in prices]}


def total(line, over, under):
    return ("TOTAL_GAMES", "OVER", line, over), ("TOTAL_GAMES", "UNDER", line, under)


def test_names_of_the_four_books_meet_but_other_players_do_not():
    for a, b in (("Gulin S.", "Gulin Svyatoslav"), ("Jianu F.C.", "Jianu Filip Cristian"), ("Lehečka J.", "Lehecka, Jiri"),
                 ("Rune H.V.N.", "Rune, Holger"), ("Moriya H.", "Moriya")):
        assert c.same_player(a, b)
    for a, b in (("Zverev A.", "Zverev Mischa"), ("Gulin S.", "Tabacco G."), ("", "Gulin")):
        assert not c.same_player(a, b)


def test_best_price_is_named_and_ties_name_nobody():
    prices, lines = c.compare([row("nike-sk", ("A Novak", "B Kral"), *total(20.5, 1.8, 1.9)),
                               row("tipsport", ("Novak A.", "Kral B."), *total(20.5, 2.0, 1.9)),
                               row("fortuna-sk", ("Novak A.", "Kral B."), *total(21.5, 1.85, 1.85))])
    over, under = (next(p for p in prices if p["outcome"] == side) for side in ("OVER", "UNDER"))
    assert (over["best_books"], over["best_odds"], over["gain_pct"]) == (["tipsport"], 2.0, 5.3)
    assert under["best_books"] == [] and under["gain_pct"] == 0
    assert lines[0]["main_line"] == {"nike-sk": 20.5, "tipsport": 20.5, "fortuna-sk": 21.5}


def test_swapped_ambiguous_and_other_matches_are_left_out():
    base = row("nike-sk", ("Novak A.", "Kral B."), *total(20.5, 1.8, 1.9))
    for other in (row("tipsport", ("Kral B.", "Novak A."), *total(20.5, 2, 2)),
                  row("tipsport", ("Novak A.", "Kral B."), *total(20.5, 2, 2), start="2026-12-21T10:00:00+00:00"),
                  row("tipsport", ("Novak A.", "Biely C."), *total(20.5, 2, 2))):
        assert c.compare([base, other]) == ([], [])
    ids = [dict(base, betradar="1"), row("tipsport", ("Novak A.", "Kral B."), *total(20.5, 2, 2), betradar="2")]
    assert c.compare(ids) == ([], [])
    one_sided = row("tipsport", ("Novak A.", "Kral B."), ("TOTAL_GAMES", "OVER", 20.5, 2.0))
    assert c.compare([base, one_sided]) == ([], [])
