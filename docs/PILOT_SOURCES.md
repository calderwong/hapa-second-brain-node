# Pilot-owned Apple Notes · local prototype

Second Brain owns the new `pilot-sources.sqlite3` collection and source bundles
under `~/Library/Application Support/Hapa/SecondBrain/pilots` by default.
`HAPA_PILOT_ROOT` explicitly overrides the root. This owner-managed store is
separate from the legacy corpus so generic search/export/Overwind/training
consumers cannot ingest Pilot sources accidentally. Do not put the root in a
source tree, public directory or a cloud-synced location.

Calder's Pilot Profile (`pilot:calder`, kind `pilot`) binds to an existing human
actor ID verified from the canonical owner DB. It is not an Avatar or an Agent.
Raw sources preserve exported HTML/plaintext and retrievable attachment bytes,
native account/note IDs, folder paths, original dates, hashes and revision lineage.
These exports are not the native Apple database or a recovery of pre-import edits.

## Owner operations

From this Second Brain checkout:

```sh
python3 -B second_brain.py pilot --help
python3 -B second_brain.py pilot manifest
python3 -B second_brain.py pilot init --actor-id VERIFIED_HUMAN_ID
python3 -B second_brain.py pilot accounts
python3 -B second_brain.py pilot import-notes --account-id ACCOUNT_ID --dry-run
python3 -B second_brain.py pilot import-notes --account-id ACCOUNT_ID --limit 10
python3 -B second_brain.py pilot import-notes --account-id ACCOUNT_ID
python3 -B second_brain.py pilot snapshot-text --account-id ACCOUNT_ID --include-shared
python3 -B second_brain.py pilot enrich-html --account-id ACCOUNT_ID
python3 -B second_brain.py pilot enrich-assets --account-id ACCOUNT_ID
python3 -B second_brain.py pilot status
python3 -B second_brain.py pilot search 'Hapa'
python3 -B second_brain.py pilot item SOURCE_ID --revision REVISION_ID
python3 -B second_brain.py pilot verify
python3 -B second_brain.py pilot backup
python3 -B second_brain.py pilot reconcile-runs --apply
```

Commands that read private data rely on the current macOS user's filesystem
authority. Running a CLI as that user is owner access, not a delegated agent grant.
Private results must not be forwarded to remote models without authorization.
Dry-run inventories metadata without capturing bodies. Imports write only the
Pilot store. Locked notes and Recently Deleted are held; shared notes are held
unless `--include-shared` is explicitly selected. Notes is never edited.
No schedule, sync-back, model inference, external network or mirror is started.

For a large initial import, `snapshot-text` bulk-preserves eligible plaintext,
then `enrich-html --text-only` can avoid expensive inline media conversion,
while `enrich-html` retrieves all selected HTML in explicit 16-note batches, and `enrich-assets`
reconciles native attachment inventories and saves originals in eight-file
batches. Bulk plaintext refuses locked/deleted/excluded sources; `--include-shared`
explicitly includes shared sources in the owner-private archive. Snapshot preserves
existing richer records rather than replacing them. Use `import-notes` for later
changed-note capture. Its default compares source metadata and skips unchanged
notes; `--reconcile` re-exports them and retries incomplete representations.

Notes Automation permission may require an operator macOS decision. The export
adapter runs `/usr/bin/osascript -l JavaScript apple_notes_reader.js` sequentially.
Inventory uses batched property reads with a 90-second deadline; single-note
capture uses 30 seconds, HTML batches 20 seconds, attachment batches 25 seconds.
Each child has an explicit environment, role marker, process-group ownership,
TERM then KILL cleanup, concurrency one and depth one. Inventory timeouts stop
that run. A content timeout reaps its child before checkpoint inspection; saved
plaintext or attachment bytes may survive as partial evidence. Failed HTML
batches can split into smaller explicit scopes (maximum depth four); timed-out
batches are held unavailable. No identical batch is automatically retried.
Inspect process state before manual retries. Completed attachment staging is cleaned. Interrupted attachment runs retain staged
files with an interruption receipt. A machine crash may leave private staging or a
running receipt; inspect and retain evidence, then use `reconcile-runs --apply`
under the exclusive importer lock before replaying immutable bundles.
`enrich-assets --resume-run RUN_ID` can register an owner-preserved export set
with a `resume-assets.json` receipt and `retained-assets` directory. It rechecks
the original/current native inventory, uses only preserved files and does not
re-export missing media. Do not invent a recovery receipt for uncertain files.

### Single-note rich-text recovery — November 30, 2026

The `html-batch` bridge now uses a direct `notes.byId(...).body()` read when
given one note. The multi-note descriptor returned Apple Event
`errAEBufferTooSmall` (-1741) during a current rich-text recovery. Apple's SDK
defines this as a descriptor-buffer error; it is not an authorization denial.
The single-note route preserves the identity, locked-note and modification-date
checks. One real previously uncaptured HTML export was committed successfully;
the remaining source population is a separate running recovery, not yet complete.

Recovery must reuse saved text and attachments. Do not run a whole legacy
enrichment merely to copy saved media into another local revision. Attachment-free
Notes can receive missing HTML without any media copy; URL-attachment metadata
and unavailable binary previews remain distinct backup states. Current receipt
counts, not this dated note, establish coverage.

## Human UI and private API

Open `/pilot-sources.html` from the existing Second Brain server, at its literal
`http://127.0.0.1:8767` address. The main page links to this owner view. It supports
search, source text, original dates, revision selection and attachment status/downloads.
Raw HTML is never rendered; source content uses `textContent`.

`GET /v1/pilots/manifest` exposes only source-safe interface information.
Private reads use `POST /v1/pilots/read` with `op=status|search|item|asset`.
A first-party browser automatically sends an empty-body `POST /v1/pilots/session`.
Exact literal loopback Host/Origin, loopback server/client, `Sec-Fetch-Site:
same-origin` and `X-Hapa-Pilot-Intent: owner-read` are required. Sessions are opaque,
HttpOnly, SameSite=Strict, path-scoped and expire after 30 minutes. Responses are
no-store. No secret is returned to JavaScript or stored in browser storage. The
UI retries a read once only after a typed pre-dispatch session rejection. No
write API exists. A newly started owner server is needed to load new Python routes.

The current gate is owner-only. Agent grants, remote processing, publication,
mirroring and training are denied, with no grant-changing interface in v1.
The rules cannot isolate data from another program with the same OS account's
filesystem access or an HTTP client that can impersonate that local owner.
Stronger agent separation requires an OS/broker security boundary. This release
does not claim that a caller-supplied agent name authenticates anyone.

## Revision and fidelity contract

Identity is a digest of connector, native account ID and note ID. Titles and
folder moves do not merge sources. Revisions hash source metadata, exact body
digests and attachment manifests; reruns are idempotent. Capture revisions can
also record newly recovered HTML/attachments without a Notes edit. They are not
recovered Apple edit history; native modification dates stay separate. A read-before/read-after
metadata check refuses unstable captures. File bundles commit before the SQLite
transaction; interrupted registration is recoverable by replay. All imports are
serialized by a nonblocking lock. Missing sources never cause archive deletion.

Fidelity is `captured-unreviewed` or `partial` when HTML or attachments are unavailable.
Malformed UTF-16 code units returned by Notes HTML are preserved exactly in
`body.html.json` using JSON escapes, with partial fidelity rather than replacement
characters. HTML/plaintext represent what Notes exports; checklist/table/drawing/scan fidelity
is not automatically guaranteed. Original note text stays unchanged; derived
Markdown, OCR, embeddings and summaries are future independently gated work.
Preservation of every iCloud-server note cannot be inferred from a local inventory.

The verifier checks SQLite integrity, manifests, revision digests, exact indexed
text, current index linkage and captured attachment hashes. The backup command
makes a complete file copy plus SQLite backup and verifies the copy. On APFS,
copy-on-write clones preserve independent file semantics without immediately
duplicating media allocation. It is on the same volume and is not an independent
disaster-recovery backup.

## Verification and provenance

`python3 -B -m unittest -v test_pilot_sources` covers fixture identity, history,
idempotence, corruption, path safety, missing attachments, private defaults,
backup readback and process/origin boundaries. Run the owner AGENTS checks at
the completed change boundary. Private import inventories/results remain in the
Pilot root, not Git or public docs.

Owned implementation: `pilot_sources.py`, `apple_notes_reader.js` and the owner UI.
Integrated interface: Apple's installed Notes scripting dictionary. No third-party
exporter code was copied, installed or executed. Original design: Calder's request
to preserve conception/building fragments under a human Pilot identity, 2026-09-27.

## First execution evidence · September 27–28, 2026

The authorized iCloud account inventory contained 1,636 notes, including 150 shared
notes and no locked notes. All 1,636 source texts were imported into Calder's human
Pilot Profile and indexed locally. Attachment inventories contained 1,106 entries
across 119 notes. The first completed capture saved 1,014 attachment files; 92 were unavailable
through Notes export. HTML was preserved for 368 notes. All plaintext remains
available. `pilot status` is authoritative for subsequent coverage changes;
unavailable files and HTML are explicit gaps.

Native Notes database access was denied by macOS privacy controls. This pass used
the Notes application's export interface and does not claim a native database
backup or preservation of historical edits from before ingestion.

Source verification: 22 fixture tests, JavaScript syntax and `npm run check` pass.
The live owner session, unauthenticated denial and exact revision retrieval pass.
Owner deep health and capabilities pass. The broader smoke command has an existing
Overwind content-candidate failure (`Circular reference detected`), outside the
Pilot collection; overall smoke is not reported as passing.
