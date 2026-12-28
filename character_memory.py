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

CONTRACT = 'hapa.character-memory/v2'
ACCESS_CONTRACT = 'hapa.character-access/v1'
OWNER = 'hapa-avatar-builder'
LAYERS = ('canon', 'memory', 'development', 'lore')
MAX_REQUEST = 33554432
MAX_OUTPUT = 67108864
PROJECT_OWNER = 'hapa-writers-room'
ACCESS_V2 = 'hapa.character-access/v2'
CHECKPOINTS = 'writer_project_checkpoints'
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
    if not isinstance(data, dict):
        raise CharacterError('invalid_access_binding')
    v2 = data.get('contract') == ACCESS_V2
    exact(data, ('contract', 'epoch', 'owner', 'avatarIds', 'actorIds', 'permissions') + (('projectIds',) if v2 else ()), 'access_binding')
    if data['contract'] not in (ACCESS_CONTRACT, ACCESS_V2) or data['owner'] != OWNER:
        raise CharacterError('invalid_access_contract')
    text(data['epoch'], 'access_epoch')
    for field, maximum in (('avatarIds', 1024), ('actorIds', 16)) + ((('projectIds', 1024),) if v2 else ()):
        values = data[field]
        if not isinstance(values, list) or not (0 if field == 'projectIds' else 1) <= len(values) <= maximum:
            raise CharacterError('invalid_access_' + field)
        for value in values:
            text(value, 'access_' + field, 180)
        if values != sorted(set(values)):
            raise CharacterError('access_ids_must_be_sorted_unique')
    exact(data['permissions'], ('read', 'save', 'provision') + (('checkpointRead', 'checkpointSave') if v2 else ()), 'permissions')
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


def hash_text(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def hex_digest(value, name='digest'):
    if not isinstance(value, str) or len(value) != 64 or any(c not in '0123456789abcdef' for c in value):
        raise CharacterError('invalid_' + name)
    return value


def finite_json(value, depth=0):
    if depth > 128:
        raise CharacterError('json_nesting_transport_limit')
    if isinstance(value, dict):
        if any(not isinstance(k, str) for k in value):
            raise CharacterError('invalid_json_key')
        for item in value.values():
            finite_json(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            finite_json(item, depth + 1)
    elif isinstance(value, float):
        import math
        if not math.isfinite(value):
            raise CharacterError('nonfinite_json_value')
    elif not isinstance(value, (str, int, bool, type(None))):
        raise CharacterError('invalid_json_value')


def utc(value):
    try:
        value = text(value, 'timestamp', 80)
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('timezone required')
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, TypeError):
        raise CharacterError('invalid_timestamp')


def sources(value, subject=None):
    if not isinstance(value, list) or not 1 <= len(value) <= 128:
        raise CharacterError('nonempty_structured_sources_required')
    for ref in value:
        if not isinstance(ref, dict):
            raise CharacterError('invalid_source')
        legacy = set(ref) == {'owner', 'avatarId', 'revision'}
        if legacy:
            if subject is None or ref['owner'] != OWNER or ref['avatarId'] != subject.get('avatarId'):
                raise CharacterError('source_identity_mismatch')
        elif not {'owner', 'id', 'revision'} <= set(ref):
            raise CharacterError('invalid_source')
        for field in ('owner', 'avatarId' if legacy else 'id', 'revision'):
            text(ref[field], 'source_' + field, 240)
        if 'digest' in ref:
            hex_digest(ref['digest'], 'source_digest')
        if 'uri' in ref:
            text(ref['uri'], 'source_uri', 4096)
        finite_json(ref)
    return value


def provenance_request(value, allowed):
    if not isinstance(value, dict) or not {'changeType', 'reason'} <= set(value) or set(value) - {'changeType', 'reason', 'restoreFrom'}:
        raise CharacterError('invalid_provenance')
    if value['changeType'] not in allowed or not isinstance(value['reason'], str) or not value['reason'].strip() or len(value['reason']) > 16000:
        raise CharacterError('invalid_provenance')
    value['reason'].encode('utf-8')
    if value['changeType'] == 'restore':
        exact(value.get('restoreFrom'), ('revision', 'digest'), 'restore_reference')
        if type(value['restoreFrom']['revision']) is not int or value['restoreFrom']['revision'] < 1:
            raise CharacterError('invalid_restore_reference')
        hex_digest(value['restoreFrom']['digest'])
    elif 'restoreFrom' in value:
        raise CharacterError('invalid_restore_reference')
    return value


def expected(request):
    revision, value = request['expectedRevision'], request['expectedDigest']
    if type(revision) is not int or not 0 <= revision <= 9223372036854775806:
        raise CharacterError('invalid_expected_revision')
    if revision == 0:
        if value is not None:
            raise CharacterError('invalid_expected_digest')
    else:
        hex_digest(value, 'expected_digest')
    text(request['operationId'], 'operation_id', 240)


def current_meta(item):
    return {'revision': item['revision'], 'digest': item['digest']}


def parent_digest(item):
    p = item.get('provenance') or {}
    return p.get('parentDigest', p.get('previousDigest'))


def metadata(item):
    p = item.get('provenance') or {}
    return {**current_meta(item), 'parentDigest': parent_digest(item), 'updatedAt': item['updatedAt'],
            'actor': p.get('actor'), 'changeType': p.get('changeType', 'legacy'), 'reason': p.get('reason'),
            'sourceCount': len(p.get('sources', [])), 'recordVersion': p.get('recordVersion', 1)}


def select_clause(request):
    if 'revision' in request and 'asOf' in request:
        raise CharacterError('exclusive_revision_or_asof_required')
    if 'revision' in request:
        value = request['revision']
        if type(value) is not int or not 1 <= value <= 9223372036854775807:
            raise CharacterError('invalid_revision')
        return ' AND revision=?', [value]
    if 'asOf' in request:
        return ' AND julianday(updated_at)<=julianday(?)', [utc(request['asOf'])]
    return '', []


def selected(con, subject, selector=None):
    if not schema_present(con):
        if selector:
            raise CharacterError('revision_not_found')
        return empty(subject)
    clause, args = select_clause(selector or {})
    row = con.execute('SELECT * FROM character_memory_revisions WHERE subject_key=?' + clause + ' ORDER BY revision DESC LIMIT 1', (digest(subject), *args)).fetchone()
    if row is None:
        if selector:
            raise CharacterError('revision_not_found')
        return empty(subject)
    result = row_character(row, subject)
    previous = con.execute('SELECT digest FROM character_memory_revisions WHERE subject_key=? AND revision=?', (digest(subject), result['revision'] - 1)).fetchone()
    if (result['revision'] == 1 and parent_digest(result) is not None) or (result['revision'] > 1 and (previous is None or parent_digest(result) != previous[0])):
        raise CharacterError('stored_history_chain_error')
    return result


def new_provenance(request, current):
    return {**request['provenance'], 'operationId': request['operationId'], 'actor': request['actor'],
            'sources': request['sources'], 'parentDigest': current['digest'], 'recordVersion': 2,
            'hashAlgorithm': 'sha256', 'canonicalization': 'hapa-python-json-sortkeys-utf8-v1',
            'authority': 'Caller-attributed local authoring; not authenticated identity, Wiki canon approval or external signature.'}


def save(con, request, binding, apply=False):
    exact(request, ('owner', 'avatarId', 'scope', 'operationId', 'actor', 'expectedRevision', 'expectedDigest', 'layers', 'sources', 'provenance'), 'save_request')
    subject = key(request)
    authorize(binding, subject, 'save', request['actor'])
    expected(request)
    exact(request['layers'], LAYERS, 'layers')
    for value in request['layers'].values():
        if not isinstance(value, str):
            raise CharacterError('layer_must_be_text')
        value.encode('utf-8')
    sources(request['sources'], subject)
    provenance_request(request['provenance'], ('edit', 'restore', 'initialization'))
    current = selected(con, subject)
    request_hash = digest(request)
    if schema_present(con):
        prior = con.execute('SELECT * FROM character_memory_operations WHERE operation_id=?', (request['operationId'],)).fetchone()
        if prior:
            if prior['request_digest'] != request_hash or prior['subject_key'] != digest(subject):
                raise CharacterError('operation_id_conflict')
            saved = selected(con, subject, {'revision': prior['revision']})
            if saved['digest'] != prior['digest']:
                raise CharacterError('operation_receipt_integrity_error')
            return {'ok': True, 'contract': CONTRACT, 'status': 'already_saved', 'character': saved, 'currentHead': current_meta(current)}
    if (request['expectedRevision'], request['expectedDigest']) != (current['revision'], current['digest']):
        raise CharacterError('revision_conflict', 'Refresh and reconcile the current head before saving.', current_meta(current))
    if request['provenance']['changeType'] == 'restore':
        ref = request['provenance']['restoreFrom']
        original = selected(con, subject, {'revision': ref['revision']})
        if original['digest'] != ref['digest'] or original['layers'] != request['layers']:
            raise CharacterError('restore_reference_mismatch')
    now = datetime.now(timezone.utc).isoformat()
    p = new_provenance(request, current)
    character = {**subject, 'revision': current['revision'] + 1, 'layers': request['layers'], 'updatedAt': now, 'provenance': p}
    character['digest'] = digest(character)
    if apply:
        initialize(con)
        con.execute('INSERT INTO character_memory_revisions VALUES (?,?,?,?,?,?,?,?,?)',
                    (digest(subject), character['revision'], character['digest'], OWNER, subject['avatarId'], canonical(subject['scope']), canonical(character['layers']), canonical(p), now))
        con.execute('INSERT INTO character_memory_operations VALUES (?,?,?,?,?)',
                    (request['operationId'], request_hash, digest(subject), character['revision'], character['digest']))
        if selected(con, subject) != character:
            raise CharacterError('owner_readback_mismatch')
    return {'ok': True, 'contract': CONTRACT, 'status': 'saved' if apply else 'would_save', 'character': character, 'currentHead': current_meta(character)}


CHECKPOINT_SCHEMA = '''CREATE TABLE writer_project_checkpoints (
 subject_key TEXT NOT NULL, revision INTEGER NOT NULL, digest TEXT NOT NULL,
 owner TEXT NOT NULL, project_id TEXT NOT NULL, branch_id TEXT,
 snapshot_json TEXT NOT NULL, snapshot_digest TEXT NOT NULL,
 character_refs_json TEXT NOT NULL, song_refs_json TEXT NOT NULL,
 provenance_json TEXT NOT NULL, updated_at TEXT NOT NULL,
 operation_id TEXT NOT NULL UNIQUE, request_digest TEXT NOT NULL,
 PRIMARY KEY(subject_key,revision), UNIQUE(digest));'''
CHECKPOINT_TRIGGERS = {
 'writer_checkpoint_no_update': "CREATE TRIGGER writer_checkpoint_no_update BEFORE UPDATE ON writer_project_checkpoints BEGIN SELECT RAISE(ABORT, 'append-only writer checkpoint'); END",
 'writer_checkpoint_no_delete': "CREATE TRIGGER writer_checkpoint_no_delete BEFORE DELETE ON writer_project_checkpoints BEGIN SELECT RAISE(ABORT, 'append-only writer checkpoint'); END",
}


def checkpoint_schema(con, initialize=False):
    present = con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (CHECKPOINTS,)).fetchone()
    if not present:
        if initialize:
            con.execute(CHECKPOINT_SCHEMA)
            for sql in CHECKPOINT_TRIGGERS.values():
                con.execute(sql)
            return True
        return False
    columns = ['subject_key', 'revision', 'digest', 'owner', 'project_id', 'branch_id', 'snapshot_json', 'snapshot_digest', 'character_refs_json', 'song_refs_json', 'provenance_json', 'updated_at', 'operation_id', 'request_digest']
    if [r[1] for r in con.execute('PRAGMA table_info(writer_project_checkpoints)')] != columns:
        raise CharacterError('incompatible_checkpoint_schema')
    guards = dict(con.execute("SELECT name,sql FROM sqlite_master WHERE type='trigger' AND tbl_name=?", (CHECKPOINTS,)))
    for name, sql in CHECKPOINT_TRIGGERS.items():
        if ' '.join((guards.get(name) or '').split()).rstrip(';') != ' '.join(sql.split()).rstrip(';'):
            raise CharacterError('immutable_checkpoint_guard_missing_or_changed')
    return True


def project_key(request, binding, write=False):
    if request.get('owner') != PROJECT_OWNER:
        raise CharacterError('unsupported_project_owner')
    project = text(request.get('projectId'), 'project_id', 160)
    branch = request.get('branchId')
    if branch is not None:
        text(branch, 'branch_id', 160)
    if binding.get('contract') != ACCESS_V2 or project not in binding.get('projectIds', []) or not binding['permissions'].get('checkpointSave' if write else 'checkpointRead'):
        raise CharacterError('project_access_denied')
    if write:
        actor = request.get('actor')
        exact(actor, ('actorId', 'instanceId'), 'actor')
        if text(actor['actorId'], 'actor_id', 180) not in binding['actorIds']:
            raise CharacterError('actor_not_granted')
        text(actor['instanceId'], 'instance_id', 240)
    return {'owner': PROJECT_OWNER, 'projectId': project, 'branchId': branch}


def empty_checkpoint(subject):
    return {'key': subject, 'revision': 0, 'digest': None, 'snapshotJson': None, 'snapshotDigest': None,
            'characterRefs': [], 'songRefs': [], 'updatedAt': None, 'provenance': None}


def checkpoint_row(row, subject):
    result = {'key': subject, 'revision': row['revision'], 'digest': row['digest'], 'snapshotJson': row['snapshot_json'],
              'snapshotDigest': row['snapshot_digest'], 'characterRefs': json.loads(row['character_refs_json']),
              'songRefs': json.loads(row['song_refs_json']), 'updatedAt': row['updated_at'], 'provenance': json.loads(row['provenance_json'])}
    if (row['subject_key'] != digest(subject) or (row['owner'], row['project_id'], row['branch_id']) != (subject['owner'], subject['projectId'], subject['branchId'])
            or result['snapshotDigest'] != hash_text(result['snapshotJson']) or digest({k: v for k, v in result.items() if k != 'digest'}) != row['digest']
            or row['operation_id'] != result['provenance'].get('operationId')):
        raise CharacterError('stored_checkpoint_integrity_error')
    return result


def checkpoint_selected(con, subject, selector=None):
    if not checkpoint_schema(con):
        if selector:
            raise CharacterError('revision_not_found')
        return empty_checkpoint(subject)
    clause, args = select_clause(selector or {})
    row = con.execute('SELECT * FROM writer_project_checkpoints WHERE subject_key=?' + clause + ' ORDER BY revision DESC LIMIT 1', (digest(subject), *args)).fetchone()
    if row is None:
        if selector:
            raise CharacterError('revision_not_found')
        return empty_checkpoint(subject)
    item = checkpoint_row(row, subject)
    prev = con.execute('SELECT digest FROM writer_project_checkpoints WHERE subject_key=? AND revision=?', (digest(subject), item['revision'] - 1)).fetchone()
    if (item['revision'] == 1 and parent_digest(item) is not None) or (item['revision'] > 1 and (prev is None or parent_digest(item) != prev[0])):
        raise CharacterError('stored_checkpoint_chain_error')
    return item


def validate_refs(con, character_refs, song_refs, binding):
    if not isinstance(character_refs, list) or len(character_refs) > 512 or not isinstance(song_refs, list) or len(song_refs) > 512:
        raise CharacterError('reference_envelope_limit')
    seen = set()
    for ref in character_refs:
        exact(ref, ('owner', 'avatarId', 'scope', 'revision', 'digest'), 'character_reference')
        subject = key(ref)
        authorize(binding, subject, 'read')
        marker = digest(subject)
        if marker in seen:
            raise CharacterError('duplicate_character_reference')
        seen.add(marker)
        item = selected(con, subject, {'revision': ref['revision']})
        if item['digest'] != hex_digest(ref['digest']):
            raise CharacterError('character_reference_mismatch')
    for ref in song_refs:
        if not isinstance(ref, dict) or not {'owner', 'id', 'revision', 'digest'} <= set(ref):
            raise CharacterError('invalid_song_reference')
        for field in ('owner', 'id', 'revision'):
            text(ref[field], 'song_' + field, 240)
        hex_digest(ref['digest'], 'song_digest')
        finite_json(ref)
        if 'excerpt' in ref:
            ex = ref['excerpt']
            if not isinstance(ex, dict) or not isinstance(ex.get('text'), str) or hash_text(ex['text']) != ex.get('sha256'):
                raise CharacterError('song_excerpt_digest_mismatch')


def checkpoint_save(con, request, binding, apply=False):
    exact(request, ('owner', 'projectId', 'branchId', 'operationId', 'actor', 'expectedRevision', 'expectedDigest', 'snapshotJson', 'characterRefs', 'songRefs', 'sources', 'provenance'), 'checkpoint_save_request')
    subject = project_key(request, binding, True)
    expected(request)
    sources(request['sources'])
    provenance_request(request['provenance'], ('checkpoint', 'restore'))
    if not isinstance(request['snapshotJson'], str):
        raise CharacterError('snapshot_json_string_required')
    try:
        parsed = json.loads(request['snapshotJson'], parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite JSON')))
        if not isinstance(parsed, dict):
            raise ValueError('object required')
        finite_json(parsed)
    except (ValueError, RecursionError):
        raise CharacterError('invalid_snapshot_json')
    current = checkpoint_selected(con, subject)
    request_hash = digest(request)
    if checkpoint_schema(con):
        prior = con.execute('SELECT * FROM writer_project_checkpoints WHERE operation_id=?', (request['operationId'],)).fetchone()
        if prior:
            if prior['subject_key'] != digest(subject) or prior['request_digest'] != request_hash:
                raise CharacterError('operation_id_conflict')
            saved = checkpoint_selected(con, subject, {'revision': prior['revision']})
            if saved['digest'] != prior['digest']:
                raise CharacterError('operation_receipt_integrity_error')
            return {'ok': True, 'contract': CONTRACT, 'status': 'already_saved', 'checkpoint': saved, 'currentHead': current_meta(current)}
    if (request['expectedRevision'], request['expectedDigest']) != (current['revision'], current['digest']):
        raise CharacterError('revision_conflict', 'Project checkpoint changed; refresh before saving.', current_meta(current))
    validate_refs(con, request['characterRefs'], request['songRefs'], binding)
    if request['provenance']['changeType'] == 'restore':
        ref = request['provenance']['restoreFrom']
        prior = checkpoint_selected(con, subject, {'revision': ref['revision']})
        if prior['digest'] != ref['digest'] or any(prior[k] != request[k] for k in ('snapshotJson', 'characterRefs', 'songRefs')):
            raise CharacterError('restore_reference_mismatch')
    now = datetime.now(timezone.utc).isoformat()
    checkpoint = {'key': subject, 'revision': current['revision'] + 1, 'snapshotJson': request['snapshotJson'],
                  'snapshotDigest': hash_text(request['snapshotJson']), 'characterRefs': request['characterRefs'], 'songRefs': request['songRefs'],
                  'updatedAt': now, 'provenance': new_provenance(request, current)}
    checkpoint['digest'] = digest(checkpoint)
    if apply:
        checkpoint_schema(con, True)
        con.execute('INSERT INTO writer_project_checkpoints VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (digest(subject), checkpoint['revision'], checkpoint['digest'], PROJECT_OWNER, subject['projectId'], subject['branchId'],
                     checkpoint['snapshotJson'], checkpoint['snapshotDigest'], canonical(checkpoint['characterRefs']), canonical(checkpoint['songRefs']),
                     canonical(checkpoint['provenance']), now, request['operationId'], request_hash))
        if checkpoint_selected(con, subject) != checkpoint:
            raise CharacterError('owner_readback_mismatch')
    return {'ok': True, 'contract': CONTRACT, 'status': 'saved' if apply else 'would_save', 'checkpoint': checkpoint, 'currentHead': current_meta(checkpoint)}


def history_page(con, subject, request, checkpoint=False, verify=False):
    limit = request.get('limit', 20)
    before = request.get('beforeRevision')
    if type(limit) is not int or not 1 <= limit <= 100:
        raise CharacterError('invalid_history_limit')
    if before is not None and (type(before) is not int or not 1 <= before <= 9223372036854775807):
        raise CharacterError('invalid_history_cursor')
    present = checkpoint_schema(con) if checkpoint else schema_present(con)
    table = CHECKPOINTS if checkpoint else TABLE
    getter = checkpoint_selected if checkpoint else selected
    head = con.execute('SELECT revision,digest FROM ' + table + ' WHERE subject_key=? ORDER BY revision DESC LIMIT 1', (digest(subject),)).fetchone() if present else None
    current = {'revision': head['revision'], 'digest': head['digest']} if head else {'revision': 0, 'digest': None}
    # SQL page selects only metadata; history length never causes a full-body load.
    rows = []
    if present:
        query = '''SELECT revision,digest,updated_at,
            json_extract(provenance_json,'$.actor') AS actor_json,
            json_extract(provenance_json,'$.changeType') AS change_type,
            json_extract(provenance_json,'$.reason') AS reason,
            coalesce(json_extract(provenance_json,'$.parentDigest'),json_extract(provenance_json,'$.previousDigest')) AS parent_digest,
            coalesce(json_extract(provenance_json,'$.recordVersion'),1) AS record_version,
            coalesce(json_array_length(provenance_json,'$.sources'),0) AS source_count
            FROM ''' + table + ' WHERE subject_key=?'
        args = [digest(subject)]
        if before is not None:
            query += ' AND revision<?'
            args.append(before)
        rows = con.execute(query + ' ORDER BY revision DESC LIMIT ?', (*args, limit + 1)).fetchall()
    more = len(rows) > limit
    page = []
    for row in rows[:limit]:
        if verify:
            page.append(metadata(getter(con, subject, {'revision': row['revision']})))
        else:
            page.append({'revision': row['revision'], 'digest': row['digest'], 'updatedAt': row['updated_at'],
                         'parentDigest': row['parent_digest'], 'actor': json.loads(row['actor_json']) if row['actor_json'] else None,
                         'changeType': row['change_type'] or 'legacy', 'reason': row['reason'],
                         'sourceCount': row['source_count'], 'recordVersion': row['record_version']})
    return {'ok': True, 'contract': CONTRACT, 'status': 'verified_page' if verify else 'history', 'history': page,
            'currentHead': current_meta(current), 'nextBeforeRevision': page[-1]['revision'] if more else None, 'hasMore': more,
            'integrity': 'selected_payloads_and_parent_links_verified' if verify else 'metadata_only; read a revision or verify pages for payload integrity'}


def execute(con, command, request, binding, apply=False):
    if command == 'save':
        return save(con, request, binding, apply)
    if command == 'checkpoint-save':
        return checkpoint_save(con, request, binding, apply)
    checkpoint = command.startswith('checkpoint-')
    action = command.removeprefix('checkpoint-')
    if action in ('read', 'history', 'verify'):
        required = {'owner', 'projectId', 'branchId'} if checkpoint else {'owner', 'avatarId'}
        base = required if checkpoint else required | {'scope'}
        allowed = base | ({'revision', 'asOf'} if action == 'read' else {'limit', 'beforeRevision'})
        if set(request) - allowed or not required <= set(request):
            raise CharacterError('invalid_read_request')
        subject = project_key(request, binding) if checkpoint else key(request)
        if not checkpoint:
            authorize(binding, subject, 'read')
        if action != 'read':
            return history_page(con, subject, request, checkpoint, action == 'verify')
        getter = checkpoint_selected if checkpoint else selected
        selector = {k: request[k] for k in ('revision', 'asOf') if k in request}
        item = getter(con, subject, selector)
        head = getter(con, subject) if selector else item
        return {'ok': True, 'contract': CONTRACT, 'status': 'historical' if selector else ('current' if item['revision'] else 'uninitialized'),
                'checkpoint' if checkpoint else 'character': item, 'currentHead': current_meta(head), 'historical': bool(selector),
                'integrity': 'selected_payload_and_parent_link_verified'}
    if command == 'provision':
        exact(request, ('owner', 'operationId', 'actor', 'avatarIds', 'sources', 'provenance'), 'provision_request')
        if request['owner'] != OWNER:
            raise CharacterError('unsupported_owner')
        text(request['operationId'], 'operation_id', 180)
        sources(request['sources'])
        provenance_request(request['provenance'], ('initialization',))
        ids = request['avatarIds']
        if not isinstance(ids, list) or not 1 <= len(ids) <= 512 or any(not isinstance(v, str) for v in ids) or ids != sorted(set(ids)):
            raise CharacterError('bounded_sorted_avatar_manifest_required')
        plans = []
        for avatar in ids:
            subject = key({'owner': OWNER, 'avatarId': avatar})
            authorize(binding, subject, 'provision', request['actor'])
            current = selected(con, subject)
            if current['revision']:
                plans.append({'avatarId': avatar, 'status': 'existing', **current_meta(current)})
                continue
            item = save(con, {**subject, 'operationId': request['operationId'] + ':' + digest(subject)[:32],
                              'actor': request['actor'], 'expectedRevision': 0, 'expectedDigest': None,
                              'layers': {k: '' for k in LAYERS}, 'sources': request['sources'], 'provenance': request['provenance']}, binding, apply)
            plans.append({'avatarId': avatar, 'status': item['status'], **current_meta(item['character'])})
        return {'ok': True, 'contract': CONTRACT, 'status': 'provisioned' if apply else 'would_provision', 'applied': apply, 'characters': plans}
    raise CharacterError('unknown_command')


def run(command, request, binding, db, apply=False, output_limit=MAX_OUTPUT):
    if not isinstance(request, dict):
        raise CharacterError('request_must_be_object')
    finite_json(request)
    with database(db, apply=apply) as con:
        result = execute(con, command, request, binding, apply)
        if len((canonical(result) + '\n').encode('utf-8')) > output_limit:
            raise CharacterError('output_transport_limit', 'Configured response resource budget exceeded; transaction rolled back. Increase the local transport budget and retry the identical operation.')
        return result


def load_request(path, limit=MAX_REQUEST):
    if path != '-':
        try:
            return bounded_json(path, limit)
        except ValueError as error:
            if 'large' in str(error) or 'limit' in str(error) or 'ceiling' in str(error) or 'bounded' in str(error):
                raise CharacterError('request_transport_limit', 'Configured input resource budget exceeded or input is not a regular file.') from error
            raise
    raw = sys.stdin.buffer.read(limit + 1)
    if len(raw) > limit:
        raise CharacterError('request_transport_limit', 'Configured input resource budget exceeded; no write attempted. Increase the local transport budget; text was not truncated.')
    return json.loads(raw, parse_constant=lambda _: (_ for _ in ()).throw(CharacterError('nonfinite_json_value')))


def main(argv=None):
    try:
        parser = Parser(description=__doc__)
        commands = ['capabilities', 'read', 'save', 'history', 'verify', 'provision', 'checkpoint-save', 'checkpoint-read', 'checkpoint-history', 'checkpoint-verify']
        parser.add_argument('command', choices=commands)
        parser.add_argument('--access-file')
        parser.add_argument('--request', default='-')
        parser.add_argument('--request-limit-bytes', type=int, default=MAX_REQUEST)
        parser.add_argument('--output-limit-bytes', type=int, default=MAX_OUTPUT)
        parser.add_argument('--db', default=os.environ.get('HAPA_SECOND_BRAIN_DB') or
                            (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT']) / 'live/hapa_second_brain.db')
                             if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else str(Path(__file__).parent / 'hapa_second_brain.db')))
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--apply', action='store_true')
        modes.add_argument('--dry-run', action='store_true')
        args = parser.parse_args(argv)
        if args.request_limit_bytes < 1024 or args.output_limit_bytes < 1024:
            raise CharacterError('invalid_transport_budget')
        if args.command == 'capabilities':
            result = {'ok': True, 'contract': CONTRACT, 'owner': 'hapa-second-brain', 'sourceOwner': OWNER, 'commands': commands[1:],
                      'authoringLayerLimit': None, 'totalHistoryLimit': None, 'historyPageLimit': 100,
                      'transport': {'requestLimitBytes': args.request_limit_bytes, 'outputLimitBytes': args.output_limit_bytes, 'configurable': True, 'truncation': False},
                      'checkpointOwner': PROJECT_OWNER, 'access': 'same-user private exact Avatar/project binding', 'workers': False}
        else:
            if not args.access_file:
                raise CharacterError('access_file_required')
            if args.apply and args.command not in ('save', 'provision', 'checkpoint-save'):
                raise CharacterError('apply_only_for_writes')
            binding = access(args.access_file)
            result = run(args.command, load_request(args.request, args.request_limit_bytes), binding, args.db, args.apply, args.output_limit_bytes)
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
