import json,sqlite3,unittest
from test_protocol_catalog import ProtocolTests
from protocol_catalog import sync
from research_withdrawal import document,withdraw

class WithdrawalTests(unittest.TestCase):
    def setUp(self):
        self.f=ProtocolTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        data=self.f.research();data['owner']='hapa-dreamer';d=data['documents'][0];d['slug']='hapa-dreamer-research-fixture-r1';d['provenance']['record_owner']='hapa-dreamer';self.f.manifest.write_text(json.dumps(data))
        self.docs=self.f.docs();r=sync(self.f.con,self.docs,True)['documents'][0]
        self.request={'contract':'hapa.research-withdrawal/v1','owner':'hapa-dreamer','article':{k:r[k] for k in ['slug','article_id','article_type','revision','body_sha256']},'source_root':str(self.f.root.resolve()),'source_path':'p.md','delivery_run':'knowledge:fixture','author':'Fixture reviewer','reason':'Source withdrawn','requested_at':'2026-11-05T00:00:00Z'}
    def test_exact_withdrawal_search_history_and_no_old_republish(self):
        before=self.f.con.total_changes;self.assertFalse(withdraw(self.f.con,self.request)['fresh']);self.assertEqual(self.f.con.total_changes,before)
        withdraw(self.f.con,self.request,True);self.assertTrue(withdraw(self.f.con,self.request)['fresh'])
        self.assertEqual(self.f.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0],2)
        self.assertEqual(self.f.con.execute("SELECT count(*) FROM article_fts WHERE article_fts MATCH 'Useful'").fetchone()[0],0)
        with self.assertRaises(ValueError):sync(self.f.con,self.docs,True)
        self.assertEqual(withdraw(self.f.con,self.request,True)['changed'],0)
    def test_changed_revision_or_request_refuses(self):
        with self.assertRaises(ValueError):withdraw(self.f.con,{**self.request,'article':{**self.request['article'],'revision':'0'*64}},True)
        withdraw(self.f.con,self.request,True)
        with self.assertRaises(ValueError):withdraw(self.f.con,{**self.request,'reason':'Another decision'},True)
    def test_atomic_failure_preserves_original_and_history(self):
        self.f.con.execute("CREATE TRIGGER fail_notice BEFORE UPDATE ON wiki_articles BEGIN SELECT RAISE(ABORT,'fixture'); END")
        with self.assertRaises(sqlite3.IntegrityError):withdraw(self.f.con,self.request,True)
        self.assertEqual(self.f.con.execute('SELECT body_md FROM wiki_articles').fetchone()[0],self.docs[0]['body'])
        self.assertEqual(self.f.con.execute('SELECT count(*) FROM protocol_document_revisions').fetchone()[0],1)
    def test_request_bounds_and_original_history_required(self):
        for change in [{'reason':'x'*1001},{'owner':'other'},{'extra':True}]:
            with self.assertRaises(ValueError):document({**self.request,**change})
        self.f.con.execute('DROP TRIGGER protocol_history_no_delete');self.f.con.execute('DELETE FROM protocol_document_revisions');self.f.con.commit()
        with self.assertRaises(ValueError):withdraw(self.f.con,self.request,True)

if __name__=='__main__':unittest.main()
