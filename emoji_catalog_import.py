"""Explicit, resumable import of a hash-pinned complete keyboard snapshot.

No network or children. Each entry is committed atomically through emoji_memory.
The import validates all input before any owner mutation. Nothing runs on view.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import sys

import emoji_memory as m


FILE_LIMIT = 32 * 1024 * 1024
SNAPSHOT_LIMIT = 64 * 1024 * 1024


def read_regular(path, limit):
    """One descriptor-bounded read; snapshot ancestors are operator-trusted."""
    path = Path(path)
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'snapshot_symlink_refused')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        before = os.fstat(fd)
        require(stat.S_ISREG(before.st_mode) and before.st_size <= limit, 'bounded_regular_snapshot_required')
        chunks = []
        length = 0
        while length <= limit:
            chunk = os.read(fd, min(1024 * 1024, limit + 1 - length))
            if not chunk:
                break
            chunks.append(chunk)
            length += len(chunk)
        raw = b''.join(chunks)
        after = os.fstat(fd)
    finally:
        os.close(fd)
    require(len(raw) <= limit, 'snapshot_file_size_limit')
    require((before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns), 'snapshot_changed_during_read')
    return raw


def require(condition, code):
    if not condition:
        raise m.EmojiError(code)


def load_snapshot_files(root):
    root = Path(root)
    manifest = json.loads(read_regular(root/'snapshot-manifest.json', 1024 * 1024))
    required = {'catalog.json','hapa-events.json','hapa-marks.json','verified-user-definitions.json',
                'unicode/emoji-test.txt','unicode/emoji-sequences.txt','unicode/emoji-zwj-sequences.txt',
                'unicode/emoji-variation-sequences.txt','unicode/LICENSE.txt'}
    require(isinstance(manifest, dict) and isinstance(manifest.get('files'), dict), 'invalid_snapshot_manifest')
    require(required <= set(manifest['files']) and len(manifest['files']) <= 64, 'snapshot_missing_required_hashes')
    contents = {}
    total = 0
    for name, ref in manifest['files'].items():
        p = root/name
        require(p.resolve().is_relative_to(root.resolve()), 'snapshot_path_outside_root')
        raw = read_regular(p, min(FILE_LIMIT, SNAPSHOT_LIMIT - total))
        total += len(raw)
        require(len(raw) == ref['bytes'] and hashlib.sha256(raw).hexdigest() == ref['sha256'], 'snapshot_hash_mismatch')
        contents[name] = raw
    return manifest, contents


def load_snapshot(root):
    manifest, contents = load_snapshot_files(root)
    catalog = json.loads(contents['catalog.json'])
    require(catalog['unicodeVersion'] == '18.0', 'unsupported_catalog_version')
    raw_files = {}
    for source in catalog['sources']:
        require(isinstance(source['file'], str) and '/' not in source['file'] and source['file'] not in ('.', '..'), 'upstream_path_outside_root')
        raw = contents['unicode/' + source['file']]
        require(len(raw) == source['bytes'] and hashlib.sha256(raw).hexdigest() == source['sha256'], 'upstream_hash_mismatch')
        raw_files[source['file']] = raw.decode('utf-8')
    expected = {}
    counts = Counter()
    for n,line in enumerate(raw_files['emoji-test.txt'].splitlines(),1):
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([0-9A-F ]+)\s*;\s*([\w-]+)\s*#\s*(\S+)\s+E([\d.]+)\s+(.+)',line)
        require(bool(match),'unparsed_official_test_row')
        cp,status,glyph,version,name = match.groups()
        seq = ''.join(chr(int(c,16)) for c in cp.split())
        require(seq == glyph and seq not in expected,'duplicate_or_mismatched_official_row')
        expected[seq] = {'id':'-'.join(cp.split()),'status':status,'sourceLine':n,'sourceFile':'emoji-test.txt','name':name}
        counts[status] += 1
    variation_rows = 0
    for n,line in enumerate(raw_files['emoji-variation-sequences.txt'].splitlines(),1):
        if not line or line.startswith('#'):
            continue
        match = re.fullmatch(r'([0-9A-F ]+)\s*;\s*(text style|emoji style);\s*#.*',line)
        require(bool(match),'unparsed_official_variation_row')
        cp,style = match.groups()
        seq = ''.join(chr(int(c,16)) for c in cp.split())
        variation_rows += 1
        expected.setdefault(seq, {'id':'-'.join(cp.split()),'status':'text-presentation' if style=='text style' else 'emoji-presentation',
                                  'sourceLine':n,'sourceFile':'emoji-variation-sequences.txt'})
    require(dict(counts) == catalog['counts'] == {'fully-qualified':3963,'minimally-qualified':1029,'unqualified':243,'component':9}, 'official_test_count_mismatch')
    require(variation_rows == catalog['variationRows'] == 742,'variation_count_mismatch')
    entries = catalog['entries']
    require(len(entries) == len(expected) == catalog['total'] == 5779,'catalog_total_mismatch')
    require({e['emoji'] for e in entries} == set(expected),'catalog_coverage_mismatch')
    for entry in entries:
        e = expected[entry['emoji']]
        require(all(entry.get(k,'emoji-test.txt' if k=='sourceFile' else None)==v for k,v in e.items()),'catalog_row_mismatch')
        require(entry['codepoints'] == e['id'].split('-'),'catalog_codepoint_mismatch')
    rgi = set()
    for filename in ('emoji-sequences.txt','emoji-zwj-sequences.txt'):
        for line in raw_files[filename].splitlines():
            if not line or line.startswith('#'):
                continue
            cp = line.split(';')[0].strip()
            if '..' in cp:
                lo,hi = [int(c,16) for c in cp.split('..')]
                rgi.update(f'{c:04X}' for c in range(lo,hi+1))
            else:
                rgi.add('-'.join(cp.split()))
    require({e['id'] for e in entries if e['status'] in ('fully-qualified','component')} == rgi,'rgi_coverage_mismatch')
    return catalog,manifest,contents


def plan_snapshot(root):
    root = Path(root)
    catalog,manifest,contents = load_snapshot(root)
    import_id = 'emoji-import:' + m.sha(manifest)
    plans = []
    source_by_file = {s['file']:s for s in catalog['sources']}
    for e in catalog['entries']:
        source = source_by_file[e.get('sourceFile','emoji-test.txt')]
        plans.append({'namespace':'unicode:emoji','text':e['emoji'],'key':'unicode:'+e['id'],
                      'definition':{'name':e['name'],'meaning':f"Unicode Emoji {catalog['unicodeVersion']} catalog entry; {e['status']}.",
                                    'aliases':[], 'metadata':{'unicodeVersion':catalog['unicodeVersion'],'catalogEntry':e,
                                                             'catalogDigest':manifest['files']['catalog.json']['sha256'],
                                                             'upstreamOwner':'Unicode, Inc.','upstreamSources':catalog['sources']}},
                      'sources':[{'owner':'unicode','id':source['url']+'#L'+str(e['sourceLine']),'revision':catalog['unicodeVersion'],
                                  'digest':source['sha256'],'uri':source['url'],'line':e['sourceLine']}], 'supersedesKeys':[]})
    for filename, field in (('hapa-events.json','emoji'),('hapa-marks.json','text')):
        data = json.loads(contents[filename])
        for e in data['events']:
            plans.append({'namespace':'hapa:mark','text':e[field],'key':'hapa:'+e['id'],
                          'definition':{'name':e['name'],'meaning':e['meaning'],'aliases':e.get('aliases',[]),
                                        'metadata':{'originalAssertion':e,'nativeOwnerUnchanged':True,'sourceFile':filename}},
                          'sources':[{'owner':'hapa-emoji-keyboard','id':e['id'],'revision':manifest['files'][filename]['sha256'],
                                      'digest':manifest['files'][filename]['sha256'],'sourceAssertion':e['source']}],
                          'supersedesKeys':['hapa:'+k for k in e.get('supersedes',[])]})
    definitions = json.loads(contents['verified-user-definitions.json'])
    for e in definitions['definitions']:
        plans.append({'namespace':'user:emoji-string','text':e['text'],'key':'user:'+e['id'],
                      'definition':{'name':e['name'],'meaning':e['meaning'],'aliases':e.get('aliases',[]),
                                    'metadata':{'compositionId':e['id'],'origin':'user-defined-composition','sourceQuote':e['sourceQuote'],
                                                'qualification':'Does not assert Cairn bootstrap qualification or authority.'}},
                      'sources':[e['source']], 'supersedesKeys':[]})
    require(len({p['key'] for p in plans})==len(plans),'duplicate_source_assertion_key')
    keys = {p['key']:p for p in plans}
    # Preserve source order. A supersession must point to an earlier same-carrier assertion.
    seen = set()
    for p in plans:
        for k in p['supersedesKeys']:
            require(k in seen and keys[k]['namespace']==p['namespace'] and keys[k]['text']==p['text'],'invalid_source_supersession')
        seen.add(p['key'])
    return import_id,manifest,plans


def import_one(con, plan, import_id, actor, apply):
    key = m.identity_key(plan['namespace'],plan['text'])
    operation = 'import-event:' + m.sha({'importId':import_id,'assertionKey':plan['key']})
    request_digest = m.sha({'importId':import_id,'plan':plan,'actor':actor})
    present = m.schema(con,create=apply)
    prior = m.existing_operation(con,operation,request_digest) if present else None
    if prior:
        return prior,True
    exists = present and con.execute('SELECT 1 FROM emoji_identities WHERE identity_id=?',(key,)).fetchone()
    current = m.head(con,key) if exists else {'revision':0,'digest':None}
    if not exists and apply:
        f = m.sequence_fields(plan['namespace'],plan['text'])
        con.execute('INSERT INTO emoji_identities VALUES (?,?,?,?,?,?)',(key,f['namespace'],f['text'],m.canonical(f['codepoints']),f['familyId'],m.now()))
    supersedes = []
    if apply:
        for source_key in plan['supersedesKeys']:
            source_op = 'import-event:' + m.sha({'importId':import_id,'assertionKey':source_key})
            prior_source = con.execute('SELECT digest FROM emoji_memory_events WHERE operation_id=? AND identity_id=?',(source_op,key)).fetchone()
            require(prior_source is not None,'superseded_source_event_missing')
            supersedes.append(prior_source[0])
    request = {'operationId':operation,'actor':actor,'sources':plan['sources'],'supersedes':supersedes}
    m.provenance(request)
    m.definition(plan['definition'])
    event = m.record_event(con,request,key,'definition',plan['definition'],current,request_digest,apply)
    return event,False


def import_snapshot(root, db, actor, apply=False, progress=None):
    import_id,manifest,plans = plan_snapshot(root)
    # Refuse malformed input before the first independently committed entry.
    # Storage failures remain resumable; invalid later input cannot half-import.
    for plan in plans:
        m.identity_key(plan['namespace'], plan['text'])
        m.definition(plan['definition'])
        m.provenance({'operationId':plan['key'], 'actor':actor, 'sources':plan['sources']})
        m.canonical(plan).encode('utf-8')
    expected = Counter(p['namespace'] for p in plans)
    identities = {m.identity_key(p['namespace'],p['text']) for p in plans}
    report = {'ok':True,'contract':m.CONTRACT,'importId':import_id,'applied':apply,'expectedEvents':len(plans),
              'expectedIdentities':len(identities),'byNamespaceEvents':dict(expected),'inserted':0,'planned':0,'alreadyPresent':0,
              'processed':0,'errors':[],'remaining':len(plans),'coverageComplete':False}
    for p in plans:
        try:
            with m.database(db,write=apply) as con:
                _, existed = import_one(con,p,import_id,actor,apply)
            report['alreadyPresent' if existed else 'inserted' if apply else 'planned'] += 1
        except (m.EmojiError,sqlite3.Error,OSError,ValueError,TypeError) as e:
            report['errors'].append({'key':p['key'],'identityId':m.identity_key(p['namespace'],p['text']),
                                     'error':getattr(e,'code','storage_or_input_error')})
        report['processed'] += 1
        report['remaining'] -= 1
        if progress and report['processed'] % 500 == 0:
            progress(report)
    report['ok'] = not report['errors']
    report['coverageComplete'] = report['ok'] and apply
    if apply and report['ok']:
        try:
            with m.database(db,write=True) as con:
                m.schema(con)
                # Reconcile every expected operation and exact identity before certifying complete.
                for p in plans:
                    event, existed = import_one(con,p,import_id,actor,False)
                    require(existed and event['identityId']==m.identity_key(p['namespace'],p['text']),'import_reconciliation_failed')
                receipt = {'importId':import_id,'expectedEvents':len(plans),'expectedIdentities':len(identities),
                           'coverageComplete':True,'sourceManifest':manifest,'actor':actor,'completedAt':m.now()}
                old = con.execute('SELECT manifest_json FROM emoji_catalog_imports WHERE import_id=?',(import_id,)).fetchone()
                if not old:
                    con.execute('INSERT INTO emoji_catalog_imports VALUES (?,?,?)',(import_id,m.canonical(receipt),receipt['completedAt']))
        except (m.EmojiError,sqlite3.Error,OSError,ValueError,TypeError) as e:
            report.update(ok=False,coverageComplete=False)
            report['errors'].append({'stage':'reconciliation','error':getattr(e,'code','storage_or_input_error')})
    return report


def main():
    p=m.Parser(description=__doc__)
    p.add_argument('--snapshot',type=Path,required=True)
    p.add_argument('--db',type=Path,required=True)
    p.add_argument('--actor-id',required=True)
    p.add_argument('--instance-id',required=True)
    p.add_argument('--apply',action='store_true')
    try:
        args=p.parse_args()
        result=import_snapshot(args.snapshot,args.db,{'actorId':args.actor_id,'instanceId':args.instance_id},args.apply,
                               progress=lambda r: print(m.canonical({'processed':r['processed'],'total':r['expectedEvents'],'errors':len(r['errors'])}),file=sys.stderr))
    except (m.EmojiError,OSError,sqlite3.Error,ValueError,TypeError,KeyError) as e:
        result={'ok':False,'contract':m.CONTRACT,'error':getattr(e,'code','snapshot_or_storage_error')}
    print(m.canonical(result))
    return 0 if result['ok'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
