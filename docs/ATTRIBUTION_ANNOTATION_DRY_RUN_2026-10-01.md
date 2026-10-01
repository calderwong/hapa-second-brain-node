# Attribution annotation owner interface — 2026-10-01

Status: production source interface and retrieval integration implemented/tested;
no live application, schema creation or service reload performed in this task.
The earlier fixture-only status is superseded by this readiness receipt.

## Default plan, exact reviewed selection

`python3 -B attribution_annotations.py --db "$HAPA_SECOND_BRAIN_DB"`
opens an existing owner database mode=ro/query_only and returns142 IDs and their
full-original-row digests across71 article targets, without raw evidence text.
The private local plan selection digest is
`22ebf90db0b248d4cf399ba84ccc87551d6ee49d1b240f1101375601636abf01`.
A stale or modified plan is refused. No automatic schema initialization on reads.
The local CLI relies on OS authority; actor/run labels are provenance, not auth.

## Exact live application action — not run

The production owner CLI accepts the reviewed private plan and mandatory
actor/run/reason/source provenance:

```sh
python3 -B attribution_annotations.py --db "$HAPA_SECOND_BRAIN_DB" \
  --apply-plan "$HAPA_ATTRIBUTION_REVIEWED_PLAN" \
  --actor Codex --run-id "$HAPA_ATTRIBUTION_RUN_ID" \
  --reason "Seeded article attribution lacks source-specific review evidence" \
  --source-reference "docs/ATTRIBUTION_RECONCILIATION_PROPOSAL_2026-10-01.md"
```

This action opens only an existing DB mode=rw with3-second lock timeout, enables
foreign keys and uses BEGIN IMMEDIATE. Within one transaction it recomputes the
complete reviewed selection, adds two tables (`attribution_annotations` and
`attribution_annotation_revocations`) and four append-only UPDATE/DELETE triggers,
then inserts142 deterministic annotations. Every original role/row/ID/confidence/
evidence/created_at and all separate human-review records remain unchanged.
A wrong/changed selection, unsupported role or conflicting correction provenance
rolls back both inserts and schema creation. Retry is idempotent and preserves
first actor/run/time receipt. There is no broad refresh, ranking/claim/FTS rebuild,
HTTP mutation endpoint, token change, or automatic human approval.

## Retrieval/display/export implementation

The current article GET route adds `attribution_evidence`, retaining originals,
annotations, revocations, stale status and active correction IDs. Article inspector
renders the original role and qualified display and flags revocation/staleness.
Actor directory recent-attribution rows add stable attribution IDs and the same
owner decorator; actor inspector displays the qualifier. Flat-export attribution
records preserve original fields and add effective display plus full annotation/
revocation JSON, without truncating the added provenance. No real private export
was run; tests use disposable data and an in-memory output buffer.

An active digest-matching annotation labels authorship/curation unverified by this
seed and review not evidenced by this seed. It does not infer never-reviewed.
Separately recorded human review remains original evidence, not upgraded to a
verified receipt by this interface. Aggregated role totals count original recorded
roles; they are not counts of approved/verified authorship and are not relabeled.

## Additive post-commit reversal

First generate a read-only digest-pinned revocation plan from the applied plan:

```sh
python3 -B attribution_annotations.py --db "$HAPA_SECOND_BRAIN_DB" \
  --revocation-plan "$HAPA_ATTRIBUTION_REVIEWED_PLAN"
```

Save privately and review that plan; apply using `--revoke-plan` instead of
`--apply-plan` with explicit actor/run/reason/source. This transaction appends up
to142 revocation receipts, each referencing the exact annotation digest; no
annotation or original record is deleted/updated. Display/export revert to
original recorded-attribution interpretation, retaining both correction and
revocation evidence. Repeating the old apply does not reactivate revoked receipts.
Reactivation requires a future separately reviewed correction version; not an
implicit retry. Revocations are themselves append-only and idempotent.

## Verified fixture coverage and live boundary

15 isolated Python tests pass: originals/manual review retained; JSON parity;
idempotence; row/scope and modified-plan refusal; correction conflict rollback;
append-only protection; concurrent lock/change refusal; live-shaped fixture-write
refusal; stale annotation flags; production apply+revoke; revocation conflict
rollback; schema+insert transactional rollback; actual flat export/actor decorator;
actual article HTTP handler before/after revoke; optional-schema read no creation.
UI JavaScript syntax passes. Browser/desktop rendering was not exercised; current
running process availability is not certified by source integration.

Parent review precedes any live application under the explicit current delegation.
This is a specific no-live-write execution boundary, not an invented repository
blanket schema approval rule. The next action is the concrete command above after
readiness review. After application, verify142 annotations, unchanged original-row
and manual-review digests, unchanged out-of-scope counts, owner readback/export
semantics and retry idempotence. No live mutation has occurred here.

Sources: [module](../attribution_annotations.py), [tests](../test_attribution_annotations.py),
[owner API/display/export](../second_brain.py), [UI](../public/app.js).

Final readiness receipt:15 Python fixtures pass and file-based article UI rendering
fixture passes active/revoked/stale/empty states and HTML escaping. UI harness
spawn graph is one Node process, zero children/workers/network/timers, no temp
state; process-boundary protocol read and statically reviewed. No browser/desktop
claim. Required owner gates pass; smoke run hapa_second_brain_smoke:3f0abd305dc19c14.
Mode=ro recheck:142/71 selection digest unchanged, both new tables absent,
303,480 total attribution records and33manual records. Manual-row digest
c20d981724222ba0cb0782e27ac596fa5902ad23380f68feaf3f115bbfc5ee13.
[UI fixture](../test_attribution_ui.mjs).
