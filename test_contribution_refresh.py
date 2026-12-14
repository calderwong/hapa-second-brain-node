"""Synthetic tests plus opt-in, metadata-only single-source calibration."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
import tempfile
import time
import unittest
from contribution_sources import codex_pairs, registered_files, source_events, authored_text, prompt_class

def e(line, text, role='user', **more):
    return (line, '2025-06-01T03:00:00+00:00', 'response_item',
            dict(type='message', role=role, content=[dict(type='input_text' if role=='user' else 'output_text',text=text)], **more))

def old(line,text):
    return line, '', 'event_msg', dict(type='user_message',message=text)

class Reader(unittest.TestCase):
    def test_two_views(self):
        pairs=codex_pairs([e(1,'ok'),old(2,'ok'),e(3,'sure','assistant'),old(4,'ok'),e(5,'ok'),
                           e(6,'again','assistant')], 'user', Counter())
        self.assertEqual([len(pair.replies) for pair in pairs], [1,1])
        self.assertEqual([pair.user.line for pair in pairs],[1,5])

    def test_packets(self):
        pairs=codex_pairs([e(1,'# AGENTS.md instructions'),e(2,'<heartbeat>'),e(3,'<goal_context>'),
                           e(4,'<codex_delegation>'), e(5,'relay result','assistant'),e(6,'my input'),
                           e(7,'<in-app-browser-context>'),e(8,'answer','assistant',phase='final_answer')],
                          'user',Counter())
        self.assertEqual([p.disposition for p in pairs],['relay','input'])
        self.assertTrue(pairs[-1].terminal)
        self.assertEqual(len(pairs[-1].replies),1)
        self.assertEqual(authored_text('# Files mentioned by the user:\n\n# My request:\nA question.'),'A question.')
        self.assertEqual(authored_text('<send_user_message_question_reply>[{"question":"Do this?","answer":"Yes"}]</send_user_message_question_reply>'),'Yes')
        self.assertEqual(codex_pairs([e(1,'input')],'automation',Counter())[0].disposition,'relay')

    def test_prefix(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'test.jsonl'
            raw=b''
            for i, stamp, typ, payload in [e(1,"One"),e(2,"Two","assistant"),e(3,"Three")]:
                raw+=json.dumps(dict(type=typ,timestamp=stamp,payload=payload)).encode()+b'\n'
            f.write_bytes(raw)
            for _ in range(2):
                c=Counter()
                p=codex_pairs(source_events(f,None,len(raw)-3,time.monotonic()+3,c),'user',c)
                self.assertEqual((c['incompleteTail'],len(p),p[0].replies[0].body),(1,1,"Two"))
            with self.assertRaises(TimeoutError):
                list(source_events(f,None,len(raw),0,Counter()))

class Ingest(unittest.TestCase):
    def test_count_the_request_once(self):
        import sqlite3
        from unittest.mock import patch
        from contribution_refresh import Owner, Message, Pair, brain, remeasure
        text='# In app browser:\nCurrent page name\n## My request for Codex:\nPlease check this.'
        self.assertEqual(authored_text(text),'Please check this.')
        self.assertEqual(authored_text('## Referenced ChatGPT conversation\nEarlier text\n# My request:\nNext pass'),'Next pass')
        self.assertEqual(authored_text('My own heading\n# My request:\nNext'),'My own heading\n# My request:\nNext')
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        brain.ensure_schema(c)
        owner=Owner(c,True)
        ask=Message('i','2026-12-01T10:00:00+00:00',text,'L1')
        reply=Message('o','2026-12-01T10:02:00+00:00','All done','L2')
        owner.accept('codex','m',Path('fixture.jsonl'),'a'*64,'codex_archive',Pair(ask,[reply],'input',True))
        owner.finish_unit()
        c.execute('update contribution_occurrences set prompt_words=23')
        c.commit()
        with tempfile.TemporaryDirectory() as d, patch('contribution_refresh.registered_files',return_value=[]):
            f=Path(d)
            (f/'scope.json').write_text('{"rows":[]}')
            for _ in range(2):
                remeasure(owner,argparse.Namespace(receipts=f,codex_home=f),time.monotonic()+600)
        self.assertEqual(c.execute('select prompt_words from contribution_occurrences').fetchone()[0],3)
        self.assertEqual(c.execute('select count(*) from contribution_occurrence_history').fetchone()[0],1)
        self.assertEqual(c.execute('select count(*) from hapa_turn_cards').fetchone()[0],1)

    def test_preimage_frozen(self):
        import sqlite3
        import shutil
        from contribution_refresh import certify_preimage, brain
        with tempfile.TemporaryDirectory() as home:
            folder=Path(home).resolve()
            db=folder/'owner.sqlite'
            c=sqlite3.connect(db)
            brain.ensure_schema(c)
            c.commit()
            c.close()
            dst=folder/'test-private'
            dst.mkdir(mode=0o700)
            image=dst/'before.sqlite'
            shutil.copyfile(db,image)
            certify_preimage(db,dst)
            self.assertTrue((dst/'point.json').is_file())
            with self.assertRaises(ValueError):
                certify_preimage(db,dst)

    def test_existing_matching(self):
        from contribution_refresh import Owner, Message
        from collections import defaultdict
        owner=Owner.__new__(Owner)
        owner.bysec=defaultdict(list)
        owner.users=defaultdict(list)
        owner.byline=defaultdict(dict)
        owner.matched=set()
        owner.byline['a'][24]={'mid':'a24','ts':'2026-12-01T10:00:00.014+00:00'}
        m=Message('other','2026-12-01T10:00:00.011Z','wrapped','','',line=23)
        self.assertEqual(owner.previous('codex','a',m)['mid'],'a24')
        self.assertIsNone(owner.previous('codex','b',m))
        owner.matched.add('a24')
        self.assertIsNone(owner.previous('codex','a',m))

    def test_native_cards_and_replay(self):
        import sqlite3
        from contribution_refresh import Owner,Message,Pair,brain
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.execute('pragma foreign_keys=on')
        brain.ensure_schema(c)
        for repeat in range(3):
            owner=Owner(c,True)
            c.execute('BEGIN IMMEDIATE')
            for index in range(4):
                ask=Message('in'+str(index),'2026-10-02T08:15:14+00:00','Make a table.','L'+str(index))
                reply=Message('out'+str(index),'2026-10-02T08:15:17+00:00','A small result.','L4')
                owner.accept('codex','session',Path('fictional.jsonl'),'f'*64,'codex_archive',
                             Pair(ask,[reply] if index!=2 else [],'relay' if index==3 else 'input',True))
            owner.finish_unit()
            for table,n in [('hapa_turn_cards',2),('ai_chat_messages',5),('ai_chat_turns',2),('contribution_occurrences',4)]:
                self.assertEqual(c.execute("select count(*) from "+table).fetchone()[0],n)
            self.assertEqual(c.execute('pragma foreign_key_check').fetchall(),[])
        self.assertEqual(c.execute('select count(*) from ai_chat_turns where previous_turn_id is not null').fetchone()[0],1)

def calibrate(decoder, size):
    f=min((p for i,o,p in registered_files(Path.home()/'.codex')
           if p and o=='user' and p.suffix=='.zst'),key=lambda p:abs(p.stat().st_size-size))
    t=time.monotonic()
    cc=Counter()
    pairs=codex_pairs(source_events(f,decoder,f.stat().st_size,t+150,cc),'user',cc)
    cc.pop('digest',None)
    print(dict(cc),len(pairs),dict(Counter(p.disposition for p in pairs)),
          sum(bool(p.replies) for p in pairs),round(time.monotonic()-t,3),f.stat().st_size)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--calibrate',type=int)
    ap.add_argument('--decoder')
    args=ap.parse_args()
    if args.calibrate:
        calibrate(args.decoder,args.calibrate)
    else:
        unittest.main(argv=['unittest'])
