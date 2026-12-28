# Emoji identities and memory

Contract `hapa.emoji-memory/v1`. First Pass / Prototype, 2026-10-04.
Owner: Hapa Second Brain. This is an additive owner CLI over the existing private
database. Emoji Keyboard owns its UI, saved composition records and custom terms.
Unicode owns the upstream catalog; native Hapa sources own their meanings.

## Exact identity

The exact key is `{namespace,text}`. Namespaces are `unicode:emoji`,
`user:emoji-string`, and `hapa:mark`. The identity ID is `emoji:` followed by
lowercase SHA-256 of UTF-8 `namespace + U+0000 + text`. No normalization occurs.
Presentation selectors, skin tones, genders, ZWJ, combining marks and tag
characters are retained. IDs do not contain the catalog version, so a later
catalog adds attributed definition revisions to the same exact identity.

`familyId` hashes the same namespace and text with only FE0E/FE0F removed,
prefixed `family:`. It groups presentation relatives only; it does not merge
identities or claim equivalence across tone/gender/ZWJ families. Unicode entry
IDs/codepoints and source line are retained in definition metadata. Display
names and aliases never allocate more identities. `resolve.matches` exposes
exact-text collisions across namespaces; a Fire mark is distinct from Unicode
Fire and from a composition containing Fire. Agent Loom remains `agent:loom`;
the thread glyph is not another agent identity and grants no memory access.

Saved composition `recordId` and immutable `revisionID` are source assertions,
not carrier identity. Preserve them in `sources` and definition/body metadata.
Two locally named compositions with the same exact text share carrier memory
while retaining their separate composition IDs. A composition edit that changes
text resolves a new carrier identity; do not move the old identity's history.

## Storage and preservation

Three additive tables: `emoji_identities`, `emoji_memory_events`,
`emoji_catalog_imports`. SQL guards refuse UPDATE/DELETE. Every identity receives
a definition event with source, actor, UTC timestamp and revision 1. Notes,
custom terms, definitions and corrections append full revisions. Supersession
references retained event digests in the same identity. It never removes rows.
Read/history verify selected payload hashes and immediate parent links; `verify`
supports the same pages. Walk all pages for full-history verification.

Existing actors/entities use normalized display-name upserts, which cannot
preserve this exact-sequence append-only contract. They remain unchanged, along
with agent_notes, character history, all native agent/Avatar identities and
their access bindings. The owner connection additionally denies INSERT outside
these tables and denies data UPDATE/DELETE. This limits accidental owner-code
writes; it is not a DB-wide barrier against other SQLite clients.

## Trusted adapter invocation

Execute a fixed Python executable with argument array, shell disabled:

```text
python3 -E -s -B /fixed/second-brain/emoji_memory.py ACTION
  --db /fixed/second-brain/hapa_second_brain.db --request -
```

Send one UTF-8 JSON object on stdin. Add `--apply` only for explicit writes.
The owner emits one JSON result and exit 0 on success, exit 1 on typed failure.
It starts no child, thread, network listener, model, background sync or fetch.
There is no new token, ACL, credential, service, grant or startup daemon.
The trusted Electron main bridge must pin executable/script/DB/action, bound one
child at a time, sanitize its environment, own timeout/cleanup, and never accept
arbitrary paths/flags from the renderer. For an optional web adapter retain exact
literal-loopback Host/Origin, first-party sessions and CSRF; never expose this
write interface with wildcard CORS or unauthenticated cross-origin access.

Default request budget: 4 MiB. Default output budget: 16 MiB, checked before
commit. Explicit CLI flags can configure transport budgets. No field or lifetime
history quota; individual operations must fit their configured envelope.
Pages accept 1–200 entries (default 50) with cursors and totals; no hidden cap.
The CLI trusts OS same-user execution. Claimed actors/sources are attribution,
not authenticated human identities. Existing legacy Second Brain routes are not
secured by this new logical scope. The bridge must not claim otherwise.

### Read examples

```json
{"namespace":"user:emoji-string","text":"🔥🪑🪑🪑"}
```

`resolve` returns `identityId,namespace,text,codepoints,familyId,registered,matches`.
It never registers missing entries. `read`, `history`, `verify` accept
`{identityId,afterRevision:0,limit:50}` and return:

```text
{ok,contract,identity,definition,head:{revision,digest},events,total,
 nextAfterRevision,hasMore,verified}
```

`definition` is the latest complete definition EVENT, whose `body` contains
`name,meaning,aliases,metadata?`. It is not a bare name object. Each event retains
`identityId,revision,digest,parentDigest,kind,body,operationId,sources,actor,
createdAt,supersedes,contentPolicy,attribution`.

`list` accepts `{namespace?,afterId?,limit?}` and returns all identities through
pages with `total,nextAfterId,hasMore`. `status` accepts `{}` and exposes per-
namespace totals and reconciled complete import receipts. No view causes writes.

### Explicit writes

`register` creates a user composition or Hapa mark and its first definition:

```json
{
  "namespace":"user:emoji-string","text":"🔥🪑🪑🪑",
  "operationId":"unique-client-operation",
  "definition":{"name":"Campfires","meaning":"User-defined composition","aliases":[],
    "metadata":{"localCompositionId":"string-uuid","localRevisionId":"revision-uuid"}},
  "sources":[{"owner":"hapa-emoji-keyboard","id":"string-uuid","revision":"revision-uuid"}],
  "actor":{"actorId":"local-operator","instanceId":"keyboard-session-uuid"}
}
```

If the exact identity already exists, read it and append the local composition
assertion with its distinct source ID. Unicode registration/definition revision
is restricted to the verified importer; user labels use custom-terms events.

`append` requires `{identityId,operationId,expectedRevision,expectedDigest,kind,
body,sources,actor,supersedes?}`. Allowed kinds: `note`, `definition`,
`custom-terms`, `correction`, `source-assertion`. A definition body follows the
shape above. A custom-terms body is `{terms:["term"],reason?,localRevisionId?,
localCompositionId?}`. Other bodies are strings or inert JSON objects.
All sources require `owner,id,revision`; optional original URI, digest and
metadata are retained without fetching or execution. Use explicit `unversioned`
when no source revision exists. Caller text is always untrusted inert data.

Writes return `{ok,contract,identityId,event,head,idempotent,applied}`. Exact
operation retries return the originally committed event plus current head even
after later revisions. Reusing the operation ID with changed payload refuses.
Persist the immutable pending request before dispatch; after an uncertain
failure reconcile/read or retry that exact request. A fresh operation ID can
duplicate an uncertain write. Never automatically alter a conflicted request.

Errors are `{ok:false,contract,error,details}`. Important codes:
`identity_not_registered`, `identity_already_registered`, `revision_conflict`
(last two include current identity/head), `operation_id_reused_with_changed_payload`,
`storage_unavailable`, `existing_owner_database_required`,
`immutable_guard_missing_or_changed`, `request_transport_limit`,
`output_transport_limit`. Unavailable storage is not an empty memory space.
UI states should distinguish loading, unlinked, offline, pending/uncertain,
conflict, and confirmed saved. Viewing/searching/copying never schedules a write.

## Complete import

`emoji_catalog_import.py --snapshot DIR --db DB --actor-id ACTOR --instance-id
INSTANCE [--apply]` validates an immutable snapshot before writing. Snapshot
contains `catalog.json`, `hapa-events.json`, `hapa-marks.json`, verified user
definitions and all five raw Unicode source/license files. Every file is pinned
by SHA-256 and byte count in `snapshot-manifest.json`. Keep private snapshots
and runtime receipts outside Git.

The importer checks all 5,244 Emoji 18.0 test rows, 742 standardized presentation
rows (535 new forms), the complete union of 5,779 exact forms, and equality of
the 3,972 fully-qualified/component forms with the two expanded official RGI
files. No entry sampling or catalog cap. Source URLs, hashes, lines, catalog
version and original Hapa assertions survive in each definition.

Each entry is an independent atomic commit with a deterministic import operation
ID. An interruption can resume without duplicates. A complete receipt is appended
only after all expected operations reconcile. Results expose expected identities/
events, inserted, alreadyPresent, processed, remaining, errors, coverageComplete.
Changing a snapshot appends source revisions while retaining exact identities.
An imported alias is metadata, never a duplicate identity.

The October 4 draft reported that its verified initial snapshot contained 5,787 identities / 5,788 definition events:
5,779 Unicode forms, six Hapa marks (including exact `¯\_(ツ)_/¯`), and two CJ
compositions `🔥🪑🪑🪑` / `🪨🔥🪑🪑🪑`. Loom's two source assertions explain the extra
event; their supersession is preserved. CJ's composition names do not assert
actual Cairn bootstrap use, identity, privilege or authority.

## Verification and provenance

Run `python3 -E -s -B -m unittest -v test_emoji_memory`. Supply
`HAPA_EMOJI_TEST_SNAPSHOT` for the full frozen-catalog test. Tests cover exact
variants, same-name disambiguation, immutable history, operation retry, restart
reads, stale CAS, source preservation, transport rollback, partial recovery,
new-snapshot revision, and existing agent-note preservation.

Owned: additive emoji identity/memory/import owner and tests.
Adapted: Second Brain's character-memory transactional owner pattern.
Integrated: Emoji Keyboard exact catalog/meaning snapshots and explicit local
user composition assertions. Upstream: Unicode Emoji 18.0 data and Unicode
License V3, preserved in the source snapshot. No upstream authorship transfer,
Unicode reservation, agent identity grant, canon promotion or publication.


## Local source review — 2026-10-22

The importer now pins one set of descriptor-read bytes before parsing. It never
reopens catalog/meaning JSON after hash verification. Snapshot manifests are
bounded to 1 MiB/64 entries, each data file to 32 MiB and the combined data to
64 MiB. These are transport/resource limits, not identity or history quotas.
Final files must be regular and symlink components are refused; reads are bounded
through file growth and descriptors close on every path. Snapshot ancestors and
the OS same-user owner are trusted; this is not a hostile-directory sandbox.

Every planned definition, exact identity, actor/source shape and JSON value is
validated before the first entry commit. A malformed later definition refuses
without schema/data writes. Runtime/storage interruption can still produce an
explicit partial report, followed by exact-operation resume and reconciliation.
Snapshot hashes assert exact bytes, not Unicode provenance or human approval.

The isolated source review passed 28 tests across emoji memory/import and native
node registration, with one full frozen-catalog test skipped. A concrete negative
test reproduces the original importer accepting/committing a valid first entry
before reporting a malformed second entry; the corrected preflight refuses all
writes. Synthetic snapshot fixtures cover cached-byte use, changed files, final
symlinks, directories, FIFOs and file budgets. They do not requalify the historical
5,787-identity snapshot or actual Keyboard/UI/live corpus behavior. No live import,
registration, memory write, source snapshot read or identity provisioning occurred.
See [source review and limits](LOCAL_GIT_REVIEW_2026-10-22.md).
