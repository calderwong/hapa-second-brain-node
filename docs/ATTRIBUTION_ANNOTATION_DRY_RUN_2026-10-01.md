# Attribution annotation dry-run prototype — 2026-10-01

Status: owner-side prototype; live application disabled by design. This implements
planning and disposable fixture writes only. It is not integrated into the current
HTTP/UI/export routes, and it does not relabel historical live records yet.

## Read-only live plan

`python3 -B attribution_annotations.py --db "$HAPA_SECOND_BRAIN_DB"`
requires an existing database, opens SQLite mode=ro, sets query_only and does not
initialize a schema. Its output contains IDs, targets, roles and full-original-row
SHA256 digests, not original evidence text. Keep this private plan local.

The inspected plan contains142 records over71 articles, predicate
`target_type='article' AND source_system='seed_wiki_article'`, selection digest
`22ebf90db0b248d4cf399ba84ccc87551d6ee49d1b240f1101375601636abf01`.
Each correction ID is deterministic for version/attribution ID/basis. A fresh plan
must match before any future application; old digest is not ongoing authorization.

## Exact proposed live action/diff — not applied

1. Add one `attribution_annotations` table with correction_id PK,
   attribution_id FK, original_digest, basis, review_status, actor, run_id,
   reason, source_reference and created_at. UNIQUE(attribution_id,basis).
   Add two triggers refusing UPDATE and DELETE on annotations. No existing
   table, original role, confidence, created_at or source evidence is changed.
2. Via a future production owner writer, acquire BEGIN IMMEDIATE with bounded
   timeout; regenerate and compare the entire reviewed plan. Append exactly142
   annotations with `basis=heuristic_seed_from_summary` and
   `review_status=not_evidenced_by_seed`, plus actor/run/reason/source/time.
   Refuse changed records/selection, unsupported roles or conflicting provenance.
   Existing identical annotations become no-ops, preserving first receipt.
3. Integrate effective_view into targeted owning attribution reads/UI/export.
   Present original fields and annotation together, explicitly labeling seeded
   authorship/curation unverified by this seed. Retain separately recorded review
   evidence without claiming the prototype validated it. Missing seed evidence
   must never imply no human review ever occurred. Flag annotations whose original
   digest changed; do not silently apply stale annotations.
4. After application verify142 annotations, unchanged142 original digests,
   all manual/out-of-scope records unchanged, and unchanged ranking/claim/FTS
   projections. Record owner readback and idempotence. No broad refresh.

The present module refuses fixture schema/writes outside in-memory or /tmp
*.fixture.sqlite databases. There is no live apply command. The production writer
and integration changes above must be separately implemented/reviewed before
application; removing this restriction is not a current task action.

## Tests

`python3 -B -m unittest -v test_attribution_annotations`:9 tests pass.
They cover original/manual review preservation; effective JSON display/export
parity; idempotence preserving first provenance; stale row/scope refusal; modified
plan refusal; conflict atomic rollback; append-only triggers; concurrent lock and
changed snapshot; refusal to initialize a live-shaped path; and stale annotation
flagging. All writes use memory or disposable temporary fixtures.

Rollback before commit is transactional. Post-application logical reversal needs
a future append-only supersession/revocation record and effective-view handling;
the current prototype does not implement revocation. Do not remove annotation
triggers or delete receipts to reverse interpretation. This limitation must be
resolved/tested in production writer review. Original rows remain recoverable.

## Review boundary

CJ's current delegation explicitly limits this step to dry-run/fixtures and
requires parent review of concrete scope/risk before any live action. The owner
rules require provenance-preserving interfaces; they do not impose a blanket
human approval for every additive schema change. Review this specific action,
not a broad refresh. No live schema, historical row or service was changed.

Sources: [prototype](../attribution_annotations.py), [tests](../test_attribution_annotations.py),
[reconciliation proposal](ATTRIBUTION_RECONCILIATION_PROPOSAL_2026-10-01.md).
