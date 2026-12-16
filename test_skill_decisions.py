"""Synthetic role, evidence and correction tests, independent of a model install."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import skill_decisions as d
from skill_judge import compact,sha
from test_skill_alignment import fake


def resolve(text,a,b=None,notes=()):
    v=fake(1,text=text)
    return d.resolve(v,[{'from':0,'to':len(text),'tags':a}],{'tags':b if b is not None else a},
                     d.direct(text),notes)


class Reconciliation(TestCase):
    def test_implicit_inquiry(self):
        tags,support,*_=resolve("Why does the color of light change how far it bends?",['R2q.physics'])
        self.assertIn('R2q.physics',tags)
        self.assertIn('E1q.physics',tags)
        self.assertIn('inquiry+teaching',[a['support'] for a in support])

    def test_asking_is_not_implementation(self):
        tags,*_=resolve("Can you implement a keyboard shortcut?",['B1d.code'],['B1q.code'])
        self.assertEqual(tags,['B1q.code'])

    def test_report_and_request(self):
        tags,*_=resolve("I built the model. Can you test it?",['B1r.models','V4q.tests'])
        self.assertIn('B1r.models',tags)
        self.assertNotIn('B1d.models',tags)

    def test_direct_review(self):
        tags,*_=resolve("I disagree. The totals are wrong.",['V3q.math'])
        self.assertEqual(tags,['V3d.math'])

    def test_no_action_by_proximity(self):
        tags,*_=resolve('Go on.', ['B2q.code'],['C3c.none'])
        self.assertEqual(tags,['C3c.none'])
        v=fake(1)
        v.input_kind='media'
        self.assertEqual(d.resolve(v,[],None,[])[0],['C1c.none'])

    def test_no_multiplication_by_segment(self):
        parts=[dict(tags=['B2q.code','D3d.code'],**{'from':i,'to':i+10}) for i in (0,10,20)]
        parts[-1]['tags']=['B2q.code','F1q.code']
        tags=d.lead(parts,[])
        self.assertEqual(len(tags),3)
        self.assertEqual(tags.count('B2q.code'),1)

    def test_correction_is_append_only(self):
        v=fake(1)
        def row(**changes):
            d=dict(occurrence=v.ref,revision=v.revision,reviewer='fixture',supersedes=None,
                   reason='actor',tags=['V1q.quality'])
            d.update(changes)
            return dict(id=sha(compact(d)),**d)
        with TemporaryDirectory() as t:
            path=Path(t)/'reviews.jsonl'
            def read(*entries):
                path.write_text('\n'.join(compact(c) for c in entries))
                path.chmod(0o600)
                return d.corrections(path,{v.ref:v})
            first=row()
            self.assertEqual(read(first)[v.ref],first)
            self.assertFalse(read(first,row(supersedes=first['id'],tags=[],reason='withdraw')))
            with self.assertRaisesRegex(ValueError,'forked'):
                read(first,first)
            with self.assertRaisesRegex(ValueError,'stale'):
                read(row(revision='0'*64))
            with self.assertRaisesRegex(ValueError,'digest'):
                read(dict(first,reason='subject'))

    def test_missing_phase_cannot_silently_become_complete(self):
        v=fake(1)
        with self.assertRaisesRegex(ValueError,'both_reads'):
            d.resolve(v,[],{'tags':['C3c.none']},[])

    def test_number_in_cue_cannot_steal_another_rows_action(self):
        from skill_judge import verify_rendered
        labels={1:[('R2','q','physics')],2:[('V1','d','code')]}
        verify_rendered('11 subject = R2q.physics\n2 sees a\nmistake = V1d.code',labels)
        verify_rendered('1 a = b = R2q.physics\n2 sees a mistake = V1d.code\n',labels)
        for text in ('1 cue = R2q.physics\n2 cue = D1q.code',
                     '1 cue = V1d.code\n2 cue = R2q.physics',
                     '1 cue = R2q.physics\n2 cue = V1d.code\n3 invalid = C1c.none'):
            with self.assertRaises(ValueError):
                verify_rendered(text,labels)
