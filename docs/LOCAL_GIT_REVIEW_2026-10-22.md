# Local source review — 2026-10-22

Status: isolated owner fixtures verified; live integration unexecuted.

This review covers the nine pending source/document paths at parent
`5655cd2fc1aeb91dbe771824753d64ce660408f2`. The existing drafts implement two
explicit local owner CLIs: [emoji memory/import](EMOJI_MEMORY.md) and
[append-preserving native registration](NODE_REGISTRATION.md). Neither starts a
service, imports memory on view, grants an agent namespace or provides a new
unauthenticated HTTP route. Their same-user actor labels are attribution.

Emoji identity is exact namespace plus UTF-8 sequence; presentation family is
only a grouping. Histories, supersession, source assertions and operation retry
remain append-preserving. The new importer correction retains the exact
hash-verified input bytes for every parser and prevalidates all plans before
entry commits. Storage interruptions still use deterministic resumable entries.
Snapshot resources are bounded independently from authoring/history quantities.

Node registration preserves the original native projection and appends exact
source revisions. Stale expected heads, unmanaged collisions, source drift,
changed retry payloads, missing guards and transport-budget failures refuse.
The fixture tests cover real SQLite FTS5 and transaction rollback. No actual node
was registered, and Wiki/application source files remain owned by their authors.

All four generated Avatar prompt/schema commitments match the existing source
bytes. Generated workstation paths became portable source or environment-root
references. The September generated timestamps and stable IDs were preserved;
they are historical exported fields, not a new identity-creation receipt. No
Avatar/profile/memory content was generated or synchronized by this review.

The State Triangle addition to AGENTS now renders ordinary Markdown rather than
literal numbered lines and identifies September proposal/service observations
as historical. Ratification and planned command implementation were not checked.

Validation: 29 isolated unittest cases, 28 passed and one complete frozen-catalog
case skipped for lack of an explicitly supplied snapshot. Original invalid-later-
definition behavior was reproduced with the same regression in a separate
temporary database. Syntax checks equivalent to `npm run check` parsed both
desktop files and compiled the unchanged main Python source plus new modules/
tests without bytecode or app imports. New emoji capabilities ran without DB
access. All owned fixtures were removed; test processes create no descendants.
The direct current Python interpreter avoids Apple's launcher/xcrun cache in
the fixture. An earlier directory-read test exposed descriptor ownership before
`fdopen`; explicit descriptor cleanup and regular-file validation corrected it.

Legacy deep health/capabilities/dry-run smoke were not run against the live DB:
their `connect()` configures WAL and smoke can invoke Overwind HTTP/CLI. No
Electron launch, private corpus query, live owner write/import/refresh, model,
service, source publication or remote mutation occurred. This is source/fixture
evidence; actual frozen Unicode catalog, Keyboard UI, full corpus, authenticated
identity and concurrent-process integration remain unqualified.
