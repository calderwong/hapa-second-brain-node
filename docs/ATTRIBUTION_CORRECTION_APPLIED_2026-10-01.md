# Exact attribution correction applied — 2026-10-01

Status:142 additive annotations applied and verified locally; service not started
or reloaded. No source/private corpus export or public push.

## Recovery point and preflight

Used existing owner `second_brain.backup_database_to_path`, backed by SQLite's
online backup API, to create a consistent private local recovery copy before
application. Backup size15,351,787,520 bytes; PRAGMA quick_check passed using
mode=ro&immutable=1 on the offline copy (its copied WAL-mode header requires this
read-only offline treatment when no sidecars exist). This flag was never used
on the live DB. Recovery point is private, outside source Git; raw copy/WAL copying
was not used. Private audit receipts retain its exact path.

Backup and pre-apply live state matched:136original table counts,454original schema
objects, all303,480attribution record digests and all33manual record digests.
Exact142-record/71target selection digest remained
22ebf90db0b248d4cf399ba84ccc87551d6ee49d1b240f1101375601636abf01.

## Applied action and owner readback

Invoked only the owning attribution_annotations.py CLI with the reviewed plan,
actor Codex, run grounding-20261001-exact142-live, reason identifying missing
source-specific seed review evidence, and the reconciliation proposal source.
Transaction returned inserted142, unchanged0. Added exactly two tables, four
append-only triggers and their three automatic indexes. No broad refresh.

Post-apply mode=ro verification:
- All136original table counts and454original schema objects unchanged.
- All303,480original attribution rows: same full-record fingerprint.
- All33manual attribution rows: same full-record fingerprint.
- Exact142selected original rows and selection digest unchanged.
-142annotation receipts,0revocations,142active digest-matching qualifiers over71articles.
- Foreign-key check passed; no orphan targets.
- Effective owner JSON display/export parity verified entirely in memory; no
  private export file or raw evidence output produced.
- Exact same CLI reapply returned inserted0, unchanged142; every original
  annotation actor/run/timestamp/provenance digest remained unchanged.

All existing-table counts and original attribution fingerprints establish the
bounded preservation checked here; this is not a byte-level fingerprint of every
private payload in unrelated tables. Owner code writes only the new two tables;
no other data path or concurrent change was observed in the compared counts.

## Recovery if interpretation needs reversal

Prefer the tested owner read-only revocation-plan followed by explicit
--revoke-plan: append receipts, preserve annotations and originals, revert effective
interpretation. No live revocation was needed. Full recovery copy remains available;
restoring it would require coordinated owner shutdown and reconciliation of any
subsequent writes, not blind replacement of the current database.

## Runtime exposure and scoped start plan

No listener existed on127.0.0.1:8767 at preflight or final check. Thus no observed
default-port service currently exposes the changed read interpretation. Source
integration and owner in-process readback are verified; live HTTP serving is not.
No service was launched/reloaded under the current no-reload instruction.

When startup is separately authorized: confirm no existing listener, verify the
same existing DB, read current owner holds, use the documented loopback launcher
from this checkout with explicit HAPA_SECOND_BRAIN_DB (never initialize another
store), retain its process/session handle, then check /api/health owner/database
identity and one /api/articles/{slug} containing a selected article's qualifier.
Inspect that article's UI and actor view. Do not resume import/sync/workers, widen
network bind or change credentials. If an eligible service appears before that
step, verify its exact PID/root and coordinate its owner before any scoped restart.

Sources: [owner interface and commands](ATTRIBUTION_ANNOTATION_DRY_RUN_2026-10-01.md),
[recovery policy](LOCAL_SERVICE_RECOVERY.md), [backup owner](../second_brain.py),
[audit ledger](EMPIRICAL_GROUNDING_AUDIT_2026-10-01.md).
