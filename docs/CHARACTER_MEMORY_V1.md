# Scoped character layers

Status: local prototype. Owner: Hapa Second Brain. Contract
`hapa.character-memory/v1`. This is the authoritative store for four **new**
character-authoring layers used by Avatar Builder and Writer’s Room:
`canon`, `memory`, `development`, and `lore`.

The exact key is `{owner:"hapa-avatar-builder", avatarId, scope}`. `avatarId` is
Builder's native ID, never a display-name join or an `agent:` identity. Scope is
`{projectId,branchId,sceneId}`; global is `{"projectId":"global","branchId":null,
"sceneId":null}`. Branch/scene null is an explicit scope value, not a wildcard.
Builder metadata, native Mind, media, Soul Seed and consciousness-copy concepts
remain owned by Builder and are presented separately. This route never reads or
writes personal specialist notes or other private agent memory.

## Meaning and ownership

Each layer is plain text, at most 16,384 UTF-8 bytes; all four total at most
65,536 bytes. Canon is local authorial story material, not a Wiki approval or
publication receipt. Memory can describe character belief, which need not be
true; Development remains author planning; Lore preserves its fictional frame.
The layer names and scope survive each revision. This authoring view does not
automatically hydrate a Grey, audience, character or agent context packet.

Second Brain is the sole mutable head/history owner for these new layers.
Builder and Writer’s Room consume the same owner head. Native Builder changes
appear as independently revisioned source context. A source revision is an
attributed reference, not a claim that Second Brain authenticated Builder.
Source revisions supplied by the trusted Builder adapter must match its own
current owner-revision check. No dual mutable layer head is created in Builder.

## Finite CLI and shared module

Run the installed `character_memory.py` in this owner. Commands emit JSON,
return zero only on success or valid dry-run, and create no children, models,
network calls, listeners, worker loops or automatic mirrors.

```
python3 -E -s -B character_memory.py capabilities
python3 -E -s -B character_memory.py read --access-file /private/access.json --request request.json
python3 -E -s -B character_memory.py save --access-file /private/access.json --request request.json --dry-run
python3 -E -s -B character_memory.py save --access-file /private/access.json --request request.json --apply
python3 -E -s -B character_memory.py history --access-file /private/access.json --request request.json
python3 -E -s -B character_memory.py provision --access-file /private/access.json --request manifest.json --apply
```

`--request -` reads one bounded JSON request from stdin. Server adapters own the
child deadline, cancellation and bounded stdout/stderr, close stdin after one
request, and use no shell. Request files must be bounded regular non-symlink
files. The owner imports its source-local input validator; `-E -s -B` permits
those modules while ignoring Python environment hooks and user-site packages.

Read request:

```json
{"owner":"hapa-avatar-builder","avatarId":"exact-native-id","scope":{"projectId":"global","branchId":null,"sceneId":null}}
```

Save request adds the following exact fields:

```json
{
  "operationId": "opaque-unique-operation-id",
  "actor": {"actorId":"local-operator","instanceId":"instance:avatar-builder:opaque-invocation"},
  "expectedRevision": 0,
  "expectedDigest": null,
  "layers": {"canon":"","memory":"","development":"","lore":""},
  "sources": [{"owner":"hapa-avatar-builder","avatarId":"exact-native-id","revision":"exact-owner-revision"}]
}
```

`actorId` is granted, caller-supplied attribution, not authenticated human
identity or adoption of the Avatar being edited. Direct owner edits may have an
empty sources list when they have no current Builder source observation; they
must still retain an explicit actor and operation ID. No invented source proof.

Success returns `{ok,contract,status,character}`. `character` contains owner,
Avatar ID, exact scope, revision, digest, all layers, updatedAt and provenance
(operation, actor, sources, predecessor digest and authority qualification).
Read status is `current` or `uninitialized`; the latter has revision 0,
digest/updatedAt/provenance null and four empty layers. It is returned only for
an authorized ID with an available existing owner database. Unavailable owner
or denied access is an error, never an empty head.

Save defaults to dry-run (`would_save`), then explicit apply reports `saved` or
`already_saved`. Both expected revision **and** digest must match. Exact retry
of the same operation/payload returns its original saved receipt even after a
newer revision, plus `currentHead` so the UI can refresh current state. Reusing
an operation ID for different content/identity or supplying stale expected head
returns `ok:false,status:"conflict"` with typed code. Reconcile before a new
save; do not auto-overwrite. A transport error is ambiguous: retry only the
unchanged operation/payload or read back before proposing a new operation.

History accepts optional `limit` from 1 to 50 (default 20). It returns newest
first, totalRevisions, omittedRevisions and explicit omission reason. Complete
records are kept within 256 KiB serialized output; text is never silently cut.

Provision request is `{owner,operationId,actor,avatarIds}`. IDs must be sorted,
unique and bounded (at most 512). It creates empty **global** revision-1 heads
for missing IDs and preserves every existing exact-ID head. No legacy Mind or
private notes are copied. The whole manifest applies atomically. Per-Avatar
read/write does not require global provisioning first; other authorized scopes
remain uninitialized until their first explicit save.

## Private local access and storage

The same-UID non-symlink 0600 binding has contract `hapa.character-access/v1`,
an epoch, owner `hapa-avatar-builder`, exact sorted native `avatarIds`, exact
sorted `actorIds`, and boolean permissions `{read,save,provision}`. The local
integration binding is `~/.hapa-second-brain/writers-room-characters/access.json`.
The private adapter config is `service.json` in the same 0700 directory; its
`secondBrain` object identifies the Python executable, owner script and access
file. Neither file belongs in Git, HTML, browser storage, URLs or screenshots.
No bearer copy/paste or browser authority is introduced.

This is an explicit local OS-account/service binding, not protection against a
malicious process running as the same user. Adding a new Avatar to Builder does
not silently expand this grant; the operator updates the exact-ID list through
an authorized scoped installation step.

The CLI honors `HAPA_SECOND_BRAIN_DB` / `HAPA_SECOND_BRAIN_DATA_ROOT`, otherwise
uses the owner-local database; trusted service launch uses a controlled
environment. It refuses a missing, symlink or non-Second-Brain database.
Read/dry-run never builds or migrates schema. Explicit apply creates only
`character_memory_revisions`, `character_memory_operations`, and their
append-only guards in a transaction. Existing corpus and schemas are unchanged.
Rollback and correction are additional revisions; prior authoring is retained.
Authorized privacy erasure must be a separately scoped owner action.

Per-scope history is capped at 1,000 revisions and 8 MB of stored layer,
provenance, scope, timestamp and digest bytes. Reads and projected writes use
the same definition. Capacity refusal occurs before commit; exact retries still
work at capacity. SQLite lock timeout is 3 seconds and statements have a
10-second progress deadline. Writes use `BEGIN IMMEDIATE` and exact readback.
Provision rollback includes any newly created schema. No existing personal note
body, name-keyed Avatar ledger, or agent identity is read or altered.

## Verification

`python3 -B -m unittest -v test_character_memory` verifies exact IDs, scope,
CAS, idempotence including later heads, layer/output byte bounds, read-only
uninitialized state, complete atomic provisioning, append-only history,
private-file/FIFO refusal, record integrity, capacity rollback and personal
note preservation. Integration and live provisioning evidence are recorded
separately; this guide alone does not prove runtime activation or user acceptance.

### Installation evidence — 2026-10-04

The installed owner passed 27 focused tests using the exact `/usr/bin/python3`
service interpreter. Root independently reviewed the contract and requested an
additional immutable-trigger guard; missing or altered guard definitions now
refuse. All 75 native Avatar IDs were provisioned with empty global layers after
an owner dry-run. Fresh-process read/head/history checks matched every saved
digest and original installer attribution; unchanged reprovision returned all
existing. No legacy Mind content or private agent notes were copied.

The private readback receipt is `private/writers-room-characters/readback.json`
in this Codex task workspace, SHA-256
`bef2a3195ed26ee0602598290bcd8a23fa549530a09de8adf4b67669762b3bd8`.
It records the verified installation point; future authorized edits can advance
those heads. Access and service configuration are 0600 in a 0700 directory.

Owner syntax, deep health and capabilities passed. The existing broad smoke
remains 7/8: its separate `overwind_content_candidates` step reports
`Circular reference detected`; the character-layer route does not use it.
The owner/test code creates zero child processes or network requests. Temporary
test databases were cleaned, with no matching test roots remaining. Live Builder
and Writer’s Room UI/transport verification remains a separate integration proof.
