"""Render an owner-only, offline report on installed inputs and both skill views."""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import gzip
import json
import os

from chatgpt_archive import digest, encode, parse, require, write
from chatgpt_lineage import load, unique
import contribution_sources as cs
import second_brain as brain
import skill_decisions as dec
import skill_inventory as inv
import skill_projection as projection


def previous_index(cfg,edition):
    path=inv.versioned(cfg,edition)
    inv.owner_file(path)
    index=json.loads(gzip.decompress(path.read_bytes()))
    inv.validate(index)
    require(index['edition']==edition,'unexpected_baseline_index')
    return index


def role_summary(rows):
    total=Counter()
    by_pair=defaultdict(Counter)
    for r in rows:
        tags=dec.practice(r['tags'])
        total['measured']+=int(r['inputKind']=='text')
        total['practice']+=int(bool(tags))
        for role in {x[2] for x in tags}:
            total[role]+=1
        for t in tags:
            family,code,role,topic=dec.parsed(t)
            if topic not in ('none','other'):
                by_pair[topic+'.'+family][role]+=1
    return dict(total),by_pair


def skill_summary(idx,prior,activity,labels):
    earlier=projection.export(prior)
    old=earlier['skills']
    current=activity['skills']
    subset=lambda index:[r for r in index['rows'] if r['harness']=='chatgpt']
    before,was=role_summary(subset(prior))
    after,chat=role_summary(subset(idx))
    gallery=defaultdict(list)
    refs=[]
    for slot,row in enumerate(idx['rows']):
        refs.append([row['id'],(row['at'] or '')[:10],row['harness'],row['words'],row['replyWords']])
        for t in dec.practice(row['tags']):
            family,code,role,topic=dec.parsed(t)
            if topic in ('none','other'):
                continue
            pair=topic+'.'+family
            require(pair in current,'missing_skill_key')
            gallery[pair].append([slot,role])
    require(set(gallery)==set(current),'unlinked_skill')
    info=[]
    for key in sorted(set(old)|set(current)):
        topic,family=key.split('.')
        doc=activity if key in current else earlier
        title=doc['subjects'][topic]['topic']
        prior_count=old[key]['inputs'] if key in old else 0
        examples=gallery.get(key,[])
        if key in current:
            roles=current[key]['roles']
            require(len(examples)==current[key]['inputs'] and len({a[0] for a in examples})==len(examples) and
                    Counter(role for pos,role in examples)==Counter(roles),'activity_link_disagreement')
        info.append(dict(key=key,topic=title,action=doc['labels'][family],prior=prior_count,examples=examples,
                         beforeCG=sum(was[key].values()),afterCG=sum(chat[key].values()),
                         beforeD=was[key]['d'],afterD=chat[key]['d']))
    return dict(before=before,after=after,roles=labels,skills=info,refs=refs,
                allPrior=earlier['measurements'],allAfter=activity['measurements'],
                previous=len(old),known=len(current),new=len(current.keys()-old.keys()),
                inactive=len(old.keys()-current.keys()),priorActive=earlier['active']['inputs'],
                currentActive=activity['active']['inputs'],through=activity['through'],snapshot=activity['snapshot'])


def reading(home,cfg,folder,complete,comparison):
    previous=previous_index(cfg,comparison['predecessor'])
    if not complete:
        require(not (folder/'evidence.json').exists(),'cannot_replace_verified_review_with_draft')
        return None,{},None,{},previous
    idx,head=inv.current(cfg)
    evidence=parse((folder/'evidence.json').read_bytes())
    require(head['edition']==evidence['edition'] and head['prior']==previous['edition'],'unbound_reader')
    proof=load(folder,evidence['lineage'])
    links=unique(proof['records'],'occurrence')
    base=home/'constellations'/'edition'/'Hapa-Constellations'
    activity=json.loads((base/'Skill-Activity.json').read_bytes())
    require(activity==json.loads(json.dumps(projection.export(idx))) and (base/'index.html').is_file() and
            (base/'agent-data.html').is_file(),'unverified_downstream_edition')
    records=json.loads((base/'Living-Resume.json').read_bytes())['records']
    names={x['projectKey']:x['name'] for x in records['github-portfolio.json']['projects']}
    require(names.keys()==activity['projects'].keys(),'unresolved_project_key')
    page=inv.versioned(cfg,head['edition'],'html')
    inv.owner_file(page)
    require(page.is_file(),'owner_explorer_missing')
    skill=skill_summary(idx,previous,activity,evidence['distinctInputs'])
    skill.update(edition=head['edition'],finder=page.as_uri(),terminal=evidence['terminal'],reasons=evidence['reasons'])
    return skill,links,head,names,previous


def generate(home,cfg,folder,complete):
    summary=parse((folder/'summary.json').read_bytes())
    manifest=load(folder,summary['manifest'])
    status=parse((home/'installed-readback.json').read_bytes())
    obs=parse((home/'observations.json').read_bytes())['observed']
    comparison=parse((home/'comparison.json').read_bytes())
    reconciled=parse((home/'reconciliation.json').read_bytes())
    cuts=reconciled['findings']
    failed={thread for thread,kind in reconciled['probes']['failures']}
    mined=parse((home/'mining'/'plan.json').read_bytes())
    selection=parse((home/'mining'/'readback.json').read_bytes())
    metrics=parse((home/'constellations'/'Resume-Metrics.json').read_bytes())
    require(manifest['edition']==summary['edition']==status['edition']==comparison['edition']==selection['edition']
            ==mined['edition'],'inconsistent_archive_revisions')
    skill,links,head,projects,old=reading(home,cfg,folder,complete,comparison)
    terminals={f['thread'] for f in cuts}
    five_only={f['thread'] for f in cuts if f['fiveOnly']}
    by_thread=defaultdict(list)
    for m in manifest['members']:
        ref=m['occurrence']
        t=m['native_thread']
        pair=bool(m['paired'] and not m['reference_only'])
        if complete and m['eligible']:
            ev=links.pop(ref)
            require(ev['revision_ref']==m['revision_ref'],'changed_revision')
            handle=ev['reader_id']
            tags=[[x['activity'],x['role'],x['subject']] for x in ev['claims']]
            mentions=[projects[x] for x in ev['projects_in_input']]
        else:
            handle=None
            tags=[]
            mentions=[]
        by_thread[t].append([m['submitted'],m['input_type'],pair,m['missing_from_five'],
                  m['prior_occurrence'] is None,m['prior_skill'] is None and m['eligible'],
                  m['words']['authored'],m['words']['response'],handle,tags,mentions,m['branch_ref']['basis'],
                  m['change'],m['prior_occurrence'] in ('input','answer'),m['paired'],m['branch_ref']['active']])
    require(not links,'unresolved_evidence')
    conversations=[]
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        found=db.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',(status['edition'],)).fetchone()
        require(found and found[0]==status['root']==manifest['root'],'owner_changed')
        import chatgpt_inputs
        current=chatgpt_inputs.summary(db)
        require(current==dict(parse((home/'installed.json').read_bytes())['activity'],
                              inventory=status['checked']['threads'],provider_history_complete=None),
                'current_reader_parity')
        inventory=Counter()
        for t,title in db.execute("""SELECT a.native_thread,h.title FROM chatgpt_archive_threads a
                    JOIN ai_chat_threads h ON h.thread_id=a.thread_id
                    WHERE a.edition=? ORDER BY a.position,a.record_id""",(status['edition'],)):
            rows=sorted(by_thread.pop(t,[]),key=lambda r:r[0] or '')
            if t in failed:
                inventory['matched']+=1
                inventory['exportInputs']+=sum(r[11]!='prior_only' for r in rows)
            name=brain.scrub_sensitive_text(title or '').strip()
            conversations.append(dict(title=name[:320] or 'Untitled conversation',page=t in terminals,
                                    onlyFive=t in five_only,rows=rows))
    require(len(conversations)==status['checked']['threads'] and not by_thread,'unlisted_conversation')
    older=[r for r in old['rows'] if r['harness']=='chatgpt' and r['inputKind']=='text']
    if head:
        require(parse(inv.pointer(cfg).read_bytes())==head,'changed_skill_edition')
    return dict(complete=complete,summary=summary,conversations=conversations,readAt=status['verified'],
                current=current,
                priorSkillText=len(older),priorSkillPairs=sum(r['paired'] for r in older),
                checked=status['checked'],obs=obs,comparison=comparison['summary'],skill=skill,
                olderFailures=dict(total=len(failed),matched=inventory['matched'],inputs=inventory['exportInputs']),
                operational=dict(examples=mined['chatgpt_examples'],routes=selection['verified_routes'],
                                 clusters=selection['active_clusters'],master=mined['operational_skills']),
                metrics=metrics,changes=parse((home/'installed.json').read_bytes())['changes'],
                readings=comparison['changes'])


def render(home,cfg,folder,*,complete):
    summary=generate(home,cfg,folder,complete)
    template=Path(__file__).with_suffix('.html').read_text()
    token='<!-- PRIVATE_EDITION -->'
    require(template.count(token)==1,'missing_insertion')
    safe=encode(summary).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    html=template.replace(token,safe).encode()
    require(len(html)<=12*inv.MIB,'report_limit')
    dst=home/'Review.html'
    inv.owner_file(dst)
    if dst.exists():
        current=parse((folder/'review.json').read_bytes())
        require(inv.content_hash(dst.read_bytes())==current['sha256'] and
                (complete or not current['complete']),'review_changed')
    save_report(dst,html)
    require(dst.read_bytes()==html,'wrong_review_output')
    report=dict(complete=complete,sha256=inv.content_hash(html),bytes=len(html),
                conversations=len(summary['conversations']),turns=sum(len(c['rows']) for c in summary['conversations']),
                edition=summary['skill']['edition'] if complete else None)
    write(folder/'review.json',report)
    return report


def save_report(path,data):
    """The report shares its parent with the protected database restore point."""
    temp=path.with_name('.'+path.name+'.preparing')
    with temp.open('xb') as f:
        os.fchmod(f.fileno(),0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp,path)
    import skill_archive_build
    skill_archive_build.sync_dir(path.parent)
