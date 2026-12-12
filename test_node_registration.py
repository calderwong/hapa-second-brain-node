"""Isolated native-schema fixtures; no live storage, services, or processes."""
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

import node_registration as n


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='hapa-node-registration-test-')
        self.root=Path(self.tmp.name).resolve();self.db=self.root/'owner.db';self.wiki=self.root/'wiki'
        self.page=self.wiki/'Nodes/Existing/hapa-emoji-keyboard.md';self.page.parent.mkdir(parents=True)
        self.page.write_text('---\ntitle: Hapa Emoji Keyboard\nnode_id: hapa-emoji-keyboard\nstatus: prototype\n---\n\n# Hapa Emoji Keyboard\nOriginal source.\n')
        self.manifest=self.root/'app/hapa-node.json';self.manifest.parent.mkdir()
        self.manifest.write_text(json.dumps({'id':'hapa-emoji-keyboard','name':'Hapa Emoji Keyboard','intention':'Fast exact emoji copy','stage':'prototype'}))
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE sources(source_id TEXT PRIMARY KEY,name TEXT,source_type TEXT,path TEXT,captured_at TEXT,imported_at TEXT,row_count INTEGER,metadata_json TEXT)')
            con.execute("INSERT INTO sources VALUES ('hapa_wiki','Hapa Wiki Pages','filesystem',?,NULL,'original',123,'{}')",(str(self.wiki),))
            con.execute('CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY)')
            for table,columns in n.NATIVE_COLUMNS.items():
                if table=='item_fts':continue
                definitions=[]
                for col in columns:
                    typ='INTEGER' if col in ('char_count','exposure_count','owned','topic_count','body_count','card_count') else 'REAL' if col in ('score','source_confidence') else 'TEXT'
                    definitions.append(col+' '+typ+(' PRIMARY KEY' if col==n.NATIVE_TABLE_KEYS[table] else ''))
                con.execute('CREATE TABLE '+table+' ('+','.join(definitions)+')')
            con.execute("CREATE VIRTUAL TABLE item_fts USING fts5(item_id UNINDEXED,title,creator,description,topics,tokenize='porter unicode61')")
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,medium,title,title_norm,metadata_json,created_at,updated_at) VALUES ('old-item','hapa_wiki','Nodes/Existing/old.md','hapa_wiki_page','wiki','Original Node','original node','{}','old','old')")
            con.execute("INSERT INTO content_texts(text_id,item_id,text_type,text,metadata_json,created_at) VALUES ('old-text','old-item','wiki_markdown','Never change this original source','{}','old')")
            con.execute("INSERT INTO hapa_nodes(node_id,label,label_norm,node_type,item_id,source_path,description,created_at,updated_at) VALUES ('old-node','Original Node','original node','existing_node','old-item','Nodes/Existing/old.md','original','old','old')")
            con.execute("INSERT INTO item_fts(rowid,item_id,title,creator,description,topics) VALUES (7,'old-item','Original Node','Hapa Wiki Pages','original','')")
        self.request={'operationId':'node-register-1','nodeId':'hapa-emoji-keyboard','relativePath':'Nodes/Existing/hapa-emoji-keyboard.md',
                      'sourceSha256':self.filehash(self.page),'manifestPath':str(self.manifest),'manifestSha256':self.filehash(self.manifest),
                      'expectedRevision':0,'expectedDigest':None,'actor':{'actorId':'fixture','instanceId':'fixture-instance'}}
        self.before=self.old_rows()

    def tearDown(self):self.tmp.cleanup()
    def filehash(self,p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def old_rows(self):
        with sqlite3.connect(self.db) as c:
            return {'sources':list(c.execute('SELECT * FROM sources')),
                    'content_items':list(c.execute("SELECT * FROM content_items WHERE item_id='old-item'")),
                    'content_texts':list(c.execute("SELECT * FROM content_texts WHERE text_id='old-text'")),
                    'hapa_nodes':list(c.execute("SELECT * FROM hapa_nodes WHERE node_id='old-node'")),
                    'item_fts':list(c.execute('SELECT rowid,* FROM item_fts WHERE rowid=7'))}
    def assert_error(self,code,fn):
        with self.assertRaises(n.RegistrationError) as caught:fn()
        self.assertEqual(caught.exception.code,code)
    def register(self,**changes):return n.run('register',{**self.request,**changes},self.db,True)

    def test_default_dry_run_no_schema_or_data_writes(self):
        before=self.db.read_bytes()
        result=n.run('register',self.request,self.db)
        self.assertFalse(result['applied']);self.assertEqual(result['planned']['hapa_nodes'],1)
        self.assertEqual(before,self.db.read_bytes())

    def test_native_registration_search_read_check_retry_and_preservation(self):
        saved=self.register();record=saved['record']
        self.assertEqual(record['itemId'],'hapa_wiki:ff049fac49c8b877')
        self.assertEqual(record['derivedNodeId'],'hapa_node:905b9eec3bbe740c')
        self.assertTrue(self.register()['idempotent'])
        self.assertEqual(n.run('check',{'nodeId':self.request['nodeId']},self.db)['record'],record)
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute("SELECT item_id FROM item_fts WHERE item_fts MATCH 'emoji'").fetchone()[0],record['itemId'])
            self.assertEqual(con.execute('SELECT count(*) FROM hapa_nodes').fetchone()[0],2)
            self.assertEqual(con.execute('SELECT count(*) FROM '+n.TABLE).fetchone()[0],1)
        self.assertEqual(self.before,self.old_rows())

    def test_changed_source_refuses_before_any_mutation(self):
        self.page.write_text(self.page.read_text()+'Changed unexpectedly.\n')
        before=self.db.read_bytes()
        self.assert_error('source_digest_changed',lambda:self.register())
        self.assertEqual(before,self.db.read_bytes())

    def test_changed_app_manifest_refuses_before_any_mutation(self):
        manifest=json.loads(self.manifest.read_text());manifest['source_ref']={'revision':'new app release'}
        self.manifest.write_text(json.dumps(manifest))
        before=self.db.read_bytes()
        self.assert_error('source_digest_changed',lambda:self.register())
        self.assertEqual(before,self.db.read_bytes())

    def test_unmanaged_source_collision_refuses(self):
        with sqlite3.connect(self.db) as c:c.execute("UPDATE content_items SET external_id=? WHERE item_id='old-item'",(self.request['relativePath'],))
        self.assert_error('unmanaged_source_collision',lambda:self.register())

    def legacy_request(self):
        item_id = 'hapa_wiki:ff049fac49c8b877'
        relative = self.request['relativePath']
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,title,metadata_json) VALUES (?,'hapa_wiki',?,'Hapa Emoji Keyboard','{}')", (item_id,relative))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('legacy-node','hapa emoji keyboard','existing_node',?,?)", (item_id,relative))
            con.execute("INSERT INTO item_fts(rowid,item_id,title) VALUES (8,?,'Legacy emoji lookup')", (item_id,))
            fingerprint = n.digest(n.existing_projection(con,item_id,'legacy-node',relative,'Hapa Emoji Keyboard'))
        return {**self.request,'adoptLegacy':{'nodeId':'legacy-node','projectionDigest':fingerprint}}

    def test_adoption_keeps_legacy_search_and_node_identity(self):
        request = self.legacy_request()
        before = self.db.read_bytes()
        plan = n.run('register',request,self.db)
        self.assertEqual(plan['planned'],{'content_texts':1,n.TABLE:1})
        self.assertEqual(self.db.read_bytes(),before)
        saved = n.run('register',request,self.db,True)
        self.assertEqual(saved['record']['derivedNodeId'],'legacy-node')
        self.assertTrue(n.run('register',request,self.db,True)['idempotent'])
        result = n.run('check',{'nodeId':request['nodeId']},self.db)
        self.assertFalse(result['projectionCurrent'])
        self.assertTrue(result['projectionMatchesGenesis'])
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute('SELECT rowid FROM item_fts WHERE item_id=?',(saved['record']['itemId'],)).fetchall(),[(8,)])
        self.page.write_text(self.page.read_text()+'\nRevised owner note.')
        revision = self.register(operationId='adopted-follow-up',expectedRevision=1,
                                 expectedDigest=saved['head']['digest'],sourceSha256=self.filehash(self.page))
        self.assertEqual(revision['record']['derivedNodeId'],'legacy-node')
        self.assertEqual(revision['head']['revision'],2)

    def test_adoption_preserves_bound_desktop_item_without_node_row(self):
        request=self.legacy_request()
        k=request['nodeId']
        root=self.manifest.parent
        relative=f"Nodes/In-Flight/Desktop/{n.normalize(root.name).replace(' ','-')}.md"
        item=n.stable_id('hapa_wiki',relative)
        metadata={'source_origin':'desktop_node_scan','path':str(root),
                  'manifest_path':str(self.manifest),'manifest':{'node_id':k,'display_name':'Hapa Emoji Keyboard'}}
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES (?,'hapa_wiki',?,'hapa_node',?)",(item,relative,json.dumps(metadata)))
            con.execute("INSERT INTO item_fts(rowid,item_id,title) VALUES (12,?,'Historical Desktop search')",(item,))
            source=n.inputs(con,request)
            wiki=n.existing_projection(con,n.stable_id('hapa_wiki',request['relativePath']),'legacy-node',request['relativePath'],source['label'])
            desktop=n.desktop_search_discovery(con,item,k,source)
        self.assert_error('unmanaged_declared_identity_collision',lambda:n.run('register',request,self.db))
        request['adoptLegacy'].update(desktopSearchItemId=item,projectionDigest=n.digest({'wiki':wiki,'desktopSearch':desktop}))
        saved=n.run('register',request,self.db,True)
        self.assertEqual(saved['record']['retainedDesktopSearch'],desktop)
        self.assertTrue(n.run('check',{'nodeId':k},self.db)['projectionMatchesGenesis'])
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE item_fts SET title='Changed search' WHERE rowid=12")
        self.assert_error('native_projection_drift',lambda:n.run('check',{'nodeId':k},self.db))

    def test_adoption_preserves_explicit_desktop_discovery(self):
        request = self.legacy_request()
        declared = request['nodeId']
        desktop_id = n.stable_id('hapa_node', n.normalize(declared))
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        metadata = {'path':str(self.manifest.parent),'manifest_path':str(self.manifest),
                    'source_origin':'desktop_node_scan','manifest':{'canonical_id':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?)",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES (?,'hapa emoji keyboard','hapa_node','desktop-item',?)",(desktop_id,relative))
            source = n.inputs(con,request)
            desktop = n.desktop_discovery(con,desktop_id,declared,source)
            wiki = n.existing_projection(con,'hapa_wiki:ff049fac49c8b877','legacy-node',request['relativePath'],'Hapa Emoji Keyboard',desktop_id)
        self.assert_error('legacy_projection_ambiguous',lambda:n.run('register',request,self.db,True))
        request['adoptLegacy'].update(desktopDiscoveryId=desktop_id,projectionDigest=n.digest({'wiki':wiki,'desktop':desktop}))
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE content_items SET metadata_json='{}' WHERE item_id='desktop-item'")
        self.assert_error('desktop_discovery_binding_mismatch',lambda:n.run('register',request,self.db,True))
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='desktop-item'",(json.dumps(metadata),))
        applied=n.run('register',request,self.db,True)
        self.assertEqual(applied['record']['derivedNodeId'],'legacy-node')
        self.assertEqual(applied['record']['adoptedLegacy']['desktopDiscoveryId'],desktop_id)
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            self.assertEqual(n.desktop_discovery(con,desktop_id,declared,source),desktop)

    def test_root_only_desktop_scan_requires_exact_scanner_identity(self):
        declared = self.request['nodeId']
        root = self.root / declared
        root.mkdir()
        manifest = root / 'hapa-node.json'
        manifest.write_bytes(self.manifest.read_bytes())
        source = {'manifestPath':str(manifest),'label':'Hapa Emoji Keyboard'}
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        item = n.stable_id('hapa_wiki',relative)
        metadata = {'source_origin':'desktop_node_scan','path':str(root),'manifest':{}}
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES (?,'hapa_wiki',?,'hapa_node',?)",(item,relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node','hapa emoji keyboard','hapa_node',?,?)",(item,relative))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['item']['item_id'],item)
            metadata['manifest']={'canonical_id':'somebody-else'}
            con.execute('UPDATE content_items SET metadata_json=? WHERE item_id=?',(json.dumps(metadata),item))
            with self.assertRaises(n.RegistrationError):
                n.desktop_discovery(con,'desktop-node',declared,source)

    def test_adoption_preserves_exact_multiple_search_rows(self):
        request = self.legacy_request()
        item = 'hapa_wiki:ff049fac49c8b877'
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO item_fts(rowid,item_id,title) VALUES (9,?,'Second historical lookup')",(item,))
            projection = n.existing_projection(con,item,'legacy-node',request['relativePath'],
                                               'Hapa Emoji Keyboard',search_rowids=[8,9])
        self.assert_error('legacy_projection_ambiguous',lambda:n.run('register',request,self.db,True))
        request['adoptLegacy'].update(searchRowIds=[8,10],projectionDigest=n.digest(projection))
        self.assert_error('legacy_search_rowid_conflict',lambda:n.run('register',request,self.db,True))
        request['adoptLegacy']['searchRowIds']=[8,9]
        n.run('register',request,self.db,True)
        selector={'nodeId':request['nodeId']}
        self.assertTrue(n.run('check',selector,self.db)['projectionMatchesGenesis'])
        with sqlite3.connect(self.db) as con:
            self.assertEqual(con.execute('SELECT rowid FROM item_fts WHERE item_id=? ORDER BY rowid',(item,)).fetchall(),[(8,),(9,)])
            con.execute("INSERT INTO item_fts(rowid,item_id,title) VALUES (10,?,'Unexpected lookup')",(item,))
        self.assert_error('native_projection_drift',lambda:n.run('check',selector,self.db))

    def test_first_wiki_registration_preserves_existing_desktop_discovery(self):
        declared = self.request['nodeId']
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        source = {'manifestPath':str(self.manifest),'label':'Hapa Emoji Keyboard'}
        metadata = {'path':str(self.manifest.parent),'manifest_path':str(self.manifest),
                    'source_origin':'desktop_node_scan','manifest':{'id':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?)",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node','hapa emoji keyboard','hapa_node','desktop-item',?)",(relative,))
            desktop = n.desktop_discovery(con,'desktop-node',declared,source)
        self.assert_error('unmanaged_node_or_name_collision',lambda:self.register())
        self.assert_error('legacy_projection_digest_conflict',lambda:self.register(
            preserveDesktop={'nodeId':'desktop-node','projectionDigest':'0'*64}))
        saved = self.register(preserveDesktop={'nodeId':'desktop-node','projectionDigest':n.digest(desktop)})
        self.assertEqual(saved['record']['derivedNodeId'],'hapa_node:905b9eec3bbe740c')
        self.assertEqual(saved['record']['preservedDesktop']['nodeId'],'desktop-node')
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source),desktop)

    def test_first_wiki_registration_reuses_verified_canonical_desktop_id(self):
        declared = self.request['nodeId']
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        node_id = n.stable_id('hapa_node',n.normalize(declared))
        source = {'manifestPath':str(self.manifest),'label':'Hapa Emoji Keyboard'}
        metadata = {'path':str(self.manifest.parent),'manifest_path':str(self.manifest),
                    'source_origin':'desktop_node_scan','manifest':{'id':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?)",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES (?,'hapa emoji keyboard','hapa_node','desktop-item',?)",(node_id,relative))
            desktop = n.desktop_discovery(con,node_id,declared,source)
        saved = self.register(preserveDesktop={'nodeId':node_id,'projectionDigest':n.digest(desktop)})
        self.assertNotIn('hapa_nodes',saved['inserted'])
        self.assertEqual(saved['record']['derivedNodeId'],node_id)
        self.assertTrue(saved['record']['sharedDesktopIdentity'])
        self.assertFalse(n.run('check',{'nodeId':declared},self.db)['projectionCurrent'])
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            self.assertEqual(n.desktop_discovery(con,node_id,declared,source),desktop)
        self.page.write_text(self.page.read_text()+'\nOwner follow-up.')
        revision=self.register(operationId='shared-desktop-follow-up',expectedRevision=1,
                               expectedDigest=saved['head']['digest'],sourceSha256=self.filehash(self.page))
        self.assertEqual(revision['record']['derivedNodeId'],node_id)

    def test_historical_scan_label_requires_exact_scanned_name(self):
        declared = self.request['nodeId']
        root = self.root / declared
        root.mkdir()
        path = root / 'hapa-node.json'
        source = {'manifestPath':str(path),'label':'Current Display Name'}
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        metadata = {'path':str(root),'manifest_path':str(path),'source_origin':'desktop_node_scan',
                    'manifest':{'canonical_id':declared,'display_name':source['label']}}
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json,title) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?,'Former Desktop Name')",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node',?,'hapa_node','desktop-item',?)",
                        (n.normalize('Former Desktop Name'),relative))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['node']['node_id'],'desktop-node')
            metadata['manifest']['node_id']=metadata['manifest'].pop('canonical_id')
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='desktop-item'",(json.dumps(metadata),))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['node']['node_id'],'desktop-node')
            metadata['manifest']['node_type']=metadata['manifest'].pop('node_id')
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='desktop-item'",(json.dumps(metadata),))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['node']['node_id'],'desktop-node')
            metadata['manifest']['id']='conflicting-node'
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='desktop-item'",(json.dumps(metadata),))
            self.assert_error('desktop_discovery_binding_mismatch',lambda:n.desktop_discovery(con,'desktop-node',declared,source))
            del metadata['manifest']['id']
            metadata['manifest']['display_name']='Wrong Display Name'
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='desktop-item'",(json.dumps(metadata),))
            with self.assertRaises(n.RegistrationError):
                n.desktop_discovery(con,'desktop-node',declared,source)

    def test_legacy_node_type_suffix_requires_same_current_type(self):
        root=self.root/'hapa-dash'
        path=root/'hapa-node.json'
        declared='hapa-dash-node'
        relative='Nodes/In-Flight/Desktop/hapa-dash.md'
        source={'manifestPath':str(path),'label':'.hapaDash','manifest':{'node_type':declared}}
        metadata={'path':str(root),'manifest_path':str(path),'source_origin':'desktop_node_scan',
                  'manifest':{'node_type':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('dash','hapa_wiki',?,'hapa_node',?)",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('dash',?,'hapa_node','dash',?)",(n.normalize(source['label']),relative))
            self.assertEqual(n.desktop_discovery(con,'dash',declared,source)['node']['node_id'],'dash')
            source['manifest']={'node_type':'other-node'}
            self.assert_error('desktop_discovery_binding_mismatch',lambda:n.desktop_discovery(con,'dash',declared,source))

    def test_package_scan_requires_explicit_exact_manifest_binding(self):
        declared=self.request['nodeId']
        root=self.root/declared
        relative=f'Nodes/In-Flight/Desktop/{declared}.md'
        item=n.stable_id('hapa_wiki',relative)
        source={'manifestPath':str(root/'hapa-node.json'),'label':'Historical Desktop Name',
                'manifest':{'packageManifest':'package.json'}}
        metadata={'path':str(root),'manifest_path':str(root/'package.json'),'source_origin':'desktop_node_scan',
                  'manifest':{'name':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES (?,'hapa_wiki',?,'hapa_node',?)",(item,relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('package-node',?,'hapa_node',?,?)",(n.normalize(source['label']),item,relative))
            self.assertEqual(n.desktop_discovery(con,'package-node',declared,source)['item']['item_id'],item)
            source['manifest']={}
            self.assert_error('desktop_discovery_binding_mismatch',lambda:n.desktop_discovery(con,'package-node',declared,source))

    def test_legacy_wiki_label_must_match_an_exact_manifest_alias(self):
        request = self.legacy_request()
        item = 'hapa_wiki:ff049fac49c8b877'
        with sqlite3.connect(self.db) as con:
            con.row_factory = sqlite3.Row
            con.execute("UPDATE content_items SET title='Old Wiki Name' WHERE item_id=?",(item,))
            con.execute("UPDATE hapa_nodes SET label_norm='old wiki name' WHERE node_id='legacy-node'")
            self.assert_error('legacy_node_binding_mismatch',lambda:n.existing_projection(
                con,item,'legacy-node',request['relativePath'],'Hapa Emoji Keyboard'))
            exact=n.existing_projection(con,item,'legacy-node',request['relativePath'],
                                       'Hapa Emoji Keyboard',legacy_labels=['Old Wiki Name'])
        manifest=json.loads(self.manifest.read_text())
        manifest['aliases']=['Old Wiki Name']
        self.manifest.write_text(json.dumps(manifest))
        request['manifestSha256']=self.filehash(self.manifest)
        request['adoptLegacy']['projectionDigest']=n.digest(exact)
        result=n.run('register',request,self.db,True)
        self.assertEqual(result['record']['derivedNodeId'],'legacy-node')

    def test_desktop_alias_must_resolve_to_exact_native_checkout(self):
        declared=self.request['nodeId']
        alias=self.root/'different-desktop-slug'
        alias.symlink_to(self.manifest.parent, target_is_directory=True)
        relative='Nodes/In-Flight/Desktop/different-desktop-slug.md'
        source={'manifestPath':str(self.manifest),'label':'Hapa Emoji Keyboard',
                'manifest':{'desktopAlias':str(alias)}}
        metadata={'path':str(alias),'manifest_path':str(alias/'hapa-node.json'),
                  'source_origin':'desktop_node_scan','manifest':{'id':declared}}
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?)",(relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node','hapa emoji keyboard','hapa_node','desktop-item',?)",(relative,))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['node']['node_id'],'desktop-node')
            alias.unlink()
            alias.symlink_to(self.wiki, target_is_directory=True)
            self.assert_error('desktop_discovery_binding_mismatch',lambda:n.desktop_discovery(con,'desktop-node',declared,source))

    def test_portable_desktop_alias_requires_exact_id_and_verified_symlink(self):
        declared = self.request['nodeId']
        alias = self.root / 'Desktop' / declared
        alias.parent.mkdir()
        alias.symlink_to(self.manifest.parent, target_is_directory=True)
        relative = f'Nodes/In-Flight/Desktop/{declared}.md'
        source = {'manifestPath': str(self.manifest), 'label': 'Hapa Emoji Keyboard',
                  'manifest': {'desktopAlias': f'~/Desktop/{declared}'}}
        metadata = {'path': str(alias), 'manifest_path': str(alias / 'hapa-node.json'),
                    'source_origin': 'desktop_node_scan', 'manifest': {'id': declared}}
        with sqlite3.connect(self.db) as con, patch.object(Path, 'home', return_value=self.root):
            con.row_factory = sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES ('desktop-item','hapa_wiki',?,'hapa_node',?)",
                        (relative, json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node','hapa emoji keyboard','hapa_node','desktop-item',?)", (relative,))
            def discover():
                return n.desktop_discovery(con, 'desktop-node', declared, source)
            self.assertEqual(discover()['item']['item_id'], 'desktop-item')
            for value in (f'~other/Desktop/{declared}', f'~/Desktop/../Desktop/{declared}',
                          f'~/Desktop//{declared}', '~/Desktop/other', f'$HOME/Desktop/{declared}'):
                with self.subTest(alias=value):
                    source['manifest']['desktopAlias'] = value
                    self.assert_error('desktop_discovery_binding_mismatch', discover)
            source['manifest']['desktopAlias'] = f'~/Desktop/{declared}'
            alias.unlink()
            self.assert_error('desktop_discovery_binding_mismatch', discover)
            alias.symlink_to(self.wiki, target_is_directory=True)
            self.assert_error('desktop_discovery_binding_mismatch', discover)

    def test_desktop_wrapper_requires_explicit_exact_child_root(self):
        declared=self.request['nodeId']
        wrapper=self.root/declared
        root=wrapper/'app'
        root.mkdir(parents=True)
        relative=f'Nodes/In-Flight/Desktop/{declared}.md'
        item=n.stable_id('hapa_wiki',relative)
        source={'manifestPath':str(root/'hapa-node.json'),'label':'Hapa Emoji Keyboard',
                'manifest':{'desktopDiscoveryRoot':str(wrapper),'implementation_root':str(root)}}
        metadata={'path':str(wrapper),'manifest':{},'source_origin':'desktop_node_scan'}
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("INSERT INTO content_items(item_id,source_system,external_id,kind,metadata_json) VALUES (?,'hapa_wiki',?,'hapa_node',?)",(item,relative,json.dumps(metadata)))
            con.execute("INSERT INTO hapa_nodes(node_id,label_norm,node_type,item_id,source_path) VALUES ('desktop-node','hapa emoji keyboard','hapa_node',?,?)",(item,relative))
            self.assertEqual(n.desktop_discovery(con,'desktop-node',declared,source)['node']['node_id'],'desktop-node')
            source['manifest']['implementation_root']=str(wrapper)
            self.assert_error('desktop_discovery_binding_mismatch',lambda:n.desktop_discovery(con,'desktop-node',declared,source))

    def test_top_level_wiki_legacy_adoption_preserves_original_path(self):
        request=self.legacy_request()
        archived=self.wiki/'Nodes/Emoji Keyboard.md'
        self.page.rename(archived)
        relative='Nodes/Emoji Keyboard.md'
        old_item='hapa_wiki:ff049fac49c8b877'
        actual_item=n.stable_id('hapa_wiki',relative)
        with sqlite3.connect(self.db) as con:
            con.row_factory=sqlite3.Row
            con.execute("UPDATE content_items SET item_id=?,external_id=?,kind='hapa_wiki_page' WHERE item_id=?",
                        (actual_item,relative,old_item))
            con.execute("UPDATE hapa_nodes SET item_id=?,source_path=?,node_type='hapa_node' WHERE node_id='legacy-node'",(actual_item,relative))
            con.execute("UPDATE item_fts SET item_id=? WHERE item_id=?",(actual_item,old_item))
            projection=n.existing_projection(con,actual_item,'legacy-node',relative,'Hapa Emoji Keyboard')
        request['relativePath']=relative
        adoption=request.pop('adoptLegacy')
        self.assert_error('wiki_existing_node_path_required',lambda:n.run('register',request,self.db,True))
        adoption['projectionDigest']=n.digest(projection)
        result=n.run('register',dict(request,adoptLegacy=adoption),self.db,True)
        self.assertEqual(result['record']['source']['relativePath'],relative)
        archived.write_text(archived.read_text()+'\nNew evidence.')
        next_request=dict(request,operationId='top-level-follow-up',expectedRevision=1,
                         expectedDigest=result['head']['digest'],sourceSha256=self.filehash(archived))
        self.assertEqual(n.run('register',next_request,self.db,True)['head']['revision'],2)

    def test_adoption_refuses_shifted_projection_and_duplicate_claim(self):
        request = self.legacy_request()
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE hapa_nodes SET description='changed' WHERE node_id='legacy-node'")
        self.assert_error('legacy_projection_digest_conflict',lambda:n.run('register',request,self.db,True))
        with sqlite3.connect(self.db) as con:
            con.execute("UPDATE content_items SET metadata_json=? WHERE item_id='old-item'",
                        (json.dumps({'frontmatter':{'node_id':request['nodeId']}}),))
        self.assert_error('unmanaged_declared_identity_collision',lambda:n.run('register',request,self.db,True))

    def test_same_name_and_declared_namespace_collisions_refuse(self):
        with sqlite3.connect(self.db) as c:c.execute("UPDATE hapa_nodes SET label_norm='hapa emoji keyboard' WHERE node_id='old-node'")
        self.assert_error('unmanaged_node_or_name_collision',lambda:self.register())
        with sqlite3.connect(self.db) as c:
            c.execute("UPDATE hapa_nodes SET label_norm='original node' WHERE node_id='old-node'")
            c.execute("UPDATE content_items SET metadata_json=? WHERE item_id='old-item'",(json.dumps({'frontmatter':{'node_id':'hapa_emoji_keyboard'}}),))
        self.assert_error('unmanaged_declared_identity_collision',lambda:self.register())

    def test_search_rowid_collision_refuses(self):
        with sqlite3.connect(self.db) as c:c.execute('INSERT INTO item_fts(rowid,item_id,title) VALUES (?,?,?)',(n.fts_rowid('hapa_wiki:ff049fac49c8b877'),'unrelated-search-id','other'))
        self.assert_error('search_identity_collision',lambda:self.register())

    def test_append_source_revision_preserves_genesis_native_rows(self):
        first=self.register();before_native=copy.deepcopy(first['record']['nativeProjection'])
        self.page.write_text(self.page.read_text()+'\nNew source revision.\n')
        request={**self.request,'operationId':'node-register-2','sourceSha256':self.filehash(self.page),
                 'expectedRevision':1,'expectedDigest':first['head']['digest']}
        second=n.run('register',request,self.db,True)
        read=n.run('check',{'nodeId':self.request['nodeId']},self.db)
        self.assertEqual(read['sourceRevision'],2);self.assertFalse(read['projectionCurrent'])
        old=n.run('read',{'nodeId':self.request['nodeId'],'revision':1},self.db)
        self.assertEqual(old['record'],first['record']);self.assertEqual(old['head'],second['head'])
        self.assertEqual(self.register()['record'],first['record'])
        with n.database(self.db) as c:n.native_rows(c,before_native)
        self.assertEqual(self.before,self.old_rows())

    def test_changed_operation_and_stale_revision_refuse(self):
        self.register()
        self.assert_error('operation_id_reused_with_changed_payload',lambda:self.register(expectedRevision=1))
        self.assert_error('revision_conflict',lambda:self.register(operationId='concurrent-register'))

    def test_output_limit_rolls_back_native_and_fts_and_schema(self):
        before=self.db.read_bytes()
        self.assert_error('output_transport_limit',lambda:n.run('register',self.request,self.db,True,output_limit=100))
        self.assertEqual(before,self.db.read_bytes())

    def test_guards_drift_and_connection_write_boundary(self):
        saved=self.register()
        with n.database(self.db,True) as c:
            for sql in ("UPDATE content_items SET title='bad'",'DELETE FROM hapa_nodes','DELETE FROM item_fts',"INSERT INTO sources(source_id) VALUES ('bad')",'DROP TABLE content_items'):
                with self.assertRaises(sqlite3.DatabaseError):c.execute(sql)
        with sqlite3.connect(self.db) as c:
            with self.assertRaises(sqlite3.IntegrityError):c.execute('DELETE FROM '+n.TABLE)
            c.execute('UPDATE hapa_nodes SET description=? WHERE node_id=?',('external drift',saved['record']['derivedNodeId']))
        self.assert_error('native_projection_drift',lambda:n.run('read',{'nodeId':self.request['nodeId']},self.db))

    def test_missing_guard_fails_closed(self):
        self.register()
        with sqlite3.connect(self.db) as c:c.execute('DROP TRIGGER node_registration_no_update')
        self.assert_error('immutable_guard_missing_or_changed',lambda:n.run('read',{'nodeId':self.request['nodeId']},self.db))

    def test_source_paths_and_identity_must_match(self):
        self.assert_error('wiki_existing_node_path_required',lambda:self.register(relativePath='Nodes/Existing/../../secret.md'))
        self.assert_error('native_node_identity_mismatch',lambda:self.register(nodeId='other-node'))
        link=self.root/'linked/hapa-node.json';link.parent.mkdir();link.symlink_to(self.manifest)
        self.assert_error('source_symlink_or_relative_path_refused',lambda:self.register(manifestPath=str(link)))


if __name__=='__main__':unittest.main()
