# Scoped protocol catalog

Status: local owner CLI, v1, 2026-09-26. Source Markdown remains authoritative;
Second Brain provides searchable current article projections and immutable
stored revisions. This is not a global sync service or new network endpoint.

Intention: let agents retrieve current onboarding, dependency-start, prototype
and memory protocols without a full corpus refresh. Use for an explicit list
of approved source-safe protocol docs or private discovery metadata, not raw
archive export, arbitrary bulk ingestion or automatic canon promotion.

```sh
python3 -B protocol_catalog.py --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json"
# Review selected slugs/digests, then repeat with --apply.
# Fresh-process read-only drift check (exit 2 if stale/missing):
python3 -B protocol_catalog.py --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json" --check
python3 -B second_brain.py article hapa-agent-onboarding-v1
```

Uses the existing configured owner DB (`HAPA_SECOND_BRAIN_DB`, data-root or local
fallback), requires it to exist, and does not call the legacy schema/build path.
Dry-run/check are query-only. Apply updates only the listed wiki_articles and
their FTS entries, plus `protocol_document_revisions`, in one transaction.
Append-only triggers protect revision history from accidental modification;
this is not cryptographic tamper protection or a veto on authorized privacy
erasure. No file-based article export, network, inference, child processes,
global FTS rebuild, Overwind sync or startup work occurs.

Manifest: `hapa.protocol-index/v1`, an owner label and 1–32 explicit unique
slug/title/relative Markdown paths. Each source ≤256 KiB, combined ≤2 MiB;
symlinks/path escapes refused; DB lock timeout 3 seconds and query deadline
15 seconds. Source ownership binding cannot change silently. Existing unmanaged
slugs and externally altered projections refuse; reconcile instead of overwriting.
Owner labels are provenance, **not authentication**; this local CLI relies on
OS permissions and explicit operator invocation.

## Move a managed source

Use a one-document manifest with the same owner, slug, title and body at the
destination. Run the catalog command with the destination root and
`--relocate-from CURRENT_REVISION` to plan the move. Use the exact revision
from the current catalog receipt. Add `--apply`, then run ordinary `--check`
from the destination. The move preserves the existing article ID and appends
a revision. A stale revision, changed content, changed owner or missing
managed article refuses the move.

Search/read via existing articles UI, `/api/articles/{slug}` or CLI. The new
seven entry slugs include the mandatory `hapa-shared-grounding-v1`, then
`hapa-agent-start-v1`, `hapa-agent-onboarding-v1`,
`hapa-dependency-start-v1`, `hapa-prototype-lifecycle-v1`, and
`hapa-second-brain-continuity-v1`, and `hapa-protocol-awareness-v1`.
Read [exposure state](PROTOCOL_AWARENESS.md) before treating a past encounter as
current loaded context. They route to native owners and preserve
existing holds. Their source manifest is owned by the front door.

Meaningful changes trigger a scoped sync + check/readback in the active task;
unchanged documents are a no-op. No scheduled freshness guarantee exists.
Legacy `refresh-article` remains for separately curated registered files;
do not invoke it on this manager's projections. Heavy maps/imports and mirrors
remain separately authorized operations. A current protocol index does not
mean all private corpus enrichment, prototype docs or ecosystem state is current.

Verification: `python3 -B -m unittest -v test_protocol_catalog` exercises dry-run,
immutable history, exact search, idempotence, conflicts, path bounds and rollback.

## Cited research documents — November 4 extension

An explicitly selected document may set `article_type: research`. It remains a
private, source-owned research projection, never a protocol/canon approval. The
manifest must include exact `provenance` fields: `record_owner` matching manifest
owner, `record_id`, positive integer `revision`, 64-hex `record_digest`, `run_id`,
`author`, 1–64 `source_refs`, `visibility: local-private`, and
`truth_status: authored_research_not_canon`. Unknown fields refuse. Body Markdown
must retain cited evidence/inference, contrary findings and limitations; the
indexer preserves them but does not independently assess their truth.

Default protocol documents retain their previous digest and behavior. Research
uses the same bounded source loader, owner/source binding, immutable revision
ledger and atomic article/FTS projection. Receipts additionally name article ID
and type. Source changed/type tampering/unmanaged slug conflicts remain visible;
`--check` verifies the exact source digest and FTS readback before an uncertain
apply may be retried. No private raw corpus import, automatic mirror, model,
background worker, network route or canon promotion is added.

The extension passed ten isolated synthetic SQLite cases before installation.
Scope is new Dreamer research slugs, not takeover of an existing article. The
native DB remains authoritative. Owner transactions preserve old managed
revisions; no whole-corpus copy is created for this small projection.
Independent-device corpus recovery remains separately owned.

Live qualification: Dreamer delivered one 10,232-byte cited research document
through this owner CLI on November 4. A separate fresh-process check matched the
exact article/revision/body and search projection; one apply and two checks took
0.140s, 0.207s and 0.122s respectively. Six Dreamer integration fixtures additionally
qualify ambiguity reconciliation, bounded attempts, drift, source restriction
and foreign-slug conflict. These do not qualify native retraction or independent
recovery. The ten catalog tests passed again after installation.

The legacy deep-health/capabilities/smoke gates were not invoked for this isolated
CLI extension: they open the live corpus through the WAL-setting legacy connect
path; smoke also probes Overwind with fallback execution. No legacy module or
desktop behavior changed. Scoped catalog tests, syntax checks and the exact live
owner readback are the performed qualification; broader owner health is unprobed.

## Durable task authorization — 2026-11-08

Reuse the existing authorization for the same task. When permission is
actually needed, request a durable session/project grant or narrow reusable
command prefix, bundle related access, and keep executable/helper paths stable.
Do not ask again for each poll, batch, restart or context continuation. Preserve
the grant's confirmed scope/duration and original authorization in the existing
handoff without secrets. New scope, revocation, actual expiry and mandatory
action-time controls remain distinct reasons to ask; explain the exact reason.
Do not claim persistence that the platform has not confirmed or weaken controls
to suppress prompts. See Hapa Protocol Standards, **Durable task authorization —
2026-11-08**. This adds no new approval gate or recurring audit.
