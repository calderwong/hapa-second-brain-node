"""Finite owner of scoped character layers in the existing Second Brain database.

No personal agent-memory reads, models, network, workers, subprocesses or sync.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from agent_memory import bounded_json

CONTRACT = 'hapa.character-memory/v1'
ACCESS_CONTRACT = 'hapa.character-access/v1'
OWNER = 'hapa-avatar-builder'
LAYERS = ('canon', 'memory', 'development', 'lore')
MAX_REQUEST = 262144
MAX_ROWS = 1000
MAX_SOURCE_BYTES = 8000000
TABLE = 'character_memory_revisions'
OPERATIONS = 'character_memory_operations'
TRIGGERS = {
    'character_memory_no_update': "CREATE TRIGGER character_memory_no_update BEFORE UPDATE ON character_memory_revisions BEGIN SELECT RAISE(ABORT, 'append-only character history'); END",
    'character_memory_no_delete': "CREATE TRIGGER character_memory_no_delete BEFORE DELETE ON character_memory_revisions BEGIN SELECT RAISE(ABORT, 'append-only character history'); END",
    'character_operation_no_update': "CREATE TRIGGER character_operation_no_update BEFORE UPDATE ON character_memory_operations BEGIN SELECT RAISE(ABORT, 'append-only character operations'); END",
    'character_operation_no_delete': "CREATE TRIGGER character_operation_no_delete BEFORE DELETE ON character_memory_operations BEGIN SELECT RAISE(ABORT, 'append-only character operations'); END",
}
SCHEMA = '''
CREATE TABLE character_memory_revisions (
 subject_key TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
 owner TEXT NOT NULL, avatar_id TEXT NOT NULL, scope_json TEXT NOT NULL,
 layers_json TEXT NOT NULL, provenance_json TEXT NOT NULL, updated_at TEXT NOT NULL,
 PRIMARY KEY(subject_key, revision), UNIQUE(digest));
CREATE TABLE character_memory_operations (
 operation_id TEXT PRIMARY KEY, request_digest TEXT NOT NULL,
 subject_key TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL);
CREATE TRIGGER character_memory_no_update BEFORE UPDATE ON character_memory_revisions
 BEGIN SELECT RAISE(ABORT, 'append-only character history'); END;
CREATE TRIGGER character_memory_no_delete BEFORE DELETE ON character_memory_revisions
 BEGIN SELECT RAISE(ABORT, 'append-only character history'); END;
CREATE TRIGGER character_operation_no_update BEFORE UPDATE ON character_memory_operations
 BEGIN SELECT RAISE(ABORT, 'append-only character operations'); END;
CREATE TRIGGER character_operation_no_delete BEFORE DELETE ON character_memory_operations
 BEGIN SELECT RAISE(ABORT, 'append-only character operations'); END;
'''


class CharacterError(ValueError):
    def __init__(self, code, message=None, current=None):
        self.code, self.current = code, current
        super().__init__(message or code)


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CharacterError('invalid_arguments', message)


def canonical(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def digest(data):
    return hashlib.sha256(canonical(data).encode('utf-8')).hexdigest()


def text(value, field, maximum=240):
    if (not isinstance(value, str) or not value.strip() or len(value) > maximum or
            any(ord(c) < 32 for c in value)):
        raise CharacterError('invalid_' + field)
    value.encode('utf-8')
    return value


def exact(value, fields, name):
    if not isinstance(value, dict) or set(value) != set(fields):
        raise CharacterError('invalid_' + name)


def key(request):
    if request.get('owner') != OWNER:
        raise CharacterError('unsupported_owner')
    avatar = text(request.get('avatarId'), 'avatar_id', 180)
    scope = request.get('scope', {'projectId': 'global', 'branchId': None, 'sceneId': None})
    exact(scope, ('projectId', 'branchId', 'sceneId'), 'scope')
    text(scope['projectId'], 'project_id', 160)
    for field in ('branchId', 'sceneId'):
        if scope[field] is not None:
            text(scope[field], field, 160)
    return {'owner': OWNER, 'avatarId': avatar, 'scope': dict(scope)}


def access(path):
    data = bounded_json(path, 262144, private=True)
    exact(data, ('contract', 'epoch', 'owner', 'avatarIds', 'actorIds', 'permissions'), 'access_binding')
    if data['contract'] != ACCESS_CONTRACT or data['owner'] != OWNER:
        raise CharacterError('invalid_access_contract')
    text(data['epoch'], 'access_epoch')
    for field, maximum in (('avatarIds', 1024), ('actorIds', 16)):
        values = data[field]
        if not isinstance(values, list) or not 1 <= len(values) <= maximum:
            raise CharacterError('invalid_access_' + field)
        for value in values:
            text(value, 'access_' + field, 180)
        if values != sorted(set(values)):
            raise CharacterError('access_ids_must_be_sorted_unique')
    exact(data['permissions'], ('read', 'save', 'provision'), 'permissions')
    if any(type(v) is not bool for v in data['permissions'].values()):
        raise CharacterError('invalid_permissions')
    return data


def authorize(binding, subject, action, actor=None):
    if subject['avatarId'] not in binding['avatarIds'] or not binding['permissions'][action]:
        raise CharacterError('access_denied')
    if actor is not None:
        exact(actor, ('actorId', 'instanceId'), 'actor')
        if text(actor['actorId'], 'actor_id', 180) not in binding['actorIds']:
            raise CharacterError('actor_not_granted')
        text(actor['instanceId'], 'instance_id', 240)


def schema_present(con):
    names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN (?,?)", (TABLE, OPERATIONS))}
    if names and names != {TABLE, OPERATIONS}:
        raise CharacterError('incomplete_owner_schema')
    if names:
        expected = {TABLE: ['subject_key', 'revision', 'digest', 'owner', 'avatar_id', 'scope_json', 'layers_json', 'provenance_json', 'updated_at'], OPERATIONS: ['operation_id', 'request_digest', 'subject_key', 'revision', 'digest']}
        for table, columns in expected.items():
            if [r[1] for r in con.execute('PRAGMA table_info(' + table + ')')] != columns:
                raise CharacterError('incompatible_owner_schema')
        guards = {r[0]: r[1] for r in con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name IN (?,?)", (TABLE, OPERATIONS))}
        for name, expected_sql in TRIGGERS.items():
            if ' '.join((guards.get(name) or '').split()).rstrip(';') != ' '.join(expected_sql.split()).rstrip(';'):
                raise CharacterError('immutable_history_guard_missing_or_changed')
    return bool(names)


@contextmanager
def database(path, apply=False):
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise CharacterError('existing_owner_database_required')
    con = sqlite3.connect(path.resolve().as_uri() + ('?mode=rw' if apply else '?mode=ro'), uri=True, timeout=3)
    con.row_factory = sqlite3.Row
    deadline = time.monotonic() + 10
    con.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
    try:
        # Anchor this additive route to the existing Second Brain owner, never a shadow DB.
        columns = {r[1] for r in con.execute('PRAGMA table_info(agent_notes)')}
        if columns != {'note_id', 'target_type', 'target_id', 'agent_name', 'note_type', 'body_md', 'confidence', 'provenance_json', 'created_at'}:
            raise CharacterError('existing_second_brain_schema_required')
        if not apply:
            con.execute('PRAGMA query_only=ON')
        con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def initialize(con):
    if not schema_present(con):
        # executescript would implicitly commit; execute each complete statement instead.
        statement = ''
        for line in SCHEMA.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                con.execute(statement)
                statement = ''
        if statement.strip():
            raise CharacterError('schema_statement_incomplete')


def empty(subject):
    return {**subject, 'revision': 0, 'digest': None, 'layers': {k: '' for k in LAYERS},
            'updatedAt': None, 'provenance': None}


def row_character(row, subject):
    result = {**subject, 'revision': row['revision'], 'digest': row['digest'],
              'layers': json.loads(row['layers_json']), 'updatedAt': row['updated_at'],
              'provenance': json.loads(row['provenance_json'])}
    if (row['subject_key'] != digest(subject) or row['owner'] != subject['owner'] or
            row['avatar_id'] != subject['avatarId'] or json.loads(row['scope_json']) != subject['scope'] or
            digest({k: v for k, v in result.items() if k != 'digest'}) != row['digest']):
        raise CharacterError('stored_record_integrity_error')
    return result


def records(con, subject):
    if not schema_present(con):
        return []
    subject_key = digest(subject)
    count, size = con.execute('SELECT count(*),coalesce(sum(length(cast(layers_json AS blob))+length(cast(provenance_json AS blob))+length(cast(scope_json AS blob))+length(cast(updated_at AS blob))+length(cast(digest AS blob))),0) FROM character_memory_revisions WHERE subject_key=?', (subject_key,)).fetchone()
    if count > MAX_ROWS or size > MAX_SOURCE_BYTES:
        raise CharacterError('history_capacity_exceeded')
    result = [row_character(r, subject) for r in con.execute('SELECT * FROM character_memory_revisions WHERE subject_key=? ORDER BY revision', (subject_key,))]
    previous = None
    for i, item in enumerate(result, 1):
        p = item['provenance']
        if item['revision'] != i or p.get('previousDigest') != previous:
            raise CharacterError('stored_history_chain_error')
        previous = item['digest']
    return result


def source_list(sources, subject):
    if not isinstance(sources, list) or len(sources) > 16:
        raise CharacterError('invalid_sources')
    for source in sources:
        exact(source, ('owner', 'avatarId', 'revision'), 'source')
        if source['owner'] != OWNER or source['avatarId'] != subject['avatarId']:
            raise CharacterError('source_identity_mismatch')
        text(source['revision'], 'source_revision', 180)
    return sources


def save_request(request, binding):
    exact(request, ('owner', 'avatarId', 'scope', 'operationId', 'actor', 'expectedRevision', 'expectedDigest', 'layers', 'sources'), 'save_request')
    subject = key(request)
    authorize(binding, subject, 'save', request['actor'])
    text(request['operationId'], 'operation_id', 240)
    revision, head_digest = request['expectedRevision'], request['expectedDigest']
    if type(revision) is not int or revision < 0 or revision > MAX_ROWS:
        raise CharacterError('invalid_expected_revision')
    if (revision == 0 and head_digest is not None) or (revision > 0 and (not isinstance(head_digest, str) or len(head_digest) != 64 or any(c not in '0123456789abcdef' for c in head_digest))):
        raise CharacterError('invalid_expected_digest')
    exact(request['layers'], LAYERS, 'layers')
    total = 0
    for body in request['layers'].values():
        if not isinstance(body, str):
            raise CharacterError('layer_must_be_text')
        size = len(body.encode('utf-8'))
        if size > 16384:
            raise CharacterError('layer_byte_ceiling')
        total += size
    if total > 65536:
        raise CharacterError('combined_layer_byte_ceiling')
    source_list(request['sources'], subject)
    return subject


def save(con, request, binding, apply=False):
    subject = save_request(request, binding)
    history = records(con, subject)
    current = history[-1] if history else empty(subject)
    request_hash = digest(request)
    if schema_present(con):
        prior = con.execute('SELECT * FROM character_memory_operations WHERE operation_id=?', (request['operationId'],)).fetchone()
        if prior:
            if prior['request_digest'] != request_hash or prior['subject_key'] != digest(subject):
                raise CharacterError('operation_id_conflict')
            saved = next((r for r in history if r['revision'] == prior['revision'] and r['digest'] == prior['digest']), None)
            if saved is None:
                raise CharacterError('operation_receipt_integrity_error')
            return {'ok': True, 'contract': CONTRACT, 'status': 'already_saved', 'character': saved, 'currentHead': {'revision': current['revision'], 'digest': current['digest']}}
    if (request['expectedRevision'], request['expectedDigest']) != (current['revision'], current['digest']):
        raise CharacterError('revision_conflict', 'Character layers changed; refresh and reconcile before saving.', {'revision': current['revision'], 'digest': current['digest']})
    created = datetime.now(timezone.utc).isoformat()
    provenance = {'operationId': request['operationId'], 'actor': request['actor'], 'sources': request['sources'],
                  'previousDigest': current['digest'], 'authority': 'Caller-attributed local character authoring; not Wiki canon approval or agent identity.'}
    character = {**subject, 'revision': current['revision'] + 1, 'layers': request['layers'],
                 'updatedAt': created, 'provenance': provenance}
    character['digest'] = digest(character)
    # Preflight using exactly the same stored-byte definition as reads, before commit.
    def stored_size(item):
        return sum(len(v.encode('utf-8')) for v in (canonical(item['layers']), canonical(item['provenance']), canonical(item['scope']), item['updatedAt'], item['digest']))
    if len(history) + 1 > MAX_ROWS or sum(stored_size(i) for i in history) + stored_size(character) > MAX_SOURCE_BYTES:
        raise CharacterError('history_capacity_exceeded')
    if apply:
        initialize(con)
        con.execute('INSERT INTO character_memory_revisions VALUES (?,?,?,?,?,?,?,?,?)',
                    (digest(subject), character['revision'], character['digest'], OWNER, subject['avatarId'], canonical(subject['scope']), canonical(character['layers']), canonical(provenance), created))
        con.execute('INSERT INTO character_memory_operations VALUES (?,?,?,?,?)',
                    (request['operationId'], request_hash, digest(subject), character['revision'], character['digest']))
        if records(con, subject)[-1] != character:
            raise CharacterError('owner_readback_mismatch')
    return {'ok': True, 'contract': CONTRACT, 'status': 'saved' if apply else 'would_save', 'character': character}


def run(command, request, binding, db, apply=False):
    if not isinstance(request, dict):
        raise CharacterError('request_must_be_object')
    with database(db, apply=apply) as con:
        if command == 'save':
            return save(con, request, binding, apply)
        if command in ('read', 'history'):
            allowed = {'owner', 'avatarId', 'scope'} | ({'limit'} if command == 'history' else set())
            if set(request) - allowed or not {'owner', 'avatarId'} <= set(request):
                raise CharacterError('invalid_read_request')
            subject = key(request)
            authorize(binding, subject, 'read')
            rows = records(con, subject)
            current = rows[-1] if rows else empty(subject)
            result = {'ok': True, 'contract': CONTRACT, 'status': 'current' if rows else 'uninitialized', 'character': current}
            if command == 'history':
                limit = request.get('limit', 20)
                if type(limit) is not int or not 1 <= limit <= 50:
                    raise CharacterError('invalid_history_limit')
                selected = []
                for item in rows[-limit:][::-1]:
                    candidate = {**result, 'history': selected + [item], 'totalRevisions': len(rows), 'omittedRevisions': len(rows) - len(selected) - 1, 'omissionReason': 'bounded_history'}
                    if len(canonical(candidate).encode('utf-8')) > MAX_REQUEST:
                        break
                    selected.append(item)
                result.update(history=selected, totalRevisions=len(rows), omittedRevisions=len(rows) - len(selected), omissionReason='bounded_history' if len(selected) < len(rows) else None)
            return result
        if command == 'provision':
            exact(request, ('owner', 'operationId', 'actor', 'avatarIds'), 'provision_request')
            if request['owner'] != OWNER:
                raise CharacterError('unsupported_owner')
            text(request['operationId'], 'operation_id', 180)
            ids = request['avatarIds']
            if not isinstance(ids, list) or not 1 <= len(ids) <= 512 or ids != sorted(set(ids)):
                raise CharacterError('bounded_sorted_avatar_manifest_required')
            plans = []
            for avatar in ids:
                subject = key({'owner': OWNER, 'avatarId': avatar})
                authorize(binding, subject, 'provision', request['actor'])
                existing = records(con, subject)
                if existing:
                    plans.append({'avatarId': avatar, 'status': 'existing', 'revision': existing[-1]['revision'], 'digest': existing[-1]['digest']})
                    continue
                item = save(con, {**subject, 'operationId': request['operationId'] + ':' + digest(subject)[:32],
                                  'actor': request['actor'], 'expectedRevision': 0, 'expectedDigest': None,
                                  'layers': {k: '' for k in LAYERS}, 'sources': []}, binding, apply)
                plans.append({'avatarId': avatar, 'status': item['status'], 'revision': item['character']['revision'], 'digest': item['character']['digest']})
            return {'ok': True, 'contract': CONTRACT, 'status': 'provisioned' if apply else 'would_provision', 'applied': apply, 'characters': plans}
        raise CharacterError('unknown_command')


def load_request(path):
    if path != '-':
        return bounded_json(path, MAX_REQUEST)
    raw = sys.stdin.buffer.read(MAX_REQUEST + 1)
    if len(raw) > MAX_REQUEST:
        raise CharacterError('request_byte_ceiling')
    return json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(CharacterError('nonfinite_json_value')))


def main(argv=None):
    try:
        parser = Parser(description=__doc__)
        parser.add_argument('command', choices=['capabilities', 'read', 'save', 'history', 'provision'])
        parser.add_argument('--access-file')
        parser.add_argument('--request', default='-')
        parser.add_argument('--db', default=os.environ.get('HAPA_SECOND_BRAIN_DB') or
                            (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT']) / 'live/hapa_second_brain.db')
                             if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else str(Path(__file__).parent / 'hapa_second_brain.db')))
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--apply', action='store_true')
        modes.add_argument('--dry-run', action='store_true')
        args = parser.parse_args(argv)
        if args.command == 'capabilities':
            result = {'ok': True, 'contract': CONTRACT, 'owner': 'hapa-second-brain', 'sourceOwner': OWNER,
                      'commands': ['read', 'save', 'history', 'provision'], 'layerByteLimit': 16384, 'combinedLayerByteLimit': 65536,
                      'historyLimit': 50, 'access': 'same-user private exact-Avatar binding', 'workers': False}
        else:
            if not args.access_file:
                raise CharacterError('access_file_required')
            if args.apply and args.command not in ('save', 'provision'):
                raise CharacterError('apply_only_for_writes')
            binding = access(args.access_file)
            result = run(args.command, load_request(args.request), binding, args.db, args.apply)
        print(canonical(result))
        return 0
    except Exception as error:
        code = error.code if isinstance(error, CharacterError) else 'request_refused'
        payload = {'code': code, 'message': str(error)[:600]}
        if isinstance(error, CharacterError) and error.current is not None:
            payload['current'] = error.current
        print(canonical({'ok': False, 'contract': CONTRACT, 'status': 'conflict' if code in ('revision_conflict', 'operation_id_conflict') else 'refused', 'error': payload}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
