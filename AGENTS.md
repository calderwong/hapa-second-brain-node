# AGENTS.md

## Purpose-shaped onboarding and scoped upkeep — 2026-09-26

Start with `$HAPA_FRONT_DOOR_ROOT/docs/HAPA_SHARED_GROUNDING.md`, then
`docs/AGENT_START.md` at that root (usual checkout: `Desktop/hapa`). Ground in
shared intentions, protocol purposes and the invitation to contribute or challenge;
retrieve the task's relevant evidence next, not the whole archive.
`docs/PROTOCOL_AWARENESS.md` describes exact revision + agent/instance/context
exposure receipts. Acknowledgement is reported reading, not proven internalization.
Second Brain is the primary knowledge entry point; native source owners retain
authority. See `docs/PROTOCOL_CATALOG.md` for bounded protocol indexing and
`docs/CONTEXT_PACKS.md` for the notes-only read-only compiler. The latter budgets
the whole UTF-8 envelope, unlike Linden's legacy selected-record `--max-chars`.
Private HTTP is not active merely because source exists. Required service
startup follows the front-door DEPENDENCY_START_POLICY and never releases
paused workloads, imports, owner delivery or sync/export holds.

<!-- HAPA_ECOSYSTEM_AGENT_CONTEXT_START -->
## Ecosystem stage and claim discipline

- Treat this repository's Hapa-facing work as **First Pass / Prototype Stage** unless the owning docs explicitly declare a narrower, evidence-backed maturity for the capability in scope. Never imply a general stability, compatibility, availability, support, or production-readiness guarantee.
- `Core` means important to current ecosystem operation, not production-ready. Preserve explicit local states such as released, verified, MVP, scaffold, deprecated, or archive/reference, and keep each claim bounded to its evidence.
- Use Hapa as an artist kit: apps/nodes are work surfaces or specialized paints, Cards/Decks are reusable swatches and recipes, agents are paintbrushes, and protocols keep the canvas attributable and reversible. Begin from the nearest existing app, Card, agent pattern, or protocol as a jump-off point; inspect it, adapt it, verify it, and write useful evidence back.
- Preserve origin ownership, custody, authority, privacy, licenses, upstream attribution, and lineage. Hapa presence or integration never transfers upstream ownership.
- The open invite to for-profit and nonprofit teams is exploratory. Do not imply partnership, endorsement, acceptance, compatibility, decentralization, funding, nonprofit status, commerce capability, or commercial terms without separate evidence and explicit human approval.
- Canonical guidance: `$HAPA_FRONT_DOOR_ROOT/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md` ([public copy](https://github.com/calderwong/hapa/blob/main/docs/ECOSYSTEM_STAGE_AND_PARTICIPATION.md)).
<!-- HAPA_ECOSYSTEM_AGENT_CONTEXT_END -->

## Capability orientation for agents

- **Paint/work surface:** private memory, source-aware retrieval, AI-turn
  mining, ecosystem/capability discovery, and durable agent notes.
- **Jump-off material:** retrieve the smallest relevant evidence packet and
  preserve platform, source, confidence, and lineage. Retrieval is orientation,
  not automatic canon.
- **Current claim:** `active-local-private` means the local source/runtime is
  active while the memory corpus stays private. It is not a hosted or stable
  external service declaration.
- **Custody:** Second Brain owns raw private text and full evidence. Overwind may
  mirror compact records and owns acknowledged Card subscriber history; Wiki
  owns promoted canon pages; neither mirror nor search transfers ownership.
- **What syncs:** source code and documentation always, at once, without asking
  Calder. What this copy collected follows [`.hapa/sync.json`](.hapa/sync.json):
  live databases, histories, chats, LoRA data and private evidence stay. Turns
  about building Hapa may go out shortened and cleaned, as a snapshot.

## Node Role

`hapa_second_brain` is the local-first memory, retrieval, provenance, and Hapa ecosystem context node. It owns the SQLite Second Brain database, the operator web UI, the Python CLI/API server, and the Electron desktop shell that launches the same server locally.

## Source Of Truth

- `second_brain.py` - canonical API, CLI, schema, import, sync, protocol, and smoke logic.
- `hapa-node.json` - source-safe node identity, interfaces, environment variables, and publication boundary.
- `docs/DATA_BOUNDARY.md` - source/data split and vault migration gate.
- `hapa_second_brain.db` - live local database. Treat it as durable private state, not source code.
- `public/` - static operator UI loaded by both browser and Electron.
- `wiki_articles/` - generated and curated Second Brain articles surfaced through `/api/articles`.
- `README.md` - human quickstart and API examples.
- `docs/HAPA_PROTOCOL_PARITY.md` - current protocol-standard parity matrix.
- `docs/API.md` - loopback HTTP contract.
- `docs/CLI.md` - scriptable command contract.
- `desktop/main.cjs` and `desktop/preload.cjs` - Electron desktop wrapper.

## Safe Edit Boundaries

- Prefer additive changes to protocol surfaces, payloads, and docs before reshaping the monolithic app.
- Do not delete or rebuild `hapa_second_brain.db` unless the user explicitly asks for a rebuild.
- Keep the server bound to `127.0.0.1` by default. Do not expose private Second Brain data on a public interface.
- Keep secrets out of frontend state, docs, examples, and smoke output.
- Keep DBs, WAL/SHM files, `wiki_articles/`, `lora_training/`, `tmp/`, and generated media out of public source. The runtime supports `HAPA_SECOND_BRAIN_DB`, `HAPA_SECOND_BRAIN_DATA_ROOT`, `HAPA_SECOND_BRAIN_ARTICLE_ROOT`, and `HAPA_SECOND_BRAIN_LORA_ROOT` for vault-backed data roots.
- For query/write features, preserve provenance fields, source IDs, actor IDs, run IDs, and explicit status/error payloads.
- Use `--dry-run` for validation commands where practical. Live sync/import commands may write many rows.

## Verification Gates

Run the fast local gates after code changes:

```bash
npm run check
python3 second_brain.py health --deep
python3 second_brain.py capabilities
python3 second_brain.py smoke --dry-run
```

For desktop changes, also launch:

```bash
npm start
```

## Hapa Protocol Expectations

- Health is available at `/health`, `/api/health`, and `python3 second_brain.py health`.
- Capabilities are available at `/capabilities`, `/api/capabilities`, and `python3 second_brain.py capabilities`.
- Smoke output uses `ok`, `run_id`, `steps_results[]`, `tasks[]`, `downloads[]`, `duration_seconds`, `error`, and `provenance`.
- Human UI and agent API/CLI surfaces should remain equivalent for core retrieval, provenance, node capability, sync, media queue, and LoRA workflows.
- Important new flows should refresh the wiki/Second Brain protocol articles and record lineage through agent notes, sharpening feedback, or timeline events.

## Completion Commit Protocol

- Finish every implementation pass with the relevant safe verification gates.
- Review the diff and keep databases, tokens, generated articles, raw evidence, manifests, and unrelated operator data out of Git.
- Commit completed work before handoff unless the user explicitly asks for an uncommitted draft.
- Use the repository's configured identity; never change global Git identity as part of a task.

<!-- HAPA_REQUIREMENT_BATCH_PILOT_V1 -->
## Requirement completion workflow pilot — 2026-09-06

For Echo Album continuation, read `$HAPA_FRONT_DOOR_ROOT/docs/REQUIREMENT_COMPLETION_BATCH_PILOT.md` and `$HAPA_AVATAR_BUILDER_ROOT/docs/ECHO_WORKFLOW_PILOT.md` before choosing work. Calder authorized coherent requirement batches with targeted checks during implementation and broad acceptance at the completed batch boundary. The method is **active-pilot**, not proven ecosystem-wide. Preserve required coverage, source integrity, process safety, human gates and existing mutation authority. Update the app's pilot state at meaningful batch events and append short postmortems; do not rerun broad suites merely because a checkpoint changed. Documentation-only methodology changes use document/link/schema/retrieval verification. See the canonical method for evidence reuse, failure escalation and adoption scope.

<!-- HAPA_STATE_TRIANGLE_V1 -->
## Hapa State Triangle — historical proposal (2026-09-06)

The following draft describes intended ownership/routes as recorded on September 6.
Board ratification, implementation and service liveness were not rechecked in
the October 22 source review; planned commands remain planned.

Canonical spec: `$HAPA_OVERWATCH_ROOT/ecosystem/HAPA_STATE_TRIANGLE_PROTOCOL.md` (proposal; ratification gate = board card `amp-100` on `http://127.0.0.1:5181/?project=hapa-agent-mind-parity`).

Second Brain is the durable ledger and the universal entry point. Join key everywhere: `agent:<name>` (conviction|love|truth|codex|...). Board join key: `project_id`.

Fastest path to a state answer:

| Question | Surface | Command / URL |
|---|---|---|
| What's done / doing / could-do on any board? | Second Brain (board-state projection, amp-103) — until built: Overwatch Kanban API `GET http://127.0.0.1:5181/v1/projects/<id>/state` | `python3 second_brain.py board-state [--project X]` (planned) |
| What does agent X know (durable)? | Second Brain ledger | `hapa_avatar_memory_ledger` / `agent_context_items` via `search`/`context` |
| Deep detail of one memory? | SB T1 entry hooks → session file / board URL | hook target from the ledger entry |
| Avatar lore / Mind / visuals? | Avatar Builder | `cli/avatar-builder.mjs mind <id>`; `data/avatar-store.json` (Builder is sole writer) |
| Live task coordination? | Overwatch Kanban | `http://127.0.0.1:5181/?project=<id>`; CLI `bin/overwatch-kanban.mjs state <project>` |
| Ecosystem board coverage audit? | Quest Keeper | `:8768` / `cli audit` (reported down in the September draft; audits coverage, not state) |
| Which store is stale? | Second Brain | `python3 second_brain.py sync-status` (per-edge signatures planned, amp-105) |

Ownership & conflict rules: board event log wins task truth; `avatar-store.json` wins lore; SB ledger wins durability; Hermes `MEMORY.md` is a derived cache. No store writes another store's database directly — cross-store writes go through the owner's API/CLI. Builder→SB flows through the subscriber outbox (`data/subscribers/hapa-second-brain.ndjson`); SB→boards is read-only ingress links (`docs/KANBAN_UI_INGRESS.md`).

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

## Base Hapa Node Standard adoption

Read [docs/HAPA_NODE.md](docs/HAPA_NODE.md) and [hapa-standard.json](hapa-standard.json) for the versioned Base Node target and current gaps. Keep the normative mirror byte-identical; local choices belong in the adoption record. Preserve actual identities, owner boundaries and the current selected implementation work. Do not infer conformance, live registration, memory ingestion or scheduler activation from these source files.

## Code and documentation always sync — 2026-12-25

Push what you commit, at once. Code and documentation always sync to this repository's home on GitHub, public or private, and nobody asks Calder about it. Data that a running copy made follows `.hapa/sync.json`; without a rule it stays. Keys never go. Never force. The rule: [Code, documentation and data](https://github.com/calderwong/hapa/blob/main/docs/CODE_DOCS_AND_DATA.md).

## Nightly intake and sorting

`skill_nights.py` adds new Claude and Codex messages and sorts them on a local model. Read [docs/SKILL_NIGHTS.md](docs/SKILL_NIGHTS.md) before changing it. Every run keeps its number and can be taken back. After a change run `python -m unittest test_claude_inputs test_skill_nights` on Python 3.10 or newer.
