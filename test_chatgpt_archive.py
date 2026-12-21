from pathlib import Path
import tempfile
import unittest
import zipfile
import json
import sqlite3
from unittest.mock import patch

import chatgpt_archive as arc


class Integrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve()
        self.path = self.home / 'input.zip'
        self.account = self.home / 'prior.json'
        self.account.write_text('{"id":"owner"}')
        self.cap = patch.object(arc.shutil,'disk_usage',return_value=type('Space',(),dict(free=200*arc.GIB))())
        self.cap.start()
        self.addCleanup(self.cap.stop)
        self.create()

    def create(self, wrong=False, extra=None):
        items = {'user.json':self.account.read_bytes(), 'conversations-000.json':b'[]', 'a.bin':b'proof'}
        manifest = dict(manifest_file='export_manifest.json', version=1,
                        logical_files={'conversations.json':dict(files=['conversations-000.json'])},
                        export_files=[dict(path=k,size_bytes=len(v)+int(wrong)) for k,v in items.items()])
        if extra:
            items[extra]=b'{}'
        with zipfile.ZipFile(self.path,'w') as z:
            for k,v in items.items():
                z.writestr(k,v)
            z.writestr('export_manifest.json',json.dumps(manifest))

    def test_twice_interrupted_and_replayed(self):
        first=arc.census(self.path,self.home,self.account,through=1)
        self.assertFalse(first['verified_container_members'])
        with self.assertRaises(ValueError),arc.original(self.home):
            pass
        again=arc.census(self.path,self.home,self.account,through=2)
        self.assertEqual(again['reused'],1)
        done=arc.census(self.path,self.home,self.account)
        self.assertEqual(done['reused'],2)
        self.assertTrue(done['verified_container_members'])
        self.assertEqual(first['edition'],done['edition'])
        with arc.original(self.home) as (c,z,s,_):
            self.assertEqual(arc.member(c,z,s['shards'][0])[0],[])
        with patch.object(arc,'hashlib_stream',side_effect=AssertionError):
            self.assertEqual(arc.census(self.path,self.home,self.account)['reused'],4)
        self.path.touch()
        with self.assertRaisesRegex(ValueError,'source_changed'):
            arc.census(self.path,self.home,self.account)

    def test_wrong_account_bad_manifest_unsafe_path(self):
        self.account.write_text('{"id":"other"}')
        with self.assertRaisesRegex(ValueError,'account_mismatch'):
            arc.census(self.path,self.home,self.account)
        self.create(wrong=True)
        with self.assertRaisesRegex(ValueError,'manifest_mismatch'):
            arc.census(self.path,self.home,self.account)
        self.create(extra='../untrusted')
        with self.assertRaisesRegex(ValueError,'unsafe'):
            arc.census(self.path,self.home,self.account)

    def test_freeze_and_time_limits(self):
        with self.assertRaisesRegex(ValueError,'insufficient_lease'):
            arc.census(self.path,self.home,self.account,1)
        (self.home/'STOP').touch()
        with self.assertRaisesRegex(ValueError,'owner_stop'):
            arc.census(self.path,self.home,self.account)

    def test_measures(self):
        self.assertIsNone(arc.measured(None))
        self.assertEqual(arc.measured([''])['state'],'blank')
        self.assertNotEqual(arc.measured(['a','b']),arc.measured(['ab']))
        self.assertEqual(arc.measured([' A\u00a0B\u3000C\r\nD'])['words'],4)
        self.assertNotEqual(arc.measured(['é']),arc.measured(['e\u0301']))
