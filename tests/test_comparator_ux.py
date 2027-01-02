from pathlib import Path


def test_comparator_uses_plain_max_sets_not_bo_labels():
    app = Path("web/app.js").read_text(encoding="utf-8")
    assert "Max. počet setov" in app
    assert "Maximum sets" in app
    assert ">BO3<" not in app
    assert ">BO5<" not in app
    assert "comparatorDefaultBestOf" in app
    assert "comparatorGrandSlamContext" in app


def test_comparator_grand_slam_defaults_are_tour_safe():
    app = Path("web/app.js").read_text(encoding="utf-8")
    assert "Wimbledon" in app
    assert "Roland Garros" in app
    assert "Australian Open" in app
    assert "US Open" in app
    assert "String(tour||'').toLowerCase()!=='atp'" in app
    assert "state.comparator.tour==='wta'&&Number(state.comparator.bestOf)!==3" in app
    assert "major&&s.tour==='atp'&&s.bestOfAuto" in app
    assert "s.bestOfAuto=false;s.result=null;s.error='';refresh();" in app


def test_comparator_autocompletes_canonical_player_names():
    app = Path("web/app.js").read_text(encoding="utf-8")
    assert "function comparatorAutoPlayer" in app
    assert "function comparatorSelectPlayer" in app
    assert "const automatic=comparatorAutoPlayer(query,s.search[side])" in app
    assert "Vyber oboch hráčov z ponuky, aby sa doplnilo celé meno." in app
    assert "comparator-player-confirmed" in app


def test_comparator_copy_is_not_duplicated_inside_form():
    app = Path("web/app.js").read_text(encoding="utf-8")
    render = app.split("function renderComparatorRoute()", 1)[1].split("function wireComparator()", 1)[0]
    assert "BLINQ INTELLIGENCE" not in render
    assert "canonical histórie" not in render
    assert "provider API" not in render
    assert "Compare any two canonical" not in app
    assert "Vyber dvoch hráčov, povrch a maximálny počet setov." in app


def test_comparator_assets_are_cache_busted():
    html = Path("web/index.html").read_text(encoding="utf-8")
    assert "/blinq-app.css?v=7360&p=61&compare=8" in html
    assert "/app.js?v=7360&p=61&compare=15" in html


def test_comparator_player_suggestions_bind_after_async_insertion():
    app = Path("web/app.js").read_text(encoding="utf-8")
    wire = app.split("function wireComparator()", 1)[1].split("function renderRoute(", 1)[0]
    # Results are injected via innerHTML *after* the initial DOM was wired.
    # Clicks must therefore be handled by the stable form, not the absent buttons.
    assert "form.addEventListener('click',event=>" in wire
    assert "event.target.closest('[data-comparator-select]')" in wire
    assert "host.querySelectorAll('[data-comparator-select]')" not in wire


def test_comparator_search_rejects_stale_results_and_displays_failures():
    app = Path("web/app.js").read_text(encoding="utf-8")
    wire = app.split("function wireComparator()", 1)[1].split("function renderRoute(", 1)[0]
    assert "const requestSeq=++s.searchSeq[side]" in wire
    assert "s.searchSeq[side]===requestSeq" in wire
    assert "input.value.trim()===query" in wire
    assert "if(!isCurrent())return;" in wire
    assert "status===401?" in wire
    assert "status===403?" in wire
    assert "status===429?" in wire
    assert 'role="alert"' in wire
    assert 'No players found.' in wire


def test_comparator_route_hides_decoration_and_keeps_error_inside_form():
    app = Path("web/app.js").read_text(encoding="utf-8")
    route = app.split("function setRoute(route,push=true)", 1)[1].split("function metricCards(", 1)[0]
    render = app.split("function renderComparatorRoute()", 1)[1].split("function wireComparator()", 1)[0]
    assert "pageEyebrow.hidden=route==='results'||route==='compare'" in route
    assert "pageSubtitle.hidden=route==='results'||route==='compare'" in route
    assert "document.body.classList.toggle('blinq-compare',route==='compare')" in route
    assert "body.blinq-compare .footer-system-dot{display:none}" in Path("web/blinq-app.css").read_text(encoding="utf-8")
    assert 'class="comparator-inline-message"' in render
    assert "state-card comparator-error" not in render


def test_comparator_search_groups_do_not_merge_canonical_ids():
    app = Path("web/app.js").read_text(encoding="utf-8")
    assert "function comparatorPlayerGroups(rows)" in app
    assert "group.rows.length>1" in app
    assert "historical(a)-historical(b)" in app
    render = app.split("function comparatorSearchHtml(side){", 1)[1].split("function comparatorResultHtml", 1)[0]
    assert "const candidates=canonical.length?canonical:group.rows" in render
    assert "hist-js:" in render
    assert "data-comparator-expand" not in render
    assert "comparator-search-alternates" not in render
    assert "zápasov v DB" not in render


def test_comparator_analytics_labels_missing_samples_and_explicit_h2h():
    app=Path("web/app.js").read_text(encoding="utf-8")
    css=Path("web/blinq-app.css").read_text(encoding="utf-8")
    segment=app.split("function comparatorResultHtml(result){",1)[1].split("function renderComparatorRoute()",1)[0]
    assert "comparator-form-cards" in segment
    assert "comparator-h2h-line" in segment
    assert "comparator-prob-meter" in segment
    assert "surface_quality_samples" in segment
    assert ">=3" in segment
    assert "Podporné signály" in segment
    assert "comparator-analytics-note" in segment
    assert "comparator-insight-grid" in css
    assert "@media(max-width:650px)" in css


def test_comparator_search_compacts_unambiguous_initial_name_without_identity_merge():
    app = Path("web/app.js").read_text(encoding="utf-8")
    groups = app.split("function comparatorPlayerGroups(rows)", 1)[1].split("function comparatorAutoPlayer(", 1)[0]
    render = app.split("function comparatorSearchHtml(side)", 1)[1].split("function comparatorResultHtml", 1)[0]
    assert "group.rows.length===1" in groups
    assert "shortGroup.rows.length===1" in groups
    assert "Math.abs(Number(shortGroup.rows[0].rank)-Number(group.rows[0].rank))<=10" in groups
    assert "parents.length!==1" in groups
    assert "parent.shortNameGrouped=true" in groups
    assert "ambiguous_identity:Boolean(first.ambiguous_identity)||display.length>1" in render
    assert "alreadySelected" in render
    assert "disabled aria-disabled=" in render
    assert "data-comparator-expand" not in render



def test_comparator_rejects_same_person_on_both_sides_and_labels_ambiguity():
    app = Path("web/app.js").read_text(encoding="utf-8")
    css = Path("web/blinq-app.css").read_text(encoding="utf-8")
    select = app.split("function comparatorSelectPlayer(side,player)", 1)[1].split(
        "function comparatorSearchHtml", 1
    )[0]
    assert "player.ambiguous_identity" in select
    assert "normalizeComparatorPlayerName(other.name)===normalizeComparatorPlayerName(player.name)" in select
    assert "Tento hráč je už vybraný na druhej strane." in select
    assert "Identitu treba overiť" in app
    assert "comparator-market-bars" in app
    assert "comparator-market-bar-first" in css
    assert "prefers-reduced-motion:reduce" in css


def test_comparator_surface_form_is_distinct_from_overall_form():
    app = Path("web/app.js").read_text(encoding="utf-8")
    css = Path("web/blinq-app.css").read_text(encoding="utf-8")
    segment = app.split("function comparatorResultHtml(result){", 1)[1].split("function renderComparatorRoute()", 1)[0]
    assert 'bar(x.recent_10)' in segment
    assert 'bar(x.surface_recent_10)' in segment
    assert 'form(x.surface_recent_10)' in segment
    assert 'comparator-surface-form' in segment
    assert 'nejde o dôveru v predikciu' in segment
    assert '.comparator-surface-form .comparator-win-meter' in css


def test_comparator_surface_trend_uses_only_recorded_surface_results():
    app = Path("web/app.js").read_text(encoding="utf-8")
    css = Path("web/blinq-app.css").read_text(encoding="utf-8")
    runtime = Path("api/tbt/services/comparator_runtime.py").read_text(encoding="utf-8")
    segment = app.split("function comparatorResultHtml(result){", 1)[1].split("function renderComparatorRoute()", 1)[0]
    assert 'surface_recent_results' in segment
    assert "rows.slice(i,i+5)" in segment
    assert "rows.slice(-5)" in segment
    assert "rows.length<5" in segment
    assert "surfaceTrend(x)" in segment
    assert "comparator-trend-line" in segment
    assert "not equally spaced calendar time" in segment
    assert "Pokrytie vzoriek, nie spoľahlivosť modelu" in segment
    assert "surface_quality_samples?.serve" in segment
    assert "break_point_save?.matches" in segment
    assert ".comparator-trend-line" in css
    assert ".comparator-evidence-badge.thin" in css
    assert "for row in surface_all[-20:]" in runtime
    assert '"played_at": row.played_at.isoformat()' in runtime
