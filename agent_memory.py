"""Finite Second Brain owner CLI for explicitly granted logical agent memories.

Adapted from Living Rings v1 and the owner's context-pack adapter. No service,
model, child process, schema build, refresh, sync, or replacement database.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys
import time

import context_packs as packs

CONTRACT = "hapa.agent-memory/v1"
PROTOCOL = "hapa.living-rings.v1"
KINDS = {"anchor", "instance", "observation", "lesson", "decision", "question",
         "challenge", "correction", "checkpoint", "relationship", "proposal"}
NAMESPACE = re.compile(r"agent:[a-z0-9_-]{1,80}\Z")
INSTANCE = re.compile(r"instance:[a-z0-9_-]{1,80}:[A-Za-z0-9_.:-]{1,120}\Z")
MAX_ROWS = 5000
MAX_SOURCE_BYTES = 8000000
SOURCE_BYTES_SQL = "+".join("coalesce(length(cast(" + f + " AS blob)),0)" for f in ("note_id", "body_md", "provenance_json", "created_at", "agent_name", "note_type"))


class MemoryError(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise MemoryError("invalid_arguments: " + message)


def sha(value):
    return hashlib.sha256(packs.canonical(value).encode()).hexdigest()


def bounded_json(path, ceiling=524288, private=False):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        meta = os.fstat(stream.fileno())
        if not stat.S_ISREG(meta.st_mode) or meta.st_size > ceiling:
            raise MemoryError("bounded_regular_file_required")
        if private and (meta.st_uid != os.getuid() or meta.st_mode & 0o077):
            raise MemoryError("private_same_owner_binding_required")
        raw = stream.read(ceiling + 1)
    if len(raw) > ceiling:
        raise MemoryError("input_ceiling")
    return json.loads(raw)


def access(path):
    # One nonblocking, bounded byte snapshot: never combine policy revisions.
    data = bounded_json(path, 16384, private=True)
    if (not isinstance(data, dict) or data.get("contract") != "hapa.context-access/v1" or
            not isinstance(data.get("epoch"), str) or not 1 <= len(data["epoch"]) <= 240 or
            not isinstance(data.get("namespaces"), list) or not 1 <= len(data["namespaces"]) <= 32 or
            any(not isinstance(n, str) or not NAMESPACE.fullmatch(n) for n in data["namespaces"]) or
            data["namespaces"] != sorted(set(data["namespaces"]))):
        raise MemoryError("invalid_read_binding")
    excluded = data.get("excluded_note_ids", [])
    if (not isinstance(excluded, list) or len(excluded) > 512 or
            any(not isinstance(n, str) or not re.fullmatch(r"note:[a-zA-Z0-9_-]{1,128}", n) for n in excluded)):
        raise MemoryError("invalid_exclusions")
    policy = {"epoch": data["epoch"], "namespaces": data["namespaces"], "excluded_note_ids": sorted(set(excluded))}
    binding = {**policy, "revision": packs.digest(policy)}
    grant = data.get("memory_write", {})
    if not isinstance(grant, dict) or set(grant) - {"namespaces", "provision_author_instances"}:
        raise MemoryError("invalid_write_grant")
    targets = grant.get("namespaces", [])
    authors = grant.get("provision_author_instances", [])
    if (not isinstance(targets, list) or len(targets) > 32 or
            any(n not in binding["namespaces"] for n in targets) or len(set(targets)) != len(targets) or
            not isinstance(authors, list) or len(authors) > 16 or
            any(not isinstance(a, str) or not INSTANCE.fullmatch(a) for a in authors)):
        raise MemoryError("invalid_write_grant")
    return {**binding, "write_namespaces": targets, "provision_authors": authors}


def require(binding, namespace, write=False):
    if not isinstance(namespace, str) or not NAMESPACE.fullmatch(namespace):
        raise MemoryError("invalid_namespace")
    packs.require_scope(binding, namespace)
    if write and namespace not in binding["write_namespaces"]:
        raise MemoryError("write_access_denied")
    if write and binding.get("excluded_note_ids"):
        raise MemoryError("write_requires_unfiltered_namespace_reconciliation")


@contextmanager
def database(path, apply=False):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise MemoryError("existing_owner_database_required")
    con = sqlite3.connect(p.resolve().as_uri() + ("?mode=rw" if apply else "?mode=ro"), uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    deadline = time.monotonic() + 10
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    if not apply:
        con.execute("PRAGMA query_only=ON")
    try:
        expected = {"note_id", "target_type", "target_id", "agent_name", "note_type", "body_md", "confidence", "provenance_json", "created_at"}
        if {r[1] for r in con.execute("PRAGMA table_info(agent_notes)")} != expected:
            raise MemoryError("owner_agent_notes_schema_required")
        con.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def render(record):
    return (f"# {record['title']}\n\n{record['body']}\n\n"
            f"Record: {record['kind']} / {record['epistemic']}\n"
            f"Instance: {record['instance_id']}\n"
            "Sources: " + "; ".join(s["ref"] for s in record["sources"]))


def read_records(con, namespace, excluded=()):
    predicate = "target_type='agent_identity' AND target_id=?"
    params = [namespace]
    if excluded:
        predicate += " AND note_id NOT IN (" + ",".join("?" for _ in excluded) + ")"
        params.extend(excluded)
    count, size = con.execute("SELECT count(*),coalesce(sum(" + SOURCE_BYTES_SQL + "),0) FROM agent_notes WHERE " + predicate, params).fetchone()
    if count > MAX_ROWS or size > MAX_SOURCE_BYTES:
        raise MemoryError("namespace_read_ceiling")
    result = []
    for row in con.execute("SELECT * FROM agent_notes WHERE " + predicate + " ORDER BY created_at,note_id", params):
        p = json.loads(row["provenance_json"] or "{}")
        record = p.get("record")
        if (p.get("protocol") != PROTOCOL or not isinstance(record, dict) or
                p.get("record_sha256") != sha(record) or row["body_md"] != render(record)):
            raise MemoryError("foreign_or_changed_namespace_record")
        if p.get("manager") == CONTRACT:
            expected_id = "note:" + hashlib.sha256((namespace + "\0" + sha(record)).encode()).hexdigest()[:32]
            if (p.get("identity") != namespace or row["note_id"] != expected_id or
                    row["agent_name"] != record["instance_id"] or row["note_type"] != record["kind"]):
                raise MemoryError("managed_record_identity_mismatch")
        result.append({"note_id": row["note_id"], "record": record, "sha256": p["record_sha256"],
                       "created_at": row["created_at"], "manager": p.get("manager")})
    return result


def strings(values, name, maximum=64):
    if (not isinstance(values, list) or len(values) > maximum or
            any(not isinstance(v, str) or not v.strip() or len(v) > 1000 for v in values)):
        raise MemoryError("invalid_" + name)
    return values


def validate(record, namespace, existing, *, seed_author=None):
    required = {"title", "body", "kind", "epistemic", "instance_id", "sources", "context_scope"}
    optional = {"tags", "challenges", "supersedes", "event_key"}
    if not isinstance(record, dict) or set(record) - required - optional or required - set(record):
        raise MemoryError("invalid_record_fields")
    r = dict(record)
    for field, limit in (("title", 200), ("body", 17500), ("instance_id", 210)):
        if not isinstance(r[field], str) or not r[field].strip() or len(r[field]) > limit:
            raise MemoryError("invalid_" + field)
    if r["kind"] not in KINDS or r["epistemic"] not in packs.EPISTEMIC:
        raise MemoryError("invalid_record_labels")
    if not INSTANCE.fullmatch(r["instance_id"]):
        raise MemoryError("invalid_instance")
    if seed_author:
        if r["instance_id"] != seed_author:
            raise MemoryError("provisioner_attribution_mismatch")
    elif not r["instance_id"].startswith("instance:" + namespace[6:] + ":"):
        raise MemoryError("author_instance_namespace_mismatch")
    sources = r["sources"]
    if not isinstance(sources, list) or not 1 <= len(sources) <= 32:
        raise MemoryError("explicit_sources_required")
    for source in sources:
        if (not isinstance(source, dict) or set(source) - {"ref", "sha256", "scope"} or
                not isinstance(source.get("ref"), str) or not 1 <= len(source["ref"]) <= 2000 or
                ("sha256" in source and (not isinstance(source["sha256"], str) or not re.fullmatch(r"[0-9a-f]{64}", source["sha256"]))) or
                ("scope" in source and (not isinstance(source["scope"], str) or len(source["scope"]) > 2000))):
            raise MemoryError("invalid_source")
    known = {n["note_id"] for n in existing}
    for key in ("tags", "challenges", "supersedes"):
        strings(r.get(key, []), key, 32)
        if key != "tags" and not set(r.get(key, [])) <= known:
            raise MemoryError("linked_notes_must_be_in_exact_namespace")
    if r["kind"] in {"challenge", "correction"} and not (r.get("challenges") or r.get("supersedes")):
        raise MemoryError("correction_requires_original_note")
    if "event_key" in r and (not isinstance(r["event_key"], str) or not 1 <= len(r["event_key"]) <= 240):
        raise MemoryError("invalid_event_key")
    scope = r["context_scope"]
    if scope == {"kind": "craft"}:
        label = "Author-only craft memory."
    elif (isinstance(scope, dict) and set(scope) == {"kind", "project_id", "snapshot_id", "scene_id", "perspective"}
          and scope["kind"] == "story" and all(isinstance(scope[k], str) and 1 <= len(scope[k]) <= 160 for k in scope if k != "kind")):
        label = "Author-only story memory: " + "; ".join(k + "=" + scope[k] for k in ("project_id", "snapshot_id", "scene_id", "perspective")) + "."
    else:
        raise MemoryError("explicit_craft_or_story_scope_required")
    r["body"] = label + "\n\n" + r["body"]
    if len(r["body"]) > 18000:
        raise MemoryError("body_ceiling")
    return r


def persist(con, namespace, record, apply=False):
    digest = sha(record)
    note_id = "note:" + hashlib.sha256((namespace + "\0" + digest).encode()).hexdigest()[:32]
    provenance = {"protocol": PROTOCOL, "manager": CONTRACT, "identity": namespace,
                  "visibility": "private", "record": record, "record_sha256": digest,
                  "authorship": "Instance-attributed authored record; source labels retained; no continuity claim."}
    expected = {"target_type": "agent_identity", "target_id": namespace,
                "agent_name": record["instance_id"], "note_type": record["kind"],
                "body_md": render(record), "provenance_json": packs.canonical(provenance)}
    old = con.execute("SELECT * FROM agent_notes WHERE note_id=?", (note_id,)).fetchone()
    if old:
        if any(old[k] != v for k, v in expected.items()):
            raise MemoryError("idempotency_content_conflict")
        return {"note_id": note_id, "sha256": digest, "state": "already_saved"}
    count, size = con.execute("SELECT count(*),coalesce(sum(" + SOURCE_BYTES_SQL + "),0) FROM agent_notes WHERE target_type='agent_identity' AND target_id=?", (namespace,)).fetchone()
    created_at = datetime.now(timezone.utc).isoformat()
    added_bytes = sum(len(v.encode()) for v in (note_id, expected["body_md"], expected["provenance_json"], created_at, record["instance_id"], record["kind"]))
    if count + 1 > MAX_ROWS or size + added_bytes > MAX_SOURCE_BYTES:
        raise MemoryError("append_would_exceed_namespace_capacity")
    if apply:
        con.execute("INSERT INTO agent_notes VALUES (?,?,?,?,?,?,?,?,?)", (note_id, expected["target_type"], namespace,
            record["instance_id"], record["kind"], expected["body_md"], 1.0 if record["epistemic"] == "observed" else 0.75,
            expected["provenance_json"], created_at))
        saved = con.execute("SELECT * FROM agent_notes WHERE note_id=?", (note_id,)).fetchone()
        if any(saved[k] != v for k, v in expected.items()):
            raise MemoryError("exact_readback_mismatch")
    return {"note_id": note_id, "sha256": digest, "state": "saved" if apply else "would_append"}


def append(db, binding, namespace, raw, apply=False):
    require(binding, namespace, write=True)
    with database(db, apply) as con:
        existing = read_records(con, namespace)
        if not any(n["manager"] == CONTRACT and n["record"]["kind"] == "anchor" for n in existing):
            raise MemoryError("provisioned_namespace_required")
        record = validate(raw, namespace, existing)
        for n in existing:
            if record.get("event_key") and n["record"].get("event_key") == record["event_key"] and n["sha256"] != sha(record):
                raise MemoryError("event_key_content_conflict")
        result = persist(con, namespace, record, apply)
    return {"ok": True, "contract": CONTRACT, "namespace": namespace, "applied": apply, **result}


def provision(db, binding, manifest, apply=False):
    if not isinstance(manifest, dict) or set(manifest) != {"contract", "author_instance_id", "profiles"} or manifest["contract"] != "hapa.agent-memory-provision/v1":
        raise MemoryError("invalid_provision_manifest")
    author = manifest["author_instance_id"]
    if author not in binding["provision_authors"]:
        raise MemoryError("provision_author_not_granted")
    profiles = manifest["profiles"]
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 32:
        raise MemoryError("bounded_profiles_required")
    seen, plans = set(), []
    with database(db, apply) as con:
        for p in profiles:
            if not isinstance(p, dict) or set(p) != {"namespace", "label", "mandate", "boundaries", "sources", "card_ids"}:
                raise MemoryError("invalid_profile_fields")
            ns = p["namespace"]
            require(binding, ns, write=True)
            if ns in seen:
                raise MemoryError("duplicate_namespace")
            seen.add(ns)
            if (not isinstance(p["label"], str) or not 1 <= len(p["label"]) <= 100 or
                    not isinstance(p["mandate"], str) or not 1 <= len(p["mandate"]) <= 6000):
                raise MemoryError("invalid_profile")
            strings(p["boundaries"], "boundaries", 32)
            strings(p["card_ids"], "card_ids", 200)
            existing = read_records(con, ns)
            if any(n["manager"] != CONTRACT for n in existing):
                raise MemoryError("namespace_already_owned_by_other_writer")
            profile_hash = sha(p)
            anchor_body = (p["mandate"] + "\n\nBoundaries:\n" + "\n".join("- " + b for b in p["boundaries"]) +
                "\n\nSource Card IDs: " + ", ".join(p["card_ids"]) +
                "\n\nThis is a logical specialist memory in the shared Second Brain. It is not a running model, Avatar registration, continuous mind, or permission to publish or promote canon. Story history is for author sessions only; never inject it into Grey/audience packets.")
            raw = {"title": p["label"] + " — craft mandate", "body": anchor_body, "kind": "anchor", "epistemic": "proposed",
                   "instance_id": author, "sources": p["sources"], "context_scope": {"kind": "craft"}, "event_key": "profile:" + ns}
            record = validate(raw, ns, existing, seed_author=author)
            for n in existing:
                if n["record"].get("event_key") == raw["event_key"] and n["sha256"] != sha(record):
                    raise MemoryError("profile_already_seeded_append_correction_instead")
            anchor = persist(con, ns, record, apply)
            raw_instance = {"title": p["label"] + " — provisioning record", "body": "Provisioned by " + author + ". Profile digest: " + profile_hash + ". This attributes initial seeding to the installer; it does not assert a specialist invocation, adoption, startup bootstrap, or continuity. Each actual future invocation must record its own instance and source scope.",
                "kind": "instance", "epistemic": "observed", "instance_id": author, "sources": p["sources"], "context_scope": {"kind": "craft"}, "event_key": "provision:" + ns}
            instance = persist(con, ns, validate(raw_instance, ns, existing, seed_author=author), apply)
            plans.append({"namespace": ns, "label": p["label"], "profile_sha256": profile_hash, "notes": [anchor, instance]})
    return {"ok": True, "contract": CONTRACT, "applied": apply, "state": "provisioned" if apply else "validated_dry_run", "profiles": plans}


def status(db, binding, namespace):
    require(binding, namespace)
    with database(db) as con:
        notes = read_records(con, namespace, binding.get("excluded_note_ids", []))
    return {"ok": True, "contract": CONTRACT, "namespace": namespace, "owner": "hapa-second-brain",
            "state": "provisioned" if any(n["manager"] == CONTRACT and n["record"]["kind"] == "anchor" for n in notes) else "unprovisioned",
            "note_count": len(notes), "notes": [{"note_id": n["note_id"], "kind": n["record"]["kind"], "sha256": n["sha256"], "instance_id": n["record"]["instance_id"]} for n in notes],
            "isolation": "exact logical namespace; OS binding, not protection from other same-user processes"}


def main(argv=None):
    parser = Parser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("capabilities")
    for cmd in ("provision", "append", "status", "context"):
        p = sub.add_parser(cmd)
        p.add_argument("--db", type=Path, default=Path(os.environ.get("HAPA_SECOND_BRAIN_DB") or (str(Path(os.environ["HAPA_SECOND_BRAIN_DATA_ROOT"])/"live/hapa_second_brain.db") if os.environ.get("HAPA_SECOND_BRAIN_DATA_ROOT") else Path(__file__).parent/"hapa_second_brain.db")))
        p.add_argument("--access-file", required=True, type=Path)
        if cmd != "provision":
            p.add_argument("--namespace", required=True)
        if cmd in {"provision", "append"}:
            p.add_argument("--manifest" if cmd == "provision" else "--record", required=True, type=Path)
            write = p.add_mutually_exclusive_group()
            write.add_argument("--apply", action="store_true")
            write.add_argument("--dry-run", action="store_true")
        if cmd == "context":
            p.add_argument("--scope", required=True, choices=["author"])
            p.add_argument("--purpose", choices=sorted(packs.RECIPES), default="review")
            p.add_argument("--query", default="")
            p.add_argument("--max-bytes", type=int, default=24000)
    args = parser.parse_args(argv)
    if args.command == "capabilities":
        return {"ok": True, "contract": CONTRACT, "owner": "hapa-second-brain", "commands": ["provision", "append", "status", "context"], "storage": "existing agent_notes; exact logical namespaces", "writes": "explicit OS grant and apply; append-only; no schema migration", "retrieval": "author-only; never automatically hydrate restricted story packets", "processes": 0, "network": False, "model_calls": False}
    binding = access(args.access_file)
    if args.command == "provision":
        return provision(args.db, binding, bounded_json(args.manifest), args.apply)
    if args.command == "append":
        return append(args.db, binding, args.namespace, bounded_json(args.record, 65536), args.apply)
    if args.command == "status":
        return status(args.db, binding, args.namespace)
    records, observation = packs.load_notes(args.db, binding, args.namespace)
    if observation["invalid_visible_records"]:
        raise MemoryError("invalid_namespace_records_refuse_context")
    return packs.compile_pack(records, binding, args.namespace, purpose=args.purpose, query=args.query, max_bytes=args.max_bytes, observation=observation)


if __name__ == "__main__":
    try:
        print(json.dumps(main(), ensure_ascii=False, indent=2))
    except (MemoryError, packs.PackError, OSError, sqlite3.Error, ValueError, TypeError, KeyError) as error:
        print(json.dumps({"ok": False, "contract": CONTRACT, "error": str(error)}))
        sys.exit(1)
