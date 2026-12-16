"""Resolve one full handle through owner sources. Never use adjacency as a reply link."""
from __future__ import annotations

from collections import Counter,defaultdict
from contextlib import closing
import json
from pathlib import Path
import time

import contribution_sources as cs
import contribution_report as cr
import second_brain as brain
import skill_alignment as link
import skill_find as search
import skill_inventory as inv
import skill_readings as sr
import skill_refresh as fresh
import skill_scaffold as sc
import skill_sources as src


def response(row, joined):
    if not row['paired'] or not joined:
        raise ValueError('no_verified_text_reply')
    if (row['replyDigest']!=src.checksum(joined) or row['responseHash']!=cs.digest(joined) or
            len(row['replyParts'])!=row['replyCount']):
        raise ValueError('response_revision_changed')
    start=0
    messages=[]
    for i,(ref,expected,n) in enumerate(row['replyParts']):
        if i:
            if joined[start:start+1]!='\n':
                raise ValueError('missing_response_separator')
            start+=1
        body=joined[start:start+n]
        if len(body)!=n or src.checksum(body)!=expected:
            raise ValueError('response_boundary_changed')
        messages.append(dict(id=ref,ordinal=i+1,role='assistant',
                             model=row['models'][i] if i<len(row['models']) else None,
                             text=body))
        start+=n
    if start!=len(joined) or not messages:
        raise ValueError('unexpected_response_tail')
    return messages


def checked_input(row, raw):
    if raw is None or src.checksum(raw)!=row['inputDigest']:
        return None
    text=cs.authored_text(raw)
    return text if cs.digest(text)==row['bodyKey'] else None


def owner(db,g,row,want_reply):
    """Fast path for a local owner message and its exact visible member list."""
    text=None
    answer=None
    thread=None
    if row['inputMessage']:
        m=db.execute("""select thread_id,content_text from ai_chat_messages
             where role='user' and message_id=? and platform=?""",(row['inputMessage'],row['harness'])).fetchone()
        if m:
            thread=m[0]
            text=checked_input(row,m[1])
    if text is None and row['ledger']:
        m=g.db.execute("""select body from corpus_messages where role='user'
             and attribution<>'injected_context' and message_id=?""",(row['ledger'],)).fetchone()
        if m and m[0]:
            text=checked_input(row,brain.scrub_sensitive_text(m[0]))
    if want_reply and row['paired'] and thread and row['ownerTurn'] and row['replyMessages']:
        t=db.execute("""select response_message_ids_json,assistant_message_id
                from ai_chat_turns where turn_id=? and thread_id=? and user_message_id=? and platform=?""",
                (row['ownerTurn'],thread,row['inputMessage'],row['harness'])).fetchone()
        if not t:
            raise ValueError('changed_owner_turn')
        ordered=list(dict.fromkeys(k for k in json.loads(t[0] or '[]')+[t[1]] if k))
        if len(ordered)>4096:
            raise ValueError('unexpected_response_width')
        observed={}
        for pos in range(0,len(ordered),512):
            keys=ordered[pos:pos+512]
            sql="""select message_id,content_text from ai_chat_messages where thread_id=?
                    and platform=? and role='assistant' and content_type in ("""
            sql+=','.join('?'*len(src.VISIBLE_REPLIES))+') and message_id in ('+','.join('?'*len(keys))+')'
            observed.update((k,v) for k,v in db.execute(sql,(thread,row['harness'],*src.VISIBLE_REPLIES,*keys))
                            if v and v.strip())
        members=[k for k in ordered if k in observed]
        if members!=row['replyMessages']:
            raise ValueError('different_visible_reply_order')
        joined='\n'.join(observed[k] for k in members)
        if cs.digest(joined)==row['responseHash']:
            answer=joined
    return text,answer


class Container:
    def __init__(self):
        self.counts=defaultdict(Counter)
        self.precise_clocks=True


def native_pairs(cfg,row,source_pins):
    platform=row['harness']
    tid=row['nativeThread']
    if platform=='codex':
        manifest=json.loads(cfg['scope'].read_bytes())
        if src.key(manifest)!=source_pins['scope']:
            raise ValueError('wrong_codex_scope')
        entries=[e for e in manifest['rows'] if e['key']==tid]
        if len(entries)!=1 or entries[0]['origin'] not in ('user','realtime_voice'):
            raise ValueError('unregistered_human_source')
        e=entries[0]
        file=fresh._verified_file(cfg['home'],e)
        if not any((a,b,c)==(tid,e['origin'],file) for a,b,c in cs.registered_files(cfg['home'])):
            raise ValueError('source_custody_changed')
        seen=Counter()
        events=cs.source_events(file,cfg['decoder'],e['size'],time.monotonic()+275,seen)
        pairs=cs.codex_pairs(events,e['origin'],seen)
        if seen['digest'] not in (row['sourceVersion'],row['currentSource']):
            raise ValueError('unrecognized_codex_prefix')
        for pair in pairs:
            if str(pair.user.line)==row['nativeInput']:
                yield pair
        return
    cfg_source=json.loads(cfg['library'].read_bytes())
    reader=Container()
    if platform=='chatgpt':
        if row['origin']=='openai_export':
            for version in dict.fromkeys([row['sourceVersion'],row['currentSource']]):
                if version:
                    for _,_,_,_,_,pair in cr.select_chat(reader,cfg_source,thread=tid,version=version):
                        if pair.user.key==row['nativeInput']:
                            yield pair
        # The exact snapshot matters; a connector page can never supply
        # a neighboring response on an unrelated edition.
        folders=[Path(cfg_source['chatgpt_connector'])]
        if cfg.get('inbox'):
            folders.append(cfg['inbox'])
        folders.extend(link.supplements(cfg))
        for folder in reversed(folders):
            conf=dict(cfg_source,chatgpt_connector=str(folder))
            for _,_,_,rev,_,pair in cr.select_chat(reader,conf,thread=tid,connector_only=True):
                if pair.user.key==row['nativeInput'] and rev in (row['sourceVersion'],row['currentSource']):
                    yield pair
        return
    if platform in ('hermes','bionic','pi'):
        adapter={'hermes':cr.hermes,'bionic':cr.bionic,'pi':cr.pi}[platform]
        for _,native,_,rev,_,pair in adapter(reader,cfg_source):
            if native==tid and pair.user.key==row['nativeInput'] and pair.disposition in ('answer','input'):
                if platform in ('bionic','hermes'):
                    # Recheck person placement. Exclude branch replays or autonomous authors.
                    role_adapter=cr.hermes_sides if platform=='hermes' else cr.bionic_sides
                    a=cs.compact(pair)
                    want={pair.user.key:dict(disposition=pair.disposition if a[7] else 'unanswered',
                          response_digest=a[8],prompt_digest=a[3],thread_ref=tid)}
                    proof=[(root,side) for _,_,root,side in role_adapter(cfg_source,want)]
                    if len(proof)!=1 or proof[0][1]!='person' or src.key(platform,proof[0][0])!=row['conversation']:
                        raise ValueError('unresolved_actor')
                yield pair


def resolve(cfg, index, row, *, replies=False, notes=False):
    pins=index['report']['sources']
    inv.approved(cfg,pins)
    with closing(cs.ro(cfg['database'])) as db,sr.gateway(cfg['registry']) as g:
        db.execute('BEGIN')
        if g.pin!=pins['policy']:
            raise ValueError('reevaluate_reading_policy')
        text,answer=owner(db,g,row,replies)
    via='owner'
    need=replies and row['paired']
    if text is None or (need and answer is None):
        for pair in native_pairs(cfg,row,pins):
            raw=brain.scrub_sensitive_text(pair.user.body)
            observed=checked_input(row,raw)
            if observed is None and src.checksum(raw)!=row['inputDigest']:
                continue
            if text is None:
                text=observed
            if need and answer is None:
                refs=[list(x) for x in link.source_refs(pair,row['harness'])]
                joined='\n'.join(brain.scrub_sensitive_text(m.body) for m in pair.replies)
                if refs==row['nativeReplies'] and cs.digest(joined)==row['responseHash']:
                    answer=joined
            via='native'
            if text is not None and (not need or answer is not None):
                break
    if text is None or (need and answer is None):
        raise ValueError('original_revision_unavailable')
    evidence=dict(schema='hapa.owner-turn/2',edition=index['edition'],id=row['id'],via=via,
                  actorBasis=row['agentBasis'],at=row['at'],timeBasis=row['timeBasis'],
                  conversation=row['conversation'],position=row['position'],inputKind=row['inputKind'],
                  occurrence=row['occurrence'],revision=row['revision'],nativeThread=row['nativeThread'],
                  nativeMessage=row['nativeInput'],ownerMessage=row['inputMessage'],ownerTurn=row['ownerTurn'],
                  originalKey=row['rawKey'],tags=row['tags'],source=row['alignment'],
                  user=dict(role='user',text=text),replyStatus=row['ownerReplyState'],
                  replyCount=row['replyCount'],replyDigest=row['replyDigest'],labelBasis=row['attribution'],
                  replies=response(row,answer) if need else [] if replies else None,
                  relatedArtifacts=row['matches'])
    if notes:
        # Always re-evaluate source and derivative holds before returning
        # interpretations. A stored ID is never authority to release a note.
        ed=sc.load(cfg,aligned=True)
        material=ed.reading.notes.get(row['occurrence'],())
        if (ed.pins!=pins or inv.lineage(material)!=row['reading']):
            raise ValueError('interpretation_source_changed')
        evidence['interpretations']=[dict(lane=n.kind,id=n.identifier,source=n.source,
              basis=n.basis,chapter=n.chapter,revision=n.revision,signals=list(n.signals),
              text=brain.scrub_sensitive_text(n.text)) for n in material]
    inv.approved(cfg,pins)
    return evidence
