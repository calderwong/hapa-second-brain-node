"""Prepare and install a private multi-harness edition after a verified archive refresh.

Only the selected account is reclassified. Recover precisely the prior versions
of the other inputs in memory for the standard edition-keyed search index.
Never infer a turn identity by a text match, title, timestamp, or bare message ID.
"""
from __future__ import annotations
from collections import Counter
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
import argparse
import json
import os
import secrets
import time

from chatgpt_archive import (connection, digest, encode, guard, lock, now, parse,
                             private, require, write)
import contribution_sources as cs
import skill_archive as archive
import skill_cli as cli
import skill_find as find
import skill_ids as ids
import skill_inventory as inv
import skill_projection as projection
import skill_readings as reading
import skill_recall as recall
import skill_scaffold as sc
import skill_sources as src
from skill_judge import compact


def check(home,cfg):
    cli.ready(cfg)
    require(not (home/'STOP').exists(),'owner_hold')


def trace(kind,**stats):
    print(encode(dict(phase=kind,at=now(),**stats)),flush=True)


def selection(home,expected):
    mined=parse((home/'mining'/'readback.json').read_bytes())
    require(mined['edition']==expected['edition'] and mined['mismatched_clusters']==0 and
            mined['input_coverage']>0 and mined['verified_routes']>0,'verify_turn_miner_first')
    return mined


def frozen_material(home,cfg,before,keep):
    """Use the same bounded source prefixes and policy checks as verify-links."""
    material={}
    pending={}
    via=Counter()
    pins=before['report']['sources']
    used=0

    def stage(r,text,reply,source):
        nonlocal used
        ref=r['occurrence']
        prev=material.get(ref,(None,None))
        for val,old in zip((text,reply),prev):
            if val is not None and old is None:
                used+=len(val.encode())
        require(used<=256*inv.MIB,'frozen_text_memory_limit')
        material[ref]=(text,reply)
        if text is None or (r['paired'] and reply is None):
            pending[ref]=r
            return
        require(digest(text)==r['bodyKey'] and cs.count_words(text)==r['words'],'retained_request_changed')
        if r['paired']:
            recall.response(r,reply)
            require(digest(reply)==r['responseHash'] and cs.count_words(reply)==r['replyWords'],
                    'retained_answer_changed')
        pending.pop(ref,None)
        via[source]+=1

    with closing(cs.ro(cfg['database'])) as db,reading.gateway(cfg['registry']) as g:
        db.execute('BEGIN')
        require(g.pin==pins['policy'],'changed_interpretation_controls')
        for pos,r in enumerate(keep):
            if pos%500==0:
                check(home,cfg)
            stage(r,*recall.owner(db,g,r,True),'owner')
    trace('retained-owner',verified=via['owner'],lookups=len(pending))
    if pending:
        for r,pair in recall.selected_pairs(cfg,list(pending.values()),pins):
            check(home,cfg)
            ref=r['occurrence']
            if ref in pending:
                stage(r,*recall.restore(r,pair,*material[ref],True),'native')
            if not pending:
                break
    if pending:
        trace('unavailable',sources=dict(Counter(r['harness'] for r in pending.values())))
        raise ValueError('retained_original_revision_unavailable')
    restored={}
    for r in keep:
        ref=r['occurrence']
        text,reply=material[ref]
        restored[ref]=SimpleNamespace(ref=ref,platform=r['harness'],native_thread=r['nativeThread'],
            input_id=r['nativeInput'],digest=r['inputDigest'],source=r['channel'],message=r['inputMessage'],
            thread=r['conversation'],request=text,response=reply,ledger_link=r['ledger'])
    require(len(restored)==len(keep)==sum(via.values()),'frozen_set_not_one_to_one')
    return restored,dict(via)


def checked_revisions(home,cfg,before,items):
    """The one permitted raw change is a connector-appended attachment tail.

    Verify both versions and exact authored characters. The receipt covers
    old and new digests at a single occurrence and both native key components.
    """
    pending={}
    for r in before['rows']:
        if r['harness']!='chatgpt':
            continue
        ref=r['occurrence']
        v=items[ref]
        require((r['nativeThread'],r['nativeInput'])==(v.native_thread,v.input_id),'parent_or_input_changed')
        if v.digest==r['inputDigest']:
            continue
        require(r['origin'].startswith('connector_interval') and r['inputKind']==v.input_kind
                and r['bodyKey']==v.body_hash,'unreviewed_revision')
        pending[ref]=r
    checked=[]
    if pending:
        for r,pair in recall.selected_pairs(cfg,list(pending.values()),before['report']['sources']):
            ref=r['occurrence']
            if ref not in pending:
                continue
            check(home,cfg)
            original=recall.brain.scrub_sensitive_text(pair.user.body)
            if src.checksum(original)!=r['inputDigest']:
                continue
            v=items[ref]
            authored=cs.authored_text(original)
            require(src.connector_text(authored)==v.request and authored!=v.request and
                    recall.checked_input(r,original)==v.request,'different_authored_revision')
            checked.append(dict(ref=ref,previous=r['inputDigest'],current=v.digest,
                                body=v.body_hash,alias=r['id'],source=r['sourceVersion'],
                                nativeThread=v.native_thread,nativeInput=v.input_id))
            pending.pop(ref)
            if not pending:
                break
    require(not pending,'prior_connector_revision_unavailable')
    return sorted(checked,key=lambda x:x['ref'])


def material(home,cfg,before,ed):
    keep=[r for r in before['rows'] if r['harness']!='chatgpt']
    require(all(r['occurrence'] not in ed.items for r in keep),'cross_platform_collision')
    checked=checked_revisions(home,cfg,before,ed.items)
    trace('verified-connector-revisions',count=len(checked))
    frozen,via=frozen_material(home,cfg,before,keep)
    items={**ed.items,**frozen}
    with closing(cs.ro(cfg['database'])) as db,reading.gateway(cfg['registry']) as g:
        db.execute('BEGIN')
        require(g.pin==ed.pins['policy'],'changed_policy')
        links,counts=reading.bind(g,db,items)
        combined=reading.read(g,links,counts)
    for r in keep:
        ref=r['occurrence']
        require(r['reading']==inv.lineage(combined.notes.get(ref,())) and
                r['noteRoute']==reading.route(combined,ref),'retained_interpretation_changed')
    for ref in ed.items:
        require(inv.lineage(combined.notes.get(ref,()))==inv.lineage(ed.reading.notes.get(ref,())) and
                reading.route(combined,ref)==reading.route(ed.reading,ref),'cross_source_interpretation_changed')
    require(set(before['readingHolds']).issubset(combined.withheld),'lost_prior_reading_hold')
    check(home,cfg)
    inv.approved(cfg,ed.pins)
    packet=dict(previous=before['edition'],archive=ed.pins['archive'],frozen=len(keep),reopened=via,
                changedRawInputs=len(checked),proof=src.key(checked),policy=ed.pins['policy'],
                sources=combined.pins['sources'],placements=len(items),readings=len(combined.notes))
    return keep,checked,items,combined,counts,packet


def preflight(home,cfg):
    expected,before,head=archive.generation(home,cfg)
    selection(home,expected)
    ed=archive.load_archive(home,cfg,expected,before)
    _,checked,_,_,_,packet=material(home,cfg,before,ed)
    require(parse(inv.pointer(cfg).read_bytes())==head,'changed_owner_head')
    folder=home/'skills'
    write(folder/'connector-versions.json',checked)
    write(folder/'inputs.json',packet)
    trace('assembly-inputs',**packet)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--action',choices=('prepare','promote','verify'),required=True)
    a=ap.parse_args()
    os.umask(0o077)
    home=a.work
    private(home)
    cfg=sc.configuration(a.config)
    folder=home/'skills'
    folder.mkdir(exist_ok=True,mode=0o700)
    with lock(folder):
        check(home,cfg)
        if a.action=='prepare':
            preflight(home,cfg)
        else:
            if a.action=='promote':
                promote(home,cfg)
            else:
                verify_live(home,cfg)


def transitions(before,rows):
    """Group by the actual prior skill cohort, including inputs without answers."""
    prior={r['occurrence']:r for r in before['rows']}
    groups=('paired','withoutReply','newToView')
    keys=('textPaired','textWithoutReply','referencePaired','referenceWithoutReply')
    def bins():
        return {k:dict.fromkeys(keys,0) for k in groups}
    table=bins()
    platforms={}
    for r in rows:
        p=prior.pop(r['occurrence'],None)
        state=('paired' if p['paired'] else 'withoutReply') if p else 'newToView'
        col=('text' if r['inputKind']=='text' else 'reference')+('Paired' if r['paired'] else 'WithoutReply')
        table[state][col]+=1
        if r['harness'] not in platforms:
            platforms[r['harness']]=bins()
        platforms[r['harness']][state][col]+=1
    require(not prior,'prior_input_lost')
    return dict(baseline=len(before['rows']),priorEdition=before['edition'],current=len(rows),
                rows=table,byHarness=platforms)


def edition_id(folder,basis):
    """Assign once, then refuse to reuse an issuance against different inputs."""
    path=folder/'identity.json'
    if not path.exists():
        write(path,dict(edition=secrets.token_hex(32),basis=basis))
    sealed=parse(path.read_bytes())
    require(sealed['basis']==basis,'changed_input_for_issued_edition')
    return sealed['edition']


def press(home,cfg,before,ed,chat):
    folder=home/'skills'
    keep,proof,items,library,counts,source=material(home,cfg,before,ed)
    require(source==parse((folder/'inputs.json').read_bytes()) and
            proof==parse((folder/'connector-versions.json').read_bytes()),'unexpected_material_change')
    rows=sorted([*keep,*chat['rows']],key=lambda r:r['id'])
    aliases=ids.alias_table(rows,before['rows'],reviewed_attachments=proof)
    for r in rows:
        previous=aliases.get(r['occurrence'],[])
        if r['harness']=='chatgpt':
            r['aliases']=previous
        else:
            require(previous==r['aliases'],'retained_alias_changed')
    require(chat['catalog']==before['catalog'] and len(items)==len(rows),'invalid_universe')
    pins=dict(ed.pins)
    pins.update(library.pins)
    pins['retainedInputs']=src.key(sorted((r['occurrence'],r['revision']) for r in keep))
    pins['inputs']=src.key(pins['archive'],pins['projection'],pins['chatgptInputs'],pins['retainedInputs'])
    pins['attachmentReview']=source['proof']
    changes=transitions(before,rows)
    changes['account']=ed.reconciliation
    changes['retainedThrough']=before['scopeAt']
    changes['baselineKind']='previous-owner-skill-edition'
    all_ed=sc.Edition({},items,library,counts,ed.scope,pins,ed.projects,changes)
    methods=inv.methods()
    methods.update(retainedFrom=before['edition'],retainedMethods=src.key(before['report']['methods']))
    for name in ('skill_archive.py','skill_archive_build.py','skill_find.py','skill_recall.py'):
        methods['implementation'][name]=reading.file_pin(Path(__file__).with_name(name))
    report=inv.evidence(rows,pins,all_ed,methods)
    holds=sorted(library.withheld)
    basis=src.key(pins,holds,[digest(compact(r)) for r in rows])
    key=edition_id(folder,basis)
    doc=dict(schema=inv.SCHEMA,edition=key,rows=rows,report=report,readingHolds=holds,
             through=max(r['at'] for r in rows if r['at']),scopeAt=ed.scope['at'],
             legend=ids.legend(rows),catalog=chat['catalog'])
    inv.validate(doc)
    return doc,all_ed


def assert_unchanged(index,before):
    by_ref={r['occurrence']:r for r in index['rows']}
    labels={k:r['occurrence'] for r in index['rows'] for k in [r['id'],*r['aliases']]}
    exact=retained=used_alias=0
    for r in before['rows']:
        ref=r['occurrence']
        current=by_ref[ref]
        require(current['harness']==r['harness'] and current['nativeThread']==r['nativeThread']
                and current['nativeInput']==r['nativeInput'],'identity_reused')
        for label in [r['id'],*r['aliases']]:
            require(labels.get(label)==ref,'missing_issued_label')
            exact+=1
        used_alias+=int(current['id']!=r['id'])
        if r['harness']!='chatgpt':
            require(r==current,'non_account_row_changed')
            retained+=1
    return dict(verifiedPriorLabels=exact,priorLabelsNowAliases=used_alias,unchangedOtherProviders=retained)


def source_guard(home,cfg,index):
    checkpoint=parse((home/'installed-readback.json').read_bytes())
    miner=selection(home,checkpoint)
    pins=index['report']['sources']
    require(checkpoint['edition']==pins['archive'] and checkpoint['root']==pins['projection'],
            'different_archive_selection')
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        row=db.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',(pins['archive'],)).fetchone()
        require(row and row[0]==pins['projection'],'archive_changed')
        account={r['occurrence']:r for r in index['rows'] if r['harness']=='chatgpt'}
        for r in db.execute("""SELECT i.occurrence,i.native_thread,i.native_input,i.paired,i.turn_id,i.message_id,
              i.disposition,o.prompt_digest,o.response_digest
              FROM chatgpt_current_inputs i JOIN contribution_occurrences o ON o.event_key=i.occurrence
              WHERE i.eligible=1 AND i.edition=?""",(pins['archive'],)):
            x=account.pop(r[0])
            require((x['nativeThread'],x['nativeInput'],x['paired'],x['ownerTurn'],x['inputMessage'],
                     x['inputKind'],x['inputDigest'],x['replyDigest'])==
                    (r[1],r[2],bool(r[3]),r[4],r[5],'media' if r[6]=='mediaOnly' else 'text',
                     r[7],r[8] if r[3] else None),'owner_projection_disagrees')
        require(not account,'owner_input_not_found')
        current={r[0]:r[1] for r in db.execute("""SELECT i.occurrence,count(e.turn_skill_id)
               FROM chatgpt_current_inputs i JOIN turn_skill_examples e USING(turn_id)
               WHERE i.edition=? AND i.eligible=1 AND i.paired=1 AND i.disposition!='mediaOnly'
               GROUP BY i.occurrence""",(pins['archive'],))}
        personal={r['occurrence']:r['matches']['examples'] for r in index['rows']
                  if r['harness']=='chatgpt' and r['paired'] and r['inputKind']=='text'}
        require(current==personal and len(current)==miner['input_coverage'],'example_route_changed')
        return dict(personalPairs=len(current),operationalExamples=sum(current.values()))


def check_search(post,index,ed):
    """Compare sampled postings on all sides to the actual in-memory material."""
    search=find.Terms(post,index)
    lookups=set()
    for i,r in enumerate(index['rows']):
        v=ed.items[r['occurrence']]
        if i%181==0:
            for text in (v.request,v.response):
                words=find.tokens(text or '')
                if words:
                    lookups.add(min(words))
    require(bool(lookups),'missing_search_terms')
    fields={w:{} for w in lookups}
    cache={}
    for i,r in enumerate(index['rows']):
        ref=r['occurrence']
        v=ed.items[ref]
        def include(words,bit):
            for w in lookups & words:
                fields[w][i]=fields[w].get(i,0)|bit
        include(find.tokens(v.request or ''),1)
        include(find.tokens(v.response or ''),2)
        for n in ed.reading.notes.get(ref,()):
            if n.basis=='partial':
                continue
            if n.kind in ('volume','chapter'):
                k=n.pin()
                if k not in cache:
                    cache[k]=find.tokens(n.text)
                include(cache[k],8)
            else:
                include(find.tokens(n.text),4)
    for word,values in fields.items():
        require(dict(search.find(word))==values,'postings_retrieval_mismatch')
    return dict(terms=search.n,termsChecked=len(lookups),hitsChecked=sum(map(len,fields.values())))


def config_path(cfg):
    # The explorer's local command must target the original owner's configuration.
    p=cfg.get('_config_path')
    require(p and sc.configuration(p)=={k:v for k,v in cfg.items() if k!='_config_path'},'configuration_changed')
    return p


def compile_update(home,cfg,expected,before,head,ed):
    folder=home/'skills'
    with lock(folder),cli.publishing(cfg):
        check(home,cfg)
        require(parse(inv.pointer(cfg).read_bytes())==head,'changed_owner_head')
        selection(home,expected)
        chat=inv.compile_index(cfg,ed,progress=lambda d:trace('account',**d))
        index,combined=press(home,cfg,before,ed,chat)
        ids_ok=assert_unchanged(index,before)
        totals=source_guard(home,cfg,index)
        trace('assembled',**ids_ok,**totals)
        check(home,cfg)
        generation=index['edition']
        packed=inv.pack(index)
        posts=find.build(combined,index)
        search=check_search(posts,index,combined)
        candidate=dict(schema='hapa.owner-skills/2',edition=generation,sha256=inv.content_hash(packed),
                       postings=inv.content_hash(posts),terms=search['terms'],prior=head['edition'])
        # Per-edition aggregate and reader ship with the private owner, never in Git.
        import skill_explorer
        aggregate=compact(projection.export(index)).encode()
        page=skill_explorer.render(index,config_path(cfg)).encode()
        artifacts={'json.gz':packed,'postings':posts,'aggregate.json':aggregate,'html':page}
        check(home,cfg)
        inv.approved(cfg,combined.pins)
        stage=dict(cfg,target=folder)
        hashes={}
        for ext,raw in artifacts.items():
            inv.store(inv.versioned(stage,generation,ext),raw)
            hashes[ext]=inv.content_hash(raw)
        write(folder/'prior-head.json',head)
        inv.store(inv.pointer(stage),compact(candidate).encode(),replace=True)
        check_index,readback=inv.current(stage)
        require(check_index==json.loads(compact(index)) and readback==candidate and
                find.term_file(stage,check_index,readback).n==search['terms'],'staging_mismatch')
        coverage=installed_coverage(stage,check_index,readback,seals_root=cfg['target'])
        write(folder/'coverage.json',coverage)
        verified=recall.verify(cfg,check_index)
        require(verified['complete'],'not_every_input_reopened')
        require(parse(inv.pointer(cfg).read_bytes())==head,'changed_owner_head')
        report=dict(edition=generation,readback=verified,files=hashes,postings=search,inputs=ids_ok,
                    operational=totals,measured=index['report']['measured'],ownerBytes=inv.size(cfg['target']),
                    additionalBytes=sum(map(len,artifacts.values())),ownerLimit=inv.MAX)
        write(folder/'prepared.json',report)
        trace('staged',**report)


def prepared(home,cfg):
    folder=home/'skills'
    stage=dict(cfg,target=folder)
    report=parse((folder/'prepared.json').read_bytes())
    prior=parse((folder/'prior-head.json').read_bytes())
    index,head=inv.current(stage)
    require(head['edition']==report['edition']==index['edition'] and head['prior']==prior['edition']
            and report['readback']['complete'] and set(report['files'])=={'json.gz','postings','aggregate.json','html'},
            'missing_candidate_evidence')
    require(find.term_file(stage,index,head).n==head['terms'],'candidate_search_changed')
    return stage,index,head,prior,report


def confirm_files(cfg,index,head,hashes):
    for ext,sha in hashes.items():
        p=inv.versioned(cfg,head['edition'],ext)
        inv.owner_file(p)
        require(p.stat().st_size<=(40*inv.MIB) and inv.content_hash(p.read_bytes())==sha,
                'unexpected_generation_file')
    raw=inv.versioned(cfg,head['edition'],'aggregate.json').read_bytes()
    require(compact(projection.export(index)).encode()==raw,'aggregate_not_reproducible')
    require(find.term_file(cfg,index,head).n==head['terms'],'installed_terms_differ')


def readback(home,cfg,head,report):
    index,current=inv.current(cfg)
    require(current==head,'unexpected_current_generation')
    confirm_files(cfg,index,head,report['files'])
    evidence=source_guard(home,cfg,index)
    require(evidence==report['operational'],'superseded_operational_evidence')
    return dict(current=current,measured=index['report']['measured'],evidence=evidence,
                ownerBytes=inv.size(cfg['target']),readAt=now())


def sync_dir(path):
    fd=os.open(path,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def promote(home,cfg):
    folder=home/'skills'
    with lock(home),cli.publishing(cfg):
        stage,index,head,prior,report=prepared(home,cfg)
        before,was=inv.current(cfg)
        if was==head:
            trace('already-installed',**readback(home,cfg,head,report))
            return
        require(was==prior and assert_unchanged(index,before)==report['inputs'],'newer_owner_edition')
        check(home,cfg)
        confirm_files(stage,index,head,report['files'])
        require(source_guard(home,cfg,index)==report['operational'],'candidate_anchors_changed')
        paths=[(inv.versioned(stage,head['edition'],ext),inv.versioned(cfg,head['edition'],ext))
               for ext in report['files']]
        delta=sum(source.stat().st_size for source,dest in paths if not dest.exists())
        require(inv.size(cfg['target'])+delta+32768<=inv.MAX,'owner_capacity_before_pointer_change')
        pointer=inv.pointer(cfg)
        previous=pointer.read_bytes()
        require(parse(previous)==prior,'owner_head_changed')
        for source,dest in paths:
            check(home,cfg)
            inv.store(dest,source.read_bytes())
        sync_dir(cfg['target'])
        confirm_files(cfg,index,head,report['files'])
        inv.approved(cfg,index['report']['sources'])
        require(pointer.read_bytes()==previous,'concurrent_publisher')
        check(home,cfg)
        try:
            inv.store(pointer,compact(head).encode(),replace=True)
            sync_dir(cfg['target'])
            installed=readback(home,cfg,head,report)
        except BaseException:
            if parse(pointer.read_bytes())==head:
                inv.store(pointer,previous,replace=True)
                sync_dir(cfg['target'])
                require(pointer.read_bytes()==previous,'previous_pointer_not_restored')
            raise
        write(folder/'installed.json',installed)
        trace('installed',**installed)


def verify_live(home,cfg):
    stage,candidate,head,prior,report=prepared(home,cfg)
    installed=readback(home,cfg,head,report)
    index,actual=inv.current(cfg)
    require(actual==head and candidate==index,'different_readback')
    result=recall.verify(cfg,index)
    require(result['complete'] and result['total']==len(index['rows']),'changed_original_after_install')
    check(home,cfg)
    require(parse(inv.pointer(cfg).read_bytes())==head,'changed_before_verification')
    installed.update(links=result,verifiedAt=now())
    write(home/'skills'/'readback.json',installed)
    trace('verified',**installed)


def installed_coverage(cfg,index,head,*,seals_root=None):
    """Check the displayed generation against exact seals without snapshotting live sessions."""
    import skill_study as study
    import skill_purpose as purpose
    report=index['report']
    pins=report['sources']
    target=seals_root or cfg['target']
    primary=study.human_receipts(target)
    contexts=study.contexts(study.datasets(target)['related'])
    roles=purpose.load(purpose.folder(target))
    units=purpose.load(purpose.focus.folder(target),purpose.focus)
    keys=lambda records:{(r['ref'],r['digest'],r['window']) for r in records.values()}
    first,second,third=map(keys,(primary,contexts,roles))
    statements={(r['ref'],r['digest'],r['window'],r['a'],r['b']) for r in units.values()}
    fields=('positions','referenceOnly','text','paired','withPriorReading','readByAll')
    platforms={}
    clocks=Counter()
    actors=Counter()
    for r in index['rows']:
        channel=platforms.setdefault(r['harness'],dict.fromkeys(fields,0))
        channel['positions']+=1
        if r['inputKind']!='text':
            channel['referenceOnly']+=1
            continue
        ref=r['occurrence']
        raw=r['inputDigest']
        require(r['sourceWindows'] and r['actorWindows'] and (ref,raw,r['contextWindow']) in second
                and all((ref,raw,k) in first for k in r['sourceWindows'])
                and all((ref,raw,k) in third for k in r['actorWindows'])
                and all((ref,raw,x['window'],x['start'],x['end']) in statements for x in r['statements']),
                'retained_receipt_missing')
        channel['text']+=1
        channel['paired']+=int(r['paired'])
        channel['withPriorReading']+=int(bool(r['reading']['sources']))
        channel['readByAll']+=1
        clocks[r['timeBasis']]+=1
        actors[r['agentBasis']]+=1
    with closing(cs.ro(cfg['database'])) as db:
        current=db.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',(pins['archive'],)).fetchone()
    require(current and current[0]==pins['projection'],'owner_selection_changed')
    m=report['measured']
    require(sum(s['readByAll'] for s in platforms.values())==m['textInputs']==m['roleRead'],
            'sealed_coverage_disagrees')
    require(head['terms']==find.term_file(cfg,index,head).n,'missing_owner_postings')
    require(parse(inv.pointer(cfg).read_bytes())==head,'head_changed_during_inspection')
    return dict(reconciliation=report['reconciliation'],scopeAt=index['scopeAt'],positions=m['placements'],
                text=m['textInputs'],referenceOnly=m['nontext'],paired=m['textPairs'],
                textThreads=m['textConversations'],textWithReadings=sum(s['withPriorReading'] for s in platforms.values()),
                actors=dict(actors),clocks=dict(clocks),channels=platforms,humanComplete=m['textInputs'],
                humanPendingParts=0,contextComplete=m['textInputs'],contextPending=0,
                roleComplete=m['roleRead'],rolePendingParts=0,statementInputs=m['statementInputs'],
                statementComplete=m['statementInputs'],statementsRead=m['statementsRead'],statementPending=0,
                allReadings=m['textInputs'],readingsComplete=True,installed=index['edition'],installedMatches=True,
                archive=pins['archive'],scope='installed-archive-and-retained-provider-editions',next='verify-links')


if __name__=='__main__':
    main()
