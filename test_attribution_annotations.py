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

    def test_production_apply_and_additive_revocation(self):
        p=a.plan(self.con);before=a.selected_rows(self.con)
        a.apply_annotations(self.con,p,**self.kw)
        rp=a.revocation_plan(self.con,[r['correction_id'] for r in p['records']])
        kwargs={**self.kw,'reason':'revert interpretation','run_id':'revoke-run'}
        self.assertEqual(a.revoke_annotations(self.con,rp,**kwargs)['inserted'],2)
        self.assertEqual(a.revoke_annotations(self.con,rp,**kwargs)['inserted'],0)
        self.assertEqual(before,a.selected_rows(self.con))
        view=a.effective_view(self.con,'topic')
        self.assertFalse(any(v['active_corrections'] for v in view['attributions']))
        self.assertEqual(sum(len(v['revocations']) for v in view['attributions']),2)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM attribution_annotations').fetchone()[0],2)
        self.assertEqual(view,json.loads(a.export_view(view)))
        # A repeated correction application does not silently reactivate a revoked receipt.
        self.assertEqual(a.apply_annotations(self.con,p,**self.kw)['inserted'],0)
        self.assertFalse(any(v['active_corrections'] for v in a.effective_view(self.con,'topic')['attributions']))
        for sql in ['DELETE FROM attribution_annotation_revocations','UPDATE attribution_annotation_revocations SET reason="changed"']:
            with self.assertRaises(sqlite3.IntegrityError):self.con.execute(sql)
            self.con.rollback()
    def test_revocation_conflict_and_rollback(self):
        p=a.plan(self.con);a.apply_annotations(self.con,p,**self.kw)
        rp=a.revocation_plan(self.con,[r['correction_id'] for r in p['records']])
        r=rp['records'][1]
        self.con.execute('INSERT INTO attribution_annotation_revocations VALUES (?,?,?,?,?,?,?)',(r['correction_id'],r['annotation_digest'],'other','other','conflict','other','time'));self.con.commit()
        with self.assertRaisesRegex(ValueError,'conflicting'):a.revoke_annotations(self.con,rp,**self.kw)
        self.assertEqual(self.con.execute('SELECT COUNT(*) FROM attribution_annotation_revocations').fetchone()[0],1)
    def test_failed_production_creation_rolls_back_schema(self):
        con=sqlite3.connect(':memory:');fixture(con)
        con.executescript('DROP TRIGGER attribution_annotation_revocations_no_update; DROP TRIGGER attribution_annotation_revocations_no_delete; DROP TABLE attribution_annotation_revocations; DROP TRIGGER attribution_annotations_no_update; DROP TRIGGER attribution_annotations_no_delete; DROP TABLE attribution_annotations;')
        con.execute("UPDATE information_attributions SET role='unsupported' WHERE attribution_id='b'");con.commit()
        with self.assertRaisesRegex(ValueError,'unsupported'):a.apply_annotations(con,a.plan(con),**self.kw)
        self.assertFalse(a.table_exists(con,'attribution_annotations'))
        self.assertFalse(a.table_exists(con,'attribution_annotation_revocations'));con.close()
    def test_actual_owner_flat_export_and_actor_decoration(self):
        import importlib.util,io
        root=Path(__file__).resolve().parent
        spec=importlib.util.spec_from_file_location('owner',root/'second_brain.py');owner=importlib.util.module_from_spec(spec);spec.loader.exec_module(owner)
        self.con.row_factory=sqlite3.Row
        a.apply_annotations(self.con,a.plan(self.con),**self.kw)
        section=next(s for s in owner.FLAT_EXPORT_RELATION_SECTIONS if s['id']=='information_attributions')
        output=io.StringIO();owner.write_flat_export_section(output,self.con,section,{'format':'markdown','limit':0})
        self.assertIn('Heuristic seed:',output.getvalue());self.assertIn('receipt-1',output.getvalue())
        self.assertIn('not_evidenced_by_seed',output.getvalue())
        rp=a.revocation_plan(self.con,[r['correction_id'] for r in a.plan(self.con)['records']]);a.revoke_annotations(self.con,rp,**self.kw)
        output=io.StringIO();owner.write_flat_export_section(output,self.con,section,{'format':'markdown','limit':0})
        self.assertNotIn('Heuristic seed:',output.getvalue());self.assertIn('annotation_digest',output.getvalue())
        entries=a.decorate_records(self.con,[{'attribution_id':'a','target_title':'fixture'}])
        self.assertEqual(entries[0]['target_title'],'fixture');self.assertEqual(len(entries[0]['attribution_evidence']['revocations']),1)

    def test_actual_article_http_payload_before_after_revocation(self):
        import importlib.util
        from unittest.mock import patch
        root=Path(__file__).resolve().parent
        spec=importlib.util.spec_from_file_location('owner',root/'second_brain.py');owner=importlib.util.module_from_spec(spec);spec.loader.exec_module(owner)
        self.con.row_factory=sqlite3.Row
        self.con.executescript("CREATE TABLE wiki_articles (article_id TEXT,slug TEXT,title TEXT,body_md TEXT); CREATE TABLE hapa_visual_assets (target_type TEXT,target_id TEXT,asset_role TEXT,image_url TEXT,thumbnail_url TEXT,generation_status TEXT); INSERT INTO wiki_articles VALUES ('id','topic','Fixture','Fixture body');")
        a.apply_annotations(self.con,a.plan(self.con),**self.kw)
        class NonClosing:
            def __init__(self,con):self.con=con
            def __getattr__(self,name):return getattr(self.con,name)
            def close(self):pass
        handler=object.__new__(owner.BrainHandler);handler.path='/api/articles/topic'
        captured=[];handler.json_response=lambda payload,status=200:captured.append((payload,status))
        with patch.object(owner,'connect',return_value=NonClosing(self.con)):handler.do_GET()
        payload,status=captured[-1];self.assertEqual(status,200)
        self.assertEqual(payload['body_md'],'Fixture body');self.assertEqual(len(payload['attribution_evidence']['attributions']),3)
        self.assertEqual(sum(bool(v['active_corrections']) for v in payload['attribution_evidence']['attributions']),2)
        rp=a.revocation_plan(self.con,[r['correction_id'] for r in a.plan(self.con)['records']]);a.revoke_annotations(self.con,rp,**self.kw)
        with patch.object(owner,'connect',return_value=NonClosing(self.con)):handler.do_GET()
        self.assertFalse(any(v['active_corrections'] for v in captured[-1][0]['attribution_evidence']['attributions']))
    def test_read_without_optional_tables_does_not_initialize_schema(self):
        con=sqlite3.connect(':memory:');con.execute(TABLE);con.commit()
        self.assertEqual(a.effective_view(con,'missing')['attributions'],[])
        self.assertFalse(a.table_exists(con,'attribution_annotations'));self.assertFalse(a.table_exists(con,'attribution_annotation_revocations'));con.close()


if __name__=='__main__':unittest.main()
