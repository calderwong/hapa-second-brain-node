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
import skill_runs as runs
import skill_scaffold as sc
import skill_sources as src


def reply_layout(row):
    """One ordered source of identity, run attribution and message boundaries."""
    run=row.get('runWindow')
    members=[]
    if run:
        start_index=0
        for end,native,_,kind in run['groups']:
            if kind in ('same','child','interval'):
                members.extend([(native,kind)]*(end-start_index))
            start_index=end
        if len(members)!=row['replyCount']:
            raise ValueError('different_selected_run_size')
    for i,(ref,_,_) in enumerate(row['replyParts']):
        phase=(row.get('replyPhases') or 'U'*row['replyCount'])[i]
        part=dict(id=ref,ordinal=i+1,role='assistant',
                  phase={'C':'commentary','F':'final_answer','U':None}[phase],
                  model=row['models'][i] if i<len(row['models']) else None)
        if run:
            part.update(nativeTurn=members[i][0],runRelation=members[i][1])
        yield part


def response(row, joined):
    if not row['paired'] or not joined:
        raise ValueError('no_verified_text_reply')
    if (row['replyDigest']!=src.checksum(joined) or row['responseHash']!=cs.digest(joined) or
            len(row['replyParts'])!=row['replyCount']):
        raise ValueError('response_revision_changed')
    messages=[]
    start=0
    for part,(ref,expected,n) in zip(reply_layout(row),row['replyParts']):
        i=part['ordinal']-1
        if i:
            if joined[start:start+1]!='\n':
                raise ValueError('missing_response_separator')
            start+=1
        body=joined[start:start+n]
        if len(body)!=n or src.checksum(body)!=expected:
            raise ValueError('response_boundary_changed')
        messages.append(dict(part,text=body))
        start+=n
    if start!=len(joined) or not messages:
        raise ValueError('unexpected_response_tail')
    return messages


def checked_input(row, raw):
    if raw is None or src.checksum(raw)!=row['inputDigest']:
        return None
    text=cs.authored_text(raw)
    if row.get('harness')=='chatgpt' and row.get('origin','').startswith('connector_interval'):
        text=src.connector_text(text)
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
        joined=runs.select(row,[observed[k] for k in members])
        if joined is not None and cs.digest(joined)==row['responseHash']:
            answer=joined
    return text,answer


class Container:
    def __init__(self):
        self.counts=defaultdict(Counter)
        self.precise_clocks=True


def selected_pairs(cfg,rows,source_pins):
    """Route many handles through the same exact joins as a one-message read."""
    pending=defaultdict(dict)
    for row in rows:
        key=(row['nativeThread'],row['nativeInput'])
        h=row['harness']
        if key in pending[h]:
            raise ValueError('duplicate_native_key')
        pending[h][key]=row
    if 'codex' in pending:
        manifest=json.loads(cfg['scope'].read_bytes())
        if src.key(manifest)!=source_pins['scope']:
            raise ValueError('wrong_codex_scope')
        registry=set(cs.registered_files(cfg['home']))
        wanted=pending['codex']
        for tid in sorted({k[0] for k in wanted}):
            entries=[e for e in manifest['rows'] if e['key']==tid]
            if len(entries)!=1 or entries[0]['origin'] not in ('user','realtime_voice'):
                raise ValueError('unregistered_human_source')
            e=entries[0]
            file=fresh._verified_file(cfg['home'],e)
            if (tid,e['origin'],file) not in registry:
                raise ValueError('source_custody_changed')
            seen=Counter()
            events=cs.source_events(file,cfg['decoder'],e['size'],time.monotonic()+275,seen)
            pairs=cs.codex_pairs(events,e['origin'],seen)
            for pair in pairs:
                row=wanted.get((tid,str(pair.user.line)))
                if row:
                    if seen['digest'] not in (row['sourceVersion'],row['currentSource']):
                        raise ValueError('unrecognized_codex_prefix')
                    yield row,pair
    cfg_source=json.loads(cfg['library'].read_bytes())
    reader=Container()
    if 'chatgpt' in pending:
        wanted=pending['chatgpt']
        tids={k[0] for k in wanted}
        single=next(iter(tids)) if len(tids)==1 else None
        def wanted_version(row,rev):
            return row and rev and rev in (row['sourceVersion'],row['currentSource'])
        versions={k for row in wanted.values() if row['origin']=='openai_export'
                  for k in (row['sourceVersion'],row['currentSource']) if k}
        if versions:
            for _,tid,_,rev,_,pair in cr.select_chat(reader,cfg_source,thread=single,versions=versions):
                row=wanted.get((tid,pair.user.key))
                if row and row['origin']=='openai_export' and wanted_version(row,rev):
                    yield row,pair
        folders=[Path(cfg_source['chatgpt_connector'])]
        if cfg.get('inbox'):
            folders.append(cfg['inbox'])
        folders.extend(link.supplements(cfg))
        for folder in reversed(folders):
            conf=dict(cfg_source,chatgpt_connector=str(folder))
            for _,tid,_,rev,_,pair in cr.select_chat(reader,conf,thread=single,connector_only=True):
                row=wanted.get((tid,pair.user.key))
                if wanted_version(row,rev):
                    yield row,pair
    for platform in ('hermes','bionic','pi'):
        if platform not in pending:
            continue
        wanted=pending[platform]
        adapter={'hermes':cr.hermes,'bionic':cr.bionic,'pi':cr.pi}[platform]
        scope=[(h,session,rev,origin,pair) for h,session,_,rev,origin,pair in adapter(reader,cfg_source)
               if pair.disposition in fresh.cm.VISIBLE]
        roots=fresh.verified_people(cfg_source,scope) if platform!='pi' and scope else {}
        for _,native,rev,_,pair in scope:
            row=wanted.get((native,pair.user.key))
            if not row:
                continue
            if platform!='pi':
                root=roots.get(pair.user.key)
                if not root or src.key(platform,root)!=row['conversation']:
                    raise ValueError('unresolved_actor')
            yield row,pair


def native_pairs(cfg,row,source_pins):
    for _,pair in selected_pairs(cfg,[row],source_pins):
        yield pair


def restore(row,pair,text,answer,replies):
    raw=brain.scrub_sensitive_text(pair.user.body)
    if (row['harness']=='chatgpt' and row['origin'].startswith('connector_interval')
            and src.checksum(raw)!=row['inputDigest']):
        raw=src.connector_text(raw)
    observed=checked_input(row,raw)
    if observed is None and src.checksum(raw)!=row['inputDigest']:
        return text,answer
    if text is None:
        text=observed
    if replies and row['paired'] and answer is None:
        refs=[list(x) for x in link.source_refs(pair,row['harness'])]
        joined=runs.select(row,[brain.scrub_sensitive_text(m.body) for m in pair.replies])
        if joined is not None and refs==[list(x) for x in row['nativeReplies']] and cs.digest(joined)==row['responseHash']:
            answer=joined
    return text,answer


def verify(cfg,index):
    """Read back the whole index once. Store only aggregate counts, never bodies."""
    pins=index['report']['sources']
    inv.approved(cfg,pins)
    successful=Counter()
    fallback={}
    # Retain two booleans per unresolved record, not a cross-archive transcript.
    def observe(row,via,text,answer):
        key=row['occurrence']
        had_input,had_reply=fallback.get(key,(False,False))
        if answer is not None:
            response(row,answer)
        ok_input=had_input or text is not None
        ok_reply=had_reply or answer is not None or not row['paired']
        if ok_input and ok_reply:
            successful['total']+=1
            successful[via]+=1
            successful['paired']+=int(row['paired'])
            successful['messages']+=row['replyCount']
            fallback.pop(key,None)
        else:
            fallback[key]=ok_input,ok_reply
    with closing(cs.ro(cfg['database'])) as db,sr.gateway(cfg['registry']) as g:
        db.execute('BEGIN')
        if g.pin!=pins['policy']:
            raise ValueError('reevaluate_reading_policy')
        for row in index['rows']:
            observe(row,'owner',*owner(db,g,row,True))
    pending=[r for r in index['rows'] if r['occurrence'] in fallback]
    for row,pair in selected_pairs(cfg,pending,pins):
        if row['occurrence'] in fallback:
            observe(row,'native',*restore(row,pair,None,None,True))
    inv.approved(cfg,pins)
    absent=Counter()
    for row in pending:
        info=fallback.get(row['occurrence'])
        if info:
            absent[row['harness']+'.'+row['origin']+'.'+('input' if not info[0] else 'reply')]+=1
    return {'edition':index['edition'],'verified':dict(successful),'missing':dict(absent),
            'total':len(index['rows']),'complete':not fallback and successful['total']==len(index['rows'])}


def selected_text(cfg,index,rows,*,replies=False):
    """Hydrate a sparse selection once, without fetching adjacent inputs.

    A pair of results or an agent handoff with several IDs shares one owner
    snapshot and at most one source traversal per required native prefix.
    Every input and each selected reply must independently match its key.
    """
    if not 1<=len(rows)<=24 or len({r['occurrence'] for r in rows})!=len(rows):
        raise ValueError('distinct_exact_inputs_required')
    pins=index['report']['sources']
    inv.approved(cfg,pins)
    material={}
    missing={}
    used=0
    def stage(row,text,answer,via):
        nonlocal used
        ref=row['occurrence']
        prior=material.get(ref,(None,None,None))
        for new,old in ((text,prior[0]),(answer,prior[1])):
            if new is not None and old is None:
                used+=len(new.encode('utf8'))
        if used>32*inv.MIB:
            raise ValueError('select_fewer_turns')
        material[ref]=(text,answer,via)
        if text is None or replies and row['paired'] and answer is None:
            missing[ref]=row
        else:
            missing.pop(ref,None)
    with closing(cs.ro(cfg['database'])) as db,sr.gateway(cfg['registry']) as g:
        db.execute('BEGIN')
        if g.pin!=pins['policy']:
            raise ValueError('reevaluate_reading_policy')
        for row in rows:
            stage(row,*owner(db,g,row,replies),'owner')
    if missing:
        for row,pair in selected_pairs(cfg,list(missing.values()),pins):
            ref=row['occurrence']
            if ref not in missing:
                continue
            text,answer,_=material[ref]
            stage(row,*restore(row,pair,text,answer,replies),'native')
            if not missing:
                break
    if missing:
        raise ValueError('original_revision_unavailable')
    inv.approved(cfg,pins)
    return material


def selected_notes(cfg,index,rows):
    pins=index['report']['sources']
    inv.approved(cfg,pins)
    if 'readingHolds' not in index:
        ed=sc.load(cfg,aligned=True)
        if ed.pins!=pins:
            raise ValueError('interpretation_source_changed')
        library=ed.reading
    else:
        with sr.gateway(cfg['registry']) as g:
            library=sr.reopen(g,rows,pins,index['readingHolds'])
    selected={}
    for row in rows:
        ref=row['occurrence']
        material=library.notes.get(ref,())
        if inv.lineage(material)!=row['reading']:
            raise ValueError('interpretation_source_changed')
        selected[ref]=material
    inv.approved(cfg,pins)
    return selected


def resolve(cfg,index,row,*,replies=False,notes=False,source=None):
    selected=selected_text(cfg,index,[row],replies=replies)
    return packet(cfg,index,row,selected[row['occurrence']],replies=replies,notes=notes,source=source)


def packet(cfg,index,row,materials,*,replies=False,notes=False,source=None):
    pins=index['report']['sources']
    text,answer,via=materials
    need=replies and row['paired']
    if text is None or cs.digest(text)!=row['bodyKey'] or need and (
            answer is None or cs.digest(answer)!=row['responseHash']):
        raise ValueError('unbound_text_or_reply')
    evidence=dict(schema='hapa.owner-turn/2',edition=index['edition'],id=row['id'],via=via,
                  actorBasis=row['agentBasis'],at=row['at'],timeBasis=row['timeBasis'],
                  agentCode=row['agentCode'],modelCode=row['modelCode'],harness=row['harness'],
                  harnessCode=row['harnessCode'],interval=row['interval'],parent=row['parent'],
                  conversation=row['conversation'],position=row['position'],inputKind=row['inputKind'],
                  occurrence=row['occurrence'],revision=row['revision'],nativeThread=row['nativeThread'],
                  nativeTurn=(row.get('runWindow') or {}).get('turn'),
                  runWindow=row.get('runWindow'),inputProfile=row.get('inputProfile'),
                  nativeMessage=row['nativeInput'],ownerMessage=row['inputMessage'],ownerTurn=row['ownerTurn'],
                  originalKey=row['rawKey'],tags=row['tags'],source=row['alignment'],
                  user=dict(role='user',text=text),replyStatus=row['ownerReplyState'],
                  replyCount=row['replyCount'],replyDigest=row['replyDigest'],labelBasis=row['attribution'],
                  replies=response(row,answer) if need else [] if replies else None,
                  relatedArtifacts=row['matches'])
    if notes:
        # Always re-evaluate source and derivative holds before returning
        # interpretations. A stored ID is never authority to release a note.
        library=source if source is not None else selected_notes(cfg,index,[row])
        material=library[row['occurrence']]
        if inv.lineage(material)!=row['reading']:
            raise ValueError('interpretation_source_changed')
        evidence['interpretations']=inv.note_packet(material)
    inv.approved(cfg,pins)
    return evidence
