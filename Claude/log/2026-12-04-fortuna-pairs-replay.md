# Replay Fortuna morning captures offline

Run from the tbt checkout on this PR with a local, read-only tbt-data checkout.
The four filenames and SHA-256 values below are from the natural morning captures' archive proof. Verify the whole-file digests first.

```bash
export FORTUNA_ARCHIVE=/absolute/path/to/tbt-data/research/fortuna-aces
(
  cd "$FORTUNA_ARCHIVE" || exit 1
  sha256sum --check <<'HASHES'
e7d60089257f90a50dd05f38f5a6c6b6d5a33c74f423d23a7ac31756660c6ee0  2026-12-01/fortuna-20261201032017028378Z-46567161977-1.json
5119bf638d8f689395bb68cf3d2734388d1f5aae06609c4084586efb60f4512c  2026-12-02/fortuna-20261202031551703815Z-46801204806-1.json
3adec22be7b5b09a38be595e5315728860aaee3262c5e6d84f523013be20558e  2026-12-03/fortuna-20261203031907151324Z-47026220575-1.json
b3dbb927fb9c0936fb8b584ed45c106198b674d33e60d46afb5c6dce3f55f322  2026-12-04/fortuna-20261204031901453842Z-47257780414-1.json
HASHES
) && python scripts/replay_fortuna_pairs.py \
  "$FORTUNA_ARCHIVE"/2026-12-01/fortuna-20261201032017028378Z-46567161977-1.json \
  "$FORTUNA_ARCHIVE"/2026-12-02/fortuna-20261202031551703815Z-46801204806-1.json \
  "$FORTUNA_ARCHIVE"/2026-12-03/fortuna-20261203031907151324Z-47026220575-1.json \
  "$FORTUNA_ARCHIVE"/2026-12-04/fortuna-20261204031901453842Z-47257780414-1.json
```

For 5 December, take the exact path and SHA-256 from the natural morning job's archive read-back, verify that digest, and pass that single file as another input. Evening/manual captures can observe the same candidates and are reported separately.

Expected output is one JSON line per capture. Compare the archived `exact_aces_pairs` with `replayed_pairs`. Each retained event contributes one entry to `replayed_details_by_reason`. A sorted comma-separated key identifies multiple observed failure modes in one event without double counting. Share only the JSON summary. `one_sided` means the HTML had one eligible side in a native market group. It supplies no quote to the model. The replay uses the event observation time; the source does not establish a separate tick time for each button.

The script reads `events_in_target_window[].source_html_gzip_b64`, checks `source_sha256`, and reparses with archived `source_url` and `captured_at`. Missing capture timestamps, bad evidence and started events are separate results. Review `unreplayable_evidence` before using any counts. `detail_requests` counts attempted navigations. Skips, finished/outside-window/started events and recorded detail errors come directly from the report. An error may also be the trigger for skipping later URLs. Some old reports omit fields (printed as null), and rejected pages without saved HTML cannot be reparsed. The market label classification uses the current parser and cannot prove an unrecognized label is physically absent.

Offline tests exercise synthetic HTML for Slovak/English signs, decimal comma/point, player order, incomplete groups, mismatched lines, malformed prices, identity, clock and checksum. This command ran 56 tests in the isolated checkout containing capture, quote and replay test modules:

```bash
python -m unittest discover -s tests -p 'test*fortuna*py'
```

Risk is limited to diagnostic classification. No runtime entry point imports this script. Rollback removes the replay utility, its tests and this note.
