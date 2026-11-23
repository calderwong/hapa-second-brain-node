import copy
import unittest
import builder_memory as bm
from test_avatar_memory import AvatarMemoryTests


class BuilderMemoryTests(unittest.TestCase):
    def setUp(self):
        self.f=AvatarMemoryTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.f.provision_red()
        self.binding=self.f.binding
        self.base={'namespace_id':'avatar:red','avatar_id':'red'}
        self.seed={'schemaVersion':'hapa.avatar-mind.v1','selfKnowledge':[
            {'id':'one','value':'first','visibility':'shared','classification':'observation'},
            {'id':'two','value':'second','visibility':'private','classification':'hard_canon'}],
            'personaAnchor':{'identityStatement':'Red'},'journal':[]}
        grant={**self.binding,'canon_write_avatar_ids':['red']}
        h={'sequence':0,'digest':None}
        for i,(rid,(p,v)) in enumerate(bm.flatten(self.seed,'red').items()):
            req=self.f.request(rid,'seed'+str(i),h,content={'legacy_pointer':p,'legacy_value':v},
                classification=v.get('classification','fictional_lore') if isinstance(v,dict) else 'fictional_lore')
            h=self.f.append(req,grant)['head']
    def snap(self,b=None):return bm.run('snapshot',self.base,b or self.binding,self.f.db)
    def request(self,mind,op='edit'):
        return {**self.base,'operation_id':op,'expected_revision':self.snap()['owner']['revision'],
                'mind':mind,'occurred_at':'2026-11-23T12:00:00Z'}
    def put(self,r,b=None):return bm.run('replace',r,b or self.binding,self.f.db)
    def test_projection_edit_and_replay(self):
        self.assertEqual(self.snap()['mind'],self.seed)
        updated=copy.deepcopy(self.seed);updated['selfKnowledge'][0]['value']='corrected'
        req=self.request(updated);result=self.put(req)
        self.assertEqual(result['receipt']['changed_records'],1)
        self.assertEqual(self.snap()['mind'],updated)
        self.assertEqual(self.put(req)['receipt'],result['receipt'])
        stale={**req,'operation_id':'stale'}
        with self.assertRaisesRegex(ValueError,'revision_conflict'):self.put(stale)
    def test_reorder_and_delete_keep_ids_and_canon(self):
        updated=copy.deepcopy(self.seed);updated['selfKnowledge'].reverse()
        self.assertEqual(self.put(self.request(updated))['receipt']['changed_records'],0)
        self.assertEqual(self.snap()['mind'],updated)
        updated['selfKnowledge'].pop()
        self.assertEqual(self.put(self.request(updated,'remove'))['receipt']['changed_records'],1)
        self.assertEqual(self.snap()['mind'],updated)
    def test_late_canon_refusal_rolls_back_earlier_append(self):
        before=self.snap();updated=copy.deepcopy(self.seed)
        updated['selfKnowledge'][0]['value']='ordinary change'
        updated['selfKnowledge'][1]['value']='unauthorized canon change'
        with self.assertRaisesRegex(ValueError,'canon_promotion_not_granted'):self.put(self.request(updated))
        self.assertEqual(self.snap(),before)
    def test_tombstone_cannot_be_resurrected_from_stale_builder(self):
        updated=copy.deepcopy(self.seed);updated['selfKnowledge'].pop(0)
        self.put(self.request(updated))
        with self.assertRaisesRegex(ValueError,'explicit_restore_required'):self.put(self.request(self.seed,'restore'))
    def test_partial_views_and_duplicate_ids_refused(self):
        with self.assertRaisesRegex(ValueError,'builder_full_owner_view_required'):self.snap(self.f.blue())
        updated=copy.deepcopy(self.seed);updated['selfKnowledge'].append(updated['selfKnowledge'][0])
        with self.assertRaisesRegex(ValueError,'builder_duplicate_source_identity'):self.put(self.request(updated))
    def test_new_record_and_large_split_value(self):
        updated=copy.deepcopy(self.seed);updated['selfKnowledge'].append({'id':'three','value':'new'})
        updated['large']={'a':'x'*40000,'b':'y'*40000}
        self.put(self.request(updated));self.assertEqual(self.snap()['mind'],updated)
    def test_empty_collection_can_gain_and_lose_entries_without_resurrection(self):
        updated=copy.deepcopy(self.seed);updated['journal']=[{'id':'new-entry','text':'new'}]
        self.put(self.request(updated));self.assertEqual(self.snap()['mind'],updated)
        self.put(self.request(self.seed,'clear'));self.assertEqual(self.snap()['mind'],self.seed)
        with self.assertRaisesRegex(ValueError,'explicit_restore_required'):self.put(self.request(updated,'revive'))


if __name__=='__main__':unittest.main()
