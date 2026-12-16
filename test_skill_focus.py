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
