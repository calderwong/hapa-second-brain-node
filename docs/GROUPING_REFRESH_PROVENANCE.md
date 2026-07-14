# Grouping Refresh Provenance

Hapa Second Brain tracks grouping freshness in `grouping_refresh_registry`. Each row answers:

1. Where the grouping came from.
2. When it was last refreshed.
3. Whether it auto-refreshes.
4. If automatic, the cadence and next expected refresh.
5. If manual, the command or API route to refresh it.

## Surfaces

Current tracked surfaces include source-watch signatures, skill topic maps, topic landing groups, ecosystem connections, Hapa node skills, agent/harness registry rows, turn-skill cards, turn-result lineage, capability bridges, and timeline activity metrics.

## UI

Open the `Refresh Map` tab. Each grouping card shows last refresh, auto/manual state, source summary, output counts, and current record count. Selecting a card opens source tables, source paths, source commands, output tables/views, cadence, next refresh, and the manual refresh action.

Use `Refresh Registry` when you want the registry and wiki protocol article to be recomputed from the current database state.

## API

```bash
curl http://127.0.0.1:8767/api/grouping-refresh
curl -X POST http://127.0.0.1:8767/api/grouping-refresh/recompute
curl -X POST http://127.0.0.1:8767/api/grouping-refresh/auto-run \
  -H 'Content-Type: application/json' \
  -d '{"changed_only":true,"include_heavy":false}'
```

`GET /api/grouping-refresh` refreshes the registry rows from live table timestamps before returning them. `POST /api/grouping-refresh/recompute` also updates the wiki article `grouping-refresh-provenance-protocol`. `POST /api/grouping-refresh/auto-run` evaluates source signatures, dependencies, cooldowns, and optional heavy-run inclusion before running converted auto groupings.

## CLI

```bash
python3 second_brain.py grouping-refresh
python3 second_brain.py grouping-refresh --query "turn"
python3 second_brain.py refresh-grouping-registry
python3 second_brain.py auto-refresh-groups --dry-run
python3 second_brain.py auto-refresh-groups --include-heavy
python3 second_brain.py auto-refresh-groups --grouping-id agent_harness_registry --force
```

`grouping-refresh` returns the live registry payload. `refresh-grouping-registry` recomputes the durable registry and reinstalls the wiki protocol article. `auto-refresh-groups` runs the converted auto-refresh planner and records durable attempts in `grouping_refresh_runs`.

## Automatic Refresh Notes

All nine derived grouping surfaces now have source-aware auto-refresh plans. The runner still preserves every manual command as a recovery path. Heavy groupings use cooldowns and are skipped by listener-safe runs unless `include_heavy` is enabled; their auto path uses lightweight projections while full semantic/deep rebuilds remain manual maintenance commands.

## Auto-Refresh Conversion

The plan to convert the nine manual grouping surfaces into source-aware auto refreshes is in `docs/GROUPING_AUTO_REFRESH_PLAN.md`. The plan keeps manual commands as recovery paths, adds run-ledger evidence, and stages conversion from low-risk registries through heavy lineage and bridge maps.
