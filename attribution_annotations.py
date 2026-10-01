"""Owner prototype: read-only live plan; annotation writes only in scratch fixtures."""
import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

VERSION = 'hapa.attribution-annotation/v1'
PREDICATE = "target_type='article' AND source_system='seed_wiki_article'"
SCHEMA = '''CREATE TABLE IF NOT EXISTS attribution_annotations (
 correction_id TEXT PRIMARY KEY, attribution_id TEXT NOT NULL,
 original_digest TEXT NOT NULL, basis TEXT NOT NULL, review_status TEXT NOT NULL,
 actor TEXT NOT NULL, run_id TEXT NOT NULL, reason TEXT NOT NULL,
 source_reference TEXT NOT NULL, created_at TEXT NOT NULL,
 UNIQUE(attribution_id,basis), FOREIGN KEY(attribution_id)
 REFERENCES information_attributions(attribution_id));
 CREATE TRIGGER IF NOT EXISTS attribution_annotations_no_update BEFORE UPDATE ON
 attribution_annotations BEGIN SELECT RAISE(ABORT,'append-only annotations'); END;
 CREATE TRIGGER IF NOT EXISTS attribution_annotations_no_delete BEFORE DELETE ON
 attribution_annotations BEGIN SELECT RAISE(ABORT,'append-only annotations'); END;'''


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


def apply_fixture(con, proposed, *, actor, run_id, reason, source_reference):
    assert_scratch(con)
    if not all(isinstance(x, str) and x.strip() for x in [actor, run_id, reason, source_reference]):
        raise ValueError('actor/run/reason/source required')
    unsigned = {k:v for k,v in proposed.items() if k!='selection_digest'}
    if proposed.get('selection_digest') != digest(unsigned) or proposed.get('schema') != VERSION:
        raise ValueError('invalid or modified plan')
    con.execute('BEGIN IMMEDIATE')
    try:
        current = plan(con)
        if current != proposed:
            raise ValueError('stale selection, changed row, or changed scope')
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


def effective_view(con, target_id):
    originals = rows(con, "SELECT * FROM information_attributions WHERE target_type='article' AND target_id=? ORDER BY attribution_id", (target_id,))
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attribution_annotations'").fetchone()
    result = []
    for original in originals:
        annotations = rows(con, 'SELECT * FROM attribution_annotations WHERE attribution_id=? ORDER BY correction_id', (original['attribution_id'],)) if exists else []
        valid = [a for a in annotations if a['original_digest']==digest(original)]
        display = 'Original recorded attribution; verification requires source-specific evidence.'
        if valid:
            display = 'Heuristic seed: authorship/curation unverified by this seed; human review is not evidenced by this seed.'
        result.append({'original': original, 'annotations': annotations, 'display': display,
                       'stale_annotation': bool(annotations) and not bool(valid)})
    return {'schema': VERSION, 'target_id': target_id, 'attributions': result,
            'review_note': 'Separate recorded review evidence remains intact; missing seed evidence does not mean never reviewed.'}


def export_view(view):
    """JSON view/export share identical original+annotation semantics."""
    return canonical(view)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True)
    args = parser.parse_args()
    print(json.dumps(readonly_plan(args.db), indent=2))


if __name__ == '__main__':
    main()
