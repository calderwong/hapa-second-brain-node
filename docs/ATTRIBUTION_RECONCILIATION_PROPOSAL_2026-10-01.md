# Bounded attribution reconciliation proposal — 2026-10-01

Status: proposed owner migration; not applied, not human-approved.

## Observed scope

Read-only existing owner DB counts: 303,480 total attribution records; exactly
142 `target_type=article AND source_system=seed_wiki_article` rows across 71
article targets (71 creation, confidence .86; 71 curation, confidence .72).
Seed metadata contains article_type only; no review receipt. This absence in
seed metadata does not establish that a human never reviewed an article.
104 article ranking rows have generic `Codex synthesis` and .82; 139,939
source_claim rows have fixed .58. Those are separate derived projections, not
142 additional attribution records. Other source categories are out of repair scope.

## Why not use the existing broad refresh

`second_brain.py:refresh_information_attribution_layer` deletes six source
categories, matching actor-memory states and generated derivation categories,
commits, then rebuilds. `add_information_attribution` uses INSERT OR REPLACE and
resets created_at. Neither is a history-preserving targeted correction API.
No refresh-attribution or manual SQL update was run. Existing rows remain intact.
The generator now labels future article seed metadata as heuristic summary-based,
review not evidenced by seed, and identity not verified by seed. This adds no
new human approval and does not certify any article false.

## Precise proposed owner repair

Implement a versioned, owner-reviewed additive attribution annotation interface
inside Second Brain, not a competing store. Support explicit attribution IDs,
expected old-row digest, actor/run/reason/source and dry-run. Retain all original
rows/IDs/roles/confidence/evidence/created_at. Append one correction annotation per
selected 142 seeded records with idempotent correction key and evidence basis.
Retrieval must expose both original attribution and annotation; UI labels these
seeded roles as unverified authorship/curation, not human approval. Preserve any
separately evidenced review instead of overwriting it. Refuse stale digests,
non-seed targets, unmanaged author changes and concurrent conflicting annotations.

Approval needed before live historical reconciliation: approval of this additive
schema/API and retrieval semantics, plus explicit application to the dry-run
selected IDs. This task does not approve reclassifying historical actor roles,
erasing records or rebuilding all attribution. A broad refresh is not an
acceptable shortcut. Current request authorizes documentation/template labels;
this proposed owner schema and historical interpretation require review.

## Acceptance and validation plan

Use disposable fixture DBs: mixed seed/manual records, explicit human review,
stale-digest conflicts, rollback, repeat idempotence, query/UI original+annotation
readback, and FTS/ranking ownership unchanged. Before live apply, mode=ro count
and digest all 142 exact predicate matches; show affected IDs privately through
the owner interface. In one transaction append annotations only, then verify
142 annotations, unchanged original-row digests, unchanged 33 manual attribution
records and all out-of-scope row counts. Document lock timeout and rollback.
Reconcile generic rank/claim labels independently with targeted projection APIs;
never mass-update their confidence to pretend empirical verification.

Reproducible count predicates: `SELECT role, relation, confidence, COUNT(*) FROM
information_attributions WHERE target_type='article' AND source_system=
'seed_wiki_article' GROUP BY role, relation, confidence`; rank predicate
`target_type='article'`; source-claim predicate `claim_type='source_claim'`.
Query-only receipt saved locally with SQL and aggregate results. No raw-text export.

Owning source: [second_brain.py](../second_brain.py), [API limits](API.md),
[audit ledger](EMPIRICAL_GROUNDING_AUDIT_2026-10-01.md).

Blast-radius check (read-only): broad refresh currently selects 214,158
attributions, 78,784 memory-state rows and 71 derivations for deletion/rebuild.
The targeted142 article rows have zero missing article targets. This confirms
why the broad command is not the approved repair path.
