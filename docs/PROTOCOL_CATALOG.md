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
