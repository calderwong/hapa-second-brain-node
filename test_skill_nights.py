"""A small invented database, taken in and taken back."""
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

import contribution_refresh as intake
import second_brain as brain
import skill_nights as nights
from test_claude_inputs import line, queued

TOUCHED = ('actor_memory_states', 'ai_chat_messages', 'ai_chat_threads', 'ai_chat_turns', 'ai_turn_fts', 'contribution_occurrences',
           'hapa_turn_cards', 'information_attributions', 'information_derivations', 'actor_aliases')


class Nights(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.folder = root/'claude/projects/here'
        self.folder.mkdir(parents=True)
        (root/'codex/sessions').mkdir(parents=True)
        with closing(sqlite3.connect(root/'codex/state_5.sqlite')) as c:
            c.execute('create table threads(id,thread_source,rollout_path,created_at,source)')
            c.commit()
        target = root/'nights'
        target.mkdir(mode=0o700)
        db = root/'brain.db'
        with closing(brain.connect(db)) as c:
            c.row_factory = sqlite3.Row
            c.execute('pragma journal_mode=wal')
            brain.ensure_schema(c)
            brain.ensure_core_actors(c)
            intake.Owner(c, True)
            c.commit()
        (root/'projects.json').write_text(json.dumps([dict(key='lamp', label='Lamp', phrases=['the lamp'])]))
        settings = target/'settings.json'
        settings.write_text(json.dumps(dict(database=str(db), target=str(target), claude_home=str(root/'claude'), codex_home=str(root/'codex'),
                                            decoder='/usr/bin/zstd', harness=str(root), projects=str(root/'projects.json'),
                                            take_after='2026-01-01T00:00:00Z', sort_after='2026-01-01T00:00:00Z')))
        settings.chmod(0o600)
        self.cfg = nights.configuration(settings)

    def record(self, name, rows, age=7200):
        f = self.folder/(name+'.jsonl')
        f.write_bytes(b''.join(json.dumps(r, separators=(',', ':')).encode()+b'\n' for r in rows))
        os.utime(f, (time.time()-age,)*2)

    def rows(self):
        with closing(sqlite3.connect(self.cfg['database'])) as c:
            return {t: sorted(map(repr, c.execute(f'select * from {t}'))) for t in TOUCHED}

    def test_in_once_and_out_again(self):
        before = self.rows()
        self.record('one', [line('user', 'a', 'Build the lamp'), line('assistant', 'b', 'Lamp built'), queued('q', 'Make it red'),
                            line('assistant', 'c', 'Now it is red')])
        self.assertIsNone(nights.take(self.cfg)['run'])
        self.assertEqual(self.rows(), before)
        done = nights.take(self.cfg, True)
        self.assertEqual(done['by']['claude']['added'], 2)
        with closing(sqlite3.connect(self.cfg['database'])) as c:
            self.assertEqual(c.execute("select count(*) from ai_turn_fts where ai_turn_fts match 'user_text:lamp'").fetchone()[0], 1)
        inside = self.rows()
        self.assertIsNone(nights.take(self.cfg, True)['run'])
        self.assertEqual(self.rows(), inside)
        self.assertEqual(nights.back(self.cfg, done['run'])['turns'], 2)
        self.assertEqual(self.rows(), inside)
        nights.back(self.cfg, done['run'], True)
        self.assertEqual(self.rows(), before)
        self.assertEqual(nights.take(self.cfg, True)['by']['claude']['added'], 2)

    def test_a_reply_that_comes_later_completes_the_same_input(self):
        said = [line('user', 'a', 'Build the lamp')]
        before = self.rows()
        self.record('one', said, age=5)
        first = nights.take(self.cfg, True)
        self.assertEqual(first['by']['claude'], {'unanswered': 1})
        words = self.rows()
        self.assertEqual([(v.request, v.paired) for v in nights.edition(self.cfg).items.values()], [('Build the lamp', False)])
        # Still at it, with a first answer: nothing is written twice, and no half reply goes in.
        self.record('one', said+[line('assistant', 'b', 'Lamp built')], age=5)
        self.assertIsNone(nights.take(self.cfg, True)['run'])
        self.assertEqual(self.rows(), words)
        self.record('one', said+[line('assistant', 'b', 'Lamp built')])
        second = nights.take(self.cfg, True, now=lambda: time.time()+60)
        self.assertEqual(second['by']['claude']['lateReplies'], 1)
        ed = nights.edition(self.cfg)
        self.assertEqual([(v.request, v.complete) for v in ed.items.values()], [('Build the lamp', True)])
        nights.back(self.cfg, second['run'], True)
        # Of the conversation only the moment it was last seen stays, as after every run that is taken back.
        now, seen = self.rows(), words.pop('ai_chat_threads')
        self.assertEqual(len(now.pop('ai_chat_threads')), len(seen))
        self.assertEqual(now, words)
        with closing(sqlite3.connect(self.cfg['database'])) as c:
            self.assertEqual(c.execute('select message_count,turn_count from ai_chat_threads').fetchall(), [(1, 0)])
        nights.back(self.cfg, first['run'], True)
        self.assertEqual(self.rows(), before)

    def test_words_an_earlier_run_only_noted_go_in(self):
        self.record('one', [line('user', 'a', 'Build a boat')], age=5)
        def noted(o, *a):
            a[-1].disposition = 'active'
            o.accept(*a)
        with patch.object(nights, 'ahead', noted):
            nights.take(self.cfg, True)
        inside = self.rows()
        self.assertEqual(len(nights.edition(self.cfg).items), 0)
        done = nights.take(self.cfg, True)
        self.assertEqual(done['by']['claude']['lateWords'], 1)
        self.assertEqual([v.request for v in nights.edition(self.cfg).items.values()], ['Build a boat'])
        nights.back(self.cfg, done['run'], True)
        self.assertEqual(self.rows(), inside)

    def test_the_words_of_a_busy_conversation_do_not_wait(self):
        self.record('one', [line('user', 'a', 'Build the lamp'), line('assistant', 'b', 'Lamp built'), queued('q', 'Build a boat'),
                            queued('r', 'And a blimp')], age=5)
        nights.take(self.cfg, True)
        with closing(sqlite3.connect(self.cfg['database'])) as c:
            said = [r[0] for r in c.execute("select content_text from ai_chat_messages where role='user' order by message_index")]
        self.assertEqual(said, ['Build the lamp', 'Build a boat', 'And a blimp'])

    def test_what_is_typed_in_a_conversation_the_app_opened_counts(self):
        home = self.cfg['codex_home']
        f = home/'sessions/rollout-t.jsonl'  # It ends with the id of the conversation.
        text = lambda role, body: dict(type='response_item', timestamp='2026-01-02T00:00:00Z', payload=dict(
            type='message', role=role, id=body[:3], content=[dict(type='input_text' if role != 'assistant' else 'output_text', text=body)]))
        rows = [text('developer', 'Opened by a program'), text('user', 'Now a ring of iron'), text('assistant', 'A ring'),
                dict(type='event_msg', timestamp='2026-01-02T00:00:01Z', payload=dict(type='task_complete'))]
        f.write_text(''.join(json.dumps(r)+'\n' for r in rows))
        os.utime(f, (time.time()-7200,)*2)
        with closing(sqlite3.connect(home/'state_5.sqlite')) as c:
            c.execute('insert into threads values(?,?,?,?,?)', ('t', 'cloud_threads.create', str(f), 1, 'vscode'))
            c.commit()
        before = self.rows()
        done = nights.take(self.cfg, True)
        self.assertEqual([v.request for v in nights.edition(self.cfg).items.values()], ['Now a ring of iron'])
        nights.back(self.cfg, done['run'], True)
        self.assertEqual(self.rows(), before)
        # An earlier edition had set it aside: the same line is completed and not written a second time.
        with patch.object(nights.cs, 'prompt_class', side_effect=lambda b, was=nights.cs.prompt_class: 'context' if b.startswith('Opened') else 'cloud_origin'):
            nights.take(self.cfg, True)
        self.assertEqual(len(nights.edition(self.cfg).items), 0)
        self.assertTrue(nights.take(self.cfg, True)['run'])
        self.assertEqual([v.request for v in nights.edition(self.cfg).items.values()], ['Now a ring of iron'])

    def test_whoever_only_reads_still_gets_in(self):
        self.record('one', [line('user', 'a', 'Build the lamp'), line('assistant', 'b', 'Lamp built')])
        run = nights.take(self.cfg, True)['run']
        for _ in range(2):
            with closing(sqlite3.connect(self.cfg['database'].as_uri()+'?mode=ro', uri=True)) as c:
                self.assertTrue(c.execute('select count(*) from ai_chat_turns').fetchone())
            nights.back(self.cfg, run, True) if run else None
            run = None
        for end in ('-wal', '-shm'):
            Path(str(self.cfg['database'])+end).unlink()
        self.assertEqual(len(nights.edition(self.cfg).items), 0)

    def test_the_counts_name_no_message(self):
        import skill_purpose as purpose
        import skill_study as study
        self.record('one', [line('user', 'a', 'Please build the lamp from cobalt'), line('assistant', 'b', 'Lamp built'), queued('q', 'Thanks')])
        nights.take(self.cfg, True)

        def read(ed, target):
            rows = {r: dict(ref=r, digest=v.digest, body=v.body_hash, window='0'*64, tags=['G1q.design'] if 'cobalt' in v.request else ['C2c.none'],
                            context='0'*64, lane='amended', to=len(v.request), **{'from': 0}) for r, v in study.human_sources(ed).items()}
            return {r: [x] for r, x in rows.items()}, rows
        with patch.object(study, 'aligned', read), patch.object(nights, 'waiting', lambda *a: dict(windows=0)), patch.object(
                purpose, 'aligned', lambda ed, t, spans=False: {} if spans else {r: [dict(window='0'*64, labels=[])] for r in study.human_sources(ed)}):
            said = nights.count(self.cfg)
        self.assertEqual((said['inputs'], said['conversations']), (2, 1))
        raw = (self.cfg['target']/'counts.json').read_text()
        self.assertEqual(json.loads(raw)['activity']['channels']['claude']['inputs'], 2)
        for word in ('cobalt', 'Lamp built', 'Thanks', 'ai_turn:', 'ai_msg:'):
            self.assertNotIn(word, raw)

    def test_a_hold_holds(self):
        (self.cfg['target']/'STOP').touch()
        with self.assertRaises(SystemExit):
            nights.held(self.cfg)

    def test_settings_must_be_private(self):
        f = self.cfg['target']/'settings.json'
        f.chmod(0o644)
        with self.assertRaises(ValueError):
            nights.configuration(f)


if __name__ == '__main__':
    unittest.main()
