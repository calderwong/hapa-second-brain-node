"""Offline integration with the contribution owner modules on PYTHONPATH."""
import argparse
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest


class CodexUnit(unittest.TestCase):
    def test_approved_scope_and_readback(self):
        try:
            import contribution_refresh as owner
        except ModuleNotFoundError as error:
            if error.name == 'contribution_refresh':
                self.skipTest('requires contribution owner on PYTHONPATH')
            raise
        import codex_unit as unit
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / 'sessions'
            home.mkdir()
            file = home / 'rollout-invented.jsonl'
            records = [
                dict(type='message', role='user', content=[dict(type='input_text', text='Find blue.')]),
                dict(type='message', role='assistant', phase='commentary',
                     content=[dict(type='output_text', text='Looking.')]),
                dict(type='message', role='assistant', phase='final_answer',
                     content=[dict(type='output_text', text='Blue is here.')])]
            file.write_text(''.join(json.dumps(dict(type='response_item', payload=p,
                                                   timestamp='2026-01-01T00:00:00Z')) + '\n'
                                    for p in records))
            with contextlib.closing(sqlite3.connect(root / 'state_5.sqlite')) as state:
                state.execute('CREATE TABLE threads(id,thread_source,rollout_path,created_at)')
                state.execute("INSERT INTO threads VALUES('invented','user',?,1)", (str(file),))
                state.commit()
            args = argparse.Namespace(db=root / 'owner.sqlite', codex_home=root, pins=root / 'pins',
                                      receipts=root / 'unit', decoder=None)
            args.receipts.mkdir(mode=0o700)
            args.pins.write_text(owner.digest('invented') + ':' + owner.digest(file.read_text()))
            with contextlib.closing(owner.brain.connect(args.db)) as db:
                owner.brain.ensure_schema(db)
                writer = owner.Owner(db, True)
                self.assertEqual(unit.prepare(args)['status']['pending'], 1)
                owner.codex(writer, args, time.monotonic() + 600)
                self.assertEqual(unit.prepare(args)['status']['paired_and_card_verified'], 1)
                owner.codex(owner.Owner(db, True), args, time.monotonic() + 600)
                self.assertEqual(db.execute('SELECT count(*) FROM ai_chat_messages').fetchone()[0], 3)
                db.execute("UPDATE ai_chat_messages SET content_text='substitute' WHERE message_index=1")
                db.commit()
                self.assertRaises(ValueError, unit.prepare, args)
                file.write_text(file.read_text() + '{}\n')
                self.assertRaises(ValueError, unit.prepare, args)
