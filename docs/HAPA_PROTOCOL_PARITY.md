# Hapa Protocol Parity

This node follows `$HAPA_PROTOCOL_STANDARD_PATH` as its app-facing standard.

## Minimum Standard Status

| Standard | Status | Surface |
| --- | --- | --- |
| README | Ready | `README.md` |
| Agent guide | Ready | `AGENTS.md` |
| Public health | Ready | `/health`, `/api/health`, `/v1/health`, CLI `health` |
| Capabilities | Ready | `/capabilities`, `/api/capabilities`, `/v1/capabilities`, CLI `capabilities` |
| CLI parity | Ready | `health`, `capabilities`, `smoke`, `context`, `search`, sync/import commands |
| Smoke output | Partial / live producer issue unresolved | Reporter serialization guard tested; full live smoke not certified after cyclic-result failure on 2026-09-26 |
| Docs viewer | Ready | UI `Wiki` tab plus `/api/articles` |
| Provenance | Ready | context packs, claims, attribution, timeline, turn lineage, grouping refresh registry |
| Desktop wrapper | Ready | Electron shell in `desktop/` |
| Desktop launcher | Ready | `launch_hapa_second_brain_desktop.command`, Desktop launcher copy |

## Feature Spine

The canonical spine is still `second_brain.py`. The same functions back API routes, CLI commands, smoke checks, and UI payloads:

| Capability | UI | API | CLI |
| --- | --- | --- | --- |
| Context retrieval | Context, Items, Topics, Wiki | `/api/context`, `/api/search/hybrid`, `/api/items`, `/api/articles` | `context`, `search`, `item`, `article` |
| Purpose-shaped notes packs (review prototype) | Static snapshot inspector; populated visual flow not yet verified | Source routes gated; private HTTP not activated | `context-pack`; bounded whole-envelope UTF-8 bytes, notes-only |
| Scoped protocol indexing | Existing article projection | Existing article reads, no new mutation endpoint | `protocol_catalog.py`; revisions + scoped FTS |
| Provenance | Attribution, Actors, Timeline, Lineage | `/api/attribution/profile`, `/api/actors`, `/api/timeline`, `/api/turn-lineage` | `attribution-profile`, `actors`, `timeline`, `turn-lineage` |
| Node capabilities | Nodes + Skills, Node Space, Agents | `/api/node-capability-skills`, `/api/node-space`, `/api/agents`, `/api/capability-bridges` | `node-capability-skills`, `node-space`, `agents`, `capability-bridges` |
| Grouping refresh provenance | Refresh Map | `/api/grouping-refresh`, `/api/grouping-refresh/recompute` | `grouping-refresh`, `refresh-grouping-registry` |
| Sync/update | Refresh Map, Production, Telemetry | `/api/sync/status`, `/api/sync/check`, `/api/sync/refresh` | `sync-status`, `listen-sync`, `sync-ecosystem` |
| Media/training | Media Queue, LoRA, Production | `/api/media-queue`, `/api/lora-training`, `/api/provider-costs`, `/api/card-rates` | `media-queue`, `lora-training`, `provider-costs`, `card-rates` |
| Flat file export | Export | `/api/export/flat` | `export-flat`, `chunk-flat-export` |
| Protocol cards | Wiki, Context, Articles | `/api/articles`, `/api/context` | `article hapa-protocol-cards`, `article hapa-sequential-pass-triad-protocol`, `context` |

## Current Caveats

- `/api/capabilities` is local-loopback unlocked rather than token-authenticated. Keep the server bound to `127.0.0.1`.
- `smoke --dry-run` validates shape, files, stats, and read-only retrieval counts. It does not launch Electron.
- The Electron app is a source-root shell. Packaged builds should use `HAPA_SECOND_BRAIN_ROOT` or the default absolute source root to avoid copying the multi-GB database into an app bundle.
- Protocol Card articles live in `wiki_articles/` and should be re-indexed into the SQLite `wiki_articles` table before relying on app/API retrieval.
