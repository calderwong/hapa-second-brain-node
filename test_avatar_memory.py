import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import avatar_memory as m


class AvatarMemoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='hapa-avatar-memory-test-')
        self.addCleanup(self.tmp.cleanup);self.db=Path(self.tmp.name)/'owner.db'
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE agent_notes(note_id TEXT PRIMARY KEY,target_type TEXT,target_id TEXT,agent_name TEXT,note_type TEXT,body_md TEXT,confidence REAL,provenance_json TEXT,created_at TEXT)')
        unknown={'status':'not_applicable','reason':'deterministic fixture'}
        self.binding={'contract':m.ACCESS,'epoch':'fixture-policy1','trust_domain_id':'fixture-domain','principal_id':'fixture-host',
                      'human_principal_id':'fixture-human','acting_avatar_id':'red','actor_instance_id':'fixture-instance',
                      'write_avatar_ids':['red'],'canon_write_avatar_ids':[],'private_read_avatar_ids':[],'excluded_namespace_ids':[],'excluded_record_ids':[],
                      'view':{'mode':'author','project_id':None,'match_id':None,'role':None},
                      'producer':{'origin':'fixture','model_profile':unknown,'worker':unknown,'tool':unknown,'harness':{'id':'fixture-harness','revision':'1'},'executor_node':{'id':'fixture-node','revision':'1'}},'max_namespace_bytes':1048576}
        self.source=[{'owner':'fixture-input','id':'turn1','revision':'1'}]
        self.provision={'namespace_id':'avatar:red','avatar_id':'red','operation_id':'provision-red','sources':self.source,'reason':'Explicit fixture grant'}
        self.vis={'shared':True,'excluded_avatar_ids':[],'project_id':None,'match_id':None,'allowed_roles':[]}

    def call(self,cmd,r,b=None,apply=False,**kwargs):return m.run(cmd,copy.deepcopy(r),copy.deepcopy(b or self.binding),self.db,apply,**kwargs)
    def provision_red(self):return self.call('provision',self.provision,apply=True)
    def read(self,b=None):return self.call('mount',{'namespace_id':'avatar:red','after_sequence':0,'limit':50},b)
    def request(self,record='memory1',op='op1',head=None,**fields):
        h=head or {'sequence':0,'digest':None}
        return {'namespace_id':'avatar:red','operation_id':op,'expected_sequence':h['sequence'],'expected_digest':h['digest'],
                'record_id':record,'change_type':'append','classification':'observation','content':{'text':'Exact shared memory'},
                'sources':self.source,'reason':'Retain observed source','related_records':[],'visibility':self.vis,
                'occurred_at':None,'task_id':None,'run_id':None,'turn_id':None,'parent_event_ids':[],
                'about_entity_ids':['blue'],'for_principal_ids':['fixture-human'],'claimed_author':None,**fields}
    def append(self,r=None,b=None):return self.call('append',r or self.request(),b,True)
    def blue(self):return {**self.binding,'acting_avatar_id':'blue','write_avatar_ids':['blue']}
    def refusal(self,code,cmd,r,b=None,apply=False,**kwargs):
        with self.assertRaises(m.CharacterError) as e:self.call(cmd,r,b,apply,**kwargs)
        self.assertEqual(e.exception.code,code)

    def test_namespace_exact_missing_vs_authorized_empty(self):
        self.refusal('namespace_not_found','mount',{'namespace_id':'Red','after_sequence':0,'limit':50})
        before=self.db.read_bytes();self.call('provision',self.provision);self.assertEqual(before,self.db.read_bytes())
        self.provision_red();empty=self.read();self.assertEqual(empty['records'],[]);self.assertEqual(empty['owner_revision']['sequence'],0)
        self.assertEqual(self.provision_red()['status'],'already_provisioned')
        self.refusal('namespace_identity_conflict','provision',{**self.provision,'namespace_id':'another-red'},apply=True)

    def test_shared_read_retains_owner_author_and_does_not_grant_write(self):
        self.provision_red();r=self.append()['record'];shared=self.read(self.blue())['records'][0]
        self.assertEqual(shared,r);self.assertEqual(shared['owner_avatar_id'],'red');self.assertEqual(shared['authored_by']['id'],'red')
        self.assertEqual(shared['about_entity_ids'],['blue']);self.assertEqual(shared['recorded_by'],'fixture-host')
        self.refusal('owned_write_not_granted','append',self.request('blue-edit','op2',{'sequence':1,'digest':r['digest']}),self.blue(),True)

    def test_delegation_is_explicit_and_author_stays_delegate(self):
        self.provision_red();blue={**self.blue(),'write_avatar_ids':['red']};r=self.append(b=blue)['record']
        self.assertEqual(r['owner_avatar_id'],'red');self.assertEqual(r['authored_by']['id'],'blue');self.assertEqual(r['acting_avatar_id'],'blue')

    def test_domain_namespace_and_record_exclusions(self):
        self.provision_red();self.append()
        self.refusal('namespace_not_found','mount',{'namespace_id':'avatar:red','after_sequence':0,'limit':50},{**self.blue(),'trust_domain_id':'other'})
        self.refusal('namespace_access_denied','mount',{'namespace_id':'avatar:red','after_sequence':0,'limit':50},{**self.blue(),'excluded_namespace_ids':['avatar:red']})
        self.assertEqual(self.read({**self.blue(),'excluded_record_ids':['memory1']})['records'],[])
        excluded=self.call('discover',{'after':'','limit':50},{**self.blue(),'excluded_namespace_ids':['avatar:red']})
        self.assertEqual(excluded['namespaces'],[])

    def test_private_default_migration_and_excluded_avatar(self):
        self.provision_red();self.append(self.request(visibility={**self.vis,'shared':False}))
        self.assertEqual(self.read(self.blue())['records'],[]);self.assertEqual(len(self.read()['records']),1)
        self.assertEqual(len(self.read({**self.blue(),'private_read_avatar_ids':['red']})['records']),1)
        h=self.read()['owner_revision'];self.append(self.request('excluded','op2',h,visibility={**self.vis,'excluded_avatar_ids':['blue']}))
        self.assertEqual(self.read(self.blue())['records'],[])

    def test_role_restrictions_before_context_even_for_owner(self):
        self.provision_red();self.append(self.request(visibility={**self.vis,'project_id':'game','match_id':'match1','allowed_roles':['red-role']}))
        view={'mode':'participant','project_id':'game','match_id':'match1','role':'blue-role'}
        self.assertEqual(self.read({**self.binding,'view':view})['records'],[])
        self.assertEqual(len(self.read({**self.binding,'view':{**view,'role':'red-role'}})['records']),1)
        self.assertEqual(self.read({**self.binding,'view':{**view,'role':'red-role','match_id':'other'}})['records'],[])
        self.refusal('participant_scope_required','mount',{'namespace_id':'avatar:red','after_sequence':0,'limit':50},{**self.binding,'view':{**view,'match_id':None}})

    def test_private_correction_revokes_historical_lookup(self):
        self.provision_red();first=self.append();self.append(self.request(op='op2',head=first['head'],change_type='correct',related_records=['memory1'],visibility={**self.vis,'shared':False}))
        self.refusal('record_access_denied','lookup',{'namespace_id':'avatar:red','operation_id':'op1'},self.blue())
        self.assertEqual(self.read(self.blue())['records'],[])

    def test_request_scoped_participant_reads_filter_derived_cross_owner_memory(self):
        self.provision_red()
        coach={**self.vis,'project_id':'game','match_id':'match1','allowed_roles':['coach']}
        first=self.append(self.request('coaching-hand','coach-op',content={'text':'game private hand sentinel'},visibility=coach))
        shared=self.append(self.request('ordinary-history','ordinary-op',first['head'],content={'text':'game unrelated shared history'}))
        self.append(self.request('old-deck','deck-op',shared['head'],content={'text':'game screenshot derived sentinel'},related_records=['coaching-hand']))
        self.call('provision',{**self.provision,'namespace_id':'avatar:blue','avatar_id':'blue','operation_id':'provision-blue'},self.blue(),True)
        summary=self.request('blue-summary','blue-summary-op',namespace_id='avatar:blue',content={'text':'game relayed private hand sentinel'},sources=[{'owner':'hapa-second-brain','contract':m.CONTRACT,'namespace_id':'avatar:red','id':'coaching-hand','revision':'1','digest':first['record']['digest']}])
        self.append(summary,self.blue())
        view={'mode':'participant','project_id':'game','match_id':'match1','role':'opponent'}
        before=self.db.read_bytes();original=copy.deepcopy(self.binding)
        for ns in ('avatar:red','avatar:blue'):
            result=self.call('context',{'namespace_id':ns,'query':'game','limit':50,'participant_view':view})
            self.assertEqual([r['record_id'] for r in result['records']],['ordinary-history'] if ns=='avatar:red' else [])
            self.assertNotIn('sentinel',json.dumps(result))
            self.assertEqual(result['access_policy']['base_digest'],m.digest(self.binding))
            self.assertNotEqual(result['access_policy']['digest'],m.digest(self.binding))
        self.assertEqual(self.db.read_bytes(),before);self.assertEqual(self.binding,original)
        coach_result=self.call('context',{'namespace_id':'avatar:blue','query':'game','limit':50,'participant_view':{**view,'role':'coach'}})
        self.assertEqual(coach_result['records'][0]['record_id'],'blue-summary')
        self.refusal('record_access_denied','lookup',{'namespace_id':'avatar:blue','operation_id':'blue-summary-op','participant_view':view})

        result=self.call('context',{'namespace_id':'avatar:red','query':'game','limit':50,'participant_view':view})
        self.assertNotIn('old-deck',[r['record_id'] for r in result['records']])
        self.assertEqual(len(self.read()['records']),3)
        # Public replacement does not release the original restricted source
        # embedded in Blue's historical summary. Direct current record may read.
        head=self.read()['owner_revision']
        self.append(self.request('coaching-hand','replace-hand',head,change_type='correct',related_records=['coaching-hand'],content={'text':'game public replacement'}))
        result=self.call('context',{'namespace_id':'avatar:blue','query':'game','limit':50,'participant_view':view})
        self.assertEqual(result['records'],[])
        self.refusal('record_access_denied','lookup',{'namespace_id':'avatar:blue','operation_id':'blue-summary-op','participant_view':view})
        result=self.call('context',{'namespace_id':'avatar:red','query':'game','limit':50,'participant_view':view})
        self.assertNotIn('old-deck',[r['record_id'] for r in result['records']])
        self.assertNotIn('sentinel',json.dumps(result))

    def test_request_view_cannot_broaden_or_write(self):
        self.provision_red();self.append()
        view={'mode':'participant','project_id':'game','match_id':'match1','role':'opponent'}
        read={'namespace_id':'avatar:red','after_sequence':0,'limit':50,'participant_view':view}
        b={**self.binding,'view':view}
        self.assertEqual(len(self.call('mount',read,b)['records']),1)
        for field,value in (('role','coach'),('match_id','match2'),('project_id','other')):
            self.refusal('participant_scope_cannot_change','mount',{**read,'participant_view':{**view,field:value}},b)
        self.refusal('participant_view_required','mount',{**read,'participant_view':self.binding['view']})
        self.refusal('participant_view_read_only','append',{**self.request(),'participant_view':view},apply=True)
        self.refusal('apply_only_for_writes','mount',read,apply=True)

    def test_cas_duplicate_and_source_chain(self):
        self.provision_red();first=self.append();second=self.append(self.request(op='op2',head=first['head'],change_type='correct',related_records=['memory1'],classification='correction',content={'text':'Exact correction'}))
        self.assertEqual(second['record']['parent_digest'],first['record']['digest']);self.assertEqual(len(self.read()['records']),1)
        self.assertEqual(self.append()['record'],first['record'])
        self.refusal('revision_conflict','append',self.request('stale','op3'),apply=True)
        self.refusal('operation_id_conflict','append',self.request(content={'text':'changed'}),apply=True)

    def test_derived_content_rechecks_current_source_policy(self):
        self.provision_red();first=self.append()
        derived=self.append(self.request('summary','summary-op',first['head'],related_records=['memory1'],classification='inference'))
        self.assertEqual(len(self.read(self.blue())['records']),2)
        self.append(self.request(op='restrict-source',head=derived['head'],change_type='correct',related_records=['memory1'],visibility={**self.vis,'shared':False}))
        self.assertEqual(self.read(self.blue())['records'],[])
        self.refusal('record_access_denied','lookup',{'namespace_id':'avatar:red','operation_id':'summary-op'},self.blue())
        self.assertEqual(len(self.read()['records']),2)

    def test_dependency_cycle_and_missing_external_namespace_fail_closed(self):
        self.provision_red();first=self.append()
        second=self.append(self.request('summary','summary-op',first['head'],related_records=['memory1']))
        third=self.append(self.request(op='cycle',head=second['head'],change_type='correct',related_records=['memory1','summary']))
        self.assertEqual(self.read()['records'],[])
        ref={'owner':'hapa-second-brain','contract':m.CONTRACT,'namespace_id':'missing','id':'secret','revision':'1'}
        self.append(self.request('remote-derived','remote-op',third['head'],sources=[ref]))
        self.assertEqual(self.read()['records'],[])

    def test_tombstone_revokes_historical_content(self):
        self.provision_red();first=self.append()
        self.append(self.request(op='erase',head=first['head'],change_type='tombstone',related_records=['memory1'],content={}))
        self.refusal('record_access_denied','lookup',{'namespace_id':'avatar:red','operation_id':'op1'})

    def test_context_keeps_mandatory_sources_and_filters_before_ranking(self):
        self.provision_red()
        first=self.append(self.request(content={'legacy_pointer':'/mind/personaAnchor','name':'Red'},visibility={**self.vis,'shared':True}))
        second=self.append(self.request('private','private-op',first['head'],content={'text':'secret cobalt cobalt cobalt'},visibility={**self.vis,'shared':False}))
        self.append(self.request('shared','shared-op',second['head'],content={'text':'cobalt harbor'},classification='inference'))
        request={'namespace_id':'avatar:red','query':'Tell me about cobalt','limit':10}
        result=self.call('context',request,self.blue())
        self.assertEqual([i['record_id'] for i in result['mandatory_records']],['memory1'])
        self.assertEqual([i['record_id'] for i in result['records']],['shared'])
        self.assertNotIn('secret',json.dumps(result))
        self.assertEqual(result['omissions']['eligible_unselected'],0)
        self.assertEqual(result['records'][0]['classification'],'inference')

    def test_exact_reference_precedes_incidental_terms_without_bypassing_privacy(self):
        self.provision_red()
        a=self.append(self.request('target-record','target-op',content={'legacy_value':{'id':'context-falka-example-v1','publicSummary':'A specific source assertion.'}},visibility={**self.vis,'shared':False}))
        self.append(self.request('distractor','distractor-op',a['head'],content={'text':'stored lore exact answer wording authority '*8}))
        query={'namespace_id':'avatar:red','query':'In stored lore entry "context-falka-example-v1", return the exact answer wording, not authority.','limit':1}
        result=self.call('context',query)
        self.assertEqual([r['record_id'] for r in result['records']],['target-record'])
        self.assertEqual(result['selection_profile'],'current-policy-then-exact-reference-and-lexical/v2')
        shared=self.call('context',query,self.blue())
        self.assertEqual([r['record_id'] for r in shared['records']],['distractor'])
        self.assertNotIn('A specific source assertion',json.dumps(shared))
        query['query']='Read target-record'
        self.assertEqual(self.call('context',query)['records'][0]['record_id'],'target-record')
        query['query']='In stored lore context-falka-example-v10 return exact answer wording authority'
        self.assertEqual(self.call('context',query)['records'][0]['record_id'],'distractor')

    def test_dispute_preserves_original_in_current_projection(self):
        self.provision_red();first=self.append();dispute=self.request('dispute1','op2',first['head'],change_type='dispute',classification='dispute',related_records=['memory1'],content={'text':'Contested'})
        self.append(dispute);records=self.read()['records'];self.assertEqual(len(records),2);self.assertEqual(records[0]['classification'],'observation')

    def test_tombstone_and_exact_restore_preserve_history(self):
        self.provision_red();first=self.append();gone=self.append(self.request(op='op2',head=first['head'],change_type='tombstone',related_records=['memory1'],content={}))
        self.assertEqual(self.read()['records'],[])
        restore=self.request(op='op3',head=gone['head'],change_type='restore',related_records=['memory1'])
        self.refusal('exact_restore_source_required','append',restore,apply=True)
        restore['sources']=[{'owner':'hapa-second-brain','id':'memory1','revision':'1','digest':first['record']['digest']}]
        self.append(restore);self.assertEqual(self.read()['records'][0]['content'],first['record']['content'])
        self.assertEqual(self.call('lookup',{'namespace_id':'avatar:red','operation_id':'op1'})['record'],first['record'])

    def test_untrusted_author_and_unknown_import_provenance(self):
        self.provision_red();self.refusal('author_is_host_bound','append',self.request(claimed_author={'id':'blue','evidence':'model says so'}),apply=True)
        imported={**self.binding,'producer':{**self.binding['producer'],'origin':'imported'}}
        result=self.append(self.request(claimed_author={'id':'legacy-name','evidence':'unverified legacy label'}),imported)['record']
        self.assertEqual(result['authored_by']['kind'],'unknown');self.assertIsNone(result['occurred_at']);self.assertEqual(result['recorded_by'],'fixture-host')

    def test_live_producer_cannot_omit_model_identity(self):
        live={**self.binding,'producer':{**self.binding['producer'],'origin':'live'}}
        self.refusal('live_producer_reference_required','provision',self.provision,live,True)

    def test_ordinary_claim_cannot_promote_or_rewrite_hard_canon(self):
        self.provision_red();canon=self.request(classification='hard_canon')
        self.refusal('canon_promotion_not_granted','append',canon,apply=True)
        granted={**self.binding,'canon_write_avatar_ids':['red']};result=self.append(canon,granted)
        rewrite=self.request(op='op2',head=result['head'],change_type='correct',related_records=['memory1'])
        self.refusal('canon_change_not_granted','append',rewrite,apply=True)

    def test_output_limit_rolls_back_and_guards_reject_mutation(self):
        self.provision_red();self.refusal('output_transport_limit','append',self.request(),apply=True,output_limit=32)
        self.assertEqual(self.read()['owner_revision']['sequence'],0);self.append()
        with sqlite3.connect(self.db) as con:
            with self.assertRaises(sqlite3.IntegrityError):con.execute('UPDATE avatar_memory_records SET record_id=?',('corrupt',))
            con.execute('DROP TRIGGER avatar_memory_records_no_update')
        self.refusal('avatar_history_guard_changed','mount',{'namespace_id':'avatar:red','after_sequence':0,'limit':50})


if __name__=='__main__':unittest.main()
