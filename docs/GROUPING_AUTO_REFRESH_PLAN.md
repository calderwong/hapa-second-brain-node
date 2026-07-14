# Grouping Auto-Refresh Conversion Plan

This plan converts the nine manual `grouping_refresh_registry` surfaces into auto-refresh candidates without removing their manual commands. Auto-refresh should mean source-aware, lock-protected, and evidence-producing, not blind background churn.

## Shared Design

1. Keep `grouping_refresh_registry` as the operator-facing source of truth for origin, last refresh, auto status, cadence, next refresh, and manual fallback.
2. Add a refresh runner that evaluates source signatures, dependency order, cooldowns, and locks before invoking any heavy command.
3. Record each auto attempt in a run ledger with grouping id, trigger reason, source signature, command, status, counts before/after, started/finished timestamps, and error text when present.
4. Extend `metadata_json` for auto planning fields: `auto_candidate`, `auto_blockers`, `source_watch_keys`, `dependency_groupings`, `cooldown_seconds`, `expected_runtime_class`, and `last_source_signature`.
5. Expose the runner through CLI and API, for example `python3 second_brain.py auto-refresh-groups --changed-only` and `POST /api/grouping-refresh/auto-run`.
6. Show plan state in `Refresh Map`: auto candidate, blockers, dependency chain, last auto attempt, last source drift, next eligible run, and manual fallback.
7. Preserve explicit refresh commands as the recovery path for every grouping. Auto failures should mark the registry stale or failed, not hide the command that repairs it.

## Dependency Order

The safe order is source-first, then derived maps, then cross-surface joins:

1. `agent_harness_registry`
2. `skill_topic_map`
3. `topic_groups`
4. `hapa_node_skills`
5. `turn_skill_examples`
6. `turn_result_lineage`
7. `ecosystem_map`
8. `timeline_activity_metrics`
9. `capability_bridges`

`capability_bridges` should normally run last because it joins agent, skill, node, card, turn, and lineage outputs.

## Surface Plans

### Agent And Harness Registry

- Grouping id: `agent_harness_registry`
- Current command: `python3 second_brain.py refresh-agents`
- Trigger: skill directories, agent profile files, harness configs, and provider profile inventories change.
- Cadence: changed-source run from the listener, 30 minute cooldown, daily fallback check.
- Acceptance: registry row records source signatures, agent counts change only after a successful run, `/api/agents` remains healthy, and capability bridge refresh is queued when counts change.

### Skill Topic Map

- Grouping id: `skill_topic_map`
- Current command: `python3 second_brain.py refresh-topic-map`
- Trigger: content imports, wiki article updates, card imports, AI turn imports, skill inventory changes, or knowledge body changes.
- Cadence: changed-source run, 45 minute cooldown, nightly fallback check.
- Acceptance: topic link counts are recorded before/after, `topic_groups` is queued after success, and manual refresh remains available for bulk imports.

### Topic Landing Groups

- Grouping id: `topic_groups`
- Current command: `python3 second_brain.py refresh-topic-groups`
- Trigger: topic profile, item topic, skill topic, wiki, card, or ecosystem evidence changes.
- Cadence: run after `skill_topic_map` success when signatures changed, 30 minute cooldown.
- Acceptance: landing group counts stay at expected spec coverage, source and output tables are visible in `Refresh Map`, and API refresh parity is retained.

### Hapa Node Skills

- Grouping id: `hapa_node_skills`
- Current command: `python3 second_brain.py refresh-node-skills`
- Trigger: Hapa node records, master skills, cards, knowledge bodies, topics, or ecosystem connections change.
- Cadence: changed-source run, 30 minute cooldown, daily fallback check.
- Acceptance: node-skill counts are recorded, dependent `capability_bridges` is queued, and stale node paths are reported rather than silently dropped.

### Turn Skill Cards

- Grouping id: `turn_skill_examples`
- Current command: `python3 second_brain.py refresh-turn-skills --max-skills-per-turn 4`
- Trigger: new or changed AI chat turns, Hapa Turn Cards, skill inventory, topic labels, knowledge labels, agents, or node-skill routes.
- Cadence: run after chat imports or turn-card mining, 30 minute cooldown, daily fallback check.
- Acceptance: new turn skill examples are appended or updated idempotently, representative example counts are reported, and `capability_bridges` is queued after success.

### Turn Result Lineage

- Grouping id: `turn_result_lineage`
- Current command: `python3 second_brain.py refresh-turn-lineage --limit 6106 --wisdom-limit 160`
- Trigger: AI turns, media/source evidence, chunks, skill evidence, knowledge bodies, wiki articles, artifacts, cards, songs, or Hapa Turn Cards change.
- Cadence: queued changed-source run, 2 hour cooldown, nightly fallback check.
- Acceptance: auto refresh uses the lightweight lineage pass, run ledger captures mode/result count/duration, lineage refresh does not run concurrently with chat import, and the full semantic command remains the manual deep rebuild path.

### Hapa Ecosystem Connection Map

- Grouping id: `ecosystem_map`
- Current command: `python3 second_brain.py refresh-ecosystem-map`
- Trigger: Hapa nodes, wiki links, cards, artifacts, topic maps, node skills, or turn lineage changes.
- Cadence: changed-source run, 60 minute cooldown, daily fallback check.
- Acceptance: connection counts are recorded, source tables are shown in UI, and no map refresh runs while upstream node or topic refreshes are active.

### Timeline Activity Metrics

- Grouping id: `timeline_activity_metrics`
- Current command: `python3 second_brain.py refresh-timeline && python3 second_brain.py refresh-timeline-activity`
- Trigger: timeline events, actors, content items, node/card/turn metadata, or attribution heuristics change.
- Cadence: queued changed-source run, 2 hour cooldown, nightly fallback check.
- Acceptance: auto refresh uses the lightweight timeline projection from existing events, records mode/result count/duration, and keeps the full timeline rebuild as the manual deep maintenance path.

### Agent / Skill / Node Capability Bridges

- Grouping id: `capability_bridges`
- Current command: `python3 second_brain.py refresh-capability-bridges`
- Trigger: agent registry, master skills, Hapa node skills, cards, turn skills, or turn result lineage changed successfully.
- Cadence: run after dependencies, 60 minute cooldown, daily fallback check.
- Acceptance: bridge counts are recorded, dependency versions are attached to the run, and the runner skips this grouping when any required upstream grouping is stale or failed.

## Kanban Placement

The conversion work is tracked on the `hapa-app-hapa-second-brain` Overwatch Kanban board. Each manual grouping receives one plan card with acceptance checks matching the surface plan above.

Board path:

```text
$HAPA_OVERWATCH_KANBAN_ROOT
```

## First Implementation Slice

Start with the shared run ledger and `agent_harness_registry`, because it has clear filesystem sources and low downstream risk. Then add `skill_topic_map`, `topic_groups`, and `hapa_node_skills` before enabling heavy lineage and bridge refreshes.

## Implementation Status

Implemented in `second_brain.py`:

- `grouping_refresh_runs` ledger for durable auto attempts.
- `auto-refresh-groups` CLI.
- `POST /api/grouping-refresh/auto-run`.
- Source signatures from source tables, watched roots, and selected local skill/profile paths.
- Per-group dependencies, cadence/cooldown, runtime class, source watch keys, and run evidence in `metadata_json`.
- Refresh Map controls and run evidence display.
- `listen-sync` invokes the auto runner after actionable source changes; listener-safe mode skips heavy groupings unless full sync or heavy inclusion is requested.
- Heavy auto surfaces use safe lightweight rebuilds: turn lineage restores turn-to-card and turn-to-skill evidence, and timeline activity projects metrics from existing events. The original full semantic/deep rebuild commands remain documented as manual maintenance actions.
