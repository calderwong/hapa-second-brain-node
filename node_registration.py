"""Scoped append-preserving native Hapa node registration in the existing owner DB.

Explicit local CLI. No broad importer, map rebuild, network, children, or grants.
Initial native projection is insert-only; later source revisions append history.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import sys
import time

CONTRACT='hapa.node-registration/v1'
TABLE='node_registration_revisions'
LIMIT=2*1024*1024
OUTPUT_LIMIT=8*1024*1024
SCHEMA='''CREATE TABLE node_registration_revisions (
 declared_node_id TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE,
 parent_digest TEXT, operation_id TEXT NOT NULL UNIQUE, request_digest TEXT NOT NULL,
 record_json TEXT NOT NULL, created_at TEXT NOT NULL, PRIMARY KEY(declared_node_id,revision))'''
GUARDS={f'node_registration_no_{op.lower()}':f"CREATE TRIGGER node_registration_no_{op.lower()} BEFORE {op} ON {TABLE} BEGIN SELECT RAISE(ABORT, 'append-only node registration'); END" for op in ('UPDATE','DELETE')}
NATIVE_COLUMNS={
 'content_items':('item_id source_system external_id kind medium title title_norm creator_display canonical_url image_url description first_seen_at last_seen_at exposure_count owned source_confidence metadata_json created_at updated_at').split(),
 'content_texts':('text_id item_id text_type language text text_path char_count source_system metadata_json created_at').split(),
 'hapa_nodes':('node_id label label_norm node_type item_id source_path description score topic_count body_count card_count source_mix_json exemplar_json created_at updated_at').split(),
 'item_fts':['item_id','title','creator','description','topics']}
NATIVE_TABLE_KEYS={'content_items':'item_id','content_texts':'text_id','hapa_nodes':'node_id','item_fts':'rowid'}


class RegistrationError(ValueError):
    def __init__(self,code,details=None):
        self.code,self.details=code,details
        super().__init__(code)


class Parser(argparse.ArgumentParser):
    def error(self,message): raise RegistrationError('invalid_arguments')


def canonical(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)
def digest(value): return hashlib.sha256(canonical(value).encode()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()
def fail_unless(ok,code,details=None):
    if not ok: raise RegistrationError(code,details)
def normalize(value):
    # Exact native second_brain.py normalize/stable_id compatibility.
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9]+',' ',(value or '').lower().replace('&',' and '))).strip()
def stable_id(prefix,*parts):
    return prefix+':'+hashlib.sha1('::'.join(str(p or '') for p in parts).encode()).hexdigest()[:16]
def fts_rowid(item_id):
    return int.from_bytes(hashlib.sha256(('item_fts:'+item_id).encode()).digest()[:8],'big')&((1<<63)-1)
def exact(value,fields):
    fail_unless(isinstance(value,dict) and set(value)==set(fields),'invalid_request_fields')
def text(value):
    fail_unless(isinstance(value,str) and bool(value.strip()),'nonempty_text_required')
    value.encode('utf-8');return value
def node_key(value):
    fail_unless(isinstance(value,str) and re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,119}',value),'invalid_declared_node_id')
    return value
def sql_normal(value): return ' '.join(value.split()).rstrip(';')


def schema(con,create=False):
    row=con.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone()
    if row is None:
        if create:
            for sql in [SCHEMA,*GUARDS.values()]:con.execute(sql)
        return create
    fail_unless(sql_normal(row[0])==sql_normal(SCHEMA),'incompatible_registration_schema')
    found=dict(con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?",(TABLE,)))
    fail_unless(all(sql_normal(found.get(k,''))==sql_normal(v) for k,v in GUARDS.items()),'immutable_guard_missing_or_changed')
    return True


@contextmanager
def database(path,apply=False):
    path=Path(path)
    fail_unless(path.is_file() and not path.is_symlink(),'existing_owner_database_required')
    con=sqlite3.connect(path.resolve().as_uri()+('?mode=rw' if apply else '?mode=ro'),uri=True,timeout=3)
    con.row_factory=sqlite3.Row
    deadline=time.monotonic()+15
    con.set_progress_handler(lambda:int(time.monotonic()>deadline),1000)
    con.execute('PRAGMA foreign_keys=ON')
    try:
        for table,columns in NATIVE_COLUMNS.items():
            fail_unless([r[1] for r in con.execute('PRAGMA table_info('+table+')')]==columns,'incompatible_native_schema',{'table':table})
        fail_unless(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='agent_notes'").fetchone(),'existing_second_brain_schema_required')
        def authorize(action,table,column,db,trigger):
            # FTS5 may update/delete its own segment bookkeeping for a new logical
            # document. No old semantic/document rows are updated by this route.
            fts_internal=table in ('item_fts_data','item_fts_idx','item_fts_config')
            if action in (sqlite3.SQLITE_UPDATE,sqlite3.SQLITE_DELETE) and table!='sqlite_master' and not fts_internal:
                return sqlite3.SQLITE_DENY
            if action==sqlite3.SQLITE_INSERT and table not in (*NATIVE_COLUMNS,TABLE,'sqlite_master','item_fts_data','item_fts_idx','item_fts_config','item_fts_docsize','item_fts_content'):
                return sqlite3.SQLITE_DENY
            if action in (sqlite3.SQLITE_ATTACH,sqlite3.SQLITE_DETACH,sqlite3.SQLITE_DROP_TABLE,sqlite3.SQLITE_DROP_TRIGGER,sqlite3.SQLITE_DROP_INDEX):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        con.set_authorizer(authorize)
        if not apply:con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        yield con
        con.commit()
    except BaseException:
        con.rollback();raise
    finally:con.close()


def checked_file(path,sha256):
    fail_unless(isinstance(sha256,str) and re.fullmatch('[0-9a-f]{64}',sha256),'invalid_source_digest')
    path=Path(path)
    fail_unless(path.is_absolute() and not any(p.is_symlink() for p in [path,*path.parents]),'source_symlink_or_relative_path_refused')
    fd=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
    with os.fdopen(fd,'rb') as stream:
        info=os.fstat(stream.fileno())
        fail_unless(stat.S_ISREG(info.st_mode) and info.st_size<=LIMIT,'bounded_regular_source_required')
        raw=stream.read(LIMIT+1)
        after=os.fstat(stream.fileno())
    fail_unless(len(raw)<=LIMIT and (info.st_ino,info.st_size,info.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns),'source_changed_during_read')
    fail_unless(hashlib.sha256(raw).hexdigest()==sha256,'source_digest_changed',{'path':str(path)})
    return raw.decode('utf-8')


def frontmatter(body):
    fail_unless(body.startswith('---\n') and '\n---' in body[4:],'node_frontmatter_required')
    values={}
    for line in body[4:body.index('\n---',4)].splitlines():
        if not line.strip() or line.lstrip().startswith('#'):continue
        fail_unless(':' in line and not line[0].isspace(),'flat_node_frontmatter_required')
        key,value=line.split(':',1);key=key.strip()
        fail_unless(key not in values,'duplicate_frontmatter_key')
        values[key]=value.strip().strip('"').strip("'")
    return values


def inputs(con,request,historical_path=None):
    relative=PurePosixPath(request['relativePath'])
    standard_path=relative.parts[:2]==('Nodes','Existing')
    legacy_path=(bool(request.get('adoptLegacy')) or str(relative)==historical_path) and len(relative.parts)==2 and relative.parts[0]=='Nodes'
    fail_unless(not relative.is_absolute() and '..' not in relative.parts and relative.suffix=='.md'
                and (standard_path or legacy_path),'wiki_existing_node_path_required')
    source=con.execute("SELECT * FROM sources WHERE source_id='hapa_wiki'").fetchone()
    fail_unless(source is not None and source['source_type']=='filesystem' and source['path'],'existing_hapa_wiki_source_required')
    root=Path(source['path']);path=root/str(relative)
    fail_unless(root.is_absolute() and path.resolve().is_relative_to(root.resolve()),'wiki_source_path_escape')
    markdown=checked_file(path,request['sourceSha256'])
    manifest_path=Path(request['manifestPath'])
    fail_unless(manifest_path.name=='hapa-node.json','native_app_manifest_required')
    manifest_raw=checked_file(manifest_path,request['manifestSha256'])
    manifest=json.loads(manifest_raw);fm=frontmatter(markdown)
    fail_unless(fm.get('node_id')==request['nodeId'] and isinstance(manifest,dict) and manifest.get('id')==request['nodeId'],'native_node_identity_mismatch')
    label=text(fm.get('title'));fail_unless(label==manifest.get('name'),'node_name_source_mismatch')
    description=text(manifest.get('intention') or manifest.get('description'))
    return {'path':str(path),'relativePath':str(relative),'markdown':markdown,'sha256':request['sourceSha256'],
            'manifestPath':str(manifest_path),'manifestRaw':manifest_raw,'manifest':manifest,'manifestSha256':request['manifestSha256'],
            'frontmatter':fm,'label':label,'description':description,'wikiSource':dict(source)}


def load_row(con,row):
    if not row:return None
    record=json.loads(row['record_json'])
    fail_unless(digest(record)==row['digest'] and record['nodeId']==row['declared_node_id'] and record['revision']==row['revision']
                and record['parentDigest']==row['parent_digest'] and record['operationId']==row['operation_id'] and record['createdAt']==row['created_at'], 'registration_integrity_error')
    parent=con.execute('SELECT digest FROM '+TABLE+' WHERE declared_node_id=? AND revision=?',(record['nodeId'],record['revision']-1)).fetchone()
    fail_unless(record['parentDigest']==(parent[0] if parent else None) and (record['revision']==1 or parent),'registration_parent_integrity_error')
    return {**record,'digest':row['digest']}


def latest(con,node_id):
    return load_row(con,con.execute('SELECT * FROM '+TABLE+' WHERE declared_node_id=? ORDER BY revision DESC LIMIT 1',(node_id,)).fetchone())


def native_rows(con,projection):
    for table,expected in projection.items():
        if table=='item_fts' and isinstance(expected,list):
            rows=con.execute('SELECT rowid,* FROM item_fts WHERE item_id=? ORDER BY rowid',
                             (expected[0]['item_id'],)).fetchall()
            fail_unless([dict(row) for row in rows]==expected,'native_projection_drift',{'table':table})
            continue
        key=NATIVE_TABLE_KEYS[table]
        select='rowid,' if table=='item_fts' else ''
        row=con.execute('SELECT '+select+'* FROM '+table+' WHERE '+key+'=?',(expected[key],)).fetchone()
        fail_unless(row is not None and dict(row)==expected,'native_projection_drift',{'table':table})


def preserved_projection(con,node_id):
    first=load_row(con,con.execute('SELECT * FROM '+TABLE+' WHERE declared_node_id=? AND revision=1',(node_id,)).fetchone())
    fail_unless(first is not None,'registration_genesis_missing')
    native_rows(con,first['nativeProjection'])
    if first.get('retainedDesktopSearch'):
        retained=first['retainedDesktopSearch']
        actual=desktop_search_discovery(con,retained['content_items']['item_id'],node_id,first['source'])
        fail_unless(actual==retained,'native_projection_drift',{'table':'desktop_search'})
    return first['nativeProjection']


def check_collisions(con,node_id,item_id,derived_id,relative,label,desktop=None):
    fail_unless(not con.execute('SELECT 1 FROM content_items WHERE item_id=? OR (source_system=? AND external_id=?)',(item_id,'hapa_wiki',relative)).fetchone(),'unmanaged_source_collision')
    desktop_node=desktop['node']['node_id'] if desktop else ''
    fail_unless(not con.execute(
        'SELECT 1 FROM hapa_nodes WHERE node_id!=? AND (node_id=? OR item_id=? OR source_path=? OR label_norm=?)',
        (desktop_node,derived_id,item_id,relative,normalize(label))).fetchone(),'unmanaged_node_or_name_collision')
    check_declared_namespace(con,node_id,(desktop['item']['item_id'],) if desktop else ())
    fail_unless(not con.execute('SELECT 1 FROM item_fts WHERE rowid=? OR item_id=?',(fts_rowid(item_id),item_id)).fetchone(),'search_identity_collision')

def check_declared_namespace(con,node_id,existing_items=()):
    # Check canonical declarations even if an older projection has another label.
    for row in con.execute("SELECT item_id,metadata_json FROM content_items WHERE source_system='hapa_wiki' AND external_id LIKE 'Nodes/%'"):
        if row["item_id"] in existing_items:
            continue
        try:meta=json.loads(row['metadata_json'] or '{}')
        except ValueError:raise RegistrationError('unreadable_existing_node_metadata')
        fail_unless(isinstance(meta,dict),'unreadable_existing_node_metadata')
        for field in ('frontmatter','manifest'):
            declared=meta.get(field,{}) or {}
            fail_unless(isinstance(declared,dict),'unreadable_existing_node_metadata')
            declaration=declared.get('node_id') or declared.get('nodeId') or (declared.get('id') if field=='manifest' else None)
            fail_unless(not declaration or normalize(str(declaration))!=normalize(node_id),'unmanaged_declared_identity_collision',{'itemId':row['item_id']})


def existing_projection(con,item_id,node_id,relative,label,desktop_id=None,search_rowids=None,legacy_labels=()):
    item=con.execute("SELECT * FROM content_items WHERE item_id=? AND source_system='hapa_wiki' AND external_id=?", (item_id,relative)).fetchone()
    nodes=con.execute("SELECT * FROM hapa_nodes WHERE item_id=? OR source_path=? OR label_norm=?", (item_id,relative,normalize(label))).fetchall()
    nodes=[node for node in nodes if node['node_id']!=desktop_id]
    search=con.execute("SELECT rowid,* FROM item_fts WHERE item_id=? ORDER BY rowid", (item_id,)).fetchall()
    fail_unless(item is not None and len(nodes)==1,'legacy_projection_ambiguous')
    if search_rowids is None:
        fail_unless(len(search)==1,'legacy_projection_ambiguous')
        search_projection=dict(search[0])
    else:
        fail_unless([row['rowid'] for row in search]==search_rowids,'legacy_search_rowid_conflict')
        search_projection=[dict(row) for row in search]
    node=nodes[0]
    same_label=node['label_norm']==normalize(label)
    known_legacy_label=(node['label_norm']==normalize(item['title'])
                        and node['label_norm'] in {normalize(value) for value in legacy_labels})
    historical_top_level=(len(PurePosixPath(relative).parts)==2 and node['node_type']=='hapa_node'
                          and item['kind']=='hapa_wiki_page')
    fail_unless(node['node_id']==node_id and node['item_id']==item_id and node['source_path']==relative
                and (same_label or known_legacy_label) and (node['node_type']=='existing_node' or historical_top_level),
                'legacy_node_binding_mismatch')
    return {'content_items':dict(item),'hapa_nodes':dict(node),'item_fts':search_projection}


def declared_legacy_labels(node_id,source):
    aliases=source['manifest'].get('aliases',[])
    if not isinstance(aliases,list):
        aliases=[]
    return [node_id,*[value for value in aliases if isinstance(value,str)]]


def desktop_discovery(con,discovery_id,declared_id,source):
    node=con.execute('SELECT * FROM hapa_nodes WHERE node_id=?',(discovery_id,)).fetchone()
    root=Path(source['manifestPath']).parent
    native_manifest=source.get('manifest',{})
    paths={str(root):source['manifestPath']}
    wrapper=native_manifest.get('desktopDiscoveryRoot')
    wrapper_matches=wrapper==str(root.parent) and root.parent.name==declared_id and native_manifest.get('implementation_root')==str(root)
    if wrapper_matches:
        paths[wrapper]=None
    alias=native_manifest.get('desktopAlias')
    if isinstance(alias,str):
        # Only the current user's exact declared Desktop entry is portable.
        # Do not expand other usernames, shell variables or path components.
        if alias == f'~/Desktop/{declared_id}':
            alias_path = Path.home() / 'Desktop' / declared_id
        else:
            alias_path = Path(alias)
        if alias_path.is_absolute() and alias_path.is_symlink() and alias_path.resolve()==root:
            paths[str(alias_path)]=str(alias_path/'hapa-node.json')
    fail_unless(node is not None and node['node_type']=='hapa_node','desktop_discovery_binding_mismatch')
    relative=node['source_path']
    item=con.execute("SELECT * FROM content_items WHERE item_id=? AND source_system='hapa_wiki' AND external_id=? AND kind='hapa_node'",
                     (node['item_id'],relative)).fetchone()
    fail_unless(item is not None,'desktop_discovery_binding_mismatch')
    metadata=json.loads(item['metadata_json'] or '{}')
    manifest=metadata.get('manifest') if isinstance(metadata,dict) else None
    scan_root=metadata.get('path') if isinstance(metadata,dict) else None
    fail_unless(isinstance(scan_root,str) and scan_root in paths
                and metadata.get('source_origin')=='desktop_node_scan','desktop_discovery_binding_mismatch')
    scan_slug=normalize(Path(scan_root).name).replace(' ','-')
    path_match=relative==f'Nodes/In-Flight/Desktop/{scan_slug}.md'
    declared_path_match=scan_root==str(root) and relative==f'Nodes/In-Flight/Desktop/{declared_id}.md'
    fail_unless(path_match or declared_path_match,'desktop_discovery_binding_mismatch')
    manifest_match=False
    if isinstance(manifest,dict) and paths[scan_root] is not None and metadata.get('manifest_path')==paths[scan_root]:
        scanned_id=manifest.get('id') or manifest.get('canonical_id') or manifest.get('node_id')
        type_root_matches=(root.name==declared_id or
                           (path_match and native_manifest.get('node_type')==declared_id))
        exact_type_identity=(not scanned_id and scan_root==str(root) and type_root_matches
                             and manifest.get('node_type')==declared_id)
        manifest_match=scanned_id==declared_id or exact_type_identity
    package_scan=(isinstance(manifest,dict) and scan_root==str(root) and path_match
                  and root.name==declared_id and native_manifest.get('packageManifest')=='package.json'
                  and metadata.get('manifest_path')==str(root/'package.json')
                  and manifest.get('name')==declared_id
                  and not any(manifest.get(field) for field in ('id','canonical_id','node_id','node_type'))
                  and item['item_id']==stable_id('hapa_wiki',relative))
    root_only_scan=(manifest in (None,{}) and metadata.get('manifest_path') is None
                    and ((scan_root==str(root) and root.name==declared_id)
                         or (wrapper_matches and scan_root==wrapper))
                    and item['item_id']==stable_id('hapa_wiki',relative))
    label_match=node['label_norm']==normalize(source['label'])
    scanned_name=(manifest.get('name') or manifest.get('display_name') or manifest.get('displayName')) if isinstance(manifest,dict) else None
    historical_scan_label=(manifest_match and scanned_name==source['label']
                           and node['label_norm']==normalize(item['title']))
    fail_unless((manifest_match or root_only_scan or package_scan) and (label_match or historical_scan_label),
                'desktop_discovery_binding_mismatch')
    return {'item':dict(item),'node':dict(node)}


def desktop_search_discovery(con,item_id,declared_id,source):
    root=Path(source['manifestPath']).parent
    slug=normalize(root.name).replace(' ','-')
    relative=f'Nodes/In-Flight/Desktop/{slug}.md'
    item=con.execute("SELECT * FROM content_items WHERE item_id=? AND source_system='hapa_wiki' AND external_id=? AND kind='hapa_node'",
                     (item_id,relative)).fetchone()
    rows=con.execute('SELECT rowid,* FROM item_fts WHERE item_id=? ORDER BY rowid',(item_id,)).fetchall()
    fail_unless(item is not None and item_id==stable_id('hapa_wiki',relative) and len(rows)==1
                and not con.execute('SELECT 1 FROM hapa_nodes WHERE item_id=? OR source_path=?',(item_id,relative)).fetchone(),
                'desktop_search_binding_mismatch')
    try:metadata=json.loads(item['metadata_json'] or '{}')
    except ValueError:raise RegistrationError('desktop_search_binding_mismatch')
    fail_unless(isinstance(metadata,dict) and isinstance(metadata.get('manifest'),dict),
                'desktop_search_binding_mismatch')
    manifest=metadata['manifest']
    identities=[manifest[key] for key in ('id','canonical_id','node_id') if manifest.get(key)]
    scanned_name=manifest.get('name') or manifest.get('display_name') or manifest.get('displayName')
    fail_unless(metadata.get('source_origin')=='desktop_node_scan' and metadata.get('path')==str(root)
                and metadata.get('manifest_path')==source['manifestPath'] and identities
                and all(value==declared_id for value in identities) and scanned_name==source['label'],
                'desktop_search_binding_mismatch')
    return {'content_items':dict(item),'item_fts':[dict(rows[0])]}


def projection(source,node_id,item_id,derived_id,text_id,timestamp):
    relative=source['relativePath'];label=source['label'];description=source['description']
    metadata={'path':source['path'],'relative_path':relative,'root':'Nodes','subtype':'Existing','extension':'.md',
              'byte_size':len(source['markdown'].encode()),'full_text_imported':True,'frontmatter':source['frontmatter'],
              'manifest':source['manifest'],'slug':Path(relative).stem,'registration_manager':CONTRACT,
              'source_sha256':source['sha256'],'manifest_sha256':source['manifestSha256'],'projection_revision':1}
    return {
      'content_items':dict(zip(NATIVE_COLUMNS['content_items'],[item_id,'hapa_wiki',relative,'hapa_wiki_page','wiki',label,normalize(label),'Hapa Wiki Pages',Path(source['path']).as_uri(),None,description,None,None,1,1,0.92,canonical(metadata),timestamp,timestamp])),
      'content_texts':dict(zip(NATIVE_COLUMNS['content_texts'],[text_id,item_id,'node_registration_markdown','en',source['markdown'],source['path'],len(source['markdown']),'hapa_wiki',canonical(metadata),timestamp])),
      'hapa_nodes':dict(zip(NATIVE_COLUMNS['hapa_nodes'],[derived_id,label,normalize(label),'existing_node',item_id,relative,description,2.0,0,0,0,canonical([{'source_system':'hapa_wiki','medium':'wiki','count':1}]),canonical([{'item_id':item_id,'title':label,'source_path':relative}]),timestamp,timestamp])),
      'item_fts':{'rowid':fts_rowid(item_id),'item_id':item_id,'title':label,'creator':'Hapa Wiki Pages','description':description,'topics':''}}


def insert(con,table,values):
    columns=list(values)
    con.execute('INSERT INTO '+table+' ('+','.join(columns)+') VALUES ('+','.join('?' for _ in columns)+')',[values[k] for k in columns])


def register(con,request,apply=False):
    fields=('operationId','nodeId','relativePath','sourceSha256','manifestPath','manifestSha256','expectedRevision','expectedDigest','actor')
    adoption=request.get('adoptLegacy') if isinstance(request,dict) else None
    desktop_request=request.get('preserveDesktop') if isinstance(request,dict) else None
    extras=tuple(k for k,v in (('adoptLegacy',adoption),('preserveDesktop',desktop_request)) if v is not None)
    exact(request,fields+extras)
    fail_unless(adoption is None or desktop_request is None,'mutually_exclusive_discovery_modes')
    if desktop_request is not None:
        exact(desktop_request,('nodeId','projectionDigest'))
        text(desktop_request['nodeId'])
        expected=desktop_request['projectionDigest']
        fail_unless(isinstance(expected,str) and re.fullmatch(r'[0-9a-f]{64}',expected),'invalid_legacy_projection_digest')
    if adoption is not None:
        extra=tuple(key for key in ('desktopDiscoveryId','desktopSearchItemId','searchRowIds') if isinstance(adoption,dict) and key in adoption)
        exact(adoption,('nodeId','projectionDigest')+extra)
        if 'desktopDiscoveryId' in adoption:
            text(adoption['desktopDiscoveryId'])
        if 'desktopSearchItemId' in adoption:
            text(adoption['desktopSearchItemId'])
            fail_unless('desktopDiscoveryId' not in adoption,'mutually_exclusive_discovery_modes')
        if 'searchRowIds' in adoption:
            rowids=adoption['searchRowIds']
            fail_unless(isinstance(rowids,list) and 2<=len(rowids)<=8
                        and all(type(rowid) is int for rowid in rowids)
                        and rowids==sorted(set(rowids)),'invalid_legacy_search_rowids')
        text(adoption['nodeId'])
        fail_unless(type(adoption['projectionDigest']) is str and re.fullmatch(r'[0-9a-f]{64}',adoption['projectionDigest']),
                    'invalid_legacy_projection_digest')
    node_id=node_key(request['nodeId']);text(request['operationId']);exact(request['actor'],('actorId','instanceId'))
    for value in request['actor'].values():text(value)
    fail_unless(type(request['expectedRevision']) is int and request['expectedRevision']>=0,'invalid_expected_revision')
    request_digest=digest(request)
    present=schema(con)
    if present:
        old=con.execute('SELECT * FROM '+TABLE+' WHERE operation_id=?',(request['operationId'],)).fetchone()
        if old:
            fail_unless(old['request_digest']==request_digest,'operation_id_reused_with_changed_payload')
            saved=load_row(con,old);preserved_projection(con,node_id)
            return {'record':saved,'head':head_meta(latest(con,node_id)),'idempotent':True,'applied':apply}
    current=latest(con,node_id) if present else None
    current_head=head_meta(current)
    fail_unless(current_head=={'revision':request['expectedRevision'],'digest':request['expectedDigest']},'revision_conflict',{'head':current_head})
    historical_path=current['source']['relativePath'] if current else None
    source=inputs(con,request,historical_path)
    item_id=stable_id('hapa_wiki',source['relativePath']);derived_id=stable_id('hapa_node',normalize(node_id))
    text_id=stable_id('txt',item_id,'node_registration_markdown',source['sha256'],source['manifestSha256'])
    timestamp=now()
    native=projection(source,node_id,item_id,derived_id,text_id,timestamp)
    retained_desktop_search=None
    if current:
        fail_unless(adoption is None and desktop_request is None,'legacy_adoption_requires_genesis')
        genesis=preserved_projection(con,node_id)
        derived_id=genesis['hapa_nodes']['node_id']
        fail_unless(current['itemId']==item_id and current['derivedNodeId']==derived_id and current['source']['path']==source['path'] and current['source']['manifestPath']==source['manifestPath'],'source_owner_binding_changed')
        fail_unless((current['source']['sha256'],current['source']['manifestSha256'])!=(source['sha256'],source['manifestSha256']),'unchanged_source_revision')
        fail_unless(not con.execute('SELECT 1 FROM content_texts WHERE text_id=?',(text_id,)).fetchone(),'source_revision_already_recorded')
        additions={'content_texts':native['content_texts']}
    elif adoption is not None:
        derived_id=adoption['nodeId']
        desktop_id=adoption.get('desktopDiscoveryId')
        desktop=desktop_discovery(con,desktop_id,node_id,source) if desktop_id else None
        existing=existing_projection(con,item_id,derived_id,source['relativePath'],source['label'],desktop_id,adoption.get('searchRowIds'),declared_legacy_labels(node_id,source))
        existing_items=(item_id,desktop['item']['item_id']) if desktop else (item_id,)
        if adoption.get('desktopSearchItemId'):
            retained_desktop_search=desktop_search_discovery(con,adoption['desktopSearchItemId'],node_id,source)
            existing_items+=(adoption['desktopSearchItemId'],)
        check_declared_namespace(con,node_id,existing_items)
        canonical_id=stable_id('hapa_node',normalize(node_id))
        fail_unless(canonical_id in (derived_id,desktop_id) or not con.execute('SELECT 1 FROM hapa_nodes WHERE node_id=?',(canonical_id,)).fetchone(),
                    'unmanaged_node_or_name_collision')
        actual=digest({'wiki':existing,'desktop':desktop} if desktop else existing)
        if retained_desktop_search is not None:
            actual=digest({'wiki':existing,'desktopSearch':retained_desktop_search})
        fail_unless(actual==adoption['projectionDigest'],'legacy_projection_digest_conflict',{'actualDigest':actual})
        fail_unless(not con.execute('SELECT 1 FROM content_texts WHERE text_id=?',(text_id,)).fetchone(),'source_text_collision')
        additions={'content_texts':native['content_texts']}
        native={**existing,**additions}
    else:
        desktop=None
        if desktop_request is not None:
            desktop=desktop_discovery(con,desktop_request['nodeId'],node_id,source)
            fail_unless(digest(desktop)==desktop_request['projectionDigest'],'legacy_projection_digest_conflict')
        check_collisions(con,node_id,item_id,derived_id,source['relativePath'],source['label'],desktop)
        fail_unless(not con.execute('SELECT 1 FROM content_texts WHERE text_id=?',(text_id,)).fetchone(),'source_text_collision')
        additions=native
        if desktop and desktop['node']['node_id']==derived_id:
            additions={table:row for table,row in native.items() if table!='hapa_nodes'}
            native={**additions,'hapa_nodes':desktop['node']}
    revision=current_head['revision']+1
    record={'contract':CONTRACT,'nodeId':node_id,'revision':revision,'parentDigest':current_head['digest'],
            'itemId':item_id,'derivedNodeId':derived_id,'textId':text_id,'operationId':request['operationId'],
            'source':source,'actor':request['actor'],'createdAt':timestamp,'nativeProjectionRevision':1,
            'sourceTextRow':native['content_texts'],
            'nativeProjection':native if revision==1 else None,
            'sourcePolicy':'source-attributed inert snapshot; no runtime activation, canon or permission grant'}
    if adoption is not None:
        record['adoptedLegacy']=adoption
    if retained_desktop_search is not None:
        record['retainedDesktopSearch']=retained_desktop_search
    if desktop_request is not None:
        record['preservedDesktop']=desktop_request
        if desktop_request['nodeId']==derived_id:
            record['sharedDesktopIdentity']=True
    record_digest=digest(record)
    if apply:
        schema(con,True)
        for table,row in additions.items():insert(con,table,row)
        con.execute('INSERT INTO '+TABLE+' VALUES (?,?,?,?,?,?,?,?)',(node_id,revision,record_digest,current_head['digest'],request['operationId'],request_digest,canonical(record),timestamp))
    return {'record':{**record,'digest':record_digest},'head':{'revision':revision,'digest':record_digest},
            'idempotent':False,'applied':apply,'inserted' if apply else 'planned':{table:1 for table in [*additions,TABLE]}}


def head_meta(record):return {'revision':record['revision'],'digest':record['digest']} if record else {'revision':0,'digest':None}


def run(command,request,db,apply=False,output_limit=OUTPUT_LIMIT):
    with database(db,apply and command=='register') as con:
        if command=='register':result=register(con,request,apply)
        else:
            fail_unless(isinstance(request,dict) and 'nodeId' in request and not set(request)-{'nodeId','revision'},'invalid_request_fields')
            node_id=node_key(request['nodeId'])
            fail_unless(schema(con),'node_not_registered');record=latest(con,node_id)
            fail_unless(record is not None,'node_not_registered');preserved_projection(con,node_id)
            current_head=head_meta(record)
            if 'revision' in request:
                fail_unless(command=='read' and type(request['revision']) is int and request['revision']>=1,'invalid_revision_selector')
                record=load_row(con,con.execute('SELECT * FROM '+TABLE+' WHERE declared_node_id=? AND revision=?',(node_id,request['revision'])).fetchone())
                fail_unless(record is not None,'revision_not_found')
            native_rows(con,{'content_texts':record['sourceTextRow']})
            if command=='check':
                checked_file(record['source']['path'],record['source']['sha256'])
                checked_file(record['source']['manifestPath'],record['source']['manifestSha256'])
            result={'record':record,'head':current_head,'projectionMatchesGenesis':True,'sourceFilesChecked':command=='check',
                    'nativeProjectionRevision':1,'sourceRevision':record['revision'],'projectionCurrent':current_head['revision']==1 and 'adoptedLegacy' not in record and not record.get('sharedDesktopIdentity'),
                    'historical':record['revision']<current_head['revision']}
        result={'ok':True,'contract':CONTRACT,**result}
        fail_unless(len((canonical(result)+'\n').encode())<=output_limit,'output_transport_limit')
        return result


def main(argv=None):
    p=Parser(description=__doc__)
    p.add_argument('command',choices=('register','read','check'))
    p.add_argument('--db',type=Path,default=Path(__file__).parent/'hapa_second_brain.db')
    p.add_argument('--request',required=True)
    p.add_argument('--apply',action='store_true')
    try:
        args=p.parse_args(argv)
        with open(args.request,'rb') as f:raw=f.read(LIMIT+1)
        fail_unless(len(raw)<=LIMIT,'request_transport_limit')
        result=run(args.command,json.loads(raw),args.db,args.apply)
        print(canonical(result));return 0
    except (RegistrationError,ValueError,TypeError,KeyError,OSError,sqlite3.Error,RecursionError) as e:
        print(canonical({'ok':False,'contract':CONTRACT,'error':getattr(e,'code','source_or_storage_error'),'details':getattr(e,'details',None)}));return 1


if __name__=='__main__':raise SystemExit(main())
