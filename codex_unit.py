"""Run from the contribution owner via python3 -B - ... < codex_unit.py.

Preview or verify up to four pinned single-input rollouts. Optional --receipts
prepares the owner's normal contribution_sources format outside Git. Never
opens the owner database for writing or starts a decoder.
"""
import argparse
import collections
import contextlib
import json
import os
from pathlib import Path
import re
import sqlite3
import time

import contribution_sources as cs


def check(condition):
    if not condition:
        raise ValueError('unit mismatch')


def verify(db, tid, pair, version, tag):
    key = cs.digest(json.dumps(['codex', tid, str(tag[0])], separators=(',', ':')))
    rows = db.execute("""SELECT * FROM contribution_occurrences
                         WHERE platform='codex' AND thread_ref=?""", (tid,)).fetchall()
    threads = db.execute("""SELECT thread_id FROM ai_chat_threads WHERE platform='codex'
                            AND external_thread_id IN (?,?)""", (tid, 'contribution:' + tid)).fetchall()
    if not rows:
        check(not threads)
        return 'pending'
    check(len(rows) == len(threads) == 1)
    row = rows[0]
    check(row['event_key'] == key and row['source_digest'] == version and row['is_complete']
          and row['prompt_digest'] == tag[3] and row['response_digest'] == tag[8]
          and row['response_count'] == tag[6] and row['disposition'] == 'input')
    turns = db.execute('SELECT * FROM ai_chat_turns WHERE thread_id=?', (threads[0][0],)).fetchall()
    check(len(turns) == 1 and turns[0]['turn_id'] == row['turn_id']
          and turns[0]['user_message_id'] == row['message_id'])
    ids = [row['message_id']] + json.loads(turns[0]['response_message_ids_json'])
    actual = db.execute("""SELECT * FROM ai_chat_messages WHERE thread_id=?
                           ORDER BY message_index""", (threads[0][0],)).fetchall()
    check(len(actual) == len(ids) == len(pair.replies) + 1)
    for i, (item, source) in enumerate(zip(actual, [pair.user] + pair.replies)):
        check(item['message_id'] == ids[i] and item['message_index'] == i
              and item['external_message_id'] == source.key and item['platform'] == 'codex'
              and item['role'] == ('assistant' if i else 'user')
              and item['content_text'] == source.body and item['content_sha256'] == cs.digest(source.body)
              and json.loads(item['metadata_json'])['revision'] == version)
    check(db.execute('SELECT count(*) FROM hapa_turn_cards WHERE turn_id=?',
                     (row['turn_id'],)).fetchone()[0] == 1)
    return 'paired_and_card_verified'


def prepare(args):
    check(args.pins.stat().st_size <= 1024)
    lines = args.pins.read_text().splitlines()
    check(0 < len(lines) <= 4 and all(re.fullmatch('[a-f0-9]{64}:[a-f0-9]{64}', s) for s in lines))
    pins = dict(s.split(':') for s in lines)
    check(len(pins) == len(lines))
    files = [r for r in cs.registered_files(args.codex_home) if cs.digest(r[0]) in pins]
    check(len(files) == len(pins) == len({r[0] for r in files}))
    check(all(origin == 'user' and path and path.suffix == '.jsonl' and path.stat().st_size <= 4 << 20
              for _, origin, path in files))
    rows = cs.frozen(files)
    state = collections.Counter()
    receipts = {}
    with contextlib.closing(cs.ro(args.db)) as db:
        db.execute('BEGIN')
        for item, (tid, origin, path) in zip(rows, files):
            counts = collections.Counter()
            events = cs.source_events(path, None, item['size'], time.monotonic() + 30, counts)
            pairs = cs.codex_pairs(events, origin, counts)
            check(not counts['incompleteTail'] and counts['digest'] == pins[cs.digest(tid)]
                  and counts['decodedBytes'] == item['size'] and len(pairs) == 1)
            pair = pairs[0]
            check(pair.terminal and pair.disposition == 'input' and pair.replies
                  and pair.replies[-1].phase == 'final_answer'
                  and all(m.body and cs.brain.scrub_sensitive_text(m.body) == m.body
                          for m in [pair.user] + pair.replies))
            tag = cs.compact(pair)
            check(tag[5] and tag[7])
            state[verify(db, tid, pair, counts['digest'], tag)] += 1
            state['assistant_messages'] += len(pair.replies)
            receipts[cs.digest(tid) + '.json'] = dict(item=item, counts=counts, inputs=[tag])
    check(cs.frozen(files) == rows)
    if args.receipts:
        folder = args.receipts.resolve(strict=True)
        check(folder.is_dir() and not folder.stat().st_mode & 0o077
              and not any((p / '.git').exists() for p in (folder, *folder.parents)))
        scope = dict(rows=rows, sources={'user': len(rows)}, version=cs.digest(Path(cs.__file__).read_text()))
        # Publish scope last. Reuse exactly matching units on a resumed preparation.
        receipts['scope.json'] = scope
        check(all(p.name in receipts and p.is_file() and not p.is_symlink() for p in folder.iterdir()))
        for name, data in receipts.items():
            path = folder / name
            if path.exists():
                check(json.loads(path.read_text()) == data)
            else:
                check(not (folder / 'scope.json').exists())
                cs.atomic(path, data)
    return dict(scope='pinned_codex_visible_pairs', units=len(rows), status=dict(state),
                cohort=cs.digest(json.dumps(pins, sort_keys=True)), receipts=bool(args.receipts))


if __name__ == '__main__':
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('db', 'pins', 'codex-home', 'receipts'):
        parser.add_argument('--' + name, type=Path, required=name != 'receipts')
    try:
        print(json.dumps(prepare(parser.parse_args())))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError, AttributeError):
        print(json.dumps(dict(ok=False, error='held_source_or_owner_mismatch')))
        raise SystemExit(2)
