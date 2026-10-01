import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
import attribution_annotations as a

TABLE='''CREATE TABLE information_attributions (attribution_id TEXT PRIMARY KEY,
target_type TEXT,target_id TEXT,actor_id TEXT,role TEXT,relation TEXT,source_system TEXT,
confidence REAL,evidence_text TEXT,metadata_json TEXT,created_at TEXT)'''


def fixture(con):
    con.execute(TABLE)
    data=[('a','article','topic','agent','information_created','generated_wiki_synthesis','seed_wiki_article',.86,'summary','{}','original-time'),
          ('b','article','topic','human','information_curated','second_brain_wiki_curated','seed_wiki_article',.72,'summary','{}','original-time'),
          ('c','article','topic','reviewer','information_curated','human_review','manual_attribution',1,'review evidence',json.dumps({'human_review_receipt':'receipt-1'}),'review-time')]
    con.executemany('INSERT INTO information_attributions VALUES (?,?,?,?,?,?,?,?,?,?,?)',data)
    con.commit()
    a.initialize_fixture(con)


class AnnotationsTest(unittest.TestCase):
    def setUp(self):
        self.con=sqlite3.connect(':memory:');fixture(self.con)
        self.kw={'actor':'audit-agent','run_id':'fixture-run','reason':'seed metadata is heuristic','source_reference':'owner seed function'}
    def tearDown(self):self.con.close()
    def test_preserves_originals_and_review_with_effective_export(self):
        before=a.rows(self.con,'SELECT * FROM information_attributions ORDER BY attribution_id')
        p=a.plan(self.con);self.assertEqual(p['count'],2)
        self.assertEqual(a.apply_fixture(self.con,p,**self.kw)['inserted'],2)
        self.assertEqual(before,a.rows(self.con,'SELECT * FROM information_attributions ORDER BY attribution_id'))
        view=a.effective_view(self.con,'topic');self.assertEqual(view,json.loads(a.export_view(view)))
        manual=next(v for v in view['attributions'] if v['original']['attribution_id']=='c')
        self.assertEqual(manual['annotations'],[]);self.assertIn('receipt-1',manual['original']['metadata_json'])
        self.assertNotIn('never reviewed', ' '.join(v['display'] for v in view['attributions']))
        self.assertEqual(sum('Heuristic seed:' in v['display'] for v in view['attributions']),2)
    def test_idempotence_preserves_first_provenance(self):
        p=a.plan(self.con);a.apply_fixture(self.con,p,**self.kw)
        before=a.rows(self.con,'SELECT * FROM attribution_annotations ORDER BY correction_id')
        self.assertEqual(a.apply_fixture(self.con,p,**{**self.kw,'run_id':'retry-run'})['inserted'],0)
        self.assertEqual(before,a.rows(self.con,'SELECT * FROM attribution_annotations ORDER BY correction_id'))
    def test_stale_digest_and_scope(self):
        p=a.plan(self.con);self.con.execute("UPDATE information_attributions SET evidence_text='changed' WHERE attribution_id='a'");self.con.commit()
        with self.assertRaisesRegex(ValueError,'stale'):a.apply_fixture(self.con,p,**self.kw)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM attribution_annotations').fetchone()[0],0)
    def test_tampered_plan(self):
        p=a.plan(self.con);p['records'][0]['review_status']='human_approved'
        with self.assertRaisesRegex(ValueError,'modified'):a.apply_fixture(self.con,p,**self.kw)
    def test_conflict_and_atomic_rollback(self):
        p=a.plan(self.con)
        r=p['records'][1]
        self.con.execute('INSERT INTO attribution_annotations VALUES (?,?,?,?,?,?,?,?,?,?)',(r['correction_id'],r['attribution_id'],'wrong',r['basis'],r['review_status'],'other','other','other','other','time'));self.con.commit()
        with self.assertRaisesRegex(ValueError,'conflicting'):a.apply_fixture(self.con,p,**self.kw)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM attribution_annotations').fetchone()[0],1)
    def test_append_only(self):
        a.apply_fixture(self.con,a.plan(self.con),**self.kw)
        for sql in ['UPDATE attribution_annotations SET actor="changed"','DELETE FROM attribution_annotations']:
            with self.assertRaises(sqlite3.IntegrityError):self.con.execute(sql)
            self.con.rollback()
    def test_concurrency_lock_and_changed_snapshot(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as folder:
            path=Path(folder)/'concurrency.fixture.sqlite'
            first=sqlite3.connect(path,timeout=.05);fixture(first)
            second=sqlite3.connect(path,timeout=.05)
            p=a.plan(second);first.execute('BEGIN IMMEDIATE')
            with self.assertRaises(sqlite3.OperationalError):a.apply_fixture(second,p,**self.kw)
            first.execute("UPDATE information_attributions SET evidence_text='concurrent' WHERE attribution_id='a'");first.commit()
            with self.assertRaisesRegex(ValueError,'stale'):a.apply_fixture(second,p,**self.kw)
            self.assertEqual(second.execute('SELECT COUNT(*) FROM attribution_annotations').fetchone()[0],0)
            first.close();second.close()
    def test_live_path_writes_refused_and_readonly_plan_no_schema(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as folder:
            path=Path(folder)/'owner.sqlite';con=sqlite3.connect(path);con.execute(TABLE);con.commit()
            with self.assertRaisesRegex(ValueError,'restricted'):a.initialize_fixture(con)
            self.assertEqual(a.readonly_plan(path)['count'],0)
            self.assertFalse(con.execute("SELECT 1 FROM sqlite_master WHERE name='attribution_annotations'").fetchone());con.close()
    def test_changed_original_annotation_is_flagged(self):
        a.apply_fixture(self.con,a.plan(self.con),**self.kw)
        self.con.execute("UPDATE information_attributions SET confidence=.4 WHERE attribution_id='a'");self.con.commit()
        v=next(v for v in a.effective_view(self.con,'topic')['attributions'] if v['original']['attribution_id']=='a')
        self.assertTrue(v['stale_annotation']);self.assertNotIn('Heuristic seed:',v['display'])


if __name__=='__main__':unittest.main()
