"""Append-only onboarding evidence and conservative reuse planning.

OS-local owner CLI, not an authenticated harness. No network, subprocesses,
inference, imports or timers. Evidence is attributed, never internalization.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time
from protocol_catalog import load_documents, regular
from protocol_awareness import canonical, identity, IDENT, current_projection

CONTRACT = 'hapa.onboarding-evidence/v1'
TABLE = 'onboarding_evidence_events'
PURPOSES = {'implementation', 'review', 'research', 'handoff'}
MANDATORY = {'hapa-shared-grounding-v1', 'hapa-agent-start-v1'}
KEYS = ('agent', 'instance', 'context', 'protocol', 'revision', 'purpose', 'scope')
DDL = [
    '''CREATE TABLE IF NOT EXISTS onboarding_evidence_events (
    seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
    agent TEXT NOT NULL, instance TEXT NOT NULL, context TEXT NOT NULL,
    protocol TEXT NOT NULL, event_key TEXT NOT NULL, payload_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL, UNIQUE(agent,instance,context,event_key))''',
    '''CREATE INDEX IF NOT EXISTS onboarding_evidence_lookup
    ON onboarding_evidence_events(agent,instance,context,protocol,seq)''',
    '''CREATE TRIGGER IF NOT EXISTS onboarding_evidence_no_update BEFORE UPDATE ON onboarding_evidence_events
    BEGIN SELECT RAISE(ABORT,'append-only onboarding evidence'); END''',
    '''CREATE TRIGGER IF NOT EXISTS onboarding_evidence_no_delete BEFORE DELETE ON onboarding_evidence_events
    BEGIN SELECT RAISE(ABORT,'append-only onboarding evidence'); END''',
]


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def text(value, limit=1200):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('bounded nonempty text required')
    return value


def fields(obj, expected):
    if not isinstance(obj, dict) or set(obj) != set(expected):
        raise ValueError('unexpected or missing fields')


def table_exists(con, name=TABLE):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def history(con, agent, instance, context, protocol):
    if not table_exists(con):
        return []
    rows = con.execute('''SELECT event_id,payload_json,recorded_at FROM onboarding_evidence_events
        WHERE agent=? AND instance=? AND context=? AND protocol=? ORDER BY seq LIMIT 1001''',
        (agent, instance, context, protocol)).fetchall()
    if len(rows) > 1000:
        raise ValueError('history ceiling reached; no silent truncation')
    result = []
    for eid, payload, timestamp in rows:
        if eid != 'onboard:' + digest(payload):
            raise ValueError('evidence integrity mismatch')
        result.append({**json.loads(payload), 'event_id': eid, 'recorded_at': timestamp})
    return result


def active_history(con, event):
    rows = history(con, *(event[k] for k in ('agent', 'instance', 'context', 'protocol')))
    # Invalidation cuts all scopes/revisions in this context, preserving history.
    start = max((i + 1 for i, e in enumerate(rows) if e['stage'] == 'invalidated'), default=0)
    rows = rows[start:]
    # A later v1 invalidation also denies reuse; old acknowledgements never grant it.
    if table_exists(con, 'protocol_awareness_events'):
        invalidated = con.execute('''SELECT MAX(recorded_at) FROM protocol_awareness_events
            WHERE agent=? AND instance=? AND context=? AND protocol=? AND stage='invalidated' ''',
            tuple(event[k] for k in ('agent', 'instance', 'context', 'protocol'))).fetchone()[0]
        if invalidated:
            rows = [e for e in rows if e['recorded_at'] > invalidated]
    return [e for e in rows if all(e[k] == event[k] for k in KEYS)]


def packet_document(raw, docs, protocol):
    if not isinstance(raw, str) or len(raw.encode()) > 64000:
        raise ValueError('bounded source packet required')
    packet = json.loads(raw)
    if packet.get('contract') != 'hapa.agent-onboarding/v2' or packet.get('purpose') not in PURPOSES:
        raise ValueError('expected source onboarding v2 packet')
    if packet.get('actual_bytes') != len(raw.encode()):
        raise ValueError('packet byte count mismatch; pass compact packet without trailing newline')
    selected = packet.get('documents')
    if not isinstance(selected, list) or not 1 <= len(selected) <= 32:
        raise ValueError('bounded selected documents required')
    source = {d['slug']: d for d in docs}
    slugs = [d['slug'] for d in selected]
    if len(set(slugs)) != len(slugs) or not MANDATORY.issubset(slugs):
        raise ValueError('duplicate or missing mandatory documents')
    expected_source = [[d['slug'], d['title'], d['metadata']['source_path'], d['slug'] in MANDATORY,
                        'sha256:' + digest(d['body'])] for d in sorted(docs, key=lambda d: d['slug'])]
    # JS source compiler hashes its compact ordered list (not sorted object keys).
    if packet.get('source_revision') != 'sha256:' + digest(json.dumps(expected_source, ensure_ascii=False, separators=(',', ':'))):
        raise ValueError('source manifest/revision changed; compile a fresh packet')
    omissions = packet.get('omissions')
    if not isinstance(omissions, list) or len(omissions) > 32:
        raise ValueError('bounded omission list required')
    omitted = [o['slug'] for o in omissions]
    if len(set(slugs + omitted)) != len(slugs + omitted) or set(slugs + omitted) != set(source):
        raise ValueError('incomplete or overlapping selection/omission inventory')
    for o in omissions:
        d = source[o['slug']]
        if o.get('reason') != 'budget' or o.get('revision') != 'sha256:' + digest(d['body']) or o.get('path') != d['metadata']['source_path']:
            raise ValueError('omission metadata mismatch')
    for d in selected:
        current = source.get(d['slug'])
        if not current or d['body'] != current['body'] or d['revision'] != 'sha256:' + digest(current['body']):
            raise ValueError('stale or altered selected document')
        if d['path'] != current['metadata']['source_path'] or d['title'] != current['title']:
            raise ValueError('selected document routing mismatch')
        if d.get('required') is not (d['slug'] in MANDATORY):
            raise ValueError('mandatory marker mismatch')
    if protocol not in slugs:
        raise ValueError('protocol omitted from packet; selection cannot be claimed')
    return packet


def prepare(con, docs, request, artifact=None):
    fields(request, (*KEYS, 'stage', 'event_key', 'evidence_ref', 'parent', 'detail'))
    identity(request['agent'], request['instance'], request['context'])
    for k in ('protocol', 'scope', 'event_key'):
        if not isinstance(request[k], str) or not IDENT.fullmatch(request[k]):
            raise ValueError('invalid bounded identifier')
    if request['purpose'] not in PURPOSES:
        raise ValueError('invalid purpose')
    text(request['evidence_ref'], 1024)
    doc = next((d for d in docs if d['slug'] == request['protocol']), None)
    if not doc or request['revision'] != digest(doc['body']):
        raise ValueError('unknown protocol or stale revision')
    if not current_projection(con, doc):
        raise ValueError('stale catalog; scoped indexing required')
    stage, detail = request['stage'], request['detail']
    stages = {'selected', 'delivered', 'reading_reported', 'understanding_assessed', 'invalidated'}
    if stage not in stages:
        raise ValueError('unknown evidence stage')
    proof = {}
    if stage in {'selected', 'invalidated'}:
        if request['parent'] is not None:
            raise ValueError('root transition must not have a parent')
    else:
        parent = next((e for e in active_history(con, request) if e['event_id'] == request['parent']), None)
        expected = {'delivered': 'selected', 'reading_reported': 'delivered',
                    'understanding_assessed': 'reading_reported'}[stage]
        if not parent or parent['stage'] != expected:
            raise ValueError('exact active parent stage/scope/context required')
    if stage == 'selected':
        fields(detail, [])
        packet = packet_document(artifact, docs, request['protocol'])
        if packet['purpose'] != request['purpose']:
            raise ValueError('packet purpose mismatch')
        proof = {'packet_sha256': digest(artifact), 'source_revision': packet['source_revision'],
                 'document_bytes': len(doc['body'].encode()), 'verification': 'selected_source_bytes'}
    elif stage == 'delivered':
        fields(detail, ['boundary', 'receiver_ref'])
        if detail['boundary'] not in {'tool_result_capture', 'harness_context_capture', 'human_display_capture'}:
            raise ValueError('explicit receiving boundary required')
        text(detail['receiver_ref'], 1024)
        # The artifact must be the complete receiver-side document, not a sender receipt.
        if artifact != doc['body']:
            raise ValueError('incomplete or altered delivered text')
        proof = {'document_sha256': digest(artifact), 'document_bytes': len(artifact.encode()),
                 'verification': 'captured_document_bytes_exact',
                 'capture_provenance': 'caller_reported_not_authenticated',
                 'context_residency': 'not_verified'}
    elif stage == 'reading_reported':
        fields(detail, ['purpose', 'application', 'uncertainty'])
        for v in detail.values():
            text(v)
        proof = {'verification': 'agent_self_report_only'}
    elif stage == 'understanding_assessed':
        fields(detail, ['reviewer', 'verdict', 'task_ref', 'response_ref', 'rubric_ref', 'checks', 'limits'])
        if not isinstance(detail['reviewer'], str) or not IDENT.fullmatch(detail['reviewer']):
            raise ValueError('reviewer identity required')
        if detail['verdict'] not in {'pass', 'fail', 'uncertain'}:
            raise ValueError('bounded assessment verdict required')
        for k in ('task_ref', 'response_ref', 'rubric_ref', 'limits'):
            text(detail[k])
        if not isinstance(detail['checks'], list) or not 1 <= len(detail['checks']) <= 12:
            raise ValueError('1..12 explicit assessment checks required')
        for check in detail['checks']:
            fields(check, ['criterion', 'verdict', 'evidence_ref'])
            text(check['criterion']); text(check['evidence_ref'])
            if check['verdict'] not in {'pass', 'fail', 'uncertain'}:
                raise ValueError('invalid check verdict')
        if detail['verdict'] == 'pass' and any(c['verdict'] != 'pass' for c in detail['checks']):
            raise ValueError('passing assessment cannot contain failed/uncertain criteria')
        text(artifact, 64000)
        proof = {'response_sha256': digest(artifact), 'verification': 'response_hashed_review_caller_reported',
                 'not_claimed': 'independent_authentication_or_general_mastery'}
    else:
        fields(detail, ['reason']); text(detail['reason'])
    if stage in {'reading_reported', 'invalidated'} and artifact is not None:
        raise ValueError('unexpected artifact')
    payload = {**request, 'contract': CONTRACT, 'proof': proof}
    if len(canonical(payload).encode()) > 16384:
        raise ValueError('event exceeds 16 KiB')
    return payload


def record(con, docs, request, artifact=None, apply=False):
    con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
    try:
        # Replays preserve original receipt even after invalidation/source changes.
        if isinstance(request, dict) and table_exists(con):
            prior = con.execute('''SELECT payload_json,event_id FROM onboarding_evidence_events
                WHERE agent=? AND instance=? AND context=? AND event_key=?''',
                tuple(request.get(k) for k in ('agent', 'instance', 'context', 'event_key'))).fetchone()
            if prior:
                payload = json.loads(prior[0])
                original = {k: v for k, v in payload.items() if k not in {'contract', 'proof'}}
                artifact_hash = payload['proof'].get('packet_sha256') or payload['proof'].get('document_sha256') or payload['proof'].get('response_sha256')
                if original != request or artifact_hash != (digest(artifact) if artifact is not None else None) or prior[1] != 'onboard:' + digest(prior[0]):
                    raise ValueError('event key conflict or integrity mismatch')
                con.commit()
                return {'ok': True, 'state': 'already_recorded', 'event_id': prior[1], 'not_current_state': True}
        payload = prepare(con, docs, request, artifact)
        raw = canonical(payload); eid = 'onboard:' + digest(raw)
        if apply:
            for sql in DDL:
                con.execute(sql)
            con.execute('''INSERT INTO onboarding_evidence_events
                (event_id,agent,instance,context,protocol,event_key,payload_json,recorded_at) VALUES (?,?,?,?,?,?,?,?)''',
                (eid, *(request[k] for k in ('agent', 'instance', 'context', 'protocol', 'event_key')),
                 raw, datetime.now(timezone.utc).isoformat()))
            if con.execute('SELECT payload_json FROM onboarding_evidence_events WHERE event_id=?', (eid,)).fetchone()[0] != raw:
                raise ValueError('readback mismatch')
        con.commit()
        return {'ok': True, 'contract': CONTRACT, 'event_id': eid, 'stage': request['stage'],
                'state': 'recorded_and_readback_verified' if apply else 'validated_dry_run', 'proof': payload['proof']}
    except BaseException:
        con.rollback()
        raise


def status(con, docs, agent, instance, context, purpose, scope, retention='unknown', reviewers=(), fresh=()):
    identity(agent, instance, context)
    if purpose not in PURPOSES or not isinstance(scope, str) or not IDENT.fullmatch(scope):
        raise ValueError('explicit bounded task purpose/scope required')
    if retention not in {'unknown', 'reported_retained'}:
        raise ValueError('unknown retention assertion')
    if any(not isinstance(r, str) or not IDENT.fullmatch(r) for r in reviewers):
        raise ValueError('invalid reviewer ID')
    if not set(fresh).issubset(d['slug'] for d in docs):
        raise ValueError('unknown fresh-read protocol')
    rows = []
    for d in docs:
        key = dict(agent=agent, instance=instance, context=context, purpose=purpose, scope=scope,
                   protocol=d['slug'], revision=digest(d['body']))
        active = active_history(con, key)
        by_id = {e['event_id']: e for e in active}
        stages = {e['stage'] for e in active}
        assessments = [e for e in active if e['stage'] == 'understanding_assessed']
        last = assessments[-1] if assessments else None
        reasons = []
        if d['slug'] in MANDATORY: reasons.append('mandatory_grounding_or_routing')
        if d['slug'] in fresh: reasons.append('fresh_read_required')
        if not current_projection(con, d): reasons.append('catalog_stale')
        if retention != 'reported_retained': reasons.append('retention_unknown')
        for stage in ('selected', 'delivered', 'reading_reported'):
            if stage not in stages: reasons.append('missing_' + stage)
        if not last:
            reasons.append('missing_scoped_assessment')
        else:
            chain, cursor = [], last
            while cursor and len(chain) < 4:
                chain.append(cursor['stage']); cursor = by_id.get(cursor['parent'])
            if chain != ['understanding_assessed', 'reading_reported', 'delivered', 'selected']:
                reasons.append('incomplete_active_evidence_chain')
            if last['detail']['verdict'] != 'pass': reasons.append('assessment_not_passed')
            if last['detail']['reviewer'] == agent: reasons.append('self_assessment_not_independent')
            if last['detail']['reviewer'] not in reviewers: reasons.append('reviewer_not_explicitly_trusted')
        rows.append({**key, 'selected': 'selected' in stages, 'delivered': 'delivered' in stages,
                     'reading_reported': 'reading_reported' in stages,
                     'states': {'selection': 'recorded' if 'selected' in stages else 'unknown',
                                'delivery': 'captured_bytes_exact' if 'delivered' in stages else 'unknown',
                                'reading': 'self_reported' if 'reading_reported' in stages else 'unknown',
                                'understanding': ('assessment_' + last['detail']['verdict'] + '_recorded') if last else 'not_demonstrated'},
                     'understanding': 'scoped_assessment_recorded' if last else 'not_demonstrated',
                     'assessment': {k: last['detail'][k] for k in ('reviewer', 'verdict', 'task_ref', 'rubric_ref', 'limits')} if last else None,
                     'assessment_event_id': last['event_id'] if last else None,
                     'active_event_ids': [e['event_id'] for e in active[-8:]],
                     'active_events_omitted': max(0, len(active)-8),
                     'reuse_eligible': not reasons, 'decision': 'eligible_optional_reuse' if not reasons else 'include',
                     'reasons': reasons})
    return {'ok': True, 'contract': CONTRACT, 'agent': agent, 'instance': instance, 'context': context,
            'purpose': purpose, 'scope': scope, 'retention': retention, 'protocols': rows,
            'identity_assurance': 'local_caller_asserted', 'internalization': 'not_measurable',
            'missing_evidence_means': 'unknown; false flags mean no recorded active evidence, not proof of non-exposure',
            'authority': 'none; current instructions, fresh reads and gates still apply',
            'legacy_events': 'not_promoted_to_evidence', 'automatic_omission': False}


def plan(con, docs, raw, subject, omit_reviewed=False, max_bytes=96000):
    if type(max_bytes) is not int or not 4096 <= max_bytes <= 128000:
        raise ValueError('plan max_bytes must be 4096..128000')
    packet = packet_document(raw, docs, next(iter(MANDATORY)))
    if packet['purpose'] != subject['purpose']:
        raise ValueError('packet purpose mismatch')
    report = status(con, docs, **subject)
    rows = {r['protocol']: r for r in report.pop('protocols')}
    included, omitted = [], list(packet['omissions'])
    decisions = []
    for d in packet['documents']:
        row = rows[d['slug']]
        remove = omit_reviewed and row['reuse_eligible']
        decisions.append({'protocol': d['slug'], 'revision': row['revision'], 'action': 'omit_reviewed_retained' if remove else 'include',
                          'reasons': row['reasons'], 'assessment_event_id': row['assessment_event_id']})
        if remove:
            omitted.append({'slug': d['slug'], 'path': d['path'], 'revision': d['revision'],
                            'reason': 'explicit_reviewed_retained_reuse', 'assessment_event_id': row['assessment_event_id']})
        else:
            included.append(d)
    out = {**report, 'contract': 'hapa.onboarding-context/v1', 'source_packet_sha256': digest(raw),
           'query': packet['query'], 'documents': included, 'omissions': omitted, 'decisions': decisions,
           'mode': 'explicit_optional_reuse' if omit_reviewed else 'audit_include',
           'required_external_reads': ['target README', 'target AGENTS', 'applicable fresh execution protocols'],
           'snapshot_only': True, 'max_bytes': max_bytes, 'actual_bytes': 0}
    for _ in range(10):
        size = len(canonical(out).encode())
        if size == out['actual_bytes']:
            break
        out['actual_bytes'] = size
    if len(canonical(out).encode()) != out['actual_bytes'] or size > max_bytes:
        raise ValueError('budget_insufficient; never drop required text to fit audit metadata')
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['record', 'status', 'plan'])
    p.add_argument('--source-root', required=True); p.add_argument('--manifest', required=True)
    p.add_argument('--db', type=Path, default=Path(os.environ.get('HAPA_SECOND_BRAIN_DB') or
        (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT'])/'live/hapa_second_brain.db')
         if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else Path(__file__).parent/'hapa_second_brain.db')))
    for k in ('agent', 'instance', 'context', 'purpose', 'scope'): p.add_argument('--'+k)
    p.add_argument('--file', type=Path); p.add_argument('--artifact', type=Path); p.add_argument('--packet', type=Path)
    p.add_argument('--apply', action='store_true'); p.add_argument('--omit-reviewed', action='store_true')
    p.add_argument('--retention', default='unknown', choices=['unknown', 'reported_retained'])
    p.add_argument('--trusted-reviewer', action='append', default=[])
    p.add_argument('--fresh-read', action='append', default=[])
    p.add_argument('--max-bytes', type=int, default=96000)
    a = p.parse_args()
    if a.command == 'record':
        if not a.file or a.packet or a.omit_reviewed or any(getattr(a, k) for k in ('agent', 'instance', 'context', 'purpose', 'scope')) or a.trusted_reviewer or a.fresh_read or a.retention != 'unknown':
            p.error('record takes identity/scope from one --file; --artifact optional by stage')
    elif a.apply or a.file or a.artifact or (a.command == 'status' and (a.packet or a.omit_reviewed)) or (a.command == 'plan' and not a.packet):
        p.error('status/plan are read-only; plan requires --packet')
    docs = load_documents(a.source_root, a.manifest)
    if a.db.is_symlink() or not a.db.is_file(): raise ValueError('existing owner DB required')
    with sqlite3.connect(a.db.resolve().as_uri()+('?mode=rw' if a.apply else '?mode=ro'), uri=True, timeout=3) as con:
        deadline = time.monotonic()+15
        con.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        if not a.apply: con.execute('PRAGMA query_only=ON')
        if a.command == 'record':
            artifact = regular(a.artifact, 262144) if a.artifact else None
            request = json.loads(regular(a.file, 16384))
            # CLI packet files conventionally end in one newline; document captures do not normalize.
            if request.get('stage') == 'selected' and artifact is not None: artifact = artifact.removesuffix('\n')
            result = record(con, docs, request, artifact, a.apply)
        else:
            subject = {k: getattr(a, k) for k in ('agent', 'instance', 'context', 'purpose', 'scope', 'retention')}
            subject.update(reviewers=a.trusted_reviewer, fresh=a.fresh_read)
            con.execute('BEGIN')  # status/plan observes a single ledger snapshot
            result = plan(con, docs, regular(a.packet, 64001).removesuffix('\n'), subject,
                          a.omit_reviewed, a.max_bytes) if a.command == 'plan' else status(con, docs, **subject)
    print(canonical(result))


if __name__ == '__main__':
    try: main()
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError, AttributeError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}), file=sys.stderr)
        sys.exit(1)
