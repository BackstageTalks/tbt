## Automatic CDB fill · distinguish the ITF daily limit
The authenticated reservation endpoint returns one allowlisted reason for auto ITF daily denials. The client preserves HTTP 429 stop behavior and the private collector records the ITF stop. No schedule, reservations, quotas, queue ordering or provider selection changed. A previous server may still produce the generic stop.
161 offline tests passed including an authenticated mock round trip, remaining non-ITF capacity and unknown responses. No paid calls. Revert this commit to restore the generic denial.
