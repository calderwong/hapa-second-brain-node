import contextlib
import copy
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import turn_integrity as gate


def turn(i):
    return dict(id=f't{i}', items=[dict(id=f'u{i}', type='userMessage', content=['same']),
                                   dict(id=f'a{i}', type='agentMessage', text='invented')])


def page(numbers, cursor=None, following=None, revision=10):
    return dict(schema='hapa.chatgpt-connector-page.v1', request=dict(threadId='demo', cursor=cursor),
                response=dict(thread=dict(id='demo', updatedAt=revision),
                              page=dict(order='newest_first', hasMore=bool(following), nextCursor=following),
                              turns=[turn(i) for i in numbers]))


class Chain(unittest.TestCase):
    def setUp(self):
        self.expected = dict(thread='demo', updatedAt=10, members=[
            [t['id'], item['id'], item['type'], gate.digest(t)]
            for t in map(turn, range(6)) for item in t['items']])
        self.pages = [page(range(3), following='next'), page(range(3, 6), cursor='next')]

    def check(self, pages, **options):
        return gate.capture(pages, self.expected, **options)['status']

    def test_five_turn_false_end(self):
        short = [page(range(5))]
        self.assertEqual(gate.capture(short)['status'], 'unproven')
        self.assertEqual(self.check(short), 'mismatch')
        self.assertEqual(self.check(self.pages), 'inventory_match')

    def test_substitution_revision_fork_order_and_silent_clip(self):
        for key, value in [('id', 'replacement'), ('parent', 'fork'), ('revision', 2), ('text', 'inv')]:
            pages = copy.deepcopy(self.pages)
            pages[0]['response']['turns'][0]['items'][1][key] = value
            self.assertEqual(self.check(pages), 'mismatch')
        self.assertEqual(self.check([page(reversed(range(6)))]), 'mismatch')

    def test_truncation_item_cursor_duplicates_and_gap(self):
        for edit in (dict(nextItemCursor='more'), dict(truncated=True),
                     dict(items=[dict(id='x', type='userMessage', content=[dict(truncated=True)])])):
            pages = copy.deepcopy(self.pages)
            pages[0]['response']['turns'][0].update(edit)
            self.assertRaises(ValueError, self.check, pages)
        self.assertRaises(ValueError, self.check, [page([1, 1])])
        self.assertRaises(ValueError, self.check, self.pages[:1])
        self.assertRaises(ValueError, self.check, [self.pages[0], page([5], cursor='wrong')])

    def test_explicit_overlap(self):
        pages = [self.pages[0], page(range(2, 6), cursor='next')]
        self.assertRaises(ValueError, self.check, pages)
        self.assertEqual(self.check(pages, resumed={'next'}), 'inventory_match')
        pages[1]['response']['turns'][0]['items'][1]['text'] += ' edit'
        self.assertRaises(ValueError, self.check, pages, resumed={'next'})

    def test_late_arrival(self):
        self.assertEqual(self.check([page(range(7), revision=11)]), 'mismatch')
        self.assertRaises(ValueError, self.check, [self.pages[0], page(range(3, 6), 'next', revision=11)])


class Owner(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.point = Path(root.name)
        self.db = self.point / 'owner.sqlite'
        self.audit = self.point / 'audit.json'
        local = gate.brain.stable_id('ai_thread', 'chatgpt', 'contribution:demo')
        with contextlib.closing(gate.brain.connect(self.db)) as con:
            gate.brain.ensure_schema(con)
            con.execute('CREATE TABLE contribution_occurrences(event_key TEXT PRIMARY KEY)')
            con.execute("""INSERT INTO ai_chat_threads(thread_id,platform,external_thread_id,
                         message_count,created_at,updated_at) VALUES (?,'chatgpt','contribution:demo',1,'x','x')""",
                        (local,))
            con.execute("""INSERT INTO ai_chat_messages(message_id,platform,thread_id,external_message_id,
                         role,created_at) VALUES ('seed','chatgpt',?,'seed','assistant','x')""", (local,))
            con.commit()
        self.data = dict(chatgpt_threads=[dict(thread='demo', anchors=[
            dict(external=i) for i in ('seed', 'aa', 'bb', 'cc')])], additional_chatgpt_sources=[
                dict(thread_id='demo', local_thread_id=local, message_id=i, text='echo', role='user',
                     created_at='2026-01-01', updated_at='2026-01-02', start_offset=0, end_offset=4,
                     content_omitted=i == 'cc', attachment_descriptors_only=[]) for i in ('aa', 'bb', 'cc')])
        self.audit.write_text(json.dumps(self.data))
        self.pin = gate.sha(self.audit.read_bytes())
        self.preimage = self.point / 'before.sqlite'
        shutil.copyfile(self.db, self.preimage)
        (self.point / 'point.json').write_text(json.dumps(dict(
            before=gate.stamp(self.db), db=[self.db.stat().st_size, gate.sha(self.db.read_bytes())])))

    def preview(self):
        return gate.run(self.db, self.audit, self.pin)

    def apply(self, cohort):
        return gate.run(self.db, self.audit, self.pin, apply_cohort=cohort, point=self.point)

    def test_owner_atomic_restart(self):
        before = self.preview()
        self.assertEqual(before['pending'], 2)
        real = gate.brain.upsert_ai_chat_message
        def interrupted(con, msg):
            real(con, msg)
            raise InterruptedError()
        for _ in range(2):
            with patch.object(gate.brain, 'upsert_ai_chat_message', interrupted):
                self.assertRaises(InterruptedError, self.apply, before['cohort'])
            self.assertEqual(self.preview()['pending'], 2)
        for _ in range(2):
            result = self.apply(before['cohort'])
            self.assertEqual((result['present'], result['pending'], result['missing']), (3, 0, 1))
        with contextlib.closing(gate.connect(self.db)) as con:
            self.assertEqual(con.execute('select count(*) from ai_chat_turns').fetchone()[0], 0)
            self.assertEqual(con.execute('select count(*) from hapa_turn_cards').fetchone()[0], 0)
        restored = self.point / 'restored.sqlite'
        shutil.copyfile(self.preimage, restored)
        # Reopen the restored WAL database as its owner before a read-only client.
        with contextlib.closing(gate.brain.connect(restored)) as owner:
            self.assertEqual(owner.execute('pragma quick_check').fetchone()[0], 'ok')
            self.assertEqual(gate.run(restored, self.audit, self.pin)['pending'], 2)

    def test_changed_source_cohort_or_preimage(self):
        cohort = self.preview()['cohort']
        self.assertRaises(ValueError, self.apply, 'wrong')
        self.preimage.write_bytes(b'bad')
        self.assertRaises(ValueError, self.apply, cohort)
        self.audit.write_text('{}')
        self.assertRaises(ValueError, self.preview)

    def test_wrong_body_after_landing(self):
        self.apply(self.preview()['cohort'])
        with contextlib.closing(gate.connect(self.db, True)) as con:
            con.execute("update ai_chat_messages set content_text='edit' where external_message_id='aa'")
        self.assertRaises(ValueError, self.preview)

    def test_nonunique_native_id(self):
        self.data['additional_chatgpt_sources'].append(self.data['additional_chatgpt_sources'][0])
        self.assertRaises(ValueError, gate.eligible, self.data, gate.anchors(self.data))


class Downstream(unittest.TestCase):
    def test_offline_attempts_are_serializable(self):
        with patch.object(gate.brain, 'overwind_cli_json', side_effect=lambda *a, **kw: {'ok': False}):
            for fn in (gate.brain.overwind_content_candidates_payload,
                       gate.brain.overwind_lineage_candidates_payload,
                       gate.brain.overwind_content_candidates_batch_payload,
                       gate.brain.overwind_lineage_candidates_batch_payload):
                result = fn([] if 'batch' in fn.__name__ else 'fixture', transport='cli')
                self.assertFalse(json.loads(json.dumps(result))['attempts'][0]['ok'])


if __name__ == '__main__':
    unittest.main()
