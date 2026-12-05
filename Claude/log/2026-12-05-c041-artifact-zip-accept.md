# C-041: correct Accept header for the Actions artifact ZIP

- Run 47523031068 (with #2124 diagnostics) stopped at `phase=source_download http_status=415`. The Actions `/artifacts/{id}/zip` endpoint rejects `Accept: application/octet-stream` (415) and answers `application/vnd.github+json` with the 302 to the signed blob. Verified directly against artifact 14800780568: 415 vs 302.
- Fix: `download()` takes an `accept` argument; the source artifact uses the JSON media type. Release-asset readback keeps octet-stream. Redirect allowlist unchanged.
- Tests: test_archive_c041_bulk_odds 40 passed; 10 fail without the fix (the fake source asserts the JSON media type).
- Rollback: revert. The public original artifact stays untouched until a verified private copy exists.
