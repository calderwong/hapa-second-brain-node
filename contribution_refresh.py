"""Incremental, owner-only Hapa Turn refresh for a current contribution report.

This command uses existing source adapters and the Second Brain message, turn,
card and attribution writers. It never calls the legacy destructive thread
replacement route. It stages no attachments and emits no bodies in reports.
"""
import argparse
from collections import Counter, defaultdict
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import re
import sys
import time

import second_brain as brain
from contribution_sources import (
    Message, Pair, atomic, authored_text, codex_pairs, compact, count_words, digest,
    normalized, prompt_class, registered_files, ro, source_events,
)

VERSION = 'hapa-owner-contributions/v1'
DDL = """CREATE TABLE IF NOT EXISTS contribution_occurrences (
 event_key TEXT PRIMARY KEY, platform TEXT NOT NULL, origin TEXT NOT NULL,
 thread_ref TEXT NOT NULL, input_ref TEXT NOT NULL, original_time TEXT,
 source_digest TEXT NOT NULL, prompt_digest TEXT NOT NULL, response_digest TEXT NOT NULL,
 message_id TEXT, turn_id TEXT, disposition TEXT NOT NULL, provenance TEXT NOT NULL,
 prompt_words INTEGER, response_words INTEGER, response_count INTEGER,
 is_complete INTEGER NOT NULL, utc TEXT NOT NULL)"""
HUMAN = {'input', 'answer'}
GiB = 1024**3


def read(path):
    return json.loads(path.read_text(encoding='utf8'))


def utc(ts):
    if isinstance(ts, (int, float)):
        return brain.iso_from_epoch_maybe_ms(ts)
    return ts.replace('Z','+00:00') if isinstance(ts,str) and ts else None


def second(ts):
    try:
        return int(datetime.datetime.fromisoformat(str(ts).replace('Z','+00:00')).timestamp())
    except (ValueError, TypeError, OSError):
        return None


def scrub(s):
    return brain.scrub_sensitive_text(s or '')


def signature(text):
    return digest(normalized(scrub(text)))


def initial_rows(c):
    tables = ('ai_chat_sources','ai_chat_turns','ai_chat_threads','ai_chat_messages','hapa_turn_cards',
              'turn_skill_examples','turn_skill_clusters','turn_skill_links','turn_learning_links',
              'turn_result_links','hapa_node_skills','skill_inventory','hapa_nodes','turn_wisdom_cards')
    return {t:c.execute('SELECT count(*) FROM '+t).fetchone()[0] for t in tables}


def file_sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda:f.read(1024**2), b''):
            h.update(block)
    return h.hexdigest()


class Owner:
    def __init__(self, c, apply):
        self.c = c
        self.apply = apply
        self.stats = Counter()
        self.counts = defaultdict(Counter)
        self.seen = set()
        self.matched = set()
        self.sids = set()
        self.versioned = {}
        self.threads = {}
        self.users = defaultdict(list)
        self.bysec = defaultdict(list)
        self.byline = defaultdict(dict)
        self.clauses = {}
        if apply:
            c.execute(DDL)
            c.execute("""CREATE TABLE IF NOT EXISTS contribution_occurrence_history (
                   event_key TEXT NOT NULL, revision TEXT NOT NULL, saved_utc TEXT NOT NULL,
                   prior_json TEXT NOT NULL, PRIMARY KEY(event_key,revision))""")
            c.execute("CREATE INDEX IF NOT EXISTS contribution_turn ON contribution_occurrences(turn_id)")
            c.commit()
        if c.execute("select 1 from sqlite_master where type='table' and name='contribution_occurrences'").fetchone():
            self.versioned = {r['event_key']:r for r in c.execute("SELECT * FROM contribution_occurrences")}
        q="""select h.external_thread_id tid,m.platform,m.message_id mid,m.external_message_id native,
             m.created_at_source ts,m.content_text body,t.turn_id turn from ai_chat_messages m
             join ai_chat_threads h using(thread_id)
             left join ai_chat_turns t on t.user_message_id=m.message_id
             where m.role='user' and h.external_thread_id not like 'contribution:%'"""
        for row in c.execute(q):
            q = dict(row)
            q['signature'] = signature(q.pop('body'))
            self.users[q['platform'],q['native']].append(q)
            self.bysec[q['platform'],q['tid'],second(q['ts'])].append(q)
            if q['platform']=='codex' and q['native'] and q['native'].endswith(':user_message'):
                self.byline[q['tid']][int(q['native'].split(':')[-2])]=q

    def previous(self, platform, tid, m):
        candidates = self.users[platform,m.key]
        # The same native node may occur in several cloned or forked conversations.
        match = [v for v in candidates if v['tid']==tid]
        if len(match)==1:
            return match[0]
        if platform!='codex':
            return None
        # Old builds used event line numbers, whereas later versions retain
        # the corresponding response_item. Require same registered thread.
        # The legacy mirror event is normally on the next line. In some versions
        # attachment wrappers differ. Do not turn that same event into a new ask.
        instant = lambda t: datetime.datetime.fromisoformat(utc(t)).timestamp()
        exact = []
        linked = []
        if m.stamp:
            for index in range(m.line-32, m.line+33):
                v=self.byline[tid].get(index)
                if v and v['ts'] and v['mid'] not in self.matched and abs(instant(v['ts'])-instant(m.stamp))<=0.15:
                    linked.append(v)
        if len(linked)==1:
            return linked[0]
        items = self.bysec[platform, tid, second(m.stamp)]
        fp=getattr(m,'frozen_hash',None) or signature(m.body)
        exact = [v for v in items if v['signature']==fp]
        exact = [v for v in exact if v['mid'] not in self.matched]
        if len(exact)==1:
            return exact[0]
        close = [v for v in items if utc(v['ts'])==utc(m.stamp) and v['mid'] not in self.matched]
        if len(close)==1:
            return close[0]
        return None

    def append(self, platform, tid, path, revision, origin, key, pair, old):
        supplement = 'contribution:'+tid
        thread_id = brain.stable_id('ai_thread',platform,supplement)
        source_kind = 'contribution_'+origin
        if (path,revision,origin) not in self.sids:
            sid = brain.stable_id('ai_source',platform,source_kind,str(path))
            previous = self.c.execute('select row_count from ai_chat_sources where source_id=?',(sid,)).fetchone()
            source = brain.upsert_ai_chat_source(
                self.c,platform,source_kind,path,row_count=previous[0] if previous else 0,metadata={'adapter':VERSION,'highWater':revision},
                file_sha=revision)
            self.sids.add((path,revision,origin))
        else:
            source = brain.stable_id('ai_source',platform,source_kind,str(path))
        if thread_id not in self.threads:
            stored = self.c.execute('SELECT * FROM ai_chat_threads WHERE thread_id=?',(thread_id,)).fetchone()
            if stored:
                info = dict(stored)
            else:
                title = brain.compact_excerpt(scrub(authored_text(pair.user.body)),12) or platform+' conversation'
                info=dict(thread_id=thread_id,platform=platform,external_thread_id=supplement,
                          source_id=source,title=title,model_display=(pair.replies[0].model if pair.replies else '') or platform,
                          created_at_source=pair.user.stamp,updated_at_source=pair.user.stamp,
                          source_path=str(path),source_link=str(path),message_count=0,turn_count=0,
                          metadata_json=json.dumps({'sourceThread':tid,'reader':VERSION}))
                brain.upsert_ai_chat_thread(self.c,info)
            self.threads[thread_id]=info
        t=self.threads[thread_id]
        msgs=[]
        for i,m in enumerate([pair.user]+pair.replies):
            role='assistant' if i else 'user'
            mid=brain.stable_id('ai_msg',platform,'contribution',key,role,m.key,i)
            prior=self.c.execute('select * from ai_chat_messages where message_id=?',(mid,)).fetchone()
            if prior:
                if i or prior['thread_id']!=thread_id or prior['content_text']!=scrub(m.body):
                    raise ValueError('supplement_identity_conflict')
                msgs.append(dict(prior))
                continue
            message=dict(message_id=mid,platform=platform,thread_id=thread_id,external_message_id=m.key,
                         parent_message_id=msgs[-1]['message_id'] if i else None,role=role,
                         author_name=(m.model or platform) if i else 'Calder / CJ',model_slug=m.model or None,
                         message_index=t['message_count'],created_at_source=utc(m.stamp),updated_at_source=utc(m.stamp),
                         content_type='contribution_visible_'+role,content_text=scrub(m.body),source_path=str(path),
                         source_link=str(path)+'#'+m.locator,metadata_json=json.dumps(
                             dict(originalThread=tid,native=m.key,phase=m.phase,adapter=VERSION,
                                  revision=revision,priorMessage=old['mid'] if old and not i else None)))
            brain.upsert_ai_chat_message(self.c,message)
            t['message_count']+=1
            msgs.append(message)
        if not pair.replies:
            self.c.execute('update ai_chat_threads set message_count=? where thread_id=?',(t['message_count'],thread_id))
            self.c.execute('update ai_chat_sources set row_count=row_count+1 where source_id=?',(source,))
            return msgs[0]['message_id'], None
        turn=brain.upsert_ai_turn_and_card(self.c,t,t['turn_count'],msgs[0],msgs[1:])
        if not turn:
            raise ValueError('missing_pair')
        if t['turn_count']:
            prior = self.c.execute('select turn_id from ai_chat_turns where thread_id=? and turn_index=?',
                                   (thread_id,t['turn_count']-1)).fetchone()[0]
            self.c.execute('update ai_chat_turns set next_turn_id=? where turn_id=?',(turn,prior))
            self.c.execute('update ai_chat_turns set previous_turn_id=? where turn_id=?',(prior,turn))
        t['turn_count']+=1
        t['updated_at_source']=utc(pair.replies[-1].stamp)
        self.c.execute('update ai_chat_threads set turn_count=?, message_count=?, updated_at_source=? where thread_id=?',
                       (t['turn_count'],t['message_count'],t['updated_at_source'],thread_id))
        self.c.execute('update ai_chat_sources set row_count=row_count+? where source_id=?',(len(msgs)-int(bool(old and old.get('retained'))),source))
        return msgs[0]['message_id'],turn

    def accept(self,platform,tid,path,revision,origin,pair,attrs=None,source_key=None):
        """An occurrence is a stable native record. Repeated words can be different occurrences."""
        if platform=='chatgpt' and self.apply and brain.current_chatgpt_archive(self.c):
            raise ValueError('use_parent_scoped_archive_refresh')
        m=pair.user
        native=source_key or m.key
        key=digest(json.dumps([platform,tid,native],separators=(',',':')))
        if key in self.seen:
            self.counts[platform]['sharedOccurrences']+=1
            return
        self.seen.add(key)
        a=attrs if attrs is not None else compact(pair)
        old=self.versioned.get(key)
        if pair.disposition in HUMAN:
            if a[5]==0 and (not a[11] or a[2]=='answer' or a[11]>12):
                pair.disposition='attachmentOrEmpty'
            elif not a[6] or not a[7]:
                pair.disposition='unanswered'
        if old:
            # A previously pending prompt can acquire a reply. Keep both editions.
            # `cloud_origin` was set aside for how its conversation began, and may have been the person's after all.
            completing=(old['prompt_digest']==a[3] and old['disposition'] in ('active','unanswered','cloud_origin')
                        and not old['turn_id'] and (pair.disposition in HUMAN or
                                                    pair.disposition=='unanswered' and old['disposition']!='unanswered'))
            if not completing:
                changed=old['prompt_digest']!=a[3] or old['response_digest']!=a[8]
                self.counts[platform]['changedEvidence' if changed else 'reused']+=1
                return
            if self.apply:
                prior=json.dumps(dict(old),sort_keys=True)
                self.c.execute("INSERT INTO contribution_occurrence_history VALUES(?,?,?,?)",
                               (key,digest(prior),brain.now_iso(),prior))
            self.counts[platform]['lateReplies' if pair.disposition in HUMAN else 'lateWords']+=1
        matched=self.previous(platform,tid,m)
        if old and not matched and old['message_id'] and old['provenance']=='promptOnly':
            matched=dict(mid=old['message_id'],retained=True,turn=None)
        original=matched and matched['turn']
        if matched:
            self.matched.add(matched['mid'])
        mid=matched['mid'] if matched else None
        counted=pair.disposition in HUMAN
        turn=original
        provenance='matched' if original else 'sourceOnly'
        if counted and not original:
            provenance='added'
            if self.apply:
                mid,turn=self.append(platform,tid,path,revision,origin,key,pair,matched)
        elif pair.disposition=='unanswered' and not matched and a[5]:
            provenance='promptOnly'
            if self.apply:
                mid,_=self.append(platform,tid,path,revision,origin,key,Pair(m),None)
        self.counts[platform][provenance if counted else pair.disposition]+=1
        if counted:
            self.counts[platform].update(paired=1,provided=a[5],returned=a[7])
            self.counts[platform]['withFinal']+=int(pair.terminal)
        if self.apply:
            self.c.execute("""INSERT INTO contribution_occurrences VALUES
                (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(event_key) DO UPDATE SET origin=excluded.origin,
                source_digest=excluded.source_digest, response_digest=excluded.response_digest,
                message_id=excluded.message_id, turn_id=excluded.turn_id, disposition=excluded.disposition,
                provenance=excluded.provenance, response_words=excluded.response_words,
                response_count=excluded.response_count, is_complete=excluded.is_complete, utc=excluded.utc""",
                (key,platform,origin,tid,native,utc(m.stamp),revision,a[3],a[8],mid,turn,
                 pair.disposition,provenance,a[5],a[7],a[6],int(pair.terminal),brain.now_iso()))

    def finish_unit(self):
        if self.apply:
            self.c.commit()


def codex(owner, arg, end):
    archive=arg.receipts
    frozen=read(archive/'scope.json')
    if digest(Path(__file__).with_name('contribution_sources.py').read_text())!=frozen['version']:
        raise ValueError('source_reader_changed')
    paths={k:(o,p) for k,o,p in registered_files(arg.codex_home)}
    for n,item in enumerate(frozen['rows'],1):
        tid=item['key']
        ref=read(archive/(digest(tid)+'.json'))
        path=Path(item['file'])
        if item!=ref['item'] or paths.get(tid)!=(item['origin'],path):
            raise ValueError('new_or_changed_locator')
        if time.monotonic()+300>end:
            raise TimeoutError('insufficient_lease')
        tags=ref['inputs']
        ident=ref['counts']['digest']
        if not owner.apply:
            for a in tags:
                msg=Message(a[13],a[1],'' if not a[5] else 'index','line:'+str(a[0]),line=a[0])
                msg.frozen_hash=a[3]
                pair=Pair(msg,disposition=a[2],terminal=a[9])
                if a[10]=='external_codex_apps_writing_block_edits':
                    pair.disposition='context'
                if not a[9] and path.suffix!='.zst' and a is tags[-1] and (
                    time.time()-item['modified']/1e9<300 or path.stat().st_size!=item['size']):
                    pair.disposition='active'
                owner.accept('codex',tid,path,ident,'codex_archive',pair,a,str(a[0]))
            continue
        if owner.apply:
            def unchanged(row):
                key=digest(json.dumps(['codex',tid,str(row[0])],separators=(',',':')))
                prev=owner.versioned.get(key)
                return prev and prev['prompt_digest']==row[3] and prev['response_digest']==row[8]
            done=all(unchanged(row) for row in tags)
            if done:
                owner.counts['codex']['reused']+=len(tags)
                continue
        counts=Counter()
        pairs=codex_pairs(source_events(path,arg.decoder,item['size'],time.monotonic()+275,counts),
                          item['origin'],counts)
        if len(pairs)!=len(tags) or counts['digest']!=ident:
            raise ValueError('source_prefix_changed')
        if owner.apply:owner.c.execute("BEGIN IMMEDIATE")
        for pair,a in zip(pairs,tags):
            if compact(pair)!=a:
                raise ValueError('content_mismatch')
            if a[10]=='external_codex_apps_writing_block_edits':
                pair.disposition='context'
            if not pair.terminal and path.suffix!='.zst' and pair is pairs[-1] and (
                time.time()-item['modified']/1e9 < 300 or path.stat().st_size!=item['size']):
                pair.disposition='active'
            owner.accept('codex',tid,path,ident,'codex_archive',pair,a,str(a[0]))
        owner.finish_unit()
        if n%80==0:
            print(json.dumps(dict(completedSessions=n,projects='codex')),flush=True)


def remeasure(owner,arg,end):
    """Correct older prompt-length projections, never the imported text or its identity."""
    c=owner.c
    archive=arg.receipts.resolve(strict=True)
    frozen=read(archive/'scope.json')
    roots={k:(o,p) for k,o,p in registered_files(arg.codex_home)}
    source={r['key']:r for r in frozen['rows']}
    metric=owner.counts['codex']
    redo=defaultdict(dict)
    changed=[]
    def review(row,body):
        if digest(normalized(body))!=row['prompt_digest']:
            raise ValueError('unverified_prompt')
        metric['reviewed']+=1
        n=count_words(authored_text(body))
        previous=row['prompt_words']
        if n==previous:
            return
        if n>previous or not re.search(r'(?im)^#+ My request(?: for Codex)?:',body):
            raise ValueError('unrelated_word_change')
        metric[row['disposition']+'Changed']+=1
        metric[row['disposition']+'PrefixWords']+=previous-n
        if not n:
            metric['nowEmpty']+=1
        changed.append((n,row))
    for r in c.execute("""select o.*,m.content_text from contribution_occurrences o
               left join ai_chat_messages m on o.message_id=m.message_id
               where o.platform='codex' and o.disposition in ('input','answer','unanswered')"""):
        row=dict(r)
        body=row.pop('content_text') or ''
        if digest(normalized(body))==row['prompt_digest']:
            review(row,body)
        else:
            redo[row['thread_ref']][row['input_ref']]=row
    # Earlier ingestors clipped or cleaned some long bodies. Resolve only those
    # from their registered, frozen prefix, and verify the message itself again.
    for tid,todo in redo.items():
        if time.monotonic()+300>end:
            raise TimeoutError('insufficient_lease')
        item=source[tid]
        expected=read(archive/(digest(tid)+'.json'))
        path=Path(item['file'])
        if expected['item']!=item or roots.get(tid)!=(item['origin'],path):
            raise ValueError('new_or_changed_locator')
        counts=Counter()
        pairs=codex_pairs(source_events(path,arg.decoder,item['size'],time.monotonic()+275,counts),
                          item['origin'],counts)
        if counts['digest']!=expected['counts']['digest']:
            raise ValueError('source_prefix_changed')
        for pair in pairs:
            row=todo.pop(str(pair.user.line),None)
            if row:
                review(row,brain.scrub_sensitive_text(pair.user.body))
        if todo:
            raise ValueError('prompt_identity_gap')
        metric['reopenedArchives']+=1
    if not owner.apply or not changed:
        return
    with c:
        c.execute('BEGIN IMMEDIATE')
        for n,row in changed:
            prior=json.dumps(row,sort_keys=True)
            key=row['event_key']
            if dict(c.execute("select * from contribution_occurrences where event_key=?",(key,)).fetchone())!=row:
                raise ValueError('changed_during_recount')
            c.execute("INSERT INTO contribution_occurrence_history VALUES(?,?,?,?)",
                      (key,digest(prior),brain.now_iso(),prior))
            c.execute("UPDATE contribution_occurrences SET prompt_words=?,utc=? WHERE event_key=?",
                      (n,brain.now_iso(),key))


def certify_preimage(db, rollback):
    """Certify a separately provisioned, frozen preimage, never copy a live WAL base."""
    home=rollback.resolve(strict=True)
    owner=db.resolve(strict=True)
    image=home/'before.sqlite'
    wal=Path(str(owner)+'-wal')
    if (home.stat().st_mode & 0o077 or image.is_symlink() or db.is_symlink()
            or (home/'point.json').exists() or owner.samefile(image)
            or any((p/'.git').exists() for p in [home,*home.parents])):
        raise ValueError('separate_private_preimage_required')
    def stamp():
        st=owner.stat()
        if wal.exists() and wal.stat().st_size:
            raise ValueError('owner_not_quiescent')
        return [st.st_ino,st.st_size,st.st_mtime_ns]
    before=stamp()
    if before[1]!=image.stat().st_size or before[1]<4096:
        raise ValueError('size_mismatch')
    digest=file_sha(owner)
    if file_sha(image)!=digest or before!=stamp():
        raise ValueError('preimage_not_identical')
    with contextlib.closing(sqlite3.connect(image.as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
        if c.execute('pragma quick_check').fetchall()!=[('ok',)]:
            raise ValueError('corrupt_preimage')
        initial_rows(c)
    if before!=stamp():
        raise ValueError('owner_moved')
    atomic(home/'point.json',dict(before=before,db=[before[1],digest],verifiedUtc=brain.now_iso()))


def verified_connection(arg, factory=sqlite3.Connection):
    db=arg.db.resolve(strict=True)
    if not db.is_file() or db.stat().st_size<4096 or arg.db.is_symlink():
        raise ValueError('existing_owner_required')
    if not arg.apply:
        return ro(db)
    point=read(arg.rollback/'point.json')
    backup=arg.rollback/'before.sqlite'
    if (point['before'][0]!=db.stat().st_ino or backup.is_symlink() or
        backup.stat().st_size!=point['db'][0] or backup.stat().st_ino==db.stat().st_ino or
        backup.parent.stat().st_mode & 0o077 or file_sha(backup)!=point['db'][1]):
        raise ValueError('preimage_mismatch')
    if (arg.report.resolve().parent.stat().st_mode & 0o077 or
        arg.report.resolve().parent==Path(__file__).resolve().parent):
        raise ValueError('private_report_required')
    c=sqlite3.connect(db.as_uri()+'?mode=rw',uri=True,timeout=8,factory=factory)
    c.row_factory=sqlite3.Row
    if c.execute('pragma journal_mode').fetchone()[0]!='wal':
        raise ValueError('expected_wal_owner')
    c.execute('pragma foreign_keys=on')
    c.execute('pragma synchronous=full')
    c.execute('pragma temp_store=memory')
    c.execute('pragma cache_size=-49152')
    pages=(point['db'][0]+4*GiB)//c.execute('pragma page_size').fetchone()[0]
    if c.execute('pragma max_page_count='+str(pages)).fetchone()[0]>pages:
        raise ValueError('owner_db_cap')
    if not c.execute("select 1 from sqlite_master where name='contribution_occurrences'").fetchone():
        if db.stat().st_mtime_ns!=point['before'][2] or db.stat().st_size!=point['before'][1]:
            raise ValueError('owner_changed_after_freeze')
        w=Path(str(db)+'-wal')
        if w.exists() and w.stat().st_size:
            raise ValueError('unfrozen_writes')
    return c


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,required=True)
    p.add_argument('--source',choices=['codex','codex-words','roles','library','certify-preimage'],required=True)
    p.add_argument('--receipts',type=Path)
    p.add_argument('--codex-home',type=Path)
    p.add_argument('--decoder',type=Path)
    p.add_argument('--library',type=Path)
    p.add_argument('--rollback',type=Path,required=True)
    p.add_argument('--report',type=Path)
    p.add_argument('--seconds',type=int,default=2400)
    p.add_argument('--apply',action='store_true')
    a=p.parse_args()
    os.umask(0o077)
    if not 300<=a.seconds<=7200:
        p.error("execution lease out of bounds")
    if a.source=='certify-preimage':
        if a.apply or a.report:
            p.error('certification never writes to the owner')
        certify_preimage(a.db,a.rollback)
        print('private preimage verified')
        return
    if not a.report:
        p.error('private report destination required')
    if a.report.is_symlink() or any((p/'.git').exists() for p in a.report.resolve().parents):
        p.error('report must stay in a private folder outside Git')
    started=time.monotonic()
    with contextlib.closing(verified_connection(a)) as c:
        before=initial_rows(c)
        owner=Owner(c,a.apply)
        if a.source=='codex':
            codex(owner,a,started+a.seconds)
        elif a.source=='codex-words':
            remeasure(owner,a,started+a.seconds)
        elif a.source=='roles':
            from contribution_report import review_sides
            review_sides(owner,read(a.library))
        else:
            from contribution_report import current_sources
            current_sources(owner,a,started+a.seconds)
        after=initial_rows(c)
        delta=after['ai_chat_turns']-before['ai_chat_turns']
        expected=sum(t['added'] for t in owner.counts.values()) if a.apply else 0
        if delta!=expected or delta!=after['hapa_turn_cards']-before['hapa_turn_cards']:
            raise ValueError('card_mismatch')
        result=dict(mode='apply' if a.apply else 'preview',before=before,after=after,
                    bySource=dict(owner.counts),seconds=round(time.monotonic()-started,2),
                    at=brain.now_iso(),adapter=VERSION)
        if a.apply:
            atomic(a.report,result)
        print(json.dumps(dict(result, before=None, after=None),sort_keys=True),flush=True)


if __name__=='__main__':
    main()
