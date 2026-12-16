"""Verify that following a human input never substitutes an adjacent sibling."""
import unittest

import skill_inventory as inv
import skill_find as find
import skill_paths as paths
import skill_projection as view
from test_skill_inventory import example,fixture


def graph():
    doc,ed=fixture()
    samples=[example(i,'Typed text',tags) for i,tags in enumerate([
        ['R2q.physics','E1q.physics'],['V1d.physics'],['V1q.math'],
        ['B2q.math'],['B3q.physics'],['B1r.physics']],1)]
    rows=[x[0] for x in samples]
    source={x[1].ref:x[1] for x in samples}
    for i,parent in enumerate([None,1,1,3,2,5]):
        if parent:
            entry=rows[parent-1]['occurrence']
            source[rows[i]['occurrence']].branch_parent=entry
            rows[i]['previous']=[entry,'native-parent']
        rows[i]['conversationLength']=len(rows)
        rows[i]['actorWindows']=['dummy']
    ed.items=source
    doc['rows']=sorted(rows,key=lambda r:r['id'])
    doc['report']=inv.evidence(doc['rows'],{},ed,dict(roles='dummy'))
    return doc,rows,ed


class Following(unittest.TestCase):
    def test_shared_input_and_later_action_are_separate(self):
        doc,rows,_=graph()
        rows[0]['tags'][1]='E1d.math'
        query=dict(family='research',role='asked',topic='physics',also='explain')
        x=find.lookup(doc,**query)
        self.assertEqual((x['total'],x['hits'][0]['id']),(1,rows[0]['id']))
        self.assertEqual(find.lookup(doc,**query,then='build',same_subject=True)['total'],1)
        self.assertEqual(find.lookup(doc,family='research',also='build')['total'],0)
        self.assertEqual(find.lookup(doc,family='research',role='demonstrated',also='explain')['total'],0)
        self.assertEqual(find.lookup(doc,family='research',topic='math',also='explain')['total'],0)
        for invalid in (dict(also='review'),dict(family='review',also='review')):
            with self.assertRaisesRegex(ValueError,'distinct_activity_required'):
                find.lookup(doc,**invalid)

    def test_native_parent_beats_neighbor(self):
        doc,rows,ed=graph()
        by_source=paths.links(ed)
        self.assertEqual(by_source[rows[4]['occurrence']],tuple(rows[4]['previous']))
        self.assertEqual(find.lookup(doc,family='review',topic='math',then='build',
                         same_subject=True)['hits'][0]['following']['id'],rows[3]['id'])
        self.assertEqual(find.lookup(doc,family='review',topic='physics',then='build',
                         same_subject=True)['hits'][0]['following']['id'],rows[4]['id'])
        self.assertEqual(find.lookup(doc,family='review',then='review')['total'],0)

    def test_matching_is_for_one_selected_activity(self):
        doc,rows,ed=graph()
        rows[0]['tags'][1]='E1q.image'
        self.assertEqual(find.lookup(doc,family='explain',then='build')['total'],1)
        self.assertEqual(find.lookup(doc,family='explain',then='build',same_subject=True)['total'],0)
        with self.assertRaisesRegex(ValueError,'missing_next_activity'):
            find.lookup(doc,same_subject=True)
        with self.assertRaisesRegex(ValueError,'unknown_next_activity'):
            find.lookup(doc,then='unresolved')

    def test_branch_fanout_counts_a_start_once(self):
        doc,rows,ed=graph()
        a=view.export(doc)
        r=a['actions']['research']['followedBy']
        self.assertEqual(r['all'],r['q'])
        self.assertEqual(r['q']['activities']['build'],dict(inputs=1,sameSubject=1,conversations=1))
        self.assertEqual(r['q']['withNext'],1)
        self.assertFalse(r['d']['activities'])
        self.assertEqual(a['actions']['review']['followedBy']['all']['activities']['build']['inputs'],2)
        self.assertNotIn(rows[0]['id'],inv.compact(a))
        self.assertNotIn(rows[1]['occurrence'],inv.compact(a))

    def test_dangling_foreign_and_loop_links_fail(self):
        for bad in ('missing','loop','origin','session'):
            doc,rows,ed=graph()
            if bad=='missing':
                rows[3]['previous'][0]='invalid'
            elif bad=='loop':
                rows[0]['previous']=[rows[3]['occurrence'],'native-order']
            elif bad=='origin':
                rows[5]['previous'][1]='inferred'
            else:
                rows[2]['nativeThread']='different'
            with self.assertRaisesRegex(ValueError,'invalid_input_path'):
                paths.downstream(rows)

    def test_sixth_followup_excluded(self):
        doc,rows,ed=graph()
        rows.append(example(7,'Last one',['G2q.physics'])[0])
        for i in range(1,len(rows)):
            rows[i]['previous']=[rows[i-1]['occurrence'],'native-order']
        doc['rows']=rows
        self.assertEqual(find.lookup(doc,family='research',then='generate')['total'],0)
        self.assertEqual(find.lookup(doc,family='review',then='generate')['total'],2)
        rows[0]['previous']=[rows[-1]['occurrence'],'native-order']
        with self.assertRaisesRegex(ValueError,'invalid_input_path'):
            paths.downstream(rows)

    def test_role_read_required_for_every_input(self):
        doc,rows,ed=graph()
        rows[1].pop('actorWindows')
        with self.assertRaisesRegex(ValueError,'wrong_role_coverage'):
            inv.validate(doc)

    def test_unproved_parent_not_replaced_by_sibling(self):
        doc,rows,ed=graph()
        last=ed.items[rows[-1]['occurrence']]
        last.origin='openai_export'
        last.branch_parent=None
        self.assertNotIn(last.ref,paths.links(ed))
        # A visible response added from a secondary reader does not supply
        # a parent for an unplaced or root input in the original source.
        for v in ed.items.values():
            v.platform='chatgpt'
            v.origin='connector_interval'
            v.time_basis='source'
            v.branch_parent=None
        self.assertFalse(paths.links(ed))
