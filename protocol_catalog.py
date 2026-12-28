"""Owner-side scoped protocol index. No legacy connect/build, network or workers.

History is append-only under this client; article/FTS rows are current projections.
OS access to the local DB is the authority boundary, not a supplied owner label.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from datetime import datetime, timezone

CONTRACT = "hapa.protocol-index/v1"


def sha(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def regular(path, limit):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise ValueError("source must be a bounded regular file")
    return path.read_text(encoding="utf-8")


def load_documents(root, manifest):
    root = Path(root).resolve(strict=True)
    data = json.loads(regular(Path(manifest), 65536))
    if data.get("contract") != CONTRACT or not re.fullmatch(r"[a-z0-9:-]{1,100}", data.get("owner", "")):
        raise ValueError("invalid protocol manifest")
    docs = data.get("documents")
    if not isinstance(docs, list) or not 1 <= len(docs) <= 32:
        raise ValueError("expected 1..32 explicit documents")
    result, seen = [], set()
    for d in docs:
        slug, title = d.get("slug", ""), d.get("title", "")
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,127}", slug) or slug in seen:
            raise ValueError("invalid or duplicate slug")
        if not isinstance(title, str) or not 1 <= len(title) <= 240:
            raise ValueError("invalid title")
        rel = Path(d["path"])
        if rel.is_absolute() or ".." in rel.parts or rel.suffix != ".md":
            raise ValueError("only explicit in-root Markdown paths are permitted")
        p = root / rel
        if any(part.is_symlink() for part in [p, *p.parents] if part != root.parent):
            raise ValueError("symlink source refused")
        if not p.resolve(strict=True).is_relative_to(root):
            raise ValueError("source escapes root")
        body = regular(p, 262144)
        if not body.strip():
            raise ValueError("empty document")
        metadata = {"manager": CONTRACT, "owner": data["owner"], "source_root": str(root),
                    "source_path": rel.as_posix(), "body_sha256": sha(body)}
        article_type=d.get('article_type','protocol')
        if article_type not in {'protocol','research'}:
            raise ValueError('unsupported scoped article type')
        if article_type=='research':
            provenance=d.get('provenance')
            if not isinstance(provenance,dict):raise ValueError('research provenance required')
            for field,limit in [('record_owner',100),('record_id',200),('run_id',200),('author',200)]:
                if not isinstance(provenance.get(field),str) or not 1<=len(provenance[field].strip())<=limit:
                    raise ValueError('invalid research '+field)
            if provenance['record_owner']!=data['owner'] or type(provenance.get('revision')) is not int or provenance['revision']<1:
                raise ValueError('research owner/revision mismatch')
            if not re.fullmatch(r'[a-f0-9]{64}',provenance.get('record_digest','')):
                raise ValueError('exact research record digest required')
            refs=provenance.get('source_refs')
            if not isinstance(refs,list) or not 1<=len(refs)<=64 or any(not isinstance(ref,str) or not 1<=len(ref)<=240 for ref in refs):
                raise ValueError('bounded research source references required')
            if provenance.get('visibility')!='local-private' or provenance.get('truth_status')!='authored_research_not_canon':
                raise ValueError('research privacy and non-canon state required')
            allowed={'record_owner','record_id','run_id','author','revision','record_digest','source_refs','visibility','truth_status'}
            if set(provenance)!=allowed:raise ValueError('unknown research provenance fields')
            metadata.update(article_type='research',provenance=provenance)
        digest = sha(json.dumps([slug, title, body, metadata], sort_keys=True, ensure_ascii=False))
        result.append({"slug": slug, "title": title, "body": body, "metadata": metadata,
                       "digest": digest, "article_id": "article:" + hashlib.sha1(slug.encode()).hexdigest()[:16]})
        seen.add(slug)
    if sum(len(d["body"].encode()) for d in result) > 2 * 1024 * 1024:
        raise ValueError("combined input exceeds 2 MiB")
    return result


def sync(con, documents, apply=False, relocate_from=None):
    """One transaction; refuse unowned slugs and outside edits. No global FTS rebuild."""
    if relocate_from is not None and (len(documents) != 1 or not re.fullmatch(r"[0-9a-f]{64}", relocate_from)):
        raise ValueError("relocation requires one article and an exact current revision")
    con.row_factory = sqlite3.Row
    con.execute("BEGIN IMMEDIATE" if apply else "BEGIN")
    try:
        plans = []
        for doc in documents:
            old = con.execute("SELECT * FROM wiki_articles WHERE slug=?", (doc["slug"],)).fetchone()
            if old:
                meta = json.loads(old["related_json"] or "{}")
                if old['article_type']!=meta.get('article_type','protocol'):
                    raise ValueError('projection type changed outside protocol manager: '+doc['slug'])
                if (meta.get("manager"), meta.get("owner")) != (CONTRACT, doc["metadata"]["owner"]):
                    raise ValueError("unmanaged slug or source ownership conflict: " + doc["slug"])
                old_path = (meta.get("source_root"), meta.get("source_path"))
                new_path = (doc["metadata"]["source_root"], doc["metadata"]["source_path"])
                if old_path != new_path and relocate_from is None:
                    raise ValueError("unmanaged slug or source ownership conflict: " + doc["slug"])
                if relocate_from is not None:
                    rebound = {**meta, "source_root": new_path[0], "source_path": new_path[1]}
                    rebound.pop("digest", None)
                    if (old_path == new_path or meta.get("digest") != relocate_from
                            or old["title"] != doc["title"] or old["body_md"] != doc["body"]
                            or rebound != doc["metadata"]):
                        raise ValueError("relocation requires the current revision and unchanged article content")
                actual = sha(json.dumps([old["slug"],old["title"],old["body_md"],{k:v for k,v in meta.items() if k != "digest"}],sort_keys=True,ensure_ascii=False))
                if actual != meta.get("digest"):
                    raise ValueError("projection changed outside protocol manager: " + doc["slug"])
            if relocate_from is not None and not old:
                raise ValueError("relocation requires an existing managed article")
            if old and old["article_id"] != doc["article_id"]:
                raise ValueError("article identity conflict: " + doc["slug"])
            indexed = con.execute("SELECT title,body_md FROM article_fts WHERE article_id=?",
                                  (doc["article_id"],)).fetchall()
            index_matches = len(indexed)==1 and indexed[0]["title"]==doc["title"] and indexed[0]["body_md"]==doc["body"]
            changed = not old or json.loads(old["related_json"]).get("digest") != doc["digest"] or not index_matches
            plans.append((doc, changed))
        if apply:
            con.execute("""CREATE TABLE IF NOT EXISTS protocol_document_revisions (
                revision_id TEXT PRIMARY KEY, slug TEXT NOT NULL, owner TEXT NOT NULL,
                title TEXT NOT NULL, body_md TEXT NOT NULL, metadata_json TEXT NOT NULL,
                observed_at TEXT NOT NULL)""")
            # Protect history from accidental writes through ordinary clients; not cryptographic custody.
            con.execute("""CREATE TRIGGER IF NOT EXISTS protocol_history_no_update BEFORE UPDATE ON
                protocol_document_revisions BEGIN SELECT RAISE(ABORT, 'append-only protocol history'); END""")
            con.execute("""CREATE TRIGGER IF NOT EXISTS protocol_history_no_delete BEFORE DELETE ON
                protocol_document_revisions BEGIN SELECT RAISE(ABORT, 'append-only protocol history'); END""")
            for d, changed in plans:
                if not changed:
                    continue
                now = datetime.now(timezone.utc).isoformat()
                meta = {**d["metadata"], "digest": d["digest"]}
                article_type=d['metadata'].get('article_type','protocol')
                summary = ("Source-owned research; preserve cited evidence, inference, limitations and contrary findings. Not canon or independent verification."
                           if article_type=='research' else "Source-owned protocol; consult source revision, current task authority and explicit limitations.")
                con.execute("INSERT OR IGNORE INTO protocol_document_revisions VALUES (?,?,?,?,?,?,?)",
                            (d["digest"],d["slug"],meta["owner"],d["title"],d["body"],json.dumps(meta),now))
                con.execute("""INSERT INTO wiki_articles VALUES (?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(slug) DO UPDATE SET title=excluded.title, article_type=excluded.article_type,
                    summary=excluded.summary, body_md=excluded.body_md, related_json=excluded.related_json,
                    updated_at=excluded.updated_at""",
                    (d["article_id"],d["slug"],d["title"],article_type,summary,d["body"],json.dumps(meta),now,now))
                con.execute("DELETE FROM article_fts WHERE article_id=?",(d["article_id"],))
                con.execute("INSERT INTO article_fts(article_id,title,summary,body_md) VALUES (?,?,?,?)",
                            (d["article_id"],d["title"],summary,d["body"]))
                stored = con.execute("SELECT body_md FROM wiki_articles WHERE slug=?",(d["slug"],)).fetchone()[0]
                if stored != d["body"]:
                    raise ValueError("owner readback mismatch")
        con.commit()
        return {"ok": True,"contract":CONTRACT,"applied":apply,"changed":sum(c for _,c in plans),
                "documents":[{"slug":d["slug"],"article_id":d['article_id'],"article_type":d['metadata'].get('article_type','protocol'),"revision":d["digest"],"body_sha256":d["metadata"]["body_sha256"],
                              "bytes":len(d["body"].encode()),"changed":c} for d,c in plans]}
    except BaseException:
        con.rollback()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--db", type=Path, default=Path(os.environ.get("HAPA_SECOND_BRAIN_DB") or
                        (str(Path(os.environ["HAPA_SECOND_BRAIN_DATA_ROOT"])/"live/hapa_second_brain.db")
                         if os.environ.get("HAPA_SECOND_BRAIN_DATA_ROOT") else Path(__file__).parent/"hapa_second_brain.db")))
    parser.add_argument("--apply",action="store_true",help="default is read-only dry run")
    parser.add_argument("--check",action="store_true",help="read-only; nonzero if any indexed document is stale/missing")
    parser.add_argument("--relocate-from", metavar="REVISION",
                        help="move one managed article to an identical source at a new path")
    args=parser.parse_args()
    if args.apply and args.check:
        parser.error("--apply and --check are exclusive")
    if args.relocate_from and args.check:
        parser.error("--relocate-from is for planning or applying a move")
    docs=load_documents(args.source_root,args.manifest)
    if args.db.is_symlink() or not args.db.is_file():
        raise ValueError("existing owner database required; no autobuild")
    uri=args.db.resolve().as_uri()+('?mode=rw' if args.apply else '?mode=ro')
    with sqlite3.connect(uri,uri=True,timeout=3) as con:
        deadline=time.monotonic()+15
        con.set_progress_handler(lambda: int(time.monotonic()>deadline),10000)
        if not args.apply:
            con.execute("PRAGMA query_only=ON")
        report=sync(con,docs,args.apply,args.relocate_from)
    report["fresh"]=bool(args.apply or report["changed"]==0)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if args.check and not report["fresh"]:
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError,OSError,sqlite3.Error) as exc:
        print(json.dumps({"ok":False,"error":str(exc)}),file=sys.stderr)
        sys.exit(1)
