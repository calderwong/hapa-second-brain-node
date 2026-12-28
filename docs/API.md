# Hapa Second Brain API

Pilot sources use a separate owner-only route: `GET /v1/pilots/manifest`,
first-party `POST /v1/pilots/session`, and protected `POST /v1/pilots/read`.
See [the exact boundary](PILOT_SOURCES.md). Legacy APIs do not expose Pilot data.

Default base URL:

```text
http://127.0.0.1:8767
```

## Protocol

The [four-stage onboarding evidence feature](ONBOARDING_EVIDENCE.md) is currently
owner CLI/module only; no new unauthenticated event API was added. Source-safe
guide article: `/api/articles/hapa-onboarding-evidence-owner-v1` after indexing.

```bash
curl http://127.0.0.1:8767/api/health
curl http://127.0.0.1:8767/api/capabilities
curl 'http://127.0.0.1:8767/api/smoke?dry_run=1'
curl -OJ 'http://127.0.0.1:8767/api/export/flat?format=markdown'
```

```python
import urllib.request, json

with urllib.request.urlopen("http://127.0.0.1:8767/api/context?q=AI%20agents") as response:
    payload = json.load(response)
print(payload["agent_brief"]["summary"])
```

```js
const response = await fetch("http://127.0.0.1:8767/api/context?q=AI%20agents");
const payload = await response.json();
console.log(payload.agent_brief.summary);
```

## Core Reads

The [human-turn lookup](HUMAN_TURN_SKILLS.md) has a local Python and CLI interface. It needs a trusted manifest, source custody and the exact full ID. Legacy neighboring-turn endpoints cannot resolve these handles. No personal payload endpoint is enabled by an activity export.
Common agent entry: `/api/articles/hapa-shared-grounding-v1` then
`/api/articles/hapa-agent-start-v1`. Protocol-awareness state is currently
owner CLI/module only; no unauthenticated awareness HTTP route was added.

- `GET /api/stats`
- `GET /api/export/flat?format=markdown|text&limit=&max_text_chars=&full_text=0|1&include_relations=0|1&include_chunks=0|1&chunk_limit=`
- `GET /api/context?q=&mode=hybrid|keyword|semantic|graph&source_system=&medium=&limit=`
- `GET /api/search/hybrid?q=&mode=hybrid|keyword|semantic|graph&source_system=&medium=&limit=`
- `GET /api/items?q=&source_system=&medium=&kind=&limit=`
- `GET /api/items/{item_id}`
- `GET /api/articles`
- `GET /api/articles/{slug}`
- `GET /api/claims?q=&source_system=&limit=`

## Protocol And Provenance

Universal Hapa Card Plane v1 is released. This API remains the source interface for raw Second Brain data and derived source views; Overwind at port `8788` is the acknowledged subscriber truth and complete operation surface for Universal Hapa Cards.

Second Brain Card tables are authoring/derived source views, not immutable history. Overwind's private read-only origin adapter records their observed create/revise/tombstone chain without changing this API or writing the Second Brain database. Wiki content remains a content projection rather than receiving a fabricated Card mutation history.

- `GET /api/attribution/profile`
- `GET /api/actors`
- `GET /api/timeline?scale=day|week|month|year&layer=&vector=&event_type=&source_system=&q=&limit=` returns the lifecycle ledger, metric tables, grouped activity series, and daily summary.
- `GET /api/turns`
- `GET /api/turn-lineage?q=&turn_id=&limit=&backend=sqlite|overwind|auto`
- `POST /api/turn-lineage/refresh` with JSON `{ "mode": "lightweight"|"deep", "dryRun": true|false, "limit": 1200, "wisdom_limit": 80, "query": "", "since": "2026-06-29T00:00:00+00:00", "changedOnly": true, "resumeAfterTurnId": "ai_turn:..." }`. Snake-case aliases `dry_run`, `changed_only`, and `resume_after_turn_id` are also accepted. Use `lightweight` for routine traceability and `deep` only as an explicit semantic rebuild, preferably with `dryRun` first. Non-dry refreshes compute on a scratch SQLite copy and promote the derived lineage tables into live storage only after the scratch run succeeds. Scoped runs clear and rebuild only selected turn links; full-scope runs rebuild the full lineage surface. Responses include `incremental_scope` with candidate counts, selected turn IDs, resume status, and unchanged skipped count. Deep runs return `candidate_backend`, `overwind_candidate_telemetry`, `overwind_content_candidate_telemetry`, and `last_heartbeat`; compact turn-card/wisdom hints and source/content/wiki candidate pools come from Overwind batch Elasticsearch retrieval with exact semantic-term boosts and SQLite semantic tables as the failure fallback. Runs are guarded by `overwind:job:lease:turn-result-lineage` and write progress to `overwind:job:progress:turn-result-lineage:<run_id>` plus `turn_result_run_heartbeats`.
- `GET /api/overwind/status`
- `GET /api/overwind/lineage-candidates?q=&types=hapa_turn&limit=&transport=auto|http|cli`
- `GET /api/overwind/content-candidates?q=&types=wiki_article|content_item|content_chunk&source_systems=&limit=&transport=auto|http|cli`
- `GET /api/grouping-refresh?q=&grouping_id=&limit=`
- `POST /api/grouping-refresh/recompute`
- `POST /api/grouping-refresh/auto-run`
- `GET /api/sharpening/runs`
- `POST /api/sharpening/feedback`
- `POST /api/agent/notes`

## Node Operations

- `GET /api/node-space`
- `POST /api/node-space/telemetry`
- `GET /api/node-capability-skills`
- `POST /api/node-capability-skills/refresh-assets`
- `GET /api/agents`
- `POST /api/agents/refresh`
- `GET /api/capability-bridges`
- `POST /api/capability-bridges/refresh`

## Sync And Production

- `GET /api/sync/status?check=1`
- `POST /api/sync/check`
- `POST /api/sync/refresh`
- `GET /api/production-dashboard?limit=`
- `GET /api/media-queue`
- `GET /api/lora-training`
- `GET /api/provider-costs`
- `GET /api/card-rates`
# Additive context-pack review API

Task-first operating protocols and the private prototype census use existing
`/api/articles/{slug}` retrieval. See [scoped protocol catalog](PROTOCOL_CATALOG.md)
for exact slugs, source revisions and the owner CLI write path. No new HTTP
mutation endpoint or live-context activation is implied.

`GET /v1/context-packs/manifest` and bearer-protected `POST /v1/context-packs`
share the new read-only CLI/compiler. Disabled for private reads without an
explicit operator access binding. See [contract and deployment limits](CONTEXT_PACKS.md).
The running service must load new code before these new routes exist; legacy
unlocked APIs are not retroactively secured by this addition.

## Evidence limits — 2026-10-01

The attribution seed assigns all wiki articles to `Calder.agents()` as created
and Calder as curated from title/summary with fixed confidence values. Those are
heuristic seeded labels, not individual authorship, endorsement, human review,
or canon-approval receipts. Require a source-specific actor/review record before
making those claims. Stored active/session/durable states are recorded lifecycle
labels, not proof of mental retention or comprehension.

Likewise `knowledge_claims` source_claim rows are sentence extraction candidates
with fixed confidence 0.58; source presence and that score do not empirically
validate the sentence. Article search ranking also supplies a generic Codex
synthesis label and fixed score, not verified author identity. Raw sources and
existing attribution history remain intact pending scoped owner reconciliation.

Source: `second_brain.py` attribution seed, article rank-feature construction,
and source-claim extraction. No broad attribution or ranking rebuild was run.

Attribution annotation integration (2026-10-01): article GET includes original
attributions plus optional correction/revocation evidence. Actor recent links and
flat attribution export use the same effective labels. Reads never create the new
tables. Recorded role totals are not verified-review totals. Owner apply/revoke is
local CLI only; see [interface and exact live action](ATTRIBUTION_ANNOTATION_DRY_RUN_2026-10-01.md).
