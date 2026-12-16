"""Reconcile source revisions in the owner's read-only skill projection.

Freeze native source boundaries and stream *only* the required Codex rollouts.
Preserve the old contribution edition. A receipt is never a replacement for
the authorized original. Nothing here writes into ingestion or restarts it.
"""
from collections import Counter, defaultdict
import contextlib
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import time

import contribution_metrics as cm
import contribution_report as cr
import contribution_sources as cs
import second_brain as brain
import skill_sources as src

SCHEMA = "hapa.contribution-scope.v2"
PRIOR = 'a7eb39f13017f3df0cc4b13497e5bf553c2049ba315d9d1e6f59b504929efc7c'
REVISED = '07e646cc79eeff75e82922b6e0320c5b09ff50a77dc951837cca34358370bf5d'


def stable_json(x):
    return json.dumps(x, ensure_ascii=False, separators=(',', ':'), sort_keys=True)


def snapshot(home, receipts, target):
    """Metadata only, bounded, no payload, never re-freeze an existing snapshot."""
    cm.require_home(target)
    prior = json.loads((receipts/'scope.json').read_bytes())
    version = cs.digest(Path(cs.__file__).read_text())
    if prior['version'] != version and (prior['version'], version) != (PRIOR, REVISED):
        raise ValueError('wrong_contribution_reader')
    old = {r['key']: r for r in prior['rows']}
    if target.exists():
        manifest = json.loads(target.read_bytes())
        if manifest['schema'] != SCHEMA or manifest['reader'] != version or manifest['prior'] != src.key(prior):
            raise ValueError('invalid_scope_or_reader')
        return manifest
    manifest = dict(schema=SCHEMA, reader=version, prior=src.key(prior), at=brain.now_iso(),
                    rows=cs.frozen(list(cs.registered_files(home))))
    if len({x['key'] for x in manifest['rows']}) != len(manifest['rows']):
        raise ValueError('duplicate_session')
    if old.keys()-{r['key'] for r in manifest['rows']}:
        raise ValueError('missing_prior_session')
    cs.atomic(target, manifest)
    return manifest


def _refresh_item(items, platform, tid, native, pair, revision, origin, counts, *,
                  root=None, pending=False, input_time=None, priority=False):
    ref = src.key(platform, tid, native)
    old = items.get(ref)
    if pair.disposition not in cm.VISIBLE:
        counts[platform+'.skipped.'+pair.disposition] += 1
        return
    raw = brain.scrub_sensitive_text(pair.user.body)
    if not raw.strip() or not cs.authored_text(raw).strip():
        counts[platform+'.empty'] += 1
        return
    digest = src.checksum(raw)
    reply = '\n'.join(brain.scrub_sensitive_text(m.body) for m in pair.replies)
    # Visible symbols, reactions and mathematical notation can answer a
    # question even if the independent word counter returns zero.
    has_visible = bool(reply.strip())
    if has_visible and not brain.word_count(reply):
        counts[platform+'.symbolResponseObservations']+=1
    if old and old.digest != digest:
        # A short connector excerpt cannot supersede the verified full input.
        counts[platform+'.differentInput'] += 1
        why=src.version_difference(old.request,raw,attachment=origin.startswith('connector_interval'))
        counts['observedVersion.'+platform+'.'+why]+=1
        return
    if old and platform=='codex':
        old.prompt_order = pair.user.line
    if old and (old.native_thread != tid or str(old.input_id) != native):
        raise ValueError('occurrence_identity_mismatch')
    refs = [(str(m.line) if platform == 'codex' else m.key, m.key,
             src.checksum(brain.scrub_sensitive_text(m.body))) for m in pair.replies]
    models = [m.model or None for m in pair.replies]
    if old and old.paired:
        if old.reply_digest == src.checksum(reply):
            old.answer(reply, refs, models if any(models) else ())
            if old.source == 'unresolved':
                old.accept(raw, 'reconciled')
            return
        extended=False
        if (platform=='codex' and origin=='codex_archive' and old.response and old.reply_parts
                and len(refs)>len(old.reply_parts)):
            # Require a strict ordered extension. A later run will still be
            # separated by its native markers before use as context.
            from skill_runs import lines
            prefix=[brain.scrub_sensitive_text(m.body) for m in pair.replies[:len(old.reply_parts)]]
            extended=lines(old)==prefix
        if not extended and not (priority and has_visible and old.origin.startswith('connector_interval')
                and origin == 'connector_interval' and old.response and
                cs.normalized(reply).startswith(cs.normalized(old.response))):
            counts[platform+'.differentReply'] += 1
            return
        counts[platform+'.extendedReply'] += 1
    if old and not old.paired and (not has_visible or pending):
        if old.source == 'unresolved':
            old.accept(raw, 'reconciled')
        return
    if pending:
        counts[platform+'.inProgress'] += 1
    if not old:
        counts[platform+'.new'] += 1
    elif not old.paired:
        counts[platform+'.late'] += 1
    paired = has_visible and not pending
    # Keep the canonical link to the existing record. No invented turn IDs.
    v = src.Item(ref, platform, old.thread if old else root or tid,
                 old.when if old else input_time or pair.user.stamp,
                 origin, old.turn if old else None, old.message if old else None,
                 paired, digest, src.checksum(reply) if paired else None, input_id=native,
                 native_thread=tid, native_source=revision, complete=bool(paired and pair.terminal),
                 owner_turn=old.owner_turn if old else None, order=old.order if old else 0)
    if not v.accept(raw, 'pending' if pending else 'refreshed'):
        raise ValueError('unrecognized_authorship')
    v.prompt_order = pair.user.line if platform == 'codex' else old.prompt_order if old else None
    v.input_stamp = old.input_stamp if old else v.when
    v.time_basis = ('interval' if origin.startswith('connector_interval') else
                    'source' if v.input_stamp else 'undated')
    if old and old.origin=='openai_export' and origin.startswith('connector_interval'):
        # A better answer cannot demote a native input time or erase its
        # branch ancestry. Keep the earlier source version alongside the join.
        v.clock,v.clock_basis=old.clock,old.clock_basis
        v.time_basis=old.time_basis
        v.raw_key=old.raw_key
        v.source_order=old.source_order
        v.branch_parent=old.branch_parent
        v.native_source=old.native_source
    if paired:
        v.answer(reply, refs, models)
        counts[platform+'.pairedDelta'] += int(not old or not old.paired)
    items[ref] = v


def _verified_file(home, entry):
    p = Path(entry['file'])
    if (not p.is_absolute() or p.is_symlink() or
        not p.resolve(strict=True).is_relative_to((home/'sessions').resolve()) or
        not p.name.endswith((entry['key']+'.jsonl', entry['key']+'.jsonl.zst'))):
        raise ValueError('invalid_session_locator')
    return p


def sessions(items, home, receipts, decoder, manifest, counts, deadline, checkpoint=None, collector=None, history=None):
    prior = json.loads((receipts/'scope.json').read_bytes())
    old = {x['key']: x for x in prior['rows']}
    current = {key: (origin, path) for key, origin, path in cs.registered_files(home)}
    needed = {v.native_thread for v in items.values() if v.platform == 'codex'
              and (v.source == 'unresolved' or (v.paired and not v.response))}
    if collector:
        needed.update(collector.additional_sessions)
    recorded = dt.datetime.fromisoformat(manifest['at'].replace('Z', '+00:00')).timestamp()
    counts['sessionsFrozen'] = len(manifest['rows'])
    for e in manifest['rows']:
        tid, origin = e['key'], e['origin']
        if origin not in ('user', 'realtime_voice'):
            counts['sessionsOutsidePersonScope'] += 1
            continue
        if not e['file']:
            counts['sessionsUnavailable'] += 1
            continue
        path = _verified_file(home, e)
        if current.get(tid) != (origin, path):
            raise ValueError('source_locator_changed')
        changed = e != old.get(tid)
        previous=None
        if not changed:
            previous = json.loads((receipts/(cs.digest(tid)+'.json')).read_bytes())
            if previous['item'] != e:
                raise ValueError('changed_session_receipt')
        native_only=not changed and tid not in needed
        if native_only:
            counts['sessionsUnchanged'] += 1
            if not history or history.restore(tid,e,previous['counts']['digest']):
                continue
        if time.monotonic()+280 >= deadline:
            raise TimeoutError('insufficient_archive_lease')
        seen = Counter()
        stream = cs.source_events(path, decoder, e['size'], time.monotonic()+275, seen)
        if history:
            from skill_runs import Markers
            markers=Markers()
            stream=markers.watch(stream)
        pairs = cs.codex_pairs(stream, origin, seen)
        if not changed:
            if seen['digest'] != previous['counts']['digest']:
                raise ValueError('session_prefix_changed')
        elif tid in old:
            # Require all retained native input identities and fingerprints
            # even when the last prompt now has a response.
            prior_inputs = {v.input_id:v.digest for v in items.values()
                            if v.platform == 'codex' and v.native_thread == tid}
            for pair in pairs:
                n = str(pair.user.line)
                if n in prior_inputs and prior_inputs[n] != src.checksum(brain.scrub_sensitive_text(pair.user.body)):
                    raise ValueError('session_occurrence_changed')
                prior_inputs.pop(n, None)
            if prior_inputs:
                raise ValueError('session_occurrences_missing')
        if history:
            history.add(tid,e,seen['digest'],markers,pairs,cache=native_only)
        if native_only:
            continue
        counts['changedSessions' if changed else 'answerSources'] += 1
        for pair in pairs:
            if pair.user.body.lstrip().startswith('<external_codex_apps_writing_block_edits'):
                continue
            pending = pair is pairs[-1] and not pair.terminal and path.suffix != '.zst' and (
                recorded-e['modified']/1e9 < 300)
            _refresh_item(items, 'codex', tid, str(pair.user.line), pair, seen['digest'],
                          'codex_archive', counts, pending=pending)
            if collector:
                collector.accept(items, 'codex', tid, str(pair.user.line), pair, seen['digest'],
                                 'codex_archive', counts)
        if checkpoint:
            checkpoint(tid, e, seen, pairs)


def verified_people(config,pending):
    """Evaluate role with the entire owner scope, even on a one-turn lookup.

    In particular Hermes' CLI identity check depends on the number of human
    prompts within the *compressed root*. Reducing the input first changes it.
    """
    if len({p[0] for p in pending})!=1 or pending[0][0] not in ('hermes','bionic'):
        raise ValueError('mixed_role_harness')
    by_native = {}
    for platform, tid, rev, origin, pair in pending:
        if pair.user.key in by_native:
            raise ValueError('duplicate_role_locator')
        attrs = cs.compact(pair)
        by_native[pair.user.key] = dict(disposition=pair.disposition if attrs[7] else 'unanswered',
                                        response_digest=attrs[8], prompt_digest=attrs[3], thread_ref=tid)
    roles = cr.hermes_sides if platform == 'hermes' else cr.bionic_sides
    people = {}
    for k, body, root, kind in roles(config, by_native):
        if src.checksum(brain.scrub_sensitive_text(body)) != by_native[k]['prompt_digest']:
            raise ValueError('actor_source_changed')
        if kind == 'person':
            people[k] = root
    return people


def same_input(items,tid,pair,origin,counts):
    """Link a new connector answer only to the same native user occurrence.

    A native export stores the image separately. Both the ID and the
    remaining words must agree before carrying that answer across.
    """
    if not origin.startswith('connector_interval') or not pair.replies:
        return pair
    old=items.get(src.key('chatgpt',tid,pair.user.key))
    if not old or old.paired or old.origin!='openai_export' or not old.request:
        return pair
    raw=pair.user.body
    bare=src.connector_text(raw)
    if raw==bare or src.checksum(brain.scrub_sensitive_text(bare))!=old.digest:
        return pair
    from copy import copy
    joined=copy(pair)
    joined.user=copy(pair.user)
    joined.user.body=bare
    counts['chatgpt.attachmentJoin']+=1
    return joined


def sources(items, library, inbox, counts, *, collector=None, extra=()):
    config = json.loads(library.read_bytes())
    reader = type('Reader', (), {'counts': defaultdict(Counter), 'precise_clocks': bool(collector)})()
    for adapter in (cr.select_chat, cr.hermes, cr.pi, cr.bionic):
        pending = []
        for platform, tid, _, rev, origin, pair in adapter(reader, config):
            if platform=='chatgpt' and collector:
                pair=same_input(items,tid,pair,origin,counts)
            if platform in ('hermes', 'bionic') and pair.disposition in cm.VISIBLE:
                pending.append((platform, tid, rev, origin, pair))
            else:
                _refresh_item(items, platform, tid, pair.user.key, pair, rev, origin, counts)
                if collector:
                    collector.accept(items, platform, tid, pair.user.key, pair, rev, origin, counts)
        if pending:
            # Re-run owner placement before using any new sessions or newly
            # available replies, including compression and branch checks.
            people = verified_people(config,pending)
            for platform, tid, rev, origin, pair in pending:
                if pair.user.key in people:
                    _refresh_item(items, platform, tid, pair.user.key, pair, rev, origin, counts,
                                  root=people[pair.user.key])
                    if collector:
                        collector.accept(items, platform, tid, pair.user.key, pair, rev, origin, counts)
                else:
                    counts[platform+'.roleExcluded'] += 1
    for folder in ([inbox] if inbox else []) + list(extra):
        override = dict(config, chatgpt_connector=str(folder))
        for platform, tid, _, rev, origin, pair in cr.select_chat(reader, override, connector_only=True):
            if origin.startswith('connector_interval'):
                if collector:
                    pair=same_input(items,tid,pair,origin,counts)
                _refresh_item(items, platform, tid, pair.user.key, pair, rev, origin, counts, priority=True)
                if collector:
                    collector.accept(items, platform, tid, pair.user.key, pair, rev, origin, counts)
    return reader.counts
