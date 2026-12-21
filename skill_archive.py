"""Refresh one installed ChatGPT generation with the owner human-turn miners.

The old multi-provider catalog stays frozen. Reuse a sealed reading only when
the actual characters, ordered context and interpretation controls still match.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import argparse
import os
import sys
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

from chatgpt_archive import (connection, digest, encode, file_sha, guard, lock,
                             now, parse, require, write)
import contribution_metrics as metrics
import contribution_sources as cs
import skill_focus as focus
import skill_ids as ids
import skill_inventory as inv
import skill_purpose as purpose
import skill_readings as reading
import skill_scaffold as sc
import skill_sources as src
import skill_study as study


def generation(home,cfg):
    installed=parse((home/'installed-readback.json').read_bytes())
    summary=parse((home/'comparison.json').read_bytes())
    require(installed['edition']==summary['edition'] and installed['level']=='installed','install_before_reading')
    before,head=inv.current(cfg)
    require(head['edition']==summary['predecessor'],'unexpected_skill_generation')
    return installed,before,head


def items_for(c,expected,prior):
    head=c.execute('SELECT * FROM chatgpt_archive_heads WHERE edition=?',(expected['edition'],)).fetchone()
    require(head and head['verified']==expected['root'],'expected_verified_archive')
    data=c.execute("""SELECT i.*,m.content_text,m.model_slug,m.message_index,m.external_message_id,
           o.prompt_digest,o.response_digest,o.source_digest,t.turn_index
           FROM chatgpt_current_inputs i JOIN ai_chat_messages m ON i.message_id=m.message_id
           JOIN contribution_occurrences o ON i.occurrence=o.event_key
           LEFT JOIN ai_chat_turns t ON t.turn_id=i.turn_id
           WHERE i.edition=? AND m.platform='chatgpt' AND m.role='user' AND i.thread_id=m.thread_id
           ORDER BY i.native_thread,i.native_input""",(expected['edition'],)).fetchall()
    refs={(r['native_thread'],r['native_input']):r for r in data}
    require(len(refs)==len(data)==expected['checked']['distinct_inputs'],'owner_input_count_changed')
    items={}
    for (k,i),r in refs.items():
        if not r['eligible']:
            continue
        evidence=parse(r['evidence'])
        ref=r['occurrence']
        previous=prior.get(ref)
        if previous:
            require(previous['nativeThread']==k and previous['nativeInput']==i,'previous_occurrence_moved')
        require(i==r['external_message_id'] and r['prompt_digest']==src.checksum(r['content_text']) and
                evidence['selection']['authored_hash']==digest(cs.authored_text(r['content_text'])),
                'changed_original_input')
        parent=r['parent']
        seen={i}
        while (k,parent) in refs and not refs[k,parent]['eligible']:
            require(parent not in seen,'cyclic_nonpersonal_input')
            seen.add(parent)
            parent=refs[k,parent]['parent']
        ancestor=refs.get((k,parent))
        order=r['message_index']
        linked=r['turn_id']
        paired=bool(r['paired'])
        kind='media' if r['disposition']=='mediaOnly' else 'text'
        v=src.Item(ref,'chatgpt',k,r['sent'],'openai_export',linked if paired else None,r['message_id'],
                   paired,r['prompt_digest'],r['response_digest'] if paired else None,
                   request=cs.authored_text(r['content_text']),source='native',input_id=i,native_thread=k,
                   native_source=r['source_digest'],owner_turn=linked,order=r['turn_index'] or 0,
                   complete=False,prompt_order=order,input_stamp=r['sent'],clock=r['sent'],clock_basis='source',
                   input_kind=kind,actor_label='OpenAI ChatGPT' if paired else None,raw_key=i,
                   source_order=order,alignment='exact_native_parent',edition_source=r['source_digest'],
                   branch_parent=ancestor['occurrence'] if ancestor else None,
                   owner_reply_state='linked' if paired else 'no-visible-text',
                   agent_basis='recorded-product' if paired else 'no-linked-text')
        require(bool(v.request)==(kind=='text') and (kind=='media' or cs.prompt_class(v.request) in metrics.VISIBLE),
                'unqualified_authorship')
        v.body_hash=digest(v.request)
        if r['model_slug'] and not paired:
            v.input_profile=dict(model=r['model_slug'],basis='input-message')
        if paired:
            visible=[]
            raw_refs=[]
            for mid,provider in zip(evidence['reply_messages'],evidence['selection']['replies'],strict=True):
                answer=c.execute("""SELECT m.* FROM ai_chat_messages m JOIN chatgpt_archive_nodes n
                       ON n.message_id=m.message_id AND m.external_message_id=n.node
                       WHERE m.message_id=? AND m.platform='chatgpt' AND m.thread_id=? AND m.role='assistant'
                       AND n.state='text' AND n.native_thread=? AND n.edition=? AND n.node=?""",
                       (mid,r['thread_id'],k,r['edition'],provider)).fetchone()
                require(answer and answer['content_type'] in src.VISIBLE_REPLIES,'missing_verified_answer')
                visible.append(answer)
                raw_refs.append((provider,provider,src.checksum(answer['content_text'])))
            reply='\n'.join(a['content_text'] for a in visible)
            require(digest(reply)==evidence['selection']['output_hash'] and
                    v.answer(reply,[a['message_id'] for a in visible],[a['model_slug'] for a in visible],owner=True),
                    'answer_revision_changed')
            v.reply_refs=tuple(raw_refs)
            v.reply_parts=tuple((a['external_message_id'],src.checksum(a['content_text']),len(a['content_text'])) for a in visible)
            v.reply_phases='U'*len(visible)
        require(ref not in items and (not previous or v.conversation==previous['conversation']),
                'prior_conversation_changed')
        items[ref]=v
    ids.lookup(items)
    require(not prior.keys()-items.keys() and len(items)==expected['checked']['skill_inputs'],'previous_input_dropped')
    return items


def load_archive(home,cfg,expected,before,*,notes=True):
    prior={x['occurrence']:x for x in before['rows'] if x['harness']=='chatgpt'}
    projects=parse(cfg['projects'].read_bytes())
    metrics.Names(projects)
    require(src.key(projects)==before['report']['sources']['projects'],'project_dictionary_changed')
    with closing(connection(cfg['database'],readonly=True)) as c:
        c.execute('BEGIN')
        items=items_for(c,expected,prior)
        counts=Counter()
        if notes:
            with reading.gateway(cfg['registry']) as g:
                links,counts=reading.bind(g,c,items)
                library=reading.read(g,links,counts)
                require(g.pin==before['report']['sources']['policy'], 'different_interpretation_controls')
        else:
            library=reading.Reading()
    changes=Counter()
    for ref,v in items.items():
        p=prior.get(ref)
        if not p:
            changes['new_'+v.input_kind]+=1
            continue
        changes['body_changed']+=int(p['bodyKey']!=v.body_hash)
        changes['input_revision']+=int(p['inputDigest']!=v.digest)
        changes['gained_reply']+=int(v.paired and not p['paired'])
        changes['held_reply']+=int(not v.paired and p['paired'])
        changes['updated_parent']+=int(v.branch_parent!=p.get('parent'))
        changes['updated_readings']+=int(notes and p['reading']!=inv.lineage(library.notes.get(ref,())))
    pins=dict(before['report']['sources'])
    pins.update(library.pins)
    pins.update(archive=expected['edition'],projection=expected['root'],predecessor=before['edition'],
                chatgptInputs=src.key(sorted((k,v.presentation) for k,v in items.items())))
    audit=dict(previous=len(prior),current=len(items),changes=dict(changes),otherProviders='retained',
               personalText=len([v for v in items.values() if v.input_kind=='text']))
    return sc.Edition({},items,library,counts,dict(at=expected['verified']),pins,projects,audit)


def work_plan(ed,target):
    h,first=study.first_plan(ed,target)
    related,second=study.second_plan(ed,target)
    actions,third=purpose.plan(ed,target)
    spans,fourth=purpose.plan(ed,target,spans=True)
    return dict(reconciliation=ed.reconciliation,items=len(ed.items),text=len(study.human_sources(ed)),
                inputReuse=len(h),inputParts=len(first),contextReuse=len(related),contexts=len(second),
                actionReuse=len(actions),actionParts=len(third),spanReuse=len(spans),spanParts=len(fourth),
                approxBatches=[len(list(study.first_batches(first))),len(list(study.batches(second))),
                               len(list(purpose.batches(third))),len(list(focus.batches(fourth)))],
                notes=sum(map(len,ed.reading.notes.values())),linked=len(ed.reading.locators),size=inv.size(target))


def run(a):
    home=a.work
    cfg=sc.configuration(a.config)
    deadline=time.monotonic()+a.seconds
    with lock(home):
        guard(home,deadline)
        require(not (cfg['target']/'STOP').exists(),'owner_hold')
        expected,before,head=generation(home,cfg)
        ed=load_archive(home,cfg,expected,before,notes=a.action in ('plan','study','compile'))
        if a.action=='plan':
            packet=work_plan(ed,cfg['target'])
            write(home/'skill-demand.json',packet)
            print(encode(packet))
            return
        if a.action=='compile':
            from skill_archive_build import compile_update
            return compile_update(home,dict(cfg,_config_path=a.config.resolve(strict=True)),expected,before,head,ed)
        guard(home,deadline)
        seconds=int(deadline-time.monotonic())
        require(300<=seconds<=21600,'insufficient_classification_budget')
        if a.action=='study':
            study.run(cfg,seconds,a.windows,edition=ed,extra_stop=home/'STOP')
        else:
            purpose.run(cfg,seconds,limit=a.windows,spans=a.action=='spans',edition=ed,extra_stop=home/'STOP')
        inv.approved(cfg,ed.pins)
        require(parse(inv.pointer(cfg).read_bytes())==head,'another_skill_publisher')


if __name__=='__main__':
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--action',choices=['plan','study','actions','spans','compile'],required=True)
    ap.add_argument('--seconds',type=int,default=21600)
    ap.add_argument('--windows',type=int)
    args=ap.parse_args()
    os.umask(0o077)
    require(300<=args.seconds<=21600 and (args.windows is None or args.windows>=1),'invalid_lease')
    run(args)
