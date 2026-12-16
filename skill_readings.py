"""Attach saved Turn Ledger analyses to individual *reviewed* source occurrences.

Nothing here starts an analysis job, reads a tool trace or grants publication.
The library is a secondary interpretation, never a new turn or a skill award.
The primary record remains independently governed by its contribution owner.
"""
from collections import Counter, defaultdict
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
import sqlite3

import second_brain as brain
from skill_sources import checksum, key, version_difference

POINTER = re.compile(r'HTLN1/(reading:[0-9a-f]{32})/([TE])([0-9]{7})\Z')
PLATFORMS = {'OpenAI': 'chatgpt', 'Codex': 'codex', 'Pi': 'pi', 'Hermes': 'hermes',
             'Windsurf': 'windsurf', 'Bionic': 'bionic', 'Grok': 'grok'}


def _stable(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def read_db(path):
    c = sqlite3.connect(Path(path).resolve(strict=True).as_uri()+'?mode=ro', uri=True, timeout=4)
    c.row_factory = sqlite3.Row
    c.execute("pragma query_only=on")
    c.execute("pragma temp_store=memory")
    c.execute("pragma cache_size=-16384")
    c.execute('begin')
    return c


def file_pin(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


@dataclass
class Gate:
    db: object
    early: object
    batches: object
    lib: object
    semantic: object
    cfg: dict
    controls: dict
    flags: dict
    reviews: dict
    pin: str
    omit: set
    sol61: object
    root: Path

    @property
    def policy(self):
        return self.controls['turns-library']


def policies(lib, cfg, db):
    flags, sha = lib.policy(cfg)
    # Keep any active restriction, including another reviewer's, in force.
    latest = {(row[0], row[1]): row[2] for row in db.execute(
        'select reference, reviewer_ref, decision from observation_reviews order by seq')}
    reviews = defaultdict(set)
    for (reference, _), verdict in latest.items():
        reviews[reference].add(verdict)
    omit = set(flags)
    for ref, outcomes in reviews.items():
        if outcomes != {'retain'}:
            match = re.fullmatch(r'HTLO1/(enrichment-result:[0-9a-f]{32})/(pilot_notes|language_examples)/[0-7]', ref)
            if not match:
                raise ValueError('unresolved_review_control')
            # Omit the parent interpretation and derivative context, not just its quote.
            omit.add('ornith/'+match[1])
    return flags, reviews, key(sha, sorted(latest.items())), omit


@contextmanager
def gateway(registry):
    # Use the installed owner readers for packet custody. No importing paths from records.
    from dreamer import library, semantic
    if Path(registry).stat().st_size > 2**20:
        raise ValueError('source_registry_too_large')
    config = json.loads(Path(registry).read_bytes())
    db = Path(config['turns-ledger']['path'])
    cfg = config['turns-library']
    if cfg['ledger_source'] != 'turns-ledger':
        raise ValueError('wrong_ledger')
    pin = file_pin(registry)
    with ExitStack() as stack:
        c, early, batches = (stack.enter_context(closing(read_db(p))) for p in (
            db, db.parent/'luna-baseline.sqlite', cfg['path']))
        flags, reviews, sha, omit = policies(library, cfg, c)
        sol61 = stack.enter_context(closing(read_db(db.parent/'sol61-lane.sqlite')))
        yield Gate(c, early, batches, library, semantic, cfg, config, flags, reviews, sha, omit,
                   sol61, db.parent)
        with closing(read_db(db)) as final:
            if file_pin(registry) != pin or policies(library, cfg, final)[2] != sha:
                raise ValueError('reading_policy_changed')


def _bind_legacy(owner, items):
    pool = {v.message: v for v in items.values() if v.platform in ('windsurf', 'grok')}
    threads = defaultdict(list)
    for r in owner.execute("""
            select m.message_id,t.external_thread_id,m.external_message_id,m.message_index
            from ai_chat_messages m join ai_chat_threads t using(thread_id)
            where m.role='user' and m.platform in ('grok','windsurf')
            order by m.thread_id,m.message_index"""):
        v = pool.get(r[0])
        if v:
            if v.platform == 'grok':
                if r[2] == str(r[1])+':'+str(r[3]):
                    v.native_thread, v.input_id = r[1], str(r[3])
            else:
                threads[v.thread].append(v)
    return threads


def _windsurf(c, threads, matches):
    # Imported markdown has no common native ID. Align a whole sequence
    # or adjacent pairs of distinct inputs unique on BOTH sides. Never
    # attribute a message by text alone or repair a shifted sequence by guessing.
    by_sequence = defaultdict(list)
    for group in threads.values():
        seq = tuple(x.digest for x in group)
        if len(set(seq)) >= 2:
            by_sequence[seq].append(group)
    source = defaultdict(list)
    for t, i, mid, text in c.execute("""
            select source_key, native_id,message_id,body from corpus_messages
            where source='Windsurf' and role='user' and attribution<>'injected_context'
            order by source_key,cast(native_id as int)"""):
        source[t].append((i, mid, checksum(brain.scrub_sensitive_text(text or ''))))
    revisions = Counter(tuple(x[2] for x in values) for values in source.values())
    for group in source.values():
        seq = tuple(x[2] for x in group)
        if revisions[seq] == 1 and len(by_sequence[seq]) == 1:
            for v, (_, mid, _) in zip(by_sequence[seq][0], group):
                matches[mid].add(v.ref)
    forward, backward = defaultdict(list), defaultdict(list)
    for group in threads.values():
        for a, b in zip(group, group[1:]):
            if a.digest != b.digest:
                forward[a.digest, b.digest].append((a.ref, b.ref))
    for group in source.values():
        for a, b in zip(group, group[1:]):
            if a[2] != b[2]:
                backward[a[2], b[2]].append((a[1], b[1]))
    for pair in forward.keys() & backward.keys():
        if len(forward[pair]) == len(backward[pair]) == 1:
            for mid, ref in zip(backward[pair][0], forward[pair][0]):
                matches[mid].add(ref)


def bind(g, owner, items):
    """Exact locator + actor + content, never a title, timestamp, or a global text match."""
    c = g.db
    seq = _bind_legacy(owner, items)
    candidates = defaultdict(list)
    for v in items.values():
        if v.native_thread and v.input_id:
            candidates[v.platform, v.native_thread, str(v.input_id)].append(v)
    matches = defaultdict(set)
    _windsurf(c, seq, matches)
    revisions = {}
    counts = Counter()
    fields = """select m.source,m.source_key,m.native_id,m.message_id,m.evidence_json,
        case when source='Codex' then
            (select native_session_id from codex_occurrences
             where occurrence_id=json_extract(m.evidence_json,'$.occurrence_id')) end as sess
        from corpus_messages m where role='user' and attribution<>'injected_context'
        and source<>'Windsurf' order by m.row_id"""
    for change in ('authored','reference','attachment','spacing','shorterPrefix','longerPrefix','other'):
        counts['ledgerVersion.'+change]=0
    for source, tid, native, mid, proof, session in c.execute(fields):
        platform = PLATFORMS.get(source)
        if not platform:
            continue
        ev = json.loads(proof)
        if source == 'Codex':
            tid, native = session, str(ev['line'])
        elif source == 'Hermes':
            tid = ev['profile']+':'+ev['session_id']
            native = tid+':'+str(ev['message_row_id'])
        if source == 'Bionic':
            threads = {t[0].rsplit('/', 1)[-1] for t in c.execute(
                'select conversation_key from corpus_placements where message_id=? and current_path=1', (mid,))}
        else:
            threads = (tid,)
        potential = [v for thread in threads for v in candidates.get((platform, thread, native), ())]
        if not potential:
            continue
        # No arbitrary message reads. Only already-admitted personal locators reach this point.
        text = c.execute("select body from corpus_messages where message_id=? and role='user'", (mid,)).fetchone()[0]
        if not text:
            continue
        body = brain.scrub_sensitive_text(text)
        digest = checksum(body)
        for v in potential:
            if digest == v.digest:
                matches[mid].add(v.ref)
                if v.source == 'unresolved':
                    revisions[mid] = body
            else:
                counts['changedMessageVersions'] += 1
                why=version_difference(v.request,body,attachment=platform=='chatgpt')
                counts['ledgerVersion.'+why]+=1
    linked = {}
    for m, refs in matches.items():
        if len(refs) != 1:
            counts['ambiguousLedgerMessages'] += 1
            continue
        v = items[next(iter(refs))]
        if v.source == 'unresolved' and m in revisions:
            if v.accept(revisions[m], 'ledger'):
                v.ledger_link=m
        linked[m] = v.ref
    counts['matchedLedgerMessages'] = len(linked)
    counts['linkedInputs'] = len(set(linked.values()))
    counts['recoveredInputs'] = sum(v.source == 'ledger' for v in items.values())
    return linked, counts


@dataclass
class Note:
    kind: str
    identifier: str
    source: str
    text: str
    signals: tuple = ()
    basis: str = 'context'
    chapter: str = ''
    revision: str = ''

    def pin(self):
        return key(self.kind, self.identifier, self.source, self.text, self.signals,
                   self.basis, self.chapter, self.revision)


@dataclass
class Reading:
    notes: dict = field(default_factory=lambda: defaultdict(list))
    coverage: Counter = field(default_factory=Counter)
    pins: dict = field(default_factory=dict)
    groups: dict = field(default_factory=lambda: defaultdict(set))
    withheld: set = field(default_factory=set)
    scopes: dict = field(default_factory=dict)
    quality: dict = field(default_factory=lambda: defaultdict(dict))
    locators: dict = field(default_factory=dict)
    batches: dict = field(default_factory=lambda: defaultdict(set))

    def record(self, refs, note):
        for ref in set(refs):
            self.notes[ref].append(note)

    def seal(self, g):
        self.pins['controls'] = g.pin
        self.pins['sources'] = key(sorted(
            (ref, sorted(n.pin() for n in notes)) for ref, notes in self.notes.items()))
        self.coverage['interpretedInputs'] = len(self.notes)
        self.coverage['heldInterpretations'] = len(g.omit)
        self.coverage['attachedNotes'] = len({n.identifier for ns in self.notes.values() for n in ns})
        return self


def membership(g, linked, reading):
    """Only the *focal* pilot on a T unit can anchor a personal interpretation."""
    units = {}
    editions = set()
    for conn, sql in ((g.early, 'results'), (g.db, 'corpus_enrichment_work'), (g.sol61, 'units')):
        editions.update(r[0] for r in conn.execute(
            "select distinct substr(pointer,7,40) from "+sql+" where pointer like 'HTLN1/%'"))
    from turn_ledger import sol_corpus
    root = g.root/sol_corpus.ROOT_NAME
    if root.is_symlink() or (root/'manifest.json').is_symlink():
        raise ValueError('inactive_manifest')
    editions.add(json.loads((root/'manifest.json').read_bytes())['edition'])
    semantic = g.semantic.metadata(g.db, g.semantic.spec(g.db, 'latest'))
    editions.add(semantic['reading_edition'])
    if len(editions) > 128:
        raise ValueError('reading_revision_budget')
    for edition in sorted(editions):
        for u in g.db.execute("""
          select u.kind_ordinal,r.message_id,u.source,u.message_count,u.ordinal,r.source_ordinal
          from reading_units u join reading_members r
            on u.edition=r.edition and r.unit_ordinal=u.ordinal and r.position=1
          where u.edition=? and u.kind='T' order by u.kind_ordinal""", (edition,)):
            if u[1] not in linked:
                continue
            if u[3] < 1:
                raise ValueError('bad_reading_membership')
            pointer = f'HTLN1/{edition}/T{u[0]:07d}'
            if pointer in units or not POINTER.fullmatch(pointer):
                raise ValueError('bad_or_duplicate_reading_pointer')
            units[pointer] = (linked[u[1]], u[1], u[5])
    reading.coverage['focalReadingUnits'] = len(units)
    reading.coverage['focalInputs'] = len({x[0] for x in units.values()})
    reading.pins['membership'] = key(sorted(units.items()))
    return units, semantic


def words(value):
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return ' '.join(x for x in value if isinstance(x, str))
    return ''


def _first(g, units, r, *, selected=False):
    """String-valued annotations are retrieval clues. Focal typed anchors can be stronger."""
    c = r.coverage
    for lane, db, query in (
        ('luna', g.early, """select result_id,pointer,status,length(output_json),output_json
                           from results where status in ('complete','partial') order by result_id"""),
        ('ornith', g.db, """select result_id,pointer,
            case when coalesce(json_array_length(observation_json,'$.validation_issues'),0)=0
                 then 'complete' else 'partial' end,length(output_json),output_json
            from corpus_enrichment_results join corpus_enrichment_work using(run_id,ordinal)
            where error_code is null order by result_id""")):
        params=()
        if selected:
            query=query.replace(' order by result_id',
                ' and pointer in (select value from json_each(?)) order by result_id')
            params=(_stable(sorted(units)),)
        for row_id, ptr, status, size, payload in db.execute(query,params):
            c[lane+'Saved'] += 1
            r.quality[ptr][lane] = max(r.quality[ptr].get(lane, 0), 2 if status=='complete' else 1)
            if ptr not in units:
                continue
            ident = f'{lane}/{row_id}'
            ref, mid, ordinal = units[ptr]
            if ident in g.omit:
                c[lane+'Held'] += 1
                r.withheld.add(ptr)
                continue
            if not size or size > 64*1024:
                c['omittedNoteSize'] += 1
                continue
            note = json.loads(payload)
            cited = 'HTLM1/'+mid
            anchored, typed = [], set()
            if lane == 'luna':
                for signal in note.get('signals', []):
                    if any(m.get('message_id') == mid and m.get('pointer') == cited and
                           m.get('source_ordinal') in (None, ordinal) for m in signal.get('message_refs', [])):
                        typed.add(signal['type'])
                        anchored.append(words(signal.get('terms')))
                focused = bool(typed)
            else:
                for idx, signal in enumerate(note.get('pilot_notes', [])):
                    if signal['evidence_ref'] != cited:
                        continue
                    anchored.append(words(signal.get('observation')))
                    if signal.get('basis') == 'observation':
                        typed.add('observation')
                    if g.reviews.get(f'HTLO1/{row_id}/pilot_notes/{idx}') == {'retain'}:
                        typed.add('retained')
                focused = cited in note.get('evidence_refs', []) or bool(anchored)
            if status != 'complete':
                c['partialNotes'] += 1
                focused = False
                typed.clear()
            basis = 'partial' if status != 'complete' else 'linked' if focused else 'unit'
            info = [words(note.get(k)) for k in ('name', 'summary', 'tags', 'category', 'concepts')]
            r.record([ref], Note(lane, ident, ptr, '\n'.join(info+anchored), tuple(sorted(typed)),
                                 basis, revision=key(payload)))
            c[lane+'Linked'] += 1


def _chapters(g, units, r, meta):
    """Semantic chapter joins stay contextual even if the chapter spans just one unit."""
    if meta['bytes'] > 64*1024**2:
        raise ValueError('chapter_revision_budget')
    edition, reading = meta['edition'], meta['reading_edition']
    blocked = {s.split('/', 1)[1] for s in g.omit if s.startswith('ornith/')}
    r.pins['semantic'] = edition
    total = 0
    for idx, first, last, ids, text in g.db.execute("""
            select j.key, json_extract(j.value,'$.first_turn'),json_extract(j.value,'$.last_turn'),
              json_extract(j.value,'$.evidence_results'),
              json_extract(j.value,'$.name','$.summary','$.analysis')
            from semantic_editions s, json_each(s.document_json,'$.chapters') j
            where s.edition=?""", (edition,)):
        total += 1
        if not (0 < first <= last <= meta['last_turn']):
            raise ValueError('semantic_chapter_range')
        if set(json.loads(ids or '[]')) & blocked:
            r.coverage['withheldChapters'] += 1
            continue
        ptrs = [f'HTLN1/{reading}/T{n:07d}' for n in range(first, last+1)]
        if r.withheld.intersection(ptrs):
            r.coverage['withheldChapters'] += 1
            continue
        refs = {units[ptr][0] for ptr in ptrs if ptr in units}
        if not refs:
            continue
        cid = f'HTLS1/{edition}/CH{idx+1:07d}'
        if len(text) > 64*1024:
            r.coverage['omittedChapterSize'] += 1
            continue
        r.groups[cid].update(refs)
        r.record(refs, Note('chapter', cid, cid, '\n'.join(words(v) for v in json.loads(text)),
                            revision=key(edition, first, last, ids, text)))
        r.coverage['chaptersLinked'] += 1
    r.coverage['chaptersSaved'] = total


def _volumes(g, units, r, *, selected=None):
    saved = []
    for ordinal, in g.batches.execute("select ordinal from batches where status='saved' order by ordinal"):
        if selected is not None and ordinal not in selected:
            continue
        _, result, packet = g.lib.batch(g.batches, g.cfg, ordinal=ordinal)
        saved.append(result['result_ref'])
        blocked = g.lib.held_chapters(packet, g.omit)
        targets = {}
        for ch in packet['chapters']:
            k = ch['chapter_ref']
            if any(p in r.withheld for p in ch['pointers']):
                blocked.add(k)
            targets[k] = {units[p][0] for p in ch['pointers'] if p in units}
        r.coverage['libraryInputs'] += len(targets)
        for vol in result['volumes']:
            r.coverage['volumesSaved'] += 1
            if not set(vol['chapter_refs']) <= targets.keys():
                raise ValueError('foreign_chapter_ref')
            if set(vol['chapter_refs']) & blocked:
                r.coverage['withheldVolumes'] += 1
                continue
            vid = vol['edition_ref']
            # Restrict to claims or summary portions citing this exact chapter.
            # No transitive credit from other chapters or a previous volume.
            material = defaultdict(list)
            for claim in [vol['summary'], *vol['claims']]:
                if not set(claim['evidence_refs']) <= set(vol['chapter_refs']):
                    r.coverage['uncitedSections'] += 1
                    continue
                for k in claim['evidence_refs']:
                    if targets[k]:
                        material[k].append(words(claim.get('text')))
            if not material:
                continue
            r.coverage['volumesLinked'] += 1
            for k, phrases in material.items():
                r.groups[vid].update(targets[k])
                for ref in targets[k]:
                    r.batches[ref].add(ordinal)
                r.record(targets[k], Note('volume', vid, result['result_ref'],
                                           '\n'.join(phrases), chapter=k,
                                           revision=key(result['result_ref'], k, phrases)))
    r.pins['campaign'] = key(saved)
    r.coverage['verifiedBatches'] = len(saved)


def read(g, linked, counts):
    r = Reading()
    r.coverage.update(counts)
    units, meta = membership(g, linked, r)
    _first(g, units, r)
    _sol(g, units, r)
    scope_union(g, r)
    _chapters(g, units, r, meta)
    _volumes(g, units, r)
    index_readings(g,units,r)
    return r.seal(g)


def sol_results(g, selected=None, original=None):
    """Read the two distinct Sol passes. Both have their own immutable receipt scheme."""
    from turn_ledger import sol_corpus
    from turn_ledger.core import digest
    root = g.root / sol_corpus.ROOT_NAME
    run = json.loads((root/'manifest.json').read_bytes())['run_id']
    for path in sorted((root/'results').glob('*/*.json')):
        if original is not None and path.stem not in original:
            continue
        if (any(x.is_symlink() for x in [path, path.parent, root/'results']) or
                path.stat().st_size > 2*1024**2):
            raise ValueError('invalid_first_pass_locator')
        record = json.loads(path.read_bytes())
        ptr = record['pointer']
        if record['validation_error'] is not None:
            yield 'sol', record, ptr, 0
            continue
        if not sol_corpus._verified(record, run, ptr, record['packet']):
            raise ValueError('invalid_first_pass_receipt')
        yield 'sol', record, ptr, 2
    query = """select u.pointer,u.state,u.run_id,u.ordinal,u.packet_sha,r.record_json
          from units u join results r using (run_id,ordinal) order by u.run_id,u.ordinal"""
    params=()
    if selected is not None:
        query=query.replace(' order by u.run_id', ' where u.pointer in (select value from json_each(?)) order by u.run_id')
        params=(_stable(sorted(selected)),)
    for ptr, state, run, n, packet_sha, raw in g.sol61.execute(query,params):
        if len(raw) > 2*1024**2:
            raise ValueError('unbounded_sol_receipt')
        record = json.loads(raw)
        if ((record['pointer'],record['state'],record['run_id'],record['ordinal']) != (ptr,state,run,n)
                or record['packet']['packet_sha256'] != packet_sha
                or digest({k: v for k, v in record.items() if k != 'receipt_sha256'}) != record['receipt_sha256']):
            raise ValueError('invalid_sol61_receipt')
        if state in ('partial','full') and (record['validation_error'] or
                 record['authored']['packet_sha256'] != packet_sha):
            raise ValueError('invalid_sol_scaffold')
        yield 'sol61', record, ptr, {'partial':1,'full':2}.get(state, 0)


def _sol(g, units, r, *, original=None):
    for lane, d, ptr, quality in sol_results(g, units if original is not None else None, original):
        r.coverage[lane+'Saved'] += 1
        if not quality:
            r.coverage[lane+'Rejected'] += 1
            continue
        r.quality[ptr][lane] = max(r.quality[ptr].get(lane, 0), quality)
        if ptr not in units:
            continue
        ref, mid, _ = units[ptr]
        ident = lane+'/'+(d['result_id'] if lane=='sol' else d['receipt_sha256'])
        if ident in g.omit:
            r.withheld.add(ptr)
            r.coverage[lane+'Held'] += 1
            continue
        packet = d['packet']
        # The saved packet can contain prior context, tool events, or omitted text.
        # Its body remains with the owner. Only focal interpreted statements count here.
        out = d['output'] if lane == 'sol' else d['authored']['output']
        cited = 'HTLM1/'+mid
        notes = [n for n in out.get('pilot_notes', []) if n.get('evidence_ref') == cited]
        focused = bool(notes) or cited in out.get('evidence_refs', [])
        signals = ('observation',) if any(n.get('basis')=='observation' for n in notes) else ()
        basis = 'partial' if quality == 1 else ('linked' if focused else 'unit')
        if packet.get('omitted_messages') or packet.get('omitted_chars'):
            r.coverage[lane+'PacketOmissions'] += 1
        text = [words(out.get(k)) for k in ('name','summary','category','tags','concepts')]
        text.extend(words(n.get('observation')) for n in notes)
        r.record([ref], Note(lane, ident, ptr, '\n'.join(text), signals if quality > 1 else (),
                             basis, revision=d['receipt_sha256']))
        r.coverage[lane+'Linked'] += 1


def signatures(c, edition):
    """Group by ordered revision membership *and* native source placement.

    A changed context window, reading policy, conversation or even one member
    changes the unit. Ordinals are addresses within an edition, not identities.
    """
    policy, turns, segments = c.execute(
        "select policy,turns,segments from reading_editions where edition=?", (edition,)).fetchone()
    header = {n: (f'HTLN1/{edition}/{kind}{k:07d}', kind, key(policy, s, conv, kind, p, a, pair), m)
         for n,kind,k,s,conv,p,a,pair,m in c.execute("""
            select ordinal,kind,kind_ordinal,source,conversation,pilot_ref,attribution,pairing,message_count
            from reading_units where edition=? order by ordinal""",(edition,))}
    if len(header) != turns+segments:
        raise ValueError('reading_total_drift')
    members = defaultdict(list)
    for unit, pos, msg, order in c.execute("""select unit_ordinal,position,message_id,source_ordinal
            from reading_members where edition=? order by unit_ordinal,position""", (edition,)):
        if pos != len(members[unit])+1:
            raise ValueError('member_order_drift')
        members[unit].append((msg, order))
    if members.keys() != header.keys():
        raise ValueError('reading_units_missing')
    for ident, (ptr, kind, meta, ct) in header.items():
        if len(members[ident]) != ct:
            raise ValueError('member_count_drift')
        yield ptr, kind, key(meta, members[ident])


def scope_union(g, r):
    """Report historical coverage and present applicability independently."""
    c = g.db
    targets = {p[6:46] for p in r.quality if POINTER.fullmatch(p)}
    frozen = g.sol61.execute("select distinct substr(pointer,7,40) from units").fetchall()
    if len(frozen) != 1:
        raise ValueError('need_explicit_selection')
    recent = c.execute("select edition from reading_editions order by created_at desc,edition desc limit 1").fetchone()[0]
    union = defaultdict(dict)
    counts = Counter()
    banks = {}
    for edition in sorted(targets | {recent}):
        bank = {}
        for ptr, kind, sig in signatures(c, edition):
            if sig in bank:
                raise ValueError('nonunique_reading_unit')
            bank[sig] = kind
            for lane, grade in r.quality.get(ptr, {}).items():
                union[sig][lane] = max(union[sig].get(lane,0), grade)
        if edition in (recent, frozen[0][0]):
            banks[edition] = bank
    r.scopes['lanes'] = {lane: dict(full=sum(v.get(lane)==2 for v in union.values()),
                                  partial=sum(v.get(lane)==1 for v in union.values()))
                       for lane in ('luna','ornith','sol','sol61')}
    for k, ed in (('sprint', frozen[0][0]), ('latestReading', recent)):
        bins = {j: Counter(units=0, full=0, partialOnly=0, withoutExactNote=0, multiple=0)
                for j in ('T','E')}
        for sig, kind in banks[ed].items():
            marks = union.get(sig, {})
            grade = max(marks.values(), default=0)
            bins[kind].update(units=1, multiple=int(len(marks)>1))
            bins[kind][('withoutExactNote','partialOnly','full')[grade]] += 1
            if k == 'sprint' and 'sol61' in marks:
                counts['additionalReading' if len(marks)>1 else 'newCoverage'] += 1
        stamped = c.execute('select created_at from reading_editions where edition=?',(ed,)).fetchone()[0]
        r.scopes[k] = dict(bins, captured=stamped)
        r.pins[k] = ed
    r.scopes['sprintGain'] = dict(counts)


def _focus_pin(g, mid):
    row=g.db.execute("""select source, source_key, native_id, actor, attribution, body
                        from corpus_messages where message_id=? and role='user'
                        and attribution<>'injected_context'""",(mid,)).fetchone()
    if not row:
        raise ValueError('interpretation_anchor_unavailable')
    return key(mid,*row)


def index_readings(g,units,r):
    """Pin routes, without copying a passage or a note into the index."""
    pins={}
    for ptr,(ref,mid,ordinal) in units.items():
        if not r.notes.get(ref):
            continue
        if mid not in pins:
            pins[mid]=_focus_pin(g,mid)
        r.locators.setdefault(ref,[]).append([ptr,mid,ordinal,pins[mid]])


def route(r,ref):
    return dict(anchors=r.locators.get(ref,[]),batches=sorted(r.batches.get(ref,())),
                originals=sorted({n.identifier.rsplit(':',1)[-1]
                                  for n in r.notes.get(ref,()) if n.kind=='sol'}))


def reopen(g,records,pins,withheld):
    """Revalidate only the admitted raw anchors and selected interpretations.

    All hold decisions apply, including those on a different member of a
    shared chapter. The caller must also compare the complete per-input
    interpretation digests before returning any result.
    """
    if not (1<=len(records)<=24) or len({r['occurrence'] for r in records})!=len(records):
        raise ValueError('distinct_exact_inputs_required')
    if pins['controls']!=g.pin or pins['policy']!=g.pin:
        raise ValueError('reading_policy_changed')
    r=Reading()
    r.withheld.update(withheld)
    units={}
    batches=set()
    originals=set()
    for row in records:
        ref=row['occurrence']
        loc=row['noteRoute']
        if not loc['anchors'] and row['reading']['sources']:
            raise ValueError('missing_interpretation_anchor')
        batches.update(loc['batches'])
        originals.update(loc['originals'])
        for ptr,mid,ordinal,stamp in loc['anchors']:
            label=POINTER.fullmatch(ptr)
            if (ptr in units or not label or label[2]!='T' or len(units)>=1024
                    or _focus_pin(g,mid)!=stamp):
                raise ValueError('interpretation_anchor_changed')
            link=g.db.execute("""select m.message_id,m.source_ordinal,u.message_count
                  from reading_units u join reading_members m on m.edition=u.edition
                    and m.unit_ordinal=u.ordinal and m.position=1
                  where u.edition=? and u.kind='T' and u.kind_ordinal=?""",
                  (label[1],int(label[3]))).fetchall()
            if len(link)!=1 or tuple(link[0][:2])!=(mid,ordinal) or link[0][2]<1:
                raise ValueError('interpretation_membership_changed')
            units[ptr]=(ref,mid,ordinal)
    if not units:
        return r
    meta=g.semantic.metadata(g.db,g.semantic.spec(g.db,'latest'))
    if meta['edition']!=pins['semantic']:
        raise ValueError('interpretation_chapter_revision_changed')
    _first(g,units,r,selected=True)
    _sol(g,units,r,original=originals)
    _chapters(g,units,r,meta)
    _volumes(g,units,r,selected=batches)
    return r
