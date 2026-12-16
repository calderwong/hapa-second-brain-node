"""No real transcripts, active apps or private files."""
from collections import Counter
from copy import deepcopy
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest import TestCase

import contribution_sources as native
import skill_runs as runs
import skill_recall as recall
import skill_sources as source
import skill_ids as ids
from test_skill_alignment import fake


def task(key, root=None):
    return 'event_msg',dict(type='task_started',turn_id=key,root_turn_id=root)


def message(body, who='assistant', phase='final_answer'):
    return 'response_item',dict(type='message',role=who,phase=phase,
                               content=[dict(type='text',text=body)])


def setup(rows):
    watcher=runs.Markers()
    events=((i,None,k,p) for i,(k,p) in enumerate(rows,1))
    pairs=native.codex_pairs(watcher.watch(events),'user',Counter())
    return watcher,pairs


def material(pair):
    v=fake(pair.user.line,text=pair.user.body)
    bodies=[m.body for m in pair.replies]
    v.response='\n'.join(bodies)
    v.reply_parts=tuple((str(m.line),source.checksum(m.body),len(m.body)) for m in pair.replies)
    v.reply_digest=source.checksum(v.response)
    v.reply_phases=''.join('F' if m.phase=='final_answer' else 'C' for m in pair.replies)
    v.models=('gpt-6.1-sol',)+('gpt-6-astra',)*(len(bodies)-1)
    return v


class NativeRunTests(TestCase):
    def test_profile_without_a_reply_is_distinct_from_execution(self):
        context=lambda run,name:('turn_context',dict(turn_id=run,model=name))
        w,p=setup([task('A'),context('A','gpt-6.1-sol'),message('one','user'),
                   task('B'),message('two','user'),task('C'),message('three','user'),
                   context('C','gpt-6-astra'),context('C','gpt-6.1-sol')])
        expected=[('SOL','G61','input-run-family'),('NA','NA','no-linked-text'),
                  ('MIX','MIX','multiple-input-profiles')]
        for pair,want in zip(p,expected,strict=True):
            v=material(pair)
            v.paired=False
            runs.bind(v,w.table(p)[str(pair.user.line)],Counter())
            self.assertEqual(ids.parts(v),want)
            self.assertFalse(ids.locator(v)['paired'])
        v=material(p[0])
        v.models=('gpt-6-astra',)
        v.run_window=w.window(p[0])
        self.assertEqual(ids.parts(v)[0],'AST')

    def test_follow_up_requires_a_direct_root_link(self):
        w,p=setup([task('A'),message('scope','user'),message('one'),
                   ('event_msg',dict(type='task_complete',turn_id='A')),
                   task('B'),message('two'),task('C','A'),message('three'),
                   task('D','B'),message('four')])
        v=material(p[0])
        runs.bind(v,w.table(p)['2'],Counter())
        self.assertEqual(v.response,'one\nthree')
        self.assertTrue(v.complete)
        self.assertEqual(v.run_window['archiveCount'],4)
        r=ids.locator(v)
        r.update(replyCount=2,responseHash=native.digest(v.response))
        self.assertEqual(runs.select(r,['one','two','three','four']),v.response)
        self.assertIsNone(runs.select(r,['one','two','five','four']))
        self.assertEqual([m['runRelation'] for m in recall.response(r,v.response)],['same','child'])
        self.assertEqual([m['nativeTurn'] for m in recall.response(r,v.response)],['A','C'])
        self.assertNotIn('four',str(w.table(p)))

    def test_steering_does_not_repeat_an_earlier_answer(self):
        w,p=setup([task('A'),message('scope','user'),message('one',phase='commentary'),
                   message('second','user'),message('two'),task('B'),message('three')])
        self.assertEqual(len(p),2)
        one,two=map(material,p)
        for v in (one,two):
            runs.bind(v,w.table(p)[v.input_id],Counter())
        self.assertEqual(one.run_window['turn'],two.run_window['turn'])
        self.assertNotEqual(ids.handle(one),ids.handle(two))
        self.assertEqual((one.response,two.response),('one','two'))
        self.assertEqual(ids.parts(two)[1],'G61')

    def test_missing_reply_cannot_borrow_later_run(self):
        w,p=setup([task('A'),message('scope','user'),('event_msg',dict(type='turn_aborted')),
                   task('B'),message('two')])
        v=material(p[0])
        runs.bind(v,w.table(p)['2'],Counter())
        self.assertFalse(v.paired)
        self.assertEqual(v.owner_reply_state,'later-run-only')
        self.assertEqual(ids.parts(v)[:2],('NA','NA'))

    def test_no_marker_is_a_recorded_interval_only(self):
        w,p=setup([message('scope','user'),message('one')])
        v=material(p[0])
        runs.bind(v,w.table(p)['1'],Counter())
        self.assertEqual(v.run_window['groups'],[[1,None,None,'interval']])
        self.assertIsNone(v.run_window['turn'])

    def test_input_and_reply_membership_fail_closed(self):
        w,p=setup([task('A'),message('scope','user'),message('one')])
        for field in ('input','parts','joined','count'):
            r=deepcopy(w.table(p)['2'])
            r[field]='changed'
            with self.assertRaises(ValueError):
                runs.bind(material(p[0]),r,Counter())
        with self.assertRaises(ValueError):
            runs.positions(dict(turn='A',groups=[[1,'B',None,'same']]),1)

    def test_cached_receipt_is_custody_and_revision_bound(self):
        w,p=setup([task('A'),message('alpha','user'),message('beta')])
        with TemporaryDirectory() as d:
            history=runs.History(Path(d))
            history.add('t',{'key':'t'},'sha',w,p,cache=True)
            self.assertTrue(history.restore('t',{'key':'t'},'sha'))
            self.assertFalse(history.restore('t',{'key':'t'},'other'))
            path=next(Path(d).glob('skills-run-*'))
            data=path.read_text()
            self.assertNotIn('alpha',data)
            self.assertNotIn('beta',data)
            path.write_text(data.replace('"A"','"Z"'))
            with self.assertRaises(ValueError):
                history.restore('t',{'key':'t'},'sha')

    def test_trimmed_owner_members_require_individual_match(self):
        w,p=setup([task('A'),message('scope','user'),message('one  '),task('B'),message('two')])
        entry=w.table(p)['2']
        p[0].replies[0].body='one'
        v=material(p[0])
        with self.assertRaises(ValueError):
            runs.bind(v,entry,Counter())
        v.base_refs=tuple(k for k,_,_ in v.reply_parts)
        runs.bind(v,entry,Counter())
        self.assertEqual(runs.select(ids.locator(v),['one','two']),'one')
        self.assertIsNone(runs.select(ids.locator(v),['one  ','two']))

    def test_exact_append_on_newer_prefix_only(self):
        import skill_refresh as fresh
        w,p=setup([task('A'),message('scope','user'),message('one'),task('B'),message('two')])
        before=deepcopy(p[0])
        before.replies.pop()
        prior=material(before)
        prior.native_thread='example'
        before=deepcopy(prior)
        items={prior.ref:prior}
        counts=Counter()
        fresh._refresh_item(items,'codex','example','2',p[0],'new','codex_archive',counts)
        self.assertEqual(counts['codex.extendedReply'],1)
        self.assertEqual(items[before.ref].response,'one\ntwo')
        items={before.ref:before}
        p[0].replies[0].body='replaced'
        fresh._refresh_item(items,'codex','example','2',p[0],'new','codex_archive',counts)
        self.assertEqual(counts['codex.differentReply'],1)
        self.assertEqual(items[before.ref].response,'one')

    def test_symbol_reply_has_no_word_requirement(self):
        import skill_refresh as fresh
        w,p=setup([task('A'),message('scope','user'),message('✓')])
        items={}
        counts=Counter()
        fresh._refresh_item(items,'codex','example','2',p[0],'new','codex_archive',counts)
        v=next(iter(items.values()))
        self.assertTrue(v.paired)
        self.assertEqual(v.response,'✓')
        self.assertEqual(native.count_words(v.response),0)

    def test_rejected_versions_explain_the_boundary_without_revising_source(self):
        classify=source.version_difference
        image='[User attached 2 images; image contents were not included]'
        self.assertEqual(classify('look','look '+image,attachment=True),'attachment')
        self.assertNotEqual(classify('look','look '+image),'attachment')
        self.assertEqual(classify('look','look'),'authored')
        self.assertEqual(classify('look here','look    here'),'spacing')
        self.assertEqual(classify('look here','look h'),'shorterPrefix')
        self.assertEqual(classify('look h','look here'),'longerPrefix')
        self.assertEqual(classify('look here','look there'),'other')
        self.assertEqual(classify('look here',image,attachment=True),'reference')
        self.assertEqual(classify('','other'),'reference')

    def test_harness_attachment_is_not_written_activity(self):
        from skill_refresh import same_input
        label='[User attached 2 images; image contents were not included]'
        one='[User attached 1 file; file contents were not included]'
        self.assertEqual(source.connector_text(label),'')
        self.assertEqual(source.connector_text('Text\n'+one+' '+label),'Text')
        for unclear in ('Quoted '+one+' here','[file]',label.replace('images','image')):
            self.assertEqual(source.connector_text(unclear),unclear)
        w,p=setup([task('A'),message('Text\n'+label,'user'),message('one')])
        v=material(p[0])
        v.origin='openai_export'
        v.request='Text'
        v.digest=source.checksum(v.request)
        v.paired=False
        items={source.key('chatgpt','thread',p[0].user.key):v}
        counts=Counter()
        clean=same_input(items,'thread',p[0],'connector_interval',counts)
        self.assertEqual(clean.user.body,'Text')
        self.assertNotEqual(p[0].user.body,'Text')
        self.assertIs(same_input(items,'another',p[0],'connector_interval',counts),p[0])
        v.digest=source.checksum('different')
        self.assertIs(same_input(items,'thread',p[0],'connector_interval',counts),p[0])
        body='Text\n'+one
        packet=dict(inputDigest=source.checksum(body),harness='chatgpt',origin='connector_interval',
                    bodyKey=native.digest('Text'))
        self.assertEqual(recall.checked_input(packet,body),'Text')
        packet['origin']='openai_export'
        self.assertIsNone(recall.checked_input(packet,body))
