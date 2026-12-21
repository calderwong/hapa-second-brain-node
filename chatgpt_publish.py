"""Rehearse a bounded owner transaction, then install the pinned and checked edition.

The destination is always the configured, existing owner. All promoted tables
are enumerated. No ATTACH, schema copied from a file into the live database,
file replacement, background loops, or subprocesses. Source reads are pinned.
"""
from contextlib import closing
from pathlib import Path
from time import monotonic
import argparse
import os
import sqlite3

from chatgpt_archive import (GIB, connection, digest, encode, file_sha, guard, lock,
                             now, parse, require, stamp, write)
from chatgpt_owner import (TABLES, IDENTITY, RECIPE, affected, baseline, plain, put,
                           rows_pin, schema, stored_pin)

NORMAL_ORDER=('ai_chat_sources','ai_chat_threads','ai_chat_messages','ai_chat_turns',
              'hapa_turn_cards','ai_chat_assets','contribution_occurrences')


def read(path):
    require(path.resolve()==path and path.is_file() and not path.stat().st_mode&0o077,'expected_private_receipt')
    return parse(path.read_bytes())


def owner_path(cfg):
    p=Path(read(cfg)['database'])
    require(p.is_file() and p.resolve()==p and p.stat().st_size>4096 and p.stat().st_nlink==1,'registered_owner_only')
    return p


def scope_rows(c,table):
    return c.execute(f'SELECT * FROM {table} WHERE {affected(table)} ORDER BY {IDENTITY[table]}')


def history_rows(c,ed):
    return c.execute("""SELECT h.* FROM contribution_occurrence_history h
        JOIN contribution_occurrences o USING(event_key) WHERE o.platform='chatgpt' AND h.saved_utc=?
        ORDER BY h.event_key,h.revision""",(ed['created'],))


def assert_history(src,ed,sink,pin):
    n=0
    keys=set()
    events={x['event_key']:tuple(x) for x in scope_rows(sink,'contribution_occurrences')}
    for r in history_rows(src,ed):
        old=parse(r['prior_json'])
        key=r['event_key']
        values=tuple(old[k[1]] for k in sink.execute('pragma table_info(contribution_occurrences)'))
        require(key not in keys and values==events.get(key),'unbound_history_record')
        keys.add(key)
        n+=1
    require(n==pin['prior']['contribution_occurrences'][0],'partial_occurrence_history')


def validate_artifacts(home,src,owner,pin):
    guard(home,monotonic()+1800)
    reader=read(home/'restored-readback.json')
    eid=pin['edition']
    require(pin['recipe']==RECIPE and reader['edition']==eid and reader['root']==pin['root']
            and reader['level']=='restored' and pin['root']==digest(encode(pin['prepared'])),
            'missing_reconstruction')
    ed=src.execute('SELECT * FROM chatgpt_archive_editions WHERE edition=?',(eid,)).fetchone()
    require(ed and ed['state']=='prepared' and ed['recipe']==RECIPE and
            pin['prior']==parse(ed['baseline']) and ed['comparison']==file_sha(home/'reconciliation.json'),
            'prepare_evidence_changed')
    require(stored_pin(src,eid)==pin['prepared'],'changed_candidate')
    require(baseline(owner)==pin['prior'],'affected_rows_changed')
    assert_history(src,ed,owner,pin)
    with closing(connection(home/'integrity.sqlite',readonly=True)) as inventory:
        a=inventory.execute('SELECT * FROM edition').fetchone()
        source=parse(a['pin'])
        require(a['id']==eid and a['container']==ed['archive_digest'] and
                stamp(Path(source['path']))==source['stamp'], 'archive_moved')
    return ed


def import_rows(dst,src,table):
    active={r[IDENTITY[table]]:tuple(r) for r in scope_rows(dst,table)}
    changed=new=0
    for r in scope_rows(src,table):
        key=r[IDENTITY[table]]
        old=active.pop(key,None)
        if old==tuple(r):
            continue
        if old is not None:
            changed+=1
            put(dst,table,dict(r),IDENTITY[table])
        else:
            new+=1
            # A collision outside this platform must fail instead of moving it.
            put(dst,table,dict(r))
    require(not active, 'would_drop_prior_identity')
    return dict(changed=changed,new=new)


def append_records(dst,src,ed):
    for table in TABLES:
        clause='projection IN (SELECT projection FROM chatgpt_archive_inputs WHERE edition=?)' if table=='chatgpt_input_fts' else 'edition=?'
        cursor=src.execute(f'SELECT * FROM {table} WHERE {clause}',(ed['edition'],))
        marks=','.join('?' for _ in cursor.description)
        dst.executemany(f'INSERT INTO {table} VALUES({marks})',cursor)
    dst.executemany('INSERT INTO contribution_occurrence_history VALUES(?,?,?,?)',history_rows(src,ed))


def apply_transaction(dst,src,ed,pin,home,deadline,*,testing=False):
    require(dst.in_transaction,'owner_lock_required')
    require(baseline(dst)==pin['prior'],'owner_projection_moved')
    schema(dst)
    require(dst.execute('SELECT 1 FROM chatgpt_archive_editions').fetchone() is None,
            'prior_generation_requires_continuation')
    changes={}
    guard(home,deadline)
    append_records(dst,src,ed)
    for table in NORMAL_ORDER:
        guard(home,deadline)
        if table=='ai_chat_turns':
            require(not dst.execute("SELECT 1 FROM ai_chat_turns WHERE platform='chatgpt' AND turn_index<0").fetchone(),
                    'invalid_original_positions')
            dst.execute("UPDATE ai_chat_turns SET turn_index=-1-turn_index WHERE platform='chatgpt'")
        changes[table]=import_rows(dst,src,table)
    dst.execute('DELETE FROM ai_turn_fts WHERE '+affected('ai_turn_fts'))
    dst.executemany('INSERT INTO ai_turn_fts VALUES(?,?,?,?,?,?)',scope_rows(src,'ai_turn_fts'))
    require(stored_pin(dst,ed['edition'])==pin['prepared'],'in_transaction_readback')
    plain(dst,'chatgpt_archive_heads',ed['account'],ed['edition'],pin['root'],now())
    activity=dict(dst.execute('SELECT * FROM chatgpt_current_activity WHERE edition=?',(ed['edition'],)).fetchone())
    require(activity['submissions']==pin['prepared']['chatgpt_archive_inputs'][0], 'active_pointer_disagreement')
    require(dst.in_transaction, 'unexpected_commit')
    guard(home,deadline)
    return dict(edition=ed['edition'],root=pin['root'],changes=changes,activity=activity)


def trial(src,owner,ed,home,pin,deadline):
    # A transient, in-memory transaction over the actual affected rows. No
    # second media tree, no third copy of the database and no live writer lock.
    with closing(sqlite3.connect(':memory:')) as dst:
        dst.row_factory=sqlite3.Row
        dst.execute('PRAGMA foreign_keys=on')
        dst.execute('PRAGMA temp_store=memory')
        dst.execute('PRAGMA max_page_count=524288')
        for table in [*NORMAL_ORDER,'ai_turn_fts','contribution_occurrence_history']:
            ddl=owner.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name=?",(table,)).fetchone()[0]
            require(ddl==src.execute("SELECT sql FROM sqlite_schema WHERE type='table' AND name=?",(table,)).fetchone()[0],
                    'different_legacy_schema')
            dst.execute(ddl)
            if table!='contribution_occurrence_history':
                cursor=scope_rows(owner,table)
                marks=','.join('?' for _ in cursor.description)
                dst.executemany(f'INSERT INTO {table} VALUES({marks})',cursor)
        dst.commit()
        dst.execute('BEGIN IMMEDIATE')
        try:
            result=apply_transaction(dst,src,ed,pin,home,deadline,testing=True)
            require(not dst.execute('PRAGMA foreign_key_check').fetchone(),'candidate_references')
        finally:
            dst.rollback()
        require(baseline(dst)==pin['prior'] and not dst.execute(
           "SELECT 1 FROM sqlite_schema WHERE name='chatgpt_archive_editions'").fetchone(), 'rollback_failed')
        result.update(rolled_back=True,checked=now())
        write(home/'trial.json',result)
        return result


def restore_point(home,owner):
    point=read(home/'rollback'/'point.json')
    backup=home/'rollback'/'before.sqlite'
    require(backup.resolve()==backup and backup.stat().st_size==point['db'][0] and not backup.samefile(owner)
            and not backup.stat().st_mode&0o077 and file_sha(backup)==point['db'][1], 'restore_point_changed')
    st=owner.stat()
    wal=Path(str(owner)+'-wal')
    require([st.st_ino,st.st_size,st.st_mtime_ns]==point['before'] and
            (not wal.exists() or not wal.stat().st_size),'changed_after_certification')
    return point


def install(home,path,src,ed,pin,deadline):
    test=read(home/'trial.json')
    require(test['rolled_back'] and test['root']==pin['root'] and test['edition']==pin['edition'],'rehearsal_required')
    point=restore_point(home,path)
    c=sqlite3.connect(path.as_uri()+'?mode=rw',uri=True,timeout=4)
    with closing(c):
        c.row_factory=sqlite3.Row
        c.execute('pragma foreign_keys=on')
        c.execute('pragma synchronous=FULL')
        c.execute('pragma trusted_schema=off')
        c.execute('pragma temp_store=memory')
        c.execute('pragma cache_size=-131072')
        require(c.execute('pragma journal_mode').fetchone()[0]=='wal','wal_required')
        size=c.execute('pragma page_size').fetchone()[0]
        maximum=(point['db'][0]+5*GIB)//size
        c.execute('pragma max_page_count='+str(maximum))
        c.execute('BEGIN IMMEDIATE')
        try:
            st=path.stat()
            wal=Path(str(path)+'-wal')
            require([st.st_ino,st.st_size,st.st_mtime_ns]==point['before'] and
                    (not wal.exists() or not wal.stat().st_size),'late_owner_change')
            result=apply_transaction(c,src,ed,pin,home,deadline)
            require(all(result[k]==test[k] for k in result),'trial_and_owner_disagree')
            require(not wal.exists() or wal.stat().st_size<6*GIB,'wal_limit')
            c.commit()
        except BaseException:
            c.rollback()
            raise
    with closing(connection(path,readonly=True)) as verify:
        verify.execute('BEGIN')
        require(stored_pin(verify,ed['edition'])==pin['prepared'] and
                dict(verify.execute('SELECT * FROM chatgpt_current_activity').fetchone())==result['activity'],
                'fresh_destination_pin')
    result.update(verified=now(),restore_digest=point['db'][1])
    write(home/'installed.json',result)
    return result


def run(home,config,action):
    deadline=monotonic()+1800
    path=owner_path(config)
    pin=read(home/'prepared.json')
    candidate=home/'restored'/'owner.sqlite'
    require(not path.samefile(candidate),'restore_aliases_live_owner')
    with lock(home),closing(connection(candidate,readonly=True)) as src:
        src.execute('BEGIN')
        with closing(connection(path,readonly=True)) as db:
            db.execute('BEGIN')
            if db.execute("SELECT 1 FROM sqlite_schema WHERE name='chatgpt_archive_heads'").fetchone():
                active=db.execute('SELECT * FROM chatgpt_archive_heads WHERE edition=?',(pin['edition'],)).fetchone()
                require(active and active['verified']==pin['root'] and stored_pin(db,pin['edition'])==pin['prepared'],
                        'unrecognized_installed_generation')
                return dict(edition=active['edition'],status='already_installed',changed=0)
            ed=validate_artifacts(home,src,db,pin)
            if action=='rehearse':
                return trial(src,db,ed,home,pin,deadline)
        require(action=='install','unknown_owner_operation')
        return install(home,path,src,ed,pin,deadline)


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--action',choices=('rehearse','install'),required=True)
    a=ap.parse_args()
    os.umask(0o077)
    print(encode(run(a.work,a.config,a.action)))
