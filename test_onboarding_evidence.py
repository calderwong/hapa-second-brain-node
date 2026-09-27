"""In-process synthetic proofs, not an agent-comprehension experiment."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
import onboarding_evidence as e
from protocol_catalog import load_documents, sync
from protocol_awareness import record as legacy_record


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        entries = []
        for slug in sorted(e.MANDATORY | {'optional-protocol'}):
            (self.root / (slug+'.md')).write_text('# '+slug+'\nFull evidence 🪴\n')
            entries.append({'slug': slug, 'title': slug, 'path': slug+'.md'})
        self.manifest = self.root/'index.json'
        self.manifest.write_text(json.dumps({'contract': 'hapa.protocol-index/v1', 'owner': 'test-owner', 'documents': entries}))
        self.docs = load_documents(self.root, self.manifest)
        self.con = sqlite3.connect(':memory:'); self.addCleanup(self.con.close)
        self.con.execute('CREATE TABLE wiki_articles(article_id TEXT PRIMARY KEY,slug TEXT UNIQUE,title TEXT,article_type TEXT,summary TEXT,body_md TEXT,related_json TEXT,created_at TEXT,updated_at TEXT)')
        self.con.execute('CREATE VIRTUAL TABLE article_fts USING fts5(article_id UNINDEXED,title,summary,body_md)')
        sync(self.con, self.docs, True)
        self.doc = next(d for d in self.docs if d['slug'] == 'optional-protocol')
        self.subject = dict(agent='agent:fixture', instance='instance:one', context='context:one', purpose='implementation', scope='task:one')
        self.n = 0

    def packet(self):
        ds = [dict(slug=d['slug'], title=d['title'], path=d['metadata']['source_path'],
                   required=d['slug'] in e.MANDATORY, revision='sha256:'+e.digest(d['body']), body=d['body']) for d in self.docs]
        source = [[d[k] for k in ('slug', 'title', 'path', 'required', 'revision')] for d in ds]
        p = dict(contract='hapa.agent-onboarding/v2', purpose='implementation', query='task',
                 documents=ds, omissions=[], source_revision='sha256:'+e.digest(json.dumps(source, ensure_ascii=False, separators=(',', ':'))), actual_bytes=0)
        for _ in range(10): p['actual_bytes'] = len(e.canonical(p).encode())
        return e.canonical(p)

    def request(self, stage, parent=None, detail=None):
        self.n += 1
        return dict(**self.subject, protocol=self.doc['slug'], revision=e.digest(self.doc['body']),
                    stage=stage, event_key='fixture:'+str(self.n), evidence_ref='fixture:only', parent=parent, detail=detail or {})

    def write(self, stage, parent=None, detail=None, artifact=None):
        return e.record(self.con, self.docs, self.request(stage, parent, detail), artifact, True)['event_id']

    def chain(self, reviewer='reviewer:fixture', verdict='pass'):
        s = self.write('selected', artifact=self.packet())
        d = self.write('delivered', s, {'boundary': 'tool_result_capture', 'receiver_ref': 'fixture:capture'}, self.doc['body'])
        r = self.write('reading_reported', d, {'purpose': 'why', 'application': 'how', 'uncertainty': 'not general mastery'})
        a = self.assess(r, reviewer, verdict)
        return s, d, r, a

    def assess(self, parent, reviewer='reviewer:fixture', verdict='pass'):
        return self.write('understanding_assessed', parent,
                          dict(reviewer=reviewer, verdict=verdict, task_ref='fixture:task', response_ref='fixture:response',
                               rubric_ref='fixture:rubric', checks=[dict(criterion='constraint recognition', verdict=verdict, evidence_ref='fixture:check')],
                               limits='Synthetic policy fixture, not a real agent assessment.'), 'Synthetic response')

    def row(self, **overrides):
        return next(r for r in e.status(self.con, self.docs, **{**self.subject, **overrides})['protocols'] if r['protocol'] == self.doc['slug'])

    def test_dry_run_and_status_do_not_create_tables(self):
        e.record(self.con, self.docs, self.request('selected'), self.packet())
        self.assertFalse(self.row()['selected'])
        self.assertEqual(self.row()['states']['selection'], 'unknown')
        self.assertFalse(e.table_exists(self.con))

    def test_selected_is_not_delivered_or_read(self):
        self.write('selected', artifact=self.packet())
        r = self.row(); self.assertTrue(r['selected']); self.assertFalse(r['delivered']); self.assertFalse(r['reading_reported'])
        self.assertFalse(r['reuse_eligible'])

    def test_delivery_checks_complete_exact_bytes(self):
        s = self.write('selected', artifact=self.packet())
        req = self.request('delivered', s, {'boundary': 'tool_result_capture', 'receiver_ref': 'fixture:capture'})
        for raw in (self.doc['body'][:-1], self.doc['body']+'x', ''):
            with self.assertRaisesRegex(ValueError, 'incomplete'): e.record(self.con, self.docs, req, raw, True)
        e.record(self.con, self.docs, req, self.doc['body'], True)
        self.assertFalse(self.row()['reading_reported'])

    def test_parent_scope_context_and_stages_required(self):
        s = self.write('selected', artifact=self.packet())
        req = self.request('reading_reported', s, {'purpose': 'why', 'application': 'how', 'uncertainty': 'gap'})
        with self.assertRaisesRegex(ValueError, 'parent'): e.record(self.con, self.docs, req, apply=True)
        req = self.request('delivered', s, {'boundary': 'tool_result_capture', 'receiver_ref': 'fixture:capture'})
        for field in ('context', 'instance', 'agent', 'scope'):
            changed = {**req, field: 'different'}
            with self.assertRaisesRegex(ValueError, 'parent'): e.record(self.con, self.docs, changed, self.doc['body'], True)

    def test_reuse_requires_scoped_review_trust_and_fresh_retention(self):
        self.chain()
        self.assertFalse(self.row()['reuse_eligible'])
        self.assertFalse(self.row(retention='reported_retained')['reuse_eligible'])
        self.assertTrue(self.row(retention='reported_retained', reviewers=['reviewer:fixture'])['reuse_eligible'])
        for field in ('context', 'instance', 'scope', 'agent'):
            self.assertFalse(self.row(**{field: 'changed'}, retention='reported_retained', reviewers=['reviewer:fixture'])['reuse_eligible'])
        self.assertFalse(self.row(purpose='research', retention='reported_retained', reviewers=['reviewer:fixture'])['reuse_eligible'])

    def test_self_assessment_never_qualifies(self):
        self.chain(reviewer=self.subject['agent'])
        self.assertIn('self_assessment_not_independent', self.row(retention='reported_retained', reviewers=[self.subject['agent']])['reasons'])

    def test_mandatory_stays_even_with_full_trusted_chain(self):
        self.doc = next(d for d in self.docs if d['slug'] in e.MANDATORY)
        self.chain()
        row = self.row(retention='reported_retained', reviewers=['reviewer:fixture'])
        self.assertFalse(row['reuse_eligible'])
        self.assertIn('mandatory_grounding_or_routing', row['reasons'])

    def test_plan_budget_refuses_and_inventory_cannot_hide_omissions(self):
        with self.assertRaises(ValueError): e.plan(self.con, self.docs, self.packet(), self.subject, max_bytes=10)
        raw = self.packet(); p = json.loads(raw)
        p['documents'] = [d for d in p['documents'] if d['slug'] != 'optional-protocol']
        for _ in range(10): p['actual_bytes'] = len(e.canonical(p).encode())
        with self.assertRaisesRegex(ValueError, 'inventory'): e.packet_document(e.canonical(p), self.docs, 'optional-protocol')
        next(d for d in self.docs if d['slug'] in e.MANDATORY)['body'] += 'x' * 5000
        with self.assertRaisesRegex(ValueError, 'budget_insufficient'):
            e.plan(self.con, self.docs, self.packet(), self.subject, max_bytes=4096)

    def test_history_corruption_fails_closed(self):
        self.write('selected', artifact=self.packet())
        self.con.execute('DROP TRIGGER onboarding_evidence_no_update')
        self.con.execute("UPDATE onboarding_evidence_events SET payload_json='{}'"); self.con.commit()
        with self.assertRaisesRegex(ValueError, 'integrity'): self.row()

    def test_history_ceiling_refuses_instead_of_dropping_old_events(self):
        req = self.request('selected')
        payload = e.prepare(self.con, self.docs, req, self.packet())
        for sql in e.DDL: self.con.execute(sql)
        rows = []
        for i in range(1001):
            event = {**payload, 'event_key': 'fixture:' + str(i)}
            raw = e.canonical(event)
            rows.append(('onboard:'+e.digest(raw), event['agent'], event['instance'], event['context'],
                         event['protocol'], event['event_key'], raw, '2026-09-26T00:00:00+00:00'))
        self.con.executemany('INSERT INTO onboarding_evidence_events (event_id,agent,instance,context,protocol,event_key,payload_json,recorded_at) VALUES (?,?,?,?,?,?,?,?)', rows)
        self.con.commit()
        with self.assertRaisesRegex(ValueError, 'ceiling'): self.row()

    def test_latest_failed_or_uncertain_review_blocks_prior_pass(self):
        _, _, r, _ = self.chain()
        self.assess(r, verdict='fail')
        self.assertIn('assessment_not_passed', self.row(retention='reported_retained', reviewers=['reviewer:fixture'])['reasons'])
        self.assess(r, verdict='uncertain')
        self.assertFalse(self.row(retention='reported_retained', reviewers=['reviewer:fixture'])['reuse_eligible'])

    def test_invalidation_replay_does_not_restore(self):
        req = self.request('selected'); raw = self.packet()
        first = e.record(self.con, self.docs, req, raw, True)
        self.write('invalidated', detail={'reason': 'context lost'})
        replay = e.record(self.con, self.docs, req, raw, True)
        self.assertEqual(replay['event_id'], first['event_id']); self.assertFalse(self.row()['selected'])
        with self.assertRaisesRegex(ValueError, 'conflict'): e.record(self.con, self.docs, {**req, 'evidence_ref': 'changed'}, raw, True)

    def test_legacy_acknowledgement_is_not_promoted_and_invalidation_blocks(self):
        req = {k: v for k, v in self.request('selected').items() if k in {'agent', 'instance', 'context', 'protocol', 'revision', 'event_key', 'evidence_ref'}}
        legacy_record(self.con, self.docs, {**req, 'stage': 'presented'}, True)
        legacy_record(self.con, self.docs, {**req, 'event_key': 'ack', 'stage': 'acknowledged', 'reflection': {'purpose':'why','application':'how','question':'none'}}, True)
        self.assertFalse(self.row()['selected'])
        self.chain()
        legacy_record(self.con, self.docs, {**req, 'event_key': 'invalidate', 'stage': 'invalidated'}, True)
        self.assertFalse(self.row()['selected'])

    def test_immutable_and_rollback(self):
        self.write('selected', artifact=self.packet())
        for sql in ('DELETE FROM onboarding_evidence_events', "UPDATE onboarding_evidence_events SET event_key='changed'"):
            with self.assertRaises(sqlite3.IntegrityError): self.con.execute(sql)
            self.con.rollback()
        self.con.execute("CREATE TRIGGER reject_fixture BEFORE INSERT ON onboarding_evidence_events BEGIN SELECT RAISE(ABORT,'fixture'); END")
        count = self.con.execute('SELECT count(*) FROM onboarding_evidence_events').fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError): self.write('selected', artifact=self.packet())
        self.assertEqual(count, self.con.execute('SELECT count(*) FROM onboarding_evidence_events').fetchone()[0])

    def test_stale_source_or_catalog_cannot_reuse(self):
        self.chain()
        self.con.execute("UPDATE wiki_articles SET body_md='stale' WHERE slug='optional-protocol'"); self.con.commit()
        self.assertIn('catalog_stale', self.row()['reasons'])
        self.doc['body'] += 'changed'
        self.assertFalse(self.row()['selected'])

    def test_explicit_plan_only_omits_eligible_optional_text(self):
        self.chain()
        subject = {**self.subject, 'retention':'reported_retained', 'reviewers':['reviewer:fixture']}
        default = e.plan(self.con, self.docs, self.packet(), subject)
        self.assertEqual(len(default['documents']), 3)
        p = e.plan(self.con, self.docs, self.packet(), subject, True)
        self.assertEqual({d['slug'] for d in p['documents']}, e.MANDATORY)
        self.assertEqual(p['omissions'][0]['reason'], 'explicit_reviewed_retained_reuse')
        self.assertEqual(len(e.canonical(p).encode()), p['actual_bytes'])
        p = e.plan(self.con, self.docs, self.packet(), {**subject, 'fresh':['optional-protocol']}, True)
        self.assertEqual(len(p['documents']), 3)
        with self.assertRaises(ValueError): e.plan(self.con, self.docs, self.packet(), {**subject, 'fresh':['unknown']}, True)

    def test_packet_cannot_claim_omitted_or_stale_documents(self):
        packet = json.loads(self.packet()); packet['documents'][-1]['body'] += 'changed'
        for _ in range(10): packet['actual_bytes'] = len(e.canonical(packet).encode())
        with self.assertRaisesRegex(ValueError, 'altered'): e.record(self.con, self.docs, self.request('selected'), e.canonical(packet), True)

    def test_pass_cannot_have_failed_check_and_artifact_is_required(self):
        _, _, r, _ = self.chain()
        req = self.request('understanding_assessed', r, dict(reviewer='reviewer:fixture', verdict='pass', task_ref='fixture', response_ref='fixture', rubric_ref='fixture', limits='scoped', checks=[dict(criterion='gate', verdict='fail', evidence_ref='fixture')]))
        with self.assertRaisesRegex(ValueError, 'passing'): e.record(self.con, self.docs, req, 'response', True)
        req['detail']['checks'][0]['verdict'] = 'pass'
        with self.assertRaises(ValueError): e.record(self.con, self.docs, req, apply=True)


if __name__ == '__main__': unittest.main()
