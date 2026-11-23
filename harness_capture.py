"""Finite Harness capture route in the existing Second Brain owner.

No listeners, subprocesses, imports, model calls or subscriber delivery. Capture
is source evidence, not automatic memory/canon promotion or a character rewrite.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys

from agent_memory import bounded_json
from character_memory import (CharacterError, Parser, canonical, database, digest,
                              exact, finite_json, hash_text, hex_digest, load_request, text)

CONTRACT = 'hapa.harness-capture/v1'
ACCESS = 'hapa.harness-capture-access/v1'
TABLE = 'harness_capture_events'
MAX_INPUT = 262144
MAX_OUTPUT = 524288
COLUMNS = ['namespace_id', 'sequence', 'operation_id', 'request_digest', 'event_json',
           'receipt_json', 'stored_bytes']
GUARDS = {f'harness_capture_no_{verb}':
          f"CREATE TRIGGER harness_capture_no_{verb} BEFORE {verb.upper()} ON {TABLE} BEGIN SELECT RAISE(ABORT, 'append-only Harness capture'); END"
          for verb in ('update', 'delete')}


def validate_binding(value):
    exact(value, ('contract', 'epoch', 'principal_id', 'trust_domain_id', 'namespace_id',
                  'owner_avatar_id', 'producer_kind', 'harness_id', 'harness_revision',
                  'executor_node_id', 'permissions', 'max_capture_bytes'), 'capture_binding')
    if value['contract'] != ACCESS:
        raise CharacterError('invalid_capture_access_contract')
    for field in ('epoch', 'principal_id', 'trust_domain_id', 'namespace_id',
                  'owner_avatar_id', 'harness_id', 'harness_revision', 'executor_node_id'):
        text(value[field], field, 180)
    if value['producer_kind'] not in ('fixture', 'native', 'human', 'imported'):
        raise CharacterError('invalid_producer_kind')
    exact(value['permissions'], ('read', 'append'), 'capture_permissions')
    if any(type(v) is not bool for v in value['permissions'].values()):
        raise CharacterError('invalid_capture_permissions')
    if type(value['max_capture_bytes']) is not int or not 4096 <= value['max_capture_bytes'] <= 67108864:
        raise CharacterError('invalid_capture_budget')
    return value


def access(path):
    # Immutable byte snapshot, regular private same-UID file, no symlink/FIFO.
    return validate_binding(bounded_json(path, 16384, private=True))


def schema(con, initialize=False):
    exists = con.execute('SELECT 1 FROM sqlite_master WHERE type=\'table\' AND name=?', (TABLE,)).fetchone()
    if not exists:
        if not initialize:
            return False
        con.execute(f'''CREATE TABLE {TABLE} (
          namespace_id TEXT NOT NULL, sequence INTEGER NOT NULL,
          operation_id TEXT NOT NULL, request_digest TEXT NOT NULL,
          event_json TEXT NOT NULL, receipt_json TEXT NOT NULL,
          stored_bytes INTEGER NOT NULL,
          PRIMARY KEY(namespace_id,sequence), UNIQUE(namespace_id,operation_id))''')
        for sql in GUARDS.values():
            con.execute(sql)
    if [r[1] for r in con.execute(f'PRAGMA table_info({TABLE})')] != COLUMNS:
        raise CharacterError('incompatible_capture_schema')
    guards = {r[0]: r[1] for r in con.execute('SELECT name,sql FROM sqlite_master WHERE type=\'trigger\' AND tbl_name=?', (TABLE,))}
    for name, sql in GUARDS.items():
        if ' '.join((guards.get(name) or '').split()).rstrip(';') != ' '.join(sql.split()).rstrip(';'):
            raise CharacterError('capture_guard_missing_or_changed')
    return True


def receipt(con, row):
    value = json.loads(row['receipt_json'])
    unsigned = {k: v for k, v in value.items() if k != 'digest'}
    if (digest(unsigned) != value['digest'] or value['event_sha256'] != hash_text(row['event_json'])
            or value['namespace_id'] != row['namespace_id'] or value['sequence'] != row['sequence']
            or value['operation_id'] != row['operation_id'] or value['request_digest'] != row['request_digest']):
        raise CharacterError('capture_integrity_error')
    prior = con.execute(f'SELECT receipt_json FROM {TABLE} WHERE namespace_id=? AND sequence=?',
                        (row['namespace_id'], row['sequence'] - 1)).fetchone()
    parent = json.loads(prior[0])['digest'] if prior else None
    if (value['sequence'] > 1 and not prior) or parent != value['parent_digest']:
        raise CharacterError('capture_chain_error')
    return value


def head(con, namespace):
    if not schema(con):
        return {'sequence': 0, 'digest': None}
    row = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? ORDER BY sequence DESC LIMIT 1', (namespace,)).fetchone()
    if row is None:
        return {'sequence': 0, 'digest': None}
    item = receipt(con, row)
    return {'sequence': item['sequence'], 'digest': item['digest']}


def execute(con, command, request, binding, apply=False):
    validate_binding(binding)
    if not isinstance(request, dict):
        raise CharacterError('invalid_capture_request')
    finite_json(request)
    namespace = binding['namespace_id']
    permission = 'append' if command == 'append' else 'read'
    if not binding['permissions'][permission]:
        raise CharacterError('capture_access_denied')
    if schema(con):
        first = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? ORDER BY sequence LIMIT 1', (namespace,)).fetchone()
        if first:
            origin = receipt(con, first)
            if any(origin[k] != binding[k] for k in ('trust_domain_id', 'owner_avatar_id')) or origin['recorded_by'] != binding['principal_id']:
                raise CharacterError('capture_namespace_binding_conflict')
    if command == 'head':
        exact(request, (), 'head_request')
        return {'ok': True, 'contract': CONTRACT, 'namespace_id': namespace, 'head': head(con, namespace)}
    if command in ('lookup', 'read'):
        exact(request, ('operation_id',), 'lookup_request')
        text(request['operation_id'], 'operation_id', 180)
        row = None
        if schema(con):
            row = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? AND operation_id=?',
                              (namespace, request['operation_id'])).fetchone()
        item = receipt(con, row) if row else None
        # Bind every namespace to its submitting principal and trust domain.
        if item and (item['recorded_by'] != binding['principal_id'] or item['trust_domain_id'] != binding['trust_domain_id']):
            raise CharacterError('capture_namespace_binding_conflict')
        result = {'ok': True, 'contract': CONTRACT, 'status': 'committed' if item else 'not_found', 'receipt': item}
        if command == 'read' and row:
            result['event_json'] = row['event_json']
        return result
    if command != 'append':
        raise CharacterError('unknown_capture_command')
    exact(request, ('operation_id', 'expected_sequence', 'expected_digest', 'event_json', 'event_sha256'), 'append_request')
    text(request['operation_id'], 'operation_id', 180)
    if type(request['expected_sequence']) is not int or request['expected_sequence'] < 0:
        raise CharacterError('invalid_expected_sequence')
    if request['expected_digest'] is not None:
        hex_digest(request['expected_digest'])
    if not isinstance(request['event_json'], str) or len(request['event_json'].encode('utf-8')) > 131072:
        raise CharacterError('capture_event_transport_limit')
    hex_digest(request['event_sha256'])
    if hash_text(request['event_json']) != request['event_sha256']:
        raise CharacterError('capture_event_digest_mismatch')
    event = json.loads(request['event_json'])
    if not isinstance(event, dict) or not {'id', 'type', 'provenance', 'payload'} <= set(event):
        raise CharacterError('invalid_capture_event')
    finite_json(event)
    if event['id'] != request['operation_id']:
        raise CharacterError('capture_operation_event_mismatch')
    text(event['type'], 'event_type', 180)
    if not isinstance(event['provenance'], dict):
        raise CharacterError('invalid_capture_provenance')
    # Preserve attributed source claims inside the exact event. They cannot set
    # authenticated receipt fields, owner identity, trust domain or producer kind.
    provenance = event['provenance']
    if provenance.get('owner_namespace') not in (None, namespace):
        raise CharacterError('capture_namespace_mismatch')
    if provenance.get('acting_avatar') not in (None, binding['owner_avatar_id']):
        raise CharacterError('capture_avatar_mismatch')
    if binding['producer_kind'] == 'fixture' and provenance.get('producer_model', {}).get('value') is not None:
        raise CharacterError('fixture_cannot_claim_model_producer')
    request_digest = digest({'request': request, 'recorded_by': binding['principal_id'],
                             'trust_domain_id': binding['trust_domain_id'], 'owner_avatar_id': binding['owner_avatar_id']})
    current = head(con, namespace)
    if schema(con):
        row = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? AND operation_id=?', (namespace, request['operation_id'])).fetchone()
        if row:
            item = receipt(con, row)
            if item['request_digest'] != request_digest:
                raise CharacterError('operation_id_conflict')
            return {'ok': True, 'contract': CONTRACT, 'status': 'already_committed', 'receipt': item, 'head': current}
        first = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? ORDER BY sequence LIMIT 1', (namespace,)).fetchone()
        if first:
            origin = receipt(con, first)
            if any(origin[k] != binding[k] for k in ('trust_domain_id', 'owner_avatar_id')) or origin['recorded_by'] != binding['principal_id']:
                raise CharacterError('capture_namespace_binding_conflict')
    if current != {'sequence': request['expected_sequence'], 'digest': request['expected_digest']}:
        raise CharacterError('revision_conflict', current=current)
    item = {'contract': CONTRACT, 'namespace_id': namespace, 'owner_avatar_id': binding['owner_avatar_id'],
            'operation_id': request['operation_id'], 'sequence': current['sequence'] + 1, 'parent_digest': current['digest'],
            'event_sha256': request['event_sha256'], 'request_digest': request_digest,
            'recorded_at': datetime.now(timezone.utc).isoformat(), 'recorded_by': binding['principal_id'],
            'os_uid': os.getuid(), 'trust_domain_id': binding['trust_domain_id'], 'access_epoch': binding['epoch'],
            'authenticated_origin': {k: binding[k] for k in ('producer_kind', 'harness_id', 'harness_revision', 'executor_node_id')},
            'event_provenance_evidence': 'attributed_host_submission; source claims are not independent authorization',
            'canonicalization': 'hapa-python-json-sortkeys-utf8-v1',
            'source_commitment': 'committed' if apply else 'proposed', 'subscriber_acknowledgment': 'not_dispatched'}
    item['digest'] = digest(item)
    stored_bytes = len(request['event_json'].encode('utf-8')) + len(canonical(item).encode('utf-8')) + 1024
    used = con.execute(f'SELECT coalesce(sum(stored_bytes),0) FROM {TABLE} WHERE namespace_id=?', (namespace,)).fetchone()[0] if schema(con) else 0
    if used + stored_bytes > binding['max_capture_bytes']:
        raise CharacterError('capture_budget_exhausted')
    if apply:
        schema(con, initialize=True)
        con.execute(f'INSERT INTO {TABLE} VALUES(?,?,?,?,?,?,?)',
                    (namespace, item['sequence'], request['operation_id'], request_digest, request['event_json'], canonical(item), stored_bytes))
        row = con.execute(f'SELECT * FROM {TABLE} WHERE namespace_id=? AND sequence=?', (namespace, item['sequence'])).fetchone()
        if receipt(con, row) != item:
            raise CharacterError('capture_readback_failed')
    return {'ok': True, 'contract': CONTRACT, 'status': 'committed' if apply else 'would_append', 'receipt': item,
            'head': {'sequence': item['sequence'], 'digest': item['digest']}}


def run(command, request, binding, db, apply=False, output_limit=MAX_OUTPUT):
    if apply and command != 'append':
        raise CharacterError('apply_only_for_append')
    with database(db, apply=apply) as con:
        result = execute(con, command, request, binding, apply)
        if len((canonical(result) + '\n').encode('utf-8')) > output_limit:
            raise CharacterError('output_transport_limit')
        return result


def main(argv=None):
    try:
        parser = Parser(description=__doc__)
        parser.add_argument('command', choices=['capabilities', 'append', 'lookup', 'read', 'head'])
        parser.add_argument('--access-file')
        parser.add_argument('--db', default=os.environ.get('HAPA_SECOND_BRAIN_DB') or
                            (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT']) / 'live/hapa_second_brain.db')
                             if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else str(Path(__file__).parent / 'hapa_second_brain.db')))
        parser.add_argument('--request', default='-')
        modes = parser.add_mutually_exclusive_group()
        modes.add_argument('--apply', action='store_true')
        modes.add_argument('--dry-run', action='store_true')
        args = parser.parse_args(argv)
        if args.command == 'capabilities':
            result = {'ok': True, 'contract': CONTRACT, 'owner': 'hapa-second-brain',
                      'commands': ['append', 'lookup', 'read', 'head'], 'access': 'private same-UID exact namespace binding',
                      'canonical_memory_promotion': False, 'subscriber_delivery': False, 'max_event_bytes': 131072,
                      'idempotency': 'namespace + operation ID; exact original request', 'cas': 'sequence + digest'}
        else:
            if not args.access_file:
                raise CharacterError('access_file_required')
            result = run(args.command, load_request(args.request, MAX_INPUT), access(args.access_file), args.db, args.apply)
        print(canonical(result))
        return 0
    except Exception as error:
        code = error.code if isinstance(error, CharacterError) else 'capture_request_refused'
        print(canonical({'ok': False, 'contract': CONTRACT, 'error': {'code': code},
                         'status': 'conflict' if code in ('revision_conflict', 'operation_id_conflict') else 'refused'}))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
