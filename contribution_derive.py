"""Private refresh of owner projections, with rollback, coverage and storage guards.

Uses the Second Brain installed beside the selected database. This process
does not start services or publish contracts, articles or source material.
A transaction includes every destructive rebuild and its dependent indexes.
"""
import argparse
import collections
import contextlib
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from unittest.mock import patch

import second_brain as brain
from contribution_refresh import initial_rows, verified_connection, file_sha, read
from contribution_sources import atomic, digest

class AtomicOwner(sqlite3.Connection):
    """Don't expose an intermediate DELETE to readers if a miner fails."""
    holding=False
    def commit(self):
        if not self.holding:
            super().commit()

    def executescript(self, text):
        if not self.holding:
            return super().executescript(text)
        cur=self.cursor()
        sql=''
        for chunk in text.split(';')[:-1]:
            sql+=chunk+';'
            if sqlite3.complete_statement(sql):
                if sql.strip('; \r\n\t'):
                    cur.execute(sql)
                sql=''
        sql+=text.split(';')[-1]
        if sql.strip():
            cur.execute(sql)
        return cur

    @contextlib.contextmanager
    def unit(self):
        if self.in_transaction or self.holding:
            raise RuntimeError('nested_unit')
        self.execute('BEGIN IMMEDIATE')
        self.holding=True
        try:
            yield
            if not self.in_transaction:
                raise RuntimeError('owner_transaction_lost')
            super().commit()
        except BaseException:
            super().rollback()
            raise
        finally:
            self.holding=False


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def count(c,t):
    return c.execute('SELECT count(*) FROM '+t).fetchone()[0]


def counts(c):
    return dict(initial_rows(c),**{t:count(c,t) for t in (
        'ai_turn_fts','topic_profiles','skill_topic_links','topic_groups',
        'skill_evidence','agent_profiles','harness_profiles','capability_bridge_connections',
        'information_timeline_events','timeline_activity_metrics','contribution_occurrences',
        'node_registration_revisions','content_items')})


def source_pin(c):
    h=hashlib.sha256()
    for query in ('select turn_id,user_message_id,assistant_message_id,updated_at from ai_chat_turns order by turn_id',
                  'select declared_node_id,revision,digest from node_registration_revisions order by declared_node_id,revision',
                  'select event_key,disposition,prompt_digest,response_digest from contribution_occurrences order by event_key'):
        for row in c.execute(query):
            h.update(json.dumps(list(row),separators=(',',':')).encode())
    return h.hexdigest()


def catalog(c, apply):
    """Scope the owner's markdown index to current card documents only.

    Registered projections have their own revision owner. No generic wiki scan,
    renaming, deletions, image loads, profile exports or candidate generation.
    """
    root=brain.HAPA_WIKI_ROOT.resolve(strict=True)
    folder=(root/'Cards').resolve(strict=True)
    ensure(folder.parent==root,'unexpected_cards_root')
    existing={r['external_id']:dict(r) for r in c.execute(
        """SELECT external_id,item_id,last_seen_at FROM content_items
           WHERE source_system='hapa_cards' AND external_id LIKE 'Cards/%'""")}
    changes=[]
    seen=set()
    receipt=collections.Counter()
    index=hashlib.sha256()
    for f in sorted(folder.rglob('*.md')):
        ensure(f.resolve(strict=True)==f and f.stat().st_size<2**21,'invalid_card_file')
        rel=f.relative_to(root).as_posix()
        prior=existing.get(rel)
        info=brain.classify_hapa_path(f)
        src=info['source_system']
        item=brain.stable_id(src,rel)
        ensure(src=='hapa_cards' and (not prior or prior['item_id']==item),'unexpected_card_identity')
        before=f.stat()
        seen.add(rel)
        receipt['files']+=1
        stamp=brain.path_mtime_iso(f)
        index.update(json.dumps([rel,before.st_mtime_ns,before.st_size]).encode())
        if prior and prior['last_seen_at']==stamp:
            continue
        text,size,full=brain.read_text_with_cap(f,brain.FULL_TEXT_LIMITS[src])
        front,body=brain.parse_frontmatter(text)
        body=body or text
        ensure(full and body and f.stat().st_mtime_ns==before.st_mtime_ns,'card_changed_or_incomplete')
        tid=brain.stable_id('txt',item,'card_markdown',f)
        old=c.execute("select text from content_texts where text_id=?",(tid,)).fetchone()
        if old and old[0]==body:
            continue
        if prior:
            ensure(old is not None,'unmatched_card_text')
            new_chunks=len(list(brain.chunk_text(body)))
            ensure(new_chunks>=c.execute("select count(*) from content_chunks where text_id=?",(tid,)).fetchone()[0],
                   'old_chunks_need_review')
        changes.append((rel,item,f,stamp,body,front,info,size))
        receipt['modified' if prior else 'new']+=1
    receipt['older_paths_retained']=len(set(existing)-seen)
    ensure(len(changes)<=512 and len(seen)>=len(existing)*0.95,'inventory_change_outside_bound')
    if apply:
        for rel,item,f,stamp,body,front,info,size in changes:
            ensure(brain.path_mtime_iso(f)==stamp,'card_root_changed')
            title=brain.title_from_text(f,body,front)
            desc=brain.compact_excerpt(body,48)
            src=info['source_system']
            meta=dict(path=str(f),relative_path=rel,root=info['root'],subtype=info['subtype'],
                      extension=f.suffix.lower(),byte_size=size,full_text_imported=True,
                      frontmatter=front,slug=f.stem)
            brain.upsert_item(c,dict(item_id=item,source_system=src,external_id=rel,kind=info['kind'],
                 medium=info['medium'],title=title,creator_display=info['source_label'],canonical_url=f.as_uri(),
                 image_url=None,description=desc,first_seen_at=None,last_seen_at=stamp,exposure_count=1,
                 owned=1,source_confidence=0.92,metadata_json=json.dumps(meta,ensure_ascii=False)))
            brain.add_exposure(c,item,info['medium'],'indexed',src,evidence_text=rel,raw=meta)
            brain.add_content_text(c,item,'card_markdown',body,src,language='en',text_path=f,metadata=meta,chunk=True)
            for tag in brain.frontmatter_tags(front):
                brain.link_topic(c,item,tag,src,0.7,'frontmatter/path tag')
            brain.link_topic(c,item,info['root'],src,0.64,'Hapa wiki root','source_type')
            brain.link_topic(c,item,info['subtype'],src,0.58,'Hapa wiki subtype','source_type')
            for topic in brain.controlled_topics_for_text(f'{title} {desc} {rel}'):
                brain.link_topic(c,item,topic,'hapa_heuristic',0.58,'Matched Hapa file keyword')
            for target,label in brain.wiki_links(body):
                slug=target.split('#',1)[0].split('/',1)[-1].strip()
                if slug:
                    brain.add_edge(c,'item',item,'mentions_wiki_ref','wiki_ref',slug,0.45,src,label)
        if changes:
            brain.refresh_item_fts_for_items(c,[x[1] for x in changes])
            c.execute("""UPDATE sources SET row_count=(SELECT count(*) FROM content_items
                        WHERE source_system='hapa_cards'),imported_at=? WHERE source_id='hapa_cards'""",
                      (brain.now_iso(),))
    return dict(receipt,inventory=index.hexdigest())


def guarded_map(c):
    # The native ecosystem miner derives connections. The registration manager
    # also pins exact node projections, including original timestamps. Preserve
    # every registered projection byte for byte inside this same transaction.
    records={}
    for row in c.execute('SELECT record_json FROM node_registration_revisions ORDER BY revision'):
        v=json.loads(row[0])
        records[v['derivedNodeId']]=v
    ids=set(records)
    reconciled=0
    old={r['node_id']:dict(r) for r in c.execute('select * from hapa_nodes')}
    ensure(ids.issubset(old),'registration_missing_before')
    res=brain.refresh_ecosystem_connection_map(c)
    new={r['node_id']:dict(r) for r in c.execute('select * from hapa_nodes')}
    ensure(old.keys()<=new.keys(),'node_disappeared')
    for k in ids:
        prior=old[k]
        if new[k]['item_id']!=prior['item_id'] or new[k]['source_path']!=prior['source_path']:
            # The owner can pin an existing desktop discovery as its native
            # projection while recording the preferred Wiki item separately.
            # Only this exact dual binding qualifies, never a label match.
            reg=records[k]
            verify_projection(reg,prior,new[k])
            meta=c.execute("select metadata_json from content_items where item_id=?",
                           (prior['item_id'],)).fetchone()
            ensure(meta and json.loads(meta[0]).get('source_origin')=='desktop_node_scan',
                   'projection_owner_unknown')
            reconciled+=1
        fields=[key for key in prior if key!='node_id']
        c.execute("UPDATE hapa_nodes SET "+','.join(key+'=?' for key in fields)+" WHERE node_id=?",
                  [prior[f] for f in fields]+[k])
        ensure(prior==dict(c.execute('select * from hapa_nodes where node_id=?',(k,)).fetchone()),
               'registration_projection_changed')
    return dict(res['counts'],preservedRegistrations=len(ids),dualProjections=reconciled)


def verify_projection(reg,prior,candidate):
    projection=reg.get('nativeProjection') or {}
    ensure(projection.get('hapa_nodes')==prior and reg['derivedNodeId']==prior['node_id']
           and prior['node_id']==candidate['node_id'] and reg['itemId']==candidate['item_id']
           and reg['source']['relativePath']==candidate['source_path']
           and prior['source_path'].startswith('Nodes/In-Flight/Desktop/')
           and candidate['source_path'].startswith('Nodes/Existing/'),'registered_identity_changed')


@contextlib.contextmanager
def local_outputs(folder):
    # No code in other checkouts, contract exports, external backends or service
    # activation. Owner wiki tables are rebuilt in the same transaction.
    def refuse(*a,**kw):
        raise RuntimeError('unexpected_secondary_refresh')
    def local_progress(key,payload,ttl_seconds=None,mode=None):
        # The owner's heartbeat persists in SQLite before its optional Redis mirror.
        rid=payload.get('run_id')
        if not rid or key!=brain.lineage_redis_key("progress",rid) or mode is not None:
            refuse()
        return {'ok':False,'stored':False,'error':'local_only_no_external_heartbeat'}
    with contextlib.ExitStack() as stack:
        for key,value in [('WIKI_DIR',folder),('TURN_SKILL_EXAMPLE_FLOW_DOC',folder/'skill-flow.md'),
            ('export_hapa_avatar_agent_contract',lambda con: {'paths':[]}),
            ('refresh_turn_result_lineage_staged',refuse),('overwind_cli_json',refuse),
            ('overwind_http_post_json',refuse),('redis_set_json',local_progress),('redis_cli_json',refuse)]:
            if hasattr(brain,key):
                stack.enter_context(patch.object(brain,key,value))
        yield


def code_directory(c,root,desktop,work):
    """Resolve a Desktop alias only at its exact registered manifest and digest."""
    ensure(root.is_relative_to(desktop) and root!=desktop,'unregistered_code_root')
    target=root.resolve(strict=True)
    if target==root:
        return root
    ensure(root.parent==desktop and root.is_symlink() and target.is_relative_to(work)
           and len(target.relative_to(work).parts)>1,'unregistered_code_alias')
    rec=c.execute("""SELECT record_json FROM node_registration_revisions WHERE declared_node_id=?
                    ORDER BY revision DESC LIMIT 1""",(root.name,)).fetchone()
    ensure(rec is not None,'unregistered_code_alias')
    reg=json.loads(rec[0])
    src=reg['source']
    f=target/'hapa-node.json'
    ensure(reg['nodeId']==root.name==src['manifest']['id'] and src['manifestPath']==str(f) and
           f.resolve(strict=True)==f and f.stat().st_size<=128*1024 and
           file_sha(f)==src['manifestSha256'],'unverified_code_manifest')
    return target


def derive(c, which, log):
    if which=='search':
        log('card_index',catalog,c,True)
        log('turn_index',brain.refresh_ai_turn_fts,c)
        ensure(count(c,'ai_turn_fts')==count(c,'ai_chat_turns'),'missing_turn_index')
    elif which=='skills':
        log('profile',brain.refresh_knowledge_skill_profile,c)
        ensure(count(c,'skill_inventory') and count(c,'hapa_node_skills') and count(c,'agent_profiles'),
               'skill_prerequisites')
        log('examples',brain.refresh_turn_skill_examples,c,4)
        log('topics',brain.refresh_skill_topic_map,c)
        ensure(count(c,'turn_skill_examples') and count(c,'skill_evidence') and count(c,'topic_profiles'),
               'missing_initial_skills')
    elif which=='routing':
        log('ecosystem',guarded_map,c)
        log('node_skills',brain.refresh_hapa_node_skills,c)
        log('agents',brain.refresh_agent_harness_registry,c)
        log('linked_examples',brain.refresh_turn_skill_examples,c,4)
        log('linked_topics',brain.refresh_skill_topic_map,c)
        log('topic_groups',brain.refresh_topic_groups,c)
        ensure(count(c,'turn_skill_fts')==count(c,'turn_skill_clusters'),'skill_search_gap')
        for tbl in ('skill_inventory','skill_evidence','topic_profiles','turn_skill_clusters',
                    'turn_skill_examples','turn_skill_links','hapa_node_skills','hapa_node_skill_links',
                    'agent_profiles','harness_profiles','topic_groups'):
            ensure(count(c,tbl)>0,'empty_'+tbl)
    elif which=='lineage':
        ensure(c.execute("select 1 from turn_result_links where result_type!='hapa_turn_card' limit 1").fetchone() is None,
               'broader_result_proofs_require_scoped_refresh')
        ensure(c.execute("select 1 from turn_learning_links where source_type!='skill' limit 1").fetchone() is None,
               'broader_learning_proofs_require_scoped_refresh')
        log('local_lineage',brain.refresh_turn_result_lineage_lightweight,c,wisdom_limit=160,limit=0)
        ensure(count(c,'turn_learning_links') and count(c,'turn_result_links')>=count(c,'ai_chat_turns'),
               'lineage_coverage')
        log('bridges',brain.refresh_capability_bridge_map,c)
        ensure(count(c,'capability_bridge_connections')>0,'no_bridges')
    elif which=='timeline':
        log('timeline',brain.refresh_timeline_layer,c,refresh_metrics=False)
        for name in ('ai_turn_prompted','ai_turn_responded'):
            n=c.execute("select count(distinct target_id) from information_timeline_events where event_type=?",(name,)).fetchone()[0]
            dated=c.execute('select count(*) from ai_chat_turns where turn_started_at is not null and turn_completed_at is not null').fetchone()[0]
            ensure(n>=dated,'timeline_turn_gap')
    elif which=='measures':
        # The lightweight activity cache intentionally leaves words at zero.
        # Use the owner's word counter and duration model. Only count lines
        # below a verified direct owner project, not arbitrary symlink targets.
        allow=Path.home()/'Desktop'
        original=brain.line_count_for_file
        directory=brain.node_code_line_count
        roots={}
        def scoped_count(path):
            root=Path(path) if path else None
            if root in roots:
                ensure(root.resolve()==roots[root],'moved_code_root')
                return directory(roots[root])
            ensure(not root or not root.is_dir(),'unknown_code_root')
            return directory(path)
        def eligible(p):
            f=Path(p)
            if (f.resolve()!=f or f.stat().st_size>800000 or
                    (not f.is_relative_to(allow) and not any(f.is_relative_to(t) for t in aliases))):
                return 0
            return original(f)
        for row in c.execute("""SELECT n.*,i.metadata_json AS item_metadata_json FROM hapa_nodes n
                                LEFT JOIN content_items i ON n.item_id=i.item_id"""):
            path=brain.resolved_node_code_path(dict(row))
            if path and Path(path).is_dir():
                root=Path(path)
                roots[root]=code_directory(c,root,allow,Path.home()/'Documents'/'Codex')
        aliases={v for k,v in roots.items() if k!=v}
        with patch.object(brain,'line_count_for_file',eligible),patch.object(brain,'node_code_line_count',scoped_count):
            log('activity',brain.refresh_timeline_activity_metrics,c,ensure_events=False)
        for key in ('content_words','input_words','output_words'):
            ensure(c.execute('select sum('+key+') from timeline_activity_metrics').fetchone()[0]>0,
                   'empty_metric_'+key)


def stage(c,which,pin,request,folder,until):
    evidence={}
    started=time.monotonic()
    def log(label,fn,*a,**kw):
        t=time.monotonic()
        print('starting',label,flush=True)
        res=fn(*a,**kw)
        data=res.get('counts',res) if isinstance(res,dict) else {}
        info={k:v for k,v in data.items() if isinstance(v,(int,float))}
        if 'inventory' in data:
            info['inventory']=data['inventory']
        evidence[label]=dict(seconds=round(time.monotonic()-t,2),counts=info)
        print('processed',label,evidence[label]['seconds'],flush=True)
    with c.unit():
        ensure(source_pin(c)==pin,'original_sources_changed')
        before=counts(c)
        log('owner_schema',brain.ensure_schema,c)
        derive(c,which,log)
        after=counts(c)
        ensure(source_pin(c)==pin,'owner_sources_mutated')
        for table in ('node_registration_revisions','ai_chat_messages','ai_chat_turns','ai_chat_threads',
                      'ai_chat_sources','contribution_occurrences','hapa_turn_cards'):
            ensure(before[table]==after[table],'source_count_changed')
        ensure(not c.execute('pragma foreign_key_check').fetchone(),'foreign_key_gap')
        ensure(time.monotonic()<=until,'lease_exceeded')
        row=dict(unit=which,source=pin,request=request,checks=evidence,before=before,after=after,
                 at=brain.now_iso(),seconds=round(time.monotonic()-started,2))
        c.execute("INSERT INTO contribution_derivations VALUES(?,?,?,?)",
                  (request,which,pin,json.dumps(row,sort_keys=True)))
    return row


UNITS=['search','skills','routing','lineage','timeline','measures']


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--db',type=Path,required=True)
    ap.add_argument('--rollback',type=Path,required=True)
    ap.add_argument('--report',type=Path,required=True)
    ap.add_argument('--units',nargs='+',choices=UNITS,default=UNITS)
    ap.add_argument('--seconds',type=int,default=5400)
    ap.add_argument('--apply',action='store_true')
    a=ap.parse_args()
    os.umask(0o077)
    ensure(60<=a.seconds<=10800,'invalid_lease')
    ensure(a.db.resolve(strict=True)==brain.DB_PATH.resolve(strict=True),'different_owner')
    ensure(a.report.parent.stat().st_mode & 0o077==0,'private_only')
    until=time.monotonic()+a.seconds
    with contextlib.closing(verified_connection(a,AtomicOwner)) as c:
        pin=source_pin(c)
        runtime=file_sha(Path(brain.__file__))
        request=digest(json.dumps([pin,runtime,read(a.rollback/'point.json')['db'][1]]))
        if not a.apply:
            print(json.dumps(dict(counts=counts(c),catalog=catalog(c,False),source=pin,runtime=runtime)))
            return
        out=a.report.parent/('derived-'+request[:14])
        out.mkdir(exist_ok=True,mode=0o700)
        ensure(out.resolve()==out and out.stat().st_mode & 0o077==0,'invalid_output_root')
        with brain.single_writer_lock('turn_result_lineage',label='Owner contribution refresh'),local_outputs(out):
            c.execute("""CREATE TABLE IF NOT EXISTS contribution_derivations(
                    request TEXT NOT NULL, stage TEXT NOT NULL, source TEXT NOT NULL, report TEXT NOT NULL,
                    PRIMARY KEY(request,stage))""")
            c.commit()
            def within():
                return int(time.monotonic()>until)
            c.set_progress_handler(within,100000)
            latest={r['stage']:json.loads(r['report']) for r in c.execute(
                'select stage,report from contribution_derivations where request=?',(request,))}
            for label in a.units:
                if label not in latest:
                    ensure(set(UNITS[:UNITS.index(label)])<=set(latest),'skipped_prerequisite')
                    latest[label]=stage(c,label,pin,request,out,until)
                    print('committed',label,latest[label]['seconds'],flush=True)
                else:
                    print('reused',label,flush=True)
                atomic(a.report,dict(runtime=runtime,source=pin,results=latest))
            print(json.dumps(dict(source=pin,units=list(latest),current=counts(c))),flush=True)


if __name__=='__main__':
    main()
