"""Independent remote readback of the scheduled collector's exact output."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from collections import Counter


def verify_added_fields(rows, expected, *, field_counts=None, tour_field_counts=None):
    seen = set()
    count = 0
    for row in rows:
        mid = str(row.match_id)
        if mid not in expected:
            continue
        if mid in seen:
            raise ValueError("Duplicate persisted match identity")
        seen.add(mid)
        for key, value in expected[mid].items():
            if (row.stats or {}).get(key) != value:
                raise ValueError("Missing or changed persisted statistic")
            count += 1
            if field_counts is not None:
                field_counts[key] += 1
            if tour_field_counts is not None:
                tour_field_counts[(str(row.tour).lower(), key)] += 1
    if seen != set(expected):
        raise ValueError("Missing persisted enriched matches")
    return count


def verify_per_set_markers(rows, expected):
    """Strict source-native post-match marker readback, independent of stats."""
    found = set()
    for row in rows:
        mid = str(row.match_id)
        if mid not in expected:
            continue
        if mid in found:
            raise ValueError("Duplicate persisted per-set match identity")
        found.add(mid)
        marker = (row.provider_payload or {}).get("_tbt_statistics_by_set")
        if marker != expected[mid]:
            raise ValueError("Missing or modified per-set TennisApi statistics")
        if marker.get("scope") != "post_match_only" or marker.get("orientation") != "provider_home_away":
            raise ValueError("Unsafe per-set scope/orientation")
    if found != set(expected):
        raise ValueError("Missing persisted per-set matches")
    return len(found)


def main():
    from _bootstrap import ROOT  # noqa: F401
    from tbt.data.history_snapshot import load_snapshot
    ap = argparse.ArgumentParser()
    ap.add_argument('--data-repository', required=True)
    ap.add_argument('--history-dir', default='.cache/tbt/history')
    args = ap.parse_args()
    root = Path(args.history_dir)
    expected = json.loads((root/'statistics_expected.json').read_text())
    names = [f'history-{int(y):04d}.parquet' for y in expected['years']]
    proof = {}
    with tempfile.TemporaryDirectory() as directory:
        remote = Path(directory)
        for name in names + ['_tbt_bundle_manifest.json']:
            subprocess.run(['gh','release','download','tbt-data-v1','--repo',args.data_repository,
                            '--pattern',name,'--dir',str(remote)], check=True)
        manifest = json.loads((remote/'_tbt_bundle_manifest.json').read_text())['files']
        count = 0
        field_counts = Counter()
        tour_field_counts = Counter()
        remaining = dict(expected['added_fields'])
        remaining_sets = dict(expected.get('per_set_markers') or {})
        set_count = 0
        for name in names:
            digest = hashlib.sha256((remote/name).read_bytes()).hexdigest()
            if digest != hashlib.sha256((root/name).read_bytes()).hexdigest() or digest != manifest[name]['sha256']:
                raise ValueError('Persisted partition differs from collected output or manifest')
            rows = load_snapshot(remote/name)
            ids = {str(row.match_id) for row in rows}
            subset = {mid: remaining[mid] for mid in ids & remaining.keys()}
            if os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
                from tbt.services.cdb_fill_fields import null_additions
                for row in rows:
                    planned = subset.get(str(row.match_id))
                    if planned and null_additions(row.stats or {}, planned) != ({}, set()):
                        raise ValueError("Repeated persisted NULL-only delta is nonzero or conflicting")
            count += verify_added_fields(rows, subset, field_counts=field_counts,
                                         tour_field_counts=tour_field_counts)
            set_subset = {mid: remaining_sets[mid] for mid in ids & remaining_sets.keys()}
            set_count += verify_per_set_markers(rows, set_subset)
            for mid in set_subset:
                del remaining_sets[mid]
            for mid in subset:
                del remaining[mid]
            proof[name] = digest
        if remaining:
            raise ValueError('Missing enriched matches in persisted partitions')
        if remaining_sets:
            raise ValueError('Missing newly persisted per-set evidence')
    collection = json.loads((root/'download_report.json').read_text())
    if count != collection.get('statistics_data_value', {}).get('new_statistic_values', 0):
        raise ValueError('Collector field count differs from independent readback')
    report = {'status':'VERIFIED' if count else 'VERIFIED_NO_NEW_FIELDS',
              'persisted_enriched_matches':len(expected['added_fields']),
              'persisted_new_statistic_values':count, 'persisted_new_per_set_matches':set_count,
              'persisted_new_values_by_field':dict(sorted(field_counts.items())),
              'persisted_new_values_by_tour':{
                  tour: {field: value for (family, field), value in sorted(tour_field_counts.items())
                         if family == tour}
                  for tour in sorted({family for family, _ in tour_field_counts})
              },
              'partition_sha256':proof,
              'note':'Exact remote/local partition hashes and all proposed new fields verified; no accuracy claim.'}
    if os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
        report["repeat_new_values"] = 0
    (root/'statistics_readback.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report))


if __name__ == '__main__':
    main()
