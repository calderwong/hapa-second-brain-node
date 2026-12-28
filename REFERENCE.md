# Preserved extended reference

Captured from README.md on 2026-09-26 before the concise entry split.
The prior body below is preserved verbatim. Start with the current [README](README.md)
and current AGENTS instructions; historical examples are not execution authority.

---

# Hapa Second Brain

**Hapa agent entry:** retrieve `hapa-shared-grounding-v1` then
`hapa-agent-start-v1` through the articles API/CLI. Their source is the front
door's `docs/HAPA_SHARED_GROUNDING.md` and `docs/AGENT_START.md`.
The [protocol awareness ledger](docs/PROTOCOL_AWARENESS.md) distinguishes exact
revision/context exposure, reported reading and application—not internalization.

[Agent onboarding and scoped protocol upkeep](docs/PROTOCOL_CATALOG.md) explains
how to retrieve the current operating documents and keep their local article
projections current without rebuilding or exporting the private corpus.

### Purpose-shaped context review prototype

The additive [context-pack contract](docs/CONTEXT_PACKS.md) provides read-only,
exact-namespace, budgeted evidence packets through `context-pack`, with explicit
omissions and qualifier/challenge preservation. Open the local
[snapshot inspector](http://127.0.0.1:8767/context-packs.html) for the exact agent
payload. Initial source support is Living Rings notes, not the full turn corpus;
private HTTP remains disabled until explicitly configured/restarted.

<!-- HAPA_ECOSYSTEM_CONTEXT_START -->
## Hapa ecosystem context

Unless this repository explicitly declares a narrower, evidence-backed maturity for a particular capability, treat its Hapa-facing work as **First Pass / Prototype Stage**. Interfaces and workflows may change. There is no general promise of stability, compatibility, uptime, production support, or fitness for a particular use. A label such as **Core** describes current ecosystem importance, not production readiness; a declared release, verified state, MVP, scaffold, or archive status applies only to the named surface and supporting evidence.

Use Hapa as an artist kit. Apps and nodes are work surfaces or specialized paints; Cards and Decks are reusable swatches, recipes, constraints, and remembered techniques; agents are paintbrushes that apply and combine them; Hapa protocols keep the canvas attributable, bounded, and reversible. Start from the closest existing app, Card, agent pattern, or protocol as a **jump-off point**, adapt that pre-existing wisdom to the new problem, verify the result, and preserve source ownership, custody, licenses, attribution, and lineage.

Calder welcomes **for-profit and nonprofit teams and organizations** to suggest a clearly attributed ecosystem presence, service integration, public-interest pilot, connector, Card/Deck, agent route, or future decentralized-commerce experiment. This is an open invitation to explore, not a promise of partnership, acceptance, compatibility, decentralization, funding, commerce capability, or commercial outcome. Canonical guidance: `$HAPA_FRONT_DOOR_ROOT/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md` ([public copy](https://github.com/calderwong/hapa/blob/main/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md)).
<!-- HAPA_ECOSYSTEM_CONTEXT_END -->

## Place in the Hapa artist kit

Second Brain is the memory table beside the canvas. It lets humans and agents
find source-separated prior work, retrieve relevant evidence, and begin a task
from an existing Hapa Turn, Card, article, capability, or provenance trail
instead of starting from an empty prompt.

| Question | Truthful answer |
| --- | --- |
| Best jump-off point for | Private knowledge retrieval, AI-turn mining, source-aware context packets, capability discovery, taste/history synthesis, and durable agent notes. |
| Records it owns | Its private SQLite source rows, raw imported text, full evidence, derived tables, agent notes, retrieval indexes, and export lineage. |
| Neighboring Hapa capabilities | Wiki owns promoted canon pages; Lance may project/index; Lore chronicles accepted lessons; Overwind mirrors compact bounded records and owns acknowledged Card subscriber history. |
| Public repository boundary | Source code, schemas, docs, and approved static assets may be public. Live databases, chat text, histories, generated exports, WAL files, and operator-private payloads must remain outside Git. |
| What it does not do | A search result does not become canon, a mirror does not transfer source ownership, and a configured agent/provider is not proof that it participated. |

**Current state:** `active-local-private` means the source and Calder's local
runtime are actively used while the durable memory corpus remains private. It
does not promise a hosted service, shared dataset, stable external API, or
production support.

Universal Hapa Card Plane v1 is released. Second Brain retains raw private chat text, full evidence, and native derived-table authorship; Overwind Postgres owns acknowledged append-only Hapa Card subscriber history, Redis hot serving, and Elasticsearch search. Second Brain's standalone UI/API now defaults to `127.0.0.1:8767`; Overwind remains `127.0.0.1:8788`.

Local-first knowledge database and operator UI for YouTube history/transcripts, reading/listening history, and Prime Video watch history.

## What It Built

- `hapa_second_brain.db`: unified SQLite store.
- `content_items`: durable objects such as YouTube videos, books, audiobooks, movies, and shows.
- `hapa_wiki` / `hapa_wiki_page`: authored/curated wiki pages.
- `hapa_artifacts` / `hapa_source_artifact`: source material the wiki builds from.
- `hapa_cards` / `hapa_card`: card-shaped concepts, protocols, identities, and game/worldbuilding primitives.
- `exposures`: Calder's personal encounters: watched, read, listened, owned, acquired, shelved.
- `content_texts` and `content_chunks`: descriptions and transcript chunks with full-text search.
- `topics`, `item_topics`, `entities`, `item_entities`, and `edges`: graph structures for many relationships.
- `topic_groups` and `topic_group_members`: landing-page groupings that roll raw tags/topics into top-level categories with GPT Image hero assets and thumbnails.
- `grouping_refresh_registry`: source lineage, last refresh time, auto/manual cadence, next refresh, and manual refresh instructions for derived grouping surfaces.
- `.hapaCatalog`: indexed as `hapa-catalog-node` with Card Multiverse query/composition/provider governance, cross-source Storefront, Deck Builder, Avatar Equip, Owned entitlements, lineage/history, source reveals, governed analytics, in-app Guide, Operator Shells, board, and Overwind origin/subscriber contracts available to search, context, ecosystem-map, and node-skill retrieval. Catalog owns local commerce/composition/merchandising/analytics projections; Overwind owns acknowledged Card identity/history.
- `kanban_project_id` and `kanban_url` on node/capability payloads: direct ingress from Second Brain node views back to the owning Overwatch Kanban board when a board exists.
- `wiki_articles`: initial synthesis pages about cross-media knowledge patterns.
- `Production` UI/API dashboard: live media-created, card-rate, known-cost, unresolved-cost, queue, and runtime telemetry.
- `search_rank_features`: per-item/per-chunk/per-article rank signals for faster personal relevance scoring.
- `semantic_terms`: sparse semantic term index for hybrid retrieval without requiring a vector server.
- `chunk_summaries` and `knowledge_claims`: compact evidence summaries and extracted source claims.
- `hapa_song_library`, `spotify`, and `youtube_music`: music taste sources from the Hapa/Suno registry, local Spotify/GLITF taste artifact, and YouTube Music playlist exports.
- `taste_profile_terms`, `taste_profile_evidence`, and `taste_profile_axes`: the "What You're Into" abstraction layer across music, reading, watching, YouTube, wiki, cards, and artifacts.
- `enrichment_jobs`: queued work for future agents: dense embeddings, item summaries, and topic extraction.
- `agent_notes`, `agent_runs`, and `embeddings`: extension points for later agents to improve the system.
- `agent_context_items`, `knowledge_provenance`, `topic_overview`, `search_ready_items`, and `claim_overview`: agent-friendly SQL views.

## Run The App

```bash
python3 hapa_second_brain/second_brain.py serve --host 127.0.0.1 --port 8767
```

Open:

```text
http://127.0.0.1:8767
```

## Data Boundary

The source tree is now configured to stay GitHub-light while durable memory data stays private. By default the app still reads the local `hapa_second_brain.db`, but the runtime also supports vault-backed paths:

```bash
export HAPA_SECOND_BRAIN_DATA_ROOT="$HAPA_VAULT_ROOT/databases/second-brain"
export HAPA_SECOND_BRAIN_DB="$HAPA_SECOND_BRAIN_DATA_ROOT/live/hapa_second_brain.db"
export HAPA_SECOND_BRAIN_ARTICLE_ROOT="$HAPA_VAULT_ROOT/collections/second-brain/articles"
export HAPA_SECOND_BRAIN_LORA_ROOT="$HAPA_VAULT_ROOT/collections/second-brain/lora-training"
export HAPA_SECOND_BRAIN_EXPORT_ROOT="$HAPA_SECOND_BRAIN_DATA_ROOT/exports"
```

See `docs/DATA_BOUNDARY.md` and `hapa-node.json` before moving DBs, generated articles, or LoRA datasets. Do not publish live DBs, WAL/SHM files, generated article exports, LoRA datasets, `tmp/`, or `public/generated/`.

## Desktop App

This project now has an Electron desktop shell that starts the same local Python server and loads the existing operator UI.

```bash
cd hapa_second_brain
npm install
npm start
```

The source launcher is:

```bash
./launch_hapa_second_brain_desktop.command
```

To refresh the Desktop launcher:

```bash
./scripts/create_desktop_launcher.sh
```

That creates:

```text
~/Desktop/Launch Hapa Second Brain.command
```

## CLI

```bash
python3 hapa_second_brain/second_brain.py health --deep
python3 hapa_second_brain/second_brain.py capabilities
python3 hapa_second_brain/second_brain.py smoke --dry-run
python3 hapa_second_brain/second_brain.py stats
python3 hapa_second_brain/second_brain.py search "AI agents" --mode hybrid
python3 hapa_second_brain/second_brain.py context "fantasy systems" --mode semantic
python3 hapa_second_brain/second_brain.py search ".hapaCatalog" --limit 10
python3 hapa_second_brain/second_brain.py node-skills --query "catalog" --limit 10
python3 hapa_second_brain/second_brain.py article hapa-second-brain-orientation
python3 hapa_second_brain/second_brain.py refresh-article hapa-protocol-standards --dry-run
python3 hapa_second_brain/second_brain.py index-v2
python3 hapa_second_brain/second_brain.py import-music
python3 hapa_second_brain/second_brain.py taste
python3 hapa_second_brain/second_brain.py refresh-topic-groups
python3 hapa_second_brain/second_brain.py topic-groups --slug hapa-worldbuilding-lore
python3 hapa_second_brain/second_brain.py sync-status --check
python3 hapa_second_brain/second_brain.py grouping-refresh
python3 hapa_second_brain/second_brain.py refresh-grouping-registry
python3 hapa_second_brain/second_brain.py auto-refresh-groups --dry-run
python3 hapa_second_brain/second_brain.py listen-sync --interval 600
python3 hapa_second_brain/second_brain.py install-hermes-profile-protocol
python3 hapa_second_brain/second_brain.py refresh-agents
python3 hapa_second_brain/second_brain.py install-provider-cost-survey
python3 hapa_second_brain/second_brain.py provider-costs --hosted --task video --limit 5
python3 hapa_second_brain/second_brain.py install-card-rates-ledger
python3 hapa_second_brain/second_brain.py card-rates --status unknown-rate --limit 5
python3 hapa_second_brain/second_brain.py production-dashboard --limit 20
python3 hapa_second_brain/second_brain.py export-flat --format markdown
python3 hapa_second_brain/second_brain.py chunk-flat-export tmp/exports/hapa-second-brain-flat-YYYYMMDD-HHMMSS.md
```

`chunk-flat-export` turns a large Markdown or text export into labeled 10 MB parts plus a Markdown chunk index, so the export can be uploaded, reviewed, or transferred in manageable pieces.

`listen-sync` is intentionally listener-safe. It fingerprints watched sources quickly and marks noisy live session stores, such as active Codex/Hermes sessions, without constantly launching deep imports. Use explicit commands for heavier enrichment:

```bash
python3 hapa_second_brain/second_brain.py import-ai-chats
python3 hapa_second_brain/second_brain.py import-music
python3 hapa_second_brain/second_brain.py refresh-skills
python3 hapa_second_brain/second_brain.py import-codex-game-skills
python3 hapa_second_brain/second_brain.py refresh-turn-skills --max-skills-per-turn 4
python3 hapa_second_brain/second_brain.py refresh-ecosystem-map
python3 hapa_second_brain/second_brain.py refresh-turn-lineage --mode lightweight --wisdom-limit 160
python3 hapa_second_brain/second_brain.py refresh-turn-lineage --mode lightweight --changed-only --limit 200
python3 hapa_second_brain/second_brain.py refresh-turn-lineage --mode deep --dry-run --limit 6106 --wisdom-limit 160
python3 hapa_second_brain/second_brain.py refresh-capability-bridges
python3 hapa_second_brain/second_brain.py refresh-grouping-registry
python3 hapa_second_brain/second_brain.py sync-ecosystem --full
```

After AI chat import or turn-lineage refreshes, mirror compact turn state into Overwind for broad retrieval and hot lookup:

```bash
cd "$HAPA_OVERWIND_ROOT"
python3 -m hapa_overwind sync
python3 -m hapa_overwind native-sync
python3 -m hapa_overwind lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 -m hapa_overwind content-candidates "Hapa Protocol" --type wiki_article
```

Second Brain owns raw private chat text and full evidence tables. For Hapa Cards, Overwind Postgres is the acknowledged append-only subscriber truth; Redis and Elasticsearch are rebuildable serving projections. For non-Card retrieval, Overwind mirrors compact Hapa threads, turns, result links, content items, content chunks, and wiki articles without replacing Second Brain's source ownership. Deep turn-lineage refreshes use Overwind batch retrieval with SQLite semantic tables retained as the failure fallback and exact raw-data write owner.

Second Brain exposes the same retrieval route for agents that enter through this node:

```bash
python3 hapa_second_brain/second_brain.py overwind-status
python3 hapa_second_brain/second_brain.py overwind-lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 hapa_second_brain/second_brain.py overwind-content-candidates "Hapa Protocol" --type wiki_article
python3 hapa_second_brain/second_brain.py overwind-lineage-parity --query Overwind --limit 5
python3 hapa_second_brain/second_brain.py overwind-lineage-parity-suite --per-platform 1
python3 hapa_second_brain/second_brain.py overwind-lineage-benchmark --limit 10 --batch-size 20
python3 hapa_second_brain/second_brain.py turn-lineage --query "Overwind Hapa Turns" --backend overwind --limit 5
```

## API

- `GET /api/health`
- `GET /api/capabilities`
- `GET /api/smoke?dry_run=1`
- `GET /api/export/flat?format=markdown|text&limit=&include_relations=0|1&include_chunks=0|1`
- `GET /api/stats`
- `GET /api/items?q=&source_system=&medium=&kind=&limit=`
- `GET /api/items/{item_id}`
- `GET /api/search/hybrid?q=&mode=hybrid|keyword|semantic|graph&source_system=&medium=&limit=`
- `GET /api/context?q=&mode=hybrid|keyword|semantic|graph&source_system=&medium=&limit=`
- `GET /api/actors?q=&group=creator|author|agent|maintainer|human|avatar|system&role=&source_system=&limit=`
- `GET /api/taste-profile?limit=`
- `GET /api/claims?q=&source_system=&limit=`
- `GET /api/enrichment/jobs`
- `GET /api/topics`
- `GET /api/topic-groups`
- `GET /api/topic-groups/{slug}`
- `POST /api/topic-groups/refresh`
- `GET /api/grouping-refresh?q=&grouping_id=&limit=`
- `POST /api/grouping-refresh/recompute`
- `GET /api/overwind/status`
- `GET /api/overwind/lineage-candidates?q=&types=hapa_turn&limit=&transport=auto|http|cli`
- `GET /api/overwind/content-candidates?q=&types=wiki_article&source_systems=&limit=&transport=auto|http|cli`
- `GET /api/sync/status?check=1`
- `POST /api/sync/refresh`
- `POST /api/sync/check`
- `GET /api/agents`
- `GET /api/capability-bridges`
- `GET /api/provider-costs?provider=&model=&task=&query=&local=1&hosted=1&limit=`
- `GET /api/provider-costs/rows?provider=&model=&task=&query=&local=1&hosted=1&limit=`
- `GET /api/card-rates?provider=&model=&task=&status=&query=&card_id=&limit=`
- `GET /api/card-rates/summary`
- `GET /api/node-capability-skills?limit=` includes `kanban_project_id` and `kanban_url` on board-owned node/capability records.
- `GET /api/production-dashboard?limit=` includes production totals plus `cost.savings` for local image records, inferred local runtime, and avoided-cost comparisons against Imagen, fal Flux, and Veo replacement scenarios.
- `GET /api/articles`
- `GET /api/articles/{slug}`
- `POST /api/agent/notes`

Agent note body:

```json
{
  "target_type": "item",
  "target_id": "youtube:VIDEO_ID",
  "agent_name": "agent-name",
  "note_type": "observation",
  "body_md": "What the agent learned, with provenance.",
  "confidence": 0.72,
  "provenance": {"source": "api/context"}
}
```

## Rebuild

```bash
python3 hapa_second_brain/second_brain.py build
```

To refresh only the search/rank/claim layer after agents add notes or source data changes:

```bash
python3 hapa_second_brain/second_brain.py index-v2
```

The current build imports:

- YouTube DB: `$HAPA_YOUTUBE_DB` (or `$HAPA_WIKI_ROOT/Raw/YouTube/youtube-watch-history-v2.sqlite`)
- Reading/listening DB: `reading_listening_inventory.db`
- Prime Video DB: `amazon_prime_inventory.db`
- Hapa song registry: `$HAPA_WIKI_ROOT/Raw/Suno Library/hapa_song_registry.json`
- Hapa music index: `$HAPA_WIKI_ROOT/Raw/Music/hapa-music-page-index.json`
- YouTube Music playlist export: `$HAPA_ARTIFACTS_ROOT/Takeout/YouTube and YouTube Music/playlists`
- Spotify taste artifact: local `bootLoadSpotify.txt.html` NotebookLM exports. A raw Spotify track-row export was not present in the scanned workspace.

## Agent Model

For a question like "what does Calder know about AI agents?":

1. Call `/api/context?q=AI%20agents`.
2. Use `what_i_know` as topic-level orientation.
3. Use `how_i_know_it` as source-item evidence.
4. Use `where_i_know_it_from` for transcript/description snippets.
5. Use `wiki_maps` for synthesized articles.
6. Add improvements through `POST /api/agent/notes`.

## Hapa Protocol Standard

The app follows the local Hapa node minimum: `README.md`, `AGENTS.md`, docs, loopback health, capabilities, CLI parity, and deterministic smoke output.

```bash
python3 hapa_second_brain/second_brain.py smoke --dry-run
curl http://127.0.0.1:8767/api/capabilities
```

Supporting docs:

- `AGENTS.md`
- `docs/HAPA_PROTOCOL_PARITY.md`
- `docs/API.md`
- `docs/CLI.md`
- `docs/AI_CHAT_TURN_MINING.md`
- `docs/GROUPING_REFRESH_PROVENANCE.md`
- `docs/GROUPING_AUTO_REFRESH_PLAN.md`

## AI Chat Turn Mining

Codex, Grok, ChatGPT, NotebookLM, Gemini, Antigravity, Windsurf, and Hermes conversations can be mined into raw AI chat rows, Hapa turns, Hapa Turn Cards, attribution, and turn search.

```bash
python3 hapa_second_brain/second_brain.py import-ai-chats
python3 hapa_second_brain/second_brain.py turn-sources --platform codex --limit 20
python3 hapa_second_brain/second_brain.py turns --platform grok --limit 10
```

Operational notes, source paths, and the May 29, 2026 Codex/Grok review are in `docs/AI_CHAT_TURN_MINING.md`.

For a full turn-card lore pass after import, run the sharpen/enrich/connect/consolidate sequence in `docs/AI_CHAT_TURN_MINING.md`. The May 30, 2026 local pass covered 6,106 AI turns and 6,106 Hapa Turn Cards, produced 409 turn-skill clusters and 23,734 examples, attached 390 clusters to existing master skills, left 19 as incremental turn-skill cards, and rebuilt 16,374 capability bridge connections.

## Hermes Profiles

Hermes is represented as a base agent plus three profile agents: Conviction, Love, and Truth. The profile protocol is installed as wiki article `hermes-profile-protocol-love-truth-conviction` and as four generated Hapa protocol cards under `Generated/HermesProfiles/*`.

Use `GET /api/agents?q=Hermes` or:

```bash
python3 hapa_second_brain/second_brain.py agents --query Hermes
```

Agents should name which profile they are invoking, why they are invoking it, what objective it should sharpen, and what downstream Hapa node/card/wiki/result changed because of it.

## Related Hapa nodes

- [Hapa Worldbuilding Wiki](https://github.com/calderwong/hapa-worldbuilding-wiki) — Canon destination and source graph for promoted knowledge, pages, cards, and provenance.
- [Hapa Lance Node](https://github.com/calderwong/hapa-lance-node) — Index/projection layer for chunks, embeddings, and multimodal source records.
- [Hapa Lore Node](https://github.com/calderwong/hapa-lore-node) — Chronicle/search node for turning learned context into searchable operator memory.
- [Hapa Overwatch Kanban](https://github.com/calderwong/hapa-overwatch-kanban) — Board engine receiving Second Brain node/capability ingress links.
- [Hermes](https://github.com/calderwong/hermes) — Agent desktop that can use Second Brain context and profiles.
- [Overwatch](https://github.com/calderwong/overwatch) — Operations spine for custody, sync status, and source-boundary review.

## Publication and license boundary

The Hapa-specific application and integration work is attributed to Hapa.ai /
Calder Wong unless a file or imported record states otherwise. Imported source
records retain their original authorship and terms. The repository is
under AGPL-3.0-or-later with additional terms, see `LICENSE` and `NOTICE.md`.
Public source visibility does not grant access to the private corpus or permission to republish imported material.
