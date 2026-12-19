# AI Chat Turn Mining

This node mines exported AI conversations into raw source rows, paired Hapa turns, Hapa Turn Cards, attribution records, and targeted FTS rows.

## Source Paths

- Codex Desktop rollouts: `$CODEX_HOME/sessions/**/rollout-*.jsonl`
- Codex session index: `$CODEX_HOME/session_index.jsonl`
- Codex state DB: `$CODEX_HOME/state_5.sqlite`
- Grok DOM captures: `$HAPA_ARTIFACTS_ROOT/grok-exports/grok-*.json`
- Grok CLI sessions: `$GROK_HOME/sessions/**/chat_history.jsonl`
- Grok CLI event timestamps: `$GROK_HOME/sessions/**/events.jsonl`

`listen-sync` is intentionally lightweight and does not deep-import live AI chat histories. Run explicit turn-mining commands when new sessions or captures should become Hapa Turn Cards.

## Commands

```bash
python3 second_brain.py import-ai-chats
python3 second_brain.py turn-sources --platform codex --limit 20
python3 second_brain.py turn-sources --platform grok --limit 20
python3 second_brain.py turns --platform codex --query "Hapa" --limit 10
python3 second_brain.py turns --platform grok --limit 10
python3 second_brain.py turn-profile --limit 5
```

`import-ai-chats` is idempotent, but it is currently a full-scope importer. On a large local DB it may reprocess older large Codex rollout files before reaching newer sessions, then refresh AI turn search. Prefer running it when there is enough time for a broad refresh.

## May 29, 2026 Review

On May 30, 2026, the environment review found six Codex rollout files under `$CODEX_HOME/sessions/2026/05/29` that were not yet represented as `codex_rollout_jsonl` sources. Two May 28 rollout files had also changed on May 29 and were refreshed.

Targeted import result:

- Codex files refreshed: 8
- Codex messages normalized: 4,193
- Codex turns and Hapa Turn Cards created/refreshed: 36
- Codex assets attached: 1
- Targeted Codex FTS rows refreshed: 36
- Grok DOM captures visible locally: 1
- Grok messages normalized: 60
- Grok turns and Hapa Turn Cards refreshed: 30

Post-review totals:

- Codex rollout sources: 44
- Codex turns: 700
- Grok sources: 1
- Grok turns: 30
- Hapa Turn Cards: 6,087
- AI turn FTS rows: 5,950

No May 29 Grok capture file was present under `grok-exports`; the only visible Grok capture was captured at `2026-05-27T18:58:13.237+00:00`. To mine additional Grok conversations, first save a read-only Grok DOM capture JSON into the Grok export directory, then run `import-ai-chats` or a targeted refresh.

## July 10, 2026 Review

A full-scope import and consolidation pass completed successfully on July 10, 2026:

- Sources: 366
- Threads: 4,152
- Messages: 448,790
- Hapa Turns and Turn Cards: 7,268 each
- Assets: 5,479
- New turns/cards since the pre-run baseline: 88
- Codex rollout files refreshed: 39; unchanged rollout files: 160
- Active Codex rollouts were skipped safely while still being written
- Final turn-skill state: 412 clusters, 28,377 examples, 13,609 links, complete turn/card coverage
- Lightweight lineage: 86,589 learning links, 7,268 result links, 160 retained Lore/wisdom cards
- Registries: 139 nodes, 278 node skills, 5,086 node-skill links, 9 agents, 9 harnesses, 1,027 agent/harness capability links
- Capability bridges: 14,760

The importer correctly skipped active rollout files instead of treating in-progress sessions as complete turns. Re-run the idempotent import after those sessions close if the absolute latest active task must be included.

The July pass also refreshed the accelerated Postgres, Elasticsearch, and Redis mirrors after final consolidation. Second Brain remains the source of truth for exact raw text and full skill evidence.

## Grok CLI

The miner also reads local Grok CLI state from `~/.grok`. Grok CLI import keeps the platform as `grok` and distinguishes CLI evidence with source types:

- `grok_cli_active_sessions_json`
- `grok_cli_chat_history_jsonl`

Exact Calder prompts are extracted from `<user_query>...</user_query>` rows in `chat_history.jsonl`. Assistant messages, tool calls, tool results, and reasoning summaries become the response trail. `events.jsonl` supplies turn start/end timestamps. Generated media paths recorded in tool results are attached as `ai_chat_assets` when the files still exist.

## Sharpen, Enrich, Connect, Consolidate

After new AI conversations are imported, run the sharpen/enrich/connect/consolidate stack to push turn-card lore back into skill cards, node skills, agents, lineage, wisdom cards, and capability bridges.

```bash
python3 second_brain.py refresh-skills
python3 second_brain.py refresh-turn-skills --max-skills-per-turn 4
python3 second_brain.py refresh-topic-map
python3 second_brain.py refresh-ecosystem-map
python3 second_brain.py refresh-node-skills
python3 second_brain.py refresh-agents
python3 second_brain.py refresh-turn-skills --max-skills-per-turn 4
python3 second_brain.py refresh-topic-map
python3 second_brain.py refresh-turn-lineage --mode lightweight --wisdom-limit 160
python3 second_brain.py refresh-turn-lineage --mode deep --dry-run --limit 6106 --wisdom-limit 160
python3 second_brain.py refresh-capability-bridges
```

`refresh-skills` appends turn evidence to existing master skills through `skill_evidence` when the turn matches known skill rules. `refresh-turn-skills` creates the more granular turn-skill cards in `turn_skill_clusters`, `turn_skill_examples`, and `turn_skill_links`. `refresh-turn-lineage --mode lightweight` is the routine post-import lineage pass; reserve `--mode deep` for explicit semantic rebuilds, and run it with `--dry-run` first. Use `--since`, `--resume-after-turn-id`, and `--changed-only` for chunked/restartable passes; changed-only compares turn/card/skill-evidence source signatures from the latest matching successful run so a no-change rerun selects zero turns. Both dry-runs and live refreshes compute on a scratch SQLite copy; live runs promote derived lineage rows back into the live DB only after the scratch run succeeds. Similar clusters keep `source_skill_id` and act as lore/examples for the existing skill card; unmatched clusters remain as incremental turn-skill cards so agents can reuse them without polluting the canonical master skill inventory.

Lineage refreshes are single-writer jobs. They use the local Second Brain file lock plus Redis lease `overwind:job:lease:turn-result-lineage` so a second heavy pass exits locked instead of competing over the same DB and Overwind indexes. Progress is written to `turn_result_run_heartbeats` and Redis key `overwind:job:progress:turn-result-lineage:<run_id>` with stage, turn index, last turn id, memory, elapsed time, DB/WAL sizes, backend mode, and counts. If a direct pass exits with code `143`, treat the Redis progress key as the crash ledger because SQLite scratch writes may not have promoted yet.

## Overwind Mirror

After import, turn-skill refresh, or lineage refresh, mirror compact Hapa Turn state into Overwind so large retrieval and hot-path serving can use Postgres/Elasticsearch/Redis instead of monolithic application-level scans:

```bash
cd "$HAPA_OVERWIND_ROOT"
python3 -m hapa_overwind sync
python3 -m hapa_overwind native-sync
python3 -m hapa_overwind lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 -m hapa_overwind lineage-candidates-batch --input /tmp/lineage-requests.json --type hapa_turn_card --type hapa_wisdom_card
python3 -m hapa_overwind content-candidates "Hapa Protocol" --type wiki_article
python3 -m hapa_overwind content-candidates "turn lineage" --type content_item
```

Second Brain remains the source of truth for raw chat text and the full `skill_evidence` corpus. For Universal Hapa Cards, released v1 makes Overwind Postgres the acknowledged append-only subscriber truth; Redis and Elasticsearch are rebuildable serving projections. Compact non-Card threads, turns, result links, content items, chunks, and wiki articles remain ownership-safe retrieval mirrors. Deep lineage refreshes use Overwind batch Elasticsearch retrieval with SQLite semantic tables retained as the failure fallback. See `$HAPA_OVERWIND_ROOT/docs/SECOND_BRAIN_OVERWIND_LINEAGE_ARCHITECTURE.md` and `UNIVERSAL_HAPA_CARD_PLANE_V1_RELEASE.md`.

When the agent is operating from Second Brain, use the local client/probe:

```bash
python3 second_brain.py overwind-status
python3 second_brain.py overwind-lineage-candidates "Overwind Hapa Turns" --type hapa_turn
python3 second_brain.py overwind-content-candidates "Hapa Protocol" --type wiki_article
python3 second_brain.py overwind-lineage-parity --query Overwind --limit 5
python3 second_brain.py turn-lineage --query "Overwind Hapa Turns" --backend overwind --limit 5
```

May 30, 2026 local review totals after the wide pass:

- AI turns and Hapa Turn Cards: 6,106 each
- Turn-skill clusters: 409
- Turn-skill examples: 23,734
- Turn-skill links: 13,352
- Turns covered by turn-skill examples: 6,106
- Clusters attached to existing master skills: 390
- Incremental turn-skill clusters: 19
- Turn learning links: 85,709
- Turn result links: 42,765
- Turn wisdom cards: 160
- Capability bridge connections: 16,374
- Master skills: 55
- Skill evidence rows: 1,202,118, including 66,847 from AI chat turns

Platform turn-skill coverage after this pass:

- ChatGPT: 3,460 turns, 13,741 examples
- NotebookLM: 1,037 turns, 4,105 examples
- Codex: 700 turns, 2,797 examples
- Hermes: 496 turns, 1,444 examples
- Windsurf: 362 turns, 1,445 examples
- Grok: 49 turns, 194 examples
- Antigravity: 2 turns, 8 examples

High-signal incremental clusters included code debugging, general knowledge application, music media, image generation, design, wiki curation, creative writing, data ingestion, Hapa lore, and technical architecture. Treat these as candidate skills until repeated usage or human review promotes them into the master skill rules.

## Verification

After a turn-mining run, use:

```bash
python3 -m py_compile second_brain.py
node --check public/app.js
python3 second_brain.py turn-profile --limit 5
sqlite3 hapa_second_brain.db "PRAGMA quick_check;"
```

`PRAGMA quick_check` returned `ok` after the May 30 targeted review.

## Reconcile a pinned cohort before recovery

These local prototype tools separate evidence collection, owner import and downstream verification. The existing broad import and older cursor readers do not enforce this gate. Never infer history coverage from their success.

- Freeze each authorized account, channel, source revision, reader version and cutoff separately. Keep unknown boundaries open. Compare an independent ordered inventory with the oldest and newest records, native conversation, message, parent, branch and role, the body digest and revision. Record duplicates, omitted text, unreadable items, content changes and late arrivals separately. Compare full source occurrences before deduplicating for a human activity count.
- `turn_integrity.capture` checks a single newest-first chain against an independent ordered inventory. Each member binds the entire turn including item order and any exposed branch fields. The caller must establish inventory provenance and scope. Only an exact resumed suffix may overlap. An inventory match speaks only for those supplied fields and that snapshot. Without independent evidence even a clean end stays unproven. Reconcile a later snapshot as a delta.
- `python3 -B turn_integrity.py --db "$DB" --audit "$AUDIT" --sha256 "$PIN" --inbox "$INBOX"` uses query-only SQLite and local digest-named connector pages. It compares native ID and role with visible text, counting duplicate rows and versions separately. The audit contains `chatgpt_threads[].thread`, `anchors[].external` and `additional_chatgpt_sources[]`. A successful check can still report missing records. The absence of a cursor does not set the denominator.
- After owner review, omit `--inbox` and supply `--apply-cohort "$REVIEWED_DIGEST" --rollback "$POINT"` only for missing unpaired user text. Require an exclusive owner window, a verified restorable preimage certified by the contribution owner's `certify-preimage`, and an independently trusted audit pin. The command rechecks the database and preimage, inserts at most six records into existing threads in one transaction, and reopens for readback. It preserves the contribution writer's message identity. Message indexes record append order only. The source digest, native timestamp, revision, unknown pairing and audit digest stay on the message. No response, Turn Card, contribution, attribution, index refresh or derived metric is inferred. Recheck before retry after uncertain acknowledgment. Resolve conflicting evidence separately.
- Run `python3 -B - --db "$DB" --codex-home "$CODEX_HOME" --pins "$PINS" < "$LANE/codex_unit.py"` from the reviewed contribution owner directory containing `contribution_sources.py`. Private pins contain one SHA-256 of the registered session ID and one SHA-256 of the exact JSONL file per line, separated by a colon. The default checks up to four plain, single-input sessions with final answers. For an authorized owner pass, `--receipts "$UNIT"` creates private input receipts for `contribution_refresh.py --source codex` in an empty owner-only directory outside Git. Use the same immutable receipts on resume. Recheck after import for ordered prompt and reply bodies, source revision, occurrence, turn and card. Tool and attachment membership require separate verification.
- Keep private pins, receipts and evidence outside Git. Use a single verified rollback generation per confirmed change and preserve pending recovery points. Reconcile captured, indexed, paired, derived and served states independently. Human inputs may be unanswered. Agent executions, tool events, attachments, samples, model failures and abstentions need their own denominators. Only compare downstream editions with matching eligibility and source pins.

Run synthetic checks with `PYTHONPATH="$CONTRIBUTION_OWNER" python3 -B -m unittest test_turn_integrity test_codex_unit`. The Codex integration test skips when the contribution modules are unavailable.
