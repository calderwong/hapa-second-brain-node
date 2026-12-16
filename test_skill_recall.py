"""Pin exact context retrieval across a sparse selection and changed sources."""
import contextlib
import sqlite3
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import skill_cli as cli
import skill_recall as recall
from test_skill_inventory import example

class SparseRetrieval(unittest.TestCase):
    def setUp(self):
        self.cfg={'target':Path('.'),'database':None,'registry':None}
        self.rows=[]
        self.answers={}
        for n in range(3):
            row,v=example(n,'Input '+str(n),['R1q.math'],reply='Visible '+str(n))
            self.rows.append(row)
            self.answers[v.ref]=(v.request,v.response)
        self.index=dict(edition='a'*64,rows=self.rows,report={'sources':{'policy':'test'}})
        def guard(target,member,**opts):
            p=patch.object(target,member,**opts)
            obj=p.start()
            self.addCleanup(p.stop)
            return obj
        guard(cli,'ready')
        guard(recall.inv,'approved')
        guard(recall.sr,'gateway',side_effect=lambda _:contextlib.nullcontext(SimpleNamespace(pin='test')))
        self.connect=guard(recall.cs,'ro',side_effect=lambda _:sqlite3.connect(':memory:'))
        self.read=guard(recall,'owner',side_effect=lambda db,g,row,r:(None,None))
        self.pairs=guard(recall,'selected_pairs',side_effect=lambda c,rs,p:((r,None) for r in reversed(rs)))
        guard(recall,'restore',side_effect=lambda row,p,t,a,r:self.answers[row['occurrence']])
        self.ids=[row['id'] for row in self.rows]

    def test_only_requested_rows_and_original_order(self):
        chosen=[self.ids[2],self.ids[0]]
        data=cli.resolve_many(self.cfg,self.index,chosen,replies=True)
        self.assertEqual([v['id'] for v in data['turns']],chosen)
        self.assertEqual(data['turns'][0]['replies'][0]['text'],'Visible 2')
        self.assertEqual(self.connect.call_count,1)
        self.assertEqual(self.read.call_count,2)
        self.pairs.assert_called_once()
        self.assertEqual([r['id'] for r in self.pairs.call_args.args[1]],chosen)
        self.assertNotIn('Visible 1',repr(data))

    def test_single_lookup_matches_group(self):
        one=recall.resolve(self.cfg,self.index,self.rows[0])
        group=cli.resolve_many(self.cfg,self.index,self.ids)
        self.assertEqual(one,group['turns'][0])
        self.assertIsNone(one['replies'])

    def test_mismatch_stops_delivery(self):
        self.answers[self.rows[0]['occurrence']]=self.answers[self.rows[1]['occurrence']]
        with self.assertRaisesRegex(ValueError,'unbound_text_or_reply'):
            cli.resolve_many(self.cfg,self.index,self.ids,replies=True)

    def test_abort_on_missing_message(self):
        self.answers[self.rows[1]['occurrence']]=(None,None)
        with self.assertRaisesRegex(ValueError,'original_revision_unavailable'):
            cli.resolve_many(self.cfg,self.index,self.ids,replies=True)

    def test_coverage_does_not_treat_unfinished_parts_as_full_inputs(self):
        from test_skill_inventory import fixture
        from tempfile import TemporaryDirectory
        doc,ed=fixture()
        ed.pins={}
        ed.scope={'at':'2026-03-01T00:00:00Z'}
        turns=[v for v in ed.items.values() if v.input_kind=='text']
        full={v.ref:[None] for v in turns}
        with TemporaryDirectory() as directory, patch.object(cli.sc,'load',return_value=ed), \
             patch('skill_study.first_plan',return_value=(full,[(None,turns[0])])), \
             patch('skill_study.second_plan',return_value=(full,[])), \
             patch('skill_purpose.plan',return_value=(full,[(turns[1],)])):
            self.cfg['target']=Path(directory)
            m=cli.coverage(self.cfg)
            self.assertEqual((m['text'],m['referenceOnly'],m['allReadings']),(6,1,4))
            self.assertFalse(m['readingsComplete'])
            self.assertEqual(m['next'],'skill_study.py')

    def test_duplicates_rejected_before_opening_sources(self):
        with self.assertRaisesRegex(ValueError,'duplicate_handle_or_alias'):
            cli.resolve_many(self.cfg,self.index,[self.ids[1]]*2)
        self.connect.assert_not_called()
