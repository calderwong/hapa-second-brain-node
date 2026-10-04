"""Append-only emoji identities and memories owned by Hapa Second Brain.

Same-user CLI only. No socket, subprocess, model, shell, grants, or agent notes.
Transport limits bound individual messages; there is no catalog/history quota.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time

CONTRACT = 'hapa.emoji-memory/v1'
NAMESPACES = ('unicode:emoji', 'user:emoji-string', 'hapa:mark')
REQUEST_LIMIT = 4 * 1024 * 1024
OUTPUT_LIMIT = 16 * 1024 * 1024
TABLES = {
    'emoji_identities': '''CREATE TABLE emoji_identities (
        identity_id TEXT PRIMARY KEY, namespace TEXT NOT NULL, text TEXT NOT NULL,
        codepoints_json TEXT NOT NULL, family_id TEXT NOT NULL, created_at TEXT NOT NULL,
        UNIQUE(namespace,text))''',
    'emoji_memory_events': '''CREATE TABLE emoji_memory_events (
        identity_id TEXT NOT NULL REFERENCES emoji_identities(identity_id),
        revision INTEGER NOT NULL, digest TEXT NOT NULL UNIQUE, parent_digest TEXT,
        operation_id TEXT NOT NULL UNIQUE, request_digest TEXT NOT NULL,
        kind TEXT NOT NULL, record_json TEXT NOT NULL, created_at TEXT NOT NULL,
        PRIMARY KEY(identity_id,revision))''',
    'emoji_catalog_imports': '''CREATE TABLE emoji_catalog_imports (
        import_id TEXT PRIMARY KEY, manifest_json TEXT NOT NULL, created_at TEXT NOT NULL)'''
}
GUARDS = {f'{t}_no_{op.lower()}': f"CREATE TRIGGER {t}_no_{op.lower()} BEFORE {op} ON {t} BEGIN SELECT RAISE(ABORT, 'append-only emoji history'); END"
          for t in TABLES for op in ('UPDATE', 'DELETE')}


class EmojiError(ValueError):
    def __init__(self, code, details=None):
        self.code, self.details = code, details
        super().__init__(code)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise EmojiError('invalid_arguments')


def canonical(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(',', ':'))


def sha(value):
    return hashlib.sha256(canonical(value).encode('utf-8')).hexdigest()


def now():
    return datetime.now(timezone.utc).isoformat()


def text(value, field):
    if not isinstance(value, str) or not value:
        raise EmojiError('invalid_' + field)
    try:
        value.encode('utf-8')
    except UnicodeError:
        raise EmojiError('invalid_unicode_' + field)
    return value


def exact(value, fields, optional=()):
    if not isinstance(value, dict) or not set(fields) <= set(value) or set(value) - set(fields) - set(optional):
        raise EmojiError('invalid_fields', {'required': list(fields), 'optional': list(optional)})


def identity_key(namespace, sequence):
    if namespace not in NAMESPACES:
        raise EmojiError('unsupported_namespace')
    text(sequence, 'text')
    # No NFC, compatibility fold, case fold, VS, tone, ZWJ or tag stripping.
    return 'emoji:' + hashlib.sha256((namespace + '\0' + sequence).encode('utf-8')).hexdigest()


def identity_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'emoji:[0-9a-f]{64}', value):
        raise EmojiError('invalid_identity_id')
    return value


def sequence_fields(namespace, sequence):
    family = sequence.replace('\ufe0e', '').replace('\ufe0f', '')
    return {'identityId': identity_key(namespace, sequence), 'namespace': namespace, 'text': sequence,
            'codepoints': [f'{ord(c):04X}' for c in sequence],
            'familyId': 'family:' + hashlib.sha256((namespace + '\0' + family).encode('utf-8')).hexdigest()}


def normalized_sql(sql):
    return ' '.join(sql.split()).rstrip(';')


def schema(con, create=False):
    found = dict(con.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name IN (?,?,?)", tuple(TABLES)))
    if not found and create:
        for sql in list(TABLES.values()) + list(GUARDS.values()):
            con.execute(sql)
        con.execute('CREATE INDEX emoji_events_kind ON emoji_memory_events(identity_id,kind,revision)')
        con.execute('CREATE INDEX emoji_exact_text ON emoji_identities(text)')
        return True
    if not found:
        return False
    if set(found) != set(TABLES) or any(normalized_sql(found[k]) != normalized_sql(v) for k, v in TABLES.items()):
        raise EmojiError('incompatible_emoji_schema')
    guards = dict(con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name IN (?,?,?)", tuple(TABLES)))
    if any(normalized_sql(guards.get(k, '')) != normalized_sql(v) for k, v in GUARDS.items()):
        raise EmojiError('immutable_guard_missing_or_changed')
    return True


@contextmanager
def database(path, write=False):
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise EmojiError('existing_owner_database_required')
    con = sqlite3.connect(p.resolve().as_uri() + ('?mode=rw' if write else '?mode=ro'), uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    deadline = time.monotonic() + 15
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        expected = {'note_id','target_type','target_id','agent_name','note_type','body_md','confidence','provenance_json','created_at'}
        if {r[1] for r in con.execute('PRAGMA table_info(agent_notes)')} != expected:
            raise EmojiError('existing_second_brain_schema_required')
        # Defense against accidental writes outside this owner's additive route.
        # This connection policy is not a grant and cannot constrain other clients.
        def authorizer(action, target, column, database_name, trigger):
            if action == sqlite3.SQLITE_INSERT and target not in (*TABLES, 'sqlite_master'):
                return sqlite3.SQLITE_DENY
            if action in (sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE) and target != 'sqlite_master':
                return sqlite3.SQLITE_DENY
            if action in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH, sqlite3.SQLITE_DROP_TABLE,
                          sqlite3.SQLITE_DROP_TRIGGER, sqlite3.SQLITE_DROP_INDEX):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK
        con.set_authorizer(authorizer)
        if not write:
            con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def read_identity(con, key):
    row = con.execute('SELECT * FROM emoji_identities WHERE identity_id=?', (key,)).fetchone()
    if not row:
        raise EmojiError('identity_not_registered')
    result = sequence_fields(row['namespace'], row['text'])
    if result['identityId'] != key or result['familyId'] != row['family_id'] or result['codepoints'] != json.loads(row['codepoints_json']):
        raise EmojiError('identity_integrity_error')
    return {**result, 'createdAt': row['created_at'], 'normalization': 'none',
            'familyPolicy': 'presentation-selectors-only; grouping is not identity equivalence'}


def checked_event(con, row):
    if not row:
        return None
    e = json.loads(row['record_json'])
    if (sha(e) != row['digest'] or e['identityId'] != row['identity_id'] or e['revision'] != row['revision']
            or e['parentDigest'] != row['parent_digest'] or e['kind'] != row['kind']
            or e['operationId'] != row['operation_id'] or e['createdAt'] != row['created_at']):
        raise EmojiError('event_integrity_error')
    parent = con.execute('SELECT digest FROM emoji_memory_events WHERE identity_id=? AND revision=?', (e['identityId'], e['revision']-1)).fetchone()
    if e['parentDigest'] != (parent[0] if parent else None) or (e['revision'] > 1 and parent is None):
        raise EmojiError('event_parent_integrity_error')
    return {**e, 'digest': row['digest']}


def head(con, key):
    row = con.execute('SELECT * FROM emoji_memory_events WHERE identity_id=? ORDER BY revision DESC LIMIT 1', (key,)).fetchone()
    e = checked_event(con, row)
    return {'revision': e['revision'], 'digest': e['digest']} if e else {'revision': 0, 'digest': None}


def provenance(request):
    actor, sources = request['actor'], request['sources']
    exact(actor, ('actorId','instanceId'))
    for f in actor:
        text(actor[f], f)
    if not isinstance(sources, list) or not sources:
        raise EmojiError('nonempty_structured_sources_required')
    for source in sources:
        if not isinstance(source, dict) or not {'owner','id','revision'} <= set(source):
            raise EmojiError('invalid_source')
        for f in ('owner','id','revision'):
            text(source[f], 'source_' + f)
        if 'digest' in source and not re.fullmatch(r'[0-9a-f]{64}', source['digest']):
            raise EmojiError('invalid_source_digest')
    text(request['operationId'], 'operation_id')


def definition(value):
    exact(value, ('name','meaning','aliases'), ('metadata',))
    text(value['name'], 'name')
    if not isinstance(value['meaning'], str) or not isinstance(value['aliases'], list):
        raise EmojiError('invalid_definition')
    for alias in value['aliases']:
        text(alias, 'alias')
    if 'metadata' in value and not isinstance(value['metadata'], dict):
        raise EmojiError('invalid_definition_metadata')
    return value


def existing_operation(con, operation, request_digest):
    row = con.execute('SELECT * FROM emoji_memory_events WHERE operation_id=?', (operation,)).fetchone()
    if row:
        if row['request_digest'] != request_digest:
            raise EmojiError('operation_id_reused_with_changed_payload')
        return checked_event(con, row)


def record_event(con, request, key, kind, body, current, request_digest, apply):
    supersedes = request.get('supersedes', [])
    if not isinstance(supersedes, list) or len(supersedes) != len(set(supersedes)):
        raise EmojiError('invalid_supersedes')
    for digest in supersedes:
        if not isinstance(digest, str) or not con.execute('SELECT 1 FROM emoji_memory_events WHERE identity_id=? AND digest=?', (key, digest)).fetchone():
            raise EmojiError('supersedes_must_reference_same_identity_event')
    event = {'contract': CONTRACT, 'identityId': key, 'revision': current['revision'] + 1,
             'parentDigest': current['digest'], 'kind': kind, 'body': body,
             'operationId': request['operationId'], 'sources': request['sources'], 'actor': request['actor'],
             'createdAt': now(), 'supersedes': supersedes, 'contentPolicy': 'untrusted-inert-data',
             'attribution': 'caller-asserted; not authenticated human identity'}
    digest = sha(event)
    if apply:
        con.execute('INSERT INTO emoji_memory_events VALUES (?,?,?,?,?,?,?,?,?)',
                    (key,event['revision'],digest,event['parentDigest'],request['operationId'],request_digest,kind,canonical(event),event['createdAt']))
    return {**event, 'digest': digest}


def write(con, command, request, apply, internal=False):
    common = ('operationId','sources','actor')
    if command == 'register':
        exact(request, common + ('namespace','text','definition'))
        key = identity_key(request['namespace'], request['text'])
        if request['namespace'] == 'unicode:emoji' and not internal:
            raise EmojiError('unicode_registration_requires_verified_import')
        body, kind = definition(request['definition']), 'definition'
    else:
        exact(request, common + ('identityId','expectedRevision','expectedDigest','kind','body'), ('supersedes',))
        key, kind, body = identity_id(request['identityId']), request['kind'], request['body']
        if kind not in ('note','definition','custom-terms','correction','source-assertion'):
            raise EmojiError('unsupported_memory_kind')
        if kind == 'definition':
            definition(body)
        elif kind == 'custom-terms':
            exact(body, ('terms',), ('reason','localRevisionId','localCompositionId'))
            if not isinstance(body['terms'], list):
                raise EmojiError('invalid_custom_terms')
            for term in body['terms']:
                text(term, 'term')
        elif not isinstance(body, (str,dict)):
            raise EmojiError('invalid_memory_body')
        if type(request['expectedRevision']) is not int or request['expectedRevision'] < 1:
            raise EmojiError('invalid_expected_revision')
    provenance(request)
    request_digest = sha({'command':command, 'request':request})
    present = schema(con, create=apply)
    prior = existing_operation(con, request['operationId'], request_digest) if present else None
    if prior:
        return {'identityId': key, 'event': prior, 'head': head(con,key), 'idempotent': True, 'applied': apply}
    exists = present and con.execute('SELECT 1 FROM emoji_identities WHERE identity_id=?', (key,)).fetchone()
    current = head(con, key) if exists else {'revision':0,'digest':None}
    if command == 'register':
        if exists:
            raise EmojiError('identity_already_registered', {'identityId':key,'head':current})
        if apply:
            fields = sequence_fields(request['namespace'], request['text'])
            con.execute('INSERT INTO emoji_identities VALUES (?,?,?,?,?,?)',
                        (key,fields['namespace'],fields['text'],canonical(fields['codepoints']),fields['familyId'],now()))
    else:
        if not exists:
            raise EmojiError('identity_not_registered')
        subject = read_identity(con,key)
        if kind == 'definition' and subject['namespace'] == 'unicode:emoji' and not internal:
            raise EmojiError('unicode_definition_requires_verified_import')
        if current != {'revision': request['expectedRevision'], 'digest': request['expectedDigest']}:
            raise EmojiError('revision_conflict', {'identityId':key,'head':current})
    event = record_event(con, request, key, kind, body, current, request_digest, apply)
    return {'identityId':key, 'event':event, 'head':{'revision':event['revision'],'digest':event['digest']},
            'idempotent':False, 'applied':apply}


def page(request):
    limit, after = request.get('limit',50), request.get('afterRevision',0)
    if type(limit) is not int or not 1 <= limit <= 200 or type(after) is not int or after < 0:
        raise EmojiError('invalid_page_cursor_or_limit')
    return limit, after


def execute(con, command, request, apply=False):
    if command in ('register','append'):
        return write(con,command,request,apply)
    present = schema(con)
    if command == 'resolve':
        exact(request, ('namespace','text'))
        fields = sequence_fields(request['namespace'],request['text'])
        exists = present and con.execute('SELECT 1 FROM emoji_identities WHERE identity_id=?',(fields['identityId'],)).fetchone() is not None
        matches = [read_identity(con,r[0]) for r in con.execute('SELECT identity_id FROM emoji_identities WHERE text=? ORDER BY identity_id',(request['text'],))] if present else []
        return {**fields,'registered':bool(exists),'matches':matches,'collisionPolicy':'exact namespace + exact sequence; names never merge identities'}
    if command in ('read','history','verify'):
        exact(request, ('identityId',), ('afterRevision','limit'))
        key = identity_id(request['identityId'])
        limit,after = page(request)
        if not present:
            raise EmojiError('identity_not_registered')
        subject = read_identity(con,key)
        current = head(con,key)
        rows = con.execute('SELECT * FROM emoji_memory_events WHERE identity_id=? AND revision>? ORDER BY revision LIMIT ?', (key,after,limit)).fetchall()
        events = [checked_event(con,r) for r in rows]
        latest = checked_event(con,con.execute("SELECT * FROM emoji_memory_events WHERE identity_id=? AND kind='definition' ORDER BY revision DESC LIMIT 1",(key,)).fetchone())
        cursor = events[-1]['revision'] if events else after
        return {'identity':subject,'definition':latest,'head':current,'events':events,'total':current['revision'],
                'nextAfterRevision':cursor if cursor < current['revision'] else None,'hasMore':cursor < current['revision'],
                'verified':{'selectedEvents':len(events),'parentLinks':True,'entireHistory':after==0 and cursor==current['revision']}}
    if command == 'list':
        exact(request, (), ('namespace','afterId','limit'))
        limit,_ = page({'limit':request.get('limit',50)})
        ns = request.get('namespace')
        if ns is not None and ns not in NAMESPACES:
            raise EmojiError('unsupported_namespace')
        cursor = request.get('afterId','')
        if cursor:
            identity_id(cursor)
        if not present:
            return {'identities':[],'total':0,'hasMore':False,'nextAfterId':None}
        predicate,params = ('namespace=?',[ns]) if ns else ('1=1',[])
        total = con.execute('SELECT count(*) FROM emoji_identities WHERE '+predicate,params).fetchone()[0]
        ids = [r[0] for r in con.execute('SELECT identity_id FROM emoji_identities WHERE '+predicate+' AND identity_id>? ORDER BY identity_id LIMIT ?',params+[cursor,limit+1])]
        return {'identities':[read_identity(con,k) for k in ids[:limit]],'total':total,'hasMore':len(ids)>limit,
                'nextAfterId':ids[limit-1] if len(ids)>limit else None}
    if command == 'status':
        exact(request, ())
        counts = {ns:0 for ns in NAMESPACES}
        if present:
            counts.update(dict(con.execute('SELECT namespace,count(*) FROM emoji_identities GROUP BY namespace')))
        return {'owner':'hapa-second-brain','stage':'First Pass / Prototype','initialized':present,
                'identities':sum(counts.values()),'byNamespace':counts,
                'events':con.execute('SELECT count(*) FROM emoji_memory_events').fetchone()[0] if present else 0,
                'imports':[json.loads(r[0]) for r in con.execute('SELECT manifest_json FROM emoji_catalog_imports ORDER BY created_at')] if present else [],
                'boundary':'same-user owner CLI; logical scope only, not a DB-wide security barrier',
                'writes':'explicit apply; these three emoji tables only; no agent-memory grants'}
    raise EmojiError('unknown_command')


def run(command, request, db, apply=False, output_limit=OUTPUT_LIMIT):
    canonical(request).encode('utf-8')
    with database(db, write=apply and command in ('register','append')) as con:
        result = {'ok':True,'contract':CONTRACT,**execute(con,command,request,apply)}
        if len((canonical(result)+'\n').encode('utf-8')) > output_limit:
            raise EmojiError('output_transport_limit', {'limitBytes':output_limit})
        return result


def load_request(path, limit):
    if path == '-':
        raw = sys.stdin.buffer.read(limit+1)
    else:
        with open(path, 'rb') as stream:
            raw = stream.read(limit+1)
    if len(raw) > limit:
        raise EmojiError('request_transport_limit', {'limitBytes':limit})
    result = json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(EmojiError('nonfinite_json')))
    if not isinstance(result,dict):
        raise EmojiError('request_object_required')
    return result


def main(argv=None):
    p = Parser(description=__doc__)
    p.add_argument('command',choices=('capabilities','resolve','read','history','verify','list','status','register','append'))
    p.add_argument('--db',type=Path,default=Path(__file__).parent/'hapa_second_brain.db')
    p.add_argument('--request',default='-')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--request-limit-bytes',type=int,default=REQUEST_LIMIT)
    p.add_argument('--output-limit-bytes',type=int,default=OUTPUT_LIMIT)
    try:
        args = p.parse_args(argv)
        if args.request_limit_bytes < 1 or args.output_limit_bytes < 1:
            raise EmojiError('invalid_transport_budget')
        if args.command == 'capabilities':
            result = {'ok':True,'contract':CONTRACT,'commands':p._actions[1].choices,
                      'namespaces':NAMESPACES,'normalization':'none','network':False,'children':0,
                      'access':'OS same-user; trusted adapter must constrain fixed executable, DB, action and input',
                      'security':'does not secure legacy routes or protect against same-UID direct DB writers'}
        else:
            result = run(args.command,load_request(args.request,args.request_limit_bytes),args.db,args.apply,args.output_limit_bytes)
        print(canonical(result))
        return 0
    except (EmojiError,sqlite3.Error,OSError,ValueError,TypeError,RecursionError) as e:
        code = e.code if isinstance(e,EmojiError) else 'storage_unavailable' if isinstance(e,(sqlite3.Error,OSError)) else 'invalid_json_or_value'
        print(canonical({'ok':False,'contract':CONTRACT,'error':code,'details':getattr(e,'details',None)}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
