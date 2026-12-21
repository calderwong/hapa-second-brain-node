"""Materialize a reviewed parent-scoped archive in an isolated restore of the owner.

No network, extraction, implicit database, global import, process launch, or
credential discovery. Publish only the checked generation via chatgpt_publish.
"""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import monotonic
import argparse
import sqlite3
import uuid

import contribution_sources as cs
import second_brain as brain
import skill_sources as skills
from chatgpt_archive import (GIB, connection, digest, encode, file_sha, guard, lock,
                             now, opaque, original, parse, require, write)
from chatgpt_observations import records

RECIPE='chatgpt/owner-submission-v1'
# The primary key of each projection is an issued identifier. Native arguments
# form a resolver within one account. No title, prompt, timestamp or digest joins.
SCHEMA = """
CREATE TABLE IF NOT EXISTS chatgpt_archive_editions(
 edition TEXT PRIMARY KEY, account TEXT NOT NULL, archive_digest TEXT NOT NULL,
 source_id TEXT UNIQUE NOT NULL, created TEXT NOT NULL, recipe TEXT NOT NULL,
 comparison TEXT NOT NULL, baseline TEXT NOT NULL, summary TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chatgpt_archive_receipts(
 receipt TEXT PRIMARY KEY, edition TEXT NOT NULL, kind TEXT NOT NULL, locator TEXT NOT NULL,
 bytes INTEGER, sha TEXT NOT NULL, observed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chatgpt_archive_threads(
 record_id TEXT PRIMARY KEY, edition TEXT NOT NULL, native_thread TEXT NOT NULL, thread_id TEXT NOT NULL,
 receipt TEXT NOT NULL, position INTEGER NOT NULL, head TEXT NOT NULL, aliases TEXT NOT NULL,
 graph_hash TEXT NOT NULL, inputs INTEGER NOT NULL, UNIQUE(edition,native_thread));
CREATE TABLE IF NOT EXISTS chatgpt_archive_nodes(
 observation TEXT PRIMARY KEY, edition TEXT NOT NULL, native_thread TEXT NOT NULL, node TEXT NOT NULL,
 role TEXT NOT NULL, parent TEXT, message_id TEXT, receipt TEXT NOT NULL, active INTEGER, position INTEGER,
 source_time TEXT, state TEXT NOT NULL, evidence TEXT NOT NULL, UNIQUE(edition,native_thread,node));
CREATE TABLE IF NOT EXISTS chatgpt_archive_inputs(
 projection TEXT PRIMARY KEY, edition TEXT NOT NULL, native_thread TEXT NOT NULL, native_input TEXT NOT NULL,
 thread_id TEXT NOT NULL, message_id TEXT NOT NULL, occurrence TEXT NOT NULL, anchor_id TEXT NOT NULL,
 turn_id TEXT, sent TEXT, completed TEXT, parent TEXT, active INTEGER, eligible INTEGER NOT NULL,
 disposition TEXT NOT NULL, paired INTEGER NOT NULL, basis TEXT NOT NULL, evidence TEXT NOT NULL,
 UNIQUE(edition,native_thread,native_input), UNIQUE(edition,occurrence), UNIQUE(edition,anchor_id));
CREATE TABLE IF NOT EXISTS chatgpt_archive_assets(
 observation TEXT PRIMARY KEY, edition TEXT NOT NULL, message_id TEXT NOT NULL, asset_id TEXT NOT NULL,
 source_key TEXT NOT NULL, receipt TEXT, status TEXT NOT NULL, evidence TEXT NOT NULL,
 UNIQUE(edition,message_id,source_key));
CREATE TABLE IF NOT EXISTS chatgpt_archive_auxiliary(
 observation TEXT PRIMARY KEY, edition TEXT NOT NULL, scope TEXT NOT NULL, native_thread TEXT NOT NULL,
 native_item TEXT NOT NULL, receipt TEXT NOT NULL, reported_role TEXT NOT NULL, eligible INTEGER NOT NULL,
 evidence TEXT NOT NULL, UNIQUE(edition,scope,native_thread,native_item));
CREATE TABLE IF NOT EXISTS chatgpt_archive_findings(
 finding TEXT PRIMARY KEY, edition TEXT NOT NULL, kind TEXT NOT NULL, native_thread TEXT,
 native_message TEXT, decision TEXT NOT NULL, evidence TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS chatgpt_archive_prior(
 revision TEXT PRIMARY KEY, edition TEXT NOT NULL, relation TEXT NOT NULL, record_id TEXT NOT NULL,
 before_hash TEXT NOT NULL, prior TEXT NOT NULL, UNIQUE(edition,relation,record_id));
CREATE TABLE IF NOT EXISTS chatgpt_archive_heads(
 account TEXT PRIMARY KEY, edition TEXT UNIQUE NOT NULL, verified TEXT NOT NULL, committed TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chatgpt_input_by_turn ON chatgpt_archive_inputs(turn_id);
CREATE INDEX IF NOT EXISTS chatgpt_node_by_message ON chatgpt_archive_nodes(message_id);
CREATE VIRTUAL TABLE IF NOT EXISTS chatgpt_input_fts USING fts5(
 projection UNINDEXED, title, prompt, response, tokenize='porter unicode61');
CREATE VIEW IF NOT EXISTS chatgpt_current_inputs AS
 SELECT i.* FROM chatgpt_archive_inputs i JOIN chatgpt_archive_heads h USING(edition);
CREATE VIEW IF NOT EXISTS chatgpt_current_activity AS
 SELECT i.edition, count(DISTINCT i.native_thread) AS conversations_with_input,
 count(*) AS submissions, sum(i.eligible) AS skill_inputs,
 sum(i.disposition IN ('input','answer','unanswered')) AS authored_text,
 sum(i.disposition IN ('input','answer') AND i.paired) AS visible_text_pairs,
 sum(i.disposition='unanswered') AS without_eligible_reply, sum(i.disposition='mediaOnly') AS media_only,
 sum(i.disposition='context') AS context_only, sum(i.disposition='attachmentOrEmpty') AS empty_or_attachment,
 sum(i.active=0) AS off_current, sum(i.active IS NULL) AS prior_only
 FROM chatgpt_current_inputs i GROUP BY i.edition;
"""
TABLES=('chatgpt_archive_editions','chatgpt_archive_receipts','chatgpt_archive_threads',
        'chatgpt_archive_nodes','chatgpt_archive_inputs','chatgpt_archive_assets','chatgpt_archive_auxiliary',
        'chatgpt_archive_findings','chatgpt_archive_prior','chatgpt_input_fts')
IDENTITY={'ai_chat_sources':'source_id','ai_chat_threads':'thread_id','ai_chat_messages':'message_id',
          'ai_chat_turns':'turn_id','ai_chat_assets':'asset_id','hapa_turn_cards':'card_id',
          'contribution_occurrences':'event_key','ai_turn_fts':'turn_id'}


def schema(c):
    for sql in SCHEMA.split(';'):
        if sql.strip():
            c.execute(sql)


def affected(table):
    if table in ('hapa_turn_cards','ai_turn_fts'):
        return "turn_id IN (SELECT turn_id FROM ai_chat_turns WHERE platform='chatgpt')"
    require(table in IDENTITY,'unexpected_owner_table')
    return "platform='chatgpt'"


def rows_pin(c, sql, args=()):
    h=sha256()
    n=0
    for row in c.execute(sql,args):
        h.update(encode(tuple(row)).encode()+b'\n')
        n+=1
    return [n,h.hexdigest()]


def baseline(c):
    result={}
    for table,pk in IDENTITY.items():
        result[table]=rows_pin(c,f'SELECT * FROM {table} WHERE {affected(table)} ORDER BY {pk}')
    return result


def stored_pin(c,edition):
    pins={}
    for table in TABLES:
        if table=='chatgpt_input_fts':
            cond='projection IN (SELECT projection FROM chatgpt_archive_inputs WHERE edition=?)'
        else:
            cond='edition=?'
        pins[table]=rows_pin(c,f'SELECT * FROM {table} WHERE {cond} ORDER BY 1',(edition,))
    pins.update(baseline(c))
    return pins


def put(c, table, values, key=None):
    keys=list(values)
    conflict=''
    if key:
        conflict=f' ON CONFLICT({key}) DO UPDATE SET '+','.join(f'{k}=excluded.{k}' for k in keys if k!=key)
    c.execute(f"INSERT INTO {table}({','.join(keys)}) VALUES({','.join('?' for _ in keys)})"+conflict,
              tuple(values.values()))


def plain(c,table,*values):
    c.execute(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})",values)


def private_restore(home):
    path=home/'restored'/'owner.sqlite'
    require(path.is_file() and path.resolve()==path and path.stat().st_size>4096
            and not path.stat().st_mode & 0o077 and path.stat().st_nlink==1, 'expected_private_restore')
    c=connection(path,cap=20*GIB)
    c.execute('pragma cache_size=-131072')
    c.execute('pragma journal_size_limit=67108864')
    c.execute('pragma wal_autocheckpoint=2048')
    require(c.execute('pragma journal_mode').fetchone()[0]=='wal','restore_requires_existing_wal_owner')
    return c


def preserve(c,edition,table,row):
    if row is None:
        return
    raw=encode(dict(row))
    plain(c,'chatgpt_archive_prior',opaque('revision'),edition,table,row[IDENTITY[table]],digest(raw),raw)


def occurrence():
    return uuid.uuid4().hex+uuid.uuid4().hex


def provenance(meta, update):
    prev=parse(meta) if meta else {}
    if not isinstance(prev,dict):
        prev={'prior':prev}
    prev['archive_observation']=update
    return encode(prev)


def index_old(c):
    aliases={}
    for r in c.execute("SELECT * FROM ai_chat_threads WHERE platform='chatgpt'"):
        key=r['external_thread_id'].removeprefix('contribution:')
        aliases.setdefault(key,[]).append(dict(r))
    return aliases


def old_scope(c,group):
    ids=tuple(r['thread_id'] for r in group)
    marks=','.join('?' for _ in ids) or 'NULL'
    def fetch(table):
        return [dict(x) for x in c.execute(f'SELECT * FROM {table} WHERE thread_id IN ({marks})',ids)]
    msg=fetch('ai_chat_messages')
    by_id={m['message_id']:m for m in msg}
    ext=defaultdict(list)
    for m in msg:
        ext[m['external_message_id']].append(m)
    turns=fetch('ai_chat_turns')
    turnmap={}
    origin={}
    for v in turns:
        m=by_id[v['user_message_id']]
        require(m['role']=='user' and m['thread_id']==v['thread_id'],'owner_turn_crossed_thread')
        i=m['external_message_id']
        require(i and i not in turnmap, 'multiple_legacy_turns')
        turnmap[i]=v
        for mid in [v['user_message_id'],*parse(v['response_message_ids_json'] or '[]')]:
            if mid in by_id:
                origin.setdefault(by_id[mid]['external_message_id'],mid)
    cards={r['turn_id']:dict(r) for r in c.execute(
       f'SELECT * FROM hapa_turn_cards WHERE turn_id IN (SELECT turn_id FROM ai_chat_turns WHERE thread_id IN ({marks}))',ids)}
    require(len(cards)==len(turns),'missing_previous_card')
    assets=defaultdict(list)
    for a in fetch('ai_chat_assets'):
        assets[a['message_id'],a['export_asset_id']].append(a)
    return ext,turnmap,cards,assets,origin


def packet_data(home):
    meta=parse((home/'comparison.json').read_bytes())
    loc=home/'reconciliation.json'
    require(file_sha(loc)==meta['sha'],'comparison_changed')
    data=parse(loc.read_bytes())
    require(data['report']['edition']==meta['edition'],'comparison_edition')
    return data,meta


def initialize(c, home, inventory, source, ed, meta, data):
    eid=ed['id']
    schema(c)
    done=c.execute('SELECT * FROM chatgpt_archive_editions WHERE edition=?',(eid,)).fetchone()
    if done:
        require(done['comparison']==meta['sha'] and done['recipe']==RECIPE and done['archive_digest']==ed['container'],
                'wrong_restore_checkpoint')
        return dict(done)
    require(meta['edition']==eid and not c.execute('SELECT 1 FROM chatgpt_archive_editions').fetchone(),
            'new_generation_needs_crosswalk')
    base=baseline(c)
    at=now()
    sid=opaque('ai_source')
    plain(c,'chatgpt_archive_editions',eid,source['account_pin'],ed['container'],sid,at,RECIPE,meta['sha'],
          encode(base),encode(meta),'preparing')
    plain(c,'ai_chat_sources',sid,'chatgpt','account_archive',source['path'],ed['container'],at,
          meta['summary']['inputs'],encode(dict(edition=eid,manifest=source['manifest'],kind='archive_bounded')))
    for r in inventory.execute('SELECT * FROM member'):
        plain(c,'chatgpt_archive_receipts',r['receipt'],eid,'zip_member',r['name'],r['size'],r['sha'],ed['created'])
    for r in data['receipts'].values():
        f=Path(r['path'])
        require(file_sha(f)==r['sha'],'changed_supplement')
        plain(c,'chatgpt_archive_receipts',r['receipt'],eid,r['kind'],r['path'],f.stat().st_size,r['sha'],at)
    for k in data['probes']['roster_only']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'previous_roster',k,None,'not_in_archive','{}')
    for k,status in data['probes']['failures']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'saved_probe',k,None,status,'{}')
    for r in data['findings']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'terminal_five',r['thread'],None,r['decision'],encode(r))
    for r in data['pages']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'connector_page',r['thread'],None,'compared',encode(r))
    for k,i,start,end in data['probes']['live']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'saved_interval',k,i,'input_confirmed',
              encode(dict(start=start,end=end,authority='reader_interval')))
    for k,i in data['probes']['audit']:
        plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'audit',k,i,'observed','{}')
    return dict(c.execute('SELECT * FROM chatgpt_archive_editions WHERE edition=?',(eid,)).fetchone())

def category(asset):
    family=(asset['mime'] or '').partition('/')[0]
    if asset['kind'] in ('image_asset_pointer','audio_asset_pointer'):
        return asset['kind'].split('_')[0]
    return family if family in ('image','audio','video','text') else 'file'


def prepare_thread(c,entry,g,shard,reg,history,chosen,aliases,existing,source,seq):
    k=g['thread']
    eid=reg['edition']
    at=reg['created']
    group=aliases.get(k,[])
    group=sorted(group,key=lambda t:t['external_thread_id']!=k)
    require(len(group)<=2,'unexpected_alias_count')
    ext,old_turns,cards,assets,preferred=old_scope(c,group)
    tid=group[0]['thread_id'] if group else opaque('ai_thread')
    root=source['path']
    link=root+'#member='+shard['name']+'&conversation='+k
    order=list(g['order'])
    nodes=dict(g['nodes'])
    for i,m in history.items():
        require(i not in nodes,'duplicate_history_node')
        nodes[i]=m
        order.append(i)
    require(old_turns.keys()<=chosen.keys(),'unresolved_earlier_turn')
    require(existing.keys()<=chosen.keys(),'unresolved_earlier_occurrence')
    require(set(chosen)=={i for i in nodes if nodes[i]['role']=='user'}, 'selection_set')
    ids={}
    legacy={}
    physical={}
    status={}
    for i in order:
        m=nodes[i]
        if m['role']=='root':
            continue
        vals=ext.get(i,[])
        require(all(v['role']==m['role'] for v in vals),'wrong_historical_role')
        prefer=old_turns.get(i,{}).get('user_message_id') or existing.get(i,{}).get('message_id') or preferred.get(i)
        v=next((x for x in vals if x['message_id']==prefer),None)
        require(not prefer or v,'unknown_existing_message')
        v=v or next((x for x in vals if x['thread_id']==tid),None) or (vals[0] if vals else {})
        ids[i]=v.get('message_id') or opaque('ai_msg')
        legacy[i]=v
    require(len(set(ids.values()))==len(ids),'ambiguous_owner_message')
    for i in chosen:
        t=chosen[i]
        prior=existing.get(i,{})
        if prior and t['prior']:
            require(prior['event_key']==t['prior'],'issued_occurrence_conflict')
        ref=prior.get('event_key') or t['prior'] or occurrence()
        saved=old_turns.get(i)
        publish_pair=t['eligible'] and bool(t['replies'])
        turn=saved['turn_id'] if saved else opaque('ai_turn') if publish_pair else None
        card=(cards[turn]['card_id'] if saved else opaque('hapa_turn_card') if turn else None)
        status[i]=dict(occurrence=ref,anchor_id=turn or opaque('submission'),turn_id=turn,card_id=card,
                       projection=opaque('projection'),paired=publish_pair)
    for v in group:
        preserve(c,eid,'ai_chat_threads',v)
    for i,v in old_turns.items():
        preserve(c,eid,'ai_chat_turns',v)
        preserve(c,eid,'hapa_turn_cards',cards[v['turn_id']])
        # Reserve the original (thread, index) slots while merging alias rows.
        require(v['turn_index']>=0,'negative_owner_turn_index')
        c.execute('UPDATE ai_chat_turns SET turn_index=? WHERE turn_id=?',(-1-v['turn_index'],v['turn_id']))
    for v in group[1:]:
        c.execute('UPDATE ai_chat_threads SET turn_count=0,metadata_json=?,updated_at=? WHERE thread_id=?',
                  (provenance(v['metadata_json'],dict(edition=eid,canonical_thread=tid)),at,v['thread_id']))
    h=group[0] if group else {}
    thread=dict(thread_id=tid, platform='chatgpt',external_thread_id=h.get('external_thread_id',k),source_id=reg['source_id'],
                title=g['title'] or h.get('title'),model_display=g['model'] or h.get('model_display'),
                created_at_source=g['created'],updated_at_source=g['updated'],source_path=root,source_link=link,
                message_count=len(ids),turn_count=sum(bool(v['turn_id']) for v in status.values()),created_at=at,updated_at=at,
                metadata_json=provenance(h.get('metadata_json'),dict(edition=eid,native_thread=k,
                                         aliases=[v['thread_id'] for v in group[1:]],user_submissions=len(chosen))))
    brain.upsert_ai_chat_thread(c,thread)
    for pos,i in enumerate(order):
        m=nodes[i]
        role=m['role']
        receipt=m.get('receipt') or entry['receipt']
        obs=opaque('assertion')
        verdict=m.get('state','root')
        detail={j:x for j,x in m.items() if j not in ('body','assets','id','clock','state','parent','role','active','order')}
        detail.update(asset_count=len(m.get('assets',[])),origin=m.get('origin','archive'),canonical_input=m.get('owner'))
        if role!='root':
            prior=legacy[i]
            if prior:
                preserve(c,eid,'ai_chat_messages',prior)
            loc=(link+'&node='+i if i not in history else 'receipt:'+receipt+'#message='+i)
            # Inaccessible material is addressable without projecting restricted bodies.
            body=m['body'] if verdict!='restricted' else ''
            physical[i]=dict(message_id=ids[i],thread_id=tid,platform='chatgpt',external_message_id=i,
                parent_message_id=ids.get(m.get('parent')),role=role,author_name=prior.get('author_name'),
                model_slug=m.get('model') or prior.get('model_slug'),message_index=pos,created_at_source=m['clock'],
                updated_at_source=m.get('updated'),content_type=m['kind'],content_text=body,
                source_path=root if i not in history else prior.get('source_path') or 'receipt:'+receipt,
                source_link=loc,created_at=prior.get('created_at') or at,
                metadata_json=provenance(prior.get('metadata_json'),dict(edition=eid,observation=obs,state=verdict,
                                                  exact=m.get('exact'),redacted=m.get('scrubbed'))))
            brain.upsert_ai_chat_message(c,physical[i])
            if prior and prior['parent_message_id']!=physical[i]['parent_message_id']:
                c.execute('UPDATE ai_chat_messages SET parent_message_id=? WHERE message_id=?',
                          (physical[i]['parent_message_id'],ids[i]))
        plain(c,'chatgpt_archive_nodes',obs,eid,k,i,role,m['parent'],ids.get(i),receipt,m['active'],pos,
              m.get('clock'),verdict,encode(detail))
        if role=='root':
            continue
        for asset in m['assets']:
            old_assets=assets[ids[i],asset['id']]
            prior_asset=next((a for a in old_assets if a['source_path']),None) or (old_assets[0] if old_assets else {})
            aid=prior_asset.get('asset_id') or opaque('ai_asset')
            evidence=('unresolved' if not asset['member'] else 'length_differs'
                      if asset['declared'] and asset['size'] not in asset['declared'] else 'resolved')
            plain(c,'chatgpt_archive_assets',opaque('assertion'),eid,ids[i],aid,asset['id'],
                  asset['receipt'],evidence,encode(asset))
            if prior_asset:
                preserve(c,eid,'ai_chat_assets',prior_asset)
                c.execute('UPDATE ai_chat_assets SET thread_id=?,updated_at=?,metadata_json=? WHERE asset_id=?',
                  (tid,at,provenance(prior_asset['metadata_json'],dict(edition=eid,receipt=asset['receipt'],state=evidence)),aid))
            else:
                put(c,'ai_chat_assets',dict(asset_id=aid,message_id=ids[i],thread_id=tid,platform='chatgpt',
                        export_asset_id=asset['id'],source_path=(root+'#member='+asset['member']) if asset['member'] else '',
                        media_type=category(asset),mime_type=asset['mime'],size_bytes=asset['size'],width=asset['width'],
                        height=asset['height'],metadata_json=encode(dict(edition=eid,receipt=asset['receipt'],state=evidence)),
                        created_at=at,updated_at=at))
    for v in [thread,*group[1:]]:
        c.execute('UPDATE ai_chat_threads SET message_count=(SELECT count(*) FROM ai_chat_messages WHERE thread_id=?) WHERE thread_id=?',
                  (v['thread_id'],v['thread_id']))
    # Preserve old navigation keys on duplicates. There is one current resolver per provider address.
    for i,vals in ext.items():
        if i in ids and len(vals)>1:
            plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'alias',k,i,'one_input_resolved',
                  encode(dict(selected=ids[i],legacy=[x['message_id'] for x in vals])))
    by_input={x['input']:x for x in g['turns']}
    paired_order=[i for i in order if status.get(i,{}).get('turn_id')]
    rank={i:n for n,i in enumerate(paired_order)}
    following=defaultdict(list)
    previous={}
    for i in paired_order:
        p=chosen[i]['parent']
        seen={i}
        while p in chosen and not status[p]['turn_id']:
            require(p not in seen,'cycle_in_turn_ancestry')
            seen.add(p)
            p=chosen[p]['parent']
        if p in status:
            require(p!=i,'turn_self_link')
            previous[i]=status[p]['turn_id']
            following[p].append(status[i]['turn_id'])
    for i in order:
        if i not in chosen:
            continue
        m=nodes[i]
        x=chosen[i]
        binding=status[i]
        turn=binding['turn_id']
        prior=existing.get(i)
        answer=[physical[j] for j in x['replies']] if binding['paired'] else []
        human=physical[i]
        output='\n'.join(z['content_text'] for z in answer)
        source_sha=m.get('sha') or shard['sha']
        if turn:
            evidence=dict(**binding,at=at,edition=eid,basis=x['basis'],completed=None,
                          disposition=x['disposition'],consumption=None)
            require(brain.upsert_ai_turn_and_card(c,thread,rank[i],human,answer,archive_binding=evidence)==turn,
                    'existing_turn_lost')
            nxt=following.get(i,[])
            c.execute('UPDATE ai_chat_turns SET previous_turn_id=?,next_turn_id=? WHERE turn_id=?',
                      (previous.get(i),nxt[0] if len(nxt)==1 else None,turn))
        if prior:
            plain(c,'contribution_occurrence_history',prior['event_key'],opaque('revision'),at,encode(prior))
        word_eligible=x['state']=='text' and x['eligible']
        item=dict(event_key=binding['occurrence'],platform='chatgpt',origin='openai_export',
                  thread_ref=k,input_ref=i,original_time=x['sent'],source_digest=source_sha,
                  prompt_digest=skills.checksum(m['body']),response_digest=skills.checksum(output),
                  message_id=ids[i],turn_id=turn,disposition=x['disposition'],provenance='archive_projection',
                  prompt_words=cs.count_words(cs.authored_text(m['body'])) if word_eligible else None,
                  response_words=cs.count_words(output) if answer else None,
                  response_count=len(answer) if answer else None,is_complete=0,utc=at)
        put(c,'contribution_occurrences',item,'event_key')
        graph=by_input.get(i)
        details=dict(selection=x,graph=graph,reply_messages=[z['message_id'] for z in answer],
                     output_profile='selected_visible',prior_event=prior['event_key'] if prior else None,
                     source_sha=source_sha,knowledge='export_bounded')
        plain(c,'chatgpt_archive_inputs',binding['projection'],eid,k,i,tid,ids[i],binding['occurrence'],binding['anchor_id'],
              turn,x['sent'],None,x['parent'],x['active'],x['eligible'],x['disposition'],binding['paired'],x['basis'],encode(details))
        if x['eligible']:
            plain(c,'chatgpt_input_fts',binding['projection'],thread['title'],m['body'],output)
        if x['change']=='retained_off_projection':
            plain(c,'chatgpt_archive_findings',opaque('finding'),eid,'prior_pair',k,i,'previous_projection_only',
                  encode(dict(previous=x['earlier'],basis=x['basis'])))
    plain(c,'chatgpt_archive_threads',entry['id'],eid,k,tid,entry['receipt'],g['offset'],g['head'],
          encode([v['thread_id'] for v in group]),entry['hash'],len(chosen))

def index_turns(c):
    c.execute("DELETE FROM ai_turn_fts WHERE "+affected('ai_turn_fts'))
    for row in c.execute("""SELECT t.turn_id,h.title,t.user_text,t.model_response_summary,t.turn_type,
                          t.topic_labels_json,t.knowledge_labels_json,d.image_prompt FROM ai_chat_turns t
                          JOIN ai_chat_threads h USING(thread_id) JOIN hapa_turn_cards d USING(turn_id)
                          WHERE t.platform='chatgpt' ORDER BY t.turn_id"""):
        taxonomy=' '.join([row[4] or '', ' '.join(parse(row[5] or '[]')),
                          ' '.join(x.get('label','') if isinstance(x,dict) else str(x) for x in parse(row[6] or '[]'))])
        plain(c,'ai_turn_fts',*row[:4],taxonomy,row[7])


def auxiliary(c,ed,obs):
    for kind in ('group','codex'):
        for entry,g in records(obs,kind):
            for m in g['messages']:
                extra=dict(message=m,position=g['offset'],reason=g['reason'],account_member=g['account_member'])
                plain(c,'chatgpt_archive_auxiliary',opaque('observation'),ed,kind,g['thread'],m['id'],
                      entry['receipt'],m['role'],0,encode(extra))


def stage(home,stop_after=None):
    start=monotonic()
    deadline=start+5400
    with lock(home),original(home) as (inv,z,source,ed),closing(private_restore(home)) as c, \
         closing(connection(home/'observations.sqlite',readonly=True)) as obs:
        guard(home,deadline)
        data,meta=packet_data(home)
        with c:
            reg=initialize(c,home,inv,source,ed,meta,data)
        eid=ed['id']
        accepted={r[0] for r in c.execute('SELECT native_thread FROM chatgpt_archive_threads WHERE edition=?',(eid,))}
        aliases=index_old(c)
        previous=defaultdict(dict)
        for r in c.execute("SELECT * FROM contribution_occurrences WHERE platform='chatgpt'"):
            group=previous[r['thread_ref']]
            require(r['input_ref'] not in group,'previous_repeated_occurrence')
            group[r['input_ref']]=dict(r)
        hist=defaultdict(dict)
        for k,i,x in data['history']:
            hist[k][i]=x
        seen=set()
        generation=reg['state']=='prepared'
        for entry,g in records(obs):
            k=g['thread']
            seen.add(k)
            if k in accepted:
                done=c.execute('SELECT graph_hash FROM chatgpt_archive_threads WHERE edition=? AND native_thread=?',(eid,k)).fetchone()
                require(done[0]==entry['hash'],'changed_graph')
                continue
            require(not generation,'prepared_thread_missing')
            guard(home,deadline)
            shard=inv.execute('SELECT * FROM member WHERE receipt=?',(entry['receipt'],)).fetchone()
            with c:
                prepare_thread(c,entry,g,shard,reg,hist[k],data['selections'].get(k,{}),aliases,previous[k],source,len(seen))
            if len(seen)%100==0:
                print(encode(dict(verified_stage_threads=len(seen),elapsed=round(monotonic()-start,1))),flush=True)
            if stop_after and len(seen)>=stop_after:
                return dict(stage='checkpoint',committed=len(seen))
        require(accepted<=seen and set(aliases)<=seen and set(previous)<=seen and set(data['selections'])<=seen,
                'owner_threads_unaccounted')
        if not generation:
            guard(home,deadline)
            with c:
                # Normalize only newly staged pointer labels from earlier checkpoints.
                c.execute("""UPDATE ai_chat_assets SET media_type=replace(media_type,'_asset_pointer','')
                    WHERE media_type IN ('audio_asset_pointer','image_asset_pointer')
                    AND created_at=? AND asset_id IN
                    (SELECT asset_id FROM chatgpt_archive_assets WHERE edition=?)""",(reg['created'],eid))
                auxiliary(c,eid,obs)
                index_turns(c)
                c.execute("UPDATE chatgpt_archive_editions SET state='prepared' WHERE edition=?",(eid,))
        pins=stored_pin(c,eid)
        require(pins['chatgpt_archive_inputs'][0]==meta['summary']['inputs'] and
                pins['ai_chat_turns'][0]==pins['hapa_turn_cards'][0]==pins['ai_turn_fts'][0] and
                pins['chatgpt_archive_threads'][0]==len(seen),'stage_totals_disagree')
        require(c.execute('pragma wal_checkpoint(TRUNCATE)').fetchone()[0]==0,'stage_wal_pending')
        packet=dict(edition=eid,recipe=RECIPE,prior=parse(reg['baseline']),prepared=pins,
                    comparison=meta['sha'],root=digest(encode(pins)))
        write(home/'prepared.json',packet)
        return dict(stage='prepared',edition=eid,rows={k:v[0] for k,v in pins.items()},elapsed=round(monotonic()-start,1))


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--through',type=int)
    args=ap.parse_args()
    print(encode(stage(args.work,args.through)))
