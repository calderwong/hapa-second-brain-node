"""One finite human-only reading of who did, requested or reported each action."""
import argparse
from collections import Counter,defaultdict
import fcntl
import json
import os
from pathlib import Path
import sys
import time

if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))

import skill_intent as intent
import skill_focus as focus
import skill_mine as first
import skill_study as study
import skill_scaffold as sc
from skill_judge import prepare_model,sha,compact,inert

LIMIT=14400
WIDTH=9


def folder(target):
    return target/('verbs-'+intent.version()[:14])


def load(folder,reader=intent):
    found={}
    if folder.is_symlink():
        raise ValueError('intent_root')
    version=reader.version()
    for p in sorted(folder.glob('*.json')):
        if p.is_symlink() or p.stat().st_size>128*1024:
            raise ValueError('intent_file')
        doc=json.loads(p.read_bytes())
        if (doc['schema']!=reader.SCHEMA or doc['run']!=version or p.stem!=doc['window'] or
                doc['seal']!=sha(compact({k:v for k,v in doc.items() if k!='seal'}))):
            raise ValueError('intent_receipt')
        for r in doc['rows']:
            intent.validate(r['labels'])
            key=(r['ref'],r['context'])
            if key in found and found[key]['labels']!=r['labels']:
                raise ValueError('conflicting_actor_readings')
            found[key]=dict(r,window=doc['window'])
    return found


def cases(ed):
    """Every character of the human side once, in pinned parts. No model answer."""
    prior=study.source_order(ed)
    for ref,v in sorted(study.human_sources(ed).items()):
        for a,b in first.segments(v):
            row={'current':v.request[a:b]}
            if a:
                row.update(opening=v.request[:360],continuation=True)
            elif v.structured:
                row.update(choice=True)
            elif ref in prior and len(v.request)<100:
                before=prior[ref][0]
                if before.request:
                    row['earlier']=study.before(before.request,360)
            bound=sha(compact([ref,v.digest,a,b,row]))
            yield v,row,bound,a,b


def fit(task):
    """Partition dense text by its encoded size before model tokenization.

    The model has a fixed context, including instructions, output and template.
    A character bound alone cannot contain non-Latin text or escaped payloads.
    Each continuation keeps the full source digest and its exact [a,b) slice.
    """
    v,row,bound,a,b=task
    if len(inert(compact(row)).encode())<=7200:
        yield task
        return
    if b-a<2:
        raise ValueError('oversize_intent_header')
    s=v.request
    mid=(a+b)//2
    cut=max(s.rfind(sep,a+(mid-a)//2,mid) for sep in ('\n','. ',' '))+1
    cut=cut if a<cut<b else mid
    for start,end in ((a,cut),(cut,b)):
        cell={**row,'current':s[start:end]}
        if start:
            cell.update(opening=s[:min(start,360)],continuation=True)
        context=sha(compact([v.ref,v.digest,start,end,cell]))
        yield from fit((v,cell,context,start,end))


def resume(tasks,journal):
    for task in tasks:
        v,_,bound,_,_=task
        if (v.ref,bound) in journal:
            # A whole part previously fit the exact model and was sealed.
            # Re-use it instead of reading both the whole part and its slices.
            yield task
        else:
            yield from fit(task)


def plan(ed,target,*,spans=False):
    journal=load(focus.folder(target),focus) if spans else load(folder(target))
    done=defaultdict(list)
    gaps=[]
    for task in (focus.cases(ed) if spans else resume(cases(ed),journal)):
        v,row,bound,a,b=task
        prior=journal.get((v.ref,bound))
        if prior is None:
            gaps.append(task)
        else:
            if (prior['digest']!=v.digest or [prior['a'],prior['b']]!=[a,b] or
                    prior['body']!=sha(v.request[a:b])):
                raise ValueError('intent_source_mismatch')
            done[v.ref].append(prior)
    for rows in done.values():
        rows.sort(key=lambda r:(r['a'],r['b']))
    return done,gaps


def aligned(ed,target,*,spans=False):
    done,gaps=plan(ed,target,spans=spans)
    if spans and gaps:
        raise ValueError('finish_sentence_reading')
    if not spans and (gaps or set(done)!=set(study.human_sources(ed))):
        raise ValueError('finish_human_role_reading')
    return done


def batches(tasks):
    buf=[]
    size=0
    for case in tasks:
        n=len(compact(case[1]))+24
        if buf and (size+n>LIMIT or len(buf)>=WIDTH):
            yield buf
            buf=[]
            size=0
        buf.append(case)
        size+=n
    if buf:
        yield buf


def prepare(engine,batch,reader=intent):
    try:
        t=engine.prepare(dict(rows=[[n,p[1]] for n,p in enumerate(batch,1)]),reader.PROMPT)
    except ValueError:
        if len(batch)==1:
            raise ValueError('oversize_human_intent_segment')
        mid=len(batch)//2
        yield from prepare(engine,batch[:mid],reader)
        yield from prepare(engine,batch[mid:],reader)
    else:
        yield batch,t


def run(cfg,seconds,*,limit=None,selection=None,spans=False,edition=None,extra_stop=None):
    import skill_inventory as inv
    target=cfg['target']
    stop=target/'STOP'
    if stop.exists():
        raise ValueError('owner_hold')
    if limit is not None and limit<1:
        raise ValueError('intent_limit')
    reader=focus if spans else intent
    version=reader.version()
    path=focus.folder(target) if spans else folder(target)
    lock=study.datasets(target)['human']/'lock'
    if path.is_symlink() or lock.parent.is_symlink() or not lock.exists():
        raise ValueError('expected_owner_journal')
    inv.owner_file(lock)
    path.mkdir(mode=0o700,exist_ok=True)
    first.cm.require_home(path/'lock')
    start=time.monotonic()
    end=start+seconds
    state=Counter()
    with lock.open('a') as owner:
        fcntl.flock(owner.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        ed=edition if edition is not None else sc.load(cfg,aligned=True,summaries=False)
        completed,gaps=plan(ed,target,spans=spans)
        if selection:
            chosen_file=target/'scope-verbs.private.json'
            inv.owner_file(chosen_file)
            if chosen_file.stat().st_size>64*1024:
                raise ValueError('oversize_intent_sample')
            selected=json.loads(chosen_file.read_bytes())
            if not 1<=len(selected)<=256 or set(selected)-study.human_sources(ed).keys():
                raise ValueError('unknown_control_id')
            gaps=[q for q in gaps if q[0].ref in selected]
        state.update(existing=sum(len(v) for v in completed.values()),needed=len(gaps))
        study.metadata(dict(state,selection=selection))
        if not gaps or stop.exists():
            return
        if inv.size(target)+first.BUDGET>inv.MAX:
            raise ValueError('private_workspace_limit')
        engine=prepare_model(cfg['harness'])
        lex=intent.Lexicon(engine.tok,engine.mx,cues=True)
        for batch in (focus.batches(gaps) if spans else batches(gaps)):
            for rows,tokens in prepare(engine,batch,reader):
                if (stop.exists() or (extra_stop and extra_stop.exists()) or time.monotonic()+98>=end or
                        (limit is not None and state['windows']>=limit)):
                    study.metadata(dict(state,complete=False))
                    return
                digest=sha(compact(tokens))
                win=sha(compact([version,digest,[r[2] for r in rows]]))
                output,stats=intent.classify(engine,lex,tokens,len(rows),end)
                entries=[dict(ref=v.ref,digest=v.digest,context=bound,
                         a=a,b=b,body=sha(v.request[a:b]),labels=labels)
                         for (v,_,bound,a,b),labels in zip(rows,output,strict=True)]
                doc=dict(schema=reader.SCHEMA,run=version,window=win,rows=entries,
                         measurements=stats,at=first.now(),prompt=digest)
                first.sealed(path,doc)
                state.update(windows=1,parts=len(rows),tokens=stats['generated'],prompt=stats['prompt'])
                if state['windows']==1 or state['windows']%25==0:
                    study.metadata(state)
        if not selection:
            aligned(ed,target,spans=spans)
        study.metadata(dict(state,complete=not selection,selection=selection))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True,type=Path)
    p.add_argument('--seconds',type=int,choices=range(300,21601),metavar='300..21600',default=21600)
    p.add_argument('--max-windows',type=int)
    p.add_argument('--controls',action='store_true',help='Limit to a bounded owner list of exact input IDs')
    p.add_argument('--spans',action='store_true',help='Independently read short statements in multi-part inputs')
    args=p.parse_args()
    os.umask(0o077)
    run(sc.configuration(args.config),args.seconds,limit=args.max_windows,selection=args.controls,spans=args.spans)
