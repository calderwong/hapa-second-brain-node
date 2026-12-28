"""Atomic Builder projection/write-through over canonical Avatar memory.

Host-only bounded CLI; no model, network, child process or automatic retry.
Only changed assertions are appended. Receipts retain layout/identity, not a
second full Mind corpus. Visual cards/media remain at Builder.
"""
import copy
import json
from pathlib import Path
import sys
import avatar_memory as m

CONTRACT = 'hapa.builder-memory/v1'
TABLE = 'avatar_builder_memory_receipts'
MAX_BYTES = 8 * 1024**2
GUARDS = {f'{TABLE}_no_{verb}': f"CREATE TRIGGER {TABLE}_no_{verb} BEFORE {verb.upper()} ON {TABLE} BEGIN SELECT RAISE(ABORT,'append-only Builder receipts'); END" for verb in ('update','delete')}


def schema(con, create=False):
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone()
    if not exists:
        if not create: return False
        con.execute(f'CREATE TABLE {TABLE}(namespace_id TEXT NOT NULL, sequence INTEGER NOT NULL, operation_id TEXT NOT NULL, record_json TEXT NOT NULL, PRIMARY KEY(namespace_id,sequence), UNIQUE(namespace_id,operation_id))')
        for sql in GUARDS.values(): con.execute(sql)
    actual = dict(con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (TABLE,)))
    if any(' '.join(actual.get(k,'').split()) != ' '.join(v.split()) for k,v in GUARDS.items()):
        raise m.CharacterError('builder_receipt_guard_changed')
    return True


def receipt(row):
    if row is None: return None
    value = json.loads(row['record_json'])
    if m.digest({k:v for k,v in value.items() if k!='digest'}) != value['digest']:
        raise m.CharacterError('builder_receipt_integrity_error')
    return value


def flatten(mind, avatar):
    if not isinstance(mind,dict) or len(m.canonical(mind).encode())>MAX_BYTES:
        raise m.CharacterError('builder_mind_bound')
    result = {}
    def add(pointer, value):
        if len(m.canonical({'legacy_pointer':pointer,'legacy_value':value}).encode())>60000:
            if isinstance(value,dict):
                for k,v in value.items(): add(pointer+'/'+k.replace('~','~0').replace('/','~1'),v)
            elif isinstance(value,list):
                for i,v in enumerate(value): add(pointer+'/'+str(i),v)
            else: raise m.CharacterError('builder_value_bound')
            return
        obj = value if isinstance(value,dict) else {}
        original = obj.get('id') or obj.get('memoryId')
        key = {'collection':pointer.rsplit('/',1)[0],'source_id':original} if original else {'pointer':pointer}
        rid = 'builder:'+avatar+':'+m.digest(key)[:32]
        if rid in result: raise m.CharacterError('builder_duplicate_source_identity')
        if obj.get('status')=='tombstoned' or obj.get('classification')=='tombstone':
            raise m.CharacterError('builder_use_explicit_removal')
        result[rid] = (pointer, copy.deepcopy(value))
    for k,v in mind.items():
        p='/mind/'+k.replace('~','~0').replace('/','~1')
        if isinstance(v,list) and v:
            for i,item in enumerate(v): add(p+'/'+str(i),item)
        else: add(p,v)
    if len(result)>2000: raise m.CharacterError('builder_record_bound')
    return result


def project(items, layout, empty_containers=()):
    # Sparse legacy array positions retain occurrence identity until compacted
    # for Builder. Subsequent layout receipts carry the exact displayed order.
    root={}
    entries=list(items.items())+[(f'empty:{index}',{'content':{'legacy_pointer':p,'legacy_value':[]}}) for index,p in enumerate(empty_containers)]
    for rid,item in entries:
        content=item['content']
        pointer=layout.get(rid,content.get('legacy_pointer'))
        if not isinstance(pointer,str) or not pointer.startswith('/mind/') or 'legacy_value' not in content: continue
        parts=[p.replace('~1','/').replace('~0','~') for p in pointer.split('/')[2:]]
        if any(p in ('__proto__','prototype','constructor') for p in parts): raise m.CharacterError('builder_pointer_refused')
        node=root
        for i,part in enumerate(parts):
            last=i==len(parts)-1
            key=int(part) if isinstance(node,list) and part.isdecimal() else part
            if isinstance(node,list):
                if not isinstance(key,int) or key>2000: raise m.CharacterError('builder_pointer_bound')
                while len(node)<=key: node.append(None)
            if last:
                if (node[key] if isinstance(node,list) else node.get(key)) is not None: raise m.CharacterError('builder_pointer_collision')
                node[key]=copy.deepcopy(content['legacy_value'])
            else:
                if (node[key] if isinstance(node,list) else node.get(key)) is None:
                    node[key]=[] if parts[i+1].isdecimal() else {}
                node=node[key]
    def compact(v):
        if isinstance(v,list): return [compact(x) for x in v if x is not None]
        if isinstance(v,dict): return {k:compact(x) for k,x in v.items()}
        return v
    return compact(root)


def current(con, ns, b):
    if b['view']['mode']!='author' or b['excluded_record_ids'] or ns['owner_avatar_id'] not in {b['acting_avatar_id'],*b['private_read_avatar_ids']}:
        raise m.CharacterError('builder_full_owner_view_required')
    rows=con.execute(f'''SELECT r.* FROM {m.RECORDS} r WHERE namespace_id=?
      AND sequence=(SELECT max(s.sequence) FROM {m.RECORDS} s WHERE s.namespace_id=r.namespace_id AND s.record_id=r.record_id)
      ORDER BY sequence LIMIT 2001''',(ns['namespace_id'],)).fetchall()
    if len(rows)>2000: raise m.CharacterError('builder_record_bound')
    all_items={};active={}
    for row in rows:
        value=m.record(con,row)
        if not value['record_id'].startswith('builder:'+ns['owner_avatar_id']+':'): continue
        all_items[value['record_id']]=value
        if value['change_type']=='tombstone': continue
        if not m.readable(con,value,ns,b): raise m.CharacterError('builder_incomplete_owner_view')
        active[value['record_id']]=value
    latest=receipt(con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? ORDER BY sequence DESC LIMIT 1',(ns['namespace_id'],)).fetchone()) if schema(con) else None
    layout=latest['layout'] if latest else {}
    mind=project(active,layout,latest.get('empty_containers',[]) if latest else [])
    return all_items,active,mind,latest


def execute(con,command,r,b):
    m.binding_check(b);m.finite_json(r)
    m.exact(r,('namespace_id','avatar_id') if command=='snapshot' else ('namespace_id','avatar_id','operation_id','expected_revision','mind','occurred_at'),'builder_request')
    ns=m.namespace(con,r['namespace_id'],b,write=command=='replace')
    if ns['owner_avatar_id']!=r['avatar_id']: raise m.CharacterError('builder_avatar_mismatch')
    all_items,active,mind,latest=current(con,ns,b)
    revision=m.head(con,ns['namespace_id'])
    if command=='snapshot':
        return {'ok':True,'contract':CONTRACT,'mind':mind,'owner':{'owner':'hapa-second-brain','namespace_id':ns['namespace_id'],'avatar_id':ns['owner_avatar_id'],'revision':revision,'projection_digest':m.digest(mind),'policy_digest':m.digest(b),'receipt_digest':latest['digest'] if latest else None}}
    m.text(r['operation_id'],'operation_id',180);m.utc(r['occurred_at'])
    request_digest=m.digest({'request':r,'binding':b})
    old=receipt(con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? AND operation_id=?',(ns['namespace_id'],r['operation_id'])).fetchone()) if schema(con) else None
    if old:
        if old['request_digest']!=request_digest: raise m.CharacterError('operation_id_conflict')
        return {'ok':True,'contract':CONTRACT,'status':'already_committed','receipt':old}
    if revision!=r['expected_revision']: raise m.CharacterError('revision_conflict',current=revision)
    target=flatten(r['mind'],ns['owner_avatar_id'])
    changed=[];empty_containers=[]
    for rid,(pointer,value) in target.items():
        before=all_items.get(rid)
        if before and before['change_type']=='tombstone':
            if value==[]:
                # Empty collection shape is layout, never revival of the
                # historical assertion or any deleted collection member.
                empty_containers.append(pointer);continue
            raise m.CharacterError('explicit_restore_required')
        if before and m.canonical(before['content'].get('legacy_value'))==m.canonical(value): continue
        obj=value if isinstance(value,dict) else {}
        classification=obj.get('classification')
        classification=classification if classification in m.TYPES else {'generated':'generated_proposal','perspective':'inference','disputed':'dispute'}.get(classification,'fictional_lore')
        visibility={**(before['visibility'] if before else {'shared':False,'excluded_avatar_ids':[],'project_id':None,'match_id':None,'allowed_roles':[]}),'shared':obj.get('visibility')=='shared'}
        content={'legacy_pointer':pointer,'legacy_value':value,'migration':'Builder edit; source assertion, not independently verified truth'}
        changed.append((rid,before,'correct' if before else 'append',classification,visibility,content))
    for rid,before in active.items():
        if rid not in target: changed.append((rid,before,'tombstone',before['classification'],before['visibility'],{}))
    # One owner transaction covers every append plus the idempotent receipt;
    # any canon/privacy/quota/CAS refusal rolls all of it back.
    for index,(rid,before,change,classification,visibility,content) in enumerate(changed):
        req={'namespace_id':ns['namespace_id'],'operation_id':'builder-edit:'+m.digest({'operation':r['operation_id'],'index':index}),
             'expected_sequence':revision['sequence'],'expected_digest':revision['digest'],'record_id':rid,'change_type':change,
             'classification':classification,'content':content,'visibility':visibility,
             'sources':[{'owner':'hapa-avatar-builder','id':r['operation_id'],'revision':r['occurred_at'],'digest':m.digest(r['mind'])}],
             'reason':'Canonical Builder Mind write-through; preserve prior assertion in append-only history',
             'related_records':sorted(set((before['related_records'] if before else [])+([rid] if before else []))),
             'occurred_at':r['occurred_at'],'task_id':r['operation_id'],'run_id':r['operation_id'],'turn_id':r['operation_id'],
             'parent_event_ids':[],'about_entity_ids':[ns['owner_avatar_id']],'for_principal_ids':[b['human_principal_id']],'claimed_author':None}
        revision=m.execute(con,'append',req,b,True)['head']
    schema(con,True)
    value={'namespace_id':ns['namespace_id'],'sequence':(latest['sequence']+1 if latest else 1),'operation_id':r['operation_id'],
           'request_digest':request_digest,'prior_digest':latest['digest'] if latest else None,'owner_revision':revision,
           'layout':{rid:p for rid,(p,v) in target.items()},'projection_digest':m.digest(r['mind']),
           'empty_containers':empty_containers,
           'changed_records':len(changed),'recorded_by':b['principal_id'],'policy_digest':m.digest(b)}
    value['digest']=m.digest(value)
    if len(m.canonical(value).encode())>262144: raise m.CharacterError('builder_receipt_bound')
    used=con.execute(f'SELECT coalesce(sum(length(CAST(record_json AS BLOB))),0) FROM {TABLE} WHERE namespace_id=?',(ns['namespace_id'],)).fetchone()[0]
    if used+len(m.canonical(value).encode())>16*1024**2: raise m.CharacterError('builder_receipt_quota')
    con.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?)',(ns['namespace_id'],value['sequence'],r['operation_id'],m.canonical(value)))
    if m.canonical(current(con,ns,b)[2])!=m.canonical(r['mind']): raise m.CharacterError('builder_projection_readback_failed')
    return {'ok':True,'contract':CONTRACT,'status':'committed','receipt':value}


def run(command,r,b,db):
    if command not in ('snapshot','replace'): raise m.CharacterError('unknown_builder_command')
    with m.database(db,apply=command=='replace') as con:
        result=execute(con,command,r,b)
        if len(m.canonical(result).encode())>MAX_BYTES+262144: raise m.CharacterError('builder_output_bound')
        return result


def main():
    try:
        parser=m.Parser(description=__doc__);parser.add_argument('command',choices=['snapshot','replace'])
        parser.add_argument('--access-file',required=True);parser.add_argument('--db',required=True)
        args=parser.parse_args()
        result=run(args.command,m.load_request('-',MAX_BYTES+262144),m.access(args.access_file),args.db)
        print(m.canonical(result));return 0
    except Exception as error:
        print(m.canonical({'ok':False,'contract':CONTRACT,'error':{'code':error.code if isinstance(error,m.CharacterError) else 'builder_memory_refused'}}));return 1


if __name__=='__main__': raise SystemExit(main())
