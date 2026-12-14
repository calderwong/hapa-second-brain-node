"""Small, local transaction and output-boundary smoke tests."""
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import contribution_derive as r

class Checks(unittest.TestCase):
    def test_rollback_and_scripts(self):
        c=sqlite3.connect(':memory:',factory=r.AtomicOwner)
        self.addCleanup(c.close)
        c.row_factory=sqlite3.Row
        c.execute('pragma foreign_keys=on')
        c.execute('create table example(k)')
        with self.assertRaisesRegex(RuntimeError,'interrupted'):
            with c.unit():
                c.executescript("INSERT INTO example VALUES('a;b'); INSERT INTO example VALUES(5);")
                c.commit()
                self.assertEqual(r.count(c,'example'),2)
                raise RuntimeError('interrupted')
        self.assertEqual(r.count(c,'example'),0)
        with c.unit():
            r.brain.ensure_schema(c)
            c.execute('insert into example values(1)')
        self.assertEqual(r.count(c,'example'),1)
        self.assertEqual(r.count(c,'hapa_turn_cards'),0)

    def test_only_declared_alias(self):
        old=dict(item_id='scan',node_id='node',source_path='Nodes/In-Flight/Desktop/item.md')
        record=dict(derivedNodeId='node',itemId='wiki',source=dict(relativePath='Nodes/Existing/node.md'),
                    nativeProjection={'hapa_nodes':old.copy()})
        new=dict(item_id='wiki',node_id='node',source_path='Nodes/Existing/node.md')
        r.verify_projection(record,old,new)
        for mismatch in (dict(item_id='other'),dict(node_id='other'),dict(source_path='Nodes/Existing/other.md')):
            with self.assertRaises(ValueError):
                r.verify_projection(record,old,dict(new,**mismatch))
        with self.assertRaises(ValueError):
            r.verify_projection(record,dict(old,item_id='unproven'),new)

    def test_exact_registered_alias(self):
        import json
        c=sqlite3.connect(':memory:')
        self.addCleanup(c.close)
        c.execute("create table node_registration_revisions(declared_node_id,revision,record_json)")
        with TemporaryDirectory() as temp:
            base=Path(temp).resolve()
            d=base/'Desktop'
            work=base/'Work'
            code=work/'day'/'src'
            d.mkdir()
            code.mkdir(parents=True)
            alias=d/'studio'
            alias.symlink_to(code)
            f=code/'hapa-node.json'
            f.write_text('{"id":"studio"}')
            record={'nodeId':'studio','source':dict(manifestPath=str(f),manifest=json.loads(f.read_bytes()),
                                                    manifestSha256=r.file_sha(f))}
            with self.assertRaises(ValueError):
                r.code_directory(c,alias,d,work)
            c.execute("insert into node_registration_revisions values(?,?,?)",('studio',1,json.dumps(record)))
            self.assertEqual(r.code_directory(c,alias,d,work),code)
            f.write_text('{"id":"different"}')
            with self.assertRaises(ValueError):
                r.code_directory(c,alias,d,work)

    def test_delivery_excluded(self):
        original=r.brain.WIKI_DIR
        with TemporaryDirectory() as tmp, r.local_outputs(Path(tmp)):
            self.assertEqual(r.brain.WIKI_DIR,Path(tmp))
            progress=r.brain.lineage_redis_key('progress','synthetic')
            self.assertFalse(r.brain.redis_set_json(progress,{'run_id':'synthetic'})['stored'])
            with self.assertRaises(RuntimeError):
                r.brain.redis_set_json('other',{'run_id':'synthetic'})
            with self.assertRaises(RuntimeError):
                r.brain.redis_cli_json(['unsupported'])
            if hasattr(r.brain,'export_hapa_avatar_agent_contract'):
                self.assertEqual(r.brain.export_hapa_avatar_agent_contract(None),{'paths':[]})
        self.assertEqual(r.brain.WIKI_DIR,original)

if __name__=='__main__':
    unittest.main()
