"""Tennisapi1 2026 edition IDs (including qualifiers), never match by city."""
import json

EDITIONS = {
    "ATP Grand Slam": [172867, 172869, 185226, 185245, 189196, 189477, 189517, 196855, 196861],
    "Masters 1000": [151327, 153066, 153939, 154099, 176052, 176330, 176918, 177305, 179703, 180113, 193993, 194410, 194944, 195491, 202664, 203235, 206962, 207406],
    "ATP 500": [144686, 144692, 154617, 160270, 174441, 174448, 174776, 174790, 174950, 174961, 175218, 175238, 175425, 175428, 175606, 175693, 180647, 180923, 187900, 187929, 188240, 188246, 193100, 193416, 201982, 201984, 202261, 202266, 205937, 205940, 206407, 206410],
    "ATP 250": [162492, 162675, 166485, 172095, 172106, 172260, 172413, 172584, 172587, 172699, 172844, 174037, 174285, 174444, 174792, 174955, 175251, 175431, 175694, 179134, 179141, 179266, 179371, 179387, 179394, 187096, 187102, 187431, 188705, 188714, 189073, 189079, 191001, 191006, 191009, 191487, 191491, 191598, 191829, 191831, 192456, 192463, 192943, 193436, 196267, 196738, 200418, 200433, 201259, 201260, 204922, 204925, 204930, 205249, 205264, 205424, 207950, 208275],
    "WTA Grand Slam": [172865, 172870, 185228, 185246, 189254, 189480, 196857, 196860],
    "WTA 1000": [174512, 174572, 174984, 175077, 176097, 176285, 176956, 177182, 181294, 181790, 183033, 183487, 194018, 194398, 194955, 195492, 201987, 202267, 203713, 204045],
    "WTA 500": [172128, 172137, 172620, 172722, 174040, 174208, 175447, 175679, 179254, 179366, 180019, 180198, 180683, 180935, 184811, 184963, 187125, 187453, 187888, 188215, 188723, 189052, 192957, 193397, 196308, 196737, 199536, 199738, 200442, 200850, 205055, 205164, 205926, 206275],
    "WTA 250": [191036, 191459,172132, 172233, 172612, 172724, 174028, 174035, 174227, 174229, 175451, 175662, 179256, 179368, 180692, 180936, 184818, 184987, 187111, 187450, 187924, 188231, 188716, 189070, 191033, 191591, 191843, 191854, 192434, 192522, 192964, 193399, 199531, 199700, 200445, 200847, 205063, 205163, 205922, 206289, 206948, 206949, 207265, 207372],
}

# Stable tennisapi1 uniqueTournament IDs (same every season), derived from the
# verified 2026 EDITIONS on history-2026.parquet sha c35fcde9; 111 IDs, 0 conflicts.
UNIQUE = {
    'ATP 250': [2362, 2369, 2382, 2383, 2387, 2409, 2413, 2416, 2421, 2426, 2431, 2437, 2439, 2481, 2483, 2498, 2501, 2506, 2523, 2531, 2541, 6794, 9402, 14522, 14548, 21817, 23614, 23849, 30070],
    'ATP 500': [2366, 2368, 2389, 2405, 2406, 2407, 2420, 2428, 2433, 2435, 2436, 2444, 2491, 2493, 2494, 18377],
    'ATP Grand Slam': [2361, 2363, 2449, 2480],
    'Masters 1000': [2373, 2374, 2390, 2391, 2404, 2430, 2487, 2488, 2519],
    'WTA 1000': [2548, 2557, 2569, 2587, 2607, 2612, 2615, 2619, 2666, 2693],
    'WTA 250': [2554, 2560, 2567, 2570, 2575, 2578, 2579, 2592, 2594, 2596, 2604, 2682, 2689, 15957, 16922, 16941, 19246, 20016, 22265, 22980, 29211, 35974],
    'WTA 500': [2549, 2562, 2582, 2583, 2591, 2622, 2644, 2653, 3233, 14504, 14506, 16520, 16559, 19976, 21145, 24724, 27064],
    'WTA Grand Slam': [2571, 2577, 2600, 2601],
}

UNKNOWN = "unclassified"
TIERS = (*EDITIONS, "Challenger", "ITF-M", "WTA 125", "ITF-W", "doubles")
BY_ID = {str(i): tier for tier, ids in EDITIONS.items() for i in ids}
BY_UNIQUE = {str(i): tier for tier, ids in UNIQUE.items() for i in ids}
LEVELS = {t.lower(): t for t in TIERS}
LEVELS.update({"itf men": "ITF-M", "itf women": "ITF-W",
               "atp masters 1000": "Masters 1000"})


def tier_of(row):
    ctx = row.get("provider_context_json") or {}
    if isinstance(ctx, str):
        try:
            ctx = json.loads(ctx)
        except ValueError:
            ctx = {}
    if not isinstance(ctx, dict):
        ctx = {}
    tournament = ctx.get("tournament") or row.get("tournament")
    tournament = tournament if isinstance(tournament, dict) else {}
    level = str(row.get("tournament_level") or ctx.get("_tbt_source_category_name") or "").strip().lower()
    if (row.get("prediction_family") == "doubles" or row.get("is_doubles") is True or row.get("doubles") is True
            or "doubles" in f"{level} {tournament.get('name', row.get('tournament'))}".lower()
            or any((ctx.get(k) or {}).get("type") == 2 for k in ("homeTeam", "awayTeam")
                   if isinstance(ctx.get(k), dict))):
        return "doubles"
    tours = {v for v in (str(row.get("tour")).upper(), level.upper(),
                         {"3": "ATP", "6": "WTA"}.get(str(ctx.get("_tbt_source_category_id"))))
             if v in ("ATP", "WTA")}
    if len(tours) > 1:
        return UNKNOWN
    tour = next(iter(tours), "")
    if level == "grand slam" and tour:
        level = tour.lower() + " grand slam"
    if level == "itf futures" and tour == "ATP":
        level = "itf-m"
    ids = {str(i) for i in (row.get("tournament_id"), tournament.get("id")) if i}
    if len(ids) > 1:
        return UNKNOWN
    unique = (tournament.get("uniqueTournament") or {}).get("id")
    # Exact edition first; stable uniqueTournament covers future seasons (no yearly upkeep).
    mapped = BY_ID.get(next(iter(ids), "")) or BY_UNIQUE.get(str(unique or ""))
    explicit = LEVELS.get(level)
    if mapped and explicit and mapped != explicit:
        return UNKNOWN
    tier = explicit or (mapped if level in ("", "atp", "wta") else None)
    if not tier or (tour and (tier.startswith("WTA") or tier == "ITF-W") != (tour == "WTA")):
        return UNKNOWN
    return tier
