## #2440 · Advisory budget reporting
The CDB collector records an unavailable diagnostic when the optional reporter fails or emits malformed output. The mandatory budget fetch, balance validation, per-call gates and verified readback remain fail-closed. No schedule or limits changed.
Offline tests passed for failed and malformed diagnostics, invalid balances, normal output and downstream summary preservation. 149 tests passed including the wider budget, hourly, fill, quota and badge tests. The warning can reduce diagnostic detail. Revert this commit to restore the previous reporting path.
