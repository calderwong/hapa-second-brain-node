"""Purpose-shaped context v1. Read-only owner adapter; no inference or delivery.

No source of authority is taken from retrieved records. Access is an explicit
operator-owned binding, not an agent role/name in a query. Legacy API security
is outside this additive feature's boundary.
"""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import time

CONTRACT = "hapa.context-pack/v1"
OWNER = "hapa-second-brain"
RECIPE_VERSION = "whole-record-closure/v1"
RECIPES = {
    "research": ["question", "proposal", "observation"],
    "implementation": ["decision", "lesson", "checkpoint"],
    "review": ["challenge", "correction", "observation"],
    "handoff": ["checkpoint", "decision", "question"],
}
EPISTEMIC = {"observed", "user_declared", "source_reported", "inferred", "proposed", "fictional"}
MAX_ROWS = 5000
MAX_SOURCE_BYTES = 8_000_000
MAX_CANDIDATE_GROUPS = 256


class PackError(ValueError):
    """Stable public reason without private paths or denied record identifiers."""


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return "sha256:" + hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


def now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def access_binding(path, token=None):
    """A private operator file grants exact namespaces; HTTP also requires token.

    Filesystem/OS account access remains CLI authority. This does not protect
    against the same OS user changing this configuration. Tokens never enter packs.
    """
    try:
        p = Path(path)
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(p, flags)
        with os.fdopen(fd) as stream:
            meta = os.fstat(stream.fileno())
            if not stat.S_ISREG(meta.st_mode) or meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise PackError("access_binding_not_private")
            data = json.loads(stream.read(16385))
        if (data.get("contract") != "hapa.context-access/v1" or
                not isinstance(data.get("epoch"), str) or not data["epoch"] or
                not isinstance(data.get("namespaces"), list) or not data["namespaces"] or
                len(data["namespaces"]) > 32 or
                any(not isinstance(n, str) or not re.fullmatch(r"agent:[a-z0-9_-]{1,80}", n)
                    for n in data["namespaces"])):
            raise PackError("invalid_access_binding")
        if token is not None:
            expected = data.get("bearer_sha256", "")
            actual = hashlib.sha256(token.encode()).hexdigest()
            if not token or not re.fullmatch(r"[0-9a-f]{64}", expected) or not hmac.compare_digest(actual, expected):
                raise PackError("access_denied")
        excluded = data.get("excluded_note_ids", [])
        if (not isinstance(excluded, list) or len(excluded) > 512 or
                any(not isinstance(n, str) or not re.fullmatch(r"note:[a-zA-Z0-9_-]{1,128}", n) for n in excluded)):
            raise PackError("invalid_access_binding")
        # Revision includes exact policy, even if an operator forgets to bump epoch.
        return {"epoch": data["epoch"], "namespaces": sorted(set(data["namespaces"])),
                "excluded_note_ids": sorted(set(excluded)),
                "revision": digest({"epoch": data["epoch"], "namespaces": sorted(set(data["namespaces"])),
                                    "excluded_note_ids": sorted(set(excluded))})}
    except PackError:
        raise
    except (OSError, ValueError, TypeError):
        raise PackError("access_binding_unavailable") from None


def require_scope(binding, namespace):
    if namespace not in binding.get("namespaces", []):
        raise PackError("access_denied")


def load_notes(db, binding, namespace):
    """Filter in SQL BEFORE ranking, counting, hashing, or compression.

    One bounded consistent read transaction; mode=ro AND query_only; no legacy
    connect/schema/search/cache helpers, no imports, no child processes.
    """
    require_scope(binding, namespace)
    con = None
    try:
        con = sqlite3.connect(Path(db).resolve().as_uri() + "?mode=ro", uri=True, timeout=3)
        con.execute("PRAGMA query_only=ON")
        deadline = time.monotonic() + 5
        con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        con.execute("BEGIN")
        denied = binding.get("excluded_note_ids", [])
        predicate = "target_type='agent_identity' AND target_id=?"
        if denied:
            predicate += " AND note_id NOT IN (" + ",".join("?" for _ in denied) + ")"
        params = [namespace, *denied]
        columns = {r[1] for r in con.execute("PRAGMA table_info(agent_notes)")}
        source_columns = [f for f in ("note_id", "body_md", "provenance_json", "created_at", "agent_name", "note_type") if f in columns]
        source_bytes_sql = "+".join("coalesce(length(cast(" + f + " AS blob)),0)" for f in source_columns)
        count, total_size = con.execute(
            "SELECT count(*),coalesce(sum(" + source_bytes_sql + "),0) "
            "FROM agent_notes WHERE " + predicate, params).fetchone()
        if count > MAX_ROWS or total_size > MAX_SOURCE_BYTES:
            raise PackError("source_ceiling_requires_pagination")
        # Older Living Rings fixture/source projections need only four fields;
        # managed owner records additionally require both row attribution fields.
        attribution_columns = ("agent_name" if "agent_name" in columns else "NULL AS agent_name") + "," + ("note_type" if "note_type" in columns else "NULL AS note_type")
        rows = con.execute(
            "SELECT note_id,body_md,provenance_json,created_at," + attribution_columns + " FROM agent_notes "
            "WHERE " + predicate + " ORDER BY created_at,note_id LIMIT ?",
            [*params, MAX_ROWS + 1]).fetchall()
        if len(rows) > MAX_ROWS:
            raise PackError("source_ceiling_requires_pagination")
        size = sum(len(str(cell).encode()) for row in rows for cell in row if cell is not None)
        if size > MAX_SOURCE_BYTES:
            raise PackError("source_byte_ceiling")
        records, invalid = [], 0
        for note_id, body_md, provenance_json, created_at, agent_name, note_type in rows:
            try:
                provenance = json.loads(provenance_json)
                record = provenance["record"]
                if (provenance.get("protocol") != "hapa.living-rings.v1" or
                        provenance.get("record_sha256") != digest(record)[7:] or
                        not isinstance(record["body"], str) or len(record["body"]) > 18000 or
                        record.get("epistemic") not in EPISTEMIC or
                        not isinstance(record.get("title"), str) or len(record["title"]) > 200 or
                        not isinstance(record.get("kind"), str) or not record["body"].strip()):
                    raise ValueError()
                if (not isinstance(record.get("instance_id"), str) or
                        not isinstance(record.get("sources"), list) or
                        not all(isinstance(s, dict) and isinstance(s.get("ref"), str) for s in record["sources"]) or
                        any(not isinstance(record.get(field, []), list) or
                            not all(isinstance(k, str) for k in record.get(field, []))
                            for field in ("challenges", "supersedes"))):
                    raise ValueError()
                rendered = (f"# {record['title']}\n\n{record['body']}\n\n"
                    f"Record: {record['kind']} / {record['epistemic']}\n"
                    f"Instance: {record['instance_id']}\n"
                    "Sources: " + "; ".join(s["ref"] for s in record["sources"]))
                if body_md != rendered:
                    raise ValueError()
                if provenance.get("manager") == "hapa.agent-memory/v1":
                    expected_id = "note:" + hashlib.sha256((namespace + "\0" + provenance["record_sha256"]).encode()).hexdigest()[:32]
                    if (provenance.get("identity") != namespace or note_id != expected_id or
                            agent_name != record["instance_id"] or note_type != record["kind"]):
                        raise ValueError()
                # Body is the exact owner-stored record body, not a fresh summary.
                records.append({"id": note_id, "namespace": namespace,
                    "revision": digest({"body_md": body_md, "provenance": provenance}),
                    "body": record["body"], "title": record["title"],
                    "kind": record.get("kind", "observation"), "epistemic": record["epistemic"],
                    "instance": record.get("instance_id"), "sources": record.get("sources", []),
                    "challenges": record.get("challenges", []), "supersedes": record.get("supersedes", []),
                    "event_at": None, "ingested_at": created_at})
            except (KeyError, ValueError, TypeError):
                invalid += 1
        return records, {"status": "observed", "invalid_visible_records": invalid,
                         "coverage": "authorized_living_rings_notes_only", "observed_at": now_iso()}
    except sqlite3.Error:
        raise PackError("owner_read_unavailable") from None
    finally:
        if con is not None:
            con.close()


def resolve(records, binding, namespace, pointer):
    """Revision-pinned exact codepoint span; zero fuzzy lookup or remote follow."""
    require_scope(binding, namespace)
    if not isinstance(pointer, dict):
        raise PackError("invalid_evidence_span")
    visible = {r["id"]: r for r in records if r["namespace"] == namespace and r["id"] not in binding.get("excluded_note_ids", [])}
    record = visible.get(pointer.get("id"))
    if record is None:
        raise PackError("evidence_unavailable")
    if pointer.get("revision") != record["revision"]:
        raise PackError("stale_evidence_revision")
    a, b = pointer.get("start"), pointer.get("end")
    if (pointer.get("field") != "body" or type(a) is not int or type(b) is not int or
            not 0 <= a < b <= len(record["body"])):
        raise PackError("invalid_evidence_span")
    return {"role": "focal", "pointer": pointer, "text": record["body"][a:b],
            "preceding": [], "epistemic": record["epistemic"], "instance": record["instance"]}


def quote_pointer(record, quote):
    if not quote or record["body"].count(quote) != 1:
        raise PackError("quote_missing_or_ambiguous")
    start = record["body"].index(quote)
    return {"id": record["id"], "revision": record["revision"], "field": "body",
            "start": start, "end": start + len(quote)}


def seal(pack):
    result = copy.deepcopy(pack)
    result.pop("pack_hash", None)
    result["budget"].pop("actual_bytes", None)
    result["pack_hash"] = digest(result)
    result["budget"]["actual_bytes"] = 0
    for _ in range(8):
        length = len(canonical(result).encode())
        if length == result["budget"]["actual_bytes"]:
            return result
        result["budget"]["actual_bytes"] = length
    raise PackError("budget_accounting_failed")


def compile_pack(records, binding, namespace, *, purpose, query="", max_bytes=24000, observation=None):
    require_scope(binding, namespace)
    if purpose not in RECIPES or not isinstance(query, str) or len(query) > 1000:
        raise PackError("invalid_recipe_or_query")
    if type(max_bytes) is not int or not 2048 <= max_bytes <= 200000:
        raise PackError("budget_out_of_range")
    # Generic callers also get pre-ranking scope filtering; never count denied rows.
    visible = {r["id"]: copy.deepcopy(r) for r in records if r["namespace"] == namespace and r["id"] not in binding.get("excluded_note_ids", [])}
    if len(visible) > MAX_ROWS:
        raise PackError("source_ceiling_requires_pagination")
    words = set(re.findall(r"\w+", query.lower()))
    def score(r):
        terms = set(re.findall(r"\w+", (r["title"] + " " + r["body"]).lower()))
        recipe_match = int(r["kind"] in RECIPES[purpose])
        return (len(words & terms) + 3 * recipe_match, recipe_match, r["ingested_at"] or "", r["id"])
    # Undirected closure: neither the claim nor its correction can win alone.
    edges = {k: set() for k in visible}
    unresolved = set()
    for key, r in visible.items():
        for target in r.get("challenges", []) + r.get("supersedes", []):
            if target in visible:
                edges[key].add(target)
                edges[target].add(key)
            else:
                unresolved.add(key)
    groups, visited = [], set()
    for key in sorted(visible):
        if key in visited:
            continue
        stack, group = [key], set()
        while stack:
            item = stack.pop()
            if item in group:
                continue
            group.add(item)
            stack.extend(edges[item] - group)
        visited.update(group)
        groups.append(group)
    mandatory = set().union(*(g for g in groups if any(visible[k]["kind"] == "anchor" for k in g))) if groups else set()
    ranked = sorted(groups, key=lambda g: max(score(visible[k]) for k in g), reverse=True)
    observation = observation or {"status": "fixture", "coverage": "caller_scoped_records", "observed_at": now_iso(), "invalid_visible_records": 0}
    def build(selected):
        entries = []
        for key in sorted(selected, key=lambda k: score(visible[k]), reverse=True):
            r = visible[key]
            entries.append({"id": key, "revision": r["revision"], "title": r["title"],
                "body": r["body"], "kind": r["kind"], "epistemic": r["epistemic"],
                "instance": r["instance"], "sources": r["sources"],
                "event_at": r["event_at"], "ingested_at": r["ingested_at"],
                "related": sorted(edges[key]), "linked_evidence_unavailable": key in unresolved,
                "pointer": {"id": key, "revision": r["revision"], "field": "body", "start": 0, "end": len(r["body"])}})
        omitted = sorted(set(visible) - selected)
        partial = bool(omitted or observation.get("invalid_visible_records") or selected & unresolved)
        return seal({"contract": CONTRACT, "owner": OWNER, "namespace": namespace,
            "purpose": purpose, "query": query, "recipe": RECIPE_VERSION + ":" + purpose,
            "ranking": "literal_term_overlap_plus_3_recipe_kind; registration_recency_tiebreak",
            "status": "partial" if partial else "complete_within_declared_scope",
            "authority": "evidence_only_not_execution_permission",
            "budget": {"unit": "utf8_bytes_entire_canonical_json", "max_bytes": max_bytes},
            "access_revision": binding["revision"], "source": observation,
            "entries": entries, "omissions": {"authorized_records": len(omitted), "sample_ids": omitted[:16],
                "reason": "budget_or_candidate_ceiling_with_disagreement_closure" if omitted else None,
                "candidate_group_ceiling": MAX_CANDIDATE_GROUPS},
            "dependencies": {k: visible[k]["revision"] for k in sorted(selected)},
            "limitations": ["Not a corpus-wide search or model synthesis.",
                "Whole source records preserve qualifiers; source claims are not validated facts.",
                "Event time unknown unless explicitly recorded; ingestion is not authorship.",
                "Snapshot only; reauthorize and check revisions before reuse.",
                "Linked source references are not hydrated or granted access."]})
    selected = set(mandatory)
    result = build(selected)
    if result["budget"]["actual_bytes"] > max_bytes:
        raise PackError("budget_too_small_for_required_constraints")
    for group in ranked[:MAX_CANDIDATE_GROUPS]:
        candidate = build(selected | group)
        if candidate["budget"]["actual_bytes"] <= max_bytes:
            selected |= group
            result = candidate
    return result


def reuse_status(pack, records, binding, namespace):
    """Validate a frozen pack without returning withdrawn data. No persistent cache."""
    require_scope(binding, namespace)
    try:
        valid = (pack.get("namespace") == namespace and pack.get("contract") == CONTRACT and
                 pack.get("pack_hash") == seal(pack)["pack_hash"] and
                 len(canonical(pack).encode()) == pack["budget"]["actual_bytes"] <= pack["budget"]["max_bytes"])
    except (KeyError, TypeError, ValueError):
        valid = False
    if not valid:
        return {"reusable": False, "reason": "invalid_pack"}
    if pack["access_revision"] != binding["revision"]:
        return {"reusable": False, "reason": "access_changed"}
    current = {r["id"]: r["revision"] for r in records if r["namespace"] == namespace}
    if any(current.get(k) != v for k, v in pack["dependencies"].items()):
        return {"reusable": False, "reason": "dependency_changed_or_withdrawn"}
    # A cached answer must not hide a newly authored challenge or higher-ranked record.
    fresh = compile_pack(records, binding, namespace, purpose=pack["purpose"], query=pack["query"],
                         max_bytes=pack["budget"]["max_bytes"], observation=pack["source"])
    return {"reusable": fresh["pack_hash"] == pack["pack_hash"],
            "reason": "unchanged" if fresh["pack_hash"] == pack["pack_hash"] else "selection_changed"}


def manifest():
    return {"contract": CONTRACT, "owner": OWNER, "maturity": "local-prototype",
        "recipes": RECIPES, "recipe_version": RECIPE_VERSION, "source_adapter": "living-rings-agent-notes",
        "permissions": "private_operator_binding_exact_namespace; HTTP additionally requires bearer",
        "read_only": True, "inference": False, "persistent_cache": False,
        "limits": {"rows": MAX_ROWS, "source_bytes": MAX_SOURCE_BYTES, "candidate_groups": MAX_CANDIDATE_GROUPS, "max_pack_bytes": 200000},
        "known_gaps": ["No general turn/Canon adapter", "No ecosystem-wide ACL retrofit",
                       "Inspector is an offline snapshot, not a continuously authorized session"]}


def http_request(handler, db):
    """POST-only private route, before the legacy writable connection path."""
    status = 200
    try:
        if handler.client_address[0] not in {"127.0.0.1", "::1"} or handler.headers.get("Origin"):
            raise PackError("access_denied")
        auth = handler.headers.get("Authorization", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        binding = access_binding(os.environ.get("HAPA_CONTEXT_ACCESS_FILE"), token=token)
        if handler.headers.get("Transfer-Encoding"):
            raise PackError("invalid_request")
        length = int(handler.headers.get("Content-Length", "0"))
        if not 1 <= length <= 8192:
            raise PackError("request_size_out_of_range")
        data = json.loads(handler.rfile.read(length))
        if not isinstance(data, dict) or set(data) - {"namespace", "purpose", "query", "max_bytes", "pointer"}:
            raise PackError("invalid_request")
        namespace = data.get("namespace")
        records, observation = load_notes(db, binding, namespace)
        result = resolve(records, binding, namespace, data["pointer"]) if "pointer" in data else compile_pack(
            records, binding, namespace, purpose=data.get("purpose"), query=data.get("query", ""),
            max_bytes=data.get("max_bytes", 24000), observation=observation)
    except (PackError, ValueError, TypeError) as error:
        reason = str(error) if isinstance(error, PackError) else "invalid_request"
        status = 403 if reason.startswith("access_") else 400
        result = {"contract": CONTRACT, "status": "refused", "error": reason}
    body = canonical(result).encode()
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Cache-Control", "no-store")
    handler.send_header("Vary", "Authorization")
    handler.send_header("X-Content-Type-Options", "nosniff")
    handler.end_headers()
    handler.wfile.write(body)


def main(argv=None, db_default=None):
    parser = argparse.ArgumentParser(description="Read-only purpose-shaped context packs")
    parser.add_argument("--manifest", action="store_true")
    parser.add_argument("--db", default=str(db_default) if db_default else None)
    parser.add_argument("--access-file", default=os.environ.get("HAPA_CONTEXT_ACCESS_FILE"))
    parser.add_argument("--namespace", default="agent:linden")
    parser.add_argument("--purpose", choices=RECIPES, default="handoff")
    parser.add_argument("--query", default="")
    parser.add_argument("--max-bytes", type=int, default=24000)
    parser.add_argument("--resolve", help="JSON revision-pinned pointer; no arbitrary paths")
    parser.add_argument("--output", help="Explicit new private snapshot file; refuses overwrite")
    args = parser.parse_args(argv)
    try:
        if args.manifest:
            result = manifest()
        else:
            binding = access_binding(args.access_file)
            records, observation = load_notes(args.db, binding, args.namespace)
            result = resolve(records, binding, args.namespace, json.loads(args.resolve)) if args.resolve else compile_pack(
                records, binding, args.namespace, purpose=args.purpose, query=args.query,
                max_bytes=args.max_bytes, observation=observation)
        if args.output:
            destination = Path(args.output)
            meta = destination.parent.stat()
            if meta.st_uid != os.getuid() or meta.st_mode & 0o077:
                raise PackError("output_directory_not_private")
            fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as stream:
                stream.write(canonical(result))
            print(canonical({"status": "saved_private_snapshot", "pack_hash": result.get("pack_hash"),
                             "bytes": len(canonical(result).encode()), "entries": len(result.get("entries", [])),
                             "omissions": result.get("omissions")}))
        else:
            print(canonical(result))
        return 0
    except (PackError, TypeError, OSError, json.JSONDecodeError) as error:
        print(canonical({"contract": CONTRACT, "status": "refused", "error": str(error) if isinstance(error, PackError) else "invalid_request"}))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
