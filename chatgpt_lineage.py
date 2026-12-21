"""Prove which archive submissions, terminal decisions and personal examples can be reopened.

The saved manifests contain owner-only locators, measurements, hashes and offsets.
Do not emit transcripts or reuse a record on a different branch or revision.
"""
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path
import argparse
import gzip
import json
import os
import sqlite3

from chatgpt_archive import digest, encode, lock, now, parse, private, require, write
import contribution_sources as cs
import skill_archive_build as builder
import skill_decisions as dec
import skill_inventory as inv
import skill_scaffold as sc


def stage(folder,name,data):
    path=folder/(name+'.json.gz')
    text=encode(data).encode()
    require(len(text)<64*inv.MIB,'lineage_expansion_budget')
    payload=gzip.compress(text,compresslevel=4,mtime=0)
    inv.store(path,payload)
    require(gzip.decompress(path.read_bytes())==text,'lineage_readback_disagrees')
    return dict(file=path.name,sha256=inv.content_hash(payload),bytes=len(payload))


def load(folder,receipt):
    path=folder/receipt['file']
    inv.owner_file(path)
    raw=path.read_bytes()
    require(len(raw)==receipt['bytes'] and inv.content_hash(raw)==receipt['sha256'],'invalid_manifest')
    return parse(gzip.decompress(raw))


def unique(records,key):
    out={r[key]:r for r in records}
    require(len(out)==len(records) and None not in out,'ambiguous_lineage_key')
    return out


def baseline(home):
    path=home/'rollback'/'before.sqlite'
    require(path.is_file() and not path.is_symlink(),'reviewed_baseline_required')
    with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as c:
        rows=c.execute("""SELECT event_key,disposition,thread_ref,input_ref,prompt_words,response_words
                    FROM contribution_occurrences WHERE platform='chatgpt'""").fetchall()
    prior={r[0]:r[1:] for r in rows}
    require(len(prior)==len(rows)==parse((home/'prepared.json').read_bytes())['prior']['contribution_occurrences'][0],
            'prior_census_drift')
    return prior


def omissions(home):
    reconciled=parse((home/'reconciliation.json').read_bytes())
    cuts=reconciled['findings']
    seen={r['receipt']:r for r in reconciled['pages']}
    lost=set()
    for x in cuts:
        page=seen[x['receipt']]
        require(page['thread']==x['thread'] and not page['more'] and not page['continuation']
                and len(page['turns'])==5 and not set(page['users']).intersection(x['earlier']),
                'invalid_first_page_finding')
        lost.update((x['thread'],n) for n in x['earlier'])
    return cuts,lost


def rowset(db,edition):
    return db.execute("""SELECT i.*,n.observation,n.receipt,n.evidence AS node_evidence,n.role,
                    m.content_text,o.prompt_words,o.response_words,o.response_count,o.prompt_digest,
                    o.response_digest,o.source_digest
        FROM chatgpt_current_inputs i
        JOIN chatgpt_archive_nodes n ON n.edition=i.edition AND n.native_thread=i.native_thread
             AND n.node=i.native_input AND n.message_id=i.message_id
        JOIN ai_chat_messages m ON m.message_id=i.message_id AND m.thread_id=i.thread_id
             AND m.platform='chatgpt' AND m.role='user'
        JOIN contribution_occurrences o ON o.event_key=i.occurrence AND o.message_id=i.message_id
             AND o.platform='chatgpt'
        WHERE i.edition=? ORDER BY i.native_thread,i.native_input""",(edition,))


def frozen(home,cfg,folder):
    evidence=parse((home/'installed-readback.json').read_bytes())
    edition=evidence['edition']
    c=evidence['checked']
    previous=baseline(home)
    cuts,lost=omissions(home)
    members=[]
    changes=Counter()
    old=Counter()
    raw=Counter()
    heads=Counter()
    gaps=Counter()
    unpaired=Counter()
    selected_words=Counter()
    exact_stats=Counter()
    gaps_left=set(lost)
    for disposition,_,_,sent,received in previous.values():
        old['positions']+=1
        if disposition in ('input','answer'):
            old.update(text=1,paired=1,sent=sent,received=received)
        elif disposition=='unanswered':
            old['text']+=1
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        head=db.execute('SELECT verified FROM chatgpt_archive_heads WHERE edition=?',(edition,)).fetchone()
        require(head and head[0]==evidence['root'],'different_verified_selection')
        replies={}
        for m in db.execute("""SELECT n.message_id,n.observation,n.native_thread,n.node,n.state,n.evidence
                    FROM chatgpt_archive_nodes n WHERE n.edition=? AND n.role='assistant'""",(edition,)):
            v=parse(m['evidence'])
            require(m['message_id'] not in replies,'response_identity_collision')
            replies[m['message_id']]=(m['observation'],m['native_thread'],m['node'],m['state'],v['exact'])
        found=set()
        for row in rowset(db,edition):
            info=parse(row['evidence'])
            choice=info['selection']
            graph=info['graph']
            node=parse(row['node_evidence'])
            ref=row['occurrence']
            native=(row['native_thread'],row['native_input'])
            text=cs.authored_text(row['content_text'])
            require(row['role']=='user' and choice['authored_hash']==digest(text) and
                    row['source_digest']==info['source_sha'] and choice['input']==native[1] and
                    bool(row['eligible'])==choice['eligible'],'source_row_mismatch')
            prior=previous.pop(ref,None)
            require(bool(prior)==bool(info['prior_event']) and (not prior or info['prior_event']==ref),
                    'lost_baseline_mapping')
            was=prior[0] if prior else None
            state=row['disposition']
            eligible=bool(row['eligible'])
            paired=bool(row['paired'])
            personal=eligible and state!='mediaOnly'
            require(personal==(state in ('input','answer','unanswered')) and
                    paired==bool(info['reply_messages']) and
                    (not paired or row['response_count']==len(info['reply_messages'])),
                    'pair_or_eligibility_drift')
            if eligible:
                require(ref not in found,'same_submission_twice')
                found.add(ref)
            prior_pair=bool(was in ('input','answer'))
            now_pair=paired and personal
            changes['new_occurrence']+=int(not prior)
            changes['gained_pair']+=int(now_pair and not prior_pair)
            changes['held_pair']+=int(prior_pair and not now_pair)
            changes['same_pair_status']+=int(now_pair and prior_pair)
            changes['new_to_skill_reader']+=int(eligible and not choice['prior'])
            if native in lost:
                gaps_left.remove(native)
                gaps['native_inputs']+=1
                gaps['new_to_owner']+=int(not prior)
                gaps['in_prior_skills']+=int(bool(choice['prior']))
                gaps['personal_text']+=int(personal)
                gaps['now_paired_text']+=int(now_pair)
                gaps['previously_paired_text']+=int(prior_pair)
            raw[state]+=1
            heads[row['basis']]+=1
            exact=node['exact']
            if personal:
                require(row['prompt_words']==cs.count_words(text),'word_profile_disagreement')
                selected_words['sent']+=row['prompt_words']
                if paired:
                    selected_words['pairedSent']+=row['prompt_words']
                    selected_words['replies']+=row['response_words']
                    selected_words['symbolReplies']+=int(not row['response_words'])
                if exact is not None:
                    exact_stats.update(measured=1,words=exact['words'],characters=exact['characters'],bytes=exact['bytes'])
                else:
                    exact_stats['missing']+=1
            selected=[]
            if paired:
                for mid,nid in zip(info['reply_messages'],choice['replies'],strict=True):
                    obs,k,identity,s,measurement=replies[mid]
                    require(k==native[0] and nid==identity and s=='text' and measurement is not None,
                            'output_branch_or_scope_disagreement')
                    selected.append(dict(message=mid,observation=obs,exact=measurement))
                    if personal:
                        exact_stats.update(replyParts=1,replyWords=measurement['words'],
                                           replyCharacters=measurement['characters'],replyBytes=measurement['bytes'])
            if state=='unanswered':
                if not graph:
                    reason='earlier-source-only'
                elif graph['selection'] is None:
                    reason='ambiguous-branch'
                elif all(not path for path in graph['paths']):
                    reason='no-response-node'
                else:
                    reason='no-selected-visible-text'
                unpaired[reason]+=1
            else:
                reason=None
            members.append(dict(hapa_turn_id=row['anchor_id'],revision_ref=row['projection'],occurrence=ref,
               native_thread=native[0],native_input=native[1],observation=row['observation'],message_id=row['message_id'],
               receipt=row['receipt'],branch_ref=dict(parent=row['parent'],basis=row['basis'],active=row['active'],
                  path=graph['selection'] if graph else None),submitted=row['sent'],actor='account-user-role',
               raw_profile=exact,authored_hash=choice['authored_hash'],selected_output_hash=choice['output_hash'],
               selected=selected,prior_occurrence=was,prior_skill=choice['prior'],change=choice['change'],
               input_type=state,eligible=eligible,exclusion=None if eligible else state,reference_only=state=='mediaOnly',
               no_selected_reply_reason=reason,paired=paired,missing_from_five=native in lost,
               words=dict(authored=row['prompt_words'],response=row['response_words'])))
        fts=db.execute("""SELECT f.projection FROM chatgpt_input_fts f JOIN chatgpt_current_inputs i
                          ON i.projection=f.projection WHERE i.edition=?""",(edition,)).fetchall()
        require(len(fts)==len(found) and {r[0] for r in fts}=={m['revision_ref'] for m in members if m['eligible']},
                'source_search_coverage_mismatch')
        roster=db.execute("""SELECT count(*) FROM chatgpt_archive_threads WHERE edition=?""",(edition,)).fetchone()[0]
    for key in ('hapa_turn_id','revision_ref','occurrence','message_id'):
        unique(members,key)
    require(not gaps_left and not previous and len(members)==c['distinct_inputs'] and len(found)==c['skill_inputs']
            and roster==c['threads'] and sum(unpaired.values())==c['skill_text']-c['paired_text']
            and old['paired']+changes['gained_pair']-changes['held_pair']==c['paired_text']
            and selected_words['replies']==c['reply_words_paired'],'reconciliation_not_closed')
    gaps['repeated_page_records']=sum(len(x['earlier']) for x in cuts)-len(lost)
    gaps.update(terminal_pages=len(cuts),terminal_threads=len({r['thread'] for r in cuts}),
                omitted_pages=sum(bool(r['earlier']) for r in cuts),omitted_threads=len({k for k,i in lost}),
                only_five_threads=len({r['thread'] for r in cuts if r['fiveOnly']}),
                only_five_with_gap=len({r['thread'] for r in cuts if r['fiveOnly'] and r['earlier']}))
    doc=dict(schema='hapa.private-eligibility/1',edition=edition,root=evidence['root'],
             coverage='owner-export-plus-verified-retained-inputs',roster=roster,
             submissionCutoff='all-present-by-native-parent',historyComplete=None,
             eligibility='personal-text-or-media-reference',branches='current-or-unambiguous-with-evidenced-links',
             members=members)
    result=stage(folder,'eligible_turn_manifest',doc)
    report=dict(edition=edition,manifest=result,previous=dict(old),differences=dict(changes),five=dict(gaps),
                inputTypes=dict(raw),selection=dict(heads),withoutVisible=dict(unpaired),fts=len(fts),
                exactProfile=dict(exact_stats),ownerWords=dict(selected_words),until=max(m['submitted'] for m in members if m['submitted']),
                first=min(m['submitted'] for m in members if m['submitted']))
    write(folder/'summary.json',report)
    return report


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--work',type=Path,required=True)
    ap.add_argument('--config',type=Path,required=True)
    ap.add_argument('--action',choices=('manifest','evidence','coverage','review'),required=True)
    a=ap.parse_args()
    os.umask(0o077)
    home=a.work
    private(home)
    cfg=sc.configuration(a.config)
    folder=home/'lineage'
    folder.mkdir(exist_ok=True,mode=0o700)
    with lock(folder):
        builder.check(home,cfg)
        if a.action=='manifest':
            report=frozen(home,cfg,folder)
        elif a.action=='evidence':
            report=lineage(home,cfg,folder)
        else:
            from chatgpt_review import render
            report=render(home,cfg,folder,complete=a.action=='review')
        print(encode(report))


def input_span(row,why,text):
    """Keep the narrowest supported source interval and its limits explicit."""
    candidates=[]
    if why.get('unit'):
        a,b=why['unit']
        require(any(x['start']==a and x['end']==b for x in row['statements']),'unbound_statement')
        candidates.append((a,b,'statement'))
    if why.get('clause'):
        _,a,b=why['clause']
        candidates.append((a,b,'clause'))
    for a,b,_ in candidates:
        require(0<=a<b<=len(text),'source_span_outside_user_input')
    if not candidates:
        candidates.append((0,len(text),'input'))
    a,b,unit=min(candidates,key=lambda x:x[1]-x[0])
    return dict(fromChar=a,toChar=b,sha256=digest(text[a:b]),basis=unit)


def example_claims(row,member,text,stats):
    require(row['bodyKey']==member['authored_hash']==digest(text) and row['inputCharacters']==len(text),
            'unexpected_human_text')
    result=[]
    for tag,reason in zip(row['tags'],row['attribution'],strict=True):
        if not dec.practice([tag]):
            continue
        activity,code,role,topic=dec.parsed(tag)
        require(role in ('q','d','r') and row['inputKind']=='text','incorrect_actor_or_nontext')
        span=input_span(row,reason,text)
        stats['labels']+=1
        stats[role]+=1
        specific=span['basis']!='input'
        stats[role+'_specific']+=int(specific)
        if role=='d':
            evidence='input-action-reading' if specific else 'whole-input-reading'
        else:
            evidence='request' if role=='q' else 'self-report'
        result.append(dict(tag=tag,activity=activity,subject=topic,code=code,role=role,
                  scope=evidence,sourceSpan=span,support=reason['support'],
                  performer='account speaker' if role=='d' else None,actorCheck=reason.get('actorCheck'),
                  agreement=reason.get('agreement'),externalExecutionVerified=None,humanAcceptance=None))
    return result


def terminal_reconcile(members,terminal,lineage):
    available=unique(members,'revision_ref')
    wanted={k for k,m in available.items() if m['eligible']}
    delivered=unique(terminal,'revision_ref')
    linked=unique(lineage,'revision_ref')
    require(wanted==delivered.keys()==linked.keys(),'missing_or_extra_terminal_decision')
    for ref,r in delivered.items():
        evidence=linked[ref]
        m=available[ref]
        require(m['occurrence']==r['occurrence']==evidence['occurrence'] and
                m['hapa_turn_id']==r['hapa_turn_id']==evidence['hapa_turn_id'] and
                m['branch_ref']==evidence['branch_ref'],'wrong_terminal_source')
        if r['state']=='mined':
            require(evidence['claims'] and r['reason'] is None and not m['reference_only'],'unsupported_practice')
        else:
            require(r['state']=='no_skill_with_reason' and r['reason'] and not evidence['claims'],
                    'nonterminal_decision')
        require(r['labelCount']==len(evidence['claims']),'wrong_claim_count')


def lineage(home,cfg,folder):
    summary=parse((folder/'summary.json').read_bytes())
    manifest=load(folder,summary['manifest'])
    members=manifest['members']
    idx,head=inv.current(cfg)
    reader=parse((home/'skills'/'readback.json').read_bytes())
    require(reader['current']==head and reader['links']['complete'],'verify_installed_skills_before_lineage')
    pins=idx['report']['sources']
    require((manifest['edition'],manifest['root'])==(pins['archive'],pins['projection']),'old_skill_projection')
    front=builder.source_guard(home,cfg,idx)
    available=unique([r for r in idx['rows'] if r['harness']=='chatgpt'],'occurrence')
    require({r['occurrence'] for r in members if r['eligible']}==available.keys(),'miner_universe_difference')
    expected=unique(members,'occurrence')
    links=[]
    terminal=[]
    counts=Counter()
    reasons=Counter()
    decisions=Counter()
    roles=defaultdict(set)
    notes=defaultdict(list)
    with closing(cs.ro(cfg['database'])) as db:
        db.execute('BEGIN')
        for key,example,sid,card,turn_id in db.execute("""SELECT i.occurrence,e.example_id,e.turn_skill_id,
                  e.card_id,e.turn_id FROM chatgpt_current_inputs i JOIN turn_skill_examples e USING(turn_id)
                  JOIN turn_skill_clusters g USING(turn_skill_id) JOIN hapa_turn_cards d
                  ON d.card_id=e.card_id AND d.turn_id=e.turn_id
                  WHERE i.edition=? ORDER BY i.occurrence,e.example_id""",(manifest['edition'],)):
            m=expected[key]
            require(m['eligible'] and not m['reference_only'] and m['paired'] and m['hapa_turn_id']==turn_id,
                    'unqualified_operational_example')
            notes[key].append(dict(example=example,pattern=sid,card=card))
        require(len(notes)==front['personalPairs'] and sum(map(len,notes.values()))==front['operationalExamples'],
                'incomplete_operational_proof')
        for raw in rowset(db,manifest['edition']):
            ref=raw['occurrence']
            m=expected.pop(ref)
            require(m['revision_ref']==raw['projection'] and m['observation']==raw['observation']
                    and m['receipt']==raw['receipt'] and m['hapa_turn_id']==raw['anchor_id'] and
                    (m['native_thread'],m['native_input'])==(raw['native_thread'],raw['native_input']),
                    'raw_binding_changed')
            if not m['eligible']:
                require(m['exclusion'] and ref not in available,'unsupported_exclusion')
                continue
            r=available.pop(ref)
            require(r['inputMessage']==m['message_id'] and r['paired']==m['paired'] and
                    r['replyMessages']==[a['message'] for a in m['selected']] and
                    (not r['paired'] or r['responseHash']==m['selected_output_hash']),
                    'reference_or_reply_drift')
            claims=example_claims(r,m,cs.authored_text(raw['content_text']),counts)
            for x in claims:
                roles[x['role']].add(ref)
                if x['sourceSpan']['basis']!='input':
                    roles[x['role']+'Specific'].add(ref)
            reason=None
            if not claims:
                reason=('media_reference' if m['reference_only'] else 'unresolved_reading'
                        if any(t.startswith('X') for t in r['tags']) else 'context_or_coordination')
                reasons[reason]+=1
            state='mined' if claims else 'no_skill_with_reason'
            decisions[state]+=1
            ident=dict(hapa_turn_id=m['hapa_turn_id'],revision_ref=m['revision_ref'],occurrence=ref)
            terminal.append(dict(**ident,state=state,reason=reason,reader_id=r['id'],labelCount=len(claims)))
            refs=notes.get(ref,[])
            require(len(refs)==(r.get('matches') or {}).get('examples',0),'missing_operational_links')
            links.append(dict(**ident,branch_ref=m['branch_ref'],input_message=m['message_id'],
                  selected_outputs=[x['message'] for x in m['selected']],reader_id=r['id'],aliases=r['aliases'],
                  reader_revision=r['revision'],prior_reading=r['reading']['interpretation'],
                  source_windows=r['sourceWindows'],context_window=r['contextWindow'],actor_windows=r['actorWindows'],
                  statement_windows=[s['window'] for s in r['statements']],verifier='owner-join-and-visible-span/1',
                  projects_in_input=r['projects'],reply_only_projects=r['replyProjects'],claims=claims,
                  reply_actor=r['actor'],run_id=None,independent_artifact_receipt=None,owner_review=r['ownerReview'],
                  operational_examples=refs,card_routes=(r.get('matches') or {}).get('cards',[])))
    require(not expected and not available,'incomplete_join')
    terminal_reconcile(members,terminal,links)
    inv.approved(cfg,pins)
    require(parse(inv.pointer(cfg).read_bytes())==head,'different_owner')
    binding=dict(archive=manifest['edition'],reader=head['edition'],manifest=summary['manifest']['sha256'],
                 methods=idx['report']['methods'],recipe='account-source-evidence/1')
    dispositions=stage(folder,'mining_disposition_ledger',dict(**binding,decisions=terminal))
    proof=stage(folder,'verified_skill_lineage',dict(**binding,records=links,
              scope='Input evidence only. Project references are associations. Output delivery and human acceptance are unverified.'))
    terminal_reconcile(members,load(folder,dispositions)['decisions'],load(folder,proof)['records'])
    result=dict(edition=head['edition'],dispositions=dispositions,lineage=proof,total=len(members),
                excluded=len(members)-len(terminal),eligible=len(terminal),terminal=dict(decisions),reasons=dict(reasons),
                labels=dict(counts),distinctInputs={k:len(v) for k,v in roles.items()},operational=front)
    write(folder/'evidence.json',result)
    return result


if __name__=='__main__':
    main()
