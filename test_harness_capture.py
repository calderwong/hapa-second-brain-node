import copy
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

import harness_capture as m


class CaptureTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='hapa-capture-test-')
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'owner.db'
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY,target_type TEXT,target_id TEXT,agent_name TEXT,note_type TEXT,body_md TEXT,confidence REAL,provenance_json TEXT,created_at TEXT)')
        self.binding = {'contract': m.ACCESS, 'epoch': 'fixture-1', 'principal_id': 'fixture-host',
                        'trust_domain_id': 'fixture-domain', 'namespace_id': 'fixture-namespace-red',
                        'owner_avatar_id': 'fixture-avatar-red', 'producer_kind': 'fixture',
                        'harness_id': 'hapa-harness', 'harness_revision': 'test', 'executor_node_id': 'fixture-node',
                        'permissions': {'read': True, 'append': True}, 'max_capture_bytes': 1048576}
        self.request = self.request_for('event-1')

    def request_for(self, op, sequence=0, digest=None):
        event = {'id': op, 'type': 'admitted', 'payload': {'text': '漢🙂\n exact'},
                 'provenance': {'recorded_by': 'forged-model-claim', 'owner_namespace': 'fixture-namespace-red',
                                'acting_avatar': 'fixture-avatar-red', 'producer_model': {'value': None, 'reason': 'fixture'}}}
        raw = json.dumps(event, ensure_ascii=False)
        return {'operation_id': op, 'expected_sequence': sequence, 'expected_digest': digest,
                'event_json': raw, 'event_sha256': m.hash_text(raw)}

    def call(self, command='append', request=None, apply=True, binding=None, **kwargs):
        return m.run(command, request if request is not None else self.request,
                     binding or self.binding, self.db, apply=apply, **kwargs)

    def refusal(self, code, **kwargs):
        with self.assertRaises(m.CharacterError) as error:
            self.call(**kwargs)
        self.assertEqual(error.exception.code, code)

    def test_dry_run_and_reads_do_not_create_schema(self):
        before = self.db.read_bytes()
        self.assertEqual(self.call(apply=False)['status'], 'would_append')
        self.assertEqual(self.call('head', {}, False)['head']['sequence'], 0)
        self.assertEqual(self.call('lookup', {'operation_id': 'absent'}, False)['status'], 'not_found')
        self.assertEqual(before, self.db.read_bytes())

    def test_host_stamp_exact_content_and_separate_subscriber(self):
        receipt = self.call()['receipt']
        self.assertEqual(receipt['recorded_by'], 'fixture-host')
        self.assertEqual(receipt['os_uid'], os.getuid())
        self.assertEqual(receipt['subscriber_acknowledgment'], 'not_dispatched')
        read = self.call('read', {'operation_id': 'event-1'}, False)
        self.assertEqual(read['event_json'], self.request['event_json'])
        self.assertEqual(read['receipt'], receipt)

    def test_duplicate_after_successive_interruptions_and_later_head(self):
        first = self.call()['receipt']
        # Each call uses a fresh connection; original receipt survives lost ack.
        self.assertEqual(self.call('lookup', {'operation_id': 'event-1'}, False)['receipt'], first)
        second = self.call(request=self.request_for('event-2', 1, first['digest']))['receipt']
        self.assertEqual(self.call()['receipt'], first)
        self.assertEqual(self.call()['head']['sequence'], 2)
        self.assertEqual(second['parent_digest'], first['digest'])
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute('SELECT count(*) FROM harness_capture_events').fetchone()[0], 2)

    def test_stale_cas_and_incompatible_operation(self):
        self.call()
        self.refusal('revision_conflict', request=self.request_for('event-2'))
        changed = {**self.request, 'expected_sequence': 1}
        self.refusal('operation_id_conflict', request=changed)

    def test_cannot_set_receipt_identity_or_cross_namespace(self):
        self.refusal('invalid_append_request', request={**self.request, 'recorded_by': 'owner'})
        raw = json.loads(self.request['event_json'])
        raw['provenance']['owner_namespace'] = 'someone-else'
        changed = {**self.request, 'event_json': json.dumps(raw)}
        changed['event_sha256'] = m.hash_text(changed['event_json'])
        self.refusal('capture_namespace_mismatch', request=changed)

    def test_namespace_principal_cannot_change(self):
        receipt = self.call()['receipt']
        other = {**self.binding, 'principal_id': 'other'}
        self.refusal('capture_namespace_binding_conflict', command='head', request={}, apply=False, binding=other)
        self.refusal('capture_namespace_binding_conflict', command='lookup', request={'operation_id': 'event-1'}, apply=False, binding=other)
        self.refusal('capture_namespace_binding_conflict', request=self.request_for('event-2', 1, receipt['digest']), binding=other)

    def test_permissions_rechecked(self):
        binding = {**self.binding, 'permissions': {'append': False, 'read': False}}
        self.refusal('capture_access_denied', binding=binding)
        self.refusal('capture_access_denied', command='lookup', request={'operation_id': 'event-1'}, apply=False, binding=binding)

    def test_missing_owner_not_empty(self):
        self.db.unlink()
        self.refusal('existing_owner_database_required', command='head', request={}, apply=False)

    def test_output_failure_rolls_back_schema_and_record(self):
        before = self.db.read_bytes()
        self.refusal('output_transport_limit', output_limit=32)
        self.assertEqual(before, self.db.read_bytes())

    def test_digest_mismatch_and_append_only_guards(self):
        self.refusal('capture_event_digest_mismatch', request={**self.request, 'event_sha256': '0' * 64})
        self.call()
        with sqlite3.connect(self.db) as con:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute('DELETE FROM harness_capture_events')
            con.execute('DROP TRIGGER harness_capture_no_update')
        self.refusal('capture_guard_missing_or_changed', command='head', request={}, apply=False)

    def test_private_binding_symlink_and_foreign_contract_refused(self):
        access = Path(self.tmp.name) / 'access.json'
        access.write_text(json.dumps(self.binding))
        access.chmod(0o600)
        self.assertEqual(m.access(access), self.binding)
        access.chmod(0o644)
        with self.assertRaises(ValueError):
            m.access(access)
        link = Path(self.tmp.name) / 'link'
        link.symlink_to(access)
        with self.assertRaises(OSError):
            m.access(link)
        self.refusal('invalid_capture_access_contract', binding={**self.binding, 'contract': 'hapa.character-access/v2'})

    def test_budget_refusal_preserves_prior_head(self):
        first = self.call()['receipt']
        req = self.request_for('event-2', 1, first['digest'])
        event = json.loads(req['event_json'])
        event['payload']['text'] = 'x' * 4096
        req['event_json'] = json.dumps(event)
        req['event_sha256'] = m.hash_text(req['event_json'])
        self.refusal('capture_budget_exhausted', request=req, binding={**self.binding, 'max_capture_bytes': 4096})
        self.assertEqual(self.call('head', {}, False)['head']['sequence'], 1)


if __name__ == '__main__':
    unittest.main()
