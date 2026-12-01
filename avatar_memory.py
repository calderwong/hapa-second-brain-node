"""Owned/shared Avatar memory in the existing Second Brain database.

Trusted host CLI only. Does not hydrate models, read private agent notes, rewrite
Builder character layers, export remotely, launch processes or deliver subscribers.
"""
from datetime import datetime, timezone
import json
import os
import re
from pathlib import Path

from agent_memory import bounded_json
from character_memory import (CharacterError, Parser, canonical, database, digest,
                              exact, finite_json, hex_digest, load_request, sources, text, utc)

CONTRACT = 'hapa.avatar-memory/v1'
ACCESS = 'hapa.avatar-memory-access/v1'
NAMESPACES = 'avatar_memory_namespaces'
RECORDS = 'avatar_memory_records'
TYPES = {'observation','inference','preference','commitment','fictional_lore',
         'hard_canon','soft_canon','dispute','generated_proposal','correction'}
CHANGES = {'append','correct','supersede','dispute','tombstone','restore'}
MAX_INPUT = 262144
MAX_OUTPUT = 524288
GUARDS = {f'{table}_no_{verb}':f"CREATE TRIGGER {table}_no_{verb} BEFORE {verb.upper()} ON {table} BEGIN SELECT RAISE(ABORT,'append-only Avatar memory'); END"
          for table in (NAMESPACES,RECORDS) for verb in ('update','delete')}


def identifiers(values, field, maximum=128):
    if not isinstance(values,list) or len(values)>maximum or values!=sorted(set(values)):
        raise CharacterError('invalid_'+field)
    for value in values: text(value,field,180)
    return values


def access(path):
    return binding_check(bounded_json(path,32768,private=True))


def binding_check(b):
    exact(b,('contract','epoch','trust_domain_id','principal_id','human_principal_id',
             'acting_avatar_id','actor_instance_id','write_avatar_ids','canon_write_avatar_ids','private_read_avatar_ids',
             'excluded_namespace_ids','excluded_record_ids','view','producer','max_namespace_bytes'), 'avatar_binding')
    if b['contract']!=ACCESS: raise CharacterError('invalid_avatar_access_contract')
    for key in ('epoch','trust_domain_id','principal_id','human_principal_id','acting_avatar_id','actor_instance_id'):
        text(b[key],key,180)
    for key in ('write_avatar_ids','canon_write_avatar_ids','private_read_avatar_ids','excluded_namespace_ids','excluded_record_ids'):
        identifiers(b[key],key)
    if any(v not in b['write_avatar_ids'] for v in b['canon_write_avatar_ids']):raise CharacterError('canon_grant_requires_write_grant')
    exact(b['view'],('mode','project_id','match_id','role'),'view')
    if b['view']['mode'] not in ('author','participant'): raise CharacterError('invalid_view_mode')
    for key in ('project_id','match_id','role'):
        if b['view'][key] is not None: text(b['view'][key],key,180)
    if b['view']['mode']=='participant' and any(b['view'][k] is None for k in ('project_id','match_id','role')):
        raise CharacterError('participant_scope_required')
    exact(b['producer'],('origin','model_profile','worker','tool','harness','executor_node'),'producer')
    if b['producer']['origin'] not in ('live','human','imported','fixture'): raise CharacterError('invalid_origin')
    for field in ('model_profile','worker','tool','harness','executor_node'):
        value=b['producer'][field]
        if not isinstance(value,dict) or set(value) not in ({'id','revision'},{'status','reason'}):
            raise CharacterError('producer_reference_required')
        if 'id' in value:
            text(value['id'],field,180);text(value['revision'],field+'_revision',180)
        elif value['status'] not in ('unknown','not_applicable') or not text(value['reason'],field+'_reason',1000):
            raise CharacterError('producer_unknown_reason_required')
        if b['producer']['origin']=='live' and field in ('model_profile','worker','harness','executor_node') and 'id' not in value:
            raise CharacterError('live_producer_reference_required')
    if type(b['max_namespace_bytes']) is not int or not 4096<=b['max_namespace_bytes']<=67108864:
        raise CharacterError('invalid_namespace_budget')
    return b


def schema(con, initialize=False):
    found={r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)",(NAMESPACES,RECORDS))}
    if found and found!={NAMESPACES,RECORDS}: raise CharacterError('incomplete_avatar_schema')
    if not found:
        if not initialize:return False
        con.execute(f'CREATE TABLE {NAMESPACES}(namespace_id TEXT PRIMARY KEY,avatar_id TEXT NOT NULL,domain_id TEXT NOT NULL,record_json TEXT NOT NULL,UNIQUE(avatar_id,domain_id))')
        con.execute(f'''CREATE TABLE {RECORDS}(namespace_id TEXT NOT NULL,sequence INTEGER NOT NULL,operation_id TEXT NOT NULL,
          request_digest TEXT NOT NULL,record_id TEXT NOT NULL,change_type TEXT NOT NULL,visibility_json TEXT NOT NULL,
          record_json TEXT NOT NULL,stored_bytes INTEGER NOT NULL,
          PRIMARY KEY(namespace_id,sequence),UNIQUE(namespace_id,operation_id))''')
        con.execute(f'CREATE INDEX avatar_memory_record_head ON {RECORDS}(namespace_id,record_id,sequence)')
        for sql in GUARDS.values():con.execute(sql)
    guards={r[0]:r[1] for r in con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name IN (?,?)",(NAMESPACES,RECORDS))}
    for name,sql in GUARDS.items():
        if ' '.join((guards.get(name) or '').split()).rstrip(';')!=' '.join(sql.split()).rstrip(';'):
            raise CharacterError('avatar_history_guard_changed')
    return True


def namespace(con,namespace_id,b,write=False):
    text(namespace_id,'namespace_id',180)
    if namespace_id in b['excluded_namespace_ids']:raise CharacterError('namespace_access_denied')
    if not schema(con):raise CharacterError('namespace_not_found')
    row=con.execute(f'SELECT * FROM {NAMESPACES} WHERE namespace_id=? AND domain_id=?',(namespace_id,b['trust_domain_id'])).fetchone()
    if row is None:raise CharacterError('namespace_not_found')
    value=json.loads(row['record_json'])
    if (digest({k:v for k,v in value.items() if k!='digest'})!=value['digest'] or value['namespace_id']!=row['namespace_id']
            or value['owner_avatar_id']!=row['avatar_id'] or value['trust_domain_id']!=row['domain_id']):raise CharacterError('namespace_integrity_error')
    if write and (row['avatar_id'] not in b['write_avatar_ids'] or b['view']['mode']!='author' or b['excluded_record_ids']):
        raise CharacterError('owned_write_not_granted')
    return value


def record(con,row):
    value=json.loads(row['record_json'])
    if (digest({k:v for k,v in value.items() if k!='digest'})!=value['digest'] or
            any(value[k]!=row[k] for k in ('namespace_id','sequence','record_id','operation_id','request_digest','change_type')) or
            canonical(value['visibility'])!=row['visibility_json']):raise CharacterError('memory_integrity_error')
    prev=con.execute(f'SELECT record_json FROM {RECORDS} WHERE namespace_id=? AND sequence=?',(row['namespace_id'],row['sequence']-1)).fetchone()
    if (row['sequence']>1 and prev is None) or (json.loads(prev[0])['digest'] if prev else None)!=value['parent_digest']:
        raise CharacterError('memory_chain_error')
    return value


def head(con,ns):
    row=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? ORDER BY sequence DESC LIMIT 1',(ns,)).fetchone()
    value=record(con,row) if row else None
    return {'sequence':value['sequence'] if value else 0,'digest':value['digest'] if value else None}


def visibility(value):
    exact(value,('shared','excluded_avatar_ids','project_id','match_id','allowed_roles'),'visibility')
    if type(value['shared']) is not bool:raise CharacterError('explicit_visibility_required')
    identifiers(value['excluded_avatar_ids'],'excluded_avatar_ids');identifiers(value['allowed_roles'],'allowed_roles')
    for key in ('project_id','match_id'):
        if value[key] is not None:text(value[key],key,180)
    if value['allowed_roles'] and (value['project_id'] is None or value['match_id'] is None):raise CharacterError('role_scope_required')
    return value


def permitted(value,ns,b):
    if value['record_id'] in b['excluded_record_ids']:return False
    v=value['visibility']
    if b['acting_avatar_id'] in v['excluded_avatar_ids']:return False
    if not v['shared'] and ns['owner_avatar_id'] not in {b['acting_avatar_id'],*b['private_read_avatar_ids']}:return False
    view=b['view']
    if view['mode']=='participant':
        if v['project_id'] not in (None,view['project_id']) or v['match_id'] not in (None,view['match_id']):return False
        if v['allowed_roles'] and view['role'] not in v['allowed_roles']:return False
    return True


def readable(con,value,ns,b,seen=None,budget=None):
    """Recheck current source policy before releasing derived content.

    Related records are conservative same-namespace dependencies. Cross-namespace
    Avatar references must identify their contract and exact namespace; other
    owner references remain provenance, not a claim of checked remote access.
    Cycles and oversized dependency graphs fail closed.
    """
    seen=set() if seen is None else seen
    budget=[128] if budget is None else budget
    key=(ns['namespace_id'],value['record_id'])
    if key in seen or budget[0]<=0 or not permitted(value,ns,b):return False
    budget[0]-=1;seen=seen|{key}
    dependencies={(ns['namespace_id'],rid,None,None) for rid in value['related_records'] if rid!=value['record_id']}
    for ref in value['sources']:
        if ref.get('owner')=='hapa-second-brain' and ref.get('contract')==CONTRACT:
            target=ref.get('namespace_id')
            if not isinstance(target,str):return False
            if (target,ref['id'])!=key:
                revision=str(ref.get('revision',''))
                if not revision.isascii() or not revision.isdecimal() or len(revision)>18 or int(revision)<1:return False
                dependencies.add((target,ref['id'],int(revision),ref.get('digest')))
    for target,rid,revision,expected_digest in sorted(dependencies,key=lambda d:(d[0],d[1],d[2] or 0,d[3] or '')):
        try:source_ns=namespace(con,target,b)
        except CharacterError:return False
        row=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? ORDER BY sequence DESC LIMIT 1',(target,rid)).fetchone()
        if row is None:return False
        source=record(con,row)
        if source['change_type']=='tombstone' or not readable(con,source,source_ns,b,seen,budget):return False
        # A later public correction cannot declassify an earlier coaching-only
        # source embedded in a summary/deck/screenshot. Enforce both policies.
        if revision is None:
            # Legacy same-namespace related IDs pin the last source visible at
            # the derived record's creation sequence, rather than today's body.
            old=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? AND sequence<? ORDER BY sequence DESC LIMIT 1',(target,rid,value['sequence'])).fetchone()
        else:
            old=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? AND sequence=?',(target,rid,revision)).fetchone()
        if old is None:return False
        cited=record(con,old)
        if expected_digest is not None and cited['digest']!=expected_digest:return False
        if cited['change_type']=='tombstone':return False
        if cited['sequence']!=source['sequence'] and not readable(con,cited,source_ns,b,seen,budget):return False
    return True


def execute(con,command,r,b,apply=False):
    binding_check(b);finite_json(r)
    if not isinstance(r,dict):raise CharacterError('invalid_memory_request')
    # A trusted reader may attenuate an author binding for one request. Never
    # mutate the on-disk grant, widen an existing participant scope, or apply
    # this facility to a write. All direct and derived sources use this view.
    if 'participant_view' in r:
        if command not in ('mount','query','context','lookup','discover') or apply:
            raise CharacterError('participant_view_read_only')
        view=r['participant_view']
        narrowed={**b,'view':view}
        binding_check(narrowed)
        if view['mode']!='participant':raise CharacterError('participant_view_required')
        if b['view']['mode']=='participant' and view!=b['view']:
            raise CharacterError('participant_scope_cannot_change')
        result=execute(con,command,{k:v for k,v in r.items() if k!='participant_view'},narrowed,False)
        result['access_policy']={'epoch':b['epoch'],'digest':digest(narrowed),'base_digest':digest(b),'view':view}
        return result
    if command=='provision':
        exact(r,('namespace_id','avatar_id','operation_id','sources','reason'),'namespace_request')
        for key in ('namespace_id','avatar_id','operation_id'):text(r[key],key,180)
        sources(r['sources']);text(r['reason'],'reason',4000)
        if r['avatar_id'] not in b['write_avatar_ids'] or b['view']['mode']!='author' or r['namespace_id'] in b['excluded_namespace_ids']:
            raise CharacterError('namespace_provision_not_granted')
        request_digest=digest({'request':r,'principal_id':b['principal_id'],'trust_domain_id':b['trust_domain_id']})
        if schema(con):
            existing=con.execute(f'SELECT * FROM {NAMESPACES} WHERE namespace_id=? OR (avatar_id=? AND domain_id=?)',(r['namespace_id'],r['avatar_id'],b['trust_domain_id'])).fetchone()
            if existing:
                old=namespace(con,existing['namespace_id'],b,write=True)
                if old['request_digest']!=request_digest:raise CharacterError('namespace_identity_conflict')
                return {'ok':True,'contract':CONTRACT,'status':'already_provisioned','namespace':old}
        value={'namespace_id':r['namespace_id'],'owner_avatar_id':r['avatar_id'],'trust_domain_id':b['trust_domain_id'],
               'operation_id':r['operation_id'],'request_digest':request_digest,'sources':r['sources'],'reason':r['reason'],
               'created_at':datetime.now(timezone.utc).isoformat(),'recorded_by':b['principal_id'],
               'default_shared':True,'legacy_records_migrated':False}
        value['digest']=digest(value)
        if apply:
            schema(con,True);con.execute(f'INSERT INTO {NAMESPACES} VALUES(?,?,?,?)',(r['namespace_id'],r['avatar_id'],b['trust_domain_id'],canonical(value)))
            if namespace(con,r['namespace_id'],b,True)!=value:raise CharacterError('namespace_readback_failed')
        return {'ok':True,'contract':CONTRACT,'status':'provisioned' if apply else 'would_provision','namespace':value}
    if command=='discover':
        exact(r,('after','limit'),'discovery_request')
        if not isinstance(r['after'],str) or type(r['limit']) is not int or not 1<=r['limit']<=50:raise CharacterError('invalid_page')
        rows=con.execute(f'SELECT namespace_id FROM {NAMESPACES} WHERE domain_id=? AND namespace_id>? ORDER BY namespace_id LIMIT 51',(b['trust_domain_id'],r['after'])).fetchall() if schema(con) else []
        result=[];cursor=r['after']
        for row in rows[:r['limit']]:
            cursor=row[0]
            if cursor not in b['excluded_namespace_ids']:
                ns=namespace(con,cursor,b);result.append({k:ns[k] for k in ('namespace_id','owner_avatar_id','trust_domain_id','digest')})
        return {'ok':True,'contract':CONTRACT,'namespaces':result,'next_after':cursor if len(rows)>r['limit'] else None}
    ns=namespace(con,r.get('namespace_id'),b,write=command=='append')
    nid=ns['namespace_id']
    if command=='context':
        exact(r,('namespace_id','query','limit'),'context_request')
        text(r['query'],'query',8000)
        if type(r['limit']) is not int or not 1<=r['limit']<=50:raise CharacterError('invalid_page')
        rows=con.execute(f'''SELECT r.* FROM {RECORDS} r WHERE namespace_id=?
          AND sequence=(SELECT max(s.sequence) FROM {RECORDS} s WHERE s.namespace_id=r.namespace_id AND s.record_id=r.record_id)
          ORDER BY sequence LIMIT 2001''',(nid,)).fetchall()
        if len(rows)>2000:raise CharacterError('context_candidate_bound')
        terms={v for v in re.findall(r'[\w-]+',r['query'].casefold()) if len(v)>2 and v not in {'the','and','that','this','what','with','from','have','your','about','for','are','you'}}
        mandatory=[];ranked=[];query_text=r['query'].casefold()
        for row in rows:
            item=record(con,row)
            if item['change_type']=='tombstone' or not readable(con,item,ns,b):continue
            pointer=item['content'].get('legacy_pointer')
            if item['classification'] in ('hard_canon','commitment','correction') or pointer in ('/mind/personaAnchor','/mind/voiceGuide','/mind/weeklyJournalVoiceGuide'):
                mandatory.append(item);continue
            body=canonical(item['content']).casefold()
            # Length-normalized lexical evidence avoids a long omnibus journal
            # exhausting the transport budget ahead of concise relevant records.
            score=sum(min(body.count(term),8) for term in terms)/max(1,len(body)**0.5)
            # A named stable source reference outranks incidental query words.
            # Permission filtering already ran; a reference never grants access.
            refs=[item['record_id']]
            legacy=item['content'].get('legacy_value')
            if isinstance(legacy,dict):refs.append(legacy.get('id'))
            refs.append(item['content'].get('id'))
            reference=any(isinstance(ref,str) and len(ref)>=8 and
                          re.search(r'(?<![\w-])'+re.escape(ref.casefold())+r'(?![\w-])',query_text)
                          for ref in refs)
            if score or reference:ranked.append((bool(reference),score,item['sequence'],item))
        ranked.sort(key=lambda v:(-v[0],-v[1],-v[2],v[3]['record_id']))
        selected=[];used=len(canonical(mandatory).encode())
        if used>350000:raise CharacterError('mandatory_context_transport_overflow')
        for _,_,_,item in ranked[:r['limit']]:
            size=len(canonical(item).encode())
            if used+size>350000:continue
            selected.append(item);used+=size
        return {'ok':True,'contract':CONTRACT,'namespace':ns,'owner_revision':head(con,nid),
                'source_watermark':head(con,nid),'access_policy':{'epoch':b['epoch'],'digest':digest(b),'view':b['view']},
                'mandatory_records':mandatory,'records':selected,
                'omissions':{'eligible_unselected':len(ranked)-len(selected),'scope':'permitted current records only'},
                'selection_profile':'current-policy-then-exact-reference-and-lexical/v2','freshness':'transaction_snapshot',
                'canonical_owner':'hapa-second-brain','external_source_freshness':'not_revalidated; retained owner assertions'}
    if command in ('mount','query'):
        exact(r,('namespace_id','after_sequence','limit'),'read_request')
        if type(r['after_sequence']) is not int or r['after_sequence']<0 or type(r['limit']) is not int or not 1<=r['limit']<=50:raise CharacterError('invalid_page')
        # Query only current candidates. Authorization is checked before returning
        # bodies or performing ranking; hidden source text never reaches a model.
        rows=con.execute(f'''SELECT r.* FROM {RECORDS} r WHERE namespace_id=? AND sequence>?
          AND sequence=(SELECT max(s.sequence) FROM {RECORDS} s WHERE s.namespace_id=r.namespace_id AND s.record_id=r.record_id)
          ORDER BY sequence LIMIT ?''',(nid,r['after_sequence'],r['limit']+1)).fetchall()
        items=[];cursor=r['after_sequence'];omissions=0
        for row in rows[:r['limit']]:
            cursor=row['sequence'];item=record(con,row)
            if item['change_type']=='tombstone' or not readable(con,item,ns,b):omissions+=1;continue
            items.append(item)
        return {'ok':True,'contract':CONTRACT,'namespace':ns,'owner_revision':head(con,nid),'records':items,
                'source_watermark':head(con,nid),'access_policy':{'epoch':b['epoch'],'digest':digest(b),'view':b['view']},
                'next_after_sequence':cursor if len(rows)>r['limit'] else None,'omitted_candidates':omissions,
                'freshness':'transaction_snapshot','canonical_owner':'hapa-second-brain','author_is_owner':False}
    if command=='lookup':
        exact(r,('namespace_id','operation_id'),'lookup_request');text(r['operation_id'],'operation_id',180)
        row=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND operation_id=?',(nid,r['operation_id'])).fetchone()
        item=record(con,row) if row else None
        if item:
            latest=record(con,con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? ORDER BY sequence DESC LIMIT 1',(nid,item['record_id'])).fetchone())
            if latest['change_type']=='tombstone' or not readable(con,item,ns,b) or not readable(con,latest,ns,b):raise CharacterError('record_access_denied')
        return {'ok':True,'contract':CONTRACT,'status':'committed' if item else 'not_found','record':item}
    if command!='append':raise CharacterError('unknown_memory_command')
    exact(r,('namespace_id','operation_id','expected_sequence','expected_digest','record_id','change_type',
             'classification','content','sources','reason','related_records','visibility','occurred_at',
             'task_id','run_id','turn_id','parent_event_ids','about_entity_ids','for_principal_ids','claimed_author'), 'record_request')
    for key in ('operation_id','record_id'):text(r[key],key,180)
    text(r['reason'],'reason',4000);sources(r['sources']);visibility(r['visibility'])
    if r['classification'] not in TYPES or r['change_type'] not in CHANGES:raise CharacterError('invalid_memory_class')
    if r['classification']=='hard_canon' and ns['owner_avatar_id'] not in b['canon_write_avatar_ids']:
        raise CharacterError('canon_promotion_not_granted')
    if not isinstance(r['content'],dict) or len(canonical(r['content']).encode())>65536:raise CharacterError('memory_content_transport_limit')
    for field in ('parent_event_ids','about_entity_ids','for_principal_ids','related_records'):identifiers(r[field],field)
    for field in ('task_id','run_id','turn_id'):
        if r[field] is not None:text(r[field],field,180)
        elif b['producer']['origin']=='live':raise CharacterError('live_execution_lineage_required')
    if r['occurred_at'] is not None:utc(r['occurred_at'])
    elif b['producer']['origin'] in ('human','live'):raise CharacterError('live_occurrence_required')
    if b['producer']['origin'] in ('human','live','fixture') and r['claimed_author'] is not None:raise CharacterError('author_is_host_bound')
    if r['claimed_author'] is not None:
        exact(r['claimed_author'],('id','evidence'),'claimed_author');text(r['claimed_author']['id'],'claimed_author');text(r['claimed_author']['evidence'],'author_evidence',4000)
    if type(r['expected_sequence']) is not int or r['expected_sequence']<0:raise CharacterError('invalid_sequence')
    if r['expected_digest'] is not None:hex_digest(r['expected_digest'])
    request_digest=digest({'request':r,'binding':b})
    current=head(con,nid)
    prior=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND operation_id=?',(nid,r['operation_id'])).fetchone()
    if prior:
        value=record(con,prior)
        if value['request_digest']!=request_digest:raise CharacterError('operation_id_conflict')
        return {'ok':True,'contract':CONTRACT,'status':'already_committed','record':value,'head':current}
    if current!={'sequence':r['expected_sequence'],'digest':r['expected_digest']}:raise CharacterError('revision_conflict',current=current)
    oldrow=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? ORDER BY sequence DESC LIMIT 1',(nid,r['record_id'])).fetchone()
    old=record(con,oldrow) if oldrow else None
    if old and old['classification']=='hard_canon' and ns['owner_avatar_id'] not in b['canon_write_avatar_ids']:
        raise CharacterError('canon_change_not_granted')
    if (r['change_type'] in ('append','dispute'))==bool(old):raise CharacterError('record_change_requires_existing_target')
    if r['change_type']=='dispute' and (not r['related_records'] or r['classification']!='dispute'):raise CharacterError('dispute_requires_linked_separate_record')
    if old and r['record_id'] not in r['related_records']:raise CharacterError('explicit_correction_link_required')
    for related in r['related_records']:
        if not con.execute(f'SELECT 1 FROM {RECORDS} WHERE namespace_id=? AND record_id=?',(nid,related)).fetchone():raise CharacterError('related_record_not_found')
    if r['change_type']=='restore' and (not old or old['change_type']!='tombstone'):raise CharacterError('restore_requires_tombstone')
    if r['change_type']=='restore':
        previous=con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND record_id=? AND change_type!=? ORDER BY sequence DESC LIMIT 1',(nid,r['record_id'],'tombstone')).fetchone()
        restored=record(con,previous) if previous else None
        if not restored or any(r[k]!=restored[k] for k in ('content','classification','visibility')) or not any(
                s.get('owner')=='hapa-second-brain' and s.get('id')==r['record_id'] and s.get('revision')==str(restored['sequence']) and s.get('digest')==restored['digest'] for s in r['sources']):
            raise CharacterError('exact_restore_source_required')
    if old and old['change_type']=='tombstone' and r['change_type']!='restore':raise CharacterError('explicit_restore_required')
    if r['change_type']=='tombstone' and r['content']:raise CharacterError('tombstone_content_must_be_empty')
    value={**r,'sequence':current['sequence']+1,'parent_digest':current['digest'],'request_digest':request_digest,
           'owner_avatar_id':ns['owner_avatar_id'],'trust_domain_id':b['trust_domain_id'],
           'recorded_by':b['principal_id'],'human_principal_id':b['human_principal_id'],
           'acting_avatar_id':b['acting_avatar_id'],'actor_instance_id':b['actor_instance_id'],
           'authored_by':{'kind':'human' if b['producer']['origin']=='human' else 'avatar','id':b['human_principal_id'] if b['producer']['origin']=='human' else b['acting_avatar_id']} if b['producer']['origin']!='imported' else {'kind':'unknown','reason':'Original authorship not authenticated; see attributed claimed_author and sources'},
           'producer':b['producer'],'access_epoch':b['epoch'],'recorded_at':datetime.now(timezone.utc).isoformat(),
           'occurrence_evidence':{'status':'source_provided' if r['occurred_at'] is not None else 'unknown','reason':'Occurrence supplied by host source' if r['occurred_at'] is not None else 'Imported or fixture source has no authenticated occurrence timestamp'},
           'provenance_status':'host_authenticated_submission; imported claims remain attributed',
           'subscriber_acknowledgment':'not_dispatched'}
    value['digest']=digest(value)
    size=len(canonical(value).encode('utf-8'))+1024
    used=con.execute(f'SELECT coalesce(sum(stored_bytes),0) FROM {RECORDS} WHERE namespace_id=?',(nid,)).fetchone()[0]
    if used+size>b['max_namespace_bytes']:raise CharacterError('namespace_budget_exhausted')
    if apply:
        con.execute(f'INSERT INTO {RECORDS} VALUES(?,?,?,?,?,?,?,?,?)',(nid,value['sequence'],r['operation_id'],request_digest,r['record_id'],r['change_type'],canonical(r['visibility']),canonical(value),size))
        if record(con,con.execute(f'SELECT * FROM {RECORDS} WHERE namespace_id=? AND sequence=?',(nid,value['sequence'])).fetchone())!=value:raise CharacterError('memory_readback_failed')
    return {'ok':True,'contract':CONTRACT,'status':'committed' if apply else 'would_append','record':value,'head':{'sequence':value['sequence'],'digest':value['digest']}}


def run(command,request,binding,db,apply=False,output_limit=MAX_OUTPUT):
    if apply and command not in ('provision','append'):raise CharacterError('apply_only_for_writes')
    with database(db,apply=apply) as con:
        result=execute(con,command,request,binding,apply)
        if len((canonical(result)+'\n').encode('utf-8'))>output_limit:raise CharacterError('output_transport_limit')
        return result


def main(argv=None):
    try:
        parser=Parser(description=__doc__);parser.add_argument('command',choices=['capabilities','provision','append','lookup','discover','query','mount','context'])
        parser.add_argument('--access-file');parser.add_argument('--request',default='-')
        parser.add_argument('--db',default=os.environ.get('HAPA_SECOND_BRAIN_DB') or (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT'])/'live/hapa_second_brain.db') if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else str(Path(__file__).parent/'hapa_second_brain.db')))
        modes=parser.add_mutually_exclusive_group();modes.add_argument('--apply',action='store_true');modes.add_argument('--dry-run',action='store_true')
        args=parser.parse_args(argv)
        if args.command=='capabilities':result={'ok':True,'contract':CONTRACT,'owner':'hapa-second-brain','commands':['provision','append','lookup','discover','query','mount','context'],'default_shared_reads':True,'writes':'explicit owner grants','remote_export':False,'legacy_migration':'explicit source-backed imports only','subscriber_delivery':False}
        else:
            if not args.access_file:raise CharacterError('access_file_required')
            result=run(args.command,load_request(args.request,MAX_INPUT),access(args.access_file),args.db,args.apply)
        print(canonical(result));return 0
    except Exception as error:
        code=error.code if isinstance(error,CharacterError) else 'memory_request_refused'
        print(canonical({'ok':False,'contract':CONTRACT,'error':{'code':code},'status':'conflict' if code in ('revision_conflict','operation_id_conflict') else 'refused'}));return 1


if __name__=='__main__':raise SystemExit(main())
