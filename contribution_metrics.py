"""Aggregate the private Second Brain evidence behind a Living Résumé.

This is a local reader. No network, exported messages, user IDs, attachment text,
conversation titles or inferred attribution from a generated label. Callers can
join turns in memory in the same private process. Machine-readable totals have
separate names for personal pairs, source activity and the whole owner archive.
"""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
import os
from pathlib import Path
import re

import second_brain as brain
from contribution_sources import atomic, authored_text, digest, prompt_class, ro

VISIBLE={'input','answer'}
LEGACY=('windsurf','notebooklm','grok')
SCORES=('exchanges','sentWords','replyWords','replyMessages')


def ym(ts):
    if not ts:
        return 'undated'
    try:
        return datetime.datetime.fromisoformat(ts.replace('Z','+00:00')).astimezone(
            datetime.timezone.utc).strftime('%Y-%m')
    except ValueError:
        return 'undated'


def evidence_index(c):
    if not c.execute("SELECT 1 FROM sqlite_master WHERE name='contribution_source_roles'").fetchone():
        return {}
    return {r[0]:(r[1],r[2]) for r in c.execute("""select o.event_key,a.classification,a.primary_thread
                 from contribution_source_roles a join contribution_occurrences o
                   using(event_key,prompt_digest,response_digest)
                 where a.rubric='primary-session-v1'""")}


def reviewed(row,index):
    if row['platform'] not in ('hermes','bionic'):
        return 'person',row['thread_ref']
    if row['event_key'] not in index:
        raise ValueError('run_source_roles')
    return index[row['event_key']]


def pairs(c):
    seen=set()
    index=evidence_index(c)
    for r in c.execute("""select o.event_key,o.platform,o.original_time,o.prompt_words,o.response_words,
               o.response_count,o.turn_id,o.thread_ref,o.is_complete,o.origin,o.disposition,
               t.platform as matched_platform, t.turn_started_at as saved_at
               from contribution_occurrences o left join ai_chat_turns t on t.turn_id=o.turn_id
               where o.disposition in ('input','answer') order by o.event_key"""):
        side,thread=reviewed(r,index)
        if side!='person':
            continue
        if not r['turn_id'] or r['platform']!=r['matched_platform'] or r['turn_id'] in seen:
            raise ValueError('missing_or_reused_turn')
        seen.add(r['turn_id'])
        yield dict(platform=r['platform'],turn=r['turn_id'],thread=thread,
              when=r['original_time'] or r['saved_at'],sent=r['prompt_words'],returned=r['response_words'],
              complete=r['is_complete'],n=r['response_count'],origin=r['origin'])
    for r in c.execute("""select t.platform,t.turn_id,t.thread_id,t.user_text,t.turn_started_at,
                           t.response_message_ids_json,t.assistant_message_id, m.content_type
        from ai_chat_turns t join ai_chat_messages m on t.user_message_id=m.message_id
        where m.role='user' and t.platform in ('notebooklm','windsurf','grok') order by t.turn_id"""):
        if r['turn_id'] in seen:
            raise ValueError('legacy_overlap')
        seen.add(r['turn_id'])
        ask=r['user_text'] or ''
        if prompt_class(ask) not in VISIBLE:
            continue
        ids=list(dict.fromkeys(json.loads(r['response_message_ids_json'] or '[]')+[r['assistant_message_id']]))
        # Some legacy primary responses include tools when there is no text reply.
        # Never credit those messages to the person or count a tool call as reading.
        replies={x[0]:x[1] for x in c.execute('''select message_id,content_text from ai_chat_messages
                     where role='assistant' and thread_id=? and message_id in ('''+
                  ','.join('?' for i in ids)+')',[r['thread_id']]+ids) if x[1] and x[1].strip()}
        words=brain.word_count('\n'.join(replies[i] for i in ids if i in replies))
        yield dict(platform=r['platform'],turn=r['turn_id'],thread=r['thread_id'],
                   when=(None if r['platform'] in ('notebooklm','windsurf') or r['content_type']=='grok_user_message'
                         else r['turn_started_at']),sent=brain.word_count(authored_text(ask)),
                   returned=words,complete=int(bool(words)),n=len(replies),origin='owner_export')


def sized(c):
    totals=collections.Counter()
    channels=collections.defaultdict(collections.Counter)
    months=collections.defaultdict(collections.Counter)
    threads=collections.defaultdict(set)
    per_year=collections.defaultdict(collections.Counter)
    times=[]
    accepted={}
    # An independently verified, visible response can consist entirely of
    # symbols. A word counter cannot establish whether a message exists.
    # Keep the historical fallback for sources with no visibility evidence.
    confirmed=set()
    if c.execute("SELECT 1 FROM sqlite_master WHERE type='view' AND name='chatgpt_current_inputs'").fetchone():
        confirmed={r[0] for r in c.execute("""SELECT i.turn_id FROM chatgpt_current_inputs i
            JOIN contribution_occurrences o ON o.event_key=i.occurrence AND i.turn_id=o.turn_id
            WHERE o.platform='chatgpt' AND i.paired=1 AND i.eligible=1 AND o.response_count>0
              AND o.response_words=0 AND o.disposition in ('input','answer')""")}
    for pair in pairs(c):
        label=pair['platform']
        stamp=pair['when']
        period=ym(stamp)
        slots=[totals,channels[label],months[period],per_year[period[:4] if period!='undated' else period]]
        if not pair['n'] or (not pair['returned'] and pair['turn'] not in confirmed):
            for slot in slots:
                slot.update(withoutReply=1,additionalSentWords=pair['sent'])
            continue
        if period!='undated':
            times.append(datetime.datetime.fromisoformat(stamp.replace('Z','+00:00')).astimezone(
                datetime.timezone.utc).isoformat())
        accepted[pair['turn']]=pair
        threads[label].add(pair['thread'])
        for slot in slots:
            slot.update(exchanges=1,sentWords=pair['sent'],replyWords=pair['returned'],
                        replyMessages=pair['n'],nonterminal=int(not pair['complete']),
                        partial=int(pair['origin'].endswith('_partial')))
    # Unpaired inputs are additional volume, not completed two-sided exchanges.
    index=evidence_index(c)
    for row in c.execute("""select event_key,thread_ref,platform,original_time,prompt_words,disposition from contribution_occurrences
                          where disposition in ('unanswered','active','mediaOnly','attachmentOrEmpty')"""):
        if row['disposition']=='unanswered' and reviewed(row,index)[0]!='person':
            continue
        label=row['platform']
        period=ym(row['original_time'])
        for slot in (totals,channels[label],months[period],per_year[period[:4] if period!='undated' else period]):
            if row['disposition']=='unanswered':
                slot.update(withoutReply=1,additionalSentWords=row['prompt_words'])
            elif row['disposition']=='active':
                slot.update(active=1)
            else:
                slot.update(mediaOrEmpty=1)
    for row in c.execute("""select m.platform,m.created_at_source,m.content_text,m.content_type from ai_chat_messages m
        where m.platform in ('notebooklm','windsurf','grok') and m.role='user'
        and not exists(select 1 from ai_chat_turns t where t.user_message_id=m.message_id)"""):
        if prompt_class(row['content_text'] or '') not in VISIBLE:
            continue
        period=('undated' if row['platform'] in ('notebooklm','windsurf') or row['content_type']=='grok_user_message'
                else ym(row['created_at_source']))
        for slot in (totals,channels[row['platform']],months[period],per_year[period[:4] if period!='undated' else period]):
            slot.update(withoutReply=1,additionalSentWords=brain.word_count(authored_text(row['content_text'])))
    for label,channel in channels.items():
        channel['threads']=len(threads[label])
    totals['threads']=sum(map(len,threads.values()))
    totals['exchangedWords']=totals['sentWords']+totals['replyWords']
    totals['dated']=len(times)
    totals['undated']=totals['exchanges']-len(times)
    if any(sum(j[k] for j in months.values())!=totals[k] or
           sum(j[k] for j in channels.values())!=totals[k] for k in SCORES):
        raise RuntimeError('breakdown_drift')
    return dict(first=min(times,default=None),latest=max(times,default=None),totals=totals,channels=dict(sorted(channels.items())),
                years=dict(sorted(per_year.items())),months=dict(sorted(months.items()))),accepted


def archive(c,accepted):
    n=collections.Counter()
    rest=collections.Counter()
    index=evidence_index(c)
    for r in c.execute("""select o.event_key,t.platform,t.turn_id,t.thread_id,t.user_text,t.assistant_text,
                        o.disposition from ai_chat_turns t left join contribution_occurrences o on o.turn_id=t.turn_id"""):
        n.update(exchanges=1,promptWords=brain.word_count(r['user_text']),
                 responseWords=brain.word_count(r['assistant_text']),
                 promptCharacters=len(r['user_text'] or ''),responseCharacters=len(r['assistant_text'] or ''))
        if r['turn_id'] not in accepted:
            role=index.get(r['event_key'],(None,None))[0]
            rest[role or r['disposition'] or r['platform']+'_other']+=1
    n['otherPairs']=sum(rest.values())
    n['turnCards']=c.execute('select count(*) from hapa_turn_cards').fetchone()[0]
    n['threadsWithTurns']=c.execute('select count(distinct thread_id) from ai_chat_turns').fetchone()[0]
    if n['otherPairs']+len(accepted)!=n['exchanges'] or n['exchanges']!=n['turnCards']:
        raise RuntimeError('archive_drift')
    n['knownThreads']=c.execute('select count(*) from ai_chat_threads').fetchone()[0]
    return dict(totals=n,other=rest)

def duration(v):
    if not isinstance(v,str):
        return None
    m=re.fullmatch(r'\s*(?:(\d+)h\s*)?(\d+)m( left)?\s*',v)
    if not m:
        return None
    return 60*int(m[1] or 0)+int(m[2]),bool(m[3])


def learning(c):
    """Count whole transcripts once per distinct watched item.

    The model is retained to make the previous edition intelligible. Never
    equate library size, full transcript size, or estimated exposure with a
    measurement of how many words a person actually consumed.
    """
    word_by_id=collections.Counter()
    chunks=collections.Counter()
    sources=collections.defaultdict(collections.Counter)
    text_metrics=brain.item_text_metric_cache(c)
    for row in c.execute("""select item_id,text from content_texts where text_type='transcript'
                        and source_system='youtube_transcriptapi'"""):
        word_by_id[row[0]]+=brain.word_count(row[1])
        chunks[row[0]]+=1
    if any(n!=1 for n in chunks.values()):
        raise ValueError('review_multiple_transcripts')
    seen=set()
    all_ids=set()
    total=collections.Counter()
    methods=collections.Counter()
    q="""select i.item_id,i.source_system,i.medium,i.kind,i.metadata_json,
                e.source_system channel,e.action,e.events, e.ingested
        from (select item_id,source_system,action,count(*) as events,max(created_at) ingested
              from exposures where action in ('watched','read','listened') group by 1,2,3) e
        join content_items i on i.item_id=e.item_id
        order by i.item_id,e.source_system,e.action"""
    latest={}
    for x in c.execute(q):
        r=dict(x)
        label=r['channel']
        item=r['item_id']
        b=sources[label]
        latest[label]=max(r['ingested'] or '',latest.get(label,''))
        b.update(events=r['events'],items=1)
        total['events']+=r['events']
        estimate=brain.estimate_content_consumption(r,text_metrics)
        est=estimate['content_words']
        if item in all_ids:
            b['modeledWordExposures']+=est*r['events']
            continue
        all_ids.add(item)
        methods['+'.join(estimate['estimate_method'])]+=1
        for bucket in (total,b):
            bucket.update(uniqueItems=1,estimatedItems=int(est>0),modeledWords=est,
                          modeledWordExposures=est*r['events'])
        if item in word_by_id:
            seen.add(item)
            for bucket in (total,b):
                bucket.update(transcriptItems=1,transcriptWords=word_by_id[item])
        elif not est:
            b['noModel']+=1
    total['archiveTranscripts']=len(word_by_id)
    total['archiveTranscriptWords']=sum(word_by_id.values())
    total['repeatEvents']=total['events']-total['uniqueItems']
    if len(seen)!=total['transcriptItems']:
        raise ValueError('duplicate_item')
    total['modeledWordExposures']=sum(int(s['modeledWordExposures']) for s in sources.values())
    for k,v in sources.items():
        v['importThrough']=latest[k][:10]
    return dict(totals=total,channels=dict(sorted(sources.items())),estimateMethods=methods)


def skill_graph(c,pairs_by_id):
    def one(s):
        return c.execute(s).fetchone()[0]
    def counts(t):
        return one('select count(*) from '+t)
    def linked(field,table,target):
        return len({r[1] for r in c.execute('select '+field+','+target+' from '+table+' where '+target+
                                          ' is not null') if r[0] in pairs_by_id and r[1]})
    result={
        'namedSkills':counts('skill_inventory'),
        'clusters':counts('turn_skill_clusters'),
        'clustersWithRepeat':one('select count(*) from turn_skill_clusters where turn_count>=2'),
        'examples':counts('turn_skill_examples'),
        'exampleTurns':one('select count(distinct turn_id) from turn_skill_examples'),
        'personalExampleTurns':linked('turn_id','turn_skill_examples','turn_id'),
        'personalClusters':linked('turn_id','turn_skill_examples','turn_skill_id'),
        'nodeSkills':counts('hapa_node_skills'),
        'nodesWithSkills':one('select count(distinct node_id) from hapa_node_skills'),
        'nodeSkillModes':dict(c.execute('select mode,count(*) from hapa_node_skills group by mode')),
        'wisdom':counts('turn_wisdom_cards'),
        'nodeRecords':counts('hapa_nodes'),
        'nodeTypes':dict(c.execute('select node_type,count(*) from hapa_nodes group by node_type')),
        'registrations':one('select count(distinct declared_node_id) from node_registration_revisions'),
        'registrationRevisions':counts('node_registration_revisions'),
        'capabilityBridges':counts('capability_bridge_connections'),
        'nodesOnPersonalBridges':linked('turn_id','capability_bridge_connections','node_id'),
        'personalTurnCards':linked('turn_id','hapa_turn_cards','card_id'),
        'turnResultLinks':counts('turn_result_links'),
        'turnLearningLinks':counts('turn_learning_links'),
        'resultTypes':dict(c.execute('select result_type,count(*) from turn_result_links group by result_type')),
        'indexedCards':one("select count(*) from content_items where source_system='hapa_cards'"),
        'cardTypes':dict(c.execute("select kind,count(*) from content_items where source_system='hapa_cards' group by kind")),
        'agents':counts('agent_profiles'),'harnesses':counts('harness_profiles'),
    }
    if result['personalTurnCards']!=len(pairs_by_id):
        raise ValueError('personal_card_gap')
    return result

def normalize_display(s):
    import unicodedata
    v=unicodedata.normalize('NFKD',s.casefold())
    v=''.join(i for i in v if not unicodedata.combining(i) and i not in "'’")
    return re.findall(r'[a-z0-9]+',v)


class Names:
    """Match only explicitly supplied identities. Longer phrases win in a collision."""
    def __init__(self, records):
        self.tree={}
        self.keys=set()
        for entry in records:
            target=entry['key']
            if target in self.keys:
                raise ValueError('duplicate_key')
            self.keys.add(target)
            for phrase in entry['phrases']:
                parts=normalize_display(phrase)
                if not parts or parts==['hapa']:
                    raise ValueError('insufficient_phrase')
                node=self.tree
                for word in parts:
                    node=node.setdefault(word,{})
                if '' in node and node['']!=target:
                    raise ValueError('ambiguous_phrase')
                node['']=target

    def match(self, s):
        tokens=normalize_display(s)
        idx=0
        found=set()
        while idx<len(tokens):
            cur=self.tree
            j=idx
            best=None
            while j<len(tokens) and tokens[j] in cur:
                cur=cur[tokens[j]]
                j+=1
                if '' in cur:
                    best=(cur[''],j)
            if best:
                found.add(best[0])
                idx=best[1]
            else:
                idx+=1
        return found


def appearances(c,accepted,records):
    """Private native references. Do not send this result to public readers."""
    names=Names(records)
    groups={target:dict(person=[],reply=[],context=[]) for target in names.keys}
    titles={}
    scanned=set()
    q="""select t.turn_id,t.thread_id,m.content_text,t.assistant_text,h.title from ai_chat_turns t
         join ai_chat_messages m on m.message_id=t.user_message_id join ai_chat_threads h on h.thread_id=t.thread_id
         order by t.turn_started_at,t.turn_id"""
    for r in c.execute(q):
        t=r[0]
        if t not in accepted:
            continue
        scanned.add(t)
        pair=accepted[t]
        prompt=names.match(authored_text(r[2] or ''))
        answer=names.match(r[3] or '')
        if r[1] not in titles:
            titles[r[1]]=names.match(r[4] or '')
        for key in prompt:
            groups[key]['person'].append(t)
        for key in answer-prompt:
            groups[key]['reply'].append(t)
        for key in titles[r[1]]-answer-prompt:
            groups[key]['context'].append(t)
    if len(scanned)!=len(accepted):
        raise ValueError('incomplete_search')
    return groups


def example_index(c,accepted):
    index=collections.defaultdict(set)
    for r in c.execute('select distinct turn_id,turn_skill_id from turn_skill_examples'):
        if r[0] in accepted:
            index[r[0]].add(r[1])
    return index


def appearance_digest(accepted,groups,examples):
    """Project-level counts, not a claim of causation, invention or publication."""
    result={}
    for key,g in groups.items():
        stats=collections.Counter()
        days=collections.defaultdict(list)
        dates=collections.Counter()
        skills=collections.Counter()
        threads=set()
        for kind,ids in g.items():
            if not set(ids)<=accepted.keys():
                raise ValueError('unexpected_turn')
            stats[kind]=len(ids)
            for t in ids:
                r=accepted[t]
                m=ym(r['when'])
                if m!='undated':
                    days[kind].append(datetime.datetime.fromisoformat(r['when'].replace('Z','+00:00'))
                                      .astimezone(datetime.timezone.utc).date().isoformat())
                if kind=='person':
                    dates[m]+=1
                    skills.update(examples.get(t,()))
                    threads.add((r['platform'],r['thread']))
        stats['linked']=sum(stats.values())
        stats['direct']=stats['person']+stats['reply']
        stats['personalThreads']=len(threads)
        result[key]=dict(counts=dict(stats),first={k:min(v) for k,v in days.items()},
                        last={k:max(v) for k,v in days.items()},byMonth=dict(sorted(dates.items())),
                        clusters=len(skills),leading=sorted(skills.items(),key=lambda i:(-i[1],i[0]))[:5])
    return result


def chronology(accepted):
    """Disjoint time and platform cells. Omit unknown dates from dated columns."""
    cells=collections.defaultdict(collections.Counter)
    for item in accepted.values():
        month=ym(item.get('when'))
        cells[(month,item['platform'])].update(exchanges=1,sentWords=item['sent'],replyWords=item['returned'])
    return [dict(month=m,platform=p,**cells[m,p]) for m,p in sorted(cells)]


def skill_detail(c,accepted):
    """Use the native associations. Overlapping skills never inflate turn totals."""
    totals=collections.Counter()
    distinct=collections.defaultdict(set)
    cards=collections.defaultdict(set)
    matched=collections.defaultdict(set)
    all_dates=collections.defaultdict(list)
    dates=collections.defaultdict(list)
    threads=collections.defaultdict(set)
    for key,tid,card,when in c.execute("""select e.turn_skill_id,e.turn_id,e.card_id,
            case when t.platform in ('notebooklm','windsurf','grok') then null else t.turn_started_at end
            from turn_skill_examples e join ai_chat_turns t on t.turn_id=e.turn_id"""):
        totals[key]+=1
        distinct[key].add(tid)
        if card:
            cards[key].add(card)
        for d,value in ((all_dates,when),(dates,(accepted.get(tid) or {}).get('when'))):
            if ym(value)!='undated':
                d[key].append(datetime.datetime.fromisoformat(value.replace('Z','+00:00'))
                              .astimezone(datetime.timezone.utc).date().isoformat())
        if tid in accepted:
            matched[key].add(tid)
            threads[key].add((accepted[tid]['platform'],accepted[tid]['thread']))
    found={}
    for row in c.execute("""select turn_skill_id,label,skill_family,ask_action,turn_count,
                           card_count,example_count,repeated_ask_count from turn_skill_clusters order by label"""):
        key,label,family,action,n,m,e,repeated=row
        if key in found or totals[key]!=e or len(distinct[key])!=n or len(cards[key])!=m:
            raise ValueError('skill_detail_count_mismatch')
        found[key]=dict(label=label,action=action,family=family.replace('_',' '),
                 turns=n,cards=m,examples=e,repeatedAsks=repeated,
                 firstSeen=min(all_dates[key],default=None),lastUpdated=max(all_dates[key],default=None),
                 personal=len(matched[key]),personalThreads=len(threads[key]),
                 firstPersonal=min(dates[key],default=None),lastPersonal=max(dates[key],default=None))
    if totals.keys()!=found.keys():
        raise ValueError('missing_skills')
    return found


def topic_detail(c,labels):
    """Shared evidence in the recorded watch, read and listen subset. Topics overlap."""
    if not labels or len(labels)>200 or len(set(labels))!=len(labels) or any(
           not isinstance(x,str) or not 1<=len(x)<=150 for x in labels):
        raise ValueError('invalid_topic_labels')
    topics=collections.defaultdict(set)
    args=','.join('?' for x in labels)
    for label,item in c.execute("""select lower(t.label),i.item_id from item_topics i join topics t using(topic_id)
                where lower(t.label) in ("""+args+""") and i.item_id in
                (select item_id from exposures where action in ('watched','read','listened'))""",labels):
        topics[label].add(item)
    transcripts={}
    for item,t in c.execute("""select item_id,text from content_texts
                    where text_type='transcript' and source_system='youtube_transcriptapi'"""):
        if item in transcripts:
            raise ValueError('duplicate_transcript')
        transcripts[item]=brain.word_count(t)
    evidence=collections.defaultdict(collections.Counter)
    eligible=set().union(*topics.values())
    for name,item,n in c.execute("""select s.label,e.item_id,count(*) from skill_evidence e
                     join skill_inventory s using(skill_id) where e.source_system in
                     ('reading','prime_video','youtube') group by e.skill_id,e.item_id"""):
        if item in eligible:
            evidence[name][item]+=n
    result=[]
    for label in labels:
        if label not in topics:
            raise ValueError('missing_topic_observations')
        items=topics[label]
        overlaps=[]
        for name,rows in evidence.items():
            shared=rows.keys() & items
            if shared:
                overlaps.append(dict(label=name,sharedItems=len(shared),evidenceCount=sum(rows[i] for i in shared)))
        covered=items & transcripts.keys()
        result.append(dict(label=label,items=len(items),transcriptItems=len(covered),
                   words=sum(transcripts[x] for x in covered) if covered else None,
                   skills=sorted(overlaps,key=lambda x:(-x['sharedItems'],-x['evidenceCount'],x['label']))[:3]))
    return result


def require_home(p):
    ensure=p.parent.resolve(strict=True)
    if ensure.stat().st_mode & 0o077 or p.is_symlink() or any((r/'.git').exists() for r in [ensure,*ensure.parents]):
        raise ValueError('private_output_must_be_outside_source_control')


def main():
    from contribution_derive import source_pin
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    p.add_argument('--names',type=Path)
    p.add_argument('--detail',action='store_true')
    p.add_argument('--topics',type=Path)
    p.add_argument('--join-refs',type=Path)
    args=p.parse_args()
    os.umask(0o077)
    require_home(args.output)
    with contextlib.closing(ro(args.db)) as c:
        c.execute('begin')
        pin=source_pin(c)
        readings={r[0] for r in c.execute('select stage from contribution_derivations where source=?',(pin,))}
        if not {'search','skills','routing','lineage','timeline','measures'}<=readings:
            raise ValueError('refresh_incomplete')
        stats,ids=sized(c)
        result=dict(schema='hapa.contribution-metrics/v1',asOf=brain.now_iso(),pin=pin,
                    conversations=stats,archive=archive(c,ids),learning=learning(c),skills=skill_graph(c,ids))
        if args.detail:
            result['cells']=chronology(ids)
            result['patterns']=skill_detail(c,ids)
        if args.topics:
            result['topics']=topic_detail(c,json.loads(args.topics.read_bytes()))
        if args.names:
            records=json.loads(args.names.read_bytes())
            refs=appearances(c,ids,records)
            result['mentions']=appearance_digest(ids,refs,example_index(c,ids))
            if args.join_refs:
                require_home(args.join_refs)
                atomic(args.join_refs,dict(pin=pin,groups=refs))
        atomic(args.output,result)
        print(json.dumps({'at':result['asOf'],'personal':stats['totals'],'archive':result['archive']['totals'],
                          'skills':result['skills'],'learning':result['learning']['totals']}))


if __name__=='__main__':
    main()
