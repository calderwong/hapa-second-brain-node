"""Local reconciliation of digest-named connector pages and a frozen anchor audit.

A transport end alone never establishes a denominator. No network or inference.
The optional owner repair admits only missing, unpaired, exact text prompts.
"""
import argparse
import collections
import contextlib
import datetime
import hashlib
import json
from pathlib import Path
import sqlite3

import second_brain as brain


def require(ok):
    if not ok:
        raise ValueError("invalid or changed evidence")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(',', ':'), allow_nan=False).encode())


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def document(path, cap):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= cap)
    with path.open('rb') as f:
        data = f.read(cap + 1)
    require(len(data) <= cap)
    return sha(data), json.loads(data, object_pairs_hook=unique)


def clipped(obj):
    if isinstance(obj, list):
        return any(map(clipped, obj))
    if isinstance(obj, dict):
        return any(obj.get(k) for k in ('truncated', 'content_omitted', 'nextItemCursor')) or any(
            map(clipped, obj.values()))
    return False


def capture(pages, expected=None, *, resumed=()):
    """Check ONE frozen newest-first chain against independent ordered evidence.

    expected contains the inventory's thread, updatedAt, and ordered members
    (turn, item, type, turn digest including item bodies and parent metadata).
    A resumed cursor may repeat an identical suffix of whole turns once.
    """
    require(bool(pages))
    revision = pages[0]['response']['thread']['updatedAt']
    thread = pages[0]['response']['thread']['id']
    require(thread and revision is not None)
    wanted = None
    seen = set()
    turns = {}
    members = []
    items = set()
    overlap = 0
    for n, page in enumerate(pages):
        req, response = page['request'], page['response']
        block = response['page']
        require(page['schema'] == 'hapa.chatgpt-connector-page.v1'
                and req['threadId'] == response['thread']['id'] == thread
                and response['thread']['updatedAt'] == revision
                and req.get('cursor') == wanted and wanted not in seen
                and block['order'] == 'newest_first' and not clipped(response))
        seen.add(wanted)
        incoming = response['turns']
        require(isinstance(incoming, list) and incoming)
        skip = 0
        if wanted and wanted in resumed and incoming[0]['id'] in turns:
            prior = list(turns)
            suffix = prior[prior.index(incoming[0]['id']):]
            skip = len(suffix)
            require(skip < len(incoming) and [t['id'] for t in incoming[:skip]] == suffix
                    and all(digest(t) == turns[t['id']] for t in incoming[:skip]))
            overlap += skip
        for turn in incoming[skip:]:
            tid = turn['id']
            require(tid and tid not in turns and turn['items'])
            turns[tid] = digest(turn)
            for item in turn['items']:
                key = item['id']
                require(key and key not in items and item['type'])
                items.add(key)
                members.append([tid, key, item['type'], turns[tid]])
        wanted = block.get('nextCursor')
        more = n + 1 < len(pages)
        require(block['hasMore'] is more and
                ((isinstance(wanted, str) and wanted) if more else wanted is None))
    observed = dict(thread=thread, updatedAt=revision, members=members)
    return dict(status='inventory_match' if expected is not None and digest(expected) == digest(observed)
                else 'unproven' if expected is None else 'mismatch',
                commitments=digest(observed), turns=len(turns), items=len(items), overlap=overlap)


def connect(db, write=False):
    require(db.is_file() and not db.is_symlink())
    con = sqlite3.connect(db.resolve().as_uri() + ('?mode=rw' if write else '?mode=ro'),
                          uri=True, timeout=3, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute('pragma temp_store=memory')
    con.execute('pragma foreign_keys=on')
    if write:
        con.execute('pragma synchronous=full')
    else:
        con.execute('pragma query_only=on')
    return con


def anchors(audit):
    ids = [(t['thread'], a['external']) for t in audit['chatgpt_threads'] for a in t['anchors']]
    require(0 < len(ids) <= 128 and len(set(ids)) == len(ids)
            and all(isinstance(v, str) and v for pair in ids for v in pair))
    return set(ids)


def present(con, keys):
    native = [k for _, k in keys]
    sql = """SELECT h.external_thread_id, m.* FROM ai_chat_messages m
             JOIN ai_chat_threads h USING(thread_id)
             WHERE m.platform='chatgpt' AND h.platform='chatgpt' AND
             m.external_message_id IN (""" + ','.join('?' for _ in native) + ')'
    rows = {}
    for row in con.execute(sql, native):
        key = row['external_thread_id'].removeprefix('contribution:'), row['external_message_id']
        require(key in keys and key not in rows)
        rows[key] = row
    return rows


def visible(item):
    if item['type'] == 'agentMessage':
        return 'assistant', item.get('text')
    if item['type'] == 'userMessage':
        parts = item.get('content')
        if isinstance(parts, list):
            if not all(isinstance(v, dict) and isinstance(v.get('text'), str)
                       and v.get('type') in ('text', 'input_text') for v in parts):
                return 'user', None
            parts = '\n'.join(v['text'] for v in parts)
        return 'user', parts
    return 'other', None


def inbox(root, con, refs):
    root = root.resolve(strict=True)
    paths = sorted(root.glob('*/*.json'))
    require(0 < len(paths) <= 4096 and sum(p.stat().st_size for p in paths) <= 128 << 20)
    groups = collections.defaultdict(list)
    identities = collections.defaultdict(set)
    occurrences = collections.Counter()
    stamps = []
    for path in paths:
        require(path.resolve() == path)
        before = path.stat()
        pin, page = document(path, 4 << 20)
        tid = path.parent.name
        require(path.stem == pin and page['schema'] == 'hapa.chatgpt-connector-page.v1'
                and page['request']['threadId'] == page['response']['thread']['id'] == tid)
        groups[tid].append(page)
        stamps.append((pin, before.st_ino, before.st_size, before.st_mtime_ns))
        for turn in page['response']['turns']:
            for item in turn['items']:
                role, body = visible(item)
                identities[tid, item['id']].add((role, digest(body), digest(item), bool(clipped(item))))
                occurrences[role] += 1
    # Inspect every saved head separately. Ambiguous cursors never pick by mtime.
    chains = collections.Counter()
    for pages in groups.values():
        by_cursor = collections.defaultdict(list)
        for page in pages:
            by_cursor[page['request'].get('cursor')].append(page)
        if not by_cursor[None]:
            chains['missing_head'] += 1
        for head in by_cursor[None]:
            chain = [head]
            while True:
                cursor = chain[-1]['response']['page'].get('nextCursor')
                if not cursor or len(by_cursor[cursor]) != 1 or len(chain) >= len(pages):
                    break
                chain.append(by_cursor[cursor][0])
            try:
                status = capture(chain)['status']
            except (KeyError, TypeError, ValueError):
                status = 'invalid_or_partial'
            chains[status] += 1
            if len(chain) == 1 and len(head['response']['turns']) == 5 and not cursor:
                chains['five_turn_no_cursor'] += 1
    matches = collections.Counter()
    existing = collections.defaultdict(list)
    for row in con.execute("""SELECT h.external_thread_id,m.external_message_id,m.role,m.content_text
            FROM ai_chat_messages m JOIN ai_chat_threads h USING(thread_id)
            WHERE m.platform='chatgpt'"""):
        key = row[0].removeprefix('contribution:'), row[1]
        if key in identities:
            existing[key].append((row[2], digest(row[3])))
    for key, versions in identities.items():
        found = existing[key]
        if not found:
            matches['absent'] += 1
        elif len(found) > 1:
            matches['duplicate'] += 1
        elif any((role, body) == found[0] and body != digest(None) and not clip
                 for role, body, _, clip in versions):
            matches['one_visible_body_matches'] += 1
        else:
            matches['different_or_unverified'] += 1
    require(paths == sorted(root.glob('*/*.json')))
    for path, stamp in zip(paths, stamps):
        now = path.stat()
        require(stamp[1:] == (now.st_ino, now.st_size, now.st_mtime_ns))
    return dict(pages=len(paths), snapshot=digest([s[0] for s in stamps]), threads=len(groups),
                chains=dict(chains), items=len(identities), occurrences=dict(occurrences),
                variants=sum(len(v) > 1 for v in identities.values()),
                clipped_ids=sum(any(x[-1] for x in v) for v in identities.values()),
                anchors=len(refs & identities.keys()),
                missing_anchor_threads=len({t for t, _ in refs - identities.keys() if t in groups}),
                stored=dict(matches), denominator=None)


def eligible(audit, keys):
    candidates = {}
    seen = set()
    for msg in audit['additional_chatgpt_sources']:
        key = msg['thread_id'], msg['message_id']
        require(key in keys and key not in seen)
        seen.add(key)
        if (msg['role'] != 'user' or msg.get('content_omitted') is not False or clipped(msg)
                or msg.get('attachment_descriptors_only') != []):
            continue
        body = msg['text']
        require(isinstance(body, str) and body.strip() and len(body.encode()) <= 65536
                and msg['start_offset'] == 0 and msg['end_offset'] == len(body)
                and brain.scrub_sensitive_text(body) == body and msg['created_at'] and msg['updated_at'])
        candidates[key] = msg
    require(0 < len(candidates) <= 6)
    return candidates


def reconcile(con, audit, pin, apply=False):
    keys = anchors(audit)
    rows = present(con, keys)
    selected = eligible(audit, keys)
    missing = selected.keys() - rows.keys()
    # One atomic unit. An unrelated partial landing needs a fresh review.
    require(not missing or len(missing) == len(selected))
    pins = []
    for (tid, native), msg in selected.items():
        local = msg['local_thread_id']
        require(local == brain.stable_id('ai_thread', 'chatgpt', 'contribution:' + tid))
        thread = con.execute("""SELECT message_count FROM ai_chat_threads
              WHERE thread_id=? AND platform='chatgpt' AND external_thread_id=?""",
                             (local, 'contribution:' + tid)).fetchone()
        require(thread is not None)
        count = thread[0]
        require(tuple(con.execute("""SELECT count(*),count(distinct message_index),min(message_index),
                    max(message_index) FROM ai_chat_messages WHERE thread_id=?""",
                                  (local,)).fetchone()) == (count, count, 0, count - 1))
        event = sha(json.dumps(['chatgpt', tid, native], separators=(',', ':')).encode())
        mid = brain.stable_id('ai_msg', 'chatgpt', 'contribution', event, 'user', native, 0)
        body = msg['text']
        meta = dict(originalThread=tid, native=native, revision=digest(msg), audit=pin,
                    coverage='anchor_only', order='append_order', pairing='unknown')
        pins.append([tid, native, meta['revision'], sha(body.encode())])
        row = rows.get((tid, native))
        if row:
            require(row['message_id'] == mid and row['thread_id'] == local and row['role'] == 'user'
                    and row['content_text'] == body and row['content_sha256'] == sha(body.encode())
                    and row['created_at_source'] == msg['created_at']
                    and row['updated_at_source'] == msg['updated_at']
                    and json.loads(row['metadata_json']) == meta)
            continue
        require(not con.execute('SELECT 1 FROM ai_chat_messages WHERE message_id=?', (mid,)).fetchone()
                and not con.execute('SELECT 1 FROM contribution_occurrences WHERE event_key=?',
                                    (event,)).fetchone())
        if apply:
            brain.upsert_ai_chat_message(con, dict(
                message_id=mid, thread_id=local, platform='chatgpt', external_message_id=native,
                parent_message_id=None, role='user', author_name=None, model_slug=None,
                message_index=count, created_at_source=msg['created_at'], updated_at_source=msg['updated_at'],
                content_type='anchor_user_text', content_text=body, source_path='sha256:' + pin,
                source_link=None, metadata_json=json.dumps(meta, sort_keys=True)))
            require(con.execute("""UPDATE ai_chat_threads SET message_count=message_count+1
                  WHERE thread_id=? AND message_count=?""", (local, count)).rowcount == 1)
    return dict(anchors=len(keys), present=len(rows), missing=len(keys)-len(rows),
                membership=digest(sorted(keys)), absent_ids=digest(sorted(keys - rows.keys())),
                eligible=len(selected), pending=len(missing), cohort=digest(sorted(pins)),
                source=pin, denominator=None)


def stamp(path):
    st = path.stat()
    wal = Path(str(path) + '-wal')
    require(not wal.exists() or wal.stat().st_size == 0)
    return [st.st_ino, st.st_size, st.st_mtime_ns]


def validate_preimage(db, point):
    # Owner contribution_refresh.py --source certify-preimage format.
    require(point and point.stat().st_mode & 0o077 == 0 and not point.is_symlink())
    _, receipt = document(point / 'point.json', 16384)
    image = point / 'before.sqlite'
    require(receipt['before'] == stamp(db) and image.is_file() and not image.is_symlink()
            and not image.samefile(db) and image.stat().st_size == receipt['db'][0] == db.stat().st_size)
    state = [stamp(image), stamp(db)]
    for path in (image, db):
        h = hashlib.sha256()
        with path.open('rb') as source:
            for block in iter(lambda: source.read(1 << 20), b''):
                h.update(block)
        require(h.hexdigest() == receipt['db'][1])
    return state


def run(db, audit_path, pin, root=None, apply_cohort=None, point=None):
    actual, audit = document(audit_path, 1 << 20)
    require(actual == pin)
    with contextlib.closing(connect(db)) as con:
        con.execute('BEGIN')
        result = reconcile(con, audit, pin)
        if root:
            result['connector'] = inbox(root, con, anchors(audit))
    if apply_cohort is not None:
        require(not root and apply_cohort == result['cohort'])
        if result['pending']:
            state = validate_preimage(db, point)
            with contextlib.closing(connect(db, write=True)) as con:
                require(con.execute('pragma journal_mode').fetchone()[0] == 'wal')
                with con:
                    con.execute('BEGIN IMMEDIATE')
                    require(state == [stamp(point / 'before.sqlite'), stamp(db)])
                    require(not con.execute("""SELECT 1 FROM sqlite_master WHERE type='trigger'
                            AND tbl_name IN ('ai_chat_messages','ai_chat_threads')""").fetchone())
                    require(document(audit_path, 1 << 20)[0] == pin)
                    require(reconcile(con, audit, pin, True) == result)
                    after = reconcile(con, audit, pin)
                    require(after['pending'] == 0 and after['present'] == result['present'] + result['pending'])
            with contextlib.closing(connect(db)) as con:
                con.execute('BEGIN')
                result = reconcile(con, audit, pin)
                require(result == after)
    result['observed_utc'] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', type=Path, required=True)
    parser.add_argument('--audit', type=Path, required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--inbox', type=Path)
    parser.add_argument('--apply-cohort')
    parser.add_argument('--rollback', type=Path)
    args = parser.parse_args()
    try:
        report = run(args.db, args.audit, args.sha256, args.inbox, args.apply_cohort, args.rollback)
    except (ValueError, TypeError, OSError, KeyError, sqlite3.Error, RecursionError, AttributeError):
        print(json.dumps(dict(ok=False, error='evidence_or_owner_check_failed', action='inspect_read_only')))
        raise SystemExit(2)
    print(json.dumps(dict(ok=True, scope='anchor_check_only', **report), sort_keys=True))
