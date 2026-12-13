"""Synthetic controls for attribution, dates, search precision and aggregates."""
import sqlite3
import unittest
import json
import contribution_metrics as m

class MetricsTests(unittest.TestCase):
    def test_names(self):
        n=m.Names([dict(key='A',phrases=['Keeper','Hapa Keeper']),
                   dict(key='B',phrases=['Keeper app','Hapa Keeper app']),
                   dict(key='C',phrases=['Living Résumé'])])
        self.assertEqual(n.match('Hapa-Keeper App, living resume, keepers.'),{'B','C'})
        self.assertEqual(n.match('Keeper and Keeper'),{'A'})
        with self.assertRaises(ValueError):
            m.Names([dict(key='A',phrases=['Keeper']),dict(key='B',phrases=['keeper'])])
        with self.assertRaises(ValueError):
            m.Names([dict(key='A',phrases=['Hapa'])])

    def test_source_precision(self):
        self.assertEqual(m.ym(None),'undated')
        self.assertEqual(m.ym('2024-02-29T22:08:00-04:00'),'2024-03')
        self.assertEqual(m.duration('2h 16m left'),(136,True))
        self.assertIsNone(m.duration('unknown'))
        x=m.appearance_digest({'t':{'when':None,'platform':'p','thread':'s'},
                               'u':{'when':'2026-01-03T13:15:00Z','platform':'p','thread':'s'}},
                              {'a':{'person':['t'],'context':['u'],'reply':[]}},
                              {'t':{'s'}})['a']
        self.assertEqual(x['counts']['direct'],1)
        self.assertNotIn('person',x['first'])
        self.assertEqual(x['byMonth'],{'undated':1})
        self.assertEqual(x['counts']['linked'],2)

    def test_tools_unanswered_and_archive(self):
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.executescript("""
        create table ai_chat_messages(message_id,thread_id,platform,role,content_text,content_type,created_at_source);
        create table ai_chat_turns(turn_id,thread_id,platform,turn_started_at,user_message_id,
             assistant_message_id,user_text,assistant_text,response_message_ids_json);
        create table contribution_occurrences(event_key,platform,original_time,prompt_words,response_words,
             response_count,turn_id,thread_ref,is_complete,origin,disposition);
        insert into ai_chat_messages values
        ('u','thread','grok','user','my question','text',null),
        ('a','thread','grok','assistant','one two three','text',null),
        ('t','thread','grok','tool','never count a tool result','tool',null),
        ('w','thread','grok','user','next','text',null);
        insert into ai_chat_turns values
        ('one','thread','grok',null,'u','a','my question','answer','["t","a"]'),
        ('two','thread','grok',null,'w','t','next','tool payload','["t"]'),
        ('other','session','codex',null,'n','o','agent','reply','[]');
        insert into contribution_occurrences values
        ('delivery','codex',null,100,100,1,'other','session',1,'codex','relay');
        """)
        stats,ids=m.sized(c)
        self.assertEqual(list(ids),['one'])
        self.assertEqual(stats['totals']['replyWords'],3)
        self.assertEqual(stats['totals']['withoutReply'],1)
        self.assertIsNone(stats['first'])
        self.assertEqual(stats['totals']['undated'],1)

if __name__=='__main__':
    unittest.main()
