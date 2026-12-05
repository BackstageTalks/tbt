"""Generate NULL-only restore input for stats lost in the 24.11 dedup.

Source: verified prewrite partitions (pre). Target keepers: given CDB dir.
Orientation by exact player ids, else normalized names; ambiguous -> skip.
Only importer-ALLOWED + score fields; a field is offered only if its whole conflict_family is
absent on the keeper (never mixes families). Output: staged-stats input rows.
"""
import gzip, json, sys, unicodedata
from collections import Counter
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "api"), str(ROOT / "scripts")]
from tbt.data.history_snapshot import load_partitions
from import_offline_linked_serve_return import ALLOWED as _A
from offline_exact_cdb_write import SCORE_FIELDS
ALLOWED = set(_A) | set(SCORE_FIELDS)
from tbt.services.statistics_enrichment import conflict_family

# usage: PRE_DIR POST_DIR OUT.jsonl.gz DEDUP_STAGE.jsonl
PRE, POST, OUT, STAGE = (Path(a) for a in sys.argv[1:5])
stage = [json.loads(l) for l in open(STAGE) if l.strip()]
norm = lambda s: " ".join(unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower().split())
swap = lambda k: ("p2" + k[2:]) if k.startswith("p1_") else ("p1" + k[2:]) if k.startswith("p2_") else k
c, fields, rows = Counter(), Counter(), []
for y in sorted({s["utc_year"] for s in stage}):
    pre = {str(m.match_id): m for m in load_partitions(PRE, years=[y])}
    post = {str(m.match_id): m for m in load_partitions(POST, years=[y])}
    adds_by_keeper = {}
    for s in stage:
        if s["utc_year"] != y: continue
        r, k = pre.get(s["remove_id"]), post.get(s["keep_id"])
        if r is None or k is None: c["missing_row"] += 1; continue
        ids_r, ids_k = (str(r.player1_id), str(r.player2_id)), (str(k.player1_id), str(k.player2_id))
        nm_r, nm_k = (norm(r.player1_name), norm(r.player2_name)), (norm(k.player1_name), norm(k.player2_name))
        if ids_r == ids_k or nm_r == nm_k: flip = False
        elif ids_r == ids_k[::-1] or nm_r == nm_k[::-1]: flip = True
        else: c["orientation_unproven"] += 1; continue
        if nm_r[0] == nm_r[1]: c["orientation_unproven"] += 1; continue
        kept = {kk for kk, v in (k.stats or {}).items() if v is not None}
        src = {(swap(kk) if flip else kk): v for kk, v in (r.stats or {}).items() if v is not None}
        offer = {}
        for kk, v in src.items():
            if kk not in ALLOWED or kk in kept: continue
            if conflict_family(kk) & kept: c["family_partial_on_keeper"] += 1; continue
            offer[kk] = v
        if not offer: c["nothing_to_restore"] += 1; continue
        prev = adds_by_keeper.get(s["keep_id"])
        if prev is not None:
            if any(prev.get(kk, v) != v for kk, v in offer.items()):
                c["keeper_conflicting_sources"] += 1; adds_by_keeper[s["keep_id"]] = None; continue
            prev.update(offer)
        else:
            adds_by_keeper[s["keep_id"]] = offer
        c["flipped"] += flip
    for kid, offer in adds_by_keeper.items():
        if not offer: continue
        rows.append({"match_id": kid, "stats": offer}); fields.update(offer.keys())
    c[f"year_{y}_matches"] = sum(1 for r in rows if r["match_id"] in adds_by_keeper)
c["matches"] = len(rows); c["values"] = sum(len(r["stats"]) for r in rows)
with gzip.open(OUT, "wt") as fp:
    for r in sorted(rows, key=lambda r: r["match_id"]): fp.write(json.dumps(r, sort_keys=True) + "\n")
print(json.dumps(dict(c), indent=1)); print(sorted(fields))
