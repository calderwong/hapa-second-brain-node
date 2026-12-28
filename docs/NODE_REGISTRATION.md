# Scoped native app/node registration

Contract `hapa.node-registration/v1`. First Pass / Prototype, 2026-10-04.
Second Brain owns this local CLI and its existing database. Wiki owns node
Markdown, and each application owns its `hapa-node.json`. Registration is source
discovery, not runtime activation, canon, publication, a permission grant or
whole-application certification.

`node_registration.py` is a narrow alternative to the broad mutable Wiki import
and ecosystem-map refresh. It never calls those functions. The latter can replace
the derived node map, so it must not be used to satisfy an append-only request.

## Native records and keys

The first registration inserts exactly one row into each of `content_items`,
`content_texts`, `item_fts`, `hapa_nodes`, and new `node_registration_revisions`,
atomically. It reuses the existing `hapa_wiki` source without updating it. No
other topic, edge, connection, skill, grant, note or Avatar row is written.

The item follows curated Wiki conventions: source_system `hapa_wiki`, kind
`hapa_wiki_page`, medium `wiki`, external_id `Nodes/Existing/<name>.md`. Native
node classification is `hapa_nodes.node_type=existing_node`. The actual node
registration is this linked native row, rather than treating an indexed article
alone as an app registration. Desktop scans separately use kind `hapa_node`;
the existing Wiki path-based native derivation does not require that scan kind.

IDs use the owner's existing functions exactly:

- Item: `stable_id("hapa_wiki", relativePath)`.
- Derived node: `stable_id("hapa_node", normalize(declaredNodeId))`.
- `stable_id`: prefix + colon + first 16 hex digits of SHA-1 over `::`-joined parts.
- `normalize`: lowercase, replace `&` with ` and `, collapse non-ASCII-alphanumeric
  runs to spaces. These are legacy native ID rules, not security hashes.
- Search rowid uses the existing SHA-256-based `stable_fts_rowid` rule.

Exact declared IDs and all source bytes are retained separately. Standard
registration refuses normalized identity, name, source path, native ID and
search row collisions. An operator can explicitly adopt an existing projection
using the verified legacy identity procedure below.

## Adopt one verified legacy projection

Registration at revision zero accepts an optional `adoptLegacy` object with
`nodeId` and `projectionDigest`. Supply the actual legacy node ID. Use the
owner module's `existing_projection` and `digest` with a query-only connection
to compute the digest of the exact bound Wiki item, node, and sole search row.
Review that binding and run `register` without `--apply` before writing. The
plan must show one new source-text row and one registration revision.

Adoption preserves the existing item, node ID, skill links and search row.
A changed fingerprint or competing declaration refuses the request.
`check` verifies both current source files and the preserved projection.
It reports `projectionCurrent: false` because search retains its legacy
content. Later revisions retain the adopted node ID and use the normal
expected-head rule.

When the same checkout also has an In-Flight Desktop discovery projection,
`adoptLegacy.desktopDiscoveryId` can name that one exact node. Use
`desktop_discovery` to verify its Desktop scan origin, manifest identity and
manifest path. Compute `projectionDigest` over the object with `wiki` and
`desktop` keys that hold the verified projections. The Desktop discovery
remains intact. A Desktop scan recorded before a manifest existed can bind
through the exact checkout root, declared directory name, and scanner-derived
item ID. This case requires absent manifest metadata. Other duplicate
identity claims still refuse the request.

A historical Desktop scan may retain a content item and one search row with
no linked node row. During Wiki adoption, name its exact item ID in
`adoptLegacy.desktopSearchItemId` and bind `projectionDigest` to both
projections as `{"wiki": wiki_projection, "desktopSearch": desktop_projection}`.
The owner checks the deterministic scanner path and item ID, exact native root
and manifest path, declared identity and scanned name. It preserves the item
and its search row and checks both for drift on readback.
`desktopSearchItemId` and `desktopDiscoveryId` are mutually exclusive.

If the Wiki item has multiple historical search rows, list the complete sorted
set of two to eight IDs in `adoptLegacy.searchRowIds` and supply that set to
`existing_projection` when computing the digest. The operation preserves all
rows. Extra, missing or changed rows fail verification.

## Register the first Wiki source alongside Desktop discovery

When the app already has an exact Desktop scan but no Existing Wiki record,
use `preserveDesktop` with the scan's `nodeId` and `projectionDigest`.
Compute the digest with the owner module's `desktop_discovery`. It requires
the exact root and project identity. An older directory-name label qualifies
when the scanned manifest contains the exact current display name.

Review the dry-run result before applying. If the Desktop scan already owns
the deterministic canonical node ID, the operation keeps that native node
and adds its exact Wiki source, search entry, and registration history. The
receipt reports `sharedDesktopIdentity: true` and readback distinguishes the
preserved Desktop projection from the latest Wiki source. If the IDs differ,
the new Wiki projection gets its own node and the verified scan stays intact.

## Resolve historical names and source paths

A legacy Wiki label may match the manifest's declared ID or an explicit alias
when it also matches the bound Wiki item's title. An indexed top-level
`Nodes/*.md` page can be adopted in place through the same digest-bound process.
Fresh registrations use `Nodes/Existing`. Later revisions of an adopted page
remain bound to its original source path.

A Desktop scan may use the scanner slug for its root. A manifest-declared
`desktopAlias` may use an absolute path or the literal form
`~/Desktop/<declared-id>` for a portable manifest. The portable form admits only
that exact spelling under the current user's home. Named users, relative
traversal and shell variables are excluded. In either form the alias must be a
symlink that resolves to the exact native checkout. The indexed scan's path,
manifest path and declared identity must
also match. For a direct child checkout, use `desktopDiscoveryRoot` for the
exact named parent and `implementation_root` for the native child. That
parent must be a historical scanner item with no manifest of its own.

Historical scanner manifests may identify the node as `id`, `canonical_id`,
or `node_id`. When all three are absent, a historical `node_type` may identify
the node only at the exact native checkout and manifest path. If the checkout
name differs from the ID, the current manifest's `node_type` must also match
and the scan must use the checkout's deterministic scanner path. A conflicting
explicit historical ID prevents fallback to the type.

A historical Desktop scanner item may name the canonical checkout's
`package.json` instead of a Hapa manifest. Preserve that item only when the
current Hapa manifest explicitly declares `packageManifest: "package.json"`.
The scanner root, manifest path, deterministic item ID, and label must match.
The scanned package name and checkout name must equal the declared node ID,
and the historical package must have no competing explicit node identity.

A scanned manifest's exact current display name can verify an older Desktop
label when the stored scan item has that same historical title. A verified
Desktop scan can occupy the deterministic node ID while adoption retains an
existing Wiki node. Neither discovery is overwritten.

## Source history and immutable projection

`node_registration_revisions` stores complete exact Markdown and app-manifest
snapshots, file SHA-256 commitments, native references, actor/instance, UTC time,
operation/request digest, revision and immediate parent digest. UPDATE/DELETE
guards protect only this new ledger. First revision retains complete native
projection rows for later comparison. Each revision has a separate source-text
row, also verified on retrieval. Native rows are never silently repaired.

Later source revisions append a ledger row and source text, keeping original
`content_items`, `hapa_nodes` and search rows intact. Read/check reports
`nativeProjectionRevision:1`, actual `sourceRevision`, current `head`, and
`projectionCurrent:false` when the source history has advanced. It does not claim
the old operator projection was refreshed. Historical read selects an exact
revision and preserves the current-head context. Future explicit projection
evolution is a separate policy choice; there is no replacement or broad refresh
in this owner route.

The owner connection refuses semantic data UPDATE/DELETE and writes outside its
small insertion set. FTS5 internally maintains its segment/index bookkeeping
when one new logical document is inserted; this may modify internal shadow
rows. No old logical FTS document is replaced. This is append-preserving source
registration, not a byte-append-only database or a DB-wide security barrier.
Other same-UID SQLite clients and legacy mutable owner paths remain outside this
connection policy. Drift is detected on the next managed read/write, not prevented
across the whole database. Actor labels are attribution, not authenticated identity.

## Invocation

Run `python3 -E -s -B node_registration.py register --request request.json --db DB`
for a query-only dry run. Review its native IDs/source digests and planned rows,
then add `--apply` for the explicit registration. The request is:

```json
{
  "operationId":"unique-registration-operation",
  "nodeId":"hapa-emoji-keyboard",
  "relativePath":"Nodes/Existing/hapa-emoji-keyboard.md",
  "sourceSha256":"64 lowercase hex digits from the verified Wiki file",
  "manifestPath":"/absolute/native/app/hapa-node.json",
  "manifestSha256":"64 lowercase hex digits from the verified manifest",
  "expectedRevision":0,
  "expectedDigest":null,
  "actor":{"actorId":"operator-attribution","instanceId":"exact-instance"}
}
```

The Wiki root comes from the existing owner `sources.hapa_wiki.path`; the caller
cannot substitute another root. Both sources must exist as bounded regular UTF-8
files with no symlink components. Wiki frontmatter `node_id` and manifest `id`
must exactly match the request; titles must agree. Paths and files are never
executed. Limits: 2 MiB per request/source, 8 MiB output, SQLite lock wait 3 seconds,
query deadline 15 seconds. Oversize output rolls back the entire transaction.

`read --request node.json --db DB` accepts `{"nodeId":"...","revision":1}`;
omit revision for current source history. `check` accepts `{"nodeId":"..."}`
and additionally verifies current source file hashes. All reads are query-only.
Responses contain `ok,contract,record,head`; errors are typed JSON with exit 1.
An exact operation replay returns its original receipt before re-reading sources
or checking stale expected-head values. Changed payload under a used operation
ID refuses. New revisions require expectedRevision/expectedDigest matching head.
An uncertain write must retry the same immutable operation, never a guessed new
one. `check` separately exposes source-file drift after a successful old replay.

Important errors: `revision_conflict`, `operation_id_reused_with_changed_payload`,
`source_digest_changed`, `native_projection_drift`, unmanaged identity/source/name
collision, `search_identity_collision`, `source_owner_binding_changed`,
`immutable_guard_missing_or_changed`, and transport-budget refusals.

## Verification and ownership

`python3 -E -s -B -m unittest -v test_node_registration` uses temporary databases
and real SQLite FTS5. It verifies native IDs, discovery search, dry-run byte
preservation, exact replay, source revision retention, historical reads, all
collision classes, source drift, immutable guards, connection scope and full
transaction rollback including FTS. The CLI/tests spawn no children or network
services. The caller owns one finite Python process; no daemon or retry loop.

Owned: scoped node registration, revision ledger, CLI/tests.
Adapted: native Second Brain ID, curated Wiki metadata and node projection rules.
Integrated: exact app-owned manifest and Wiki-owned Markdown; all source authority
remains with those owners. No `emoji_memory.py`, keyboard source/profile, Wiki
source, legacy schema or authentication modification is performed by this route.
