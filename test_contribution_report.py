"""Tests use made-up records, never a personal store."""
import json
from pathlib import Path
import sqlite3
import unittest

from contribution_report import visible, chain, inherited_pair, digest
from contribution_refresh import brain, Owner, Message, Pair

class SourceTests(unittest.TestCase):
    def test_harness_roles(self):
        from contribution_report import hermes_placement
        self.assertEqual(hermes_placement('[CONTEXT COMPACTION — reference]', 'desktop', 2),'runtimeNotice')
        self.assertEqual(hermes_placement('Check my plan','desktop',1),'person')
        self.assertEqual(hermes_placement('Review this', 'cli',1),'unresolvedCLI')
        self.assertEqual(hermes_placement('hello', 'cli',7,True),'repeatedSessionSetup')
        self.assertEqual(hermes_placement('hello', 'cli',7),'person')
        self.assertEqual(hermes_placement('work kanban task t_fake', 'cli',4),'toolRequest')
        self.assertEqual(hermes_placement('Model switch', 'desktop',4,automated='model_switch'),'runtimeNotice')

    def test_pending_response(self):
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.execute('pragma foreign_keys=on')
        brain.ensure_schema(c)
        m=Message('one','2026-01-01T00:00:00+00:00','prompt','line:1')
        n=Message('two','2026-01-01T00:00:07+00:00','response','line:2')
        for answers in ([],[],[n],[n]):
            o=Owner(c,True)
            o.accept('example','thread',Path('example.txt'),'b'*64 if answers else 'a'*64,
                     'synthetic',Pair(m,answers,'input',bool(answers)))
            o.finish_unit()
        self.assertEqual([c.execute('select count(*) from '+name).fetchone()[0] for name in
                          ('ai_chat_messages','ai_chat_turns','hapa_turn_cards','contribution_occurrences',
                           'contribution_occurrence_history')],[2,1,1,1,1])
        self.assertEqual(c.execute('select row_count from ai_chat_sources').fetchone()[0],2)
        self.assertEqual(json.loads(c.execute('select prior_json from contribution_occurrence_history').fetchone()[0])['disposition'],'unanswered')

    def test_audio_and_compressed_thread(self):
        self.assertEqual(visible([{'content_type':'audio_transcription','text':'spoken'}]),'spoken')
        p=Pair(Message('a','1','ask',''),[Message('b','1','reply','')])
        ancestors={'b':'a','c':'b'}
        index={('a',digest('ask')):{digest('reply')}}
        self.assertTrue(inherited_pair('c',ancestors,index,p))
        p.replies=[Message('b','2','another reply','')]
        self.assertFalse(inherited_pair('c',ancestors,index,p))

    def test_page_missing(self):
        header=dict(request={},response=dict(thread={'updatedAt':55},page=dict(hasMore=True,nextCursor='other')))
        with self.assertRaises(ValueError):
            list(chain([(Path(__file__),'f'*64,header)]))

    def test_visible_only(self):
        self.assertEqual(visible([{'type':'input_text','text':'input'},
                                  {'type':'image_asset_pointer','text':'not included'},
                                  {'type':'analysis','text':'not included'},'visible']),'input\nvisible')

if __name__=='__main__':
    unittest.main()
