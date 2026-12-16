from unittest import TestCase

import skill_evidence as evidence
import skill_decisions as rules
from test_skill_alignment import fake


def classify(text,human,related,roles):
    v=fake(1,text=text)
    return evidence.reconcile(v,[{'tags':human,'from':0,'to':len(text)}],
        {'tags':related},rules.direct(text),(),None,
        [{'a':0,'b':len(text),'labels':roles}])


class Attribution(TestCase):
    def test_unperformed_request(self):
        tags,*_=classify('Please implement an import panel.', ['B1q.code'], ['B1q.code'], ['B1d'])
        self.assertEqual(tags,['B1q.code'])

    def test_context_is_not_expertise(self):
        tags,*_=classify("Can you give us a progress update?",['C2c.none'],['C2c.none'],['E2q'])
        self.assertEqual(tags,['C2c.none'])
        tags,*_=classify("Can you give me a readout on progress, and what is left to do?",
                         ['C2c.none'],['E2q.none'],['E2q'])
        self.assertEqual(tags,['C2c.none'])

    def test_status_plus_explanation(self):
        tags,*_=classify("Can you give us an update, and explain how the formula works?",
            ['R2q.math'],['E1q.math'],['E1q'])
        self.assertIn('E1q.math',tags)

    def test_compare_after_delivery(self):
        tags,proof,*_=classify('The counter has not changed. It still shows three.',
             ['F3r.code'],['F3d.code'],[])
        self.assertIn('V3d.code',tags)
        self.assertEqual(proof[tags.index('V3d.code')]['support'],'review-observation')

    def test_do_not_credit_implicit_examples(self):
        for text in ("If the icon is too small then increase the padding.",
                     "Can you check whether the chart is still wrong?",
                     "Why is the formula too large for this space?",
                     "Are these values too small?",
                     "Is the target too small?",
                     "> The application has not changed."):
            tags,*_=classify(text,['R2q.math'],['R2q.math'],[])
            self.assertFalse(any(x.startswith('V') for x in tags),text)

    def test_publish_is_command(self):
        tags,proof,*_=classify('Can you deploy the site to production?',
            ['R1q.code'],['R2q.code'],[])
        self.assertEqual(tags,['B4q.code'])
        self.assertEqual(proof[0]['support'],'direct-command')
        tags,*_=classify('How do I deploy a site to production?',
            ['R2q.code'],['R2q.code'],[])
        self.assertIn('R2q.code',tags)

    def test_third_can_supply_a_second_action(self):
        tags,why,*_=classify('Could you investigate the outcome and check whether the totals agree?',
              ['R1q.math'],['R1q.math'],['V1q'])
        self.assertIn('V1q.math',tags)
        self.assertEqual(why[tags.index('V1q.math')]['actorCheck'],'exact')

    def test_missing_evidence_and_owner_override(self):
        v=fake(1,text='A comparison')
        record=[{'from':0,'to':12,'tags':['C1c.none']}]
        with self.assertRaisesRegex(ValueError,'missing_intent_read'):
            evidence.reconcile(v,record,record[0],[],(),None,[])
        result=evidence.reconcile(v,record,record[0],[],(),dict(tags=['V2d.code']),[])
        self.assertEqual(result[0],['V2d.code'])

    def test_never_claim_an_action_from_an_embedded_task(self):
        tags,*_=classify('> Please deploy this site to production.', ['C1c.none'], ['C1c.none'], ['B4q'])
        self.assertEqual(tags,['C1c.none'])

    def test_assignment_cannot_become_a_completed_inspection(self):
        tags,why,*_=classify('Can you assess the gaps between the reports?',
             ['R1q.code'],['R1q.code'],['V5d'])
        self.assertIn('V5q.code',tags)
        self.assertEqual(why[tags.index('V5q.code')]['actorCheck'],'activity')
        self.assertNotIn('V5d.code',tags)
        tags,*_=classify('If the versions differ, figure out how to sync them.',
             ['R2q.code'],['S2q.code'],['V2d'])
        self.assertIn('S2q.code',tags)
        self.assertNotIn('V2d.code',tags)

    def test_standalone_implementation_question_is_not_learning_by_default(self):
        tags,*_=classify('Could you implement the new filter for the library?',
            ['B1q.code'],['R2q.code','B2q.code'],['B2q'])
        self.assertFalse(any(t.startswith('R') for t in tags))
        self.assertTrue(any(t.startswith('B') for t in tags))
        for question in ('Could you implement the filter and explain how it works?',
                         'How do I implement the filter?',
                         'Could you compare the filter with our previous approach?'):
            tags,*_=classify(question,['B1q.code'],['R2q.code','B2q.code'],['B2q'])
            self.assertTrue(any(t.startswith('R') for t in tags))

    def test_quantity_request_with_limit(self):
        tags,why,*_=classify('How many copies are you making? We only need one printed copy.',
            ['C2c.none'],['R2q.none'],[])
        self.assertEqual(tags,['D3d.none'])
        self.assertEqual(why[0]['support'],'specified-choice')
        for line in ('How many copies are you making?', 'How much have we done?'):
            tags,*_=classify(line,['C2c.none'],['R2q.none'],[])
            self.assertEqual(tags,['C2c.none'])
        tags,*_=classify('How many copies are you making and why is there a limit?',
            ['C2c.none'],['R2q.none'],[])
        self.assertTrue(any(t.startswith('R') for t in tags))

    def test_describing_roles_and_asking_are_distinct(self):
        text='The controller should handle sorting. The database should store revisions.'
        tags,basis,*_=classify(text,['T1q.code'],['T2q.code'],['T1q'])
        self.assertIn('T3d.code',tags)
        self.assertEqual(basis[0]['support'],'specified-design')
        question='Should the controller handle sorting? Should the database store revisions?'
        tags,*_=classify(question,['T1q.code'],['T2q.code'],['T1q'])
        self.assertFalse(any(t[2]=='d' for t in tags))
        tags,*_=classify('Can you tell me if we only need one copy?',
                          ['D3q.code'],['D3q.code'],['D3q'])
        self.assertFalse(any(t[2]=='d' for t in tags))

    def test_multiple_requested_actions_and_no_review_from_type_name(self):
        tags,why,*_=classify('Summarize the options. Then review the existing implementation.',
                           ['E2q.code'],['E2q.code'],['E2q'])
        self.assertTrue(any(t.startswith('V1q') for t in tags))
        self.assertFalse(any(t.startswith('V1d') for t in tags))
        tags,*_=classify('Write an article about automatic test results.',
                          ['G1q.code'],['G1q.code'],['G1q'])
        self.assertFalse(any(t.startswith('V') for t in tags))
