import copy
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import character_memory as m


class CharacterMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='hapa-character-history-test-')
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / 'owner.db'
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY,target_type TEXT,target_id TEXT,agent_name TEXT,note_type TEXT,body_md TEXT,confidence REAL,provenance_json TEXT,created_at TEXT)')
        self.binding = {'contract': m.ACCESS_V2, 'epoch': 'test-2', 'owner': m.OWNER,
                        'avatarIds': ['avatar-a', 'avatar-b'], 'actorIds': ['local-operator'], 'projectIds': ['project-a'],
                        'permissions': {'read': True, 'save': True, 'provision': True, 'checkpointRead': True, 'checkpointSave': True}}
        self.subject = {'owner': m.OWNER, 'avatarId': 'avatar-a', 'scope': {'projectId': 'global', 'branchId': None, 'sceneId': None}}
        self.actor = {'actorId': 'local-operator', 'instanceId': 'instance:test:1'}
        self.source = {'owner': 'author-notes', 'id': 'request-1', 'revision': 'unversioned', 'kind': 'authored-note'}
        self.request = {**self.subject, 'operationId': 'test:one', 'actor': self.actor,
                        'expectedRevision': 0, 'expectedDigest': None, 'layers': {k: '' for k in m.LAYERS},
                        'sources': [self.source], 'provenance': {'changeType': 'edit', 'reason': 'Fixture author edit'}}
        self.project = {'owner': m.PROJECT_OWNER, 'projectId': 'project-a', 'branchId': None}
        self.checkpoint = {**self.project, 'operationId': 'checkpoint:one', 'actor': self.actor, 'expectedRevision': 0, 'expectedDigest': None,
                           'snapshotJson': '{ "schemaVersion":"hapa.writers-room.checkpoint-snapshot/1", "project":{"id":"project-a"}}',
                           'characterRefs': [], 'songRefs': [], 'sources': [self.source],
                           'provenance': {'changeType': 'checkpoint', 'reason': 'Checkpoint fixture'}}

    def call(self, cmd='save', request=None, apply=False, binding=None, output_limit=m.MAX_OUTPUT):
        return m.run(cmd, copy.deepcopy(request if request is not None else self.request), binding or self.binding, self.db, apply, output_limit)

    def fail(self, code, **kwargs):
        with self.assertRaises(m.CharacterError) as error:
            self.call(**kwargs)
        self.assertEqual(error.exception.code, code)

    def head(self, subject=None):
        return self.call('read', subject or self.subject)['character']

    def next(self, body=None):
        head = self.head()
        return {**self.request, 'operationId': 'test:' + str(head['revision'] + 1), 'expectedRevision': head['revision'],
                'expectedDigest': head['digest'], 'layers': body or self.request['layers']}

    def next_checkpoint(self):
        head = self.call('checkpoint-read', self.project)['checkpoint']
        return {**self.checkpoint, 'operationId': 'checkpoint:' + str(head['revision'] + 1),
                'expectedRevision': head['revision'], 'expectedDigest': head['digest']}

    def test_read_and_dryrun_never_initialize(self):
        before = self.db.read_bytes()
        self.assertEqual(self.head()['revision'], 0)
        self.assertEqual(self.call()['status'], 'would_save')
        self.assertEqual(self.call('checkpoint-save', self.checkpoint)['status'], 'would_save')
        self.assertEqual(before, self.db.read_bytes())

    def test_save_read_hash_and_attribution(self):
        item = self.call(apply=True)['character']
        self.assertEqual(item, self.head())
        self.assertEqual(m.digest({k:v for k,v in item.items() if k!='digest'}), item['digest'])
        self.assertEqual(item['provenance']['actor'], self.actor)
        self.assertEqual(item['provenance']['sources'], [self.source])
        self.assertIn('+00:00', item['updatedAt'])
        self.assertEqual(item['provenance']['recordVersion'], 2)
        self.assertIsNone(item['provenance']['parentDigest'])

    def test_large_multilingual_layers_lossless(self):
        req=copy.deepcopy(self.request)
        req['layers']['lore']='漢é🙂\n' * 40000
        out=self.call(request=req,apply=True)['character']
        self.assertGreater(len(out['layers']['lore'].encode()),16384)
        self.assertEqual(self.head()['layers'],req['layers'])

    def test_chain_parent_and_original_payload_preserved(self):
        first=self.call(apply=True)['character']
        second=self.call(request=self.next({k:'second' for k in m.LAYERS}),apply=True)['character']
        self.assertEqual(second['provenance']['parentDigest'],first['digest'])
        self.assertEqual(self.call('read',{**self.subject,'revision':1})['character'],first)

    def test_retry_after_later_head(self):
        first=self.call(apply=True)['character']
        self.call(request=self.next(),apply=True)
        retry=self.call(apply=True)
        self.assertEqual(retry['status'],'already_saved')
        self.assertEqual(retry['character'],first)
        self.assertEqual(retry['currentHead']['revision'],2)

    def test_changed_operation_conflict(self):
        self.call(apply=True)
        other=copy.deepcopy(self.request);other['layers']['memory']='changed'
        self.fail('operation_id_conflict',request=other,apply=True)

    def test_operation_cannot_move_identity(self):
        self.call(apply=True)
        self.fail('operation_id_conflict',request={**self.request,'avatarId':'avatar-b'},apply=True)

    def test_stale_revision_and_wrong_digest(self):
        self.call(apply=True)
        self.fail('revision_conflict',request={**self.request,'operationId':'stale'},apply=True)
        self.fail('revision_conflict',request={**self.next(),'expectedDigest':'0'*64},apply=True)

    def test_scope_isolation_and_exact_id(self):
        self.call(apply=True)
        for field,value in [('projectId','p'),('branchId','b'),('sceneId','s')]:
            other=copy.deepcopy(self.subject);other['scope'][field]=value
            self.assertEqual(self.head(other)['revision'],0)
        self.assertEqual(self.head({**self.subject,'avatarId':'avatar-b'})['revision'],0)
        self.fail('access_denied',cmd='read',request={**self.subject,'avatarId':'Avatar A'})
        self.fail('unsupported_owner',cmd='read',request={**self.subject,'owner':'other'})

    def test_actor_and_permissions(self):
        self.fail('actor_not_granted',request={**self.request,'actor':{**self.actor,'actorId':'unknown'}})
        grant=copy.deepcopy(self.binding);grant['permissions']['save']=False
        self.fail('access_denied',binding=grant,apply=True)

    def test_sources_and_provenance_required(self):
        self.fail('nonempty_structured_sources_required',request={**self.request,'sources':[]})
        self.fail('invalid_source',request={**self.request,'sources':['text']})
        self.fail('invalid_provenance',request={**self.request,'provenance':{'changeType':'edit','reason':' '}})
        self.fail('invalid_save_request',request={k:v for k,v in self.request.items() if k!='provenance'})

    def test_legacy_source_form_preserved_exactly(self):
        source={'owner':m.OWNER,'avatarId':'avatar-a','revision':'native-head'}
        saved=self.call(request={**self.request,'sources':[source]},apply=True)['character']
        self.assertEqual(saved['provenance']['sources'],[source])
        self.fail('source_identity_mismatch',request={**self.next(),'sources':[{**source,'avatarId':'avatar-b'}]})

    def test_exact_fields_and_types(self):
        self.fail('invalid_scope',request={**self.request,'scope':{'projectId':'x'}})
        self.fail('invalid_layers',request={**self.request,'layers':{'canon':''}})
        self.fail('invalid_expected_revision',request={**self.request,'expectedRevision':True})
        self.fail('layer_must_be_text',request={**self.request,'layers':{**self.request['layers'],'canon':{}}})

    def test_history_metadata_cursor_no_layer_bodies(self):
        for i in range(5):self.call(request=self.next({k:'large'*10000 for k in m.LAYERS}),apply=True)
        page=self.call('history',{**self.subject,'limit':2})
        self.assertEqual([i['revision'] for i in page['history']],[5,4])
        self.assertEqual(page['nextBeforeRevision'],4)
        self.assertTrue(page['hasMore'])
        self.assertNotIn('layers',m.canonical(page))
        nextpage=self.call('history',{**self.subject,'limit':2,'beforeRevision':4})
        self.assertEqual([i['revision'] for i in nextpage['history']],[3,2])
        last=self.call('history',{**self.subject,'limit':2,'beforeRevision':2})
        self.assertFalse(last['hasMore']);self.assertIsNone(last['nextBeforeRevision'])

    def test_more_than_1000_revisions_without_history_capacity(self):
        # One explicit fixture transaction keeps this regression finite and fast.
        request=copy.deepcopy(self.request)
        with m.database(self.db,True) as con:
            for i in range(1003):
                request['operationId']='many:'+str(i)
                result=m.save(con,request,self.binding,True)['character']
                request['expectedRevision']=result['revision'];request['expectedDigest']=result['digest']
        self.assertEqual(self.head()['revision'],1003)
        out=self.call('history',{**self.subject,'limit':3})
        self.assertEqual(len(out['history']),3)
        self.assertEqual(out['history'][0]['revision'],1003)

    def test_page_limits(self):
        self.fail('invalid_history_limit',cmd='history',request={**self.subject,'limit':101})
        self.fail('invalid_history_cursor',cmd='history',request={**self.subject,'beforeRevision':True})

    def test_asof_and_revision_selector(self):
        first=self.call(apply=True)['character']
        self.call(request=self.next(),apply=True)
        old=self.call('read',{**self.subject,'asOf':first['updatedAt']})
        self.assertEqual(old['character'],first)
        self.assertTrue(old['historical']);self.assertEqual(old['currentHead']['revision'],2)
        self.fail('exclusive_revision_or_asof_required',cmd='read',request={**self.subject,'revision':1,'asOf':first['updatedAt']})
        self.fail('invalid_timestamp',cmd='read',request={**self.subject,'asOf':'2026-01-01'})
        self.fail('revision_not_found',cmd='read',request={**self.subject,'revision':9})

    def test_restore_appends_and_checks_historical_content(self):
        first=self.call(apply=True)['character']
        self.call(request=self.next({k:'new' for k in m.LAYERS}),apply=True)
        request={**self.next(),'provenance':{'changeType':'restore','reason':'Return to first','restoreFrom':m.current_meta(first)}}
        restored=self.call(request=request,apply=True)['character']
        self.assertEqual(restored['revision'],3);self.assertEqual(restored['layers'],first['layers'])
        self.fail('restore_reference_mismatch',request={**self.next({k:'wrong' for k in m.LAYERS}),'provenance':request['provenance']},apply=True)

    def test_output_transport_refusal_rolls_back(self):
        self.fail('output_transport_limit',apply=True,output_limit=100)
        self.assertEqual(self.head()['revision'],0)
        with sqlite3.connect(self.db) as con:self.assertIsNone(con.execute("SELECT name FROM sqlite_master WHERE name=?",(m.TABLE,)).fetchone())

    def test_output_budget_includes_exact_final_newline(self):
        self.call(apply=True)
        encoded=len(m.canonical(self.call(apply=True)).encode())
        self.fail('output_transport_limit',apply=True,output_limit=encoded)
        self.assertEqual(self.call(apply=True,output_limit=encoded+1)['status'],'already_saved')

    def test_request_transport_byte_limit_no_truncation(self):
        raw=json.dumps(self.request).encode()
        with patch.object(sys,'stdin',type('Input',(),{'buffer':io.BytesIO(raw)})()):
            with self.assertRaises(m.CharacterError) as e:m.load_request('-',10)
        self.assertEqual(e.exception.code,'request_transport_limit')
        with patch.object(sys,'stdin',type('Input',(),{'buffer':io.BytesIO(raw)})()):self.assertEqual(m.load_request('-',len(raw)),self.request)

    def test_private_binding_v1_v2_and_fifo(self):
        path=Path(self.tmp.name)/'access.json';path.write_text(json.dumps(self.binding));path.chmod(0o600)
        self.assertEqual(m.access(path),self.binding)
        legacy=copy.deepcopy(self.binding);legacy['contract']=m.ACCESS_CONTRACT;legacy.pop('projectIds')
        for field in ['checkpointRead','checkpointSave']:legacy['permissions'].pop(field)
        path.write_text(json.dumps(legacy));self.assertEqual(m.access(path),legacy)
        self.assertEqual(self.call('read',self.subject,binding=legacy)['character']['revision'],0)
        self.fail('project_access_denied',cmd='checkpoint-read',request=self.project,binding=legacy)
        path.chmod(0o644)
        with self.assertRaises(ValueError):m.access(path)
        fifo=Path(self.tmp.name)/'fifo';os.mkfifo(fifo)
        with self.assertRaises(ValueError):m.access(fifo)

    def test_append_only_guard_and_tamper(self):
        self.call(apply=True)
        with sqlite3.connect(self.db) as con:
            with self.assertRaises(sqlite3.IntegrityError):con.execute('DELETE FROM character_memory_revisions')
            con.execute('DROP TRIGGER character_memory_no_update')
        self.fail('immutable_history_guard_missing_or_changed',cmd='read',request=self.subject)
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE character_memory_revisions SET layers_json=?",(json.dumps({k:'bad' for k in m.LAYERS}),))
            con.execute(m.TRIGGERS['character_memory_no_update'])
        self.fail('stored_record_integrity_error',cmd='read',request=self.subject)

    def test_legacy_rows_continue_without_rewrite(self):
        p={'operationId':'legacy','actor':self.actor,'sources':[], 'previousDigest':None,'authority':'legacy attribution'}
        item={**self.subject,'revision':1,'layers':{k:'original' for k in m.LAYERS},'updatedAt':'2026-10-01T12:00:00+00:00','provenance':p}
        item['digest']=m.digest(item)
        with m.database(self.db,True) as con:
            m.initialize(con)
            con.execute('INSERT INTO character_memory_revisions VALUES (?,?,?,?,?,?,?,?,?)',(m.digest(self.subject),1,item['digest'],m.OWNER,'avatar-a',m.canonical(self.subject['scope']),m.canonical(item['layers']),m.canonical(p),item['updatedAt']))
            con.execute('INSERT INTO character_memory_operations VALUES (?,?,?,?,?)',('legacy','0'*64,m.digest(self.subject),1,item['digest']))
        self.assertEqual(self.head(),item)
        new=self.call(request=self.next(),apply=True)['character']
        self.assertEqual(new['provenance']['parentDigest'],item['digest'])
        self.assertEqual(self.call('read',{**self.subject,'revision':1})['character'],item)
        out=self.call('verify',{**self.subject,'limit':100})
        self.assertEqual([r['recordVersion'] for r in out['history']],[2,1])

    def test_provision_provenance_atomic_and_idempotent(self):
        request={'owner':m.OWNER,'operationId':'install','actor':self.actor,'avatarIds':['avatar-a','avatar-b'],'sources':[self.source],'provenance':{'changeType':'initialization','reason':'Create empty records'}}
        self.assertEqual(len(self.call('provision',request,True)['characters']),2)
        self.assertEqual({r['status'] for r in self.call('provision',request,True)['characters']},{'existing'})
        self.assertEqual(self.head()['provenance']['changeType'],'initialization')

    def test_wrong_database_and_private_notes_unchanged(self):
        other=Path(self.tmp.name)/'wrong.db';other.touch()
        with self.assertRaises(m.CharacterError):m.run('read',self.subject,self.binding,other)
        with sqlite3.connect(self.db) as con:
            con.execute('INSERT INTO agent_notes VALUES (?,?,?,?,?,?,?,?,?)',('private','agent_identity','agent:someone','instance:x','anchor','not for this feature',1,'{}','now'))
        self.call(apply=True)
        self.call('checkpoint-save',self.checkpoint,True)
        with sqlite3.connect(self.db) as con:self.assertEqual(con.execute('SELECT body_md FROM agent_notes').fetchall(),[('not for this feature',)])

    def test_checkpoint_exact_snapshot_and_metadata(self):
        item=self.call('checkpoint-save',self.checkpoint,True)['checkpoint']
        self.assertEqual(item['snapshotJson'],self.checkpoint['snapshotJson'])
        self.assertEqual(item['snapshotDigest'],m.hash_text(self.checkpoint['snapshotJson']))
        self.assertEqual(self.call('checkpoint-read',self.project)['checkpoint'],item)
        self.assertEqual(m.digest({k:v for k,v in item.items() if k!='digest'}),item['digest'])

    def test_checkpoint_pins_character_refs_and_lyrics_excerpt(self):
        character=self.call(apply=True)['character']
        quote='First line\nSecond line'
        ref={'owner':m.OWNER,'id':'echo-song-1','revision':'c'*64,'digest':'c'*64,'title':'Fixture song',
             'excerpt':{'startLine':1,'endLine':2,'text':quote,'sha256':m.hash_text(quote)},'target':{'kind':'scene','id':'s-1'},'source':{'ref':'owner:echo-song-1','timestamp':'2026-10-04T00:00:00Z'}}
        request={**self.checkpoint,'characterRefs':[{**self.subject,**m.current_meta(character)}],'songRefs':[ref]}
        saved=self.call('checkpoint-save',request,True)['checkpoint']
        self.call(request=self.next({k:'later' for k in m.LAYERS}),apply=True)
        read=self.call('checkpoint-read',self.project)['checkpoint']
        self.assertEqual(saved,read);self.assertEqual(read['characterRefs'][0]['revision'],1)
        self.assertEqual(read['songRefs'][0]['excerpt']['text'],quote)

    def test_checkpoint_rejects_wrong_character_and_excerpt_hash(self):
        character=self.call(apply=True)['character']
        request={**self.checkpoint,'characterRefs':[{**self.subject,'revision':1,'digest':'0'*64}]}
        self.fail('character_reference_mismatch',cmd='checkpoint-save',request=request,apply=True)
        request={**self.checkpoint,'songRefs':[{'owner':m.OWNER,'id':'song','revision':'unversioned','digest':'a'*64,'excerpt':{'text':'x','sha256':'wrong'}}]}
        self.fail('song_excerpt_digest_mismatch',cmd='checkpoint-save',request=request,apply=True)
        self.assertEqual(self.call('checkpoint-read',self.project)['checkpoint']['revision'],0)

    def test_checkpoint_cas_retry_history_asof(self):
        first=self.call('checkpoint-save',self.checkpoint,True)['checkpoint']
        second=self.call('checkpoint-save',self.next_checkpoint(),True)['checkpoint']
        self.assertEqual(second['provenance']['parentDigest'],first['digest'])
        retry=self.call('checkpoint-save',self.checkpoint,True)
        self.assertEqual(retry['checkpoint'],first);self.assertEqual(retry['currentHead']['revision'],2)
        self.fail('revision_conflict',cmd='checkpoint-save',request={**self.checkpoint,'operationId':'stale'},apply=True)
        self.assertEqual(self.call('checkpoint-read',{**self.project,'asOf':first['updatedAt']})['checkpoint'],first)
        page=self.call('checkpoint-history',{**self.project,'limit':1})
        self.assertEqual(page['nextBeforeRevision'],2)
        self.assertNotIn('snapshotJson',page['history'][0])
        self.assertEqual(len(self.call('checkpoint-verify',self.project)['history']),2)

    def test_checkpoint_project_grants(self):
        self.fail('project_access_denied',cmd='checkpoint-save',request={**self.checkpoint,'projectId':'foreign'},apply=True)
        grant=copy.deepcopy(self.binding);grant['permissions']['checkpointSave']=False
        self.fail('project_access_denied',cmd='checkpoint-save',request=self.checkpoint,apply=True,binding=grant)

    def test_checkpoint_cannot_reference_ungranted_character(self):
        self.call(apply=True)
        grant=copy.deepcopy(self.binding);grant['avatarIds']=['avatar-b']
        request={**self.checkpoint,'characterRefs':[{**self.subject,**m.current_meta(self.head())}]}
        self.fail('access_denied',cmd='checkpoint-save',request=request,apply=True,binding=grant)

    def test_checkpoint_restore_links_source_without_mutating_characters(self):
        self.call(apply=True)
        first=self.call('checkpoint-save',self.checkpoint,True)['checkpoint']
        req={**self.next_checkpoint(),
             'provenance':{'changeType':'restore','reason':'Load checkpoint into editor','restoreFrom':m.current_meta(first)}}
        restored=self.call('checkpoint-save',req,True)['checkpoint']
        self.assertEqual(restored['revision'],2);self.assertEqual(self.head()['revision'],1)
        wrong={**self.next_checkpoint(),'snapshotJson':'{"arbitrary":true}','provenance':req['provenance']}
        self.fail('restore_reference_mismatch',cmd='checkpoint-save',request=wrong,apply=True)
        self.assertEqual(self.call('checkpoint-read',{**self.project,'revision':1})['checkpoint'],first)

    def test_checkpoint_immutable_guard_and_output_rollback(self):
        self.fail('output_transport_limit',cmd='checkpoint-save',request=self.checkpoint,apply=True,output_limit=100)
        self.assertEqual(self.call('checkpoint-read',self.project)['checkpoint']['revision'],0)
        self.call('checkpoint-save',self.checkpoint,True)
        with sqlite3.connect(self.db) as con:
            with self.assertRaises(sqlite3.IntegrityError):con.execute('DELETE FROM writer_project_checkpoints')
            con.execute('DROP TRIGGER writer_checkpoint_no_update')
        self.fail('immutable_checkpoint_guard_missing_or_changed',cmd='checkpoint-read',request=self.project)

    def test_checkpoint_nonfinite_or_nonobject_snapshot_refuses(self):
        for raw in ['[]','{"a":NaN}','not-json']:
            self.fail('invalid_snapshot_json',cmd='checkpoint-save',request={**self.checkpoint,'snapshotJson':raw},apply=True)


if __name__=='__main__':unittest.main()
