# Hapa Second Brain

Local-first private memory, retrieval, provenance and Hapa knowledge discovery.
This owner holds the SQLite corpus, source evidence, derived views, agent notes,
Python API/CLI and operator UI. **Active-local-private** is a bounded project
status, not an uptime, production-readiness or hosted-service guarantee.

## Agent / human entry

Start with the front door's Shared Grounding then Agent Start, available here
as articles `hapa-shared-grounding-v1` and `hapa-agent-start-v1`. Verify their
source revisions. Understand the shared intentions and protocol purposes; your
observations and challenges are welcome. Retrieve only task-relevant history.
Read [AGENTS.md](AGENTS.md) fully before changing this owner.

[Protocol catalog](docs/PROTOCOL_CATALOG.md) explains scoped article upkeep;
[awareness](docs/PROTOCOL_AWARENESS.md) separates exact-revision/context exposure,
reported reading and application. None proves internalization or grants access.

[Onboarding evidence](docs/ONBOARDING_EVIDENCE.md) adds selection, exact captured
delivery, reported reading and scoped assessment as separate linked states.
Optional reuse is explicit and conservative; old receipts never imply mastery.

This shorter entry was introduced on 2026-09-26 after the onboarding pilot.
The **complete prior README remains in [REFERENCE.md](REFERENCE.md)**, preserving
examples and history. Those examples do not override current source or gates.

## Base Hapa Node Standard

This repository now carries the [Base Hapa Node Standard draft and local adoption record](docs/HAPA_NODE.md), including the seven pillars, common I/O Bar, conformance cases, and Second Brain update protocol. Status: **targeting; not assessed**. The source-only specification does not certify this node or activate registrations, telemetry export, or recurring jobs.

## Source identity

This repository is the configured GitHub source destination for the native Second Brain checkout. Both editions use the same `hapa-second-brain` project ID. Keep one native registration for that owner. Inspect the exact revision before using a tool from another edition. Private memory, databases and credentials remain in local custody.


[Interface coverage and verification](docs/FEATURE_PARITY.md)

## Setup and prerequisites

Use this checkout's Python 3 interpreter and source modules for the owner CLI
and API. The [node manifest](hapa-node.json) describes the separate Python
runtime and Electron shell; [package.json](package.json) and its lockfile
describe desktop tooling. Node/Electron dependencies are not a prerequisite
for reading source documentation or invoking the Python protocol catalog.
Optional import, media, training and tool-backed commands have their own
dependencies and task gates; basic setup does not authorize them.

Resolve existing data before a command that opens the corpus. The source uses
`HAPA_SECOND_BRAIN_DB` first, then `HAPA_SECOND_BRAIN_DATA_ROOT/live/` and the
local `hapa_second_brain.db` fallback. Article and export roots can also be
configured separately. Do not copy, initialize, rebuild or switch databases to
make a command succeed. See the [data boundary](docs/DATA_BOUNDARY.md) and
[service recovery](docs/LOCAL_SERVICE_RECOVERY.md).

For a bounded read-only protocol lookup when HTTP is unavailable, the
[scoped catalog](docs/PROTOCOL_CATALOG.md) accepts an explicit source manifest
and requires the existing configured DB. Its default dry-run and `--check`
use query-only access without the legacy schema/build path. That is a narrower
operation than assuming all legacy CLI commands are non-mutating.

Preparing the optional desktop wrapper with `npm ci` installs its locked
dependencies and may download Electron; do that only for an authorized desktop
task in the chosen environment. `npm start` launches a backend child and can
trigger database creation if the intended DB is absent. Verify the existing
DB and current stop/privacy controls first. Neither dependency installation nor
desktop startup is required for this documentation update.

## Local UI and API

Pilot-owned Apple Notes now have a separate private source collection, revision
archive and owner search view. See [Pilot source ingestion](docs/PILOT_SOURCES.md)
and run `python3 -B second_brain.py pilot --help`. The owner view is
`/pilot-sources.html`; generic search/export does not include these private sources.

Default: [http://127.0.0.1:8767](http://127.0.0.1:8767).
Run from this repository using the existing configured data location:

```sh
python3 -B second_brain.py health
python3 -B second_brain.py capabilities
python3 -B second_brain.py article hapa-agent-start-v1
# Only when startup is requested/eligible and the intended existing DB is verified:
python3 -B second_brain.py serve --host 127.0.0.1 --port 8767
```

See [local service recovery](docs/LOCAL_SERVICE_RECOVERY.md) before starting:
a missing database can trigger a build; do not accidentally initialize a shadow
store. The Electron `npm start` wrapper owns a backend child and stops it when
the app quits. A separately launched server is independent of that window,
but is not a reboot-persistent service or automatic watchdog.

Verify `/api/health` identifies the intended owner/database, then a bounded read.
Connection refused means transport failed before an HTTP response; check the
listener and process rather than inferring bad credentials. Never retry an
uncertain mutation until owner reconciliation. Do not broaden network binding.

## Retrieve and leave useful knowledge

```sh
python3 -B second_brain.py search "Hapa Protocol" --mode hybrid --limit 5
python3 -B second_brain.py context "Hapa Protocol" --limit 5
python3 -B second_brain.py article hapa-second-brain-continuity-v1
```

Use IDs, revisions, source roles, uncertainty and correction links. Search
results are evidence, not canon or authority. Useful writeback captures intent,
decision, result and remaining uncertainty through the owning interface, within
the authorized namespace. Do not silently write another owner's database.

The [purpose-shaped context prototype](docs/CONTEXT_PACKS.md) currently supports
authorized Living Rings notes, not every turn/Wiki/board. It bounds the full
UTF-8 envelope and preserves linked disagreements and explicit omissions.
Private HTTP requires explicit access configuration; starting the service does
not grant it. The [snapshot inspector](http://127.0.0.1:8767/context-packs.html)
is a view, not proof of access or source freshness.

## Independent logical agent memories

[Agent memory owner CLI](docs/AGENT_MEMORY.md) provisions exact, explicitly granted
namespaces in the existing notes store. `python3 -B agent_memory.py capabilities`
describes finite dry-run/apply writes and author-only context retrieval. No new
database, model, service, Avatar, or automatic story-knowledge hydration is created.

## Shared character authoring layers

[Character layers](docs/CHARACTER_MEMORY.md) are a separate exact-Avatar-ID owner
route for Canon, Memory, Development and Lore. Avatar Builder and Writer’s Room
read the same revisioned head; personal agent memories and native Builder Mind
remain separate. `python3 -E -s -B character_memory.py capabilities` describes
finite, source-attributed character revisions, historical reads and Writer project
checkpoints with explicit local access. V2 removes the former per-layer and total
history quotas; configurable transport resource budgets remain separate.

## Ownership and safety

Hapa remains First Pass / Prototype Stage except explicitly bounded releases.
Use existing capabilities as an artist kit while preserving upstream licenses,
authorship and source custody. Public source does not make the corpus public.

Second Brain retains raw private text and full evidence. Wiki owns canon;
boards own task events; Avatar Builder owns Avatar/Mind/media. Overwind at
port 8788 owns acknowledged Card subscriber history under Universal Card Plane
v1; mirrors do not transfer native ownership.

Keep DB/WAL/SHM files, chats, histories, generated articles/exports, training
data, tokens and private payloads out of Git. See [data boundary](docs/DATA_BOUNDARY.md).
Do not delete/rebuild the live DB, change roots, resume workers, import, sync or
export merely to restore retrieval. Current user/privacy/budget/owner-delivery
holds remain controlling. Legacy APIs are not retroactively secured by the
new private context-pack route.

## Where to go next

- [CLI](docs/CLI.md) and [API](docs/API.md): exact commands, reads and separately
  authorized write workflows.
- [Parity matrix](docs/HAPA_PROTOCOL_PARITY.md): implemented surfaces and gaps.
- [Protocol catalog](docs/PROTOCOL_CATALOG.md): narrow dry-run → apply → readback;
  no full refresh required for a changed protocol.
- [Full preserved reference](REFERENCE.md): mining, maps, refreshes, lineage,
  storage and examples. Heavy operations require their own execution scope.

After code changes, follow AGENTS verification: syntax check, deep health,
capabilities and dry-run smoke. Documentation-only changes use link/source and
exact retrieval checks. Report partial failures truthfully. Preserve unrelated
work and commit and push: code and documentation always sync ([Code, documentation and data](https://github.com/calderwong/hapa/blob/main/docs/CODE_DOCS_AND_DATA.md)).


## Additive local owner CLIs

[Emoji identities and memory](docs/EMOJI_MEMORY.md) preserve exact sequences and
source-attributed append-only definitions. [Scoped node registration](docs/NODE_REGISTRATION.md)
preserves native discovery records and appends source revisions. Both require
explicit local invocation against the existing owner database; viewing does not
write. [The October 22 source review](docs/LOCAL_GIT_REVIEW_2026-10-22.md) records
28 passing isolated tests, one skipped full-catalog check and live-integration
limits. Neither route supplies a new HTTP/UI surface or permission grant.

[Explicit research withdrawal](docs/RESEARCH_WITHDRAWAL.md) replaces an exact
Dreamer research article/search projection with an attributed notice while
retaining native revision history. It is an explicit local owner CLI, not erasure
or automatic source-policy synchronization.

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

## Mesh Avatar authoring knowledge

[The image-to-puppet discovery guide](docs/MESH_AVATAR_AUTHORING.md) routes to
the source-revisioned Bella/Stella/Red lessons, authoring skill, prompt recipes,
local-vision review and Builder handoff. Use scoped article retrieval; no media
mirror or broad refresh is needed.

## License

[AGPL-3.0-or-later](LICENSE) with [additional terms](LICENSE-ADDITIONS.md): free to use, change and sell. Whoever passes on a changed version, or lets others use one over a network, gives them its source, and the line “Built on Hapa Second Brain Node, from Hapa” stays. What was taken from here under MIT before December 27, 2026 stays MIT. Who made it, what is in it from others and what is not given: [NOTICE.md](NOTICE.md). Why this license: [Licenses and credit](https://github.com/calderwong/hapa/blob/main/docs/LICENSING.md).
