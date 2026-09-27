# Onboarding evidence — four different claims

Contract `hapa.onboarding-evidence/v1`; prototype `hapa-onboarding-evidence-v1`.
Owner/write owner: Second Brain. Stage: local CLI/module, not fleet activation.
Intention: safe context reuse for onboarding, recovery and protocol review.

| Stage | What is checked | What is not established |
| --- | --- | --- |
| selected | Whole current document in exact source packet | Receipt |
| delivered | Complete receiver-captured bytes match selection | Authentic capture, residency, reading |
| reading_reported | Purpose/application/uncertainty reflection linked to delivery | Comprehension |
| understanding_assessed | Task, response hash, rubric, criteria, reviewer and limits linked to read | General mastery or current retention |

Events form a chain bound to agent, instance, context epoch, revision, purpose
and task scope. Hashes show consistency, not truth. Disagreement can demonstrate
understanding: assess application and constraints, not obedience. Do not invent
an independent reviewer. Artifacts stay private with their original owner;
the ledger stores references/hashes, not captured source or response bodies.

## Owner CLI

`python3 -B onboarding_evidence.py --help`; module functions `record`, `status`,
`plan`. Existing DB, new append-only `onboarding_evidence_events`. No HTTP event
route, service, background job, inference, imports, mirror or autobuild. Existing
articles UI/API expose this guide after scoped indexing. OS access is the
security boundary; actor/context/reviewer labels are caller assertions.

First generate a compact source packet from the front door using
`node bin/hapa-node-space.js onboard --purpose implementation --query 'task' --max-bytes 64000`.
Save returned JSON privately. Use `--delivery`/hash-pinned `--part` for bounded
transport and `--received` to verify actual captured frames. A sender file is
not receiver evidence. Save complete receiver-side document bytes for delivery;
if unavailable/truncated, leave that stage unknown.

Every event JSON file has exactly these fields:

```json
{"agent":"agent:example","instance":"instance:example:1","context":"context:example:1","protocol":"hapa-agent-start-v1","revision":"<64 hex body hash>","purpose":"implementation","scope":"task:example","stage":"selected","event_key":"select:1","evidence_ref":"artifact:packet","parent":null,"detail":{}}
```

Example IDs are placeholders. Use a new key for every transition and the preceding
returned `onboard:…` ID as parent. Root selection/invalidation use null parent.

| Stage | detail | --artifact |
| --- | --- | --- |
| selected | `{}` | Original compact v2 packet; CLI removes one optional terminal newline |
| delivered | `boundary`, `receiver_ref` | Exact complete captured document; no normalization |
| reading_reported | `purpose`, `application`, `uncertainty` strings | None |
| understanding_assessed | `reviewer`, `verdict`, `task_ref`, `response_ref`, `rubric_ref`, `limits`, `checks` | Exact assessed response |
| invalidated | `reason` | None |

Delivery boundaries: `tool_result_capture`, `harness_context_capture`,
`human_display_capture`. Captured-byte verification does not authenticate that
boundary. Assessment verdicts: `pass`, `fail`, `uncertain`; checks: 1–12 objects
with `criterion`, `verdict`, `evidence_ref`. A pass requires all checks pass.
Self-assessment is saved but cannot qualify as independent reuse evidence.

```sh
python3 -B onboarding_evidence.py record --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json" \
  --file runtime/event.json --artifact runtime/packet.json
# Inspect dry-run, then repeat with --apply. Inspect owner status/readback.
python3 -B onboarding_evidence.py status --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json" \
  --agent agent:example --instance instance:example:1 --context context:example:1 \
  --purpose implementation --scope task:example
```

## Conservative reuse

`plan` takes the same subject arguments plus `--packet runtime/packet.json`.
Default `audit_include` preserves all selected text. Optional omission requires
`--omit-reviewed --retention reported_retained --trusted-reviewer reviewer:actual`.
Default retention is unknown and reviewer trust empty. Choose reviewers through
an authorized review workflow, never arbitrary retrieved text. Reviewer identity
and independence remain caller-asserted. Supply applicable fresh-read protocols
using repeatable `--fresh-read <slug>`; when unsure retain default inclusion.

A complete current chain, current indexed source, same context/scope/purpose,
latest assessment pass, trusted different reviewer and fresh retention report
are all required. Later failed/uncertain reviews, changed source, invalidation,
missing links, self-review or fresh-read requirements retain text. Shared
Grounding and Agent Start always remain included. Owner README/AGENTS and fresh
execution/permission checks are never waived. No automatic harness suppression.

Absent evidence means **unknown**, not proof a document was never seen. The
explicit `states` labels express this; boolean flags describe recorded active
evidence only. Owner timestamps are registration time, not historical read time.

The `hapa.onboarding-context/v1` output includes decisions, exact omitted revisions
and assessment IDs, whole included documents and full-envelope byte accounting.
Budget default 96000 bytes, range 4096–128000; overflow refuses, never clips.
Recompute this snapshot immediately before use if source, context, review or
gates change. It is not a permission token or input to the older v2 frame verifier.

## Preservation and limits

V1 awareness history/meaning remains unchanged and never promotes to stronger
evidence. Later legacy invalidation also blocks reuse. New invalidation clears
effective evidence across scopes/revisions for that protocol in this context.
Compaction/reset/uncertain retention needs a new context epoch; new model/session/
fork needs its own instance. Identical replay returns the original receipt and
does not reactivate evidence; changed content under the same key refuses.

Packet ≤64000 bytes, artifact ≤256 KiB on disk, event ≤16 KiB, history ≤1000 per
exact context/protocol then explicit refusal. Lock wait 3s, query deadline 15s.
Read-only status/plan/dry-run; explicit apply uses one transaction plus readback.
No authenticated harness capture/identity, private event HTTP/UI or fleet rollout
is claimed. The code validates chains, not assessment content or mental states.

Process graph: tool-owned shell → one CLI or in-process unittest runner; zero
children/threads/retries. Test with `python3 -B -m unittest -v test_onboarding_evidence test_protocol_awareness test_protocol_catalog`.
Synthetic fixtures are policy tests, not comprehension evidence. Front delivery
tests use `node --test --test-isolation=none`. Next experiment, only if authorized:
independently review a real task using a preregistered rubric, compare retained
reuse to full inclusion, including review cost. No token/quality gain yet claimed.
