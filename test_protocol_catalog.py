import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from protocol_catalog import load_documents, sync, CONTRACT


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'p.md').write_text('# Intention\nUseful evidence 🪴',encoding='utf-8')
        self.manifest=self.root/'index.json'
        self.manifest.write_text(json.dumps({'contract':CONTRACT,'owner':'test-owner','documents':[
            {'slug':'test-protocol','title':'Test protocol','path':'p.md'}]}))
        self.con=sqlite3.connect(':memory:')
        self.addCleanup(self.con.close)
        self.con.execute('CREATE TABLE wiki_articles(article_id TEXT PRIMARY KEY,slug TEXT UNIQUE,title TEXT,article_type TEXT,summary TEXT,body_md TEXT,related_json TEXT,created_at TEXT,updated_at TEXT)')
        self.con.execute('CREATE VIRTUAL TABLE article_fts USING fts5(article_id UNINDEXED,title,summary,body_md)')

    def docs(self):
        return load_documents(self.root,self.manifest)

    def test_relocate_preserves_identity_and_history(self):
        origin = self.docs()
        sync(self.con, origin, True)
        moved = self.root / 'durable'
        moved.mkdir()
        (moved / 'p.md').write_bytes((self.root / 'p.md').read_bytes())
        destination = load_documents(moved, self.manifest)
        with self.assertRaisesRegex(ValueError, 'ownership conflict'):
            sync(self.con, destination, True)
        with self.assertRaisesRegex(ValueError, 'current revision'):
            sync(self.con, destination, True, relocate_from='0' * 64)
        self.assertEqual(sync(self.con, origin)['changed'], 0)
        self.assertEqual(sync(self.con, destination, relocate_from=origin[0]['digest'])['changed'], 1)
        self.assertEqual(sync(self.con, origin)['changed'], 0)
        sync(self.con, destination, True, relocate_from=origin[0]['digest'])
        self.assertEqual(sync(self.con, destination)['changed'], 0)
        self.assertEqual(self.con.execute('SELECT count(*) FROM wiki_articles').fetchone()[0], 1)
        self.assertEqual(self.con.execute('SELECT article_id FROM wiki_articles').fetchone()[0],
                         origin[0]['article_id'])
        self.assertEqual(self.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0], 2)

    def test_relocate_refuses_content_change(self):
        origin = self.docs()
        sync(self.con, origin, True)
        moved = self.root / 'durable'
        moved.mkdir()
        (moved / 'p.md').write_text('A different document', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'unchanged article content'):
            sync(self.con, load_documents(moved, self.manifest), True, relocate_from=origin[0]['digest'])
        self.assertEqual(sync(self.con, origin)['changed'], 0)

    def test_dry_run_no_schema_or_data_write(self):
        before=self.con.total_changes
        self.assertEqual(sync(self.con,self.docs())['changed'],1)
        self.assertEqual(self.con.total_changes,before)
        self.assertFalse(self.con.execute("SELECT name FROM sqlite_master WHERE name='protocol_document_revisions'").fetchone())

    def test_apply_idempotence_history_and_search(self):
        d=self.docs(); sync(self.con,d,True)
        self.assertEqual(sync(self.con,d,True)['changed'],0)
        (self.root/'p.md').write_text('# Revised\nChanged evidence')
        sync(self.con,self.docs(),True)
        self.assertEqual(self.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0],2)
        self.assertEqual(self.con.execute("SELECT count(*) FROM article_fts WHERE article_fts MATCH 'Changed'").fetchone()[0],1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute('DELETE FROM protocol_document_revisions')
        self.con.rollback()

    def test_outside_edit_refused(self):
        sync(self.con,self.docs(),True)
        self.con.execute("UPDATE wiki_articles SET body_md='outside change'"); self.con.commit()
        with self.assertRaisesRegex(ValueError,'outside'):
            sync(self.con,self.docs(),True)

    def test_search_projection_drift_detected_and_scoped_repair(self):
        sync(self.con,self.docs(),True)
        self.con.execute('DELETE FROM article_fts'); self.con.commit()
        self.assertEqual(sync(self.con,self.docs())['changed'],1)
        sync(self.con,self.docs(),True)
        self.assertEqual(sync(self.con,self.docs())['changed'],0)
        self.assertEqual(self.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0],1)

    def test_unmanaged_slug_refused(self):
        self.con.execute("INSERT INTO wiki_articles VALUES ('x','test-protocol','Other','protocol','','original','{}','','')")
        self.con.commit()
        with self.assertRaisesRegex(ValueError,'unmanaged'):
            sync(self.con,self.docs(),True)
        self.assertEqual(self.con.execute('SELECT body_md FROM wiki_articles').fetchone()[0],'original')

    def test_path_escape_symlink_empty_refused(self):
        data=json.loads(self.manifest.read_text()); data['documents'][0]['path']='../p.md'
        self.manifest.write_text(json.dumps(data))
        with self.assertRaises(ValueError): self.docs()
        data['documents'][0]['path']='alias.md'; self.manifest.write_text(json.dumps(data))
        (self.root/'alias.md').symlink_to(self.root/'p.md')
        with self.assertRaises(ValueError): self.docs()

    def test_transaction_rollback(self):
        self.con.execute("CREATE TRIGGER reject_projection BEFORE INSERT ON wiki_articles BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError): sync(self.con,self.docs(),True)
        self.assertEqual(self.con.execute('SELECT count(*) FROM wiki_articles').fetchone()[0],0)
        self.assertFalse(self.con.execute("SELECT name FROM sqlite_master WHERE name='protocol_document_revisions'").fetchone())

    def research(self):
        data=json.loads(self.manifest.read_text())
        data['documents'][0].update(article_type='research',provenance={
            'record_owner':'test-owner','record_id':'record:fixture','revision':1,
            'record_digest':'a'*64,'run_id':'research:fixture','author':'Fixture researcher',
            'source_refs':['ev:fixture'],'visibility':'local-private','truth_status':'authored_research_not_canon'})
        self.manifest.write_text(json.dumps(data))
        return data

    def test_research_preserves_type_provenance_history_and_exact_replay(self):
        self.research();docs=self.docs();result=sync(self.con,docs,True)
        row=self.con.execute('SELECT article_type,related_json FROM wiki_articles').fetchone()
        self.assertEqual(row[0],'research');self.assertEqual(json.loads(row[1])['provenance']['record_digest'],'a'*64)
        self.assertEqual(result['documents'][0]['article_type'],'research')
        self.assertEqual(sync(self.con,self.docs())['changed'],0)
        self.assertEqual(sync(self.con,self.docs(),True)['changed'],0)
        self.assertEqual(self.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0],1)
        self.assertEqual(self.con.execute("SELECT count(*) FROM article_fts WHERE article_fts MATCH 'Useful'").fetchone()[0],1)

    def test_research_missing_or_forged_provenance_refused(self):
        data=self.research()
        for field,value in [('record_owner','different-owner'),('source_refs',[]),('record_digest','not-a-digest'),('truth_status','canon'),('revision',True)]:
            bad=json.loads(json.dumps(data));bad['documents'][0]['provenance'][field]=value
            self.manifest.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):self.docs()
        self.assertEqual(self.con.execute('SELECT count(*) FROM wiki_articles').fetchone()[0],0)

    def test_outside_article_type_edit_is_visible_conflict(self):
        self.research();sync(self.con,self.docs(),True)
        self.con.execute("UPDATE wiki_articles SET article_type='protocol'");self.con.commit()
        with self.assertRaisesRegex(ValueError,'type changed'):sync(self.con,self.docs())

if __name__=='__main__': unittest.main()
