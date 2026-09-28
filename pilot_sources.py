"""Second Brain Pilot source owner. Private, one-way, local-only Apple Notes.

No connection to legacy content, Card, mirror or training tables. OS-owner CLI
and first-party loopback sessions only; no delegated/cloud grants in v1.
"""
import argparse
import ctypes
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
from http.cookies import SimpleCookie
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import quote

CONTRACT = 'hapa.pilot-sources/v1'
ROOT = Path(__file__).resolve().parent
DEFAULT_ROOT = Path.home() / 'Library/Application Support/Hapa/SecondBrain/pilots'
POLICY = dict(visibility='owner-only', indexing='local-only', agent_access='denied',
              external_processing='denied', mirror='denied', publication='unpublished', training='denied')
SESSIONS = {}
SESSION_LOCK = threading.Lock()


def now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def digest(data):
    return hashlib.sha256(data if isinstance(data, bytes) else canonical(data).encode()).hexdigest()


def file_digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(1024*1024), b''):
            h.update(block)
    return h.hexdigest()


def private_copy(source,destination):
    """Independent file semantics; APFS COW avoids redundant media allocation.

    This is still a same-volume recovery copy, not disaster redundancy.
    """
    source,destination=Path(source),Path(destination)
    if source.is_symlink() or not source.is_file() or destination.exists():
        raise ValueError('copy_requires_regular_source_and_new_destination')
    cloned=False
    if sys.platform=='darwin':
        lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True)
        clone=lib.clonefile;clone.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint32];clone.restype=ctypes.c_int
        cloned=clone(os.fsencode(source),os.fsencode(destination),1)==0
    if not cloned:shutil.copyfile(source,destination)
    destination.chmod(0o600)
    return str(destination)


def root_path():
    return Path(os.environ.get('HAPA_PILOT_ROOT', str(DEFAULT_ROOT))).expanduser()


def private_dir(path):
    path = Path(path).absolute()
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('symlink_directory_refused')
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if path.stat().st_uid != os.getuid():
        raise ValueError('directory_owner_mismatch')
    path.chmod(0o700)
    return path


def secure_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('regular_file_required')
    st = path.stat()
    if st.st_uid != os.getuid() or st.st_mode & 0o077:
        raise ValueError('owner_only_file_required')
    return path


def write_json(path, value):
    data = (canonical(value)+'\n').encode()
    with path.open('xb') as f:
        os.chmod(path, 0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


SCHEMA = '''
CREATE TABLE profile(id TEXT PRIMARY KEY, display_name TEXT, kind TEXT, actor_id TEXT, policy_json TEXT);
CREATE TABLE sources(id TEXT PRIMARY KEY, native_id TEXT, account_id TEXT, current_revision TEXT, last_seen TEXT);
CREATE TABLE revisions(id TEXT, source_id TEXT, metadata_json TEXT, title TEXT, text TEXT,
  bundle TEXT, fidelity TEXT, captured_at TEXT, PRIMARY KEY(source_id,id));
CREATE VIRTUAL TABLE source_fts USING fts5(source_id UNINDEXED, title, text);
CREATE TABLE runs(id TEXT PRIMARY KEY, started_at TEXT, ended_at TEXT, status TEXT, report_json TEXT);
'''


def connect(root, write=False):
    root = Path(root)
    if any(p.is_symlink() for p in (root, *root.parents)) or root.stat().st_mode & 0o077:
        raise ValueError('private_root_required')
    db = secure_file(root/'pilot-sources.sqlite3')
    c = sqlite3.connect(db.as_uri()+('?mode=rw' if write else '?mode=ro'), uri=True, timeout=3)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys=ON')
    if not write:
        c.execute('PRAGMA query_only=ON')
    c.set_progress_handler(lambda: time.monotonic() > deadline, 10000)
    deadline = time.monotonic()+60
    return c


@contextmanager
def locked(root):
    path = Path(root)/'import.lock'
    if path.is_symlink():
        raise ValueError('symlink_lock_refused')
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'w') as f:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def init(root, owner_db, actor_id):
    root = private_dir(root)
    db = root/'pilot-sources.sqlite3'
    with locked(root):
        if db.exists():
            result = status(root)
            if result['profile']['actor_id'] != actor_id:
                raise ValueError('profile_binding_conflict')
            return result
        # Bind to a verified existing HUMAN ID; never create/resolve actors by name.
        c = sqlite3.connect(Path(owner_db).absolute().as_uri()+'?mode=ro', uri=True)
        try:
            row = c.execute('SELECT actor_type FROM information_actors WHERE actor_id=?', (actor_id,)).fetchone()
            if not row or row[0] != 'human':
                raise ValueError('verified_human_actor_required')
        finally:
            c.close()
        os.umask(0o077)
        c = sqlite3.connect(db)
        try:
            c.executescript(SCHEMA)
            c.execute('INSERT INTO profile VALUES (?,?,?,?,?)',
                      ('pilot:calder', 'Calder', 'pilot', actor_id, canonical(POLICY)))
            c.commit()
        finally:
            c.close()
        for folder in ('runs','sources','staging','backups'):
            private_dir(root/folder)
    return status(root)


def status(root):
    c = connect(root)
    try:
        p = dict(c.execute('SELECT * FROM profile').fetchone())
        p['policy'] = json.loads(p.pop('policy_json'))
        counts = {t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ('sources','revisions','runs')}
        coverage=Counter()
        for r in c.execute('SELECT r.metadata_json,r.fidelity FROM sources s JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision'):
            m=json.loads(r['metadata_json'])
            coverage['text_sources']+=int('body.txt' in m['bodies'])
            coverage['html_sources']+=int(bool(set(m['bodies']) & {'body.html','body.html.json'}))
            coverage['attachment_inventories']+=int(m.get('attachment_inventory_complete',False))
            coverage['saved_attachments']+=sum(a['status']=='saved' for a in m['assets'])
            coverage['unavailable_attachments']+=sum(a['status']=='unavailable' for a in m['assets'])
            coverage['notes_with_capture_gaps']+=int(r['fidelity']=='partial')
        latest = c.execute('SELECT report_json FROM runs ORDER BY started_at DESC LIMIT 1').fetchone()
        return dict(ok=True, contract=CONTRACT, profile=p, counts=counts,coverage=dict(coverage),
                    latest_run=json.loads(latest[0]) if latest else None)
    finally:
        c.close()


def record_run(root, report):
    c=connect(root,True)
    try:
        with c:
            c.execute('''INSERT INTO runs VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                ended_at=excluded.ended_at,status=excluded.status,report_json=excluded.report_json''',
                (report['run_id'],report['started_at'],report.get('ended_at'),report['status'],canonical(report)))
    finally:c.close()


def bridge(args, timeout=90):
    """One owned child, depth 1, no retries, shell=False, explicit environment."""
    if os.environ.get('HAPA_PILOT_CHILD'):
        raise ValueError('worker_reentry_refused')
    env = {'HOME':str(Path.home()), 'PATH':'/usr/bin:/bin', 'LANG':'en_US.UTF-8', 'HAPA_PILOT_CHILD':'1'}
    p = subprocess.Popen(['/usr/bin/osascript','-l','JavaScript',str(ROOT/'apple_notes_reader.js'),*args],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env,
                         start_new_session=True)
    try:
        out, err = p.communicate(timeout=timeout)
        if p.returncode:
            if args[0]=='capture' and len(args)>=4:
                (Path(args[3])/'bridge-error.txt').write_bytes(err)
            # Do not put potential source text or account data in shared errors.
            raise RuntimeError('notes_bridge_failed_exit_'+str(p.returncode))
        if len(out) > 32*1024*1024:
            raise ValueError('bridge_payload_too_large')
        return json.loads(out)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.communicate(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.communicate(timeout=3)


def commit_capture(root, account_id, captured, stage):
    if captured.get('status') != 'captured':
        raise ValueError('capture_not_stable')
    source = captured['source']
    if source.get('locked'):
        raise ValueError('locked_source_refused')
    source_id = digest(['apple-notes', account_id, source['id']])
    assets = []
    for a in captured['attachments']:
        a = dict(a)
        if not re.fullmatch(r'asset-[0-9]{5}', a['path']):
            raise ValueError('invalid_asset_path')
        path = stage/a['path']
        if a['status'] == 'saved' and path.is_file() and not path.is_symlink():
            path.chmod(0o600)
            a.update(sha256=file_digest(path), bytes=path.stat().st_size)
        else:
            a['status'] = 'unavailable'
        assets.append(a)
    for name, key in [('body.html','html'),('body.txt','text')]:
        if captured.get(key) is None: continue
        try: encoded=captured[key].encode('utf-8')
        except UnicodeEncodeError:
            if key!='html':raise
            # Apple Events can return malformed UTF-16 code units in HTML.
            # Preserve them exactly as JSON escapes; never replace silently.
            name='body.html.json'
            encoded=(json.dumps(captured[key],ensure_ascii=True)+'\n').encode('ascii')
        p = stage/name
        with p.open('xb') as f:
            os.chmod(p,0o600)
            f.write(encoded)
            f.flush(); os.fsync(f.fileno())
    metadata = dict(contract=CONTRACT, profile_id='pilot:calder', connector='apple-notes-jxa-v1',
                    account_id=account_id, source=source, assets=assets,
                    attachment_inventory_complete=captured.get('attachment_inventory_complete',True),
                    bodies={n:file_digest(stage/n) for n in ('body.html','body.html.json','body.txt') if (stage/n).exists()})
    revision = digest(metadata)
    metadata.update(source_id=source_id, revision_id=revision)
    write_json(stage/'source.json',metadata)
    fidelity = 'partial' if captured.get('html') is None or (stage/'body.html.json').exists() or not captured.get('attachment_inventory_complete',True) or any(a['status'] != 'saved' for a in assets) else 'captured-unreviewed'
    write_json(stage/'fidelity.json',dict(status=fidelity, text='exported', html='exported_escaped_json' if (stage/'body.html.json').exists() else 'exported' if captured.get('html') is not None else 'unavailable',
               rich_structure='not_verified', native_database='not_captured', attachments=assets))
    dest = root/'sources'/source_id/revision
    private_dir(dest.parent)
    if dest.exists():
        # Crash between filesystem commit and SQLite commit is recoverable by replay.
        existing = json.loads(secure_file(dest/'source.json').read_text())
        if existing != metadata:
            raise ValueError('revision_collision')
        for n,h in metadata['bodies'].items():
            if file_digest(secure_file(dest/n)) != h:
                raise ValueError('existing_bundle_corrupt')
        for a in assets:
            if a['status']=='saved' and file_digest(secure_file(dest/a['path'])) != a['sha256']:
                raise ValueError('existing_asset_corrupt')
    else:
        stage.rename(dest)
    c = connect(root,True)
    try:
        with c:
            existed = c.execute('SELECT 1 FROM revisions WHERE source_id=? AND id=?',(source_id,revision)).fetchone()
            c.execute('INSERT OR IGNORE INTO revisions VALUES (?,?,?,?,?,?,?,?)',
                      (revision,source_id,canonical(metadata),source['title'],captured['text'],
                       str(dest.relative_to(root)),fidelity,now()))
            c.execute('INSERT INTO sources VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET current_revision=excluded.current_revision,last_seen=excluded.last_seen',
                      (source_id,source['id'],account_id,revision,now()))
            c.execute('DELETE FROM source_fts WHERE source_id=?',(source_id,))
            c.execute('INSERT INTO source_fts VALUES (?,?,?)',(source_id,source['title'],captured['text']))
        return {'source_id':source_id,'revision_id':revision,'result':'unchanged' if existed else 'captured','fidelity':fidelity}
    finally:
        c.close()


def ingest(root, account_id, limit, include_shared=False, dry_run=False, reconcile=False):
    started = now(); run_id = secrets.token_hex(12)
    with locked(root):
        inventory = bridge(['inventory', account_id])
        folders = {f['id']:f for f in inventory['folders']}
        notes = inventory['notes']
        if len({n['id'] for n in notes}) != len(notes):
            raise ValueError('duplicate_native_ids')
        if dry_run:
            return dict(ok=True,dry_run=True,discovered=len(notes),locked=sum(n['locked'] for n in notes),
                        shared=sum(n['shared'] for n in notes),limit=limit)
        run_dir=private_dir(root/'runs'/run_id)
        write_json(run_dir/'inventory.json',inventory)
        counts=Counter(); results=[]
        c=connect(root,True)
        known={r['native_id']:(json.loads(r['metadata_json']),r['fidelity']) for r in c.execute(
            'SELECT s.native_id,r.metadata_json,r.fidelity FROM sources s JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision WHERE s.account_id=?',(account_id,))}
        with c:
            c.execute('INSERT INTO runs VALUES (?,?,?,?,?)',(run_id,started,None,'running',canonical({'run_id':run_id,'status':'running'})))
        c.close()
        report={}
        try:
            for n in notes:
                folder=folders.get(n['folder_id'],{})
                reason = ('locked' if n['locked'] else
                          'shared_held' if (n['shared'] or folder.get('shared')) and not include_shared else
                          'deleted_held' if any(p.casefold()=='recently deleted' for p in folder.get('path',[])) else
                          'outside_sample' if limit and counts['attempted']>=limit else None)
                if reason:
                    counts[reason]+=1
                    results.append({'native_id':n['id'],'result':reason})
                    continue
                counts['attempted']+=1
                expected=dict(n,folder_path=folder.get('path',[]))
                prior=known.get(n['id'])
                if not reconcile and prior and prior[0]['source']==expected:
                    counts['unchanged']+=1
                    if prior[1]=='partial': counts['partial']+=1
                    results.append({'source_id':prior[0]['source_id'],'revision_id':prior[0]['revision_id'],'result':'unchanged'})
                    continue
                stage=Path(tempfile.mkdtemp(prefix=run_id+'-',dir=root/'staging'))
                try:
                    try:
                        cap=bridge(['capture',account_id,n['id'],str(stage),str(run_dir/'inventory.json')],timeout=30)
                    except (subprocess.TimeoutExpired,RuntimeError) as capture_error:
                        # bridge has reaped its owned process group. Inspect its
                        # checkpoint; never retry a timed-out note automatically.
                        checkpoint=stage/'capture.json'
                        if not checkpoint.is_file() or checkpoint.is_symlink(): raise
                        cap=json.loads(checkpoint.read_text())
                        cap['attachment_inventory_complete']=False
                        counts['attachment_timeouts' if isinstance(capture_error,subprocess.TimeoutExpired) else 'attachment_errors']+=1
                    if cap['source']['id']!=n['id']: raise ValueError('capture_identity_mismatch')
                    cap['source']['folder_path']=folder.get('path',[])
                    result=commit_capture(root,account_id,cap,stage)
                    counts[result['result']]+=1
                    if result['fidelity']=='partial': counts['partial']+=1
                    results.append(result)
                except (RuntimeError,ValueError,subprocess.TimeoutExpired,OSError) as e:
                    counts['failed']+=1
                    results.append({'native_id':n['id'],'result':'failed','error_type':type(e).__name__})
                    if (stage/'bridge-error.txt').exists():
                        shutil.copyfile(stage/'bridge-error.txt',run_dir/('error-'+str(counts['attempted'])+'.txt'))
                    # Timeout requires investigation before any more child creation.
                    if isinstance(e,subprocess.TimeoutExpired): raise
                finally:
                    if stage.exists(): shutil.rmtree(stage)
                with (run_dir/'progress.jsonl').open('a') as f:
                    f.write(canonical({'completed':counts['attempted'], 'result':results[-1]})+'\n')
                print(canonical({'stage':'capture','processed':counts['attempted'],'total':len(notes),'counts':dict(counts)}),file=sys.stderr,flush=True)
            report={'ok':counts['failed']==0,'run_id':run_id,'status':'partial' if counts['failed'] else 'complete_with_gaps' if any(counts[k] for k in ('partial','locked','shared_held','deleted_held')) else 'complete',
                    'discovered':len(notes),'counts':dict(counts),'results':results,'started_at':started,'ended_at':now()}
        finally:
            if not report:
                report={'ok':False,'run_id':run_id,'status':'interrupted','discovered':len(notes),'counts':dict(counts),
                        'results':results,'started_at':started,'ended_at':now()}
            write_json(run_dir/'report.json',report)
            c=connect(root,True)
            with c:
                c.execute('UPDATE runs SET ended_at=?,status=?,report_json=? WHERE id=?',
                          (now(),report['status'],canonical({k:v for k,v in report.items() if k!='results'}),run_id))
            c.close()
        return {k:v for k,v in report.items() if k!='results'}


def search(root, query='', limit=50):
    c=connect(root)
    try:
        limit=max(1,min(int(limit),100))
        if query.strip():
            tokens=re.findall(r'\w+',query)[:16]
            if not tokens: return []
            match=' AND '.join('"'+t.replace('"','""')+'"' for t in tokens)
            rows=c.execute('''SELECT r.source_id,r.id revision_id,r.title,r.fidelity,r.captured_at,
                substr(r.text,1,320) excerpt FROM source_fts f JOIN sources s ON s.id=f.source_id
                JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision
                WHERE source_fts MATCH ? ORDER BY rank LIMIT ?''',(match,limit))
        else:
            rows=c.execute('''SELECT r.source_id,r.id revision_id,r.title,r.fidelity,r.captured_at,
                substr(r.text,1,320) excerpt FROM sources s JOIN revisions r ON r.source_id=s.id
                AND r.id=s.current_revision ORDER BY r.captured_at DESC LIMIT ?''',(limit,))
        return [dict(r) for r in rows]
    finally: c.close()


def snapshot_text(root, account_id, include_shared=False):
    """Fast preservation of all eligible plaintext before slower rich export.

    Never replaces a richer existing revision with a poorer representation.
    A mixed/locked/deleted scope refuses bulk access before reading any bodies.
    """
    with locked(root):
        started=now(); run_id=secrets.token_hex(12)
        inv=bridge(['inventory',account_id])
        folders={f['id']:f for f in inv['folders']}
        for n in inv['notes']:
            folder=folders.get(n['folder_id'])
            if not folder or n['locked'] or ((n['shared'] or folder['shared']) and not include_shared) or any(x.casefold()=='recently deleted' for x in folder['path']):
                raise ValueError('bulk_scope_requires_all_notes_eligible')
        rows=bridge(['text-snapshot',account_id])
        mapping={r['id']:r for r in rows}
        if set(mapping)!={n['id'] for n in inv['notes']}: raise ValueError('snapshot_inventory_mismatch')
        run_dir=private_dir(root/'runs'/run_id); write_json(run_dir/'inventory.json',inv)
        c=connect(root); known={r['native_id'] for r in c.execute('SELECT native_id FROM sources WHERE account_id=?',(account_id,))}; c.close()
        counts=Counter(); results=[]
        for n in inv['notes']:
            row=mapping[n['id']]
            if n['id'] in known:
                counts['existing_preserved']+=1; continue
            if row['before']!=row['after'] or row['before']!=n['modified_at']:
                counts['unstable']+=1; continue
            cap={'status':'captured','source':dict(n,folder_path=folders[n['folder_id']]['path']),
                 'html':None,'text':row['text'],'attachments':[],'attachment_inventory_complete':False}
            stage=Path(tempfile.mkdtemp(prefix=run_id+'-',dir=root/'staging'))
            try:
                results.append(commit_capture(root,account_id,cap,stage)); counts['text_captured']+=1
            finally:
                if stage.exists(): shutil.rmtree(stage)
        report={'ok':not counts['unstable'],'run_id':run_id,'status':'text_preserved_rich_capture_pending',
                'discovered':len(inv['notes']),'counts':dict(counts),'started_at':started,'ended_at':now()}
        write_json(run_dir/'report.json',dict(report,results=results))
        c=connect(root,True)
        try:
            with c: c.execute('INSERT INTO runs VALUES (?,?,?,?,?)',(run_id,started,now(),report['status'],canonical(report)))
        finally: c.close()
        return report


def enrich_html(root,account_id,limit=0,text_only=False):
    """Bounded bulk HTML capture; errors leave preserved plaintext intact."""
    with locked(root):
        run_id=secrets.token_hex(12); started=now(); run_dir=private_dir(root/'runs'/run_id)
        c=connect(root)
        records={r['native_id']:dict(r) for r in c.execute('SELECT s.native_id,r.* FROM sources s JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision WHERE s.account_id=?',(account_id,))}
        c.close()
        pending=[native for native,r in records.items() if not set(json.loads(r['metadata_json'])['bodies']) & {'body.html','body.html.json'}]
        if text_only:
            attachment_notes={r['id'] for r in bridge(['attachment-inventory',account_id]) if r['attachments']}
            pending=[native for native in pending if native not in attachment_notes]
        if limit: pending=pending[:limit]
        counts=Counter(); failures=[]; batch_number=0
        record_run(root,{'ok':True,'run_id':run_id,'started_at':started,'status':'html_capture_running','selected':len(pending),'counts':{}})
        def batch(ids,depth=0):
            nonlocal batch_number
            batch_number+=1
            request=run_dir/('batch-'+str(batch_number)+'.json'); write_json(request,ids)
            try: rows=bridge(['html-batch',account_id,str(request)],timeout=20)
            except (RuntimeError,ValueError,subprocess.TimeoutExpired) as e:
                # Own/reap child before a new independent sub-scope. No retries
                # of the same batch. Max split depth 4, each leaf tried once.
                if len(ids)>1 and not isinstance(e,subprocess.TimeoutExpired):
                    mid=len(ids)//2; batch(ids[:mid],depth+1); batch(ids[mid:],depth+1)
                else:
                    counts['html_unavailable']+=len(ids); failures.extend(ids)
                return
            if {r['id'] for r in rows}!=set(ids): raise ValueError('batch_identity_mismatch')
            for row in rows:
                previous=records[row['id']]; meta=json.loads(previous['metadata_json'])
                if row['before']!=row['after'] or row['before']!=meta['source']['modified_at']:
                    counts['unstable']+=1; continue
                stage=Path(tempfile.mkdtemp(prefix=run_id+'-',dir=root/'staging'))
                try:
                    for a in meta['assets']:
                        if a['status']=='saved': private_copy(root/previous['bundle']/a['path'],stage/a['path'])
                    commit_capture(root,account_id,{'status':'captured','source':meta['source'],'text':previous['text'],
                        'html':row['html'],'attachments':meta['assets'],
                        'attachment_inventory_complete':meta.get('attachment_inventory_complete',False)},stage)
                    counts['html_captured']+=1
                finally:
                    if stage.exists(): shutil.rmtree(stage)
            print(canonical({'stage':'html','counts':dict(counts),'selected':len(pending)}),file=sys.stderr,flush=True)
            record_run(root,{'ok':True,'run_id':run_id,'started_at':started,'status':'html_capture_running','selected':len(pending),'counts':dict(counts)})
        for offset in range(0,len(pending),16): batch(pending[offset:offset+16])
        report={'ok':True,'run_id':run_id,'status':'html_capture_finished','counts':dict(counts),'started_at':started,'ended_at':now()}
        write_json(run_dir/'report.json',dict(report,unavailable_ids=failures))
        record_run(root,report)
        return report


def enrich_assets(root,account_id,limit=0,resume_run=None):
    with locked(root):
        run_id=secrets.token_hex(12); started=now(); run_dir=private_dir(root/'runs'/run_id)
        inventory=bridge(['attachment-inventory',account_id]); write_json(run_dir/'inventory.json',inventory)
        recovery=None; recovered_inventory={}
        if resume_run:
            if not re.fullmatch(r'[0-9a-f]{24}',resume_run):raise ValueError('invalid_resume_run')
            prior_run=root/'runs'/resume_run
            receipt=json.loads(secure_file(prior_run/'resume-assets.json').read_text())
            if receipt.get('retained_directory')!='retained-assets':raise ValueError('invalid_recovery_directory')
            recovery=prior_run/'retained-assets'
            recovered_inventory={n['id']:n for n in json.loads(secure_file(prior_run/'inventory.json').read_text())}
        outside_scope=0
        if limit:
            selected=set([n['id'] for n in inventory if n['attachments']][:limit])
            outside_scope=sum(bool(n['attachments']) and n['id'] not in selected for n in inventory)
            inventory=[n for n in inventory if not n['attachments'] or n['id'] in selected]
        c=connect(root)
        records={r['native_id']:dict(r) for r in c.execute('SELECT s.native_id,r.* FROM sources s JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision WHERE s.account_id=?',(account_id,))};c.close()
        counts=Counter(); jobs=[]; locations={}
        counts['deferred_notes']=outside_scope
        record_run(root,{'ok':True,'run_id':run_id,'started_at':started,'status':'attachment_capture_running','counts':{}})
        stage=Path(tempfile.mkdtemp(prefix=run_id+'-',dir=root/'staging'))
        completed=False
        try:
            for note in inventory:
                previous=records.get(note['id'])
                if not previous: counts['unknown_source']+=1;continue
                meta=json.loads(previous['metadata_json'])
                if meta['source']['modified_at']!=note['modified_at']: counts['unstable']+=1;continue
                if recovery and recovered_inventory.get(note['id'])!=note:
                    counts['unstable']+=1;continue
                old={a['id']:a for a in meta['assets']}
                for a in note['attachments']:
                    if a['id'] in old and old[a['id']]['status']=='saved':
                        locations[a['id']]=root/previous['bundle']/old[a['id']]['path'];counts['already_saved']+=1
                    elif recovery:
                        recovered=recovery/digest(a['id'])
                        if recovered.is_file():
                            secure_file(recovered);locations[a['id']]=recovered;counts['recovered']+=1
                        else:counts['unavailable']+=1
                    else:
                        output=stage/digest(a['id']);jobs.append({'id':a['id'],'note_id':note['id'],'output':str(output)})
            for offset in range(0,len(jobs),8):
                selected=jobs[offset:offset+8]; request=run_dir/('assets-'+str(offset)+'.json');write_json(request,selected)
                checkpoint=stage/('checkpoint-'+str(offset)+'.json')
                try: results=bridge(['save-attachment-batch',account_id,str(request),str(checkpoint)],timeout=25)
                except (RuntimeError,ValueError,subprocess.TimeoutExpired):
                    results=json.loads(checkpoint.read_text()) if checkpoint.is_file() else []
                    counts['batch_errors']+=1
                saved={a['id'] for a in results if a['status']=='saved'}
                for job in selected:
                    path=Path(job['output'])
                    if job['id'] in saved and path.is_file() and not path.is_symlink():locations[job['id']]=path;counts['saved']+=1
                    else: counts['unavailable']+=1
                print(canonical({'stage':'attachments','processed':min(offset+8,len(jobs)),'total':len(jobs),'counts':dict(counts)}),file=sys.stderr,flush=True)
                record_run(root,{'ok':True,'run_id':run_id,'started_at':started,'status':'attachment_capture_running','counts':dict(counts),'processed':min(offset+8,len(jobs)),'total':len(jobs)})
            final={n['id']:n for n in bridge(['attachment-inventory',account_id])}
            for note in inventory:
                previous=records.get(note['id'])
                if not previous:continue
                meta=json.loads(previous['metadata_json'])
                if final.get(note['id'])!=note or meta['source']['modified_at']!=note['modified_at'] or (recovery and recovered_inventory.get(note['id'])!=note):
                    counts['changed_during_capture']+=1;continue
                work=Path(tempfile.mkdtemp(prefix=run_id+'-',dir=root/'staging'))
                assets=[]
                try:
                    for i,a in enumerate(note['attachments']):
                        record=dict(a,path='asset-'+str(i).zfill(5),status='saved' if a['id'] in locations else 'unavailable')
                        if a['id'] in locations:private_copy(locations[a['id']],work/record['path'])
                        assets.append(record)
                    html_path=root/previous['bundle']/'body.html'
                    html_json=root/previous['bundle']/'body.html.json'
                    commit_capture(root,account_id,{'status':'captured','source':meta['source'],'text':previous['text'],
                        'html':html_path.read_text() if html_path.exists() else json.loads(html_json.read_text()) if html_json.exists() else None,'attachments':assets,'attachment_inventory_complete':True},work)
                    counts['notes_reconciled']+=1
                finally:
                    if work.exists():shutil.rmtree(work)
            report={'ok':True,'run_id':run_id,'status':'complete_with_gaps' if any(counts[k] for k in ('unavailable','unstable','changed_during_capture','unknown_source','deferred_notes')) else 'complete',
                    'counts':dict(counts),'started_at':started,'ended_at':now()}
            write_json(run_dir/'report.json',report)
            record_run(root,report)
            completed=True
            return report
        finally:
            if stage.exists() and completed:shutil.rmtree(stage)
            elif stage.exists():
                report={'ok':False,'run_id':run_id,'status':'interrupted_staging_retained','counts':dict(counts),
                        'started_at':started,'ended_at':now(),'staging_path':str(stage)}
                write_json(run_dir/('interruption-'+secrets.token_hex(6)+'.json'),report)
                record_run(root,report)


def item(root, source_id, revision=None):
    c=connect(root)
    try:
        if not revision:
            row=c.execute('SELECT current_revision FROM sources WHERE id=?',(source_id,)).fetchone()
            if not row: raise ValueError('source_not_found')
            revision=row[0]
        row=c.execute('SELECT * FROM revisions WHERE source_id=? AND id=?',(source_id,revision)).fetchone()
        if not row: raise ValueError('revision_not_found')
        out=dict(row); out['metadata']=json.loads(out.pop('metadata_json'))
        out.pop('bundle')
        out['revisions']=[r[0] for r in c.execute('SELECT id FROM revisions WHERE source_id=? ORDER BY captured_at DESC',(source_id,))]
        return out
    finally: c.close()


def verify(root):
    c=connect(root); checked=0; assets=0
    try:
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise ValueError('database_integrity_failed')
        rows=c.execute('SELECT * FROM revisions').fetchall()
        mismatch=c.execute('''SELECT count(*) FROM sources s LEFT JOIN revisions r ON r.source_id=s.id AND r.id=s.current_revision
            LEFT JOIN source_fts f ON f.source_id=s.id WHERE r.id IS NULL OR f.source_id IS NULL OR f.text!=r.text OR f.title!=r.title''').fetchone()[0]
        if mismatch: raise ValueError('index_mismatch')
        # Complete bounded DB work before potentially long media hashing.
        c.close()
        for row in rows:
            meta=json.loads(row['metadata_json']); path=root/row['bundle']
            if path.resolve()!=root/'sources'/row['source_id']/row['id']: raise ValueError('bundle_path_mismatch')
            if json.loads(secure_file(path/'source.json').read_text())!=meta: raise ValueError('manifest_mismatch')
            original={k:v for k,v in meta.items() if k not in ('source_id','revision_id')}
            if digest(original)!=row['id']: raise ValueError('revision_digest_mismatch')
            for n,h in meta['bodies'].items():
                if n not in ('body.html','body.html.json','body.txt') or file_digest(secure_file(path/n))!=h: raise ValueError('body_digest_mismatch')
            if (path/'body.txt').read_text()!=row['text']: raise ValueError('indexed_text_mismatch')
            for a in meta['assets']:
                if a['status']=='saved':
                    if not re.fullmatch(r'asset-[0-9]{5}',a['path']) or file_digest(secure_file(path/a['path']))!=a['sha256']:
                        raise ValueError('asset_digest_mismatch')
                    assets+=1
            checked+=1
        return dict(ok=True,verified_revisions=checked,verified_assets=assets)
    finally: c.close()


def asset(root, source_id, revision, index):
    if not re.fullmatch(r'[0-9a-f]{64}',source_id) or not re.fullmatch(r'[0-9a-f]{64}',revision):
        raise ValueError('invalid_reference')
    record=item(root,source_id,revision)
    if not isinstance(index,int) or isinstance(index,bool) or not 0<=index<len(record['metadata']['assets']):
        raise ValueError('invalid_asset_index')
    a=record['metadata']['assets'][index]
    if a['status']!='saved' or not re.fullmatch(r'asset-[0-9]{5}',a['path']): raise ValueError('asset_unavailable')
    path=root/'sources'/source_id/revision/a['path']
    secure_file(path)
    if not path.resolve().is_relative_to(root.resolve()) or file_digest(path)!=a['sha256']:
        raise ValueError('asset_integrity_failed')
    return path,a.get('name') or a['path']


def backup(root):
    with locked(root):
        verified=verify(root)
        dest=private_dir(root/'backups'/secrets.token_hex(12))
        c=connect(root); b=sqlite3.connect(dest/'pilot-sources.sqlite3')
        try: c.backup(b)
        finally: b.close(); c.close()
        shutil.copytree(root/'sources',dest/'sources',copy_function=private_copy)
        shutil.copytree(root/'runs',dest/'runs',copy_function=private_copy)
        result=verify(dest)
        write_json(dest/'backup-receipt.json',dict(ok=True,created_at=now(),verification=result,
                   scope='same-volume recovery copy; not independent disaster backup'))
        return dict(ok=True,path=str(dest),verification=result,independent_backup=False)


def reconcile_runs(root,apply=False):
    with locked(root):
        c=connect(root,apply)
        try:
            rows=c.execute("SELECT * FROM runs WHERE status='running' OR status LIKE '%_running'").fetchall()
            if apply:
                with c:
                    for row in rows:
                        report=json.loads(row['report_json'])
                        report.update(previous_status=row['status'],status='interrupted',ok=False,
                                      ended_at=now(),reconciliation='Owner confirmed no importer holds the exclusive lock; completed source records retained.')
                        write_json(root/'runs'/row['id']/('reconciliation-'+secrets.token_hex(6)+'.json'),report)
                        c.execute('UPDATE runs SET status=?,ended_at=?,report_json=? WHERE id=?',('interrupted',report['ended_at'],canonical(report),row['id']))
            return dict(ok=True,applied=apply,interrupted_runs=len(rows))
        finally:c.close()


def manifest():
    return dict(contract=CONTRACT,status='local-private-prototype',namespace='pilot',
                cli='second_brain.py pilot --help',ui='/pilot-sources.html',
                private_http='/v1/pilots/read',policy=POLICY,
                auth='same-UID CLI or bounded first-party loopback session; no agent grants')


def same_origin(h):
    authority='127.0.0.1:'+str(h.server.server_address[1])
    return (h.client_address[0]=='127.0.0.1' and h.server.server_address[0]=='127.0.0.1'
            and h.headers.get('Host')==authority and h.headers.get('Origin')=='http://'+authority
            and h.headers.get('Sec-Fetch-Site')=='same-origin'
            and h.headers.get('X-Hapa-Pilot-Intent')=='owner-read')


def http_request(h):
    def reply(payload,code=200,cookie=None):
        body=canonical(payload).encode(); h.send_response(code)
        for k,v in [('Content-Type','application/json'),('Content-Length',str(len(body))),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff')]: h.send_header(k,v)
        if cookie: h.send_header('Set-Cookie',cookie)
        h.end_headers(); h.wfile.write(body)
    try:
        if not same_origin(h): return reply({'ok':False,'error':'owner_origin_required'},403)
        if h.headers.get('Transfer-Encoding'): return reply({'ok':False,'error':'invalid_body'},400)
        length=int(h.headers.get('Content-Length','0'))
        if not 0<=length<=4096: return reply({'ok':False,'error':'invalid_body'},400)
        if h.path=='/v1/pilots/session':
            if length: return reply({'ok':False,'error':'empty_body_required'},400)
            # No session authority in response data, JS, URLs or logs.
            token=secrets.token_urlsafe(32)
            with SESSION_LOCK:
                for key in list(SESSIONS):
                    if SESSIONS[key]<time.monotonic(): del SESSIONS[key]
                if len(SESSIONS)>=128: return reply({'ok':False,'error':'session_limit'},429)
                SESSIONS[token]=time.monotonic()+1800
            return reply({'ok':True},cookie='hapa_pilot='+token+'; HttpOnly; SameSite=Strict; Path=/v1/pilots/; Max-Age=1800')
        if h.path!='/v1/pilots/read': return reply({'ok':False,'error':'unknown_route'},404)
        cookie=SimpleCookie(); cookie.load(h.headers.get('Cookie',''))
        token=cookie.get('hapa_pilot'); token=token.value if token else ''
        with SESSION_LOCK: valid=SESSIONS.get(token,0)>time.monotonic()
        if not valid: return reply({'ok':False,'error':'owner_session_required','pre_dispatch':True},401)
        data=json.loads(h.rfile.read(length)) if length else {}
        if not isinstance(data,dict): raise ValueError('object_required')
        if set(data)-{'op','query','limit','source_id','revision_id','asset_index'}: raise ValueError('unknown_fields')
        if 'query' in data and not isinstance(data['query'],str): raise ValueError('string_query_required')
        root=root_path()
        if data.get('op')=='status': result=status(root)
        elif data.get('op')=='search': result={'ok':True,'items':search(root,data.get('query',''),data.get('limit',50))}
        elif data.get('op')=='item': result={'ok':True,'item':item(root,data['source_id'],data.get('revision_id'))}
        elif data.get('op')=='asset':
            path,name=asset(root,data['source_id'],data['revision_id'],data['asset_index'])
            h.send_response(200)
            h.send_header('Content-Type','application/octet-stream')
            h.send_header('Content-Length',str(path.stat().st_size))
            h.send_header('Content-Disposition',"attachment; filename*=UTF-8''"+quote(name,safe=''))
            h.send_header('Cache-Control','no-store'); h.send_header('X-Content-Type-Options','nosniff'); h.end_headers()
            with path.open('rb') as f: shutil.copyfileobj(f,h.wfile)
            return
        else: raise ValueError('unknown_read')
        return reply(result)
    except (ValueError,KeyError,TypeError,OSError,sqlite3.Error):
        return reply({'ok':False,'error':'pilot_read_unavailable'},400)


def main(argv=None,db_default=None):
    os.umask(0o077)
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root',type=Path,default=root_path())
    sub=p.add_subparsers(dest='op',required=True)
    for op in ('manifest','status','accounts','verify','backup'): sub.add_parser(op)
    s=sub.add_parser('reconcile-runs');s.add_argument('--apply',action='store_true')
    s=sub.add_parser('init'); s.add_argument('--actor-id',required=True); s.add_argument('--owner-db',type=Path,default=db_default)
    s=sub.add_parser('import-notes'); s.add_argument('--account-id',required=True); s.add_argument('--limit',type=int,default=0); s.add_argument('--include-shared',action='store_true'); s.add_argument('--dry-run',action='store_true'); s.add_argument('--reconcile',action='store_true',help='Re-export unchanged sources and retry incomplete attachments')
    s=sub.add_parser('snapshot-text'); s.add_argument('--account-id',required=True); s.add_argument('--include-shared',action='store_true')
    s=sub.add_parser('enrich-html'); s.add_argument('--account-id',required=True); s.add_argument('--limit',type=int,default=0); s.add_argument('--text-only',action='store_true',help='Only notes without native attachments; avoids expensive inline-media conversion')
    s=sub.add_parser('enrich-assets'); s.add_argument('--account-id',required=True);s.add_argument('--limit',type=int,default=0,help='Maximum attachment-bearing notes; zero means all');s.add_argument('--resume-run',help='Register a preserved attachment export run without re-exporting media')
    s=sub.add_parser('search'); s.add_argument('query',nargs='?',default=''); s.add_argument('--limit',type=int,default=50)
    s=sub.add_parser('item'); s.add_argument('source_id'); s.add_argument('--revision')
    args=p.parse_args(argv)
    try:
        if args.op=='manifest': result=manifest()
        elif args.op=='init': result=init(args.root,args.owner_db,args.actor_id)
        elif args.op=='accounts': result={'ok':True,'accounts':bridge(['accounts'])}
        elif args.op=='status': result=status(args.root)
        elif args.op=='import-notes':
            if args.limit<0: raise ValueError('invalid_limit')
            result=ingest(args.root,args.account_id,args.limit,args.include_shared,args.dry_run,args.reconcile)
        elif args.op=='snapshot-text': result=snapshot_text(args.root,args.account_id,args.include_shared)
        elif args.op=='enrich-html': result=enrich_html(args.root,args.account_id,args.limit,args.text_only)
        elif args.op=='enrich-assets': result=enrich_assets(args.root,args.account_id,args.limit,args.resume_run)
        elif args.op=='search': result={'ok':True,'items':search(args.root,args.query,args.limit)}
        elif args.op=='item': result={'ok':True,'item':item(args.root,args.source_id,args.revision)}
        elif args.op=='verify': result=verify(args.root)
        elif args.op=='reconcile-runs': result=reconcile_runs(args.root,args.apply)
        else: result=backup(args.root)
        print(canonical(result)); return 0 if result.get('ok',True) else 1
    except (ValueError,RuntimeError,OSError,sqlite3.Error,subprocess.TimeoutExpired) as e:
        print(canonical({'ok':False,'error':type(e).__name__,'message':str(e) if isinstance(e,(ValueError,RuntimeError)) else 'operation_failed'}))
        return 1


if __name__=='__main__':
    raise SystemExit(main(db_default=ROOT/'hapa_second_brain.db'))
