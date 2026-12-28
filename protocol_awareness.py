"""Finite Second Brain owner CLI: protocol exposure is evidence, not internalization.

Local OS access is the boundary. Agent/instance/context and evidence references
are caller assertions, never authentication or proof of a model's loaded state.
No network, child processes, import/build, timers or cross-owner writes.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys
import time
from protocol_catalog import load_documents, regular

CONTRACT = 'hapa.protocol-awareness/v1'
STAGES = {'presented', 'acknowledged', 'applied', 'challenged', 'invalidated'}
IDENT = re.compile(r'[A-Za-z0-9][A-Za-z0-9:._/-]{0,199}\Z')
DDL = [
    '''CREATE TABLE IF NOT EXISTS protocol_awareness_events (
       seq INTEGER PRIMARY KEY AUTOINCREMENT, event_id TEXT UNIQUE NOT NULL,
       agent TEXT NOT NULL, instance TEXT NOT NULL, context TEXT NOT NULL,
       protocol TEXT NOT NULL, revision TEXT NOT NULL, stage TEXT NOT NULL,
       event_key TEXT NOT NULL, payload_json TEXT NOT NULL, recorded_at TEXT NOT NULL,
       UNIQUE(agent,instance,context,event_key))''',
    '''CREATE INDEX IF NOT EXISTS protocol_awareness_lookup
       ON protocol_awareness_events(agent,protocol,seq)''',
    '''CREATE TRIGGER IF NOT EXISTS awareness_no_update BEFORE UPDATE ON protocol_awareness_events
       BEGIN SELECT RAISE(ABORT,'append-only awareness history'); END''',
    '''CREATE TRIGGER IF NOT EXISTS awareness_no_delete BEFORE DELETE ON protocol_awareness_events
       BEGIN SELECT RAISE(ABORT,'append-only awareness history'); END''',
]


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def exists(con):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='protocol_awareness_events'").fetchone())


def identity(agent, instance, context):
    if not all(isinstance(x, str) and IDENT.fullmatch(x) for x in (agent, instance, context)):
        raise ValueError('explicit bounded agent, instance and context IDs required')


def events(con, agent, protocol):
    if not exists(con):
        return []
    rows = con.execute('''SELECT payload_json,event_id FROM protocol_awareness_events
                          WHERE agent=? AND protocol=? ORDER BY seq LIMIT 1001''', (agent, protocol)).fetchall()
    if len(rows) > 1000:
        raise ValueError('awareness read ceiling reached; explicit pagination required')
    result = []
    for payload, event_id in rows:
        if 'aware:' + hashlib.sha256(payload.encode()).hexdigest() != event_id:
            raise ValueError('awareness payload integrity mismatch')
        result.append({**json.loads(payload), 'event_id': event_id})
    return result


def current_projection(con, doc):
    old = con.execute('SELECT title,body_md,related_json FROM wiki_articles WHERE slug=?', (doc['slug'],)).fetchone()
    if not old:
        return False
    return old[0] == doc['title'] and old[1] == doc['body'] and json.loads(old[2]).get('digest') == doc['digest']


def state(history, instance, context, revision):
    exact = [e for e in history if (e['instance'], e['context'], e['revision']) == (instance, context, revision)]
    active = []
    for e in exact:
        if e['stage'] == 'invalidated':
            active = []
        else:
            active.append(e)
    stages = {e['stage'] for e in active}
    return {'presented': 'presented' in stages, 'acknowledged': 'acknowledged' in stages,
            'application_recorded': 'applied' in stages,
            'challenge_recorded': any(e['stage'] == 'challenged' for e in exact),
            'invalidated': bool(exact and exact[-1]['stage'] == 'invalidated'),
            'active_receipt_ids': [e['event_id'] for e in active[-8:]],
            'active_receipts_omitted': max(0, len(active)-8)}


def status(con, docs, agent, instance, context):
    identity(agent, instance, context)
    rows = []
    for d in docs:
        history = events(con, agent, d['slug'])
        revision = d['metadata']['body_sha256']
        s = state(history, instance, context, revision)
        same_context = [e for e in history if (e['instance'], e['context']) == (instance, context)]
        if s['acknowledged']:
            action = 'reuse_if_still_retained_and_no_fresh_read_rule'
        elif s['presented']:
            action = 'read_and_acknowledge'
        elif s['invalidated']:
            action = 'reload_after_invalidation'
        elif same_context:
            action = 'read_changed_revision'
        elif history:
            action = 'reload_for_this_context'
        else:
            action = 'read'
        rows.append({'protocol': d['slug'], 'revision': revision, 'source_path': d['metadata']['source_path'],
                     'catalog_current': current_projection(con, d), **s,
                     'historical_events': len(history), 'next_action': action,
                     'context_residency': 'agent_reported' if s['acknowledged'] else 'unknown'})
    return {'ok': True, 'contract': CONTRACT, 'agent': agent, 'instance': instance, 'context': context,
            'internalization': 'not_measurable', 'authority': 'none; fresh gates remain required',
            'identity_assurance': 'local_caller_asserted', 'protocols': rows}


def validate(event):
    required = {'agent', 'instance', 'context', 'protocol', 'revision', 'stage', 'event_key', 'evidence_ref'}
    if not isinstance(event, dict) or set(event)-required-{'reflection'} or required-set(event):
        raise ValueError('unexpected or missing event fields')
    identity(event['agent'], event['instance'], event['context'])
    if not all(isinstance(event[k], str) and IDENT.fullmatch(event[k]) for k in ('protocol', 'event_key')):
        raise ValueError('invalid protocol or event key')
    if not isinstance(event['revision'], str) or not re.fullmatch(r'[a-f0-9]{64}', event['revision']):
        raise ValueError('revision must be exact body SHA-256, without prefix')
    if event['stage'] not in STAGES:
        raise ValueError('unknown exposure stage; internalized is not a supported claim')
    if not isinstance(event['evidence_ref'], str) or not 1 <= len(event['evidence_ref']) <= 1024:
        raise ValueError('bounded evidence pointer required; do not include raw context')
    reflection = event.get('reflection', {})
    if event['stage'] in {'acknowledged', 'challenged'}:
        if not isinstance(reflection, dict) or set(reflection) != {'purpose', 'application', 'question'}:
            raise ValueError('purpose/application/question reflection required')
        if not all(isinstance(v, str) and v.strip() and len(v) <= 1200 for v in reflection.values()):
            raise ValueError('bounded nonempty reflection fields required')
    elif reflection:
        raise ValueError('reflection belongs to acknowledgement/challenge')
    if len(canonical(event).encode()) > 8192:
        raise ValueError('event exceeds 8 KiB')


def record(con, docs, event, apply=False):
    validate(event)
    payload = canonical(event)
    event_id = 'aware:' + hashlib.sha256(payload.encode()).hexdigest()
    con.execute('BEGIN IMMEDIATE' if apply else 'BEGIN')
    try:
        if exists(con):
            prior = con.execute('''SELECT event_id,payload_json FROM protocol_awareness_events
                  WHERE agent=? AND instance=? AND context=? AND event_key=?''',
                  tuple(event[k] for k in ('agent', 'instance', 'context', 'event_key'))).fetchone()
            if prior:
                if tuple(prior) != (event_id, payload):
                    raise ValueError('event key conflict; preserve original and use a new key')
                con.commit()
                return {'ok': True, 'state': 'already_recorded', 'event_id': event_id, 'not_current_state': True}
        doc = next((d for d in docs if d['slug'] == event['protocol']), None)
        if not doc or event['revision'] != doc['metadata']['body_sha256']:
            raise ValueError('unknown protocol or stale source revision; re-read source')
        if not current_projection(con, doc):
            raise ValueError('protocol catalog stale/missing; scoped owner indexing required')
        s = state(events(con, event['agent'], event['protocol']), event['instance'], event['context'], event['revision'])
        if event['stage'] in {'acknowledged', 'challenged'} and not s['presented']:
            raise ValueError('exact document presentation required in this context')
        if event['stage'] == 'applied' and not s['acknowledged']:
            raise ValueError('current-context acknowledgement required before application record')
        if apply:
            for sql in DDL:
                con.execute(sql)
            con.execute('''INSERT INTO protocol_awareness_events
                (event_id,agent,instance,context,protocol,revision,stage,event_key,payload_json,recorded_at)
                VALUES (?,?,?,?,?,?,?,?,?,?)''',
                (event_id, *(event[k] for k in ('agent', 'instance', 'context', 'protocol', 'revision', 'stage', 'event_key')),
                 payload, datetime.now(timezone.utc).isoformat()))
            if con.execute('SELECT payload_json FROM protocol_awareness_events WHERE event_id=?', (event_id,)).fetchone()[0] != payload:
                raise ValueError('event readback mismatch')
        con.commit()
        return {'ok': True, 'contract': CONTRACT, 'event_id': event_id,
                'state': 'recorded_and_readback_verified' if apply else 'validated_dry_run',
                'stage': event['stage'], 'claim': 'caller_reported; not verified internalization'}
    except BaseException:
        con.rollback()
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('command', choices=['status', 'record'])
    p.add_argument('--source-root', required=True)
    p.add_argument('--manifest', required=True)
    p.add_argument('--db', type=Path, default=Path(os.environ.get('HAPA_SECOND_BRAIN_DB') or
        (str(Path(os.environ['HAPA_SECOND_BRAIN_DATA_ROOT'])/'live/hapa_second_brain.db')
         if os.environ.get('HAPA_SECOND_BRAIN_DATA_ROOT') else Path(__file__).parent/'hapa_second_brain.db')))
    p.add_argument('--agent'); p.add_argument('--instance'); p.add_argument('--context')
    p.add_argument('--file', type=Path); p.add_argument('--apply', action='store_true')
    a = p.parse_args()
    if a.command == 'status' and (a.apply or a.file):
        p.error('status is read-only')
    if a.command == 'record' and (not a.file or a.agent or a.instance or a.context):
        p.error('record takes identity from one explicit --file payload')
    docs = load_documents(a.source_root, a.manifest)
    if a.db.is_symlink() or not a.db.is_file():
        raise ValueError('existing owner database required; no autobuild')
    with sqlite3.connect(a.db.resolve().as_uri()+('?mode=rw' if a.apply else '?mode=ro'), uri=True, timeout=3) as con:
        deadline = time.monotonic()+15
        con.set_progress_handler(lambda: int(time.monotonic()>deadline), 10000)
        if not a.apply:
            con.execute('PRAGMA query_only=ON')
        if a.command == 'status':
            result = status(con, docs, a.agent, a.instance, a.context)
        else:
            result = record(con, docs, json.loads(regular(a.file, 8192)), a.apply)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError) as exc:
        print(json.dumps({'ok': False, 'error': str(exc)}), file=sys.stderr)
        sys.exit(1)
