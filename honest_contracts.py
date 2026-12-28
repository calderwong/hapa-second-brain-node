"""Pure v1 contract helpers. These diagnose; they never resume or mutate owners."""
from datetime import datetime, timezone
from context_packs import digest


def negotiate(manifest, expected_owner, supported_contracts, observed_revision):
    reasons = []
    if manifest.get("owner") != expected_owner:
        reasons.append("owner_mismatch")
    if manifest.get("contract") not in supported_contracts:
        reasons.append("unsupported_contract")
    current = digest(manifest)
    if observed_revision is not None and observed_revision != current:
        reasons.append("stale_projection")
    return {"compatible": not reasons, "reasons": reasons, "owner_revision": current,
            "consumer_revision": observed_revision, "authority": "discovery_not_permission"}


def operational_state(*, control, observed_at, progress_at, now, counts, pause=None, stale_seconds=300):
    required = {"pending", "leased", "annotated", "partial", "gaps", "failed"}
    if required - set(counts) or any(type(counts[k]) is not int or counts[k] < 0 for k in required):
        raise ValueError("Complete nonnegative counts required; missing is not zero")
    def age(value):
        try:
            seconds = (datetime.fromisoformat(now.replace("Z", "+00:00")) -
                       datetime.fromisoformat(value.replace("Z", "+00:00"))).total_seconds()
            return seconds if seconds >= 0 else None
        except (ValueError, TypeError, AttributeError):
            return None
    heartbeat_age, progress_age = age(observed_at), age(progress_at)
    outstanding = sum(counts.get(k, 0) for k in ("pending", "leased", "partial", "gaps", "failed"))
    if pause or control in {"paused", "held", "stopped"}:
        state = "held"
    elif control == "failed":
        state = "failed"
    elif counts.get("pending", 0) == 0 and counts.get("leased", 0) == 0:
        state = "partial" if outstanding else "done"
    elif control == "running" and heartbeat_age is not None and heartbeat_age <= stale_seconds:
        state = "progressing" if progress_age is not None and progress_age <= stale_seconds else "running_no_recent_progress"
    elif control == "running":
        state = "stale_running_claim"
    else:
        state = "leased" if counts.get("leased", 0) else "requested"
    return {"contract": "hapa.operational-observation/v1", "state": state, "control": control,
            "full_annotations": counts.get("annotated", 0), "unresolved": outstanding,
            "counts": counts, "heartbeat_age_seconds": heartbeat_age, "progress_age_seconds": progress_age,
            "pause_origin": (pause or {}).get("origin", "unknown") if state == "held" else None,
            "auto_resume_authorized": False}


def identity_join(*, avatar_id, agent_namespace, instance_id, board_id, evidence):
    # Owner-issued IDs and explicit observations; display names never join records.
    if not all(isinstance(x, str) and x for x in (avatar_id, agent_namespace, instance_id, board_id)) or not evidence:
        raise ValueError("Explicit IDs and owner evidence required")
    return {"contract": "hapa.identity-join/v1", "avatar": {"owner": "hapa-avatar-builder", "id": avatar_id},
            "memory": {"owner": "hapa-second-brain", "namespace": agent_namespace},
            "instance": {"id": instance_id, "meaning": "attribution_not_authenticated_principal"},
            "board": {"owner": "hapa-overwatch-kanban", "id": board_id}, "evidence": evidence,
            "authority": "join_not_permission_or_identity_proof"}


def receipt(*, action_id, actor, owner, source_revision, scope, outcome, evidence):
    if outcome not in {"succeeded", "refused", "uncertain"} or not all(
            isinstance(v, str) and v for v in (action_id, actor, owner, source_revision, scope)):
        raise ValueError("Invalid receipt")
    if not isinstance(evidence, list) or (outcome == "succeeded" and not evidence):
        raise ValueError("Success needs evidence")
    return {"contract": "hapa.action-receipt/v1", "action_id": action_id, "actor": actor, "owner": owner,
            "source_revision": source_revision, "scope": scope, "outcome": outcome, "evidence": evidence,
            "replay": "read_owner_before_identical_replay" if outcome == "uncertain" else "no_automatic_retry"}
