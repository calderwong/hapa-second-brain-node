"""Provider-scoped operational Turn Skill mining over an installed owner generation.

The mixed-side operational rules describe reusable tasks. Personal evidence is
a separate, human-side index. Retain every issued key with its original meaning,
preserve source evidence and derive example counts from current memberships.
"""
from collections import Counter, defaultdict
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from time import monotonic
from urllib.parse import quote
import argparse
import json
import os
import sqlite3

import second_brain as brain
from chatgpt_archive import (GIB, MIB, connection, digest, encode, file_sha, guard, lock,
                             now, opaque, parse, require, write)
from chatgpt_owner import baseline, plain, put, rows_pin
from chatgpt_publish import owner_path, read

VERSION='turn-skill/installed-chatgpt-v1'
TURNS="SELECT turn_id FROM ai_chat_turns WHERE platform='chatgpt'"
WHERE={
 'skill_inventory':'1',
 'skill_evidence':"source_system='ai_chat_turns' AND json_extract(metadata_json,'$.platform')='chatgpt'",
 'turn_result_links':"result_type='hapa_turn_card' AND relation_type='turn_lineage_compressed_into_card' AND turn_id IN ("+TURNS+")",
 'turn_learning_links':"source_type='skill' AND relation_type='turn_lineage_skill_evidence' AND turn_id IN ("+TURNS+")",
 'turn_skill_clusters':'1',
 'turn_skill_examples':'1',
 'turn_skill_links':'1',
 'edges':"source_system='derived_turn_skill_examples'",
 'information_derivations':"""derived_target_type='turn_skill_cluster' AND relation_type IN
     ('turn_examples_grouped_into_skill','turn_skill_example_for_cluster','turn_card_example_for_cluster')""",
 'turn_skill_fts':'1',
}
RAW=('ai_chat_turns','ai_chat_messages','ai_chat_threads','contribution_occurrences','hapa_turn_cards')
DDL="""
CREATE TABLE IF NOT EXISTS chatgpt_turn_mining(
 run TEXT PRIMARY KEY, edition TEXT NOT NULL, recipe TEXT NOT NULL, generated TEXT NOT NULL,
 installed TEXT NOT NULL, summary TEXT NOT NULL, plan TEXT NOT NULL, UNIQUE(edition,recipe));
CREATE TABLE IF NOT EXISTS chatgpt_mining_revisions(
 revision TEXT PRIMARY KEY, run TEXT NOT NULL, relation TEXT NOT NULL, record_id TEXT NOT NULL,
 change_kind TEXT NOT NULL, earlier TEXT, after_hash TEXT, UNIQUE(run,relation,record_id));
"""


def fields(c,t):
    require(t in WHERE,'outside_mining_scope')
    return [r[1] for r in c.execute('PRAGMA table_info('+t+')')]


def load(c,t):
    key=fields(c,t)[0]
    out={}
    for r in c.execute('SELECT * FROM '+t+' WHERE '+WHERE[t]+' ORDER BY '+key):
        require(r[key] not in out,'duplicate_projection_key')
        out[r[key]]=dict(r)
    return out


def content(rows):
    h=sha256()
    for k in sorted(rows):
        h.update(encode(rows[k]).encode()+b'\n')
    return [len(rows),h.hexdigest()]


def retain_identity(old,record,field='created_at'):
    k=next(iter(record))
    if record[k] in old and field in record:
        record[field]=old[record[k]][field]
    return record


def resolver(rows,method):
    existing={method(r):k for k,r in rows.items()}
    require(len(existing)==len(rows),'ambiguous_prior_identity')
    def resolve(kind,*key):
        if key not in existing:
            existing[key]=opaque(kind)
        return existing[key]
    return resolve


def extract(db,old,eligible,at,run):
    inventory=old['skill_inventory']
    labels={r['label']:r for r in inventory.values()}
    require(len(labels)==len(inventory),'ambiguous_inventory_label')
    previous=old['skill_evidence']
    select=resolver(previous,lambda r:(r['skill_id'],parse(r['metadata_json'])['turn_id']))
    learn=old['turn_learning_links']
    learn_id=resolver(learn,lambda r:(r['turn_id'],r['source_id']))
    rows={}
    links={}
    by_turn=defaultdict(list)
    def accept(rule,row,signal,weight,text,metadata=None):
        skill=labels.get(rule['label'])
        require(skill and skill['skill_family']==rule['skill_family'],'unknown_registered_skill')
        sid=skill['skill_id']
        tid=metadata['turn_id']
        ident=select('skill_ev',sid,tid)
        require(ident not in rows,'repeated_skill_in_same_turn')
        evidence=brain.compact_excerpt(text,46)
        score=round(float(weight),4)
        hits=metadata['matched_terms']
        info=dict(metadata,turn_index=eligible[tid]['turn_index'],edition=run,
                  basis='mixed_side_operational_rule')
        record=dict(evidence_id=ident,skill_id=sid,label=rule['label'],item_id=None,chunk_id=None,
                    source_system='ai_chat_turns',medium='turn',artifact_path='/api/turns/'+quote(tid),
                    signal_type=signal,weight=score,evidence_text=evidence,metadata_json=encode(info),created_at=at)
        rows[ident]=retain_identity(previous,record)
        by_turn[tid].append(dict(skill_id=sid,label=skill['label'],skill_family=skill['skill_family'],
                                 weight=score,evidence_text=evidence,matched_terms=hits))
        lid=learn_id('turn_learn',tid,sid)
        rec=dict(link_id=lid,turn_id=tid,source_type='skill',source_id=sid,source_title=skill['label'],
                 source_system='skill_inventory',medium=skill['skill_family'],relation_type='turn_lineage_skill_evidence',
                 score=score,match_terms_json=encode(brain.split_match_terms(hits or [skill['label']])),
                 evidence_text=evidence,metadata_json=encode(dict(run_id=run,evidence_id=ident,mode='lightweight')),created_at=at)
        links[lid]=retain_identity(learn,rec)
    # Scan the complete admitted prompt. The owner summary and action hints
    # are context for operational routing, never promoted as a personal act.
    brain.mine_turn_skill_evidence(eligible.values(),accept)
    for values in by_turn.values():
        values.sort(key=lambda x:(-x['weight'],x['skill_id']))
    return rows,links,by_turn


def update_inventory(db,old,evidence,at):
    base=old['skill_inventory']
    active=defaultdict(list)
    for item in evidence.values():
        active[item['skill_id']].append(item)
    counts=defaultdict(Counter)
    paths=defaultdict(set)
    sources=defaultdict(set)
    pairs=defaultdict(set)
    # Only aggregate pre-existing measurements outside this provider.
    for sid,source,medium,n,weight,artifacts in db.execute("""
        SELECT skill_id,source_system,medium,count(*),sum(weight),
               count(DISTINCT CASE WHEN artifact_path<>'' AND source_system IN
                   ('hapa_wiki','hapa_artifacts','hapa_cards','hapa_song_library','ai_chat_turns')
                   THEN artifact_path END)
          FROM skill_evidence WHERE NOT ("""+WHERE['skill_evidence']+""" AND metadata_json IS NOT NULL)
          GROUP BY skill_id,source_system,medium"""):
        counts[sid].update(evidence=n,weight=weight,paths=artifacts)
        sources[sid].add(source)
        pairs[sid].add((source,medium))
    # The original profile counts distinct artifacts across source/medium
    # combinations as well. Group without moving any stored document bodies.
    other={r[0]:r[1] for r in db.execute("""SELECT skill_id,count(DISTINCT artifact_path)
         FROM skill_evidence WHERE source_system IN ('hapa_wiki','hapa_artifacts','hapa_cards','hapa_song_library','ai_chat_turns')
         AND artifact_path<>'' AND NOT ("""+WHERE['skill_evidence']+""" AND metadata_json IS NOT NULL)
         GROUP BY skill_id""")}
    out={}
    for sid,v in base.items():
        add=active[sid]
        if not add and not any(x['skill_id']==sid for x in old['skill_evidence'].values()):
            out[sid]=v
            continue
        n=counts[sid]['evidence']+len(add)
        if add:
            sources[sid].add('ai_chat_turns')
            pairs[sid].add(('ai_chat_turns','turn'))
        paths[sid].update(x['artifact_path'] for x in add)
        npaths=other.get(sid,0)+len(paths[sid])
        score=round(float(counts[sid]['weight'])+sum(x['weight'] for x in add),4)
        summary=(f"{v['label']} has {n:,} evidence records across {len(pairs[sid])} source and medium combinations, "
                 f"including {npaths:,} application or artifact paths.")
        row=dict(v,score=score,source_count=len(sources[sid]),artifact_count=npaths,evidence_count=n,
                 summary=summary,updated_at=at)
        exemplars=parse(row['exemplar_json'] or '[]')
        keep=[x for x in exemplars if x.get('source_system')!='ai_chat_turns']
        if len(keep)<len(exemplars):
            for x in sorted(add,key=lambda s:(-s['weight'],s['evidence_id']))[:len(exemplars)-len(keep)]:
                keep.append(dict(item_id=None,chunk_id=None,title=x['label'],source_system='ai_chat_turns',
                      medium='turn',artifact_path=x['artifact_path'],signal=x['signal_type'],evidence=x['evidence_text']))
            row['exemplar_json']=encode(keep)
        out[sid]=row
    return out


def result_links(cards,old,run,at):
    prior=old['turn_result_links']
    identity=resolver(prior,lambda x:(x['turn_id'],x['result_id']))
    rows={}
    for tid,r in cards.items():
        key=identity('turn_result',tid,r['card_id'])
        terms=['chatgpt',r['turn_type'],*parse(r['tags_json'] or '[]')[:6]]
        record=dict(link_id=key,turn_id=tid,result_type='hapa_turn_card',result_id=r['card_id'],result_title=r['title'],
              result_source_system='hapa_turn_cards',result_medium=r['card_type'],result_path='/api/turns/'+quote(tid),
              relation_type='turn_lineage_compressed_into_card',score=round(2.5+float(r['hapa_relevance_score'] or 0),4),
              match_terms_json=encode(brain.split_match_terms(terms)),evidence_text=brain.compact_excerpt(r['image_prompt'],64),
              metadata_json=encode(dict(mode='lightweight',run_id=run,eligible=bool(r['paired']))),created_at=at)
        rows[key]=retain_identity(prior,record)
    return rows


def retain_examples(old,card_titles):
    buckets={}
    examples=defaultdict(list)
    for ex in old['turn_skill_examples'].values():
        if ex['platform']=='chatgpt':
            continue
        key=ex['turn_skill_id']
        data=parse(ex['metadata_json'])
        parent=old['turn_skill_clusters'][key]
        b=buckets.setdefault(key,dict(turn_skill_id=key,source_skill_id=parent['source_skill_id'],
               skill_label=data['skill_label'],skill_family=parent['skill_family'],ask_action=parent['ask_action'],
               turn_ids=set(),card_ids=set(),platforms=Counter(),topics=Counter(),knowledge=Counter(),terms=Counter(),
               score=0.0,top_objectives=[]))
        require(ex['turn_id'] not in b['turn_ids'],'duplicate_retained_turn')
        b['turn_ids'].add(ex['turn_id'])
        if ex['card_id']:
            b['card_ids'].add(ex['card_id'])
        b['platforms'][ex['platform']]+=1
        b['topics'].update(data.get('topic_labels') or [])
        b['knowledge'].update(data.get('knowledge_labels') or [])
        b['score']+=ex['similarity_score']
        if len(b['top_objectives'])<10:
            b['top_objectives'].append(ex['ask_signature'])
        merged=dict(ex,**data)
        merged['card_title']=card_titles.get(ex['card_id']) or data.get('card_title')
        examples[key].append(merged)
    return buckets,examples


def groups(c,old,turns,cards,skills,at):
    groups=old['turn_skill_clusters']
    examples=old['turn_skill_examples']
    names={e['turn_skill_id']:parse(e['metadata_json'])['skill_label'] for e in examples.values()}
    cluster=resolver(groups,lambda r:(r['source_skill_id'] or brain.normalize(names.get(r['turn_skill_id'])
                     or r['label'].partition(': ')[-1]),r['ask_action']))
    example=resolver(examples,lambda r:(r['turn_skill_id'],r['turn_id']))
    def assign(kind,*parts):
        require(kind in ('turn_skill','turn_skill_example'),'unexpected_projection_kind')
        return (cluster if kind=='turn_skill' else example)(kind,*parts)
    cards_by_id={r[0]:r[1] for r in c.execute('SELECT card_id,title FROM hapa_turn_cards')}
    retained=retain_examples(old,cards_by_id)
    rows,projections,specs,_=brain.compile_turn_skill_examples(
        c,list(turns.values()),cards,skills,4,at,assign=assign,retained=retained)
    cc=fields(c,'turn_skill_clusters')
    ec=fields(c,'turn_skill_examples')
    clusters={}
    output={}
    for row in rows:
        r=retain_identity(groups,dict(zip(cc,row,strict=True)))
        clusters[r['turn_skill_id']]=r
    for row in projections:
        r=retain_identity(examples,dict(zip(ec,row,strict=True)))
        key=r['example_id']
        if r['platform']!='chatgpt':
            prev=examples[key]
            require(prev['turn_skill_id']==r['turn_skill_id'] and prev['turn_id']==r['turn_id'],
                    'unrelated_example_would_move')
            # Only a rank in a shared group can change.
            r=dict(prev,example_rank=r['example_rank'],example_role=r['example_role'])
        require(key not in output,'duplicate_generated_example')
        output[key]=r
    for key in groups.keys()-clusters.keys():
        r=groups[key]
        clusters[key]=dict(r,score=0.0,example_count=0,turn_count=0,card_count=0,repeated_ask_count=0,
             learning_notes='No active examples in this edition. Previous references remain in revision history.',
             topic_mix_json='[]',platform_mix_json='[]',knowledge_mix_json='[]',updated_at=at)
    return clusters,output,specs

def references(c,old,specs,at,run):
    by_label={r['label_norm']:dict(r) for r in c.execute('SELECT topic_id,label,label_norm FROM topics')}
    bodies={r['label_norm']:dict(r) for r in c.execute('SELECT body_id,label,label_norm,score,evidence_count FROM knowledge_bodies')}
    prior=old['turn_skill_links']
    edge_prior=old['edges']
    deriv_prior=old['information_derivations']
    route=resolver(prior,lambda r:(r['turn_skill_id'],r['target_type'],r['target_id'],r['relation_type']))
    edge=resolver(edge_prior,lambda r:(r['subject_id'],r['object_type'],r['object_id'],r['predicate']))
    derive=resolver(deriv_prior,lambda r:(r['derived_target_id'],r['source_target_type'],r['source_target_id'],r['relation_type']))
    links={}
    edges={}
    derivations={}
    actors=set(x['created_by_actor_id'] for x in deriv_prior.values())
    require(len(actors)==1,'ambiguous_derivation_owner')
    actor=actors.pop()
    def link(kind,target,label,relation,score,count,reason,meta=None,derived=None,quote_text=''):
        require(target and cid,'unresolved_route')
        lid=route('turn_skill_link',cid,kind,target,relation)
        eid=edge('edge',cid,kind,target,relation)
        value=round(float(score or 0),4)
        x=dict(link_id=lid,turn_skill_id=cid,target_type=kind,target_id=target,target_label=label,
               relation_type=relation,score=value,evidence_count=int(count),
               explanation=brain.compact_excerpt(reason,56),metadata_json=encode(meta or {}),created_at=at)
        links[lid]=retain_identity(prior,x)
        y=dict(edge_id=eid,subject_type='turn_skill',subject_id=cid,predicate=relation,object_type=kind,object_id=target,
               weight=min(1.0,max(.05,value/150.0)),source_system='derived_turn_skill_examples',evidence=reason,created_at=at)
        edges[eid]=retain_identity(edge_prior,y)
        if derived:
            did=derive('derivation',cid,kind,target,derived)
            d=dict(derivation_id=did,source_target_type=kind,source_target_id=target,
                   derived_target_type='turn_skill_cluster',derived_target_id=cid,relation_type=derived,
                   created_by_actor_id=actor,run_id=run,summary=brain.compact_excerpt(reason,46),
                   evidence_text=brain.compact_excerpt(quote_text,48),metadata_json=encode(meta or {}),created_at=at)
            derivations[did]=retain_identity(deriv_prior,d)
    for cid,b,examples,nodes,agents,topics,knowledge in specs:
        name=b['skill_label']
        if b['source_skill_id']:
            link('skill',b['source_skill_id'],name,'turn_cluster_derives_operational_skill',b['score'],len(examples),
                 f"{len(examples):,} examples of {name} for {brain.turn_skill_action_phrase(b['ask_action'])}.",
                 dict(turn_count=len(b['turn_ids']),card_count=len(b['card_ids'])),
                 'turn_examples_grouped_into_skill',', '.join(x for x in b['top_objectives'] if x))
        for rank,ex in enumerate(examples[:18],1):
            weight=max(.1,ex['similarity_score'])
            link('ai_turn',ex['turn_id'],ex['ask_signature'],'skill_example_turn',weight,1,
                 f"Turn example for {name}.",dict(rank=rank,platform=ex['platform'],card_id=ex['card_id']),
                 'turn_skill_example_for_cluster',ex['evidence_text'])
            if ex['card_id']:
                link('hapa_turn_card',ex['card_id'],ex.get('card_title') or ex['card_id'],'skill_example_card',
                     weight,1,f"Turn card for {name}.",dict(rank=rank,turn_id=ex['turn_id']),
                     'turn_card_example_for_cluster',ex['card_title'])
        for node in nodes:
            link('node_skill',node['node_skill_id'],node['label'],'agent_node_sync_route',
                 node['link_score'] or node['score'],node['evidence_count'] or 1,node['explanation'] or name,
                 dict(node_id=node['node_id'],node_label=node['node_label'],mode=node['mode']))
        for agent in agents:
            link('agent',agent['agent_id'],agent['label'],'agent_assignment_route',agent['score'],
                 agent['evidence_count'] or 1,agent['evidence_text'] or name,dict(agent_kind=agent['agent_kind']))
        for label in topics:
            topic=by_label.get(brain.normalize(label))
            if topic:
                link('topic',topic['topic_id'],label,'turn_skill_topic_route',b['topics'][label],b['topics'][label],
                     f'{label} occurs in examples of {name}.')
        for label in knowledge:
            body=bodies.get(brain.normalize(label))
            if body:
                link('knowledge_body',body['body_id'],body['label'],'turn_skill_knowledge_route',
                     body['score'] or b['knowledge'][label],body['evidence_count'] or b['knowledge'][label],
                     f'{label} is linked to {name}.')
    return links,edges,derivations


def search_rows(clusters):
    return {k:dict(turn_skill_id=k,label=r['label'],ask_pattern=r['ask_pattern'],response_pattern=r['response_pattern'],
             bruce_lee_compression=r['bruce_lee_compression'],
             usage_notes=' '.join([r['example_reference_note'] or '',r['learning_notes'] or '']),
             prompt_text=' '.join([r['image_prompt'] or '',r['video_prompt'] or ''])) for k,r in clusters.items()}


def admission(home,c):
    verified=read(home/'installed-readback.json')
    ed=verified['edition']
    require(c.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',(ed,)).fetchone()[0]
            ==verified['root'],'different_installed_archive')
    before=read(home/'prepared.json')
    current=baseline(c)
    require(all(current[k]==before['prepared'][k] for k in RAW),'owner_projection_changed')
    return verified


def check_plan(new,old,scope,eligible,report):
    group=defaultdict(list)
    coverage=set()
    ranked=Counter()
    for key,x in new['turn_skill_examples'].items():
        if x['platform']=='chatgpt':
            require(x['turn_id'] in eligible and x['card_id']==scope[x['turn_id']]['card_id'],'wrong_card')
            coverage.add(x['turn_id'])
        else:
            require(key in old['turn_skill_examples'] and all(x[k]==v for k,v in old['turn_skill_examples'][key].items()
                   if k not in ('example_rank','example_role')),'foreign_membership_changed')
        group[x['turn_skill_id']].append(x)
        ranked[x['platform']]+=1
    require(coverage==eligible.keys(),'missing_mined_input')
    for key,x in old['turn_skill_examples'].items():
        require(x['platform']=='chatgpt' or key in new['turn_skill_examples'],'foreign_example_dropped')
    for cid,row in new['turn_skill_clusters'].items():
        examples=group[cid]
        require(len({r['turn_id'] for r in examples})==len(examples)==row['turn_count']==row['example_count']
                and len({r['card_id'] for r in examples if r['card_id']})==row['card_count']
                and sorted(r['example_rank'] for r in examples)==list(range(1,len(examples)+1)) and
                sum(x['turns'] for x in parse(row['platform_mix_json']))==len(examples),'dishonest_cluster_counts')
    require(new['turn_skill_clusters'].keys()==new['turn_skill_fts'].keys(),'skill_search_coverage')
    require(len(new['turn_result_links'])==len(scope),'missing_turn_result')
    for x in new['turn_learning_links'].values():
        evidence=new['skill_evidence'][parse(x['metadata_json'])['evidence_id']]
        require(parse(evidence['metadata_json'])['turn_id']==x['turn_id'] and evidence['skill_id']==x['source_id'],
                'unresolved_evidence')
    require(len(new['skill_evidence'])==len(new['turn_learning_links']),'partial_learning_links')
    old_counts=Counter(x['turn_skill_id'] for x in old['turn_skill_examples'].values())
    report.update(chatgpt_examples=ranked['chatgpt'],chatgpt_turns=len(coverage),all_examples=sum(ranked.values()),
         active_clusters=sum(r['turn_count']>0 for r in new['turn_skill_clusters'].values()),
         older_count_disagreements=sum(r['example_count']!=old_counts[cid] for cid,r in old['turn_skill_clusters'].items()),
         linked_results=len(scope),turn_evidence=len(new['skill_evidence']),
         operational_skills=len({x['skill_id'] for x in new['skill_evidence'].values()}),
         routes=dict(Counter(x['target_type'] for x in new['turn_skill_links'].values())),
         retained_nonchat_examples=sum(n for k,n in ranked.items() if k!='chatgpt'))


def calculate(c,home,verified):
    ed=verified['edition']
    at=now()
    run=opaque('mining')
    report=dict(edition=ed,run=run,generated=at,recipe=VERSION)
    old={t:load(c,t) for t in WHERE}
    print(encode(dict(stage='identified',counts={k:len(v) for k,v in old.items()})),flush=True)
    scope={r['turn_id']:dict(r) for r in c.execute("""SELECT card.*,t.turn_type,t.hapa_relevance_score,i.paired
        FROM chatgpt_current_inputs i JOIN hapa_turn_cards card USING(turn_id)
        JOIN ai_chat_turns t USING(turn_id) WHERE i.edition=?""",(ed,))}
    eligible={r['turn_id']:dict(r) for r in c.execute("""SELECT t.*,h.title AS thread_title
          FROM chatgpt_current_inputs i JOIN ai_chat_turns t USING(turn_id)
          JOIN ai_chat_threads h ON t.thread_id=h.thread_id
          WHERE i.edition=? AND i.eligible=1 AND i.paired=1 AND i.disposition IN ('input','answer')
          ORDER BY t.turn_started_at,t.thread_id,t.turn_index""",(ed,))}
    require(len(eligible)==verified['checked']['paired_text'] and len(scope)==verified['checked']['owner_turns'],
            'wrong_eligible_set')
    new={}
    new['turn_result_links']=result_links(scope,old,run,at)
    new['skill_evidence'],new['turn_learning_links'],rules=extract(c,old,eligible,at,run)
    print(encode(dict(stage='classified',rules=len(rules),evidence=len(new['skill_evidence']))),flush=True)
    new['skill_inventory']=update_inventory(c,old,new['skill_evidence'],at)
    clusters,rows,spec=groups(c,old,eligible,scope,rules,at)
    new['turn_skill_clusters']=clusters
    new['turn_skill_examples']=rows
    new['turn_skill_links'],new['edges'],new['information_derivations']=references(c,old,spec,at,run)
    new['turn_skill_fts']=search_rows(clusters)
    check_plan(new,old,scope,eligible,report)
    report['tables']={}
    for t,values in new.items():
        cols=fields(c,t)
        require(all(r.keys()==set(cols) and r[cols[0]]==k for k,r in values.items()),'invalid_mining_schema_'+t)
        a,b=old[t],new[t]
        report['tables'][t]=dict(before=content(a),after=content(b),added=len(b.keys()-a.keys()),
           superseded=len(a.keys()-b.keys()),updated=sum(b[k]!=a[k] for k in a.keys()&b.keys()))
    return old,new,report

def plan(home,path,deadline):
    folder=home/'mining'
    require(not (folder/'plan.json').exists(),'use_sealed_mining_output')
    with closing(connection(path,readonly=True)) as db:
        db.execute('BEGIN')
        verified=admission(home,db)
        old,new,report=calculate(db,home,verified)
        guard(home,deadline)
    with closing(connection(folder/'changes.sqlite',cap=768*MIB)) as out:
        out.execute('''CREATE TABLE IF NOT EXISTS changes(relation TEXT NOT NULL, identifier TEXT NOT NULL,
          revision TEXT UNIQUE NOT NULL, before_hash TEXT, replacement TEXT, PRIMARY KEY(relation,identifier))''')
        require(out.execute('SELECT count(*) FROM changes').fetchone()[0]==0,'existing_staged_operations')
        with out:
            for table in WHERE:
                guard(home,deadline)
                left,right=old.pop(table),new.pop(table)
                edits=0
                for k in sorted(left.keys()|right.keys()):
                    x,y=left.get(k),right.get(k)
                    if x==y:
                        continue
                    plain(out,'changes',table,k,opaque('revision'),digest(encode(x)) if x else None,
                          encode(y) if y else None)
                    edits+=1
                counts=report['tables'][table]
                require(edits==sum(counts[n] for n in ('added','superseded','updated')),'patch_count')
    report['changes']=file_sha(folder/'changes.sqlite')
    report['generated_root']=verified['root']
    write(folder/'plan.json',report)
    return {k:v for k,v in report.items() if k!='tables'}


def verify_links(c,report):
    eid=report['edition']
    one=lambda query: c.execute(query).fetchone()[0]
    require(one("""SELECT count(*) FROM (SELECT g.turn_skill_id FROM turn_skill_clusters g
         LEFT JOIN turn_skill_examples e USING(turn_skill_id) GROUP BY g.turn_skill_id
         HAVING count(e.example_id)<>g.example_count OR count(DISTINCT e.turn_id)<>g.turn_count
          OR count(DISTINCT e.card_id)<>g.card_count OR count(DISTINCT e.example_rank)<>g.example_count)""")==0,
            'cluster_reference_integrity')
    require(one("""SELECT count(*) FROM turn_skill_examples e LEFT JOIN ai_chat_turns t USING(turn_id)
                   LEFT JOIN hapa_turn_cards d ON e.card_id=d.card_id AND d.turn_id=e.turn_id
                   WHERE t.turn_id IS NULL OR e.card_id IS NOT NULL AND d.card_id IS NULL""")==0,'dangling_skill_example')
    require(one("""SELECT count(*) FROM turn_skill_links l LEFT JOIN turn_skill_examples e
         ON e.turn_skill_id=l.turn_skill_id AND e.turn_id=l.target_id
         WHERE l.target_type='ai_turn' AND (e.example_id IS NULL OR e.example_rank<>json_extract(l.metadata_json,'$.rank'))""")==0,
            'dangling_ranked_turn')
    require(one("""SELECT count(*) FROM turn_skill_links l LEFT JOIN turn_skill_examples e
         ON e.turn_skill_id=l.turn_skill_id AND e.card_id=l.target_id WHERE l.target_type='hapa_turn_card'
         AND (e.example_id IS NULL OR e.example_rank<>json_extract(l.metadata_json,'$.rank'))""")==0,
            'dangling_ranked_card')
    require(one("""SELECT count(*) FROM turn_skill_links l LEFT JOIN edges e ON
         e.subject_id=l.turn_skill_id AND e.object_type=l.target_type AND e.object_id=l.target_id AND
         e.predicate=l.relation_type AND e.source_system='derived_turn_skill_examples' WHERE e.edge_id IS NULL""")==0,
            'missing_graph_route')
    for kind,table,pk in [('skill','skill_inventory','skill_id'),('agent','agent_profiles','agent_id'),
                          ('node_skill','hapa_node_skills','node_skill_id'),('topic','topics','topic_id'),
                          ('knowledge_body','knowledge_bodies','body_id')]:
        missing=c.execute(f"""SELECT count(*) FROM turn_skill_links l LEFT JOIN {table} a ON a.{pk}=l.target_id
              WHERE l.target_type=? AND a.{pk} IS NULL""",(kind,)).fetchone()[0]
        require(not missing,'unresolved_route_'+kind)
    require(one("""SELECT count(*) FROM chatgpt_current_inputs i
         LEFT JOIN (SELECT DISTINCT turn_id FROM turn_skill_examples WHERE platform='chatgpt') x USING(turn_id)
         WHERE (i.disposition IN ('input','answer') AND i.paired=1)<>(x.turn_id IS NOT NULL)""")==0,'eligibility_mismatch')
    require(one("""SELECT count(*) FROM chatgpt_current_inputs i JOIN turn_learning_links t USING(turn_id)
         LEFT JOIN skill_evidence s ON s.evidence_id=json_extract(t.metadata_json,'$.evidence_id')
         WHERE t.relation_type='turn_lineage_skill_evidence' AND
         (s.evidence_id IS NULL OR json_extract(s.metadata_json,'$.turn_id')<>i.turn_id OR s.skill_id<>t.source_id)""")==0,
             'learning_evidence_mismatch')
    require(one("""SELECT count(DISTINCT turn_id) FROM turn_skill_examples WHERE platform='chatgpt'""")==report['chatgpt_turns'],
             'chatgpt_examples_incomplete')
    return dict(edition=eid,active_clusters=report['active_clusters'],input_coverage=report['chatgpt_turns'],
                verified_routes=sum(report['routes'].values()),mismatched_clusters=0)


def validate_pins(c,report,when):
    for t in WHERE:
        require(report['tables'][t][when]==content(load(c,t)), 'different_'+when+'_'+t)


def change(c,out,table,report,deadline,home):
    key=fields(c,table)[0]
    columns=fields(c,table)
    previous=load(c,table)
    require(content(previous)==report['tables'][table]['before'], 'affected_projection_changed_'+table)
    chosen=0
    for r in out.execute('SELECT * FROM changes WHERE relation=? ORDER BY identifier',(table,)):
        if chosen%4096==0:
            guard(home,deadline)
        id_=r['identifier']
        old=previous.get(id_)
        prior=encode(old) if old else None
        require((digest(prior) if prior else None)==r['before_hash'],'changed_prior_record')
        fresh=parse(r['replacement']) if r['replacement'] is not None else None
        mode='superseded' if not fresh else 'updated' if old else 'added'
        plain(c,'chatgpt_mining_revisions',r['revision'],report['run'],table,id_,mode,prior,
              digest(r['replacement']) if fresh else None)
        if table=='turn_skill_fts':
            continue
        if fresh:
            require(set(fresh)==set(columns) and fresh[key]==id_,'unknown_column_in_projection')
            put(c,table,fresh,key if old else None)
        else:
            require(table not in ('skill_inventory','turn_skill_clusters','turn_result_links'), 'persistent_key_removal')
            require(old and (table!='turn_skill_examples' or old['platform']=='chatgpt'),'unrelated_removal')
            c.execute(f'DELETE FROM {table} WHERE {key}=?',(id_,))
        chosen+=1
    if table=='turn_skill_fts':
        c.execute('DELETE FROM turn_skill_fts')
        for row in search_rows(load(c,'turn_skill_clusters')).values():
            put(c,'turn_skill_fts',row)
    require(content(load(c,table))==report['tables'][table]['after'],'readback_'+table)


def apply(c,home,report,deadline):
    folder=home/'mining'
    require(c.in_transaction and report['recipe']==VERSION and file_sha(folder/'changes.sqlite')==report['changes'],
            'wrong_mining_edition')
    verified=admission(home,c)
    require(report['edition']==verified['edition'] and report['generated_root']==verified['root'],'wrong_source_generation')
    for sql in DDL.split(';'):
        if sql.strip():
            c.execute(sql)
    prior=c.execute('SELECT * FROM chatgpt_turn_mining WHERE edition=? AND recipe=?',(report['edition'],VERSION)).fetchone()
    require(prior is None,'reconcile_mining_receipt_first')
    with closing(connection(folder/'changes.sqlite',readonly=True)) as source:
        for table in WHERE:
            change(c,source,table,report,deadline,home)
    status=verify_links(c,report)
    plain(c,'chatgpt_turn_mining',report['run'],report['edition'],VERSION,report['generated'],now(),
          encode(report),digest(encode(report)))
    require(c.in_transaction,'implicit_commit')
    return status


def run(home,config,action):
    deadline=monotonic()+2400
    folder=home/'mining'
    folder.mkdir(mode=0o700,exist_ok=True)
    owner=owner_path(config)
    with lock(folder):
        guard(home,deadline)
        if action=='plan':
            return plan(home,owner,deadline)
        report=read(folder/'plan.json')
        if action=='verify':
            with closing(connection(owner,readonly=True)) as c:
                c.execute('BEGIN')
                admission(home,c)
                validate_pins(c,report,'after')
                require(c.execute('SELECT plan FROM chatgpt_turn_mining WHERE run=?',(report['run'],)).fetchone()[0]
                        ==digest(encode(report)),'wrong_receipt')
                result=verify_links(c,report)
                write(folder/'readback.json',dict(result,at=now()))
                return result
        test=action=='rehearse'
        candidate=home/'restored'/'owner.sqlite'
        require(candidate.resolve()==candidate and not candidate.samefile(owner),'unsafe_rehearsal')
        target=candidate if test else owner
        if not test:
            require(read(folder/'trial.json')['plan']==digest(encode(report)),'trial_not_current')
            require(read(home/'installed.json')['restore_digest']==file_sha(home/'rollback'/'before.sqlite'),
                    'unverified_recovery_point')
        with closing(sqlite3.connect(target.as_uri()+'?mode=rw',uri=True,timeout=4)) as c:
            c.row_factory=sqlite3.Row
            c.execute('pragma foreign_keys=on')
            c.execute('pragma trusted_schema=off')
            c.execute('pragma synchronous=FULL')
            c.execute('pragma temp_store=memory')
            c.execute('pragma cache_size=-196608')
            pages=(read(home/'rollback'/'point.json')['db'][0]+5*GIB)//c.execute('pragma page_size').fetchone()[0]
            c.execute('pragma max_page_count='+str(pages))
            if c.execute("SELECT 1 FROM sqlite_schema WHERE name='chatgpt_turn_mining'").fetchone():
                applied=c.execute('SELECT * FROM chatgpt_turn_mining WHERE run=?',(report['run'],)).fetchone()
                if applied:
                    require(not test and applied['plan']==digest(encode(report)),'prior_mining_mismatch')
                    return dict(already_installed=True,changes=0)
            c.execute('BEGIN IMMEDIATE')
            try:
                if test:
                    c.execute('UPDATE chatgpt_archive_editions SET state=state WHERE 0')
                    ed=c.execute('SELECT * FROM chatgpt_archive_editions').fetchone()
                    plain(c,'chatgpt_archive_heads',ed['account'],ed['edition'],report['generated_root'],now())
                result=apply(c,home,report,deadline)
                guard(home,deadline)
                wal=Path(str(target)+'-wal')
                require(not wal.exists() or wal.stat().st_size<6*GIB,'wal_capacity')
                if test:
                    c.rollback()
                else:
                    c.commit()
            except BaseException:
                c.rollback()
                raise
        if test:
            with closing(connection(candidate,readonly=True)) as c:
                validate_pins(c,report,'before')
                require(not c.execute('SELECT 1 FROM chatgpt_archive_heads').fetchone(),'rollback_not_clean')
        write(folder/('trial.json' if test else 'installed.json'),dict(result,plan=digest(encode(report)),at=now()))
        return result


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',required=True,type=Path)
    ap.add_argument('--config',required=True,type=Path)
    ap.add_argument('--action',required=True,choices=('plan','rehearse','install','verify'))
    a=ap.parse_args()
    os.umask(0o077)
    print(encode(run(a.work,a.config,a.action)))
