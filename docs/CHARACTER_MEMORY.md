# Character history and Writer checkpoints

Status: local prototype. Owner: Hapa Second Brain. Contract:
`hapa.character-memory/v2`. The existing private Second Brain database owns
character-authoring revisions and explicit Writer project checkpoints. Builder
owns native Avatar identity, original Mind and media; Writer’s Room owns its
editable project. This route never reads personal specialist or other agent
notes. Names are not identity keys, and a Canon label is not Wiki acceptance.

The [preserved v1 guide](CHARACTER_MEMORY_V1.md) records the first installation.
Its rows, timestamps, provenance, operation receipts and digests remain intact.
V2 appends to the same character tables; it does not rebuild, rename, recopy or
retroactively strengthen old evidence. New project checkpoints use a separate
append-only table in that same database, initialized only on an explicit write.

## Text and resource boundaries

There is **no per-layer text-length rule and no total-history revision/byte
quota** in v2. Canon, Memory, Development and Lore remain exact UTF-8 text.
No clipping, summarization or truncation occurs on save or read. SQLite storage
and machine resources still have physical limits.

Transport resources are independently configurable: `--request-limit-bytes`
defaults to 33,554,432 and `--output-limit-bytes` to 67,108,864. These are finite
JSON message budgets, not story or field lengths. The adapter configures matching
request/response budgets. A record that needs a larger envelope requires an
explicit local transport setting; there is no automatic privileged increase.
Input-file and stdin paths accept the same budget. Output is UTF-8 JSON with
`ensure_ascii=False` and one newline. Output-size checks include that newline
**inside the transaction before commit**. A typed transport refusal leaves the
prior head intact. Metadata pages remain bounded while history can grow.

The implementation uses ordinary finite large-text JSON I/O; it does not claim
an unlimited-memory or chunk-upload transport. No new file is filled merely to
force disk reclamation. Request/output errors explicitly name their resource
budget and never masquerade as an authoring-field validation rule.

## Character writes and hashes

The exact key is `{owner:"hapa-avatar-builder",avatarId,scope}`. Scope is
`{projectId,branchId,sceneId}`; global is `global/null/null`. Branch and scene
nulls are exact values, not wildcards or inherited context. Existing Mind,
Soul/Self portrayals, consciousness copies and actual agent memory stay distinct.

Save requires:

```json
{
  "owner":"hapa-avatar-builder", "avatarId":"exact-native-id",
  "scope":{"projectId":"global","branchId":null,"sceneId":null},
  "operationId":"unique-operation",
  "actor":{"actorId":"local-operator","instanceId":"instance:runtime:invocation"},
  "expectedRevision":0, "expectedDigest":null,
  "layers":{"canon":"","memory":"","development":"","lore":""},
  "sources":[{"owner":"author-notes","id":"source-reference","revision":"unversioned","kind":"authored-note"}],
  "provenance":{"changeType":"edit","reason":"Why this revision is being recorded"}
}
```

Structured sources are mandatory and nonempty. Each contains `owner`, `id`,
`revision`, optional SHA-256 `digest`, `kind`, `uri` and preserved finite JSON
metadata. Explicit `unversioned` is honest for an unversioned source. The existing
Builder source form `{owner,avatarId,revision}` remains accepted only for the
same exact native Avatar. Sources are attributed observations; the owner does
not invent a missing source hash or authenticate a caller’s claimed identity.

The owner adds UTC `updatedAt`, operation ID, granted actor and runtime instance,
`parentDigest`, `recordVersion:2`, `hashAlgorithm:"sha256"`, and canonicalization
`hapa-python-json-sortkeys-utf8-v1`. The record digest is SHA-256 over the complete
record **without its digest field**, serialized as Python JSON with sorted keys,
compact separators, UTF-8, `ensure_ascii=False` and `allow_nan=False`. Character
layers and all provenance are covered. This named encoding is not claimed to
be RFC 8785. Clients use the returned owner digest rather than guessing a
cross-language float encoding. The server timestamp belongs to the committed
record; a dry-run timestamp is a proposal that may differ on apply.

The parent hash links the immediately preceding record. Original v1 hashes and
`previousDigest` links are verified using their original payload representation.
These hashes detect content changes relative to retained commitments; they are
not digital signatures, proof of human identity, or protection against a same-UID
attacker rewriting the whole database and its guards.

Both expected revision and digest must match. Exact operation retries return
the original saved receipt plus current-head metadata, even after later saves.
Changed content under an old operation ID refuses. Missing sources/provenance
refuse before a new write. Ambiguous transport failures require reconciliation
or the exact original operation; never invent a fresh operation to blind-retry.

## Reading the past and restoring

`read` accepts the character key, optionally either `revision` (positive integer)
or `asOf` (ISO timestamp with timezone). `asOf` chooses the latest revision whose
owner-recorded timestamp is at or before that instant. Historical results contain
`character`, `currentHead`, `historical:true` and the selected integrity state.
Authorized uninitialized current scopes return revision 0; absent historical
revisions refuse. Unavailable storage or denied access never becomes empty data.

`history` accepts `limit` 1–100 (default 20) and exclusive `beforeRevision` cursor.
It returns metadata-only `history`, `currentHead`, `nextBeforeRevision`, `hasMore`.
Rows contain revision, digest, parentDigest, UTC time, actor, change type, reason,
source count and record version. SQL extracts only those fields rather than
loading every source body or every old text into the process. No lifetime row
or aggregate-history-byte scan is required for an ordinary read/write.

`verify` accepts the same cursor/page arguments. It recomputes each selected
record’s complete payload digest and checks its immediate parent link. Follow
all pages to verify the complete retained chain. An ordinary historical/current
read verifies its selected payload and parent link; a metadata history page does
not claim full-chain verification. Missing/altered immutable guards fail closed.

To restore a character, make a **new CAS save** containing the exact historical
layers and `provenance:{changeType:"restore",reason,restoreFrom:{revision,digest}}`.
The owner verifies the reference and content. Old rows are untouched. Editing a
historical idea into different wording is a new `edit`, with its source retained.

## Project checkpoints

Checkpoint requests use the flat key `{owner:"hapa-writers-room",projectId,
branchId}`; branch is null or an exact ID. Responses use
`checkpoint:{key:{owner,projectId,branchId},revision,digest,snapshotDigest,
snapshotJson,characterRefs,songRefs,updatedAt,provenance}`. The nested key is part
of the hashed record.

`checkpoint-save` adds the same operation/actor/expected-revision/digest fields,
mandatory sources and provenance, plus:

- `snapshotJson`: an exact UTF-8 JSON string whose root is an object. The owner
  preserves whitespace and bytes, computes `snapshotDigest` over that string,
  and includes it in the complete checkpoint hash. Writer’s Room supplies its
  `hapa.writers-room.checkpoint-snapshot/1` envelope with project, explicit
  portrayal/asset bindings and pinned song references. Semantic plot validation
  belongs to Writer’s Room’s original model, not an invented owner-side solver.
- `characterRefs`: exact `{owner,avatarId,scope,revision,digest}` records. Each
  reference must be authorized, already stored and hash-matching. One reference
  per exact character scope prevents ambiguous checkpoint state. Revision 0 is
  not a recorded history point.
- `songRefs`: `{owner,id,revision,digest,...}` with finite JSON metadata retained,
  including title, registry ID, lyrics digest, citation target, note, source
  timestamps/digests and a pinned excerpt. If an excerpt exists, its exact text
  must match `excerpt.sha256`. External content hashes remain attributed source
  observations; the owner does not fetch Echo, repair hashes or assert source
  authentication. Later lyric/source changes cannot rewrite the stored excerpt.

`checkpoint-read`, `checkpoint-history` and `checkpoint-verify` support the same
historical selectors and metadata pagination as characters. A checkpoint pins
character references, but reading it does not overwrite any live character head.

Checkpoint provenance uses `changeType:"checkpoint"`, or `restore` with an exact
prior reference. An exact checkpoint restore requires the prior snapshot string,
character references and song references unchanged and appends a new record.
Restoring the plot into the live editor can create a new editorial log; a later
checkpoint of that derived state uses `checkpoint`, preserving its historical
source in the log, structured sources and reason. Character heads remain
independently versioned; no hidden mass rollback occurs.

## CLI, access and process ownership

```sh
python3 -E -s -B character_memory.py capabilities
python3 -E -s -B character_memory.py read --access-file /private/access.json --request request.json
python3 -E -s -B character_memory.py history --access-file /private/access.json --request request.json
python3 -E -s -B character_memory.py verify --access-file /private/access.json --request request.json
python3 -E -s -B character_memory.py save --access-file /private/access.json --request request.json --dry-run
python3 -E -s -B character_memory.py checkpoint-save --access-file /private/access.json --request request.json --apply
```

`--request -` reads stdin. Writes default to dry-run. Provisioning is explicit,
empty-global-only and bounded to 512 IDs per manifest; v2 provisioning also
requires structured sources and initialization provenance. Existing exact-ID
heads are reused, never copied or reseeded.

The same-UID private access file is regular, non-symlink, mode 0600. V1 access
bindings continue to authorize only their exact character IDs. V2 retains those
fields, changes contract to `hapa.character-access/v2`, adds exact sorted
`projectIds`, and adds boolean `checkpointRead` / `checkpointSave` permissions.
An Avatar grant never implies a project grant. Actor IDs remain exact. The
existing local path is `~/.hapa-second-brain/writers-room-characters/access.json`;
its private config directory is mode 0700. No binding/token enters browser state,
URLs, source control, screenshots or output receipts.

The owner honors its configured existing DB path and refuses a missing, symlink
or non-Second-Brain database. Character schema stays unchanged. The first
explicit checkpoint apply creates only `writer_project_checkpoints` and its two
immutable guards. Read and dry-run never migrate schema. SQLite locking remains
bounded to three seconds, statement progress to ten seconds. Writes use one
transaction, exact readback and precommit output-budget validation. Failure
rolls back both data and any newly initialized schema.

This module and its tests create no child processes, network calls, models,
listeners, worker loops, syncs or scheduled tasks. The Builder adapter owns its
one finite Python child, timeout/cancellation, allowlisted environment and
transport budgets. It uses `-E -s -B` for source-local imports without Python
user hooks. Authorized privacy erasure remains a separate owner action.

## Verification and limits

The finite owner tests cover original v1 continuation without row changes,
lossless large multilingual layers, more than 1,000 revisions, exact source and
actor grants, stale CAS/idempotent retries, timestamp/revision reads, metadata
pages and hash verification, strict restore, source-required provisioning,
immutable guards, private/FIFO input refusal, output-budget rollback including
the final newline, checkpoint snapshots/ref hashes and pinned lyric excerpts.
Runtime integration, scoped live acceptance and human creative acceptance are
separate evidence. Existing unrelated owner smoke failures are not repaired by
this route. No full-private-memory, broad corpus or source-mirror refresh runs.

### V2 owner verification — 2026-10-04

The installed owner passed 35 focused tests with the actual `/usr/bin/python3`
interpreter. A separate Builder file-based fixture passed its 16 adapter/owner
checks using temporary databases and grants. Independent review corrected the
checkpoint key shape, precommit newline budget, metadata-page projection and
exact restore semantics before acceptance. No live mutation was used by those
tests.

A scoped read-only pass then verified all 75 original empty global revision-1
digests against the original installation receipt and recomputed all 78 then-
existing character revision payloads/parent links. No old record changed. The
private receipt is `private/writers-room-history/legacy-readback.json` in the
coordinating task workspace, SHA-256
`37dea0ccdef987a3be5ab5f58aaa0e1bf61dc5fa9e1e58c4da4574a85d04b33c`.

Owner syntax, deep health and capabilities passed. The broader legacy dry-run
smoke remained 7/8 with the unchanged Overwind content-candidate circular
reference failure (`hapa_second_brain_smoke:e4618786c8777c36`). Temporary owner
test roots and the task-owned compile cache were cleaned. No owner-side service,
child process, model call, live checkpoint, access expansion or source sync was
performed in this implementation lane. Runtime/UI and any authorized live-write
proof remain separately recorded by the integration owner.
