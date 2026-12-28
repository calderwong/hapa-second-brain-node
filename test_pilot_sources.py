import copy
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
import pilot_sources as p


class PilotTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.base=Path(self.temp.name).resolve()
        self.root=self.base/'pilot'; self.owner=self.base/'owner.db'
        c=sqlite3.connect(self.owner); c.execute('CREATE TABLE information_actors(actor_id TEXT,actor_type TEXT)')
        c.executemany('INSERT INTO information_actors VALUES (?,?)',[('human:1','human'),('avatar:1','avatar')]); c.commit(); c.close()
        p.init(self.root,self.owner,'human:1')
        self.cap={'status':'captured','source':{'id':'note:1','title':'Fragment 🪷','locked':False,'shared':False,'folder_path':['Hapa'],'modified_at':'2026-01-01'},
                  'html':'<div>alpha &amp; beta</div>','text':'alpha & beta','attachments':[]}

    def tearDown(self): self.temp.cleanup()

    def capture(self, cap=None):
        stage=Path(tempfile.mkdtemp(dir=self.root/'staging'))
        try: return p.commit_capture(self.root,'account:1',copy.deepcopy(cap or self.cap),stage)
        finally:
            if stage.exists(): p.shutil.rmtree(stage)

    def test_no_avatar_binding(self):
        with self.assertRaises(ValueError): p.init(self.base/'other',self.owner,'avatar:1')

    def test_idempotence_and_exact_text(self):
        a=self.capture(); b=self.capture()
        self.assertEqual(a['revision_id'],b['revision_id']); self.assertEqual(b['result'],'unchanged')
        self.assertEqual(p.status(self.root)['counts']['revisions'],1)
        self.assertEqual(p.item(self.root,a['source_id'])['text'],self.cap['text'])
        self.assertEqual(len(p.search(self.root,'alpha')),1); self.assertTrue(p.verify(self.root)['ok'])

    def test_edit_and_rename_preserve_history(self):
        a=self.capture(); cap=copy.deepcopy(self.cap); cap['text']='gamma'; cap['source']['title']='Renamed'; cap['source']['folder_path']=['Moved']
        b=self.capture(cap)
        self.assertEqual(a['source_id'],b['source_id']); self.assertNotEqual(a['revision_id'],b['revision_id'])
        self.assertEqual(p.item(self.root,a['source_id'],a['revision_id'])['text'],self.cap['text'])
        self.assertEqual(len(p.search(self.root,'alpha')),0); self.assertEqual(len(p.search(self.root,'gamma')),1)

    def test_same_text_different_native_identity(self):
        a=self.capture(); cap=copy.deepcopy(self.cap); cap['source']['id']='note:2'; b=self.capture(cap)
        self.assertNotEqual(a['source_id'],b['source_id']); self.assertEqual(len(p.search(self.root,'alpha')),2)

    def test_lock_and_unstable_refused(self):
        for change in ({'status':'unstable'},{'source':dict(self.cap['source'],locked=True)}):
            cap=dict(self.cap,**change)
            with self.assertRaises(ValueError): self.capture(cap)

    def test_path_attack_refused(self):
        cap=copy.deepcopy(self.cap); cap['attachments']=[{'path':'../../leak','status':'saved'}]
        with self.assertRaises(ValueError): self.capture(cap)

    def test_missing_attachment_marks_partial(self):
        cap=copy.deepcopy(self.cap); cap['attachments']=[{'path':'asset-00000','status':'saved','id':'a'}]
        self.assertEqual(self.capture(cap)['fidelity'],'partial')

    def test_plaintext_survives_html_unavailable(self):
        cap=copy.deepcopy(self.cap); cap['html']=None; cap['attachment_inventory_complete']=False
        result=self.capture(cap)
        self.assertEqual(result['fidelity'],'partial'); self.assertTrue(p.verify(self.root)['ok'])
        self.assertEqual(p.item(self.root,result['source_id'])['text'],self.cap['text'])

    def test_malformed_html_code_units_preserved(self):
        cap=copy.deepcopy(self.cap);cap['html']='<p>bad \udded</p>'
        result=self.capture(cap)
        bundle=self.root/'sources'/result['source_id']/result['revision_id']
        self.assertEqual(json.loads((bundle/'body.html.json').read_text()),cap['html'])
        self.assertEqual(result['fidelity'],'partial');self.assertTrue(p.verify(self.root)['ok'])

    def test_asset_read_integrity_and_bounds(self):
        stage=Path(tempfile.mkdtemp(dir=self.root/'staging'))
        (stage/'asset-00000').write_bytes(b'original attachment')
        cap=copy.deepcopy(self.cap); cap['attachments']=[{'path':'asset-00000','id':'attachment:1','name':'test.pdf','status':'saved'}]
        result=p.commit_capture(self.root,'account:1',cap,stage)
        path,name=p.asset(self.root,result['source_id'],result['revision_id'],0)
        self.assertEqual(path.read_bytes(),b'original attachment');self.assertEqual(name,'test.pdf')
        with self.assertRaises(ValueError):p.asset(self.root,result['source_id'],result['revision_id'],-1)
        path.write_bytes(b'bad')
        with self.assertRaises(ValueError):p.asset(self.root,result['source_id'],result['revision_id'],0)

    def test_bulk_text_scope_and_html_enrichment(self):
        n=dict(self.cap['source'],folder_id='f',created_at='2026-01-01'); n.pop('folder_path')
        inventory={'folders':[{'id':'f','path':['Hapa'],'shared':False}],'notes':[n]}
        rows=[{'id':n['id'],'text':'bulk text','before':n['modified_at'],'after':n['modified_at']}]
        with patch.object(p,'bridge',side_effect=[inventory,rows]): result=p.snapshot_text(self.root,'account:1')
        self.assertEqual(result['counts']['text_captured'],1)
        html=[{'id':n['id'],'html':'<p>bulk text</p>','before':n['modified_at'],'after':n['modified_at']}]
        with patch.object(p,'bridge',return_value=html): result=p.enrich_html(self.root,'account:1')
        self.assertEqual(result['counts']['html_captured'],1);self.assertTrue(p.verify(self.root)['ok'])
        inventory['notes'][0]['locked']=True
        with patch.object(p,'bridge',return_value=inventory) as b:
            with self.assertRaises(ValueError):p.snapshot_text(self.root,'account:1')
            self.assertEqual(b.call_count,1)

    def test_native_attachment_batch_reconciliation(self):
        original=self.capture()
        inv=[{'id':'note:1','modified_at':'2026-01-01','attachments':[{'id':'a:1','name':'document.pdf','content_id':'cid:1'}]}]
        def mock_bridge(args,timeout=90):
            if args[0]=='attachment-inventory':return inv
            jobs=json.loads(Path(args[2]).read_text())
            for job in jobs:Path(job['output']).write_bytes(b'original attachment bytes')
            return [{'id':j['id'],'status':'saved'} for j in jobs]
        with patch.object(p,'bridge',side_effect=mock_bridge):result=p.enrich_assets(self.root,'account:1')
        self.assertEqual(result['counts']['saved'],1);self.assertEqual(result['counts']['notes_reconciled'],1)
        current=p.item(self.root,original['source_id'])
        self.assertEqual(current['text'],self.cap['text']);self.assertTrue(current['metadata']['attachment_inventory_complete'])
        self.assertTrue(p.verify(self.root)['ok'])
        with patch.object(p,'bridge',return_value=inv) as bridge:again=p.enrich_assets(self.root,'account:1')
        self.assertEqual(again['counts']['already_saved'],1)
        self.assertEqual(bridge.call_count,2)

    def test_native_attachment_gap_retains_source(self):
        original=self.capture()
        inv=[{'id':'note:1','modified_at':'2026-01-01','attachments':[{'id':'a:1','name':'document.pdf','content_id':'cid:1'}]}]
        with patch.object(p,'bridge',side_effect=[inv,[],inv]):result=p.enrich_assets(self.root,'account:1')
        self.assertEqual(result['status'],'complete_with_gaps')
        current=p.item(self.root,original['source_id'])
        self.assertEqual(current['fidelity'],'partial');self.assertEqual(current['text'],self.cap['text'])

    def test_private_copy_is_independent(self):
        original=self.base/'original';copied=self.base/'copied'
        original.write_bytes(b'original')
        p.private_copy(original,copied)
        copied.write_bytes(b'edited')
        self.assertEqual(original.read_bytes(),b'original')
        self.assertEqual(copied.stat().st_mode & 0o777,0o600)

    def test_interrupted_assets_retain_staging(self):
        self.capture()
        inv=[{'id':'note:1','modified_at':'2026-01-01','attachments':[{'id':'a:1','name':'document.pdf','content_id':'cid:1'}]}]
        with patch.object(p,'bridge',side_effect=[inv,KeyboardInterrupt()]):
            with self.assertRaises(KeyboardInterrupt):p.enrich_assets(self.root,'account:1')
        self.assertTrue(list((self.root/'staging').iterdir()))
        self.assertEqual(p.status(self.root)['latest_run']['status'],'interrupted_staging_retained')
        self.assertTrue(p.verify(self.root)['ok'])

    def test_resume_export_without_new_media_requests(self):
        original=self.capture();run='a'*24;prior=p.private_dir(self.root/'runs'/run)
        inv=[{'id':'note:1','modified_at':'2026-01-01','attachments':[{'id':'a:1','name':'document.pdf','content_id':'cid:1'}]}]
        p.write_json(prior/'inventory.json',inv)
        p.write_json(prior/'resume-assets.json',{'retained_directory':'retained-assets'})
        retained=p.private_dir(prior/'retained-assets');saved=retained/p.digest('a:1')
        saved.write_bytes(b'retained source bytes');saved.chmod(0o600)
        with patch.object(p,'bridge',return_value=inv) as bridge:
            result=p.enrich_assets(self.root,'account:1',resume_run=run)
        self.assertEqual(result['counts']['recovered'],1)
        self.assertTrue(all(call.args[0][0]=='attachment-inventory' for call in bridge.call_args_list))
        self.assertTrue(p.verify(self.root)['ok'])
        self.assertEqual(p.item(self.root,original['source_id'])['metadata']['assets'][0]['status'],'saved')

    def test_digest_tamper_detected(self):
        a=self.capture(); body=self.root/'sources'/a['source_id']/a['revision_id']/'body.txt'; body.write_text('tampered')
        with self.assertRaises(ValueError): p.verify(self.root)
        with self.assertRaises(ValueError): self.capture()

    def test_symlink_root_refused(self):
        link=self.base/'link'; link.symlink_to(self.root)
        with self.assertRaises(ValueError): p.status(link)

    def test_default_denials_and_backup_restore(self):
        self.capture(); result=p.backup(self.root)
        self.assertEqual(p.status(Path(result['path']))['profile']['policy'],p.POLICY)
        self.assertEqual(len(p.search(Path(result['path']),'alpha')),1)
        self.assertEqual(list(self.base.glob('*.db')), [self.owner])

    def test_bridge_boundary(self):
        with patch.object(p.subprocess,'Popen') as proc:
            child=proc.return_value; child.communicate.return_value=(b'[]',b''); child.returncode=0
            self.assertEqual(p.bridge(['accounts']),[])
            args,kwargs=proc.call_args
            self.assertEqual(args[0][:3],['/usr/bin/osascript','-l','JavaScript'])
            self.assertEqual(kwargs['env']['HAPA_PILOT_CHILD'],'1')
            self.assertNotIn('shell',kwargs); self.assertTrue(kwargs['start_new_session'])
        with patch.dict(os.environ,{'HAPA_PILOT_CHILD':'1'}):
            with self.assertRaises(ValueError): p.bridge(['accounts'])

    def test_origin_boundary(self):
        class H:
            client_address=('127.0.0.1',1)
            class server: server_address=('127.0.0.1',8767)
            headers={'Host':'127.0.0.1:8767','Origin':'http://127.0.0.1:8767','Sec-Fetch-Site':'same-origin','X-Hapa-Pilot-Intent':'owner-read'}
        self.assertTrue(p.same_origin(H))
        for field,value in [('Origin','https://evil.example'),('Host','evil.example'),('Sec-Fetch-Site','cross-site'),('X-Hapa-Pilot-Intent','')]:
            with patch.dict(H.headers,{field:value}): self.assertFalse(p.same_origin(H))

    def test_http_denial_session_and_expiry(self):
        root=self.root
        class Handler:
            client_address=('127.0.0.1',123)
            class server: server_address=('127.0.0.1',8767)
            def __init__(self,path,data=None,cookie=None):
                self.path=path; body=json.dumps(data).encode() if data is not None else b''
                self.headers={'Host':'127.0.0.1:8767','Origin':'http://127.0.0.1:8767','Sec-Fetch-Site':'same-origin','X-Hapa-Pilot-Intent':'owner-read','Content-Length':str(len(body))}
                if cookie: self.headers['Cookie']=cookie
                self.rfile=io.BytesIO(body); self.wfile=io.BytesIO(); self.response={}
            def send_response(self,code): self.code=code
            def send_header(self,k,v): self.response[k]=v
            def end_headers(self): pass
        h=Handler('/v1/pilots/read',{'op':'status'})
        with patch.object(p,'root_path',side_effect=AssertionError('unauthorized store read')): p.http_request(h)
        self.assertEqual(h.code,401)
        s=Handler('/v1/pilots/session'); p.http_request(s)
        self.assertEqual(s.code,200); self.assertIn('HttpOnly',s.response['Set-Cookie'])
        self.assertEqual(json.loads(s.wfile.getvalue()),{'ok':True})
        cookie=s.response['Set-Cookie'].split(';')[0]
        h=Handler('/v1/pilots/read',{'op':'status'},cookie)
        with patch.object(p,'root_path',return_value=root): p.http_request(h)
        self.assertEqual(h.code,200); self.assertEqual(h.response['Cache-Control'],'no-store')
        h=Handler('/v1/pilots/read',{'op':'status','agent_id':'anything'},cookie)
        with patch.object(p,'root_path',side_effect=AssertionError('unbound caller access')): p.http_request(h)
        self.assertEqual(h.code,400)
        with patch.dict(p.SESSIONS,{cookie.split('=')[1]:0}):
            h=Handler('/v1/pilots/read',{'op':'status'},cookie); p.http_request(h); self.assertEqual(h.code,401)


if __name__=='__main__': unittest.main()
