"""Owner attribution annotations: default read-only plan; explicit transactional apply/revoke."""
import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

VERSION = 'hapa.attribution-annotation/v1'
PREDICATE = "target_type='article' AND source_system='seed_wiki_article'"
DDL = (
 """CREATE TABLE IF NOT EXISTS attribution_annotations (
 correction_id TEXT PRIMARY KEY, attribution_id TEXT NOT NULL,
 original_digest TEXT NOT NULL, basis TEXT NOT NULL, review_status TEXT NOT NULL,
 actor TEXT NOT NULL, run_id TEXT NOT NULL, reason TEXT NOT NULL,
 source_reference TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(attribution_id,basis), FOREIGN KEY(attribution_id)
 REFERENCES information_attributions(attribution_id))""",
 """CREATE TABLE IF NOT EXISTS attribution_annotation_revocations (
 correction_id TEXT PRIMARY KEY REFERENCES attribution_annotations(correction_id),
 annotation_digest TEXT NOT NULL, actor TEXT NOT NULL, run_id TEXT NOT NULL,
 reason TEXT NOT NULL, source_reference TEXT NOT NULL, created_at TEXT NOT NULL)""",
 *tuple(f"CREATE TRIGGER IF NOT EXISTS {table}_no_{op.lower()} BEFORE {op} ON {table} "
        "BEGIN SELECT RAISE(ABORT,'append-only annotations'); END"
        for table in ('attribution_annotations','attribution_annotation_revocations')
        for op in ('UPDATE','DELETE')),
)
SCHEMA = ';\n'.join(DDL)+';'


def initialize_schema(con):
    for statement in DDL:
        con.execute(statement)


def table_exists(con, name):
    return bool(con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def require_provenance(actor, run_id, reason, source_reference):
    if not all(isinstance(x, str) and x.strip() for x in [actor, run_id, reason, source_reference]):
        raise ValueError('actor/run/reason/source required')


def validate_plan(proposed):
    unsigned = {k:v for k,v in proposed.items() if k!='selection_digest'}
    if proposed.get('selection_digest') != digest(unsigned) or proposed.get('schema') != VERSION:
        raise ValueError('invalid or modified plan')


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode()).hexdigest()


def rows(con, query, params=()):
    cur = con.execute(query, params)
    return [dict(zip([d[0] for d in cur.description], row)) for row in cur.fetchall()]


def selected_rows(con):
    return rows(con, 'SELECT * FROM information_attributions WHERE '+PREDICATE+' ORDER BY attribution_id')


def plan(con):
    records = []
    for row in selected_rows(con):
        records.append({'attribution_id': row['attribution_id'], 'target_id': row['target_id'],
                        'role': row['role'], 'original_digest': digest(row),
                        'correction_id': digest([VERSION, row['attribution_id'], 'heuristic_seed_from_summary']),
                        'basis': 'heuristic_seed_from_summary',
                        'review_status': 'not_evidenced_by_seed'})
    result = {'schema': VERSION, 'predicate': PREDICATE, 'records': records,
              'count': len(records), 'target_count': len({r['target_id'] for r in records})}
    result['selection_digest'] = digest(result)
    return result


def readonly_plan(path):
    path = Path(path).resolve(strict=True)
    con = sqlite3.connect(path.as_uri()+'?mode=ro', uri=True, timeout=3)
    try:
        con.execute('PRAGMA query_only=ON')
        return plan(con)
    finally:
        con.close()


def assert_scratch(con):
    """No live application path: only memory or explicitly named /tmp fixture DB."""
    filename = con.execute('PRAGMA database_list').fetchone()[2]
    if filename:
        path = Path(filename).resolve()
        temp_roots = [Path('/tmp').resolve(), Path('/private/tmp').resolve()]
        if not path.name.endswith('.fixture.sqlite') or not any(r in path.parents for r in temp_roots):
            raise ValueError('writes restricted to disposable memory or /tmp *.fixture.sqlite')
    if con.in_transaction:
        raise ValueError('caller transaction must be finished')


def initialize_fixture(con):
    assert_scratch(con)
    con.execute('PRAGMA foreign_keys=ON')
    con.executescript(SCHEMA)


def apply_fixture(con, proposed, **provenance):
    assert_scratch(con)
    return apply_annotations(con, proposed, **provenance)


def apply_annotations(con, proposed, *, actor, run_id, reason, source_reference):
    if con.in_transaction:
        raise ValueError('caller transaction must be finished')
    require_provenance(actor, run_id, reason, source_reference)
    validate_plan(proposed)
    if not proposed.get('records'):raise ValueError('empty correction selection')
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('BEGIN IMMEDIATE')
    try:
        current = plan(con)
        if current != proposed:
            raise ValueError('stale selection, changed row, or changed scope')
        initialize_schema(con)
        inserted = 0
        for record in proposed['records']:
            original = rows(con, 'SELECT * FROM information_attributions WHERE attribution_id=?',
                            (record['attribution_id'],))[0]
            if original['role'] not in ('information_created', 'information_curated'):
                raise ValueError('unsupported seeded role')
            existing = rows(con, 'SELECT * FROM attribution_annotations WHERE attribution_id=? AND basis=?',
                            (record['attribution_id'], record['basis']))
            if existing:
                for key in ('correction_id', 'original_digest', 'basis', 'review_status'):
                    if existing[0][key] != record[key]:
                        raise ValueError('conflicting annotation')
                if existing[0]['reason'] != reason or existing[0]['source_reference'] != source_reference:
                    raise ValueError('conflicting correction provenance')
                continue
            con.execute('INSERT INTO attribution_annotations VALUES (?,?,?,?,?,?,?,?,?,?)',
                        (record['correction_id'], record['attribution_id'], record['original_digest'],
                         record['basis'], record['review_status'], actor, run_id, reason,
                         source_reference, datetime.now(timezone.utc).isoformat()))
            inserted += 1
        con.commit()
        return {'inserted': inserted, 'unchanged': len(proposed['records'])-inserted}
    except BaseException:
        con.rollback()
        raise


def annotate_record(con, original):
    annotations = rows(con, 'SELECT * FROM attribution_annotations WHERE attribution_id=? ORDER BY correction_id',
                       (original['attribution_id'],)) if table_exists(con,'attribution_annotations') else []
    revocations = []
    for annotation in annotations:
        found = rows(con,'SELECT * FROM attribution_annotation_revocations WHERE correction_id=?',
                     (annotation['correction_id'],)) if table_exists(con,'attribution_annotation_revocations') else []
        revocations.extend(found)
    revoked = {r['correction_id'] for r in revocations if any(a['correction_id']==r['correction_id'] and digest(a)==r['annotation_digest'] for a in annotations)}
    active = [a for a in annotations if a['correction_id'] not in revoked]
    valid = [a for a in active if a['original_digest']==digest(original)]
    display = 'Original recorded attribution; verification requires source-specific evidence.'
    if valid:
        display = 'Heuristic seed: authorship/curation unverified by this seed; human review is not evidenced by this seed.'
    return {'original':original,'annotations':annotations,'revocations':revocations,
            'display':display,'stale_annotation':bool(active) and not bool(valid),
            'active_corrections':[a['correction_id'] for a in valid]}


def decorate_records(con, records):
    result=[]
    for record in records:
        record=dict(record)
        original=rows(con,'SELECT * FROM information_attributions WHERE attribution_id=?',
                      (record.get('attribution_id'),))
        if original:
            evidence=annotate_record(con,original[0])
            record['attribution_evidence']=evidence
            record['attribution_display']=evidence['display']
        result.append(record)
    return result


def effective_view(con, target_id):
    originals=rows(con,"SELECT * FROM information_attributions WHERE target_type='article' AND target_id=? ORDER BY attribution_id",(target_id,))
    return {'schema':VERSION,'target_id':target_id,
            'attributions':[annotate_record(con,o) for o in originals],
            'review_note':'Separate recorded review evidence remains intact; missing seed evidence does not mean never reviewed.'}


def revocation_plan(con, correction_ids):
    records=[]
    for correction_id in sorted(set(correction_ids)):
        found=rows(con,'SELECT * FROM attribution_annotations WHERE correction_id=?',(correction_id,))
        if not found:raise ValueError('unknown correction')
        records.append({'correction_id':correction_id,'annotation_digest':digest(found[0])})
    result={'schema':VERSION,'action':'revoke','records':records,'count':len(records)}
    result['selection_digest']=digest(result)
    return result


def revoke_annotations(con, proposed, *, actor, run_id, reason, source_reference):
    if con.in_transaction:raise ValueError('caller transaction must be finished')
    require_provenance(actor,run_id,reason,source_reference)
    validate_plan(proposed)
    if proposed.get('action')!='revoke':raise ValueError('not a revocation plan')
    if not proposed.get('records'):raise ValueError('empty revocation selection')
    con.execute('PRAGMA foreign_keys=ON')
    con.execute('BEGIN IMMEDIATE')
    try:
        current=revocation_plan(con,[r['correction_id'] for r in proposed['records']])
        if current!=proposed:raise ValueError('stale revocation selection')
        initialize_schema(con)
        inserted=0
        for record in proposed['records']:
            found=rows(con,'SELECT * FROM attribution_annotation_revocations WHERE correction_id=?',(record['correction_id'],))
            if found:
                if any(found[0][k]!=record[k] for k in ('correction_id','annotation_digest')) or found[0]['reason']!=reason or found[0]['source_reference']!=source_reference:
                    raise ValueError('conflicting revocation provenance')
                continue
            con.execute('INSERT INTO attribution_annotation_revocations VALUES (?,?,?,?,?,?,?)',
                        (record['correction_id'],record['annotation_digest'],actor,run_id,reason,source_reference,datetime.now(timezone.utc).isoformat()))
            inserted+=1
        con.commit()
        return {'inserted':inserted,'unchanged':len(proposed['records'])-inserted}
    except BaseException:
        con.rollback()
        raise


def export_view(view):
    """JSON view/export share identical original+annotation semantics."""
    return canonical(view)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',required=True)
    action=parser.add_mutually_exclusive_group()
    action.add_argument('--apply-plan')
    action.add_argument('--revoke-plan')
    action.add_argument('--revocation-plan',help='existing correction plan file; produce read-only revocation plan')
    parser.add_argument('--actor');parser.add_argument('--run-id')
    parser.add_argument('--reason');parser.add_argument('--source-reference')
    args=parser.parse_args()
    if not any((args.apply_plan,args.revoke_plan,args.revocation_plan)):
        print(json.dumps(readonly_plan(args.db),indent=2));return
    db=Path(args.db).resolve(strict=True)
    writable=bool(args.apply_plan or args.revoke_plan)
    con=sqlite3.connect(db.as_uri()+('?mode=rw' if writable else '?mode=ro'),uri=True,timeout=3)
    try:
        con.execute('PRAGMA foreign_keys=ON')
        if not writable:
            con.execute('PRAGMA query_only=ON')
            old=json.loads(Path(args.revocation_plan).read_text())
            result=revocation_plan(con,[r['correction_id'] for r in old['records']])
        else:
            proposed=json.loads(Path(args.apply_plan or args.revoke_plan).read_text())
            operation=apply_annotations if args.apply_plan else revoke_annotations
            result=operation(con,proposed,actor=args.actor,run_id=args.run_id,reason=args.reason,source_reference=args.source_reference)
        print(json.dumps(result,indent=2))
    finally:con.close()


if __name__=='__main__':main()
