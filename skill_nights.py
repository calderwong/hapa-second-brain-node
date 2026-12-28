"""New conversations every night: take them in, sort them, keep the counts.

`take` reads what a person wrote to Claude and to Codex since the last time and
adds it through the owner's own writers. `read` lets the installed local model
sort the new messages with the same three readings as the edition before.
`count` compiles a private index and the shareable counts. `back` takes one run
out again. Nothing here starts by itself, opens a connection or prints a word of
a conversation. `STOP` in the target folder holds everything.
"""
from __future__ import annotations

import argparse
from collections import Counter
from contextlib import closing, contextmanager
import fcntl
import functools
import gzip
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import claude_inputs as claude
import contribution_refresh as intake
import contribution_sources as cs
import second_brain as brain

SCHEMA = 'hapa.skill-nights/1'
ORIGINS = {'claude': claude.ORIGIN, 'codex': 'codex_archive'}
LABELS = {'claude': 'Anthropic Claude', 'codex': 'OpenAI Codex'}
TEXT = ('input', 'answer', 'unanswered')
FIELDS = {'database', 'target', 'claude_home', 'codex_home', 'decoder', 'harness', 'projects', 'take_after', 'sort_after'}
GROWTH = 1024**3  # The most one run may add to the database.


def configuration(path):
    path = Path(path).resolve(strict=True)
    raw = json.loads(path.read_bytes())
    if set(raw) != FIELDS:
        raise ValueError('settings_fields')
    if path.stat().st_mode & 0o077 or path.parent.stat().st_mode & 0o077 or any((p/'.git').exists() for p in path.parents):
        raise ValueError('private_folder_required')
    cfg = {k: v if k.endswith('_after') else Path(v).expanduser() for k, v in raw.items()}
    if cfg['target'].resolve() != path.parent:
        raise ValueError('settings_stay_beside_what_they_make')
    return cfg


def held(cfg):
    if (cfg['target']/'STOP').exists():
        raise SystemExit('Held: there is a file STOP in the folder of the nights.')


def lock(cfg):
    f = (cfg['target']/'night.lock').open('a')
    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    return f


def looking(db):
    """Read only. Without the two files beside it nobody can open the database that way, so here it opens as an owner who may not write."""
    try:
        c = cs.ro(db)
        c.execute('select 1 from sqlite_master').fetchone()
        return c
    except sqlite3.OperationalError:
        c = sqlite3.connect(Path(db).resolve(strict=True).as_uri()+'?mode=rw', uri=True, timeout=30)
        c.row_factory = sqlite3.Row
        c.execute('pragma query_only=on')
        return c


@contextmanager
def visit(db, apply):
    """The last writer to leave takes those two files along. A reader who leaves after it does not, so other readers still get in."""
    c = owner(db, apply)
    try:
        yield c
    finally:
        if apply:
            with closing(looking(db)):
                c.close()
        else:
            c.close()


def owner(db, apply):
    db = db.resolve(strict=True)
    if not apply:
        return looking(db)
    c = sqlite3.connect(db.as_uri()+'?mode=rw', uri=True, timeout=30)
    c.row_factory = sqlite3.Row
    if c.execute('pragma journal_mode').fetchone()[0] != 'wal':
        raise ValueError('expected_wal_owner')
    if not c.execute("select 1 from sqlite_master where name='contribution_occurrences'").fetchone():
        raise ValueError('expected_contribution_owner')
    for p in ('foreign_keys=on', 'synchronous=full', 'temp_store=memory', 'cache_size=-49152'):
        c.execute('pragma '+p)
    size = c.execute('pragma page_size').fetchone()[0]
    c.execute(f'pragma max_page_count={c.execute("pragma page_count").fetchone()[0]+GROWTH//size}')
    return c


def store(path, value):
    pending = path.with_name(path.name+'.pending')
    raw = json.dumps(value, ensure_ascii=False, separators=(',', ':'), sort_keys=True).encode()
    pending.write_bytes(gzip.compress(raw, mtime=0) if path.suffix == '.gz' else raw)
    pending.replace(path)


def load(path, default=None):
    if not path.exists():
        return default
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == '.gz' else raw)


# ---- take

def claude_records(cfg, cursors):
    from concurrent.futures import ProcessPoolExecutor
    due = []
    for f in claude.files(cfg['claude_home']):
        had, stat = cursors.get(str(f)), f.stat()
        if had and had['inode'] == stat.st_ino and had['size'] == stat.st_size:
            continue
        due.append((f, had['at'] if had and had['inode'] == stat.st_ino and had['size'] <= stat.st_size else 0))
    due.sort(key=lambda x: -x[0].stat().st_size)
    if len(due) < 2:
        return [claude.read(*d) for d in due]
    with ProcessPoolExecutor(min(8, len(due))) as pool:
        return list(pool.map(claude.read, *zip(*due)))


def started_by_command(home):
    """`codex exec` is how one agent starts another. Its first message was written by a program, not by the person."""
    with closing(cs.ro(home/'state_5.sqlite')) as c:
        return {r[0] for r in c.execute("select id from threads where source='exec'")}


def after(stamp, limit):
    return bool(stamp) and stamp.replace('+00:00', 'Z')[:19] > limit[:19]


def ahead(o, platform, tid, path, revision, origin, pair):
    """Somebody may still be answering this one. Its words go in now, and a later run adds the reply to the same input.
    A conversation that is never quiet would keep them waiting for days otherwise."""
    words = cs.Pair(pair.user)
    a = cs.compact(words)
    native = str(a[0]) if platform == 'codex' else pair.user.key
    old = o.versioned.get(intake.digest(json.dumps([platform, tid, native], separators=(',', ':'))))
    if old and old['disposition'] not in ('active', 'cloud_origin'):
        o.counts[platform]['waitsForItsReply'] += 1
    else:
        o.accept(platform, tid, path, revision, origin, words, a, native)


def take(cfg, apply=False, now=time.time):
    """Add what is new. Every added row is written down under the number of the run."""
    began, state = time.monotonic(), load(cfg['target']/'cursors.json', {})
    records = claude_records(cfg, state)
    late, bad = {str(r.file): now()-r.file.stat().st_mtime < claude.QUIET for r in records}, Counter()
    for r in records:
        bad.update(r.counts)
    with visit(cfg['database'], apply) as c:
        before, shared = intake.initial_rows(c), names(c)
        known = {r[0] for r in c.execute("select event_key from contribution_occurrences")}
        o = intake.Owner(c, apply)
        for session, r, pair in claude.collect(records, cfg['take_after']):
            last = pair is r.pairs[-1][1]
            if last and late[str(r.file)] and pair.disposition == 'input':
                ahead(o, 'claude', session, r.file, r.digest, claude.ORIGIN, pair)
                continue
            if pair.disposition == 'empty':
                pair.disposition = 'attachmentOrEmpty'
            o.accept('claude', session, r.file, r.digest, claude.ORIGIN, pair)
        o.finish_unit()
        by_command = started_by_command(cfg['codex_home'])
        for tid, origin, file in cs.registered_files(cfg['codex_home']):
            if origin in ('guardian_review', 'automation', 'subagent') or not file:
                continue
            if tid in by_command:
                bad['startedByCommand'] += after(brain.iso_from_epoch_maybe_ms(file.stat().st_mtime), cfg['take_after'])
                continue
            if not after(brain.iso_from_epoch_maybe_ms(file.stat().st_mtime), cfg['take_after']):
                continue
            seen = Counter()
            pairs = cs.codex_pairs(cs.source_events(file, cfg['decoder'], file.stat().st_size, time.monotonic()+275, seen), origin, seen)
            for pair in pairs:
                if not after(pair.user.stamp, cfg['take_after']):
                    continue
                a = cs.compact(pair)
                if a[10] == 'external_codex_apps_writing_block_edits':
                    pair.disposition = 'context'
                if pair.disposition == 'cloud_origin':
                    # The app opened the conversation. What a program wrote to open it is never kept as the person's,
                    # so whatever stands there as the person's was typed by the person.
                    pair.disposition = cs.prompt_class(pair.user.body)
                    bad['typedInAnOpenedOne'] += 1
                if pair.disposition in intake.HUMAN and not pair.terminal and pair is pairs[-1] and now()-file.stat().st_mtime < claude.QUIET:
                    ahead(o, 'codex', tid, file, seen['digest'], 'codex_archive', pair)
                    continue
                o.accept('codex', tid, file, seen['digest'], 'codex_archive', pair, a, str(a[0]))
            o.finish_unit()
        run = None
        if apply:
            touched = [k for k in o.seen if k not in known or
                       tuple(c.execute('select utc,disposition,turn_id from contribution_occurrences where event_key=?', (k,)).fetchone())
                       != tuple(o.versioned[k][x] for x in ('utc', 'disposition', 'turn_id'))]
            added = [r[0] for r in c.execute("select turn_id from contribution_occurrences where turn_id is not null and event_key in (%s)"
                                             % ','.join('?'*len(touched)), touched)] if touched else []
            findable(c, added)
            c.commit()
            after_ = intake.initial_rows(c)
            if after_['ai_chat_turns']-before['ai_chat_turns'] != after_['hapa_turn_cards']-before['hapa_turn_cards']:
                raise ValueError('card_mismatch')
            if touched:
                run = time.strftime('%Y%m%dT%H%M%S', time.gmtime(now()))
                (cfg['target']/'runs').mkdir(mode=0o700, exist_ok=True)
                store(cfg['target']/'runs'/(run+'.json'), dict(schema=SCHEMA, run=run, new=sorted(set(touched)-known),
                                                                changed=sorted(set(touched) & known), turns=added,
                                                                made={k: sorted(v-shared[k]) for k, v in names(c).items()}))
            for r in records:
                # An input that is still being answered is read again next time.
                state[str(r.file)] = dict(inode=r.file.stat().st_ino, size=-1 if late[str(r.file)] else r.size, at=r.resume)
                if late[str(r.file)]:
                    state[str(r.file)]['size'] = 0
            store(cfg['target']/'cursors.json', state)
        return dict(did='take', applied=apply, run=run, records=len(records), read=dict(bad),
                    by={k: dict(v) for k, v in o.counts.items()}, seconds=round(time.monotonic()-began, 1))


SHARED = {'ai_chat_sources': 'source_id', 'information_actors': 'actor_id'}


def names(c):
    """Rows several inputs share: the file they came from and who is named as having spoken."""
    return {t: {r[0] for r in c.execute(f'select {k} from {t}')} for t, k in SHARED.items()}


def unattribute(c, kind, ident):
    """Who made it, who has seen it, what it came from: written beside every Turn and Card, so it goes with them."""
    c.execute('delete from information_attributions where target_type=? and target_id=?', (kind, ident))
    c.execute('delete from actor_memory_states where target_type=? and target_id=?', (kind, ident))
    c.execute('delete from information_derivations where derived_target_type=? and derived_target_id=?', (kind, ident))
    c.execute('delete from information_derivations where source_target_type=? and source_target_id=?', (kind, ident))


def findable(c, turns):
    """The same row the full refresh of the search would write, for the new Turns only."""
    for i in range(0, len(turns), 400):
        part = turns[i:i+400]
        rows = c.execute("""select t.turn_id,th.title,t.user_text,t.model_response_summary,t.turn_type,t.topic_labels_json,
            t.knowledge_labels_json,h.image_prompt from ai_chat_turns t join ai_chat_threads th using(thread_id)
            left join hapa_turn_cards h on h.turn_id=t.turn_id where t.turn_id in (%s)""" % ','.join('?'*len(part)), part).fetchall()
        have = {r[0] for r in c.execute('select turn_id from ai_turn_fts where turn_id in (%s)' % ','.join('?'*len(part)), part)}
        for r in rows:
            if r[0] in have:
                continue
            labels = [x.get('label', '') if isinstance(x, dict) else str(x) for x in brain.json_loads(r[6], [])]
            words = ' '.join([r[4] or '', ' '.join(brain.json_loads(r[5], [])), ' '.join(labels)])
            c.execute('insert into ai_turn_fts(turn_id,thread_title,user_text,response_summary,taxonomy,card_prompt) values(?,?,?,?,?,?)',
                      (r[0], r[1], r[2], r[3], words, r[7]))


def back(cfg, run, apply=False):
    """Take out what one run added, and nothing else. The records it came from stay where they are."""
    path = cfg['target']/'runs'/(run+'.json')
    doc, n = load(path), Counter()
    if not doc or doc['schema'] != SCHEMA:
        raise ValueError('no_such_run')
    with visit(cfg['database'], apply) as c:
        threads, gone = set(), []
        if apply:
            c.execute('begin immediate')
            # Without these every message that goes would look through all Turns twice. They go again before the end.
            c.execute('create index nights_user on ai_chat_turns(user_message_id)')
            c.execute('create index nights_reply on ai_chat_turns(assistant_message_id)')
        for key in doc['new']+doc['changed']:
            row = c.execute('select * from contribution_occurrences where event_key=?', (key,)).fetchone()
            if not row or row['origin'] not in ORIGINS.values():
                n['alreadyGone'] += 1
                continue
            prior = c.execute('select revision,prior_json from contribution_occurrence_history where event_key=? order by saved_utc desc limit 1',
                              (key,)).fetchone() if key in doc['changed'] else None
            old = json.loads(prior[1]) if prior else {}
            ours = [row['message_id']] if row['provenance'] in ('added', 'promptOnly') and row['message_id'] != old.get('message_id') else []
            if row['turn_id'] and row['provenance'] == 'added' and row['turn_id'] != old.get('turn_id'):
                t = c.execute('select thread_id,user_message_id,response_message_ids_json from ai_chat_turns where turn_id=?', (row['turn_id'],)).fetchone()
                if t:
                    ours += [m for m in json.loads(t[2] or '[]') if m != t[1]]
                    threads.add(t[0])
                    n['turns'] += 1
                    if apply:
                        c.execute('update ai_chat_turns set next_turn_id=null where next_turn_id=?', (row['turn_id'],))
                        c.execute('update ai_chat_turns set previous_turn_id=null where previous_turn_id=?', (row['turn_id'],))
                        for card in c.execute('select card_id from hapa_turn_cards where turn_id=?', (row['turn_id'],)).fetchall():
                            unattribute(c, 'hapa_turn_card', card[0])
                        unattribute(c, 'ai_turn', row['turn_id'])
                        gone.append(row['turn_id'])
                        for table in ('hapa_turn_cards', 'ai_chat_turns'):
                            c.execute(f'delete from {table} where turn_id=?', (row['turn_id'],))
            for m in filter(None, ours):
                found = c.execute("select thread_id from ai_chat_messages where message_id=? and content_type like 'contribution_visible_%'", (m,)).fetchone()
                if found:
                    threads.add(found[0])
                    n['messages'] += 1
                    if apply:
                        c.execute('delete from ai_chat_messages where message_id=?', (m,))
            n['inputs'] += 1
            if apply and old:
                c.execute('update contribution_occurrences set '+','.join(k+'=?' for k in old)+' where event_key=?', (*old.values(), key))
                c.execute('delete from contribution_occurrence_history where event_key=? and revision=?', (key, prior[0]))
            elif apply:
                c.execute('delete from contribution_occurrences where event_key=?', (key,))
        for t in threads if apply else ():
            left = c.execute('select count(*) from ai_chat_messages where thread_id=?', (t,)).fetchone()[0]
            if left:
                c.execute('update ai_chat_threads set message_count=?,turn_count=(select count(*) from ai_chat_turns where thread_id=?) where thread_id=?', (left, t, t))
            else:
                c.execute('delete from ai_chat_threads where thread_id=?', (t,))
        for ident in doc['made']['ai_chat_sources'] if apply else ():
            if not c.execute('select 1 from ai_chat_threads where source_id=?', (ident,)).fetchone():
                c.execute('delete from ai_chat_sources where source_id=?', (ident,))
        for ident in doc['made']['information_actors'] if apply else ():
            if not c.execute('select 1 from information_attributions where actor_id=?', (ident,)).fetchone():
                c.execute('savepoint name')
                try:
                    c.execute('delete from actor_aliases where actor_id=?', (ident,))
                    c.execute('delete from information_actors where actor_id=?', (ident,))
                except sqlite3.IntegrityError:
                    c.execute('rollback to name')  # Somebody else goes by it now.
                    n['namesKept'] += 1
                c.execute('release name')
        if apply:
            c.execute('delete from ai_turn_fts where turn_id in (select value from json_each(?))', (json.dumps(gone),))
            c.execute('drop index nights_user')
            c.execute('drop index nights_reply')
            c.commit()
            state = load(cfg['target']/'cursors.json', {})
            store(cfg['target']/'cursors.json', {k: dict(v, at=0, size=0) for k, v in state.items()})
            path.rename(path.with_suffix('.taken-back'))
    return dict(did='back', applied=apply, run=run, **n)


# ---- read and count

def edition(cfg):
    """The new inputs in the shape the three readings know. All text stays in this process."""
    import contribution_metrics as metrics
    import skill_ids as ids
    import skill_readings as reading
    import skill_scaffold as scaffold
    import skill_sources as src
    items = {}
    with closing(looking(cfg['database'])) as c:
        c.execute('begin')
        rows = c.execute("""select o.*,m.content_text,m.message_index,t.turn_index,t.response_message_ids_json
            from contribution_occurrences o join ai_chat_messages m on m.message_id=o.message_id
            left join ai_chat_turns t on t.turn_id=o.turn_id
            where o.origin in ('%s') and o.original_time>? and o.disposition in ('input','answer','unanswered')
            order by o.original_time,o.event_key""" % "','".join(ORIGINS.values()), (cfg['sort_after'],)).fetchall()
        for r in rows:
            if not after(r['original_time'], cfg['sort_after']):
                continue
            paired = bool(r['turn_id'])
            v = src.Item(r['event_key'], r['platform'], r['thread_ref'], r['original_time'], r['origin'], r['turn_id'], r['message_id'],
                         paired, r['prompt_digest'], r['response_digest'] if paired else None, input_id=r['input_ref'],
                         native_thread=r['thread_ref'], native_source=r['source_digest'], complete=bool(r['is_complete']),
                         owner_turn=r['turn_id'], order=r['turn_index'] or 0, prompt_order=r['message_index'],
                         input_stamp=r['original_time'], clock=r['original_time'], clock_basis='source', raw_key=r['input_ref'],
                         source_order=int(r['input_ref']) if r['platform'] == 'codex' else None, alignment='owner',
                         actor_label=LABELS[r['platform']] if paired else None,
                         agent_basis='recorded-product' if paired else 'no-linked-text',
                         owner_reply_state=('linked' if r['is_complete'] else 'nonterminal') if paired else 'no-visible-text')
            if not v.accept(r['content_text'], 'owner'):
                raise ValueError('changed_original_input')
            v.body_hash = cs.digest(v.request)
            if paired:
                order = [m for m in json.loads(r['response_message_ids_json'] or '[]') if m != r['message_id']]
                found = {m['message_id']: m for m in c.execute("select * from ai_chat_messages where role='assistant' and message_id in (%s)"
                                                               % ','.join('?'*len(order)), order)}
                parts = [found[m] for m in order]
                if not v.answer('\n'.join(m['content_text'] for m in parts), order, [m['model_slug'] for m in parts], owner=True):
                    raise ValueError('changed_visible_reply')
                v.reply_refs = tuple((m['external_message_id'], m['external_message_id'], src.checksum(m['content_text'])) for m in parts)
                v.reply_parts = tuple((m['external_message_id'], src.checksum(m['content_text']), len(m['content_text'])) for m in parts)
                v.reply_phases = ''.join({'commentary': 'C', 'final_answer': 'F'}.get(brain.json_loads(m['metadata_json'], {}).get('phase'), 'U') for m in parts)
            items[v.ref] = v
        at = max((r['utc'] for r in rows), default=None)
    ids.lookup(items)
    projects = json.loads(cfg['projects'].read_bytes())
    metrics.Names(projects)
    pins = dict(inputs=src.key(sorted((k, v.presentation) for k, v in items.items())), projects=src.key(projects), after=cfg['sort_after'])
    return scaffold.Edition({}, items, reading.Reading(), Counter(), dict(at=at), pins, projects)


def waiting(cfg, ed):
    import skill_focus as focus
    import skill_purpose as purpose
    import skill_study as study
    first, second = study.first_plan(ed, cfg['target'])[1], study.second_plan(ed, cfg['target'])[1]
    third, fourth = purpose.plan(ed, cfg['target'])[1], purpose.plan(ed, cfg['target'], spans=True)[1]
    return dict(inputs=len(study.human_sources(ed)), first=len(first), context=len(second), roles=len(third), statements=len(fourth),
                windows=len(list(study.first_batches(first)))+len(list(study.batches(second)))+len(list(purpose.batches(third)))+len(list(focus.batches(fourth))))


def read(cfg, seconds, windows=None):
    """One local model, loaded once, for as many windows as the time allows. The next call goes on."""
    import skill_purpose as purpose
    import skill_study as study
    began, ed = time.monotonic(), edition(cfg)
    need = waiting(cfg, ed)
    if not need['windows']:
        return dict(did='read', complete=True, waiting=need, seconds=0)
    study.prepare_model = purpose.prepare_model = functools.lru_cache(study.prepare_model)
    left = lambda: seconds-(time.monotonic()-began)
    if need['first'] or need['context']:
        study.run(cfg, left(), windows, edition=ed)
    if left() > 120:
        purpose.run(cfg, left(), limit=windows, edition=ed)
    if left() > 120:
        purpose.run(cfg, left(), limit=windows, spans=True, edition=ed)
    now = waiting(cfg, ed)
    return dict(did='read', complete=not now['windows'], waiting=now, seconds=round(time.monotonic()-began, 1))


def count(cfg):
    """The private index of what was sorted, and beside it counts that name no message."""
    import skill_inventory as inventory
    import skill_projection as projection
    ed = edition(cfg)
    if waiting(cfg, ed)['windows']:
        return dict(did='count', complete=False)
    index, counts = cfg['target']/'nights.private.json.gz', cfg['target']/'counts.json'
    doc = inventory.compile_index(dict(cfg, corrections=cfg['target']/'corrections.private.jsonl' if (cfg['target']/'corrections.private.jsonl').exists() else None),
                                  ed, load(index))
    out = projection.export(doc)
    store(index, doc)
    store(counts, dict(schema=SCHEMA, after=cfg['sort_after'], at=brain.now_iso(), runs=len(list((cfg['target']/'runs').glob('*.json'))), activity=out))
    return dict(did='count', complete=True, edition=doc['edition'], through=out['through'], inputs=out['allText']['inputs'],
                sorted=out['active']['inputs'], conversations=out['allText']['conversations'],
                roles={k: sum(a['roles'][k] for a in out['actions'].values()) for k in 'qdr'})


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('do', choices=['take', 'read', 'count', 'back', 'status'])
    p.add_argument('run', nargs='?')
    p.add_argument('--config', type=Path, required=True)
    p.add_argument('--apply', action='store_true', help='take and back only say what they would do without it')
    p.add_argument('--seconds', type=int, default=560)
    p.add_argument('--windows', type=int)
    a = p.parse_args(argv)
    os.umask(0o077)
    cfg = configuration(a.config)
    if a.do == 'status':
        found = dict(did='status', held=(cfg['target']/'STOP').exists(), waiting=waiting(cfg, edition(cfg)),
                     runs=sorted(f.stem for f in (cfg['target']/'runs').glob('*.json')))
    else:
        held(cfg)
        with lock(cfg):
            found = (take(cfg, a.apply) if a.do == 'take' else back(cfg, a.run or p.error('which run?'), a.apply) if a.do == 'back'
                     else read(cfg, a.seconds, a.windows) if a.do == 'read' else count(cfg))
    print(json.dumps(found, ensure_ascii=False, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
