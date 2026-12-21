"""Local owner CLI. A read needs an exact handle, never an inferred neighbor."""

import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import sys
import time

import skill_inventory as inv
import skill_find as find
import skill_recall as recall
import skill_scaffold as sc
import skill_rubric as rules
from skill_judge import compact


def emit(packet):
    print(compact(packet),flush=True)


def limit(name):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_-]{0,80}\.private\.json',name):
        raise ValueError('expected_private_filename')
    if name.startswith(('skills-','current-skills','judgments-','context-','refresh-')):
        raise ValueError('reserved_name')
    return name


def choose(cfg, name):
    path=cfg['target']/limit(name)
    if path in cfg.values():
        raise ValueError('reserved_file')
    return path


@contextmanager
def publishing(cfg):
    # A single writer prepares an immutable local generation before a tiny atomic swap.
    lock=cfg['target']/'skill-writer.lock'
    inv.owner_file(lock)
    with lock.open('a') as f:
        fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield


def ready(cfg):
    if (cfg['target']/'STOP').exists():
        raise ValueError('owner_hold')


def coverage(cfg):
    """Reconcile receipts by current occurrence and body. No model or service launch."""
    from collections import Counter,defaultdict
    import skill_ids as ids
    import skill_study as study
    import skill_purpose as purpose
    ready(cfg)
    if inv.pointer(cfg).exists():
        installed,prior_head=inv.current(cfg)
        if installed['report']['sources'].get('archive'):
            from skill_archive_build import installed_coverage
            return installed_coverage(cfg,installed,prior_head)
    ed=sc.load(cfg,aligned=True)
    cohort=study.human_sources(ed)
    primary,pending=study.first_plan(ed,cfg['target'])
    contextual,rest=study.second_plan(ed,cfg['target'])
    actor,remaining=purpose.plan(ed,cfg['target'])
    statements,extra=purpose.plan(ed,cfg['target'],spans=True)
    unfinished={task[0].ref for task in extra}
    ready(cfg)
    first=set(primary)-{task[1].ref for task in pending}
    second=set(contextual)
    third=set(actor)-{task[0].ref for task in remaining}
    common=(first&second&third)-unfinished
    if (first|second|third|unfinished|set(statements))-cohort.keys():
        raise ValueError('coverage_unknown_input')
    channels=defaultdict(Counter)
    clocks=Counter()
    labels=Counter()
    for ref,v in ed.items.items():
        channel=channels[v.platform]
        channel['positions']+=1
        if v.input_kind!='text':
            channel['referenceOnly']+=1
            continue
        if ref not in cohort:
            raise ValueError('text_input_missing')
        channel['text']+=1
        channel['paired']+=int(v.paired)
        channel['withPriorReading']+=int(bool(ed.reading.notes.get(ref)))
        channel['readByAll']+=int(ref in common)
        clocks[(v.clock_basis or v.time_basis) if ids.instant(v) else 'undated']+=1
        labels[ids.parts(v)[2]]+=1
    for c in channels.values():
        for k in ('positions','referenceOnly','text','paired','withPriorReading','readByAll'):
            c.setdefault(k,0)
    denom=len(cohort)
    need=bool(pending or rest)
    compile_ok=common==set(cohort) and not need and not remaining and not extra and denom>0
    latest=head=None
    if inv.pointer(cfg).exists():
        latest,head=inv.current(cfg,check=False)
    current=bool(latest and latest['report']['sources']==ed.pins and
                 latest['report']['methods']==inv.methods())
    if current:
        import skill_decisions as dec
        accepted=dec.corrections(cfg.get('corrections'),ed.items)
        current=all(r['ownerReview']==(accepted.get(r['occurrence']) or {}).get('id')
                    for r in latest['rows'])
    return dict(reconciliation=getattr(ed,'reconciliation',None),scopeAt=ed.scope['at'],positions=len(ed.items),text=denom,referenceOnly=len(ed.items)-denom,
                paired=sum(c['paired'] for c in channels.values()),
                textThreads=len({v.conversation for v in cohort.values()}),
                textWithReadings=sum(c['withPriorReading'] for c in channels.values()),
                actors=dict(labels),clocks=dict(clocks),channels={k:dict(v) for k,v in sorted(channels.items())},
                humanComplete=len(first),humanPendingParts=len(pending),
                contextComplete=len(second),contextPending=len(rest),
                roleComplete=len(third),rolePendingParts=len(remaining),
                statementInputs=len(set(statements)|unfinished),statementComplete=len(set(statements)-unfinished),
                statementsRead=sum(len(v) for v in statements.values()),statementPending=len(extra),
                allReadings=len(common),readingsComplete=compile_ok,
                installed=head['edition'] if head else None,installedMatches=current,
                next=('skill_study.py' if need else 'skill_purpose.py' if remaining else
                      'skill_purpose.py --spans' if extra else 'no_text_inputs' if not denom else 'verify-links' if current else 'build'))


def build(cfg, progress=emit):
    ready(cfg)
    with publishing(cfg):
        previous,latest=(inv.current(cfg,check=False) if inv.pointer(cfg).exists() else (None,None))
        # A generic legacy refresh cannot downgrade an installed native graph
        # to a partial connector snapshot or mix unrelated source cutoffs.
        if previous and previous['report']['sources'].get('archive'):
            from skill_archive_build import installed_coverage
            inv.approved(cfg,previous['report']['sources'])
            status=installed_coverage(cfg,previous,latest)
            if not status['installedMatches'] or not status['readingsComplete']:
                raise ValueError('refresh_the_installed_archive_first')
            return dict(edition=latest['edition'],changed=False,measured=previous['report']['measured'],
                        terms=latest['terms'],scope='existing-verified-archive',next='verify-links')
        start=time.monotonic()
        ed=sc.load(cfg,aligned=True)
        ready(cfg)
        progress({'sourceInputs':len(ed.items)})
        doc=inv.compile_index(cfg,ed,previous=previous,progress=progress)
        generation=doc['edition']
        packed=inv.pack(doc)
        post=find.build(ed,doc)
        # Exercise the reader and its whole-header check before changing editions.
        search=find.Terms(post,doc)
        head=dict(schema='hapa.owner-skills/2',edition=generation,sha256=inv.content_hash(packed),
                  postings=inv.content_hash(post),terms=search.n)
        if latest and latest!=head:
            head['prior']=latest['edition'] if latest['edition']!=generation else latest.get('prior')
            if head['prior'] is None:
                head.pop('prior')
        if latest and latest['edition']==generation and head!=latest:
            raise ValueError('rebuild_changed_for_same_input')
        ready(cfg)
        inv.approved(cfg,ed.pins)
        inv.store(inv.versioned(cfg,generation),packed)
        inv.store(inv.versioned(cfg,generation,'postings'),post)
        ready(cfg)
        inv.approved(cfg,ed.pins)
        if head!=latest:
            inv.store(inv.pointer(cfg),compact(head).encode(),replace=True)
        check,ref=inv.current(cfg)
        if ref!=head or find.term_file(cfg,check,ref).n!=search.n:
            raise ValueError('post_commit_readback')
        return dict(edition=generation,changed=latest!=head,measured=check['report']['measured'],
                    elapsedSeconds=round(time.monotonic()-start,2),terms=search.n,
                    storedBytes=len(packed)+len(post))


def resolve_many(cfg,index,labels,*,replies=False,notes=False):
    if not 1<=len(labels)<=24:
        raise ValueError('select_1_to_24_exact_ids')
    rows=[find.get(index,k) for k in labels]
    if len({r['occurrence'] for r in rows})!=len(rows):
        raise ValueError('duplicate_handle_or_alias')
    # One snapshot for any number of interpretations. Never expand a topic to its neighbors.
    bodies=recall.selected_text(cfg,index,rows,replies=replies)
    source=recall.selected_notes(cfg,index,rows) if notes else None
    packets=[]
    total=0
    for r in rows:
        ready(cfg)
        packet=recall.packet(cfg,index,r,bodies.pop(r['occurrence']),replies=replies,notes=notes,source=source)
        total+=len(compact(packet).encode())
        if total>32*inv.MIB:
            raise ValueError('select_fewer_turns')
        packets.append(packet)
    if len(packets)==1:
        return packets[0]
    return dict(schema='hapa.owner-turns/2',edition=index['edition'],turns=packets)


def info(index,head):
    return dict(edition=index['edition'],through=index['through'],scopeAt=index['scopeAt'],
                names=head['terms'],counts=index['report']['measured'],
                reconciliation=index['report'].get('reconciliation'),
                rejectedVersions={key:n for key,n in index['report'].get('labels',{}).items()
                                  if key.startswith(('ledgerVersion.','observedVersion.'))},
                linkage=index['report']['stages'],readings=index['report']['lanes'],
                support=index['report']['support'],clocks=index['report']['clocks'],
                harnessRoles=index['report']['agency'])


def review(cfg,index,label,*,revision,tags,reason,reviewer,head=None,append=False):
    """A selection previews a new interpretation. Only --append writes it."""
    from types import SimpleNamespace
    import skill_decisions as dec
    row=find.get(index,label)
    if (row['revision']!=revision or row['inputKind']!='text' or
        not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9:_.-]{0,63}',reviewer)):
        raise ValueError('verify_revision_reviewer_and_input')
    path=cfg.get('corrections')
    if (not path or path.parent!=cfg['target'] or not path.name.endswith('.private.jsonl')
            or any(p==path for k,p in cfg.items() if k!='corrections')):
        raise ValueError('configure_private_correction_log')
    inv.owner_file(path)
    heads={}
    items={r['occurrence']:SimpleNamespace(revision=r['revision'],input_kind=r['inputKind'])
           for r in index['rows']}
    if path.exists():
        dec.corrections(path,items,heads=heads)
    prev=heads.get(row['occurrence'])
    if reason not in ('actor','subject','intent','quotation','scope','withdraw'):
        raise ValueError('unknown_reason')
    if reason=='withdraw':
        if not prev or tags:
            raise ValueError('expected_prior_and_empty_tags')
    else:
        dec.mine.verify_row(dict(tags=tags))
    update=dict(occurrence=row['occurrence'],revision=revision,tags=tags,reason=reason,
                reviewer=reviewer,supersedes=prev)
    update['id']=dec.sha(compact(update))
    if append:
        if head!=prev:
            raise ValueError('review_head_changed_preview_again')
        raw=(compact(update)+'\n').encode()
        if path.exists() and path.stat().st_size+len(raw)>4*inv.MIB:
            raise ValueError('review_log_limit')
        if path.exists() and path.stat().st_size:
            with path.open('rb') as f:
                f.seek(-1,2)
                if f.read(1)!=b'\n':
                    raise ValueError('incomplete_review_line')
        ready(cfg)
        inv.approved(cfg,index['report']['sources'])
        with path.open('ab') as f:
            os.fchmod(f.fileno(),0o600)
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        after={}
        dec.corrections(path,items,heads=after)
        if after[row['occurrence']]!=update['id']:
            raise ValueError('review_readback')
    return dict(edition=index['edition'],previous=row['tags'],review=update,recorded=append,
                nextStep='build' if append else 'check_before_append')


def dispatch(args):
    config=args.config.resolve(strict=True)
    cfg=sc.configuration(config)
    if args.operation=='archive':
        import chatgpt_inputs
        ready(cfg)
        return chatgpt_inputs.search(cfg,ref=args.ref,query=args.query,field=args.field,cohort=args.cohort,
                                     conversation=args.conversation,offset=args.offset,limit=args.limit)
    if args.operation=='coverage':
        return coverage(cfg)
    if args.operation=='build':
        return build(cfg)
    index,head=inv.current(cfg)
    if args.operation=='verify-links':
        ready(cfg)
        result=recall.verify(cfg,index)
        if not result['complete']:
            emit(result)
            raise SystemExit(2)
        return result
    if args.operation=='info':
        return info(index,head)
    if args.operation=='legend':
        return dict(edition=index['edition'],**index['legend'],roles=rules.ROLES,
                    actions=rules.CODES,topics=rules.SUBJECTS,projects=index['catalog'])
    if args.operation=='find':
        filters=vars(args).copy()
        for key in ('config','cmd','operation'):
            filters.pop(key,None)
        selection=filters.pop('selection',None)
        if selection is not None:
            return find.from_selection(index,selection,**filters)
        terms=find.term_file(cfg,index,head) if args.query else None
        return find.lookup(index,terms=terms,**filters)
    if args.operation=='show':
        import skill_ids as ids
        row=find.get(index,args.id)
        keys=('revision','occurrence','timeBasis','agentBasis','harnessCode','modelCode','agentCode',
              'aliases','reading','matches','primary','contextual','attribution','inputKind',
              'alignment','complete','sourceLabels','ownerReview','reportedByAssistant','replyProjects')
        parent=row.get('previous')
        earlier=next((r['id'] for r in index['rows'] if parent and r['occurrence']==parent[0]),None)
        following=[r['id'] for r in index['rows'] if r.get('previous') and r['previous'][0]==row['occurrence']]
        return dict(find.summary(row),**{k:row[k] for k in keys},edition=index['edition'],
                    previous=earlier,previousBasis=parent[1] if earlier else None,nextInputs=following,
                    roleCheck=row.get('actorChecks'),roleWindows=row.get('actorWindows'),
                    statements=row.get('statements'),
                    inputProfiles=ids.input_profiles(row),inputProfile=row.get('inputProfile'),
                    nativeTurn=(row.get('runWindow') or {}).get('turn'))
    if args.operation=='review':
        with publishing(cfg):
            return review(cfg,index,args.id,revision=args.revision,tags=args.tag,reason=args.reason,
                          reviewer=args.reviewer,head=args.head,append=args.append)
    if args.operation=='read':
        target=choose(cfg,args.out)
        with publishing(cfg):
            ready(cfg)
            resolved=resolve_many(cfg,index,args.ids,replies=args.replies,notes=args.notes)
            inv.approved(cfg,index['report']['sources'])
            inv.store(target,compact(resolved).encode())
        return dict(edition=index['edition'],count=len(args.ids),includeReplies=args.replies,
                    includeNotes=args.notes,privateFile=target.name)
    if args.operation=='export':
        import skill_projection as aggregate
        target=inv.versioned(cfg,index['edition'],'aggregate.json')
        data=compact(aggregate.export(index)).encode()
    elif args.operation=='explore':
        import skill_explorer as explorer
        target=inv.versioned(cfg,index['edition'],'html')
        data=explorer.render(index,config).encode()
    else:
        raise ValueError('unrecognized_operation')
    with publishing(cfg):
        ready(cfg)
        inv.store(target,data)
    return dict(edition=index['edition'],privateFile=target.name,bytes=len(data),
                sha256=inv.content_hash(data))


def register(parent):
    p=parent.add_parser('skill-turns',help='Find personal activity and open its exact original context locally.')
    p.add_argument('--config',required=True,type=Path,help='Owner-only edition manifest outside Git')
    sub=p.add_subparsers(dest='operation',required=True)
    import chatgpt_inputs
    chatgpt_inputs.register(sub)
    sub.add_parser('coverage',help='Reconcile source, reading and role coverage before build. No model runs.')
    sub.add_parser('build',help='Compile after the human, contextual and role reads are complete')
    sub.add_parser('info',help='Summarize dates, sources and denominators')
    sub.add_parser('verify-links',help='Read back all original inputs and visible reply boundaries')
    sub.add_parser('legend',help='List the recorded codebook and approved projects')
    sub.add_parser('export',help='Create private, text-free app aggregate for review')
    sub.add_parser('explore',help='Write the offline, metadata-only turn explorer')
    inspect=sub.add_parser('show',help='Inspect one classification and its provenance without source text')
    inspect.add_argument('id')
    get=sub.add_parser('read',help='Resolve exact IDs into a private JSON file in the edition folder')
    get.add_argument('ids',nargs='+')
    get.add_argument('--out',required=True,help='New file name ending in .private.json')
    get.add_argument('--replies',action='store_true',help='Include linked visible replies, in order')
    get.add_argument('--notes',action='store_true',help='Revalidate and include linked interpretations')
    correction=sub.add_parser('review',help='Preview a revision-bound correction. Only --append records it')
    correction.add_argument('id')
    correction.add_argument('--reviewer',required=True)
    correction.add_argument('--revision',required=True)
    correction.add_argument('--reason',required=True,choices=['actor','subject','intent','quotation','scope','withdraw'])
    correction.add_argument('--tag',action='append',default=[])
    correction.add_argument('--head',help='Previous review digest shown in the preview, if any')
    correction.add_argument('--append',action='store_true')
    search=sub.add_parser('find',help='Filter one tag at a time, search words or retrieve related IDs')
    for name in ('query','project','harness','agent','model','source','status','thread','near','since','until'):
        search.add_argument('--'+name)
    search.add_argument('--run',help='Exact native Codex run ID. One run can have multiple human inputs.')
    search.add_argument('--selection',help='Exact filter copied from the Hapa skill tree. Accepts pagination and sort options only.')
    search.add_argument('--family',choices=rules.TRACK)
    search.add_argument('--mention',choices=('inputs','responses','other'),
                        help='Project named in the input, only in a linked reply, or no project matched. Text inputs only.')
    search.add_argument('--also',choices=[f for f in rules.TRACK if f not in ('coordinate','unresolved')],
                        help='Require another activity on the same input as --family. Other tag filters apply to --family.')
    search.add_argument('--then',choices=[f for f in rules.TRACK if f not in ('coordinate','unresolved')],
                        help='Find a follow-up within the next five inputs on this recorded path.')
    search.add_argument('--same-subject',action='store_true',
                        help='Require that the follow-up matches a selected, identified subject.')
    search.add_argument('--code',choices=rules.CODES)
    search.add_argument('--role',choices=rules.ROLES.values())
    search.add_argument('--topic',choices=sorted({'none',*rules.SUBJECTS}))
    search.add_argument('--area',choices=sorted({'general'}|{v['area'] for v in rules.SUBJECTS.values()}))
    search.add_argument('--side',choices=['any',*find.TIER],default='any')
    search.add_argument('--match',choices=['all','any'],default='all')
    search.add_argument('--order',choices=['earliest','recent'],default='recent')
    search.add_argument('--offset',type=int,default=0)
    search.add_argument('--limit',type=int,default=25)


def run(args):
    os.umask(0o077)
    try:
        emit(dispatch(args))
    except (ValueError,KeyError,IndexError,AssertionError,RuntimeError,OSError) as exc:
        # Never put source strings in terminal error logs.
        reason=str(exc)
        if not re.fullmatch(r'[a-zA-Z0-9_]{2,80}',reason):
            reason=type(exc).__name__
        emit(dict(error=reason))
        raise SystemExit(2)
