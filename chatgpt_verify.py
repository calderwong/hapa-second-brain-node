"""Separate destination reader for the source archive and its owner projection.

This does not import the graph extractor or its selection functions. It walks up
from source nodes, rechecks byte framing, roles and ordered edges and separately
checks every eligible submission, earlier supplement, card and search linkage.
"""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from time import monotonic
import argparse
import json
import re
import sqlite3
import zipfile

import contribution_sources as cs
import second_brain as brain
from chatgpt_archive import connection, digest, encode, file_sha, guard, now, require, stamp, write

WHITE = frozenset(chr(i) for i in [*range(9,14),32,133,160,5760,*range(8192,8203),8232,8233,8239,8287,12288])


def profile(values):
    if not values:
        return None
    chunks=[s.encode('utf-8') for s in values]
    body=b'HAPA-EXACT-TEXT-PARTS-V1\0'+len(chunks).to_bytes(8,'big')
    body+=b''.join(len(s).to_bytes(8,'big')+s for s in chunks)
    count=0
    for text in values:
        was=False
        for ch in text:
            yes=ch not in WHITE
            if yes and not was:
                count+=1
            was=yes
    return dict(checksum=sha256(body).hexdigest(),words=count,bytes=sum(map(len,chunks)),
                characters=sum(map(len,values)),part_count=len(values))


def exact(actual,strings):
    tests=profile(strings)
    if tests is None:
        require(actual is None,'unmeasured_became_zero')
        return
    require(actual and all(actual[k]==v for k,v in tests.items()) and actual.get('tokens') is None,
            'destination_io_metric_disagreement')


def strings_for(m):
    if m['content']['content_type'] not in {'multimodal_text','text'}:
        return []
    out=[]
    for x in m['content']['parts']:
        if isinstance(x,str):
            out.append(x)
        elif x.get('content_type')=='audio_transcription':
            out.append(x['text'])
    return out


def iso(v):
    return datetime.fromtimestamp(v,timezone.utc).isoformat() if v is not None else None


def check_graph(t,location,receipt,expected,anchors,asset_refs,member_index,totals):
    k=t['id']
    require(k==t['conversation_id'],'different_conversation_field')
    grid=t['mapping']
    path=[]
    n=t['current_node']
    while n is not None:
        require(n not in path,'raw_head_cycle')
        path.append(n)
        n=grid[n]['parent']
    current=set(path)
    children=defaultdict(set)
    for mid,cell in grid.items():
        children[cell['parent']].add(mid)
    require(len(children[None])==1,'raw_multiple_roots')
    top=location[k]
    require(top['receipt']==receipt and top['head']==path[0],'wrong_thread_receipt')
    owner={}
    visible=set()
    deferred={}
    automatic=set()
    texts={}
    for i,cell in grid.items():
        m=cell['message']
        r=expected.pop((k,i))
        require(r['parent']==cell['parent'] and r['active']==(i in current) and r['receipt']==receipt,
                'wrong_destination_edge')
        props=json.loads(r['evidence'])
        require(set(props['children'])==children[i] and len(props['children'])==len(children[i]),'changed_children')
        if not m:
            require(r['message_id'] is None and r['role']=='root','changed_root')
            totals['roots']+=1
            continue
        totals['messages']+=1
        require(r['thread_id']==top['thread_id'] and r['external_message_id']==i==m['id'] and
                r['role']==r['saved_role']==m['author']['role'] and r['source_time']==iso(m['create_time'])
                and props['envelope']==digest(encode(m)), 'misbound_message')
        p=cell['parent']
        seen={i}
        while p is not None:
            require(p not in seen,'source_cycle')
            seen.add(p)
            x=grid[p]
            if x['message'] and x['message']['author']['role']=='user':
                break
            p=x['parent']
        owner[i]=p
        require(props['canonical_input']==p,'wrong_execution_ancestor')
        texts[i]=strings_for(m)
        exact(props.get('exact'),texts[i])
        raw='\n'.join(texts[i])
        require(r['content_text']==brain.scrub_sensitive_text(raw),'owner_visible_body_changed')
        if r['state']=='restricted':
            require(not r['content_text'],'restricted_content_in_current_projection')
        if m['author']['role']=='assistant' and raw.strip():
            visible.add(i)
            meta=m.get('metadata') or {}
            if meta.get('automation_title') or meta.get('is_async_task_result_message'):
                automatic.add(i)
                deferred[i]=meta.get('async_task_original_message_id')
        # Resolve originals independently by their exact identifier only.
        keys=set()
        queue=list(m['content'].get('parts',[])) if m['content']['content_type'] in ('text','multimodal_text') else []
        while queue:
            part=queue.pop()
            if isinstance(part,dict):
                if isinstance(part.get('asset_pointer'),str):
                    keys.add(part['asset_pointer'].split('://')[-1])
                queue.extend(part.values())
            elif isinstance(part,list):
                queue.extend(part)
        keys.update(x['id'] for x in (m.get('metadata') or {}).get('attachments') or [])
        saved=asset_refs.pop(r['message_id'],{})
        require(set(saved)==keys, 'asset_occurrence_disagreement')
        for key,q in saved.items():
            source=member_index.get(key+'.dat')
            detail=json.loads(q['evidence'])
            if source:
                require(q['receipt']==source['receipt'] and detail['sha']==source['sha'] and detail['size']==source['bytes'],
                        'wrong_asset_member')
            else:
                require(q['receipt'] is None and q['status']=='unresolved','asset_resolution_overclaim')
            totals['assets']+=1
    for i,cell in grid.items():
        if not cell['message'] or cell['message']['author']['role']!='user':
            continue
        totals['archive_inputs']+=1
        a=anchors[k,i]
        detail=json.loads(a['evidence'])
        x=detail['selection']
        gv=detail['graph']
        require(a['sent']==iso(cell['message']['create_time']) and a['completed'] is None and
                a['parent']==owner[i] and bool(a['active'])==(i in current),'input_timing_or_ancestry')
        candidates={j for j in owner if owner[j]==i and grid[j]['message']['author']['role']!='user'}
        # Independently stop at every leaf or at the next submission. A common
        # prefix cannot be counted a second time just because a branch splits.
        paths=set()
        for end in candidates|{i}:
            if children[end] and children[end]<=candidates:
                continue
            trail=[]
            cursor=end
            while cursor!=i:
                trail.append(cursor)
                cursor=grid[cursor]['parent']
            paths.add(tuple(reversed(trail)))
        require(paths==set(map(tuple,gv['paths'])) and len(paths)==len(gv['paths']), 'changed_attempts')
        chosen=None
        if i in current:
            chosen=tuple(x for x in reversed(path) if x in candidates)
        elif len(paths)==1:
            chosen=next(iter(paths))
        require(chosen is None and gv['selection'] is None or
                chosen is not None and tuple(gv['paths'][gv['selection']])==chosen,'branch_mismatch')
        ordinary=[j for j in chosen or () if j in visible and j not in automatic]
        require(ordinary==gv['replies'],'visible_member_mismatch')
        exact(gv['output'],[s for mid in ordinary for s in texts[mid]])
        selected=[j for j in chosen or () if j in visible and (j not in automatic or deferred.get(j)==i)]
        if not x['basis'].startswith('retained_'):
            require(selected==x['replies'],'reply_selection_disagreement')
        else:
            require(not selected and chosen is not None and len(paths)==1, 'unwarranted_supplement')
        totals['attempts']+=len(paths)
        totals['active_inputs']+=int(i in current)
        totals['linked_async']+=sum(j in automatic for j in selected)


def prior_sources(c,rows,anchors,receipts,counts):
    by_file=defaultdict(list)
    for key,r in rows.items():
        by_file[r['receipt']].append((key,r))
    for receipt,subset in by_file.items():
        info=receipts[receipt]
        raw=Path(info['locator']).read_bytes()
        require(info['kind']!='zip_member' and digest(raw)==info['sha'],'historical_source_drift')
        doc=json.loads(raw)
        for (k,i),r in subset:
            x=json.loads(r['evidence'])
            index,offset=x['locator']
            if info['kind']=='page':
                t=doc['response']['turns'][index]
                m=t['items'][offset]
                require(doc['response']['thread']['id']==k and t['id']==x['owner'] and m['type']=='agentMessage'
                        and m['id']==i and not m.get('truncated') and not t.get('nextItemCursor'),
                        'unsafe_connector_supplement')
                strings=[m['text']]
            else:
                graph=doc[index]
                require(graph['id']==k,'historical_cross_thread')
                node=graph['mapping'][offset]
                m=node['message']
                require(m['id']==i and m['author']['role']==r['role'],'prior_role_drift')
                strings=strings_for(m)
                p=node['parent']
                while p is not None:
                    u=graph['mapping'][p]
                    if u['message'] and u['message']['author']['role']=='user' and u['message']['content']['content_type'] in ('text','multimodal_text'):
                        break
                    p=u['parent']
                require(p==x['owner'],'prior_ancestry')
            require(x['envelope']==digest(encode(m)) and r['content_text']==brain.scrub_sensitive_text('\n'.join(strings)),
                    'historical_text_changed')
            exact(x['exact'],strings)
            if r['role']=='user':
                counts['prior_inputs']+=1
                require(anchors[k,i]['active'] is None and anchors[k,i]['sent']==iso(m['create_time']),
                        'prior_time_disagrees')
            else:
                counts['historical_outputs']+=1
        del doc


def auxiliary(c,eid,z,receipts,stats):
    for kind,name in [('group','group_chats.json'),('codex','codex.json')]:
        if name not in receipts:
            continue
        doc=json.loads(z.read(name))
        index={(g['id'],m['id']):m for g in (doc['chats'] if kind=='group' else doc)
               for m in g['messages' if kind=='group' else 'turns']}
        for r in c.execute('SELECT * FROM chatgpt_archive_auxiliary WHERE edition=? AND scope=?',(eid,kind)):
            m=index.pop((r['native_thread'],r['native_item']))
            evidence=json.loads(r['evidence'])['message']
            require(not r['eligible'] and r['receipt']==receipts[name]['receipt']
                    and r['reported_role']==m['role'] and evidence['envelope']==digest(encode(m)),
                    'auxiliary_scope_changed')
            if kind=='group':
                exact(evidence['exact'],[m['text']] if m.get('text') is not None else [])
                require(evidence['body']==brain.scrub_sensitive_text(m.get('text') or ''),'group_revision')
            stats[kind+'_entries']+=1
        require(not index,'missing_auxiliary')

def read_projections(c,eid,anchors,messages,counts):
    events={(r['thread_ref'],r['input_ref']):r for r in c.execute(
       "SELECT * FROM contribution_occurrences WHERE platform='chatgpt'")}
    turns={x['turn_id']:x for x in c.execute(
       """SELECT t.*,x.card_id,x.card_order FROM ai_chat_turns t LEFT JOIN hapa_turn_cards x ON t.turn_id=x.turn_id
          WHERE t.platform='chatgpt'""")}
    ids=set()
    search={x['projection']:x for x in c.execute(
        'SELECT * FROM chatgpt_input_fts WHERE projection IN (SELECT projection FROM chatgpt_archive_inputs WHERE edition=?)',(eid,))}
    search_turns={x['turn_id']:x for x in c.execute(
        """SELECT * FROM ai_turn_fts WHERE turn_id IN (SELECT turn_id FROM ai_chat_turns WHERE platform='chatgpt')""")}
    require(set(events)==set(anchors) and set(turns)==set(search_turns),'owner_projection_coverage')
    used=set()
    for key,a in anchors.items():
        event=events[key]
        m=messages[key]
        x=json.loads(a['evidence'])
        t=x['selection']
        require(m['message_id']==a['message_id']==event['message_id'] and
                a['thread_id']==m['thread_id'] and event['event_key']==a['occurrence'] and
                event['turn_id']==a['turn_id'] and event['original_time']==a['sent'] and
                event['disposition']==a['disposition'] and not event['is_complete'] and
                event['prompt_digest']==digest(' '.join(m['content_text'].split())), 'event_crosswalk')
        eligible=a['disposition'] in ('input','answer','unanswered','mediaOnly')
        ids_expected=[]
        body=[]
        if eligible:
            for i in t['replies']:
                r=messages[key[0],i]
                require(r['role']=='assistant' and r['state']=='text' and r['thread_id']==a['thread_id']
                        and r['message_id'] not in used and json.loads(r['evidence'])['owner']==key[1],
                        'duplicate_or_foreign_reply')
                ids_expected.append(r['message_id'])
                body.append(r['content_text'])
                used.add(r['message_id'])
        reply='\n'.join(body)
        require(x['reply_messages']==ids_expected and bool(a['eligible'])==eligible and
                bool(a['paired'])==bool(body) and event['response_count']==(len(body) or None)
                and event['response_digest']==digest(' '.join(reply.split())), 'owner_reply_mismatch')
        if eligible:
            f=search.pop(a['projection'])
            require(f['prompt']==m['content_text'] and f['response']==reply, 'full_text_search_projection')
            counts['skill_inputs']+=1
            if a['disposition']!='mediaOnly':
                require(m['content_text'].strip() and event['prompt_words']==cs.count_words(cs.authored_text(m['content_text'])),
                        'authored_text_measurement')
                counts['skill_text']+=1
                if body:
                    counts['paired_text']+=1
                    counts['prompt_words_paired']+=event['prompt_words']
                    counts['reply_words_paired']+=event['response_words']
                counts['prompt_words_all']+=event['prompt_words']
            else:
                counts['media_only']+=1
                counts['media_paired']+=int(bool(body))
        else:
            counts['not_eligible']+=1
        if a['turn_id']:
            trow=turns[a['turn_id']]
            require(trow['user_message_id']==a['message_id'] and trow['thread_id']==a['thread_id'] and trow['card_id']
                    and trow['turn_index']==trow['card_order'] and trow['turn_completed_at'] is None
                    and trow['turn_started_at']==a['sent'] and json.loads(trow['response_message_ids_json'])==ids_expected
                    and trow['user_text']==m['content_text'] and trow['assistant_text']==reply and
                    trow['assistant_message_id']==(ids_expected[0] if ids_expected else None) and
                    a['turn_id'] not in ids and search_turns[a['turn_id']]['user_text']==m['content_text'],
                    'card_or_turn_body_mismatch')
            ids.add(a['turn_id'])
            counts['legacy_turn_without_current_pair']+=int(not body)
        else:
            require(not body, 'missing_eligible_turn')
    require(not search and ids==set(turns),'unexpected_turn_or_search_input')
    counts['owner_turns']=len(turns)
    counts['distinct_reply_messages']=len(used)


def verify(home,database,level):
    start=monotonic()
    receipt=json.loads((home/'prepared.json').read_bytes())
    eid=receipt['edition']
    result=Counter()
    guard(home,start+3600)
    with closing(connection(database,readonly=True)) as c,closing(connection(home/'integrity.sqlite',readonly=True)) as inv:
        c.execute('BEGIN')
        header=c.execute('SELECT * FROM chatgpt_archive_editions WHERE edition=?',(eid,)).fetchone()
        require(header is not None and header['state']=='prepared','unsealed_generation')
        if level=='installed':
            require(c.execute('SELECT count(*) FROM chatgpt_current_inputs WHERE edition=?',(eid,)).fetchone()[0]
                    ==receipt['prepared']['chatgpt_archive_inputs'][0], 'no_current_projection')
        key=c.execute('SELECT * FROM ai_chat_sources WHERE source_id=?',(header['source_id'],)).fetchone()
        path=Path(key['path'])
        pinned=inv.execute('SELECT * FROM edition').fetchone()
        require(header['archive_digest']==key['file_sha256']==pinned['container'] and
                stamp(path)==json.loads(pinned['pin'])['stamp'], 'archive_custody_changed')
        all_receipts={r['receipt']:r for r in c.execute('SELECT * FROM chatgpt_archive_receipts WHERE edition=?',(eid,))}
        member_index={x['locator']:x for x in all_receipts.values() if x['kind']=='zip_member'}
        for r in inv.execute('SELECT * FROM member'):
            dest=member_index[r['name']]
            require((dest['sha'],dest['bytes'],dest['receipt'])==(r['sha'],r['size'],r['receipt']),
                    'different_container_member')
        threads={r['native_thread']:r for r in c.execute('SELECT * FROM chatgpt_archive_threads WHERE edition=?',(eid,))}
        nodes={(r['native_thread'],r['node']):r for r in c.execute("""SELECT n.*,m.content_text,m.external_message_id,
                 m.thread_id,m.role saved_role FROM chatgpt_archive_nodes n LEFT JOIN ai_chat_messages m ON n.message_id=m.message_id
                 WHERE n.edition=?""",(eid,))}
        expected=dict(nodes)
        anchors={(r['native_thread'],r['native_input']):r for r in c.execute(
                  'SELECT * FROM chatgpt_archive_inputs WHERE edition=?',(eid,))}
        require(anchors.keys()=={key for key,m in nodes.items() if m['role']=='user'},'user_set_diff')
        assets=defaultdict(dict)
        for r in c.execute('''SELECT a.*,m.message_id owner_message FROM chatgpt_archive_assets a
                      LEFT JOIN ai_chat_assets m USING(asset_id) WHERE a.edition=?''',(eid,)):
            require(r['owner_message']==r['message_id'],'asset_missing_owner')
            assets[r['message_id']][r['source_key']]=r
        seen=set()
        with zipfile.ZipFile(path) as z:
            names=z.namelist()
            require(len(names)==len(member_index) and set(names)==member_index.keys(),'member_set_difference')
            for name in sorted(n for n in names if re.fullmatch(r'conversations(-\d+)?\.json',n)):
                guard(home,start+3600)
                payload=z.read(name)
                r=member_index[name]
                require(digest(payload)==r['sha'],'shard_digest_changed')
                for index,g in enumerate(json.loads(payload)):
                    k=g['id']
                    require(k not in seen and threads[k]['position']==index,'thread_position_changed')
                    seen.add(k)
                    check_graph(g,threads,r['receipt'],expected,anchors,assets,member_index,result)
            auxiliary(c,eid,z,member_index,result)
        require(seen==set(threads) and not assets and stamp(path)==json.loads(pinned['pin'])['stamp'],
                'unplaced_owners')
        prior_sources(c,expected,anchors,all_receipts,result)
        read_projections(c,eid,anchors,nodes,result)
        for name in ('ai_chat_threads','ai_chat_messages','ai_chat_assets','ai_chat_turns','hapa_turn_cards'):
            require(not c.execute('pragma foreign_key_check('+name+')').fetchone(),'owner_fk_'+name)
        require(c.execute("SELECT 1 FROM chatgpt_input_fts WHERE chatgpt_input_fts MATCH 'the' LIMIT 1").fetchone()
                or not anchors, 'unavailable_input_fts')
        result.update(threads=len(seen),distinct_inputs=len(anchors),confirmed_members=len(names))
    proof=dict(reader='chatgpt-owner-reconstruction/1',level=level,verified=now(),edition=eid,root=receipt['root'],
               checked=result,seconds=round(monotonic()-start,2),provider_history_complete=None)
    write(home/(level+'-readback.json'),proof)
    return proof


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--db',type=Path,required=True)
    ap.add_argument('--level',choices=('restored','installed'),required=True)
    a=ap.parse_args()
    print(encode(verify(a.work,a.db,a.level)))
