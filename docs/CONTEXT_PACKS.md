# Purpose-shaped context packs · v1 review prototype

Owner: Second Brain. Implemented 2026-09-26 for Linden roadmap priorities 1–2.
This is an additive, read-only feature spine, not a replacement memory owner.
It is **not** a general corpus search, generated summary hierarchy or production
authorization system. Existing source memories and Living Rings v1 are unchanged.

## Interfaces and deployment

- CLI: `python3 second_brain.py context-pack --manifest`
- CLI private read: `python3 second_brain.py context-pack --access-file /absolute/private/access.json --namespace agent:linden --purpose implementation --query 'evidence and constraints' --max-bytes 24000`
- Optional `--output /absolute/private/new-pack.json` creates a new 0600 snapshot
  in an owner-only directory; never overwrites. Treat snapshots as private data.
- Exact expansion: same CLI/access flags plus `--resolve '<pointer JSON>'`.
- New HTTP manifest: `GET /v1/context-packs/manifest` (no corpus metadata).
- New private HTTP: `POST /v1/context-packs` with bearer and JSON
  `{namespace,purpose,query,max_bytes}` or `{namespace,pointer}`.
- Human inspector: `/context-packs.html`, linked from the existing owner UI.
  Choose a saved pack or paste JSON. No upload, fetch, storage or inference.
  Browser and API/CLI use the same pack hash/byte accounting.

New CLI routes load source immediately. The existing long-running owner process
must be deliberately restarted to load new Python routes. **No service restart,
HTTP credential provisioning, or private-route activation is performed by this
implementation.** Existing static inspector files are served without a restart.
The HTTP handler is verified with isolated request fixtures, not a live protected
deployment. The legacy context/API remains unchanged and generally unlocked.

## Access boundary

The operator creates a regular, same-UID, non-symlink 0600 JSON access binding:

```json
{"contract":"hapa.context-access/v1","epoch":"operator-policy-1","namespaces":["agent:linden"],"excluded_note_ids":[]}
```

The CLI's authority is the local OS account and this explicit binding—not the
`namespace` query or an actor label. For HTTP, configure
`HAPA_CONTEXT_ACCESS_FILE` in the existing owner service and include a
`bearer_sha256` of a separately provisioned high-entropy credential. No credential
appears in packs or browsers. Missing configuration/credential refuses before
opening the DB. New HTTP rejects non-loopback clients, all browser Origin
requests, transfer encoding and bodies above 8192 bytes. Responses are no-store.
This is an additive prototype boundary, not a retrofit of all legacy routes or
protection against another process under the same OS user.

Namespace and excluded-ID filters run in SQL **before** count/hash/rank. Denied
records contribute no omission counts or dependency IDs. Hashes identify exact
policy revisions even if the epoch is not changed. This cannot redact mentions
already present in otherwise authorized source text, nor erase a previously
downloaded file or an agent's already-loaded context. Revocation checks prevent
future retrieval/reuse through this path; authorized privacy deletion is still
the source owner's responsibility. No shadow cache or archive is added.

## Envelope and deterministic selection

Contract `hapa.context-pack/v1` includes owner, namespace, purpose, recipe,
source observation, access revision, status, full entries, exact pointers,
dependency revisions, omissions, limits and pack hash.

Recipes boost existing kinds by three literal-query matches:

| Purpose | Preferred source kinds |
| --- | --- |
| Research | question, proposal, observation |
| Implementation | decision, lesson, checkpoint |
| Review | challenge, correction, observation |
| Handoff | checkpoint, decision, question |

Remaining ranking is literal term overlap, then registration recency, then ID.
This is explainable selection, not semantic understanding. All anchors and their
linked disagreement components are mandatory. Challenges and supersession links
form bidirectional components: include the whole component or omit it explicitly.
Unknown links mark partial without claiming consensus or revealing inaccessible
target IDs in link metadata. Source body text itself remains exact.

Up to 256 ranked components are considered; all unselected authorized records
are counted as omitted, with up to 16 sample IDs and an explicit budget/candidate
ceiling reason. No silent clipping. A required component larger than the budget
is refused, not summarized into a weaker instruction.

The budget covers **all UTF-8 bytes of canonical JSON**, including metadata,
omissions, hash and actual-byte count. It is not a token or subscription meter.
Hash: sorted-key, compact UTF-8 JSON of the envelope excluding `pack_hash` and
`budget.actual_bytes`. The final byte count includes those fields. JSON transport
framing/newline is not part of the canonical envelope. Preserved qualifiers include
the entire body, epistemic label, authoring instance and source refs. Ingestion
date stays separate from event date; unknown event dates remain null.

## Exact source and freshness

Initial adapter: `agent_notes` with `target_type=agent_identity`, exact bound
namespace and verified `hapa.living-rings.v1` provenance. Record hash and rendered
body must match. Invalid visible records make the pack partial; they are never
silently counted as valid evidence. One SQLite `mode=ro`, `query_only` consistent
transaction; no legacy cache, schema migration, search or sharpening calls.

Pointers contain `{id,revision,field:"body",start,end}`. Offsets are Unicode
codepoints. Expansion refuses a missing source, changed revision, invalid range
or ambiguous quote. Returned focal text is distinct from `preceding: []`;
there is **no** fabricated preceding-turn context. Raw-turn adapters must add
their own explicit message keys and separately labeled preceding evidence later.

`reuse_status` validates a frozen snapshot against fresh permission and records.
Withdrawn/changed selected records, new challenges and changed selection invalidate
it. Unrelated namespaces do not. This is a reuse validator, **not** an installed
cache or invalidation daemon. UI snapshots always warn that they are not currently
reauthorized. Hash validity is not authenticity, consensus or permission.

## Process boundary and bounds

No model calls, network requests, child processes, threads, loops of retries,
automatic source discovery, owner writes or delivery from the compiler. The new
HTTP handler runs inside the existing owner's request lifecycle; it creates no
new listener. DB reads: 5-second progress deadline / 3-second lock timeout,
5000 scoped rows / 8 MB total source, preflighted before loading text. Pack bound
2048–200000 bytes. Inspector input ceiling210 KB; renderer uses textContent,
not source HTML, and CSP denies outbound connections.

## Honest contracts

`honest_contracts.py` supplies pure, fixture-tested reference helpers for owner-ID
joins, manifest/version/revision negotiation, operational progress vs stale
running claims, and action receipts (success/refusal/uncertain). Unknown/manual
pause origin never authorizes auto-resume. Missing counts are not zero; partials
and gaps cannot become full success. These helpers **do not** control existing
workers, implement distributed action idempotency or prove ecosystem adoption.

## Verification and limits

`python3 -B -m unittest -v test_context_packs` covers19 cases. Run
`node test_context_inspector.cjs /private/path/pack.json` for cross-language hash,
byte accounting and tamper refusal. The real pilot read Linden's nine verified
notes, not the corpus; exact selected bodies and qualifiers resolved unchanged.
Private evidence and timing receipts live in Linden's ignored runtime, not Git.

Health/deep and capabilities passed. `npm run check` passed with its bytecode cache
redirected into a private temporary directory (the default macOS cache was sandbox
denied). The legacy `smoke --dry-run` failed while serializing a circular reference
in its report. A minimal guard now records an unserializable backend result as
an explicit failed step; its isolated regression test passes. The underlying
backend producer and full live smoke are not declared repaired/all-green.
That old smoke invokes additional backend checks outside this new read-only path.

Still for review: general turn/Canon adapters; root/topic/episode/occurrence
summaries; live service activation; stronger fleet authentication; distributed
receipt/replay enforcement; human comprehension and scale benchmarks. Whole-record
packing preserves qualifiers at the cost of compression ratio. No claim of
lossless comprehension, topic completeness or fresh operational availability.
