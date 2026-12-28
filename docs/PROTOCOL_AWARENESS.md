# Protocol awareness: local owner CLI

Additive [onboarding evidence ledger](ONBOARDING_EVIDENCE.md) supplies the newer
selection/delivery/reading/assessment chain and conservative optional-reuse gate.
The V1 history and semantics below remain intact; no automatic promotion occurs.

Status: v1 local prototype · 2026-09-26. Entry knowledge is in the front door's
`docs/HAPA_SHARED_GROUNDING.md` and `docs/AGENT_START.md`; indexed article slugs
are `hapa-shared-grounding-v1`, `hapa-agent-start-v1` and
`hapa-protocol-awareness-v1`. Retrieve these through existing articles UI/API.

## Purpose and ownership

Remember which exact protocol a particular agent instance/context has been
exposed to, without confusing source delivery, reported reading, application
and internalization. Second Brain owns `protocol_awareness_events` in its existing
configured DB. No new server, namespace biography or actor identity is created.
Existing `actor_memory_states` collapses by actor/target/route and upserts; it
cannot preserve immutable revision/context encounters, so this additive ledger
does not relabel or overwrite those older records. Generic human `exposures`
likewise retains its original meaning.

## Read-only status

```sh
python3 -B protocol_awareness.py status \
  --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json" \
  --agent agent:example --instance instance:example:session1 \
  --context context:session1:epoch1
```

Replace example IDs with your actual attributed identity and an opaque epoch.
After context compaction/reset/uncertain retention, change epoch, not history.
After a genuinely new session/model/fork, change instance as well. Do not copy
another worker's receipt to avoid reading. Status does not inspect model memory.
Same-context/revision acknowledgement permits reuse only while retained and
when no applicable fresh-read rule applies. Permission/runtime checks never cache.

## Record a transition, not every read operation

Create an owner-only JSON payload in your ignored runtime directory:

```json
{
  "agent": "agent:example",
  "instance": "instance:example:session1",
  "context": "context:session1:epoch1",
  "protocol": "hapa-shared-grounding-v1",
  "revision": "<exact 64-character body SHA-256 from source packet/status>",
  "stage": "presented",
  "event_key": "grounding-presented-1",
  "evidence_ref": "tool-result:exact-full-document-in-this-context"
}
```

`presented` means the caller reports that exact text was supplied to this context,
not merely that it was generated/saved. Record only documents actually supplied,
never a packet's omitted documents. If tool output was truncated, fetch the
missing text before claiming a full read.

```sh
python3 -B protocol_awareness.py record \
  --source-root "$HAPA_FRONT_DOOR_ROOT" \
  --manifest "$HAPA_FRONT_DOOR_ROOT/docs/agent-ops-index.json" \
  --file runtime/presented.json
# Review the dry-run, then repeat with --apply; inspect receipt/status afterward.
```

For `acknowledged`, use a NEW event key and include `reflection` with nonempty
`purpose`, `application`, and `question` strings (≤1,200 characters each).
The question may truthfully say no current question; disagreement is welcome.
The schema check does not judge comprehension. `applied` requires an earlier
acknowledgement and an evidence pointer to the particular use; it remains
caller-reported. `challenged` uses the same reflection shape and does not revoke
acknowledgement or adopt the proposal. `invalidated` clears effective current
exposure without deleting history. Re-present with a NEW event key afterward.

Every event binds the exact source body digest. Changed source/index requires
a new read and scoped catalog update; no automatic migration of acknowledgements.
Identical replay returns the original receipt and does not change effective
state, including after invalidation. Changed payload with the same scoped key
refuses. Following uncertain transport, check status before any identical replay.

## Boundaries and limits

- Local OS/operator access is the boundary. Supplied actor/context IDs are
  attribution, not authenticated identity. Do not expose this CLI as a network
  endpoint without a separately designed access layer.
- Status/dry-run are query-only; only explicit `--apply` writes. Writes use one
  transaction, immutable-event triggers and exact readback. DB must already
  exist; no legacy connect/build/import/refresh or mirror calls.
- Same configured DB resolution as the protocol catalog. Lock wait 3 seconds,
  SQL deadline 15 seconds, input ≤8 KiB, history ceiling 1,000 events per
  agent/protocol with explicit refusal rather than silently dropping evidence.
- Payload hashes detect accidental content changes, not a malicious DB writer.
  Evidence pointers are not dereferenced/certified. Internalization remains
  `not_measurable`; current loaded context is at best `agent_reported`.
- The onboarding v2 compiler always includes shared grounding plus routing; state-aware
  automatic prompt injection/omission, cross-harness context attestation and
  authenticated multi-user access are not implemented.
- No ledger event grants authority, restarts work, promotes canon or vetoes
  authorized privacy deletion. Keep raw transcripts and secrets out of events.

Tests: `python3 -B -m unittest -v test_protocol_awareness test_protocol_catalog`.
