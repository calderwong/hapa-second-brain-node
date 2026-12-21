"""Reconcile raw historical captures with the account archive before any owner write."""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import datetime
from pathlib import Path
from time import monotonic
import argparse

import contribution_report as report
import contribution_sources as sources
import skill_alignment as align
import skill_inventory as inv
import skill_scaffold as sc
import skill_sources as skills
from chatgpt_archive import (connection, digest, encode, file_sha, guard, lock,
                             measured, now, opaque, parse, require, utc, write)
from chatgpt_observations import records, native, footprint, scrub


def prior_config(config):
    cfg=sc.configuration(config)
    idx,head=inv.current(cfg,check=False)
    require(idx['edition']==head['edition'], 'prior_edition_disagreement')
    old={(r['nativeThread'],r['nativeInput']):r for r in idx['rows'] if r['harness']=='chatgpt'}
    require(len(old)==sum(x['harness']=='chatgpt' for x in idx['rows']), 'duplicated_predecessor')
    return cfg,idx,old


def parent(raw,i):
    p=raw[i]['parent']
    seen={i}
    while p is not None:
        require(p not in seen and p in raw,'prior_parent_unresolved')
        seen.add(p)
        m=raw[p].get('message')
        if m and m['author']['role']=='user' and m['content']['content_type'] in ('text','multimodal_text'):
            return m['id']
        p=raw[p]['parent']
    return None


def earlier(roots, nodes, old, receipts, deadline, home):
    historical={}
    delta={}
    sets={}
    for origin,base in roots.items():
        roles=Counter()
        inventory=[]
        seen=set()
        files=sorted(base.glob('conversations-*.json'))
        require(files and files[0].name=='conversations-000.json','prior_missing_shard')
        for f in files:
            guard(home,deadline)
            require(f.resolve()==f and f.stat().st_size<256*1024**2,'unsafe_prior')
            raw=f.read_bytes()
            revision=digest(raw)
            receipts[revision]=dict(path=str(f),kind=origin,receipt=opaque('receipt'),sha=revision)
            for at,thread in enumerate(parse(raw)):
                tid=native(thread['id'])
                require(tid not in seen and tid==thread['conversation_id'],'historical_thread_conflict')
                seen.add(tid)
                grid=thread['mapping']
                for nid,n in grid.items():
                    m=n.get('message')
                    if not m:
                        continue
                    key=(tid,native(m['id']))
                    role=m['author']['role']
                    require(key not in nodes or nodes[key]['role']==role,'role_conflict')
                    roles[role+('_present' if key in nodes else '_not_repeated')]+=1
                    inventory.append((tid,key[1],role))
                    if role not in ('user','assistant'):
                        continue
                    body=m['content']
                    if (body.get('content_type') not in ('text','multimodal_text')
                            or (m.get('metadata') or {}).get('is_visually_hidden_from_conversation')
                            or m.get('recipient') not in (None,'all') or m.get('channel') in ('analysis','tool')):
                        continue
                    parts=body.get('parts',[])
                    parts=[p if type(p) is str else p.get('text','') for p in parts if type(p) is str
                           or p.get('content_type') in ('audio_transcription','text')]
                    text,exact,masked=footprint(parts or None)
                    if key in nodes:
                        if skills.checksum(nodes[key]['body'])!=skills.checksum(text):
                            delta.setdefault(key,[]).append((revision,digest(text),len(text),len(nodes[key]['body'])))
                        continue
                    ancestor=parent(grid,nid)
                    ref=key if role=='user' else (tid,ancestor)
                    require(role=='assistant' or ref in old or not text.strip(), 'unplaced_prior_input')
                    primary=old.get(ref)
                    was_selected=primary and (role=='user' or any(x[0]==key[1] for x in primary['nativeReplies']))
                    if not was_selected:
                        # Unattached or nonselected material is still inventoried. A
                        # prior export is not a warrant to append it to a reply.
                        roles['outside_prior_projection']+=1
                        continue
                    require(primary['inputDigest']==skills.checksum(text) if role=='user' else
                            any(x[0]==key[1] and x[2]==skills.checksum(text) for x in primary['nativeReplies']),
                            'historical_revision_disagrees')
                    historical[key]=dict(role=role,id=key[1],owner=ancestor,clock=utc(m.get('create_time')),
                          model=(m.get('metadata') or {}).get('model_slug'),state='text',kind=body['content_type'],
                          body=text,exact=exact,scrubbed=masked,envelope=digest(encode(m)),origin=origin,
                          receipt=receipts[revision]['receipt'],sha=revision,locator=[at,nid],assets=[],
                          parent=n['parent'],active=None,automatic=False,asynchronous=None)
        require(len(inventory)==len(set(inventory)), 'historical_repeated_message')
        sets[origin]=dict(roles=roles,threads=sorted(seen),keys=inventory)
    return historical,delta,sets


def connector(cfg,library,nodes,old,receipts,history,home,deadline):
    folders=[Path(library['chatgpt_connector']),cfg['inbox'],*align.supplements(cfg)]
    heads=[]
    pages=[]
    user_keys=set()
    raw_keys=defaultdict(set)
    thread_facts=defaultdict(list)
    versions=Counter()
    for source,folder in enumerate(folders):
        guard(home,deadline)
        for tid,group in report.inbox_pages(folder).items():
            for path,sha,doc in group:
                if sha in receipts:
                    continue
                rec=opaque('receipt')
                receipts[sha]=dict(path=str(path),kind='page',receipt=rec,sha=sha)
                r=doc['response']
                initial=not doc['request'].get('cursor')
                pg=r['page']
                anchor=r['thread'].get('updatedAt')
                page=dict(receipt=rec,thread=tid,head=initial,source=source,update=anchor,limit=pg.get('limit'),
                          continuation=bool(pg.get('nextCursor')),more=pg.get('hasMore'),turns=[],users=[],clips=0)
                for j,t in enumerate(r['turns']):
                    page['turns'].append(native(t['id']))
                    owner=None
                    for index,item in enumerate(t['items']):
                        typ=item.get('type')
                        if typ not in ('userMessage','agentMessage'):
                            continue
                        key=(tid,native(item['id']))
                        role='user' if typ=='userMessage' else 'assistant'
                        require(key not in nodes or nodes[key]['role']==role,'connector_role_conflict')
                        clipped=bool(item.get('truncated') or any(isinstance(v,dict) and v.get('truncated')
                                     for v in (item.get('content') or [])))
                        page['clips']+=int(clipped)
                        raw=report.visible(item.get('content') if role=='user' else item.get('text'))
                        text=scrub(raw)
                        if role=='user':
                            owner=key
                            user_keys.add(key)
                            if not source:
                                raw_keys[tid].add(key[1])
                            page['users'].append(key[1])
                            text=skills.connector_text(text)
                        if key in nodes:
                            same=skills.checksum(text)==skills.checksum(nodes[key]['body'])
                            reason='agrees' if same else skills.version_difference(nodes[key]['body'],text)
                            versions[role+'_'+reason]+=1
                            if not same:
                                page.setdefault('differences',[]).append([key[1],reason,len(text),len(nodes[key]['body']),digest(text),clipped])
                            continue
                        if key in history:
                            require(skills.checksum(history[key]['body'])==skills.checksum(text),'earlier_message_conflict')
                            continue
                        require(role=='assistant' and owner in old and t['id']==owner[1]
                                and not t.get('nextItemCursor') and not clipped and text.strip()
                                and item.get('phase') in (None,'commentary','final_answer')
                                and any(x[0]==key[1] and x[2]==skills.checksum(text) for x in old[owner]['nativeReplies']),
                                'prior_page_without_safe_link')
                        history[key]=dict(id=key[1],role=role,owner=owner[1],clock=utc(item.get('createdAt')),model=None,
                               state='text',kind='text',body=text,exact=measured([raw]),scrubbed=raw!=text,
                               locator=[j,index],envelope=digest(encode(item)),origin='connector_interval',
                               receipt=rec,sha=sha,parent=None,active=None,automatic=False,asynchronous=None,
                               assets=[],interval=[utc(t.get('startedAt')),utc(t.get('completedAt'))])
                pages.append(page)
                if not source:
                    thread_facts[tid].append(page)
                    if initial and len(page['turns'])==5 and pg.get('hasMore') is False and not pg.get('nextCursor'):
                        heads.append(page)
    cuts=Counter()
    discrepancies=[]
    sent=defaultdict(dict)
    for (k,i),v in nodes.items():
        if v['role']=='user':
            sent[k][i]=datetime.fromisoformat(v['clock']).timestamp() if v['clock'] else None
    for h in heads:
        k=h['thread']
        keys=set(h['users'])
        require(keys<=set(sent[k]), 'prior_five_users_not_accounted')
        unknown=sorted(i for i,t in sent[k].items() if i not in keys and (t is None or not h['update']))
        then=sorted(i for i,t in sent[k].items() if i not in keys and t and h['update'] and t<=h['update'])
        later=sorted(i for i in sent[k] if i not in keys and i not in then and i not in unknown)
        five_only=len(set(t for page in thread_facts[k] for t in page['turns']))==5
        decision=('earlier_unreturned' if then else 'time_unresolved' if unknown else
                  'only_later_or_equal' if later else 'same_inputs')
        cuts[decision]+=1
        cuts['only_five_stored']+=int(five_only)
        cuts['only_five_stored_and_gap']+=int(five_only and bool(then))
        cuts['earlier_inputs_unreturned']+=len(then)
        discrepancies.append(dict(thread=k,receipt=h['receipt'],oldCount=len(keys),archiveCount=len(sent[k]),
                                  earlier=then,later=later,unknown=unknown,decision=decision,fiveOnly=five_only))
    cuts.update(terminal_five_heads=len(heads),original_threads=len(thread_facts),
                original_pages=sum(map(len,thread_facts.values())),distinct_inputs=len(user_keys),unique_pages=len(pages))
    return pages,discrepancies,cuts,versions,user_keys

def saved_probes(inv_file, scan_file, audit_file, nodes, graphs):
    roster=inv_file.read_text().splitlines()
    require(roster and len(roster)==len(set(roster)), 'roster_disagreement')
    live={}
    errors=[]
    for s in scan_file.read_text().splitlines():
        x=parse(s)
        k=x['conversation_id']
        if x['status']!='reader_terminal':
            errors.append((k,x['status']))
        for i,start,stop in x.get('turns') or []:
            require((k,i) in nodes and nodes[k,i]['role']=='user', 'missing_saved_live_id')
            live[k,i]=(utc(start),utc(stop))
    audit=parse(audit_file.read_bytes())
    actual=[]
    for g in audit['chatgpt_threads']:
        for r in g['anchors']:
            key=g['thread'],r['external']
            require(key in nodes and nodes[key]['state']=='text', 'missing_audit_anchor')
            actual.append(key)
    checks=[]
    for r in audit['additional_chatgpt_sources']:
        key=r['thread_id'],r['message_id']
        v=nodes[key]
        require(r['role']==v['role'] and v['state']=='text','unmatched_audit_role')
        text=v['body']
        previous=r['text']
        same=text==previous
        require(same or r['content_omitted'] and len(text)>len(previous),'unexplained_audit_text_delta')
        checks.append(dict(key=key,prior=len(previous),archive=len(text),same=same,
                           prefix=text.startswith(previous),markedOmission=r['content_omitted']))
    return dict(roster_only=sorted(set(roster)-graphs.keys()),archive_only=sorted(graphs.keys()-set(roster)),
                inventory=len(roster),live=[(k,i,*v) for (k,i),v in sorted(live.items())],failures=errors,
                live_time_exact=sum(nodes[key]['clock']==value[0] for key,value in live.items()),
                audit=actual,checks=checks,files=[(str(p),file_sha(p)) for p in [inv_file,scan_file,audit_file]])


def resolve(k, i, active, nodes, old, history):
    """Select once per input. No cross-branch concatenation or missing-body substitution."""
    prior=old.get((k,i))
    prev=[x[0] for x in prior['nativeReplies']] if prior else []
    previous=prior.get('paired') if prior else None
    if active:
        r=nodes[k,i]
        replies=[]
        if active['selection'] is not None:
            for mid in active['paths'][active['selection']]:
                m=nodes[k,mid]
                if m['state']=='text' and (not m['automatic'] or m['asynchronous']==i):
                    replies.append(mid)
        basis=active['basis']
        if any(nodes[k,j]['automatic'] for j in replies):
            basis+='_linked_async'
    else:
        r=history[k,i]
        replies=[]
        basis='prior_only'
    # A contemporaneous, untruncated answer with an explicit original parent
    # may fill a blank archive. Do not stitch excerpts across editions.
    missing=[j for j in prev if (k,j) not in nodes]
    if missing and not replies and len(missing)==len(prev) and (not active or len(active['paths'])==1):
        verified=[history[k,j] for j in prev]
        require(all(x['owner']==i and x['role']=='assistant' and x['state']=='text' for x in verified),
                'prior_reply_parent_mismatch')
        require(prior['replyDigest']==skills.checksum('\n'.join(x['body'] for x in verified)), 'prior_reply_digest')
        replies=prev
        basis='retained_'+verified[0]['origin']
    visible=[nodes.get((k,j)) or history[k,j] for j in replies]
    require(all(m['owner']==i and m['role']=='assistant' for m in visible),'wrong_user_path')
    text=sources.authored_text(r['body'])
    disposition=sources.prompt_class(r['body'])
    if disposition=='empty':
        disposition='mediaOnly' if r['state']=='media' else 'attachmentOrEmpty'
    elif disposition in ('input','answer') and not replies:
        disposition='unanswered'
    eligible=disposition in ('input','answer','unanswered','mediaOnly')
    different='new'
    if prior:
        if not previous:
            different='now_paired' if replies else 'still_no_reply'
        elif not replies:
            different='retained_off_projection'
        elif missing and replies==prev:
            different='historical_visible'
        elif prev==replies:
            different='same_members' if prior['replyDigest']==skills.checksum('\n'.join(x['body'] for x in visible)) else 'body_revision'
        else:
            different='membership_revision'
        require(eligible,'prior_eligibility_changed')
    return dict(input=i,parent=r['owner'],sent=r['clock'],completed=None,active=r['active'],origin='archive' if active else 'history',
                state=r['state'],basis=basis,replies=replies,earlier=prev,change=different,eligible=eligible,
                disposition=disposition,prior=prior['occurrence'] if prior else None,
                authored_hash=digest(text),output_hash=digest('\n'.join(x['body'] for x in visible)) if visible else None,
                carrier='source_role' if eligible else 'withheld',actually_read=None)


def reconcile(a):
    home=a.work
    with lock(home),closing(connection(home/'observations.sqlite',readonly=True)) as db:
        deadline=monotonic()+1800
        guard(home,deadline)
        cfg,idx,old=prior_config(a.config)
        lib=parse(cfg['library'].read_bytes())
        obs=parse((home/'observations.json').read_bytes())
        graphs={g['thread']:g for _,g in records(db)}
        nodes={(k,i):v for k,g in graphs.items() for i,v in g['nodes'].items() if v['role']!='root'}
        current={(k,t['input']):t for k,g in graphs.items() for t in g['turns']}
        require(len(current)==obs['observed']['user'],'observations_coverage')
        receipts={}
        hist,delta,sets=earlier({'may':a.earlier, 'recovered':Path(lib['openai_export'])},nodes,old,receipts,deadline,home)
        pages,diffs,cuts,versions,users=connector(cfg,lib,nodes,old,receipts,hist,home,deadline)
        probes=saved_probes(a.roster,a.scan,a.audit,nodes,graphs)
        require(users<=current.keys()|old.keys(),'unknown_connector_user')
        anchors=defaultdict(dict)
        summary=Counter()
        movement=Counter()
        bases=Counter()
        roles=Counter()
        for k,i in sorted(current.keys()|old.keys()):
            require(k in graphs,'missing_historical_conversation')
            t=resolve(k,i,current.get((k,i)),nodes,old,hist)
            anchors[k][i]=t
            roles[t['disposition']]+=1
            movement[t['change']]+=1
            bases[t['basis']]+=1
            if t['eligible']:
                summary['eligible']+=1
                summary['text']+=int(t['state']=='text')
                summary['paired_text']+=int(t['state']=='text' and bool(t['replies']))
                summary['paired_media']+=int(t['state']=='media' and bool(t['replies']))
            summary['paired_all_roles']+=int(bool(t['replies']))
        summary.update(inputs=len(current.keys()|old.keys()),prior_only=len(old.keys()-current.keys()),
             new_to_skills=len(current.keys()-old.keys()),prior_skills=len(old),
             historical_messages=len(hist),historical_version_differences=len(delta),pages=len(pages),
             list_only=len(probes['roster_only']),export_only=len(probes['archive_only']),audit_ids=len(probes['audit']),
             audit_supplement=len(probes['checks']),saved_live_ids=len(probes['live']),
             saved_live_time_exact=probes['live_time_exact'],saved_failure_or_unresolved=len(probes['failures']))
        packet=dict(edition=obs['edition'],predecessor=idx['edition'],summary=summary,changes=movement,
                    bases=bases,roles=roles,comparison=versions,connector=cuts,
                    historical={k:v['roles'] for k,v in sets.items()})
        data=dict(report=packet,receipts=receipts,sources=sets,probes=probes,pages=pages,findings=diffs,
                  history=[[k,i,r] for (k,i),r in sorted(hist.items())],
                  versions=[[k,i,r] for (k,i),r in sorted(delta.items())],selections=anchors)
        guard(home,deadline)
        require(not (home/'reconciliation.json').exists(),'sealed_reconciliation_exists')
        write(home/'reconciliation.json',data)
        write(home/'comparison.json',dict(packet,sha=file_sha(home/'reconciliation.json')))
        return packet


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('work','config','earlier','roster','scan','audit'):
        parser.add_argument('--'+name,type=Path,required=True)
    print(encode(reconcile(parser.parse_args())))
