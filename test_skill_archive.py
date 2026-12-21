"""Fictitious, offline fixtures for parent-safe recovery and private index continuity."""
from collections import defaultdict
from pathlib import Path
import sqlite3
import tempfile
import unittest

from contribution_refresh import Owner, Message
import second_brain as brain
import skill_archive_build as build
import skill_ids as ids


class TestArchiveContinuity(unittest.TestCase):
    def test_prior_requires_same_parent(self):
        owner=Owner.__new__(Owner)
        owner.users=defaultdict(list)
        m=Message('m','2025-06-15T00:00:00Z','abc','source')
        owner.users['chatgpt','m']=[dict(tid='fork')]
        self.assertIsNone(owner.previous('chatgpt','original',m))
        owner.users['chatgpt','m'].append(dict(tid='original'))
        self.assertEqual(owner.previous('chatgpt','original',m)['tid'],'original')

    def test_legacy_readers_cannot_overlay_a_native_generation(self):
        with sqlite3.connect(':memory:') as c:
            c.execute('create table chatgpt_archive_heads(edition text)')
            self.assertFalse(brain.current_chatgpt_archive(c))
            c.execute("insert into chatgpt_archive_heads values('installed')")
            self.assertIn('skipped',brain.import_chatgpt_exports(c,None))
            owner=Owner.__new__(Owner)
            owner.c,owner.apply=c,True
            with self.assertRaisesRegex(ValueError,'parent_scoped'):
                owner.accept('chatgpt','t',None,None,None,None)
        c.close()

    def test_review_cannot_transfer_a_handle(self):
        ref='a'*64
        older=dict(harness='chatgpt',occurrence=ref,inputDigest='wrapped',origin='connector_interval',
                   id='UNDATED-GPT-GPT-CG-'+ref[:24],inputKind='text',nativeThread='thread',nativeInput='ask',
                   sourceVersion='capture',bodyKey='same body')
        latest=dict(older,inputDigest='raw',origin='openai_export',id='UNDATED-GPT-OTHER-CG-'+ref[:24])
        proof=dict(ref=ref,previous='wrapped',current='raw',alias=older['id'],source='capture',
                   body='same body',nativeThread='thread',nativeInput='ask')
        with self.assertRaisesRegex(ValueError,'changed_input_revision'):
            ids.alias_table([latest],[older])
        result=ids.alias_table([latest],[older],reviewed_attachments=[proof])
        self.assertEqual(result,{ref:[older['id']]})
        for key in ('bodyKey','nativeThread','nativeInput','inputDigest','harness','inputKind'):
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,'changed_input_revision'):
                ids.alias_table([dict(latest,**{key:'changed'})],[older],reviewed_attachments=[proof])

    def test_transition_matrix_keeps_reversals(self):
        r=dict(occurrence='one',harness='chatgpt',paired=True,inputKind='text')
        s=dict(r,occurrence='two',paired=False)
        new=dict(r,occurrence='three',inputKind='media')
        prior=dict(rows=[r,s],edition='old')
        a=build.transitions(prior,[dict(r,paired=False),dict(s,paired=True),new])
        self.assertEqual(a['rows']['withoutReply']['textPaired'],1)
        self.assertEqual(a['rows']['paired']['textWithoutReply'],1)
        self.assertEqual(a['rows']['newToView']['referencePaired'],1)
        with self.assertRaisesRegex(ValueError,'prior_input_lost'):
            build.transitions(prior,[s,new])

    def test_issuance_is_not_a_body_digest(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            key=build.edition_id(folder,'basis')
            self.assertEqual(build.edition_id(folder,'basis'),key)
            with self.assertRaisesRegex(ValueError,'changed_input_for_issued'):
                build.edition_id(folder,'changed')

    def test_exact_terminal_set_and_roles(self):
        import chatgpt_lineage as lineage
        anchor=dict(revision_ref='rev',occurrence='input',hapa_turn_id='original')
        m=dict(anchor,eligible=True,branch_ref='root',reference_only=False)
        t=dict(anchor,state='mined',reason=None,labelCount=1)
        r=dict(anchor,branch_ref='root',claims=[{'role':'q'}])
        lineage.terminal_reconcile([m],[t],[r])
        for extra in ([],[dict(t,revision_ref='extra')],[t,t]):
            with self.assertRaises(ValueError):
                lineage.terminal_reconcile([m],extra,[r])
        with self.assertRaises(ValueError):
            lineage.terminal_reconcile([m],[t],[dict(r,branch_ref='other')])
        with self.assertRaises(ValueError):
            lineage.terminal_reconcile([dict(m,reference_only=True)],[t],[r])

    def test_source_interval_is_on_the_original_input(self):
        import chatgpt_lineage as lineage
        row=dict(statements=[dict(start=1,end=6)])
        result=lineage.input_span(row,dict(clause=['question',2,5],unit=[1,6]),'abcdef')
        self.assertEqual((result['fromChar'],result['toChar'],result['basis']),(2,5,'clause'))
        with self.assertRaises(ValueError):
            lineage.input_span(row,dict(unit=[0,6]),'abcdef')
        with self.assertRaises(ValueError):
            lineage.input_span(row,dict(clause=['question',2,9]),'abcdef')
