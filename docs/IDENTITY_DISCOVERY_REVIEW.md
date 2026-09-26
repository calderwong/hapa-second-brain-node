# Honest discovery, identity and revisions · review boundary

Linden priorities1–2,2026-09-26. First-pass prototype; no change of custody.

## Exact owner joins

| Layer | Exact key | Source owner / evidence |
| --- | --- | --- |
| Avatar | `linden` | Builder compact index `hapa.avatar-index.v1`, live read2026-09-26; record updated2026-09-26T18:42:47.095Z |
| Agent memory | `agent:linden` | Second Brain `agent_notes`, target_type `agent_identity`; nine verified records in this pilot |
| Current attributed instance | `instance:linden:20260926:genesis-01` | Original instance note, exact revision-pinned fresh-process readback; user-declared runtime configuration |
| Work board | `avatar-linden-0b691f0b0e8a` | Kanban's private Avatar board config and owner event receipts; subject AvatarID `linden`, agentID `agent:linden` |
| Task/source revision | owner-specific event/record hash | Kanban append-only event IDs; Second Brain record revision; Node Space node-map source hash |

Roundtrip is by explicit IDs, never display name. Duplicate-name separation is
tested in Node Space and the pure join helper; names do not mint credentials.
This document is a projection of inspected owner records, not a new identity
registry. The Builder birth receipt still must not be described as proof of the
current edited Avatar/Card content. No Card custody history is migrated here.

## Implemented discovery fix

Node Space `nodes` and `GET /v1/nodes` now use a bounded dedicated reader instead
of all of `getContext()`. Every repeated Markdown header is excluded. Rows
separate readable roots, unresolved macros, genuinely missing paths and access
failures. Unknown root is not missing; unprobed runtime is not offline.
The live inventory returned64rows,54readable,10unresolved,0missing,0inaccessible;
online count is null, not invented zero. Observation time and exact source revision
are included. Six tests and both CLI/desktop smoke paths passed. Local source
commit `edabfba`; no remote publication. Existing Node Space service-health APIs
retain their separate probe behavior.

## Reference contracts versus deployed enforcement

`honest_contracts.py` supplies pure diagnostic contracts:

- `negotiate`: exact owner/version/source revision; stale or unsupported is explicit.
- `operational_state`: requested/leased/running-without-progress/progressing/stale/
  held/partial/failed/done. Complete nonnegative counts required; no inference of
  success from committed totals. Pause origin remains separate and never grants
  automatic resume authority.
- `receipt`: one common envelope for success, refusal, uncertain transport;
  uncertainty requires owner readback before identical replay, not a guessed retry.
- `identity_join`: exact IDs plus evidence, explicitly not authenticated identity.

These are executable, fixture-tested **reference helpers**. They are not yet
wired into every node, daemon or UI. No worker pause/resume control is changed.
The existing Linden memory client already preserves an uncertain request before
dispatch and reconciles owner receipts; no new distributed transaction guarantee
is made. The new context pack carries exact permission/source revisions and
refuses stale evidence expansion; the inspector labels historical snapshots.

## Review decisions still needed

1. Accept the narrow initial notes adapter and contract, or prioritize the turn
   ledger adapter next within priority2. Do not imply the whole corpus is covered.
2. Choose a controlled owner-service restart and credential provisioning window
   before enabling the new private HTTP route. Legacy API access remains unlocked.
3. Decide which operational consumers should adopt these contracts first.
4. Investigate the backend producer behind the legacy smoke report's circular
   JSON failure. A small tested guard now converts unserializable results into
   failed steps, preserving report usability without claiming backend success.
   Do not use passing fixtures as fleet health.

Priorities3–6, inference workers, schedules, other memory owners and the existing
delivery/publication holds were not changed.
