# Base Hapa Node Standard — bootstrap implementation handoff

**Target:** `0.1.0-draft.1`  
**Current publication state:** `bootstrap_source_only`  
**Primary owner repository:** `calderwong/hapa-second-brain-node`  
**Canonical source folder:** `docs/standards/base-hapa-node/0.1.0-draft.1/`

## Outcome

Make the new Base Hapa Node Standard discoverable in the actual local Second Brain, retain its initial source provenance, establish authentic node/board/registry bindings, and extend existing refresh machinery so later owner-approved releases can be proposed to node repositories. Keep the current application's data, privacy boundary, and independent protocol ownership intact.

This is an additive implementation task. The published source bundle is not proof that runtime ingestion, signing, registrations, or schedules have happened.

## Known state and evidence limits

- The draft source bundle and adoption templates define the seven user-selected pillars and proposed shared requirements. Read `STANDARD.md`, `IO_BAR.md`, `GOVERNANCE.md`, `CONFORMANCE.md`, and `release.json` before implementation.
- Second Brain's source documents a local UI/API at `127.0.0.1:8767`, the `grouping_refresh_registry`, `listen-sync`, and `auto-refresh-groups` integration points. Those are existing mechanisms to inspect and extend.
- The review environment's browser connection to the documented Second Brain address was refused on 2026-11-27. That observation does not establish whether CJ's local service is stopped, inaccessible from this environment, or otherwise unavailable. No live ingestion or scheduler result was verified by that attempt.
- Actual standards signing key, Second Brain record reference, and standards scheduler activation remain unset. Do not fill them with invented identifiers.
- Source publication alone does not move private databases or source histories into Git. Read and obey the repository's `AGENTS.md` and data-boundary documents.
- The separate connectivity v0.1 contract remains canonical in the Versus repository. Preserve the current consumer applications' bounded peer-connectivity tasks and their no-new-VPS target.

## Phase 1 — Verify the bundle and establish the local source record

1. Inspect the current repository and preserve concurrent work. Locate the canonical version folder and independently recompute every file digest/size and the bundle hash using `GOVERNANCE.md`'s exact algorithm.
2. Locate the actual current Second Brain source/runtime through the existing node manifest and local configuration. Preserve loopback binding and existing access controls. Do not guess a public endpoint or widen exposure to make ingestion convenient.
3. Inspect the real supported import/article/provenance interfaces. Use the actual owner-supported operation to ingest or register the standard. If no safe route exists, implement a small adapter in the existing feature spine; document it as newly added rather than claiming a route existed.
4. Retain the exact source version, bundle hash, repository commit/reference, authoring date, source decision, and `bootstrap_source_only` history. Make the readable standard retrievable through Second Brain's UI, CLI, API, and desktop shell using the same underlying record.
5. Record the real returned local record identity and receipt. Query it through the actual runtime to verify the version/content identity and source links. Distinguish source ingestion, index projection, and Wiki projection rather than giving them one success bit.

**Acceptance:** one authentic source record and retrievable article/explanation, original source hashes intact, meaningful four-surface parity mapping, and no private data added to public source. If signing is not yet available, the record stays an unsigned draft with that limitation explicit.

## Phase 2 — Confirm ownership and registration bindings

1. Resolve the actual node definition and instance identities from existing manifests and owner records. Keep definition registration separate from any private installation registration.
2. Find the node's existing Hapa Kanban board and reconcile its binding. Create a new board only if the owner-supported mechanism confirms none exists. Add bounded implementation/adoption tasks to that node-owned board using stable operation IDs; a generic shared board is not proof of a dedicated node board.
3. Register or update the real Quest Keeper, Telemetry, Second Brain, and Wiki bindings through their supported adapters. Persist intents before sending, preserve visibility, and verify service-issued acceptance references. Do not store credentials in the public sidecar.
4. Link the Base Hapa Node Standard's ownership change in Second Brain and the existing Hapa Protocol Standards summary/Wiki explanation. Apply that change to this standard only. Domain Wiki canon and the separate connectivity contract retain their owners.
5. Keep rejected/pending bindings visible and retryable. A locally queued intent does not count as accepted registration.

**Acceptance:** restart does not create a second board or duplicate registry entries; actual accepted bindings are distinguishable from pending configuration; private installation details remain private.

## Phase 3 — Integrate standards checks into existing refresh machinery

1. Add an owned standards/adoption grouping to `grouping_refresh_registry`, using the current implementation's supported schema and conventions.
2. Register source signatures, upstream dependencies, lock scope, cooldown, runtime class, watch keys, expected output, manual recovery action, and actual run evidence.
3. Integrate changed-source/reconnect triggers with `listen-sync` and bounded execution with `auto-refresh-groups`. Keep listener-safe behavior and heavy-work exclusions. Avoid a second independent infinite polling loop.
4. Implement the daily discovery/drift/reconciliation, weekly adoption digest, and monthly review defaults from `GOVERNANCE.md`, or explicitly record the chosen owner-authorized schedule deviation. A scheduled configuration, a due job, an attempted run, and a successful result must be distinguishable.
5. Provide `dry-run`/plan behavior where practical. Expose status/check/proposal/reconciliation through the same feature spine to UI, CLI, API, and desktop shell. Logical capability names in the spec are not already existing routes; document their actual mapping.
6. Default to detect-and-propose. Verified new metadata may create a reviewable adoption change; it cannot itself execute downloaded code, widen telemetry disclosure, or activate new network services.

**Acceptance:** a source-change fixture produces one deduplicated standards check and relevant downstream proposal; failed/offline runs retain the prior verified bundle and a truthful retry/manual-recovery state. A successful run has an actual run record and output reference, not only a changed schedule field.

## Phase 4 — Classify the fleet and propose mirrors

1. Build an inventory from the actual node registry and accessible repositories. Record node definition, repository, owner, visibility, role, existing manifest, and current standards/adoption state.
2. Classify each as a node, multi-node repository, supporting library/tool, documentation-only source, or archived/reference repository. Do not claim every Hapa-named repository is an active node or already conforms.
3. For actual nodes, add the portable bundle, `hapa-standard.json` sidecar, and `docs/HAPA_NODE.md` adoption mapping. Keep the current `hapa-node.json` intact. Use a reviewed copy of one exact release across consumers.
4. Add README/agent-guide links and only the gap tasks relevant to that node. Preserve repository visibility. Never copy private findings, local paths, corpus contents, or live registry details into public mirrors.
5. Record distribution, adoption, implementation, and verification separately. Read back each changed repository's exact bundle files/pin and retain the actual publication reference.

**Acceptance:** an accurate inventory reports covered, pending, blocked, and non-node supporting repositories. It does not describe the entire ecosystem as updated merely because two applications received mirrors.

## Phase 5 — Prepare release signing without inventing authority

1. Resolve the real owner's approved trust baseline, signing capability, and recovery policy. If unavailable, retain a visible blocker; do not generate an unrelated identity and declare it canonical.
2. Publish a new immutable release manifest/version when the owner authorizes a signed release. Preserve the initial draft's bytes and history.
3. Bind every bundle file and the aggregate digest. Sign exact `release.json` bytes in a detached signature record under the declared real profile. Verify from a second read path and an already authorized trust baseline.
4. Add bounded validation for altered files, same-version conflicting content, mixed bundles, wrong signers, stale metadata, and interrupted adoption. Use an established secure-update library if chosen; do not assert TUF conformance from a partial property list.

**Acceptance:** authentic signed release and ledger/publication evidence, or an honest unsigned-draft state with the specific missing owner binding. Both outcomes are more useful than a fabricated green status.

## Focused verification and completion report

Preserve the LooseScrews approach: verify changed boundaries as they are assembled, then run the relevant integrated gate once. Do not add broad unrelated QE cycles to a documentation/governance slice.

At minimum demonstrate:

- Bundle verification and a rejected altered/mixed bundle.
- Durable registration/update intent across restart with idempotent reconciliation.
- Actual Second Brain retrieval and source provenance.
- A real refresh attempt with source signature, result, and manual recovery path.
- Four-surface capability mapping and truthful unsupported/pending states.
- An adoption proposal that does not silently change runtime permissions or application behavior.

Finish with a report naming the implementation/source commit, actual runtime/build, files changed, checks run, authentic record/board/registry receipts, newly activated schedule identities, and remaining blockers. Separate source inspection, controlled fixtures, actual local runtime, packaged execution, independent-network verification, and human acceptance. Never report a local fixture or Git commit as a live service receipt.

The two current applications can continue their scoped peer-connectivity corrections while this foundation work proceeds. Their friend tests do not require a new VPS, a new universal SDK, or a completed ecosystem-wide rollout.
