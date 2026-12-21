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

    def test_private_detail(self):
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript("""
          create table turn_skill_examples(turn_skill_id,turn_id,card_id);
          create table turn_skill_clusters(turn_skill_id,label,skill_family,ask_action,
                            turn_count,card_count,example_count,repeated_ask_count);
          create table ai_chat_turns(turn_id,turn_started_at,platform);
          insert into ai_chat_turns values('t',null,'lab'),('u','2023-12-31T20:30:00-05:00','lab');
          insert into turn_skill_examples values ('a','t','first'),('a','u','second'),('b','u','second');
          insert into turn_skill_clusters values ('a','Review','x_y','check',2,2,2,2),
                                             ('b','Build','x_y','make',1,1,1,1);
        """)
        a={'t':dict(platform='lab',thread='one',when=None,sent=3,returned=4)}
        self.assertEqual(m.chronology(a),[dict(month='undated',platform='lab',sentWords=3,replyWords=4,exchanges=1)])
        detail=m.skill_detail(c,a)
        self.assertEqual((detail['a']['lastUpdated'],detail['a']['lastPersonal']),('2024-01-01',None))
        self.assertEqual((detail['a']['personal'],detail['b']['personal']),(1,0))
        c.execute("update turn_skill_clusters set card_count=0 where turn_skill_id='b'")
        with self.assertRaises(ValueError):
            m.skill_detail(c,a)

    def test_topic_subset(self):
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.executescript("""
          create table topics(topic_id,label);
          create table item_topics(topic_id,item_id);
          create table exposures(item_id,action);
          create table content_texts(item_id,text,text_type,source_system);
          create table skill_evidence(item_id,skill_id,source_system);
          create table skill_inventory(skill_id,label);
          insert into topics values('t','Games');
          insert into item_topics values('t','a'),('t','b'),('t','a');
          insert into exposures values ('a','watched'),('a','watched'),('b','saved');
          insert into content_texts values('a','one two three','transcript','youtube_transcriptapi');
          insert into skill_inventory values('s','Design');
          insert into skill_evidence values ('a','s','youtube'),('b','s','youtube');
        """)
        x=m.topic_detail(c,['games'])[0]
        self.assertEqual((x['words'],x['items'],x['transcriptItems']),(3,1,1))
        self.assertEqual(x['skills'][0]['sharedItems'],1)
        with self.assertRaises(ValueError):
            m.topic_detail(c,['unseen'])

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
        c.executescript("""
        insert into ai_chat_turns values
        ('symbol','room','chatgpt',null,'q','ok','ready','✓','["ok"]'),
        ('unconfirmed','room','chatgpt',null,'ask','hidden','ready','','[]');
        insert into contribution_occurrences values
        ('msg','chatgpt',null,1,0,1,'symbol','room',0,'openai_export','input'),
        ('no','chatgpt',null,1,0,1,'unconfirmed','room',0,'other','input');
        create view chatgpt_current_inputs as
        select 'msg' occurrence,'symbol' turn_id,1 paired,1 eligible;
        """)
        stats,ids=m.sized(c)
        self.assertEqual(set(ids),{'symbol','one'})
        self.assertEqual(stats['totals']['replyWords'],3)
        self.assertEqual(stats['totals']['withoutReply'],2)
        self.assertEqual(stats['totals']['replyMessages'],2)

if __name__=='__main__':
    unittest.main()
