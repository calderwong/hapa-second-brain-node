import json
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
import unittest

import skill_study as st
import skill_mine as m
import skill_readings as sr
import skill_sources as src
from test_skill_alignment import fake


def items(*rows):
    return {r.ref:r for r in rows}


def edition(*rows):
    return SimpleNamespace(items=items(*rows),reading=sr.Reading())


class Passes(unittest.TestCase):
    def test_history_excludes_assistant_and_caps_parts(self):
        x=fake(8,text='note '*5935)
        x.response='assistant-only-marker'
        records=[]
        for part in m.windows(items(x)):
            obj=m.message(part)
            self.assertNotIn(x.response,json.dumps(obj))
            records.extend([r[4] for r in part])
        self.assertEqual(''.join(records),x.request)

    def test_reuse_by_order_and_text_not_time(self):
        a,b,c=fake(1),fake(2),fake(3)
        with TemporaryDirectory() as d:
            target=Path(d)
            place=st.datasets(target)['human']
            place.mkdir(mode=0o700)
            tasks=list(m.tasks(items(a,b,c)))
            predicted={i:[('V1','q','quality')] for i in range(1,4)}
            m.sealed(place,m.receipt(tasks[:1],predicted,{},'test','independent'))
            m.sealed(place,m.receipt(tasks[1:],predicted,{},'test','window'))
            b.clock='2026-01-05T12:30:00.120000Z'
            self.assertEqual(len(st.first_plan(edition(a,b,c),target)[0]),3)
            b.request='Check a different subject.'
            b.digest=src.checksum(b.request)
            done,gaps=st.first_plan(edition(a,b,c),target)
            self.assertEqual(list(done),[a.ref])
            self.assertEqual([g[1].ref for g in gaps],[b.ref,c.ref])
            path=place/'window.json'
            path.write_text(path.read_text().replace('V1q','V2q'))
            with self.assertRaisesRegex(ValueError,'receipt'):
                st.first_plan(edition(a,b,c),target)

    def test_mixed_prompt_is_reopened_without_crossing_branches(self):
        a,b,c=fake(1,text='A'),fake(2,text='B'),fake(3,text='C')
        for v in (a,b,c):
            v.origin='openai_export'
            v.native_thread='thread'
        b.branch_parent=c.branch_parent=a.ref
        with TemporaryDirectory() as d:
            target=Path(d)
            place=st.datasets(target)['human']
            place.mkdir(mode=0o700)
            tasks=list(m.tasks(items(a,b,c)))
            preds={i:[('V1','q','quality')] for i in range(1,4)}
            m.sealed(place,m.receipt(tasks,preds,{},'test','window'))
            done,gaps=st.first_plan(edition(a,b,c),target)
            self.assertEqual(len(done),0)
            self.assertEqual([t[5] for t in gaps],[[],['A'],['A']])
            amended=st.datasets(target)['amended']
            amended.mkdir(mode=0o700)
            for n,group in enumerate(st.first_batches(gaps)):
                self.assertEqual(len(group),1)
                m.sealed(amended,m.receipt(group,preds,{},'test','single'+str(n)))
            self.assertEqual(len(st.first_plan(edition(a,b,c),target)[0]),3)

    def test_ambiguous_neighbor_and_alternative_branch(self):
        a,b,c=fake(8),fake(9),fake(10)
        for v in (a,b,c):
            v.origin='openai_export'
            v.native_thread='thread'
        c.branch_parent=a.ref
        prev=st.source_order(edition(a,b,c))
        self.assertNotIn(b.ref,prev)
        self.assertEqual(prev[c.ref][0],a)
        c.native_thread='different'
        self.assertNotIn(c.ref,st.source_order(edition(a,b,c)))

    def test_annotation_limits(self):
        v=fake(9)
        ed=edition(v)
        ed.reading.notes[v.ref].extend([
            sr.Note('sol','id','abc','related',basis='unit'),
            sr.Note('sol','id2','abc','direct',basis='linked'),
            sr.Note('luna','id3','xyz','fragment',basis='partial'),
        ])
        obj=st.record(v, ed,{})
        self.assertEqual(obj['readings'],[['sol','linked','direct']])
        v.request=None
        v.input_kind='media'
        self.assertEqual(st.human_sources(ed),{})

    def test_cross_lane_receipts_fail_closed(self):
        v=fake(1)
        ed=edition(v)
        with TemporaryDirectory() as d:
            target=Path(d)
            _,gaps=st.second_plan(ed,target)
            folder=st.datasets(target)['related']
            folder.mkdir()
            doc=dict(schema=st.SCHEMA,run=st.context_version(),window='a',
                     rows=[dict(ref=v.ref,digest=v.digest,context=gaps[0][-1],tags=['V1q.quality'])])
            m.sealed(folder,doc)
            self.assertEqual(st.second_plan(ed,target)[1],[])
            v.response='different assistant answer'
            self.assertEqual(len(st.second_plan(ed,target)[1]),1)
            with self.assertRaisesRegex(ValueError,'finish_all'):
                st.aligned(ed,target)


class Recovery(unittest.TestCase):
    def test_grammar_excludes_unconstrained_cues(self):
        from skill_judge import observe_syntax
        class M:
            s=SimpleNamespace(nl=10,eos=[0])
            row=1
            size=2
            pending={None:'x'}
            state='cue'
            def _advance(self,t):
                if self.state=='cue' and t==61:
                    self.state='start'
                elif self.state=='start':
                    self.state='subject'
                elif self.state=='subject' and t==10:
                    self.state='cue'
                    self.row+=1
        m=M()
        labels=observe_syntax(m,lambda a:bytes(a).decode())
        for t in b'likes 4:   = V2d.quality\n2*asks* = R2q.math E3q.math':
            m._advance(t)
        self.assertEqual(labels(),{1:[('V2','d','quality')],2:[('R2','q','math'),('E3','q','math')]})
        m.pending={}
        with self.assertRaisesRegex(ValueError,'incomplete_grammar'):
            labels()
