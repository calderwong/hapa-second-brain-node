import copy
import io
import json
import os
from pathlib import Path
import signal
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import character_memory as m


class CharacterMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='hapa-character-memory-test-')
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'owner.db'
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY,target_type TEXT,target_id TEXT,agent_name TEXT,note_type TEXT,body_md TEXT,confidence REAL,provenance_json TEXT,created_at TEXT)')
        self.binding = {'contract': m.ACCESS_CONTRACT, 'epoch': 'test-1', 'owner': m.OWNER,
                        'avatarIds': ['avatar-a', 'avatar-b'], 'actorIds': ['local-operator'],
                        'permissions': {'read': True, 'save': True, 'provision': True}}
        self.subject = {'owner': m.OWNER, 'avatarId': 'avatar-a', 'scope': {'projectId': 'global', 'branchId': None, 'sceneId': None}}
        self.request = {**self.subject, 'operationId': 'test:one', 'actor': {'actorId': 'local-operator', 'instanceId': 'instance:test:1'},
                        'expectedRevision': 0, 'expectedDigest': None, 'layers': {k: '' for k in m.LAYERS},
                        'sources': [{'owner': m.OWNER, 'avatarId': 'avatar-a', 'revision': 'owner-digest'}]}

    def call(self, cmd='save', request=None, apply=False, binding=None):
        return m.run(cmd, copy.deepcopy(request if request is not None else self.request), binding or self.binding, self.db, apply)

    def fail(self, code, **kwargs):
        with self.assertRaises(m.CharacterError) as error:
            self.call(**kwargs)
        self.assertEqual(error.exception.code, code)

    def head(self, subject=None):
        return self.call('read', subject or self.subject)['character']

    def next(self, layers=None):
        head = self.head()
        return {**self.request, 'operationId': 'test:' + str(head['revision'] + 1), 'expectedRevision': head['revision'],
                'expectedDigest': head['digest'], 'layers': layers or self.request['layers']}

    def test_read_missing_schema_is_empty_without_writes(self):
        before = self.db.read_bytes()
        out = self.call('read', self.subject)
        self.assertEqual(out['status'], 'uninitialized')
        self.assertEqual(out['character']['revision'], 0)
        self.assertIsNone(out['character']['digest'])
        self.assertEqual(before, self.db.read_bytes())

    def test_dry_run_does_not_initialize(self):
        before = self.db.read_bytes()
        self.assertEqual(self.call()['status'], 'would_save')
        self.assertEqual(before, self.db.read_bytes())

    def test_apply_and_exact_readback(self):
        saved = self.call(apply=True)
        self.assertEqual(saved['character'], self.head())
        self.assertEqual(saved['character']['provenance']['actor'], self.request['actor'])

    def test_retry_idempotent_after_newer_revision(self):
        first = self.call(apply=True)['character']
        self.call(request=self.next({'canon': 'new', 'memory': '', 'development': '', 'lore': ''}), apply=True)
        retry = self.call(apply=True)
        self.assertEqual(retry['status'], 'already_saved')
        self.assertEqual(retry['character'], first)
        self.assertEqual(retry['currentHead']['revision'], 2)
        self.assertEqual(self.head()['revision'], 2)

    def test_changed_operation_conflict(self):
        self.call(apply=True)
        other = copy.deepcopy(self.request)
        other['layers']['memory'] = 'changed'
        self.fail('operation_id_conflict', request=other, apply=True)
        self.assertEqual(self.head()['revision'], 1)

    def test_operation_cannot_move_identity(self):
        self.call(apply=True)
        other = copy.deepcopy(self.request)
        other['avatarId'] = 'avatar-b'
        other['sources'] = []
        self.fail('operation_id_conflict', request=other, apply=True)

    def test_stale_revision_conflict(self):
        self.call(apply=True)
        other = {**self.request, 'operationId': 'stale'}
        self.fail('revision_conflict', request=other, apply=True)

    def test_wrong_digest_conflict(self):
        self.call(apply=True)
        other = {**self.next(), 'expectedDigest': '0' * 64}
        self.fail('revision_conflict', request=other, apply=True)

    def test_scope_isolation(self):
        self.call(apply=True)
        for field, value in [('projectId', 'novel'), ('branchId', 'alternate'), ('sceneId', 'sc-1')]:
            other = copy.deepcopy(self.subject)
            other['scope'][field] = value
            self.assertEqual(self.head(other)['revision'], 0)
        self.assertEqual(self.head({**self.subject, 'avatarId': 'avatar-b'})['revision'], 0)

    def test_exact_id_grant(self):
        self.fail('access_denied', cmd='read', request={**self.subject, 'avatarId': 'Avatar A'})
        self.fail('unsupported_owner', cmd='read', request={**self.subject, 'owner': 'someone-else'})

    def test_actor_grant(self):
        other = {**self.request, 'actor': {'actorId': 'not-granted', 'instanceId': 'instance:test:2'}}
        self.fail('actor_not_granted', request=other, apply=True)

    def test_permission(self):
        grant = copy.deepcopy(self.binding)
        grant['permissions']['save'] = False
        self.fail('access_denied', binding=grant, apply=True)

    def test_source_identity(self):
        other = {**self.request, 'sources': [{'owner': m.OWNER, 'avatarId': 'avatar-b', 'revision': 'x'}]}
        self.fail('source_identity_mismatch', request=other)

    def test_layer_byte_limit(self):
        other = copy.deepcopy(self.request)
        other['layers']['memory'] = 'é' * 8192
        self.assertEqual(self.call(request=other, apply=True)['status'], 'saved')
        other['layers']['memory'] += 'é'
        self.fail('layer_byte_ceiling', request=other)

    def test_scope_and_layer_fields_exact(self):
        self.fail('invalid_scope', request={**self.request, 'scope': {'projectId': 'x'}})
        self.fail('invalid_layers', request={**self.request, 'layers': {'canon': ''}})
        self.fail('invalid_expected_revision', request={**self.request, 'expectedRevision': True})

    def test_history_explicit_omissions_and_budget(self):
        body = {k: 'x' * 16000 for k in m.LAYERS}
        for i in range(5):
            self.call(request=self.next(body), apply=True)
        out = self.call('history', {**self.subject, 'limit': 50})
        self.assertLessEqual(len(m.canonical(out).encode()), m.MAX_REQUEST)
        self.assertGreater(out['omittedRevisions'], 0)
        self.assertEqual(out['totalRevisions'], 5)
        self.assertEqual(out['history'][0]['revision'], 5)

    def test_history_limit(self):
        self.fail('invalid_history_limit', cmd='history', request={**self.subject, 'limit': 51})

    def test_provision_bounded_and_reuse(self):
        manifest = {'owner': m.OWNER, 'operationId': 'install', 'actor': self.request['actor'], 'avatarIds': ['avatar-a', 'avatar-b']}
        dry = self.call('provision', manifest)
        self.assertFalse(dry['applied'])
        self.assertEqual(self.head()['revision'], 0)
        saved = self.call('provision', manifest, True)
        self.assertEqual(len(saved['characters']), 2)
        retry = self.call('provision', manifest, True)
        self.assertEqual({i['status'] for i in retry['characters']}, {'existing'})
        self.assertEqual(self.head()['layers'], {k: '' for k in m.LAYERS})

    def test_provision_atomic_on_late_failure(self):
        manifest = {'owner': m.OWNER, 'operationId': 'install', 'actor': self.request['actor'], 'avatarIds': ['avatar-a', 'z-not-granted']}
        self.fail('access_denied', cmd='provision', request=manifest, apply=True)
        self.assertEqual(self.head()['revision'], 0)
        with sqlite3.connect(self.db) as con:
            self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name=?", (m.TABLE,)).fetchone())

    def test_capacity_rollback_and_idempotence(self):
        self.call(apply=True)
        with patch.object(m, 'MAX_ROWS', 1):
            self.assertEqual(self.call(apply=True)['status'], 'already_saved')
            self.fail('history_capacity_exceeded', request=self.next(), apply=True)
        self.assertEqual(self.head()['revision'], 1)

    def test_byte_capacity_rollback(self):
        self.call(apply=True)
        with patch.object(m, 'MAX_SOURCE_BYTES', 1500):
            self.fail('history_capacity_exceeded', request=self.next({k: 'x' * 200 for k in m.LAYERS}), apply=True)
        self.assertEqual(self.head()['revision'], 1)

    def test_history_append_only(self):
        self.call(apply=True)
        with sqlite3.connect(self.db) as con:
            for sql in ['UPDATE character_memory_revisions SET avatar_id="wrong"', 'DELETE FROM character_memory_revisions', 'DELETE FROM character_memory_operations']:
                with self.assertRaises(sqlite3.IntegrityError):
                    con.execute(sql)

    def test_tampered_record_refused(self):
        self.call(apply=True)
        with sqlite3.connect(self.db) as con:
            con.execute('DROP TRIGGER character_memory_no_update')
            con.execute("UPDATE character_memory_revisions SET layers_json=?", (json.dumps({k: 'bad' for k in m.LAYERS}),))
            con.execute(m.TRIGGERS['character_memory_no_update'])
        self.fail('stored_record_integrity_error', cmd='read', request=self.subject)

    def test_missing_guard_refuses(self):
        self.call(apply=True)
        with sqlite3.connect(self.db) as con:
            con.execute('DROP TRIGGER character_memory_no_update')
        self.fail('immutable_history_guard_missing_or_changed', cmd='read', request=self.subject)

    def test_private_binding_and_fifo_refusal(self):
        path = Path(self.tmp.name) / 'access.json'
        path.write_text(json.dumps(self.binding))
        path.chmod(0o600)
        self.assertEqual(m.access(path), self.binding)
        path.chmod(0o644)
        with self.assertRaises(ValueError):
            m.access(path)
        fifo = Path(self.tmp.name) / 'fifo'
        os.mkfifo(fifo)
        with self.assertRaises(ValueError):
            m.access(fifo)

    def test_wrong_database_refused(self):
        other = Path(self.tmp.name) / 'empty.db'
        other.touch()
        with self.assertRaises(m.CharacterError) as e:
            m.run('read', self.subject, self.binding, other)
        self.assertEqual(e.exception.code, 'existing_second_brain_schema_required')

    def test_no_personal_note_read_or_write(self):
        with sqlite3.connect(self.db) as con:
            con.execute('INSERT INTO agent_notes VALUES (?,?,?,?,?,?,?,?,?)', ('private', 'agent_identity', 'agent:someone', 'instance:x', 'anchor', 'not for this feature', 1, '{}', 'now'))
        self.call(apply=True)
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute('SELECT body_md FROM agent_notes').fetchall(), [('not for this feature',)])


if __name__ == '__main__':
    unittest.main()
