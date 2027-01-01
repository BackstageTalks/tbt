# Shared AllSports account budget (research draft, OFF)

This core is proposed follow-on to TTBT2 #46, not a replacement of the currently
scheduled TT collector. No route, cron, configuration, migration, collector,
API calls or production storage write is included.

## Account proof and routing

AllSports host only: `allsportsapi2.p.rapidapi.com`. This is not the fixed UTC
TennisAPI quota, Matchstat, REcodeX or Pulse. Existing shared Azure table control
plane can host a *separate* partition `allsportsapi2-v1`; one row per verified
underlying provider subscription, not per sport, repo or alias. Owner's nine
approved accounts are the maximum, not evidence that every alias has an
independent quota. Before any activation, establish exact provider subscription
identity and verified limit/remaining/reset per account, and a private registry
mapping repo+alias to slot and HMAC-SHA256(host NUL key, dedicated shared pepper).
If multiple credentials belong to one provider subscription they map to one
slot; repeated identical credentials cannot map to distinct slots. HMAC proof
must be produced from the actual key used by the caller and checked by the
central service; credentials, pepper, and fingerprints never enter logs.
No inference from alias text, no public registry, no fallback on missing keys.
Registry provisioning and migration are separately reviewed operations.

## Transaction

A future authenticated internal POST reservation route must use only central
storage and central clock (not caller time), with dedicated authorization and
scope per repo. No GET or retry creates spend. Reserve exactly one physical
provider attempt, with random server nonce persisted under ETag CAS before
any call. A row is observed or pending/held. Pending blocks all repos on that
account, across midnight, until its exact receipt or separate audited provider
reconciliation. Missing rows, malformed store, read/write uncertainty deny;
only unambiguous CAS conflict is retried and all guards are reevaluated.
No automatic row creation. A trusted migration must seed observed rows from
fresh provider evidence after old collectors are stopped and in-flight work
has finished. Unknown/pending evidence remains held; do not mark it fresh by
reset alone.

Same window requires decreasing remaining and consistent reset timestamp;
reserve stops at five remaining (historical 95/100 internal cap, provider
hard 100). A 120-second boundary guard avoids spanning the reset. A previously
observed, now expired, window permits exactly one new meaningful attempt,
then requires actual limit=100, remaining<=99, newer provider reset header.
No local UTC reset grants quota. Duplicate receipt rejected, unknown
transport/provider failure freezes slot, and caller stops the run on
authorization/rate/uncertain errors (no other-key fallback). Reserve timeout
never replays and cannot authorize a provider request. No refund of a lost
reservation. The observed headroom includes usage elsewhere on that same
subscription; only truly coordinated callers can make a no-overage guarantee.

## Integration and migration acceptance

1. Independently review this code and #46. Tonight TT/2024–25 collector belongs
   to Claude and is untouched. No parallel HB or tennis AllSports spend.
2. Before route draft, verify real Azure storage CAS and endpoint authorization
   in synthetic test account, fixed allowlisted host, timeout semantics,
   no credentials in request/log, exact registry account IDs and provider
   current header readings. Default-OFF endpoint and clients; disabled or
   unavailable guard must stop the provider request, not fall back locally.
3. Build central client adapter in TTBT2 and HBT2 (later tbt only if needed);
   reserve before every attempt, no retry/redirect, finalize once with measured
   headers, use exact nonce and authenticated origin, do not release pending
   on error. Keep local date/file provenance and no duplicate provider events.
4. Stop legacy AllSports collectors across all repos/readers, verify all in-flight
   requests and migration evidence, then separately seek owner approval for
   exact route, adapters, binding registry, caps and activation order. Never
   have old local quota and central quota active simultaneously. Source
   credentials remain provider-specific; no shared fallback or paid calls.
5. Verify central provider-account windows against actual headers and private
   receipts before proposing simultaneous TT/HB operation. Never claim fully
   coordinated quota before this gate.

The code's store is an injected Azure Table client using exact ETag
IfNotModified matching. Unit tests use a synthetic table and prove cross-repo
account convergence, race denial, timeout ambiguity, rollover hold, malformed
headers and default-OFF. They are NOT an Azure live transport or provider test.
