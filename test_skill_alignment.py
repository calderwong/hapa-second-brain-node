"""No network, model, user archive or owner files."""
from collections import Counter
import unittest

import skill_alignment as a
import skill_ids as ids
import skill_sources as s
import contribution_report as report
import contribution_sources as cs
from skill_judge import parse,parse_tag
from skill_mine import segments, windows, verify_row


def fake(n, when='2026-01-05T14:30:00+02:00', models=('gpt-6.1-sol',), text='Inspect this change.'):
    return s.Item(s.key('codex','example',str(n)),'codex','example',when,
                  'fixture',None,None,True,s.checksum(text),s.checksum('Example'),
                  request=text,response='Example',input_stamp=when,input_id=str(n),
                  models=models, prompt_order=n, actor_label='OpenAI Codex',
                  time_basis='source' if when else 'undated',source_order=n)


class Chronology(unittest.TestCase):
    def test_time_and_role(self):
        v=fake(0)
        self.assertTrue(ids.handle(v).startswith('20260105T123000.000000Z-SOL-G61-CX-'))
        self.assertEqual(ids.parts(v)[2],'recorded-model-family')
        v.agent='Loom'
        self.assertEqual(ids.parts(v),('LOM','G61','explicit-agent'))
        v.agent=None
        v.paired=False
        self.assertEqual(ids.parts(v),('NA','NA','no-linked-text'))

    def test_user_message_profile_does_not_become_a_reply(self):
        v=fake(0)
        v.platform='chatgpt'
        v.paired=False
        v.actor_label='OpenAI ChatGPT'
        msg=cs.Message('0',v.input_stamp,v.request,'synthetic','bidi')
        a.input_model(v,msg,'connector_interval','one')
        self.assertEqual(ids.parts(v),('NA','NA','no-linked-text'))
        before=v.revision
        a.input_model(v,msg,'openai_export','two')
        self.assertNotEqual(before,v.revision)
        self.assertEqual(ids.parts(v),('GPT','BIDI','input-message-product'))
        loc=ids.locator(v)
        self.assertEqual(ids.input_profiles(loc),['bidi'])
        self.assertEqual(ids.legend([loc])['model']['BIDI'],'bidi')
        self.assertFalse(loc['paired'])
        v.paired=True
        self.assertEqual(ids.parts(v),('SOL','G61','recorded-model-family'))
        msg.key='wrong'
        with self.assertRaisesRegex(ValueError,'unexpected_input_profile'):
            a.input_model(v,msg,'openai_export','two')

    def test_clock_authority(self):
        v=fake(1)
        d=Counter()
        a.time_observation(v,cs.Message('1','2026-01-05T12:30:00.010200Z','text',''), 'test', d)
        first=ids.handle(v)
        self.assertIn('.010200Z-',first)
        wrong=cs.Message('1','2026-01-06T12:30:00Z','text','')
        a.time_observation(v,wrong,'test',d)
        self.assertEqual(ids.handle(v),first)
        self.assertEqual(d['clockConflicts'],1)
        self.assertEqual(d['restoredFractions'],1)
        wild=fake(5,'2026-02-02T14:00:00')
        self.assertTrue(ids.handle(wild).startswith(f'UNDATED.{wild.conversation[:8]}.000000005-'))
        self.assertLess(ids.handle(wild), ids.handle(fake(12, None)))
        wild.source_order=None
        self.assertTrue(ids.handle(wild).startswith('UNDATED-'))
        self.assertEqual(report.source_time(type('A',(),{'precise_clocks':True})(),1001001001001),
                         '2001-09-20T15:50:01.001000+00:00')
        self.assertEqual(report.source_time(None,1001001001001),report.timestamp(1001001001001))

    def test_lexical_utc_and_undated_order(self):
        times=['2026-01-01T00:00:00+02:00','2025-12-31T22:00:00.001Z',
               '2025-12-31T16:00:00-07:00',None]
        rows=[fake(i, t) for i,t in enumerate(times)]
        self.assertEqual(sorted(map(ids.handle,rows)),list(map(ids.handle,rows)))
        self.assertEqual([v.input_id for v in list(ids.by_source({v.ref:v for v in reversed(rows)}))[0][1]],
                         ['0','1','2','3'])
        self.assertNotEqual(ids.handle(fake(2)),ids.handle(fake(1)))
        ranged=fake(2)
        ranged.time_basis='interval'
        self.assertIn('Z~-SOL-',ids.handle(ranged))
        other=fake(2)
        other.ref=fake(1).ref[:24]+'0'*40
        with self.assertRaisesRegex(ValueError,'collision'):
            ids.lookup({'1':fake(1),'2':other})

    def test_revised_handle_keeps_alias_for_exact_input(self):
        v=fake(2)
        prior=ids.locator(v)
        v.clock='2026-01-05T12:30:00.001000Z'
        v.models=('gpt-6.3-astra',)
        loc=ids.locator(v)
        self.assertEqual(ids.alias_table([loc],[prior]),{v.ref:[prior['id']]})
        self.assertEqual(ids.alias_table([],[prior]),{})
        with self.assertRaisesRegex(ValueError,'changed_input'):
            ids.alias_table([loc],[dict(prior,inputDigest='other')])
        with self.assertRaisesRegex(ValueError,'alias'):
            ids.alias_table([loc],[dict(prior,aliases=[ids.handle(fake(5))])])

    def test_agent_vs_host_and_mixed_models(self):
        self.assertEqual(ids.parts(fake(4,models=('gpt-6.3-astra',)))[0],'AST')
        self.assertEqual(ids.parts(fake(4,models=('gpt-6.3-astra','gpt-6.1-sol')))[:2],('MIX','MIX'))
        self.assertEqual(ids.parts(fake(4,models=(None,'gpt-6.1-sol')))[:2],('CDX','PART'))
        self.assertEqual(ids.parts(fake(4,models=('gpt-5.5',)))[:2],('CDX','G55'))
        self.assertEqual(ids.model_code('GPT-5-6-thinking'),'G56T')
        self.assertEqual(ids.model_code('GPT-5 / GPT-4'),'SET')
        self.assertEqual(ids.model_code('research'),'RSCH')

    def test_long_input_and_repeated_words(self):
        text='Data. '*6321
        v=fake(9,text=text)
        parts=list(segments(v))
        self.assertEqual(text,''.join(text[i:j] for i,j in parts))
        self.assertEqual(len(list(windows({'v':v}))),len(parts))

    def test_language_contract(self):
        self.assertEqual(parse_tag('E3q.math'),('E3','q','math'))
        for tag in ('B3c.code','X0q.none','P9q.unknown','K3q.code','V2r.unlisted'):
            with self.assertRaises(ValueError):
                parse_tag(tag)
        for row in ([],['R2q.math','R3q.math'],['C4c.none','G2q.image']):
            with self.assertRaises(ValueError):
                verify_row({'tags':row})
        records, errors=parse('1 asks to learn = R2q.math E3q.math\n2 C2c.none',[1,2,3])
        self.assertEqual([1,2],list(records))
        self.assertEqual(errors['missing'],1)
