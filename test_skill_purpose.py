"""Deterministic contracts for human-only actor classification."""
from types import SimpleNamespace
from unittest import TestCase
from pathlib import Path
from tempfile import TemporaryDirectory

import skill_intent as intent
import skill_purpose as purpose
import skill_mine as first
import skill_sources as src
from test_skill_alignment import fake


class Alphabet:
    eos_token_ids=[0]
    def encode(self,s,add_special_tokens):
        # Approximate separate leading-space words with shared prefixes.
        return [ord(c) for c in s.replace(' |','|')]


class IntentTests(TestCase):
    def test_separate_perspectives_and_order(self):
        rows=intent.parse('1 Did: critique require | Wants: modify | Reports: none\n'
                 '2 Did: none | Wants: learn teach | Reports: solve',2)
        self.assertEqual(rows,[['V2d','D3d','B2q'],['R2q','E3q','A2r']])

    def test_unjustified_output_rejected(self):
        for t in ('2 Did: none | Wants: learn | Reports: none',
                  '1 Did: none | Wants: lookup | Reports: none',
                  '1 Did: none learn | Wants: none | Reports: none',
                  '1 Did: learn learn | Wants: none | Reports: none',
                  '1 Did: none | Wants: learn | Reports:'):
            with self.assertRaises(ValueError):
                intent.parse(t,1)

    def test_constrained_fields(self):
        lex=intent.Lexicon(Alphabet(),None)
        form=intent.Form(lex,2)
        text='1 Did: choose require | Wants: reconcile | Reports: none\n2 Did: none | Wants: solve | Reports: check'
        for token in lex.encode(text):
            self.assertIn(token,form.options())
            form.take(token)
        self.assertIn(0,form.options())
        form.take(0)
        self.assertEqual(form.resolved,[['choose','require'],['reconcile'],['none'],['none'],['solve'],['check']])

    def test_entire_input_preserved_and_no_response_leak(self):
        v=fake(1,text='x'*33000)
        w=fake(2,text='y')
        v.native_thread=w.native_thread='sample'
        v.response='never in the prompt'
        ed=SimpleNamespace(items={v.ref:v,w.ref:w})
        cases=list(purpose.cases(ed))
        self.assertEqual(''.join(case[1]['current'] for case in cases if case[0]==v),v.request)
        self.assertFalse(any('never' in str(x[1]) for x in cases))
        self.assertEqual([x[1] for x in cases if x[0]==w][0]['earlier'][:5],'xxxxx')
        self.assertTrue(all(len(chunk)<=purpose.WIDTH for chunk in purpose.batches(cases)))

    def test_receipt_freshness(self):
        v=fake(1,text='x')
        ed=SimpleNamespace(items={v.ref:v})
        with TemporaryDirectory() as d:
            root=Path(d)
            folder=purpose.folder(root)
            folder.mkdir()
            done,gap=purpose.plan(ed,root)
            self.assertFalse(done)
            row=dict(ref=v.ref,digest=v.digest,context=gap[0][2],a=0,b=1,
                     body=purpose.sha(v.request),labels=[])
            first.sealed(folder,dict(window='proof',run=intent.version(),
                         schema=intent.SCHEMA,rows=[row]))
            self.assertIn(v.ref,purpose.aligned(ed,root))
            v.request='new'
            v.digest=src.checksum(v.request)
            with self.assertRaises(ValueError):
                purpose.aligned(ed,root)

    def test_only_explicit_parent_source(self):
        p=fake(1,text='alpha')
        later=fake(2,text='beta')
        later.origin='openai_export'
        p.native_thread=later.native_thread='case'
        ed=SimpleNamespace(items={p.ref:p,later.ref:later})
        before=next(x for x in purpose.cases(ed) if x[0]==later)
        self.assertNotIn('earlier',before[1])
        later.branch_parent=p.ref
        after=next(x for x in purpose.cases(ed) if x[0]==later)
        self.assertEqual(after[1]['earlier'],'alpha')
        self.assertNotEqual(after[2],before[2])

    def test_decoder_terminal_prefetch_and_rendered_text_must_agree(self):
        import time
        lex=intent.Lexicon(Alphabet(),None)
        rendered='1 Did: none | Wants: learn compare | Reports: none'
        mx=SimpleNamespace(reset_peak_memory=lambda:None,synchronize=lambda:None,get_peak_memory=lambda:0)
        def simulate(prefetched,out):
            def stream(*args,logits_processors,**kwargs):
                processor=logits_processors[0]
                tokens=lex.encode(rendered)
                for t in [*tokens,*([0] if prefetched else [])]:
                    processor.take(t)
                yield SimpleNamespace(finish_reason='stop',text=out,generation_tokens=len(tokens))
            engine=SimpleNamespace(model=None,tok=None,mx=mx,stream=stream)
            return intent.classify(engine,lex,[1],1,time.monotonic()+120)[0]
        for prefetch in (False,True):
            self.assertEqual(simulate(prefetch,rendered),[['R2q','R3q']])
            with self.assertRaisesRegex(ValueError,'tokens_and_rendered'):
                simulate(prefetch,rendered.replace('learn','implement'))

class DenseInput(TestCase):
    def test_exact_boundaries_resume_and_prior_full_read(self):
        v=fake(1,text=('💡台灣. Model note.\n'*770))
        ed=SimpleNamespace(items={v.ref:v})
        original=list(purpose.cases(ed))
        cells=list(purpose.resume(original,{}))
        self.assertGreater(len(cells),len(original))
        self.assertEqual(''.join(r['current'] for _,r,*_ in cells),v.request)
        for v,row,pin,a,b in cells:
            self.assertEqual(v.request[a:b],row['current'])
            self.assertLessEqual(len(purpose.inert(purpose.compact(row)).encode()),7200)
        sealed={(v.ref,pin):True for v,_,pin,*_ in original}
        self.assertEqual(list(purpose.resume(original,sealed)),original)
        partial={(v.ref,cells[0][2]):True}
        self.assertEqual(list(purpose.resume(original,partial)),cells)
