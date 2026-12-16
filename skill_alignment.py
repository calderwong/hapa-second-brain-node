"""Private alignment across the dated text pass, source-only placements and later data.

A source with no authored text has an identity but contributes no text practice.
The original personal contribution report is a frozen comparison, never rewritten.
"""
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import re

import contribution_sources as cs
import second_brain as brain
import skill_sources as src
import skill_ids as ids


def iso(t):
    if not t:
        return None
    try:
        d=datetime.fromisoformat(str(t).replace('Z','+00:00'))
        return d.astimezone(timezone.utc) if d.tzinfo else None
    except (OverflowError,ValueError):
        return None


def time_observation(v, message, origin, counts):
    """Record an item time or a source interval. Never interpolate an event time."""
    t = iso(message.stamp)
    if not t:
        return
    interval = getattr(message, 'interval', None)
    basis = 'interval' if interval else 'source'
    prev = iso(v.clock or v.input_stamp)
    if prev:
        if v.clock_basis == 'source' and basis == 'interval':
            return
        if prev.replace(microsecond=0) != t.replace(microsecond=0):
            # Different owners or revisions may attach different times to the
            # same ID. Keep the original, except replacing an interval with
            # a native timestamp from the same message.
            if not (basis == 'source' and (v.clock_basis or v.time_basis)=='interval'):
                counts['clockConflicts'] += 1
                return
        if prev.microsecond and t.microsecond != prev.microsecond:
            counts['clockConflicts'] += 1
            return
        if t.microsecond and not prev.microsecond:
            counts['restoredFractions'] += 1
    if origin == 'codex_archive' and message.line != int(v.input_id):
        raise ValueError('codex_input_order')
    v.interval = interval
    v.clock_basis = basis
    v.clock = t.isoformat()


def input_model(v,message,origin,revision):
    """Only a profile on the exact human message. Never read a hidden response or thread default."""
    if v.platform!='chatgpt' or origin!='openai_export':
        return
    model=message.model
    if not isinstance(model,str) or model.strip().casefold() in ids.UNKNOWN:
        return
    if not re.fullmatch(r'[A-Za-z0-9_+./:-]{1,128}',model) or v.input_id!=message.key:
        raise ValueError('unexpected_input_profile')
    observation={'model':model,'source':revision,'basis':'input-message'}
    if v.input_profile and v.input_profile!=observation:
        raise ValueError('conflicting_input_profile')
    v.input_profile=observation


def source_refs(pair, platform):
    return tuple((str(m.line) if platform=='codex' else m.key,
                  m.key, src.checksum(brain.scrub_sensitive_text(m.body)))
                 for m in pair.replies)


def supplements(cfg):
    if 'supplements' not in cfg:
        return []
    p=cfg['supplements']
    if (p.is_symlink() or p.parent!=cfg['target'] or p.stat().st_size>65536 or
            p.stat().st_mode&0o077):
        raise ValueError('untrusted_supplement_list')
    batches=json.loads(p.read_bytes())
    if type(batches)!=list or len(set(batches))!=len(batches) or len(batches)>128:
        raise ValueError('invalid_supplement_list')
    dirs=[]
    for name in batches:
        if not re.fullmatch('[a-z][a-z0-9-]{2,63}',name):
            raise ValueError('invalid_supplement_key')
        d=cfg['target']/name
        if d.is_symlink() or d.resolve(strict=True)!=d or not d.is_dir() or d.stat().st_mode&0o077:
            raise ValueError('invalid_supplement_root')
        dirs.append(d)
    return dirs


class Collector:
    def __init__(self, db):
        self.slots = {r['event_key']:dict(r) for r in db.execute("""
            select event_key,platform,thread_ref,input_ref,disposition,prompt_digest,
                   original_time,source_digest,message_id,turn_id,origin,response_digest
            from contribution_occurrences where platform in ('codex','chatgpt')
            and disposition in ('mediaOnly','attachmentOrEmpty','active')""")}
        self.additional_sessions={s['thread_ref'] for s in self.slots.values() if s['platform']=='codex'}
        self.pairs=set()
        self.ordinary=set()

    def accept(self, items, platform, tid, native, pair, rev, origin, counts):
        ref=src.key(platform,tid,native)
        slot=self.slots.get(ref)
        v=items.get(ref)
        if not v and not slot:
            return
        body=brain.scrub_sensitive_text(pair.user.body)
        digest=src.checksum(body)
        if slot and (slot['prompt_digest']!=digest or
                     (platform,tid,native)!=(slot['platform'],slot['thread_ref'],slot['input_ref'])):
            counts['differentReference']+=1
            return
        if v is not None and (v.digest!=digest or v.native_thread!=tid or v.input_id!=native):
            return
        replies=[brain.scrub_sensitive_text(m.body) for m in pair.replies]
        visible='\n'.join(replies)
        if not v:
            # Never fabricate a prompt for a photo or an empty form answer.
            if slot['disposition'] not in ('mediaOnly','attachmentOrEmpty'):
                return
            if (slot['disposition']=='mediaOnly' and pair.disposition!='mediaOnly') or cs.authored_text(body):
                return
            paired=bool(visible.strip())
            v=src.Item(ref,platform,tid,slot['original_time'],origin,None,slot['message_id'],
                       paired,digest,src.checksum(visible) if paired else None,
                       request='',source='reference',input_id=native,native_thread=tid,
                       native_source=rev,complete=bool(paired and pair.terminal),
                       owner_turn=slot['turn_id'],input_stamp=slot['original_time'],
                       input_kind='media' if slot['disposition']=='mediaOnly' else 'empty',
                       context_class=slot['disposition'])
            if paired and not v.answer(visible,source_refs(pair,platform),[m.model for m in pair.replies]):
                raise ValueError('reference_response')
            if platform=='codex':
                v.prompt_order=pair.user.line
            items[ref]=v
            counts['referenceInputs']+=1
        elif slot and slot['disposition']=='attachmentOrEmpty':
            # Non-word text such as punctuation can carry genuine feedback.
            v.context_class=slot['disposition']
            v.owner_turn=v.owner_turn or slot['turn_id']
            v.message=v.message or slot['message_id']
        if not v.raw_key:
            v.raw_key=pair.user.key
        if v.input_kind=='text' and v.request!=cs.authored_text(body):
            counts['whitespaceEditions']+=1
        if getattr(pair.user,'parent_key',None):
            v.branch_parent=src.key(platform,tid,pair.user.parent_key)
        time_observation(v,pair.user,origin,counts)
        input_model(v,pair.user,origin,rev)
        if v.paired and v.reply_digest!=src.checksum(visible):
            return
        v.edition_source=rev
        if v.paired:
            aligned=source_refs(pair,platform)
            if not aligned:
                raise ValueError('unbound_reply')
            if v.reply_refs and tuple(v.reply_refs)!=aligned:
                # Equivalent text at different message IDs is no reason to
                # merge editions or to change the existing link.
                counts['equivalentReplyEditions']+=1
                return
            v.reply_refs=aligned
            if visible == v.response:
                phases={'commentary':'C','final_answer':'F'}
                observed=''.join(phases.get(m.phase,'U') for m in pair.replies)
                if 'C' in observed or 'F' in observed or len(v.reply_phases)!=len(observed):
                    v.reply_phases=observed
                v.reply_parts=tuple((ref[0],ref[2],len(text)) for ref,text in zip(aligned,replies))
            self.pairs.add(ref)
        self.ordinary.add(ref)

    def finish(self, db, items, counts):
        actor={}
        for p, label in db.execute("""select distinct t.platform, b.display_name
                from information_attributions a join information_actors b using(actor_id)
                join ai_chat_turns t on a.target_id=t.turn_id and a.target_type='ai_turn'
                where a.relation='model_response_created'"""):
            if p in ids.CLIENT_ACTORS and label==ids.CLIENT_ACTORS[p][1]:
                actor[p]=label
        self._placement(db,items)
        for v in items.values():
            if v.platform=='chatgpt' and v.origin.startswith('connector_interval') and v.request:
                clean=src.connector_text(v.request)
                if clean!=v.request:
                    v.request=clean
                    counts['chatgpt.strippedAttachments']+=1
                    if not clean:
                        v.input_kind='media'
                        v.context_class='attachment-marker'
                        counts['chatgpt.attachmentOnly']+=1
            v.body_hash=cs.digest(v.request)
            v.actor_label=actor.get(v.platform) if v.paired else None
            # A native-only supplement has no claim on the older owner pair.
            if v.ref in self.pairs:
                v.alignment='native+owner' if v.base_refs else 'native'
            elif v.base_refs:
                v.alignment='owner'
            elif v.ref in self.ordinary:
                v.alignment='native-input'
            else:
                v.alignment='owner-input'
            v.owner_reply_state=(
                'open' if v.source=='pending' else 'no-visible-text' if not v.paired else
                'partial' if v.origin.endswith('_partial') else
                'nonterminal' if not v.complete else 'linked')
            if v.platform=='chatgpt' and v.origin=='openai_export':
                if v.branch_parent and (v.branch_parent not in items or
                        items[v.branch_parent].native_thread!=v.native_thread):
                    counts['unplacedParent']+=1
                    v.branch_parent=None
            if v.paired and not v.reply_parts:
                raise ValueError('missing_visible_reply_boundaries')
        counts['unplacedReferenceSlots']=len(set(self.slots)-items.keys())
        counts['nativeReplyAlignment']=len(self.pairs)

    def _placement(self, db, items):
        by_message={v.message:v for v in items.values() if v.message}
        for mid, ext, idx in db.execute("""select message_id,external_message_id,message_index
                from ai_chat_messages where role='user'"""):
            v=by_message.get(mid)
            if not v:
                continue
            if not v.raw_key:
                v.raw_key=ext
            v.source_order=v.source_order if v.source_order is not None else idx
        for v in items.values():
            if v.platform=='codex':
                v.source_order=int(v.input_id)
            if not v.raw_key:
                v.raw_key=v.input_id
