# Check private archive capacity before paid captures

Odds run 50760695572 left a reservation without a board. Matchstat run
50760315133 reported GitHub user rate exhaustion in the same minute.
The odds error omitted the response status, so its specific cause is inferred.

Use the archive credential for a fresh GitHub core quota check. Require 34
remaining before reservation, including allowance for the offer and marker,
and 16 before the board and each delayed group for create/readback and usage.
Only explicit HTTP 404 permits a new marker. Retain the immutable marker and
exact blob readback. Never replay a paid capture from an incomplete slot.

44 offline odds, timed and receipt tests passed, including 26 in the workflow
unittest suite. No live calls. The quota check cannot reserve shared capacity.
Other jobs can still consume it. A blocked or stale reading stops collection
and may leave a reserved slot. Check the next natural capture and archive
readback after deployment. Revert this patch to restore the previous checks.
