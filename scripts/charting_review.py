"""Non-commercial Match Charting Project review. No production writer."""
import argparse
import csv
from collections import Counter, defaultdict
from datetime import timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import zipfile

import pyarrow as pa
import pyarrow.parquet as pq

import link_offline_serve_return as link
from import_offline_linked_serve_return import ALLOWED, COUNT_FIELDS, _signature
from tbt.data.history_snapshot import _provider_event_id, load_manifest, partition_path

HOLD = {"attacking_points_rate", "unforced_error_rate"}
DETAIL = link.RICH_CHARTING_FIELDS - HOLD
RATES = {"first_serve_win", "second_serve_win", "service_points_won", "return_points_won"}


def reconcile(old, incoming):
    """Compare every supported overlap. Unknown formulas are isolated by field."""
    adds, differences, held, conflicts = {}, {}, {}, []
    for key, value in sorted(incoming.items()):
        if key not in ALLOWED:
            raise ValueError("Unexpected charting field")
        field = key[3:]
        prior = old.get(key)
        count = field in COUNT_FIELDS
        values = [value] if prior is None else [prior, value]
        if any(isinstance(v, bool) or not isinstance(v, (int, float))
               or not (0 <= v < float("inf") and float(v).is_integer() if count else 0 <= v <= 1)
               for v in values):
            conflicts.append(key)
            continue
        if prior is not None:
            diff = abs(Decimal(str(value)) - Decimal(str(prior)))
            differences[key] = float(diff)
        if field in HOLD:
            held[key] = value
        elif prior is None:
            if field in DETAIL:
                adds[key] = value
        else:
            limit = Decimal(1 if count else "0.02" if field in RATES else "1e-6")
            if diff > limit:
                conflicts.append(key)
    return ({} if conflicts else adds), differences, held, conflicts


def inventory(directory):
    """Check all bytes and exclude ID collisions even across year boundaries."""
    years = load_manifest(directory)["years"]
    ids, providers, blocked = set(), {}, set()
    for year, meta in years.items():
        path = partition_path(directory, int(year))
        if sha256(path.read_bytes()).hexdigest() != meta["sha256"]:
            raise ValueError(f"CDB digest mismatch {year}")
        table = pq.read_table(path, columns=["match_id", "provider_context_json"])
        if table.num_rows != meta["rows"]:
            raise ValueError(f"CDB count mismatch {year}")
        for mid, raw in zip(*[c.to_pylist() for c in table.columns]):
            if not mid or mid in ids:
                raise ValueError("Missing or repeated canonical ID")
            ids.add(mid)
            provider = _provider_event_id(SimpleNamespace(provider_payload=json.loads(raw or "{}")))
            if provider and providers.setdefault(provider, mid) != mid:
                blocked.update((mid, providers[provider]))
    return sorted(map(int, years)), blocked


def compare(sources, index, mode, commit, review):
    totals = Counter(dict(source_rows=len(sources), linked=0, rejected=0, conflicts=0,
                          ready=0, fields=0, newly_quality_ready=0))
    fields, groups, rows = Counter(), defaultdict(list), []
    for source in sources:
        candidates = index.get((source.tour, source.event_date, source.pair_key), [])
        options = []
        reasons = []
        for match in candidates:
            kwargs = {} if mode == "legacy" else {"charting_mode": mode}
            score, evidence, accepted = link._candidate_score(source, match, **kwargs)
            reasons.extend(evidence)
            if accepted:
                options.append((match, evidence))
        if len(options) != 1:
            totals["rejected"] += 1
            if mode == "strict":
                reason = ("ambiguous" if options else "no_pair" if not candidates else
                          "event" if "tournament_mismatch" in reasons else "other_evidence")
                totals["rejected_" + reason] += 1
            if review is not None:
                review.append(dict(source_id=source.source_match_id, reason="ambiguous" if options
                                   else "identity", evidence=reasons))
            continue
        match, evidence = options[0]
        groups[str(match.match_id)].append((source, match, evidence))
    for mid, group in groups.items():
        if len(group) != 1:
            totals["rejected"] += len(group)
            if review is not None:
                review.append(dict(match_id=mid, reason="duplicate_source"))
            continue
        source, match, evidence = group[0]
        incoming, mapping = link._orientation(source, match)
        totals["linked"] += 1
        old = dict(match.stats or {})
        if mode == "strict":
            adds, differences, held, conflicts = reconcile(old, incoming)
            totals["held_formula_fields"] += len(held)
            if review is not None and (held or conflicts):
                review.append(dict(match_id=mid, source_id=source.source_match_id,
                                   unverified_formula=held, conflicts=conflicts, differences=differences))
        else:
            adds, conflicts, _, _ = link._reconcile_linked_fields(old, [
                dict(source=source.source, source_match_id=source.source_match_id, stats=incoming)])
        if conflicts:
            totals["conflicts"] += 1
        if not adds:
            continue
        if mode == "strict" and any(
            key[3:] in DETAIL and delta > 0 for key, delta in differences.items()
        ):
            totals["ready_due_to_rounding"] += 1
        totals["ready"] += 1
        totals["fields"] += len(adds)
        fields.update(adds.keys())
        totals["newly_quality_ready"] += int(not link._quality_ready(old) and link._quality_ready(old | adds))
        if review is not None:
            rows.append(dict(schema=1, import_ready=True, match_id=mid, canonical=_signature(match),
                             incoming_stats=adds, provenance=[dict(
                                 source="JeffSackmann/tennis_MatchChartingProject", commit=commit,
                                 source_match_id=source.source_match_id, mapping=mapping, evidence=evidence,
                                 winner=source.winner, winner_first_sets=source.chart_score,
                                 method="charting_details_null_only_v1", fields=sorted(adds),
                                 absolute_overlap_deltas=differences)]))
    return dict(totals, by_field=dict(fields)), rows


def save(path, data):
    with path.open("xb") as file:
        file.write(data)
    path.chmod(0o400)
    return sha256(path.read_bytes()).hexdigest()


def jsonl(rows):
    return "".join(json.dumps(row, sort_keys=True, allow_nan=False) + "\n" for row in rows).encode()


def process_year(directory, year, blocked, inputs, out):
    # The exact writer holds several copies. Isolate *all* candidate pairs
    # (including competing fixtures) before decoding the large stats columns.
    pairs = {s.pair_key for _, _, groups in inputs.values() for s in groups[year]}
    path = partition_path(directory, year)
    metadata = load_manifest(directory)["years"][str(year)]
    with TemporaryDirectory(prefix="mcp-pairs-") as temp:
        scratch = Path(temp)
        target = partition_path(scratch, year)
        reader = pq.ParquetFile(path)
        count = 0
        with pq.ParquetWriter(target, reader.schema_arrow) as writer:
            for batch in reader.iter_batches(batch_size=4096):
                names = zip(batch.column("player1_name").to_pylist(), batch.column("player2_name").to_pylist())
                mask = [tuple(sorted(map(link._norm_name, pair))) in pairs for pair in names]
                if any(mask):
                    writer.write_batch(batch.filter(pa.array(mask)))
                    count += sum(mask)
        if sha256(path.read_bytes()).hexdigest() != metadata["sha256"]:
            raise ValueError("Source changed during candidate extraction")
        meta = dict(metadata, rows=count, bytes=target.stat().st_size,
                    sha256=sha256(target.read_bytes()).hexdigest())
        (scratch / "history_manifest.json").write_text(json.dumps({"years": {str(year): meta}}))
        result = compare_year(scratch, year, blocked, inputs, out)
        result["cdb_rows"] = metadata["rows"]
        result["pair_candidates"] = count
        return result


def compare_year(directory, year, blocked, inputs, out):
    from charting_replay import verify
    matches = link.load_partitions(directory, years=[year])
    index = defaultdict(list)
    for m in matches:
        if str(m.match_id) in blocked:
            continue
        pair = tuple(sorted(map(link._norm_name, (m.player1_name, m.player2_name))))
        index[str(m.tour).lower(), m.scheduled_at.astimezone(timezone.utc).date(), pair].append(m)
    result, review = {}, []
    for name, (commit, mode, sources) in inputs.items():
        result[name], rows = compare(sources[year], index, mode, commit,
                                     review if name == "new_strict" else None)
        if name == "new_strict":
            data = jsonl(rows)
            digest = save(out / f"{year}.jsonl", data)
            result["stage_sha256"] = digest
            result["review_sha256"] = save(out / f"{year}.review.jsonl", jsonl(review))
            stage = (out / f"{year}.jsonl").read_bytes()
            if sha256(stage).hexdigest() != digest:
                raise ValueError("Stage changed")
            result["guard"] = verify(directory, year, matches, [json.loads(r) for r in stage.splitlines()])
    return result


def run(directory, cache, out):
    from charting_bundle import OLD_SHA, SHA, bundle
    out.mkdir(parents=True, exist_ok=False)
    manifest = directory / "history_manifest.json"
    baseline = sha256(manifest.read_bytes()).hexdigest()
    inputs, counts = {}, {}
    for label, commit in (("old", OLD_SHA), ("new", SHA)):
        path = bundle(cache, commit)
        with zipfile.ZipFile(path) as archive:
            count = raw_count = 0
            for code in "mw":
                with archive.open(f"charting-{code}-matches.csv") as raw:
                    raw_count += sum(1 for _ in csv.reader(line.decode("utf-8-sig", "replace") for line in raw)) - 1
                    raw.seek(0)
                    count += len(link._charting_match_metadata(raw))
        counts[label] = dict(commit=commit, index_rows=count, csv_rows=raw_count)
        save(out / (commit + ".json"), path.with_suffix(".json").read_bytes())
        for mode in ("legacy", "strict"):
            sources = defaultdict(list)
            for row in link._charting_rows(str(path), strict=mode == "strict"):
                sources[row.event_date.year].append(row)
            inputs[label + "_" + mode] = (commit, mode, sources)
            if mode == "legacy":
                inputs[label + "_aliases"] = (commit, "aliases", sources)
                counts[label]["parsed"] = sum(map(len, sources.values()))
            print(label, mode, counts[label], flush=True)
    years, blocked = inventory(directory)
    report = dict(cdb_manifest_sha256=baseline, sources=counts, excluded_ids=len(blocked),
                  mode="dry-run", years={})
    for year in reversed(years):
        if any(groups.get(year) for _, _, groups in inputs.values()):
            result = process_year(directory, year, blocked, inputs, out)
            report["years"][year] = result
            print(year, result["new_strict"]["ready"], flush=True)
    if sha256(manifest.read_bytes()).hexdigest() != baseline:
        raise ValueError("CDB manifest changed")
    for start in (min(years), 2021):
        summary = {}
        for name in inputs:
            values = Counter()
            for year, result in report["years"].items():
                if start <= year <= max(years):
                    values.update({k: v for k, v in result[name].items() if k != "by_field"})
            summary[name] = dict(values)
        guard = Counter()
        for year, result in report["years"].items():
            if year >= start:
                guard.update(result["guard"])
        if guard["added_values"] != summary["new_strict"]["fields"]:
            raise ValueError("Readback delta mismatch")
        summary["guard"] = dict(guard)
        report[f"{start}-{max(years)}"] = summary
    save(out / "report.json", json.dumps(report, indent=2, sort_keys=True).encode())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for arg in ("history", "cache", "out"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--exact-stats-only", action="store_true", required=True)
    args = parser.parse_args()
    run(args.history, args.cache, args.out)
