from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest import TestCase

import skill_focus as focus
import skill_mine as first
import skill_purpose as purpose
from skill_judge import compact, sha
from test_skill_alignment import fake


class SeparateActions(TestCase):
    def test_independent_text_positions(self):
        text='The sum came out as 9.31. Can you explain the difference? Then fix the total.'
        parts=focus.fragments(text)
        self.assertEqual([text[a:b] for a,b in parts],[
            'The sum came out as 9.31.', 'Can you explain the difference?', 'Then fix the total.'])
        self.assertTrue(all(0<=a<b<=len(text) for a,b in parts))
        self.assertTrue(all(x[1]<=y[0] for x,y in zip(parts,parts[1:])))

    def test_abstain_on_pasted_instructions(self):
        for s in ('> Show the result.\n> Then improve the output.',
                  'Assistant: I wrote the program. Test it now.',
                  'One short input.', '```\nPlease build this. Please ship that.\n```'):
            self.assertEqual(focus.fragments(s),[])
        body='The page is incomplete.\n> I did it.\nPlease restore the source.'
        self.assertTrue(all('did it' not in body[a:b] for a,b in focus.fragments(body)))

    def test_span_is_bounded_and_separate(self):
        text=' '.join(['This needs one edit.']*17)
        self.assertLessEqual(len(focus.fragments(text)),focus.MAX_SPANS)
        self.assertFalse(focus.fragments('This is too long. '*600))
        v=fake(1,text=text)
        cases=list(focus.units(v))
        self.assertTrue(cases)
        for rows in focus.batches(cases):
            self.assertEqual(len(rows),1)
        self.assertEqual(len(cases),len({c[2] for c in cases}))

    def test_edition_requires_same_spans(self):
        v=fake(1,text='The left callout overlaps. Could you move it?')
        ed=SimpleNamespace(items={v.ref:v})
        with tempfile.TemporaryDirectory() as p:
            root=Path(p)
            path=focus.folder(root)
            path.mkdir()
            self.assertNotEqual(path,purpose.folder(root))
            self.assertEqual(len(purpose.plan(ed,root,spans=True)[1]),2)
            with self.assertRaisesRegex(ValueError,'finish_sentence'):
                purpose.aligned(ed,root,spans=True)
            for v,row,bound,a,b in focus.cases(ed):
                doc=dict(schema=focus.SCHEMA,run=focus.version(),
                        window=sha(compact([bound,a,b])),rows=[dict(ref=v.ref,context=bound,
                        a=a,b=b,body=sha(v.request[a:b]),digest=v.digest,labels=['V3d'] if not a else ['B2q'])])
                first.sealed(path,doc)
            rows=purpose.aligned(ed,root,spans=True)[v.ref]
            self.assertEqual([r['labels'] for r in rows],[['V3d'],['B2q']])
            self.assertEqual(purpose.load(purpose.folder(root)),{})
            v.request=v.request.replace('overlaps','vanished')
            with self.assertRaisesRegex(ValueError,'finish_sentence'):
                purpose.aligned(ed,root,spans=True)

class SupportLinks(TestCase):
    def resolve(self,words,first,second,verbs,clause_labels,change=None):
        import skill_decisions as rules
        import skill_evidence as evidence
        v=fake(1,text=words)
        pieces=[dict(a=a,b=b,body=sha(v.request[a:b]),digest=v.digest,labels=lbl)
                for (_,_,_,a,b),lbl in zip(focus.units(v),clause_labels,strict=True)]
        if change:
            pieces[0].update(change)
        return evidence.reconcile(v,[dict(tags=first,**{'from':0,'to':len(words)})],
                 dict(tags=second),rules.direct(words),(),None,
                 [dict(a=0,b=len(words),labels=verbs)],statements=pieces)[:2]

    def test_different_clauses_can_support_different_intents(self):
        msg='The chart is still missing. Please explain how the axes work.'
        tags,basis=self.resolve(msg,['V3d.math'],['E1q.math'],['V3d','E1q'],[['V3d'],['E1q']])
        self.assertIn('E1q.math',tags)
        self.assertIn('V3d.math',tags)
        for family,word in [('E','axes'),('V','chart')]:
            which=next(i for i,t in enumerate(tags) if t.startswith(family))
            a,b=basis[which]['unit']
            self.assertIn(word,msg[a:b])

    def test_same_focus_and_full_read_is_one_invocation(self):
        tags,basis=self.resolve('Please check the total. Then check the date.',
                ['V1q.math'],['V1q.math'],['V1q'],[['V1q'],['V1q']])
        self.assertEqual(tags,['V1q.math'])
        self.assertEqual(len(basis),1)

    def test_focus_cannot_invent_output_or_performed_review(self):
        tags,basis=self.resolve('Can you check the total? Then build the table.',
                ['V1q.math'],['B1q.math'],['V1q','B1q'],[['V1d'],['B1d']])
        self.assertEqual({t[:3] for t in tags},{'V1q','B1q'})
        self.assertTrue(all('unit' not in x for x in basis))

    def test_require_exact_span_and_input(self):
        for edits in [dict(digest='bad'),dict(body='bad'),dict(b=999999),dict(a=-6)]:
            with self.assertRaisesRegex(ValueError,'statement_source_mismatch'):
                self.resolve('Could you check the sum? Then check the date.',
                    ['V1q.math'],['V1q.math'],['V1q'],[['V1q'],['V1q']],edits)
