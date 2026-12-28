# Owned/shared Avatar namespaces

`avatar_memory.py` is an additive Second Brain prototype owner route. It reuses
the existing owner DB guard/transaction and private binding helpers. Source
evidence capture, Builder identity and character authoring layers, personal
agent memories and Overwind projections keep their separate contracts. No live
records are migrated, grants provisioned or model processes started by this file.

Exact namespace provisioning binds one Avatar ID per trust domain, with a source,
operation ID and authenticated submitting principal. Duplicate unchanged requests
return the original namespace; renaming or a second identity binding conflicts.
Absent namespace is distinct from an authorized empty namespace. Memory records
default to shared policy when prepared by the host (the wire requires explicit
visibility); private legacy records must explicitly remain private on migration.

Same-UID mode0600 access files use `hapa.avatar-memory-access/v1`. The schema is
validated by `binding_check`: exact principal/human/acting Avatar/actor instance,
trust domain, write targets, private-read grants, exclusions, participant view,
host producer references and a namespace byte cap. Source bodies cannot grant
write access or impersonate the host. Read sharing does not grant writes or
remote export. Delegation names exact write Avatar IDs and preserves the acting
author. Hard-canon promotion or changes require the separate exact
`canon_write_avatar_ids` grant, a subset of owned/delegated write targets.
Imported authors remain unverified claims; unavailable origin/occurrence
stays unknown. Live producer references and task/run/turn lineage are mandatory.

Records require exact operation ID and namespace sequence/digest CAS. Append,
correction, supersession, tombstone and restore retain immutable history. Disputes
are separate linked records, not silent overwrites of original observations.
Restore must match the last non-tombstoned content/classification/visibility and
reference its exact owner revision/digest. Identity, content, producer, source,
timestamps, policy and parent hash are digest-bound. Same requests replay receipts;
changed input under one operation ID conflicts. Never blindly rebase ambiguous
writes. A binding/epoch change requires reconciliation before replay.

Discovery is scoped by domain/exclusions. Query/mount returns current records
with original owner/author/subjects, classification, sources, watermark, access
digest, freshness and omissions. Explicit exclusions and participant project,
match and role restrictions apply before returned context/ranking; even an owner
in a participant view cannot see a different role's memory. Historical lookup
checks current visibility as well as the selected historical policy, so a later
privacy correction cannot be bypassed with an old operation ID. Tombstones revoke
historical content reads. Linked same-namespace records and explicitly identified
cross-namespace Avatar-memory sources recheck current access recursively (128
node budget); missing sources, cycles and oversized graphs fail closed. Use
source contract `hapa.avatar-memory/v1` and `namespace_id` for cross-namespace
dependencies. Other owner citations are provenance, not verified remote grants. Remote-provider
export is unsupported. This owner result is a source page, not yet the complete
Harness token-budgeted composite Avatar mount pack or game observation adapter.

Read commands also accept optional `participant_view` with exact fields
`{mode:"participant",project_id,match_id,role}`. All three scope strings are
required. This attenuates an author binding for that single read; a binding
already scoped to a participant can only request its identical view. Writes
refuse this field. The unchanged host grant is returned as `access_policy.base_digest`;
the effective view is bound into `access_policy.digest`. All ranking, mandatory
records, historical lookup and recursive source checks use the narrowed policy.
No grant file, namespace, record or quota is modified. Role changes must compile
fresh context; this route does not authorize replaying author history or native
checkpoints. Qualification uses synthetic Red/Blue records in a disposable owner,
including coaching-only hand → old deck/screenshot and cross-owner summary.
Explicit Avatar-memory citations must name the exact numeric source sequence;
their optional digest must match. Both that historical revision and the current
record must be readable. A later public replacement cannot release a private
historical source already embedded in a derived record. Missing, malformed or
digest-mismatched citations fail closed.
Same-namespace `related_records` IDs resolve the source version immediately
before the derived record's sequence as well as its current version. This keeps
legacy linked decks/screenshots subject to their original source restrictions.

CLI commands: `capabilities`, `provision`, `append`, `lookup`, `discover`, `query`,
`mount`, `context`; `--access-file`, `--db`, `--request FILE|-`, `--apply`/default dry-run.
Use the installed owner source as the exact request schema. No endpoint/identity
is guessed from a display name. The existing DB is required; no shadow DB is
created. New two-table schema is transactionally initialized only by provisioning.

Finite process: one Python invocation, no children/network/retries/GUI/timers.
SQLite lock3s, statement deadline10s; request256KiB/output512KiB checked before
commit, content64KiB, page≤50. Namespace logical budget4KiB–64MiB includes each
immutable record plus1KiB accounting overhead, not whole-DB physical WAL quotas.
Qualification:18 serial disposable-schema tests,≤32MiB aggregate scratch,
forecast<10s, no user deadline; temporary DB/journals are cleaned after close.
No private corpus copy or permanent media mirror. Production shared reservations,
independent backup, live migration and composite mount qualification remain open.

Run `/usr/bin/python3 -E -s -B -m unittest test_avatar_memory -v`.

`context` accepts exact namespace_id, query and limit (1–50). It filters current
records and transitive dependencies under the current read policy before lexical
ranking. Persona/voice anchors, hard canon, commitments and corrections remain
mandatory. A 2,000-current-candidate bound refuses larger namespaces pending an
owner index; it does not claim an incomplete scan is complete. Selected records
are capped at350KB; oversized mandatory sources fail explicitly. Results retain
owner revision, policy digest, source assertions and permitted-only omission
counts. External citations are not freshly revalidated. Harness must separately
apply its exact tokenizer budget and recheck dependencies at action boundaries.


### Exact-reference retrieval — 2026-11-23

Context ranking v2 prioritizes an exact stable record/content/legacy-object ID
explicitly present in the query, then the existing length-normalized lexical
score. Identifier boundaries prevent prefix matches. Short labels are not treated
as stable IDs. Current-record, tombstone, visibility, role and namespace checks
still run first; mentioning an ID never grants access. Mandatory context and
transport bounds are unchanged. This fixes a Harness preflight where generic
request wording displaced the explicitly named permitted source. The source head
and retained assertions are unchanged; no archive import or service restart.
