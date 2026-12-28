# Hapa Second Brain CLI

Pilot raw-source operations: `python3 -B second_brain.py pilot --help`.
See [Pilot sources](PILOT_SOURCES.md) for export-only Apple Notes ingestion,
owner search, revision lookup, verification and backup. No legacy corpus refresh
is needed or appropriate for this private collection.

Run commands from the project root:

```bash
cd "$HAPA_SECOND_BRAIN_ROOT"
```

## Protocol Commands

Four-stage onboarding evidence and explicit optional reuse:
`python3 -B onboarding_evidence.py --help`. See [contract, examples and limits](ONBOARDING_EVIDENCE.md).
Status/plan are read-only; record defaults to dry-run, with explicit apply.

Agent entry: `python3 second_brain.py article hapa-shared-grounding-v1` then
`article hapa-agent-start-v1`. Source revisions matter. The finite owner CLI
`python3 -B protocol_awareness.py --help` supports read-only per-context status
and explicit dry-run/apply exposure receipts; see [awareness](PROTOCOL_AWARENESS.md).

```bash
python3 second_brain.py health --deep
python3 second_brain.py capabilities
python3 second_brain.py smoke --dry-run
```

## Desktop And Server

```bash
npm start
python3 second_brain.py serve --host 127.0.0.1 --port 8767
```

## Retrieval

```bash
python3 second_brain.py stats
python3 second_brain.py search "AI agents" --mode hybrid
python3 second_brain.py context "fantasy systems" --mode semantic
python3 second_brain.py search ".hapaCatalog" --limit 10
python3 second_brain.py article hapa-second-brain-orientation
python3 second_brain.py export-flat --format markdown
python3 second_brain.py chunk-flat-export tmp/exports/hapa-second-brain-flat-YYYYMMDD-HHMMSS.md
```

`export-flat` writes one Markdown or plain-text file into `HAPA_SECOND_BRAIN_EXPORT_ROOT`, the vault export root, or ignored local `tmp/exports`. Use `--output path.md` for a specific file, `--output -` for stdout, `--format text` for `.txt`, `--full-text` to disable long-field clipping, `--include-relations` for high-volume link tables, and `--include-chunks` for transcript/text chunks.

`chunk-flat-export` splits an exported text/Markdown file into labeled chunks. It defaults to 10 MB chunks, writes `*.part-001-of-NNN.md` files, preserves line boundaries where possible, and creates a `*.chunks-index.md` file that links every part. Use `--output-dir`, `--chunk-size-mb`, or `--label` to make repeated runs deterministic for a particular export.

## Refresh And Sync

```bash
python3 second_brain.py index-v2
python3 second_brain.py sync-status --check
python3 second_brain.py listen-sync --interval 600
python3 second_brain.py sync-ecosystem --full
python3 second_brain.py refresh-profiles
python3 second_brain.py grouping-refresh
python3 second_brain.py refresh-grouping-registry
python3 second_brain.py auto-refresh-groups --dry-run
python3 second_brain.py auto-refresh-groups --include-heavy
```

`grouping-refresh` reports where grouping surfaces came from, their last refresh time, auto/manual status, cadence or next refresh, and the refresh command/API. `refresh-grouping-registry` recomputes those rows and updates the wiki protocol article. `auto-refresh-groups` evaluates source signatures, dependencies, cooldowns, and heavy-run inclusion before invoking the converted grouping refreshes.

## AI Chat Turn Mining

```bash
python3 second_brain.py import-ai-chats
python3 second_brain.py turn-sources --platform codex --limit 20
python3 second_brain.py turn-sources --platform grok --limit 20
python3 second_brain.py turns --platform codex --query "Hapa" --limit 10
python3 second_brain.py turn-profile --limit 5
```

`import-ai-chats` is full-scope and can take a while on this multi-GB database because it may reprocess older Codex rollout files before the newest sessions. It includes Grok DOM captures and Grok CLI sessions from `~/.grok/sessions`. See `docs/AI_CHAT_TURN_MINING.md` for source paths, May 29, 2026 review notes, and verification commands.

## Turn Skill Consolidation

For individual human activity, use [the skill-turns commands](HUMAN_TURN_SKILLS.md). They keep a separate private generation and preserve the historical cluster report.

Universal Hapa Card Plane v1 is released. Second Brain's Card tables remain writer-owned source views; accepted Card events become immutable subscriber truth in Overwind Postgres. Redis and Elasticsearch remain rebuildable serving projections.

```bash
python3 second_brain.py refresh-skills
python3 second_brain.py import-codex-game-skills
python3 second_brain.py refresh-turn-skills --max-skills-per-turn 4
python3 second_brain.py refresh-topic-map
python3 second_brain.py refresh-turn-lineage --mode lightweight --wisdom-limit 160
python3 second_brain.py refresh-turn-lineage --mode lightweight --query Overwind --limit 25 --resume-after-turn-id ai_turn:...
python3 second_brain.py refresh-turn-lineage --mode lightweight --query Overwind --changed-only
python3 second_brain.py refresh-turn-lineage --mode deep --since 2026-06-29T00:00:00+00:00 --dry-run
python3 second_brain.py refresh-turn-lineage --mode deep --dry-run --limit 6106 --wisdom-limit 160
python3 second_brain.py refresh-capability-bridges
python3 second_brain.py turn-skills --query "schema"
python3 second_brain.py turn-lineage --query "second brain" --limit 5
python3 second_brain.py turn-lineage --query "Overwind Hapa Turns" --backend overwind --limit 5
python3 second_brain.py turn-wisdom-cards --limit 5
```

`import-codex-game-skills` idempotently imports the curated local game-development atlas into Hapa Skill Cards and `skill_inventory`. The selection includes installed Godot, experimental Unreal, Unity ECS/DOTS, and Three.js skills plus the cached game-studio, playtest, Phaser, UI, sprite, and web-asset skills. Upstream `SKILL.md` files remain canonical for execution details; the generated Hapa Cards own routing, provenance, and cross-node retrieval.

Use this after imports when the goal is to sharpen/enrich/connect/consolidate all turns. `--mode lightweight` is the routine path for preserving turn-card and skill-evidence lineage without a massive semantic scan. `--mode deep --dry-run` is the safe preflight before an explicit deep rebuild. `--since` selects turns or turn cards updated at or after an ISO timestamp, `--resume-after-turn-id` continues after a prior heartbeat/cursor in the current ordered scope, and `--changed-only` compares source signatures from the latest matching successful run so a no-change rerun selects zero turns. Scoped runs clear and rebuild only selected turn links; full-scope runs still rebuild the whole lineage surface. Live lineage refreshes compute on a scratch SQLite copy and promote derived lineage tables back into the live DB only after the scratch run succeeds. Existing master skills receive additional turn evidence through `skill_evidence`; similar repeated asks become linked turn-skill clusters; unmatched repeated asks remain as incremental turn-skill cards for later review.

For large cross-app retrieval, mirror the compact Hapa Turn state into Overwind after the refresh stack:

```bash
cd "$HAPA_OVERWIND_ROOT"
python3 -m hapa_overwind sync
python3 -m hapa_overwind native-sync
python3 -m hapa_overwind lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 -m hapa_overwind lineage-candidates-batch --input /tmp/lineage-requests.json --type hapa_turn_card --type hapa_wisdom_card
python3 -m hapa_overwind content-candidates "Hapa Protocol" --type wiki_article
python3 -m hapa_overwind content-candidates "turn lineage" --type content_item
```

Second Brain remains the source of truth for raw chat text and full skill evidence. For Hapa Cards, Overwind Postgres is the acknowledged append-only subscriber truth; Redis and Elasticsearch are rebuildable serving projections. Compact non-Card thread, turn, result-link, content item, content chunk, and wiki article records remain retrieval mirrors. Deep `refresh-turn-lineage` uses Overwind batch Elasticsearch retrieval before Second Brain reranks the wider pool; SQLite semantic tables remain the raw-data write owner and bounded failure fallback.

In addition to those rebuildable mirrors, Overwind now polls `hapa_turn_cards`, `turn_wisdom_cards`, and `agent_notes` through private read-only origin profiles. Replacement and stale-row deletion append immutable revisions or tombstones instead of standing in for history. Second Brain remains the writer; the adapter preserves structured IDs, platform/model or agent attribution, source references, result metadata, and private visibility. See `$HAPA_OVERWIND_ROOT/docs/FLEET_CARD_ORIGIN_ADAPTERS.md`.

Heavy lineage runs are protected by both the local file lock and a Redis single-writer lease at `overwind:job:lease:turn-result-lineage`. The lease TTL defaults to `14400` seconds and can be changed with `HAPA_LINEAGE_REDIS_LEASE_TTL_SECONDS`; the Redis CLI path defaults to `/opt/homebrew/bin/redis-cli` and can be changed with `HAPA_OVERWIND_REDIS_CLI`. A second run should return locked rather than starting another scan.

Each deep or lightweight run also emits progress snapshots to `turn_result_run_heartbeats` and to Redis at `overwind:job:progress:turn-result-lineage:<run_id>`. Progress keys default to a seven-day TTL via `HAPA_LINEAGE_REDIS_PROGRESS_TTL_SECONDS=604800`. The snapshot includes stage, turn index, last turn id, counts, elapsed seconds, max RSS memory, DB/WAL/SHM sizes, backend mode, and Redis key metadata. Results include `incremental_scope` with candidate counts, selected turn IDs, resume status, unchanged skipped count, and whether the run was full-scope. For a code `143`/SIGTERM-style termination, inspect the most recent progress key first, then the `turn_result_runs.metadata_json.last_heartbeat` and `turn_result_run_heartbeats` rows for completed promoted runs.

Second Brain also exposes an Overwind client/probe so enrichment adapters can test the route without leaving this CLI:

```bash
python3 second_brain.py overwind-status
python3 second_brain.py overwind-lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 second_brain.py overwind-content-candidates "Hapa Protocol" --type wiki_article
python3 second_brain.py overwind-lineage-parity --query Overwind --limit 5
python3 second_brain.py overwind-lineage-parity-suite --per-platform 1
python3 second_brain.py overwind-lineage-benchmark --limit 10 --batch-size 20
python3 second_brain.py turn-lineage --query "Overwind Hapa Turns" --backend overwind
```

`overwind-lineage-parity` is a read-only sample probe. It compares the old SQLite semantic candidate pools against the Overwind content-candidate pools, reports overlap ratios by role, and verifies that exact term hints are flowing through the Overwind content index. Keep it in the loop before broad live deep refreshes.

`overwind-lineage-parity-suite` is the broader fixture gate. By default it selects high-Hapa Codex, ChatGPT, Grok, Hermes, and NotebookLM turns, checks that Hapa Turn Card links remain stable, and separates true retrieval misses from acceptable ranking differences.

`overwind-lineage-benchmark` measures the same Overwind batch candidate path, reports p50/p95 batch latency, corpus and Elasticsearch index sizes, memory deltas, hit coverage, failure modes, and full-corpus growth projections.

## Capability Maps

```bash
python3 second_brain.py agents --query Hermes
python3 second_brain.py ecosystem-map --query ".hapaCatalog" --limit 10
python3 second_brain.py node-skills --query "catalog" --limit 10
python3 second_brain.py node-capability-skills --query "video"
python3 second_brain.py capability-bridges --query "Codex"
python3 second_brain.py node-space
```

Commands return JSON unless the existing command is explicitly text-oriented, such as `article` and `turn-response`.

`.hapaCatalog` should resolve to the canonical `hapa-catalog-node` description: a local-first Card Multiverse, Storefront, commerce, merchandising, composition, entitlement, governed analytics, and retail/distribution operating environment whose registry-linked Operator Shells carry scoped mission, policy, capital, decisions, actions, outcomes, and learning. Queries for `.hapaCatalog`, `Card Multiverse`, `Deck Builder`, `Avatar Equip`, `Owned`, `Storefront`, `semantic query`, `governed metric`, `Watches`, `Reports`, or `Data Health` should return the canonical Catalog node/article. Refresh `ecosystem-map`, `node-skills`, and `capability-bridges` after its manifest or Wiki page changes.

Its Card contract should also resolve: Catalog owns commerce/governance authoring, publishes immutable events through a durable outbox, and consumes Overwind as acknowledged Card subscriber truth. Postgres owns accepted history/lineage, Redis hot heads/streams, and Elasticsearch search/sort/facets; Catalog attaches locally owned commerce projections after candidate selection.

Canonical surface details remain source-linked at `$HAPA_CATALOG_ROOT/docs/{INDEX,SURFACE_CENSUS,API_REFERENCE,CLI,HAPA_CATALOG_FEATURE_GUIDE}.md`. Second Brain is a retrieval projection and must not override newer repository implementation or manifest truth.
## Curated Article Refresh

Refresh one already-registered Second Brain article from its curated Markdown
file under the configured article root, without rebuilding the private database.
The command preserves the article's registered metadata, refreshes its FTS row,
and returns only status, source path, size, and digest metadata. Validate first:

```bash
python3 second_brain.py refresh-article hapa-protocol-standards --dry-run
python3 second_brain.py refresh-article hapa-protocol-standards
python3 second_brain.py index-v2
```

The slug is restricted to lowercase letters, numbers, and hyphens; the source
must remain directly below the configured article root and the article must
already exist in Second Brain.
# Additive context-pack review CLI

For narrow changed-document indexing, use `python3 -B protocol_catalog.py --help`
and [the protocol catalog](PROTOCOL_CATALOG.md). Dry-run/check do not rebuild
the DB; apply preserves revision history and updates only selected article/FTS
rows. Do not run a global `index-v2` after this scoped path.

`python3 second_brain.py context-pack --manifest` describes the bounded,
read-only purpose-shaped pack compiler. Private reads require `--access-file`
and an authorized exact namespace. See [usage and limits](CONTEXT_PACKS.md).

## Independent logical agent memories

`python3 -B agent_memory.py capabilities` describes the bounded `provision`,
`append`, `status` and author-only `context` commands. Writes require an explicit
private namespace/provisioner grant and default to dry-run. See
[exact contract and limits](AGENT_MEMORY.md); no service or schema migration is needed.

## Shared character layers

`python3 -E -s -B character_memory.py capabilities` describes the exact-ID
`read`, `save`, `history` and `provision` owner route. Saves use revision/digest
conflict checks and default to dry-run. See [contract and limits](CHARACTER_MEMORY.md).

## Character history v2 and Writer checkpoints

`character_memory.py` adds exact revision/as-of reads, metadata history pages,
selected hash-chain verification and append-only Writer project checkpoints.
New writes require structured sources and provenance. See
[the v2 owner contract](CHARACTER_MEMORY.md) for request envelopes, strict restores,
project grants and configurable transport budgets; no per-layer or lifetime
history authoring quota remains. The v1 source guide is preserved alongside it.


## Scoped emoji and node owners

`python3 -E -s -B emoji_memory.py capabilities` is DB-free. Explicit emoji read/
write and frozen import contracts are in [EMOJI_MEMORY.md](EMOJI_MEMORY.md).
`python3 -E -s -B node_registration.py --help` describes the separate query-only
registration dry run and explicit apply; see [NODE_REGISTRATION.md](NODE_REGISTRATION.md).
These standalone modules do not modify the legacy `second_brain.py` parser or
create automatic HTTP/UI integration. Use the existing DB; no broad import or
refresh is needed. [Source review limits](LOCAL_GIT_REVIEW_2026-10-22.md).
