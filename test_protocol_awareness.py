import sqlite3
import unittest
import test_protocol_catalog as fixtures
from protocol_catalog import sync
from protocol_awareness import record, status, exists


class AwarenessTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixtures.ProtocolTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.con = self.fixture.con
        self.docs = self.fixture.docs()
        sync(self.con, self.docs, True)
        self.base = {'agent':'agent:test', 'instance':'instance:test:one', 'context':'context:one',
            'protocol':'test-protocol', 'revision':self.docs[0]['metadata']['body_sha256'],
            'stage':'presented', 'event_key':'present-1', 'evidence_ref':'fixture:exact-document'}

    def event(self, stage, **kw):
        e = {**self.base, 'stage':stage, 'event_key':stage+'-1', **kw}
        if stage in {'acknowledged','challenged'}:
            e['reflection']={'purpose':'Preserve evidence.', 'application':'Use exact source.', 'question':'What is missing?'}
        return e

    def row(self, **kw):
        return status(self.con,self.docs,kw.get('agent',self.base['agent']),
                      kw.get('instance',self.base['instance']),kw.get('context',self.base['context']))['protocols'][0]

    def present_ack(self):
        record(self.con,self.docs,self.event('presented'),True)
        record(self.con,self.docs,self.event('acknowledged'),True)

    def test_status_and_dry_run_have_no_schema_side_effect(self):
        self.assertEqual(self.row()['next_action'],'read')
        self.assertEqual(record(self.con,self.docs,self.base)['state'],'validated_dry_run')
        self.assertFalse(exists(self.con))

    def test_presented_does_not_mean_read(self):
        record(self.con,self.docs,self.base,True)
        self.assertTrue(self.row()['presented'])
        self.assertFalse(self.row()['acknowledged'])
        self.assertEqual(self.row()['next_action'],'read_and_acknowledge')

    def test_ack_requires_presentation_same_context(self):
        with self.assertRaisesRegex(ValueError,'presentation'):
            record(self.con,self.docs,self.event('acknowledged'),True)
        record(self.con,self.docs,self.base,True)
        with self.assertRaisesRegex(ValueError,'presentation'):
            record(self.con,self.docs,self.event('acknowledged',context='context:two'),True)

    def test_application_needs_ack_and_is_reported_not_certified(self):
        record(self.con,self.docs,self.base,True)
        with self.assertRaisesRegex(ValueError,'acknowledgement'):
            record(self.con,self.docs,self.event('applied'),True)
        record(self.con,self.docs,self.event('acknowledged'),True)
        r=record(self.con,self.docs,self.event('applied'),True)
        self.assertIn('not verified',r['claim'])
        self.assertTrue(self.row()['application_recorded'])

    def test_revision_change_requires_read(self):
        self.present_ack()
        (self.fixture.root/'p.md').write_text('# Revised purpose')
        self.docs=self.fixture.docs()
        self.assertFalse(self.row()['catalog_current'])
        self.assertEqual(self.row()['next_action'],'read_changed_revision')
        with self.assertRaisesRegex(ValueError,'stale source'):
            record(self.con,self.docs,self.event('presented',event_key='new'),True)

    def test_instance_context_and_agent_do_not_inherit_ack(self):
        self.present_ack()
        self.assertEqual(self.row(context='context:compact-2')['next_action'],'reload_for_this_context')
        self.assertEqual(self.row(instance='instance:test:two')['next_action'],'reload_for_this_context')
        self.assertEqual(self.row(agent='agent:other')['historical_events'],0)

    def test_invalidation_preserves_history_and_requires_new_ack(self):
        self.present_ack()
        record(self.con,self.docs,self.event('invalidated'),True)
        self.assertEqual(self.row()['next_action'],'reload_after_invalidation')
        record(self.con,self.docs,self.event('presented',event_key='present-2'),True)
        self.assertFalse(self.row()['acknowledged'])
        self.assertEqual(self.row()['historical_events'],4)

    def test_exact_replay_is_noop_even_after_invalidation(self):
        e=self.event('presented'); r=record(self.con,self.docs,e,True)
        record(self.con,self.docs,self.event('invalidated'),True)
        again=record(self.con,self.docs,e,True)
        self.assertEqual(r['event_id'],again['event_id'])
        self.assertEqual(again['state'],'already_recorded')
        self.assertFalse(self.row()['presented'])

    def test_conflicting_key_and_history_changes_refuse(self):
        e=self.event('presented'); record(self.con,self.docs,e,True)
        with self.assertRaisesRegex(ValueError,'key conflict'):
            record(self.con,self.docs,{**e,'evidence_ref':'different'},True)
        for sql in ['DELETE FROM protocol_awareness_events',"UPDATE protocol_awareness_events SET stage='applied'"]:
            with self.assertRaises(sqlite3.IntegrityError): self.con.execute(sql)
            self.con.rollback()

    def test_challenge_is_not_failed_acknowledgement(self):
        self.present_ack()
        record(self.con,self.docs,self.event('challenged'),True)
        self.assertTrue(self.row()['challenge_recorded'])
        self.assertTrue(self.row()['acknowledged'])

    def test_unknown_mastery_and_empty_reflection_refuse(self):
        for bad in [self.event('internalized'),{**self.event('acknowledged'),'reflection':{}},
                    {**self.base,'revision':'0'*64}, {**self.base,'extra':'field'}]:
            with self.assertRaises(ValueError): record(self.con,self.docs,bad,True)
        self.assertFalse(exists(self.con))

    def test_stale_catalog_refuses_writes(self):
        self.con.execute("UPDATE wiki_articles SET body_md='changed outside'");self.con.commit()
        self.assertFalse(self.row()['catalog_current'])
        with self.assertRaisesRegex(ValueError,'catalog stale'):
            record(self.con,self.docs,self.base,True)

    def test_failed_insert_rolls_back(self):
        record(self.con,self.docs,self.base,True)
        self.con.execute("CREATE TRIGGER reject_awareness BEFORE INSERT ON protocol_awareness_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError): record(self.con,self.docs,self.event('acknowledged'),True)
        self.assertEqual(self.row()['historical_events'],1)


if __name__=='__main__': unittest.main()
