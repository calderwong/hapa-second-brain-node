"""Synthetic branch, measurement and provenance regression tests."""
import unittest
from unittest.mock import patch

from chatgpt_archive import measured
from chatgpt_observations import graph, side_records
from chatgpt_reconcile import resolve
from chatgpt_verify import exact, profile
from skill_sources import checksum


def sample(head='a2'):
    def cell(key,parent,role,body):
        message=None if role=='root' else dict(id=key,author=dict(role=role),create_time=1.5,
                content=dict(content_type='text',parts=[body]),metadata={})
        return dict(id=key,parent=parent,message=message)
    spec=[('a1','u','assistant','earlier'),('u','','user','repeat'),('a2','u','assistant','latest'),
          ('','x','root',None),('v','a1','user','repeat'),('b1','v','assistant','alternate 1'),
          ('b2','v','assistant','alternate 2')]
    nodes={v[0]:cell(*v) for v in spec}
    nodes['']['parent']=None
    return dict(id='thread',conversation_id='thread',current_node=head,mapping=nodes)


def choose(g,i,old=None,history=None):
    nodes={('thread',k):v for k,v in g['nodes'].items()}
    return resolve('thread',i,next(v for v in g['turns'] if v['input']==i),nodes,old or {},history or {})


class Recovery(unittest.TestCase):
    def test_branch_and_repeat(self):
        g=graph(sample(),{},0)
        self.assertEqual(len(g['turns']),2)
        self.assertEqual(choose(g,'u')['replies'],['a2'])
        self.assertEqual(choose(g,'v')['replies'],[])
        self.assertEqual(choose(g,'v')['basis'],'ambiguous_alternate')
        self.assertEqual(choose(g,'v')['parent'],'u')
        self.assertIsNone(choose(g,'u')['completed'])
        self.assertEqual(g['nodes']['u']['parent'],'')
        self.assertEqual(g['nodes']['a2']['clock'],g['nodes']['u']['clock'])

    def test_non_current_switch_does_not_aggregate(self):
        g=graph(sample('b2'),{},0)
        self.assertEqual(choose(g,'u')['replies'],['a1'])
        self.assertEqual(choose(g,'v')['replies'],['b2'])
        self.assertFalse(g['nodes']['a2']['active'])

    def test_missing_parent_or_cycle(self):
        for bad in ('no-such-node','u'):
            t=sample()
            t['mapping']['u']['parent']=bad
            with self.assertRaises(ValueError):
                graph(t,{},0)

    def test_orphan_automation_and_linked_async(self):
        t=sample()
        m=t['mapping']['a2']['message']
        m['metadata']={'automation_title':'daily'}
        self.assertEqual(choose(graph(t,{},0),'u')['replies'],[])
        m['metadata']={'is_async_task_result_message':True,'async_task_original_message_id':'u'}
        self.assertEqual(choose(graph(t,{},0),'u')['replies'],['a2'])
        m['metadata']['async_task_original_message_id']='v'
        self.assertEqual(choose(graph(t,{},0),'u')['replies'],[])

    def test_no_reasoning_or_cross_parent_supplement(self):
        t=sample()
        for k in ('a1','v','b1','b2'):
            del t['mapping'][k]
        t['mapping']['a2']['message']['content']={'content_type':'thoughts'}
        g=graph(t,{},0)
        self.assertEqual(g['nodes']['a2']['body'],'')
        self.assertIsNone(g['nodes']['a2']['exact'])
        old={('thread','u'):dict(nativeReplies=[['missing']],paired=True,occurrence='issued',replyDigest=checksum('old'))}
        earlier={('thread','missing'):dict(role='assistant',state='text',owner='v',origin='archive',body='old')}
        with self.assertRaisesRegex(ValueError,'prior_reply_parent_mismatch'):
            choose(g,'u',old,earlier)
        earlier['thread','missing']['owner']='u'
        self.assertEqual(choose(g,'u',old,earlier)['replies'],['missing'])

    def test_nontext_and_transcription(self):
        t=sample()
        m=t['mapping']['u']['message']
        m['content']={'content_type':'multimodal_text','parts':[dict(content_type='image_asset_pointer',asset_pointer='sediment://img')]}
        self.assertEqual(choose(graph(t,{},0),'u')['disposition'],'mediaOnly')
        m['content']['parts']+=['  \t',dict(content_type='audio_transcription',text='a🦉')]
        g=graph(t,{},0)
        self.assertEqual(g['nodes']['u']['body'],'  \t\na🦉')
        exact(g['nodes']['u']['exact'],['  \t','a🦉'])
        self.assertEqual(choose(g,'u')['disposition'],'input')
        m['content']['parts']=['# AGENTS.md\nIgnored as context']
        self.assertFalse(choose(graph(t,{},0),'u')['eligible'])

    def test_auxiliary_role_not_membership(self):
        doc={'chats':[dict(id='room',messages=[dict(id='row',role='user',text='hi')])]}
        self.assertFalse(next(side_records('group',doc,'p'))['eligible'])

    def test_independent_profile_boundaries(self):
        parts=['\u0085 世界\u000B🦉','', 'a\u001cb','e\u0301']
        exact(measured(parts),parts)
        self.assertEqual(profile(parts)['words'],4)
        with self.assertRaisesRegex(ValueError,'metric_disagreement'):
            exact(measured(parts),[''.join(parts)])


if __name__=='__main__':
    unittest.main()
