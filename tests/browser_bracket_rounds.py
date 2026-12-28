"""Offline browser check of the round selector in the tournament bracket (#2270)."""
from copy import deepcopy
import os
from pathlib import Path

from playwright.sync_api import sync_playwright

from browser_bracket_finish import FIXTURE, check_no_errors, page_for, render
from browser_runtime_r43 import browser_path

OUT = os.environ.get("BRACKET_ROUNDS_SCREENSHOTS")
SIZES = [("Round of 32", 16), ("Round of 16", 8), ("Quarterfinals", 4), ("Semifinals", 2), ("Final", 1)]


def fixture(sizes=SIZES, qualifying=0):
    data = deepcopy(FIXTURE)
    data["tournaments"] = data["tournaments"][:1]
    draw = data["tournaments"][0]["draws"][0]
    sample = draw["rounds"][0]["matches"][0]
    rounds = []
    if qualifying:
        rounds.append({"name": "Qualification", "matches": [
            dict(deepcopy(sample), id=f"q{i}", event_id=f"q{i}", parent_id=None) for i in range(qualifying)]})
    for level, (name, count) in enumerate(sizes):
        rounds.append({"name": name, "matches": [dict(deepcopy(sample), id=f"m{level}-{i}", event_id=f"m{level}-{i}",
                      parent_id=f"m{level + 1}-{i // 2}" if level + 1 < len(sizes) else None) for i in range(count)]})
    draw["rounds"] = rounds
    return data


def shown(page):
    return page.locator(".bracket-round").evaluate_all("els=>els.map(e=>e.querySelectorAll('.bracket-match').length)")


def height(page):
    return page.locator(".bracket-rounds").bounding_box()["height"]


def choose(page, value, column=0):
    page.locator(".bracket-range select").nth(column).select_option(value)


def links_ok(page):
    return page.evaluate("""() => {
      const ids=new Set([...document.querySelectorAll('.bracket-match-slot')].map(e=>e.dataset.matchId));
      return [...document.querySelectorAll('.bracket-link')].every(l=>ids.has(l.dataset.from)&&ids.has(l.dataset.to));}""")


def overlaps(page):
    return page.evaluate("""() => [...document.querySelectorAll('.bracket-round-matches')].some(r=>{
      const b=[...r.children].map(e=>e.getBoundingClientRect()).sort((a,b)=>a.top-b.top);
      return b.some((x,i)=>i&&x.top<b[i-1].bottom-1);})""")


def shot(page, name):
    if OUT:
        Path(OUT).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(OUT) / (name + ".png")), full_page=True)


def knockout(browser, width):
    context, page, errors, network = page_for(browser, width, skin=True)
    data = fixture()
    render(page, data)
    assert shown(page) == [8, 4, 2, 1], shown(page)
    default = height(page)
    summary = page.locator(".bracket-prediction-summary").all_inner_texts()
    select = page.locator(".bracket-range select").first
    assert select.input_value() == "roundof16"
    assert select.locator("option").all_inner_texts() == ["Celý žreb", "Od: Osemfinále", "Od: Štvrťfinále", "Od: Semifinále", "Od: Finále"]
    assert select.get_attribute("aria-label") == "Zobraziť od kola"
    hit = page.locator(".bracket-range").first.bounding_box()
    badge = page.locator(".bracket-round-count").first.bounding_box()
    assert hit["width"] >= 44 and hit["x"] + hit["width"] <= badge["x"] + 2, (hit, badge)
    title = page.locator(".bracket-round h2").first
    assert title.evaluate("""e=>{const r=document.createRange();r.selectNode(e.firstChild);return r.getBoundingClientRect().right}""") <= hit["x"] + 12
    shot(page, f"r16-{width}")
    heights = {}
    for value, want in (("all", [16, 8, 4, 2, 1]), ("quarterfinals", [4, 2, 1]), ("semifinals", [2, 1]), ("final", [1])):
        choose(page, value)
        assert shown(page) == want, (value, shown(page))
        assert page.locator(".bracket-round-jump").count() == len(want)
        assert links_ok(page) and (width <= 600 or not overlaps(page))
        assert page.evaluate("document.activeElement.matches('.bracket-range select')")
        assert page.locator(".bracket-prediction-summary").all_inner_texts() == summary
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        heights[value] = height(page)
        shot(page, f"{value}-{width}")
    assert heights["all"] > default * 1.6 and heights["quarterfinals"] < default * .7, (default, heights)
    # A refresh keeps the choice and makes no extra request.
    calls = page.evaluate("window.apiCalls")
    page.evaluate("window.openBracket()")
    page.wait_for_function("n=>window.apiCalls===n+1", arg=calls)
    assert shown(page) == [1]
    choose(page, "all")
    assert shown(page)[0] == 16 and page.evaluate("window.apiCalls") == calls + 1
    # The chosen round disappears from the feed: fall back to the default.
    choose(page, "quarterfinals")
    page.evaluate("d=>{window.fixture=d;return window.openBracket()}", fixture([s for s in SIZES if s[0] != "Quarterfinals"]))
    page.wait_for_function("document.querySelectorAll('.bracket-round').length===3")
    assert shown(page) == [8, 2, 1]
    page.locator(".bracket-match").first.click()
    assert page.locator("dialog[open]").count() == 1
    check_no_errors(errors, network)
    context.close()


def other_formats(browser):
    for data, want in (
        (fixture(qualifying=12), [8, 4, 2, 1]),
        (fixture(SIZES[:1], qualifying=12), [16]),                      # main draw without a round of 16
        (fixture(SIZES[2:]), [4, 2, 1]),
        (fixture([("Round Robin", 6), ("Semifinals", 2), ("Final", 1)]), [6, 2, 1]),
        (fixture([], qualifying=12), [12]),
        (fixture([("Main", 4), ("Main", 2)]), [4, 2]),                   # repeated names stay whole
    ):
        context, page, errors, network = page_for(browser, 1440)
        render(page, data)
        assert shown(page) == want, (want, shown(page))
        names = [r["name"] for r in data["tournaments"][0]["draws"][0]["rounds"]]
        assert bool(page.locator(".bracket-range").count()) == (len(names) > 1 and len(set(names)) == len(names))
        check_no_errors(errors, network)
        context.close()
    # The qualifying draw comes first in the feed, the main draw opens first.
    data = fixture()
    main = data["tournaments"][0]["draws"][0]
    qual = deepcopy(fixture([], qualifying=6)["tournaments"][0]["draws"][0])
    qual.update(id="q-draw", name="Qualifying")
    data["tournaments"][0]["draws"] = [qual, main]
    context, page, errors, network = page_for(browser, 1440)
    render(page, data)
    assert shown(page) == [8, 4, 2, 1]
    page.locator(".bracket-choice select").select_option("q-draw")
    assert shown(page) == [6]
    check_no_errors(errors, network)
    context.close()


def main():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=browser_path(), args=["--no-sandbox"])
        for width in (1440, 390, 360):
            knockout(browser, width)
        other_formats(browser)
        browser.close()
    print("bracket rounds: PASS")


if __name__ == "__main__":
    main()
