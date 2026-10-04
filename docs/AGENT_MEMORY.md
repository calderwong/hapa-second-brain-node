# Logical agent memory · owner CLI v1

Status: local prototype. Second Brain owns the records. This finite command
provisions independent logical namespaces inside its existing `agent_notes`
table. It does not create databases, Avatars, continuous minds, running models,
background services, credentials for a browser, or an automatic recall system.

**Adapted:** Living Rings v1's record/render/provenance pattern and the existing
Second Brain [context-pack compiler](CONTEXT_PACKS.md). The earlier Linden client
remains unchanged; its namespace, memories and standing permissions are separate.

## Entry and authority

Read the shared grounding, Agent Start, owner README/AGENTS and current request.
The local OS user supplies a same-UID regular 0600 access file. This is an explicit
scope boundary for this command, not a security barrier against other programs
under the same user. Legacy APIs are not retroactively secured by this addition.
Do not grant unrelated namespaces or inherit an old identity's permission.

The existing context access contract accepts this additive write section:

```json
{
  "contract": "hapa.context-access/v1",
  "epoch": "operator-policy-unique-revision",
  "namespaces": ["agent:writer-example"],
  "excluded_note_ids": [],
  "memory_write": {
    "namespaces": ["agent:writer-example"],
    "provision_author_instances": ["instance:codex:actual-install-session"]
  }
}
```

Namespace lists must be exact, sorted and unique. Write targets must be a subset
of read targets. The exact provisioner is independently granted; a manifest cannot
authorize itself. Runtime append authors must use the target namespace's prefix,
e.g. `instance:writer-example:<unique-invocation>`. These are attributed claims,
not authenticated model identities. Do not reuse the installation instance as a
fictional record of a later specialist run. A prepared job is not an executed run.

Excluded note IDs are removed before status counts or context selection. A binding
with exclusions cannot write: reconcile through an authorized complete namespace
view instead of making collision/idempotence claims over hidden data.

## Commands

From the Second Brain owner root:

```sh
python3 -B agent_memory.py capabilities
python3 -B agent_memory.py provision --access-file /private/access.json --manifest /private/seeds.json --dry-run
python3 -B agent_memory.py provision --access-file /private/access.json --manifest /private/seeds.json --apply
python3 -B agent_memory.py status --access-file /private/access.json --namespace agent:writer-example
python3 -B agent_memory.py context --access-file /private/access.json --namespace agent:writer-example --scope author --purpose review --query 'current decision' --max-bytes 24000
python3 -B agent_memory.py append --access-file /private/access.json --namespace agent:writer-example --record /private/note.json --dry-run
python3 -B agent_memory.py append --access-file /private/access.json --namespace agent:writer-example --record /private/note.json --apply
```

The configured existing DB follows `HAPA_SECOND_BRAIN_DB`, then
`HAPA_SECOND_BRAIN_DATA_ROOT/live/hapa_second_brain.db`, then the owner's existing
local DB. `--db` supports explicit owner/test selection. A missing database,
symlink or unexpected notes schema refuses; no creation/migration/build occurs.
JSON output and zero exit indicate success/valid dry-run. Nonzero indicates refusal
or failure. `context` returns the existing context-pack contract; all other results
carry `hapa.agent-memory/v1`. Writes default to dry-run unless `--apply` is explicit.

Provision input contract `hapa.agent-memory-provision/v1` has exactly
`contract`, `author_instance_id`, and `profiles`. Each of 1–32 profiles has exactly
`namespace`, `label`, `mandate`, `boundaries` (strings), `sources`, and `card_ids`.
Sources contain `ref`, optional lowercase SHA-256 and optional scope. Each profile
adds a craft mandate anchor and an installer-attributed provisioning record.
Changed mandate seeds refuse: append an explicitly linked correction instead.
No `agent_profiles` refresh or Avatar registry entry is fabricated.

Append records require `title`, `body`, `kind`, `epistemic`, `instance_id`,
`sources`, and `context_scope`. Optional fields are `tags`, `challenges`,
`supersedes`, and `event_key`. Kinds and labels follow Living Rings v1.
Corrections/challenges must reference existing notes in this exact namespace.
A deterministic scope sentence is prepended to the body before hashing so the
existing context-pack compiler cannot silently discard that qualification.

Craft scope: `{"kind":"craft"}`. Story scope:

```json
{"kind":"story","project_id":"exact-project","snapshot_id":"exact-snapshot","scene_id":"exact-scene-or-explicit-scope","perspective":"author-or-source-perspective"}
```

## Story knowledge boundary

General specialist history is **author-only**. The command requires
`context --scope author`; it has no Grey/audience hydration mode. Project,
snapshot, scene and perspective labels are preserved qualifications, not a
story-level ACL or a guarantee of safe fictional knowledge. A returned author
pack may contain records from several projects. Never automatically combine it
with Grey, character, audience or other restricted packets. Use immutable craft
Cards plus the current scope-filtered story packet for those jobs. App/browser
integration should carry namespace references, not grants or private note bodies.

## Preservation, idempotence and verification

One bounded owner SQLite transaction appends to the existing table and verifies
exact row readback. Canonical hashes and namespace-bound note IDs make the same
payload idempotent; an event key with changed content refuses. Corrections append
and preserve the original. A failed multi-profile provision rolls back the entire
transaction. Original owner timestamps remain registration times. No automatic
retry is used: after an uncertain exit, reconcile with read-only status/context
and the deterministic note IDs before retrying the unchanged request.

There is no new global immutable trigger or tamper-proof database. Existing
authorized owner/legacy clients can still change records; this reader refuses
foreign/mismatched bodies and provenance. Never claim signed identity or backup.
Privacy erasure remains a separate owner-authorized operation. Existing mirror
consumers may observe notes under their own configuration; this command does not
invoke sync/export or change those holds.

Bounds: 32 profiles, 512 KiB manifest, 64 KiB append file, 5000 notes/8 MB per
namespace, 3-second SQLite lock timeout and 10-second statement progress deadline.
Context uses its existing 5-second read deadline and full-envelope byte ceiling.
Process graph: shell → one Python CLI → local owner SQLite; zero descendants,
threads, network, inference, retries, schedulers or service startup. Fixture tests
create only temporary local databases and clean them on exit.

```sh
python3 -B -m unittest -v test_agent_memory test_context_packs
```

Tests cover dry-run preservation, idempotence, atomic rollback, exact namespace
and excluded-ID filtering, grant privacy, wrong author refusal, source integrity,
append-only correction closure, explicit story scope and restricted-scope refusal.
Live provisioning needs separately recorded per-profile fresh-process readback;
passing fixtures alone does not prove that any real memory was provisioned.
