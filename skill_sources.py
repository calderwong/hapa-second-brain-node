"""Read a contribution edition without trusting derived skill tables or copying messages.

Only the primary human input and a verified visible reply are admissible here.
Source readers keep custody. All text returned by this module stays in memory.
"""
import collections
from dataclasses import dataclass
import json
import re
from pathlib import Path
import time

import contribution_metrics as cm
import contribution_sources as cs
import second_brain as brain


VISIBLE_REPLIES = frozenset((
    'text', 'multimodal_text', 'contribution_visible_assistant',
    'codex_assistant_final_answer', 'codex_assistant_commentary',
    'planner_response', 'grok_cli_assistant_message', 'grok_assistant_message',
    'hermes_assistant_message', 'html_export_message',
))


# The connector renders attachment metadata as English. This is a source
# marker with a count, never evidence that a person wrote those words.
CONNECTOR_MARKER=re.compile(
    r'(?:^|\s)\[User attached ([1-9][0-9]*) (image|file)(s?); \2 contents were not included\]\s*\Z')


def connector_text(text):
    while True:
        m=CONNECTOR_MARKER.search(text)
        if not m or (m[1]=='1')!= (not m[3]):
            return text
        text=text[:m.start()].rstrip()


def version_difference(retained, incoming, *, attachment=False):
    """Diagnose a rejected same-ID observation. Never authorizes a join."""
    if not retained:
        return 'reference'
    authored=cs.authored_text(incoming)
    if authored==retained:
        return 'authored'
    clear=connector_text(authored) if attachment else authored
    if clear==retained:
        return 'attachment'
    left=' '.join(clear.split())
    right=' '.join(retained.split())
    if not left:
        return 'reference'
    if left==right:
        return 'spacing'
    if right.startswith(left):
        return 'shorterPrefix'
    if left.startswith(right):
        return 'longerPrefix'
    return 'other'


def checksum(value):
    return cs.digest(cs.normalized(value))


def key(*parts):
    return cs.digest(json.dumps(parts, ensure_ascii=False, separators=(',', ':')))


@dataclass
class Item:
    ref: str
    platform: str
    thread: str
    when: str | None
    origin: str
    turn: str | None
    message: str | None
    paired: bool
    digest: str
    reply_digest: str | None
    request: str | None = None
    response: str | None = None
    source: str = 'unresolved'
    input_id: str | None = None
    native_thread: str | None = None
    native_source: str | None = None
    complete: bool = False
    structured: bool = False
    owner_turn: str | None = None
    order: int = 0
    reply_refs: tuple = ()
    models: tuple = ()
    base_refs: tuple = ()
    agent: str | None = None
    prompt_order: int | None = None
    time_basis: str = 'source'
    input_stamp: str | None = None
    # Owner evidence only. Clocks with no message time must stay undated.
    clock: str | None = None
    clock_basis: str | None = None
    input_kind: str = 'text'
    actor_label: str | None = None
    raw_key: str | None = None
    source_order: int | None = None
    alignment: str | None = None
    edition_source: str | None = None
    reply_parts: tuple = ()
    body_hash: str | None = None
    branch_parent: str | None = None
    owner_reply_state: str | None = None
    interval: str | None = None
    agent_basis: str | None = None
    context_class: str | None = None
    ledger_link: str | None = None
    run_window: dict | None = None
    input_profile: dict | None = None
    reply_phases: str = ''    # C commentary, F final, U phase not recorded

    def accept(self, body, source):
        if (body is None or checksum(body) != self.digest or
                cs.prompt_class(body) not in cm.VISIBLE):
            return False
        self.structured = cs.prompt_class(body) == 'answer'
        self.request = cs.authored_text(body)
        self.source = source if self.request else 'empty'
        return True

    def answer(self, text, refs=(), models=(), *, owner=False):
        if text and self.paired and self.reply_digest == checksum(text):
            self.response = text
            if owner:
                self.base_refs = tuple(refs)
            elif refs:
                self.reply_refs = tuple(refs)
            if models and (not owner or not self.models):
                self.models = tuple(models)
            return True
        return False

    @property
    def conversation(self):
        return key(self.platform, self.thread)

    @property
    def revision(self):
        # Include occurrence ID, effective attribution, text AND released reply.
        return key(self.ref, self.conversation, self.turn, self.message, self.when,
                   self.digest, self.reply_digest, self.paired, self.origin, self.complete,
                   self.native_source, self.input_id, self.owner_turn, self.order,
                   self.reply_refs, self.base_refs, self.models, self.agent, self.prompt_order,
                   self.time_basis, self.input_stamp, self.clock, self.clock_basis, self.input_kind,
                   self.actor_label, self.raw_key, self.source_order, self.alignment,
                   self.edition_source, self.reply_parts, self.reply_phases, self.body_hash, self.branch_parent,
                   self.owner_reply_state, self.interval, self.agent_basis, self.context_class, self.run_window,
                   *([self.input_profile] if self.input_profile else []))

    @property
    def presentation(self):
        # Exact cleaned character offsets depend on whitespace, unlike native digests.
        return key(self.revision, self.source, self.structured,
                   cs.digest(self.request) if self.request else None,
                   cs.digest(self.response) if self.response else None)


def collect(c):
    if not c.in_transaction or c.execute('pragma query_only').fetchone()[0] != 1:
        raise ValueError('read_only_snapshot_required')
    stats, accepted = cm.sized(c)
    roles = cm.evidence_index(c)
    items, by_turn, existing = {}, {}, set()

    def add(item, body):
        if item.ref in items or (item.message and item.message in existing):
            raise ValueError('duplicate_personal_message')
        if item.message:
            existing.add(item.message)
        if item.turn:
            if item.turn in by_turn:
                raise ValueError('duplicate_personal_turn')
            by_turn[item.turn] = item
        item.accept(body, 'native')
        items[item.ref] = item

    # Never infer the actor from a database row labelled user alone.
    for row in c.execute("""
            SELECT o.*, m.content_text, m.role, m.platform AS channel,
                   t.user_message_id, t.thread_id AS owner_thread, m.thread_id AS message_thread,
                   t.turn_index, m.message_index
            FROM contribution_occurrences o
            LEFT JOIN ai_chat_messages m ON m.message_id=o.message_id
            LEFT JOIN ai_chat_turns t ON t.turn_id=o.turn_id
            WHERE o.disposition IN ('input','answer','unanswered') ORDER BY o.event_key"""):
        side, thread = cm.reviewed(row, roles)
        if side != 'person':
            continue
        pair = accepted.get(row['turn_id']) if row['disposition'] != 'unanswered' else None
        if not thread or not row['prompt_digest']:
            raise ValueError('missing_occurrence_provenance')
        if row['message_id'] and (row['role'] != 'user' or row['channel'] != row['platform']):
            raise ValueError('wrong_input_actor')
        if row['turn_id'] and (row['message_id'] != row['user_message_id'] or
                               row['owner_thread'] != row['message_thread']):
            raise ValueError('turn_input_mismatch')
        if pair and (pair['platform'], pair['thread']) != (row['platform'], thread):
            raise ValueError('different_contribution_scope')
        item = Item(row['event_key'], row['platform'], thread,
                    pair['when'] if pair else row['original_time'], row['origin'],
                    row['turn_id'] if pair else None, row['message_id'], bool(pair),
                    row['prompt_digest'], row['response_digest'] if pair else None,
                    input_id=row['input_ref'], native_thread=row['thread_ref'],
                    native_source=row['source_digest'], complete=bool(pair and pair['complete']),
                    owner_turn=row['turn_id'], order=row['turn_index'] or 0,
                    prompt_order=row['message_index'], input_stamp=row['original_time'],
                    time_basis='interval' if row['origin'].startswith('connector_interval') else
                    'source' if row['original_time'] else 'undated')
        add(item, row['content_text'])

    # The three older, single-user importers have no contribution occurrence
    # table. Use their reviewed personal boundary, including unanswered messages.
    for row in c.execute("""
            SELECT m.message_id,m.platform,m.thread_id,m.content_text,m.created_at_source,
                   m.content_type,m.message_index,m.external_message_id,h.external_thread_id,
                   t.turn_id,t.user_text,t.turn_index,t.thread_id AS t_thread
            FROM ai_chat_messages m JOIN ai_chat_threads h ON m.thread_id=h.thread_id
            LEFT JOIN ai_chat_turns t ON m.message_id=t.user_message_id
            WHERE m.role='user' AND m.platform IN ('grok','notebooklm','windsurf')
            ORDER BY m.message_id"""):
        body = row['content_text'] or ''
        if cs.prompt_class(body) not in cm.VISIBLE:
            continue
        if row['turn_id'] and (row['t_thread'] != row['thread_id'] or
                               checksum(row['user_text'] or '') != checksum(body)):
            raise ValueError('legacy_turn_input_mismatch')
        pair = accepted.get(row['turn_id'])
        when = (pair['when'] if pair else
                row['created_at_source'] if row['platform'] == 'grok' and
                row['content_type'] != 'grok_user_message' else None)
        item = Item(key('legacy', row['platform'], row['message_id']), row['platform'],
                    row['thread_id'], when, 'owner_export', row['turn_id'] if pair else None,
                    row['message_id'], bool(pair), checksum(body), None,
                    complete=bool(pair and pair['complete']), owner_turn=row['turn_id'],
                    order=row['turn_index'] or 0, prompt_order=row['message_index'],
                    input_stamp=when, time_basis='source' if when else 'undated',
                    raw_key=row['external_message_id'], native_thread=row['external_thread_id'],
                    input_id=row['external_message_id'], source_order=row['message_index'])
        add(item, body)
    if (set(by_turn) != set(accepted) or
            len(items) != len(accepted) + stats['totals']['withoutReply']):
        raise ValueError('different_personal_denominator')
    return stats, items


def load_answers(c, items):
    """Only declared visible response IDs on the same owner thread may contribute.

    Do not use assistant_text, a summary, a tool trace or an adjacent turn.
    Unverified replies remain unavailable, without suppressing the input.
    """
    eligible = {v.turn: v for v in items.values() if v.paired}
    for tid, thread, platform, ids, primary in c.execute("""
             SELECT turn_id,thread_id,platform,response_message_ids_json,assistant_message_id
             FROM ai_chat_turns"""):
        item = eligible.get(tid)
        if not item:
            continue
        members = list(dict.fromkeys(m for m in json.loads(ids or '[]') + [primary] if m))
        if len(members) > 4096:
            continue
        replies = {}
        for start in range(0, len(members), 512):
            chunk = members[start:start+512]
            # Restrict channels BEFORE reading text.
            sql = """SELECT message_id,content_text,model_slug,content_type FROM ai_chat_messages
                     WHERE thread_id=? AND platform=? AND role='assistant'
                       AND content_type IN (""" + ','.join('?' for _ in VISIBLE_REPLIES) + """
                       ) AND message_id IN (""" + ','.join('?' for _ in chunk) + ')'
            replies.update((i, (v, model, typ)) for i, v, model, typ in c.execute(sql, (thread, platform, *VISIBLE_REPLIES, *chunk))
                           if v and v.strip())
        ids = [m for m in members if m in replies]
        answer = '\n'.join(replies[i][0] for i in ids)
        if platform in cm.LEGACY and answer:
            item.reply_digest = checksum(answer)
        if item.answer(answer, ids, [replies[i][1] for i in ids], owner=True):
            phase={'codex_assistant_final_answer':'F','codex_assistant_commentary':'C'}
            item.reply_phases=''.join(phase.get(replies[i][2],'U') for i in ids)
            item.reply_parts = tuple((i, checksum(replies[i][0]), len(replies[i][0])) for i in ids)


def _apply(item, pair):
    if not item.accept(brain.scrub_sensitive_text(pair.user.body), 'reconciled'):
        raise ValueError('unverified_source_input')
    item.answer('\n'.join(brain.scrub_sensitive_text(m.body) for m in pair.replies))


def restore_chat(items, library):
    """Use the owner's earlier registered export or connector snapshot, never the network."""
    from contribution_report import select_chat
    todo = {(v.native_thread, v.input_id): v for v in items.values()
            if v.platform == 'chatgpt' and
            (v.source == 'unresolved' or (v.paired and v.response is None))}
    if not todo and not any(v.platform == 'hermes' and v.paired and not v.response for v in items.values()):
        return
    config = json.loads(library.read_bytes())
    reader = type('Reader', (), {'counts': collections.defaultdict(collections.Counter)})()
    for platform, tid, _, revision, _, pair in (select_chat(reader, config) if todo else ()):
        item = todo.get((tid, pair.user.key))
        if item and item.native_source == revision:
            _apply(item, pair)

    # Primary Hermes placement has already been verified by both digests.
    # A session can grow. Resolve only the recorded input and visible block.
    from contribution_report import hermes
    gaps = {(v.native_thread, v.input_id): v for v in items.values()
            if v.platform == 'hermes' and v.paired and not v.response}
    if gaps:
        for _, tid, _, _, _, pair in hermes(reader, config):
            item = gaps.get((tid, pair.user.key))
            if item and pair.disposition in cm.VISIBLE:
                answer = '\n'.join(brain.scrub_sensitive_text(m.body) for m in pair.replies)
                if checksum(brain.scrub_sensitive_text(pair.user.body)) == item.digest:
                    item.answer(answer)


def codex_batches(items, receipts, home, decoder, seconds=1800, *, answer_gaps=False):
    """Validate and stream each necessary frozen prefix once. Never launch a worker."""
    counts = collections.Counter()
    end = time.monotonic() + seconds
    todo = collections.defaultdict(dict)
    for v in items.values():
        if v.platform == 'codex' and (v.source == 'unresolved' or
                (answer_gaps and v.paired and v.response is None)):
            if v.input_id in todo[v.native_thread]:
                raise ValueError('duplicate_archive_input')
            todo[v.native_thread][v.input_id] = v
    if not todo:
        return
    index = json.loads((receipts / 'scope.json').read_bytes())
    # 16199c9 -> 31262e1 changed only the prefixes removed by authored_text
    # AFTER raw message verification. Pin both exact readers for that upgrade.
    prior = 'a7eb39f13017f3df0cc4b13497e5bf553c2049ba315d9d1e6f59b504929efc7c'
    updated = '07e646cc79eeff75e82922b6e0320c5b09ff50a77dc951837cca34358370bf5d'
    version = cs.digest(Path(cs.__file__).read_text())
    if index['version'] != version and (index['version'], version) != (prior, updated):
        raise ValueError('source_reader_changed')
    roots = {k: (o, p) for k, o, p in cs.registered_files(home)}
    sources = {r['key']: r for r in index['rows']}
    for tid, pending in sorted(todo.items()):
        record = sources.get(tid)
        if not record or not record['file']:
            raise ValueError('missing_frozen_source')
        before = json.loads((receipts / (cs.digest(tid) + '.json')).read_bytes())
        path = Path(record['file'])
        if record != before['item'] or roots.get(tid) != (record['origin'], path):
            raise ValueError('source_locator_changed')
        if any(v.native_source != before['counts']['digest'] for v in pending.values()):
            raise ValueError('different_source_edition')
        if time.monotonic() + 275 > end:
            raise TimeoutError('insufficient_time_for_archive')
        samples = collections.Counter()
        stream = cs.source_events(path, decoder, record['size'], time.monotonic()+275, samples)
        pairs = cs.codex_pairs(stream, record['origin'], samples)
        if samples['digest'] != before['counts']['digest']:
            raise ValueError('source_prefix_changed')
        for pair in pairs:
            entry = pending.pop(str(pair.user.line), None)
            if entry:
                _apply(entry, pair)
        if pending:
            raise ValueError('missing_native_input')
        counts.update(files=1, decodedBytes=samples['decodedBytes'])
        yield counts.copy()
